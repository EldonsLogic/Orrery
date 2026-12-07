# Session log: fix-601-round2

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-033

## Summary
Fixed the open parts of round-1 findings 3, 4 and 5 and fix-check Lows A and B on PR #601 (business-operations contract 0.2.0, `record_payment` approval).

## Files touched
- docs/security/action-policy-table.md: payment row AP-PAY-01 (section 12) and the section 14 deferral narrowed to other payment actions (finding 3).
- docs/decisions/ADR-0105-business-operations-contract-0-2-0-payment-approval.md, INDEX.md: new Proposed ADR amending ADR-0089 for 0.2.0 (finding 4); ADR-0089 itself gets pointer clauses only (decisions 1 and 5, added by the orchestrator in the same commit).
- contracts/business-operations.md: ADR-0105 links; 4.2 states the narrow `failed` rule is on purpose (Low A) and that an approval read at exactly `expiresAt` is expired (Low B); AP-PAY-01 named in 4.2 and section 11 item 9.
- contracts/business-operations-conformance.json: approvals APR-PMT-0900-Q (approved, expiry equals now) and APR-PMT-0900-Y (executing, past expiry), each refused in BO-C-050 (Low B).
- contracts/README.md, contracts/examples/business-operations-request-reserve-stock.json and the 12 invalid business-operations examples: version 0.2.0 (finding 5).
- docs/architecture/record-ownership.md (6.5 rules 1 and 4, section 8 point 10), docs/open-questions.md (Q-830 resolved), ADR-0096 (Proposed) acceptance line: stale 0.1.0 and "approval none" text (finding 5).

## Decisions
- [ADR-0105](../decisions/ADR-0105-business-operations-contract-0-2-0-payment-approval.md) (Proposed).

## Checks
- contracts/tests: 379 passed. Mutations `<=` to `<` in the expiry check and "executing skips expiry" now each fail BO-C-050 (both survived before).

## Tokens or cost
Unknown.

## Next step
AP-PAY-01 approver roles, separation and break-glass wait for the founder decision in record-ownership.md section 8 point 8 (DSC-033).

## Follow-up after cross-model review (same session)
- ADR-0105 and this log no longer say ADR-0089 is unchanged (it has pointer clauses).
- ADR-0096 decision 6 (:19) and the open-points line (:34) updated for 0.2.0 and Q-830 closed; INDEX row for ADR-0089 names ADR-0105; ADR-0089 decision 5 says 0.1.0 or 0.2.0; record-ownership :49 and :60 say 0.2.0.
- AP-PAY-01 notes: the contract digest is separate from the section 5 request hash; the row departs from "human submits" (platform initiator, human approval meets the floor); the initiator field of the section 5 hash is left open with the founder decision (no new design).
- main merged in (INDEX.md conflict kept both rows).
