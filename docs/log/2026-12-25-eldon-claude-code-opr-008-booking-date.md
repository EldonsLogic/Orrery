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
- `services/operate/reports/run.py`, `contracts/tool-api-error-catalog.json` 0.8.0: a missing report has its own sentence, `RPT-013` (Low 1 of the same review).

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
