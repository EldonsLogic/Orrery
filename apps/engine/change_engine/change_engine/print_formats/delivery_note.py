"""Tenant-branded bilingual delivery note HTML (ERP-025 slice 1).

Built like the quotation and purchase order in ``branded_documents``: the same page shell,
stylesheet, header, party cards, terms and footer. It records goods handed over, so it prints
quantities only: no prices, tax, totals or QR, and it is not a tax invoice. Price fields in the
payload are never read.

The locked layout spec lives here and is checked by the ``document_layout`` verifier. The kind is
not in ``document_layout.DOCUMENT_KINDS`` yet, so check a delivery note with
``verify_delivery_note_layout``, not ``verify_locked_layout``.

The title and number labels are UNREVIEWED Arabic (ADR-0033; see ``document_labels``), so outside
dev and test every delivery note is refused.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping

from .bilingual_tax_invoice import _esc, _fmt_qty, _ltr, _render_party_card
from .brand_tokens import resolve_document_branding
from .branded_documents import (
    _check_party,
    _footer_region,
    _header_region,
    _hijri_rows,
    _lines_head,
    _meta_rows,
    _need,
    _pair,
    _parse_date,
    _party_region,
    _terms_region,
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
from .document_reconciliation import _number, in_print_context, snapshot_document

_KIND = "delivery_note"
_SPEC = _Spec(
    ("header", "seller", "buyer", "delivery", "lines", "terms", "footer"),
    {
        "header": _ar("delivery_note_number", "issue_date"),
        "seller": _ar("seller"),
        "buyer": _ar("customer"),
        "delivery": _ar("delivery_address"),
        "lines": _ar("item_code", "description", "quantity"),
        "terms": _ar("terms"),
    },
)


def verify_delivery_note_layout(document_html: str) -> list[str]:
    """Every deviation from the locked delivery note layout (empty means compliant)."""
    try:
        return _verify(document_html, _KIND, _SPEC)
    except RecursionError:  # hostile nesting depth: fail closed
        return ["document is nested too deeply to verify"]


def _quantities(lines: Any, errors: list[str]) -> list[Decimal]:
    """Each line's quantity, range-checked as on priced documents; errors are collected."""
    if not isinstance(lines, list) or not lines:
        errors.append("At least one line is required")
        return []
    quantities = []
    for idx, line in enumerate(lines, start=1):
        if not isinstance(line, Mapping):
            errors.append(f"Line {idx}: must be a mapping")
            continue
        if not str(line.get("description") or "").strip():
            errors.append(f"Line {idx}: description is required")
        quantity = _number(line.get("quantity"), f"Line {idx} quantity", errors)
        if quantity is None:
            continue
        if quantity <= 0:
            errors.append(f"Line {idx}: quantity must be positive")
        quantities.append(quantity)
    return quantities


def _lines_region(lines: list[Mapping[str, Any]], quantities: list[Decimal]) -> str:
    rows = []
    for idx, (line, quantity) in enumerate(zip(lines, quantities), start=1):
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
            f'<td class="num-col">{_ltr(_fmt_qty(quantity))}</td>'
            "</tr>"
        )
    head = _lines_head(["line_no", "item_code", "description", "quantity"])
    return (
        '<table class="lines-table" data-locked-region="lines">'
        f'<thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
    )


@in_print_context
def render_branded_delivery_note_html(
    delivery_note_data: Mapping[str, Any],
    *,
    branding: Any = None,
    entitlements: Mapping[str, Any] | None = None,
    locale: dict[str, Any] | None = None,
    compliance_profile: dict[str, Any] | None = None,
) -> str:
    """Tenant-branded bilingual delivery note.

    Needs ``delivery_note_id``, ``issue_date``, ``seller``, ``buyer`` and ``lines`` (each with a
    ``description`` and a positive ``quantity``); ``delivery``, ``reference``, ``terms`` and
    ``notes`` are optional. ``locale`` and ``compliance_profile`` turn on the Hijri issue date
    (ERP-019).
    """
    brand = resolve_document_branding(branding, entitlements=entitlements)
    data = snapshot_document(delivery_note_data)
    errors: list[str] = []
    note_id = _need(data, "delivery_note_id", errors)
    issue = _need(data, "issue_date", errors)
    _parse_date(issue, "issue_date", errors)
    for party in ("seller", "buyer"):
        _check_party(data, party, errors)
    quantities = _quantities(data.get("lines"), errors)
    delivery = data.get("delivery")
    if delivery is not None and not isinstance(delivery, Mapping):
        errors.append("delivery must be a mapping")
    if errors:
        raise ValueError("; ".join(errors))

    title = _pair("delivery_note_title")
    meta = [
        (_pair("delivery_note_number"), _ltr(note_id)),
        (_pair("issue_date"), _ltr(issue)),
        *_hijri_rows(issue, locale, compliance_profile),
    ]
    reference = str(data.get("reference") or "").strip()
    if reference:
        meta.append((_pair("customer_reference"), _ltr(reference)))
    delivery_card = _render_party_card(
        *_pair("delivery_address"), delivery or None,
        fallback_none_ar=_pair("delivery_unspecified")[0],
        fallback_none_en=_pair("delivery_unspecified")[1],
    )
    body = (
        _header_region(brand, _title_rows(title, ""), _meta_rows(meta))
        + '<div class="parties-grid">'
        + _party_region("seller", _render_party_card(*_pair("seller"), data["seller"]))
        + _party_region("buyer", _render_party_card(*_pair("customer"), data["buyer"]))
        + "</div>"
        + f'<div class="delivery-box" data-locked-region="delivery">{delivery_card}</div>'
        + _lines_region(data["lines"], quantities)
        + _terms_region(data)
        + _footer_region(brand, note_id)
    )
    document = render_document_shell(
        kind=_KIND,
        title_html=f"{_esc(title[0])} / {_esc(title[1])} — {_esc(note_id)}",
        token_block=render_token_block(brand.primary_color, brand.accent_color),
        body_html=body,
    )
    problems = verify_delivery_note_layout(document)
    if problems:
        raise LockedLayoutViolation(problems)
    return document


__all__ = ["render_branded_delivery_note_html", "verify_delivery_note_layout"]
