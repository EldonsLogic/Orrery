"""One signed call of the public pages in, one answer out (WEB-061; wire rules in web/public/README.md).

The caller (`route.py`) has already checked the signature and the time. Then: the request id (once), the shape of the
fields, the link. A field that does not belong is refused, a company field included: the company comes from the stored
link and nowhere else. `unknown` means that the store looked and refuses the link; why stays in the audit row.

These go to a person, each naming the ref. The first three come from a signed link that cannot be ours: a link key or the
gateway secret has leaked, or whoever signs links does not use what the store gave.
- `public_links_number_not_issued`: a number the store never issued with that ref, also when the link has ended.
- `public_links_ref_not_issued`: a ref the store never made, also when its document is only looked at.
- `public_links_other_kind`: a ref of a link of another kind.
- `public_links_unsubscribe_unknown`: the visitor saw "done" and no opt-out was stored.
- `public_links_payments_mismatch`: the payments service answered for another company, invoice or checkout.
- `public_links_checkout_stuck`: the payments service failed for the same checkout twice in a row, or a new checkout could
  not be paid either. Someone has to look at the invoice there. If the service was down and the checkout is fine, it
  stays; if payers cannot pay with it, for example because the amount changed, end it there, and the next click opens a
  new one. Raised once per checkout, and once more for each day on which it still fails, until it has worked again.
A real link of a contact or company that was removed gets `unknown` and a log line, and no alert. The others are raised
at every such call; whatever brings them to a person puts those with the same name and ref together.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import re
import threading
import time
from typing import Any, Callable, Mapping, NoReturn

from .ports import Checkout, Payments
from .store import PostgresLinkStore, PublicLinksUnavailable

_log = logging.getLogger(__name__)


class RequestRefused(Exception):
    """The call itself is wrong: a request id seen before, an unknown operation, a missing, extra or bad field."""


def log_alert(event: str, ref: str) -> None:
    _log.error("%s ref=%s", event, ref)


def _match(pattern: str) -> Callable[[Any], bool]:
    regex = re.compile(pattern)
    return lambda v: isinstance(v, str) and regex.fullmatch(v) is not None


_NOT_SHOWN = re.compile("[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ufffd\ud800-\udfff]")


def _text(v: Any, most: int) -> bool:
    """A title or version as `publish_document` takes it: 1 to `most` UTF-16 units and no character it refuses."""
    return isinstance(v, str) and _NOT_SHOWN.search(v) is None and 0 < len(v.encode("utf-16-le")) // 2 <= most


def _instant(v: Any) -> bool:
    if not _match(r"[0-9]{4}(-[0-9]{2}){2}T[0-9]{2}(:[0-9]{2}){2}\.[0-9]{3}Z")(v):
        return False
    try:
        return datetime.fromisoformat(v) is not None
    except ValueError:  # a day or an hour that does not exist
        return False


_REF, _NONCE = _match(r"[A-Za-z0-9_-]{8,64}"), _match(r"[A-Za-z0-9_-]{12}")
_KEY_ID, _REQUEST_ID = _match(r"[A-Za-z0-9_-]{1,16}"), _match(r"[A-Za-z0-9_-]{22}")
_FIELDS: Mapping[str, Mapping[str, Callable[[Any], bool]]] = {
    "pay-start": {"ref": _REF, "nonce": _NONCE},
    "unsubscribe": {"ref": _REF, "nonce": _NONCE},
    "accept-document": {"ref": _REF},
    "accept": {"ref": _REF, "nonce": _NONCE, "at": _instant, "doc_version": lambda v: _text(v, 128),
               "locale": lambda v: v in ("ar", "en"), "link_kid": lambda v: v is None or _KEY_ID(v)},
    "storefront": {"slug": _match(r"[a-z0-9-]{1,48}")},
}
OPERATIONS = tuple(_FIELDS)
_ALERTS = {"not_issued": "public_links_number_not_issued", "no_link": "public_links_ref_not_issued",
           "other_kind": "public_links_other_kind"}
_REFUSED = ("unknown", "removed", *_ALERTS)
_MISMATCH, _STUCK = "public_links_payments_mismatch", "public_links_checkout_stuck"
_STATUSES = {"pay-start": ("ok", "used", "pending", "unknown"), "unsubscribe": ("ok", "used", "unknown"),
             "accept-document": ("ok", "unknown"), "accept": ("ok", "used", "unknown", "stale"),
             "storefront": ("ok", "unknown")}


class PublicLinks:
    """`alert(event, ref)` must reach a person and return at once. `budget_s` is below the five seconds after which the
    page gives up. `most_waiting` calls may wait for the payments service at once and the next one is a fault right
    away; keep it below the number of calls one process serves, so a slow payments service cannot stop an opt-out."""

    def __init__(self, store: PostgresLinkStore, payments: Payments, *, alert: Callable[[str, str], None] = log_alert,
                 budget_s: float = 4.5, most_waiting: int = 8, clock: Callable[[], float] = time.monotonic) -> None:
        self._store, self._payments, self._alert = store, payments, alert
        self._budget_s, self._clock, self._waiting = budget_s, clock, threading.BoundedSemaphore(most_waiting)

    def call(self, operation: str, fields: Any, *, request_id: str, key_id: str) -> dict[str, str]:
        """The answer without its `request_id`. Raises `RequestRefused`, or `PublicLinksUnavailable` for a fault."""
        end = self._clock() + self._budget_s
        if not (_REQUEST_ID(request_id) and _KEY_ID(key_id)):
            raise RequestRefused("bad request id or key id")
        claimed = self._store.claim_request(request_id, key_id)
        if claimed is not True:
            if claimed is False:
                raise RequestRefused("request id seen before")
            raise PublicLinksUnavailable("the store gave an answer that makes no sense")
        rules = _FIELDS.get(operation) if isinstance(operation, str) else None
        if (rules is None or not isinstance(fields, Mapping) or set(fields) != set(rules)
                or not all(valid(fields[name]) for name, valid in rules.items())):
            self._store.note_refusal(request_id, operation if rules else "other", "bad_request")
            raise RequestRefused("bad operation or fields")
        if operation == "pay-start":
            answer = self._pay_start(request_id, fields["ref"], fields["nonce"], end)
        elif operation == "unsubscribe":
            answer = {"status": self._store.unsubscribe(request_id, fields["ref"], fields["nonce"])}
        elif operation == "accept-document":
            row = self._store.accept_document(request_id, fields["ref"])
            answer = {"status": row["status"]}
            if row["status"] == "ok":
                if not (_text(row["title"], 300) and _text(row["version"], 128)):
                    raise PublicLinksUnavailable("the store gave an answer that makes no sense")
                answer |= {"title": row["title"], "version": row["version"]}
        elif operation == "accept":
            answer = {"status": self._store.accept(
                request_id, fields["ref"], fields["nonce"], page_at=datetime.fromisoformat(fields["at"]),
                version=fields["doc_version"], locale=fields["locale"], link_kid=fields["link_kid"])}
        else:
            answer = {"status": self._store.storefront(request_id, fields["slug"])}
            if answer["status"] == "ok":
                answer["slug"] = fields["slug"]
        status, events = answer["status"], []
        if status in _REFUSED and ("nonce" if status == "not_issued" else "ref") in fields:
            answer["status"] = "unknown"
            if status in _ALERTS:
                events.append(_ALERTS[status])
            if status == "removed":
                _log.info("public link was removed: operation=%s ref=%s", operation, fields["ref"])
            elif operation == "unsubscribe":
                events.append("public_links_unsubscribe_unknown")
        if answer["status"] not in _STATUSES[operation]:
            raise PublicLinksUnavailable("the store gave an answer that makes no sense")
        self._raise_alerts(fields.get("ref"), *events)
        return answer

    def _pay_start(self, request_id: str, ref: str, nonce: str, end: float) -> dict[str, str]:
        for _ in range(2):  # twice when the first checkout turns out to have expired or ended
            begun = self._store.pay_begin(request_id, ref, nonce)
            if begun["status"] in _REFUSED:
                return {"status": begun["status"]}
            left = end - self._clock() - self._store.timeout_s  # what the last store call may take is kept back
            if begun["status"] != "begun" or left <= 0:
                raise PublicLinksUnavailable("no time left to ask for a checkout")
            tenant_id, invoice_id, key = begun["tenant_id"], begun["invoice_id"], str(begun["idempotency_key"])
            if not self._waiting.acquire(blocking=False):  # not asked, so this says nothing about the checkout
                _log.warning("payments service not asked: too many calls wait for it")
                self._no_payment(request_id, ref, "payments_unavailable")
            got = None
            try:  # no transaction is open here
                got = self._payments.checkout(tenant_id=tenant_id, invoice_id=invoice_id, idempotency_key=key,
                                              timeout_s=left)
            except Exception as exc:
                _log.warning("payments service failed: %s", type(exc).__name__)
            finally:
                self._waiting.release()
            # Whom the answer is for comes first: a late one for another company is still one.
            if got is not None and (not isinstance(got, Checkout)
                                    or (got.tenant_id, got.invoice_id) != (tenant_id, invoice_id)):
                self._no_payment(request_id, ref, "payments_other_answer", _MISMATCH)
            if got is None or self._clock() > end - self._store.timeout_s:
                self._checkout_failed(request_id, ref, key, "payments_unavailable")
            if not _well_formed(got):
                self._checkout_failed(request_id, ref, key, "payments_bad_answer")
            status = self._store.pay_finish(request_id, ref, nonce, key, got.state, got.checkout_id,
                                            got.expires_at)
            if status == "mismatch":
                self._no_payment(request_id, ref, "payments_other_answer", _MISMATCH)
            if status == "ok" and got.state == "open":
                return {"status": "ok", "redirect_url": got.redirect_url}
            if status in ("used", "pending", *_REFUSED):
                return {"status": status}
            if status != "expired":
                raise PublicLinksUnavailable("the store gave an answer that makes no sense")
        self._raise_alerts(ref, _STUCK)
        raise PublicLinksUnavailable("no checkout that can still be paid")

    def _no_payment(self, request_id: str, ref: str, reason: str, *events: str) -> NoReturn:
        try:
            self._store.note_refusal(request_id, "pay-start", reason, ref)
        finally:  # also when the store is down
            self._raise_alerts(ref, *events)
        raise PublicLinksUnavailable(reason)

    def _checkout_failed(self, request_id: str, ref: str, key: str, reason: str) -> NoReturn:
        if self._store.pay_failed(request_id, ref, key, reason) is True:
            self._raise_alerts(ref, _STUCK)
            self._store.pay_told(request_id, ref, key)
        raise PublicLinksUnavailable(reason)

    def _raise_alerts(self, ref: str, *events: str) -> None:
        failed = False
        for event in events:
            try:
                self._alert(event, ref)
            except Exception as exc:
                failed = True
                _log.error("alert not raised: %s error=%s", event, type(exc).__name__)
        if failed:
            raise PublicLinksUnavailable("an alert could not be raised")


# A checkout lives 24 hours at most (contracts/connector-payments.md section 3.1), and the clocks may be 5 minutes apart.
_MOST_LIFE = timedelta(hours=24, minutes=5)


def _well_formed(got: Checkout) -> bool:
    if got.state in ("paid", "pending", "ended"):
        return True
    return (got.state == "open" and _match(r"[!-~]{1,128}")(got.checkout_id)
            and _match(r"https://[!-~]{1,2040}")(got.redirect_url)
            and isinstance(got.expires_at, datetime) and got.expires_at.tzinfo is not None
            and got.expires_at <= datetime.now(timezone.utc) + _MOST_LIFE)
