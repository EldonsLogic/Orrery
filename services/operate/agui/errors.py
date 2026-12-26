"""Error firewall (ADR-0044 item 6, ADR-0036): every failure becomes a catalog or generic error before RunError.

Customer text comes only from the bilingual catalog or an i18n key. Raw exception text, class names,
tracebacks and paths never leave; the caller logs them internally against a correlation id."""
from __future__ import annotations

import logging
import uuid

from toolapi.errors import build_error, internal_error, load_catalog, render_message

log = logging.getLogger("agui")
_CATALOG = None


class DomainFailure(Exception):
    """A failure already expressed as a catalog code plus params (ADR-0036)."""

    def __init__(self, code: str, params: dict | None = None):
        super().__init__(code)
        self.code, self.params = code, params or {}


# code -> (retryable, en, ar): why a run stopped, when that is neither a failure nor a used-up budget (Q-233, OPR-045).
# The chat's own table takes these rows over, and web/app/messages holds the same text. Arabic is UNREVIEWED (ADR-0033).
STOPS = {
    "ai_charge_unconfirmed": (
        True,
        "The assistant is paused while we check the cost of an AI request. This does not mean that your AI budget is "
        "used up. The check usually finishes by itself: try again in a few minutes. If the assistant had already "
        "started on your request, look first at what is already done. If it stays paused, contact support.",
        "توقف المساعد مؤقتاً لأننا نتحقق من تكلفة أحد طلبات الذكاء الاصطناعي. هذا لا يعني أن ميزانية الذكاء الاصطناعي"
        " لديك قد نفدت. ينتهي التحقق عادةً من تلقاء نفسه: حاول مرة أخرى بعد دقائق. إذا كان المساعد قد بدأ العمل على "
        "طلبك، فراجع أولاً ما تم إنجازه. إذا استمر التوقف، فتواصل مع الدعم."),
}


class RunStopped(Exception):
    """The runtime ended a run with a code from `STOPS`; an unknown code becomes `internal_error`."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class AuthFailure(Exception):
    """Authentication or tenant failure; `status` is 401 or 403. Carries no detail by design."""

    def __init__(self, status: int = 401):
        super().__init__("auth")
        self.status = status


class InputRejected(Exception):
    """The request body is invalid or too large; `status` is 400 or 413."""

    def __init__(self, status: int = 400):
        super().__init__("input")
        self.status = status


def catalog() -> dict:
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = load_catalog()
    return _CATALOG


def to_error(exc: BaseException, locale: str = "en", correlation_id: str | None = None) -> dict:
    """Return {"code", "message", "message_key", "correlation_id"?} safe for the wire."""
    cid = correlation_id or uuid.uuid4().hex
    if isinstance(exc, AuthFailure):
        return {"code": "permission_denied", "message": "errors.permission_denied",
                "message_key": "errors.permission_denied"}
    if isinstance(exc, InputRejected):
        return {"code": "invalid_arguments", "message": "errors.invalid_arguments",
                "message_key": "errors.invalid_arguments"}
    if isinstance(exc, RunStopped) and exc.code in STOPS:
        return {"code": exc.code, "message": STOPS[exc.code][2 if locale == "ar" else 1],
                "message_key": f"errors.{exc.code}"}
    if isinstance(exc, DomainFailure):
        err = build_error(exc.code, exc.params, catalog(), cid)
        domain = err.get("domain")
        if domain:
            text = render_message(err, locale, catalog())
            if text:
                return {"code": domain["code"], "message": text, "message_key": err["message_key"]}
    log.error("agui internal failure correlation_id=%s type=%s", cid, type(exc).__name__, exc_info=exc)
    err = internal_error(cid)
    return {"code": "internal_error", "message": err["message_key"], "message_key": err["message_key"],
            "correlation_id": cid}
