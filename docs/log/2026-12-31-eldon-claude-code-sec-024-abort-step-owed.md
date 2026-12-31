# Session log: sec-024-abort-step-owed

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: SEC-024, SEC-040

## Summary
ADR-0184 takes what the partner's side asked for ADR-0185 (#950 comment 8253973972), and ADR-0184, 0092, 0189 and 0153 carry the answers that both sides have given. Text only. Every record stays Proposed and no plan row changes.

## Files touched
- `docs/decisions/ADR-0184`: 1.3 (place and hash of a named entry; after a finished deletion), 1.6, 2.5, section 5 (how long a naming holds; a confirm whose prepared entry does not verify; first and last row of the table; the copied attempt id), sections 6, 8, 9, Consequences, Supersedes, the answers table.
- `docs/decisions/ADR-0092`: "Approved by", 4.4, 7.6, 7.8 to 7.10, 7.12, 7.13, 7.15 (L1 to L6 of review 6569271636; the wording points of review 6573818289).
- `docs/decisions/ADR-0189` ("Approved by", point 7), `ADR-0153` question 6, three rows of `INDEX.md`, `docs/architecture/record-ownership.md` section 8 point 7.
- `docs/open-questions.md`: Q-661, Q-1007, Q-1033, Q-1034, Q-1037, the answers only.

## Decisions
None by a founder in this session. The author's choices, for the review:
- ADR-0184 section 5: the last row applies when no other **mismatch** row does. "No other row" would have let the first row ("match") win over a false entry. The first row now also asks that every entry verifies or is named.
- A confirm makes its attempt confirmed only if it stands by 1.3, so an abort that came first still holds.
- Retention never erases the confirm of a tombstone either. Until it is written who erases, how and when, no entry is erased.
- ADR-0092, from the Lows: the gate works out points 1 to 3 of "settled" from the chain itself (L1); the intent record of a restore carries `confirmedAt` (L2); after a crash with the key used, "nothing yet" is no clear answer whatever the age of the confirmation (L3); the list of a closed account is stored whole and handed over until the inbox has all of it (L4); one named person left (L5) and `abandon` after an earlier restore that ran (L6) are written down as limits.

## Checked
Each founder's answer against the comment it cites. Docs, hygiene, lanes, plan independence and secret checks. ADR-0184 was read once from top to bottom as the builder of the store.

## Not checked
No code or test exists for these records. What a real log service or database can do stays UNVERIFIED. A read by a second model is still owed.

## Tokens or cost
Unknown.

## Next step
SEC-024, SEC-040: a security read by a different model, then the partner's side. Open: who erases log entries of a deleted company, how and after what time (ADR-0184 1.3); Q-1033 (8) to (10) and Q-1037 for Eldon; Eldon's own read of the four records. Outdated elsewhere: ADR-0185 (merged with #1218) still says that ADR-0184 lacks these four points; ADR-0190 and `contracts/engine-adapter.md` still call answers of the partner owed that were given on 2026-12-31.
