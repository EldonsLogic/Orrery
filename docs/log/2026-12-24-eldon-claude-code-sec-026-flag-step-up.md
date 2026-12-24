# Session log: sec-026-flag-step-up

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (Claude Opus 5.6, worker subagent of the coordinator)
Plan IDs: SEC-026

## Summary
Restricted feature-flag acts (`propose`, `approve`, one-person `release_kill`) spend a single-use step-up ticket bound to the act, its target and what the person was shown (ADR-0047 F2); the 300 s sign-in window and its spent-sign-in list are gone from the module.

## Files touched
- services/control-plane/featureflags/stepup.py: new; the three bindings (action, target, digest) and the log reference of a ticket.
- services/control-plane/featureflags/admin.py: `step_up` port, `step_up_ticket` on the three acts, `_redeem`; the window check removed.
- services/control-plane/featureflags/store.py: `take_proposal(pay=)` asks for payment before it removes the proposal; `consume_step_up` removed.
- services/control-plane/featureflags/model.py: `AuditRecord.step_ups`, `Proposal.step_up` (log references only).
- services/control-plane/tests/featureflags/: test_flags_sec026_stepup.py new; the shared world has a real MfaService and a client that mints tickets; four old-window tests rewritten.
- services/control-plane/README.md: feature flags section, exact fields of each ticket.

## Decisions
- No new decision; ADR-0047 F2, Q-155 and Q-455 ask for this.
- Propose and release tickets name the kill epoch shown, as `clear_hold` names the head seq: a ticket from one incident cannot serve the next.
- A refused ticket leaves the proposal open; before, a refused step-up used the proposal up.

## Checks
- Control-plane suite 1774 passed; each rule removed once on a copy turns a test red. The rule check found one weak test (two proposals that also differed in expiry); it now uses two proposals that differ only in their id.

## Tokens or cost
Unknown.

## Next step
- SEC-026: review-queue `claim`, staff-change approval and blueprint migration still use the 300 s window.
- Outside this slice's paths and now out of date: `services/control-plane/README.md` identity section and ADR-0047 F2 "as built" still list feature flags as on the window.
- The approver's screen needs a read of an open proposal to show it and mint its ticket; none exists yet.
