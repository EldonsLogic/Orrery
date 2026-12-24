# Session log: inf-006-dependency-audit

Date: 2026-12-24
Author: partner
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: INF-006

## Summary
Gap (c) of the INF-006 row: the audit for known vulnerabilities and the weekly update requests now cover every Python requirements file and the `web/` lockfile.

## Why
Both lists were written by hand and went stale. The audit did not read `services/gateway` and `services/studio`, and a change to `services/discovery` did not start it. Dependabot watched none of those three, nor the country pack. For Node both looked at `web/app/theme` only, which has no dependencies; the lockfile of the web apps was read by nothing.

## Files touched
- `.github/workflows/audit.yml`: the Python job reads every tracked `requirements*.txt` instead of a list, and all of them before it fails. New job `web-dependency-audit`: fails on a known vulnerability in a web library that reaches users; reports, without failing, those in build and test tools. The workflow starts on a change to any of these files.
- `.github/dependabot.yml`: entries for `services/discovery`, `services/gateway`, `services/studio` and the country pack; the `web/` workspace instead of `web/app/theme`, small updates grouped in one pull request a week, no pull requests for new major versions (security updates still come).
- `scripts/tests/test_dependency_updates.py`: new; fails when a folder with a dependency file has no Dependabot entry, and on a dependency file of a kind that nothing reads. It failed on the old file with exactly the missing folders.
- `docs/security/security-baseline.md`: the SEC-007 section says what is covered now.

## Checks
The commands of the workflow file, run on this machine:
- Python: six files, no known vulnerability.
- Web libraries that reach users: none. Build and test tools: five known advisories (cross-spawn 1 critical and 2 high, all on Windows only; parse5 1 high; minimatch 1 low), so that step only reports for now.
- A scratch repository with an old jinja2 in a folder with a space in its name: found, the other file still read, exit 1. The same with `dev-requirements.txt`, `requirements/base.txt` and a folder name with special letters.

## Open
- The five advisories need a `web/` lockfile update (Eldon's lane): cross-spawn 7.1.1, parse5 8.1.1, minimatch 11.0.10 or later. Then the reporting step should fail the job too.
- Neither audit job is a required check: the workflow starts only when a dependency file changes, so it cannot be required as it is.
- Whether Dependabot security alerts are switched on in the repository settings cannot be seen from the partner's account.

## Gap (a), closed
PR #968 (secret scan) was merged on 2026-12-24 after Eldon's approval at its head 49d9fc8b8. Reviews by Claude Sonnet 5.5 (five rounds, approve at dfc6ec1e1) and, for Eldon, by Claude Sonnet 5.6 and Claude Opus 5.6; the results are comments on that pull request.

## Delegated tasks
- Review of this change at 47bfdba47 by Claude Sonnet 5.5 (same vendor, a different model): approve, 2 Medium, 3 Low, all done. One definition of a requirements file in the workflow start, the audit loop and the test (they differed for names such as `dev-requirements.txt`); the test fails on kinds nothing reads; file names with special letters are read; the baseline says that the bill of materials covers `services/blueprint` only; the plan row names what is left for the web build tools.
- INF-019 slice 1 (PR #972): recorded in its own log.

## Next step
Gap (b): the Python tests report on every pull request. It waits for the open pull requests that change `tests.yml`.
