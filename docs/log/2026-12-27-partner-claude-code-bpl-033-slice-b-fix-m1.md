# Session log: bpl-033-slice-b-fix-m1

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Fix round on #1115 (slice B, Q-960) for M1 of the review of Eldon's side: putting back an old switched-off report that has no stamp, followed by a failing step, left the site in `recovery_required`; after a plan that succeeded, the report could never be switched off by a plan again. Builder Claude Opus 5.5, high effort; no git writes, posts or subagents. Advisor calls: 2.

## Files touched
- `adapter/frappe_backend.py`: `_switch_report` stores what an unstamped switch wrote (`switched_report`, never `written_report`); new `_disable_refusal` and `_switch_record_refusal` let a `report.disable` pass only when the deciding row is our own unstamped switch and the report is exactly what it left; `_report_step_refusal` and the `report.disable` branch of `execute_step` ask it (plan, readiness, the step, under the locks); the disable that passes this way is unstamped too.
- `adapter/README.md`: one sentence in the slice B paragraph.
- `tests/test_bpl_033_plan_hand_changed_report.py`: 11 tests at the end (`TestEldonM1*`), in the file CI already lists.

## Decisions
- A separate record, not a stamp: it proves what we switched, not that we wrote the content, so only the switch-off reads it; a plan's upsert and the direct door still answer `report_unverifiable`. The rule 2 behaviour of the put-back and the fix in place is unchanged.
- M2 not fixed here (older than #1115); slice D1 does not close it (result file).

## Evidence
- Offline: the three M1 runs (compensation, rollback of the put-back plan, a later switch-off plan and its rollback) fail at cf81ddd02 and pass now; four mutations (helper always equal, the switch-off stamped, the relief moved into `_report_write_refusal`, an older row read past the newest) each turn a test red. BPL-033 and BPL-027: 551 passed, 33 skipped (bench); 30 neighbour test files 1201 passed, 69 skipped; docs, hygiene and secret checks clean.
- Not run: the real engine bench.
