# Session log: gov-091-round2-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-091

## Summary
Fixed Sam's review findings 1, 2, 4, 5 on PR #533: module-expansion.md no longer says the ADRs "still say through the adapter" and no longer says the read is designed in GOV-086 (no plan row owns it yet); ADR-0080 names `get_outcome`, settled by the reconciliation job; engine-adapter `query` is metrics and configuration only; Q-743 closed by appending.

## Files touched
- docs/architecture/module-expansion.md: two Q-743 lines made true after merge.
- docs/decisions/ADR-0080-ip-boundary-business-logic-outside-the-engine.md: Cost: transactions, `get_outcome` only.
- docs/architecture/engine-adapter.md: `query` row.
- docs/open-questions.md: Q-743 closure appended.

## Decisions
- None new. Finding 3 (CMP-015 and GOV-079 "through the adapter" in PLAN.md) is the partner's row: not touched, partner action needed. Merge order: #513 first.

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line review of #533; a plan row for the contract HRMS read operation after #513 merges (permission-checked, tenant-bound, no salary or ID fields); CMP-015 wording (partner).

## Advisor pass (Opus, read-only)
- Applied: Q-743 now uses the RESOLVED ... Was: form; engine-adapter `query` row no longer says reads twice.
- Not in scope, noted: engine-adapter.md:21 `execute` "Perform a business operation" contradicts configuration-only; PLAN.md GOV-079 (done) still says "HRMS read through the adapter"; the reconciliation job is a GOV-087 proposal (ADR-0096, Proposed).
