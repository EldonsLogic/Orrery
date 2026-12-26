"""The facts of a UAE tax invoice on the Sales Invoice itself (CMP-046 slice 2, ADR-0142).

Six fields state what Art. 59 needs and the engine does not hold; a seventh, hidden, records which
answers code suggested. This module:

* defines them, and installs them on every site (``install_fields``, from a patch that runs once per
  site at install or migration; run it again with ``run-patch --force`` after a failure);
* suggests defaults on a UAE company's draft invoice (``fill_defaults``, a ``validate`` hook that
  acts only on a draft save, never on the save that posts). A default is given only where the
  system knows the answer; every answer in doubt stays blank and must be given by a person. Only
  answers that code suggested are renewed; an answer a person gave or cleared is kept, and all
  five are asked again when the customer changes or the invoice is an amendment. Who answered is
  worked out by the server on every save from the stored invoice, never taken from the save;
* checks them when the invoice is posted (``check_before_posting``, a ``before_submit`` hook). At
  posting nothing is filled: a blank or contradicting answer refuses posting, in the label
  catalogue's words. Once the UAE VAT file is reviewed, a taxed line whose rate on the company's
  VAT account is not the file's standard rate on the date of supply is refused too, and so is a
  taxed invoice while the VAT account file is not reviewed; once the pinned file is signed, also a
  taxed invoice whose rate cannot be used (``rate_refusals``, ADR-0142 point 3, ADR-0148).

* writes the rules stamp at posting (``STAMP_FIELD``, ADR-0177): which rule files the rate check of
  that same call read, and whether it checked (``rules_stamp``). Only the server writes it: a draft
  save, a note and a company outside the UAE empty it, and a cancel puts back the stored one (and
  the stored six facts).

After posting the engine itself refuses any change: none of the fields allows edits on a submitted
document. Nothing here computes an amount (ADR-0031). The page reads the stored answers only.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import re
from typing import Any

from ..i18n.hijri import HijriDateError, canonical_date
from . import rules_stamp
from .bilingual_tax_invoice import _country_to_iso, _get_attr_or_key
from .uae_vat_account import (NUMBERED, OTHER_TAX, TYPED_BESIDE_VAT, UNTYPED, Rows, carries_rate, draft_rate_warning,
                              item_tax_map, line_rates, named_number, tax_rows, typed_code, typed_row_names, warn)
from .uae_vat_rates import NOT_IN_FORCE, UNAVAILABLE, pinned_signed, standard_rate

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
# Hidden: one letter per answer, in ANSWER_FIELDS order. "c" code suggested the stored value,
# "p" a person gave or cleared it, "-" nobody answered. Anything else reads as all "-". Read only
# from the stored invoice: the engine (15.131.0) keeps a value a client sends for a read-only field
# (it resets only fields on a permission level the user lacks), so the value a save carries is
# never read and is overwritten on every save (ADR-0142 point 1).
SOURCE_FIELD = "custom_uae_answer_source"
_CODE, _PERSON, _NOBODY = "c", "p", "-"
# Hidden too: the rules stamp, canonical JSON written by the server at posting (ADR-0177).
STAMP_FIELD = "custom_uae_rules_stamp"
INSTALLED_FIELDS = (*ALL_FIELDS, SOURCE_FIELD, STAMP_FIELD)
# The text answers. A blank option first: blank is "nobody answered", never "No".
ANSWER_OPTIONS = "\nYes\nNo"
# Each field's label key in the catalogue (Arabic unreviewed, ADR-0033).
LABEL_KEYS = {field: f"uae_field_{field.removeprefix('custom_uae_')}" for field in INSTALLED_FIELDS}
HELP_KEYS = {SUPPLY_DATE_FIELD: "uae_field_supply_date_help",
             BUYER_REGISTERED_FIELD: "uae_field_buyer_vat_registered_help"}
# Decree-Law Art. 67(1): the tax invoice is issued within 14 days of the date of supply. Past it, a
# warning on the draft and at posting, never a refusal (ADR-0142 point 1).
LATE_INVOICE_DAYS = 14


class InvoiceFactsError(Exception):
    """The fields could not be installed as defined; the message names the field, never data."""


def field_definitions() -> list[dict[str, Any]]:
    """The eight Custom Field rows for Sales Invoice, labelled in English from the catalogue."""
    from .document_labels import DOCUMENT_LABELS

    # "default": None, never "": an empty-text default makes the engine plan a MODIFY of the column
    # at the next added field, which the DDL gate refuses (storage_not_additive). None also corrects
    # a site that already holds "".
    common = {"no_copy": 1, "print_hide": 1, "allow_on_submit": 0, "reqd": 0, "default": None}
    rows, after = [], "posting_date"
    for field in INSTALLED_FIELDS:
        row = {**common, "fieldname": field, "label": DOCUMENT_LABELS[LABEL_KEYS[field]][1],
               "insert_after": after, "read_only": 0, "hidden": 0}
        if field == SUPPLY_DATE_FIELD:
            row["fieldtype"] = "Date"
        elif field == SOURCE_FIELD:
            row.update({"fieldtype": "Data", "read_only": 1, "hidden": 1})
        elif field == STAMP_FIELD:
            row.update({"fieldtype": "Long Text", "read_only": 1, "hidden": 1})
        else:
            row.update({"fieldtype": "Select", "options": ANSWER_OPTIONS})
        if field in HELP_KEYS:
            row["description"] = DOCUMENT_LABELS[HELP_KEYS[field]][1]
        rows.append(row)
        after = field
    return rows


def install_fields(fm: Any) -> None:
    """Create or update the fields, sync the table, then check what the engine holds. Safe to run
    again; raises ``InvoiceFactsError`` when the accounting app is missing (before any write), or
    when a field or column is missing or differs after the write. The caller commits."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    if not fm.db.table_exists("Sales Invoice"):
        raise InvoiceFactsError("no table for Sales Invoice; the accounting app must be installed first")
    wanted = field_definitions()
    create_custom_fields({"Sales Invoice": wanted}, update=True)
    # Every time: the field records commit before the table change, so a run whose table change
    # failed leaves records that the next run would find and skip, with no columns.
    fm.db.updatedb("Sales Invoice")
    fm.clear_cache(doctype="Sales Invoice")
    meta = fm.get_meta("Sales Invoice")
    for row in wanted:
        held = meta.get_field(row["fieldname"])
        if held is None:
            raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} is missing after install")
        for key in ("fieldtype", "options", "no_copy", "allow_on_submit", "hidden", "read_only"):
            if (getattr(held, key, None) or 0) != (row.get(key) or 0):
                raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} has a different {key}")
        if getattr(held, "default", None) is not None:  # "" too: see field_definitions
            raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} has a default")
        if not fm.db.has_column("Sales Invoice", row["fieldname"]):
            raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} has no column")


def _frappe() -> Any:
    import frappe  # type: ignore[import-not-found]

    return frappe


def _is_uae_company(fm: Any, company: Any) -> bool:
    """The Company record's country resolves to exactly AE, the router's own rule."""
    return bool(company) and _country_to_iso(fm.db.get_value("Company", company, "country")) == "AE"


def _is_note(doc: Any) -> bool:
    """Credit and debit notes are slice 6: their facts are not asked here, and the page refuses them."""
    return bool(_get_attr_or_key(doc, "is_return")) or bool(_get_attr_or_key(doc, "is_debit_note"))


def _address_country(fm: Any, address: Any) -> str:
    """An Address's country, as an ISO code where the print knows one (``AE`` for the UAE), else the
    country's name; ``""`` when there is no address, no country, or no right to read it: read with
    the saving user's own rights (ADR-0142 point 8). Read only to choose a default or a check,
    never printed from here."""
    if not address or not fm.db.exists("Address", address):
        return ""  # checked first: the rights check loads the record and fails on a missing one
    if not fm.has_permission("Address", "read", doc=address):
        return ""
    return _country_to_iso(fm.db.get_value("Address", address, "country"))


def _address_in_uae(fm: Any, address: Any) -> bool:
    """Missing or unreadable is not the UAE."""
    return _address_country(fm, address) == "AE"


def registered_default(tax_id: Any, billing_in_uae: bool) -> str:
    """``Yes`` only with a TRN on file and a UAE billing address, otherwise blank (ADR-0142 point 1).

    Never ``No``: no TRN on file is not proof that the buyer is not registered, and a foreign VAT
    number can look like a TRN (a Saudi one is also 15 digits)."""
    return "Yes" if str(tax_id or "").strip() and billing_in_uae else ""


def flag_defaults(buyer_answer: str, billing_in_uae: bool, delivery_in_uae: bool) -> dict[str, str]:
    """The four special cases (ADR-0142 point 1). Every answer in doubt stays blank.

    * Reverse charge: ``No`` only when the buyer is answered not registered and both the billing
      and the delivery address are in the UAE. Between two UAE registrants it is ordinary trade for
      named goods (Decree-Law Art. 48(3), (8)); for a buyer abroad the place of supply decides.
    * Implementing State: ``No`` only when both addresses are in the UAE (Art. 27(3), Art. 66).
    * Raised by the buyer, agent: ``No``; a Sales Invoice is the supplier's own, and the engine has
      no agent record for a sale.
    """
    domestic = billing_in_uae and delivery_in_uae
    return {
        FLAG_FIELDS["reverse_charge"]: "No" if buyer_answer == "No" and domestic else "",
        FLAG_FIELDS["raised_by_buyer"]: "No",
        FLAG_FIELDS["agent_supply"]: "No",
        FLAG_FIELDS["implementing_state_supply"]: "No" if domestic else "",
    }


def _raw(doc: Any, field: str) -> str:
    """The stored text, stripped; any other value as its text. None is blank."""
    raw = _get_attr_or_key(doc, field) if doc is not None else None
    return "" if raw is None else str(raw).strip()


def _answer(doc: Any, field: str) -> str:
    """``Yes`` or ``No`` exactly; any other value (``yes``, ``1``, a word in Arabic) is not an answer."""
    raw = _raw(doc, field)
    return raw if raw in ("Yes", "No") else ""


def _set(doc: Any, field: str, value: str) -> None:
    if isinstance(doc, dict):
        doc[field] = value
    else:
        setattr(doc, field, value)


def _sources(doc: Any) -> dict[str, str]:
    """The record of the stored invoice ``doc`` (the before-copy), never of the save itself."""
    raw = _raw(doc, SOURCE_FIELD)
    if len(raw) != len(ANSWER_FIELDS) or set(raw) - {_CODE, _PERSON, _NOBODY}:
        raw = _NOBODY * len(ANSWER_FIELDS)
    return dict(zip(ANSWER_FIELDS, raw))


def _apply_defaults(fm: Any, doc: Any, fill: bool = True) -> None:
    """Renew the answers code suggested; keep the ones a person gave or cleared. With ``fill`` off
    (the save that posts) a suggestion whose facts changed is only cleared, never replaced."""
    before = _before(doc)
    # The stored record only; a new invoice has none, and the value the save carries is ignored.
    source = _sources(before) if before is not None else dict.fromkeys(ANSWER_FIELDS, _NOBODY)
    # A new customer, or an amendment (the engine's Amend button copies the answers): ask all five again.
    restart = ((before is not None and _raw(before, "customer") != _raw(doc, "customer"))
               or (before is None and bool(_get_attr_or_key(doc, "amended_from"))))
    tax_id = _get_attr_or_key(doc, "tax_id")
    billing = _address_in_uae(fm, _get_attr_or_key(doc, "customer_address"))
    delivery = _address_in_uae(fm, _get_attr_or_key(doc, "shipping_address_name"))
    for field in ANSWER_FIELDS:  # the buyer's answer first: the reverse-charge default rests on it
        current = _raw(doc, field)
        if restart:
            current, source[field] = "", _NOBODY
            _set(doc, field, "")
        elif source[field] == _CODE and before is not None and current != _raw(before, field):
            source[field] = _PERSON  # changed or cleared by a person since code wrote it
        new = (registered_default(tax_id, billing) if field == BUYER_REGISTERED_FIELD
               else flag_defaults(_answer(doc, BUYER_REGISTERED_FIELD), billing, delivery)[field])
        if before is None and current and source[field] == _NOBODY:
            # A new invoice that already carries an answer (a copy made by code, an API call): code's
            # own suggestion stays code's, renewed and cleared like one; any other value is a person's.
            source[field] = _CODE if current == new else _PERSON
        elif source[field] != _CODE and current:
            source[field] = _PERSON  # given by a person, in any spelling: left for the check
        if source[field] == _PERSON:
            continue
        if fill:
            _set(doc, field, new)
            source[field] = _CODE if new else _NOBODY
        elif source[field] == _CODE and new != current:
            _set(doc, field, "")
            source[field] = _NOBODY
    _set(doc, SOURCE_FIELD, "".join(source[field] for field in ANSWER_FIELDS))


def _before(doc: Any) -> Any:
    return doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None


def _keep_stored_source(doc: Any) -> None:
    """Every save that skips the defaults stores the record it found, never the one it carries."""
    if _has_fields(doc):
        before = _before(doc)
        _set(doc, SOURCE_FIELD, _raw(before, SOURCE_FIELD) if before is not None else "")


def _ticked(value: Any) -> bool:
    """A tick box as the engine stores it (1 or 0; a direct call may send ``True``, ``False``,
    ``"1"``, ``"0"`` or nothing, ``document.py`` lines 431-432, 15.131.0). Any other value counts as
    ticked: at print that refuses (fail closed)."""
    if value in (None, "", False, "0"):  # False == 0, True == 1
        return False
    if value in (True, "1"):
        return True
    try:
        return Decimal(str(value).strip()) != 0
    except (ArithmeticError, ValueError):
        return True


def print_blockers(doc: Any) -> list[str]:
    """Catalogue codes of what the UAE print refuses although posting allows it: one date of supply
    cannot state an advance and the balance (Executive Regulation Art. 19) or several deliveries
    (Art. 59(6), (13)), until the lawyer says which dates to show; a price with VAT inside (the
    engine's line amount is then before VAT and its unit price is not; Eldon's Low 12 on #982)."""
    from .uae_invoice_routing import _nonzero  # the router imports this module

    codes = []
    if any(_ticked(_get_attr_or_key(row, "included_in_print_rate")) for row in _get_attr_or_key(doc, "taxes") or []):
        codes.append("uae_tax_inclusive_prices_unsupported")
    if any(_nonzero(row, "allocated_amount") for row in _get_attr_or_key(doc, "advances") or []):
        codes.append("uae_advance_allocated_unsupported")
    notes = {str(note) for item in _get_attr_or_key(doc, "items") or []
             if (note := _get_attr_or_key(item, "delivery_note"))}
    if len(notes) > 1:
        codes.append("uae_several_deliveries_unsupported")
    return codes


def _warn_if_unprintable(fm: Any, doc: Any) -> None:
    """Eldon's wish (2026-12-24): a warning on the draft, never a refusal, when the invoice could be
    posted but its UAE print would be refused for good (the fields lock after posting); and, in the
    same message, while the VAT rate pin is unsigned, the sentences about the VAT rate ("EE: A";
    review M1 on #1059: VAT typed by hand). The words are loaded only when there is
    something to say, and never stop a save (``warn``, item 2 of Eldon's side's read of #1059)."""
    try:
        codes: list[str] | None = print_blockers(doc)
    except Exception:  # a warning never stops a save (Eldon's item 9 on #1027); the print refuses
        codes = None  # warned without a reason
    try:
        rate_codes = draft_rate_warning(doc, fm)
    except Exception:  # never stops a save; posting decides
        rate_codes = []
    head = [] if codes == [] else ["uae_invoice_posts_but_will_not_print", *(codes or [])]
    warn(fm, head + rate_codes)  # one message per save


def _warn_if_late(fm: Any, doc: Any) -> None:
    """Art. 67(1): a warning, never a refusal, when the invoice is dated more than 14 days after
    the date of supply. Nothing is changed, and a failure to show it never stops a save (``warn``)."""
    supplied = _as_date(_get_attr_or_key(doc, SUPPLY_DATE_FIELD))
    posted = _as_date(_get_attr_or_key(doc, "posting_date"))
    if supplied and posted and (posted - supplied).days > LATE_INVOICE_DAYS:
        warn(fm, ["uae_invoice_late_after_supply"])


def fill_defaults(doc: Any, method: str | None = None, *, frappe_module: Any = None) -> None:
    """``validate`` hook: suggest the defaults on a UAE company's draft. The save that posts runs
    ``validate`` with docstatus 1, and an invoice inserted already posted too: neither is filled,
    so posting refuses a blank instead of taking an answer nobody saw (ADR-0142 point 1). On that
    save a suggestion whose facts changed in the same call is cleared, so posting refuses it."""
    fm = frappe_module or _frappe()
    docstatus = _get_attr_or_key(doc, "docstatus") or 0
    if docstatus == 0:
        _clear_stamp(doc)  # a draft carries no stamp: only posting writes one (ADR-0177)
    # The Company is read with the system's rights on purpose: an unreadable one would read as not
    # in the UAE, and the checks would then be skipped (fail open).
    if docstatus not in (0, 1) or _is_note(doc) or not _is_uae_company(fm, _get_attr_or_key(doc, "company")):
        _keep_stored_source(doc)
        return
    if not _has_fields(doc):
        return  # refused at posting
    _apply_defaults(fm, doc, fill=docstatus == 0)
    if docstatus == 0:
        _warn_if_late(fm, doc)
        _warn_if_unprintable(fm, doc)


def _has_field(doc: Any, field: str) -> bool:
    meta = getattr(doc, "meta", None)
    return field in doc if meta is None and isinstance(doc, dict) else bool(meta and meta.has_field(field))


def _has_stamp_field(doc: Any) -> bool:
    return _has_field(doc, STAMP_FIELD)


def _clear_stamp(doc: Any) -> None:
    if _has_stamp_field(doc):
        _set(doc, STAMP_FIELD, "")


def keep_stamp_on_cancel(doc: Any, method: str | None = None) -> None:
    """``before_cancel`` hook: a cancel saves the whole document without the engine's check of
    fields locked after posting, so the stored stamp and the stored six facts are put back, as
    stored; a value the cancel carries is never kept. Nothing is refused here."""
    before = _before(doc)
    if _has_stamp_field(doc):
        _set(doc, STAMP_FIELD, _raw(before, STAMP_FIELD) if before is not None else "")
    if before is not None:
        for field in ALL_FIELDS:
            if _has_field(doc, field):
                _set(doc, field, _get_attr_or_key(before, field))


def _has_fields(doc: Any) -> bool:
    meta = getattr(doc, "meta", None)
    if meta is None:
        return isinstance(doc, dict) and all(field in doc for field in INSTALLED_FIELDS)
    return all(meta.has_field(field) for field in INSTALLED_FIELDS)


def _as_date(value: Any) -> date | None:
    """A date or a canonical ISO date text, as the print reads it; a timestamp is not a date."""
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(canonical_date(value))
    except (HijriDateError, TypeError, ValueError):
        return None


def posting_refusals(doc: Any, billing_country: str = "") -> list[str]:
    """Catalogue codes of what the stored facts lack or contradict; empty when they may be posted.
    ``billing_country``: the billing address's country as ``_address_country`` reads it, ``""``
    when unknown. Only a customer abroad (a stated country other than ``AE``) may be
    answered ``No`` with a VAT number on file; the page does not print that number as a TRN. A
    missing billing address, or one without a country, is not abroad: posting is refused and the
    message asks for the address (ADR-0142 point 1)."""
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
    elif registered == "No" and trn and billing_country == "AE":
        codes.append("uae_buyer_trn_unexpected")
    elif registered == "No" and trn and not billing_country:
        codes.append("uae_buyer_country_needed")
    if missing_special_cases(doc):
        codes.append("uae_special_cases_missing")
    return codes


def missing_special_cases(doc: Any) -> list[str]:
    """The special-case fields without a ``Yes`` or ``No``, in their order."""
    return [field for field in FLAG_FIELDS.values() if not _answer(doc, field)]


def unreadable_line_rates(doc: Any) -> bool:
    """True when a line has an ``item_tax_rate`` that cannot be read: text that is not one JSON
    object, a repeated key (``{"A": 15, "A": 5}``), or a value that is not a finite number, also
    after the divide by 100 (``"1e999999999"``); the engine's ``N/A`` is readable. The shared adapter
    would fall back to the document's rate or take the last value; the UAE checks refuse instead.
    Blank and ``{}`` are left alone, as there. Different rates under different accounts are read:
    only the VAT account's key counts (``uae_vat_account``)."""
    for item in _get_attr_or_key(doc, "items") or []:
        try:
            item_tax_map(_get_attr_or_key(item, "item_tax_rate"))
        except (ValueError, TypeError, ArithmeticError, RecursionError):
            return True
    return False


def rate_refusals(doc: Any, fm: Any = None) -> list[str]:
    """Codes when the invoice carries a VAT rate on the company's VAT account that is not the
    reviewed UAE VAT file's standard rate on the date of supply, or that rate cannot be used;
    otherwise empty. Each line's rate is read from the account the accountant named
    (``uae_vat_account``); nothing is computed or corrected (ADR-0031).

    * While the pinned VAT file is unsigned and gives no rate, posting is not refused here: the draft
      is warned and the print refuses (the partner's "EE: A" of 2026-12-24, Eldon's "Q: C"). A file
      whose pin says unsigned gives no rate (Eldon's item 1 on #1027), so "no rate in force" can
      only come from a signed pin.
    * Once the pin says signed (Eldon's Medium 1 on #982), an invoice that carries a VAT rate is
      refused when the rate cannot be used: the file missing, changed or unverified, a sign-off after
      the server's clock, the AE pack unreadable (``uae_standard_rate_unavailable``), or no rate in
      force on the date of supply (``uae_standard_rate_not_in_force``). So is VAT typed as an
      amount on an account of type Tax (Eldon's item 3 on #1027, ``typed_on_tax_account``).
    * With a rate, an invoice that carries a VAT rate is refused when the account file is not signed
      (out of the order of the partner's "R. A", fail closed), when the company's books lack the
      account, no row is on it, two are, or the row is not a percentage of the net amount; and any
      invoice with a tax amount typed on an account of type Tax (``typed_code``: beside a right VAT
      row its own words that name the row, rows "3, 5" of the read of #1027; with no row on the found
      VAT account ``uae_vat_row_missing``, Eldon's item 1 on #1049; else ``uae_vat_row_not_percentage``,
      item 3), next to a wrong rate when there is one. Beside the VAT row, a row worked out from a
      rate with an amount on another account of type Tax, or on one whose type is blank or cannot be
      read, is refused too (``uae_tax_row_on_other_tax_account``, next to a wrong rate and a typed
      row's code when there are any): Eldon's side's second read of #1027 (High); type Tax: card 15
      (2026-12-26, A); blank: "A for all as recommended" (2026-12-26 14:11:33Z); unreadable: fail closed.
    * Once the pin says signed, in both cases, a tax amount typed on an account whose type is blank
      or cannot be read is refused with its own code (``UNTYPED``, the partner's "OO: A").

    Only the account, the VAT row and the line rates are checked here; the line treatments, the VAT
    row's amount against the total tax and the lines against that total are checked at print only.
    No date of supply: refused by ``posting_refusals``, no rate is chosen."""
    return _rate_refusals(doc, fm)[0]


def _rate_refusals(doc: Any, fm: Any, seen: dict[str, Any] | None = None) -> tuple[list[str], tuple[Rows, Rows, Rows]]:
    """``rate_refusals`` and the rows it judged, from its one ``tax_rows`` call (each row's account
    type read once, item 1 of Eldon's side's read of #1059): typed on an account of type Tax, typed on
    one of a blank or unreadable type, and the rows beside the VAT row (card 15, A), so that the
    message names exactly the rows the check refused. ``seen``: what the check read and did, for the
    rules stamp (``rules_stamp``); it changes no answer."""
    from .uae_invoice_routing import _load_ae_pack  # the router imports this module

    supplied = _as_date(_get_attr_or_key(doc, SUPPLY_DATE_FIELD))
    if supplied is None:
        return [], ([], [], [])  # refused by ``posting_refusals``: never stamped
    try:
        pack = _load_ae_pack()
        ref = pack["tax"].get("taxCodesRef")
    except (OSError, ValueError, KeyError, TypeError, re.error):
        pack = None
    if pack is not None:
        rules_stamp.note(seen, "pack", packId=pack.get("packId"), version=pack.get("version"),
                         sha256=getattr(pack, "sha256", None))
    try:
        if pack is None:
            raise OSError("the AE pack could not be read")
        standard, missing = standard_rate(ref, supplied, seen=seen)
    except (OSError, ValueError, KeyError, TypeError, re.error):
        standard, missing = None, UNAVAILABLE
    if standard is None:  # the word from the read itself, never from the pin alone
        read = ((seen or {}).get("rateFile") or [{}])[-1]
        rules_stamp.note(seen, "rateCheck", state=rules_stamp.PACK_UNREADABLE if pack is None
                         else rules_stamp.NO_RATE_IN_FORCE if missing == NOT_IN_FORCE
                         else rules_stamp.NOT_CHECKED_UNSIGNED if read.get("version") and not read.get("signed")
                         else rules_stamp.RATE_FILE_UNUSABLE)
    if standard is None and not pinned_signed():
        return [], ([], [], [])  # "EE: A": the draft is warned, posting goes on
    if standard is None:
        rows = tax_rows(doc, fm)
        # A VAT rate, or VAT typed as an amount on the VAT account or on any account of type Tax.
        codes = [missing] if carries_rate(doc) or line_rates(doc, fm, seen)[1] or rows[0] else []
    else:
        rates, code, vat_row = line_rates(doc, fm, seen)  # an unreadable line rate gives UNREADABLE here first
        # "checked" only when a VAT rate other than 0 was compared with the file's rate.
        rules_stamp.note(seen, "rateCheck", state=rules_stamp.CHECKED if any(r != 0 for r in rates or [])
                         else rules_stamp.CHECKED_NO_RATE_ON_INVOICE)
        # Beside the VAT row ``line_rates`` found, read in the same pass as the typed rows (card 15, A).
        rows = tax_rows(doc, fm, shares=vat_row is not None,
                        vat_head=_get_attr_or_key(vat_row, "account_head") if vat_row is not None else None)
        wrong = ["uae_vat_rate_not_standard"] if {r for r in rates or [] if r != 0} - {standard} else []
        # A wrong rate, a typed row and a row beside the VAT row: every reason at once (Eldon's item 1
        # on #1049).
        codes = [code] if code else wrong + ([typed_code(doc, fm, seen)] if rows[0] else []) \
            + ([OTHER_TAX] if rows[2] else [])
    return codes + ([UNTYPED] if rows[1] else []), rows


def check_before_posting(doc: Any, method: str | None = None, *, frappe_module: Any = None) -> None:
    """``before_submit`` hook: refuse posting with every reason. Nothing is filled here."""
    fm = frappe_module or _frappe()
    if _is_note(doc) or not _is_uae_company(fm, _get_attr_or_key(doc, "company")):
        _clear_stamp(doc)  # no check ran, so no stamp: a value the caller sent is never kept
        return
    codes = posting_refusals(doc, _address_country(fm, _get_attr_or_key(doc, "customer_address")))
    seen: dict[str, Any] = {}
    rate_codes, typed = _rate_refusals(doc, fm, seen)  # one read per row: the codes and the names
    codes += rate_codes
    if codes:
        from .document_labels import DOCUMENT_LABELS

        # English only: the Arabic waits for the native review (ADR-0033), as in the router.
        words = []
        for code in dict.fromkeys(codes):
            text = DOCUMENT_LABELS[code][1]
            if code == "uae_special_cases_missing":  # name each blank field
                text += " (" + ", ".join(DOCUMENT_LABELS[LABEL_KEYS[f]][1] for f in missing_special_cases(doc)) + ")"
            elif code in NUMBERED and (number := named_number(doc)):
                # The account to look for: the number in force on the date of supply.
                text += " " + DOCUMENT_LABELS["uae_vat_account_number"][1] + " " + number
            elif code in (TYPED_BESIDE_VAT, UNTYPED, OTHER_TAX):  # which rows, as typed; no account number
                text += " " + DOCUMENT_LABELS["uae_tax_row_typed_rows"][1] + " " + ", ".join(typed_row_names(
                    doc, fm, rows=typed[2 if code == OTHER_TAX else 1 if code == UNTYPED else 0]))
            words.append(text)
        fm.throw(" ".join(words))
    _write_stamp(fm, doc, seen)
    _warn_if_late(fm, doc)


def _write_stamp(fm: Any, doc: Any, seen: dict[str, Any]) -> None:
    """Overwrite the stamp with what this call's check read (ADR-0177). The one new refusal: a stamp
    that cannot be built is refused, never left out (fail closed)."""
    try:
        _set(doc, STAMP_FIELD, rules_stamp.build(seen))
    except Exception as exc:
        from .document_labels import DOCUMENT_LABELS

        _log_stamp_failure(fm, exc)
        fm.throw(DOCUMENT_LABELS["uae_rules_stamp_not_written"][1])


def _log_stamp_failure(fm: Any, exc: Exception) -> None:
    """The cause in the app's log (ERROR: the engine drops a warning). ``StampNotWritten`` words are
    fixed and hold no value; of any other error only its kind and the line it came from, never its
    text or a trace (they may hold a path or a value). A log that fails never replaces the refusal."""
    try:
        if isinstance(exc, rules_stamp.StampNotWritten):
            cause = str(exc)
        else:
            frame = exc.__traceback__
            while frame is not None and frame.tb_next is not None:
                frame = frame.tb_next
            where = f" in {frame.tb_frame.f_code.co_name} line {frame.tb_lineno}" if frame is not None else ""
            cause = type(exc).__name__ + where
        fm.logger("change_engine").error("CMP-046: rules stamp not written: %s", cause)
    except Exception:  # the refusal follows anyway
        pass


__all__ = ["ALL_FIELDS", "BUYER_REGISTERED_FIELD", "FLAG_FIELDS", "INSTALLED_FIELDS", "SOURCE_FIELD",
           "STAMP_FIELD", "SUPPLY_DATE_FIELD", "check_before_posting", "keep_stamp_on_cancel", "field_definitions", "fill_defaults",
           "flag_defaults", "install_fields", "missing_special_cases", "posting_refusals",
           "print_blockers", "rate_refusals", "registered_default", "unreadable_line_rates"]
