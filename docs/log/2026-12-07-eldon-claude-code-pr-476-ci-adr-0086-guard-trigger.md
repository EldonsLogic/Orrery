# Session log: pr-476-ci-adr-0086-guard-trigger

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-047

## Summary
Closes the round-4 Medium on #476: the tests workflow now runs the blueprint suite (which holds the ADR-0086 guard) on a PR that changes only the ADR-0086 file or only files under apps/engine/.

## Files touched
- .github/workflows/tests.yml: `docs/decisions/ADR-0086-*.md` re-included after `!**.md` in the pull_request and push path filters; the blueprint selector also matches `docs/decisions/ADR-0086-` and `apps/engine/`.

## Decisions
- Selector covers all of `apps/engine/`, not only engine.py: a scratch `git mv` showed `git diff --name-only` lists only the new path, so an engine.py-only match would skip the guard on a rename (advisor finding). Other ADR markdown keeps its current behaviour (workflow skipped).

## Tokens or cost
Unknown.

## Next step
Dry run of the path filter and the filter step (git stubbed): ADR-0086-only diff now triggers the workflow and selects blueprint (before: workflow skipped); engine.py-only and renamed-engine-file diffs now select blueprint as well as engine/infra/components (before: no blueprint). ADR-0085-only and decisions README-only diffs still skip the workflow. Other jobs: erp-026-mariadb runs on every triggered event (unconditional), deploy-staging is `if: false`.
