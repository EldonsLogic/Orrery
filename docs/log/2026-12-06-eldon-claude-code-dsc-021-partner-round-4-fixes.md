# Session log: dsc-021-partner-round-4-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code (Opus 5.5, fix subagent for the coordinator)
Plan IDs: DSC-021

## Summary
Cleared the partner's round 3 and 4 CHANGES on #393: correlation of verified results by stored connection-scoped refs (a known payment is never dropped silently), a defined unallocated balance net of posted allocations with caps and end states, a schema pattern for `links[].id` in both schemas, the staging service named as the fingerprint recomputer, and the `ref` rule now exempts validated ULIDs (the random-ULID test was flaky, about 7% of runs). Tests were written first and failed before the text and schema fixes.

Follow-up after an advisor review: a mismatch on an already settled payment keeps its state and raises `payment.reconciliation_mismatch`; the checkout check reads the re-read payment object; the unallocated balance never goes below zero and a partial receipt from `captured` first moves to `unallocated`; record-id UUIDs are lowercase.

## Files touched
- contracts/connector-payments.md: 1.2 ids, 4.2 reservation balance, 4.4 step 4, 5.4 correlation, 5.6 transitions, 7 PAY-AMT-001, 11 unallocated balance.
- contracts/connector-payments.schema.json: `ref` exempts UUID or ULID; new `record_id` for `links[].id`.
- services/blueprint/events/schemas/data.payment.schema.json: link id pattern UUID or ULID.
- contracts/tests/test_payments_contract.py, services/blueprint/tests/events/test_ev_schemas.py: reference `correlate` and `allocation_after`, link id and doc-text tests.

## Decisions
- None new; text fixes to the reviewed contract. ADR-0077 stays Proposed.

## Tokens or cost
Unknown.

## Next step
Partner re-review of #393 (DSC-021); Eldon's line-by-line on the new delta; different-vendor review still owed.
