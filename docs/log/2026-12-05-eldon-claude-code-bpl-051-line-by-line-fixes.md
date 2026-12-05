# Session log: bpl-051-line-by-line-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: BPL-051

## Summary
Fixed the two changes Eldon asked for in his line-by-line review of PR #391 (items 6 and 8), after merging main.

## Files touched
- services/blueprint/adapter/fake.py: a retained split entity left by a fault inside the split (at a split `field.add` or at the `field.reorder`) is restorable; `_split_view` now lists every acceptable definition (item 6).
- services/blueprint/tests/compiler/test_cmp_link_cycle_split.py: test first; a fault at the split `field.add` and at the `field.reorder` compensates and the retry applies; a changed head field still conflicts.
- contracts/engine-adapter.md: 5.6.3 Restore and ADP-C-073 cover a fault inside the split (item 6); 9.4 as a numbered list, plus: edges and Kahn order are computed after the split, and the no-edge cases apply to relations too (item 8).

## Decisions
- Item 6: fix now rather than a follow-up row, so the partner builds Q-722 from correct 5.6.3 text.

## Tokens or cost
Unknown.

## Next step
Merge #391 once CI is green (BPL-051).
