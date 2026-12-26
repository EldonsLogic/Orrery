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
- ADR-0154 (Proposed) with two founder questions: who may save (Q1) and what the engine does with a report that has metrics only (Q2). Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through these points one by one and can still change it. Q2 also waits for the partner (asked on #924).
- After the review of e7b4eaf1 (Claude Sonnet 5.6, RULES 42 passed, 3 Medium, 3 Low): the router wants the report to be the thing that is made, Arabic spellings covered, the name rules hold on a rename, 100 reports per company, report or dashboard in the preview, the row names the host wiring.
- OPR-042 and OPR-039 checked against main: both are built (#635, #661). Open there: Eldon's acceptance of ADR-0112, and one clause in `contracts/tool-api.md` section 7 (a catalog entry's own `retryable` wins), which goes with the next Tool API version.
- Saving is a switch, off by default: the partner's side answered on #1012 that the real adapter refuses a report of figures only at plan. Nobody is offered a save that could only fail after the yes.
- After the re-check of 7b759303 (Claude Sonnet 5.6, RULES 42 passed, three Lows): a second order after `/change` is asked back, the switch answers before the role, and the report list tells the reader when it is cut (route contract 0.2.0, an optional `more`).
- After the last check of 8a678c7e8 (same model, one Medium, one Low): the live page passed the list call on without its argument, so the line about the cut never showed there; it does now, tested through the page in both languages. The schema and the vectors name contract version 0.2.0 like the text, with a test.
- After the partner side's review of 1ff2cb04 (Claude Sonnet 5.5, RULES 42 passed, 3 Medium, 8 Low; 2026-12-25), `main` is taken in and:
  - M1: everything behind a sentence break, a line break or a connector has to describe the report, else the person is asked, in both languages; the preview ends with "Only this report is saved. Anything else in your message is not done."
  - M2, L3: names are compared without any control or format character and with Persian spellings folded; a new name is written in Latin or Arabic letters.
  - M3: the change service refuses a report request that did not come through the report port.
  - L1 a coded refusal for a report of another shape; L2 a vector for the cut list; L4 "Save the report" asks which one; L6 the mark is kept in a stored edit; L7 a test for "show" and "give" after `/change`; L8 the two sentences send the person to support, because no screen removes a report.
  - L5: the added words in items 1, 2 and 4 of ADR-0112 are out of this PR. They belong to the change that records the answer on ADR-0112.

## Checks
The new tests were run against the code before the review fixes (red) and after them. Each guard was broken once in a scratch copy to see its test turn red. Results are in the PR.

## Tokens or cost
Unknown.

## Next step
OPR-008 stays `doing`. Left: a host that builds the chat with this port and a real change port; the model call behind the drafter port; running a saved report from the chat; filters, splits and schedules; the adapter's answer to a report without an entity.
