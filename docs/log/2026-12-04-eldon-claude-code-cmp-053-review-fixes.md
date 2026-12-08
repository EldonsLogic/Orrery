# Session log: cmp-053-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-053

## Summary
Fixed review round 1 on PR #503 (CMP-053 tenant upgrade scheduling): a roll-back always ends, one open schedule per market, the roll-back target is re-checked, plus three of four Lows; failing tests first.

## Files touched
- services/control-plane/packupgrade/scheduler.py: hold from `rolling_back` (release returns to it); roll-back refusal or lost answer auto-holds; `rollback_superseded` and `rollback_blocked` final tenant states, audited first; one open schedule per market (`PU-023`, pre-check plus store guard); unpinned tenant holds as `tenant_unpinned`; tenant audit id includes the attempt.
- services/control-plane/packupgrade/ports.py, fakes.py, errors.py: `open_schedule` port, store refuses a second open schedule inside the same write, roll-back target check stated in the `PinMover.rollback` contract, `PU-023`.
- services/control-plane/packupgrade/README.md: new behaviour; at most one move in flight after a hold; late cohort tenants.
- services/control-plane/tests/packupgrade/test_packupgrade_guards.py: 24 tests for findings 1 to 5 and 7; test_packupgrade_hold_rollback.py: two tests updated to the new end states.

## Delegated tasks
- Read-only diff review (Sonnet subagent, different model from the writer): 2 real defects (a hold did not stop an in-flight roll-back batch; a tenant with no pin looped hold/release), 2 gaps (blocked roll-back reported as `rolled_back`; a missing index blocked tenants for good), 2 nits. All four fixed with failing tests first: intent save before each roll-back move, no pin ends `rollback_superseded`, final state `rollback_blocked`, missing index refuses `PU-031`. Nit on `at` in retried audit bodies noted in README open item 1; orphan audit entry on a lost create race is allowed by audit-first.

## Decisions
- Roll-back refusal holds the schedule (same rule as a failed forward move) instead of retrying on every tick. A founder's release resumes it.
- A roll-back whose earlier version is no longer allowed ends that tenant `rollback_blocked` (final), not a hold, so a market is never stuck behind an open schedule.
- Finding 6 (tenant added after its window closed) kept fail closed and documented, not changed: counting only tenants present at close needs a roster design choice.

## Tokens or cost
Unknown.

## Next step
CMP-054 row should state that a same-id audit write is a retry only when the body matches (finding 7); that is outside this task's allowed paths. Eldon's line-by-line on #503 is still due (Tier 3).
