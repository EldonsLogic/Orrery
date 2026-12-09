# Session log: dsc-028-lbl-delta-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: DSC-028

## Summary
Applied the independent review findings F1 to F8 on #510 (shipping connector contract). The connect approval is now bound to a sha256 of tenant, connector, connection, sorted staged-secret pairs and requester, with `approvedBy` read from the stored approval record. A shared-secret timestamp can no longer demote an authenticated poll event. A replay is answered only from a stored executed result after identity checks. A confirmation needs an authenticated human session and no expiry may exceed 24 hours. Rotation and disconnect are marked proposed without a shape. The `SHP-001` row is widened and stale 0.1.0 mentions now say 0.2.0. Every change has a test written first.

## Files touched
- contracts/shipping-connector.md: sections 3, 4, 5, 8 and 10 updated for F1 to F8
- contracts/shipping-connector.schema.json: description and validator rules 4, 15, 24, 27, plus a new rule 29 for the connect binding
- contracts/tests/test_shipping_contracts.py: eight new tests (F1 to F8) and the pinned residual-risk string now says 0.2.0
- docs/decisions/ADR-0090-shipping-connector.md: decision 10 binding list, decision 2 version

## Decisions
- None beyond the review fixes; ADR-0090 stays Proposed.

## Tokens or cost
Unknown.

## Next step
Founders: size exception and PLAN wording, staged-secret merge order, registries and connector-interface fit, SEC acceptance of AP-SHP rows; the adapter row defines the rotation and disconnect object shapes; DSC-028.
