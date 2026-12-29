# Session log: opr-015-stop-and-start

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-015

## Summary
The review of PR #1016 by the partner's side at 5a7b01e8 (Claude Sonnet 5.5: no Blocker, no High, 4 Medium, 11 Low) is closed, except for one question that is for the founders. Nothing is switched on.

## Done
- **M1:** after a STOP no code goes to that number either, from any company, until a START comes from the phone. A new table keeps the hash of the number.
- **M4:** the number of a sender is brought into one form before it is hashed. A number typed with the 0 from home is refused.
- **M3, L7:** `sweep` refuses ages under a day, ends the consent with the link and leaves an audit row for each. The calls of `leave` and `sweep` stay a condition before the first real user.
- **L1, L2, L6, L8, L9, L10:** a mark for each attempt that was given back; a second look before a code goes out; nothing is kept for a person who left, and no link that nobody has; the newest 5 offers of a person; roles through `resolve_roles`; only `NotSent` means that a message is not out.
- **L3, L4, L5, L11:** words in ADR-0151, section 13, the head of the migration and NOTICE. The audit event `channel.opt_in` is described in section 13.

## Decisions
- None. ADR-0151 stays Proposed.

## Open
- **M2, for Eldon and the partner:** may others use up the 3 codes a day of a number? Five options and a recommendation are in ADR-0151. Until then it stays as built.
- What is left of the row is the last paragraph of section 13.

## Checks
- The new rules against the code of 5a7b01e8 (with the new call signatures only): 112 tests fail. Now all channel tests pass, those of the stores on a local PostgreSQL 17.12 too. The step on GitHub has to confirm the SQL.
- Main was merged; `docs/decisions/INDEX.md` keeps both lines.
