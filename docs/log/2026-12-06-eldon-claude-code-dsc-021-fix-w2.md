# Session log: dsc-021-fix-w2

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: DSC-021

## Summary
Fixed Sam's round-5 findings on #393: multi-match reversals held, one unallocated balance, authorised void with mismatch, ULID ceiling, failed/expired/cancelled capture helper.

## Files touched
- contracts/connector-payments.md: 5.4 multi-match hold, authorised void exception; section 11 one balance (draft counts as allocated); 4.2, 5.6 wording
- contracts/connector-payments.schema.json, services/blueprint/events/schemas/data.payment.schema.json: ULID first character 0 to 7
- contracts/tests/test_payments_contract.py: a test for each finding

## Decisions
- None new; open items are listed in the PR comment.

## Tokens or cost
Unknown or approximate, if known.

## Next step
DSC-023 builds the runtime from these rules. Tier 3: a different-model security review follows.
