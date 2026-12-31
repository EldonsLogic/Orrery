# Session log: sec-040-partner-answers

Date: 2026-12-31
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: SEC-040, SEC-024, WEB-061

## Summary
Writes the partner's answers of 2026-12-31, 09:22Z ("A as recommended for all", [comment](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)) into the records of PR #1208. Text only; every ADR stays Proposed.

## Files touched
- docs/decisions/ADR-0184-abort-of-a-prepared-sink-entry.md: six rows of "Answers on record" (named in [8250884977](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250884977)), the two paragraphs around the table, 1.2, the end of section 5, the first row of section 6, the Supersedes row on the seven records
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: 7.13, the introduction and points 8 to 11
- docs/decisions/ADR-0189-signed-calls-from-the-public-pages-to-the-gateway.md: point 7 and the two places that said the partner's answer to it is owed
- docs/open-questions.md: Q-1033 to Q-1037

## Decisions
- None by this session. Q-1033 (8) to (10), Q-1035, Q-1036 and Q-1037 stay open for Eldon; the partner's answer stands there as the partner's.
- "A later restore is not tied to the person who asked for the first" is marked as the author's wording (L7 of review 6569271636).

## Read by the author, not stated by the partner's side
- The comment gives cards 59 ("all six"), 60, 61 and 62 by number only. Card 60 is the seven audit records (PR #1218 says so). Cards 59, 61 and 62 are read as Q-1033 (1) to (7) and Q-1034: five points and Q-1034 were asked first, two points were added later, and every other question on this PR has a card of its own. The partner's side can confirm it in one line.

## Owed
- ADR-0184 1.3: after a deletion, retention may erase older log entries that the tombstone still names. ADR-0185 1.5 (PR #1218) leaves deleted companies out of that check; ADR-0184 1.3 does not say it yet.
- ADR-0184, the row on the three points not shown to be stricter: the partner's answer is open.
- Outside this change, still with the old state: docs/decisions/INDEX.md (rows of ADR-0092, ADR-0184 and ADR-0189), docs/architecture/record-ownership.md section 8 point 7, and the "Approved by" lines of ADR-0092 and ADR-0189.

## Tokens or cost
Unknown.

## Next step
A short read of this text by a different model, then the partner side's approval at the new head.
