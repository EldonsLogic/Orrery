# Session log: fix-532-recheck

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-081

## Summary
Fixes for Eldon's line-by-line re-check of PR #532 (BPL-081, Blueprint 0.6.0 `isAdmin` also covers tenant memory admin). Added the plan row that carries the OPR-023 company-scope guard (OPR-028) and made ADR-0095 name it; made the changelog wording say the change grants a power; removed the hard-coded PR number and stale-id string from the test. Reviewed by Eldon line-by-line (re-check at head 003cbe80); the Opus advisor checked the approach earlier; the partner Tier 3 review is still pending. The PR body fixes are handed to the coordinator.

## Files touched
- docs/PLAN.md: new row OPR-028 (guard: claim only when the same role's `scope.type` is `company`; test with a branch-scoped admin); owner eldon (services/control-plane is Eldon's lane), todo, depends on BPL-081 and SEC-024
- docs/decisions/ADR-0095-*.md: the OPR-023 acceptance line now names OPR-028
- contracts/blueprint-modules.md: 0.6.0 changelog says it grants a power instead of "additive"
- contracts/tests/test_blueprint_isadmin.py: no hard-coded PR number; stale-id check kept; new tests for the changelog wording and the OPR-028 row

## Decisions
- No new ADR. OPR-023 has no plan row on any branch and ADR-0091 reserves that id for the minting work, so the guard got its own row OPR-028 (reusing OPR-023 would collide with the minting row; ids are permanent). Chosen for correctness and security: the guard is a tracked, testable row that must land with or before minting.

## Tokens or cost
Not measured (no per-session token count available in this tool).

## Next step
Coordinator commits and pushes, then corrects the PR body (BPL-070 renamed to BPL-081, test count, BPL-082, OPR-028, merge order). #515 merges first, then #532; #396, #397, #398 and #412 renumber. Partner Tier 3 review of #532. Later: BPL-082, OPR-028, then OPR-023 (needs SEC-024).
