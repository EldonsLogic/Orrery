# ADR-0157: An engine process serves one site at a time; a session never leaves a site another caller bound

Status: Proposed
Owner: partner
Approved by: pending. Both founders asked; Eldon's line-by-line read (ADR-0031) and the security review (RULES 42) on the ERP-022 site session PR (stacked on #1047). Tier 3 (tenancy).
Eldon's side answered yes to the recommended option on 2026-12-25 (comment of 2026-12-24 23:38Z on #1052, on his general word; he did not go through this point one by one). The partner's yes and Eldon's own read are open.

Plan ID: ERP-022.

## Context
- Each tenant has its own site and database (ADR-0006). The adapter opens a site session per call (`_site_session`, `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`).
- The engine's `init` returns at once when the process is already initialised, sets the site name before it raises for a missing site, and `connect(site)` only calls `init`; `destroy()` closes the connection and then releases the binding (frappe 15.131.0, `frappe/__init__.py:200-283`, `:354`, `:434`, read in the dev image `frappe/erpnext:v15.129.2` on 2026-12-25). So after a failed init or connect, or in a process already bound to site A, a session for site B ran in A's database. The #1047 review (round 1, H1) traced four such cases; none is reachable today (one tenant per live process), but it must hold before any process serves two real sites.
- ADR-0073 (Proposed) item 1.6 describes the same function with a durable site binding read on its own connection; it is not built. Until it is, this record holds; when it is, its binding is the expected identity in point 1.
- No existing record says how many sites one engine process serves. Every tenant call of the adapter opens a site session; the engine's own record hooks and jobs run in the site the engine itself bound.

## Decision
1. A session on the real engine runs only when the site the engine is on is the site asked for and three names agree, checked before the call runs: the `db_name` in the asked site's own `site_config.json` (read fresh from the sites folder; a name that is not one folder inside it, or a file missing, unreadable or without a name, gives none), the bound config's `db_name`, and the connected database (`SELECT DATABASE()`). The expected name never comes from the binding being checked: a failed forced `init` (engine code, not ours) leaves the new site's name with the old site's config and connection. Otherwise: `engine_unavailable`, nothing read or written. Only `site_config.json` is read for the name: no deployment here sets it through `common_site_config.json` or an `extra_config` hook (checked in `infra/` and `scripts/`, 2026-12-25); one that did would be refused, not misrouted. The sites folder is the adapter's `sites_path`; without one it is the working folder, the engine's own default, so a process started elsewhere must pass `sites_path` (every real-engine caller in the repo does).
   Only a site whose folder is not in the sites folder reads as "not found" (a new site); the sites folder counts as there only when it holds a regular `common_site_config.json`, which the engine container's entrypoint writes before any site is made. A sites folder that is missing, empty (it goes missing or empty while the engine runs), without that file or unreadable, a site folder without its `site_config.json`, a dangling link or any failure to look is `engine_unavailable`, never "not found" (#1052 review round 1). When only that file is gone, no site is taken as new, but a site whose folder and settings file are there is still served. Limit: a volume missing or wrong when the engine starts is not covered: the entrypoint writes the file into whatever folder is there; closing that needs a durable list of live tenants outside the sites folder, which no record gives yet (ADR-0073 1.6's binding sits in the site's own database).
2. A process another caller bound to a different site is refused, never unbound: `destroy()` would close that caller's connection and drop its open transaction and row locks.
3. A process bound to the asked site is reused and not unbound, and shares that caller's transaction: a commit in the session (such as the state copy write) also commits the caller's open work, and a session that fails leaves its writes in that transaction. An unbound or half-bound process is cleared, bound for the session and unbound on every exit with the engine's own `destroy()`, which rolls back what the session wrote without committing. So sessions for A and then B in one process work; a "return to the earlier site" never happens. A failed unbind is logged internally (error class only).
4. Provisioning never writes over a state copy: a copy that differs from what it would write is refused before any write; a copy that says the same (a re-run on a fresh site) gets only the sales discount rule again (ERP-030), never the settings defaults or the copy; the copy write is insert only. A database whose state table holds another tenant's copy (a site config copied from another site) is refused before any default or copy is written; the other tenant is never named. One provisioning per site at a time: a named database lock held for the whole run, so a second run waits (10 s), then reads the first run's copy, or is refused.
5. The offline simulator keeps its own path; a fake that follows the pinned engine tests these rules (`tests/test_erp_022_site_session.py`).

## Alternatives rejected
- Switch sites inside a bound process with `destroy()` then `init`, and return to A after: drops A's open transaction; a failed return leaves A's caller on a closed connection.
- `init(force=True)`: a failed forced init leaves the new site name with the old site's config and connection.
- Refuse every write without a token: the operation's pending marker write must replace the copy.

## Consequences
- The engine's binding is per thread but the working folder a session changes to is one per process, so a process runs one engine session at a time (a lock a nested session of the same thread takes again; a wait over 30 s is a retryable refusal). A process that must serve several sites at once needs a design without the shared folder; it is not made here.
- A process left bound after a failed unbind refuses every other site until it restarts (fails closed).
- Bench-checked once by hand (#1052 fix round 1); open on ERP-022: a real-bench CI test of these rules.

## Supersedes
none
