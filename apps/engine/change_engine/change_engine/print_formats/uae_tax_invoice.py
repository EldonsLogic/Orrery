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
the buyer (Art. 59(9)), agent invoices (Art. 59(11)), supplies treated as made in an Implementing
State (Art. 59(12)), sales under the profit margin scheme (Executive Regulation Art. 29(7) asks for an
invoice without the VAT amount, which this layout prints; ADR-0142 point 7, the wording is a question for
the lawyer) and tax credit or debit notes (Art. 60). The caller states each of those flags
as false, the supply date and whether the recipient is registered: nothing is assumed.

Every number is the engine's, checked by ``check_amounts`` (ADR-0031). The total VAT is also
compared with the line amounts x their rates and refused, never corrected, when it differs by more
than one minor unit (PR 759 round 1, H1). The TRN pattern comes from the caller, which reads it
from the AE country pack (ADR-0015). New Arabic labels are unreviewed (ADR-0033): outside dev
and test this layout is refused until a native speaker approves them. The locked layout wins over
tenant branding (ADR-0014).
"""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Any, Mapping

from .bilingual_tax_invoice import (
    BILINGUAL_LABELS,
    _UAE_COUNTRIES,
    _UAE_CURRENCY,
    _UAE_SUBDIVISION_RE,
    _country,
    _country_key,
    _esc,
    _ltr,
    _seller_countries,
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
from .document_reconciliation import (
    _CTX,
    CheckedAmounts,
    _within_one_unit,
    check_amounts,
    in_print_context,
    snapshot_document,
)

KIND = "tax_invoice_ae"
_ZERO = Decimal(0)
_ONE = Decimal(1)
# Address fields that make an address more than a country (Art. 59(1)(b), (c) ask for one). The
# English street, district or city must carry a letter or digit: the English side prints them.
_ADDRESS_KEYS = ("building_no", "street", "district", "city", "street_ar", "district_ar", "city_ar",
                 "postal_code", "country_code", "country", "country_name")
_ENGLISH_ADDRESS_KEYS = ("street", "district", "city")
_PARTY_TEXT_KEYS = ("name", "name_ar", "vat_number", "country_code", "country", "country_name")
# The line VAT categories this slice prints, with the rate each needs (PR 759 round 1, M5):
# S standard rated (a rate above 0), Z zero rated (rate 0). Exempt, out-of-scope, reverse-charge
# and any other treatment is refused until a later slice prints it as the law asks.
_CATEGORIES = ("S", "Z")
# Payload flags for UAE cases this slice does not print. Each must be stated as false (fail
# closed): a true one is refused with its stable code, and anything else is refused as unstated.
_UNBUILT_FLAGS = (
    ("reverse_charge", "uae_reverse_charge_unsupported",
     "reverse-charge invoices (Art. 59(1)(l)) are not built yet"),
    ("raised_by_buyer", "uae_buyer_raised_invoice_unsupported",
     "invoices raised by the buyer (Art. 59(9)) are not built yet"),
    ("agent_supply", "uae_agent_invoice_unsupported",
     "invoices issued by an agent (Art. 59(11)) are not built yet"),
    ("implementing_state_supply", "uae_implementing_state_supply_unsupported",
     "supplies treated as made in an Implementing State (Art. 59(12)) are not built yet"),
    ("profit_margin_scheme", "uae_profit_margin_scheme_unsupported",
     "sales under the profit margin scheme (Art. 29(7)) are not built yet"),
)


def _is_exactly_uae(value: Any) -> bool:
    """True only for a known UAE spelling or an "AE-xx" emirate code (Eldon's review at d58a2481,
    F1). The broader ``_names_uae`` (item 6) keeps refusing neutral prints; here a value that only
    mentions the UAE ("Non-UAE", "Dubai Street, Doha, Qatar") does not let a supplier in."""
    key = _country_key(value)
    return key in _UAE_COUNTRIES or _UAE_SUBDIVISION_RE.fullmatch(key) is not None


class UaeTaxInvoiceRefused(ValueError):
    """A UAE invoice this layout does not print yet, or a supplier outside the UAE."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _field(container: Mapping[str, Any], key: str, label: str, errors: list[str]) -> str:
    """A text field: absent is "", and a present value that is not text is refused (M1)."""
    value = container.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        errors.append(f"{label} must be text")
        return ""
    return value.strip()


def _refuse_unbuilt_cases(data: Mapping[str, Any]) -> None:
    tx_type = _text(data.get("transaction_type")).lower()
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
    for key, code, reason in _UNBUILT_FLAGS:
        # Only a real True is this case; any other value is refused in _validate as not stated
        # as false (PR 759, Eldon's line-by-line item 19): the adapter must send booleans.
        if data.get(key) is True:
            raise UaeTaxInvoiceRefused(code, reason)
    if not any(_is_exactly_uae(v) for v in _seller_countries(data.get("seller"))):
        raise UaeTaxInvoiceRefused("uae_tax_invoice_supplier_not_in_uae",
                                   "the supplier's country must be the UAE")


def _trn_pattern(pattern: Any) -> re.Pattern[str]:
    """The AE pack's ``tax.vatNumberPattern``, passed by the caller (ADR-0015); fails closed."""
    if not isinstance(pattern, str) or not pattern.strip():
        raise ValueError("vat_number_pattern (the AE country pack's tax.vatNumberPattern) is "
                         "required")
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"vat_number_pattern is not a valid pattern: {exc}") from None


def _check_party(data: Mapping[str, Any], key: str, need_trn: bool, trn_re: re.Pattern[str],
                 errors: list[str]) -> None:
    party = data.get(key)
    if not isinstance(party, Mapping):
        errors.append(f"{key} is required")
        return
    values = {k: _field(party, k, f"{key} {k}", errors) for k in _PARTY_TEXT_KEYS}
    if not values["name"]:
        errors.append(f"{key} name is required")
    address = party.get("address")
    if not isinstance(address, Mapping):
        errors.append(f"{key} address is required")
    else:
        parts = {k: _field(address, k, f"{key} address {k}", errors) for k in _ADDRESS_KEYS}
        if not any(any(c.isalnum() for c in parts[k]) for k in _ENGLISH_ADDRESS_KEYS):
            errors.append(f"{key} address is required (a street, district or city in English)")
    trn = values["vat_number"]
    if need_trn and not trn:
        errors.append(f"{key} TRN is required")
    if trn and not trn_re.fullmatch(trn):
        # The value is caller text and can be personal data: it is never echoed (PR 759 L5).
        errors.append(f"{key} TRN does not match the AE pack's vatNumberPattern")


def _check_recipient_registration(data: Mapping[str, Any], errors: list[str]) -> None:
    """Art. 59(1)(c): the recipient's TRN "where registered"; the caller states which (M2).

    Only a real bool counts (PR 759 round 2, M-a): 1, 1.0, 0 or "yes" are refused, so a buyer
    stated as registered never prints without its TRN.
    """
    buyer = data.get("buyer")
    if not isinstance(buyer, Mapping):
        return  # refused by _check_party
    registered = buyer.get("vat_registered")
    has_trn = bool(_text(buyer.get("vat_number")))
    if not isinstance(registered, bool):
        errors.append("buyer vat_registered must be stated as true or false")
    elif registered and not has_trn:
        errors.append("buyer TRN is required: the buyer is stated as registered")
    elif not registered and has_trn:
        errors.append("buyer TRN is given but the buyer is stated as not registered")


def _validate(data: Mapping[str, Any], trn_re: re.Pattern[str], errors: list[str]
              ) -> tuple[str, str, str | None]:
    invoice_id = _need(data, "invoice_id", errors)
    issue = _need(data, "issue_date", errors)
    issue_date = _parse_date(issue, "issue_date", errors)
    supply = _field(data, "supply_date", "supply_date", errors)
    if not supply:
        errors.append("supply_date is required (Art. 59(1)(f); it prints when it differs)")
    supply_date = _parse_date(supply, "supply_date", errors) if supply else None
    if _field(data, "invoice_type", "invoice_type", errors).lower() != "standard":
        errors.append("invoice_type must be 'standard'")
    if _field(data, "transaction_type", "transaction_type", errors).lower() != "invoice":
        errors.append("transaction_type must be 'invoice'")
    if not _field(data, "currency", "currency", errors):
        errors.append("Missing currency")
    for key in ("preceding_invoice_reference", "amendment_reason", "notes", "terms"):
        # A tax invoice is not a note against an earlier one, and this layout prints no notes or
        # terms: each would otherwise be dropped from the page without a word (M1, L4, round 2 L3).
        if data.get(key) not in (None, ""):
            errors.append(f"{key} is not printed on a UAE tax invoice; it is refused")
    if data.get("qr_code_tlv"):
        errors.append("a UAE tax invoice carries no QR code")
    for key, _code, _reason in _UNBUILT_FLAGS:
        if data.get(key) is not False:
            # Fail closed: such a supply printed without its own wording would look valid, so the
            # caller must state that it is not one (M2).
            errors.append(f"{key} must be stated as false")
    _check_party(data, "seller", True, trn_re, errors)
    _check_party(data, "buyer", False, trn_re, errors)
    _check_recipient_registration(data, errors)
    countries = [_country_key(v) for v in _seller_countries(data.get("seller"))]
    if any(c and not _is_exactly_uae(c) for c in countries):
        errors.append("the supplier's country fields disagree: every one must be the UAE")
    _check_lines(data, errors)  # description, VAT rate, positive quantity, price not negative
    _check_totals(data, errors)  # totals present, not negative, taxable + VAT = grand total
    shown_supply = supply if supply_date and issue_date and supply_date != issue_date else None
    return invoice_id, issue, shown_supply


def _check_line_treatment(lines: list[Any], checked: CheckedAmounts, errors: list[str]) -> None:
    """Each line's category and rate agree, the rate is a fraction, nothing is dropped (M5, H1)."""
    for idx, (line, row) in enumerate(zip(lines, checked.lines), start=1):
        rate = row.vat_rate
        if rate is None or not _ZERO <= rate <= _ONE:
            errors.append(f"Line {idx}: vat_rate {rate} must be a fraction from 0 to 1 "
                          f"(0.05 is 5%)")
            continue
        category = _field(line, "vat_category", f"Line {idx} vat_category", errors).upper()
        if category not in _CATEGORIES:
            errors.append(f"Line {idx}: vat_category must be 'S' or 'Z' (other VAT treatments "
                          f"are not printed on this layout yet)")
        elif (category == "S") != (rate > _ZERO):
            errors.append(f"Line {idx}: vat_category {category} does not match vat_rate {rate}")
        for key in ("exemption_reason_code", "exemption_reason_text"):
            if line.get(key) not in (None, ""):
                errors.append(f"Line {idx}: {key} is not printed on this layout; it is refused")


def _check_vat_total(checked: CheckedAmounts, errors: list[str]) -> None:
    """The engine's total VAT against its line amounts x their rates (H1, ADR-0031).

    A consistency check only: the figure computed here is never printed, and a total that
    differs by more than one minor unit (the rule ``check_amounts`` applies to engine-rounded
    figures) is refused, never corrected.
    """
    if checked.vat.is_signed():
        # A signed zero ("-0.00") equals zero, passes the shared not-negative check and would
        # print its minus sign (Eldon's review at d58a2481, L-a); a value below zero is refused
        # there already. Refused, never corrected.
        errors.append(f"Total VAT {checked.vat} must not carry a minus sign; the engine's "
                      f"figures are refused, never corrected")
        return
    expected = _ZERO
    for row in checked.lines:
        expected = _CTX.add(expected, _CTX.multiply(row.amount, row.vat_rate or _ZERO))
    if checked.discount > _ZERO:
        # A document discount the lines do not carry lowers the taxable amount. With one rate its
        # VAT share follows; with several, the engine's split is unknown here, so it is refused.
        rates = {row.vat_rate for row in checked.lines}
        if len(rates) != 1:
            errors.append("a document discount not spread onto lines with different VAT rates "
                          "cannot be checked against the VAT total; it is refused")
            return
        expected = _CTX.subtract(expected, _CTX.multiply(checked.discount, rates.pop() or _ZERO))
    if expected == _ZERO:
        # Lines that carry no VAT (zero-rated only) leave no rounding to allow for: the engine's
        # VAT must be exactly zero (PR 759, Eldon's line-by-line item 26).
        if checked.vat != _ZERO:
            errors.append(f"Total VAT {checked.vat} must be zero: the lines at their VAT rates "
                          f"carry no VAT; the engine's figures are refused, never corrected")
        return
    if not _within_one_unit(checked.vat, expected, checked.precision):
        errors.append(f"Total VAT {checked.vat} does not match the lines at their VAT rates "
                      f"({expected.normalize():f}) within one minor unit; the engine's figures "
                      f"are refused, never corrected")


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
    vat_number_pattern: str,
    branding: Any = None,
    entitlements: Mapping[str, Any] | None = None,
) -> str:
    """The branded UAE full tax invoice (Art. 59(1)), locked as ``tax_invoice_ae``; fails closed.

    ``vat_number_pattern`` is the AE country pack's ``tax.vatNumberPattern`` (UNVERIFIED in the
    pack's evidence); every TRN on the page must match it in full.
    """
    trn_re = _trn_pattern(vat_number_pattern)
    brand = resolve_document_branding(branding, entitlements=entitlements)
    snapshot = snapshot_document(invoice_data)
    _refuse_unbuilt_cases(snapshot)
    errors: list[str] = []
    invoice_id, issue, supply = _validate(snapshot, trn_re, errors)
    # The tax invoice check: 2 decimals, and no line amount the engine did not supply is rounded
    # here. Its one deferred case (taxable + VAT != grand total) is refused above by _check_totals.
    checked = check_amounts(snapshot, errors, tax_invoice=True) if not errors else None
    if checked is not None and not errors:
        _check_line_treatment(snapshot["lines"], checked, errors)
        if not errors:
            _check_vat_total(checked, errors)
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
