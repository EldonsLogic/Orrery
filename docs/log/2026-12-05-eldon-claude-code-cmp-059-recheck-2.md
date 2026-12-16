# Session log: cmp-059-recheck-2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: CMP-059,CMP-054

## Summary
Eldon's second re-check of #527. Fixed the CMP-059 row (`canary_missing` is a stored schedule without a first canary cohort; a roster tenant gone from the registry holds `registry_mismatch`). Added the missing test for a release after `canary_empty`, and reason assertions on the held tests. CMP-054 now names the stored-schedule minimum re-check.

## Files touched
- docs/PLAN.md: CMP-059 and CMP-054 rows.
- services/control-plane/tests/packupgrade/test_packupgrade_canary.py: one new test, three reason assertions.
- docs/log/: this file.

## Decisions
- None new. Still Eldon's: the `current` canary rule (history port), soak values, the ADR-0093 amendment. PR description updated (120 tests, `canary_untested`).

## Tokens or cost
Not measured.

## Next step
Eldon's decisions above; partner review.
