import json

CONTRACT = "contracts/trial_claim_witness.py"
PATTERN = r".*clinicaltrials\.gov.*"


def study(
    nct="NCT00637806",
    status="TERMINATED",
    why="Difficulty finding the required patient population",
    count=4,
    enrollment_type="ACTUAL",
    start="2006-06",
    primary_completion="2006-09",
    completion="2006-09",
    has_results=True,
    posted="2016-05-02",
    phase="PHASE3",
    sponsor="Par Pharmaceutical, Inc.",
    update="2016-05-02",
):
    status_module = {"overallStatus": status, "whyStopped": why}
    if start is not None:
        status_module["startDateStruct"] = {"date": start}
    if primary_completion is not None:
        status_module["primaryCompletionDateStruct"] = {"date": primary_completion}
    if completion is not None:
        status_module["completionDateStruct"] = {"date": completion}
    if posted is not None:
        status_module["resultsFirstPostDateStruct"] = {"date": posted}
    if update is not None:
        status_module["lastUpdatePostDateStruct"] = {"date": update}

    design = {}
    if count is not None:
        design["enrollmentInfo"] = {"count": count}
        if enrollment_type is not None:
            design["enrollmentInfo"]["type"] = enrollment_type
    if phase is not None:
        design["phases"] = [phase]

    return json.dumps(
        {
            "protocolSection": {
                "identificationModule": {"nctId": nct},
                "statusModule": status_module,
                "sponsorCollaboratorsModule": {"leadSponsor": {"name": sponsor}},
                "designModule": design,
            },
            "hasResults": has_results,
        }
    )


def install(direct_vm, body, status=200):
    direct_vm.clear_mocks()
    direct_vm.mock_web(PATTERN, {"method": "GET", "status": status, "body": body})


def ask(
    direct_vm,
    direct_deploy,
    body,
    nct="NCT00637806",
    claimed_status="TERMINATED",
    enrollment=4,
    completion="2006-09",
    results=1,
):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, body)
    return contract, contract.record(nct, claimed_status, enrollment, completion, results)


def test_records_the_whole_claim(direct_vm, direct_deploy):
    contract, record_id = ask(direct_vm, direct_deploy, study())
    assert record_id == "1"
    stored = json.loads(contract.get_record("1"))
    assert stored["record_key"] == "NCT00637806|TERMINATED|4|2006-09|1"

    entry = stored["claim"]
    assert entry["nct_id"] == "NCT00637806"
    assert entry["claim"] == {
        "status": "TERMINATED",
        "enrollment": 4,
        "completion_day": "2006-09",
        "results": 1,
    }
    registry = entry["registry"]
    assert registry["overall_status"] == "TERMINATED"
    assert registry["why_stopped"] == "Difficulty finding the required patient population"
    assert registry["enrollment_count"] == 4
    assert registry["enrollment_type"] == "ACTUAL"
    assert registry["phase"] == "PHASE3"
    assert registry["sponsor"] == "Par Pharmaceutical, Inc."
    assert registry["start_day"] == "2006-06"
    assert registry["primary_completion_day"] == "2006-09"
    assert registry["completion_day"] == "2006-09"
    assert registry["has_results"] == 1
    assert registry["results_first_posted_day"] == "2016-05-02"
    assert registry["last_update_day"] == "2016-05-02"
    assert entry["verdicts"] == {
        "status": "CONFIRMED",
        "enrollment": "CONFIRMED",
        "completion": "CONFIRMED",
        "results": "CONFIRMED",
        "overall": "CONFIRMED",
    }
    assert entry["posting_gap_days"] == 3531
    assert entry["posting_gap_precision"] == "MONTH"
    assert entry["posting_late"] == 1
    assert entry["source"] == "clinicaltrials.gov:v2:study:NCT00637806"


def test_a_status_claim_can_be_contradicted(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study(), claimed_status="COMPLETED")
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["status"] == "CONTRADICTED"
    assert entry["verdicts"]["overall"] == "CONTRADICTED"


def test_an_enrollment_claim_can_be_contradicted(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study(), enrollment=40)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["enrollment"] == "CONTRADICTED"
    assert entry["verdicts"]["overall"] == "CONTRADICTED"


def test_an_estimated_enrollment_is_planned_only(direct_vm, direct_deploy):
    body = study(status="RECRUITING", count=24, enrollment_type="ESTIMATED", completion="2028-07-31", posted=None, has_results=False)
    contract, _ = ask(
        direct_vm, direct_deploy, body, claimed_status="RECRUITING", enrollment=24, completion="", results=2
    )
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["enrollment"] == "PLANNED_ONLY"
    assert entry["verdicts"]["completion"] == "NOT_CLAIMED"
    assert entry["verdicts"]["overall"] == "PARTIAL"


def test_an_estimated_enrollment_that_differs_is_contradicted(direct_vm, direct_deploy):
    body = study(status="RECRUITING", count=24, enrollment_type="ESTIMATED", has_results=False, posted=None)
    contract, _ = ask(
        direct_vm, direct_deploy, body, claimed_status="RECRUITING", enrollment=30, completion="", results=0
    )
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["enrollment"] == "CONTRADICTED"


def test_enrollment_without_a_type_is_compared(direct_vm, direct_deploy):
    body = study(enrollment_type=None)
    contract, _ = ask(direct_vm, direct_deploy, body)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["registry"]["enrollment_type"] == ""
    assert entry["verdicts"]["enrollment"] == "CONFIRMED"


def test_enrollment_that_is_not_claimed(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study(), enrollment=0)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["enrollment"] == "NOT_CLAIMED"
    assert entry["verdicts"]["overall"] == "CONFIRMED"


def test_enrollment_that_the_registry_does_not_hold(direct_vm, direct_deploy):
    body = study(count=None)
    contract, _ = ask(direct_vm, direct_deploy, body)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["registry"]["enrollment_count"] == -1
    assert entry["verdicts"]["enrollment"] == "NOT_RECORDED"
    assert entry["verdicts"]["overall"] == "PARTIAL"


def test_a_completion_claim_on_full_dates(direct_vm, direct_deploy):
    body = study(completion="2021-04-30", posted=None, has_results=False)
    contract, _ = ask(
        direct_vm, direct_deploy, body, claimed_status="TERMINATED", enrollment=4, completion="2021-04-30", results=2
    )
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["completion"] == "CONFIRMED"


def test_a_completion_claim_in_another_month_differs(direct_vm, direct_deploy):
    body = study(completion="2021-04-30", posted=None, has_results=False)
    contract, _ = ask(
        direct_vm, direct_deploy, body, claimed_status="TERMINATED", enrollment=4, completion="2021-05-30", results=2
    )
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["completion"] == "DIFFERS"
    assert entry["verdicts"]["overall"] == "CONTRADICTED"


def test_a_day_claimed_against_a_month_is_month_only(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study(), completion="2006-09-15")
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["completion"] == "MONTH_ONLY"
    assert entry["verdicts"]["overall"] == "PARTIAL"


def test_a_month_claimed_against_a_day_confirms(direct_vm, direct_deploy):
    body = study(completion="2021-04-30", posted=None, has_results=False)
    contract, _ = ask(
        direct_vm, direct_deploy, body, claimed_status="TERMINATED", enrollment=4, completion="2021-04", results=2
    )
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["completion"] == "CONFIRMED"
    assert entry["verdicts"]["overall"] == "CONFIRMED"


def test_two_months_in_the_same_month_confirm(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study(), completion="2006-09")
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["completion"] == "CONFIRMED"


def test_a_completion_the_registry_does_not_hold(direct_vm, direct_deploy):
    body = study(completion=None, posted=None, has_results=False)
    contract, _ = ask(direct_vm, direct_deploy, body, results=2)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["registry"]["completion_day"] == ""
    assert entry["verdicts"]["completion"] == "NOT_RECORDED"
    assert entry["verdicts"]["overall"] == "PARTIAL"


def test_a_results_claim_of_posted_that_is_true(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study(), results=1)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["results"] == "CONFIRMED"


def test_a_results_claim_of_posted_that_is_false(direct_vm, direct_deploy):
    body = study(has_results=False, posted=None)
    contract, _ = ask(direct_vm, direct_deploy, body, results=1)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["results"] == "CONTRADICTED"
    assert entry["verdicts"]["overall"] == "CONTRADICTED"
    assert entry["posting_gap_days"] == -1
    assert entry["posting_gap_precision"] == ""


def test_a_results_claim_of_missing_that_is_true(direct_vm, direct_deploy):
    body = study(has_results=False, posted=None)
    contract, _ = ask(direct_vm, direct_deploy, body, results=2)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["results"] == "CONFIRMED"


def test_a_results_claim_of_missing_that_is_false(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study(), results=2)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["results"] == "CONTRADICTED"


def test_results_that_are_not_claimed(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study(), results=0)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["results"] == "NOT_CLAIMED"


def test_a_posting_gap_of_exactly_one_year_is_on_time(direct_vm, direct_deploy):
    body = study(completion="2020-01-01", posted="2020-12-31")
    contract, _ = ask(
        direct_vm, direct_deploy, body, claimed_status="TERMINATED", enrollment=4, completion="2020-01-01", results=1
    )
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["posting_gap_days"] == 365
    assert entry["posting_gap_precision"] == "DAY"
    assert entry["posting_late"] == 0


def test_a_posting_gap_past_one_year_is_late(direct_vm, direct_deploy):
    body = study(completion="2020-01-01", posted="2021-01-01")
    contract, _ = ask(
        direct_vm, direct_deploy, body, claimed_status="TERMINATED", enrollment=4, completion="2020-01-01", results=1
    )
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["posting_gap_days"] == 366
    assert entry["posting_late"] == 1


def test_results_posted_before_completion_give_a_negative_gap(direct_vm, direct_deploy):
    body = study(completion="2021-04-30", posted="2021-03-01")
    contract, _ = ask(
        direct_vm, direct_deploy, body, claimed_status="TERMINATED", enrollment=4, completion="2021-04-30", results=1
    )
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["posting_gap_days"] < 0
    assert entry["posting_late"] == 0


def test_a_contradiction_outranks_an_unsettled_part(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study(), claimed_status="COMPLETED", completion="2006-09-15")
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["status"] == "CONTRADICTED"
    assert entry["verdicts"]["completion"] == "MONTH_ONLY"
    assert entry["verdicts"]["overall"] == "CONTRADICTED"


def test_long_registry_text_is_cut(direct_vm, direct_deploy):
    body = study(why="y" * 400, sponsor="z" * 400)
    contract, _ = ask(direct_vm, direct_deploy, body)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert len(entry["registry"]["why_stopped"]) == 160
    assert len(entry["registry"]["sponsor"]) == 120


def test_a_date_the_registry_cannot_parse_is_not_recorded(direct_vm, direct_deploy):
    body = study(completion="unknown-date", posted=None, has_results=False)
    contract, _ = ask(direct_vm, direct_deploy, body, results=2)
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["registry"]["completion_day"] == ""
    assert entry["verdicts"]["completion"] == "NOT_RECORDED"


def test_a_leap_day_completion_is_a_date(direct_vm, direct_deploy):
    body = study(completion="2024-02-29", posted=None, has_results=False)
    contract, _ = ask(
        direct_vm, direct_deploy, body, claimed_status="TERMINATED", enrollment=4, completion="2024-02-29", results=2
    )
    entry = json.loads(contract.get_record("1"))["claim"]
    assert entry["verdicts"]["completion"] == "CONFIRMED"


def test_a_reply_that_is_not_json_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, "NCT number NCT00637806 not found")
    with direct_vm.expect_revert("not readable json"):
        contract.record("NCT00637806", "TERMINATED", 4, "2006-09", 1)


def test_a_reply_that_is_not_an_object_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, "[]")
    with direct_vm.expect_revert("not an object"):
        contract.record("NCT00637806", "TERMINATED", 4, "2006-09", 1)


def test_a_reply_without_a_protocol_section_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, '{"hasResults": false}')
    with direct_vm.expect_revert("no protocol section"):
        contract.record("NCT00637806", "TERMINATED", 4, "2006-09", 1)


def test_a_reply_without_a_status_section_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, json.dumps({"protocolSection": {"identificationModule": {"nctId": "NCT00637806"}}}))
    with direct_vm.expect_revert("no status section"):
        contract.record("NCT00637806", "TERMINATED", 4, "2006-09", 1)


def test_a_reply_without_an_overall_status_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, json.dumps({"protocolSection": {"identificationModule": {"nctId": "NCT00637806"}, "statusModule": {}}}))
    with direct_vm.expect_revert("no overall status"):
        contract.record("NCT00637806", "TERMINATED", 4, "2006-09", 1)


def test_a_reply_about_another_study_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, study(nct="NCT03737344"))
    with direct_vm.expect_revert("different study"):
        contract.record("NCT00637806", "TERMINATED", 4, "2006-09", 1)


def test_an_error_status_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, "NCT number NCT00637806 not found", status=404)
    with direct_vm.expect_revert("answered by status"):
        contract.record("NCT00637806", "TERMINATED", 4, "2006-09", 1)


def test_the_identifier_is_checked(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, study())
    with direct_vm.expect_revert("nct_id must look like"):
        contract.record("NCT637806", "TERMINATED", 4, "2006-09", 1)
    with direct_vm.expect_revert("nct_id must look like"):
        contract.record("nct00637806", "TERMINATED", 4, "2006-09", 1)
    with direct_vm.expect_revert("nct_id must look like"):
        contract.record("NCT0063780X", "TERMINATED", 4, "2006-09", 1)


def test_the_claimed_status_is_checked(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, study())
    with direct_vm.expect_revert("status the registry uses"):
        contract.record("NCT00637806", "FINISHED", 4, "2006-09", 1)
    with direct_vm.expect_revert("status the registry uses"):
        contract.record("NCT00637806", "completed", 4, "2006-09", 1)


def test_the_claimed_enrollment_is_bounded(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, study())
    with direct_vm.expect_revert("larger than this contract reads"):
        contract.record("NCT00637806", "TERMINATED", 1000001, "2006-09", 1)


def test_the_claimed_completion_is_checked(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, study())
    for bad in ("2021-13", "2021-02-30", "2021", "30-04-2021"):
        with direct_vm.expect_revert("must be empty, a date or a month"):
            contract.record("NCT00637806", "TERMINATED", 4, bad, 1)


def test_the_claimed_results_code_is_checked(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, study())
    with direct_vm.expect_revert("must be 0, 1 or 2"):
        contract.record("NCT00637806", "TERMINATED", 4, "2006-09", 3)


def test_the_same_claim_twice_is_rejected(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study())
    with direct_vm.expect_revert("already recorded"):
        contract.record("NCT00637806", "TERMINATED", 4, "2006-09", 1)


def test_a_second_claim_on_the_same_study_is_a_second_record(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study())
    contract.record("NCT00637806", "COMPLETED", 4, "2006-09", 1)
    first = json.loads(contract.get_record("1"))["claim"]
    second = json.loads(contract.get_record("2"))["claim"]
    assert first["verdicts"]["status"] == "CONFIRMED"
    assert second["verdicts"]["status"] == "CONTRADICTED"
    assert contract.count() == 2


def test_the_views_report_the_stored_order(direct_vm, direct_deploy):
    contract, _ = ask(direct_vm, direct_deploy, study())
    assert contract.count() == 1
    assert contract.get_key(0) == "NCT00637806|TERMINATED|4|2006-09|1"
    assert contract.get_key(1) == ""
    assert contract.get_key(-1) == ""
    assert contract.get_record("2") == "{}"
    assert contract.get_record("first") == "{}"
