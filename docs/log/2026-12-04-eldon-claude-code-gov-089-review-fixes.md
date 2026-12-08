# Session log: gov-089-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code, Claude Opus 5.5
Plan IDs: GOV-089

## Summary
Fixed review round 1 on PR #498 (Opus security review: 1 high, 4 low). A `money` flag can no longer be re-pinned to any other category, so a code change cannot make its kill releasable by one person; the FLG-014 denial now names what was refused; two limits documented.

## Files touched
- services/control-plane/featureflags/store.py: `pin_categories` refuses any re-pin away from `money` (FLG-001) and checks all items before writing any.
- services/control-plane/featureflags/admin.py: `_deny` records `level`, `flag_key`, `tenant_id` for kill-release refusals; `_money` docstring.
- services/control-plane/tests/featureflags/test_flags_kill.py: probe test for the money re-pin (red before the fix), pin-alone money test, denial target and audit-length assertions.
- docs/security/money-kill-release.md: rule 2 corrected; Honest limits gain the epoch-voiding lever and the staff-id-not-human limit.

## Decisions
- Fix the high in `store.py` (money pin is sticky) rather than making every restricted flag kill two-person: keeps the row's scope (money flags) and closes the hole at its source. `store.py` is inside the brief's allowed paths.
- Low 2 (epoch voiding) and Low 4 (staff id is not a natural person) documented as limits, not changed in code.

## Tokens or cost
Unknown.

## Next step
Review round 2 on PR #498, then Eldon's line-by-line (Tier 3).
