# Session log: plt-011-shared-latch

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder for coordinator 244; three advisor calls)
Plan IDs: PLT-011

## Summary
PLT-011 slice B: an operation the gateway could not finish after dispatch (a failed commit or charge without a hold, or an unwritten usage event) is now kept by the budget store per tenant with its original operation id. Every gateway process refuses that tenant (never another) until it is settled, and settling replays exactly that operation, so the cost lands once.

## Files touched
- `services/gateway/migrations/0003_unsettled_charges.sql`: new. Refuses a database not at version 2, sets 3. Table `unsettled`; `record_unsettled` (idempotent on the id, refuses another tenant's hold), `settle_due` (replays with the original id, one subtransaction each), `event_written`, `reserve_unless_latched` (the gateway's role loses `reserve`), administrator-only `write_off`, and a trigger so `sweep` never prunes the record of a hold whose operation is still due.
- `services/gateway/budget_store.py`: port gains `record_unsettled`, `settle_unsettled`, `mark_event_written`, and an `op_id` on `commit` and `charge_unreserved`; `TenantLatched`; `UnsettledCharge` rebuilt (operation, estimate, layers, due flags); the process-wide `StoreFailureLatch` is gone. The in-process store implements the same rules.
- `services/gateway/budget_postgres.py`: the new port methods; a charge the database cannot take is kept in memory and refuses only its tenant until written, before any reservation (PLT-028 seam named).
- `services/gateway/router.py`, `metering.py`: operation ids made before the first attempt; a failed commit writes its usage event at once and records the charge; a meter failure records an owed event; a latched tenant is refused by the store.
- After the second advisor call: the lost usage event is stored with the charge (jsonb, id and time fixed before the first attempt); a charge without a hold first written down 4 minutes or more after it was tried is not replayed when its record is missing (the sweep prunes at 5) and waits for an administrator; `settle_due` locks charges, holds, then all layers in rank order before replaying; the in-memory copy is kept before the write is tried.
- After the third advisor call: a charge from `GatewayMeter.record_call` carries no estimate (its hold is never marked sent, so a lost hold record must not count as charged); a test of settling while two sweeps charge the same expired holds; the lost-answer kill test now stops any retry from reaching the database.
- Tests: new `test_plt_011_shared_latch.py` (runs on both stores) and `test_plt_011_postgres_latch.py` (real processes; SIGKILL after a record, while settling, after a settle whose answer was lost, and during an outage; the age rule; lock-order tests against a commit and against sweeps); older tests moved to the per-tenant API; `tests.yml` runs `test_plt_011_postgres*.py`.
- `services/gateway/README.md` (budget part), ADR-0138 (dated additions, still Proposed).

## Decisions
- None new. The latch reaches only the charge's tenant: what a failed charge may still owe is overrun, which contract section 6.4 already keeps from other tenants, so the platform row is never unsure for them.
- Suggested contract wording for Eldon (not edited): section 5, `meter_unavailable` also covers "the tenant has an unsettled charge".
- `services/gateway/__init__.py` is outside this slice's paths, so `TenantLatched` and `new_op_id` are imported from `gateway.budget_store`; exporting them from the package is a one-line follow-up.
- Every new check was broken on purpose in a scratch copy (23 breaks, rerun on the final code), all caught; one row lock was not broken on purpose (the operation id already makes a double replay harmless).

## Fix round 1 (review c248 on #971, fixer Claude Opus 5.5 for coordinator 249, two advisor calls)
- M1: one ids-only error log helper (`LatchLog`) for both stores: tenant, charge id and a fixed reason code, once per charge and reason per latch, cleared when a reservation goes through. The admin query for latched tenants is in the README.
- M2: `_require_short_str` refuses NUL and lone surrogates (every text that reaches the store passes through it). A record the database still refuses for its content (SQLSTATE class 22 or 23, or a value the driver cannot send) is kept for its own tenant only and is no longer tried on other tenants' calls; the content refusals in `record_unsettled` carry SQLSTATE 22023.
- M3: deferred to slice C, written in the README and ADR-0138 (needs a new return shape and a durable "alert owed" mark).
- M4: the stored event is kept only while it is owed and emptied by `event_written` and `write_off`; the repeat comparison no longer includes it; ADR-0138 names what is stored and for how long.
- L1 refuse an enforced `code` call of a latched tenant; L2 tests for the four survivors; L3 the in-process store keeps operation ids; L4 `close()` logs, `settle_unsettled` lists unwritten charges; L5, L6 texts; L7 settle picks rows tried longest ago first, the sweep prune skips kept records, `write_off` needs who and why.
- Tests at the fix head (own PostgreSQL 17.12 container, CI digest, 512 MB): `test_plt_011_postgres*.py` 153 OK, `test_plt_011*.py` 286 OK, whole gateway suite 805 OK (none skipped, 1 expected failure), Operate gateway tests 20 passed. 41 one-line breaks: 40 caught, 1 redundant second guard survives (the router builds the event only when owed). Repo checks OK.

## Tokens or cost
Unknown.

## Next step
PLT-011 slice C (crash-charge usage events and alerts, automatic replay of an owed event, durable retry of a failed release) and slice D (wiring with no cloud). Both wait on review of this slice (Tier 3: Eldon line by line, RULES 42).
