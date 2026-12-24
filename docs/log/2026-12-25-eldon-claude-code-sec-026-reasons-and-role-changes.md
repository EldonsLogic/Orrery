# Session log: sec-026-reasons-and-role-changes

Date: 2026-12-25
Author: eldon
Tool and model: claude-code (Claude Opus 5.6, `claude-opus-5-6`, worker of the coordinator)
Plan IDs: SEC-026

## Summary
The three answers in ADR-0118 are in code, whoever changes a role in a tenant is checked like whoever removes a member, and a platform admin sees which suspension requests still need something. Stacked on #1020.

## Files touched
- services/control-plane/identity/revocation.py: a member may leave on their own; the reason of a suspension; `check_role_grant` (moved from service.py, now with a caller, a ticket and the owner rule) and `check_role_removal`; `remove_staff_role`; `waiting_tenant_changes`.
- services/control-plane/identity/reason.py: new; the check of a written reason, moved out of support.py unchanged, plus a smallest length.
- services/control-plane/identity/audit.py, models.py, bindings.py: a field of its own for the reason, refused on a record that a tenant can see; both suspension digests are v2 with the reason; digests for role changes.
- services/control-plane/identity/repository.py: `put_membership` only adds, `put_person` never changes `active` or `mfa_enrolled`, `delete_membership` is gone; the unchecked writes are for tests only.
- services/control-plane/identity/errors.py: IDN-089, texts for IDN-013 and IDN-014, a wider text for IDN-081, in English and Arabic.
- Tests: test_sec026_reasons_and_roles.py new; older tests that overwrote rows use the unchecked test writes.
- docs: control-plane README, ADR-0118 "As built" (still Proposed).

## Decisions
- No new decision. The three answers stand in ADR-0118 on Eldon's general word; partner pending.
- Beyond the text of ADR-0118, and marked so there: a ticket for every role change, only an owner gives or takes the owner role, and one platform admin takes a staff role away. The last one does nothing yet, because no role store offers the removal.

## Test runs
- Local: the identity tests, 939 pass.
- Local, on a copy: each of 41 new guards taken out once; 39 turned a test red. Two had no test of their own (a role for a paused or switched-off member, an unknown staff account); both tests are added and turn red now.

## Tokens or cost
Unknown.

## Next step
Review of #1002, #1020 and this PR, in that order. Then review-queue `claim`, the MFA factor changes and the pack `rollback_pin` and `sign_off` on tickets (SEC-026).
