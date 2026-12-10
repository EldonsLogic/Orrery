# Session log: opr-027-review-fixes

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5 (advisor consulted)
Plan IDs: OPR-027

## Summary
Fixed every item of Eldon's line-by-line review of PR #633 (head 3850e72), recommended options, tests first. No new plan rows; OPR-027 stays `doing`.

## Delegated tasks
- None. One agent, detached on the PR head (a stale worktree holds the branch name), allowed paths `services/operate/agui/`, `services/operate/tests/agui/`, ADR-0097, this log.

## Files touched
- services/operate/agui/updates.py: item 6 (blocking), the heartbeat signs the scanned position, not the last shown one; stale slot comment (item 10) corrected.
- services/operate/agui/cursor.py: items 3 and 4, import-time check that the plaintext fits one keystream block; `PATTERN` ends in `\Z`.
- services/operate/agui/outbox.py: item 7, entity maps to (surface, ref_type); item 8, resolver errors counted and passed to `on_alert` (name, own tenant).
- services/operate/tests/agui/: reconnect test across a gap larger than one connection scans (failed before the fix), known-answer cursor, trailing newline, entity table, resolver alert. Two heartbeat tests changed on purpose to the new contract.
- docs/decisions/ADR-0097 (still Proposed): items 4 and 8 and the third rejected alternative reworded (item 12, open point B).

## Decisions
- Open point B: heartbeat carries the scanned position (recommended). A transiently refused item is not retried on reconnect, same as within one connection.

## Tokens or cost
Unknown.

## Next step
Re-review of PR #633. OPR-027 stays `doing`: real producers to confirm the entity table, resolver, surface role map, `on_alert` wiring, web client, `contracts/` listing.
