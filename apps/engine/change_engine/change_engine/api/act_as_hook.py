"""ERP-025 slice 7b: the engine side of the customer document route (ADR-0145 1.5, 1.6, 1.7, 2.5).

`enforce_act_as` is a `before_request` hook for the one method path only. It runs the request checks, the proof
(`act_as.verify`), spends the nonce in the site's own database, checks the shadow user through the shared helper and
then sets that user. Every refusal is the route guard's bare 404, and every refusal after a valid internal token
raises the operations alert, as does the method reached without an accepted proof. No alert comes from a refusal
before this hook runs (the engine's request screen in `wsgi.py`, an unknown Host, maintenance mode, the earlier
`before_request` checks: the site rate limit, the route guard, the override screen) nor from a fault before the token
is decided, where a valid token is not known. The alert is an error-level line on the `act_as_alert` log channel
only: nothing reads that channel yet, and no delivery to a person is built. `render_document_pdf_as_member` answers
a receipt's or a statement's PDF or the contract's 200 refusal form (contracts/document-routes.md section 4). It
takes a render slot from `LEASE_STORE` (the Redis store of `render_leases`, ADR-0145 3.3: never more renders at once
than processors) first; the PDF is made in the spawned child of `print_formats.render_worker` (3.2). A statement is
`document_reader.read_member_statement` (at most 250 entries, counted before the report; both founders, card 32).
The route stays off: no gateway handler exists (7e) and no site holds an `act_as_keys` entry.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Mapping

from werkzeug.exceptions import NotFound
from werkzeug.wrappers import Response

from change_engine.api import act_as, render_leases
from change_engine.api.route_guard import METHOD_PREFIX, PREVIOUS_TOKEN_ENV, TOKEN_ENV, TOKEN_HEADER, decide

try:
    import frappe
except ImportError:  # offline tests hand in a stand-in
    frappe = None

PATH = METHOD_PREFIX + act_as.METHOD
NONCE_TABLE = "tabChange Engine Act As Nonce"
NONCE_KEEP_SECONDS = 3600  # the daily job deletes rows whose expires_at is more than one hour past (ADR-0145 1.6)
ALERT_LOGGER = "act_as_alert"
_ALERT_KEY = "act_as_alert:{reason}:{minute}"
_USER_KEY = "act_as_user"  # frappe.local attribute: the shadow user the hook set
_AUDIT_KEY = "act_as_audit_id"
# Hand-back codes after an accepted proof (contracts/document-routes.md section 4, "Refused after an accepted proof").
PASSED_ON = (
    "document_not_available", "document_request_invalid", "document_kind_unsupported", "statement_rows_may_be_hidden",
    "statement_too_long", "document_pdf_too_long", "statement_account_not_receivable", "statement_currency_unsupported",
    "statement_entries_on_other_account", "statement_finance_book_entry", "statement_opening_entry_in_period",
    "receipt_not_posted", "receipt_not_incoming", "receipt_payer_not_customer",
    "receipt_currency_conversion_unsupported", "receipt_currency_unsupported", "receipt_invalid",
    "receipt_deductions_unsupported", "receipt_taxes_unsupported", "receipt_difference_unsupported",
    "receipt_amounts_disagree", "receipt_amount_not_positive", "receipt_amount_off_grid",
    "receipt_site_today_required", "receipt_date_in_future", "unreviewed_arabic_label", "document_render_limit",
)
# Engine codes answered as `other` (section 3, row `500 other`); any code in neither list is `other` too.
AS_OTHER = (
    "document_engine_unavailable", "document_amount_inexact", "document_pdf_failed", "document_pdf_fetch_refused",
    "document_pdf_unavailable", "statement_balance_failed", "statement_report_failed", "statement_report_shape",
    "statement_invalid", "statement_amount_invalid", "statement_party_not_customer",
    "statement_document_type_unsupported", "statement_foreign_entry", "statement_cancelled_entry",
    "statement_mixed_currency", "statement_entry_outside_period", "statement_entries_out_of_order",
    "statement_total_disagrees", "statement_balance_disagrees", "statement_closing_balance_disagrees",
)

_clock = time.monotonic  # the render slot's age (tests hand in their own)
KILL_SECONDS = 5  # the parent's kill and reap of the render's process group after its wall limit, with room to spare
MAX_PDF_BYTES = 8 * 1024 * 1024  # the accepted form's body cap (section 4, P); a larger PDF is document_pdf_too_long
# The lease store of ADR-0145 3.3: `acquire(site)` gives a lease, or None over the cap; `release(lease)` gives it back.
# A lease must expire by itself: a killed worker or a hung request thread never calls `release`, so only the expiry
# frees its slot (`render_leases.LEASE_SECONDS`). None gives `other` to every request (kept as the fail-closed path).
LEASE_STORE: Any = render_leases.RedisLeases()
_BODY_KEYS = {"payment_receipt": ({"kind", "name"}, set()),
              "customer_statement": ({"kind", "customer", "from_date", "to_date"}, {"company"})}
# Our own record id for a statement's customer and company (ADR-0126 item 9, ADR-0145 2.2): the record event subject
# id of adapter/record_events.py, `rec_` and a ULID. A receipt's payment entry has none, so a receipt keeps its name.
_RECORD_ID = re.compile(r"rec_[0-9A-HJKMNP-TV-Z]{26}")


def _not_found() -> NotFound:
    return NotFound(response=Response("Not Found", status=404, mimetype="text/plain"))


def _cache() -> Any:
    cache = frappe.cache
    return cache if hasattr(cache, "incr") else cache()


def _send(reason: str, held_back: int = 0) -> None:
    record = {"alert": "act_as_refused", "reason": reason, "site": str(getattr(frappe.local, "site", ""))}
    if held_back:
        record["held_back"] = held_back
    frappe.logger(ALERT_LOGGER, allow_site=True).error(json.dumps(record, sort_keys=True))


def raise_alert(reason: str) -> None:
    """One alert per site, reason and minute; more are counted. A store fault sends every alert (ADR-0145 2.5)."""
    reason = reason if reason in act_as.REASONS else "error"
    try:
        cache = _cache()
        key = cache.make_key(_ALERT_KEY.format(reason=reason, minute=int(time.time()) // 60))
        count = int(cache.incr(key))
        cache.expire(key, 300)
    except Exception:
        count = 1
    if count <= 1:
        _send(reason)


def send_held_alerts() -> None:
    """Every minute (scheduler cron): send the count of alerts held back in the minutes that ended."""
    cache = _cache()
    minute = int(time.time()) // 60
    for reason in act_as.REASONS:
        for past in (minute - 1, minute - 2, minute - 3, minute - 4):
            key = cache.make_key(_ALERT_KEY.format(reason=reason, minute=past))
            count = cache.get(key)
            cache.delete(key)
            if count is not None and int(count) > 1:
                _send(reason, held_back=int(count) - 1)


def delete_spent_nonces() -> None:
    """Daily: drop rows past expiry by more than an hour, on the earlier of the two clocks (a forward jump keeps rows)."""
    frappe.db.sql(f"DELETE FROM `{NONCE_TABLE}` WHERE expires_at < LEAST(%(now)s, UNIX_TIMESTAMP()) - %(keep)s",
                  {"now": int(time.time()), "keep": NONCE_KEEP_SECONDS})
    frappe.db.commit()


def _request_checks(request: Any) -> bytes:
    if frappe.session.user != "Guest" or request.headers.get("Authorization") is not None:
        raise act_as.Refused("request")  # auth runs after this hook (app.py): a credential would switch the user
    if "Cookie" in request.headers or "X-Frappe-Site-Name" in request.headers:
        raise act_as.Refused("request")
    if request.method != "POST" or request.headers.get("Content-Type") != "application/json":
        raise act_as.Refused("request")
    if request.query_string:
        raise act_as.Refused("request")
    length = request.headers.get("Content-Length")
    if length is None or not length.isdigit() or int(length) > act_as.MAX_BODY:
        raise act_as.Refused("request")
    body = request.get_data(cache=True)
    if len(body) != int(length):
        raise act_as.Refused("request")
    return body


def _is_replay(exc: Exception) -> bool:
    """True only when the database says the key is taken (MariaDB 1062); any doubt is a store fault. Either refuses."""
    try:
        return bool(frappe.db.is_duplicate_entry(exc))
    except Exception:
        return False


def _spend(nonce: str, expires_at: int) -> None:
    """ADR-0145 1.6: insert and commit in its own transaction, before set_user and any read.

    The alert's reason tells a replay (`nonce`) from a store that cannot take the row (`nonce_store`: read-only or
    maintenance mode, a missing table, any other database fault); the answer is the same 404 for both.
    """
    conf = frappe.local.conf or {}
    if frappe.flags.read_only or conf.get("maintenance_mode") or conf.get("read_only"):
        raise act_as.Refused("nonce_store")
    try:
        frappe.db.rollback()
        frappe.db.sql(f"INSERT INTO `{NONCE_TABLE}` (nonce, expires_at) VALUES (%s, %s)", (nonce, expires_at))
        frappe.db.commit()
    except Exception as exc:
        reason = "nonce" if _is_replay(exc) else "nonce_store"
        try:
            frappe.db.rollback()
        except Exception:
            pass
        raise act_as.Refused(reason) from None


def _site_keys(now: int) -> dict[str, bytes]:
    """The site's keys; refused when the file every site of the bench shares holds `act_as_keys` (#1157 L7).

    The engine merges that shared file into each site's configuration, so a key there would verify on every site,
    against ADR-0145 1.3 (a key for site X never verifies on site Y). It is refused even when the site has its own
    entry. The engine reads a damaged shared file as empty, as it does for the merged configuration; a fault it
    raises is an `error` refusal.
    """
    shared: Mapping[str, Any] = frappe.get_common_site_config() or {}
    if act_as.CONF_KEY in shared:
        raise act_as.Refused("key_config")
    return act_as.load_keys(frappe.local.conf or {}, now)


def _shadow_user(member_ref: str) -> str:
    from change_engine.adapter.frappe_backend import enabled_shadow_user

    user = enabled_shadow_user(frappe.db, member_ref)
    if user is None or user in ("Administrator", "Guest"):
        raise act_as.Refused("shadow_user")
    return user


def _accept(request: Any) -> tuple[str, str]:
    body = _request_checks(request)
    from change_engine.adapter.record_events import _site_tenant

    now = int(time.time())
    try:
        tenant = _site_tenant(frappe)
    except Exception:
        raise act_as.Refused("tenant") from None
    proof = act_as.verify(request.headers.getlist(act_as.HEADER), site=str(frappe.local.site), tenant=tenant,
                          body=body, keys=lambda: _site_keys(now), now=now)
    _spend(proof.nonce, proof.expires_at)
    return _shadow_user(proof.member_ref), proof.audit_id


def enforce_act_as() -> None:
    """Before dispatch, for this one method path only (ADR-0145 1.5). Registered after the route guard."""
    try:
        request = frappe.local.request
        if request.path != PATH:
            return
        token = decide(request.method, request.path, request.headers.get(TOKEN_HEADER), os.environ.get(TOKEN_ENV),
                       previous_token=os.environ.get(PREVIOUS_TOKEN_ENV))
    except Exception:
        raise _not_found() from None
    if not token.allowed:  # the route guard's own refusal: logged there, no alert (ADR-0145 2.5)
        raise _not_found()
    try:
        user, audit_id = _accept(request)
        setattr(frappe.local, _USER_KEY, user)
        setattr(frappe.local, _AUDIT_KEY, audit_id)
        frappe.set_user(user)
    except Exception as exc:
        for key in (_USER_KEY, _AUDIT_KEY):
            setattr(frappe.local, key, None)
        try:  # an alert fault never changes the answer
            raise_alert(exc.reason if isinstance(exc, act_as.Refused) else "error")
        except Exception:
            pass
        raise _not_found() from None


def answer_code(exc: BaseException) -> str:
    """The code handed back for a reader exception: listed codes of the four readers pass, everything else `other`."""
    from change_engine.print_formats.customer_statement import StatementRefused
    from change_engine.print_formats.document_labels import UnreviewedArabicLabelError
    from change_engine.print_formats.document_reader import DocumentReadRefused
    from change_engine.print_formats.payment_receipt import PaymentReceiptRefused

    code = getattr(exc, "code", None)
    readers = (DocumentReadRefused, PaymentReceiptRefused, StatementRefused, UnreviewedArabicLabelError)
    return code if isinstance(exc, readers) and type(code) is str and code in PASSED_ON else "other"


def outcome_code(exc: BaseException) -> str:
    """The original code for the internal log: a listed code of either row, else `other` (never exception text).

    `document_pdf_unavailable` carries the render worker's word for why (`render_worker.UNAVAILABLE`: the lock step
    that failed, or no PDF library) as `document_pdf_unavailable:<word>`, still one code from a closed list (#1183 L5).
    """
    from change_engine.print_formats.render_worker import UNAVAILABLE

    code = getattr(exc, "code", None)
    if type(code) is not str or code not in PASSED_ON + AS_OTHER:
        return "other"
    lock = getattr(exc, "lock", None)
    if code == "document_pdf_unavailable" and type(lock) is str and lock in UNAVAILABLE:
        return f"{code}:{lock}"
    return code


class _ReleaseFault(RuntimeError):
    """`release` failed after the reader had refused: the answer is `other`, the log keeps the reader's code."""

    def __init__(self, first: BaseException) -> None:
        super().__init__("release failed")
        self.code, self.lock = getattr(first, "code", None), getattr(first, "lock", None)


def _record_name(entity: str, record_id: Any) -> str:
    """The engine name of our live record id, else the one `document_not_available` (missing, retired or malformed).

    The id table maps an id to a name only; the reader then loads and checks the record as the session user. A
    retired id (a deleted or merged record, whose old name another record may hold now) is not live, so it is refused.
    """
    from change_engine.adapter.record_events import SUBJECT_TABLE
    from change_engine.print_formats.document_reader import DocumentReadRefused

    hidden = DocumentReadRefused("document_not_available", "the document is not available")
    if type(record_id) is not str or not _RECORD_ID.fullmatch(record_id):
        raise hidden
    try:
        rows = frappe.db.sql(f"SELECT record_name FROM `{SUBJECT_TABLE}` WHERE subject_id = %s AND entity = %s "
                             "AND live = 1", (record_id, entity))
    except Exception:
        raise DocumentReadRefused("document_engine_unavailable", "the record id lookup did not run") from None
    if not rows or len(rows) != 1 or type(rows[0][0]) is not str or not rows[0][0]:
        raise hidden
    return rows[0][0]


def member_statement_request(data: Mapping[str, Any]) -> dict[str, str]:
    """The reader's statement request (`document_reader.read_member_statement`) from the method's parsed body: the
    customer's and the named company's record ids mapped to engine names, the dates unchanged, no account (the reader
    picks it). The dates are checked first, so a bad date answers the same for a live id and a missing one."""
    from change_engine.print_formats.document_reader import _period

    _period({"from_date": data["from_date"], "to_date": data["to_date"]})
    ask = {"customer": _record_name("customer", data["customer"]),
           "from_date": data["from_date"], "to_date": data["to_date"]}
    if "company" in data:
        ask["company"] = _record_name("company", data["company"])
    return ask


def _read_page(data: Mapping[str, Any]) -> tuple[str, int]:
    """The document page and its entry count as the session user (a receipt has none)."""
    from change_engine.print_formats.document_reader import read_member_statement, render_document_for_user

    if data["kind"] == "payment_receipt":
        return render_document_for_user("payment_receipt", {"name": data["name"]}), 0
    return read_member_statement(member_statement_request(data))


def _read_document(body: bytes, site: str) -> tuple[bytes, int, int]:
    """A document's PDF, entry count and page count as the session user, in the order of ADR-0145 3.1; any refusal
    raises."""
    from change_engine.print_formats.document_reader import DocumentReadRefused, render_document_pdf_pages
    from change_engine.print_formats.document_text import DocumentTextError, clean_text
    from change_engine.print_formats.render_worker import WALL_SECONDS

    store = LEASE_STORE
    if store is None:  # no render slot can be taken before 7c's store exists (ADR-0145 3.3): `other`
        raise LookupError("no lease store")
    try:  # the method's own parse of the digest-checked body: exactly the keys of its kind, each value unchanged text
        data = act_as.body_object(body)
        required, optional = _BODY_KEYS[data.get("kind")]
        valid = required <= set(data) <= required | optional and all(
            clean_text("value", value) == value for value in data.values())  # a value that is not text raises
    except (act_as.Refused, KeyError, TypeError, DocumentTextError):
        valid = False
    if not valid:
        raise DocumentReadRefused("document_request_invalid", "the request is not in its form")
    # The slot is taken before the read, and the read has no time limit of its own (a statement's report reads the
    # whole history before from_date). A lease frees itself after `LEASE_SECONDS`, so a render may start only while
    # its lease outlasts the render's wall limit and the kill: else another render could take the slot while this one
    # runs, more renders at once than processors. Measured from before `acquire`, so never shorter than the lease's
    # own age on the store's clock.
    started = _clock()
    lease = store.acquire(site)  # a store fault is `other`
    if lease is None:
        raise DocumentReadRefused("document_render_limit", "no render slot is free")
    first = None
    try:
        page, entries = _read_page(data)
        if _clock() - started > render_leases.LEASE_SECONDS - WALL_SECONDS - KILL_SECONDS:
            raise DocumentReadRefused("document_render_limit", "the read left too little of the render slot")
        pdf, pages = render_document_pdf_pages(page)
    except BaseException as exc:
        first = exc
        raise
    finally:
        try:
            store.release(lease)  # exactly once; a fault here is `other`, even after a PDF
        except Exception as fault:
            if first is None:
                raise
            raise _ReleaseFault(first) from fault  # answered `other`, logged with the first code
    if len(pdf) > MAX_PDF_BYTES:
        raise DocumentReadRefused("document_pdf_too_long", "the PDF is too large")
    return pdf, entries, pages


def document(pdf: bytes, entries: int, pages: int) -> Response:
    """The accepted form: the PDF bytes with exactly their Content-Length and the two counts (section 4)."""
    return Response(pdf, status=200, headers=[("Content-Type", "application/pdf"), ("Content-Length", str(len(pdf))),
                                              ("X-Document-Entries", str(entries)), ("X-Document-Pages", str(pages))])


def refusal(code: str) -> Response:
    """The 200 refusal form: exactly `{"code": "<code>"}` and its Content-Length, no X-Document-* header."""
    body = json.dumps({"code": code if code in PASSED_ON else "other"}).encode("ascii")
    return Response(body, status=200, headers=[("Content-Type", "application/json"),
                                               ("Content-Length", str(len(body)))])


def render_document_pdf_as_member() -> Response:
    """The engine method (ADR-0145 1.7). Takes no arguments; never `allow_guest`."""
    expected = getattr(frappe.local, _USER_KEY, None)
    if not expected:  # no accepted proof in this request, though the route guard let it through: a wiring fault
        try:
            raise_alert("request")
        except Exception:
            pass
        raise _not_found()
    if frappe.session.user != expected:  # switched after the hook: a valid token came with this request
        try:
            raise_alert("switched_user")
        except Exception:
            pass
        raise _not_found()
    audit_id = getattr(frappe.local, _AUDIT_KEY, None)
    pdf = entries = pages = None
    try:
        try:
            pdf, entries, pages = _read_document(frappe.local.request.get_data(cache=True), str(frappe.local.site))
            code = outcome = "pdf"
        except Exception as exc:  # every exception is a listed code or `other`; the PDF is never half sent
            code, outcome = answer_code(exc), outcome_code(exc)
    finally:
        setattr(frappe.local, _USER_KEY, None)
        setattr(frappe.local, _AUDIT_KEY, None)
        try:
            frappe.db.rollback()
        finally:
            frappe.set_user("Guest")  # if this raises, the request ends in an error with no document bytes
    try:  # the method, the outcome code and the accepted proof's audit_id only (ADR-0145 2.6)
        log = frappe.logger("act_as", allow_site=True)
        log.setLevel(logging.INFO)  # the engine's default level outside dev is ERROR, which would drop the line
        log.info(json.dumps({"method": act_as.METHOD, "outcome": outcome, "audit_id": audit_id}))
    except Exception:
        pass
    return refusal(code) if pdf is None else document(pdf, entries, pages)  # a receipt has no entries
