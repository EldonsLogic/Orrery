# Session log: sec-026-invites-1231

Date: 2026-12-31
Author: eldon
Tool and model: claude-code (Claude Opus 5.6)
Plan IDs: SEC-026

## Summary
Invites: only a role for the whole company may invite, an open invite can be withdrawn, and invites end with the person who sent them and are no way back for somebody who left. Local branch, on top of #1237, to be pushed when the coordinator says so.

## Files touched
- `services/control-plane/identity/`: `invites.py` (withdraw, accept), `policy.py` (`permissions_for` with scopes), `repository.py` (`invite_refused`, `withdraw_invite`, `left_at`, the checks inside the writes), `models.py`, `revocation.py`, `errors.py` (texts for IDN-030 and IDN-031).
- `services/control-plane/members/directory.py`, `contracts/member-routes.json` and two web files: the list shows only invites that still let someone in; the example names a sender who is there.
- Tests: `test_sec026_invites.py` (new); others follow the new shape of the permissions and the time of leaving.
- `docs/decisions/ADR-0159` ("When an invite ends"), `ADR-0118`, `services/control-plane/README.md`.

## Decisions
- ADR-0159, "When an invite ends" (Proposed). The choices of the writer are listed there for both founders.

## Checks
- Tests first, seen red. Identity 1596 passed, members 65 passed, on the Mac. 25 conditions removed or weakened once each; a test failed every time.
- Not run: the web tests (`liveUsers.test.tsx`, `httpPort.test.ts`); this worktree has no web packages. GitHub runs them after the push.

## Tokens or cost
Unknown.

## Next step
SEC-026: push when told, then a read by another model. A reference and a route for withdrawing (gateway: partner's lane).
