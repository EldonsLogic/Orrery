# Session log: dsc-033-lbl-fixes

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-033

## Summary
Eldon's line-by-line review of PR #601 (Tier 3) and a different-model security review; the changes they asked for are made in the same PR.

## Files touched
- contracts/tests/test_business_operations_contract.py: for `record_payment` the reference engine checks an existing effect (`duplicate_effect`, `natural_key_conflict`) before the approval; the payment digest carries `operation`.
- contracts/business-operations-conformance.json: the second approvals for one payment (APR-PMT-0110-B, -0110-C, -0800-B) are removed, BO-C-029 and BO-C-046 send the proposal's own approval; BO-C-029 gains a `receivedAt`-only redelivery and an unknown-approval redelivery, both `duplicate_effect`; every payment approval digest regenerated with `operation`.
- contracts/business-operations.md: 4.3 order note for `record_payment`; 4.2 payment projection includes `operation`; section 6 rules 4 and 5 (order, `receivedAt`, PLT-038 compares money fields on `idempotency_conflict` too); 4.2 says the approval service digests the payment projection over the figures it shows; rule 5 reads the approval status in the natural-key transaction; 4.3 states what the earlier existing-effect answer reveals.

## Decisions
- Existing-effect before approval for `record_payment` only: both answers store nothing, so no unapproved posting path; it keeps the money-discrepancy signal that approval-first made unreachable (record-ownership 6.5 rule 1 allows one proposal per fact).
- `operation` in the payment digest: domain separation from later approval types on the same provider ids. Invoice and payroll tagging is a follow-up, not this PR.

## Checks
- contracts/tests: 378 passed; a new check ties `PAYMENT_DIGEST` to the `record_payment` input fields (security Low 1). Mutation: putting the approval back before the existing-effect check fails BO-C-029 and BO-C-046.

## Tokens or cost
Unknown.

## Next step
Merge after review (Tier 3); then the follow-ups in the first DSC-033 log (README, examples, record-ownership 6.5 wording, Q-830), plus security Lows: tie `PAYMENT_DIGEST` to the schema, one spelling for `receivedAt`.
