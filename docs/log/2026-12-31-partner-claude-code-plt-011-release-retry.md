# Session log: plt-011-release-retry

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5 (builder); reviewer to be Claude Sonnet 5.5 (same family, another model)
Plan IDs: PLT-011

## Summary
PLT-011 slice C2: a release of a budget hold that the database did not confirm is written down and retried with its own operation id until its hold has ended, by any gateway process of the region, never refusing its tenant; finished unsettled rows are pruned by `sweep()` by a stated rule, never one with money still due.

## Files touched
- `services/gateway/migrations/0005_release_retry.sql` (new): release rows in `unsettled` (`release_due`, `release_end`), `finished_at` set by a trigger, `record_release` (granted to the gateway's login), internal `settle_releases`, `reserve_unless_latched` retries the tenant's due releases first, `sweep` gets a third argument (how long a finished row is kept), retries due releases before it charges, and prunes finished rows. Refuses a database not at version 4.
- `services/gateway/budget_postgres.py`: `release` keeps one operation id; when the outcome is unknown it writes the release down (one short try) or keeps it in memory (at most 10,000), then raises as before. The tenant's next reservation and `sweep()` write down what was kept; `close()` logs what it drops. New `unsettled_retention_s` (90 days by default, at least 7). The connection check refuses a database without the functions of 0005 and allows `record_release`.
- `services/gateway/budget_store.py`: the port's `release` docstring. `services/gateway/router.py`: the `_release` comment. No change in behaviour of either.
- `services/gateway/README.md`: upgrade 0004 to 0005, setup list, the retry and what happens when it keeps failing, the prune rule.
- Tests: new `services/gateway/tests/test_plt_011_postgres_release.py` (18 tests); `test_plt_011_postgres.py` (the gateway's function set now has `record_release`); `test_plt_011_postgres_latch.py` (its direct `sweep` call takes the third argument).

## Decisions
- A release written down before the sweep reaches its hold ends the hold free, even after its TTL, because the record shows the call never left. Contract model-call.md section 6.3 still says a sent hold not ended within its TTL is charged, also one whose release failed: it needs Eldon's wording for this; this PR does not edit `contracts/`.
- A recorded release that meets a hold the sweep already charged gives nothing back (`too_late`), as section 6.3 says. Open question for the founders: give the estimate back instead (it would need Eldon's wording and a correcting usage event).
- The retry is durable only once the database has taken it: while the database is out it waits in the process's memory, and a process that stops then loses it (its hold is charged its estimate at its TTL, as before). Disk first is the audit spool's job (PLT-028), as for unsettled charges.
- Rows written off by an administrator are never pruned automatically: they are the record of a decision and hold who decided (a person's name) and tenant, agent and grant ids. Open question for the founders: delete them after the market's audit period instead (needs a line in docs/security/data-retention.md first).
- The release retry in `sweep` takes at most 100 rows per call (1000 took about half of the 1.5 s statement limit in a local test with the default settings).

## Tests
- PostgreSQL 17, REQUIRE_PG_TESTS=1, unittest (serial, as README says): `test_plt_011_postgres_release.py` 18 OK; every `test_plt_011_postgres*.py` 216 OK (198 before this slice + 18).
- Gateway unit suites that import the changed files: 227 passed (test_plt_011_budget_store, _owed, _sent_holds, _shared_latch, _slice2, test_gateway_metering, test_edge_gateway, test_plt_024_request_headers) and 33 passed (test_plt_037_usage_events, test_plt_043_redact_check, test_sec_004_gateway_isolation); Operate tests that import the gateway: 72 passed.
- 16 breaks of the new guards, each turned red by a named test: the sweep's release retry first, the tenant fence of `record_release`, the prune's checks (written off, owed item, anything due, 7-day floor), `finished_at` only when nothing is due, `release` keeping a failed release, the reservation and the sweep writing down kept releases, the connection check for migration 0005, the retry with the original operation id, the reservation's retry, `too_late`, one failing release never stopping the others, the cap of 10,000 kept releases.
- Not run here: the full repository suite and the PLT-028 spool suites (nothing they import changed).

## Tokens or cost
Unknown.

## Next step
PLT-011 slice C1b (the alert of a crash charge; the estimate marker of its usage event waits on Eldon's answer about `meter.ai_usage`), then slice D (`deliver_owed`, the sweep and the release retry on a schedule in the gateway process, with an alarm on the age of the oldest owed item).
