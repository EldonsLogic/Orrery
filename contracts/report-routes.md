# Report and department read routes

Version: 0.1.0
Status: draft
Owner: eldon

Read-only HTTP routes that serve the reports and dashboard screens (WEB-006) and the department homes (WEB-025). Decision: [ADR-0126](../docs/decisions/ADR-0126-report-and-department-read-routes.md) (Proposed, Q-895). Consumers: `web/app/src/reports/httpPort.ts`, `web/app/src/departments/httpPort.ts`. Producer: `services/operate/` (OPR-046).

## 1. Common rules
- Same-origin, behind the gateway. The browser sends its HttpOnly session cookie only; tenant, roles, user and currency come from the verified session and the gateway host, never from body, path or query.
- Answers are `application/json; charset=utf-8` with `Cache-Control: no-store`. A success body is checked whole by the client: one bad part refuses the whole answer.
- Errors carry only `{"code": "<CODE>"}`. HTTP 401 or 403 means no valid session or role (`"code": "denied"`); 400 is a malformed request (`"code": "bad_request"`); 404 is an unknown path or a route that is off; 429 is a rate limit (`"code": "rate_limited"`, `Retry-After` in seconds); 500 or 503 is `"code": "other"`. Report and department codes below use HTTP 403 or 422 as listed.
- No path, header, code, id, label or state names the engine (ADR-0016).
- Shared formats: `ID` `^[a-z0-9_]{1,64}$`; `METRIC` `^[a-z0-9_]{1,32}(\.[a-z0-9_]{1,48}){1,3}$`; `MONTH` `YYYY-MM`; `DAY` `YYYY-MM-DD`; `CURRENCY` three capital letters; `LABEL_KEY` `^metrics\.[a-z0-9_.]{1,100}$`. A figure is `unit` `money` (value a decimal string, `currency` set) or `count` (value a safe integer, `currency` null).

## 2. `GET /v1/reports`
200: `{"reports": [ReportDefinition, ...]}`, at most 100, only those the caller may see.
`ReportDefinition`: `id` (ID), `kind` (`report` or `dashboard`), `labels` (`{"ar": text, "en": text}`, each at most 200 characters, Blueprint text rendered as plain text), `metrics` (at most 20 of `{"ref": METRIC, "display"?: "table"|"kpi"|"line"|"bar"|"pie"}`), `visibleToRoles` (list of ID).

## 3. `POST /v1/reports/run`
Request `Content-Type` must be `application/json` (else HTTP 415, `"code": "bad_request"`). Body, at most 1 KiB, exactly these keys: `{"report_id": ID, "period": MONTH, "as_of": DAY}`. Any other key (a `currency`, a tenant) is `bad_request`.
200: `{"report_id": same id, "labels": {"ar", "en"}, "rows": [ResultRow, ...]}`, at most 20 rows, all or none.
`ResultRow`: `metric_id` (METRIC), `label_key` (LABEL_KEY), `unit`, `display`, `params` (only `period` MONTH, `as_of` DAY, `currency` CURRENCY; `period` and `as_of`, when present, equal the request), `currency`, `value`, `watermark` (safe integer, the event watermark the figure was computed at). The currency is the tenant's, chosen by the server.
Refusals (HTTP 422 unless noted): `RPT-001` invalid definition, `RPT-002` no metrics available, `RPT-004` metric unknown or not readable by the caller, `RPT-005` report unknown or not visible to the caller (HTTP 403), `RPT-007` a metric could not be computed. Codes match [tool-api-error-catalog.json](tool-api-error-catalog.json) (`report_*`).

## 4. `GET /v1/departments`
200: `{"departments": [DepartmentId, ...]}`, the departments the caller may open. `DepartmentId` is one of `sales`, `purchasing`, `inventory`, `accounting`.

## 5. `GET /v1/departments/{id}`
`{id}` is a `DepartmentId`; anything else is 404.
200: `{"id", "visibleToRoles": [ID], "figures": [HomeFigure], "attention": [AttentionItem], "quick": [QuickAction], "recent": [RecentRecord]}`, each list at most 100.
- `HomeFigure`: `metric_id`, `label_key`, `unit`, `currency`, `value`, `basis` (exactly one of `{"period": MONTH}` or `{"as_of": DAY}`).
- `AttentionItem`: `key` (ID, an i18n key), `entity` (Blueprint entity ID), `count` (integer, 0 or more).
- `QuickAction`: `key` (ID), `entity` (Blueprint entity ID).
- `RecentRecord`: `entity` (ID), `id` (our record id, at most 64 characters), `title` (at most 200 characters, record data shown as plain text), `state` (at most 64), `state_key` (ID, an i18n key).
`attention` and `recent` are empty until record reads go through the Tool API with the caller's permissions (OPR-004, ADR-0126 item 12).
Refusals: `DEP-001` department unknown or not open to the caller's roles (HTTP 403); `DEP-002` the caller may open it but no figure is readable yet (HTTP 422). These two codes are defined here; the screens hold their Arabic and English text.

## 6. Reload
No stream surface in 0.1.0: the screens fetch again on demand (ADR-0126 item 11). A `reports` surface on the async stream (OPR-027) is a later minor version.

## 7. Audit and limits
Every call writes one audit event (outcome, route, id, refusal code; no figures or labels); the event type is added to [events.md](events.md) by OPR-046. Rate limits per user and per tenant are in ADR-0126 item 7.
