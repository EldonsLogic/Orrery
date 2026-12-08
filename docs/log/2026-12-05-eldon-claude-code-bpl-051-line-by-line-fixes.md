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

- Second commit, the other changes Eldon's review asked for (items 9, 11, 13, 14, 17, 28, 36): Q-722 says the ADP-C-073 conformance test (not its text) is the partner's, and its point (b) now covers the partial restore; a test compares engine-builtin-entities.json with the adapter's `ENTITY_TO_DOCTYPE` keys (read with `ast`, skipped without apps/engine); ADR-0075 "Approved by" cites the partner's approval at 1ac635e2; INDEX says engine adapter 0.2.1; `link_targets` moved from compiler/steps.py into test_cmp_link_order.py; the speed test uses 40 entities and a 10 s bound (new code about 0.2 s, round-1 code about 14 s).
- Checks: services/blueprint tests 2717 passed; hygiene, contracts, docs, plan independence and lanes OK.

## Decisions
- Item 6: fix now rather than a follow-up row, so the partner builds Q-722 from correct 5.6.3 text.

## Tokens or cost
Unknown.

## Next step
Merge #391 once CI is green (BPL-051).
