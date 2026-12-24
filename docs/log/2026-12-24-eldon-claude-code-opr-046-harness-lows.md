# Session log: opr-046-harness-lows

Date: 2026-12-24
Author: eldon
Tool and model: Claude Code, claude-sonnet-5-6 (review of #940, written with claude-opus-5-6)
Plan IDs: OPR-046

## Summary
Review of #940 after merging main: no High, no Medium, nothing new in the product code. Closed the two open Lows of
the load harness (#936) that belong to this PR.

## Files touched
- services/operate/tests/readroutes/load_harness.py: a failed load is recorded and makes the cell INVALID, also when its
  call took the time limit; the stuck-loader probe no longer depends on how soon the slot threads start.
- services/operate/tests/readroutes/test_load_harness.py: one test for each (both failed before the change); the
  time-limit case uses the route's own limit.

## Checks
- Harness tests 30 passed, three times (Python 3.12); metrics and readroutes 376 passed, 1 skipped, before the change;
  studio report tests 8 passed.
- 200,000 altered dates, old reader against new: no difference outside the contract's fraction form.
- Harness at 2,500 events, 3 repeats, Apple M2 8 GB with other work running (load 6 to 13): main fails the 20-metric
  run (38 of 96 refused), this branch passes all four routes.

## Decisions
- None.

## Next step
Partner review of #940; the OPR-046 row stays `doing`.
