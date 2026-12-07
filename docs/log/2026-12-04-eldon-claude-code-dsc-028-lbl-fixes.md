# Session log: dsc-028-lbl-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-028

## Summary
Applied Eldon's line-by-line review on PR #510 (shipping connector 0.1.0): items 3, 5, 6, 7, 9, 11, 12, 15, with a test row and invalid fixture for each (items 17, 20).

## Files touched
- docs/decisions/ADR-0090-shipping-connector.md: decision 9, a static shared secret cannot finalise a shipment (SHP-008), HMAC preferred.
- contracts/shipping-connector.schema.json: explicit allowed-transition table on tracking_event (platform-set `priorStatus`, `stateEffect` applied/audit_only; delivered, returned, cancelled terminal); `signatureVerified` renamed `sourceVerified` with `verification` shared_secret/authenticated_poll tied to `source`; `trackingNumber` on the event; `shipmentStatus` on cancel, past `created` only a human cancels; api_key slot `minContains` 1; COD lines `uniqueItems`; rules for idempotency per tenant and connection, platform-set `sandboxVerified`/`environment`, one COD line per shipmentId (SHP-006).
- contracts/shipping-connector.md: same rules in prose, transition table in section 5, AP-SHP cancel row, SHP-009 reserved.
- contracts/tests/test_shipping_contracts.py: 5 new EXPECTED rows; transition table checked pair by pair against the schema; verification/source, human-only cancel, duplicate COD line helper and rule-presence tests.
- connectors/shipping/fixtures/: tracking events and cancels updated (cancel payloadHash recomputed); new invalid connect-no-api-key, event-transition-from-terminal, event-transition-backward, remittance-duplicate-cod-line, cancel-past-created-by-rule, and after the advisor review (Opus) event-webhook-final-applied (schema now refuses a shared-secret webhook applying a final status, SHP-008) and connect-sandbox-verified-in-request (SHP-010). 128 tests pass.

## Decisions
- ADR-0090 decision 9 (from Eldon's review). Contract stays 0.1.0: it is not on main yet, so no version bump.
- "Human" for a cancel past `created` means `human`, or `agent_draft` with a human confirmation, as for a COD create.

## Tokens or cost
Unknown.

## Next step
Eldon re-check on #510 (DSC-028); contracts/README.md row stays a follow-up.
