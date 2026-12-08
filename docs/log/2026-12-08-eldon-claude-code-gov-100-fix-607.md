# Session log: gov-100-fix-607

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / sonnet-5.5 (advisor consulted on the approach and before done)
Plan IDs: GOV-100

## Summary
Fixed the independent review of PR #607: the `merge-bookkeeping` CI job now runs main's copy of the checker and helper, so a PR cannot switch the check off by editing the scripts. Also fixed the helper docstring and closed three test gaps.

## Files touched
- .github/workflows/ci.yml: the job checks out main's tip (not the PR's base, which is a feature branch on 16 open stacked PRs), uses it as `--base`, fetches the PR head as git objects only, verifies the head SHA and runs `scripts/check_merge_bookkeeping.py` from main's tree. It prints SKIP only when main has no checker yet (this PR). Because the result no longer depends on the PR's base, retargeting a PR (which does not re-run `ci.yml`) cannot leave a stale verdict.
- scripts/merge_bookkeeping.py: docstring order now matches the code (the branch's rows first, then main's).
- scripts/tests/test_merge_bookkeeping.py: 5 new tests (14 in all): INDEX and open-questions row formats, a row deleted on one side and unchanged on the other, a reorder, and a PR that stubs the checker and helper to `exit 0` but is still failed by main's copy run as a separate process.
- docs/runbooks/parallel-subagent-delivery.md: section 9 says which copy runs, when it skips and its limits.

## Evidence
- `pytest scripts/tests/test_merge_bookkeeping.py`: 14 passed.
- Manual proof of the exact `run:` block from ci.yml, on a temp repo with `refs/pull/N/head` refs:
  - base without the checker: `SKIP: main (...) has no scripts/check_merge_bookkeeping.py yet`, exit 0.
  - base with the checker, PR replaces the checker with `sys.exit(0)` and hand-edits README inside a merge: `FAIL ...: README.md differs from git's automatic merge (hand edit)`, exit 1.
  - base with the checker, clean row-resolved PR: `PASS ...: clean or row-resolved merge of main`, exit 0.
  - stacked PR whose base branch carries the stubbed checker, hand edit inside a merge of main: main's copy runs, `FAIL ... (hand edit)`, exit 1.
  - ("base" above means main's tip; cases rerun after the second commit.)

## Decisions
- Always main's tip, never the PR's base branch: a stacked PR's base is author-controlled. One checkout plus a fetch of the PR head, instead of two side-by-side checkouts: no PR file (`.gitattributes`, a shadowing module) lands on disk, so nothing in the PR can steer git or Python. Advisor's recommendation.

## Open, for the founders
- #607 itself takes the SKIP path (main has no checker yet), so its green job is not a check of the job's real branch; the manual proof above covers it.
- On `pull_request` the PR's own `ci.yml` defines the job, so a PR can still rewrite or drop it, even if the job becomes a required check (a redefined job keeps the name). `tier-gate` must run the check from main; `.github/workflows/` stays founder-owned (ADR-0102). `merge-bookkeeping` is not a required check yet.
- The final landing into main (squash or merge button) is not checked by this job; the ruleset covers it.

## Tokens or cost
Unknown.

## Next step
GOV-100: Sam's Tier 3 line-by-line on #607 (ADR-0031), then add `merge-bookkeeping` to the ruleset's required checks.
