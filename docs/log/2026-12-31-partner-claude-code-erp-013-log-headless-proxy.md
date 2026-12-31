# Session log: erp-013-log-headless-proxy

Date: 2026-12-31
Author: partner
Tool and model: claude-code; builder Claude Opus 5.5, reviewer to be Claude Sonnet 5.5 (same family, a different model)
Plan IDs: ERP-013

## Summary
ERP-013 PR 2, which stands on PR #1223. The operator log check of switch-on point 4 now covers the headless image's
entry and a proxy in front of it, on a real bench. This PR also fixes the four Lows of the first read of #1223. The
live switch stays off.

## Files touched
- `apps/engine/change_engine/change_engine/tests/test_erp_013_live_bench_switch_on.py`:
  - test 06's probe moved into helpers;
  - new test 06b: the headless entry, started as the headless compose file starts it;
  - new test 06c: nginx of the pinned base image in front of that entry, in two forms (the path as written, and
    the path resolved).
- `infra/dev/docker/run_erp_013_bench.py`: the minimum count is 28 (two more switch-on tests).
- `apps/engine/change_engine/change_engine/tests/test_erp_013_live_switch_on.py`: two exact-pair tests (#1223 read
  L1).
- `apps/engine/change_engine/change_engine/importer/live_check.py`: the `stock_held_before` docstring:
  - both ways the read is stricter than the engine;
  - why the pair filter matters;
  - which layer backs the read (#1223 read L2, L4).
- `apps/engine/change_engine/change_engine/importer/README.md`:
  - the operator log paragraph and switch-on point 4 (tests 06b and 06c);
  - the refusals that still come without a row (L3);
  - the second stricter case (L4);
  - the second-layer wording (L2).

## Checks
- Local bench (own project, removed afterwards): 28 tests passed, in about 415 s for the classes.
  - 06b: all 38 probes (19 paths, signed and anonymous) got 404 "Not Found". A login got 404 there and 401 from the
    dev server.
  - 06c: in both forms, 36 probes got 404 and 2 got nginx's own 400 (one path climbs above the root). The written
    `..` resolves to the ping only in the second form. The log line was never served.
- Mutations on the bench:
  - the engine's own application in place of the headless entry: 06b and 06c red;
  - the second nginx form not resolving: 06c red.
- Offline: the ERP-013 test files and the bench runner test: 1108 passed, 28 skipped.
  - Each loosened pair filter turns a named L1 test red.
- Corrections to the PR 1 log:
  - The claim "the Python pair filter alone survives because the query is exact" was wrong. The query returns the
    held pairs of the whole batch, and only that filter maps them to rows. It is pinned now.
  - "The bench was not run in this session" is out of date: the bench job has since passed at that head.

## Decisions
- None in the repo. The partner on the two cards of PR 1: "A as recommended for all opened cards" (#950 comment
  8253059538). That means:
  - a due date missing on an opening invoice line is refused with its row;
  - a new plan row will hold the switch conditions that wait on a person or another row.
  That plan edit is the coordinator's.

## Tokens or cost
Unknown.

## Next step
ERP-013:
1. A due date per opening invoice (a missing date refused with its row).
2. The entry point that takes company and person from the trusted session only.
3. The job green at the final head.
