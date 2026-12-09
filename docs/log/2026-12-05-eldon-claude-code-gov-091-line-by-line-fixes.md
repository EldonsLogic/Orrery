# Session log: gov-091-line-by-line-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-091,GOV-095,GOV-096

## Summary
Applied the changes from Eldon's line-by-line review of PR #533 (items 2, 3, 5, 7, 8, 12).

## Files touched
- docs/architecture/engine-adapter.md: `query` row back to scoped Tool API reads with the caller's permissions, never HRMS records (item 2).
- docs/decisions/ADR-0076-phase-1-module-scope.md: item 8 states the bounds of the HRMS read operation (item 5).
- docs/decisions/ADR-0080-ip-boundary-business-logic-outside-the-engine.md: rule covers reads of business and HRMS records (item 7); configuration uses `apply`/`rollback`; reconciliation cites contract section 7; no side-door correction of a wrong payroll journal (item 8).
- docs/architecture/module-expansion.md, docs/open-questions.md: point at GOV-095 (items 3, 12); new Q-796 on the `execute`/`query` versus configuration-only conflict (item 2).
- docs/PLAN.md: new rows GOV-095 (HRMS read operation) and GOV-096 (reversal operation), both Depends DSC-027.

## Decisions
- Recorded in the review comment on PR #533; no new ADR.

## Tokens or cost
Unknown.

## Next step
Partner review of #533; merge after #513. Q-796 answer; GOV-095 and GOV-096 after DSC-027.
