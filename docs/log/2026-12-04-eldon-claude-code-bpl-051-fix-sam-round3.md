# Session log: bpl-051-fix-sam-round3

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-051, BPL-079

## Summary
Answered the partner's round-3 review of #391 (APPROVED, option a). Known limit written into ADR-0075 and Q-722, new row BPL-079 for the rebuild-from-scratch path; the fake adapter no longer cuts a field id that starts with `fields` (test first); BPL-051 row and engine-adapter changelog text corrected; duplicate `lru_cache` removed.

## Files touched
- services/blueprint/adapter/fake.py, services/blueprint/compiler/steps.py, services/blueprint/tests/compiler/test_cmp_link_cycle_split.py
- docs/decisions/ADR-0075-compiler-link-target-order.md, docs/open-questions.md, docs/PLAN.md (BPL-051 text, BPL-079 new), contracts/engine-adapter.md (changelog wording)

## Decisions
- None. Open for the founders: versioning 0.2.1 vs 0.3.0 (round-3 Low 4); `splitLinkCycles` in `capabilities.schema.json` and ADP-C-073 (Low 5, outside this PR's paths).

## Tokens or cost
Unknown.

## Next step
BPL-079 (compiler side); partner's Q-722 adapter work.
