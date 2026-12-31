# Session log: sec-024-abort-step-owed-round-3

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: SEC-024, SEC-040

## Summary
Third round of PR #1227 after a fresh read of ADR-0184 by Claude Sonnet 5.6 (review 6574621184: RULES 42 PASS, one Medium, nine Lows, two notes). Every point is taken. Text only; every record stays Proposed.

## Files touched
- `docs/decisions/ADR-0184`: 1.3, 1.6, 2.2, section 5, and what follows from them in sections 6, 8, 9, Consequences, Supersedes and the last paragraph.
- `docs/decisions/ADR-0185` (Proposed, the partner's record): two sentences are now pointers to ADR-0184 (1.5, 1.9), and 2.5 lists the missing public half of a key as "not finished".
- `docs/decisions/ADR-0190` (Proposed): header and one heading, brought up to date with the answers of both sides.
- `docs/open-questions.md`: Q-1041, the price of B. The join with main kept Q-1040 and Q-1041.

## Decisions
None by a founder; no founder has said yes to the new wording. The readings, for the review:
- M1: the first recorded finding of each named entry decides which log credential must be gone; no recorded finding means refused.
- L1: an entry that does not verify never fills the place of a missing one. So a real entry that is damaged and named by a later one also waits for Q-661; before, two founders could name it and reopen.
- L3: three fields and the log that holds an entry tie it to a company; an id anywhere else in it does not.
- L4: an older confirm that is lost or damaged keeps the company closed. No record has a way out, so it is open under Q-661.
- L7: the list of key ids stands in the pinned configuration of the writer and of the drift check.

## Open
- Both founders: may several `set_serving` entries count together when there are more false entries than one entry can name (ADR-0184 section 5)? Until then such a company stays closed.
- Q-1041 for both founders, Q-661, and who erases log entries of a deleted company (ADR-0184 1.3).

## Checked
Docs, hygiene, lanes, plan independence, task trail and secret checks. No code of this change, so no code suite.

## Tokens or cost
Unknown.

## Next step
SEC-024: the partner's side reads the lines of ADR-0185, which is its record; Eldon's own read is still open.
