# Session log: gov-096-reversal-operation

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-096

## Summary
Business-operations contract 0.5.0 adds `reverse_payroll_journal`, the human-approved reversing journal that ADR-0080 (cost of transactions) requires before a wrong payroll journal can be corrected, with ADR-0114 (Proposed, Tier 3). Stacked on #623 (0.4.0). No open PR held a reversal operation or ADR-0114 (ADR-0111 is #634).

## Files touched
- `contracts/business-operations.md`: version 0.5.0, section 5.2 (the reversal), 4.2 table row, 4.3 order and tenancy, section 5 row, section 6 rule 5, section 10 BO-C-078 to BO-C-083, section 11 item 14.
- `contracts/business-operations.schema.json`: `input_reverse_payroll_journal` (no lines, amounts or free text; closed reason list), operation and write enums, request branch.
- `contracts/business-operations-conformance.json`: 0.5.0, reversal approvals (R4 fixtures), `payroll_reverser` caller and role, permission row, BO-C-017 refuses 0.4.0, vectors BO-C-078 to BO-C-083.
- `contracts/tests/test_business_operations_contract.py`: reference reversal (held journal, mirror, R4 approver rule, holds on the run's posting, date check) and three new tests (tests and vectors first, then schema and contract).
- `contracts/examples/**/business-operations-*.json` (the 0.4.0 ones): contractVersion 0.5.0.
- `contracts/README.md`, `docs/decisions/ADR-0114-business-operations-0-5-0-payroll-journal-reversal.md`, `docs/decisions/INDEX.md`, `docs/PLAN.md` (GOV-096 done, closed by this PR).

## Decisions
- ADR-0114 (Proposed): payroll journal only; the engine side builds the mirror entry from the journal it holds; R4 approval modelled on AP-FIN-02 (owner approver, not the initiator, human initiator, expiry required, no break-glass, no self-approval); one reversal per journal and the run ref stays bound, so the corrected journal needs a new run ref. Owner-only approver is the point for Eldon's line-by-line.

## Verification
- 147 contract tests pass. Thirteen mutations of the reference (each hold, the R4 checks, the mirror, the expiry, the subject, the sent and the recomputed digest, the date check, the held-journal check) each fail at least one vector or test.

## Tokens or cost
Unknown.

## Next step
Security review by a different model, the partner's review and Eldon's line-by-line. Merge after #587, #601 and #623. Follow-ups (in the PR body, no new rows): the reversal's action-policy row in `docs/security/action-policy-table.md` (contract section 11 item 14), the closed-period error, and the engine-side row's proofs.

## Line-by-line fixes (Eldon's review of 107e7191)
- Item 1: contract 5.2 item 1 and ADR-0114 decision 3: the mirror carries the posted journal's own amounts and exchange rate, never re-converted at the reversal date, so it cancels in the company currency too; added to the engine-side proofs in section 11 item 14.
- Item 2: vector BO-C-084 reverses an uneven five-line journal with `costCentreRef` and `employeeRef`; approvals over a mirror that drops those fields or reorders the lines are refused. New test pins it; the field-drop and reorder mutations of the reference now fail the vector.
- Items 3, 5: section 11 item 14: the closed-period refusal is never retryable and stores nothing until its code is chosen; the date's upper bound is a founder decision; the policy row must require the initiator to hold a role that grants the reversal.
- Item 4: ADR-0114 and the PR description no longer cite AP-PAY-06 as covering payment reversals: reversing a recorded payment or cancelling a submitted invoice is not offered, has no plan row, and stays open under item 14.
