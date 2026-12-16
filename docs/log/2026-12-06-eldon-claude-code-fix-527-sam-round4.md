# Session log: fix-527-sam-round4

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: CMP-059

## Summary
Closed Sam's #527 round 4 (966004cc): High 1 (window end rechecked after the pin read and after the intent save, intent undone and `tenant_move_aborted` audited), Medium 2 (only `confirmed: True` counts as a canary test; the mover's own move now stores it), Low 3 (ADR-0093 recheck owner CMP-059). Test first; 143 packupgrade tests pass.

## Files touched
- services/control-plane/packupgrade/scheduler.py: `_move` takes the window end, two clock rechecks, `confirmed` set True
- services/control-plane/tests/packupgrade/test_packupgrade_canary_lbl.py: three tests
- docs/decisions/ADR-0093-tenant-upgrade-scheduling.md: sections 2.1 and 4 wording

## Decisions
- ADR-0093 section 2.1 bullet: the window end is checked at the last step before the mover; in-flight call stays Q-798.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Sam re-review of #527; Eldon line-by-line; merge order #503, #520, #527.
