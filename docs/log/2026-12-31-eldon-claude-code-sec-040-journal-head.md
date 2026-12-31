# Session log: sec-040-journal-head

Date: 2026-12-31
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: SEC-040

## Summary
Wrote the amendment of ADR-0092 that Q-831 asks for: the `journal_head` audit entry, the entries around a restore and the account in the signed recovery statement. Record only, no service code. The ADR stays Proposed and SEC-040 stays blocked.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: new section 7, eight fields in the statement of 6.8, "Approved by", alternatives, consequences
- docs/architecture/record-ownership.md: section 6.3 only, where it must match section 7
- docs/open-questions.md: Q-831 (text written, still open), Q-1033 (four points for the founders), Q-1034 (what the row needs that does not exist)
- docs/decisions/INDEX.md: the ADR-0092 line (edited by hand; `scripts/merge_bookkeeping.py` only merges this file and does not write it)

## Decisions
- None by a founder. The partner's yes of 2026-12-30 covers the content before this amendment ([comment](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)).
- Four things section 6.3 needed that Q-831 does not name: a lower limit for the new head (without it a deeper cut passes), the restore epoch in the unique key of journal rows (without it the new line collides with the rows set aside), one window mark per module (modules share a journal), and a first head at sequence 0.

## Checks
- The author's own security read of the finished text (RULES 42) found and fixed: a journal that still reaches its anchor needed its own case; a crash between append and anchor needed the two-phase anchor of ERP-029; a run at work during the restore had to lose its lease; a journal damaged without a restore has no repair other than a restore, now written down as a cost.
- The known answers of 7.3 were read back from the ADR text and recomputed by a second script, the MAC with `openssl`.
- Still owed: the security read by a different model, and the yes of both founders.

## Tokens or cost
Unknown.

## Next step
Both founders answer Q-1033 and Q-1034; a different model reads the finished text. After acceptance SEC-040 starts with the journal chain and the selection of the new head, tests first.
