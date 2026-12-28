# Session log: opr-008-booking-date

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-008

## Summary
A figure counts an invoice, a credit note or a payment on its booking date, the date the ledger uses, and never at the moment of entry (ADR-0172, Proposed). Without that date there is no figure.

## Files touched
- `services/operate/metrics/`: the window is made of days and is compared with `posting_date`; the reading of `occurred_at` is gone.
- `services/blueprint/events/`: optional `posting_date` on `document.issued`; the guard for financial data lets exactly this date through.
- `services/operate/reports/period.py`, `run.py`: the sentence beside a figure names the booking dates and the rule.
- `services/operate/readroutes/wire.py`: the watermark key label is `v2`.
- `services/studio/demo_reports.py` and the test fixtures carry the date.
- `contracts/events.md` 0.8.0, the semantic layer, Q-670, ADR-0168 and ADR-0172, the OPR-008 row.
- `services/operate/runtime/loop.py`, `web/app/src/chat/`: one line per answer (Low 2 of the review of #1096).
- `services/operate/reports/run.py`, `contracts/tool-api-error-catalog.json` 0.8.0: a missing report has its own sentence, `RPT-016` (Low 1 of the same review).

## Decisions
- ADR-0172 (Proposed). ADR-0169 to 0171 were already used by open PRs, so the "ADR-0169" named as next step in the log of the filters is this record.

## Found on the way
- The guard of the event stream took every date in financial data for a phone number, so the new field would have been refused. The exception is as narrow as it can be; a birth date is still refused.
- The chat's privacy mask takes a date right before a full stop for a number (`[pd:number]`). The sentence avoids it; the mask itself is not changed here.
- No event tells a figure that an invoice was cancelled. Added to Q-670 as a condition before figures on real records.

## Checks
Tests were written before the code. Each rule was broken once in a scratch copy. Results are in the PR.

## Tokens or cost
Unknown.

## Next step
Reviews of the three PRs of this row (#1096, #1101 and this one).

## After the review of #1102
- The Event stream is 0.10.0, not 0.8.0 as written above: 0.8.0 is #1097 and 0.9.0 is #1098.
- A cancelled document needs the writer and the metric layer. Both sides are now in ADR-0172, Q-670 and the OPR-047 row. The metric side was not built here: it touches four metrics and payments, the engine's event for a cancelled invoice carries neither an amount nor a date, and what a cancelled document does to the number of invoices is not decided.
- A refused try is settled only by the same question, at most with the month or the day that was left out. A new filter settles nothing, so a refused figure of the whole company stays named (ADR-0168 item 7).

## After the review of #1102 from the partner's side (same day)
- The filter branch came in with its second round, and `main` (50e821d5) with it. In the chat a report with a figure the person may not read is answered with `RPT-016`, like one that does not exist.
- M1: `posting_date` is required on `document.issued` and has to be a real day of 2000 to 2099 in every data class and schema version (`evstream/validate.py`). This replaces "optional" above: nothing repairs an undated document later.
- M2: "A cancelled document is not taken off yet." stands beside every figure of `report.run` and `metric.query` (`metrics/words.py`, `NOT_OFF`), with a test that a `*.cancelled` event changes no figure.
- M3: stays in the OPR-047 row; the row now asks for a text that names the kind of document and what it lacks.
- L1: a test for the first day after a period. L2: the exception of the guard is for `document.issued` only. L3: an example of the event and a paragraph in `events.md`. L5: Q-670 says that receivables are too high, not refused, without `payment.created`.
- The answers of the partner's side on Q-670 stand in the question as facts of their review.
