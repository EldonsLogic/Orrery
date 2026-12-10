# Session log: fix-520-low12-soak-amendment

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: CMP-053,CMP-059

## Summary
Answered Sam's Low 12 on #520 (ADR-0093 intro names both unbuilt parts, CMP-062 and CMP-059) and recorded the canary soak values and the tested-canary and `current` continuation rules as section 2.1, which #527 enforces. Merged origin/main (conflicts in PLAN, INDEX, open-questions: kept both sides).

## Files touched
- docs/decisions/ADR-0093-tenant-upgrade-scheduling.md: intro wording, new section 2.1, section 4 reasons
- docs/PLAN.md: CMP-054 row adds the canary history store method
- docs/decisions, docs/open-questions.md: merge of main only

## Decisions
- Soak: 24 h canary window, 72 h gap (ADR-0093 section 2.1). `current` is not a test; continuation rule recorded, not built.

## Tokens or cost
Unknown or approximate, if known.

## Next step
CMP-059 (#527) enforces section 2.1; CMP-054 builds the history method; Sam re-reviews.
