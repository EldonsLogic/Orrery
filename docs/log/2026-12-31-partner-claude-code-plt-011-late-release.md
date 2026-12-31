# Session log: plt-011-late-release

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: PLT-011

## Summary
PLT-011 part 4 (migration 0008): a release that comes after its hold was charged its estimate keeps the amount and a
trace; an administrator can end one due release by hand, with who, why and when; the budget housekeeper gains a settle
step that replays the due charges of every tenant of the region, and its alarm names the oldest unsettled charge still
due. Built on part 3 (the housekeeper, migration 0007), which is still in review.

## Files touched
- services/gateway/migrations/0008_late_release_trace.sql (new): refuses every version but 7, one transaction. The
  trace (`charged_at`, `est_cost`, `est_tokens`, agent and grant on the release's row, once per hold) from
  `settle_releases` and from `release_hold`; `sweep` never prunes a row with a trace; `write_off_release` for
  administrators (not granted; keeps who, why, when and the hold's amount); `due_tenants` for the gateway's login (ids only); `backlog_age` also counts charges
  due and names the oldest.
- services/gateway/budget_store.py, budget_postgres.py: `settle_all(limit)` on the port and both stores (PostgreSQL:
  writes down kept charges, lists tenants, replays each with `settle_due` in its own transaction with one attempt's
  time limit, logs and goes on when one fails, puts a failed tenant last on the next pass, no new tenant after
  `settle_deadline_s`); `Backlog.charges_due` and `oldest_charge`; `due_tenants` on
  the login's allow-list; an alarm read without the new columns fails closed.
- services/gateway/housekeeper.py: the settle step runs first in each pass (before the sweep); `charge_alarm_s` and
  `settle_limit` are required; the alarm line `charge due old`.
- services/gateway/README.md: upgrade 0007 to 0008, set-up list, the trace, ending a due release by hand, the settle
  step, the alarm line and its cover list, pruning.
- docs/decisions/ADR-0138: decision 4 (after limit (b): the trace, the step by hand, the settle step); decision 6 (the
  eighteen functions the gateway's login may run, by name, as pinned by the allow-list test).
- Tests: test_plt_011_postgres_late_release.py (new, PostgreSQL); three shared tests in test_plt_011_shared_latch.py
  (they run on both stores); two in test_plt_011_housekeeper.py; the step lists of two PostgreSQL housekeeper tests and
  the pinned allow-list (test_plt_011_postgres.py) follow the new step and function.

## Decisions
- The settle step replays through the existing `settle_due`, one tenant per transaction: no new charge rule, the same
  operation ids, and no layer locks taken across tenants in one transaction (which could deadlock with reservations).
  The new function the login may run only lists tenant ids.
- The settle step runs before the sweep, so a due commit lands before the sweep could charge its hold's estimate.
- The step by hand only stops the retry: it never frees the hold, so it cannot lower what counts against a cap.
- The memory store keeps no trace: its records end with the process, and its release never fails.
- Not built: a count of releases kept in a process's memory in the alarm read (optional item): the read itself fails
  while the database is out, which is when such releases exist, so it would show nothing.

## Fix round 1 (first read of #1245)
Claude Opus 5.5 (Claude Code). Findings 1 to 6 of the first read: `write_off_release` now ends an open hold free in the
same transaction (Q-1040: a call that never left costs nothing), refuses while a charge or an owed item of that hold
exists, keeps a charged hold's charge and one trace (Q-1042), records the login that ran it, and answers `released`,
`charged`, `ended`, `missing` or `not_due`; raced against a live sweep, a live commit and a second step, both orders;
`due_tenants` groups by tenant before it takes any row lock; one tenant's failure of any kind never ends the settle
step; a test for each of the eight guards the read found untested; the two `sweep` comments marked as in 0006. Also:
the alarm counts unsettled charges whose usage event is due as well (stage `meter`), and the housekeeper's sweep tries
once to write down each release its process kept and charges nothing in a pass that leaves one kept, with a bound of
three failed writes while the database answers. README and ADR-0138 decision 4 say what is true now.

## Checks
See the pull request text for the commands and counts of the final run.

## Tokens or cost
Unknown.

## Next step
Review of this part by a second model; then the usage event of a crash charge with the `estimate` mark and `hold_id`
once the contract fields are on `main` (PLT-011), and the founder questions Q-1042 to Q-1044.
