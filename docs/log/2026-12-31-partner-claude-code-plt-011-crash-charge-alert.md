# Session log: plt-011-crash-charge-alert

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5 (builder); reviewer Claude Sonnet 5.5 (same family, another model)
Plan IDs: PLT-011

## Summary
PLT-011 slice C1b, alert half: when the sweep charges a sent budget hold its estimate after its TTL, the same database transaction now owes one `estimate_charged` alert, on both stores, delivered through the existing alert sink. The usage event of such a charge and its "this is an estimate" marker are not built: they wait on a founder question.

## Files touched
- `services/gateway/migrations/0006_crash_charge_alert.sql` (new): replaces `sweep` with the same body as 0005 plus one added line, a call of the new internal function `owe_estimate_charged`, which writes the owed alert of every sent hold the sweep charges; `owe_own` claims only the commit's own items; refuses every version but 5, in one transaction.
- `services/gateway/budget_postgres.py`, `services/gateway/budget_store.py`: the new kind, the connection check for 0006, the in-process store owes the same in `sweep()`.
- `services/gateway/README.md`: migration list, set-up, upgrade 0005 to 0006 (in fix round 1: the order, stop every gateway, run 0006, start new gateways only, with a reason for each; what an older gateway on version 6 does to a tenant's other owed alerts), owed alerts, sweep.
- `docs/decisions/ADR-0138-regional-ai-budget-store-on-postgresql.md`: decision 4: a due release keeps a hold counting only if the hold was sent; in fix round 1, limit (c) and the open item of slice C1b now say the alert of a crash charge exists and its usage event does not.
- Tests: new `services/gateway/tests/test_plt_011_postgres_crash_alert.py` (in fix round 1, plus a test that pins the alert writer's fixed `search_path`); `test_plt_011_owed.py`, `test_plt_011_budget_store.py`, `test_plt_011_postgres.py`, `test_plt_011_postgres_release.py`.

## Decisions
- A changed `sweep` with one added line, not a trigger: the alert is written after the sweep has locked the holds it charges and before it takes any layer lock, and the rest of the sweep and its lock order stay as migration 0005 wrote them.
- Holds charged before migration 0006 owe nothing; there is no backfill.
- An older gateway on a version-6 database is a safe mistake, not a way to run: it keeps working and leaves the alert owed for a new gateway. An upgrade stops every gateway first.

## Tests
- PostgreSQL 17 with REQUIRE_PG_TESTS=1, serial: `test_plt_011_postgres*.py` 243 OK (231 before).
- Gateway test folder without a server: 1420 passed. With the budget server: 1664 run; only the 3 public-links PostgreSQL suites failed to start, because their own server variables were not set.
- Nine breaks of the new guards in a scratch copy: eight turned a named test red; the extra `REVOKE` on `owe_estimate_charged` is a second layer that the default privileges of 0001 already cover.
- Fix round 1 (review of Claude Sonnet 5.5, round 1 of 2, no Blocker or High): the four findings fixed (this log, the upgrade order, the older gateway's delivery, a `search_path` test). PostgreSQL 17.12, REQUIRE_PG_TESTS=1, `unittest discover -p 'test_plt_011_postgres*.py'`: 244 OK. Gateway folder without a server (`unittest discover`): 1421 OK, 8 skipped, 1 expected failure. Removing `SET search_path` from `owe_estimate_charged` in a scratch copy turns the new test red. No SQL changed.
- Not run here: the full repository suite; statements in flight while 0006 runs on a live database.

## Tokens or cost
Unknown.

## Next step
PLT-011 slice D (sweep, release retry and `deliver_owed` on a schedule in the gateway process, with an alarm on the age of owed items and old due releases). `contracts/model-call.md` section 6 item 3 still says that a crash charge has no alert (Eldon's lane; a corrected sentence is proposed on the pull request).
