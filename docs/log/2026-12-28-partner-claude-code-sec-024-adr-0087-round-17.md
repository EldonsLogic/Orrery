# Session log: sec-024-adr-0087-round-17

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5.5 (advisor, two calls)
Plan IDs: SEC-024

Cross-lane: none (every file is on a shared path: docs/decisions/, docs/log/)

## Summary
Round 17 of ADR-0087 (status stays Proposed). Text only. It brings in the answer on the price of the way back of question 6 (D21): option A. When an honest co-Owner removed under D14 in error comes back, the earlier locks on Owner changes stay. It also closes the four Lows and two Nits of the review on Eldon's side of round 16, and the two Lows and two Nits of our own fix-check of round 16.
- The answer, as recorded at line 97 and in "Decided by":
  - the partner typed "A for all" at 18:03:09Z to a list whose row 4 was this question;
  - Eldon: approved on recommendation, on Eldon's general word of 2026-12-28. He did not answer the single question himself and can still change it.
  - The question as put named only the locks; the rest of option A follows from the record's own description of it.
- Option A's change list (47 items and the line 97 block) was applied. Option B is out of the rules and has one line under "Alternatives rejected".
- Low 1: ADR-0060 item 13 stands. The same-version replay that section 6 does not catch is recorded as a gap against it, open until settled before the build part of SEC-024. It is not superseded.
- Low 2: a kind (1) correction may finish an edited row, but it writes without re-signing, so the company stays closed.
- Low 3: a key or read error, or a check that overlaps an honest write, is not recorded as a mismatch; closes and reconciliation steps stay accepted, and what a close does on such an error is set before the build part. A false mismatch recorded anyway closes the company until Q-661 is decided.
- Low 4: such a company cannot be deleted through the writer either, an erasure request included.
- Nits: the history hash leaves out the same columns as the drift comparison; the `member_state` test covers deletions only; line 5 names rounds 14 to 17.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md, lines:
  - 5: authors of rounds 14 to 17.
  - 6: the answer, with both links.
  - 11, 195, 205, 229 and 259: Low 1.
  - 28: Nits (history hash and `member_state`).
  - 33: list A item (1) and the round 17 marker.
  - 36, 42, 48, 50, 51, 57, 59, 87, 97, 103, 105, 106, 109, 134, 136, 217 and 248: list A.
  - 97: the decided block.
  - 50, 51 and 114: option A in places list A missed (the general clause also covers "succeeds"; an old wrong recovery and a D22 lift after `remove_wrong_owner`).
  - 134 and 136: joins after list A.
  - 136 and 247: the Low 1 gap as an open point.
  - 195: Lows 2 to 4 and the `set_serving` Nit.
  - 217: round 17 tests and the `member_state` Nit.
  - 241: option B, not taken.
  - 259: Q-661 disposition.
- docs/log/2026-12-28-partner-claude-code-sec-024-adr-0087-round-17.md: this log.

## Decisions
- Founders' answer brought in: option A for D21, question 6 (the partner's own answer; Eldon's on recommendation, on his general word).
- No new design point. The Low 3 outcome is the one Q-984 (30)(f) already states; how the build tells a false alarm from a mismatch stays with the build part.

## Tokens or cost
Unknown.

## Next step
SEC-024:
- A check of the round 17 text by a model that wrote none of it.
- The coordinator updates Q-984 (24), (30)(a), (30)(f) and the Q-661 row, and records the Low 1 gap.
- The human line-by-line pass and both founders' acceptance.
