# ADR-0105: Business-operations contract 0.2.0: a human approval for every `record_payment`

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: security review by a different model, the partner's review and Eldon's line-by-line on PR #601)

## Context
[ADR-0089](ADR-0089-business-operations-contract.md) (Proposed) set the [business-operations contract](../../contracts/business-operations.md) at 0.1.0, with approvals for invoice submission and payroll posting only; `record_payment` needed none. ADR-0027 makes every ledger posting a human-approved floor action, and [record-ownership.md](../architecture/record-ownership.md) section 6.5 rule 4 applies it to every `record_payment`, from a reconciliation proposal or a live capture alike, because the engine side cannot tell one from the other (Q-830, [ADR-0096](ADR-0096-record-ownership-outbox-and-provider-reconciliation.md)). `contracts/README.md` asks for an ADR that states a breaking minor and links the diff. This ADR amends ADR-0089 decisions 1 and 5 for 0.2.0; ADR-0089 gets only pointer clauses to it.

## Decision
1. The contract moves from 0.1.0 to 0.2.0 (plan row DSC-033, PR #601). The bump breaks 0.1.0 callers, which the contract allows while the major is 0: a 0.1.0 call is refused with `unsupported_contract_version` (BO-C-017).
2. `record_payment` requires `approvalId`: the id of the approved posting proposal, derived from the provider fact and stable across approval rounds. The approval's subject is the payment's natural key (`providerRef` + `providerPaymentId`). The states that pass, expiry judged at the read from a trusted clock (an approval at exactly its expiry is expired) and every refusal storing nothing are in contract section 4.2; the governing policy row is AP-PAY-01 in [action-policy-table.md](../security/action-policy-table.md).
3. The digest is computed engine-side and never sent by the caller. The approval service digests the 4.2 projection (`operation`, `providerRef`, `providerPaymentId`, `partyRef`, `amount`, `currency`, `receivedAt`, plus `invoiceRef` when present; RFC 8785) over exactly the figures it shows the approver; the engine side recomputes it from the call and refuses a mismatch with `approval_required`.
4. Check-order exception, for `record_payment` only: the existing-effect check (`duplicate_effect`, `natural_key_conflict`) runs before the approval check (contract section 4.3 rule 1). Both answers store nothing, so nothing posts without an approval; the payments connector, the payment's only writer, learns only what it already knows.

## Alternatives rejected
- Rewrite ADR-0089's decisions in place: rejected; ADR-0089 gets only pointer clauses, and this amending ADR records the break and the exception on their own.
- Keep `record_payment` without approval for live captures: contrary to ADR-0027 as written; superseding it is a founder decision (record-ownership.md section 8 point 8).
- Caller-supplied digest: a caller could approve one set of figures and post another.
- Approval before the existing-effect check for payments too: a payment redelivered with other figures would answer `approval_required`, since one fact has one proposal (record-ownership.md section 6.5 rule 1) and no approval exists for the new figures, so the `natural_key_conflict` money-discrepancy signal would be unreachable.

## Consequences
- Every `record_payment` waits for a human approval; the cost to the owner is open until record-ownership.md section 8 point 8 is decided.
- 0.1.0 callers must move to 0.2.0; no engine side exists yet, so nothing deployed breaks.
- No `record_payment` posting goes live before AP-PAY-01 is accepted (contract section 11 item 9). Q-830 closes with this change.

## Supersedes
None. Amends ADR-0089 decisions 1 and 5.
