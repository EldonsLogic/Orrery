# Session log: sec-026-round-3-1228

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: SEC-026

## Summary
One round on PR #1020 that closes the four Lows of the read of `411acdb43` (code and security PASS), its test gap, its note on the clock and one README clause.

## Files touched
- services/control-plane/identity/tokens.py, support.py: `log_place` says whose log an act on a support visit goes to: the company of the visit for our staff, a customer's own company, the platform log for claims that identity did not make. Asking for a visit and using one follow it now, as approving and ending do. A customer who tries is named in their own company's log.
- services/control-plane/identity/support.py: approving or ending the visit of another company answers IDN-042, as for a visit that does not exist, with the same reads. The clock is read again after the ticket, for the 24 hours and for the time of the approval.
- services/control-plane/identity/repository.py, mfa/service.py: `bump_staff_session` requires `actor`; the MFA service says None, because it only ends a person's own sessions.
- services/control-plane/identity/errors.py: the text of IDN-042, English and Arabic, names what ends a request (turned down or ended, 24 hours without a yes, a suspension) and is true while the stored state is still PENDING.
- services/control-plane/README.md (the `audit.py` line), docs/decisions/ADR-0118 (Proposed), "As built", item 7: the same rules.
- Tests: more in test_sec026_log_place.py and test_sec026_actor_in_write.py; test_hardening.py pins the five waiting requests; the tests that end staff sessions through the store name None.

## Decisions
- The text was changed and not the state: marking dead requests as over would need a new state and a store step.
- A decision on a visit with claims that identity did not make goes to the platform log now. It was a refusal without a name in the log of the visit's company; one rule holds for all four acts.
- An approval that identity answers late starts its duration when it is written, not when it was asked for.

## Security review of the own diff
Looked at: what a customer can still learn from the answer (code, text, log record and reads are the same for a visit of another company and an unknown id), that a refusal costs no ticket, that our staff stay visible to the company also with an ended sign-in, that no text of the call reaches another company's log. No finding.

## Tests
- Red before the code: 17 tests. On a copy, 14 changes that each take one fix out or weaken it: 13 turn a test red. The one that does not only adds a read of the visit that is the same for an existing and a missing one, so the answer stays equal.
- `services/control-plane/tests`: 3616 passed. `services/operate/tests` and `services/operate/memory/tests`: 7082 passed, 3 skipped. `services/studio/tests`: 5070 passed.
- Docs, hygiene and plan-independence checks: OK.

## The red merge-bookkeeping check
It names four joins, all from before the last three: `a61a88dca`, `a4f77ac08`, `a4f77f175` (the branch of #1002, which is on main now) and `153618f2a` (main). Their clashes in ADR-0047, the README and `identity/service.py` were resolved by hand. The report is true, and only a rewrite of the history would clear it. The last three joins of main pass.

## Tokens or cost
Unknown.

## Next step
SEC-026: two reviews of PR #1020 at the new head, each with a model other than the author's (ADR-0164), then both founders' decision and their answers to the questions in the PR text. #1046 takes over the arguments that the PR text lists.
