# Session log: dsc-033-record-payment-approval

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-033

## Summary
Business-operations contract 0.2.0: every `record_payment` now needs `approvalId`, the approved posting proposal for this payment and these figures (ADR-0027, `docs/architecture/record-ownership.md` section 6.5 rule 4, Q-830). Tier 3: Eldon's line-by-line and a security review by a different model before merge.

## Files touched
- contracts/business-operations-conformance.json: version 0.2.0; `approvalId` on all 37 `record_payment` steps; payment approvals in both tenants' fixture stores; BO-C-017 now refuses a 0.1.0 caller; new BO-C-050 (unknown, rejected, pending, expired, other-payment, subject-only mismatch, other-figures and other-tenant approvals are `approval_required` and store nothing; the same key then succeeds and replays).
- contracts/tests/test_business_operations_contract.py: tests first (approval column must name `approvalId` for `record_payment` and cite section 6.5 rule 4; the schema refuses a payment without `approvalId`); then the reference engine checks status, subject (`providerRef` + `providerPaymentId`) and a digest it recomputes from the call.
- contracts/business-operations.schema.json: 0.2.0; `approvalId` required in `input_record_payment`.
- contracts/business-operations.md: 0.2.0; section 4.2 row and match rule, section 5 input, section 6 rule 5 (payment figures bound by the digest), BO-C-050 in section 10.
- docs/PLAN.md: DSC-033 done.

## Decisions
- `approvalId` is the stable posting proposal id (record-ownership 6.5 rules 1 to 3), so the derived idempotency key and input hash survive a new approval round; the caller sends no digest, the engine side recomputes it from the call. Check order unchanged (approval before the existing-effect check), so a redelivery with changed figures is `approval_required` unless an approval for those figures exists (BO-C-029, BO-C-046 carry one). Flagged for the line-by-line.

## Checks
- Red first: 53 failed, 41 passed after the vectors and tests changed; then 94 passed (contracts/tests: 378 passed).
- Mutation check on the reference: removing the status, subject or digest check, the whole approval check, or refusing only `rejected`, each fails BO-C-050.
- CI on the first push: 7 checks pass (staging deploy disabled, skipped). Second commit after the advisor review: pending and expired approvals added to BO-C-050, BO-C-008 title says 0.2.0.
- Behaviour change for the line-by-line: a new-key redelivery that differs only in `receivedAt` was `duplicate_effect` in 0.1.0 and is now `approval_required` (the digest covers `receivedAt`, the natural-key comparison does not).

## Follow-ups (outside this row's allowed paths, not edited)
- `contracts/README.md` still lists business operations at 0.1.0.
- `contracts/examples/business-operations-*.json` still carry `contractVersion` 0.1.0 (the schema does not pin it; tests pass).
- `docs/architecture/record-ownership.md` section 6.5 rule 4 and section 8 point 10, and Q-830 in `docs/open-questions.md`, still describe the contract as "approval none"; close them once this merges. ADR-0096 waits on this PR.

## Tokens or cost
Unknown.

## Next step
Eldon line-by-line and a different-model security review of the PR (Tier 3); then the follow-ups above.
