# Session log: dsc-028-lbl-round-4-fixes

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-028

## Summary
Eldon's round-4 line-by-line of #510 (delta bc878d0c..1a8bb379, 13 items) asked for two changes on the Risky items, made here with tests first; the other 11 items were accepted.

- Item 1: webhook-triggered lookups are bounded: at most one pending per shipment, none for a terminal shipment, own budget that never consumes create, cancel or scheduled polling (SHP-008). Without it, a leaked secret and fresh event ids could multiply courier lookups.
- Item 2: `matchingRunRef` is left out of `contentHash`, so marking a remittance `matched` no longer causes a false SHP-007 hold; `matchingRunRef` is refused unless it resolves to a stored matching run of the same remittance (SHP-012).

## Files touched
- contracts/shipping-connector.md: section 5 lookup bound, section 6 matchingRunRef rule and hash exclusion, SHP-012 row, changelog
- contracts/shipping-connector.schema.json: x-validator-rules text only (no keyword changed)
- docs/decisions/ADR-0090-shipping-connector.md: item 9 lookup bound
- contracts/tests/test_shipping_contracts.py: CONTENT_DROP, two new tests

## Decisions
- None new; refinements of ADR-0090 item 9 and the COD rules. Tier 3: needs the partner's fix-check.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of #510 (DSC-028).
