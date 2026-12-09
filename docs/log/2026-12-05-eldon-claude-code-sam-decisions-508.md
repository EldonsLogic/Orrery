# Session log: sam-decisions-508

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: PLT-039

## Summary
Applied the partner's 2026-12-05 hold on #508: merged main, set PLT-039 to blocked, opened Q-775 (does ADR-0076 item 18 cover fixture-only platform rows?). No code change; PR not merged.

## Files touched
- docs/open-questions.md: Q-775
- docs/PLAN.md: PLT-039 blocked, merge of main

## Decisions
- Partner hold on #508 (2026-12-05); question Q-775 open.

## Tokens or cost
Small.

## Next step
Answer Q-775, then PLT-039 can leave blocked.

## Addendum: fixes for Eldon's review of 2026-12-05 (head e8f578fd)
- Replay compares only (meter, units) and returns the stored period's result (month-boundary retry); clock high-water under a lock (threaded test); warning raised inside the atomic `apply` and stored with the request id; `MTR-050` from `record` documented as "retry with the same id".
- Audit port (`InMemoryMeterAudit`): every record and denial with tenant, subject, token id, request id, units, time, outcome; a failed write refuses (`MTR-050`).
- `remaining` on `MTR-022`, `isinstance` checks (non-Plan, non-dict allowances), request id pattern, the missing tests (62 metering tests).
- PLAN.md PLT-039: Part back to Platform, hold sentence into Item. The partner's hold (Q-775) stands; status stays blocked.
