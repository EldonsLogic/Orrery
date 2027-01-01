# Session log: plt-011-housekeeper

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: PLT-011

## Summary
PLT-011 slice D, PR 3: the budget housekeeper. It sweeps each regional budget store on a schedule inside the gateway
process, retries releases that failed, delivers owed usage events and alerts for every tenant, and raises an alarm
when the oldest owed item or the oldest release still due gets old. Also the open points of the review of #1224:
two release behaviours without a test, and the test proxy that failed to close on macOS.

## Files touched
- services/gateway/housekeeper.py (new): `HousekeeperConfig` (every value required) and `BudgetHousekeeper` (one
  daemon thread per store, each step on its own with its own backoff, alarm log lines, a watcher thread that raises
  the alarm while a step such as a hanging alert sink runs too long, a stop between steps).
- services/gateway/migrations/0007_backlog_age.sql (new): one read-only function for the alarm (ids, ages, counts),
  refuses every version but 6, one transaction.
- services/gateway/budget_store.py, budget_postgres.py: `backlog()` on the store port and both stores; the read on
  the login's allow-list; the store selectors list their stores.
- services/gateway/router.py: `budget_stores` property; docstring.
- services/gateway/README.md: housekeeper, alarm lines, upgrade 0006 to 0007 (and 5 to 7 in one stop), set-up list.
- docs/decisions/ADR-0138: three sentences that this work and the crash alert of #1231 made untrue (limit (c), the
  "still open" line, the alarm on owed items); decision 3 names the one `STABLE` read.
- docs/open-questions.md: Q-1042 to Q-1044 (refund after a too-late release, how long written-off rows are kept,
  writing a kept release to disk), open for both founders.
- Tests: test_plt_011_housekeeper.py (new, in-process), test_plt_011_postgres_housekeeper.py (new, PostgreSQL), two
  tests in test_plt_011_postgres_release.py, the test proxy's close; the pinned list of functions the gateway login
  may run gains `backlog_age` (test_plt_011_postgres.py); two 0006 version tests now use a database of version 6.

## Decisions
- A small migration 0007 was needed: no function the gateway's login may run gives the age of a release still due.
  The administrator step to end one due release (PR 4) therefore becomes migration 0008.
- The alarm is an error log line, not a new alert kind: the alert sink may be why items grow old, and two processes
  would send it twice.
- No version refusal for 0007 in the connection check: a missing read fails only the housekeeper's alarm step, never
  a customer's call.

## Checks
- Before fix round 1: each new guard turned off once in a scratch copy, 17 of 18 caught by a named test (the extra
  REVOKE in 0007 stays green because the default privileges of 0001 already withhold it, a second layer); the whole
  gateway test folder with PostgreSQL 17 and REQUIRE_PG_TESTS=1: 1771 tests OK (1 expected failure).
- After fix round 1: the PostgreSQL suites of the budget store (PostgreSQL 17.12, REQUIRE_PG_TESTS=1, serial): 257 OK,
  and 258 OK joined with the head of #1231; the gateway folder without a server: 1441 OK (9 skipped, 1 expected
  failure). The whole folder with PostgreSQL was not repeated. Ten guards of this round turned off once each (per-step
  backoff, backoff counted from the failure, the stop check, the reset at start, the alarm while a step waits, the
  delivery limit and deadline, STABLE, due releases counted, the clamp of a negative age): each caught by a named
  test. Repo hygiene and docs checks clean.

## Fix round 1 (first read by a second Claude model)
- Medium 1: each step backs off on its own (`run_due`, `next_wait(region, step)`), its wait counted from its failure:
  a failing alarm read never slows sweep or delivery, a failing sweep never slows delivery; the step-failing alarm
  repeats on every pass while a step fails, also while it waits out its backoff.
- Low 2: `stop()` ends a pass after its current step; the README says to close the stores only after `stop()`
  answered True. Low 3: ages and backoff count from `start()`. Low 4: the README says slice D exists, is off and no
  gateway starts it yet. Low 5: charges land once, sends are at least once, everywhere. Low 6: ADR-0138 decision 3
  names the one `STABLE` read. Low 7: one test each for the five mutants that survived (delivery limit, delivery
  deadline, releases counted, `STABLE`, a negative age). Low 9: the README names what the alarm covers and says it
  does not cover everything. The README says the new read shows ids, ages and counts of any tenant of the region.
- README line of the 0005 to 0006 upgrade (fix-check of #1231): an alert an earlier call could not send waits behind
  every crash alert not yet tried, one call each (never-tried items are claimed first).
- Nit 8 (per-process list of undelivered alerts): not changed; see the PR text.

## Tokens or cost
Unknown.

## Next step
Fix-check of fix round 1 by the same reviewing model; then PR 4 (keep the amount when a call that never left is charged; the
administrator step to end one due release, migration 0008).
