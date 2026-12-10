# ADR-0114: Business-operations contract 0.5.0: the payroll journal reversal

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: security review by a different model, the partner's review and Eldon's line-by-line on the GOV-096 PR)

## Context
[ADR-0080](ADR-0080-ip-boundary-business-logic-outside-the-engine.md) (cost of transactions) says that reversing a posted business record needs a contract operation, and that no such operation exists yet. Until one exists, a wrong payroll journal is not corrected through the engine adapter or by a direct engine write. The correction is a human-approved reversing journal through that operation, tracked by GOV-096.

The [business-operations contract](../../contracts/business-operations.md) lists "reversing or cancelling a posted journal" as not offered. Each new operation needs a minor version and its own ADR ([ADR-0089](ADR-0089-business-operations-contract.md)). The action-policy table classes "reversal of posted history" as R4 (`docs/security/action-policy-table.md` section 4). R4 means:
- always a second, different, eligible human approver;
- no self-approval (Q-41);
- step-up;
- a short expiry;
- break-glass only for rows marked break-glass allowed (section 8).

The closest row is AP-FIN-02 (cancel a posted invoice). It is approved by the Owner, needs one approval, uses SOD-DIFF, has no fallback, a one-hour expiry and does not allow break-glass. Versions 0.2.0 to 0.4.0 are taken by open PRs (#587, #601, #623). This is 0.5.0, stacked on #623.

## Decision
1. The contract moves from 0.4.0 to 0.5.0 (plan row GOV-096) and adds one write, `reverse_payroll_journal`, specified in contract section 5.2. The bump breaks 0.1.0 to 0.4.0 callers, which the contract allows while the major is 0 (BO-C-017).
2. **Narrow.** It reverses one payroll journal posted through `post_payroll_journal` in the same tenant. It reverses nothing else: no invoice, no payment, no generic record and no partial reversal. Each of those would need its own minor version and ADR.
3. **The engine side builds the entry.** The caller sends only the following:
   - `payrollRunRef`;
   - `approvalId`;
   - `expectedDigest`;
   - `postingDate`;
   - a `reason` from a closed list: `wrong_figures`, `wrong_accounts`, `wrong_cost_centres`, `wrong_employees` or `wrong_posting_date`.

   The caller sends no lines, amounts, accounts or free text. The engine side posts the mirror of the journal it holds: every line with debit and credit swapped, all other fields kept, in the same order and currency. The mirror carries the journal's own amounts and exchange rate, never converted again at the reversal date, so it cancels exactly in the company's own currency too. The reversal therefore balances by construction, and no model or caller writes a figure (principles 3 and 6). History is never edited: the original stays posted.
4. **Human approval at the R4 floor.** The approval's subject is the run. Its digest is the RFC 8785 SHA-256 of `{operation, payrollRunRef, postingDate, reason, currency, lines}` over the mirror entry. The engine side recomputes that digest at the call, so the posting's own approval for the same run never passes. The approval store judges the approval at the read from its own record. The record passes only if all of these hold:
   - it carries an `expiresAt`;
   - its initiator is a human user;
   - its approver is a human holding `owner` who is not the initiator;
   - any further approver is held to the same rule and is a different person;
   - it carries no break-glass entry, since a reversal has no break-glass and no self-approval fallback.

   A tenant needs a second owner to reverse a journal that its only owner initiated (BO-C-079).
5. **Only a held, settled journal.**
   - No journal for the run in this tenant gives `approval_required`, as an invoice with no draft held does.
   - A posting still running gives `in_progress`.
   - A posting with an unknown outcome gives `reconcile_required`.
   - A date before the journal's own posting date gives `invalid_request`.

   (BO-C-081 to BO-C-083.)
6. **One reversal per journal.** The natural key is `payrollRunRef`. The posting's natural key stays bound after the reversal, so the corrected journal is posted under a new run reference with its own approval (BO-C-078).
7. **Callers.** Only `payroll_service` may call it, for itself or for a user whose tenant role grants `reverse_payroll_journal`. Posting does not imply reversing. Agents, support and every other service are refused (BO-C-080).
8. **No new error code.** Duplicates and conflicts reuse `duplicate_effect` and `natural_key_conflict`; everything else reuses the existing codes.

## Alternatives rejected
- **A generic `reverse_record` operation:** it is a generic write. Contract principle 1 and ADR-0076 item 6 forbid it, and it could not be reviewed record type by record type.
- **The caller sends the reversing lines:** the caller would then be a second source of ledger figures. A wrong or tampered line set could post a correction that does not cancel the original. Building the mirror engine-side removes that.
- **Let the payroll service re-post the same run after a reversal:** freeing a bound natural key reopens the double-post risk that section 6 rule 5 closes. A new run reference costs nothing.
- **Allow a finance approver as well as the owner, or owner break-glass:** AP-FIN-02, the nearest R4 row, allows neither, and R4 has no self-approval. Widening it is a founder decision for the reversal's own action-policy row (contract section 11 item 14).
- **Partial reversal, or reversing a recorded payment or cancelling a submitted invoice now:** neither is needed for the payroll correction this row tracks. None is offered in 0.5.0 (contract section 1) and no plan row tracks them; they stay open under contract section 11 item 14, and each needs its own minor version and ADR. (A credit note goes through the approved e-invoicing path; AP-PAY-06 is a different action, the assignment of a held provider reversal to a matched payment, and does not reverse a `record_payment` posting.)

## Consequences
- A wrong payroll journal now has one correction path: reverse it under an R4 approval, then post the right figures under a new run reference and its own approval.
- The engine side (partner's lane, no row yet) must pass BO-C-078 to BO-C-084. Before go-live it must show:
  - that the mirror is built from its own posted journal, with that journal's own exchange rate and converted amounts;
  - that the natural key is enforced in the effect's transaction, with the concurrency test in contract section 11 item 4.
- No reversal goes live before an action-policy row for it is accepted (contract section 11 item 14). That row covers:
  - who may initiate (the recorded initiator must hold a role that grants the reversal, checked by the approval store);
  - whether a finance approver may approve;
  - the one-hour expiry and step-up, which the approval store enforces.

  That row is in `docs/security/`, outside this change. Also open: the error for a reversal dated in a closed accounting period (until it is chosen, that refusal is never retryable and stores nothing under the key) and whether the reversal date needs an upper bound (a founder decision).
- This ADR amends ADR-0089 (Proposed): its closed operation list gains this write.

## Supersedes
none (amends ADR-0089, which is Proposed)
