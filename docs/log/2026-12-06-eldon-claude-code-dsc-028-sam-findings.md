# Session log: dsc-028-sam-findings

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: DSC-028

## Summary
Shipping contract 0.2.0 after Sam's rounds 3 and 4 on #510: authenticated `delivered` after `delivery_failed`, tenant and connector scoped dedup keys, platform-derived requester, origin and risk with single-use expiring approvals (SHP-014, SHP-015), authenticated remittance source with platform-set pending, label states, keyed fingerprint, rotation and disconnect, replay and hash wording. Left for founders: size exception, staged-secret dependency order, SEC acceptance, Q-776; README and connector-interface changes are outside this PR.

## Files touched
- contracts/shipping-connector.md, contracts/shipping-connector.schema.json, contracts/tests/test_shipping_contracts.py, connectors/shipping/fixtures/: the fixes and tests
- docs/decisions/ADR-0090-shipping-connector.md: decision 10, dependencies

## Decisions
- ADR-0090 decision 10.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Founders decide the open items above; DSC-028.
