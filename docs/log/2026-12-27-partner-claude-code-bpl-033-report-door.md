# Session log: bpl-033-report-door

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Slice D1 of the rest of BPL-033: the open security points of the two direct report doors (`apply_report_change`, `revert_configuration_change`), built on slice C. Q-962 option 1 (both founders): Sales Manager is out of both doors. A plan's report step held with no report named refuses both doors on the site (ADR-0161 must-close). The undo names a later deployment first, counts held ones and those on another type, reads them under the canonical site identity (host-name rows, #979 Low 4), refuses a record that lost its earlier copy (`report_unverifiable`, Low 16), and keeps who reverted and which version was taken back (Low 15). An unreadable stored record gets a text that says who repairs it. The failed-revert hold (#979 M1) and the disabling undo's row lock are built and tested outside the repo, but kept out for size: slice D2.

## Files touched
- `guarded_apply/rollback_engine.py`: roles; `_report_restore_refusal` rewritten (order, held step, lost copy, canonical site); stored revert outcome keeps `taken_back_report` and `reverted_by`.
- `guarded_apply/report_engine.py`: roles; the unnamed held step (`recovery_hold`, `PLAN_REPORT_STEP_HELD`); the unreadable-record text; a replay drops `reverted_by`.
- `api/endpoints.py`: roles and description; `later_report_deployments` counts held rows that name the report; new `adapter_report_held_unnamed`.
- Tests: `test_bpl_033_direct_reports.py` (slice D section, a SQLite run of the three status lists); changed on purpose: `test_bpl_033_slice5a_report_revert.py` (order, row shape), and the caller role in `test_phase4_report.py`, `test_ce_sec_011_non_ddl_lock_discipline.py`, `test_ce_sec_011_review_fixes.py`, `test_ce_sec_008_review_fixes.py`.
- ADR-0161 (Proposed), runbook adapter-recovery-required (two bullets), Q-962 row.

## Decisions
- Unnamed held plan step: refuse the doors while one exists on the site (no adapter file needed); a plan step that is still running looks the same, so the doors wait for it too; a crashed one has no tool to clear it yet, so the site's doors stay shut until the engine owner recovers it.
- A held later row with no readable outcome is passed over by the undo's later-deployment check (else any unrelated field or workflow in flight would block every undo); the unnamed plan step check covers the adapter's own.
- Kept as it is and asked: may a plan write over a change the direct door made (B question 5).

## Evidence
- Offline, every test file that imports the changed modules, one process per file from the repo root (66 files; two bench-only files left out): 2385 passed, 63 skipped, 1 failed (`test_phase4_report.py::test_9_cross_doc_policy_passes_submitted_linked_doc`, which fails the same way on the base commit). Run several files in one process, some of them fail on the base too (state shared between files), so they were run one by one.
- 15 breakages in one scratch copy, all red by a named test. Repo checks clean.

## Tokens or cost
Unknown. Advisor calls: 2. Next step: slice D2 (M1 hold, row lock, then the rest in the result).
