# Session log: fix-490-h1-folds

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet
Plan IDs: CMP-047

## Summary
Fixed review finding H1 on #490: the fold of PLT-046 and QA-037 into CMP-047 (a `doing` row) broke the Folded rows rule and dropped their acceptance points. CMP-047 is back to its wording before commit 22d999fa. PLT-046 is folded word for word into OPR-004 (G2, todo, eldon; already depends on PLT-041 and hosts PLT-045). QA-037 is folded word for word into INF-012 (G1, todo, eldon; dev host access, ADR-0018), which gains Depends QA-017. WEB-053 was not used because open PR #584 edits that row. Two fold lines were added under `## Folded rows`.

## Files touched
- docs/PLAN.md: CMP-047 restored; OPR-004 and INF-012 carry the folded text; INF-012 Depends `GOV-009,QA-017`; fold lines for PLT-046 and QA-037.

## Checks
- `scripts/check_docs.py`, `scripts/check_plan_independence.py`, `scripts/check_repo_hygiene.py`, `scripts/build_status.py`: see the PR report.
- Plan rows unchanged at 589; fold lines 22 to 24.

## Decisions
- Hosts: OPR-004 for PLT-046, INF-012 for QA-037. The host is Eldon's choice; QA-025 (G2) is the alternative for QA-037 if INF-012 stays waiting on founder-created infrastructure.

## Tokens or cost
Unknown.

## Next step
Re-review of #490 H1 (CMP-047).
