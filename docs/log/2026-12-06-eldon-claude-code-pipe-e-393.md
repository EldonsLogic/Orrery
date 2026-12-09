# Session log: pipe-e-393

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5, independent review by fable
Plan IDs: DSC-021

## Summary
Line-by-line delta review of #393 since 2a601936. A receipt is now capped net of pending refund reservations; a refund, void or lost dispute on a mismatched payment is still applied by its own key; a trailing newline no longer passes the ref and record id patterns (schema and event copies); a multi-match is a mismatch on every matched payment. Tests first (4 failed, then 360 pass).

## Files touched
- contracts/connector-payments.md, contracts/connector-payments.schema.json, services/blueprint/events/schemas/data.payment.schema.json: prose and patterns.
- contracts/tests/test_payments_contract.py: new and tightened tests.

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
Partner re-check of #393. Open, accepted: the ULID branch of ref accepts 26 digits (a PAN with letters is caught by card_like), and the balance floor has no executable test (DSC-023).
