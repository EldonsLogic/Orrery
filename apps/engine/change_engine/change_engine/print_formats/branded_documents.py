"""Tenant-branded bilingual tax invoice, quotation and purchase order HTML (ERP-016).

All three documents share the locked shell in ``document_layout``: RTL Arabic page, Arabic on the
right and English on the left, LTR islands for numbers and identifiers, tenant branding only
through colour tokens, a logo and a display name in the header, and a verified region layout.
Numbers are never computed here for the ledger or tax: the tax invoice takes its totals from the
ZATCA engine (or the neutral invoice's engine totals) and the quote and purchase order only render
engine-supplied totals after checking taxable + VAT = grand total (ADR-0031).

Rendering is deterministic and fails closed: invalid data, rejected branding or any deviation from
the locked layout raises, it never falls back to a weaker page.

The quote and purchase order can print a numeric Hijri (Umm al-Qura) issue date beside the
Gregorian one (ERP-019); see ``_hijri_rows``.

Arabic copy new in ERP-016 is UNREVIEWED (ADR-0033); see ``document_labels``.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any, Mapping

from change_engine.i18n.hijri import HijriDateError, display_enabled, localise_digits

from .bilingual_tax_invoice import (
    BILINGUAL_LABELS,
    _DATE_RE,
    _UAE_CURRENCY,
    _ZERO,
    UaeTaxInvoiceModeUnavailable,
    _esc,
    _fmt_pct,
    _fmt_qty,
    _is_uae_invoice,
    _is_uae_seller,
    _ltr,
    _ltr_hijri,
    _printable_hijri,
    _render_party_card,
    _to_dec,
    prepare_tax_invoice_view,
)
from .brand_tokens import ResolvedDocumentBranding, resolve_document_branding
from .document_labels import (
    DOCUMENT_LABELS,
    QUOTE_STATUSES,
    label_pair,
    require_review_exempt_env,
)
from .document_reconciliation import (
    DOCUMENT_DISCOUNT_FIELD,
    CheckedAmounts,
    check_amounts,
    format_amount,
    format_unit_price,
    in_print_context,
    snapshot_document,
)
from .document_layout import assert_locked_layout, render_document_shell, render_token_block

_MAX_TERMS = 50
_MAX_TERM_CHARS = 1000
# ZATCA invoice type -> locked layout kind; anything else is refused.
_ZATCA_KINDS = {"standard": "tax_invoice_zatca_sa_standard",
                "simplified": "tax_invoice_zatca_sa_simplified"}
# CMP-005 marks its printed Arabic Hijri text with the catalogue's review status. Anything but an
# approved status stays unreviewed copy (ADR-0033) and prints only in dev and test (ERP-037).
_HIJRI_REVIEW_STATUS_RE = re.compile(r'data-review-status="([^"]*)"')
_HIJRI_APPROVED_STATUS = "reviewed"
_log = logging.getLogger(__name__)


# ------------------------------------------------------------------ shared fragments
def _pair(key: str) -> tuple[str, str]:
    return label_pair(key)


def _bi(key: str, *, strong: bool = False) -> str:
    ar, en = _pair(key)
    inner = f'<span class="bi-ar">{_esc(ar)}</span><span class="bi-en">{_esc(en)}</span>'
    return f"<strong>{inner}</strong>" if strong else inner


def _logo_html(brand: ResolvedDocumentBranding) -> str:
    if brand.logo is None:
        return ""
    mono = " logo-mono" if brand.mono_logo else ""
    return (
        '<div class="brand-logo-wrap">'
        f'<img class="brand-logo{mono}" src="{_esc(brand.logo.data_uri)}" alt=""/>'
        "</div>"
    )


def _name_banner(brand: ResolvedDocumentBranding) -> str:
    if not (brand.display_name_ar or brand.display_name_en):
        return ""
    ar = brand.display_name_ar or brand.display_name_en or ""
    en = brand.display_name_en or brand.display_name_ar or ""
    return (
        '<div class="brand-name bi-row">'
        f'<span class="bi-ar">{_esc(ar)}</span><span class="bi-en">{_esc(en)}</span></div>'
    )


def _title_rows(title: tuple[str, str], badge: str) -> str:
    return (
        '<div class="doc-title-row">'
        f'<span class="doc-title-ar">{_esc(title[0])}</span>'
        f'<span class="doc-title-en">{_esc(title[1])}</span></div>{badge}'
    )


def _meta_rows(entries: list[tuple[tuple[str, str], str]]) -> str:
    return "".join(
        "<tr>"
        f'<th class="meta-label-ar">{_esc(label[0])}</th>'
        f'<td class="meta-value">{value_html}</td>'
        f'<th class="meta-label-en">{_esc(label[1])}</th></tr>'
        for label, value_html in entries
    )


def _header_region(brand: ResolvedDocumentBranding, title_block: str, meta_rows: str) -> str:
    return (
        '<div class="top-header" data-locked-region="header">'
        f'<div class="header-start">{_logo_html(brand)}{_name_banner(brand)}{title_block}</div>'
        f'<div class="header-end"><table class="meta-table">{meta_rows}</table></div>'
        "</div>"
    )


def _footer_region(brand: ResolvedDocumentBranding, reference: str) -> str:
    powered = ""
    if brand.show_powered_by:
        ar, en = _pair("powered_by")
        powered = f'<span class="powered-by">{_esc(ar)} &nbsp;|&nbsp; {_esc(en)}</span>'
    return (
        '<div class="doc-footer" data-locked-region="footer">'
        f'<span class="footer-ref">{_ltr(reference)}</span>'
        f'<span class="footer-brand">{powered}</span></div>'
    )


def _party_region(name: str, card: str) -> str:
    return f'<div class="party-col" data-locked-region="{name}">{card}</div>'


def _lines_head(keys: list[str]) -> str:
    cells = []
    for key in keys:
        ar, en = _pair(key)
        cells.append(
            f'<th><div class="th-ar">{_esc(ar)}</div>'
            + (f'<div class="th-en">{_esc(en)}</div>' if en != ar else "")
            + "</th>"
        )
    return "".join(cells)


def _totals_table(checked: CheckedAmounts, currency: str, *, with_vat: bool = True) -> str:
    rows = []
    entries = [("total_taxable_amount", checked.taxable, ""),
               ("total_vat_amount", checked.vat, "")] if with_vat else []
    entries.append(("grand_total", checked.grand, ' class="grand-row"'))
    if checked.discount > 0:
        # Only the part of the document discount the printed line amounts do not carry, so the
        # printed lines less this row equal the taxable total.
        entries.insert(0, ("discount", checked.discount, ""))
    if not with_vat and checked.allocated > 0:
        # The plain invoice (CMP-046): the invoice discount the engine spread onto the lines, on either
        # basis, already in their amounts and Discount column; shown for information, never subtracted.
        entries.insert(0, ("invoice_discount_included", checked.allocated, ' class="info-row"'))
    for key, value, cls in entries:
        ar, en = BILINGUAL_LABELS.get(key) or _pair(key)
        amount = format_amount(value, checked.precision)
        rows.append(
            f"<tr{cls}>"
            f'<th class="tot-ar">{_esc(ar)}</th>'
            f'<td class="tot-val">{_ltr(f"{amount} {currency}")}</td>'
            f'<th class="tot-en">{_esc(en)}</th></tr>'
        )
    return f'<table class="totals-table">{"".join(rows)}</table>'


def _text_block(css_class: str, key: str, body_html: str) -> str:
    return (
        f'<div class="{css_class}">'
        f'<div class="bi-row">{_bi(key, strong=True)}</div>'
        f"{body_html}</div>"
    )


def _shell(kind: str, title: tuple[str, str], reference: str, brand: ResolvedDocumentBranding,
           body: str) -> str:
    title_html = f"{_esc(title[0])} / {_esc(title[1])} — {_esc(reference)}"
    document = render_document_shell(
        kind=kind,
        title_html=title_html,
        token_block=render_token_block(brand.primary_color, brand.accent_color),
        body_html=body,
    )
    assert_locked_layout(document, kind)
    return document


# ------------------------------------------------------------------ tax invoice
@in_print_context
def render_branded_tax_invoice_html(
    invoice_data: Mapping[str, Any],
    *,
    mode: str = "zatca_sa",
    branding: Any = None,
    entitlements: Mapping[str, Any] | None = None,
    locale: dict[str, Any] | None = None,
    compliance_profile: dict[str, Any] | None = None,
    country_default: bool | None = False,
) -> str:
    """Tenant-branded bilingual tax invoice with the compliance regions locked.

    ``mode`` and the invoice payload are exactly those of ``render_tax_invoice_html`` (ERP-007);
    ``branding`` is a ``DocumentBranding`` or mapping (see ``resolve_document_branding``).
    ``locale`` and ``compliance_profile`` decide the Hijri date row as in
    ``render_tax_invoice_html`` (CMP-005); like the engine print path, it is off unless the
    settings enable it (``country_default=None`` restores the per-mode default).
    """
    if mode not in ("zatca_sa", "neutral"):
        raise ValueError(f"Unsupported print format mode '{mode}'; expected 'zatca_sa' or 'neutral'")
    brand = resolve_document_branding(branding, entitlements=entitlements)
    # Snapshot once, check that copy, and print from the checked snapshot (its checked numeric
    # fields are the Decimal values the check used): the caller's objects are never read again.
    snapshot = snapshot_document(invoice_data)
    if mode == "neutral" and _is_uae_invoice(snapshot):
        if _is_uae_seller(snapshot.get("seller")):
            raise UaeTaxInvoiceModeUnavailable()
        # An AED invoice from a supplier outside the UAE: the UAE layout cannot print it either,
        # so the message does not point there (PR 759 round 1, M4).
        raise UaeTaxInvoiceModeUnavailable("an AED invoice cannot print in the branded neutral "
                                           "mode; the installed invoice print prints it only "
                                           "when the supplier's country is given and is not "
                                           "the UAE")
    errors: list[str] = []
    if mode == "neutral":
        # ZATCA mode refuses a line without its rate in the compliance engine; a neutral line
        # would print 0% while the totals carry VAT (ERP-037, the ERP-016 re-review).
        _check_vat_rates(snapshot.get("lines"), errors)
    checked = check_amounts(snapshot, errors, tax_invoice=True)
    if errors or checked is None:
        raise ValueError("; ".join(errors))
    # ZATCA lists line and invoice discounts separately (UNVERIFIED, Q-552): in tax invoice mode
    # the invoice discount already spread into the lines is also shown on an informational row.
    included = (
        (_pair("invoice_discount_included"), checked.allocated)
        if mode == "zatca_sa" and checked.allocated > 0 else None
    )
    view = prepare_tax_invoice_view(checked.document, mode, discount_row=checked.discount,
                                    included_discount_row=included, locale=locale,
                                    compliance_profile=compliance_profile,
                                    country_default=country_default)
    statuses = set(_HIJRI_REVIEW_STATUS_RE.findall(view.meta_rows_html))
    if statuses - {_HIJRI_APPROVED_STATUS}:
        require_review_exempt_env("hijri_month_names")

    header = _header_region(
        brand,
        _title_rows(
            (view.title_ar, view.title_en),
            '<div class="doc-badge-row">'
            f'<span class="bi-ar">{_esc(view.badge_ar)}</span>'
            f'<span class="bi-en">{_esc(view.badge_en)}</span></div>',
        ),
        view.meta_rows_html,
    )
    has_qr = bool(view.qr_html)
    if mode == "zatca_sa":
        kind = _ZATCA_KINDS.get(view.invoice_type)
        if kind is None:
            raise ValueError(f"Unsupported ZATCA invoice type '{view.invoice_type}'")
    else:
        kind = "tax_invoice_neutral_qr" if has_qr else "tax_invoice_neutral"
    body = (
        header
        + '<div class="parties-grid">'
        + _party_region("seller", view.seller_card)
        + _party_region("buyer", view.buyer_card)
        + "</div>"
        + view.adjustment_html
        + '<table class="lines-table" data-locked-region="lines">'
        + f"<thead><tr>{view.thead_cells}</tr></thead>"
        + f'<tbody>{"".join(view.line_rows_html)}</tbody></table>'
        + '<div class="summary-section">'
        + f'<div class="summary-totals-cell{"" if has_qr else " summary-wide"}" '
        + f'data-locked-region="totals">{view.totals_html}{view.notes_html}</div>'
        + (
            f'<div class="summary-qr-cell" data-locked-region="qr">{view.qr_html}</div>'
            if has_qr else ""
        )
        + "</div>"
        + _footer_region(brand, view.invoice_id)
    )
    return _shell(kind, (view.title_ar, view.title_en), view.invoice_id, brand, body)


# ------------------------------------------------------------------ quote and purchase order
def _need(data: Mapping[str, Any], key: str, errors: list[str]) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        errors.append(f"Missing {key}")
        return ""
    return value.strip()


def _parse_date(value: str, key: str, errors: list[str]) -> date | None:
    if not value:
        return None
    if not _DATE_RE.fullmatch(value):
        errors.append(f"{key} '{value}' must be 'YYYY-MM-DD'")
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        errors.append(f"{key} '{value}' is not a real date")
        return None


def _check_party(data: Mapping[str, Any], key: str, errors: list[str]) -> None:
    party = data.get(key)
    if not isinstance(party, Mapping) or not str(party.get("name") or "").strip():
        errors.append(f"{key} name is required")


def _lacks_vat_rate(line: Mapping[str, Any]) -> bool:
    """A line without its rate would print 0% while the totals carry VAT (round 6, ERP-037)."""
    rate = line.get("vat_rate")
    return rate is None or (isinstance(rate, str) and not rate.strip())


def _check_vat_rates(lines: Any, errors: list[str]) -> None:
    if not isinstance(lines, list):
        return  # the amount check refuses it
    for idx, line in enumerate(lines, start=1):
        if isinstance(line, Mapping) and _lacks_vat_rate(line):
            errors.append(f"Line {idx}: vat_rate is required")


def _check_lines(data: Mapping[str, Any], errors: list[str]) -> None:
    lines = data.get("lines")
    if not isinstance(lines, list) or not lines:
        errors.append("At least one line is required")
        return
    for idx, line in enumerate(lines, start=1):
        if not isinstance(line, Mapping):
            errors.append(f"Line {idx}: must be a mapping")
            continue
        if not str(line.get("description") or "").strip():
            errors.append(f"Line {idx}: description is required")
        if _lacks_vat_rate(line):
            errors.append(f"Line {idx}: vat_rate is required")
        for field, minimum_exclusive in (("quantity", True), ("unit_price", False)):
            try:
                number = _to_dec(line.get(field), f"Line {idx} {field}")
                if (number <= _ZERO) if minimum_exclusive else (number < _ZERO):
                    errors.append(f"Line {idx}: {field} must be "
                                  f"{'positive' if minimum_exclusive else 'not negative'}")
            except ValueError as exc:
                errors.append(str(exc))


def _check_totals(data: Mapping[str, Any], errors: list[str]) -> None:
    totals = data.get("totals")
    if not isinstance(totals, Mapping) or not totals:
        errors.append("Missing totals")
        return
    try:
        taxable = _to_dec(totals.get("total_taxable_amount"), "total_taxable_amount")
        vat = _to_dec(totals.get("total_vat_amount"), "total_vat_amount")
        grand = _to_dec(totals.get("grand_total"), "grand_total")
    except ValueError as exc:
        errors.append(str(exc))
        return
    for label, value in (("Total taxable amount", taxable), ("Total VAT amount", vat),
                         ("Grand total", grand)):
        if value < _ZERO:
            errors.append(f"{label} cannot be negative")
    if taxable + vat != grand:
        errors.append(f"Engine totals disagree: taxable {taxable} + VAT {vat} != grand total {grand}")


def _terms(data: Mapping[str, Any]) -> list[str]:
    raw = data.get("terms")
    if raw is None or raw == "" or raw == []:
        return []
    items = [raw] if isinstance(raw, str) else raw
    if not isinstance(items, list) or len(items) > _MAX_TERMS:
        raise ValueError(f"terms must be text or a list of at most {_MAX_TERMS} items")
    out = []
    for item in items:
        if not isinstance(item, str) or len(item) > _MAX_TERM_CHARS:
            raise ValueError(f"each term must be text of at most {_MAX_TERM_CHARS} characters")
        if item.strip():
            out.append(item.strip())
    return out


def _lines_region(lines: list[Mapping[str, Any]], checked: CheckedAmounts, *, with_vat: bool = True) -> str:
    places = checked.precision
    rows = []
    for idx, (line, row) in enumerate(zip(lines, checked.lines), start=1):
        desc_en = str(line.get("description") or "").strip()
        desc_ar = str(line.get("description_ar") or "").strip()
        desc = f'<div class="item-desc-en">{_esc(desc_en)}</div>'
        if desc_ar and desc_ar != desc_en:
            desc = f'<div class="item-desc-ar">{_esc(desc_ar)}</div>' + desc
        rows.append(
            "<tr>"
            f'<td class="num-col">{_ltr(idx)}</td>'
            f'<td class="code-col">{_ltr(str(line.get("item_code") or "").strip() or "-")}</td>'
            f'<td class="desc-col">{desc}</td>'
            f'<td class="num-col">{_ltr(_fmt_qty(row.quantity))}</td>'
            f'<td class="num-col">{_ltr(format_unit_price(row.unit_price, places))}</td>'
            f'<td class="num-col">{_ltr(format_amount(row.shown_discount, places))}</td>'
            + (f'<td class="num-col">{_ltr(_fmt_pct(row.vat_rate))}</td>' if with_vat else "")
            + f'<td class="num-col">{_ltr(format_amount(row.amount, places))}</td>'
            "</tr>"
        )
    head = _lines_head(["line_no", "item_code", "description", "quantity", "unit_price", "discount",
                        *(["vat_rate"] if with_vat else []), "line_amount"])
    return (
        '<table class="lines-table" data-locked-region="lines">'
        f'<thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
    )


def _totals_region(currency: str, checked: CheckedAmounts, *, with_vat: bool = True) -> str:
    return (
        '<div class="summary-section"><div class="summary-totals-cell summary-wide" '
        'data-locked-region="totals">'
        f'{_totals_table(checked, currency, with_vat=with_vat)}'
        "</div></div>"
    )


def _terms_region(data: Mapping[str, Any]) -> str:
    terms = _terms(data)
    body = "".join(f"<div>{_esc(t)}</div>" for t in terms) or (
        f'<div class="bi-row muted">{_bi("no_terms")}</div>'
    )
    notes = str(data.get("notes") or "").strip()
    notes_html = (
        _text_block("notes-box", "notes", f'<div class="notes-body">{_esc(notes)}</div>')
        if notes else ""
    )
    return (
        '<div class="terms-region" data-locked-region="terms">'
        + _text_block("terms-box", "terms", f'<div class="terms-body">{body}</div>')
        + notes_html + "</div>"
    )


def _validate_commercial(data: Mapping[str, Any], *, id_key: str, due_key: str,
                         parties: tuple[str, ...]
                         ) -> tuple[str, str, str, str, CheckedAmounts]:
    """Check the snapshot ``data``; the caller prints only from ``checked.document``."""
    errors: list[str] = []
    doc_id = _need(data, id_key, errors)
    issue = _need(data, "issue_date", errors)
    due = _need(data, due_key, errors)
    currency = _need(data, "currency", errors)
    issue_date = _parse_date(issue, "issue_date", errors)
    due_date = _parse_date(due, due_key, errors)
    if issue_date and due_date and due_date < issue_date:
        errors.append(f"{due_key} cannot be before issue_date")
    for party in parties:
        _check_party(data, party, errors)
    _check_lines(data, errors)
    _check_totals(data, errors)
    checked = check_amounts(data, errors)
    if errors or checked is None:
        raise ValueError("; ".join(dict.fromkeys(errors)))
    return doc_id, issue, due, currency, checked


def _hijri_rows(issue: str, locale: dict[str, Any] | None,
                compliance_profile: dict[str, Any] | None,
                label_key: str = "hijri_date") -> list[tuple[tuple[str, str], str]]:
    """The numeric Hijri row of a quote, purchase order or delivery note date, or no row.

    The date is the Gregorian ``issue_date`` (label ``hijri_date``) or, on a quote or purchase
    order, its ``valid_until`` or ``required_by`` (ERP-019 slice 2: ``label_key`` names the
    row's own label). The Gregorian date stays the date of record (RULES 31); a payload value is
    never read, and nothing is added to or taken from a date. Off unless the settings enable it, and unusable settings raise.
    As on the tax invoice, a date the calendar cannot give (outside the Umm al-Qura range, or no
    converter) omits the row and logs why: the document stays valid on its Gregorian date.
    """
    locale = {} if locale is None else locale
    profile = {} if compliance_profile is None else compliance_profile
    enabled = display_enabled(locale, profile, country_default=False)
    number_system = locale.get("numberSystem", "western")
    localise_digits("", number_system)  # explicit settings errors fail closed
    if not enabled:
        return []
    try:
        hijri = _printable_hijri(issue)
    except HijriDateError as error:
        if error.code not in ("calendar_unavailable", "calendar_range"):
            raise
        _log.warning("Hijri date omitted from a commercial document print: %s", error.code)
        return []
    return [(_pair(label_key), _ltr_hijri(hijri, number_system))]


@in_print_context
def render_branded_quote_html(
    quote_data: Mapping[str, Any],
    *,
    branding: Any = None,
    entitlements: Mapping[str, Any] | None = None,
    locale: dict[str, Any] | None = None,
    compliance_profile: dict[str, Any] | None = None,
) -> str:
    """Tenant-branded bilingual quotation (not a tax invoice; no QR).

    ``locale`` and ``compliance_profile`` turn on the Hijri issue and due dates (ERP-019).
    """
    brand = resolve_document_branding(branding, entitlements=entitlements)
    quote_id, issue, valid_until, currency, checked = _validate_commercial(
        snapshot_document(quote_data), id_key="quote_id", due_key="valid_until",
        parties=("seller", "buyer")
    )
    quote_data = checked.document
    status = quote_data.get("status")
    pill = ""
    if status is not None:
        if status not in QUOTE_STATUSES:
            raise ValueError(f"status must be one of {sorted(QUOTE_STATUSES)}")
        token, icon, label_key = QUOTE_STATUSES[status]
        pill = (
            f'<div><span class="status-pill status-{token}">'
            f'<span class="status-icon" aria-hidden="true">{icon}</span>'
            f"{_bi('status')}: {_bi(label_key)}</span></div>"
        )
    meta = [
        (_pair("quote_number"), _ltr(quote_id)),
        (_pair("issue_date"), _ltr(issue)),
        *_hijri_rows(issue, locale, compliance_profile),
        (_pair("valid_until"), _ltr(valid_until)),
        *_hijri_rows(valid_until, locale, compliance_profile, "valid_until_hijri"),
    ]
    reference = str(quote_data.get("reference") or "").strip()
    if reference:
        meta.append((_pair("customer_reference"), _ltr(reference)))
    meta.append((_pair("currency"), _ltr(currency)))
    body = (
        _header_region(brand, _title_rows(_pair("quote_title"), pill), _meta_rows(meta))
        + '<div class="parties-grid">'
        + _party_region("seller", _render_party_card(*_pair("seller"), quote_data["seller"]))
        + _party_region("buyer", _render_party_card(*_pair("customer"), quote_data["buyer"]))
        + "</div>"
        + _lines_region(quote_data["lines"], checked)
        + _totals_region(currency, checked)
        + _terms_region(quote_data)
        + _footer_region(brand, quote_id)
    )
    return _shell("quote", _pair("quote_title"), quote_id, brand, body)


@in_print_context
def render_branded_purchase_order_html(
    po_data: Mapping[str, Any],
    *,
    branding: Any = None,
    entitlements: Mapping[str, Any] | None = None,
    locale: dict[str, Any] | None = None,
    compliance_profile: dict[str, Any] | None = None,
) -> str:
    """Tenant-branded bilingual purchase order (not a tax invoice; no QR).

    ``locale`` and ``compliance_profile`` turn on the Hijri issue and due dates (ERP-019).
    """
    brand = resolve_document_branding(branding, entitlements=entitlements)
    po_id, issue, required_by, currency, checked = _validate_commercial(
        snapshot_document(po_data), id_key="po_id", due_key="required_by",
        parties=("buyer", "supplier")
    )
    po_data = checked.document
    meta = [
        (_pair("po_number"), _ltr(po_id)),
        (_pair("issue_date"), _ltr(issue)),
        *_hijri_rows(issue, locale, compliance_profile),
        (_pair("required_by"), _ltr(required_by)),
        *_hijri_rows(required_by, locale, compliance_profile, "required_by_hijri"),
    ]
    payment_terms = str(po_data.get("payment_terms") or "").strip()
    if payment_terms:
        meta.append((_pair("payment_terms"), _esc(payment_terms)))
    meta.append((_pair("currency"), _ltr(currency)))
    delivery = po_data.get("delivery")
    if delivery is not None and not isinstance(delivery, Mapping):
        raise ValueError("delivery must be a mapping")
    delivery_card = _render_party_card(
        *_pair("delivery_address"), delivery or None,
        fallback_none_ar=_pair("delivery_unspecified")[0],
        fallback_none_en=_pair("delivery_unspecified")[1],
    )
    body = (
        _header_region(brand, _title_rows(_pair("po_title"), ""), _meta_rows(meta))
        + '<div class="parties-grid">'
        + _party_region("buyer", _render_party_card(*_pair("buyer"), po_data["buyer"]))
        + _party_region("supplier", _render_party_card(*_pair("supplier"), po_data["supplier"]))
        + "</div>"
        + f'<div class="delivery-box" data-locked-region="delivery">{delivery_card}</div>'
        + _lines_region(po_data["lines"], checked)
        + _totals_region(currency, checked)
        + _terms_region(po_data)
        + _footer_region(brand, po_id)
    )
    return _shell("purchase_order", _pair("po_title"), po_id, brand, body)


# ------------------------------------------------------------------ UAE plain invoice (CMP-046, card 32)
# A UAE company without a TRN prints an invoice that carries no VAT as a plain invoice. The page refuses
# VAT in any form by itself, whatever its caller checked; the posting check and the router read the
# invoice record (``uae_invoice_facts.carries_vat``). Not a tax invoice: no such words, no tax number
# line (a buyer's TRN too is left off), no VAT column, rate or total. To be confirmed by a UAE tax
# adviser before the first real customer (UNVERIFIED reading, ADR-0183 point 7).
_PLAIN_KIND = "plain_invoice_ae"
_PLAIN_REFUSED_KEYS = ("preceding_invoice_reference", "amendment_reason", "notes", "terms", "qr_code_tlv")
_PLAIN_REFUSED_FLAGS = ("reverse_charge", "raised_by_buyer", "agent_supply", "implementing_state_supply",
                        "profit_margin_scheme")
_PLAIN_ADDRESS_KEYS = ("street", "district", "city")
# Invisible marks that change the order text shows in, or hide a break inside a word, left off the printed texts
# of this page before it is checked and printed (PR 1186 review Low 5): the direction embeddings, overrides and
# isolates, the zero-width space, the word joiner and the byte order mark. Only the free texts are cleaned (the
# invoice number, the parties' names and address lines, each line's item code and descriptions); a number, a
# date, a currency, a VAT field or the supplier's TRN holding one is still refused as before (the customer's TRN is
# left off the page). This page does not clean a country; on the print path the router has already taken these marks
# and U+061C off both parties' countries (``uae_invoice_routing._plain_print_view``); the supplier's must still read
# as the UAE, in the router's check, which ignores such marks (PR 1186 fix-check). A cleaned invoice number or name
# prints without its marks, so it can differ from the record's. The
# joiners Arabic and Persian need (U+200C, U+200D) and the direction marks (U+200E, U+200F) stay. The brand name
# comes from the branding check every page shares and is not cleaned here. Other pages still print what they are
# given.
_HIDDEN_MARKS = dict.fromkeys(map(ord, "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u200b\u2060\ufeff"))
_PRINTED_PARTY_KEYS = ("name", "name_ar")
_PRINTED_ADDRESS_KEYS = ("street", "district", "city", "street_ar", "district_ar", "city_ar", "building_no",
                         "postal_code")
_PRINTED_LINE_KEYS = ("item_code", "description", "description_ar")


def _clean(container: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: value.translate(_HIDDEN_MARKS) if key in keys and isinstance(value, str) else value
            for key, value in container.items()}


def _without_hidden_marks(snapshot: dict[str, Any]) -> dict[str, Any]:
    """The snapshot (plain dicts and lists, ``snapshot_document``) with its free texts cleaned."""
    data = _clean(snapshot, ("invoice_id",))
    for key in ("seller", "buyer"):
        party = data.get(key)
        if isinstance(party, dict):
            party = _clean(party, _PRINTED_PARTY_KEYS)
            if isinstance(party.get("address"), dict):
                party["address"] = _clean(party["address"], _PRINTED_ADDRESS_KEYS)
            data[key] = party
    if isinstance(data.get("lines"), list):
        data["lines"] = [_clean(line, _PRINTED_LINE_KEYS) if isinstance(line, dict) else line
                         for line in data["lines"]]
    return data


def _check_plain(data: Mapping[str, Any], errors: list[str]) -> None:
    if str(data.get("transaction_type") or "").strip().lower() != "invoice":
        errors.append("a plain invoice is an invoice, not a note")
    if str(data.get("currency") or "").strip().upper() != _UAE_CURRENCY:
        errors.append("a UAE plain invoice is in AED")
    for key in _PLAIN_REFUSED_KEYS:
        if data.get(key) not in (None, ""):
            errors.append(f"{key} is not printed on a plain invoice; it is refused")
    for key in _PLAIN_REFUSED_FLAGS:
        if data.get(key) is True:
            errors.append(f"{key} is not a plain invoice")
    for key in ("seller", "buyer"):
        party = data.get(key)
        address = party.get("address") if isinstance(party, Mapping) else None
        if not isinstance(address, Mapping) or not str(party.get("name") or "").strip() or not any(
                any(c.isalnum() for c in str(address.get(k) or "")) for k in _PLAIN_ADDRESS_KEYS):
            errors.append(f"{key} name and address (a street, district or city in English) are required")
    seller = data.get("seller")
    if isinstance(seller, Mapping) and str(seller.get("vat_number") or "").strip():
        errors.append("a supplier with a TRN prints a tax invoice, not a plain invoice")
    lines = data.get("lines")
    for idx, line in enumerate(lines if isinstance(lines, list) else [], start=1):
        if not isinstance(line, Mapping):
            continue  # refused by check_amounts
        if not str(line.get("description") or "").strip():
            errors.append(f"Line {idx}: description is required")
        rate = line.get("vat_rate")
        if rate not in (None, "") and (_to_dec(rate, f"Line {idx} vat_rate") != _ZERO
                                       or _to_dec(rate, f"Line {idx} vat_rate").is_signed()):
            errors.append(f"Line {idx}: a plain invoice carries no VAT rate")
        for key in ("vat_category", "exemption_reason_code", "exemption_reason_text"):
            if line.get(key) not in (None, ""):
                errors.append(f"Line {idx}: a plain invoice carries no {key}")


@in_print_context
def render_branded_uae_plain_invoice_html(
    invoice_data: Mapping[str, Any],
    *,
    branding: Any = None,
    entitlements: Mapping[str, Any] | None = None,
) -> str:
    """The branded plain invoice of a UAE company without a TRN, locked as ``plain_invoice_ae``.

    The payload is the UAE tax invoice's (``uae_invoice_routing``). Every number is the engine's,
    checked by ``check_amounts``; the VAT total must be exactly 0 and is never printed. Fails closed.
    """
    brand = resolve_document_branding(branding, entitlements=entitlements)
    snapshot = _without_hidden_marks(snapshot_document(invoice_data))  # on the copy: the caller's data is read once
    errors: list[str] = []
    invoice_id = _need(snapshot, "invoice_id", errors)
    issue = _need(snapshot, "issue_date", errors)
    _parse_date(issue, "issue_date", errors)
    try:
        _check_plain(snapshot, errors)
    except ValueError as exc:  # an unreadable line rate
        errors.append(str(exc))
    _check_totals(snapshot, errors)  # present, not negative, taxable + VAT = grand total
    checked = check_amounts(snapshot, errors, tax_invoice=True) if not errors else None
    if checked is not None and (checked.vat != _ZERO or checked.vat.is_signed()):
        errors.append(f"Total VAT {checked.vat} must be 0 on a plain invoice")
    if checked is not None and not errors:
        # The whole invoice discount, exactly: what the lines carry plus any row. ``check_amounts`` allows the
        # lines one unit off on a grand-total basis (for a VAT share), which a plain invoice has none of. A
        # comparison only; nothing printed is computed here.
        stated = snapshot["totals"].get(DOCUMENT_DISCOUNT_FIELD) or snapshot.get(DOCUMENT_DISCOUNT_FIELD)
        if checked.allocated + checked.discount != _to_dec(stated or 0, DOCUMENT_DISCOUNT_FIELD):
            errors.append(f"the lines and rows carry {checked.allocated + checked.discount} of the invoice "
                          f"discount {stated}; a plain invoice shows all of it")
    if errors or checked is None:
        raise ValueError("; ".join(dict.fromkeys(errors)))
    from .uae_tax_invoice import _party_card  # that module imports this one

    data = checked.document
    title = _pair("plain_invoice_title")
    meta = [(_pair("invoice_number"), _ltr(invoice_id)), (_pair("issue_date"), _ltr(issue)),
            (_pair("currency"), _ltr(_UAE_CURRENCY))]
    body = (
        _header_region(brand, _title_rows(title, ""), _meta_rows(meta))
        + '<div class="parties-grid">'
        + _party_region("seller", _party_card(_pair("seller"), {**data["seller"], "vat_number": None}))
        + _party_region("buyer", _party_card(_pair("customer"), {**data["buyer"], "vat_number": None}))
        + "</div>"
        + _lines_region(data["lines"], checked, with_vat=False)
        + _totals_region(_UAE_CURRENCY, checked, with_vat=False)
        + _footer_region(brand, invoice_id)
    )
    return _shell(_PLAIN_KIND, title, invoice_id, brand, body)


__all__ = [
    "DOCUMENT_LABELS",
    "UaeTaxInvoiceModeUnavailable",
    "render_branded_purchase_order_html",
    "render_branded_quote_html",
    "render_branded_tax_invoice_html",
    "render_branded_uae_plain_invoice_html",
]
