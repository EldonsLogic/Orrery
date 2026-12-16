# Session log: fix-527-sam-round-5

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: CMP-059

## Summary
Fixed partner review of #527 at 48e06e45: soak counted from the mover landing (landedAt), and undispatched moves undone by the next advance; bases merged (3 conflicts resolved).

## Files touched
- services/control-plane/packupgrade/scheduler.py: landedAt and _soaked gate before general; dispatch intent/sent and _reconcile_undispatched
- services/control-plane/tests/packupgrade/test_packupgrade_canary_lbl2.py: late landing and failed-abort tests
- ADR-0093 (sections 2.1, 5, 6), packupgrade README, docs/open-questions.md Q-798 aligned

## Decisions
- Tier 3: no approval from this session. Q-798 (2) closed by the landing rule; deadline on check_upgrade stays CMP-054.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Partner re-review; Eldon line-by-line on this delta.
