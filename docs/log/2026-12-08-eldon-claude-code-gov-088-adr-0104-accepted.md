# Session log: gov-088-adr-0104-accepted

Date: 2026-12-08
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: GOV-088

## Summary
Recorded Eldon's acceptance of ADR-0104 (given 2026-12-08 in chat with his coordinator) on PR #512, after merging origin/main (INDEX.md conflict: kept the ADR-0103 and ADR-0104 rows).

## Files touched
- docs/decisions/ADR-0104-sa-ae-excluded-from-sold-scope-until-release.md: `Status: Accepted`; Approved by names Eldon and the partner's approving review on PR #512, accepted on merge.
- docs/decisions/INDEX.md: ADR-0104 row set to Accepted.

## Decisions
- The status line says exactly `Accepted`, not `Accepted (on merge)` as the brief asked: `scripts/phase_exit_check.py` `_adr_accepted` reads the status text and treats any qualified value as not accepted (checked: `Accepted (on merge)` returns False, `Accepted` returns True). With the qualifier SA and AE would stay refused after merge, and an accepted ADR cannot be edited later. "On merge" is in the Approved by line instead.
- The fail-closed binding is driven by the ADR header text, not a code or config flag; no code or JSON changed. On this branch the check now treats SA and AE as excluded; main does not until the partner approves and #512 merges.

## Tokens or cost
Unknown.

## Next step
Partner's approving review of #512 at the new head; then #530 (stacked tag guard) clears.
