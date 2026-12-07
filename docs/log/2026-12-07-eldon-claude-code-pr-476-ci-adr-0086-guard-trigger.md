# Session log: pr-476-ci-adr-0086-guard-trigger

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-047

## Summary
Closes the round-4 Medium on #476: the tests workflow now runs the blueprint suite (which holds the ADR-0086 guard) on a PR that changes only the ADR-0086 file or only the engine adapter's engine.py.

## Files touched
- .github/workflows/tests.yml: `docs/decisions/ADR-0086-*.md` re-included after `!**.md` in the pull_request and push path filters; the blueprint selector also matches `docs/decisions/ADR-0086-` and `apps/engine/change_engine/change_engine/adapter/engine.py`.

## Decisions
- Selector names engine.py only, not all of `apps/engine/`: the guard reads only that file, and a rename still lists the old path in the diff. Other ADR markdown and engine files keep their current behaviour.

## Tokens or cost
Unknown.

## Next step
Dry run of the path filter and the filter step (git stubbed): ADR-0086-only diff now triggers the workflow and selects blueprint (before: workflow skipped); engine.py-only diff now selects blueprint as well as engine/infra/components (before: no blueprint). ADR-0085-only and hooks.py-only diffs unchanged.
