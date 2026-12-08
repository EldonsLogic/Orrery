# Session log: dsc-028-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-028

## Summary
Fixed the independent Opus review of PR #510 (shipping connector 0.1.0): 3 medium and 3 low findings fixed; Low 4 (contracts/README.md row) left because that file is outside the PR's paths.

## Files touched
- contracts/shipping-connector.schema.json: `action` create/cancel on shipment_request (cancel needs shipmentId, forbids create fields, R2); `contentHash` on cod_remittance; COD amount minimum 1; polled dedup key scoped to connector and connection; rules SHP-008 (final-status webhook under a static secret needs an authenticated lookup) and SHP-013 (cancel refused); self-approval stated as runtime-only.
- contracts/shipping-connector.md: same rules in prose, catalog rows SHP-008 and SHP-013, HMAC preference as an UNVERIFIED open point.
- contracts/tests/test_shipping_contracts.py: 4 new EXPECTED rows, self-approval helper check, cancel field checks (55 tests pass).
- connectors/shipping/fixtures/: `action` added to shipment requests, `contentHash` to remittances, new shipping-cancel.json and invalid cancel-no-shipment-id, create-cod-zero, remittance-no-content-hash; connect-same-approver-agent renamed connect-agent-requester.

## Decisions
- None new; ADR-0090 already names cancel as R2.

## Tokens or cost
Unknown.

## Next step
Eldon line-by-line on #510 (DSC-028). Add the contracts/README.md row in a follow-up or with the merge.
