# Report and department read routes

Version: 0.3.2
Status: draft
Owner: eldon

Read-only HTTP routes that serve the reports and dashboard screens (WEB-006) and the department homes (WEB-025). Decision: [ADR-0126](../docs/decisions/ADR-0126-report-and-department-read-routes.md) (Proposed, Q-895). Consumers: `web/app/src/reports/httpPort.ts`, `web/app/src/departments/httpPort.ts`. Producer: `services/operate/readroutes/` (OPR-046). Machine-readable shapes: [report-routes.schema.json](report-routes.schema.json), examples `examples/report-routes-*.json`, conformance vectors [report-routes-conformance.json](report-routes-conformance.json) (run against the handler by `services/operate/tests/readroutes/test_contract.py`).

## 1. Common rules
- Same-origin, behind the gateway. The browser sends its HttpOnly, host-only session cookie only; tenant, roles, user and currency come from the verified session (re-verified on every request) and the gateway host, never from body, path or query.
- `Sec-Fetch-Site` must be `same-origin` or `none` (a missing header is refused like any other value); the run POST also needs an `Origin` equal to the tenant host. No answer carries `Access-Control-*` headers; `OPTIONS` is 404.
- The gateway gives the route the session cookie or its verified identity, the request host, `Sec-Fetch-Site` and `Origin`, and passes the route's status, `{"code"}` body and `Retry-After` back unchanged; the route's listener accepts the gateway only. Both are switch-on conditions (ADR-0126 item 15): the gateway as built does neither.
- Check order (ADR-0126 item 4; refusals after the session step are still audited): routes on, method and path; browser headers; session; rate limit (keyed on the session, so wrong-host calls count); host match; content type, size, keys, formats and dates; visibility; compute; audit write (a failed write refuses the call).
- Other methods on these paths are 404; any query parameter is `bad_request`. The body cap of 1 KiB applies while the body is read, with or without a content length.
- Answers are `application/json; charset=utf-8` with `Cache-Control: no-store`. A success body is checked whole by the client: one bad part refuses the whole answer. The adapters read the code from the body at any status (`web/app/src/lib/liveData.ts`), so `RPT-007` at 503 reaches the screen.
- Free text (report `labels`, record `title`) has control, bidi, surrogate, private-use and unassigned characters removed and engine words dropped before it is sent; it is rendered as plain text.
- Only aggregate figures of metrics on the reviewed allow-list are served (ADR-0126 item 12); every `visibleToRoles` is cut to the caller's own matching roles.
- Every figure covers the whole company, so a metric is readable only through one role that covers the whole company and may read every record type the metric counts, and none is when a role of the caller hides a field or is not in the live setup (ADR-0126 item 17). With no readable metric both lists are empty, a run answers `RPT-005` and a home `DEP-001`, before any report or metric is looked up.
- Errors carry only `{"code": "<CODE>"}`, never server text or data. The complete map:

| HTTP | Code | When |
|---|---|---|
| 400 | `bad_request` | malformed or unknown body key, any query parameter, bad id, date not a real calendar value or out of range, body over 1 KiB |
| 401 | `denied` | no valid session, an unknown host, or host and session disagree |
| 403 | `denied` | `Sec-Fetch-Site` missing or other than `same-origin` or `none`, or a run POST whose `Origin` is not the tenant host |
| 403 | `RPT-005` | report unknown, or not in the caller's list (role, valid definition, every metric readable); checked before the builder runs |
| 403 | `RPT-004` | a metric of a listed report stopped being readable between the check and the run |
| 403 | `DEP-001` | department unknown, or the caller can read none of its metrics |
| 404 | (empty) | unknown path or method, `OPTIONS`, or the routes are off |
| 415 | `bad_request` | run POST without `Content-Type: application/json` |
| 422 | `RPT-001` | a listed report's stored definition changed and is no longer valid at run time |
| 422 | `DEP-002` | the caller may open the department but its readable metrics give no figure for this tenant by definition |
| 429 | `rate_limited` | over a rate limit or the per-tenant concurrent-run cap; `Retry-After` in seconds |
| 503 | `RPT-007` | a report metric could not be computed (event loader or port failure, or the run's time limit), retryable |
| 503 | `DEP-003` | a department figure could not be computed (event loader or port failure, or the time limit), retryable |
| 500 | `other` | a limiter fault, an audit write failure on a served call, a cross-tenant event from the loader (`MET-004`, also alerted), anything else, `RPT-002`, `RPT-003`, `RPT-006`, `RPT-008` and any unlisted code included; no data |

`RPT-*` codes match the `report_*` entries of [tool-api-error-catalog.json](tool-api-error-catalog.json). `RPT-003` stays in the web adapter's list but is never sent (no metric-id probing). `DEP-001`, `DEP-002` and `DEP-003` are route codes, not Tool API catalog entries; their Arabic and English text lives in `web/app/src/departments/messages/{en,ar}.json` (`DEP-003` text is owed there). Before `NEXT_PUBLIC_LIVE_DATA` is turned on, the adapters add `bad_request`, `rate_limited` and `DEP-003` to their known codes and honour `Retry-After` (WEB-006, WEB-025).
- No path, header, code, id, label or state names the engine (ADR-0016).
- Shared formats: `ID` `^[a-z0-9_]{1,64}$`; `METRIC` `^[a-z0-9_]{1,32}(\.[a-z0-9_]{1,48}){1,3}$`; `MONTH` `^[0-9]{4}-(0[1-9]|1[0-2])$` and `DAY` `^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$` (the adapter's patterns, ASCII digits 0-9 only), each also a real calendar value (2026-02-31 is `bad_request`) not later than today in the tenant's time zone and not more than 10 years back; `CURRENCY` three capital letters; `LABEL_KEY` `^metrics\.[a-z0-9_.]{1,100}$`. A figure is `unit` `money` (value a decimal string, `currency` set) or `count` (value a safe integer, `currency` null).

## 2. `GET /v1/reports`
200: `{"reports": [ReportDefinition, ...]}`, at most 100, with `"more": true` beside them when the caller may see more than that and in no other case (since 0.2.0, ADR-0154 item 6): only reports where one of the caller's roles is in `visibleToRoles`, the stored definition is valid and every metric is readable by the caller and on the allow-list. A report with a filter is listed only when the filter is one branch of the live setup and every metric is counted per branch (since 0.3.0, [ADR-0168](../docs/decisions/ADR-0168-running-a-saved-report.md) item 11).
`ReportDefinition`: `id` (ID), `kind` (`report` or `dashboard`), `labels` (`{"ar": text, "en": text}`, each at most 200 characters, Blueprint text rendered as plain text), `metrics` (at most 20 of `{"ref": METRIC, "display"?: "table"|"kpi"|"line"|"bar"|"pie"}`), `visibleToRoles` (list of ID, only the caller's own matching roles).

## 3. `POST /v1/reports/run`
Request `Content-Type` must be `application/json` and `Origin` the tenant host. Body, at most 1 KiB, exactly these keys: `{"report_id": ID, "period": MONTH, "as_of": DAY}`. Any other key (a `currency`, a tenant) is `bad_request`. A report not in the caller's list answers exactly like an unknown one (`RPT-005`), before the builder runs.
200: `{"report_id": same id, "labels": {"ar", "en"}, "rows": [ResultRow, ...]}`, at most 20 rows, all or none. A report that is limited to one branch adds `"branch": {"ar", "en"}`, the name of that branch (since 0.3.0): the screen shows it with the figures. No answer has a branch id, and the request has no filter.
`ResultRow`: `metric_id` (METRIC), `label_key` (LABEL_KEY), `unit`, `display`, `params` (only `period` MONTH, `as_of` DAY, `currency` CURRENCY; `period` and `as_of`, when present, equal the request), `currency`, `value`, `watermark` (safe integer, opaque: a keyed hash of tenant, metric and event sequence, equal while the figure's events are unchanged; never the raw sequence; compare for equality only). The currency is the tenant's, chosen by the server.
Refusals: `RPT-001`, `RPT-004`, `RPT-005`, `RPT-007` as in the map of section 1.

## 4. `GET /v1/departments`
200: `{"departments": [DepartmentId, ...]}`, the departments the caller may open: those with at least one allow-listed metric the caller can read (ADR-0126 item 12; the Blueprint has no department definition yet). `DepartmentId` is one of `sales`, `purchasing`, `inventory`, `accounting`.

## 5. `GET /v1/departments/{id}`
`{id}` is a `DepartmentId`; anything else is 404. The request carries no period.
200: `{"id": DepartmentId, "visibleToRoles": [ID], "figures": [HomeFigure], "attention": [AttentionItem], "quick": [QuickAction], "recent": [RecentRecord]}`, each list at most 100, all figures or a refusal. `visibleToRoles` is the caller's own roles that may read at least one of the department's metrics (from `MetricService.definition()`).
- `HomeFigure`: `metric_id`, `label_key`, `unit`, `currency`, `value`, `basis` (exactly one of `{"period": MONTH}` or `{"as_of": DAY}`). A month-grain figure uses the current month to date and an as-of figure today, both in the tenant's time zone.
- `AttentionItem`: `key` (ID, an i18n key), `entity` (Blueprint entity ID), `count` (integer, 0 or more).
- `QuickAction`: `key` (ID), `entity` (Blueprint entity ID).
- `RecentRecord`: `entity` (ID), `id` (our record id, at most 64 characters), `title` (at most 200 characters, record data shown as plain text), `state` (at most 64), `state_key` (ID, an i18n key).
`attention` and `recent` are empty until record reads go through the Tool API with the caller's permissions (OPR-004, ADR-0126 item 13).
Refusals: `DEP-001`, `DEP-002`, `DEP-003` as in the map of section 1.

## 6. Reload
No stream surface yet: the screens fetch again on demand (ADR-0126 item 11). A `reports` surface on the async stream (OPR-027) is a later minor version.

## 7. Audit and limits
Event `data.report_read` (kind `audit`, scope `tenant`, `data_class: operational`, in the reserved `data` domain), written under the session's tenant for every call with a verified session (OPR-046 adds it to [events.md](events.md) as a minor version). Data object, exactly these keys (unknown keys refused): `route` (`reports_list`, `report_run`, `departments_list`, `department_home`), `target_id` (report or department id, or null), `period` and `as_of` (run only, else null), `outcome` (`served` or `refused`), `code` (refusal code or null), `row_count` (integer), `correlation_id`. `target_id`, `period` and `as_of` are recorded only after they pass the `ID`, `MONTH` and `DAY` formats, otherwise null; `target_id` is also null when the event registry refuses the id (since 0.3.2): the line itself is still written, and a call that would have been served is then refused with `other`. Subject and session come from the envelope. Never a figure, label, title or record value.
A verified session on the wrong host is refused and audited under the session's own tenant, with no foreign ids. Calls with no valid session, or refused on browser headers, have no tenant: they are not written to any tenant's audit and only increment a platform security counter (route, reason, per minute); nothing in this service bounds them: the gateway's pre-authentication limits (ADR-0069 section 3.2, PLT-030 and PLT-031) are not built, and the routes stay off until they exist (ADR-0126 item 15). A call with a valid session refused on browser headers is neither limited nor tenant-audited (a stated choice). A rate-limited call writes an event only on the first refusal (`RateLimited.first`); repeats increment the platform counter only. If the audit event cannot be written, a served call is refused with no data and an already refused call keeps its refusal. Rate limits per user and per tenant are in ADR-0126 item 7 (per process until Q-562's shared store exists); the cost bounds, the time limit and the concurrency caps are in item 16 (also per process); the per-tenant limit also bounds a tenant's audit volume.
