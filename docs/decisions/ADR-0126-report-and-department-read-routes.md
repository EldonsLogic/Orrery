# ADR-0126: Report and department read routes

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: Eldon's line-by-line review and the partner's review on PR #768)

## Context
The reports and dashboard screens (WEB-006) and the department homes (WEB-025) have HTTP adapters (PR #749, `web/app/src/reports/httpPort.ts`, `web/app/src/departments/httpPort.ts`) that call four paths no service serves (Q-895). Eldon answered Q-895 on 2026-12-17: our lane builds thin read-only routes in `services/` behind the gateway; one ADR and a `contracts/` entry come before the code; the screens reload on demand, and a `reports` stream surface comes later with OPR-027's async stream. The routes read tenant figures, so they touch tenancy and a contract (RULES 42). Contract: [report-routes.md](../../contracts/report-routes.md).

## Decision
1. **Routes.** Four routes, all read-only: `GET /v1/reports` (report definitions the caller may see), `POST /v1/reports/run` (body `report_id`, `period`, `as_of`), `GET /v1/departments` (department ids the caller may open) and `GET /v1/departments/{id}` (one department home). POST is used for the run only because it carries parameters; it changes nothing. No other method or path is served.
2. **Place.** The handlers live in `services/operate/` (Eldon's lane) as a framework-free `handle_request` plus a lazily imported FastAPI `create_app(deps)`, like `agui/`. Figures come only from `MetricService` (OPR-006) and `ReportBuilder.run` (OPR-008 code on main); definitions come from the tenant's live Blueprint through an injected reader port. Registering the routes at the gateway edge (`services/gateway/`, partner's lane, closest row PLT-024) is a separate partner step and not part of the implementing row.
3. **Tenant and identity.** The tenant comes only from the gateway host, matched to the verified session (ADR-0097 item 1); the browser sends the HttpOnly session cookie only. Body, path and query never carry a tenant, a role, a user or a currency. A host and session that disagree are refused and audited under the caller's own tenant. The caller's own roles decide everything: a report is listed and run only when one of the caller's roles is in its `visibleToRoles` and every metric is readable by the caller (the builder's existing checks); a department is listed and opened only when one of the caller's roles is in its `visibleToRoles`. No service account, no elevated read.
4. **Fail closed.** A missing verifier, reader or metric service, a verifier or port error, an unknown key, a malformed value a body over 1 KiB, or a run request without `Content-Type: application/json` (HTTP 415, so a cross-site form post cannot reach it with the session cookie) gives a refusal and no data. An unknown report and a report the caller may not see give the same code (`RPT-005`); an unknown department and one the caller may not open give the same code (`DEP-001`), so ids cannot be probed. A run either returns every row or refuses: there are no partial results.
5. **Read-only.** No route writes the Blueprint, the engine, the Event stream (other than its audit event) or a cache visible to another tenant. The per-tenant metric cache of OPR-006 stays keyed on tenant and event watermark.
6. **Audit.** Every call, served or refused, writes one audit event with tenant, subject, session, route name, report or department id, outcome and refusal code, and never a figure, label or record value. The implementing row adds the event type to [events.md](../../contracts/events.md) as a minor version under this ADR.
7. **Rate limits.** Per user and per tenant sliding windows on the pattern of SEC-009 (`runtime/ratelimit.py`), identity from the verified session only. Proposed defaults: 60 list or home reads and 20 runs per user per minute, 600 calls per tenant per minute. Over the limit gives HTTP 429 with `Retry-After`; a limiter fault refuses.
8. **Response shapes.** The bodies are the shapes the #749 adapters already check, written down in the contract: whole-or-nothing, list caps, closed department ids, money as a decimal string, `watermark` on each report row. Errors are `{"code": "<CODE>"}` only, with no server text; the screens map the code to their own Arabic and English message. `Cache-Control: no-store` on every answer.
9. **Engine invisibility (ADR-0016).** No path, header, cookie, error code, error body, id, label or state names the engine. Record references in a department home are Blueprint entity ids and our own record ids; engine naming series, document status numbers and engine field names never appear. Bodies are built from declared fields only.
10. **Labels.** Figure labels are i18n keys (`label_key`, `metrics.<id>`) that the screens resolve in Arabic or English. Report `labels` are the bilingual text stored in the Blueprint definition (approved through the change path), sent as data and rendered as plain text. Attention, quick-action and state labels are keys.
11. **Reload on demand.** No stream surface now. The screens fetch again when opened, when the period changes or when the user asks; each report row carries its event `watermark`. A `reports` surface is added with OPR-027's async stream, by its own ADR.
12. **Department home contents.** The first implementation serves `figures` from the metrics layer and an empty `recent` and `attention` until record reads go through the Tool API with the caller's permissions and field filtering (OPR-004); `quick` lists only keys and Blueprint entity ids from reviewed data. The adapters already accept empty lists.
13. **Switch-on.** Off (404) in every deployed environment until the gateway cookie session (Q-270 item 5) exists and the gateway edge registration is done. Local use with synthetic data follows Q-896.

## Alternatives rejected
- Calling the Tool API or the engine from the browser: puts the engine and record reads on the client, against ADR-0016 and Q-270.
- Taking tenant or currency from the request: lets a caller ask for another tenant or a currency the figures are not in.
- A `reports` stream surface now: OPR-027's async stream is not finished; reload on demand is enough for owner-led use.
- Partial report results when one metric is refused: a screen could show a misleading total; the builder already refuses the whole run.
- Handlers inside the gateway: the gateway is the partner's lane and holds no business logic; the operate service owns metrics and reports.

## Consequences
OPR-046 builds the routes, their tests (tenancy, role filtering, no probing, size caps, rate limits, audit, no engine words) and the events.md entry. WEB-006 and WEB-025 can turn on `NEXT_PUBLIC_LIVE_DATA` only after OPR-046, the gateway registration and the cookie session. Live refresh waits for OPR-027. Department `recent` and `attention` wait for OPR-004.

## Supersedes
None.
