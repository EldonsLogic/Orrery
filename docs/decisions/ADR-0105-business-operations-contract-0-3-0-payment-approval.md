# ADR-0105: Business-operations contract 0.3.0: a human approval for every `record_payment`

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: security review by a different model, the partner's review and Eldon's line-by-line on PR #601)

## Context
[ADR-0089](ADR-0089-business-operations-contract.md) (Proposed) set the [business-operations contract](../../contracts/business-operations.md) at 0.1.0 ([ADR-0100](ADR-0100-business-operations-default-ignorable-refusal.md) then moved it to 0.2.0 for the default-ignorable refusal), with approvals for invoice submission and payroll posting only; `record_payment` needed none. ADR-0027 makes every ledger posting a human-approved floor action, and [record-ownership.md](../architecture/record-ownership.md) section 6.5 rule 4 applies it to every `record_payment`, from a reconciliation proposal or a live capture alike, because the engine side cannot tell one from the other (Q-830, [ADR-0096](ADR-0096-record-ownership-outbox-and-provider-reconciliation.md)). `contracts/README.md` asks for an ADR that states a breaking minor and links the diff. This ADR amends ADR-0089 decisions 1 and 5 for 0.3.0; ADR-0089 gets only pointer clauses to it.

## Decision
1. The contract moves from 0.2.0 (ADR-0100, DSC-031, PR #587) to 0.3.0 (plan row DSC-033, PR #601). The bump breaks 0.1.0 and 0.2.0 callers, which the contract allows while the major is 0: a 0.1.0 or 0.2.0 call is refused with `unsupported_contract_version` (BO-C-017).
2. `record_payment` requires `approvalId`: the id of the approved posting proposal, derived from the provider fact and stable across approval rounds. The approval's subject is the payment's natural key (`providerRef` + `providerPaymentId`). The states that pass, expiry judged at the read from a trusted clock (an approval at exactly its expiry is expired) and every refusal storing nothing are in contract section 4.2; the governing policy row is AP-PAY-01 in [action-policy-table.md](../security/action-policy-table.md).
3. The digest is computed engine-side and never sent by the caller. The approval service digests the 4.2 projection (`operation`, `providerRef`, `providerPaymentId`, `partyRef`, `amount`, `currency`, `receivedAt`, plus `invoiceRef` when present; RFC 8785) over exactly the figures it shows the approver; the engine side recomputes it from the call and refuses a mismatch with `approval_required`.
4. Check-order exception, for `record_payment` only: the existing-effect check (`duplicate_effect`, `natural_key_conflict`) runs before the approval check (contract section 4.3 rule 1). Both answers store nothing, so nothing posts without an approval; the payments connector, the payment's only writer, learns only what it already knows.
5. Who may approve (row AP-PAY-01, founder decision recorded: Eldon, 2026-12-08): the tenant owner, or a finance approver role the owner grants; the person who initiated a payment proposal never approves it; only the owner may approve without a second person, through break-glass with a written reason, every use audit-logged and shown for review afterwards; every posting proposal records its initiator. The approval store judges this at the read from its own approval record, never from the call, and anything else is `approval_required` with nothing stored (contract section 4.2, BO-C-053). The request schema does not change: initiator, approver and roles are not caller-supplied.
6. How many approve (row AP-PAY-01, partner decision recorded: sayegh9, 2026-12-08, in line with the R3 default control): one approver up to a payment threshold the company sets, a second, different approver above it; neither may be the initiator. The threshold is a tenant setting, never a figure in code, held as an integer in one currency's minor units; the approval store compares the payment amount with it exactly as integers in minor units, refuses a payment in another currency, and treats an unset or malformed threshold as needing two approvers for every payment (fail closed). Owner break-glass (decision 5) still lets the owner approve alone at any amount (contract section 4.2, BO-C-054 to BO-C-056).

## Alternatives rejected
- Rewrite ADR-0089's decisions in place: rejected; ADR-0089 gets only pointer clauses, and this amending ADR records the break and the exception on their own.
- Keep `record_payment` without approval for live captures: contrary to ADR-0027 as written; Eldon kept ADR-0027 as written on 2026-12-08 (record-ownership.md section 8 point 8, closed).
- Initiator, approver or roles in the `record_payment` request: caller-supplied identity (action-policy table section 2 principle 3); the approval store's own record carries them.
- Caller-supplied digest: a caller could approve one set of figures and post another.
- One approver for every payment whatever the amount: rejected by the partner on 2026-12-08; above a company-set amount a second approver is the R3 default and a standard finance control.
- Converting a payment into the threshold's currency: rejected; exchange rates are not deterministic at approval time, so a payment in another currency is refused.
- Approval before the existing-effect check for payments too: a payment redelivered with other figures would answer `approval_required`, since one fact has one proposal (record-ownership.md section 6.5 rule 1) and no approval exists for the new figures, so the `natural_key_conflict` money-discrepancy signal would be unreachable.

## Consequences
- Every `record_payment` waits for a human approval (Eldon, 2026-12-08). A sole owner with no finance approver approves platform-raised proposals at or below the threshold directly; a proposal the owner initiated, or one above the threshold, needs a finance approver (two above the threshold when the owner initiated it) or owner break-glass.
- Each tenant must set its payment threshold before payments go live; until it does, every payment needs two approvers (partner, 2026-12-08).
- 0.1.0 and 0.2.0 callers must move to 0.3.0; no engine side exists yet, so nothing deployed breaks.
- No `record_payment` posting goes live before AP-PAY-01 is accepted (contract section 11 item 10); its approver, separation, break-glass and initiator rules are decided, and the finance approver role must be added to the tenant role model (SEC-020) first. Q-830 closes with this change.

## Supersedes
None. Amends ADR-0089 decisions 1 and 5.
