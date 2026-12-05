# Session log: lbl-530-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: GOV-092

## Summary
Fixes from Eldon's line-by-line review of #530: items 9 and 11 (both Risky, option A and option B).

## Files touched
- scripts/phase_exit_check.py: `_adr_names` counts only the row ID; an Accepted ADR that only names a market no longer covers a tag change (item 9 A). Docstring and FAIL text follow.
- scripts/tests/test_phase_exit_check.py: a market-only ADR and an ADR naming only a longer ID (CMP-0044) now fail.
- .github/workflows/ci.yml: `pr-log-gate` runs `python3 scripts/phase_exit_check.py --tag-guard` after fetching `origin/main` (job already has full history) (item 11 B).
- docs/GATES.md: rule says the ADR must name the row ID and that CI runs the guard.
- docs/PLAN.md: GOV-093 now covers proving the CI step with planted test PRs (the step itself landed here).

## Decisions
- Item 9: the cited ADR must name the row ID; market-only match removed. Rejected: reject ADRs added in the same PR (blocks the normal flow).
- Item 11: run the guard in CI in this PR instead of waiting for GOV-093.

## Tokens or cost
Unknown.

## Next step
While #530 is stacked on #512 the new CI step fails on #512's 20 new tags (no `Market tag change` lines); it passes once #512 merges and #530 targets main. GOV-093 then proves the step with planted PRs.
