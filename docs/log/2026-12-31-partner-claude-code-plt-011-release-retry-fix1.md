# Session log: plt-011-release-retry-fix1

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: PLT-011

## Summary
Fix round 1 of PR #1224 (PLT-011 slice C2, the retry of a failed hold release), after the first read by another Claude
model (three Medium and seven Low findings).

## Files touched
- services/gateway/migrations/0005_release_retry.sql (edited in place, not on main yet): the sweep never charges or
  ends a hold whose release is written down and still due, however many are due (M1); at most 50 releases per call
  (under the 64 subtransactions a session keeps cached, L7); a release row finds its hold within its own tenant only,
  the unreachable second tenant check is gone (L2); the prune keeps a row that holds the record of a usage event
  written for it (L1); an index on due releases by tenant and hold.
- services/gateway/budget_postgres.py: a reservation writes down at most 20 kept releases and starts none after
  0.25 seconds, the sweep stops at its deadline; a write that fails for an outage moves that release to the back (M3);
  the redundant connection check for the new sweep is gone (L2); the sweep docstring matches the code (L3).
- services/gateway/router.py: the comment on a failed release matches the code (L3).
- services/gateway/tests/test_plt_011_postgres_release.py: 15 new tests (M1, M3, the eight untested guards of L2,
  the own-tenant checks and the new limits); the hold lock waits until no gateway statement runs before it lets go (M2).
- services/gateway/README.md: the release and prune points follow the code (M1, M3, L1, L3).
- docs/open-questions.md: Q-1040, the difference from contract section 6.3 (L4).

## Decisions
- None new. The difference from contract section 6.3 is Q-1040 (Eldon's wording; blocks real customers, not the
  merge).

## Checks
- M2 cause reproduced under load (100 busy processes): with the round-0 helper the test failed 80 of 140 runs over
  store deadlines 0.70 to 1.00 s (all runs from 0.85 s up, none at the test's own 0.8 s; an earlier run failed 1 of
  30 at 0.8 s); with the fix 0 of 280 runs.
- 37 breaks of guards (16 from round 0, updated, and 21 new), each caught by a named test.
- Migration 0005 on a filled version 4 database (151 holds, 74 owed items, 43 unsettled rows): data unchanged; a copy
  broken before COMMIT stays at version 4, unchanged; a second run is refused.
- A reservation with 10,000 kept releases: 31.4 s before, 0.08 s after; nothing lost.
- PostgreSQL suites 231 OK; gateway unit suites 227 + 33 passed; Operate tests 72 passed; hygiene, secret scan and
  docs check clean.

## Tokens or cost
Unknown.

## Next step
Fix-check of PR #1224 by the same reviewing model; then PLT-011 slice C1b and slice D.
