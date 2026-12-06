# Session log: brd-008-486-round-4-fix

Date: 2026-12-06
Author: eldon
Tool and model: claude-code, Claude Sonnet 5.5
Plan IDs: BRD-008

## Summary
Fixed the partner's round-4 Medium on #486: the arc point budget no longer swaps the module global `B.arc_points` per call. A counting wrapper is installed once at import and counts only for a thread inside the budgeted parse (thread-local total), so one tenant's hostile logo cannot make another thread's `B.rounded_rect` or `B.parse` fail. Test 17 (two benign threads and one hostile thread) failed first, passes now.

## Files touched
- docs/brand/tools/build_tenant_icons.py, docs/brand/tools/test_tenant_icons.py

## Decisions
- None new.

## Tokens or cost
Unknown.

## Next step
The Low (docs/brand/12-tenant-theming.md:74, "1 px safe margin" vs the real proportional margin of about 19%) is outside this PR's paths; fix in a docs PR or add the file here with the partner's cross-lane OK.
