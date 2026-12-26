# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""TrialClaimWitness: check a sponsor's public claim against the trial registry.

A press release says a study completed with a certain number of patients and that
its results are published. The registry that the sponsor itself maintains holds
the same three facts, and often disagrees: the status can be terminated, the
enrolment can still be a plan rather than a result, the completion date can be
recorded to the month only, and results can be missing years after the study
ended.

This contract takes one registry identifier and a claim in up to four parts, reads
the registry record, and gives each part its own verdict. A verdict that cannot be
settled is not turned into a pass: a count compared with an estimated plan is
recorded as planned only, and a date claimed to the day against a month is
recorded as month only. The stored record keeps what the registry said next to
what was claimed, so a reader can judge the claim without trusting this reading.
"""

from genlayer import *
import json

ENDPOINT = (
    "https://clinicaltrials.gov/api/v2/studies/{nct}"
    "?fields=NCTId,OverallStatus,WhyStopped,EnrollmentCount,EnrollmentType,"
    "StartDate,PrimaryCompletionDate,CompletionDate,HasResults,Phase,"
    "LeadSponsorName,ResultsFirstPostDate,LastUpdatePostDate"
)
SOURCE_PREFIX = "clinicaltrials.gov:v2:study:"
POSTING_WINDOW_DAYS = 365
FIRST_DAY_YEAR = 1990
LAST_DAY_YEAR = 2100
MAX_ENROLLMENT = 1000000
MAX_TEXT = 160

STATUSES = (
    "ACTIVE_NOT_RECRUITING",
    "COMPLETED",
    "ENROLLING_BY_INVITATION",
    "NOT_YET_RECRUITING",
    "RECRUITING",
    "SUSPENDED",
    "TERMINATED",
    "UNKNOWN",
    "WITHDRAWN",
)


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _days_in_months(year: int) -> list:
    months = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if _is_leap(year):
        months[1] = 29
    return months


def _in_year_range(year: int) -> bool:
    return year >= FIRST_DAY_YEAR and year <= LAST_DAY_YEAR


def _is_month(value: str) -> bool:
    """A registry date recorded to the month only, such as 2015-10."""
    if len(value) != 7 or value[4] != "-":
        return False
    if not (value[0:4] + value[5:7]).isdigit():
        return False
    year = int(value[0:4])
    month = int(value[5:7])
    return _in_year_range(year) and month >= 1 and month <= 12


def _is_day(value: str) -> bool:
    if len(value) != 10 or value[4] != "-" or value[7] != "-":
        return False
    if not (value[0:4] + value[5:7] + value[8:10]).isdigit():
        return False
    year = int(value[0:4])
    month = int(value[5:7])
    day = int(value[8:10])
    if not _in_year_range(year) or month < 1 or month > 12 or day < 1:
        return False
    months = _days_in_months(year)
    return day <= months[month - 1]


def _is_day_or_month(value: str) -> bool:
    return _is_day(value) or _is_month(value)


def _is_nct(value: str) -> bool:
    if len(value) != 11:
        return False
    if value[0:3] != "NCT":
        return False
    return value[3:11].isdigit()


def _day_ordinal(value: str) -> int:
    """Days since 1990-01-01, from a full date."""
    return _day_ordinal_of(int(value[0:4]), int(value[5:7]), int(value[8:10]))


def _day_ordinal_of(year: int, month: int, day: int) -> int:
    total = day - 1
    months = _days_in_months(year)
    index = 0
    while index < month - 1:
        total = total + months[index]
        index = index + 1
    while year > FIRST_DAY_YEAR:
        total = total + 365
        if _is_leap(year - 1):
            total = total + 1
        year = year - 1
    return total


def _from_ordinal(value: int) -> str:
    year = FIRST_DAY_YEAR
    remaining = value
    while True:
        length = 366 if _is_leap(year) else 365
        if remaining < length:
            break
        remaining = remaining - length
        year = year + 1
    months = _days_in_months(year)
    month = 1
    while remaining >= months[month - 1]:
        remaining = remaining - months[month - 1]
        month = month + 1
    day = remaining + 1
    return str(year) + "-" + ("0" + str(month))[-2:] + "-" + ("0" + str(day))[-2:]


def _month_of(value: str) -> str:
    """The year and month of a date or a month, so the two can be compared."""
    return value[0:7]


def _first_day_of(value: str) -> int:
    """Day number of a date, or of the first day of a month."""
    if len(value) == 7:
        return _day_ordinal_of(int(value[0:4]), int(value[5:7]), 1)
    return _day_ordinal(value)


def _text(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[0:limit]


def _structure(module, key: str) -> str:
    """Read a date out of a registry date structure, if there is one."""
    if not isinstance(module, dict):
        return ""
    block = module.get(key)
    if not isinstance(block, dict):
        return ""
    value = block.get("date")
    if not isinstance(value, str):
        return ""
    if not _is_day_or_month(value):
        return ""
    return value


def _completion_verdict(claimed: str, recorded: str) -> str:
    if claimed == "":
        return "NOT_CLAIMED"
    if recorded == "":
        return "NOT_RECORDED"
    if _month_of(claimed) != _month_of(recorded):
        return "DIFFERS"
    if len(recorded) == 7 and len(claimed) == 10:
        return "MONTH_ONLY"
    return "CONFIRMED"


def _claim(body: str, nct_id: str, claimed_status: str, claimed_enrollment: int, claimed_completion: str, claimed_results: int) -> dict:
    """Read the registry record and give every part of the claim its verdict."""
    try:
        data = json.loads(body, parse_float=str, parse_int=str)
    except Exception:
        raise gl.vm.UserError("the registry reply is not readable json")
    if not isinstance(data, dict):
        raise gl.vm.UserError("the registry reply is not an object")
    protocol = data.get("protocolSection")
    if not isinstance(protocol, dict):
        raise gl.vm.UserError("the registry reply holds no protocol section")

    identification = protocol.get("identificationModule")
    if isinstance(identification, dict):
        answered = identification.get("nctId")
        if isinstance(answered, str) and answered != nct_id:
            raise gl.vm.UserError("the registry answered about a different study")

    status_module = protocol.get("statusModule")
    if not isinstance(status_module, dict):
        raise gl.vm.UserError("the registry reply holds no status section")
    overall = status_module.get("overallStatus")
    if not isinstance(overall, str) or overall == "":
        raise gl.vm.UserError("the registry reply holds no overall status")

    design = protocol.get("designModule")
    enrollment_count = -1
    enrollment_type = ""
    phase = ""
    if isinstance(design, dict):
        enrollment = design.get("enrollmentInfo")
        if isinstance(enrollment, dict):
            count_text = enrollment.get("count")
            if isinstance(count_text, str) and count_text.isdigit():
                enrollment_count = int(count_text)
            enrollment_type = _text(enrollment.get("type"), 20)
        phases = design.get("phases")
        if isinstance(phases, list) and len(phases) > 0:
            phase = _text(phases[0], 20)

    sponsor = ""
    sponsors = protocol.get("sponsorCollaboratorsModule")
    if isinstance(sponsors, dict):
        lead = sponsors.get("leadSponsor")
        if isinstance(lead, dict):
            sponsor = _text(lead.get("name"), 120)

    start_day = _structure(status_module, "startDateStruct")
    primary_completion = _structure(status_module, "primaryCompletionDateStruct")
    completion_day = _structure(status_module, "completionDateStruct")
    results_posted = _structure(status_module, "resultsFirstPostDateStruct")
    last_update = _structure(status_module, "lastUpdatePostDateStruct")

    has_results = 0
    if data.get("hasResults") is True:
        has_results = 1

    if overall == claimed_status:
        status_verdict = "CONFIRMED"
    else:
        status_verdict = "CONTRADICTED"

    if claimed_enrollment == 0:
        enrollment_verdict = "NOT_CLAIMED"
    elif enrollment_count < 0:
        enrollment_verdict = "NOT_RECORDED"
    elif enrollment_type == "ESTIMATED":
        if enrollment_count == claimed_enrollment:
            enrollment_verdict = "PLANNED_ONLY"
        else:
            enrollment_verdict = "CONTRADICTED"
    elif enrollment_count == claimed_enrollment:
        enrollment_verdict = "CONFIRMED"
    else:
        enrollment_verdict = "CONTRADICTED"

    completion_verdict = _completion_verdict(claimed_completion, completion_day)

    if claimed_results == 0:
        results_verdict = "NOT_CLAIMED"
    elif claimed_results == 1 and has_results == 1:
        results_verdict = "CONFIRMED"
    elif claimed_results == 2 and has_results == 0:
        results_verdict = "CONFIRMED"
    else:
        results_verdict = "CONTRADICTED"

    posting_gap_days = -1
    posting_gap_precision = ""
    posting_late = 0
    if has_results == 1 and results_posted != "" and completion_day != "":
        base = _first_day_of(completion_day)
        posting_gap_days = _day_ordinal(results_posted) - base
        if len(completion_day) == 10:
            posting_gap_precision = "DAY"
        else:
            posting_gap_precision = "MONTH"
        if posting_gap_days > POSTING_WINDOW_DAYS:
            posting_late = 1

    contradicted = 0
    unsettled = 0
    verdicts = (status_verdict, enrollment_verdict, completion_verdict, results_verdict)
    index = 0
    while index < len(verdicts):
        if verdicts[index] == "CONTRADICTED" or verdicts[index] == "DIFFERS":
            contradicted = 1
        if verdicts[index] == "MONTH_ONLY" or verdicts[index] == "PLANNED_ONLY" or verdicts[index] == "NOT_RECORDED":
            unsettled = 1
        index = index + 1
    if contradicted == 1:
        overall_verdict = "CONTRADICTED"
    elif unsettled == 1:
        overall_verdict = "PARTIAL"
    else:
        overall_verdict = "CONFIRMED"

    return {
        "nct_id": nct_id,
        "claim": {
            "status": claimed_status,
            "enrollment": claimed_enrollment,
            "completion_day": claimed_completion,
            "results": claimed_results,
        },
        "registry": {
            "overall_status": overall,
            "why_stopped": _text(status_module.get("whyStopped"), MAX_TEXT),
            "enrollment_count": enrollment_count,
            "enrollment_type": enrollment_type,
            "phase": phase,
            "sponsor": sponsor,
            "start_day": start_day,
            "primary_completion_day": primary_completion,
            "completion_day": completion_day,
            "has_results": has_results,
            "results_first_posted_day": results_posted,
            "last_update_day": last_update,
        },
        "verdicts": {
            "status": status_verdict,
            "enrollment": enrollment_verdict,
            "completion": completion_verdict,
            "results": results_verdict,
            "overall": overall_verdict,
        },
        "posting_gap_days": posting_gap_days,
        "posting_gap_precision": posting_gap_precision,
        "posting_late": posting_late,
    }


class TrialClaimWitness(gl.Contract):
    next_id: u256
    records: TreeMap[str, str]
    order: DynArray[str]

    def __init__(self):
        self.next_id = u256(1)

    @gl.public.write
    def record(
        self,
        nct_id: str,
        claimed_status: str,
        claimed_enrollment: u32,
        claimed_completion_day: str,
        claimed_results: u32,
    ) -> str:
        if not _is_nct(nct_id):
            raise gl.vm.UserError("nct_id must look like NCT00637806")
        if claimed_status not in STATUSES:
            raise gl.vm.UserError("claimed_status must be a status the registry uses")
        enrollment = int(claimed_enrollment)
        if enrollment > MAX_ENROLLMENT:
            raise gl.vm.UserError("claimed_enrollment is larger than this contract reads")
        completion = claimed_completion_day.strip()
        if completion != "" and not _is_day_or_month(completion):
            raise gl.vm.UserError("claimed_completion_day must be empty, a date or a month")
        results = int(claimed_results)
        if results < 0 or results > 2:
            raise gl.vm.UserError("claimed_results must be 0, 1 or 2")

        record_key = (
            nct_id + "|" + claimed_status + "|" + str(enrollment) + "|"
            + completion + "|" + str(results)
        )
        if self.records.get(record_key, "") != "":
            raise gl.vm.UserError("this trial claim is already recorded")

        url = ENDPOINT.replace("{nct}", nct_id)
        source = SOURCE_PREFIX + nct_id

        def leader_fn() -> str:
            response = gl.nondet.web.get(url)
            if response.status != 200:
                raise gl.vm.UserError("the registry answered by status " + str(response.status))
            body = response.body.decode("utf-8", "replace")

            summary = _claim(body, nct_id, claimed_status, enrollment, completion, results)
            summary["source"] = source

            return json.dumps(summary, sort_keys=True)

        def validator_fn(leaders_res) -> bool:
            if not isinstance(leaders_res, gl.vm.Return):
                return False
            try:
                proposed = json.loads(leaders_res.calldata)
                checked = json.loads(leader_fn())
            except Exception:
                return False
            if not isinstance(proposed, dict):
                return False
            return proposed == checked

        result = json.loads(gl.vm.run_nondet(leader_fn, validator_fn))

        record_id = str(int(self.next_id))
        record = {"id": record_id, "record_key": record_key, "claim": result}
        self.records[record_key] = json.dumps(record, sort_keys=True)
        self.order.append(record_key)
        self.next_id = u256(int(self.next_id) + 1)
        return record_id

    @gl.public.view
    def get_record(self, record_id: str) -> str:
        index = record_id.strip()
        if not index.isdigit():
            return "{}"
        position = int(index) - 1
        if position < 0 or position >= len(self.order):
            return "{}"
        return self.records.get(self.order[position], "{}")

    @gl.public.view
    def count(self) -> u32:
        return len(self.order)

    @gl.public.view
    def get_key(self, position: int) -> str:
        if position < 0 or position >= len(self.order):
            return ""
        return self.order[position]
