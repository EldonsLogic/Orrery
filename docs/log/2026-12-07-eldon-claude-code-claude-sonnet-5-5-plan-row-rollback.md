# Session log: plan-row-rollback

Date: 2026-12-07
Author: eldon
Tool and model: Claude Code, claude-sonnet-5-5
Plan IDs: GOV-020

## Summary
Applied RULES 53 (no new plan rows) to the 83 rows added to `docs/PLAN.md` on main since the baseline (first-parent main at 2026-12-05 12:00, `cea4b3b6`, 523 rows). Removed 6 rows whose work has no open PR and folded each into a baseline `todo` row as "Includes (was X)". Main goes from 606 to 600 rows.

## Files touched
- docs/PLAN.md: removed BPL-073, DSC-033, GOV-081, LEG-026, LEG-027, SEC-027; notes added to OPR-008, DSC-021, LEG-019, SEC-008.

## Decisions
- Host rows are `todo` baseline rows only: folding work into a `done` row would hide open work, and `doing` rows belong to the doing sweep.
- CMP-054 and GOV-086 stay: open PRs #520, #527 and #538 name them in their session logs, so removing them would fail those PRs' trail check.
- Kept: rows already done (3), rows an open PR marks done (7), rows an open PR is building or names in its log (26, removing them fails that PR's trail check), BPL-086 and LEG-022 (partner rows ERP-046 and CMP-069 depend on them), all `doing`/`blocked` rows (owned by the doing and blocked sweeps) and partner rows (14, listed only).
- Code and accepted ADRs that name a removed ID are left as they are; "was X" in the host row keeps them traceable.

## Round 2 (coordinator, on Eldon's standing rule)
- Folded 27 more rows: the 26 in-flight rows and LEG-022. Main goes to 573 rows, 289 done. BPL-086 stays as a row because a session is landing it.
- Added a `## Folded rows` list below the plan table that points every folded ID at its row or PR (33 IDs).
- `scripts/plan_lib.py` `folded_ids()`: folded IDs resolve Depends and session-log Plan IDs (`check_pr_trail.py` `unknown_ids()`), and no count includes them. Tests: `scripts/tests/test_plan_lib_folded.py`, `scripts/tests/test_check_pr_trail_folded.py`.
- `scripts/` is a shared path: Sam's review of this PR is his agreement.
- The dashboard parser (`dashboard_data.py`) reads table lines only, so it leaves the folded list out. It also skips CE-SEC rows (its ID regex allows 2 to 4 letters), so it shows 553, not 573.
- #510: SEC-041 folded into DSC-028.

## Tokens or cost
Unknown.

## Next step
When an open PR whose row was folded merges, drop its PLAN.md change to that row while resolving the conflict. Rows added by open PRs are stripped in those PRs (GOV-020).
