# Session log: q-895-report-routes-design

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-046,WEB-006,WEB-025

## Summary
Design only for Q-895: ADR-0126 (Proposed) and contract `report-routes.md` 0.1.0 for four read-only report and department routes, one new plan row OPR-046 (approved by Eldon in chat on 2026-12-17; see the row count below), Q-895 marked answered.

## Files touched
- docs/decisions/ADR-0126-report-and-department-read-routes.md: new ADR (routes, tenancy, fail closed, audit, limits, shapes, engine invisibility, labels, reload on demand).
- docs/decisions/INDEX.md: ADR-0126 row.
- contracts/report-routes.md, contracts/README.md: new contract 0.1.0 and its table row.
- docs/PLAN.md: OPR-046 (todo, eldon, Depends OPR-006, OPR-020, PLT-005).
- docs/open-questions.md: Q-895 answered.

## Delegated tasks
- Lane check: `services/operate/`, `contracts/` and `web/` are Eldon's lane (`scripts/lanes.json`); gateway edge registration is the partner's lane and stays outside OPR-046.
- Advisor (Opus) before the approach: handlers in `services/operate/`, done-only Depends, ID collision check (ADR-0125 is taken on open branch `cmp-046-uae-tax-invoice`, so ADR-0126).

## Review fixes (Sonnet review of PR #768)
- Full code-to-HTTP map in the contract; unlisted codes (RPT-003, RPT-006, RPT-008) are HTTP 500 `other`; RPT-003 never sent (no metric-id probing, as the builder already does).
- DEP-001 and DEP-002 stated as route codes whose text lives in the web department messages, not the Tool API catalog.
- Department source: reviewed metric-prefix list in `services/operate/` data until the Blueprint has a department definition; `visibleToRoles` is the union of the metrics' roles.
- Audit: `report.read` payload defined; no-session calls go to a platform security counter only; rate-limited refusals capped at two events per user and window.
- Calendar dates and a 10-year range, no CORS headers, Origin and `Sec-Fetch-Site` checks; adapters must add `bad_request` and `rate_limited` before the flag goes on (WEB-006, WEB-025 rows point at OPR-046).

## Final review batch (line-by-line items 5, 11, 13, 14, 21, 23, 27, 30 and the Fable read)
- Audit event renamed `data.report_read` in the reserved `data` domain (kind audit, scope tenant, closed data object); `suppressed_count` dropped, 429 audit only on `RateLimited.first`; audit ids recorded only after format checks; a failed audit write refuses the call.
- Check order defined; wrong-host calls count against the user's limit; roles re-verified on every request; `Sec-Fetch-Site` only `same-origin` or `none`; host-only cookie.
- Run applies the list predicate before the builder, so an unlisted report answers like an unknown one (`RPT-005`).
- Department homes all-or-none; outage is new `DEP-003` (503, retryable); period rule stated; `visibleToRoles` over readable metrics only, roles via `MetricService.definition()`.
- Limits are per process until Q-562; routes off when the server setting is missing or invalid. Gateway registration left to the partner (no row).

## Delta batch
- No-session calls: the gateway edge limiter is not built; added with header forwarding (`Sec-Fetch-Site`, `Origin`, `Retry-After`) to the switch-on conditions. One shared valid-definition check (builder `_shape` made public in OPR-046). `MET-004` answers 500 `other` with an alert. Refusals after the session step are still audited.

## Last batch (Fable read of the delta)
- Pre-auth limits named (ADR-0069 3.2, PLT-030, PLT-031); no new row. Item 15 widened: cookie or identity, host, headers in; status, code body and `Retry-After` out unchanged; listener reachable from the gateway only; security counter alert sink (SEC-008, PLT-028).
- Builder change for `MET-004` named; refused-call audit failure keeps the refusal; limiter fault 500 `other`; signature-first session check; unknown host 401; header-refused valid sessions not limited or audited (stated).

## Partner reviews (Fable 5.2, rounds 1 and 2)
- High 1: ADR item 16 cost bounds (no caching of caller-chosen parameters, capped home cache, one event load per run, per-run time limit, per-tenant concurrent-run cap) and a recorded load measurement as switch-on condition (g); tests in OPR-046.
- Medium 2: opaque `watermark` (keyed hash, safe integer). Medium 3: aggregate-only, reviewed metric-id allow-list replaces the prefix list; HR and identity metrics excluded until review. Medium 4: already handled (predicate before builder).
- Lows: 1 KiB cap while reading; date regexes; `visibleToRoles` cut to the caller's roles (stricter than the earlier union rule); free-text character rule; 404 for other methods, query parameters refused; schema, examples and vectors owed in OPR-046; `_defs()` note.
- Not applied: Low 9 (Eldon's verbatim words for the row are not available to this session).

## Row approval (RULES 53, partner Low 9)
On 2026-12-17 the coordinator asked: "Do you want option A for the routes with the ADR, and on-demand reload for now?" (option A: our lane builds thin read-only routes in `services/`, with a plan row that needs his yes). Eldon typed: "Yes, go with that".

## Row count
`python3 scripts/build_status.py` (the `all` total, the same IDs the coordinator's `newrows.py` regex reads, CE-SEC rows included): 618 on main, 619 with OPR-046. A regex without the CE-SEC prefix gives 597 and 598. The earlier 611 figure left out G5 and was wrong. By the full count, main was already above 616 before this PR; OPR-046 adds one row, approved by Eldon. Which count the cap means is for Eldon or the coordinator.

## Decisions
- [ADR-0126](../decisions/ADR-0126-report-and-department-read-routes.md) (Proposed, Tier 3).

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line review and the partner's review of ADR-0126; then OPR-046 builds the routes. Partner: gateway edge registration of the four routes and the cookie session (Q-270 item 5).

## Final batch (line-by-line delta 2 and Fable second opinion, Opus 5.5)
- ADR item 4: (c) signature-first holds for any cookie form (signed token or opaque id); Q-270 item 5 does not fix the form, PLT-030 bounds the store lookup before switch-on; (h) takes a concurrency slot; (i) a refused call whose audit write fails increments the platform counter (`audit_failed`), its only trace.
- Item 11: watermark key per tenant from one server secret (ADR-0097 item 4 derivation, own label), shared, stable, in the secret store; collision caveat; rotation costs one reload.
- Item 15: (c) PLT-031 is partner, G3, so the routes stay off until it is done; (d) and (e) need a signed gateway assertion or mutual TLS and a gateway-only listener, never plain headers; (g) has a pass bound (p95 under the time limit at the caps) and switch-on is recorded with evidence for (a) to (g).
- Item 16: (b) cap inside `MetricService` for every caller, chat metric tool included (uncapped on main today; OPR-046 code caps it); (c) one event load per request for runs and homes, cache bounds compute only, cost bound measured in 15 (g); (d) self-checked deadline, loader timeout, slot held until the work ends and released once, process-wide cap (16), caps per process until Q-562.
- Consequences, OPR-046 row and PR body list the same seven switch-on conditions; Consequences adds tests for the allow-list, the `visibleToRoles` cut, the watermark and each item 16 bound. Contract section 7 points at item 16.
- Low 9: applied in 4cd456c7 (row, log and PR body carry the quote).
- Row count: 598 by the plan-row regex at this head, 619 by `build_status.py`; cap 616. Founders' call.
