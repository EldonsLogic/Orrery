# Session log: bpl-033-direct-reports

Date: 2026-12-25
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Goal (quoted from the brief): "the direct report endpoints never touch a report they have no right to, and the rule is
written down." Stacked on #1042. The direct report endpoint now refuses a definition on another record type than the
call before any lock (also for a new report), and an existing report that an applied adapter deployment names
(`report_plan_only`); the direct undo refuses a report written on another record type, or whose earlier version is on
one (#979 M2, first half). ADR-0161 (Proposed) records who may change or undo a report directly.

## Files touched
- `apps/engine/change_engine/change_engine/guarded_apply/report_engine.py`: record type check before the locks; adapter check under the locks; the stored-type check compares with `doctype` only (the other half is now refused earlier).
- `apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py`: `_report_restore_refusal` refuses another record type (written report or earlier version).
- `apps/engine/change_engine/change_engine/api/endpoints.py`: `report_named_by_adapter` (applied rows, adapter id from the id column, unreadable adapter row raises).
- `apps/engine/change_engine/change_engine/tests/test_bpl_033_direct_reports.py` (new, listed in `.github/workflows/tests.yml`); two assertions added to bench `test_15b` (no new bench test, minimum unchanged).
- `docs/runbooks/adapter-recovery-required.md`: report lines only (doors named, new codes, item 9, engine-upgrade case).
- `docs/decisions/ADR-0161-who-may-change-a-report-directly.md` and its INDEX line.

## Decisions
- ADR-0161, Proposed. Items 4 and 5: coordinator's choice under the partner's delegation (2026-12-25), the stricter option; the partner confirms or changes it in the morning; Eldon's side: the recommended option, on Eldon's general word.
- The adapter check runs only when the report exists: run for a new report, the offline audit-table fake of test_ce_sec_008_deploy_path_durability (and the ce_sec_011 files) raised "unmodelled audit query" and refused, in files outside this slice; a report the adapter made and a person deleted can be made again directly (ADR-0161, not covered).
- The lookup reads only `dep_rep_` adapter ids, so an unreadable workflow or field-order row never blocks a report change.
- ADR-0161 item 4: the refusal of an undo whose earlier version is on another type is the author's proposal, outside the coordinator's choice.
- F answered, not built: accepting a field an engine upgrade added would fail open; the runbook names the way out (new name).

## Proof
Twelve one-line breakages in a scratch copy, each red in the new file: record type forward, undo written type, undo earlier type, exact "no", the gate, report prefix, adapter id, applied only (memory and SQL), unreadable adapter row, the outcome status check and the Custom Role readers (E).
Offline (pydantic 2): the CI step of the BPL-033 files in one process 458 passed; ce_sec_008, ce_sec_011 (two), ce_sec_016, caller_roles, api_deployment 278 passed; bpl_008 6; the bpl_027 CI step 127 passed, 28 skipped. Checks: docs 0 errors, secrets 0, hygiene OK, engine imports OK.
Bench (own compose project, down -v, image removed, file hashes checked in the container): 28 of 28 run, 0 skipped, OK (228 s), test_15b with the two new assertions ok; run twice, the second on the final code after the lookup was narrowed to report ids.
Advisor calls: 2. Slip: `git add -N .` was run once to count lines and undone at once with `git restore --staged`; the index is as found.

## Tokens or cost
Unknown.

## Next step
BPL-033: #979 M1 (own slice, security read), M2 second half, Low 16 second half, Lows 4, 12, 15, both languages; Q-962.
