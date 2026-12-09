# Session log: gov-089-change-requests

Date: 2026-12-04
Author: eldon
Tool and model: claude-code, Claude Sonnet 5.5
Plan IDs: GOV-089

## Summary
Applied the two change requests from the line-by-line on PR #498 (items 5 and 17). The role sentence in `docs/security/money-kill-release.md` is now a decision, with two added limits (two role holders on call; a `money` pin is permanent). A new test shows `pin_categories` is all-or-nothing; it passed against the current `store.py`, so `store.py` is unchanged.

## Files touched
- docs/security/money-kill-release.md: Honest limits.
- services/control-plane/tests/featureflags/test_flags_kill.py: `test_pin_categories_is_all_or_nothing`.

## Decisions
None new.

## Tokens or cost
Unknown.

## Next step
Eldon finishes the review of PR #498.
