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
- Review round: admin.py (`_noted`, ids per kind, disabled proposer), store.py (`take_proposal` asks identity without its lock), test_flags_sec026_review.py new, control-plane README and ADR-0047 F2 "as built" (status Proposed on main, so edited in place).

## Decisions
- No new decision; ADR-0047 F2, Q-155 and Q-455 ask for this.
- Propose and release tickets name the kill epoch shown, as `clear_hold` names the head seq: a ticket from one incident cannot serve the next.
- A refused ticket leaves the proposal open; before, a refused step-up used the proposal up.

## Review round (security review of e7f6beccc by Claude Sonnet 5.6: PASS, 1 Medium, 5 Low, 5 Info)
- Medium, closed: a `global` or `percent` proposal with a tenant or user id, and a `tenant` one with a user id, is `FLG-003` before the ticket. An open proposal of that shape is refused at approval too, before the ticket; it never applies and expires after 15 minutes.
- Low 1, closed: no lock is held while identity answers (same person, ticket). The row, its expiry, the flag's rules and the kill epoch are checked again afterwards; a change in between applies nothing and the ticket stays spent (fail closed). Two approvers paying at once: one applies, the other loses a code.
- Low 2, closed: every refusal or error from the payment on is noted once with the ticket's short hash and `step_up_paid`.
- Low 3, known limit in the README: any staff human can hold releases back by engaging kills; binding a release to its own target is a design change (docs/security/money-kill-release.md section 2).
- Low 4, closed with the existing staff lookup: the proposal of a disabled person is `FLG-015`, before the ticket.
- Low 5, closed: README identity section and ADR-0047 name what is wired now.
- Info: whole-row compare-and-set (store docstring), matching the two logs and `FlagError.reason` (README) written down. Left as is: a full quota is found after the spend (now with a trace); the red engine-image scan is not from this branch.

## Checks
- Control-plane suite 1774 passed; each rule removed once on a copy turns a test red. The rule check found one weak test (two proposals that also differed in expiry); it now uses two proposals that differ only in their id.
- Review round: control-plane suite 1822 passed. Tests first: 45 new cases against the old code gave 44 failed, 1 passed (`propose` never asked identity under the lock); 3 cases for a clock that breaks after the payment came later. Each rule removed once on a copy: 34 of 34 turned a test red.
- Three cases of `test_approve_ticket_is_bound_to_what_the_approver_was_shown` changed a row into a shape that is now refused before the ticket; they start from other proposals now, so that only the ticket can refuse them.

## Second review round (re-check of 46872934b by Claude Sonnet 5.6: PASS, 2 new Low)
- R1, closed: once identity has answered the payment, and before anything is written, `approve`, `propose` and `release_kill` ask for the caller's session, token and role again; `approve` also asks whether the proposer is still active. A change in between applies nothing, is noted once with `step_up_paid`, and the ticket stays spent. The proposal's expiry is checked after these questions, because they may take time too.
- `propose` had the same gap (a proposal by someone who had just lost the role or the session, and for a release a sealed record of it) and is closed with the same call.
- `engage_kill` has no such gap: it asks for no ticket, and the check of its own caller is the last question before the write. Unchanged.
- A proposal whose flag rules or kill epoch moved while identity answered is now refused (`FLG-040`) instead of returned dead: a returned one costs the second person a code for something that can never apply, and holds a slot. A kill that lands later voids it at approval, as before.
- R2, closed: ADR-0047 (still Proposed on main), the README and money-kill-release.md rules 3 and 5.
- Time limit: a feature-flag test that waits 20 s fails by name and ends the run there (`conftest.py`, SIGALRM, Linux and macOS); before, a lock never given back held CI until the job limit of 60 minutes.
- README, before any route: a lost code is explained in plain words, an approver can read an open proposal, and whether `approve` asks for the proposer's role again is settled.
- Tests first: 20 failed, 142 passed against the old code. Now 421 feature-flag tests and the control-plane suite, 1841, pass. Each new rule broken once on a copy: 24 of 24 red. With a lock put back (5 ways) the run ends red after 8 to 28 s; with the time limit taken out it was still hanging after 75 s.

## Tokens or cost
Unknown.

## Next step
- SEC-026: review-queue `claim`, staff-change approval and blueprint migration still use the 300 s window.
- The approver's screen needs a read of an open proposal to show it and mint its ticket; none exists yet (written in the README as a condition for any route).
- The proposer's role is not asked again at approval, only whether the account is active.
