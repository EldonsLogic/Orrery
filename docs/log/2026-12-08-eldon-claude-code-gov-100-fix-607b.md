# Session log: gov-100-fix-607b

Date: 2026-12-08
Author: eldon
Tool and model: claude-code (Claude Sonnet 5.5; advisor Fable)
Plan IDs: GOV-100

## Summary
Fixed the round-2 review findings on PR #607: a merge made from main's side is now checked instead of skipped, the check moved to a trusted `pull_request_target` workflow that runs main's copy, and main was merged with the row-wise helper.

## Files touched
- scripts/check_merge_bookkeeping.py: a two-parent merge is checked when either parent is on main (branch side as ours; the recorded order is accepted too); SKIP only when neither parent is on main.
- scripts/tests/test_merge_bookkeeping.py: tests for main-as-first-parent (honest PASS, hand edit FAIL), octopus FAIL, two merge bases FAIL (14 -> 18).
- .github/workflows/merge-bookkeeping.yml: new trusted workflow (pull_request_target, PRs into main, read-only token, no secrets, checks out main, PR commits fetched as objects only, no SKIP when the checker is missing).
- .github/workflows/ci.yml: the editable `pull_request` job removed (back to main's copy).
- docs/runbooks/parallel-subagent-delivery.md: the check's description and limits.
- docs/PLAN.md: merge of main resolved by scripts/merge_bookkeeping.py (row-wise, no hand edit).

## Decisions
- None new; the trust boundary follows the review's suggested `pull_request_target` split.

## Tokens or cost
Unknown.

## Next step
GOV-100: after merge, make `merge-bookkeeping` (workflow "Merge bookkeeping") required in the main ruleset; the trusted workflow first runs on the next PR into main.
