"""Route a UAE company's installed invoice print to the UAE tax invoice layout (CMP-046, ADR-0125).

``render_frappe_sales_invoice_html`` calls this when the Company record's country is the UAE. It
builds the layout's payload from the posted invoice and refuses, in the words of the label
catalogue, whatever the layout needs and the record does not say. Nothing is assumed and no amount
is computed here (ADR-0031):

* the four special-case flags, the recipient's registration and the supply date come only from the
  invoice fields below; a blank or unknown value is "not stated" and is refused. The engine has no
  such fields of its own, so every UAE invoice is refused until they are installed;
* the TRN pattern and the standard VAT rate come from the AE country pack. The pack carries no
  rate yet, so an invoice with a standard-rated line is refused until it does;
* outside dev and test the pack's ``templateRef`` must name this layout: that reference is the
  release switch of ADR-0125 item 6.
"""

from __future__ import annotations

from decimal import Decimal
import functools
import html
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping

from .bilingual_tax_invoice import (
    InvoiceBranding,
    _doc_num_to_dec,
    _format_issue_date,
    _get_attr_or_key,
)
from .document_labels import DOCUMENT_LABELS, ENGINE_ENV_VAR, REVIEW_EXEMPT_ENVS
from .uae_tax_invoice import (
    KIND,
    UaeTaxInvoiceRefused,
    _refuse_unbuilt_cases,
    render_branded_uae_tax_invoice_html,
)

_ZERO = Decimal(0)
TEMPLATE_REF = f"apps/engine/change_engine/change_engine/print_formats/uae_tax_invoice.py#{KIND}"
_AE_PACK = Path("components/compliance/country_pack/packs/ae/0.1.0/pack.json")
_COMPONENTS_ROOT_VAR = "PLATFORM_COMPONENTS_ROOT"  # as in change_engine.compliance

# Sales Invoice fields that state what Art. 59 needs and the engine does not hold. Each answer is
# the text "Yes" or "No" with a blank default, never a tick box: an unticked box cannot be told
# from a question nobody answered.
SUPPLY_DATE_FIELD = "custom_supply_date"
BUYER_REGISTERED_FIELD = "custom_buyer_vat_registered"
FLAG_FIELDS = {
    "reverse_charge": "custom_uae_reverse_charge",
    "raised_by_buyer": "custom_uae_raised_by_buyer",
    "agent_supply": "custom_uae_agent_supply",
    "implementing_state_supply": "custom_uae_implementing_state_supply",
}
_ANSWERS = {"Yes": True, "No": False}
_TAG_RE = re.compile(r"<[^>]*>")


class UaeInvoiceNotPrintable(UaeTaxInvoiceRefused):
    """A UAE invoice the installed print refuses, with every reason in plain words.

    ``codes`` are keys of the label catalogue. The Arabic is unreviewed (ADR-0033), so it is kept
    on ``message_ar`` for a screen that may show it once a native speaker approves it, as in
    ``CompanyCountryMissing``.
    """

    def __init__(self, codes: list[str]) -> None:
        self.codes = tuple(dict.fromkeys(codes))
        texts = [DOCUMENT_LABELS[code] for code in self.codes]
        self.message_ar = " ".join(ar for ar, _ in texts)
        self.message_en = " ".join(en for _, en in texts)
        super().__init__(self.codes[0], self.message_en)

    def __str__(self) -> str:
        return self.message_en


@functools.lru_cache(maxsize=1)
def _load_ae_pack() -> dict[str, Any]:
    """The AE pack file as shipped; the pack loader's JSON Schema library is not on the bench."""
    env_root = os.environ.get(_COMPONENTS_ROOT_VAR)
    roots = ([Path(env_root)] if env_root else []) + list(Path(__file__).resolve().parents)
    path = next((root / _AE_PACK for root in roots if (root / _AE_PACK).is_file()), None)
    if path is None:
        raise OSError("the AE country pack is not installed")
    pack = json.loads(path.read_text(encoding="utf-8"))
    if pack["countryCode"] != "AE" or not isinstance(pack["tax"]["vatNumberPattern"], str):
        raise ValueError("not a usable AE country pack")
    return pack


def _ae_pack() -> dict[str, Any]:
    try:
        return _load_ae_pack()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise UaeInvoiceNotPrintable(["uae_country_pack_unavailable"]) from exc


def _standard_rate(pack: Mapping[str, Any]) -> Decimal | None:
    """The pack's standard VAT rate as a fraction, written as text ("0.05"); None when absent."""
    raw = pack["tax"].get("standardVatRate")
    if not isinstance(raw, str) or re.fullmatch(r"0\.[0-9]{1,4}", raw) is None:
        return None
    return Decimal(raw) or None


def _released(pack: Mapping[str, Any]) -> bool:
    if os.environ.get(ENGINE_ENV_VAR, "").strip().lower() in REVIEW_EXEMPT_ENVS:
        return True
    templates = (pack.get("printFormats") or {}).get("templates") or []
    return any(t.get("kind") == "tax_invoice" and t.get("templateRef") == TEMPLATE_REF
               for t in templates)


def _plain(value: Any) -> str:
    """A rich-text field's words; an empty editor's markup is blank."""
    return html.unescape(_TAG_RE.sub(" ", str(value or ""))).strip()


def _nonzero(source: Any, name: str) -> bool:
    raw = _get_attr_or_key(source, name)
    return raw not in (None, "") and _doc_num_to_dec(raw, name) != _ZERO


def _has_item_discount(item: Any) -> bool:
    """The engine's price is after its item discount, which Art. 59(1)(i) wants shown."""
    if _nonzero(item, "discount_amount") or _nonzero(item, "discount_percentage"):
        return True
    return _nonzero(item, "price_list_rate") and (
        _doc_num_to_dec(_get_attr_or_key(item, "price_list_rate"), "price_list_rate")
        > _doc_num_to_dec(_get_attr_or_key(item, "rate", 0), "item rate"))


def _rounds_tax_per_row(fm: Any) -> bool:
    """False only when the engine says per-row tax rounding is off; unreadable counts as on."""
    try:
        value = fm.db.get_single_value("Accounts Settings", "round_row_wise_tax")
    except Exception:
        return True
    return value not in (0, "0")


def _line_category(item: Any, line: Mapping[str, Any]) -> str:
    """The line's VAT category, with the engine's own zero-rated and exempt marks.

    A 0% line with neither mark stays without a category and the layout refuses it; so does a
    taxed line marked zero rated.
    """
    category = line.get("vat_category") or ""
    if _nonzero(item, "is_exempt"):
        return "E"
    if _nonzero(item, "is_zero_rated") and (
            not category or Decimal(line.get("vat_rate") or 0) > _ZERO):
        return "Z"
    return category


def _uae_payload(doc: Any, invoice: Mapping[str, Any]) -> dict[str, Any]:
    """The converter's invoice plus the facts of the UAE layout; an unstated fact stays None."""
    def answer(field: str) -> bool | None:
        raw = _get_attr_or_key(doc, field)
        return _ANSWERS.get(raw.strip()) if isinstance(raw, str) else None

    items = _get_attr_or_key(doc, "items") or []
    supply = _get_attr_or_key(doc, SUPPLY_DATE_FIELD)
    kind = invoice["transaction_type"]
    payload = {
        **invoice,
        # The full tax invoice is valid wherever a tax invoice is required (Art. 59(4)); the
        # converter's own guess of "simplified" follows the Saudi rules.
        "invoice_type": "standard",
        "transaction_type": kind if kind in ("credit_note", "debit_note") else "invoice",
        "supply_date": _format_issue_date(supply) if supply not in (None, "") else None,
        # Only a stated reason: the invoice remarks are not one (ADR-0125, routing items).
        "amendment_reason": _get_attr_or_key(doc, "custom_amendment_reason")
        or _get_attr_or_key(doc, "reason_for_issuance"),
        # Sent so the layout refuses them instead of the page dropping them without a word.
        "terms": _plain(_get_attr_or_key(doc, "terms")),
        "lines": [{**line, "vat_category": _line_category(item, line)}
                  for item, line in zip(items, invoice["lines"], strict=True)],
        **{flag: answer(field) for flag, field in FLAG_FIELDS.items()},
    }
    if isinstance(invoice.get("buyer"), Mapping):
        payload["buyer"] = {**invoice["buyer"], "vat_registered": answer(BUYER_REGISTERED_FIELD)}
    return payload


def _refusals(doc: Any, payload: Mapping[str, Any], fm: Any, rate: Decimal | None) -> list[str]:
    codes = []
    if payload["supply_date"] is None:
        codes.append("uae_supply_date_missing")
    buyer = payload.get("buyer")
    if isinstance(buyer, Mapping) and buyer["vat_registered"] is None:
        codes.append("uae_buyer_registration_missing")
    if any(payload[flag] is None for flag in FLAG_FIELDS):
        codes.append("uae_special_cases_missing")
    if any(_has_item_discount(item) for item in _get_attr_or_key(doc, "items") or []):
        codes.append("uae_item_discount_unsupported")
    if payload["totals"].get("apply_discount_on") == "Grand Total":
        codes.append("uae_discount_after_vat_unsupported")
    if _nonzero(doc, "rounding_adjustment"):
        # The customer is asked for the rounded total, not the grand total the page prints.
        codes.append("uae_rounded_total_unsupported")
    if _rounds_tax_per_row(fm):
        codes.append("uae_row_tax_rounding_unsupported")
    rates = {Decimal(line["vat_rate"]) for line in payload["lines"] if line.get("vat_rate")}
    taxed = {r for r in rates if r != _ZERO}
    if taxed and rate is None:
        codes.append("uae_standard_rate_unavailable")
    elif taxed - {rate}:
        codes.append("uae_vat_rate_not_standard")
    return codes


def render_uae_sales_invoice_html(
    doc: Any,
    invoice: Mapping[str, Any],
    *,
    frappe_module: Any,
    branding: InvoiceBranding | Mapping[str, Any] | None = None,
) -> str:
    """The UAE full tax invoice of a posted engine invoice, or a refusal that says why.

    ``invoice`` is what ``sales_invoice_to_zatca_dict`` made of ``doc``.
    """
    if _get_attr_or_key(doc, "docstatus") != 1:
        raise UaeInvoiceNotPrintable(["uae_invoice_not_posted"])
    payload = _uae_payload(doc, invoice)
    _refuse_unbuilt_cases(payload)  # first: a credit note is not a list of missing answers
    pack = _ae_pack()
    if not _released(pack):
        raise UaeInvoiceNotPrintable(["uae_tax_invoice_not_released"])
    codes = _refusals(doc, payload, frappe_module, _standard_rate(pack))
    if codes:
        raise UaeInvoiceNotPrintable(codes)
    if isinstance(branding, InvoiceBranding):
        branding = {"display_name": branding.display_name, "primary_color": branding.primary_color,
                    "logo": branding.logo_data_uri, "mono_logo": branding.mono_logo,
                    "remove_powered_by": branding.remove_powered_by}
    return render_branded_uae_tax_invoice_html(
        payload, vat_number_pattern=pack["tax"]["vatNumberPattern"], branding=branding)


__all__ = ["BUYER_REGISTERED_FIELD", "FLAG_FIELDS", "SUPPLY_DATE_FIELD", "TEMPLATE_REF",
           "UaeInvoiceNotPrintable", "render_uae_sales_invoice_html"]
