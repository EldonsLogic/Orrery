# Session log: inf-019-close

Date: 2026-12-24
Author: partner
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: INF-019

## Summary
Closes INF-019: the three Lows of Eldon's review of PR #1019 (Claude Sonnet 5.6, approve at 761be1eb2), and the row set to `done`.

## What the row asked for, and where it is
- One command starts the engine with its background worker and scheduler, and reports the health of each part: `foundation.py start`, `stop`, `status` (PR #972, f7923e2f2).
- It backs up and restores a site with a timed, checked restore: `foundation.py backup`, `restore` (PR #993, 125c4d2ea), hardened after two reviews (PR #1019, d59e9ecb6).
- Proof: four real drills on Docker with synthetic data, two by the builder and two by the reviewer. The last one, by the reviewer (Claude Sonnet 5.5): backup 16.8 s, restore 166.6 s, 868 tables and 10 files match. Logs: `2026-12-24-partner-claude-code-inf-019-local-foundation.md`, `-restore-drill.md`, `-restore-hardening.md`.

## Files touched
- `infra/dev/docker/foundation_recovery.py`: an archive that is not a complete tar is a plain refusal, not a traceback; a `site.json` that holds a text or a number is refused by its type, and its value is no longer printed.
- `infra/dev/docker/tests/test_inf_019_recovery.py`: a test for each; both failed before the fix.
- `infra/dev/docker/README.md`: `site.json` holds `encryption_key` only, and a backup that holds more is refused, also an older one.
- `docs/PLAN.md`: INF-019 `done`.

## Not covered, known
- A binary value over about 512 MiB does not restore; the restore refuses the copy (README).
- Not tried: a cold image build of this stack, a hard kill (SIGKILL) on the final code, a restore on another machine.
- Backups per customer and drills on production are DAT-004 and DAT-005.

## Decisions
- None.

## Next step
INF-004 (staging) reuses this. It waits for the partner's word on the cloud.
