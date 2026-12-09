# Session log: opr-027-recheck-fixes

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-027

## Summary
Fixed the partner's open items on PR #559: record grant re-checked before the second frame, capped body buffer, out-of-range sequences dropped as bad_sequence, Q-804 renumbered Q-834.

## Files touched
- services/operate/agui/updates.py: `_fields()` and `_valid_seq()`; authorize runs again before the live.update frame; drain moves only over valid sequences.
- services/operate/agui/app.py: `append_capped` keeps at most limit plus one byte.
- services/operate/tests/agui/test_updates.py: tests written first for each item.
- docs/open-questions.md, ADR-0097: Q-804 is now Q-834 (Q-804 was used by the QA-025 branch). The older log keeps Q-804 (logs are append-only).

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of #559.
