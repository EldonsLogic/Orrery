"""Tenant-branded bilingual payment receipt HTML (ERP-025 slice 4).

Prints one posted incoming payment from a customer, built like the delivery note on the shared
page shell, stylesheet, header, party cards and footer. The payload carries the engine's own
payment fields (``name``, ``docstatus``, ``payment_type``, ``party_type``, ``posting_date``,
``paid_amount``, ``received_amount``, ``paid_from_account_currency``,
``paid_to_account_currency``, ``mode_of_payment``, ``reference_no``, ``reference_date``,
``deductions``, ``taxes``, ``total_taxes_and_charges``, ``difference_amount``) plus the
``seller`` and ``customer`` party cards. Field names are those of the engine's payment doctype in
a local copy of its source; that they match the pinned engine version is UNVERIFIED until the
wiring slice reads a real record.

It states only what the posted payment says: the amount, its currency, the method and the
reference (the receipt email of ERP-017 shows the customer name, receipt number, payment date,
amount and currency; method and reference are printed here in addition). It names no invoice
and says nothing about what is still owed or how the payment was applied. Nothing is computed or
converted (ADR-0031): ``paid_amount`` is printed as given, and it must equal ``received_amount`` in
the same currency. Every case the receipt cannot show correctly is refused with a stable code
(``PaymentReceiptRefused.code``), never printed half right.

``deductions``, ``taxes``, ``total_taxes_and_charges`` and ``difference_amount`` must be present:
a missing key, None or "" is refused with ``receipt_invalid``, never read as zero (a list-style read
of payments does not carry the child rows). A posted record read whole carries both tables as
lists (empty when there are none) and both currency fields as numbers, 0 when unused (the engine
stores currency fields as numbers that default to 0; UNVERIFIED in a real record until wiring), so
None means the record was not read whole and is refused.

Method and reference print with a break point (``<wbr/>``) after every 20 characters without a
space (the count starts again after each space), so 140 characters without a space wrap inside
their cell instead of widening the block that holds the amount, and ordinary words are not cut.
Each character is escaped on its own after any break point before it, so a break never falls
inside an escaped character, and never between a letter and its combining mark.

The locked layout spec is ``PAYMENT_RECEIPT_SPEC`` here; registering it in
``document_layout.DOCUMENT_KINDS`` is left to the owner of that file. Its own labels are
UNREVIEWED Arabic (ADR-0033, ADR-0140), so outside dev and test every receipt is refused.

Free text taken from the record (the number, method, reference, dates and every text field of
both party cards) must be plain text under ``document_text.clean_text``, with the character set
of the ERP-017 emails (zero-width joiners, which the emails allow in names, are refused here):
direction overrides, zero-width and other invisible characters, non-text values and over
long text are refused with ``receipt_invalid``, before anything is escaped and printed. The
layout verifier checks structure and the ``dir``/``lang`` attributes only, not characters in text.
Refusal reasons name the field, never the caller's value.

The renderer reads no clock. Duties of the wiring slice (the caller):
- load the record with the reader's own rights and pass only what it loaded;
- pass as ``seller`` the card of the payment's own ``company`` and as ``customer`` the card of
  the record's own ``party`` (this module cannot check either);
- pass amounts as Decimal or text, never as float (a float amount is refused with
  ``receipt_invalid``; float zeros in the unused fields are read as zero);
- pass ``site_today``, the site's current date in the site's time zone (the engine's own
  ``nowdate()``, which follows the site's time zone setting; UNVERIFIED until wiring), never the
  server clock. A payment dated after it is refused with ``receipt_date_in_future``.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from decimal import Decimal
from typing import Any, Mapping

from .bilingual_tax_invoice import _esc, _ltr, _render_party_card
from .brand_tokens import resolve_document_branding
from .branded_documents import (
    _bi,
    _footer_region,
    _header_region,
    _hijri_rows,
    _meta_rows,
    _pair,
    _party_region,
    _title_rows,
)
from .document_layout import (
    LockedLayoutViolation,
    _ar,
    _Spec,
    _verify,
    render_document_shell,
    render_token_block,
)
from .document_reconciliation import (
    CURRENCY_PLACES,
    _number,
    format_amount,
    in_print_context,
    on_grid,
    snapshot_document,
)
from .document_text import DocumentTextError, clean_text

_KIND = "payment_receipt"
_POSTED = 1
_INCOMING = "Receive"
_CUSTOMER = "Customer"
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_MONEY_FIELDS = ("deductions", "taxes", "total_taxes_and_charges", "difference_amount")
_BREAK_EVERY = 20
# Every text field ``_render_party_card`` prints, and those of the address it formats.
_PARTY_TEXT = ("name_ar", "vat_number", "cr_number", "buyer_id_type", "buyer_id_value")
_ADDRESS_TEXT = ("building_no", "street", "district", "city", "postal_code", "country_code",
                 "street_ar", "district_ar", "city_ar")

PAYMENT_RECEIPT_SPEC = _Spec(
    ("header", "seller", "buyer", "payment", "note", "footer"),
    {
        "header": _ar("payment_receipt_title", "receipt_number", "payment_date"),
        "seller": _ar("seller"),
        "buyer": _ar("customer"),
        "payment": _ar("amount_received", "currency", "payment_method", "payment_reference",
                       "reference_date"),
        "note": _ar("receipt_not_tax_invoice"),
    },
)


class PaymentReceiptRefused(ValueError):
    """The payment cannot print as a correct receipt; ``code`` is stable, the reason is not."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code


def verify_payment_receipt_layout(document_html: str) -> list[str]:
    """Every deviation from the locked payment receipt layout (empty means compliant)."""
    try:
        return _verify(document_html, _KIND, PAYMENT_RECEIPT_SPEC)
    except RecursionError:  # hostile nesting depth: fail closed
        return ["document is nested too deeply to verify"]


def _refuse_unshowable(data: Mapping[str, Any]) -> None:
    """Refuse a record that is not a posted customer receipt, or that a receipt would misstate."""
    status = data.get("docstatus")
    if type(status) is not int or status != _POSTED:
        raise PaymentReceiptRefused("receipt_not_posted", "only a submitted, not cancelled "
                                    "payment prints as a receipt")
    if data.get("payment_type") != _INCOMING:
        raise PaymentReceiptRefused("receipt_not_incoming", "only an incoming payment prints")
    if data.get("party_type") != _CUSTOMER:
        raise PaymentReceiptRefused("receipt_payer_not_customer", "the payer must be a customer")
    if data.get("paid_from_account_currency") != data.get("paid_to_account_currency"):
        raise PaymentReceiptRefused("receipt_currency_conversion_unsupported",
                                    "the payment converts between currencies")
    missing = [key for key in _MONEY_FIELDS if data.get(key) in (None, "")]
    if missing:
        raise PaymentReceiptRefused("receipt_invalid", "the record lacks " + ", ".join(missing))
    if data.get("deductions") != []:
        raise PaymentReceiptRefused("receipt_deductions_unsupported",
                                    "the payment has deductions")
    if data.get("taxes") != [] or _nonzero(data.get("total_taxes_and_charges")):
        raise PaymentReceiptRefused("receipt_taxes_unsupported", "the payment carries taxes")
    if _nonzero(data.get("difference_amount")):
        raise PaymentReceiptRefused("receipt_difference_unsupported",
                                    "the payment has a difference amount")


def _nonzero(raw: Any) -> bool:
    """True for anything but an exact zero (a float zero counts as zero; None is refused before)."""
    if type(raw) is float:
        return raw != 0.0
    errors: list[str] = []
    value = _number(raw, "amount", errors)
    return errors != [] or value != 0


def _amount(data: Mapping[str, Any]) -> tuple[Decimal, str, int]:
    """The posted amount, its currency and minor units, checked; nothing is rounded or converted."""
    currency = data.get("paid_from_account_currency")
    if not isinstance(currency, str) or currency not in CURRENCY_PLACES:
        raise PaymentReceiptRefused("receipt_currency_unsupported",
                                    "the currency is not supported")
    errors: list[str] = []
    paid = _number(data.get("paid_amount"), "paid_amount", errors)
    received = _number(data.get("received_amount"), "received_amount", errors)
    if paid is None:  # the errors echo the raw value: keep them out of the reason
        raise PaymentReceiptRefused("receipt_invalid", "paid_amount is not a valid amount")
    if received is None or received != paid:
        raise PaymentReceiptRefused("receipt_amounts_disagree",
                                    "received_amount does not equal paid_amount")
    if paid <= 0:
        raise PaymentReceiptRefused("receipt_amount_not_positive", "the amount must be positive")
    places = CURRENCY_PLACES[currency]
    if not on_grid(paid, places):
        raise PaymentReceiptRefused("receipt_amount_off_grid",
                                    f"the amount has more than {places} decimals for {currency}")
    return paid, currency, places


def _text(where: str, value: Any) -> str:
    try:
        return clean_text(where, value)
    except DocumentTextError as exc:
        raise PaymentReceiptRefused("receipt_invalid", str(exc)) from None


def _optional(where: str, value: Any) -> str:
    """Absent (missing, None or "") gives ""; anything else must be plain text."""
    return "" if value is None or value == "" else _text(where, value)


def _date(where: str, value: Any) -> date:
    text = _text(where, value)
    try:
        if _DATE.fullmatch(text):
            return date.fromisoformat(text)
    except ValueError:
        pass
    raise PaymentReceiptRefused("receipt_invalid", f"{where} must be a real date as YYYY-MM-DD")


def _check_party(data: Mapping[str, Any], key: str) -> None:
    """Every text the shared card prints is checked here, so the card never sees bad text."""
    party = data.get(key)
    if not isinstance(party, Mapping):
        raise PaymentReceiptRefused("receipt_invalid", f"{key} must be a mapping")
    _text(f"{key} name", party.get("name"))
    for field in _PARTY_TEXT:
        _optional(f"{key} {field}", party.get(field))
    address = party.get("address")
    if address is None or address == {}:
        return
    if not isinstance(address, Mapping):
        raise PaymentReceiptRefused("receipt_invalid", f"{key} address must be a mapping")
    for field in _ADDRESS_TEXT:
        _optional(f"{key} address {field}", address.get(field))


def _breakable(text: str) -> str:
    """Escaped text with a ``<wbr/>`` after every 20 characters without a space."""
    out, run = [], 0
    for char in text:
        if run >= _BREAK_EVERY and unicodedata.category(char) not in ("Mn", "Mc", "Me"):
            out.append("<wbr/>")
            run = 0
        out.append(_esc(char))
        run = 0 if char == " " else run + 1
    return "".join(out)


def _payment_region(amount: str, currency: str, method: str, reference: str,
                    reference_date: str) -> str:
    ar, en = _pair("amount_received")
    rows = _meta_rows([
        (_pair("currency"), _ltr(currency)),
        (_pair("payment_method"), _breakable(method) if method else _ltr("-")),
        (_pair("payment_reference"),
         f'<bdi dir="ltr">{_breakable(reference)}</bdi>' if reference else _ltr("-")),
        (_pair("reference_date"), _ltr(reference_date or "-")),
    ])
    return (
        '<div class="summary-section" data-locked-region="payment">'
        '<div class="summary-totals-cell summary-wide"><table class="totals-table">'
        f'<tr class="grand-row"><th class="tot-ar">{_esc(ar)}</th>'
        f'<td class="tot-val">{_ltr(f"{amount} {currency}")}</td>'
        f'<th class="tot-en">{_esc(en)}</th></tr></table>'
        f'<table class="meta-table">{rows}</table></div></div>'
    )


def _note_region() -> str:
    return (
        '<div class="notes-box" data-locked-region="note">'
        f'<div class="bi-row">{_bi("receipt_not_tax_invoice")}</div></div>'
    )


def _validate(data: Mapping[str, Any], site_today: Any) -> dict[str, str]:
    """The record's free text, each value checked once; the page prints only these."""
    if type(site_today) is not date:  # a datetime is a date subclass and is refused too
        raise PaymentReceiptRefused("receipt_site_today_required",
                                    "site_today must be the site's current date")
    text = {"number": _text("name", data.get("name")),
            "method": _optional("mode_of_payment", data.get("mode_of_payment")),
            "reference": _optional("reference_no", data.get("reference_no"))}
    posted = _date("posting_date", data.get("posting_date"))
    if posted > site_today:
        raise PaymentReceiptRefused("receipt_date_in_future", "posting_date is after today")
    text["posted"] = posted.isoformat()
    # A bank or cheque reference may be dated later than the payment (post-dated cheque).
    raw = data.get("reference_date")
    text["reference_date"] = "" if raw is None or raw == "" else _date("reference_date",
                                                                        raw).isoformat()
    for party in ("seller", "customer"):
        _check_party(data, party)
    return text


@in_print_context
def render_branded_payment_receipt_html(
    payment_data: Mapping[str, Any],
    *,
    site_today: date,
    branding: Any = None,
    entitlements: Mapping[str, Any] | None = None,
    locale: dict[str, Any] | None = None,
    compliance_profile: dict[str, Any] | None = None,
) -> str:
    """Tenant-branded bilingual receipt for one posted customer payment, or a refusal.

    ``site_today`` is required: the site's current date, passed by the caller (see the module
    docstring); a payment dated after it is refused. Leaving it out is a ``TypeError``; None, text
    or a datetime is refused with ``receipt_site_today_required``. ``locale`` and
    ``compliance_profile`` turn on the Hijri payment date (ERP-019), as on the other documents.
    Raises ``PaymentReceiptRefused`` (a ``ValueError``) with a stable code.
    """
    brand = resolve_document_branding(branding, entitlements=entitlements)
    try:
        data = snapshot_document(payment_data)
    except ValueError as exc:
        raise PaymentReceiptRefused("receipt_invalid", str(exc)) from None
    _refuse_unshowable(data)
    text = _validate(data, site_today)
    number, posted = text["number"], text["posted"]
    paid, currency, places = _amount(data)

    title = _pair("payment_receipt_title")
    meta = [
        (_pair("receipt_number"), _ltr(number)),
        (_pair("payment_date"), _ltr(posted)),
        *_hijri_rows(posted, locale, compliance_profile),
    ]
    body = (
        _header_region(brand, _title_rows(title, ""), _meta_rows(meta))
        + '<div class="parties-grid">'
        + _party_region("seller", _render_party_card(*_pair("seller"), data["seller"]))
        + _party_region("buyer", _render_party_card(*_pair("customer"), data["customer"]))
        + "</div>"
        + _payment_region(format_amount(paid, places), currency, text["method"],
                          text["reference"], text["reference_date"])
        + _note_region()
        + _footer_region(brand, number)
    )
    document = render_document_shell(
        kind=_KIND,
        title_html=f"{_esc(title[0])} / {_esc(title[1])} — {_esc(number)}",
        token_block=render_token_block(brand.primary_color, brand.accent_color),
        body_html=body,
    )
    problems = verify_payment_receipt_layout(document)
    if problems:
        raise LockedLayoutViolation(problems)
    return document


__all__ = [
    "PAYMENT_RECEIPT_SPEC",
    "PaymentReceiptRefused",
    "render_branded_payment_receipt_html",
    "verify_payment_receipt_layout",
]
