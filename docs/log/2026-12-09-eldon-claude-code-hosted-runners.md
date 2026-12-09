# Session log: hosted-runners

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-049

## Summary
Moved every job that ran on the self-hosted runner `seshna-runner-sam` to `ubuntu-latest`, ahead of making the repo public (no plan row added; GOV-049 is the CI cost-control row and fits best). Also closed one fork-PR hole in `preview-smoke.yml`.

## Files touched
- `.github/workflows/{ci,web,audit,licences,main-guard,tests,real-bench,sec-004-live-isolation}.yml`: `runs-on` changed to `ubuntu-latest` (12 jobs); the amd64 comment kept with its reason; stale header in `tests.yml` updated.
- `.github/workflows/preview-smoke.yml`: checkout now uses the default branch and `persist-credentials: false`, because the job holds a secret and `deployment_status` checks out the deployed (possibly PR) commit.
- `merge-bookkeeping.yml` untouched (already `ubuntu-latest`).

## Decisions
- None needing an ADR. No action added, so `scripts/licence_policy.json` is unchanged.

## Findings (not fixed here)
- `merge-bookkeeping.yml` and `preview-smoke.yml` use unpinned `@v7` tags; the merge-bookkeeping comment says the repo is private.
- `infra/dev/docker/run_real_bench_ci.py` line 47 comment still says "self-hosted runner".
- PR #615 (xdist) also edits `tests.yml` and `licences.yml`; whichever merges second rebases.
- Hosted runner sizes and "free for public repos" are UNVERIFIED here (not looked up; check https://docs.github.com/en/actions/using-github-hosted-runners/using-github-hosted-runners/about-github-hosted-runners, access date not recorded). Private-repo minutes quota could not be read (gh token lacks the `user` scope).
- The preview-smoke checkout behaviour is GitHub's documented `deployment_status` default (the deployed commit); no past runs exist to confirm.
- Engine jobs (real-bench, sec-004) memory use on a 4-core 16 GB (public) or 2-core 7 GB (private) hosted runner is UNVERIFIED until the runs finish.

## Tokens or cost
Unknown.

## Next step
Sam reviews. Before the repo goes public: Sam removes the runner, Eldon sets Actions to require approval for fork PR workflows, scans history for secrets, checks Vercel fork-deploy protection.
