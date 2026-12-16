# Session log: cmp-053-recheck-4-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: CMP-053,CMP-059,CMP-062

## Summary
Closed Eldon's re-check points on #520. The earlier log for this ADR round (adr-line-by-line-fixes) does not mention CMP-062 or the Q-762 and Q-792 resolutions, so this log records them: CMP-062 (PinMover permanent or transient flag) was added; Q-762 resolved yes (accountant notified on release with the hold reason); Q-792 resolved (decided, "must agree" removed). ADR-0093 section 4 says a `canary_empty` hold ends only by roll-back and a new schedule; that claim had no row, so CMP-059 now requires and tests it.

## Files touched
- docs/PLAN.md: CMP-059 row names the release-after-`canary_empty` test.
- docs/log/: this file.

## Decisions
- A release after a `canary_empty` hold never starts `general`. Chosen as the fail-closed option (security, correctness). Carried into #527 by merging this head.

## Tokens or cost
Not measured.

## Next step
Merge this head into #527; Eldon's re-check; partner review.
