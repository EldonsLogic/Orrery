# Session log: opr-008-save-report

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-008

## Summary
A report drafted in the chat can be saved: the chat shows it in plain words, the person says yes, and the change path checks it again with that person's metric rights and hands it on like every other change (ADR-0154, Proposed).

## Files touched
- `services/operate/change/`: `propose_report`, the marked edit, `check_new_report`, the report check at preview and after the yes, plain-words preview lines, two refusal texts; `services/blueprint` now last on the import path.
- `services/operate/reports/`: `save.py` (the chat's change port and `wire_report_save`), `check_save`, `RPT-009` for filters, splits and schedules.
- `services/operate/router/`: a request to create, add, build or save a report is a change (R2, reason `report_object`).
- `services/operate/chat/service.py`: shows a preview's plain lines when it has them.
- `contracts/tool-api-error-catalog.json`: 0.5.0, one new entry; `contracts/README.md` and the pinned tests.
- Docs: ADR-0154, three clarifications in ADR-0112 owed since the #661 reviews, change-by-chat, intent-router, reports README, the OPR-008 row.

## Decisions
- ADR-0154 (Proposed) with two founder questions: who may save (Q1) and what the engine does with a report that has metrics only (Q2).
- OPR-042 and OPR-039 checked against main: both are built (#635, #661). Open there: Eldon's acceptance of ADR-0112, and one clause in `contracts/tool-api.md` section 7 (a catalog entry's own `retryable` wins), which goes with the next Tool API version.

## Checks
See the PR for the test runs.

## Tokens or cost
Unknown.

## Next step
OPR-008 stays `doing`. Left: the model call behind the drafter port; running a saved report from the chat; filters, splits and schedules; the adapter's answer to a report without an entity.
