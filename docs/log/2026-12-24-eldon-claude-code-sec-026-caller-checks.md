# Session log: sec-026-caller-checks

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (Claude Opus 5.6, `claude-opus-5-6`, worker of the coordinator)
Plan IDs: SEC-026

## Summary
The identity core checks its own callers before it ends sessions, suspends or removes a member or suspends a tenant (ADR-0118); a tenant keeps an active owner, and a tenant suspension or its lift takes two staff admins with a single-use ticket each.

## Files touched
- services/control-plane/identity/revocation.py: new; the methods moved out of service.py, each with its caller checks, plus the two-person tenant suspension and lift.
- services/control-plane/identity/bindings.py: new; actions and digests of the tickets.
- services/control-plane/identity/service.py: `_live_member` and `_live_staff` split out; the unchecked methods are gone.
- services/control-plane/identity/repository.py, models.py: the owner check inside the write, `TenantChange`, `apply_tenant_change` (tenant row and request in one write); a tenant's status no longer changes through `set_tenant_fields`.
- services/control-plane/identity/errors.py: IDN-080 to IDN-087 with English and Arabic text.
- Tests: test_sec026_caller_checks.py and test_sec026_tenant_suspension.py new; older tests that used the unchecked calls as set-up go through the checked call or the store.
- docs: control-plane README, ADR-0118 "As built", ADR-0047 F2 (both Proposed).

## Decisions
- Built as ADR-0118 and Eldon's four answers in it say. What they leave open stays refused (listed in the ADR and the PR).

## Test runs
- GitHub at a61a88dca: 2269 control-plane tests pass, all checks green.
- Local, on a copy: each of 56 guards of this PR and #1002 taken out once. 54 turned a test red at once. One was covered by a neighbouring guard (a tenant closed while it is suspended) and one had no test (a dead session that ends its own sessions); both tests are added.

## Review round (Claude Sonnet 5.6 at 422ab6d6c: PASS, 1 Medium, 4 Low; #1002 merged first)
- Medium, closed: a suspension or lift applied after the sessions of the person who asked were ended. One rule for this and for the staff change now (`_requester_counts`, and `requester_row` inside the write).
- Low, closed: a saved change whose answer was lost was logged as refused. The store finds its own write again by a random id per try; an outcome that stays unknown is settled by the next approve call.
- Low, closed: a failed platform record dropped the tenant's record. Each is tried on its own and a missing one is written later.
- Low, closed: the owner who stays must have a second factor.
- Low, closed: `check_role_grant` and the unguarded removal of the owner role are in the list of what is left.
- Local, on a copy: the new tests were red on the code before this round. Taking the new guards out once showed one without a test (whose write it was, two windows of one person) and a gap beside it (another admin completes the log before the store looks again); both are closed with tests.

## Re-check (Claude Sonnet 5.6 at c63423b35: PASS, all five closed; 2 new Low)
- Low, closed: approving a finished request again answers "already done" (IDN-088, English and Arabic). Before, it said to send a new request.
- Low, closed: ADR-0118 names the gap between the last question and the write for the staff role, and what closes it.
- Recorded in ADR-0118: the answers to the three questions of #1020, on Eldon's general word; partner pending. Not built here.
- New in the list of what is left: nothing lists requests whose result record is still missing.

## Last look (Claude Sonnet 5.6 at 4c4c85fd0: PASS; 1 new Low)
- Low, closed: the second of two approvers at the same moment no longer reads "carried out and logged" while no result record exists. The answer is then IDN-087.

## An unsteady test (seen on #1009: `test_rq_sec026_race.py`, IDN-060)
- Not a race. A random test key can give the same six digits for two neighbouring 30-second steps (9 of 6.5 million keys in a trial). The service marks the later step as used, so the next code is refused. That is right in the product: the same digits never count twice, and the person waits for the next code.
- The test keys are now the same on every run (`mfa_helpers.py`); the rule itself has its own test (`test_mfa_totp.py`).

## Tokens or cost
Unknown.

## Next step
Review of both SEC-026 drafts, #1002 first. Then review-queue `claim`, the MFA factor changes and the pack `rollback_pin` and `sign_off` on tickets, a caller check for `check_role_grant`, the owner rule for taking the owner role away, a list of requests with a missing result record, and the three answers of ADR-0118 (SEC-026).
