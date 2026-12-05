# Session log: dsc-021-line-by-line-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus
Plan IDs: DSC-021

## Summary
Applied Eldon's line-by-line answers on PR #393 (32 items): items 2, 4, 7, 9, 10, 12, 22, 27 and 29 changed, tests written first; all other items accepted.

## Files touched
- contracts/connector-payments.md: PAY-DATA-001 refuses any Luhn-valid 13 to 19 digit run whatever its first digit (item 2); link ids are Seshna record ids, never engine names (item 10); keyed `hmac-sha256:` fingerprint (item 4); sweep re-reads `authorised` daily until terminal with a 72-hour alert (item 7), captured payments weekly to 180 days, reconciliation at least daily (item 9).
- contracts/connector-payments.schema.json: fingerprint pattern `hmac-sha256:` (item 12).
- contracts/examples/payments-*.json, examples/invalid/payments-*.json: link ids switched to ULIDs, fingerprints to `hmac-sha256:`; new invalid `payments-checkout-dated-engine-name-link.json`.
- contracts/tests/test_payments_contract.py: guard reference widened; tests for any first digit, link ids, dated names, keyed fingerprint, sweep and reconciliation cadence.
- services/blueprint/tests/events/ev_helpers.py, test_ev_schemas.py: ULID link id; drift test for the copied payment data fields (item 29).
- docs/decisions/ADR-0077: Must do line, no live connection before Q-763 is answered (item 22).
- docs/security/secrets-management.md: S13 payment webhook secrets T only, one per connection (item 27).
- docs/PLAN.md: DSC-023 acceptance wording (Luhn-valid numeric ref, numeric-id gateways, Q-763 for go-live).

## Decisions
- Item 29: the event registry builds each validator from its own `$defs` node, so an internal `$ref` would not resolve without a registry change outside this PR's paths; a drift test guards the copies instead.
- Card-scheme facts (mada and UnionPay BIN ranges) and dispute windows stay UNVERIFIED; no official source fetched.

## Tokens or cost
Unknown.

## Next step
Partner review of #393 and acceptance of ADR-0077; DSC-023 builds from the contract.
- Advisor GO; fingerprint HMAC input encoding fixed, KMS key inventory row added to DSC-023 acceptance.
