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
  for the statement, the receivable account's ``company`` and the customer asked for. The
  report, its rows and the balance are tied to that same company, customer and account.
- Statement figures are the engine's: its General Ledger report (never the "Consolidated" view)
  run with our filters only, and a second, independent figure for the end date: the database's
  own sum of the ledger entries, read with the framework's list call as the session user
  (``_ledger_balance``). Company, currency and the cancel flag of each entry come from the
  ledger entry itself, read with the user's rights. Only framework code is called: the report
  runs through ``frappe.desk.query_report.run`` by its name, and no ``erpnext`` or ``hrms`` code
  is imported, loaded or called here (ADR-0080 point 2: imports of ``erpnext`` or ``hrms`` "are
  allowed only in tests and proofs"; engine source lines are cited in docstrings only).
  Engine floats become exact decimals on the currency grid; a value that would move by more than
  a hundredth of the smallest unit is refused (``document_amount_inexact``), never rounded away.
- Branding is neutral (``branding=None``): no per-company branding source exists in the engine
  yet, so nothing here can print another company's. The renderers' text rule
  (``document_text.clean_text``) applies to every record string; nothing is marked safe for HTML.
- The PDF comes from WeasyPrint, already in the engine image: no script, A4 from the page rule,
  and a fetcher that allows ``data:`` URLs only and stops the render on any other URL (no file,
  no network). It does not need the Chromium in the image.

Refusal reasons never repeat request values and never name engine document types or reports.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, Mapping

from .bilingual_tax_invoice import _resolve_frappe_module
from .customer_statement import DR, CR, StatementRefused, render_customer_statement_html
from .document_reconciliation import CURRENCY_PLACES
from .document_text import DocumentTextError, clean_text
from .payment_receipt import render_branded_payment_receipt_html

KINDS = ("payment_receipt", "customer_statement")
_REQUEST_KEYS = {"payment_receipt": ({"name"}, {"company"}),
                 "customer_statement": ({"customer", "account", "from_date", "to_date"},
                                        {"company"})}
_NOT_AVAILABLE = "document_not_available"
_RECEIPT_FIELDS = ("name", "docstatus", "payment_type", "party_type", "mode_of_payment",
                   "reference_no", "paid_from_account_currency", "paid_to_account_currency")
_RECEIPT_AMOUNTS = ("paid_amount", "received_amount", "total_taxes_and_charges",
                    "difference_amount")


class DocumentReadRefused(ValueError):
    """The document cannot be read or printed for this user; ``code`` is stable."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code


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
    required, optional = _REQUEST_KEYS[kind]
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
    except (fm.DoesNotExistError, fm.PermissionError):
        raise _hidden() from None
    for ptype in ("read", *ptypes):
        if not fm.has_permission(doctype, ptype, doc=doc, throw=False):
            raise _hidden()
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


def _customer(fm: Any, customer: str) -> dict[str, Any]:
    doc = _load(fm, "Customer", customer)
    return {"name": doc.get("customer_name"),
            "name_ar": doc.get("custom_customer_name_ar") or doc.get("customer_name_in_arabic"),
            "vat_number": doc.get("tax_id")}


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
    return rows


def _no_rows_hidden(fm: Any, company: str, account: str) -> None:
    """Refuse when the session user's rights could hide some of this account's ledger entries.

    The framework's list call (and the ledger report, which applies the same match conditions)
    leaves out entries the user may not see. If it did, the ledger sum and the report would both
    miss the same entries and still agree, so the sum would no longer check anything. The
    framework hides rows in two ways for this record type, and both are refused here, with
    ``statement_rows_may_be_hidden``:
    - "only if creator" read: the user would see only entries they created;
    - a User Permission that applies to ledger entries (no ``applicable_for``, or this record
      type) on a record type that a ledger entry links to (or on ledger entries themselves), unless
      it is Company or Account and allows this statement's own company or account. Every entry
      summed has exactly that company and account, so such a permission hides none of them. The
      party is a dynamic link, which User Permissions never filter.
    """
    user = fm.session.user
    try:
        meta = fm.get_meta("GL Entry")
        role = fm.permissions.get_role_permissions(meta, user=user) or {}
        limits = fm.permissions.get_user_permissions(user) or {}
        linked = {df.get("options") for df in meta.get_link_fields()
                  if not df.get("ignore_user_permissions")} | {"GL Entry"}
    except Exception:
        raise DocumentReadRefused("statement_balance_failed", "the balance lookup did not run") \
            from None
    hidden = DocumentReadRefused("statement_rows_may_be_hidden",
                                 "some ledger entries may be hidden from this user")
    owner_only = role.get("if_owner") or {}
    if "read" in owner_only or "select" in owner_only:
        raise hidden
    own = {"Company": company, "Account": account}
    for doctype, granted in limits.items():
        if doctype not in linked:
            continue
        docs = {g.get("doc") for g in granted
                if g.get("applicable_for") in (None, "", "GL Entry")}
        if docs and own.get(doctype) not in docs:
            raise hidden


def _ledger_balance(fm: Any, account: str, party: str, company: str, end: str,
                    places: int) -> str:
    """Debit minus credit in account currency, summed by the database, up to ``end``.

    This is what the renderer asks for as ``ledger_balance_on_to_date``: the engine's own balance
    on the end date. Its balance function counts ledger entries that are not cancelled, dated on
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


def _statement(fm: Any, ask: dict[str, str]) -> str:
    start, end = _day("from_date", ask["from_date"]), _day("to_date", ask["to_date"])
    account, party = ask["account"], ask["customer"]
    acc = _load(fm, "Account", account)
    company = _same_company(acc, ask.get("company"))
    customer = _customer(fm, party)
    seller = _seller(fm, company)
    if not all(fm.has_permission("GL Entry", p, throw=False) for p in ("read", "report", "print")):
        raise _hidden()
    if acc.get("is_group") or acc.get("account_type") != "Receivable":
        raise DocumentReadRefused("statement_account_not_receivable",
                                  "the account is not a receivable ledger account")
    currency = acc.get("account_currency")
    places = CURRENCY_PLACES.get(currency)
    if places is None:
        raise StatementRefused("statement_currency_unsupported", "the currency is not supported")
    rows = _report_rows(fm, {"company": company, "account": [account], "party_type": "Customer",
                             "party": [party], "from_date": start, "to_date": end,
                             "ignore_err": 1})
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
    _no_rows_hidden(fm, company, account)
    balance = _ledger_balance(fm, account, party, company, end, places)
    return render_customer_statement_html({
        "company": company, "party_type": "Customer", "party": party, "account": account,
        "account_currency": currency, "from_date": start, "to_date": end,
        "seller": seller, "customer": customer, "entries": entries,
        "opening": sides(rows[0], "opening"), "total": sides(rows[-2], "total"),
        "closing": sides(rows[-1], "closing"),
        "ledger_balance_on_to_date": balance})


def render_document_for_user(kind: Any, request: Any, *, frappe_module: Any = None) -> str:
    """The document's HTML for the session user, or a refusal with a stable ``code``.

    ``kind`` is ``payment_receipt`` (request ``name``) or ``customer_statement`` (request
    ``customer``, ``account``, ``from_date``, ``to_date``); both take an optional ``company`` that
    must match the record's. Raises ``DocumentReadRefused``, ``PaymentReceiptRefused`` or
    ``StatementRefused`` (all ``ValueError`` with ``code``).
    """
    ask = _request(kind, request)
    fm = _engine(frappe_module)
    return _receipt(fm, ask) if kind == "payment_receipt" else _statement(fm, ask)


def render_document_pdf(document_html: str) -> bytes:
    """A4 PDF of a finished document page; only ``data:`` URLs are read, any other stops it."""
    try:
        import weasyprint  # type: ignore[import-not-found]
        from weasyprint.urls import FatalURLFetchingError, URLFetcher  # type: ignore[import-not-found]
    except ImportError:
        raise DocumentReadRefused("document_pdf_unavailable", "PDF output is not installed") from None
    fetcher = URLFetcher(allowed_protocols={"data"}, allow_redirects=False, fail_on_errors=True)
    try:
        pdf = weasyprint.HTML(string=document_html, base_url=None, url_fetcher=fetcher).write_pdf()
    except FatalURLFetchingError:  # a BaseException in WeasyPrint: turned into a refusal here
        raise DocumentReadRefused("document_pdf_fetch_refused",
                                  "the page asks for a file or URL") from None
    if not isinstance(pdf, bytes) or not pdf.startswith(b"%PDF-"):
        raise DocumentReadRefused("document_pdf_failed", "the PDF output is not a PDF")
    return pdf


__all__ = ["KINDS", "DocumentReadRefused", "render_document_for_user", "render_document_pdf"]
