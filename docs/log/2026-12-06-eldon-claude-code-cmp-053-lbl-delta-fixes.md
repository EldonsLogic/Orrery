# Session log: cmp-053-lbl-delta-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: CMP-053, CMP-059, CMP-062

## Summary
Line-by-line delta fixes to ADR-0093 on #520. The ADR now says it is accepted only together with #527's amendment and names the three canary gaps that stay open until then (a retried `current` answer stored as `moved`, the stored schedule's soak re-check left to CMP-054, the inexact window-end claim). Section 1 states that the release digest does not name the hold and the retry step-up rule. Section 6 judges step-up freshness at the check just before the step-up is spent in `rollback`, and requires the mover call to keep passing only the five `founderRollback` fields. The CMP-062 row carries the same requirement.

## Files touched
- docs/decisions/ADR-0093-tenant-upgrade-scheduling.md: intro, sections 1, 2.1 and 6, open questions line, supersedes line.
- docs/PLAN.md: CMP-062 row only.

## Decisions
- None new; wording only, inside the still Proposed ADR-0093.

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line on #520 and the partner's re-check; #527 lands the full CMP-059 row text and its amendment.
