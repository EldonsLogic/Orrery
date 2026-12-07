# Session log: gov-089-fix-q1

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: GOV-089

## Summary
Sam's last #498 finding: the anchor gap state accepts any genuine log prefix at or after the gap, a non-record last entry no longer raises, `_settle` checks length before reading a seal, and the truncation wording in money-kill-release.md is corrected. A second-model read found no counterexample and one ordering bug, fixed.

## Files touched
- services/control-plane/featureflags/store.py: `_seal_at`, widened gap state, guard order in `_settle`
- services/control-plane/tests/featureflags/test_flags_kill.py: five new tests
- docs/security/money-kill-release.md: truncation wording

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
Sam re-check; GOV-097 for the persistent store.
