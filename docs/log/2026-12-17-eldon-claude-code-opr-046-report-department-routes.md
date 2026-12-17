# Session log: opr-046-report-department-routes

Date: 2026-12-17
Author: eldon
Tool and model: claude-code (Claude Opus 5.5, worker subagent of the coordinator)
Plan IDs: OPR-046

## Summary
Built the four read-only routes of ADR-0126 (`GET /v1/reports`, `POST /v1/reports/run`, `GET /v1/departments`, `GET /v1/departments/{id}`) in `services/operate/readroutes/`, with the metric and builder changes ADR-0126 items 4 (g), 5 and 16 ask for, the `data.report_read` audit type (events.md 0.5.0) and the contract's JSON schema, examples and conformance vectors. Tests written first. The routes are off unless the server setting is `True`; they stay off in deployed environments until every switch-on condition of ADR-0126 item 15 exists.

Paths named by the ADR and used (stated before the code, as the brief asks): `services/operate/` (new `readroutes/`, `metrics/service.py`, `reports/builder.py`, README), their tests, `contracts/report-routes*` and `contracts/examples/report-routes-*`, `contracts/events.md`. One more path, needed so the audit event can be written at all: the event registry that is derived from events.md (`services/blueprint/events/schemas/types.json`, `data.audit.schema.json`) and its sample list in `services/blueprint/tests/events/ev_helpers.py` (Eldon's lane; without it `build_event` refuses the type and every served call would fail closed).

## Files touched
- `services/operate/readroutes/` (new): `core.py` (check order a to i, visibility, compute, audit), `wire.py` (formats, dates in the tenant time zone, 1 KiB body, free-text cleaning, keyed watermark), `guards.py` (platform security counter, deadline, per-tenant and process slots), `allowlist.py` (reviewed served metrics and department assignment, ADR-0126 item 12), `app.py` (lazy FastAPI).
- `services/operate/metrics/service.py`: `snapshot()` (one tenant-checked event load per request), `get(..., events=, cache=)`, per-tenant LRU cache cap of 64 for every caller, `cache_size()`.
- `services/operate/reports/builder.py`: public `check_definition()`; `run(..., events=, cache=, checkpoint=)`; `MET-004` re-raised, not folded into `RPT-007`.
- `services/operate/tests/readroutes/`, `tests/metrics/test_metrics_snapshot_cache.py`, `tests/reports/test_reports_route_support.py`; `tests/reports/test_reports.py` now expects `MET-004` for a tenant mismatch (the ADR's change).
- `contracts/report-routes.schema.json`, `contracts/report-routes-conformance.json`, `contracts/examples/report-routes-*.json`, `contracts/report-routes.md` (producer path and links), `contracts/events.md` 0.5.0.
- `services/blueprint/events/schemas/types.json`, `data.audit.schema.json`, `services/blueprint/tests/events/ev_helpers.py`.
- `services/operate/README.md`, `docs/PLAN.md` (OPR-046 `doing`).

## Decisions
- Within ADR-0126, no new ADR. Implementation choices: the session cookie is `__Host-session`; the tenant-wide 600 per minute limit is a separate limiter kind checked before the per-user kind (a call refused by the user limit still counts once against the tenant, the conservative side); a full concurrency cap answers 429 `rate_limited` with `Retry-After: 1`; a metric refusal `MET-003` on a department home is `DEP-002` (the tenant's parameters give no figure by definition), every other metric or loader failure is `DEP-003`; a report-reader failure is 500 `other`; a report whose labels are empty after cleaning is not listed.

## Tests run
- `services/operate/tests` 3410 passed, 1 skipped (new `readroutes` 124 incl. the FastAPI test, metrics and reports additions).
- `services/blueprint/tests` 4478 passed; `contracts/tests` 1337 passed.
- `check_docs.py` 0 errors (1 old warning in another log), `check_repo_hygiene.py` OK, `check_plan_independence.py` OK.

## Residual risks and not done
- Load measurement (ADR-0126 item 15 (g)) not recorded: needs a real bench run on CI; switch-on conditions (a) to (g) all still open (gateway cookie session, edge registration, PLT-030/PLT-031 limits, gateway pass-through, gateway-only listener, counter alert sink, load measurement).
- The event loader port must enforce its own timeout; the route cannot stop a blocked load, it only refuses at the time limit and holds the slot until the load ends.
- Rate limits, cache and slots are per process until Q-562.
- `_defs()` private registry read in the builder still waits on OPR-004; department `recent` and `attention` stay empty until OPR-004.
- PR is larger than 400 lines (schema and vector JSON plus tests); it is one Tier 3 unit.

## Next step
Eldon's line-by-line review (Tier 3) and the partner's review; then the switch-on conditions of ADR-0126 item 15 (partner rows PLT-024, PLT-030, PLT-031) and the WEB-006 / WEB-025 adapter codes.

## Review fixes (Sonnet review of PR 803, two Lows)
- An unexpected failure after the session is verified (for example a definition without `roles`) now writes the `data.report_read` event (outcome `refused`, code `other`, no data) and answers 500 `other`; if that audit write fails the call still answers the plain 500 and the platform counter counts `audit_failed`. The event schema allows only `served` or `refused`, so no `error` outcome was added.
- The list route copies `display` only from definitions that passed `ReportBuilder.check_definition`, which accepts the closed set table, kpi, line, bar, pie; a definition with any other value is not listed. Tests added for both.

## Review fix (line-by-line item 23: non-ASCII digits)
- `MONTH`, `DAY` patterns in `services/operate/readroutes/wire.py` now use explicit `[0-9]` (Python `\d` also matched Arabic-Indic and fullwidth digits, which the audit event schema EVS-DATA-001 refuses, so such a call left no audit record and answered 503). `ID` was already ASCII. No other `\d`, `isdigit`, `isnumeric` or `isalnum` in the package.
- Tests: Arabic-Indic and fullwidth digits in period, as_of and report_id answer 400 `bad_request` and still write the refused audit event.

## Review fix (line-by-line items 2 and 5)
- `contracts/report-routes.schema.json` and `contracts/report-routes.md`: MONTH and DAY patterns use `[0-9]` (ASCII digits only), matching the code; conformance vectors unchanged.
- `services/operate/README.md`: the `readroutes/` paragraph sits under its own heading "Report and department routes (OPR-046)" above "Agent runtime (OPR-001)".
