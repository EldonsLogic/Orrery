# Session log: gov-091-hrms-read-path

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-091

## Summary
Corrected the HRMS read path in ADR-0076 item 8 and ADR-0080 (Q-743 option a): the payroll service reads HRMS records through a read operation in the business-operations contract, not the engine adapter. Both ADRs are Proposed, so they were amended in place with a dated "Revised" line each; no superseding ADR.

## Files touched
- docs/decisions/ADR-0076-phase-1-module-scope.md: header revision line; item 8 read path, with the note that contract 0.1.0 (PR #513) has no such read yet and it needs a minor version and an ADR.
- docs/decisions/ADR-0080-ip-boundary-business-logic-outside-the-engine.md: revision line; Decision point 1 names reads of business records; Consequences round-trip and reports lines.
- docs/PLAN.md: GOV-091 done.

## Decisions
- In-place amendment of Proposed ADRs, as the row and Q-743 allow. No operation name invented: PR #513 (ADR-0089) has a closed operation set with no employee read.
- Advisor (Opus, read-only) checked the approach before editing and the diff before done: no defects; two nits applied (ADR-0080 point 1 narrowed to HRMS records, one revision note in ADR-0076).

## Delegated tasks
- Advisor review of approach: result folded in (Decision point 1 line, "records it needs", cite ADR-0089 without a file link, leave INDEX rows).

## Open follow-ups
- ADR-0080 Consequences "Cost: transactions" still says the adapter handles compensating postings for business records; that conflicts with ADR-0076 item 6 and ADR-0089. Out of GOV-091's read-path scope.
- CMP-015 (partner's lane, PLAN.md) and GOV-079 (done) still say "through the adapter"; CMP-015 needs the partner's edit.
- The contract read operation for HRMS records needs its own minor version and ADR after PR #513 merges.

## Tokens or cost
Unknown.

## Next step
Partner review of this PR; then a row for the contract's HRMS read operation.
