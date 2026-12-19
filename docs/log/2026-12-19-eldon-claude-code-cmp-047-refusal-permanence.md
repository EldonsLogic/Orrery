# Session log: cmp-047-refusal-permanence

Date: 2026-12-19
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-047

## Summary
The `packupgrade` scheduler now reads the mover's `permanent` flag (ADR-0093 section 6, Refusals): a permanent forward refusal is never tried again (the market stays held `move_failed`, no new mover call), a permanent roll-back refusal ends the tenant `rollback_blocked` (audited `rollback_refused_permanent`, final), and a transient refusal or a missing or non-bool flag keeps the earlier behaviour (hold, new attempt after a release).

## Delegated tasks
- Coordinator brief (CMP-047 slice 4, Tier 3): done in this session by one worker, tests first (8 of 13 new tests failed before the change), no sub-agents.

## Files touched
- `services/control-plane/packupgrade/scheduler.py`: `_refusal` helper; forward refusal stores `permanent` and `refusalCode`, permanent ones are not retried; roll-back permanent refusal ends `rollback_blocked`.
- `services/control-plane/packupgrade/README.md`: Refusals bullet, release and roll-back wording, CMP-047 open list updated.
- `services/control-plane/tests/packupgrade/test_packupgrade_refusals.py`: new tests.

## Checks
- `uv run --no-project --with pytest --with jsonschema --with referencing python -W ignore -m pytest services/control-plane/tests/packupgrade -q`: 234 passed.
- Own security review (Opus 5.5) before the PR; a second-model review follows from the coordinator.

## Decisions
- None new. Follows ADR-0093 section 6. The pin registry marks `follow_up_open` and `pin_not_store` permanent although their cause can be fixed later; a permanently refused forward tenant then needs a roll-back and a new schedule (fail closed). Recorded in the README.

## Tokens or cost
Unknown.

## Next step
- CMP-054 still lists the scheduler-side permanent mapping (was CMP-062); it can be ticked off there once this merges. The rest of CMP-047 (authoritative answer per forward request id, `fromVersion` compare-and-set on `check_upgrade`, `pin_changed` event) stays open.
