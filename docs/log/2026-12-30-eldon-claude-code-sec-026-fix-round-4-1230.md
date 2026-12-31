# Session log: sec-026-fix-round-4-1230

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: SEC-026, SEC-024

## Summary
Fourth small round on PR #1046, text only, after the read of `d53d4f08a` to `4c021f27f` by Claude Sonnet 5.6 (review FAIL on one Medium in ADR-0118, five Low, security PASS). ADR-0118 said that the SEC-024 records decide how a company keeps an owner who can sign in. No record does. It now says which part ADR-0087 covers and that both founders have to decide the rest, and the question has a row of its own.

## Files touched
- docs/decisions/ADR-0118: the sentence above; ending a support visit is named among the acts that wait for the role store; the cases that ADR-0087 itself makes are listed in full; orders 2 and 3 are about a removal or a suspension, a leave is refused there. Stays Proposed.
- docs/open-questions.md: Q-1032 new, tied to SEC-024; Q-149 and Q-225 are headed as partly answered.
- services/control-plane/README.md: the same facts.

## Decisions
- No founder decision. The advice in question 2 of ADR-0118 now puts ending a support visit with ending sessions, on the side that has to work without the role store; it is the author's proposal.

## Security pass by the author (RULES 42; it replaces no read)
- Text only. ADR-0118 allows nothing that ADR-0060 or ADR-0087 refuse; where the code is behind them, it says so and asks.

## Tests
- Docs, hygiene, secrets, plan independence: OK. No code file changed since `4c021f27f`, where control-plane passed with 4353.

## Tokens or cost
Unknown.

## Next step
A read of this round by a reader on another model than the author's (ADR-0164), then the founders' questions in ADR-0118 and Q-1032.
