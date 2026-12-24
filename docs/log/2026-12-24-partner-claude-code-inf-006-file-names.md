# Session log: inf-006-file-names

Date: 2026-12-24
Author: partner
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: INF-006

## Summary
Takes the two Lows of Eldon's review of PR #1001 (Claude Sonnet 5.6), and a wider gap found while fixing the second one.

## The gap
Git writes a file name with non-ASCII letters, a quote or a backslash in quotes and escapes. A check that reads the list line by line then does not recognise the path:
- the "Unmapped test" check let an unwired test pass (his Low);
- the lane guard passed an edit in the other founder's lane: a new `web/app/é.ts` by the partner, tried in a scratch repository;
- the hygiene check skipped the file altogether.

The secret scan is not affected: it asks git for unquoted names. No tracked file and no open pull request has such a name today.

## The fix
One rule instead of one change per check: the hygiene check, which is required on every pull request, now lists files in a form git does not quote and refuses such names. File names stay plain ASCII; text inside files is not affected.

## Files touched
- `scripts/check_repo_hygiene.py`: the rule, and `ls-files -z`.
- `scripts/tests/test_repo_hygiene_names.py`: new; six refused names (Arabic among them), three ordinary ones pass.
- `.github/workflows/tests.yml`: a link to nothing that is named like a test is refused again (his other Low); a case for it in `scripts/tests/test_services_ci_filter.py`.
- `.github/workflows/engine-image-vulnerabilities.yml`: the scanner download also retries after a dropped connection (`--retry-all-errors`); that failed the job once on PR #1001. The file is still checked by its hash.

## Checks
All new refusal cases failed before the change. The download flag has no test here; the job itself runs it.

## Next step
INF-006 (b) and (c) still wait for repository settings only Eldon can change: `python-tests` and the MariaDB check as required checks, Dependabot alerts and security updates.
