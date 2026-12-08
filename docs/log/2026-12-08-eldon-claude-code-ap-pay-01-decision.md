# Session log: ap-pay-01-decision

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-033

## Summary
Applied Eldon's 2026-12-08 decision on action-policy row AP-PAY-01 in PR #601: who approves, separation of duties, break-glass and the recorded initiator for every `record_payment`. This is policy and schema text plus conformance vectors only, with no payment maths.

## Files touched
- docs/security/action-policy-table.md: AP-PAY-01 now names the approver (the tenant owner or an owner-granted finance approver) and the separation rule (SOD-DIFF against the recorded initiator, with no Q-41 owner self-approval). Break-glass is the owner's only, through section 8, with a written reason, audit-logged and reviewed afterwards. Every proposal records its initiator, which is the initiator in the section 5 hash. The founder decision is marked recorded, and enforcement fails closed.
- docs/architecture/record-ownership.md: section 6.5 rule 4 now names the decision. Section 8 point 8 is closed: live captures wait for a human approval and ADR-0027 is not superseded.
- contracts/business-operations.md: section 4.2 now says the approval store judges AP-PAY-01 at the read, from its own approval record (initiator, approver, roles, break-glass reason) and never from the call. Section 10 gains BO-C-052, and section 11 item 9 notes the decision.
- contracts/business-operations-conformance.json: every payment approval record now carries `initiator` and `approver`. New approvals APR-PMT-0920 to 0932 and vector BO-C-052 cover these cases (0930 to 0932 added after the advisor's final check):
  - Refused: the initiator approving their own proposal, a non-approver, break-glass by a non-owner, owner break-glass with a blank reason, an owner self-approval without break-glass, a record with no initiator, an agent approver, an agent initiator, and a record with no approver.
  - Passing: an owner approving a platform proposal, owner break-glass with a reason, and a finance approver approving an owner-initiated proposal.
- contracts/tests/test_business_operations_contract.py: the reference engine refuses ineligible payment approvals with `approval_required`, storing nothing. Only a `system` or `user` initiator is accepted.
- docs/decisions/ADR-0105 (Proposed): new decision 5, one more rejected alternative, and updated consequences. ADR-0096 (Proposed): the live-capture point is marked closed.

## Decisions
- Eldon, 2026-12-08: the AP-PAY-01 approver, separation, break-glass and initiator rules. They are recorded in ADR-0105 decision 5 (Proposed) and the policy table; no new ADR was needed because every rule fits existing table fields and section 8 break-glass.
- The request schema is unchanged: the initiator, approver and roles live on the approval store's record and are not caller-supplied (action-policy table section 2 principle 3).

## Checks
- contracts/tests: 482 passed. The vector failed before the reference-engine change. Six mutations each fail BO-C-052: dropping separation, the owner-only break-glass, the reason check, the human-approver check, the initiator-kind allowlist, and narrowing approvers to the owner.

## Reading to confirm
The only path that exists today is a platform-raised proposal. On it, one finance approver (or the owner) approves alone without break-glass, so rules 2 and 3 bind only for a human-initiated proposal. Eldon should confirm this reading in his line-by-line.

## Tokens or cost
Unknown.

## Next step
- Before go-live, SEC-020 or the tenant role model must add the finance approver role.
- Still to do on #601: the partner's re-review, then accountant and compliance review of AP-PAY-01.
