# Session log: plt-011-postgres-store

Date: 2026-12-19
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-011

## Summary
PLT-011, durable store slice 1: `PostgresBudgetStore`, a regional budget store on PostgreSQL behind the unchanged `BudgetStore` port, with its first migration, tests on a real server, one CI step and ADR-0138 (Proposed). Built by an implementation sub-agent in the worktree for branch `plt-011-postgres-budget-store`, based on main 9f80c44e8. The coordinator commits, pushes and opens the PR.

## Decisions
- Partner, 2026-12-19, card answer "7. A": PostgreSQL in each country region. The design and the driver are in [ADR-0138](../decisions/ADR-0138-regional-ai-budget-store-on-postgresql.md).
- `router.py` and `metering.py` are unchanged: every store error already ends in a refusal, a withheld reply or a logged failed release.
- Q-903 to Q-907 are untouched.

## What was built
- `services/gateway/migrations/0001_budget_store.sql`: schema `gateway_budget`, two no-login roles, seven functions the gateway may run.
- `services/gateway/budget_postgres.py`: the client. Retries with one operation id, a hard time limit, every answer checked, no driver text in errors or logs.
- `services/gateway/budget_store.py`: the in-process store now refuses a float or bool amount, as the new one does (shared test).
- `services/gateway/tests/test_plt_011_budget_store.py`: its port tests go through three small hooks, so the same tests run on both stores. The late-reply test uses a retention of 300 s instead of 1 s, the shortest the new store accepts.
- `services/gateway/tests/test_plt_011_postgres.py`, `plt_011_pg.py`: the shared suite on PostgreSQL, a random comparison of both stores, several processes, processes killed at each step, lost connections, wrong region, tenant against tenant, rights, odd answers.
- `services/gateway/requirements.txt` (new, asyncpg 0.32.0), one export in `__init__.py`, the README part, two NOTICE.md rows, one step in `.github/workflows/tests.yml`, ADR-0138 and its INDEX row.

## Store errors and what the router does
| Store result | Router |
|---|---|
| `headroom` or `reserve` fails for any reason | refused before dispatch, `meter_unavailable`, nothing charged |
| `reserve` over a cap | `budget_refused`, `exceeded`; a platform refusal carries no totals |
| `commit` or `charge_unreserved` fails after its retries | reply withheld, store latched in this process, charge kept for an operator |
| `commit` says the hold is gone | charged once without a hold, as an overrun |
| `release` fails | logged; the hold counts until its TTL |

## Plan for the rest of PLT-011 (partner lane, one PR each)
1. **Durable failure record.** A commit that fails for good is remembered only by its own process (`StoreFailureLatch`), and an unfinished charge without a hold has no id to settle by. Store unsettled charges and the latch in the region's database, so every process refuses until an operator settles, and settle with the original operation id so nothing is charged twice. While the database is down the record has to wait on local disk, which depends on the audit spool (PLT-028).
2. **Alerts that survive a crash.** An overrun alert is lost if the gateway dies between the commit and the delivery. The hold record already keeps the overrun; add a delivered mark and a reader. The receiving stream is PLT-032.
3. **Wiring and upkeep.** Build the regional stores from deployment settings, refuse a router TTL margin shorter than the store's `settle_deadline_s` (nothing checks it today), run `sweep()` on a schedule, a migration runner with a version check, and spend recorded directly through `GatewayMeter.record_call`, which still goes to the in-process store. Needs the region databases (INF-002, INF-004) and the secret store ADR (ADR-0131).

Waits on others: budget windows, monthly reset and pruning of old session and run rows (PLT-021, after this row); run-token ids in the gateway context from the caller (Eldon's lane); Q-903 on the spool (PLT-028); Q-904, Q-906, Q-907 on the founders.

## Open question
Platform cap per region or across regions (question 2 of the 2026-12-16 log): still open. Built per region, as the port already worked.

## Checks run
PostgreSQL 17.12 in an own container with a 512 MB limit, asyncpg 0.32.0, Python 3.12.
- Budget store tests without the two that assert on elapsed time: 182 passed. 56 of the older port and router tests run on both stores.
- The new CI step run as written, in a scratch copy without those two tests: 83 passed.
- Whole gateway suite with PostgreSQL, the two elapsed-time tests included, with the computer to itself: 458 run, OK (1 expected failure, as before).
- Breaking one guard at a time in a scratch copy (32 guards): all 32 caught by a test. One of them, the server-side time limits, first survived because a second setting covers for it, and is now checked directly.
- Database server killed while 8 threads spent, then restarted: 618 commits acknowledged, 618 kept, no hold left over.
- No server: skipped with a message; with `REQUIRE_PG_TESTS=1`: an error. Operate tests that import the gateway, without the driver installed: 20 passed.
- `check_docs`, `check_repo_hygiene`, `scan_secrets`, `check_plan_independence`, `check_licence_inventory`: OK. The engine pin-copy and image licence tests (they read NOTICE.md and the register) pass with and without the licence patch.
- `check_lanes.py` reads commits only, so it could not run before the commit. By hand from `scripts/lanes.json`: every `services/gateway/` path is partner lane; the ADR, INDEX, NOTICE.md, this log and `tests.yml` are shared and need Eldon's review.
- **`check_licences.py` fails**: asyncpg has no entry in `scripts/licence_policy.json`. Adding it and its row in `docs/legal/licence-register.md` makes both licence checks pass in a scratch copy. Both files were outside this session's paths, so the coordinator applies the patch.

## Found on the way
- The random comparison of both stores caught a real error before review: a layer without a cap read as "no room" in the headroom query.
- Three tests stay on the in-process store only, because they read its internal lists or its memory bound. Pruning has its own PostgreSQL test.

## Tokens or cost
Not measured.

## Next step
Coordinator: apply the licence patch, commit, push, open the PR (Tier 3), and ask a different model for the RULES 42 security review. Then slice "durable failure record".
