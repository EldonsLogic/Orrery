# Session log: cmp-053-review-round-2

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-053

## Summary
Applied the seven changes from Eldon's line-by-line review of PR #503 (items 6, 10, 16, 18, 22, 23, 37), tests first: 15 new tests, 11 of them failed on the old code; all 573 control-plane tests pass.

## Files touched
- services/control-plane/packupgrade/ports.py: `StepUpVerifier` port (item 6); `check_upgrade` and `rollback` docstrings say the mover refuses a lower target and a withdrawn or below-floor `to_version` (item 23).
- services/control-plane/packupgrade/scheduler.py: `_fresh` asks the verifier and uses the verified authTime; unknown, someone else's ref or a verifier error refuses `PU-012` (item 6). `create` requires the approval's step-up to be the signer's own (else `PU-011`) and a founder actor cannot be the signer (item 10); refuses (`PU-021`) a target below the newest pinned version in the market (item 18). Cohort rosters closed at window end, late joiners audited `tenant_joined_after_window` and skipped (item 16). `_move` holds `tenant_ahead` without calling the mover (item 18).
- services/control-plane/packupgrade/fakes.py: `FakeStepUps`; `FakePinMover` refuses a downgrade and a disallowed roll-back target.
- services/control-plane/packupgrade/README.md: matches the final behaviour (item 26); open item 3 updated, open item 4 added.
- services/control-plane/tests/packupgrade/pu_support.py: step-ups registered per subject; test_packupgrade_review2.py: 15 tests.
- docs/PLAN.md: CMP-054 row (real AuditStore retry rule, UpgradeStore one-transaction guarantees with race tests, real StepUpVerifier) and CMP-047 row (mover refuses lower target and disallowed roll-back target) (items 22, 37). Both rows are on this branch's base.

## Delegated tasks
- Read-only diff review (Sonnet subagent, different model from the writer): no real defects. Four low notes, none a bypass: PU-021 before PU-023 when both apply (error-code order only); a stale or unverifiable signer step-up returns PU-012, only an unknown or someone else's ref returns PU-011; a pinned tenant with no registry row is not seen by the create check (registry port limit); a schedule stored before `rosters`/`lateJoiners` existed refuses PU-001 (no real store yet).

## Decisions
- A cohort window never seen open by an advance takes the rows at its first close as the roster, so those tenants count as left (fail closed).
- Roster tenants that are no longer in the registry rows are not counted as left.
- A step-up verifier error refuses `PU-012` (the step-up could not be verified).

## Tokens or cost
Unknown.

## Next step
Eldon's re-review of #503 (Tier 3).
