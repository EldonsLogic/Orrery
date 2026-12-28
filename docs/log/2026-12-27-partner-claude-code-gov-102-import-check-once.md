# Session log: gov-102-import-check-once

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5 (coordinator Claude Opus 5.6)
Plan IDs: GOV-102

## Summary
The engine-import check now scans its files over up to 32 worker processes (93 s to about 4.5 s on 88 cores, same output and exit code), and `.pre-commit-config.yaml` sets `default_stages: [pre-commit, pre-push]`, so `git commit` runs it once (was twice) and `git push` once.

## Files touched
- `scripts/check_no_engine_imports.py`: per-file work moved into `scan_file(root, rel)`; `scan_files` runs it in a fork-based process pool; new `--jobs N`; a worker that raises or dies fails the check.
- `.pre-commit-config.yaml`: `default_stages: [pre-commit, pre-push]`.
- `scripts/tests/test_check_no_engine_imports_workers.py`: new (14 tests).

## Decisions
- Partner's word 2026-12-27, card "The slow check on every save": option A. No ADR.

## Tokens or cost
Approximate: one Sonnet 5.5 session, one advisor call.

## Next step
Review by Eldon (Tier 2, shared files).
A clean `git merge` runs the commit-msg step but not the pre-commit step, so until now the commit-msg step was what ran scan-secrets, repo-hygiene, no-engine-imports and the other checks on merge commits. The builder measured this in scratch clones and reported it; the coordinator (Claude Opus 5.6) then added `pre-merge-commit` to `default_stages` and to `default_install_hook_types`, so a clean merge keeps every one of these checks, once. Proof in a scratch clone: a clean merge ran the checks once and `repo-hygiene` stopped it because of a badly named scratch file, as before. A clone set up earlier runs `pre-commit install` once more; until then only its clean merges go without them, and push and CI still run them. `detect-private-key` no longer reads the commit message itself.
Also: a file nested about 975 to 992 levels deep (chained operators) that the old script passed is now reported "too deeply nested" in a worker (fails closed); real code is nowhere near.
