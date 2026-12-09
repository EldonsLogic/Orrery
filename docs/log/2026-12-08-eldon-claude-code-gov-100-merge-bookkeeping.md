# Session log: gov-100-merge-bookkeeping

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / opus-5.5 (advisor consulted on the approach)
Plan IDs: GOV-100

## Summary
Added a row-wise merge helper for the three bookkeeping files and a CI check that each merge of main in a PR is clean or row-resolved. This lets ADR-0102 item 7 treat a helper-resolved merge as clean. GOV-100 was agreed by both founders on 2026-12-08: Sam (partner) proposed it and Eldon said to build it.

## Files touched
- scripts/merge_bookkeeping.py: the helper. During a stopped merge it resolves `docs/PLAN.md`, `docs/open-questions.md` and `docs/decisions/INDEX.md` hunks by row ID: the branch's rows first, then main's, and the side that changed a row wins. It stops and writes nothing on: the same row changed differently on both sides, delete against change, a duplicate ID, a non-row line, or several merge bases. It uses local git only (`merge-tree`, `merge-file --diff3`).
- scripts/check_merge_bookkeeping.py: the check. For each merge in BASE..HEAD whose second parent is on main, the merge tree must equal git's automatic merge with the helper's output swapped in. It prints PASS, FAIL or SKIP and exits 1 on any FAIL, error or shallow clone.
- scripts/tests/test_merge_bookkeeping.py: 9 tests on fixture repos in tmp.
- .github/workflows/ci.yml: new `merge-bookkeeping` job, wired like `pr-log-gate`.
- docs/runbooks/parallel-subagent-delivery.md: section 9, how to use both.
- docs/PLAN.md: GOV-100 row (doing).

## Evidence
- `pytest scripts/tests/test_merge_bookkeeping.py`: 9 passed.
- Replayed on 178 real conflicted merges of main since 2026-12-01: roughly half resolve. The rest stop on rows changed on both sides, conflicts in other files, or two merge bases. The branch-first order matched hand merges more often than main-first (69 against 47).
- Ran the check over all 66 open PRs (base origin/main): 10 have no merge, 12 PASS and 44 FAIL. Across unique merge commits: 132 PASS, 100 FAIL, 92 SKIP. The FAILs are earlier hand resolutions, including real hand edits inside merges such as a84bb2568, which changed `docs/architecture/record-ownership.md`.

## Decisions
- No ADR. Approach: the check re-runs the helper and compares the whole tree, so the helper's resolution is the definition of a clean merge.
- Ordering: the branch's rows come before main's inside a hunk, because that matched most hand merges.
- Several merge bases stop the helper (fail closed). Git's virtual base nests conflict markers.

## Open, for the founders
- Once this lands, 44 of the 66 open PRs show a red `merge-bookkeeping` job until they are re-merged or re-reviewed. The job is not in the ruleset's required checks; adding it is a founder action.
- Trust: on `pull_request` the job runs the PR's own copy of the scripts. `tier-gate` (ADR-0102) must run the check from main, not trust this job alone.
- `CE-SEC-` rows do not match the brief's row regex, so a conflict touching them stops.

## Tokens or cost
Unknown.

## Next step
GOV-100: Sam's approval, Eldon's line-by-line review (Tier 3), then wire the check into `tier-gate`.
