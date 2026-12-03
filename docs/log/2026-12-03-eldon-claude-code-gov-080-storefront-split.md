# Session log: gov-080-storefront-split

Date: 2026-12-03
Author: eldon
Tool and model: claude-code (Sonnet 5.5, on Eldon's behalf)
Plan IDs: GOV-080, GOV-078

## Summary
Answered #392 round-2 Medium 3: split the storefront row. WEB-046 is now contract and fixtures only (depends on WEB-048, not on the partner's ERP-028); WEB-049 is the scheduled G3 integration depending on WEB-046 and ERP-028 (ADR-0025). WEB-046's old dependency on WEB-045 (a done marketing row) now points at WEB-048.

## Files touched
- docs/PLAN.md: WEB-046, WEB-049

## Decisions
- None beyond the split.

## Tokens or cost
Unknown.

## Next step
Round 3 on #392; #436 merges after #392.
