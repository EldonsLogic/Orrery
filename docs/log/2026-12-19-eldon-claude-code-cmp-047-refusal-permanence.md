# Session log: cmp-047-refusal-permanence

Date: 2026-12-19
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-047

## Summary
The `packupgrade` scheduler now reads the mover's `permanent` flag (ADR-0093 section 6, Refusals): a roll-back move refused permanently for a target cause (`ROLLBACK_BLOCKING_CODES`, today `target_not_allowed`) ends the tenant `rollback_blocked` (audited `rollback_refused_permanent`, final); every other roll-back refusal holds `rollback_failed` with its `refusalCode` and a release retries it; a forward refusal is recorded with `permanent` and `refusalCode`, holds `move_failed`, and gets a new attempt after a release (ADR-0093 section 10); a refusal on a same-id retry of a `moving` or `unknown` record keeps it `unknown`, so a roll-back reads the pin.

## Delegated tasks
- Coordinator brief (CMP-047 slice 4, Tier 3): done in this session by one worker, tests first (8 of 13 new tests failed before the change), no sub-agents.

## Files touched
- `services/control-plane/packupgrade/scheduler.py`: `_refusal` helper and `ROLLBACK_BLOCKING_CODES`; forward refusal stores `permanent` and `refusalCode` and is retried after a release; an ambiguous record stays `unknown` on a refused same-id retry; roll-back ends `rollback_blocked` only for a permanent allow-listed code, else holds `rollback_failed` with `refusalCode`.
- `services/control-plane/packupgrade/README.md`: Refusals bullet, release and roll-back wording, CMP-047 open list updated.
- `services/control-plane/tests/packupgrade/test_packupgrade_refusals.py`: new tests.

## Checks
- `uv run --no-project --with pytest --with jsonschema --with referencing python -W ignore -m pytest services/control-plane/tests/packupgrade -q`: 234 passed.
- Own security review (Opus 5.5) before the PR; a second-model review follows from the coordinator.

## Decisions
- None new. Follows ADR-0093 sections 6 and 10: only target causes end a roll-back tenant for good, and a forward refusal is retried after a founder's release, so a later-fixed cause (for example `follow_up_open` or `pin_not_store`) clears on release.

## Tokens or cost
Unknown.

## Next step
- CMP-054 still lists the scheduler-side permanent mapping (was CMP-062); it can be ticked off there once this merges. The rest of CMP-047 (authoritative answer per forward request id, `fromVersion` compare-and-set on `check_upgrade`, `pin_changed` event) stays open.

## Review round 1 (PR #843, CHANGES)
- High 1 fixed: a refusal on a same-id retry of a `moving` or `unknown` record keeps it `unknown`, so a roll-back reads the pin (test: lost answer after landing, retry refused, roll-back moves the tenant back).
- High 2 fixed: only `ROLLBACK_BLOCKING_CODES` (today `target_not_allowed`) refused permanently end a roll-back tenant `rollback_blocked`; caller, approval, input, request and unknown codes hold `rollback_failed` with `refusalCode` and a release retries (tests use the real registry's refusal shape).
- Medium fixed: forward refusals, permanent or not, are retried after a release again (ADR-0093 section 10 runbook); the flag and code stay on the record and the hold audit.
- Doc fixed: README hold reason after the window closes (`cohort_incomplete`) and the fix-and-release wording.
- Checks: packupgrade suite 244 passed (14 of the new or changed tests failed first).
