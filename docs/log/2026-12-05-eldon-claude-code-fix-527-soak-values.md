# Session log: fix-527-soak-values

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: CMP-059

## Summary
Closed Sam's #527 round 2 Mediums and Low 5: soak values 24 h canary / 72 h gap recorded in ADR-0093 section 2.1 (on #520) and enforced; `current` canary rule settled (fail closed; continuation recorded, not built); README roll-back-first wording. Merged #520 head and main.

## Files touched
- services/control-plane/packupgrade/scheduler.py: constants 86400 and 259200
- services/control-plane/packupgrade/README.md: values, line 6 wording, `current` rule
- services/control-plane/tests/packupgrade/conftest.py, test_packupgrade_soak.py: scaled values for legacy tests, real-value tests
- docs/PLAN.md: CMP-059 and CMP-054 rows

## Decisions
- ADR-0093 section 2.1 (on #520). Advisor: soak must derive from the last canary move, not window length; with moves only in the window a 72 h gap does that; a no-activity evidence rule is not built.

## Tokens or cost
Unknown or approximate, if known.

## Next step
CMP-054 history method, then the continuation row; Sam re-reviews #527.
