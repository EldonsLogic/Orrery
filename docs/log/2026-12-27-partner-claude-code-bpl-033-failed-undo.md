# Session log: bpl-033-failed-undo

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (high effort; committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Two parts. (A) The five Lows of slice D1's round 1 (#1120), for that PR: ADR-0161's held-step sentences no longer make "such a row" read as the held step; both founders' Q-962 answers are linked in ADR-0161; the Q-962 row goes back to its text before D1, so the later join takes main's row (both answers linked) with no clash; the undo's later-deployment check compares names as the report door does (letter case and outer spaces folded); the unreadable-record text names no internal runbook; ADR-0161 says that a Sales Manager can no longer undo workflow, property or field changes either, and that Q-962's answers do not cover that (a question for both founders). (B) Slice D2 (#979 M1, #1120 gaps A and G): a report undo whose write stopped before writing gives its hold back, so the record type is no longer held for good, and the switch-off undo reads the report under its row lock (the lock first) and writes only over the row the deployment wrote, against a person's change and against a plan's report step that moves the report to another type.

## Files touched
- `guarded_apply/report_engine.py`: `ReportWriteNotStarted` (raised only before a write; `ReportChangedSinceCheck` is one); the unreadable-record text.
- `api/endpoints.py`: `later_report_deployments` folds names; new `_locked_report` (row lock first, then the compare; a failed locking read is `ReportWriteNotStarted`), used by `apply_report(expected=)` and by `set_report_disabled(expected=)` (new, optional: the adapter's plan switch calls it as before).
- `guarded_apply/rollback_engine.py`: the switch-off passes `expected`; `_clear_report_hold` gives the hold back through the guarded write when the write call had not returned and either it raised `ReportWriteNotStarted` or the report reads back as before the hold; answer `FAILED_CLEAN` with `report_changed`, `report_reread_failed` or `revert_failed_clean`. A hold whose own write raised after it landed is read again and given back (`_landed_hold_given_back`); when it cannot be, the answer says held (`revert_in_progress`).
- Tests: new `test_bpl_033_failed_undo.py`; `test_bpl_027_fixture_real_adapter.py` test_23 (a bench test of the report door): its stale "GAP (slice D)" note is now a failure message naming the open accent gap (c330 text nit; not run, it needs the bench); `test_bpl_033_direct_reports.py` (folding, runbook text); `test_bpl_033_slice5a_report_revert.py` (the person's save before the row lock now gives the hold back; the fake engine takes the row lock first).
- ADR-0161 (Proposed): item 1 (links, the role question), item 3 (folding), item 5 (sentence order), item 6 (D2 order), code table, "Not covered". Runbook adapter-recovery-required: two bullets. Q-962 row: back to its text before D1.

## Decisions
- Proof that nothing was written: the write's own pre-write exception, or the report reading back as before the hold; never once the write call returned. Workflow, property and field undos stay held (several committed steps; next slice). A crash or discarded session after the hold still holds the type until CE-SEC-009.
- Asked, not changed: the Sales Manager's undo of workflow, property and field changes (Q-962 answered reports only).

## Evidence
- Offline, 24 test files that touch reports, rollback or the two doors, one process per file, 6 at a time: all pass except `test_phase4_report.py::test_9_cross_doc_policy_passes_submitted_linked_doc` (fails on the base too). Part A alone (without B) passes the same report and rollback neighbours. Of the 20 new tests, 12 (and one subtest) were red before the code change; the rest guard what must stay held, the plan order that already ended clean, and the plan's switch without `expected`.
- 15 breakages on one scratch copy, all red by a named test. No linter was available; MariaDB and the bench were not run.

## Tokens or cost
Unknown. Advisor calls: 2.

## Next step
BPL-033: the several-step undo of workflow, property and field changes; the adapter's plan switch with `expected=`; Lows 2 to 4 of #1118; the re-stamp tool; the c330 Lows of the bench test file (list in the coordinator's result file).
