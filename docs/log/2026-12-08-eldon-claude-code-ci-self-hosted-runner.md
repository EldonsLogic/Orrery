# Session log: ci-self-hosted-runner

Date: 2026-12-08
Author: eldon
Tool and model: claude-code (Sonnet, subagent of the coordinator; advisor consulted on the design)
Plan IDs: GOV-049

## Summary
Moved CI off GitHub-hosted minutes (about 290 of 3,000 free minutes left, $0 budget) onto a self-hosted Linux runner with labels `self-hosted, linux, seshna`, and trimmed push-to-main test runs and licence scans. GOV-049 (CI cost control) is already `done`; this is follow-up work under the same row, no new row added.

## Files touched
- .github/workflows/{ci,tests,web,audit,main-guard,real-bench,sec-004-live-isolation,licences}.yml: `runs-on: [self-hosted, linux, seshna]` for every job that runs repo code or tests (deploy-staging stays `if: false` on ubuntu-latest).
- .github/workflows/tests.yml: pushes to main run only the suites selected by `github.event.before..github.sha` (full suite when that range is unknown, and on workflow_dispatch); cancel-in-progress only for pull requests.
- .github/workflows/licences.yml: the required `licence-scan` job always reports, but its scan steps run only when a dependency manifest, lockfile, Dockerfile, shell script, YAML file, the licence policy, register or check scripts change, on workflow_dispatch, or when the diff is unknown (fail-closed).
- Not moved: merge-bookkeeping.yml (pull_request_target must never run on a founder's machine) and preview-smoke.yml (holds the Vercel bypass secret; tiny job).

## Decisions
- Runner setup lives outside the repo (founder's machine). Check names unchanged, so the ruleset's required checks still match.

## Tokens or cost
Unknown.

## Next step
Eldon starts the runner and confirms it shows Idle in Settings > Actions > Runners; only then merge. Sam may add a second runner with the same labels.

## Follow-up: no CPU-architecture label
The runner host is an Apple Silicon Mac with 8 GB of memory. Emulating x64 inside a privileged Docker-in-Docker container would be slow and could run out of memory. Jobs now ask only for `self-hosted, linux, seshna`, so the runner runs natively on arm64, and a second runner on Sam's machine can be either architecture. The pinned MariaDB image is referenced by a multi-arch index digest.

## Follow-up: first run on the runner
- python-tests failed: the service filter read `PUSH_BEFORE` under `set -u`, and the filter test runs the shell without it. The filter now reads `${PUSH_BEFORE:-}`. `python3 -m unittest scripts/tests/test_services_ci_filter.py`: 10 passed.
- real-bench-tests timed out during startup: the bench images were still downloading on the runner's first, cold run. This is not a code change; the run is repeated with a warm image cache.
