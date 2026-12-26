# Consensus

This document explains what validators check, why the rule is shaped this way, and what it cannot catch.

## One rule, on every write

The contract has a single write method. `record` fetches one registry entry, compares four parts of a claim against it and stores the registry fields, the four part verdicts, the overall verdict and the posting gap. The leader returns a JSON object. The validator fetches the same entry itself, repeats the whole comparison, and compares:

```python
return proposed == checked
```

That equality covers the identifier, the four claimed parts, every registry field kept, the four part verdicts with the overall verdict, the posting gap in days with its precision marker and its late flag, and the source string. No field is decided by the leader alone, and nothing is merged across nodes. State is written only after `run_nondet` returns, so a disagreement leaves no record behind.

The caller supplies the identifier and the claim, all validated before the non deterministic block runs. The URL is built from the identifier only, so a leader has no lever to read a different study, and the reply is checked to be about the study that was asked for.

## One fetch, and the reply must be about the right study

Only one document is read, and the validator re-reads it and redoes every comparison, so it does not check the leader's verdicts, it recomputes them.

The guard that the returned identifier matches the request is not decoration. The registry answers a well formed but unknown identifier with status 404 and a plain text body, and it answers a malformed identifier with status 400. A proxy or a misconfigured host that returned a different valid record would otherwise produce a complete, plausible, internally consistent verdict about the wrong trial, and every node would agree with it. Consensus cannot detect that, so the contract refuses it before parsing anything further.

Three further guards stand in front of the parsing: the reply must be readable JSON, it must be an object, and it must hold a `protocolSection` with a `statusModule` carrying an `overallStatus`. Everything past that is optional, and that asymmetry is deliberate. Registries legitimately omit a completion date for a study that is still running and omit an enrolment count for an entry that was filed quickly. A missing field must become a verdict of its own rather than a parse failure, because a parse failure would make the most common real case unwriteable.

## Four parts, and a verdict that refuses to guess

The comparison itself is where the design lives. Each part has its own set of outcomes, and only one of them is a pass.

The status is compared as text against the fixed list of statuses the registry uses. Equal or not equal, and the caller cannot invent a status the registry would never return.

The enrolment is compared only when the registry marks the count as `ACTUAL`. When it is marked `ESTIMATED`, an equal count yields `PLANNED_ONLY` and a different count yields `CONTRADICTED`. The distinction matters: an estimated count is a target written when the study opened, so a claim that the trial enrolled that many people is being checked against a plan. Reporting that as a confirmation would be the single most misleading thing this contract could do, which is why it has its own verdict rather than a comment in the record.

The completion date is compared at the precision both sides offer. Months are compared as months. If the claim names a day and the registry holds only a month, the outcome is `MONTH_ONLY`. If the claim names a month and the registry holds a full date inside that month, the outcome is `CONFIRMED`, because the claim is satisfied and nothing remains open. Treating those two cases the same way would either inflate the first or deflate the second.

The results flag is a yes or no question, so `hasResults` is compared with a claim of posted, not posted, or no claim at all. A claim and a record that disagree give `CONTRADICTED`.

The overall verdict follows a fixed precedence: any `CONTRADICTED` or `DIFFERS` decides the whole record as `CONTRADICTED`; otherwise any `MONTH_ONLY`, `PLANNED_ONLY` or `NOT_RECORDED` makes it `PARTIAL`; otherwise it is `CONFIRMED`. The precedence is written once, in the contract, and it is not a caller input. A claim that gets three parts right and one wrong is not two thirds true, and a claim that cannot be settled is not true either.

## Dates, and the one place arithmetic happens

Dates are compared as text whenever text is enough, and converted to day numbers only for the posting gap. Day numbers are counted from 1 January 1990 with no date library, and the two conversions were checked against Python's own `datetime` on 20,000 random dates before the contract was written.

When the completion date is recorded to the month, the gap is measured from the first day of that month and the record carries `MONTH` in `posting_gap_precision`. The live record for a study completed in September 2006 with results posted in May 2016 shows 3531 days and says `MONTH`, so the number is a floor on the real interval rather than a measurement.

A posting date before the completion date produces a negative gap. It is stored as negative rather than clamped, because a negative gap is a fact about the record and clamping it would hide a data problem behind a plausible zero.

The 365 day window is a constant in the contract and it is this contract's reading of a common reporting expectation, not a legal standard, not advice and not a claim about any jurisdiction. The verdict does not depend on it: `posting_late` is a stored flag next to the gap, so a reader who holds a different expectation can recompute it from the same record without trusting this reading.

## Determinism boundaries

| Value | Deterministic | Under consensus |
| --- | --- | --- |
| the response | no | yes, through equality of every derived field |
| the request URL | yes, built from the identifier | yes |
| the registry fields kept | yes, fixed field list and fixed cuts | yes, all of them are compared |
| the four part verdicts | yes, fixed rules per part | yes |
| the overall verdict | yes, fixed precedence | yes |
| `posting_gap_days` and its precision | yes, integer day numbers and a documented base | yes |
| `posting_late` | yes, one constant | yes |
| caller inputs | yes, validated before any fetch | yes, all five are in the record key |

## What this rule stops

| Attempted by a leader | Stopped by |
| --- | --- |
| Confirm a status the registry contradicts | the status is recomputed from the same reply |
| Confirm an enrolment against an estimate | the estimate branch is in the shared code and its verdict is compared |
| Confirm a day the registry never recorded | the precision rule is shared and its verdict is compared |
| Report the results flag backwards | the flag and its verdict are both compared |
| Swap the study | the reply must carry the requested identifier, and it is stored |
| Adjust the posting gap to look on time | the gap, its precision and its flag are all compared |
| Choose a lenient reading of the window | the window is a constant and the gap in days is stored |
| Report a plausible verdict for an unfetchable record | a missing section or a bad status reverts the call |
| Return a record from an earlier call | every field is recomputed from a fresh fetch |
| Write anything when validators disagree | state is written only after `run_nondet` returns |

## What it cannot catch

One registry is trusted. Every node reads the same source, so a wrong entry served consistently would be preserved faithfully. Consensus here means agreement on what the registry said, not agreement on what happened in the clinic.

The registry is self reported. Sponsors write their own entries and update them at their own pace, so a record can lag reality for years: studies that finished in fact sit as `UNKNOWN` because nobody filed an update, and dates that were once estimated become actual without any marker of the change. A contradiction in this contract is a contradiction with the registry, which is a useful fact but not the same fact as a contradiction with the world.

`ACTUAL` is a label the sponsor chose. The contract treats an actual count as the registry's statement and cannot audit it. An inflated actual count would be confirmed here.

The start and primary completion dates are stored and never compared. They were left out of the claim because a claim rarely pins them, and adding them would have widened the interface without adding a verdict anyone uses.

The window is a reading, not a rule of law, and the precision marker can be off by up to a month when the completion date is month only. Both are visible in the stored record rather than hidden in the code.

Only four parts of an entry are compared. Phase, sponsor, conditions, eligibility and outcome values are read or ignored but never checked, so a claim about those is outside what this contract can witness.

A record is a snapshot of one entry at one moment. There is no recheck method, so a later correction to the registry does not move an existing record, and no record says which revision it saw.

Text fields are cut at fixed lengths, so a long termination reason is stored truncated. The cut lengths are constants, which keeps them deterministic, at the cost of completeness.

Host trust rests on TLS. The response is not signed and no signature is checked. The source string records which identifier was read, not that a particular server answered.

## Why exact equality and not a tolerance

Every stored value is a string, a small integer or a count of days, and both nodes derive them from the same reply with the same rules. There is no float anywhere, no rounding in the comparison, and no measurement with an error bar.

The temptation here would be a tolerance on dates, treating a day or two as close enough. That would be worse than useless: the whole point of the month precision rule is that a day the registry never recorded cannot be confirmed at all, and a tolerance would quietly confirm it. The one place where a legitimate difference could arise is a sponsor updating the entry between two validators' fetches, and that ends in a disagreement and a retry rather than in a compromise verdict.
