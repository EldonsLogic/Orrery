# Session log: fix-601-round1

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-033

## Summary
Round 1 security review of PR #601 (findings 1 to 10): the in-scope findings are fixed in the contract, the vectors and the reference engine; the findings that need files outside this PR are listed for the orchestrator.

## Files touched
- contracts/business-operations.md: 4.1 change note names the `record_payment` check-order change; 4.2 lists the approval states that pass (approved, executing, failed only for the re-run after `not_applied` before expiry), expiry judged at the read from the store's trusted clock, `receivedAt` sent byte for byte as the approval service showed it, a pointer to the action-policy payment row; section 9 `approval_lapses`; section 10 BO-C-051; stale 0.1.0 in section 5 and section 11 item 3; section 11 item 9 (go-live waits on an accepted payment row).
- contracts/business-operations-conformance.json: description names the approval `expiresAt` fixture field; approvals APR-PMT-0900-V (voided), -C (cancelled), -F (failed, past expiry), -G (failed, first attempt), -X (approved, past expiry), APR-PMT-0910 and -0911; BO-C-050 refuses each and a `receivedAt` respelled `.000Z`; BO-C-017 refuses a 0.1.0 `record_payment` without `approvalId`, then `get_outcome` is `not_found`; new BO-C-051 (approval lapses after `not_applied`: re-run `approval_required`, `get_outcome` still `not_applied`, other figures `idempotency_conflict`; a completed key still replays after the lapse).
- contracts/tests/test_business_operations_contract.py: `approval_lapses` fault; `_approval_passes` (states and expiry); a `not_applied` record is kept until the re-run passes every check (finding 10).

## Decisions
- None new. The approval-state list follows `docs/security/action-policy-table.md` section 7; it applies to every approved write, as the 4.2 sentence it changes does.

## Checks
- contracts/tests: 379 passed. check_contracts (24 schemas), check_docs, check_repo_hygiene, check_plan_independence, check_lanes: OK. Not covered by a vector: an `executing` approval passing, a `failed` one passing on a re-run (both fail closed if removed).
- Mutations, each now fails a test: skip the payment approval check on a re-run after `not_applied` (the review's mutation); delete the `not_applied` record before the checks (old behaviour); drop the expiry check; let `failed` pass without a re-run; let any state pass.

## Tokens or cost
Unknown.

## Next step
Out-of-scope files for the orchestrator: the action-policy payment row (finding 3), ADR-0089 amendment (finding 4), README, example, record-ownership, open-questions and ADR-0096 stale text (finding 5); PR description (finding 9).
