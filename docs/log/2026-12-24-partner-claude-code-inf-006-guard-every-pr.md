# Session log: inf-006-guard-every-pr

Date: 2026-12-24
Author: partner
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: INF-006

## Summary
Follow-up to gap (c) of the INF-006 row: the two Medium and the Low finding of Eldon's review of PR #974 (Claude Sonnet 5.6, approve at 9b55a894b).

## Files touched
- `.github/workflows/ci.yml`: the guard test `test_dependency_updates` runs in `repo-hygiene`, on every pull request. In Tests it runs only when the `scripts` suite is selected, so a pull request that only added a lockfile under `apps/engine/` or `services/` did not run it.
- `.github/workflows/audit.yml`: a change to `web/pnpm-workspace.yaml` or `web/package.json` starts the audit too.
- `docs/security/security-baseline.md`: Dependabot alerts and security updates are switched off, so only the audit jobs report a known vulnerability today. The log of PR #974 said "security updates still come"; that holds only once the setting is on.

## Checks
- `python3 -m unittest scripts.tests.test_dependency_updates`: passes. With each of `apps/engine/x/uv.lock`, `components/x/requirements.txt` and `services/gateway/package-lock.json` added (the review's examples) it fails.
- `scripts/check_docs.py`, `scripts/check_repo_hygiene.py`, `scripts/scan_secrets.py`: pass.

## Open
- Eldon: switch on Dependabot alerts and security updates (repository settings; his review of PR #974 puts the question to him).
- Eldon's lane: the `web/` lockfile update for the five known advisories in build and test tools.

## Merged today
PR #972 (INF-019 slice 1) as f7923e2f2 and PR #974 (INF-006 gap c) as 362e13db5, each on Eldon's approval at its head. The review findings of PR #972 are taken in slice 2 of INF-019.

## Next step
INF-019 slice 2: backup and a timed, checked restore. INF-006 gap (b) still waits for the open pull requests that change `tests.yml`.
