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

## Round 2, after the review at 48caa7f75 (local, Claude Sonnet 5.6)
- ADR-0159: the partner's answer to question 4 is open; it was written as given.
- A new invite waits until the old roles of a former member are gone (both founders, IDN-093). It is not used up by waiting.
- The invites of a stolen account end in the write that ends its sessions: reason `compromise`, and signing out everywhere.
- Using an invite and joining are one write, which also asks for the end time. The log line of a withdrawal has a short mark of the invite. Texts and the record say what a paused sender, a second account and a suspended company mean.
- Tests first, seen red. Identity 1611 passed, members 65 passed, on the Mac. 18 more conditions removed or weakened once each: a test failed every time, one of them only after a test was added.

## Round 3, after the approval of c27c1409b (five Lows), local
- #1237 at 1cff4c98 and `main` at afeab3f7f joined; the one conflict was in `docs/decisions/INDEX.md`, both new rows kept.
- The invites of a sender are judged by session version and no longer by the clock, so none slips past a sign-out (L1). Two sign-outs have a test (L2). A former member who waits is in the log of the company (L3). ADR-0159 quotes the cost whole (L4) and names the risk after a lift (L5).
- ADR-0194: the two Lows of the read of #1237.
- `services/operate/tests/channels/test_channels_phone.py`: the test of two places waits for the state it asserts and lets each answer go by hand; it had failed once on a slow GitHub machine.
- Tests first, seen red. Identity 1621 passed, members 65 passed, `test_channels_phone.py` 135 passed, on the Mac. 13 conditions of the invites removed or weakened once each: a test failed every time. The test of two places passed 50 times quiet and 50 times under load; it fails with one place, with three, and with a third given out later.

## Round 4, the partner's side read #1237 at 1cff4c98 (Claude Sonnet 5.5, approve; five Lows and nits)
- #1237 was joined with `main` only; everything here is on the invites branch.
- L1: tests that the member whose role it is does not count as the owner who takes part, and store cases for a paused starter and for held-back owner roles.
- L2: identity judges a role in both its forms, as the company defines it now and as the member holds it, like the store. Before, an admin could start taking a role that had got admin rights since, with no owner there, and the member's sessions ended. Of the two ways this is the safer one.
- L3 to L5: the lock, the window of the sign-in answer and the second factor in ADR-0194; the guard finds a TypeScript or JavaScript store; the action policy table says what the engine's copy lets through.
- Nits: `well_formed` checks the name and the items of `functions`.
- Q-975, fifth: Eldon's answer is recorded; the partner's is open, `contracts/build-states.md` is unchanged.
- Tests for L2 and the nit first, seen red; those of L1 hold what was already so. Identity 1636 passed, members 65 passed, on the Mac. 14 conditions removed or weakened once each: a test failed every time.

## Round 5, after the read at 8d9fd066c (Claude Sonnet 5.6, fix first; one Medium, four Lows)
- M1: a removal is one write now. Before, it ended the refresh tokens and raised the session mark first, so one that was refused in its last step left a member whose later invites let nobody in. An invite is judged by its sender's row alone.
- L1: an invite of a version above the sender's row, or of none, is refused. L2: a badly stored role stops a role change and no longer the end of a member's access. L3: the owner rule (IDN-081) asks both forms of a role. L4: a sentence in ADR-0159 for whoever builds the route.
- Every step at which a removal, leaving, a suspension, a sign-out, a role change or a joining can stop was cut in a test (`test_sec026_stopped_halfway.py`); the table is in ADR-0118. Found with it and put right: signing out everywhere stopped at the first company whose row could not be written, and ended a sign-in made right after it; taking an owner role ended sessions while the company's roles could not be read.
- Tests first, seen red. Identity 1715 passed, members 65 passed, on the Mac. 25 conditions removed or weakened once each: a test failed every time.

## Round 6, after the read at bae699830 (Claude Sonnet 5.6, approve; one Medium, four Lows)
- M1: signing out everywhere marks the time on the person first, one row for all companies. Invites from sign-ins until then let nobody in, also where the sessions could not be ended, and such a session sends no new one. The company where it failed gets a line that names what is left, the caller gets IDN-094 with what to do, and `docs/security/incident-response.md` has the steps.
- L1 and L2: each company, and each refresh token, is tried on its own; the first error comes at the end. L3: both forms of a role need a scope. L4: the store takes the time of leaving inside the write.
- Tests first, seen red. Identity 1747 passed, members 65, `test_channels_phone.py` 135, on the Mac. 24 conditions removed or weakened once each: a test failed every time.

## Tokens or cost
Unknown.

## Next step
SEC-026: push when told, then a read by another model. A reference and a route for withdrawing (gateway: partner's lane).
