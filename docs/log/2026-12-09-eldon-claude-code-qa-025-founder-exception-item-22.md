# Session log: qa-025-founder-exception-item-22

Date: 2026-12-09
Author: eldon
Tool and model: claude-code
Plan IDs: QA-025

## Summary
Recorded Eldon's decision on #463: the edit to ADR-0076 item 22 while the ADR is Accepted is accepted as a founder exception.

## Files touched
- docs/log/2026-12-09-eldon-claude-code-qa-025-founder-exception-item-22.md: this record

## Decisions
- 2026-12-09, Eldon: ACCEPT AS EXCEPTION. The wording change to ADR-0076 item 22 (QA-025 is deterministic only; Tier 1 means the check ran on the head commit and reported tier1=ok) stays as edited in this PR, although the ADR is Accepted. The accepted ADR is not edited again in this PR. Why: the edit only makes item 22 match what QA-025 does (no model review, ADR-0035 item 1 unchanged for Tier 2). Rejected: reverting item 22 and superseding through a new ADR. The exception is for this edit only and sets no precedent for editing Accepted ADRs. Partner concurrence on item 22 is still requested, as the ADR header says.

## Tokens or cost
Unknown.

## Next step
Sam withdraws the open High and approves #463 at the head after this log commit. QA-025 is not done until a live run on a screen PR is seen.
