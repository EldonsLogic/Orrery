# Session log: pr-476-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-047

## Summary
Applied Eldon's line-by-line review changes (items 2, 3, 4, 6, 9, 12) on PR #476.

Cross-lane: approved by eldon (2026-12-04, chosen in session fix-476; Sam asked on the PR, reply pending)
Cross-lane: approved by partner (2026-12-04, PR #476 comment)

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: `provision_site` stores and returns the canonical `change_engine` id, never `frappe`
- apps/engine/change_engine/change_engine/tests/test_bpl_012_engine_adapter.py: alias tests (frappe artifact accepted, other_engine refused, provision with frappe stores change_engine)
- contracts/engine-adapter.md: `frappe` legacy input alias note
- docs/log/: placeholders filled in two #476 logs; this log
- Item 6: no existing test compiles the sample chain; recomputed with bpdiff (see PR comment). Nothing in contracts/examples changed.

## Decisions
- None; follows ADR-0086 (Proposed).

## Tokens or cost
Unknown.

## Next step
Sam's round-1 findings 2 (inverse diffHash), 4 (diffHash recompute test), fake adapter alias and 5 (ADR wording) remain; tracked as separate plan rows (BPL-047).
