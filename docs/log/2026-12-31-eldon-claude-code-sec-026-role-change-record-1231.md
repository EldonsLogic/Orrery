# Session log: sec-026-role-change-record-1231

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: SEC-026

## Summary
PR #1046 answers the partner side's first full read (review 6573338193: security PASS, one Medium, eight Lows). The Medium was a missing record: both founders said on 2026-12-30 that an admin too may start a role change, and two accepted records said only an owner. ADR-0194 (Proposed) now says it. The eight Lows are closed in the same push. `main` is joined four times, last at `11a373c1d`, without a conflict.

## Files touched
- docs/decisions/ADR-0194-an-admin-may-start-a-role-change.md: new, with its line in INDEX.md. Who starts and who approves, what row `AP-PERM-01` says today, four member rules, the words of both founders with their links.
- docs/decisions/ADR-0118: the answers of 2026-12-30 in place of the four open questions; who helps a member without a second factor; the way out of a note that stays; line pointers.
- docs/open-questions.md: Q-975 (third question answered, second still open), Q-225 (the partner's answer), Q-149 (the partner's yes was a general one), Q-1032 (the second list, and Eldon's later answer).
- services/control-plane/identity/revocation.py: a store that fails while a suspension or lift is asked for is logged as `outcome_unknown` (IDN-087); the log names a role only once it matches the store's definition.
- services/control-plane/identity/service.py: an unused argument removed. No test for it, because nothing ever set it.
- services/control-plane/identity/errors.py: IDN-087 helps the person who asked too, English and Arabic.
- Tests: test_sec026_no_role_store_yet.py new (fails when a store defines `role_definitions` while Q-1032 is open); test_sec026_own_roles_and_owners.py. Written first; 11 were red on the old code.

## Decisions
- No founder decision in this session. ADR-0194 names three points in it that no founder was asked as a question of their own.
- No plan row names the second list of owners and admins, and none was added.

## Security pass by the author (RULES 42; a reader on another model still has to do theirs)
- An unknown result is never logged as a refusal, and a refusal by the store itself (an `IdentityError`) stays one. The request that may be saved still needs a second admin with a ticket, so nothing opens.
- A refused role change now leaves the person and the code in the company's log, and no longer the name that the caller sent. Known loss: the log of a refused try does not say which role was meant.
- The id of the other person in that log is still the caller's text, as in every act on a member.
- The test that holds role writers off reads Python source in this repo. A store outside it, in another language or built with `__getattr__` is not seen.

## Tests
- Local, on the joined tree: identity 1494, members and reviewqueue 425, all passed. The last join after that changes no file under `services/control-plane`.
- One new test was wrong at first: it counted the lines of the sign-in and of the ticket too. The code was right; the test now reads the lines of the request and refuses any refusal among all of them.
- On a copy: 7 guards of this round taken out once (three for the unknown request, three for the role name, one for "an admin may start"), each turns a test red.
- Not run locally, only on GitHub: the other control-plane suites, operate (with the tool authoriser) and studio. The computer was overloaded.

## Tokens or cost
Unknown.

## Next step
A read of `0d57f4c6b` to the head by another model (ADR-0164), then both founders' yes to ADR-0194 and to ADR-0118 as a whole. SEC-026 goes on with the list in the PR text.
