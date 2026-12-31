"""Read a printable document as the asking user and render it, as HTML or PDF (ERP-025 slice 6).

One shared reader for the payment receipt and the customer statement. Nothing else reaches the
two renderers from engine records yet: the tax invoice prints only through its installed print
format (closed to customers by the route guard and the gateway), and the quote, purchase order and
delivery note have no reader at all.

Rules, each tested in ``test_erp_025_document_reader``:
- The user is the engine session's user only. The request names the record and nothing else: an
  extra key (a user, a role, a filter) is refused with ``document_request_invalid``. A company in
  the request is only compared with the record's own company, never used.
- Every record is loaded and then checked with the engine's own permission check for the session
  user, before anything else is looked at. A record that does not exist, that the user may not
  read (or print), or that belongs to another company than the one asked for gives one answer:
  ``document_not_available``, with one fixed reason. Status (draft, cancelled) and kind are
  checked after that, by the renderer, with its own stable codes.
- Company and customer cards come from the record itself: the receipt's ``company`` and ``party``;
  for the statement, the receivable account's ``company`` and the customer record. After the
  lookup the records' own names are used, never the typed text. The report, its rows and the
  balance are tied to that same company, customer and account. Fields the user may not read
  (field-level permissions) are removed from every record before it is used.
- Messages the engine queued while a record was looked up (a "not found" says whether it
  exists) are cleared before the answer leaves, refused or not.
- Statement figures come from the engine's records: its General Ledger report (never the
  "Consolidated" view) run with our filters only, and, for the end date, the database's own sum
  of the ledger entries, read with the framework's list call as the session user
  (``_ledger_balance``). Company, currency and the cancel flag of each entry come from the
  ledger entry itself, read with the user's rights. Only framework code is called: the report
  runs through ``frappe.desk.query_report.run`` by its name, and no ``erpnext`` or ``hrms`` code
  is imported, loaded or called here (ADR-0080 point 2: imports of ``erpnext`` or ``hrms`` "are
  allowed only in tests and proofs"; engine source lines are cited in docstrings only).
  The last line is that sum, printed only when it equals the engine's closing row. The report's
  entries are put in date order (it groups them by document number, so with the immutable ledger
  a reversal booked today would sit beside its original). More report entries than
  ``MAX_ENTRIES`` are refused right after the report (``statement_too_long``).
  Engine floats become exact decimals on the currency grid; a value that would move by more than
  a hundredth of the smallest unit is refused (``document_amount_inexact``), never rounded away.
- Branding is neutral (``branding=None``): no per-company branding source exists in the engine
  yet, so nothing here can print another company's. The renderers' text rule
  (``document_text.clean_text``) applies to every record string; nothing is marked safe for HTML.
- The PDF comes from WeasyPrint, already in the engine image, run in a spawned, locked-down child
  process (``render_worker``, ADR-0145 3.2; never in the web worker): no script, A4 from the page
  rule, and a fetcher that allows ``data:`` URLs only and stops the render on any other URL (no
  file, no network). It does not need the Chromium in the image. Its producer name is left out of
  the file, and a page longer than ``PDF_MAX_STATEMENT_ENTRIES`` entries is refused.

- The route's statement (``read_member_statement``, ERP-025 slice 7c part 2) takes our own record ids for the
  customer and the optional company (mapped to the engine's names by the route's method), never an account: it
  checks each record as the user, then picks the one receivable account in the engine's own order, and counts
  the period's entries before the report so that a statement over the PDF cap is refused before the report runs.
  A ledger entry field the user may not read is refused like a hidden row (ADR-0145 1.8). Entries of the customer
  on another account of the company refuse with ``statement_entries_on_other_account``, a live finance-book entry up
  to the end date with ``statement_finance_book_entry``, and a live opening entry in the period with
  ``statement_opening_entry_in_period``, each before the report. The route's method calls it.

Refusal reasons never repeat request values and never name engine document types or reports.

Duties of the caller (slice 7; nothing here can see them, so they are written down, Eldon's
review of #939, item 4):
(1) The user is the verified person of the session, enabled, never ``Administrator`` or a
    service account.
(2) A route of its own with its own security review, and no customer name or document number in
    the address or the server log.
(3) One audit entry for each document given out and for each refusal.
(4) A limit per person and company, a time limit, few PDFs at the same time, and fewer entries for
    a PDF than for the page: ``render_document_pdf`` refuses more than
    ``PDF_MAX_STATEMENT_ENTRIES`` (250) entries; the page keeps ``MAX_ENTRIES`` (5,000), which
    the review measured at 75 seconds and 1 GB as a PDF. The time, CPU and memory limits are the
    render worker's (ERP-025 slice 7c).
(5) An error without a known ``code`` gives the same general answer.
(6) The PDF function only gets pages made by this file, and nothing is cached.
(7) The tax invoice is not a kind of this reader yet. Since ERP-025 slice 8 its adapter
    (``sales_invoice_to_zatca_dict``) reads the invoice, the company, the customer and both
    addresses with the session user's rights itself: no user or Guest, a record that is missing
    or not readable, or a filled field hidden by field-level rights is a refusal with a stable
    code, never a left-out fact, and the invoice record is not changed. Duties (1) to (6) still
    apply to any route that gives the invoice out.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, Mapping

from .bilingual_tax_invoice import _resolve_frappe_module
from .customer_statement import (
    CR,
    DR,
    MAX_ENTRIES,
    StatementRefused,
    render_customer_statement_html,
)
from .document_reconciliation import CURRENCY_PLACES
from .document_text import DocumentTextError, clean_text
from . import render_worker
from .payment_receipt import render_branded_payment_receipt_html

KINDS = ("payment_receipt", "customer_statement")
_REQUEST_KEYS = {"payment_receipt": ({"name"}, {"company"}),
                 "customer_statement": ({"customer", "account", "from_date", "to_date"},
                                        {"company"})}
# The route's statement (``read_member_statement``): no account (contracts/document-routes.md section 4).
_MEMBER_STATEMENT_KEYS = ({"customer", "from_date", "to_date"}, {"company"})
# Every top-level ledger entry field a statement reads, filters on or that decides what the report prints. The
# hidden-field check (``_no_field_hidden``) refuses when the user may not read any one of them (ADR-0145 1.8); a
# test holds every field the reader asks the engine for to this list.
# ``debit`` and ``credit`` (company currency) are not printed, but the report nets the opening and closing rows on
# them and picks each row's side from their sign, so they shape the page. The check cannot see inside the report:
# after any bump of the engine pin, read the report again against this list.
LEDGER_FIELDS = ("posting_date", "account", "party_type", "party", "voucher_type", "voucher_subtype", "voucher_no",
                 DR, CR, "debit", "credit", "account_currency", "company", "is_cancelled", "is_opening",
                 "finance_book")
_NOT_AVAILABLE = "document_not_available"
# The route's statement refuses a customer with live entries on another account of the chosen company, up to the end
# date: an advance account, a moved default account, a second receivable account, or an account in another currency
# that is not set on the customer (card 25 A: the partner's answer, and Eldon's side on Eldon's general word). Never a
# statement of one account as if it were all.
OTHER_ACCOUNT = "statement_entries_on_other_account"
# The route's statement refuses a customer with a live entry in a finance book up to the end date: the report leaves
# such entries out and the ledger sum keeps them (#1221 review, Low 2: its own code, beside the one above).
FINANCE_BOOK = "statement_finance_book_entry"
# The route's statement refuses a period holding a live entry marked as opening for the customer, account and company:
# the report folds it into the opening and does not list it (#1221 review, Medium 2).
OPENING_IN_PERIOD = "statement_opening_entry_in_period"
_RECEIPT_FIELDS = ("name", "docstatus", "payment_type", "party_type", "mode_of_payment",
                   "reference_no", "paid_from_account_currency", "paid_to_account_currency")
_RECEIPT_AMOUNTS = ("paid_amount", "received_amount", "total_taxes_and_charges",
                    "difference_amount")
# A PDF holds at most this many statement entries (both founders, card 32: "at most 250 entries per statement"; ADR-0145
# 3.1 started at 500); the HTML keeps the renderer's MAX_ENTRIES. Measured on the engine image with 2 processors:
# 250 entries took 8 s with ordinary document numbers and 17.5 s with 140-character ones, two at once, inside the
# worker's 20 s; 500 entries with 140-character numbers need 31 s of CPU.
PDF_MAX_STATEMENT_ENTRIES = 250
# Rows of a statement's lines table that are not entries: the name row and the headings, opening,
# total, closing and last line (one more, "no entries", only when there is none).
_PDF_FIXED_ROWS = 6


class DocumentReadRefused(ValueError):
    """The document cannot be read or printed for this user; ``code`` is stable. ``lock`` is the render worker's word
    of ``render_worker.UNAVAILABLE`` for ``document_pdf_unavailable`` (for the engine's log only), else None."""

    def __init__(self, code: str, reason: str, lock: str | None = None) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code
        self.lock = lock if code == "document_pdf_unavailable" and lock in render_worker.UNAVAILABLE else None


def _hidden() -> DocumentReadRefused:
    return DocumentReadRefused(_NOT_AVAILABLE, "the document is not available")


def _engine(frappe_module: Any) -> Any:
    fm = _resolve_frappe_module(frappe_module)
    if fm is None:
        raise DocumentReadRefused("document_engine_unavailable", "no engine session")
    if getattr(fm.session, "user", None) in (None, "", "Guest"):
        raise _hidden()
    return fm


def _request(kind: Any, request: Any) -> dict[str, str]:
    if not isinstance(kind, str) or kind not in KINDS:
        raise DocumentReadRefused("document_kind_unsupported", "this kind of document cannot print")
    return _checked(request, *_REQUEST_KEYS[kind])


def _checked(request: Any, required: set[str], optional: set[str]) -> dict[str, str]:
    if not isinstance(request, Mapping) or not required <= set(request) <= required | optional:
        raise DocumentReadRefused("document_request_invalid", "the request has missing or extra keys")
    try:
        return {key: clean_text(key, value) for key, value in request.items()}
    except DocumentTextError as exc:
        raise DocumentReadRefused("document_request_invalid", str(exc)) from None


def _day(where: str, text: str) -> str:
    try:
        if len(text) == 10:
            return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    raise DocumentReadRefused("document_request_invalid", f"{where} must be a date as YYYY-MM-DD")


def _load(fm: Any, doctype: str, name: str, *ptypes: str) -> Any:
    """The record if the session user may read it (and use it as ``ptypes``), else hidden."""
    try:
        doc = fm.get_doc(doctype, name)
    except Exception:  # not found, not allowed or any other engine error: one answer, no text
        raise _hidden() from None
    for ptype in ("read", *ptypes):
        if not fm.has_permission(doctype, ptype, doc=doc, throw=False):
            raise _hidden()
    doc.apply_fieldlevel_read_permissions()  # a field the user may not read is gone, not printed
    return doc


def _same_company(doc: Any, asked: str | None) -> str:
    company = doc.get("company")
    if asked is not None and asked != company:
        raise _hidden()
    return company


def _exact(value: Any, places: int, where: str) -> str:
    """An engine number as an exact decimal string on the grid, or a refusal."""
    if type(value) is bool or not isinstance(value, (int, float, Decimal)):
        raise DocumentReadRefused("document_amount_inexact", f"{where} is not a number")
    raw = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    step = Decimal(1).scaleb(-places)
    if not raw.is_finite():
        raise DocumentReadRefused("document_amount_inexact", f"{where} is not a finite number")
    exact = raw.quantize(step, ROUND_HALF_EVEN)
    if abs(raw - exact) > step / 100:
        raise DocumentReadRefused("document_amount_inexact", f"{where} is not on the currency grid")
    return format(abs(exact) if exact == 0 else exact, "f")  # a float -0.0 is zero


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


def _seller(fm: Any, company: str) -> dict[str, Any]:
    doc = _load(fm, "Company", company)
    return {"name": doc.get("company_name"),
            "name_ar": doc.get("custom_company_name_ar") or doc.get("company_name_in_arabic"),
            "vat_number": doc.get("tax_id"),
            "cr_number": doc.get("custom_cr_number") or doc.get("cr_no")}


def _name(doc: Any) -> str:
    """The record's own name: the database may find it by another case or accent of the asked one."""
    name = doc.get("name")
    if not isinstance(name, str) or not name:
        raise _hidden()
    return name


def _customer_record(fm: Any, customer: str) -> tuple[str, dict[str, Any]]:
    return _customer_card(_load(fm, "Customer", customer))


def _customer_card(doc: Any) -> tuple[str, dict[str, Any]]:
    return _name(doc), {
        "name": doc.get("customer_name"),
        "name_ar": doc.get("custom_customer_name_ar") or doc.get("customer_name_in_arabic"),
        "vat_number": doc.get("tax_id")}


def _customer(fm: Any, customer: str) -> dict[str, Any]:
    return _customer_record(fm, customer)[1]


def _receipt(fm: Any, ask: dict[str, str]) -> str:
    doc = _load(fm, "Payment Entry", ask["name"], "print")
    company = _same_company(doc, ask.get("company"))
    data: dict[str, Any] = {key: doc.get(key) for key in _RECEIPT_FIELDS}
    data["seller"] = _seller(fm, company)  # every permission check before any other answer
    if doc.get("party_type") == "Customer":  # anything else is the renderer's refusal
        data["customer"] = _customer(fm, doc.get("party"))
    places = CURRENCY_PLACES.get(doc.get("paid_from_account_currency"))
    for key in _RECEIPT_AMOUNTS:  # an unknown currency is the renderer's refusal
        raw = doc.get(key)
        data[key] = raw if places is None or raw is None else _exact(raw, places, key)
    for key in ("deductions", "taxes"):  # the renderer prints neither; only "none" passes
        rows = doc.get(key)
        data[key] = None if rows is None else [{"row": i} for i, _ in enumerate(rows)]
    data["posting_date"] = _iso(doc.get("posting_date"))
    data["reference_date"] = _iso(doc.get("reference_date"))
    return render_branded_payment_receipt_html(
        data, site_today=date.fromisoformat(fm.utils.nowdate()))


def _report_rows(fm: Any, filters: dict[str, Any]) -> list[Mapping[str, Any]]:
    """The General Ledger rows: opening, the entries, total, closing; anything else is refused."""
    try:
        run = fm.get_attr("frappe.desk.query_report.run")
        result = run("General Ledger", filters=json.dumps(filters),
                     ignore_prepared_report=True, are_default_filters=False)
    except fm.PermissionError:
        raise _hidden() from None
    except Exception:  # the engine's own message may name its internals: never passed on
        raise DocumentReadRefused("statement_report_failed", "the ledger report did not run") \
            from None
    rows = result.get("result") if isinstance(result, Mapping) else None
    if not isinstance(rows, list) or len(rows) < 3 \
            or not all(isinstance(r, Mapping) for r in rows) \
            or any(r.get("gl_entry") for r in (rows[0], rows[-2], rows[-1])) \
            or not all(r.get("gl_entry") for r in rows[1:-2]):
        raise DocumentReadRefused("statement_report_shape", "the ledger report has another shape")
    # The report groups entries by document number, so with the immutable ledger a reversal
    # booked today sits beside its original and the renderer would refuse the order. Date order,
    # stable within a day; no row is added, dropped or changed.
    return [rows[0], *sorted(rows[1:-2], key=lambda r: str(_iso(r.get("posting_date")))),
            *rows[-2:]]


def _no_rows_hidden(fm: Any, company: str, account: str | None) -> None:
    """Refuse when the session user's rights could hide some of this account's ledger entries.

    The framework's list call (and the ledger report, which applies the same match conditions)
    leaves out entries the user may not see. If it did, the ledger sum and the report would both
    miss the same entries and still agree, so the sum would no longer check anything. The
    framework hides rows in four ways for this record type, and each is refused here, with
    ``statement_rows_may_be_hidden`` (Eldon's review of #939, item 16):
    - a permission query hook registered for ledger entries or for every record type (``*``):
      the framework adds its condition to the list call and to the report's match conditions
      (``db_query.py`` ``get_permission_query_conditions``); none is registered today;
    - a permission query Server Script for ledger entries (the framework's server script map),
      which adds a condition the same way. The hook and script conditions of linked record types
      apply only to queries that read a linked field, which no query here does;
    - no "read" right (only "select"), or "only if creator" read: the user would see only
      entries they created;
    - a User Permission that applies to ledger entries (no ``applicable_for``, or this record
      type) on a record type that a ledger entry links to (or on ledger entries themselves), unless
      it is Company or Account and allows this statement's own company or account. Every entry
      summed has exactly that company and account, so such a permission hides none of them. The
      party is a dynamic link, which User Permissions never filter. ``account`` None (the route's
      statement) exempts no Account permission: its guard counts the customer's entries on the
      company's other accounts, and a permission that names only the chosen account would hide
      exactly those, so the guard would count none and a part would print as the whole.
    """
    user = fm.session.user
    try:
        meta = fm.get_meta("GL Entry")
        role = fm.permissions.get_role_permissions(meta, user=user) or {}
        limits = fm.permissions.get_user_permissions(user) or {}
        linked = {df.get("options") for df in meta.get_link_fields()
                  if not df.get("ignore_user_permissions")} | {"GL Entry"}
        hooks = fm.get_hooks("permission_query_conditions", {}) or {}
        script = (fm.get_attr("frappe.core.doctype.server_script.server_script_utils."
                              "get_server_script_map")() or {}).get("permission_query", {}) \
            .get("GL Entry")
    except Exception:
        raise DocumentReadRefused("statement_balance_failed", "the balance lookup did not run") \
            from None
    hidden = DocumentReadRefused("statement_rows_may_be_hidden",
                                 "some ledger entries may be hidden from this user")
    if hooks.get("GL Entry") or hooks.get("*") or script or not role.get("read"):
        raise hidden
    owner_only = role.get("if_owner") or {}
    if "read" in owner_only or "select" in owner_only:
        raise hidden
    own = {"Company": company, "Account": account}
    for doctype, granted in limits.items():
        if doctype not in linked:
            continue
        docs = {g.get("doc") for g in granted
                if g.get("applicable_for") in (None, "", "GL Entry")}
        if docs and (own.get(doctype) is None or own[doctype] not in docs):
            raise hidden


def _ledger_balance(fm: Any, account: str, party: str, company: str, end: str,
                    places: int) -> str:
    """Debit minus credit in account currency, summed by the database, up to ``end``.

    This is what the renderer asks for as ``ledger_balance_on_to_date``: the last line, the sum
    of the ledger entries, printed only when it equals the engine's closing row (closing debit
    minus closing credit); any difference prints nothing. The engine's balance function counts ledger entries that are not cancelled, dated on
    or before the date, of this ledger account, party type, party and company, and sums debit
    minus credit in account currency. This sum takes exactly those entries, through the
    framework's permission-aware list call as the session user, so no engine code is called.
    Row by row, against the engine's function (erpnext ``accounts/utils.py`` L181-307):
    - both count opening entries and period closing entries (neither filters voucher type or the
      opening flag), entries of every finance book (neither filters it; the report keeps only
      entries without one, so such an entry makes them disagree and the statement is refused),
      and entries of every cost centre (the engine filters cost centre only for profit and loss
      accounts; this is a receivable account);
    - both leave out cancelled entries and entries dated after ``end``;
    - the engine rounds each entry to the currency precision; this sums the stored decimals
      exactly. On the grid both agree; off the grid ``_exact`` refuses;
    - the engine returns 0 for a date before every fiscal year; this sums the real entries, the
      true balance. These two differences only remove refusals the engine's figure could cause;
      the one difference that could let a short ledger print is hidden entries:
    - the engine reads with raw SQL; this applies the user's User Permissions, so
      ``_no_rows_hidden`` refuses first whenever they could hide an entry.
    The report computes its closing in its own code (opening netting, currency handling); this
    figure is a separate database sum, so it checks that closing row instead of copying it. Any
    difference is refused by the renderer (``statement_closing_balance_disagrees``), never
    printed. Each side is one aggregate field, so the framework adds no sort order.
    """
    filters = {"account": account, "party_type": "Customer", "party": party,
               "company": company, "posting_date": ["<=", end], "is_cancelled": 0}
    sides = []
    for side in ("debit_in_account_currency", "credit_in_account_currency"):
        try:
            got = fm.get_list("GL Entry", filters=filters, fields=[f"sum({side}) as amount"],
                              limit_page_length=0)
        except fm.PermissionError:
            raise _hidden() from None
        except Exception:
            raise DocumentReadRefused("statement_balance_failed",
                                      "the balance lookup did not run") from None
        if not isinstance(got, list) or len(got) != 1 or not isinstance(got[0], Mapping):
            raise DocumentReadRefused("statement_balance_failed", "the balance lookup did not run")
        amount = got[0].get("amount")
        sides.append(Decimal(_exact(0 if amount is None else amount, places, "balance")))
    return format(sides[0] - sides[1], "f")  # both sides >= 0 and never -0: no signed zero


def _period(ask: dict[str, str]) -> tuple[str, str]:
    start, end = _day("from_date", ask["from_date"]), _day("to_date", ask["to_date"])
    if end < start:  # before any read
        raise DocumentReadRefused("document_request_invalid", "to_date is before from_date")
    return start, end


def _ledger_rights(fm: Any) -> None:
    if not all(fm.has_permission("GL Entry", p, throw=False) for p in ("read", "report", "print")):
        raise _hidden()


def _statement(fm: Any, ask: dict[str, str]) -> str:
    """The page's statement (slice 6): the request names the account."""
    start, end = _period(ask)
    acc = _load(fm, "Account", ask["account"])
    company = _same_company(acc, ask.get("company"))
    party, customer = _customer_record(fm, ask["customer"])
    seller = _seller(fm, company)
    _ledger_rights(fm)
    return _ledger_statement(fm, acc, company, party, customer, seller, (start, end), None)[0]


def _no_field_hidden(fm: Any) -> None:
    """Refuse when the session user's roles hide a top-level ledger entry field the statement reads (ADR-0145 1.8).

    Ledger rows come from the report and the list calls, never through ``_load``, so no field-level right is applied
    to them: a field at a permission level the user may not read is refused here instead, with the same code as a
    hidden row. A field the ledger entry does not have is refused too (the engine changed under us).
    """
    try:
        meta = fm.get_meta("GL Entry")
        levels = set(meta.get_permlevel_access("read", user=fm.session.user))
        found = [meta.get_field(field) for field in LEDGER_FIELDS]
    except Exception:
        raise DocumentReadRefused("statement_balance_failed", "the field rights did not load") from None
    if any(df is None or (df.get("permlevel") or 0) not in levels for df in found):
        raise DocumentReadRefused("statement_rows_may_be_hidden",
                                  "a field of the ledger entries may be hidden from this user")


def _gl_list(fm: Any, filters: dict[str, Any], field: str, code: str) -> Any:
    """One aggregate of the ledger entries as the session user, through the permission-aware list call."""
    try:
        got = fm.get_list("GL Entry", filters=filters, fields=[field], limit_page_length=0)
    except fm.PermissionError:
        raise _hidden() from None
    except Exception:
        raise DocumentReadRefused(code, "the ledger lookup did not run") from None
    if not isinstance(got, list) or len(got) != 1 or not isinstance(got[0], Mapping):
        raise DocumentReadRefused(code, "the ledger lookup did not run")
    return got[0].get("value")


def _entry_count(fm: Any, filters: dict[str, Any]) -> int:
    count = _gl_list(fm, filters, "count(name) as value", "statement_report_failed")
    if type(count) is not int or count < 0:
        raise DocumentReadRefused("statement_report_failed", "the ledger count did not run")
    return count


def _ledger_statement(fm: Any, acc: Any, company: str, party: str, customer: dict[str, Any],
                      seller: dict[str, Any], period: tuple[str, str], pdf_cap: int | None) -> tuple[str, int]:
    """The statement page and its entry count, once the account, customer, company and ledger rights are checked.

    Order (ADR-0145 3.1): account kind and currency; ``_no_rows_hidden`` and ``_no_field_hidden``; for the route
    (``pdf_cap`` given) no live entry of the customer on another account of the company, then the cheap count of
    the period's entries with the report's own filters, refused over ``pdf_cap`` before the report, then no live
    finance-book entry up to the end date and no live opening entry in the period; the report; the reader's own
    counts after it as a second line. The page's statement (``pdf_cap`` None) runs none of the route's counts.
    """
    start, end = period
    account = _name(acc)  # the records' own names from here on, never the asked strings
    if acc.get("is_group") or acc.get("account_type") != "Receivable":
        raise DocumentReadRefused("statement_account_not_receivable",
                                  "the account is not a receivable ledger account")
    currency = acc.get("account_currency")
    places = CURRENCY_PLACES.get(currency)
    if places is None:
        raise StatementRefused("statement_currency_unsupported", "the currency is not supported")
    _no_rows_hidden(fm, company, None if pdf_cap is not None else account)  # the route reads other accounts too
    _no_field_hidden(fm)
    # The route's statement names no account: one that leaves out the customer's entries on another account of the
    # company would print a part as if it were the whole (a moved default, invoices on a second debtors account).
    if pdf_cap is not None and _has_entries(fm, party, company, end, other_than=account):
        raise DocumentReadRefused(OTHER_ACCOUNT, "the customer has entries on another account of the company")
    if pdf_cap is not None and _entry_count(fm, {
            "account": account, "party_type": "Customer", "party": party, "company": company,
            "posting_date": ["between", [start, end]], "is_cancelled": 0}) > pdf_cap:
        # Never below the report's entries: the report also leaves out finance-book, revaluation and opening
        # entries, which this count keeps. It bounds the period's entries, not the report's read of the history
        # before ``from_date`` (with an account and a party the report reads it all to make the opening).
        raise DocumentReadRefused("document_pdf_too_long", "the statement is too long for a PDF")
    # The report keeps only entries without a finance book (or the company's own), the ledger sum keeps them all: a
    # pair that nets to zero would leave both off the page with sums that still agree. The route refuses any such
    # entry up to the end date (the opening is made from them too), before the report, with its own code.
    # The report's ``ignore_err`` also leaves out the exchange revaluation and gain-or-loss journals. A revaluation
    # journal's matched debit and credit on the customer's row net to zero in account currency: harmless. A
    # zero-balance gain-or-loss journal posts a one-sided account-currency amount there, which the ledger sum keeps:
    # that customer's statement is refused from then on by the closing check (fails closed, never a wrong sum). Two
    # opposite such journals would both be left off while the sums agree; nothing here sees that pair (ADR-0145
    # section 5, switch-on list).
    if pdf_cap is not None and _entry_count(fm, {
            "account": account, "party_type": "Customer", "party": party, "company": company,
            "posting_date": ["<=", end], "is_cancelled": 0, "finance_book": ["is", "set"]}) > 0:
        raise DocumentReadRefused(FINANCE_BOOK, "an entry of a finance book is not printed")
    # The report nets an entry marked as opening into its opening row and closing row, never into the entries or the
    # total, whatever its date: one dated inside the period would be left off the page, and whether the sums notice
    # depends on the order of the dates. The route refuses any live one in the period, before the report, always.
    # (One dated after the end date also enters the report's opening but not the ledger sum: the sums disagree and
    # the renderer refuses it.)
    if pdf_cap is not None and _entry_count(fm, {
            "account": account, "party_type": "Customer", "party": party, "company": company,
            "posting_date": ["between", [start, end]], "is_cancelled": 0, "is_opening": "Yes"}) > 0:
        raise DocumentReadRefused(OPENING_IN_PERIOD, "an opening entry in the period is not printed")
    rows = _report_rows(fm, {"company": company, "account": [account], "party_type": "Customer",
                             "party": [party], "from_date": start, "to_date": end,
                             "ignore_err": 1})
    if len(rows) - 3 > MAX_ENTRIES:  # before anything else is read for them
        raise StatementRefused("statement_too_long", f"more than {MAX_ENTRIES} entries")
    if pdf_cap is not None and len(rows) - 3 > pdf_cap:
        raise DocumentReadRefused("document_pdf_too_long", "the statement is too long for a PDF")
    names = [r["gl_entry"] for r in rows[1:-2]]
    try:
        meta = {m["name"]: m for m in fm.get_list(
            "GL Entry", filters={"name": ["in", names]},
            fields=["name", "company", "is_cancelled", "account_currency"],
            limit_page_length=0)} if names else {}
    except fm.PermissionError:
        raise _hidden() from None
    except Exception:
        raise DocumentReadRefused("statement_report_failed", "the ledger entries did not load") \
            from None
    if set(meta) != set(names):
        raise _hidden()

    def sides(row: Mapping[str, Any], where: str) -> dict[str, str]:
        return {DR: _exact(row.get(DR), places, where), CR: _exact(row.get(CR), places, where)}

    entries = [{**{k: row.get(k) for k in ("voucher_type", "voucher_subtype", "voucher_no",
                                          "account", "party_type", "party")},
                "posting_date": _iso(row.get("posting_date")),
                **{k: meta[row["gl_entry"]][k] for k in ("company", "is_cancelled",
                                                         "account_currency")},
                **sides(row, f"entry {i}")} for i, row in enumerate(rows[1:-2], start=1)]
    balance = _ledger_balance(fm, account, party, company, end, places)
    return render_customer_statement_html({
        "company": company, "party_type": "Customer", "party": party, "account": account,
        "account_currency": currency, "from_date": start, "to_date": end,
        "seller": seller, "customer": customer, "entries": entries,
        "opening": sides(rows[0], "opening"), "total": sides(rows[-2], "total"),
        "closing": sides(rows[-1], "closing"),
        "ledger_balance_on_to_date": balance}), len(entries)


def _optional_load(fm: Any, doctype: str, name: Any) -> Any:
    """The record if the session user may read it, else None (it counts as absent)."""
    if not isinstance(name, str) or not name:
        return None
    try:
        return _load(fm, doctype, name)
    except DocumentReadRefused:
        return None


_MISSING = object()  # passed to ``get`` as its default: a field the engine deleted is missing, a blank one is None


def _rows_for(doc: Any, company: str) -> list[str] | None:
    """The accounts a party or group record names for `company` (its accounts table), or None when nobody can tell
    which account the engine would use: the table is gone, any row's company is gone, or a row of `company` has lost
    its account (the engine deletes a field the user may not read, in the table or in its rows). A blank account is
    not a hidden one: the engine's lookup finds no account in that company's one row and goes on to the next level
    (a row may hold only an advance account). Two rows of `company`, blank or not, are no answer (the caller)."""
    rows = doc.get("accounts")
    if rows is None:
        return None
    found = []
    for row in rows:
        row_company = row.get("company", _MISSING)  # positional: the engine's ``get`` takes it as the default too
        if row_company is _MISSING:
            return None
        if row_company != company:
            continue
        account = row.get("account", _MISSING)
        if account is _MISSING:
            return None
        found.append(account)
    return [] if len(found) == 1 and not found[0] else found


def _company_account(fm: Any, customer: Any, company: str, named: bool = False) -> tuple[str, Any] | None:
    """The receivable account the engine uses for this customer and company, read as the user, or None.

    The engine's own order (erpnext ``accounts/party.py`` ``find_party_account``, read in the image's 15.x copy):
    the customer's accounts table for the company, else its customer group's, else the company's default receivable
    account. The first level that names an account decides; an unreadable account counts as absent and never falls
    through to the next level (that could print another account's ledger as if complete). An unreadable group,
    company or accounts table, or two rows for one company, is no answer either. A blank group is not a hidden one:
    the engine goes on to the company default (#1195 review, Low 1). An account of another company than the one it
    was named for (the engine refuses one on save) is absent, and the one ``document_not_available`` when the request
    named that company (contracts/document-routes.md section 1; #1195 review, Low 2).
    """
    found = _rows_for(customer, company)
    if found is None:
        return None
    if not found:
        group_name = customer.get("customer_group", _MISSING)
        if group_name is _MISSING:  # the engine deleted a field the user may not read
            return None
        if group_name is None or group_name == "":
            found = []
        else:
            group = _optional_load(fm, "Customer Group", group_name)
            found = _rows_for(group, company) if group is not None else None
            if found is None:
                return None
    if not found:
        record = _optional_load(fm, "Company", company)
        if record is None:
            return None
        found = [record.get("default_receivable_account")]
    if len(found) != 1:
        return None
    acc = _optional_load(fm, "Account", found[0])
    if acc is None:
        return None
    if acc.get("company") != company:  # an account of another company (the engine refuses one on save)
        if named:
            raise _hidden()
        return None
    return company, acc


def _has_entries(fm: Any, party: str, company: str, end: str, other_than: str | None = None) -> bool:
    """Whether this customer has live ledger entries in `company` up to `end` (on any account but `other_than`)."""
    filters: dict[str, Any] = {"party_type": "Customer", "party": party, "company": company,
                               "posting_date": ["<=", end], "is_cancelled": 0}
    if other_than is not None:
        filters["account"] = ["!=", other_than]
    return _entry_count(fm, filters) > 0


def _member_account(fm: Any, customer: Any, party: str, named: str | None, end: str) -> tuple[str, Any]:
    """The one receivable account of this customer the user may read, in the named company or any readable one.

    None, or more than one company that the customer's live ledger entries up to ``end`` cannot tell apart, is
    ``statement_account_not_receivable`` (contracts/document-routes.md section 4); the company default never breaks
    a tie. Entries of the customer on another account of the chosen company refuse too (``_ledger_statement``).
    """
    if named is not None:
        companies = [named]
    else:
        try:
            listed = fm.get_list("Company", fields=["name"], limit_page_length=0)
        except fm.PermissionError:  # no readable company
            listed = []
        except Exception:
            raise DocumentReadRefused("statement_report_failed", "the company list did not load") from None
        if not isinstance(listed, list):
            raise DocumentReadRefused("statement_report_failed", "the company list did not load")
        companies = sorted({row.get("name") for row in listed if isinstance(row, Mapping)} - {None, ""})
    choices = [found for found in (_company_account(fm, customer, company, named is not None)
                                   for company in companies) if found]
    if len(choices) > 1:
        try:
            choices = [(company, acc) for company, acc in choices if _has_entries(fm, party, company, end)]
        except DocumentReadRefused as exc:  # a count the user may not run (a hidden filter field) tells none apart
            if exc.code != _NOT_AVAILABLE:
                raise
            choices = []
    if len(choices) != 1:
        raise DocumentReadRefused("statement_account_not_receivable",
                                  "no single receivable account for this customer")
    return choices[0]


def read_member_statement(request: Any, *, frappe_module: Any = None) -> tuple[str, int]:
    """The route's statement for the session user (ADR-0145 2.2 and 3.1): its page and its entry count, or a refusal.

    ``request`` has ``customer``, ``from_date``, ``to_date`` and an optional ``company``: the engine names the route's
    method maps from our record ids (``act_as_hook.member_statement_request``), never an account. In the order of
    contracts/document-routes.md section 4:
    the customer, the named company and the ledger rights as the user, any failure the one
    ``document_not_available``; then the account (``_member_account``); then the checks and the cheap count of
    ``_ledger_statement`` with the PDF cap ``PDF_MAX_STATEMENT_ENTRIES``. The route's method calls it inside its render
    slot (``act_as_hook``).
    """
    ask = _checked(request, *_MEMBER_STATEMENT_KEYS)
    fm = _engine(frappe_module)
    try:
        period = _period(ask)
        doc = _load(fm, "Customer", ask["customer"])
        party, customer = _customer_card(doc)
        named = _name(_load(fm, "Company", ask["company"])) if "company" in ask else None
        _ledger_rights(fm)
        company, acc = _member_account(fm, doc, party, named, period[1])
        seller = _seller(fm, company)
        return _ledger_statement(fm, acc, company, party, customer, seller, period, PDF_MAX_STATEMENT_ENTRIES)
    finally:  # the engine keeps "... not found" messages even for an error caught here
        fm.clear_messages()


def render_document_for_user(kind: Any, request: Any, *, frappe_module: Any = None) -> str:
    """The document's HTML for the session user, or a refusal with a stable ``code``.

    ``kind`` is ``payment_receipt`` (request ``name``) or ``customer_statement`` (request
    ``customer``, ``account``, ``from_date``, ``to_date``); both take an optional ``company`` that
    must match the record's. Raises ``DocumentReadRefused``, ``PaymentReceiptRefused`` or
    ``StatementRefused`` (all ``ValueError`` with ``code``).
    """
    ask = _request(kind, request)
    fm = _engine(frappe_module)
    try:
        return _receipt(fm, ask) if kind == "payment_receipt" else _statement(fm, ask)
    finally:  # the engine keeps "... not found" messages even for an error caught here
        fm.clear_messages()


def _line_rows(document_html: str) -> int:
    """Rows of the page's lines table (every row of the page when it has none)."""
    start = document_html.find('data-locked-region="lines"')
    if start < 0:
        return document_html.count("<tr")
    return document_html.count("<tr", start, document_html.find("</table>", start))


def _pdf(document_html: str) -> tuple[bytes, Any]:
    """The PDF and its page count from the render worker's child process."""
    if not isinstance(document_html, str) or _line_rows(document_html) > \
            PDF_MAX_STATEMENT_ENTRIES + _PDF_FIXED_ROWS:
        raise DocumentReadRefused("document_pdf_too_long", "the document is too long for a PDF")
    try:
        return render_worker.render_pdf(document_html)
    except render_worker.RenderRefused as exc:
        raise DocumentReadRefused(exc.code, "the PDF could not be made", exc.reason) from None


def render_document_pdf(document_html: str) -> bytes:
    """A4 PDF of a finished document page; only ``data:`` URLs are read, any other stops it.

    A page whose lines table has more rows than ``PDF_MAX_STATEMENT_ENTRIES`` entries and a
    statement's fixed rows is refused before the PDF library starts (``document_pdf_too_long``). Record text
    is escaped in every page, so it cannot add or hide a row.
    """
    return _pdf(document_html)[0]


def render_document_pdf_pages(document_html: str) -> tuple[bytes, int]:
    """``render_document_pdf`` and the PDF's page count (ERP-025 slice 7b); no page is ``document_pdf_failed``."""
    pdf, pages = _pdf(document_html)
    if type(pages) is not int or pages < 1:
        raise DocumentReadRefused("document_pdf_failed", "the PDF has no pages")
    return pdf, pages


__all__ = ["KINDS", "PDF_MAX_STATEMENT_ENTRIES", "DocumentReadRefused",
           "render_document_for_user", "render_document_pdf", "render_document_pdf_pages"]
