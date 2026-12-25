# Session log: gov-088-market-tags

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: GOV-088

## Summary
Proposed ADR-0165 and tagged LEG-026 (Saudi only) and DSC-029 (UAE only); added the test for the guard's passing half.

Market tag change: LEG-026, DSC-029 (ADR-0165)

## Files touched
- docs/decisions/ADR-0165-market-tags-leg-026-dsc-029.md: new, Proposed, approval open
- docs/decisions/INDEX.md: its row
- docs/PLAN.md: the two tags
- scripts/tests/test_phase_exit_check.py: pinned tag set, one new test

## Decisions
- ADR-0165, Proposed; neither founder has accepted it.

## Found
- The guard refuses the two tags while ADR-0165 is Proposed, so CI is red on the pull request until both founders accept it.
- GOV-088 stays `doing`. Acceptance of ADR-0165 alone does not meet its aim: the G2 exit still waits for CMP-065, CMP-066 and CMP-068, G3 for CMP-046 and CMP-067, and G4 for CMP-020, which depends on the Saudi row CMP-008. These are partner-owned rows and are unchanged here.

## Tokens or cost
Unknown.

## Next step
Both founders accept or refuse ADR-0165 (GOV-088). The partner answers on CMP-046, CMP-065 to CMP-068 and CMP-020.
