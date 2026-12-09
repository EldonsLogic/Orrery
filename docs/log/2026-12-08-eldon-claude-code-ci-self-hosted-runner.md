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
- Runner setup (README, compose, Dockerfile, start.sh, hooks; no secrets) stays outside the repo for now: moving it to `infra/ci-runner/` is blocked by the engine image licence gate (follow-up below). Check names unchanged, so the ruleset's required checks still match.
- One runner, `seshna-runner-sam`, on the partner's Intel Xeon Linux machine inside a dedicated Multipass VM (labels `self-hosted, Linux, X64, seshna`). The partner runs it; Eldon creates registration tokens. Security trade-off and offline handling: follow-up below.

## Tokens or cost
Unknown.

## Next step
Merge only after python-tests, the ERP-026 MariaDB job, web and Real Bench are green on the runner, plus a manual SEC-004 run. No second runner for now.

## Follow-up: no CPU-architecture label
Most jobs ask only for `self-hosted, linux, seshna`. Real Bench and SEC-004 ask for `x64` too (round-1 fixes below), because the pinned engine base image is linux/amd64 only; the pinned MariaDB image is a multi-arch index digest.

## Follow-up: first run on the runner
- python-tests failed: the service filter read `PUSH_BEFORE` under `set -u`, and the filter test runs the shell without it. The filter now reads `${PUSH_BEFORE:-}`. `python3 -m unittest scripts/tests/test_services_ci_filter.py`: 10 passed.
- real-bench-tests timed out during startup: the bench images were still downloading on the runner's first, cold run. This is not a code change; the run is repeated with a warm image cache.

## Follow-up: partner round-1 review fixes (PR #612)
Cross-lane: approved by partner (PR #612 review comment and APPROVE of 2026-12-08 asking that finding 2, the real-bench start-up timeout in `infra/dev/docker/run_real_bench_ci.py` and its test, be fixed in this PR)
- 2: `run_real_bench_ci.py` pulls and builds images first under their own `IMAGE_TIMEOUT` (1200 s), so a cold pull no longer counts against startup; real-bench job limit 75 to 90 min. The runner hook no longer prunes images.
- 3: not done. `check_engine_image_licences.py` (run by the required repo-hygiene check) scans every Dockerfile under `infra/`; the runner image `myoung34/github-runner` has no register row, and its upstream repo is GPL-3.0 (https://github.com/myoung34/docker-github-actions-runner/blob/master/LICENSE, read 2026-12-08), which the gate allows only for ERPNext, HRMS, Webshop and MariaDB. Needs a founder licence decision and a register or gate change. The ADR and plan row the review asks for are also not done.
- 4: `timeout-minutes` on every moved job, so a hung job frees the single runner. Offline: required checks queue; GitHub cancels a self-hosted job after 24 h in the queue (https://docs.github.com/en/actions/reference/limits, accessed 2026-12-08) with no issue, which silently drops main-guard and the weekly audit, real-bench, SEC-004 and licence runs. The partner notices when the VM or Docker stops, either founder when checks sit queued; after an outage re-run with `gh run list --status cancelled` and `gh run rerun <id>`. Fallback: a PR that puts the required jobs back on `ubuntu-latest`. No second runner.
- 5: this log and the PR body describe the real runner.
- 6: `x64` label on real-bench and SEC-004.
- 7, 8: actions pinned by commit SHA with version comments; `persist-credentials: false` on every moved checkout.
- 9: weekly licence scan (Tuesday) and a job summary line when the scan is skipped.
- 10: ERP-026 uses `${{ job.services.mariadb.id }}`.
- Non-ephemeral runner: the runner bundle's `./start.sh recreate` (weekly cron, Saturday 04:00 UTC) waits for an idle runner, rebuilds the container and wipes the work and inner image cache volumes, keeping the registration. Ephemeral mode needs a long-lived GitHub token or App key in the same VM, so it is not used.
- Runner bundle changes (hook keeps images, `recreate`, founder-neutral README) need a rebuild on the runner: `./start.sh` with the updated bundle.
- Not done here (outside this PR's paths): the ADR and new plan row the review suggests for finding 3.
