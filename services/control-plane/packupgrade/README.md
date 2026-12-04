# packupgrade: tenant upgrade scheduling (CMP-053, Tier 3 compliance)

Standard library only, ports with fakes (no real store, registry or pin mover yet). Schedules and tracks tenant moves to a newly published country pack version. Contract: [country-pack-store.md](../../../contracts/country-pack-store.md) assumption 14.

- `create`: one market and one published, non-withdrawn version at or above the floor, bound to its `contentDigest` and `publishId`; cohort windows `canary` then `general`, in the future, ordered, not overlapping. Needs the market accountant's boundary approval with a fresh step-up (Q-657); the actor is a founder or that accountant. Takes no tenant list and no values.
- `advance` (scheduler service or a founder): moves the tenants of the open cohort window, read from the registry rows (never from the caller), through the registry's pin mover (`check_upgrade`, CMP-047), in batches. A later cohort runs only after every earlier cohort is done. The schedule holds itself (audited, service actor) when a move fails, a window closes with tenants left, a registry row does not match, or the target is no longer allowed.
- `hold` (founder or market accountant, step-up within 300 s, reason) stops all forward moves; `release` (founder) resumes and retries failed tenants.
- `rollback` (one founder, step-up within 300 s, reason and approval ref, Q-655): the next `advance` moves every tenant this schedule moved back to the version it came from, outside any window; failures stay `rollback_failed` and are retried until the schedule is `rolled_back` (final).
- Every state change and every tenant move is written to the `AuditStore` before it happens; a failed audit write refuses it (`PU-030`).
- Before each pin move the tenant's intent (`moving`, with the version it is on) is written with a compare-and-set: a hold or roll-back that lands meanwhile stops the move, and a tenant whose answer is lost (`unknown`) is still rolled back. Mover request ids are stable per tenant and attempt (a new attempt only after a known refusal), so a retry replays the registry's earlier result. A roll-back moves a pin back only when it is still on this schedule's version, so a newer move is never undone.
- Errors `PU-001` to `PU-040` ([errors.py](errors.py)). It never writes a pin, a registry row or the floor (CMP-047), and never computes a tax value.

Open: (1) the real `AuditStore` (CMP-054) must treat a second write of the same audit id as a retry; (2) a schedule may name `general` alone (no canary), since no rule requires a canary; (3) a closed window is never reopened: roll-back or a new schedule is the way out. Real ports come with CMP-047 and CMP-054.

Tests: `uv run --no-project --with pytest python -W ignore -m pytest services/control-plane/tests/packupgrade -q` (the schema check also needs `--with jsonschema --with referencing`).
