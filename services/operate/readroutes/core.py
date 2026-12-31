"""Report and department read routes (OPR-046, ADR-0126, contracts/report-routes.md). Framework-free core.

Read-only. The tenant comes only from the gateway host matched to the verified session; the caller's own roles,
re-verified on every call, decide everything. Checks run in the order of ADR-0126 item 4 and stop at the first
refusal. Any missing port, port error or doubt refuses with no data (item 5). What each role covers, may read and hides
comes from the live setup (item 17). Figures come only from `MetricService` and `ReportBuilder.run`."""
from __future__ import annotations

import logging
import time
import uuid
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from evstream import Context, EventError, build_event
from metrics import MetricError, Principal
from metrics.rights import opens, with_rights
from reports import ReportError
from reports.builder import ReportBuilder
from reports.filters import FIELD, branch_of, branches
from reports.period import DAY, MONTH, company_day, day_ok, fmt, month_ok
from runtime.ratelimit import RateLimited, RateLimiter, RateRule

from .allowlist import DEPARTMENTS, QUICK_ACTIONS, SERVED_METRICS
from .guards import Deadline
from .wire import ID, MAX_BODY_BYTES, Response, answer, clean_text, parse_run, refuse, watermark

log = logging.getLogger("readroutes")
COOKIE = "__Host-session"
EVENT_TYPE = "data.report_read"
MAX_LIST = 100
MAX_RETRY_AFTER_S = 300  # the web adapter honours at most five minutes (web/app/src/lib/liveData.ts)
SLOT_RETRY_AFTER_S = 1
MIN_SECRET_BYTES = 32
# Proposed defaults (ADR-0126 item 7): 60 list or home reads and 20 runs per user per minute, 600 calls per tenant.
RULES = (RateRule("report_call", "tenant", 60, 600), RateRule("report_read", "user", 60, 60),
         RateRule("report_run", "user", 60, 20))
_REQUIRED = ("verifier", "resolve_tenant", "reports", "blueprint", "tenant_profile", "metrics", "limiter", "audit",
             "counter", "slots", "watermark_secret", "now")


def default_limiter(clock=time.monotonic) -> RateLimiter:
    return RateLimiter(clock, RULES)


@dataclass(frozen=True)
class Session:
    """The verified caller, resolved on every request by the session verifier (never from the request)."""
    tenant_id: str
    user_id: str
    role_ids: frozenset
    session_id: str = ""


@dataclass
class Dependencies:
    enabled: Any  # server-side deployment setting; only `True` turns the routes on (ADR-0126 item 15)
    verifier: Any  # .verify(token) -> Session; raises on any failure; signature and claims before any store lookup
    resolve_tenant: Callable[[str], Optional[str]]  # gateway host -> tenant id
    reports: Callable[[str], list]  # tenant id -> stored report definitions of the live Blueprint
    blueprint: Callable[[str], dict]  # tenant id -> the live Blueprint: what each role covers and hides (item 17)
    tenant_profile: Callable[[str], dict]  # tenant id -> {"currency": "SAR", "timezone": "Asia/Riyadh"}
    metrics: Any  # MetricService
    limiter: Any  # RateLimiter with RULES
    audit: Any  # event store: .append(event)
    counter: Any  # SecurityCounter
    slots: Any  # SlotPool
    watermark_secret: Any  # bytes from the secret store, shared by every instance
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    time_limit_s: float = 5.0  # proposed (ADR-0126 item 16 (d))
    origin_scheme: str = "https"


class _Refusal(Exception):
    def __init__(self, status: int, code: str, extra=()):
        super().__init__(code)
        self.status, self.code, self.extra = status, code, extra


def _match(method: str, path: str):
    """(route name, counter template, department id) or None (404)."""
    if method == "GET" and path == "/v1/reports":
        return "reports_list", "/v1/reports", None
    if method == "POST" and path == "/v1/reports/run":
        return "report_run", "/v1/reports/run", None
    if method == "GET" and path == "/v1/departments":
        return "departments_list", "/v1/departments", None
    prefix = "/v1/departments/"
    if method == "GET" and isinstance(path, str) and path.startswith(prefix) and path[len(prefix):] in DEPARTMENTS:
        return "department_home", "/v1/departments/{id}", path[len(prefix):]
    return None


def handle_request(deps: Dependencies, *, method: str, path: str, query: str, headers: dict, host: str,
                   body: bytes) -> Response:
    try:
        if getattr(deps, "enabled", None) is not True:
            return answer(404)
        route = _match(method, path)
        if route is None:
            return answer(404)
        if any(getattr(deps, k, None) is None for k in _REQUIRED):
            log.error("read routes: a dependency is missing")
            return refuse(500, "other")
        return _handle(deps, route, query or "", {str(k).lower(): v for k, v in (headers or {}).items()},
                       (host or "").lower(), body)
    except Exception:
        log.exception("read routes: unexpected failure")
        return refuse(500, "other")


def _verify(deps, h: dict) -> Optional[Session]:
    token = ""
    for part in str(h.get("cookie") or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            token = value
    if not token:
        return None
    try:
        s = deps.verifier.verify(token)
    except Exception:
        return None
    ok = (isinstance(s, Session) and isinstance(s.tenant_id, str) and s.tenant_id and isinstance(s.user_id, str)
          and s.user_id and isinstance(s.role_ids, frozenset) and all(isinstance(r, str) for r in s.role_ids))
    return s if ok else None


class _Audit:
    """Writes the one `data.report_read` event of a call with a verified session (ADR-0126 item 6)."""

    def __init__(self, deps, session: Session, route: str, template: str):
        self.deps, self.s, self.route, self.template = deps, session, route, template
        self.target = self.period = self.as_of = None

    def note(self, target=None, period=None, as_of=None):
        self.target = target if fmt(ID, target) else None
        self.period = period if fmt(MONTH, period) else None
        self.as_of = as_of if fmt(DAY, as_of) else None

    def finish(self, res: Response, served: bool, code: Optional[str] = None, rows: int = 0) -> Response:
        cid = uuid.uuid4().hex
        data = {"route": self.route, "target_id": self.target, "period": self.period, "as_of": self.as_of,
                "outcome": "served" if served else "refused", "code": None if served else code,
                "row_count": rows if served else 0, "correlation_id": cid}
        ctx = Context(tenant_id=self.s.tenant_id, actor_kind="user", actor_id=self.s.user_id,
                      service="operate.readroutes", role_ids=tuple(sorted(self.s.role_ids)), correlation_id=cid)
        try:
            try:
                self.deps.audit.append(build_event(ctx, EVENT_TYPE, data))
            except EventError:  # the call still has its line, without the id that came with it
                self.deps.audit.append(build_event(ctx, EVENT_TYPE, {
                    **data, "target_id": None, "outcome": "refused", "code": code or "other", "row_count": 0}))
                if served:
                    return refuse(500, "other")
        except Exception as exc:  # event and code only: the error quotes the value
            log.error("read routes: audit write failed code=%s", getattr(exc, "code", exc.__class__.__name__))
            if served:
                return refuse(500, "other")
            self.deps.counter.incr(self.template, "audit_failed")
        return res


def _handle(deps, route, query: str, h: dict, host: str, body: bytes) -> Response:
    name, template, dept = route
    # (b) browser headers: no tenant yet, so the platform counter only
    if h.get("sec-fetch-site") not in ("same-origin", "none") or (
            name == "report_run" and h.get("origin") != f"{deps.origin_scheme}://{host}"):
        deps.counter.incr(template, "browser_headers")
        return refuse(403, "denied")
    # (c) session
    session = _verify(deps, h)
    if session is None:
        deps.counter.incr(template, "no_session")
        return refuse(401, "denied")
    audit = _Audit(deps, session, name, template)
    try:
        return _verified(deps, route, query, h, host, body, session, audit)
    except Exception:  # unexpected failure after the session is verified: still audited (ADR-0126 item 6), no data
        log.exception("read routes: unexpected failure")
        return audit.finish(refuse(500, "other"), False, "other")


def _verified(deps, route, query: str, h: dict, host: str, body: bytes, session: Session, audit: _Audit) -> Response:
    name, template, dept = route
    # (d) rate limit, keyed on the verified session
    try:
        deps.limiter.admit("report_call", session.tenant_id, session.user_id)
        deps.limiter.admit("report_run" if name == "report_run" else "report_read", session.tenant_id,
                           session.user_id)
    except RateLimited as e:
        if not e.retryable:
            return audit.finish(refuse(500, "other"), False, "other")
        res = refuse(429, "rate_limited", (("retry-after", str(min(MAX_RETRY_AFTER_S, max(1, e.retry_after_s)))),))
        if e.first:
            return audit.finish(res, False, "rate_limited")
        deps.counter.incr(template, "rate_limited_repeat")
        return res
    # (e) host matches the session's tenant
    try:
        tenant = deps.resolve_tenant(host) if host else None
    except Exception:
        tenant = None
    if not isinstance(tenant, str) or tenant != session.tenant_id:
        return audit.finish(refuse(401, "denied"), False, "denied")
    principal = Principal(session.tenant_id, session.user_id, session.role_ids)
    audit.note(target=dept)
    try:
        if query:
            raise _Refusal(400, "bad_request")
        if name == "reports_list":
            payload, rows = _reports_list(deps, principal)
        elif name == "report_run":
            payload, rows = _report_run(deps, principal, h, body, audit, template)
        elif name == "departments_list":
            payload, rows = _departments_list(deps, principal)
        else:
            payload, rows = _department_home(deps, principal, dept, template)
    except _Refusal as r:
        return audit.finish(refuse(r.status, r.code, r.extra), False, r.code)
    return audit.finish(answer(200, payload), True, rows=rows)


# ---- visibility (ADR-0126 items 3, 12 and 17) ---------------------------------------------------------------------

def _rights(deps, p: Principal) -> tuple:
    """(the caller with only the roles that can give a right to a figure and what these may read, all their roles ->
    covers the whole company). Every route asks this before it looks for a report, a metric or a record. With no such
    role nothing is readable, so the answer is the one for a report or a department that does not exist."""
    try:
        return with_rights(p, deps.blueprint(p.tenant_id))
    except Exception:
        raise _Refusal(500, "other") from None


def _readable(deps, p: Principal) -> dict:
    """Allow-listed metrics the caller can read: id -> public definition (roles included)."""
    try:
        ids = [c["id"] for c in deps.metrics.catalog(p) if c.get("id") in SERVED_METRICS]
        return {i: deps.metrics.definition(p, i) for i in ids}
    except Exception:
        raise _Refusal(500, "other") from None


def _branches(deps, p: Principal) -> dict:
    """The branches of the live setup, for a caller whose right to a report of one branch was asked."""
    try:
        return branches(deps.blueprint(p.tenant_id))
    except Exception:
        raise _Refusal(500, "other") from None


def _visible_reports(deps, p: Principal, held: dict) -> list:
    """(definition, caller's matching roles, cleaned labels) for every report the caller may list or run."""
    readable = _readable(deps, p)
    if not readable:  # no right to any figure: the reports are not looked at
        return []
    try:
        stored = deps.reports(p.tenant_id)
        stored = list(stored) if isinstance(stored, (list, tuple)) else None
    except Exception:
        stored = None
    if stored is None:
        raise _Refusal(500, "other")
    out, seen, known = [], set(), None
    for raw in stored:
        try:
            r = ReportBuilder.check_definition(raw)
        except ReportError:
            continue
        if r["id"] in seen:
            continue
        roles = list(dict.fromkeys(x for x in r["visibleToRoles"] if x in p.role_ids))
        labels = {k: clean_text(v) for k, v in r["labels"].items()}
        shared = opens(held, r["visibleToRoles"])
        if not (shared and all(m["ref"] in readable for m in r["metrics"]) and all(labels.values())):
            continue
        if "filters" in r:
            known = _branches(deps, p) if known is None else known  # asked once, and only for a report that is open
            if branch_of(r) not in known or not all(FIELD in readable[m["ref"]].get("dimensions", ()) for m in r["metrics"]):
                continue
        seen.add(r["id"])
        out.append((r, roles, labels))
    return out


def _reports_list(deps, p):
    p, held = _rights(deps, p)
    out, visible = [], _visible_reports(deps, p, held)
    cut = len(visible) > MAX_LIST
    if cut:  # the chat saves no report past this number; a setup made elsewhere can hold more
        log.warning("report list cut: %d of %d shown", MAX_LIST, len(visible))
        deps.counter.incr("/v1/reports", "list_cut")
    for r, roles, labels in visible[:MAX_LIST]:
        metrics = [{"ref": m["ref"], **({"display": m["display"]} if "display" in m else {})} for m in r["metrics"]]
        out.append({"id": r["id"], "kind": r["kind"], "labels": labels, "metrics": metrics, "visibleToRoles": roles})
    return {"reports": out, **({"more": True} if cut else {})}, len(out)  # the reader is told that the list is cut


def _departments_list(deps, p):
    readable = _readable(deps, _rights(deps, p)[0])
    out = [d for d in DEPARTMENTS if any(SERVED_METRICS[m] == d for m in readable)]
    return {"departments": out}, len(out)


# ---- compute (ADR-0126 item 16) ------------------------------------------------------------------------------------

def _profile(deps, tenant_id: str):
    """(currency, today in the tenant's time zone); any doubt refuses."""
    try:
        currency, today = company_day(deps.tenant_profile(tenant_id), deps.now())
        return currency, today
    except Exception:
        raise _Refusal(500, "other") from None


def _compute(deps, tenant_id: str, work, template: str, timeout_code: str, metric_codes: dict):
    """Run `work(deadline)` in a concurrency slot under the time limit. The slot is given back when the work
    ends, not when a timed-out refusal is sent."""
    deadline = Deadline(deps.time_limit_s)
    fut = deps.slots.submit(tenant_id, lambda: work(deadline))
    if fut is None:
        raise _Refusal(429, "rate_limited", (("retry-after", str(SLOT_RETRY_AFTER_S)),))
    try:
        return fut.result(timeout=deps.time_limit_s)
    except MetricError as e:
        if e.code == "MET-004":  # cross-tenant event: never retryable, alerted
            deps.counter.incr(template, "cross_tenant_event")
            raise _Refusal(500, "other") from None
        status, code = metric_codes.get(e.code, (503, timeout_code))
        raise _Refusal(status, code) from None
    except ReportError as e:
        status, code = {"RPT-001": (422, "RPT-001"), "RPT-004": (403, "RPT-004"), "RPT-005": (403, "RPT-005"),
                        "RPT-007": (503, "RPT-007"), "RPT-012": (403, "RPT-005")}.get(e.code, (500, "other"))
        raise _Refusal(status, code) from None
    except (FutureTimeout, TimeoutError):
        raise _Refusal(503, timeout_code) from None
    except Exception:  # event loader or port failure: retryable, no data
        raise _Refusal(503, timeout_code) from None


def _report_run(deps, p: Principal, h: dict, body: bytes, audit: _Audit, template: str):
    media = [x.strip().lower() for x in str(h.get("content-type") or "").split(";")]
    if media[0] != "application/json" or any(x not in ("charset=utf-8", "") for x in media[1:]):
        raise _Refusal(415, "bad_request")
    req = parse_run(body) if isinstance(body, (bytes, bytearray)) and len(body) <= MAX_BODY_BYTES else None
    if req is None:
        raise _Refusal(400, "bad_request")
    audit.note(req["report_id"], req["period"], req["as_of"])
    if not (fmt(ID, req["report_id"]) and fmt(MONTH, req["period"]) and fmt(DAY, req["as_of"])):
        raise _Refusal(400, "bad_request")
    currency, today = _profile(deps, p.tenant_id)
    if not (month_ok(req["period"], today) and day_ok(req["as_of"], today)):
        raise _Refusal(400, "bad_request")
    p, held = _rights(deps, p)
    found = [v for v in _visible_reports(deps, p, held) if v[0]["id"] == req["report_id"]]
    if not found:  # unknown and not visible answer alike, before the builder runs (no probing)
        raise _Refusal(403, "RPT-005")
    report, _, labels = found[0]
    secret = deps.watermark_secret
    if not isinstance(secret, bytes) or len(secret) < MIN_SECRET_BYTES:
        raise _Refusal(500, "other")
    params = {"period": req["period"], "as_of": req["as_of"], "currency": currency}
    branch = _branches(deps, p).get(branch_of(report)) if "filters" in report else None
    if "filters" in report and branch is None:  # it left the setup since the list was made
        raise _Refusal(403, "RPT-005")

    def work(deadline):
        deadline.check()
        snap = deps.metrics.snapshot(p)
        deadline.check()
        return ReportBuilder(deps.metrics, None, blueprint=deps.blueprint).run(
            p, report, params, events=snap, cache=False, checkpoint=deadline.check)
    result = _compute(deps, p.tenant_id, work, template, "RPT-007", {})
    rows = []
    for row in result["rows"]:
        row["params"].pop(FIELD, None)  # the reader gets the branch's name, not its id
        row = dict(row, watermark=watermark(secret, p.tenant_id, row["metric_id"], row["watermark"]))
        rows.append(row)
    names = {k: clean_text(v) for k, v in branch.items()} if branch else None
    return {"report_id": report["id"], "labels": labels, "rows": rows, **({"branch": names} if names else {})}, len(rows)


def _department_home(deps, p: Principal, dept: str, template: str):
    p, _ = _rights(deps, p)
    readable = _readable(deps, p)
    mine = sorted(m for m in readable if SERVED_METRICS[m] == dept)
    if not mine:
        raise _Refusal(403, "DEP-001")
    roles = [r for r in sorted(p.role_ids)  # each on its own: a role that gives no right to these figures is not named
             if not set(mine).isdisjoint(_readable(deps, replace(p, role_ids=frozenset({r}))))]
    currency, today = _profile(deps, p.tenant_id)

    def work(deadline):
        deadline.check()
        snap = deps.metrics.snapshot(p)
        figures = []
        for mid in mine:
            deadline.check()
            d = readable[mid]
            basis = {"period": today.strftime("%Y-%m")} if d["grain"] == "month" else {"as_of": today.isoformat()}
            params = dict(basis, **({"currency": currency} if d["unit"] == "money" else {}))
            r = deps.metrics.get(p, mid, params, events=snap)  # server-chosen period: the capped cache is used
            figures.append({"metric_id": r["metric_id"], "label_key": r["label_key"], "unit": r["unit"],
                            "currency": r["currency"], "value": r["value"], "basis": basis})
        return figures
    figures = _compute(deps, p.tenant_id, work, template, "DEP-003",
                       {"MET-001": (403, "DEP-001"), "MET-002": (403, "DEP-001"), "MET-003": (422, "DEP-002")})
    quick = [dict(q) for q in QUICK_ACTIONS.get(dept, ())][:MAX_LIST]
    return {"id": dept, "visibleToRoles": roles, "figures": figures, "attention": [], "quick": quick,
            "recent": []}, len(figures)
