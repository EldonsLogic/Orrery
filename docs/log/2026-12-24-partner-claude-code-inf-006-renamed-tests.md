# Session log: inf-006-renamed-tests

Date: 2026-12-24
Author: partner
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: INF-006

## Summary
Follow-up to PR #994: the Medium and the Low of Eldon's review (Claude Sonnet 5.6, approve at a9df49e80).

## The defect
Since #994 the list of changed files also holds the old path of a moved file. The "Unmapped test" check in `tests.yml` therefore refused a pull request that moves or renames a wired test and updates its command, because the old path is no longer in the workflow. It failed closed, but the only way through was to keep the old path written somewhere in the file. A test deleted together with its command was refused for the same reason, before #994 too.

## Files touched
- `.github/workflows/tests.yml`: the check skips a path that no longer exists. A moved test is in the list at its new path as well, so it is still refused when its command was not updated.
- `scripts/tests/test_services_ci_filter.py`: four cases on a real repository: a new test without a command and a moved test whose command was forgotten are refused; a moved test with its command, and a test deleted with its command, pass. The test with a made-up path is replaced by the first case, since a path that does not exist is now skipped.
- `scripts/tests/test_changed_files.py`: the check for hidden moves also reads `--name-status`, `--raw`, `--numstat`, `--stat` and `--summary`.

## Checks
The two cases that must pass failed before the fix; a planted `git diff --name-status` without `--no-renames` turns the second file red.

## Merged today
PR #994 as 22240a8c8 and PR #993 (INF-019, backup and checked restore) as 125c4d2ea, each on Eldon's approval at its head. The review findings on #993 are being fixed in a separate pull request.
