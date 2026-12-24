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
- No founder decision. Built as ADR-0118 and Eldon's four answers in it say. What they leave open stays refused (listed in the ADR and the PR).

## Test runs
- GitHub at a61a88dca: 2269 control-plane tests pass, all checks green.
- Local, on a copy: each of 56 guards of this PR and #1002 taken out once. 54 turned a test red at once. One was covered by a neighbouring guard (a tenant closed while it is suspended) and one had no test (a dead session that ends its own sessions); both tests are added.

## Tokens or cost
Unknown.

## Next step
Review of both SEC-026 drafts, #1002 first. Then review-queue `claim`, the MFA factor changes and the pack `rollback_pin` on tickets (SEC-026).
