# Session log: merge-main-490-folded-id

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: CMP-047,BPL-088

## Summary
Merged origin/main into #490 (no rebase). Main now has a live BPL-087 row (child-level drift window, partner); this PR's folded BPL-087 (factory drafter tier check, folded into BPL-030) is renumbered BPL-088, the next free BPL ID on main and in open and closed PR titles and diffs. Main's live BPL-087 row is untouched. OPR-004 conflict resolved by keeping both Includes (OPR-031 from main, PLT-045 and PLT-046 from this PR). No new live rows.

## Files touched
- docs/PLAN.md: OPR-004 merge; BPL-030 `(was BPL-088)`; folded list `BPL-088: folded into BPL-030`.
- docs/log/2026-12-05-eldon-claude-code-cmp-047-line-by-line-fixes.md, docs/log/2026-12-07-eldon-claude-code-row-audit-renumber-490b.md: this PR's own unmerged logs, BPL-087 to BPL-088.

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
CMP-047 review and merge per founders.
