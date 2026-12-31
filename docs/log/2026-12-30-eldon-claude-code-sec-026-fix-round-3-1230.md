# Session log: sec-026-fix-round-3-1230

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: SEC-026

## Summary
Third fix round on PR #1046, text only, after the read of `f2dd61489` to `d53d4f08a` by Claude Sonnet 5.6 (review FAIL on three Medium in the text of ADR-0118, security PASS, five Low). The record is cut: what identity guarantees about the last owner and what is open in its code, one property that every later writer of roles must hold, and the orders of acts that break it, as tests for the role store. How the property is held belongs to the SEC-024 records. Main is taken in with a clean merge.

## Files touched
- docs/decisions/ADR-0118: "Who changes roles in a company" and "The last owner" in place of three sections; four questions for the founders in place of fourteen; stays Proposed.
- docs/open-questions.md: Q-149, Q-225 and Q-975 take the questions that nothing in this PR waits for.
- services/control-plane/README.md: the same facts, shorter.
- services/control-plane/identity/revocation.py, services/control-plane/members/directory.py: one docstring each; no code changed.

## Decisions
- No founder decision. That the record names a property and leaves the way to SEC-024 is the coordinator's direction.
- ADR-0087 needs an addition: its last-owner rule counts assignments and does not see who can sign in.

## Security pass by the author (RULES 42; it replaces no read)
- Compared with ADR-0060 items 6, 9, 10 and 14 and ADR-0087 sections 3 and 6: ADR-0118 allows nothing that they refuse. Two places where the code is not at the accepted text are named and asked: an admin may start a change of roles, and acts that take access away wait for the role store.

## Tests
- control-plane, with main taken in: 4353 passed. Docs, hygiene, secrets and plan independence: OK. `merge-bookkeeping` stays red for the older merge `6aab95ff4`, which was resolved by hand; the merge of this round passes it.

## Tokens or cost
Unknown.

## Next step
A read of the new head by a reader on another model than the author's (ADR-0164), then the four questions in ADR-0118. SEC-026 goes on with the list in the PR text.
