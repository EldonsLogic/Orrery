# Session log: plt-011-crash-charge-alert

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5 (builder); reviewer to be Claude Sonnet 5.5 (same family, another model)
Plan IDs: PLT-011

## Summary
PLT-011 slice C1b, alert half: when the sweep charges a sent budget hold its estimate after its TTL, the same database transaction now owes one `estimate_charged` alert, on both stores, delivered through the existing alert sink. The usage event of such a charge and its "this is an estimate" marker are not built: they wait on a founder question.

## Files touched
- `services/gateway/migrations/0006_crash_charge_alert.sql` (new): a trigger on the hold writes the owed alert; `owe_own` claims only the commit's own items; refuses every version but 5, in one transaction.
- `services/gateway/budget_postgres.py`, `services/gateway/budget_store.py`: the new kind, the connection check for 0006, the in-process store owes the same in `sweep()`.
- `services/gateway/README.md`: migration list, set-up, upgrade 0005 to 0006, owed alerts, sweep.
- `docs/decisions/ADR-0138-regional-ai-budget-store-on-postgresql.md`: one sentence of decision 4 (a due release keeps a hold counting only if the hold was sent).
- Tests: new `services/gateway/tests/test_plt_011_postgres_crash_alert.py`; `test_plt_011_owed.py`, `test_plt_011_budget_store.py`, `test_plt_011_postgres.py`, `test_plt_011_postgres_release.py`.

## Decisions
- A trigger instead of a changed `sweep`: the sweep and its lock order stay as migration 0005 wrote them.
- Holds charged before migration 0006 owe nothing; there is no backfill.
- An older gateway on a version-6 database keeps working and leaves the alert owed for a new gateway.

## Tests
- PostgreSQL 17 with REQUIRE_PG_TESTS=1, serial: `test_plt_011_postgres*.py` 243 OK (231 before).
- Gateway test folder without a server: 1420 passed. With the budget server: 1664 run; only the 3 public-links PostgreSQL suites failed to start, because their own server variables were not set.
- Nine breaks of the new guards in a scratch copy: eight turned a named test red; the extra `REVOKE` on the trigger function is a second layer that the default privileges of 0001 already cover.
- Not run here: the full repository suite; statements in flight while 0006 runs on a live database.

## Tokens or cost
Unknown.

## Next step
PLT-011 slice D (sweep, release retry and `deliver_owed` on a schedule in the gateway process, with an alarm on the age of owed items and old due releases). ADR-0138 limit (c) and `contracts/model-call.md` section 6 item 3 still say that a crash charge has no alert.
