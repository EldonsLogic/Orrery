# Report and department read routes

Version: 0.1.0
Status: draft
Owner: eldon

Read-only HTTP routes that serve the reports and dashboard screens (WEB-006) and the department homes (WEB-025). Decision: [ADR-0126](../docs/decisions/ADR-0126-report-and-department-read-routes.md) (Proposed, Q-895). Consumers: `web/app/src/reports/httpPort.ts`, `web/app/src/departments/httpPort.ts`. Producer: `services/operate/` (OPR-046).

## 1. Common rules
- Same-origin, behind the gateway. The browser sends its HttpOnly session cookie only; tenant, roles, user and currency come from the verified session and the gateway host, never from body, path or query.
- Answers are `application/json; charset=utf-8` with `Cache-Control: no-store`. A success body is checked whole by the client: one bad part refuses the whole answer.
- Errors carry only `{"code": "<CODE>"}`, never server text or data. The complete map:

| HTTP | Code | When |
|---|---|---|
| 400 | `bad_request` | malformed or unknown body key, bad id, date not a real calendar value or out of range, body over 1 KiB |
| 401 | `denied` | no valid session, or host and session disagree |
| 403 | `denied` | cross-site request (`Sec-Fetch-Site: cross-site`, or a run POST whose `Origin` is not the tenant host) |
| 403 | `RPT-005` | report unknown or not visible to the caller |
| 403 | `RPT-004` | a metric of the report is unknown or not readable by the caller (one code for both) |
| 403 | `DEP-001` | department unknown, or the caller can read none of its metrics |
| 404 | (empty) | unknown path or method, `OPTIONS`, or the routes are off |
| 415 | `bad_request` | run POST without `Content-Type: application/json` |
| 422 | `RPT-001` | the stored report definition is not valid |
| 422 | `DEP-002` | the caller may open the department but none of its figures can be computed |
| 429 | `rate_limited` | over a limit; `Retry-After` in seconds |
| 503 | `RPT-007` | a metric could not be computed (event loader or port failure), retryable |
| 500 | `other` | anything else, `RPT-002`, `RPT-003`, `RPT-006`, `RPT-008` and any unlisted code included (the run never raises them); no data |

`RPT-*` codes match the `report_*` entries of [tool-api-error-catalog.json](tool-api-error-catalog.json). `RPT-003` stays in the web adapter's list but is never sent (no metric-id probing). `DEP-001` and `DEP-002` are route codes, not Tool API catalog entries; their Arabic and English text lives in `web/app/src/departments/messages/{en,ar}.json` (`errors.DEP-001`, `errors.DEP-002`). Before `NEXT_PUBLIC_LIVE_DATA` is turned on, the adapters add `bad_request` and `rate_limited` to their known codes and honour `Retry-After` (WEB-006, WEB-025).
- No answer carries `Access-Control-*` headers; `OPTIONS` is 404.
- No path, header, code, id, label or state names the engine (ADR-0016).
- Shared formats: `ID` `^[a-z0-9_]{1,64}$`; `METRIC` `^[a-z0-9_]{1,32}(\.[a-z0-9_]{1,48}){1,3}$`; `MONTH` `YYYY-MM` and `DAY` `YYYY-MM-DD`, each a real calendar value not later than today in the tenant's time zone and not more than 10 years back; `CURRENCY` three capital letters; `LABEL_KEY` `^metrics\.[a-z0-9_.]{1,100}$`. A figure is `unit` `money` (value a decimal string, `currency` set) or `count` (value a safe integer, `currency` null).

## 2. `GET /v1/reports`
200: `{"reports": [ReportDefinition, ...]}`, at most 100, only those the caller may see.
`ReportDefinition`: `id` (ID), `kind` (`report` or `dashboard`), `labels` (`{"ar": text, "en": text}`, each at most 200 characters, Blueprint text rendered as plain text), `metrics` (at most 20 of `{"ref": METRIC, "display"?: "table"|"kpi"|"line"|"bar"|"pie"}`), `visibleToRoles` (list of ID).

## 3. `POST /v1/reports/run`
Request `Content-Type` must be `application/json` and `Origin` the tenant host (or `Sec-Fetch-Site: same-origin`). Body, at most 1 KiB, exactly these keys: `{"report_id": ID, "period": MONTH, "as_of": DAY}`. Any other key (a `currency`, a tenant) is `bad_request`.
200: `{"report_id": same id, "labels": {"ar", "en"}, "rows": [ResultRow, ...]}`, at most 20 rows, all or none.
`ResultRow`: `metric_id` (METRIC), `label_key` (LABEL_KEY), `unit`, `display`, `params` (only `period` MONTH, `as_of` DAY, `currency` CURRENCY; `period` and `as_of`, when present, equal the request), `currency`, `value`, `watermark` (safe integer, the event watermark the figure was computed at). The currency is the tenant's, chosen by the server.
Refusals: `RPT-001`, `RPT-004`, `RPT-005`, `RPT-007` as in the map of section 1.

## 4. `GET /v1/departments`
200: `{"departments": [DepartmentId, ...]}`, the departments the caller may open: those with at least one metric the caller can read (ADR-0126 item 12; the Blueprint has no department definition yet). `DepartmentId` is one of `sales`, `purchasing`, `inventory`, `accounting`.

## 5. `GET /v1/departments/{id}`
`{id}` is a `DepartmentId`; anything else is 404.
200: `{"id", "visibleToRoles": [ID]` (the union of the Blueprint roles allowed on the department's metrics), "figures": [HomeFigure], "attention": [AttentionItem], "quick": [QuickAction], "recent": [RecentRecord]}`, each list at most 100.
- `HomeFigure`: `metric_id`, `label_key`, `unit`, `currency`, `value`, `basis` (exactly one of `{"period": MONTH}` or `{"as_of": DAY}`).
- `AttentionItem`: `key` (ID, an i18n key), `entity` (Blueprint entity ID), `count` (integer, 0 or more).
- `QuickAction`: `key` (ID), `entity` (Blueprint entity ID).
- `RecentRecord`: `entity` (ID), `id` (our record id, at most 64 characters), `title` (at most 200 characters, record data shown as plain text), `state` (at most 64), `state_key` (ID, an i18n key).
`attention` and `recent` are empty until record reads go through the Tool API with the caller's permissions (OPR-004, ADR-0126 item 13).
Refusals: `DEP-001`, `DEP-002` as in the map of section 1.

## 6. Reload
No stream surface in 0.1.0: the screens fetch again on demand (ADR-0126 item 11). A `reports` surface on the async stream (OPR-027) is a later minor version.

## 7. Audit and limits
Event `report.read`, written under the caller's tenant for every call with a verified session (OPR-046 adds it to [events.md](events.md) as a minor version). Payload, exactly these keys: `route` (`reports_list`, `report_run`, `departments_list`, `department_home`), `target_id` (report or department id, or null), `period` and `as_of` (run only, else null), `outcome` (`served` or `refused`), `code` (refusal code or null), `row_count` (integer), `suppressed_count` (integer, rate-limit refusals folded into this event, else 0), `correlation_id`. Subject and session come from the envelope. Never a figure, label, title or record value.
A verified session on the wrong host is refused and audited under the session's own tenant, with no foreign ids. Calls with no valid session have no tenant: they are not written to any tenant's audit and only increment a platform security counter (route, reason, per minute). Rate-limited refusals write at most two events per user and window (the first, then the rest folded as `suppressed_count` into the next event or the limiter's periodic flush). Rate limits per user and per tenant are in ADR-0126 item 7; the per-tenant limit also bounds a tenant's audit volume.
