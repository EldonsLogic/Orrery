# Session log: gov-089-recheck-3-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-089

## Summary
Fixed Eldon's two re-check Mediums on #498: voided release proposals no longer hold slots, and sealed refusal records are capped per staff id, target and kill epoch.

## Files touched
- services/control-plane/featureflags/store.py: `put_proposal` drops release proposals bound to a stale kill epoch; `record_event(once_key)`.
- services/control-plane/featureflags/admin.py: refusal sealed once per (staff, target, epoch).
- services/control-plane/tests/featureflags/test_flags_kill.py: three new tests (written first).
- docs/security/money-kill-release.md: rules 4 and 8.

## Decisions
- None new. Design follows Eldon's re-check suggestion (drop stale proposals; one sealed refusal per staff, target and epoch).

## Tokens or cost
Unknown.

## Next step
Eldon's Tier 3 re-check of the new head.
