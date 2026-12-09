# Session log: opr-027-first-frame-grant

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-027

## Summary
Fixed the partner's last three items on PR #559 (review at 327895a): M2 record grant re-checked before every frame, L8 bad_sequence audit before the drain fault, and the Q-804 correction recorded here.

## Files touched
- services/operate/agui/updates.py: the record and field grant is asked again before every frame, the first (notification.new) included; an item with no frame sent does not move the heartbeat position (M2). A full drain batch with no valid sequence emits the `bad_sequence` audit before `DomainFailure("limit")` (L8).
- services/operate/tests/agui/test_updates.py: new tests for a grant revoked, emptied or failing before the first frame, and for the L8 audit (all failed against the old code first); the two second-frame tests now grant the item check and the first frame before revoking.

## Correction to an older log
- docs/log/2026-12-06-eldon-claude-code-opr-027-review-fixes.md says Q-804 in "Files touched" and "Decisions". The correct ID is **Q-834** (renumbered because Q-804 was used by the QA-025 branch). That log is not edited (logs are append-only).

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Different-model security review (Tier 3, auth and tenancy), partner re-review and APPROVE of #559, partner Tier 3 word on ADR-0097.
