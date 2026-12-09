# Session log: dsc-028-recheck-3-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-028

## Summary
Fixed Eldon's three re-check points on #510: returning and exception join the SHP-008 confirm-first set, both get exits in the transition table, the adapter-row rule for re-reading shipmentStatus is written down.

## Files touched
- contracts/shipping-connector.md, .schema.json: SHP-008 set and transition table.
- connectors/shipping/fixtures/invalid/: two new invalid fixtures.
- contracts/tests/test_shipping_contracts.py: fixture map and an exit-path test.
- docs/decisions/ADR-0090-shipping-connector.md: decision 9, adapter row note.

## Decisions
- ADR-0090 edited in place: it is Proposed (this PR's own ADR), not accepted.

## Tokens or cost
Unknown.

## Next step
Eldon's re-check; the G2 adapter row still has to be added to PLAN (none exists yet).
