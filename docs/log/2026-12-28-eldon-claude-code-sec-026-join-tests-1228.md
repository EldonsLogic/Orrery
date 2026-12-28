# Session log: sec-026-join-tests-1228

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: SEC-026

## Summary
After main (6869b6d00) was joined into PR #1020, four staff desk tests of main (WEB-050) still ended staff sessions with the old one-argument call. They now use a real signed-in caller, as SEC-026 asks.

## Files touched
- services/control-plane/tests/packpublish/test_desk.py: two calls; the person ends their own sessions, which needs no ticket.
- services/control-plane/tests/packpublish/test_desk_failures.py: the same in the `caller_session_ended` case.

## Tests
- services/control-plane/tests: 3283 passed; packpublish alone: 199 passed.
- On a copy, with the session check taken out of `packpublish/desk.py`, exactly these four tests turn red.
- services/operate/tests: 6906 passed, 2 failed. The two pass on main 6869b6d00. They call `suspend_membership(person, tenant)` in the old form: `agui/test_updates_checks.py` line 67 and `agui/test_updates_rights.py` line 426. This session was not allowed to touch that folder.

## Findings of the own security review of the join
- Medium: main's roles now state what they hold for (`RoleInfo.scope_type`, ADR-0159). The checks of ADR-0118 (`_may_act_on` in `identity/revocation.py`) do not read it. An admin of one branch can end the sessions of, suspend or remove a member of the whole company, and an owner role for one branch can remove the only owner of the whole company. Shown on a copy with two trial tests. No route reaches it yet.
- Low: `import json` in `identity/service.py`, kept in the join, has no use left there.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
SEC-026: bring the two operate tests to the new call, then the review of the PR with another model, including the join and the finding about scope.
