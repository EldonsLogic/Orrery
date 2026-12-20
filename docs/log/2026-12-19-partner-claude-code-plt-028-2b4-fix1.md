# Session log: plt-028-2b4-fix1

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent)
Plan IDs: PLT-028

## Summary
Fix round 1 on #874 (audit spool, recovery step 5): a flaky test made stable, the README and port docstring corrected, and three tests added. No change to package behaviour.

## What was done
- **CI:** `flusher_ticks` (slice 2b-3 tests) started from the real clock, where `(x + 60) - x` can round to just under 60. It now starts on a whole second. The other PLT-028 test files have no such case.
- **L1:** the README and the port docstring say that the start call may still be pending when the deferred thread calls, so the adapter must be thread-safe and bound both calls.
- **L2:** README condition 1 gives the true window: until step 5 gets an answer, also over a clean restart during an outage. Only a checkpoint at 0 can then pass.
- **M1:** README condition 1 says that an adapter that does not name both the instance and the stream, or passes a driver type, stops a good file for good, and that spec 6.7 does not state this yet.
- **Tests:** three breaks that survived the review are now caught: no `stream_guard` at start, `_compared` set before COMMIT, a non-daemon deferred thread.

## Not done
- **L4** (refuse `store=None` outside dev and test): stopped, as the brief says, because it is more than a few lines. Nearly every PLT-028 test starts without a store in the default environment, `production`. Probed on a copy: two test helpers and three tests must change, and `test_test_hooks_refused_in_production` would then pass even without the check it tests, so it must change too.
- **L3:** left for step 7 (part 4).

## Tests
- All seven `test_plt_028_*` suites: 234 passed, 3 of them new.
- Each of the three breaks fails its new test. With the clock value that failed in CI, the old helper fails and the fixed one passes.
- Not checked: CI, a real store, the production volume type.

## Files touched
- `services/gateway/spool/README.md`, `services/gateway/spool/store.py` (docstring only)
- `services/gateway/tests/test_plt_028_audit_spool_slice2b3.py`, `services/gateway/tests/test_plt_028_audit_spool_slice2b4.py`
- this log

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
PLT-028: the fix-check of this round by a different model, then part 4 (step 7 and reconcile, TX5, TX10, TX11). The spec owner is asked about M1 separately.
