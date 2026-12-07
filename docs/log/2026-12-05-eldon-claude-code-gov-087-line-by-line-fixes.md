# Session log: gov-087-line-by-line-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: GOV-087

## Summary
Applied the line-by-line outcomes on PR #534: items 4, 7, 10, 13, 14, 19, 21 and 25 amended in place (ADR-0096 is Proposed); item 21 section 8 point 6 stays open and now blocks the payments build (DSC-023).

## Files touched
- docs/architecture/record-ownership.md: E4a row moved from S6a, hook-less field writes, attempt-number rule after restore, applied rule with account and terminal success, ADR-0092 note, rejected proposals, section 8 point 7
- docs/decisions/ADR-0096-record-ownership-outbox-and-provider-reconciliation.md: caveat on record_payment approval in decision 6

## Decisions
- ADR-0096 amended in place (Proposed).

## Tokens or cost
Unknown.

## Next step
Founders decide record-ownership section 8 points 6 and 7 before DSC-023 (GOV-087).
