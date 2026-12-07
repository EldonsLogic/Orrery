# Session log: opr-022-fix-q1

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: OPR-022

## Summary
Sam's last #515 findings (ADR text only): one shared-host sign-in records one auth_tenant, a later pick is a switch; acceptance condition now requires the shared-host rule, a host-only __Host- cookie and a single-use hand-off; the wall-clock test line fixed; item numbers corrected.

## Files touched
- docs/decisions/ADR-0091-adminclaims-trust-boundary.md: items 2, 4, 9, tests, acceptance conditions

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
Sam re-check; PLT-005 spike ADR carries the shared-host rule.
