# Session log: sam-decisions-512

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-088,CMP-056,CMP-057,CMP-058,CMP-060,CMP-061

## Summary
Applied the partner's 2026-12-05 agreed list on #512 and his CHANGES item 1: exclusions need an Accepted ADR, the tagged-row set is pinned in a test, CMP-056 renamed, CMP-057 and CMP-058 split per market (new CMP-060 and CMP-061), CMP-018 names Saudi Arabia, GTM-015 amended and untagged.

## Files touched
- scripts/phase_exit_check.py, scripts/tests/test_phase_exit_check.py: Accepted-ADR rule, pin test
- docs/PLAN.md, docs/GATES.md, docs/specs/phase-exit-criteria.json: row edits, evidence ids, one GATES sentence

## Decisions
- GTM-015: amended and untagged (not tagged AE) so G5 does not skip its own subject; Depends re-pointed from CMP-011 to CMP-009 because a gate row may not depend on a market-release row.
- With ADR-0076 still Proposed no exclusion is honoured, so SA and AE rows block their gates until it is accepted (safe state).
- No contradiction with Eldon's line-by-line answers on #512; the guard-row follow-up for tag edits stays a separate row (not added here).

## Tokens or cost
Small.

## Next step
Accept ADR-0076; Eldon re-check; GOV-088 stays doing until CMP-033 and CMP-020 are answered.
