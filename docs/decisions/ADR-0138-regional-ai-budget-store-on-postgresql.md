# ADR-0138: The regional AI budget store runs on PostgreSQL, reached with asyncpg

Status: Proposed
Owner: partner
Approved by: technology: partner (2026-12-19, card answer "7. A": PostgreSQL in each country region); this record: pending

Plan ID: PLT-011. Tier 3 (tenancy and spend control). A RULES 42 security review is needed before acceptance.

## Context
- [ADR-0053](ADR-0053-model-gateway.md) decision 4 and [model-call.md](../../contracts/model-call.md) section 6 need spend limits that survive a restart and hold across gateway processes. Only an in-process store existed.
- Tenants' data stays in their country region ([ADR-0006](ADR-0006-tenancy-site-per-tenant.md)). [ADR-0129](ADR-0129-hosting-provider-google-cloud-primary-azure-uae-and-fallback.md) (Proposed) picks the providers; both offer managed PostgreSQL, and Cloud SQL lists Doha and Dammam (https://docs.cloud.google.com/sql/docs/postgres/locations, accessed 2026-12-19).

## Decision
1. **One PostgreSQL database per country region**, schema `gateway_budget`. Its region is stamped in it and checked on every call. The stamp catches a gateway pointed at the wrong database, not a caller that names the wrong region. The store also asks the tenant registry before it reserves or reads, so a tenant is refused by both the selector and the store if it belongs elsewhere. It does not ask before it commits, releases or charges without a hold: that money is already spent, and a registry outage must not lose it.
2. **The rules are SQL functions, one statement per port operation.** Each is one transaction, so a gateway that dies or freezes cannot keep a lock or leave half a write. What a crash can lose is in decision 4. Budget arithmetic is whole micro-USD (`bigint`).
3. **Fixed lock order:** layers run, grant, session, tenant, platform, then attribution, then the platform overrun. A commit locks its hold before the layers; a reservation locks all its layers, checks all, then adds its hold last, or nothing. It refuses any isolation level but read committed. The database clock is read after the locks are held; no caller time is used. Functions are `VOLATILE`, so each query inside sees what was committed before it (https://www.postgresql.org/docs/17/xfunc-volatility.html, accessed 2026-12-19).
4. **Every hold has a TTL.** The held amount of a layer is the sum of its unexpired holds, so a hold left by a crashed gateway stops counting by itself. `sweep` is housekeeping only. **Known loss:** if a gateway is killed after it called the provider and before its commit reached the database, the hold ends at its TTL and the cost is never counted, with no usage event and no alert. A commit that fails for good is lost to the other gateways in the same way. This follows the release rule of contract section 6.3; whether to charge the estimate instead is an open founder question (Q-923).
5. **Retries are idempotent.** The gateway makes the hold id and one operation id per commit or release. An ended hold stays on record for the retention time (at least 5 minutes), so a retry after a lost reply gets the first answer and a true second commit is refused. The whole request is compared: the same id with another request is an error, and so is a retried reservation whose hold has expired. "Hold not found" is never used for an unknown outcome.
6. **Least privilege.** The gateway's role may execute seven functions and has no right on any table. The functions run as a no-login owner with a fixed `search_path`, and execute is revoked from PUBLIC, which has it by default (https://www.postgresql.org/docs/17/sql-createfunction.html, accessed 2026-12-19). On every new connection the store refuses a login that can do more: a member of any role but `gateway_budget_runtime`, a role attribute such as CREATEROLE, or any right of the login, that role or PUBLIC on a table, column or sequence of the schema, on creating objects in it, or on its other functions.
7. **No row-level security: proposed, an open founder point (Q-922).** The gateway's login can act for any tenant of its region: it names the tenant itself, so whoever steals that login can spend and read for every tenant there. A policy would trust the same value, so it would not stop that. It would help against a mistake in a function that drops its tenant filter; today only the tests guard against that.
8. **Fail closed.** An unreachable, slow, read-only, wrong-region or oddly answering database raises one error with no driver text; the router refuses the call (`budget_refused`, `meter_unavailable`). A remote server needs TLS with a verified name.
9. **Driver: asyncpg 0.32.0**, Apache-2.0 (https://raw.githubusercontent.com/MagicStack/asyncpg/v0.32.0/LICENSE and https://pypi.org/pypi/asyncpg/json, accessed 2026-12-19), with no further package on Python 3.11 or later. PostgreSQL itself is under the PostgreSQL License (https://www.postgresql.org/about/licence/, accessed 2026-12-19).
10. **Deployment conditions.** Standby copies must be synchronous, so a failover cannot forget spend. Cloud SQL's regional setup writes to both zones "before a transaction is reported as committed" (https://docs.cloud.google.com/sql/docs/postgres/high-availability, accessed 2026-12-19), and Azure says its high availability "synchronously commits data to both the primary and standby servers" (https://learn.microsoft.com/en-us/azure/postgresql/high-availability/concepts-high-availability, accessed 2026-12-19). The gateway connects directly or through a session-level pooler. Roles belong to a whole PostgreSQL cluster, so the migration takes the right to connect away from PUBLIC, and each region's login is let into its own database only (`GRANT CONNECT`). One cluster per region, which data residency asks for anyway, also closes it. A login that the provider puts in a role of its own is refused by decision 6. Restoring a backup forgets later spend and needs an operator decision.

## Alternatives rejected
- **psycopg 3:** LGPL-3.0-only (https://pypi.org/pypi/psycopg/json, accessed 2026-12-19), not on our allow-list.
- **pg8000:** BSD, but it needs `scramp`, which is MIT-0 (https://pypi.org/pypi/scramp/json, accessed 2026-12-19); the partner allowed MIT-0 for `cffi` only.
- **Rules in Python inside a transaction:** several round trips while holding the platform row, and a frozen gateway would block the region.
- **Stored held counters:** they need a sweeper to be right after a crash.
- **Redis or the engine's MariaDB:** the partner chose PostgreSQL.

## Consequences
- Reservations of one region queue on its platform row, the price of a hard shared cap. Throughput is not measured on real hardware.
- The platform cap holds per region, as the port already worked. Whether one cap should span regions is an open founder question (Q-924).
- Ids of tenants, sessions, agents and grants, and spend, are stored in the region's database. Session and run rows are kept until budget windows exist (PLT-021).
- Limits: the callable that returns the connection settings must have its own time limit, because one that hangs cannot be cancelled and keeps a helper thread; calls are then refused, never allowed. Python 3.11 or later is needed and checked at start. A retry after a failover is tested with a read-only database, not with a real failover.
- Not built here: the durable record of failed commits and of charges without a hold (until then such a charge's id is in the log), alert delivery after a crash, the scheduled sweep, and deployment. The plan is in the PLT-011 session log of 2026-12-19.

## Supersedes
none
