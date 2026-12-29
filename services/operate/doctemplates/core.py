"""The routes of contracts/document-templates.md (WEB-009, ADR-0162). Framework-free core.

Every member of the company reads the settings; only a role with `isAdmin` in the company's live Blueprint saves them
(the Blueprint contract's own rule for branding). The company, the person and the roles come from the session verified
on this call and the gateway host, never from the request. The checks run in the order of `_handle` and stop at
the first refusal; a missing port, an error or a doubt refuses.

Calls to other services run in a slot (four per company, sixteen in all) with a time limit, before anything is
written, so a company whose service hangs keeps no place of another company and a refused call has saved nothing."""
from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from evstream import Context, build_event
from readroutes.core import Session, _verify
from readroutes.wire import SAFE_INT, Response, answer, refuse
from runtime.ratelimit import RateLimited, RateLimiter, RateRule

from . import print_gate
from .settings import DEFAULTS, SettingsRefused, check_header, check_logo, from_blueprint
from .store import Saved, StoreUnavailable, VersionConflict, digest

log = logging.getLogger("doctemplates")
SETTINGS_PATH = "/v1/settings/document-templates"
CHECK_PATH = "/v1/documents/print-check"
ROUTES = {("GET", SETTINGS_PATH): "read", ("POST", SETTINGS_PATH): "save", ("POST", CHECK_PATH): "check"}
MAX_BODY_BYTES = 4096
MAX_INVOICE_ID = 140
MAX_RETRY_AFTER_S = 300
# Proposed: 60 reads and checks and 10 saves per person and minute; 600 calls and 60 saves per company.
RULES = (RateRule("template_call", "tenant", 60, 600), RateRule("template_read", "user", 60, 60),
         RateRule("template_save", "user", 60, 10), RateRule("template_save", "tenant", 60, 60))
_REQUIRED = ("verifier", "resolve_tenant", "blueprint", "store", "limiter", "counter", "slots", "now")


def default_limiter(clock=time.monotonic) -> RateLimiter:
    return RateLimiter(clock, RULES)


@dataclass
class Dependencies:
    enabled: Any  # server-side deployment setting; only `True` turns the routes on (ADR-0162)
    verifier: Any  # .verify(token) -> readroutes Session; raises on any failure
    resolve_tenant: Callable[[str], Optional[str]]  # gateway host -> tenant id
    blueprint: Callable[[str], dict]  # tenant id -> the live Blueprint
    store: Any  # TemplateStore
    limiter: Any  # RateLimiter with RULES
    counter: Any  # readroutes SecurityCounter
    slots: Any  # readroutes SlotPool
    assets: Any = None  # (tenant id, asset id) -> asset record or None; without it no own logo can be chosen (SEC-006)
    # (session, invoice id) -> the invoice as that person may read it, in the renderers' shape. `invoice_type` only as
    # the document states it, with `invoice_type_source` "stated"; a type worked out from other data is "inferred" or
    # left out, and the check refuses it (contracts/document-templates.md section 4)
    invoices: Any = None
    packs: Any = None  # country code -> country pack
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    time_limit_s: float = 5.0
    origin_scheme: str = "https"


class _Refusal(Exception):
    def __init__(self, status: int, code: str, extra=()):
        super().__init__(code)
        self.status, self.code, self.extra = status, code, extra



def handle_request(deps: Dependencies, *, method: str, path: str, query: str, headers: dict, host: str,
                   body: bytes) -> Response:
    try:
        name = ROUTES.get((method, path)) if getattr(deps, "enabled", None) is True else None
        if name is None:
            return answer(404)
        if any(getattr(deps, k, None) is None for k in _REQUIRED):
            log.error("document templates: a dependency is missing")
            return refuse(500, "other")
        return _handle(deps, name, path, query, {str(k).lower(): v for k, v in (headers or {}).items()},
                       (host or "").lower(), body)
    except _Refusal as r:
        return refuse(r.status, r.code, r.extra)
    except Exception:
        log.exception("document templates: unexpected failure")
        return refuse(500, "other")


def _handle(deps, name: str, path: str, query: str, h: dict, host: str, body: bytes) -> Response:
    if h.get("sec-fetch-site") not in ("same-origin", "none") or (
            name != "read" and h.get("origin") != f"{deps.origin_scheme}://{host}"):
        deps.counter.incr(path, "browser_headers")
        raise _Refusal(403, "denied")
    session = _verify(deps, h)
    if session is None:
        deps.counter.incr(path, "no_session")
        raise _Refusal(401, "denied")
    try:
        deps.limiter.admit("template_call", session.tenant_id, session.user_id)
        deps.limiter.admit("template_save" if name == "save" else "template_read", session.tenant_id, session.user_id)
    except RateLimited as e:
        if not e.retryable:
            raise _Refusal(500, "other") from None
        wait = str(min(MAX_RETRY_AFTER_S, max(1, e.retry_after_s)))
        raise _Refusal(429, "rate_limited", (("retry-after", wait),)) from None
    try:
        tenant = deps.resolve_tenant(host) if host else None
    except Exception:  # noqa: BLE001
        tenant = None
    if not isinstance(tenant, str) or tenant != session.tenant_id:
        _note_refusal(deps, session, name, "wrong_host")
        raise _Refusal(401, "denied")
    if query:
        raise _Refusal(400, "bad_request")
    if name == "read":
        return answer(200, _read(deps, session))
    data = _body(h, body)
    return answer(200, _save(deps, session, data) if name == "save" else _check(deps, session, data))


def _body(h: dict, raw: bytes) -> dict:
    media = [x.strip().lower() for x in str(h.get("content-type") or "").split(";")]
    if media[0] != "application/json" or any(x not in ("charset=utf-8", "") for x in media[1:]):
        raise _Refusal(415, "bad_request")

    def once(pairs):
        out = dict(pairs)
        if len(out) != len(pairs):
            raise ValueError("a key is named twice")
        return out
    try:
        if len(raw) > MAX_BODY_BYTES:
            raise ValueError("too long")
        data = json.loads(bytes(raw).decode("utf-8"), object_pairs_hook=once)
    except (ValueError, TypeError, RecursionError):
        raise _Refusal(400, "bad_request") from None
    if not isinstance(data, dict):
        raise _Refusal(400, "bad_request")
    return data


def _ask(deps, tenant_id: str, work: Callable[[], Any]) -> Any:
    """`work()` in one of the company's slots, inside the time limit. It never writes."""
    future = deps.slots.submit(tenant_id, work)
    if future is None:
        raise _Refusal(429, "rate_limited", (("retry-after", "1"),))
    try:
        return future.result(timeout=deps.time_limit_s)
    except SettingsRefused:
        raise
    except Exception:  # noqa: BLE001  a time limit or a failed service
        log.warning("document templates: another service did not answer", exc_info=True)
        raise _Refusal(503, "DTP-006") from None


# ---- the settings ---------------------------------------------------------------------------------------------------

def _may_change(blueprint: dict, session: Session) -> bool:
    """`isAdmin` of a role in the live Blueprint decides; a role's name or function gives nothing."""
    return any(isinstance(r, dict) and r.get("isAdmin") is True and r.get("id") in session.role_ids
               for r in blueprint["roles"])


def _wire(version: int, settings: dict, may_change: bool) -> dict:
    logo = settings["logo"]
    return {"version": version, "mayChange": may_change,
            "settings": {"documentHeader": settings["documentHeader"], "logoAssetId": logo["assetId"] if logo else None}}


def _read(deps, session: Session) -> dict:
    blueprint = _ask(deps, session.tenant_id, lambda: deps.blueprint(session.tenant_id))
    try:
        saved = deps.store.current(session.tenant_id)
        settings = saved.settings if saved else from_blueprint(blueprint)
        return _wire(saved.version if saved else 0, settings, _may_change(blueprint, session))
    except Exception:  # noqa: BLE001  a file or a Blueprint that cannot be read: no guess at the settings
        log.exception("document templates: the settings cannot be read")
        raise _Refusal(503, "DTP-006") from None


def _save(deps, session: Session, data: dict) -> dict:
    tenant = session.tenant_id
    blueprint = _ask(deps, tenant, lambda: deps.blueprint(tenant))
    try:
        allowed, start = _may_change(blueprint, session), from_blueprint(blueprint)
    except Exception:  # noqa: BLE001
        raise _Refusal(503, "DTP-006") from None
    if not allowed:  # before the content is looked at, so a refused person learns nothing about it
        _note_refusal(deps, session, "save", "not_admin")
        raise _Refusal(403, "DTP-001")
    expected, asked = data.get("expectedVersion"), data.get("settings")
    if set(data) != {"expectedVersion", "settings"} or type(expected) is not int or not 0 <= expected < SAFE_INT \
            or not isinstance(asked, dict) or set(asked) != {"documentHeader", "logoAssetId"}:
        raise _Refusal(400, "bad_request")
    try:
        header, logo_id = check_header(asked["documentHeader"]), asked["logoAssetId"]
        record_of = None if deps.assets is None else (lambda asset_id: deps.assets(tenant, asset_id))
        logo = None if logo_id is None else _ask(deps, tenant, lambda: check_logo(logo_id, record_of))
    except SettingsRefused as e:
        raise _Refusal(422, e.code) from None
    settings = {"documentHeader": header, "logo": logo}

    def event_of(version: int, before: Optional[Saved]) -> dict:
        old = before.settings if before else start
        changed = [k for k in (*DEFAULTS, "footerText") if header.get(k) != old["documentHeader"].get(k)]
        return _event(deps, session, "branding.changed", {
            "reason_code": "document_templates_saved", "version": version,
            "before_sha256": before.sha256 if before else digest(start), "after_sha256": digest(settings),
            "changed": changed + (["logo"] if logo != old["logo"] else [])})
    try:
        saved = deps.store.save(tenant, expected, settings, session.user_id, _iso(deps), event_of)
    except VersionConflict:
        raise _Refusal(409, "DTP-002") from None
    except StoreUnavailable:
        log.exception("document templates: the settings cannot be saved")
        raise _Refusal(503, "DTP-006") from None
    return _wire(saved.version, saved.settings, True)


# ---- the check before printing --------------------------------------------------------------------------------------

def _check(deps, session: Session, data: dict) -> dict:
    invoice_id = data.get("invoiceId")
    if set(data) != {"invoiceId"} or not isinstance(invoice_id, str) or not 0 < len(invoice_id) <= MAX_INVOICE_ID \
            or invoice_id != invoice_id.strip() or not invoice_id.isprintable():
        raise _Refusal(400, "bad_request")
    if deps.invoices is None or deps.packs is None:
        raise _Refusal(503, "DTP-006")

    def work():
        invoice = deps.invoices(session, invoice_id)
        return None if invoice is None else print_gate.verdict(invoice, deps.packs)
    code = _ask(deps, session.tenant_id, work)
    if code is None:  # missing and not allowed answer alike
        raise _Refusal(403, "DTP-007")
    return {"invoiceId": invoice_id, "allowed": code in print_gate.PRINTABLE, "code": code}


# ---- audit ----------------------------------------------------------------------------------------------------------

def _iso(deps) -> str:
    return deps.now().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _event(deps, session: Session, kind: str, data: dict) -> dict:
    """Ids, versions, field names and checksums; never the footer text."""
    ctx = Context(tenant_id=session.tenant_id, actor_kind="user", actor_id=session.user_id,
                  service="operate.doctemplates", role_ids=tuple(sorted(session.role_ids)),
                  correlation_id=uuid.uuid4().hex)
    return build_event(ctx, kind, data, clock=deps.now)


def _note_refusal(deps, session: Session, name: str, reason: str) -> None:
    """The refusal stands whether or not its audit row can be written; a lost row is counted."""
    try:
        deps.store.record(session.tenant_id, _event(deps, session, "permission.denied", {
            "action": f"document_templates.{name}", "resource": "document_templates", "reason_code": reason}))
    except Exception:  # noqa: BLE001
        log.exception("document templates: audit write failed")
        deps.counter.incr(name, "audit_failed")
