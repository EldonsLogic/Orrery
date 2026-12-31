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

## Where ADR-0185 and ADR-0184 (as amended in #1208, head 4b3496d8) still differ
- Closed in this session: a named entry missing from the log is now a mismatch in ADR-0185 1.5 too (our own stricter reading, open to change by a founder), with a test in 1.11 and a row in 1.12; scoped to tenants with no sink tombstone that counts, because after a deletion retention may erase older entries (ADR-0184 1.6) and 1.9 applies.
- The word "mismatch" is defined in ADR-0185 1.5 (no re-sign, Q-661) beside "honest fence"; ADR-0184 uses it for every verdict that closes the company. The outcomes agree; ADR-0184 is unchanged.
- ADR-0185 still says it read ADR-0184 at `89af1552`; four of its references exist only as amended in #1208. #1208 should merge first; ADR-0185 then cites the merged text.
- ADR-0184's own answers table still shows the partner as open on questions now answered A (8250066667).

## Tokens or cost
Unknown.

## Next step
SEC-024: Eldon's own read of ADR-0185; a card to the partner on the three points not clearly stricter; the secrets rows carry Keys 1, 3 and 5; #1208 merges, then ADR-0185's reference to ADR-0184 moves from `89af1552` to the merged text.
