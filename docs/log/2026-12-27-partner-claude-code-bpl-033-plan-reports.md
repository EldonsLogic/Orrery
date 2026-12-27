# Session log: bpl-033-plan-reports

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Slice B of the rest of BPL-033: Q-960 option 1 ("stop and say so") on the plan path. A report a person changed, switched off or deleted since our last write is refused before anything is written, at plan, at readiness, before the step's write and again under the report engine's locks. Built on slice A.

## Files touched
- `adapter/frappe_backend.py`: one check (`_report_write_refusal`) that reuses the direct door's compare (`report_differs_from_last_write`); `report.disable` and the enable of a no-entity report now go through locks, an intent and their own deployment row (`_switch_report`); readiness asks the check before step 1.
- `adapter/engine.py`: the plan asks the same check (`inspect_report_plan`).
- `adapter/simulated_frappe.py` (test double, outside the brief's list): answers the two audit reads the shared compare sends.
- `adapter/README.md`: the "overwritten" sentence and the "only ours" paragraph.
- Tests: new `test_bpl_033_plan_hand_changed_report.py` (9 tests, two of them a save landing under the locks); bench `test_24`; minimum 32 to 33. Two existing expectations changed: `test_bpl_033_nothing_ignored.py` (a failed read now stops at readiness: `failed_clean`, was `compensated`) and bench `test_11` (a hand-made report is now refused at plan, was refused at the write and compensated).

## Decisions
- On the wire the refusal is `protected_subject`: the contract's plan reason codes are a closed list. `report_changed` and `report_unverifiable` go to the internal log with the report id.
- Stricter readings where Q-960 and ADR-0161 are silent: a hand switch-off, a hand delete and a report of ours with no stamp are refused. The legacy enable (#917) is compared as the report stood before it was switched off.
- Not built: Q-960's second half (name what changed; the owner chooses to put ours back).

## Evidence
- Offline: touched suites green (913 tests); every new test red with its change taken out (seven mutations). test_24's second half run on the simulated engine: green.
- Local bench, two runs (project of my own, torn down after; the brief's limit). Run 1: 31 of 33. Run 2: 32 of 33 OK, including the new `test_11`; `test_24` passed its plan-block half on the real engine and failed in the fixture (the roles' home views named the report). Fixed in the test, not re-run: the CI bench job is the proof.

## Tokens or cost
Unknown. Advisor calls: 2. Next step: slice C (Q-961).
