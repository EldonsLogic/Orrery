# Session log: lbl-527-delta

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: CMP-059

## Summary
Review delta on #527: the window-end abort audit says `window_ended_outcome_unknown` when the earlier record was `moving` or `unknown`; the restore branch is tested (fails if replaced by `pass`); `confirmed` is set True only for a `moved` record.

## Files touched
- services/control-plane/packupgrade/scheduler.py: abort reasonCode, `confirmed` only on `moved`
- services/control-plane/packupgrade/README.md: `tenant_move_aborted` and the unconfirmed-moved rule
- services/control-plane/tests/packupgrade/test_packupgrade_canary_lbl.py: three tests
- docs/decisions/ADR-0093-tenant-upgrade-scheduling.md: one sentence in section 2.1

## Decisions
- None beyond the ADR-0093 section 2.1 sentence.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Re-review of #527; merge order #503, #520, #527.
