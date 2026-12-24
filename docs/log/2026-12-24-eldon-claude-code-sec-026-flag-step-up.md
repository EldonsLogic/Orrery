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

## Third round: two people lift a safety stop (both founders, 2026-12-24, comments on PR #935)
Worker subagent of the coordinator, Claude Opus 5.6. `main` (db82adf99) merged first, in its own commit, without a conflict.
- **Which stops:** the code's own list. A kill on a flag of `RESTRICTED_CATEGORIES` (`agent_authority`, `money`, `compliance`), on a tenant or on the platform. Until now one person could lift the first and the last of the three categories. A kill on a standard (`rollout`) flag is still lifted by one person with a ticket; the founders were asked about risky features only.
- **How:** the existing `propose` and `approve`, no second mechanism. The request keeps its reason, 15 minutes, single use and the kill epoch; the lift is one sealed record with both names, the request another, joined by the first ticket reference.
- **New:** a stop that is on can be set again; that is recorded and ends every open request (before, the second press wrote nothing and a request made earlier still lifted the stop). A press that meets another write is tried again, up to 5 times, and a refused press is noted. `withdraw_release` takes a request back. At approval the person who asked must still be active, with no sessions ended, and hold the role, and the same-person question is asked again after the payment.
- This closes Eldon's answers 4 and 9 and points 1 to 4 of the next-slice list in the line-by-line of 05:32Z, and the partner's L1 (two more paths on the 300 s window named) and L2 (README says where an expired enable proposal is traced).
- **With one holder of the role** the stop stays on. Written in docs/security/money-kill-release.md section 2.
- Decision recorded in ADR-0047 F2 (Proposed, edited in place); ADR-0076 item 12 (Accepted) is unchanged and this goes further than it asks. No open question existed for this.
- Tests first: 75 failed, 26 passed against the old code (`test_flags_sec026_two_people.py`). Now 524 feature-flag tests pass. Each rule broken once on a copy: 37 of 37 turn a named test red. Older tests in which one person lifted a stop on a restricted flag use a standard flag now. An older service-token test used an ended session, so it did not show that the kind is refused; it does now.
- Left for the next slice: points 5 to 8 of the same list (a void request or a full quota costs a code; an unrelated flag change makes a one-person release fail; the refusal line names the target; four more README conditions before any address).

## Tokens or cost
Unknown.

## Next step
- SEC-026: review-queue `claim`, staff-change approval and blueprint migration still use the 300 s window.
- The approver's screen needs a read of an open proposal to show it and mint its ticket; none exists yet (written in the README as a condition for any route).
