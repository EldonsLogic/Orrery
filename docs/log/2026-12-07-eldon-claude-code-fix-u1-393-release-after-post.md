# Session log: fix-u1-393-release-after-post

Date: 2026-12-07
Author: eldon
Tool and model: claude-code
Plan IDs: DSC-021

## Summary
Closed the partner's PARTLY Medium from the fix-check at 165543c0: a refund reservation released after the capped receipt draft posted, or was voided at a zero cap, now has a defined outcome. Code drafts the freed amount for the links in the same transaction (lesser of the new posting cap and the links' outstanding balances), and any excess moves the payment to `unallocated` (`over_collected`).

A second-model read found 7 more points (held payments, one over-collection measure, the state label in the test helper, an R3 claim, disputes, "and/or", the whole-net-captured sentence); all fixed in the follow-up commit.

## Files touched
- contracts/connector-payments.md: section 4.2 Outcome, the 5.6 `captured`/`refunded_partial` to `unallocated` row, section 11 "Release with no open draft" with the partner's example.
- contracts/tests/test_payments_contract.py: release-after-post and release-after-void reference tests plus a documentation test (failed on the previous text).

## Decisions
- None new; the rule extends the existing code-redraft rule to the no-open-draft case.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of DSC-021 (#393); Tier 3 founder and security review.
