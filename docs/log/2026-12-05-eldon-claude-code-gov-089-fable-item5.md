# Session log: gov-089-fable-item5

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: GOV-089

## Summary
Fixed the one defect the independent review found in the two-person kill release: a release proposal could stay live with no sealed record after a store outage.

## Files touched
- services/control-plane/featureflags/admin.py: withdraw through store.discard_proposal; cause class to the denial log
- services/control-plane/featureflags/store.py: discard_proposal, no outage check
- services/control-plane/tests/featureflags/test_flags_kill.py: outage test (written first, failed before the fix)
- docs/security/money-kill-release.md: rule 7 wording

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
Follow-up row for a break-glass flag on the staff identity (review item 3). GOV-089 review.
