# Session log: sec-024-abort-step-owed-round-5

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: SEC-024, SEC-040

## Summary
The nine Lows of the partner side's first full read of PR #1227 (Claude Sonnet 5.5, RULES 42 PASS) and the last Low of our own read are settled. Text only; every record stays Proposed.

## Files touched
- `docs/decisions/ADR-0184`: 1.3 (conditions for the erasing, the word "named"), section 5 (whose naming, the signed list, every credential the log accepted, the newest step with both entries damaged, the hand-over of a deleted company), and what follows in sections 6, 9, Consequences, Supersedes and the last paragraph.
- `docs/decisions/ADR-0185` (Proposed, the partner's record): one stale reference in 1.4; row 3 and one Supersedes line say which part the founders answered and which part is new.
- `docs/open-questions.md`: Q-661 lists a second way out for too many false lines.

## Decisions
None by a founder; no founder has said yes to the new wording. The readings, for the review:
- The names in every `set_serving` entry that counts and is confirmed hold, not only those in the newest. Both records already said so of each such entry.
- A deleted company goes over to ADR-0185 1.9 when its tombstone is confirmed, also with store rows left. ADR-0185 had this moment already. An open tombstone that the store does not hold stays under the table.
- All credentials the log accepted at the first finding have to go, also one that was not stolen.
- The newest step with both its entries damaged and no exported record is a limit that stays, with its reason.

## Open
Q-661 (with the two ways out for too many false lines) and Q-1041, both founders. The design of the erasing (ADR-0184 1.3).

## Tokens or cost
Unknown.

## Next step
SEC-024: the partner side's second read of this head; Eldon's own read is still open.
