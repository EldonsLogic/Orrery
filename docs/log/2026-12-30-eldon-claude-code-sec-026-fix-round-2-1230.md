# Session log: sec-026-fix-round-2-1230

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: SEC-026

## Summary
Second small fix round on PR #1046, after the read of `4ba9bb504` to `f2dd61489` by Claude Sonnet 5.6 (review FAIL on one Medium in the text of ADR-0118, security PASS, 4 Low). ADR-0118 now says what the code does not close about the last owner and what the role store and identity have to guarantee; one of the three cases is closed in the code.

## Files touched
- services/control-plane/identity/revocation.py: if nobody is found who could stay as owner and the roles of another member cannot be read, a removal, a suspension, a leave and the taking of an owner role are refused (IDN-012).
- services/control-plane/identity/errors.py: IDN-090 is true for a company with one owner, IDN-089 names the vowel marks; English and Arabic.
- services/control-plane/tests/identity: four new tests, seven cases; one older test expects IDN-012 in place of IDN-082 when the roles of the only other owner cannot be read.
- docs: ADR-0118 (stays Proposed), control-plane README.

## Decisions
- No founder decision. Two disagreements with accepted text are written down as open questions for both founders, with a recommendation: who may start a change of roles (ADR-0060 item 6 against point 3 of "Yes to all 9"), and whether a removal, a suspension and signing somebody out may wait while the role store is down (ADR-0060 item 9 against the code).
- ADR-0087 (Accepted 2026-12-30, #1175) gives the role store a database of its own, so the old condition "one transaction" could not be met. The condition is now that the acts of one company take turns, over both stores.

## Security pass by the author (RULES 42; it replaces no read)
- Tried with a script outside the repo, on the in-memory store built to the conditions: about 98,000 orders, none leaves a company without an owner who can sign in. With one condition left out the case is found again; the numbers are in ADR-0118.
- Found on the way, in no earlier read: a member who takes away their only second factor while they become the only owner, and a role store that answers "no roles" for an owner whose change is not in effect yet. Both are conditions in ADR-0118.
- Not tried: an act that stops halfway, role writes that no person asks for, a real store.

## Tests
- control-plane: 4035 passed. On a copy, the three changed guards taken out once each: a test turns red each time.

## Tokens or cost
Unknown.

## Next step
A read of the new head by a reader on another model than the author's (ADR-0164), then the 14 open questions in ADR-0118. SEC-026 goes on with the list in the PR text.
