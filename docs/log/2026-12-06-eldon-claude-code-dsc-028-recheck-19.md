# Session log: dsc-028-recheck-19

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: DSC-028

## Summary
Independent re-check of #510 at `7642bd77` against every partner finding (rounds 1 to 4). Mediums 1 to 4 and the confirm-first, terminal-cancel and fail-closed expiry fixes hold. Two consistency defects fixed: one validator rule still called the staged-secret fingerprint a plain sha256 (the schema and the rotation rule require keyed hmac-sha256), and the contract text left out the fail-closed expiry that the schema rule states.

## Files touched
- contracts/shipping-connector.schema.json: fingerprint rule says keyed hmac-sha256
- contracts/shipping-connector.md: approval expiry fails closed until SEC sets an interval
- contracts/tests/test_shipping_contracts.py: two tests pinning both

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Founders: size exception and PLAN wording (Low 12), staged-secret merge order (Low 8), registries and connector-interface fit (Lows 9, 10, outside this PR's paths), SEC acceptance of AP-SHP rows; DSC-028.
