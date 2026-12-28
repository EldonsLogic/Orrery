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

## Fix round 1 of 2 (#1115 review, coordinator 334)
Builder Claude Opus 5.5, high effort; no git writes, posts or subagents. Advisor calls: 2.
- M1, M3: a report switch whose write raised is closed `FAILED_CLEAN` with no hold when a fresh read shows our value is not there; otherwise, or when its final row fails, the row is held with what we meant to write (`hold_failed_finalization`). While held, a plan that finds exactly that write logs `report_unfinished` (still refused). Runbook entry for a held report switch, with the way out tested.
- M2: `report.disable` of a report that is gone writes nothing and applies; a later failure undoes it on the record alone (gone before the step and still gone at the undo); a new report under that id, and the rollback of such a plan, stay refused. README and runbook name the way out that works today (delete by hand, remove from the Blueprint, new id), proven in a test.
- M4, M5: the legacy enable and the legacy fix in place ask one check (`_legacy_refusal`): the old code's row, no Custom Role reader, our last write where stamped; unstamped content is verified by that compare and never stamped. #917 Change 1 covers the switch-off alone.
- M6: a named test per guard; 17 mutations all red. `audit_reads_only` removed: the adapter's constructor already sends the CREATE (as every field plan read does), so it never held. `dep.wrote` removed from the switch: every error after the write is classed explicitly.
- L1 docs fixed; L2 two apply-level tests back; L3, L4 left (fail closed on the next plan; needs a contract code).
- Offline: BPL-033 and BPL-027 529 passed, 33 skipped (bench); neighbour suites 401 passed. Bench test_24 extended (failed UPDATE: compensated, `FAILED_CLEAN`, no hold): not run yet; CI's bench job will be its first run.

## Fix round 2 of 2 (#1115 fix-check, coordinator 336)
Builder Claude Opus 5.5, high effort; no git writes, posts or subagents. Advisor calls: 2.
- N1: `_legacy_refusal` asks `_report_ours` again (an `APPLIED` `dep_rep_` row of this site names the report), so the legacy enable refuses a report we cannot show to be ours at plan, the step and under the locks, as b328c435 did, and now at readiness too (new: b328c435's readiness let it through to the step); the legacy fix in place now asks it too (the old code's report deployments always wrote that row). On the wire `protected_subject` (probed through plan and rollback). A named test per place.
- N2: tests for the stamp leg (a stamped report edited in a field the old-code compare skips is refused) and the failed-read leg (refused, never passed).
- README and runbook "Report switch held" say what the code does now (L-a). L-b and L-c left: skipped fields on an unstamped report, a report a privileged person renamed.
- Offline: every new refusal test red with its guard taken out (six mutations; the two controls stay green). BPL-033 531 passed; BPL-027 group 127 passed, 33 skipped (bench); docs, secret, hygiene and engine-import checks clean.
