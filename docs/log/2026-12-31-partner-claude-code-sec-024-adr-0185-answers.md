# Session log: sec-024-adr-0185-answers

Date: 2026-12-31
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-024

## Summary
ADR-0185 (role-assignment store: direct changes, the drift check's identity, staff-access lines, shared readers) now records both founders' answers to cards 28, 29, 30, 33, 34, 37, 38, 39 and 42, each at the place it decides, and carries the corrected 1.5 and 1.7 wording for a false sink entry that both sides agreed on #1208. Status stays Proposed: Eldon's own read of the whole record is still owed.

## Files touched
- docs/decisions/ADR-0185-direct-changes-and-the-drift-checks-own-identity.md: new section "Answers on record"; answers placed in 1.2, 1.4, 1.8, 3.5, 3.6, Decision 4, Consequences and Supersedes (new :199 row); 1.5 and 1.7: "attempt or version" condition for an entry that does not verify; two tests in 1.11; crash row of 1.12; F points of card 42 listed; the test stand-in (F7) may be built early; Keys 4 holds the build until answered. Second part: the lost-log-entry row in 1.5 (stricter, our reading) and the two words "mismatch" and "honest fence".

## Decisions
- None new. Answers recorded: Eldon by button on 2026-12-30 (#950 comments 8235460977, 8235468657, 8235502020, 8235369864, 8235429963, 8235507194, 8235511968, 8235597248), his side on his general word of 2026-12-30 for card 42 (8235789904); the partner, "A as recommended for all", 2026-12-31 (8250066667).
- Still open on the partner's side: the three points not clearly stricter than ADR-0087 (Eldon said yes, 8235633028). Still Eldon's own: F2, Keys 4 and the read of the whole record.

## Where ADR-0185 and ADR-0184 (as amended in #1208, head d9b2bf2d8e5b) still differ
- A named entry missing from the log is a mismatch in both (ADR-0185 1.5 row 3, proposed, cost open for both founders). ADR-0185 1.9 proposes an exception once a tombstone is confirmed and the store's rows are gone; ADR-0184 1.3 has none yet.
- The word "mismatch" is defined in ADR-0185 1.5 (no re-sign, Q-661) beside "honest fence"; ADR-0184 uses it for every verdict that closes the company. The outcomes agree.
- ADR-0185 cites ADR-0184 as amended in #1208 in five places (head d9b2bf2d8e5b). #1208 merges first; ADR-0185 then cites the merged file.
- ADR-0184 does not yet say that the reopening's log entry carries the place and hash of each entry that does not verify that its record names (ADR-0185 1.5, naming rule), nor what goes on on a company closed for such an entry (its 2.5 covers an open attempt only).

## Fix round 1 (our first full read and RULES 42 read, Claude Sonnet 5.5)
- Fixed in ADR-0185: one High, five Medium, nine Lows. 1.5 is now one numbered table read from the top (first row that applies decides), with a row of its own for a log entry that does not verify (row 9) and a naming rule: the reopening that names such an entry clears it for later runs, a new one closes again, and naming never clears a mismatch. Every 1.12 case and 1.11 test was walked through the new rows (below).
- Walk, 1.12 case -> 1.5 row: older state put back -> 4 (2 if its audit records went back too); crash between prepare and commit -> 10 (a first Owner: s and R both none, 10, ADR-0184 3.9; a deletion: finish); crash between commit and confirm -> 11, then 13; lost answer -> read-back, then 11 or 13; sink down -> 8 (hold: 1.4); honest writes -> 12, 11 or 8; restore that lost nothing -> 13 (the fence is ADR-0087:187); restore that lost a confirmed step, a marked closing included -> 2; lost but unconfirmed -> 10; older drift time -> 13 plus 1.6; lost log entry -> 3; log entry that does not verify -> 9, after the naming reopening 13; journal, stolen identity, database audit -> no table row (2.6, 1.7, 1.10).
- Walk, 1.11 tests: direct edit -> 1; put-back -> 4; replay, then a step -> 4; wrong builds-on -> 6 (5 for R itself); aborted attempt -> 13; open attempt not held -> 10; seven steps stopped -> 11, then 13; false entry copying a held id -> 9; held attempt whose only entry is false -> 2; replay plus false entry -> 2 or 4; a healthy tenant with several past steps -> 13; a held marked closing -> confirmed first (ADR-0184 2.2), then 13; deletion with a confirmed tombstone and live rows -> 1.9, finish; open tombstone the store holds -> confirmed, then 1.9.
- The lost-log-entry rule (row 3) and its exception after a finished deletion (1.9) are written as proposed, with their cost, in Answers on record and Supersedes; no founder has said yes.
- Citations of #1208 move to its head d9b2bf2d8e5b. Asked of Eldon's side: the reopening's log entry carries the place and hash of each entry it names; ADR-0184 1.3 gets the same deletion exception.
- Builder: Claude Opus 5.5 (the earlier commit trailer said Opus 5.6; the model was Opus 5.5).

## Tokens or cost
Unknown.

## Next step
SEC-024: Eldon's own read of ADR-0185; a card to the partner on the three points not clearly stricter; the secrets rows carry Keys 1, 3 and 5; #1208 merges, then ADR-0185 cites the merged ADR-0184 instead of head d9b2bf2d8e5b; both founders answer the lost-log-entry rule.

## 2026-12-31, after #1208 merged (text push, Claude Opus 5.5)
- ADR-0184 is on `main` (Proposed). ADR-0185 now cites the merged file; no citation names head d9b2bf2d8e5b or calls #1208 open.
- The partner typed "A as recommended for all opened cards" on 2026-12-31 at about 11:45Z (#950 comment 8253059538). Recorded in ADR-0185: the three points not clearly stricter, A (accepted); a log that lost an entry keeps a live company closed and a finished deletion raises no finding, A. Eldon's side said A to the second on his general word, not Eldon's own (8252564230). Updated: Answers on record, 1.5 row 3, 1.9, 1.11, 1.12, Consequences and four Supersedes rows.
- Lows of the round-2 fix-check: the asks of Eldon's side (the reopening's log entry carries the named places and hashes; a named entry closes nothing at later runs; the deletion exception; the steps on a company closed for a false entry) are now listed under "Needs, outside this record"; 1.5 now says "the steps ADR-0087 needs on a closed company"; the Supersedes row on the false-entry reopening says what both founders accepted at `89af1552` and what has no yes of its own.
- Still open: Eldon's own read of the whole record; the partner's answer on the record as a whole; F2 and Keys 4 (Eldon's own word); the false-entry wording and naming rule on their own.
