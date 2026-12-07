# Session log: fix-590-sam-round-1

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / claude-sonnet-5-5, then claude-opus-5-5
Plan IDs: GOV-020,BPL-079

## Summary
Fixed every finding in the partner's round-1 review of #590 (CHANGES at `1c21a3de`): 15 folded rows restored, folded IDs resolve to a host row in every plan script and fail closed without one, and the task trail needs a logged ID that resolves to a plan row for product code. The plan now has 588 rows, 302 done, and 18 folded IDs.

## Files touched
- docs/PLAN.md: merged main; restored BPL-047, OPR-021, OPR-022, SEC-026, PLT-034, QA-021, DSC-020 and WEB-053 (open PRs that are partial slices) and LEG-022, CMP-054, BPL-073, DSC-033, LEG-026 and LEG-027 (host at an earlier gate or `doing`, or Depends and criteria lost) with their original text, and reverted their host rows (LEG-003, CMP-047, OPR-008, LEG-019, DSC-021); BPL-079 restored as `done` (#583 merged); GOV-081's text in DSC-021 keeps its ADR-0076 condition; Folded rows paragraph without a calendar date or the RULES 53 citation, with the folding rules; period before "Includes" in SEC-008.
- scripts/plan_lib.py: `folded_hosts()` (folded ID to host row or `#PR`), `split_depends()`, `resolve_id()`; `parse_plan()` sets `deps` resolved through the host row and errors when a Depends names an ID folded into a PR or a folded host is not a row.
- scripts/plan_review.py, scripts/build_status.py, scripts/check_plan_independence.py: use the resolved `deps`; an unresolved dependency is reported (plan_review, independence) or never counts as done (build_status, which now lists plan errors).
- scripts/check_pr_trail.py: `resolve_ids()`; product code needs a logged ID that is a plan row, folded into one, or folded into this PR (`--pr`, else `GITHUB_REF`, else `gh pr view` locally).
- scripts/tests/test_plan_lib_folded.py, scripts/tests/test_folded_depends_consumers.py, scripts/tests/test_check_pr_trail_folded.py: tests for all of the above.

## Decisions
- Restore rather than carry items into other rows: every restored row comes back with its own Depends, gate and criteria, which is the honest record; the count matters less than the scope.
- An ID folded into a PR counts for the task trail only inside that PR, so the PRs that carry a whole folded row (for example #529, #531, #468) keep passing while "no row, no code" holds elsewhere.
- Correction to `2026-12-07-eldon-claude-code-claude-sonnet-5-5-plan-row-rollback.md`: it says host rows are `todo` baseline rows only, but the round-2 fold used LEG-003, which is `doing`. That fold is reverted here; the remaining row hosts are DSC-021 (`todo`), SEC-008 (`todo`) and DSC-027 (`done`, which GOV-086 only repeats). The old log is left as written (logs are append-only).

## Tokens or cost
Unknown.

## Next step
Partner re-review of #590. The rows CMP-069 (Depends LEG-022), CMP-067 (after LEG-026) and PLT-051 (needs PLT-034 merged) name rows that are now restored, so they need no change. `scripts/` is a shared path, so the partner's agreement on the tooling change is needed.
