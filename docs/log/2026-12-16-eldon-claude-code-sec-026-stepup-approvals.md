# Session log: sec-026-stepup-approvals

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-026

## Summary
Wired the ADR-0047 F2 action-bound step-up into the first approval path: a staff support-grant approval now spends a single-use ticket bound to the approver's session, the action `support.approve`, the grant id and a server-computed SHA-256 of the stored grant. The 5-minute time window no longer approves it. The row stays doing.

## Files touched
- services/control-plane/identity/support.py: `APPROVE_ACTION`, `support_grant_digest`, an injected `step_up` redeemer (missing = IDN-064, fail closed), `approve(..., step_up_ticket)` redeems after the role checks and before the compare-and-set.
- services/control-plane/tests/identity/test_sec026_stepup_approvals.py: new; written first, against the real MfaService (no ticket, replay, other action, other grant, wrong digest, grant changed after minting, other session, expiry, no redeemer, digest coverage).
- services/control-plane/tests/identity/conftest.py: `enable_step_up` and `ticket` helpers.
- services/control-plane/tests/identity/test_support.py, test_hardening.py, test_review_fixes.py: existing approvals pass a ticket.
- services/control-plane/identity/mfa/service.py: empty session id refused; audit detail is `action target`.
- services/control-plane/tests/blueprintmigration/conftest.py: its support-grant helper mints a ticket (recovery codes, so the clock does not move).

## Delegated tasks
- Advisor (Opus) before the approach: support approve only in this slice; staff-change approve has about 110 test call sites and would pass the 400-line limit; revoke stays on the time window (it only removes access); no services/operate approval calls step-up today (memory admin reveal stays off until an ADR gives it a claim type).
- Security review (Sonnet agent) of commit d5fd425c: no high or medium defect. Fixed: grants never bind an empty session id (mfa/service.py, defence in depth: verified claims cannot carry one), the redeem and grant audit details name the target, the order test proves a real ticket survives a role refusal, burn asserted on wrong digest, recovery-code guard in the migration fixture. Left as is: the ticket helper moves the clock 30 s (noted in its docstring).

## Decisions
- None new: implements ADR-0047 F2 as accepted.

## Tokens or cost
Unknown.

## Next step
SEC-026: the same wiring for `approve_staff_change` (split `_restricted_caller` so request paths keep the window), `set_tenant_mfa_for_all`, and, in their own lanes, review queue, feature flags and blueprint migration. KMS key store and the staff-role ADR stay gated.
