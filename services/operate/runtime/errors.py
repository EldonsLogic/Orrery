"""Error firewall (ADR-0036, ADR-0044 item 6). Tool and model failures become a small closed set of codes.

A tool error keeps its code only when it is a Tool API class code or an ADR-0036 catalog id; anything else becomes
`internal_error`. Free-text fields (`details`, messages, exception text) are dropped: they may name the engine."""
from __future__ import annotations

import logging
import uuid

from reports.errors import CODES as REPORT_CODES, catalog_id
from toolapi.errors import CLASSES, build_error, load_catalog

log = logging.getLogger("agent_runtime")
# contracts/tool-api.md section 7. `approval_required` is a status here, not a failure.
TOOL_API_CODES = frozenset({"invalid_arguments", "unknown_tool", "permission_denied", "approval_required",
                            "guard_failed", "not_found", "conflict", "idempotency_conflict", "rate_limited",
                            "budget_exceeded", "engine_error", "internal_error"})
RETRYABLE = frozenset({"invalid_arguments", "conflict", "rate_limited"})
RUN_CODES = frozenset({"budget_exceeded", "permission_denied", "invalid_arguments", "internal_error", "cancelled",
                       "needs_approval", "propose_unavailable", "ai_unavailable_market"})
# A foreign record in the company's data is ours to find (it is logged): the person who asked is not told of it.
_UNTOLD = ("metric_tenant_mismatch",)
REPORT_IDS = {catalog_id(c): c for c in REPORT_CODES}  # catalog id -> RPT code
_CATALOG = None


def _catalog() -> dict:
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = load_catalog()
    return _CATALOG


def map_tool_error(error) -> dict:
    """Return {"code", "message_key", "retryable", "params"?} safe for the model and the trace."""
    code = error.get("code") if isinstance(error, dict) else None
    if _is_report_error(error):  # before the class codes: a report's `retryable` is the catalog's, not the class's
        err = map_report_error(error)
        return {**err, **_said(err)}
    if isinstance(code, str) and code in TOOL_API_CODES:
        return {"code": code, "message_key": f"errors.{code}", "retryable": code in RETRYABLE, **_said(error)}
    if isinstance(code, str):
        built = build_error(code, error.get("params") if isinstance(error, dict) else None, _catalog(),
                            uuid.uuid4().hex)
        dom = built.get("domain")
        if dom:  # catalog id with valid typed params
            return {"code": dom["code"], "message_key": f"errors.domain.{dom['code']}",
                    "retryable": bool(built.get("retryable")), "params": dom.get("params", {})}
    return {"code": "internal_error", "message_key": "errors.internal_error", "retryable": False}


def _said(error: dict) -> dict:
    """The catalog's own sentence for a refusal, in Arabic and English, for the person who asked. Only for an entry
    without parameters (so no record value travels in it) whose class is the error's; anything else says nothing."""
    domain = error.get("domain")
    if not isinstance(domain, dict) or domain.get("code") in _UNTOLD:
        return {}
    entry = next((e for e in _catalog().get("entries", []) if e.get("id") == domain.get("code")), {})
    if entry.get("class") != error.get("code") or entry.get("params") != {} or not both_languages(entry.get("messages")):
        return {}
    return {"said": dict(entry["messages"])}


def both_languages(v) -> bool:
    """`{"ar", "en"}` with a text in each: the one shape of `said` that goes on the chat stream."""
    return isinstance(v, dict) and set(v) == {"ar", "en"} and all(isinstance(x, str) and 0 < len(x) <= 2000 for x in v.values())


def _is_report_error(error) -> bool:
    if not isinstance(error, dict):
        return False
    domain = error.get("domain")
    refs = (error.get("code"), domain.get("code") if isinstance(domain, dict) else None)
    return any(isinstance(r, str) and r.startswith(("RPT-", "report_")) for r in refs)


def map_report_error(error: dict) -> dict:
    """A report refusal (OPR-008) as an `RPT-` code, its catalog id, or a contract error object with a `domain` block.

    Class and `retryable` come from the catalog only, never from the port. The result carries the class as `code` (so
    the loop acts on it, e.g. counts a refusal), the catalog `message_key` and `domain` block (what the caller is
    told) and the logged correlation id. An unknown code, a missing or malformed entry, or an error object that
    disagrees with the catalog fails closed as `internal_error`."""
    cid = uuid.uuid4().hex
    code, domain = error.get("code"), error.get("domain")
    if domain is None:
        ref = catalog_id(code) or code
    elif isinstance(domain, dict) and domain.get("params") == {}:
        ref = domain.get("code")
    else:
        ref = None
    rpt = REPORT_IDS.get(ref) if isinstance(ref, str) else None
    entry = next((e for e in _catalog().get("entries", []) if e.get("id") == ref), {}) if rpt else {}
    cls, retryable = entry.get("class"), entry.get("retryable")
    if cls not in CLASSES or not isinstance(retryable, bool) or (domain is not None and code != cls):
        # the received value is not logged: it is untrusted and may carry data
        log.error("agent runtime unrecognised report error correlation_id=%s", cid)
        return {"code": "internal_error", "message_key": "errors.internal_error", "retryable": False,
                "correlation_id": cid}
    log.log(logging.ERROR if cls == "engine_error" else logging.INFO,
            "agent runtime report error code=%s id=%s class=%s retryable=%s correlation_id=%s",
            rpt, ref, cls, str(retryable).lower(), cid)
    return {"code": cls, "message_key": f"errors.domain.{ref}", "retryable": retryable,
            "domain": {"code": ref, "params": {}}, "correlation_id": cid}


def firewall_exception(exc: BaseException) -> dict:
    """An exception from a port: log the type and a correlation id, return only `internal_error`."""
    cid = uuid.uuid4().hex
    log.error("agent runtime port failure correlation_id=%s type=%s", cid, type(exc).__name__)
    return {"code": "internal_error", "message_key": "errors.internal_error", "retryable": False,
            "correlation_id": cid}
