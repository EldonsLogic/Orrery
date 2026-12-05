# Session log: cmp-059-canary-mandatory

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-059

## Summary
`packupgrade.create` now refuses a schedule without a canary cohort (`PU-002`): every schedule names `canary` then `general`, and `canary` alone only while the target's publish id has an open follow-up (ADR-0093 section 2, Q-761). Tests written first (4 failed before the change), then the change; 104 passed, 1 skipped. Stacked on #520 (head 9e87e010).

## Files touched
- services/control-plane/packupgrade/scheduler.py: `_cohorts` refuses a first cohort other than `canary` (before any port is asked); `create` requires exactly `[canary, general]`, or `[canary]` with an open follow-up; docstring line.
- services/control-plane/packupgrade/README.md: create bullet and open item 2 updated.
- services/control-plane/tests/packupgrade/test_packupgrade_canary.py: new, 8 tests (general-only refused with and without a follow-up, refused before any port, canary-only refused without a follow-up and accepted with one, no audit entry, step-up not spent, market not blocked).
- docs/PLAN.md: CMP-059 set doing.

## Delegated tasks
- None (small change, done in this session).

## Decisions
- A canary-only schedule without an open follow-up is refused too: the row says only a target with an open follow-up may name canary alone. Recorded in the PR.

## Tokens or cost
Unknown.

## Next step
Opus review (rigid-adjacent, Tier 3 package); merge after #503 and #520; set CMP-059 done on merge.

## Fix round: Fable review of #527 (fix-fable-a)
- Medium-High 1 (empty canary passes): `create` refuses (`PU-002`) a market with no canary tenant in the registry; `advance` auto-holds `canary_empty` when the closed canary roster is empty, so `general` never moves; a stored schedule whose first cohort is not `canary` holds `canary_missing` (closes Fable's Low). A roster that has tenants but none moved already holds `cohort_incomplete`.
- Medium 2 (no soak): `MIN_CANARY_SECONDS` (3600) and `MIN_CANARY_GAP_SECONDS` (1800), checked in `_cohorts`. THE VALUES ARE PLACEHOLDERS; Eldon decides the real minimum (open question to record with the ADR-0093 amendment; `docs/open-questions.md` is outside this PR's files).
- Not decided here: whether a market with no canary tenant may ever be upgraded (needs an explicit audited waiver; refused for now).
- Tests: 6 new (empty canary at create, empty roster at advance, no canary moved, 1-second canary, no gap, stored general-first); one existing guards test moved its windows to respect the minimum. 110 passed, 1 skipped.
