# Session log: gov-085-fix-sam-review-2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: GOV-085

## Summary
Fixes for the partner's cross-vendor review of #458 at f1acc545: the read path for HRMS records now follows Q-743, GOV-087 separates sourced requirements from the two proposals, and the Saudi/UAE sold-scope condition is the release criteria.

## Files touched
- docs/architecture/module-expansion.md: diagram, payroll bullet, section 7, section 8, Q-720/Q-722 source
- docs/PLAN.md: GOV-087 reworded; new row GOV-091 (ADR-0076 item 8 and ADR-0080 wording fix)
- docs/open-questions.md: Q-743 follow-up points at GOV-091 (both ADRs merged)
- this log

Checks: docs check, plan independence and repo hygiene pass; main merged.

## Decisions
- None new (Q-743 decided by Eldon 2026-12-04).

## Tokens or cost
Small.

## Next step
GOV-091 edits the two Proposed ADRs. The partner should add Q-720 and Q-722 to open-questions.
