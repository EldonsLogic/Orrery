# Session log: bpl-047-sam-round4-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-047

## Summary
Closed the bidi note on PR #469: grant strings now also refuse format (Cf) and line/paragraph separator (Zl, Zp) characters. Base merged.

## Files touched
- services/blueprint/migrate/core.py: _grant_problem rejects Cc, Cf, Zl, Zp.
- services/blueprint/tests/migrate/test_migrate_control_plane_only.py: four new bad-grant cases.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Partner re-check and Eldon's line-by-line of this delta.
