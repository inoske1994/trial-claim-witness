# TrialClaimWitness

A GenLayer Intelligent Contract that checks a sponsor's public claim about a clinical trial against the registry that the sponsor itself maintains. A press release says the study completed with a certain number of patients and that the results are published. The registry record holds the same three facts, and it can disagree: the study can be terminated, the enrolment can still be a plan, the completion date can be recorded to the month only, and the results can arrive years after the trial ended.

The contract gives each part of the claim its own verdict and then one verdict for the whole. A part that cannot be settled is never turned into a pass. A count compared with an estimated plan is recorded as planned only, and a date claimed to the day against a month is recorded as month only.

## What it records

A `record` fixes a registry identifier and a claim in up to four parts:

```json
{
  "id": "1",
  "record_key": "NCT00637806|COMPLETED|4|2006-09|1",
  "claim": {
    "nct_id": "NCT00637806",
    "claim": {
      "status": "COMPLETED",
      "enrollment": 4,
      "completion_day": "2006-09",
      "results": 1
    },
    "registry": {
      "overall_status": "TERMINATED",
      "why_stopped": "Difficulty finding the required patient population",
      "enrollment_count": 4,
      "enrollment_type": "ACTUAL",
      "phase": "PHASE3",
      "sponsor": "Par Pharmaceutical, Inc.",
      "start_day": "2006-06",
      "primary_completion_day": "2006-09",
      "completion_day": "2006-09",
      "has_results": 1,
      "results_first_posted_day": "2016-05-02",
      "last_update_day": "2016-05-02"
    },
    "verdicts": {
      "status": "CONTRADICTED",
      "enrollment": "CONFIRMED",
      "completion": "CONFIRMED",
      "results": "CONFIRMED",
      "overall": "CONTRADICTED"
    },
    "posting_gap_days": 3531,
    "posting_gap_precision": "MONTH",
    "posting_late": 1,
    "source": "clinicaltrials.gov:v2:study:NCT00637806"
  }
}
```

The claim said the study completed. The registry says it was terminated for difficulty finding patients. Everything else in the claim was accurate, including the four participants and the posting of results, and the record keeps that distinction instead of collapsing it. The results were first posted 3531 days after the completion month, which is why the gap and the late flag are stored next to the verdicts.

| Method | Question it answers | Outcomes |
| --- | --- | --- |
| `record(nct_id, claimed_status, claimed_enrollment, claimed_completion_day, claimed_results)` | Does the registry record support this claim? | `CONFIRMED`, `PARTIAL` or `CONTRADICTED` overall |
| `get_record(record_id)` | What was stored for this record? | the JSON above, or `{}` |
| `count()` | How many records exist? | a number |
| `get_key(position)` | Which claim sits at this position? | a key such as `NCT00637806\|COMPLETED\|4\|2006-09\|1`, or an empty string |

## Why one verdict is not enough

A claim about a trial is really four claims stacked together, and they fail in different ways.

The status is the blunt one. A study registered as `TERMINATED` is not completed, whatever the announcement said, and the registry even records why. In the live record above the reason is a recruitment failure, which is exactly the fact a reader of the announcement would want and would not get from it.

The enrolment is the subtle one. A registry entry carries a count and a type, `ACTUAL` or `ESTIMATED`. An estimated count is a target written when the study opened, and comparing it with a claim that the trial enrolled that many people is not a check at all. The contract records `PLANNED_ONLY` in that case, and only a count marked `ACTUAL` can confirm or contradict a claim. Seven of twenty entries in a sample of the registry carried `ESTIMATED`, so this is not an edge case.

The completion date is the quiet one. Registry dates can be recorded to the month, as `2015-10`, when the sponsor never supplied a day. A claim that pins the day cannot be checked against that, and the contract says so with `MONTH_ONLY` rather than treating the tenth of the month as close enough. The reverse case is different: a claim made to the month against a full date is confirmed, because the registry value falls inside the month the claim named and there is nothing left unresolved.

The results are the slow one. Whether results exist is a yes or no answer, but when they were posted is a date, and the contract stores how many days passed between completion and the first posting. A window of 365 days is written into the contract as this contract's own reading of a common reporting expectation, not as a legal standard, and the number of days is stored so a reader who holds a different view can apply it.

The overall verdict follows a fixed precedence: any contradiction decides the whole record, then any unsettled part makes it partial, and only a claim where every part is confirmed is confirmed. That mirrors how a reader would use it. A claim that gets three things right and one thing wrong is not two thirds true.

## Consensus design

There is no language model in this contract. The only non deterministic step is one HTTP fetch, and everything after it is parsing, filtering and integer arithmetic.

`record` runs inside `gl.vm.run_nondet`. The leader fetches the registry record, reads the four claim parts against it and returns a JSON object. The validator fetches the same record itself, repeats the whole comparison and accepts only on full equality:

```python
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
```

Every field is inside that comparison: the identifier, the four claimed parts, every registry field kept, the four part verdicts, the overall verdict, the posting gap with its precision and its flag, and the source string. No field is decided by the leader alone.

The URL is built from the identifier and nothing else, so a leader cannot read a different study, and the reply is checked to be about the study that was asked for: if the returned `nctId` differs from the request, the call reverts. That guard matters because the registry answers a well formed but unknown identifier with status 404 and a plain text body, and a contract that parsed whatever came back would be one proxy mistake away from recording a verdict about the wrong trial.

Three guards stand in front of the parsing. The reply must parse as JSON, it must be an object, and it must hold a `protocolSection` with a `statusModule` that carries an `overallStatus`. Everything else in the record is optional, because the registry legitimately omits a completion date for a study that has not finished and omits an enrolment count for a study registered in a hurry. A missing field is recorded as missing, with its verdict, and not as a zero.

Dates are compared as text at the precision both sides offer, and the only place arithmetic happens is the posting gap. Full dates become day numbers counted from 1 January 1990, with no date library, and the two conversions were checked against Python's own `datetime` on 20,000 random dates. When the completion date is recorded to the month, the gap is measured from the first day of that month and the record says `MONTH` in `posting_gap_precision`, so nobody mistakes the number for a measurement to the day. A posting date before the completion date gives a negative gap and is stored as such instead of being clamped to zero.

Thirteen paths revert instead of writing: an identifier that is not `NCT` followed by eight digits, a claimed status that is not one of the nine statuses the registry uses, a claimed enrolment above a million, a claimed completion that is neither empty nor a date nor a month, a results code that is not 0, 1 or 2, a claim that is already recorded, a registry answering with an error status, a reply that is not readable JSON, a reply that is not an object, a reply with no protocol section, a reply about a different study, a reply with no status section, and a reply with no overall status.

## Live runs on Studionet

Chain `61999`, contract [`0x3183A47597d50f09203833443322c55E21f38b8a`](https://explorer-studio.genlayer.com/address/0x3183A47597d50f09203833443322c55E21f38b8a), deployer `0x264465Ee4bCe6E6ba6be6c976dE8CfccA2148B09`. Every call used 0 GEN in execution mode `Normal (Full Consensus)`.

| Step | Transaction | Consensus | Result |
| --- | --- | --- | --- |
| Deploy | [`0xe3f04555...544cb5d7e`](https://explorer-studio.genlayer.com/tx/0xe3f04555a14ccd51b549b38fde2cd6864d660da48dc5125c10f511d544cb5d7e) | Finalized, 3 of 5 agree, none against | contract created |
| `record` NCT00637806, claim completed with 4 patients and results posted | [`0xdbb0339f...3b8064ef`](https://explorer-studio.genlayer.com/tx/0xdbb0339f99235319dd02cfdf4109f9f92080d740068b087f996472dc3b8064ef) | Finalized, 3 of 5 agree, none against | status contradicted, `CONTRADICTED` overall |
| `record` NCT01933035, claim completed with 50 patients on 2015-10-15 | [`0x431240e2...222e903a`](https://explorer-studio.genlayer.com/tx/0x431240e204b96502d05c0595a7d9735e7c7a78ea73831285d1f324ab222e903a) | Finalized, 3 of 5 agree, none against | date recorded to the month, `PARTIAL` |
| `record` NCT03737344, claim completed with 25 patients on 2021-04-30 | [`0x66e91aa2...4b565eb6`](https://explorer-studio.genlayer.com/tx/0x66e91aa25d8103f350d96a22c138d3f5a7c7c78528e33037d13ce0444b565eb6) | Finalized, 3 of 5 agree, none against | every part agreed, `CONFIRMED` |

The first record is the one worth reading closely. The sponsor is Par Pharmaceutical, the study is a phase 3 registered in 2006, and the registry says it was terminated for difficulty finding patients after enrolling four. Everything a claim would normally say about it happened to be true except the status, and the verdict for the whole record follows the status.

The second record shows the opposite failure, the one that is nobody's fault. The study completed, the sponsor recorded 50 participants as an actual count, and no results were posted, all as claimed. The completion date is stored as `2015-10` with no day, so an exact day cannot be confirmed and the record is partial. A witness that answered `CONFIRMED` here would be claiming to know something the registry never recorded.

The third record is the clean case: completed, 25 participants as an actual count, completion on 30 April 2021, no results posted. Every part agreed, and the posting gap is empty because there is nothing to measure.

A fourth case sits in the tests rather than on the chain: a recruiting study with 24 participants recorded as an estimate. A claim of 24 against it yields `PLANNED_ONLY` and a partial record, because a plan is not an achievement.

## Deploy and call

1. In [Studio](https://studio.genlayer.com), paste `contracts/trial_claim_witness.py` and deploy with `Normal (Full Consensus)`.
2. Call `record` with `NCT00637806`, `COMPLETED`, `4`, `2006-09` and `1`. It returns `1` after roughly 15 to 45 seconds.
3. Call `record` with `NCT01933035`, `COMPLETED`, `50`, `2015-10-15` and `2` to see a month precision date make the record partial.
4. Call `record` with `NCT03737344`, `COMPLETED`, `25`, `2021-04-30` and `2` for a fully confirmed claim, then read `get_record("1")`, `count()` or `get_key(0)`.

| Argument | Rule |
| --- | --- |
| `nct_id` | `NCT` followed by eight digits, for example `NCT00637806` |
| `claimed_status` | One of the nine statuses the registry uses, such as `COMPLETED`, `TERMINATED`, `RECRUITING`, `WITHDRAWN` or `UNKNOWN` |
| `claimed_enrollment` | A whole number of participants, or `0` when the claim says nothing about enrolment |
| `claimed_completion_day` | Empty, a date such as `2021-04-30`, or a month such as `2015-10` |
| `claimed_results` | `0` for no claim, `1` for "results are posted", `2` for "results are not posted" |

The identifier and the four claim parts are fixed in the record key, so the same claim cannot be recorded twice. The same study with a different claim is a different record, which is deliberate: two people can make different claims about one trial, and both records should survive.

## Tests

```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest tests/direct -q
```

41 direct mode tests, all passing on the code that is deployed. They cover the full record field by field, a contradicted status, a contradicted enrolment, an estimated enrolment that matches and one that does not, an enrolment claim of zero, an enrolment the registry does not hold, an enrolment with no type, a completion claim on full dates, a completion claim in another month, a day claimed against a month, a month claimed against a day, two months in the same month, a completion the registry does not hold, all three results claims in both directions, a posting gap of exactly one year and of one year and a day, results posted before completion, a contradiction outranking an unsettled part, long registry text being cut, a date the registry cannot parse, a leap day, six malformed replies, an error status, all five argument rules, duplicate rejection, a second claim as a second record and the three views.

The suite was written before the contract was frozen and then used to attack it. Four deliberate changes were made to the deployed source and each one was caught: removing the estimated enrolment branch failed one test, widening the posting window by one day failed one, removing the month precision check failed two, and removing the guard that the reply is about the requested study failed one. The source was restored and its hash matched the deployed code again.

Direct mode replaces the host with captured bodies. It proves the parsing, the comparisons and the validator rule, not that five validators agree. The live table above is the evidence for the network side.

## What this does not prove

- The contract reads one registry. If that registry served a wrong record to every validator, the record would preserve the wrong comparison faithfully. A second registry, or the sponsor's protocol documents, would close that gap and is not implemented.
- The registry is a self reported source. Sponsors write their own entries, and a study that is completed in fact can sit as `UNKNOWN` for years because nobody updated it. A contradiction here is a contradiction with the registry, not with reality.
- An `ACTUAL` count is also self reported. It is the number the sponsor chose to record, and the contract treats it as the registry's statement rather than as an audited fact.
- The 365 day posting window is this contract's reading. Reporting expectations differ by jurisdiction and by whether a product was approved, and the contract is not a legal authority. The gap in days is stored so another reading can be applied without trusting this one.
- When the completion date is recorded to the month, the gap is measured from the first day of that month, which can overstate it by up to a month. The record says so in `posting_gap_precision`.
- Only four parts of a record are compared. Eligibility criteria, endpoints, phase, sponsor identity and outcome values are all stored or ignored but never checked against a claim.
- A registry record is a snapshot. Entries are updated, and a record written today describes the entry as it stood when the transaction ran. There is no recheck method.
- The identifier is the only key. A claim about a study that has been merged into another identifier, or withdrawn and re-registered under a new number, will not find its way here.
- Text fields are cut at a fixed length for storage, so a very long termination reason is stored truncated rather than in full.
- Host trust rests on TLS. The response is not signed and the contract checks no signature.

More detail, including what the consensus rule cannot catch, is in [docs/CONSENSUS.md](docs/CONSENSUS.md).

## Layout

```
contracts/trial_claim_witness.py   the contract, one file, only json imported
tests/direct/                      41 direct mode tests
docs/CONSENSUS.md                  consensus rule, threat table, and its limits
requirements-dev.txt               pinned test toolchain
```

## Data

One endpoint, read from `clinicaltrials.gov` at `/api/v2/studies/<nct_id>` with a `fields` parameter that asks for thirteen fields and nothing else. The reply is a JSON object with a `protocolSection`, and the parts the contract reads are `identificationModule.nctId`, `statusModule.overallStatus`, `statusModule.whyStopped`, the four `statusModule` date structures, `designModule.enrollmentInfo` with its `count` and `type`, `designModule.phases`, `sponsorCollaboratorsModule.leadSponsor.name`, and the top level `hasResults` flag.

Asking for those thirteen fields keeps replies between 455 and 590 bytes. Without the `fields` parameter the same record includes results tables and can be hundreds of kilobytes. The service is free to read, needs no key, and answered ten identical requests with the same bytes before the contract was written. An identifier that does not exist answers with status 404 and a plain text body, and an identifier in the wrong format answers with status 400.

MIT licensed.
