# ADR-0138: The regional AI budget store runs on PostgreSQL, reached with asyncpg

Status: Proposed
Owner: partner
Approved by: technology: partner (2026-12-19, card answer "7. A": PostgreSQL in each country region); this record: pending

Plan ID: PLT-011. Tier 3 (tenancy and spend control). A RULES 42 security review is needed before acceptance.

## Context
- [ADR-0053](ADR-0053-model-gateway.md) decision 4 and [model-call.md](../../contracts/model-call.md) section 6 need spend limits that survive a restart and hold across gateway processes. Only an in-process store existed.
- Tenants' data stays in their country region ([ADR-0006](ADR-0006-tenancy-site-per-tenant.md)). [ADR-0129](ADR-0129-hosting-provider-google-cloud-primary-azure-uae-and-fallback.md) (Proposed) picks the providers; both offer managed PostgreSQL, and Cloud SQL lists Doha and Dammam (https://docs.cloud.google.com/sql/docs/postgres/locations, accessed 2026-12-19).

## Decision
1. **One PostgreSQL database per country region**, schema `gateway_budget`. Its region is stamped in it and checked on every call. The store also asks the tenant registry before it reserves, charges without a hold or reads, so a tenant is refused by both the selector and the store if it belongs elsewhere.
2. **The rules are SQL functions, one statement per port operation.** Each is one transaction, so a gateway that dies or freezes cannot keep a lock or leave half a write. Budget arithmetic is whole micro-USD (`bigint`).
3. **Fixed lock order:** the hold, then its layers run, grant, session, tenant, platform, then attribution, then the platform overrun. A reservation locks all its layers, then checks all, then holds all or none. The database clock is read after the locks are held; no caller time is used. Functions are `VOLATILE`, so each query inside sees what was committed before it (https://www.postgresql.org/docs/17/xfunc-volatility.html, accessed 2026-12-19).
4. **Every hold has a TTL.** The held amount of a layer is the sum of its unexpired holds, so a hold left by a crashed gateway stops counting by itself. `sweep` is housekeeping only.
5. **Retries are idempotent.** The gateway makes the hold id and one operation id per commit or release. An ended hold stays on record for the retention time (at least 5 minutes), so a retry after a lost reply gets the first answer and a true second commit is refused. "Hold not found" is never used for an unknown outcome.
6. **Least privilege.** The gateway's role may execute seven functions and has no right on any table. The functions run as a no-login owner with a fixed `search_path`, and execute is revoked from PUBLIC, which has it by default (https://www.postgresql.org/docs/17/sql-createfunction.html, accessed 2026-12-19). The store refuses to work with a role that can do more.
7. **No row-level security.** One gateway role serves every tenant of the region and names the tenant itself, so a policy would trust the same value as the functions' own tenant check, and the shared platform layer must be summed across tenants. Revisit if tenants ever get database roles of their own.
8. **Fail closed.** An unreachable, slow, read-only, wrong-region or oddly answering database raises one error with no driver text; the router refuses the call (`budget_refused`, `meter_unavailable`). A remote server needs TLS with a verified name.
9. **Driver: asyncpg 0.32.0**, Apache-2.0 (https://raw.githubusercontent.com/MagicStack/asyncpg/v0.32.0/LICENSE and https://pypi.org/pypi/asyncpg/json, accessed 2026-12-19), with no further package on Python 3.11 or later. PostgreSQL itself is under the PostgreSQL License (https://www.postgresql.org/about/licence/, accessed 2026-12-19).
10. **Deployment conditions.** Standby copies must be synchronous, so a failover cannot forget spend. Cloud SQL's regional setup writes to both zones "before a transaction is reported as committed" (https://docs.cloud.google.com/sql/docs/postgres/high-availability, accessed 2026-12-19), and Azure says its high availability "synchronously commits data to both the primary and standby servers" (https://learn.microsoft.com/en-us/azure/postgresql/high-availability/concepts-high-availability, accessed 2026-12-19). The gateway connects directly or through a session-level pooler. Restoring a backup forgets later spend and needs an operator decision.

## Alternatives rejected
- **psycopg 3:** LGPL-3.0-only (https://pypi.org/pypi/psycopg/json, accessed 2026-12-19), not on our allow-list.
- **pg8000:** BSD, but it needs `scramp`, which is MIT-0 (https://pypi.org/pypi/scramp/json, accessed 2026-12-19); the partner allowed MIT-0 for `cffi` only.
- **Rules in Python inside a transaction:** several round trips while holding the platform row, and a frozen gateway would block the region.
- **Stored held counters:** they need a sweeper to be right after a crash.
- **Redis or the engine's MariaDB:** the partner chose PostgreSQL.

## Consequences
- Reservations of one region queue on its platform row, the price of a hard shared cap. Throughput is not measured on real hardware.
- The platform cap holds per region, as the port already worked. Whether one cap should span regions is an open founder question.
- Ids of tenants, sessions, agents and grants, and spend, are stored in the region's database. Session and run rows are kept until budget windows exist (PLT-021).
- Not built here: the durable record of failed commits, alert delivery after a crash, the scheduled sweep, and deployment. The plan is in the PLT-011 session log of 2026-12-19.

## Supersedes
none
