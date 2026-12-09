# ADR-0117: Who may migrate a tenant's frozen Blueprint revision

Status: Proposed
Owner: eldon
Approved by: pending (both founders; partner review and a security review required, since this touches auth and tenancy)

## Context
Q-87 (GOV-075 answers, BPL-047, #469) decided that only the control plane may migrate a frozen (non-draft, pre-live) Blueprint revision. It must act for a staff operator with a step-up sign-in and an audit record, the grant must be single use, and the migrated revision goes back to `draft` for approval again. #641 builds the issuer, the verifier and the runner in `services/control-plane/blueprintmigration/`. Building them required auth and tenancy choices that no decision record covers yet. The line-by-line review of #641 asked for them to be recorded here.

## Decision (proposed; each point is open for the founders)
1. **Staff role `blueprint_migrator`.** Only a staff human holding this role may issue or use a migration grant. It joins the staff role set of ADR-0049 (Q-440). It is assigned explicitly and never by default; a founder or `platform_admin` does not get it automatically.
2. **Support scope `blueprint.migrate`.** The staff member needs a support grant (ADR-0007 item 7) with this scope. It is the first support scope any code enforces. On approval, the owner should see that it lets staff migrate a frozen revision of theirs and reset it to `draft`.
3. **The support grant is the tenant binding.** The tenant comes from an owner- or admin-approved support grant for that staff member, never from a caller argument. The service reads the stored revision from the tenant's document store itself; no caller-supplied document, build state or result is trusted.
4. **One grant covers the tenant, not one revision.** An approved support grant covers every frozen Blueprint and revision of the tenant while it lasts (up to four hours). Each migration grant is bound to one Blueprint id, revision, source content hash and target version. Open: should the owner's approval name the Blueprint and revision?
5. **No second staff member.** The same staff member requests the support grant, issues the migration grant and uses it; the owner's approval is the only second person. Open: should a second staff member approve, as for restricted staff changes?
6. **Step-up and session.** One sign-in (subject and sign-in time) issues one grant. Use and save need the same live session, support grant, role and a fresh step-up.
7. **Audit.** Every step is written to the tenant's audit chain before the change it records: `grant_issue_requested`, `grant_issued`, `grant_used`, `save_requested`, `saved` (or `save_failed`). The source and result content hashes are part of the record.

## Alternatives rejected
- Trust the caller's copy of the revision: the grant would then allow storing any draft content under the revision's id, not migrating it (review item 1).
- A tenant argument without a support grant: the tenant would be the caller's word.
- A plain flag or a grant object without a verifier: Q-87 rejected both.

## Consequences
- Until the founders accept this, #641 stays unmerged or merges with these points marked open; no route may call the service.
- Before any route, SEC-008 must deliver real record and document stores (atomic conditional writes), a reconcile path for a record left in `saving`, a real import path for the Blueprint package, and a decision on whether the replaced revision is kept as history.

## Supersedes
none
