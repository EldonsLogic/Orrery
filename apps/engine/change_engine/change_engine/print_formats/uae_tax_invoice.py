"""UAE tax invoice layout for the tenant-branded invoice (CMP-046, Q-553).

Source: Cabinet Decision No. 52 of 2017 (VAT Executive Regulation) Art. 59, as amended, in the
Ministry of Finance consolidated text, English (marked "not an official translation") and Arabic,
accessed 2026-12-16; URLs, page numbers and file hashes are in docs/compliance/uae-tax-invoice.md.

This slice prints only the full tax invoice of Art. 59(1), which Art. 59(4) makes valid wherever a
tax invoice is required: the words "Tax Invoice" (a); supplier name, address and TRN (b); recipient
name and address, and its TRN when it has one (c); the invoice number (d); issue date (e); supply
date when it differs (f); per line description, unit price, quantity, tax rate and amount (g, h);
any discount (i); gross amount (j) and tax (k), all in AED. Recipient name and address are required
even without a TRN: the Arabic text of (c) reads that way, and it is the stricter reading.

Refused with a stable code until a later slice builds them: the simplified tax invoice (its AED
10,000 limit in Art. 59(5)(b) belongs in the country pack, and Art. 59(16) switches it off under
e-invoicing), any currency but AED (Art. 59(1)(h), (j), (k) need the engine's AED amounts and the
exchange rate; this renderer never converts), reverse charge (Art. 59(1)(l)), invoices raised by
the buyer (Art. 59(9)) and tax credit or debit notes (Art. 60).

Every number is the engine's, checked by ``check_amounts`` (ADR-0031). New Arabic labels are
unreviewed (ADR-0033): outside dev and test this layout is refused until a native speaker approves
them. The locked layout wins over tenant branding (ADR-0014).
"""

from __future__ import annotations

from typing import Any, Mapping

from .bilingual_tax_invoice import (
    BILINGUAL_LABELS,
    _UAE_CURRENCY,
    _country,
    _esc,
    _is_uae_seller,
    _ltr,
)
from .brand_tokens import resolve_document_branding
from .branded_documents import (
    _check_lines,
    _check_totals,
    _footer_region,
    _header_region,
    _lines_region,
    _meta_rows,
    _need,
    _pair,
    _parse_date,
    _party_region,
    _shell,
    _title_rows,
    _totals_region,
)
from .document_reconciliation import check_amounts, in_print_context, snapshot_document

KIND = "tax_invoice_ae"
# Address fields that make an address more than a country (Art. 59(1)(b), (c) ask for one).
_ADDRESS_KEYS = ("building_no", "street", "district", "city", "street_ar", "district_ar", "city_ar")


class UaeTaxInvoiceRefused(ValueError):
    """A UAE invoice this layout does not print yet, or a supplier outside the UAE."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _refuse_unbuilt_cases(data: Mapping[str, Any]) -> None:
    tx_type = _text(data.get("transaction_type")).lower() or "invoice"
    if tx_type in ("credit_note", "debit_note"):
        raise UaeTaxInvoiceRefused("uae_tax_note_unsupported",
                                   "UAE tax credit and debit notes (Art. 60) are not built yet")
    if _text(data.get("invoice_type")).lower() == "simplified":
        raise UaeTaxInvoiceRefused("uae_simplified_tax_invoice_unsupported",
                                   "the UAE simplified tax invoice (Art. 59(2), (5)) is not built "
                                   "yet; print the full tax invoice")
    currency = _country(data.get("currency"))
    if currency and currency != _UAE_CURRENCY:
        raise UaeTaxInvoiceRefused("uae_tax_invoice_currency_unsupported",
                                   "only AED invoices print as UAE tax invoices for now")
    if data.get("reverse_charge"):
        raise UaeTaxInvoiceRefused("uae_reverse_charge_unsupported",
                                   "reverse-charge invoices (Art. 59(1)(l)) are not built yet")
    if data.get("raised_by_buyer"):
        raise UaeTaxInvoiceRefused("uae_buyer_raised_invoice_unsupported",
                                   "invoices raised by the buyer (Art. 59(9)) are not built yet")
    if not _is_uae_seller(data.get("seller")):
        raise UaeTaxInvoiceRefused("uae_tax_invoice_supplier_not_in_uae",
                                   "the supplier's country must be the UAE")


def _check_party(data: Mapping[str, Any], key: str, need_trn: bool, errors: list[str]) -> None:
    party = data.get(key)
    if not isinstance(party, Mapping):
        errors.append(f"{key} is required")
        return
    if not _text(party.get("name")):
        errors.append(f"{key} name is required")
    address = party.get("address")
    if not isinstance(address, Mapping) or not any(_text(address.get(k)) for k in _ADDRESS_KEYS):
        errors.append(f"{key} address is required")
    if need_trn and not _text(party.get("vat_number")):
        errors.append(f"{key} TRN is required")


def _validate(data: Mapping[str, Any], errors: list[str]) -> tuple[str, str, str | None]:
    invoice_id = _need(data, "invoice_id", errors)
    issue = _need(data, "issue_date", errors)
    issue_date = _parse_date(issue, "issue_date", errors)
    supply = _text(data.get("supply_date"))
    supply_date = _parse_date(supply, "supply_date", errors) if supply else None
    if _text(data.get("invoice_type")).lower() != "standard":
        errors.append("invoice_type must be 'standard'")
    if (_text(data.get("transaction_type")).lower() or "invoice") != "invoice":
        errors.append("transaction_type must be 'invoice'")
    if not _text(data.get("currency")):
        errors.append("Missing currency")
    if data.get("qr_code_tlv"):
        errors.append("a UAE tax invoice carries no QR code")
    if data.get("reverse_charge") is not False:
        # Fail closed: a reverse-charge supply printed without the Art. 59(1)(l) statement would
        # look valid, so the caller must state that the recipient does not account for the tax.
        errors.append("reverse_charge must be stated as false")
    _check_party(data, "seller", True, errors)
    _check_party(data, "buyer", False, errors)
    _check_lines(data, errors)  # description, VAT rate, positive quantity, price not negative
    _check_totals(data, errors)  # totals present, not negative, taxable + VAT = grand total
    shown_supply = supply if supply_date and issue_date and supply_date != issue_date else None
    return invoice_id, issue, shown_supply


def _address_text(address: Mapping[str, Any]) -> tuple[str, str]:
    ar = [_text(address.get(f"{k}_ar")) or _text(address.get(k))
          for k in ("street", "district", "city")]
    en = [_text(address.get(k)) for k in ("street", "district", "city")]
    building, postal, country = (_text(address.get(k))
                                 for k in ("building_no", "postal_code", "country_code"))
    return ("، ".join(p for p in (building, *ar, postal, country) if p),
            ", ".join(p for p in (building, *en, postal, country) if p))


def _detail(label: tuple[str, str], ar_html: str, en_html: str) -> str:
    return (
        '<div class="detail-row">'
        f'<span class="bi-ar">{_esc(label[0])}: {ar_html}</span>'
        f'<span class="bi-en">{_esc(label[1])}: {en_html}</span></div>'
    )


def _party_card(title: tuple[str, str], party: Mapping[str, Any]) -> str:
    """Name, TRN (labelled as the regulation names it) and address of one party."""
    name_en = _text(party.get("name"))
    name_ar = _text(party.get("name_ar")) or name_en
    rows = [
        '<div class="party-name bi-row">'
        f'<span class="bi-ar">{_esc(name_ar)}</span><span class="bi-en">{_esc(name_en)}</span></div>'
    ]
    trn = _text(party.get("vat_number"))
    if trn:
        rows.append(_detail(_pair("trn"), _ltr(trn), _ltr(trn)))
    addr_ar, addr_en = _address_text(party["address"])
    rows.append(_detail(BILINGUAL_LABELS["address"], _esc(addr_ar), _esc(addr_en)))
    return (
        '<div class="party-card">'
        f'<div class="card-header"><span class="bi-ar">{_esc(title[0])}</span>'
        f'<span class="bi-en">{_esc(title[1])}</span></div>'
        f'<div class="card-body">{"".join(rows)}</div></div>'
    )


@in_print_context
def render_branded_uae_tax_invoice_html(
    invoice_data: Mapping[str, Any],
    *,
    branding: Any = None,
    entitlements: Mapping[str, Any] | None = None,
) -> str:
    """The branded UAE full tax invoice (Art. 59(1)), locked as ``tax_invoice_ae``; fails closed."""
    brand = resolve_document_branding(branding, entitlements=entitlements)
    snapshot = snapshot_document(invoice_data)
    _refuse_unbuilt_cases(snapshot)
    errors: list[str] = []
    invoice_id, issue, supply = _validate(snapshot, errors)
    # The tax invoice check: 2 decimals, and no line amount the engine did not supply is rounded
    # here. Its one deferred case (taxable + VAT != grand total) is refused above by _check_totals.
    checked = check_amounts(snapshot, errors, tax_invoice=True) if not errors else None
    if errors or checked is None:
        raise ValueError("; ".join(dict.fromkeys(errors)))
    data = checked.document
    title = _pair("uae_tax_invoice_title")
    meta = [(_pair("invoice_number"), _ltr(invoice_id)), (_pair("issue_date"), _ltr(issue))]
    if supply:
        meta.append((_pair("supply_date"), _ltr(supply)))
    meta.append((_pair("currency"), _ltr(_UAE_CURRENCY)))
    body = (
        _header_region(brand, _title_rows(title, ""), _meta_rows(meta))
        + '<div class="parties-grid">'
        + _party_region("seller", _party_card(BILINGUAL_LABELS["seller"], data["seller"]))
        + _party_region("buyer", _party_card(BILINGUAL_LABELS["customer"], data["buyer"]))
        + "</div>"
        + _lines_region(data["lines"], checked)
        + _totals_region(_UAE_CURRENCY, checked)
        + _footer_region(brand, invoice_id)
    )
    return _shell(KIND, title, invoice_id, brand, body)


__all__ = ["KIND", "UaeTaxInvoiceRefused", "render_branded_uae_tax_invoice_html"]
