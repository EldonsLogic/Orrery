# Session log: inf-006-moved-files

Date: 2026-12-24
Author: partner
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: INF-006

## Summary
Follow-up to gap (b) of the INF-006 row: the two Low findings of Eldon's review of PR #990 (Claude Sonnet 5.6, approve at 175be943b), and the same defect in three other checks.

## The defect
`git diff --name-only` shows a moved file at its new path only. Moving code into `docs/` therefore selected no test suite and asked for no session log, and moving a file out of the other founder's lane passed the lane guard.

## Files touched
- `.github/workflows/tests.yml`, `ci.yml` (log gate), `licences.yml`, `scripts/check_lanes.py`, `scripts/check_pr_trail.py`: `--no-renames` where changed files are listed. The lists of added files stay as they are: there a renamed log must not count as a new one.
- `scripts/tests/test_changed_files.py`: new; a real move out of the other lane fails the lane guard, and no check lists changed files with moves hidden.
- `scripts/tests/test_services_ci_filter.py`: a real move of gateway code into `docs/` selects the gateway suite, on a pull request and on a push; `continue-on-error` on `python-tests` is refused, since it would turn a failure green.

## Checks
Each new check was seen to fail with the old command or the bad setting put back.

## Open, for Eldon
- Add `python-tests` to the required checks of the "protect main" ruleset, after the open pull requests without a result have one (his review names #986, #958, #949 and #924).
- The MariaDB job "ERP-026 adapter state on MariaDB 11.4" is a separate check: requiring `python-tests` does not require it. It now reports on every pull request too, so it can be added at the same time.

## Merged today
PR #990 (python-tests reports on every pull request) as 5755f9569, on Eldon's approval at its head.
