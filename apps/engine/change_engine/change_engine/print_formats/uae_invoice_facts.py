"""The facts of a UAE tax invoice on the Sales Invoice itself (CMP-046 slice 2, ADR-0142).

Six fields state what Art. 59 needs and the engine does not hold. This module:

* defines them, and installs them on every site (``install_fields``, from a repeatable patch);
* fills their defaults on a UAE company's draft invoice (``fill_defaults``, a ``validate`` hook),
  and re-derives a default the user has not changed when the fact it rests on changes;
* checks them when the invoice is posted (``check_before_posting``, a ``before_submit`` hook) and
  refuses posting, in the label catalogue's words, when one is missing or contradicts the invoice.

After posting the engine itself refuses any change: none of the fields allows edits on a submitted
document. Nothing here computes an amount (ADR-0031). The page reads the stored answers only.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Mapping

from .bilingual_tax_invoice import _country_to_iso, _get_attr_or_key

SUPPLY_DATE_FIELD = "custom_uae_supply_date"
BUYER_REGISTERED_FIELD = "custom_uae_buyer_vat_registered"
FLAG_FIELDS = {
    "reverse_charge": "custom_uae_reverse_charge",
    "raised_by_buyer": "custom_uae_raised_by_buyer",
    "agent_supply": "custom_uae_agent_supply",
    "implementing_state_supply": "custom_uae_implementing_state_supply",
}
ANSWER_FIELDS = (BUYER_REGISTERED_FIELD, *FLAG_FIELDS.values())
ALL_FIELDS = (SUPPLY_DATE_FIELD, *ANSWER_FIELDS)
# The text answers. A blank option first: blank is "nobody answered", never "No".
ANSWER_OPTIONS = "\nYes\nNo"
# Defaults that rest on the customer address: "No" is not assumed for a recipient that may be abroad.
_ADDRESS_FLAGS = (FLAG_FIELDS["reverse_charge"], FLAG_FIELDS["implementing_state_supply"])
# Each field's label key in the catalogue (Arabic unreviewed, ADR-0033).
LABEL_KEYS = {field: f"uae_field_{field.removeprefix('custom_uae_')}" for field in ALL_FIELDS}


class InvoiceFactsError(Exception):
    """The fields could not be installed as defined; the message names the field, never data."""


def field_definitions() -> list[dict[str, Any]]:
    """The six Custom Field rows for Sales Invoice, labelled in English from the catalogue."""
    from .document_labels import DOCUMENT_LABELS

    common = {"no_copy": 1, "print_hide": 1, "allow_on_submit": 0, "reqd": 0, "read_only": 0}
    rows, after = [], "posting_date"
    for field in ALL_FIELDS:
        row = {**common, "fieldname": field, "label": DOCUMENT_LABELS[LABEL_KEYS[field]][1],
               "insert_after": after}
        row.update({"fieldtype": "Date"} if field == SUPPLY_DATE_FIELD
                   else {"fieldtype": "Select", "options": ANSWER_OPTIONS, "default": ""})
        rows.append(row)
        after = field
    return rows


def install_fields(fm: Any) -> None:
    """Create or update the fields, then check what the engine holds. Safe to run again; raises
    ``InvoiceFactsError`` when a field is missing or differs after the write. The caller commits."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    wanted = field_definitions()
    create_custom_fields({"Sales Invoice": wanted}, update=True)
    fm.clear_cache(doctype="Sales Invoice")
    meta = fm.get_meta("Sales Invoice")
    for row in wanted:
        held = meta.get_field(row["fieldname"])
        if held is None:
            raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} is missing after install")
        for key in ("fieldtype", "options", "no_copy", "allow_on_submit"):
            if (getattr(held, key, None) or 0) != (row.get(key) or 0):
                raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} has a different {key}")


def _frappe() -> Any:
    import frappe  # type: ignore[import-not-found]

    return frappe


def _is_uae_company(fm: Any, company: Any) -> bool:
    """The Company record's country resolves to exactly AE, the router's own rule."""
    return bool(company) and _country_to_iso(fm.db.get_value("Company", company, "country")) == "AE"


def _is_note(doc: Any) -> bool:
    """Credit and debit notes are slice 6: their facts are not asked here, and the page refuses them."""
    return bool(_get_attr_or_key(doc, "is_return")) or bool(_get_attr_or_key(doc, "is_debit_note"))


def _address_in_uae(fm: Any, address: Any) -> bool:
    """Read only to choose a default, never printed from here. A missing address is not the UAE."""
    return bool(address) and _country_to_iso(fm.db.get_value("Address", address, "country")) == "AE"


def defaults(tax_id: Any, address_in_uae: bool) -> dict[str, str]:
    """The default answers (ADR-0142 point 1). The supply date has none: it stays blank."""
    values = {BUYER_REGISTERED_FIELD: "Yes" if str(tax_id or "").strip() else "No"}
    for field in FLAG_FIELDS.values():
        values[field] = "" if field in _ADDRESS_FLAGS and not address_in_uae else "No"
    return values


def _answer(doc: Any, field: str) -> str:
    raw = _get_attr_or_key(doc, field)
    return raw.strip() if isinstance(raw, str) and raw.strip() in ("Yes", "No") else ""


def _set(doc: Any, field: str, value: str) -> None:
    if isinstance(doc, dict):
        doc[field] = value
    else:
        setattr(doc, field, value)


def _apply_defaults(fm: Any, doc: Any) -> None:
    new = defaults(_get_attr_or_key(doc, "tax_id"),
                   _address_in_uae(fm, _get_attr_or_key(doc, "customer_address")))
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    old: Mapping[str, str] = {}
    if before is not None:
        old = defaults(_get_attr_or_key(before, "tax_id"),
                       _address_in_uae(fm, _get_attr_or_key(before, "customer_address")))
    for field, value in new.items():
        current = _answer(doc, field)
        # Blank, or still the default of the facts before this save: the user has not changed it.
        if not current or (field in old and current == old[field]):
            _set(doc, field, value)


def fill_defaults(doc: Any, method: str | None = None, *, frappe_module: Any = None) -> None:
    """``validate`` hook: fill the defaults of a UAE company's invoice before it is posted."""
    fm = frappe_module or _frappe()
    if (_get_attr_or_key(doc, "docstatus") or 0) not in (0, 1) or _is_note(doc):
        return
    if not _is_uae_company(fm, _get_attr_or_key(doc, "company")):
        return
    if not _has_fields(doc):
        return  # refused at posting
    _apply_defaults(fm, doc)


def _has_fields(doc: Any) -> bool:
    meta = getattr(doc, "meta", None)
    if meta is None:
        return isinstance(doc, dict) and all(field in doc for field in ALL_FIELDS)
    return all(meta.has_field(field) for field in ALL_FIELDS)


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)) if value not in (None, "") else None
    except ValueError:
        return None


def posting_refusals(doc: Any) -> list[str]:
    """Catalogue codes of what the stored facts lack or contradict; empty when they may be posted."""
    if not _has_fields(doc):
        return ["uae_invoice_facts_not_installed"]
    codes = []
    raw = _get_attr_or_key(doc, SUPPLY_DATE_FIELD)
    supplied, posted = _as_date(raw), _as_date(_get_attr_or_key(doc, "posting_date"))
    if raw in (None, ""):
        codes.append("uae_supply_date_missing")
    elif supplied is None:
        codes.append("uae_supply_date_invalid")
    elif posted is None or supplied > posted:
        # Decree-Law Art. 25(7): the invoice date is one of the dates the supply date is the earliest of.
        codes.append("uae_supply_date_after_issue")
    registered, trn = _answer(doc, BUYER_REGISTERED_FIELD), str(_get_attr_or_key(doc, "tax_id") or "").strip()
    if not registered:
        codes.append("uae_buyer_registration_missing")
    elif registered == "Yes" and not trn:
        codes.append("uae_buyer_trn_missing")
    elif registered == "No" and trn:
        codes.append("uae_buyer_trn_unexpected")
    if any(not _answer(doc, field) for field in FLAG_FIELDS.values()):
        codes.append("uae_special_cases_missing")
    return codes


def check_before_posting(doc: Any, method: str | None = None, *, frappe_module: Any = None) -> None:
    """``before_submit`` hook: fill the defaults once more, then refuse posting with every reason."""
    fm = frappe_module or _frappe()
    if _is_note(doc) or not _is_uae_company(fm, _get_attr_or_key(doc, "company")):
        return
    if _has_fields(doc):
        _apply_defaults(fm, doc)
    codes = posting_refusals(doc)
    if codes:
        from .document_labels import DOCUMENT_LABELS

        # English only: the Arabic waits for the native review (ADR-0033), as in the router.
        fm.throw(" ".join(DOCUMENT_LABELS[code][1] for code in dict.fromkeys(codes)))


__all__ = ["ALL_FIELDS", "BUYER_REGISTERED_FIELD", "FLAG_FIELDS", "SUPPLY_DATE_FIELD",
           "check_before_posting", "defaults", "field_definitions", "fill_defaults",
           "install_fields", "posting_refusals"]
