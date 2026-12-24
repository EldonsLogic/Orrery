# ADR-0157: An engine process serves one site at a time; a session never leaves a site another caller bound

Status: Proposed
Owner: partner
Approved by: pending. Both founders asked; Eldon's line-by-line read (ADR-0031) and the security review (RULES 42) on the ERP-022 site session PR (stacked on #1047). Tier 3 (tenancy).

Plan ID: ERP-022.

## Context
- Each tenant has its own site and database (ADR-0006). The adapter opens a site session per call (`_site_session`, `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`).
- The engine's `init` returns at once when the process is already initialised, sets the site name before it raises for a missing site, and `connect(site)` only calls `init`; `destroy()` closes the connection and then releases the binding (frappe 15.131.0, `frappe/__init__.py:200-283`, `:354`, `:434`, read in the dev image `frappe/erpnext:v15.129.2` on 2026-12-25). So after a failed init or connect, or in a process already bound to site A, a session for site B ran in A's database. The #1047 review (round 1, H1) traced four such cases; none is reachable today (one tenant per live process), but it must hold before any process serves two real sites.
- No existing record says how many sites one engine process serves. Every tenant call of the adapter opens a site session; the engine's own record hooks and jobs run in the site the engine itself bound.

## Decision
1. A session on the real engine runs only when the site the engine is on is the site asked for and the connected database is that site's own `db_name` (`SELECT DATABASE()`), checked before the call runs. Otherwise: `engine_unavailable`, nothing read or written.
2. A process another caller bound to a different site is refused, never unbound: `destroy()` would close that caller's connection and drop its open transaction and row locks.
3. A process bound to the asked site is reused and left as it was. An unbound or half-bound process is cleared, bound for the session and unbound on every exit with the engine's own `destroy()`. So sessions for A and then B in one process work; a "return to the earlier site" never happens.
4. Provisioning never writes over a state copy: a copy that differs from what it would write is refused before any write; a copy that says the same (a re-run on a fresh site) gets only the sales discount rule again (ERP-030), never the settings defaults or the copy; the copy write is insert only.
5. The offline simulator keeps its own path; a fake that follows the pinned engine tests these rules (`tests/test_erp_022_site_session.py`).

## Alternatives rejected
- Switch sites inside a bound process with `destroy()` then `init`, and return to A after: drops A's open transaction; a failed return leaves A's caller on a closed connection.
- `init(force=True)`: a failed forced init leaves the new site name with the old site's config and connection.
- Refuse every write without a token: the operation's pending marker write must replace the copy.

## Consequences
- A process that must serve several sites at once needs one process (or one thread-local binding) per site; that design is not made here.
- A process left bound after a failed unbind refuses every other site until it restarts (fails closed).
- Open on ERP-022: run sheet and provisioning script messages (#1047 review L3, L4); a bench run of these rules.

## Supersedes
none
