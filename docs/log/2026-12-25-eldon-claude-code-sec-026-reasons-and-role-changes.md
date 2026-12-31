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
- Beyond the text of ADR-0118, and marked so there: a ticket for every role change, only an owner gives or takes the owner role, and one platform admin takes a staff role other than `platform_admin` away. The last one does nothing yet, because no role store offers the removal.

## Test runs
- Local: the identity tests, 939 pass.
- Local, on a copy: each of 41 new guards taken out once; 39 turned a test red. Two had no test of their own (a role for a paused or switched-off member, an unknown staff account); both tests are added and turn red now.

## Review round (Claude Sonnet 5.6 at 1c33349f2: PASS, 1 Medium, 3 Low)
- Medium, closed: one admin could take `platform_admin` from all others. That role is refused until two people can do it.
- Low, closed: the owner limit was stated too narrowly. An owner who steps down is now marked in the same write and no longer counts as the owner who stays; what the mark cannot cover, and what must hold before anything writes roles, is in ADR-0118 and the README.
- Low, closed: requests that nobody can approve any more are not in the list.
- Low, closed: the log gets the intent before a staff role goes, and afterwards what really happened.
- Recorded in ADR-0118: answers A, B and C, on Eldon's general word; partner pending. Only the refusal of A is built here.
- Local, on a copy: 17 of the new tests fail on the code before this round. Each of the 24 guards of this round taken out once turns a test red; one of them (suspended and reopened since the request, for the list) only after its test was added.

## Tokens or cost
Unknown.

## Next step
Review of #1002, #1020 and this PR, in that order. Then review-queue `claim`, the MFA factor changes and the pack `rollback_pin` and `sign_off` on tickets (SEC-026).

## 2026-12-27: Eldon's answer written down
Tool and model: claude-code / claude-opus-5-6. Words only: ADR-0118, the three questions asked in #1046. What the table shown to Eldon does not name is listed there as open for Eldon; the partner has not answered. The three questions asked in #1020 are unchanged.
