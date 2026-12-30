"""The parties of a UAE tax invoice, copied when it is posted (CMP-046, ADR-0142 point 8).

When a UAE company's invoice passes every other posting check, ``copy_at_posting`` writes what the UAE
page prints of the supplier and the buyer (names, Arabic names, the supplier's TRN and country, both
addresses) into a hidden field of the invoice, read from the records with the posting user's own rights:
a record that user may not read refuses posting. The supplier's TRN is the Company record's at posting; an
invoice whose own ``company_tax_id`` says another is refused (``TRN_NOT_CURRENT``, #1182 review High). So does every value of the copy the UAE page would refuse
for good, and tax rounding per row (``print_refusals``); nothing is then written. One exception (card 32,
ADR-0183 point 7): a company without a TRN posts an invoice that carries no VAT; the tax invoice page refuses it and the plain page prints it. The buyer's address is copied only when the invoice
names one (``customer_address``); the customer's primary address is never copied, as the print's rights
check could not tell which address the copy holds (#1161 review Low 2). The copy also keeps whether
tax was rounded per row, read with the system's rights (ordinary users cannot read that setting; unreadable counts as on), so
a later change of the setting neither lets an invoice print nor stops it. The engine locks the field after posting. Every save
before that blanks it (``clear``): the engine keeps a value a client sends for a read-only field, and its
Amend button copies it.

The page prints the parties from the copy (``with_fixed_parties``), so a later change to the company,
the customer or an address never changes a reprint. It still reads those records with the printing
user's own rights first and refuses when one may not be read (ERP-025 slice 8); only the values come from
the copy. A copy always holds a UAE supplier, so it always takes the UAE page (an explicit neutral mode
is refused). An invoice without a
usable copy (posted before it existed, or changed outside the engine's checks) whose company is still
in the UAE is refused (``MISSING``). One whose company's country was changed later takes the page of
that country, read from the live records as before this copy existed (#1161 review Low 4). The buyer's
TRN is the invoice's own ``tax_id``, fixed at posting already; the copy does not hold it, and the UAE
page reads it from the invoice (``uae_invoice_routing._uae_buyer``); posting judges its format.

Those refusals follow the partner's answer of 2026-12-29 (refuse at posting, #1161 review M1); the
draft is warned of the same codes before. Nothing here is an amount (ADR-0031).
"""

from __future__ import annotations

import json
import re
from typing import Any

from .bilingual_tax_invoice import InvoiceReadRefused, _get_attr_or_key, invoice_parties

PARTY_FACTS_FIELD = "custom_uae_party_facts"
VERSION = 1
MISSING = "uae_party_facts_missing"  # no copy, or one that cannot be read: refused at print
NOT_READABLE = "uae_party_facts_not_readable"  # a party record the posting user may not read
TOO_LONG = "uae_party_facts_too_long"  # a copy the print would not read back: refused at posting
# The invoice's own ``company_tax_id`` is not the TRN on the Company record at posting (#1182 review High):
# refused at posting. The engine fills that field from the record on each draft save and on an insert, not
# on the posting save of a saved draft, and keeps a value a caller sends then (frappe 15.131.0
# ``Document.get_invalid_links``). The record is the truth: the copy holds its TRN, and an invoice that says
# another one (spaces taken away; a blank one too) is saved again first. Not on the draft: a draft save
# has just filled the field from the record.
TRN_NOT_CURRENT = "uae_supplier_trn_not_current"
# Characters of the copy's text. Its 18 texts come from fields of at most 140 characters (address lines
# 240) at the engine's standard lengths; even if every character were escaped, the copy stays under a
# third of this (test_the_longest_copy_of_standard_fields_is_read_back). Only a field a site lengthened,
# or the invoice's own customer name (a longer text field, read only, filled from the customer's
# 140-character name) holding tens of thousands of characters, can pass it. Posting refuses such a copy
# (TOO_LONG), so no invoice posts that can never print for this reason.
MAX_CHARS = 65536
_SELLER_KEYS = frozenset({"name", "name_ar", "vat_number", "country_code", "address"})
_BUYER_KEYS = frozenset({"name", "name_ar", "address"})
_KEYS = {"version", "seller", "buyer", "rounds_tax_per_row"}


def copied_parties(fm: Any, doc: Any) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """``(seller, buyer)`` as the copy holds them, read with the user's own rights; no primary address.
    The seller's TRN is the Company record's only, never the invoice's own field (``trn_not_current``).
    Raises ``InvoiceReadRefused`` when the user may not read a record, and the engine's own error when
    the database is lost (``invoice_parties``)."""
    seller, buyer = invoice_parties(doc, fm, primary_address=False, seller_tax_id_from_record=True)
    return ({k: v for k, v in seller.items() if k in _SELLER_KEYS},
            None if buyer is None else {k: v for k, v in buyer.items() if k in _BUYER_KEYS})


def _rounds(fm: Any) -> bool:
    from .uae_invoice_routing import _rounds_tax_per_row  # the router imports this module

    return _rounds_tax_per_row(fm)


def _dumped(seller: dict[str, Any], buyer: dict[str, Any] | None, rounds: bool) -> str:
    data = {"version": VERSION, "seller": seller, "buyer": buyer, "rounds_tax_per_row": rounds}
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def party_copy(fm: Any, doc: Any) -> str:
    """The copy as JSON text (``copied_parties`` and the per-row tax rounding setting)."""
    return _dumped(*copied_parties(fm, doc), _rounds(fm))


# Refused at posting by ``posting_refusals`` already, from the same invoice fields.
_REGISTRATION = frozenset({"uae_buyer_registration_missing", "uae_buyer_trn_missing", "uae_buyer_trn_unexpected"})
ROUNDING = "uae_row_tax_rounding_unsupported"


def _judged(doc: Any, seller: dict[str, Any], buyer: dict[str, Any] | None, rounds: bool) -> list[str]:
    """The page's own rule (``_party_refusals``) on these values, with the buyer's TRN as the page reads
    it from the invoice (``_uae_buyer``), and the rounding setting. Raises ``UaeInvoiceNotPrintable``
    when the AE pack cannot be read."""
    from .uae_invoice_routing import _ae_pack, _party, _party_refusals, _uae_buyer  # the router imports this

    seen = None if buyer is None else _uae_buyer(doc, _party(buyer))
    if seen is not None and seen["vat_registered"] is None:
        # No registration answer: posting refuses that first (``posting_refusals``), and the TRN is judged
        # once the answer says whether the page prints it.
        seen = {**seen, "vat_number": None}
    payload = {"seller": _party(seller), "buyer": seen}
    codes = _party_refusals(payload, re.compile(_ae_pack()["tax"]["vatNumberPattern"]))
    if _no_trn(seller):  # card 32: no TRN refuses only an invoice that carries VAT; a wrong one always
        from .uae_invoice_facts import SUPPLIER_TRN_NEEDED, carries_vat  # imports this module

        needed = [SUPPLIER_TRN_NEEDED] if carries_vat(doc) else []
        codes = [n for c in codes for n in (needed if c == "uae_supplier_trn_invalid" else [c])]
    return [c for c in codes if c not in _REGISTRATION] + ([ROUNDING] if rounds else [])


def _no_trn(seller: dict[str, Any]) -> bool:
    return not str(seller.get("vat_number") or "").strip()


def trn_not_current(doc: Any, seller: dict[str, Any]) -> bool:
    """True when the invoice's own ``company_tax_id`` is not the TRN of the Company record read for the
    copy (``seller``), spaces taken away; a blank field and a record with a TRN differ, and so do a field
    with a TRN and a record without one. An unreadable field differs (fail closed)."""
    own = _get_attr_or_key(doc, "company_tax_id")
    if own is not None and not isinstance(own, str):
        return True
    return (own or "").strip() != str(seller.get("vat_number") or "").strip()


def plain_sale(fm: Any, doc: Any) -> bool:
    """True when the company has no TRN on its record and the invoice carries no VAT (card 32): it posts and
    prints as a plain invoice, so its draft is warned of the plain page's list (PR 1186 review M2). False when
    the user may not read a record (posting refuses). An invoice that carries VAT reads no record here (#1182
    review Nit 5); one without reads them a second time after ``print_refusals``."""
    from .uae_invoice_facts import carries_vat  # imports this module

    if carries_vat(doc):
        return False
    try:
        seller, _ = copied_parties(fm, doc)
    except InvoiceReadRefused:
        return False
    return _no_trn(seller)


def print_refusals(fm: Any, doc: Any) -> list[str]:
    """The codes the UAE page refuses for good on the values the copy would hold: the supplier's name,
    address, address country and TRN, the buyer's name, address and TRN format, and per-row tax rounding.
    Posting refuses them (``copy_at_posting``); the draft is warned of them. No TRN only when the invoice carries
    VAT (card 32, ``_judged``). Only the rounding code
    when the user may not read a record: posting refuses that user (``NOT_READABLE``)."""
    try:
        seller, buyer = copied_parties(fm, doc)
    except InvoiceReadRefused:
        return [ROUNDING] if _rounds(fm) else []
    return _judged(doc, seller, buyer, _rounds(fm))


def _set(doc: Any, value: str) -> None:
    if isinstance(doc, dict):
        doc[PARTY_FACTS_FIELD] = value
    else:
        setattr(doc, PARTY_FACTS_FIELD, value)


def clear(doc: Any) -> None:
    """Blank the field on a save (``validate``); only posting writes it."""
    _set(doc, "")


def copy_at_posting(fm: Any, doc: Any, refuse: Any) -> None:
    """Write the copy; ``refuse(codes)`` stops posting, and nothing is written, when a record may not
    be read, when the invoice's own company TRN is not the Company record's (``TRN_NOT_CURRENT``, first),
    when the page would refuse a value of the copy for good (``_judged``, except no TRN on an invoice
    without VAT; also when the AE pack
    cannot be read), or when the print would not read the copy back (``TOO_LONG``, see ``MAX_CHARS``).
    The records are read once: the values judged are the values written."""
    from .uae_invoice_routing import UaeInvoiceNotPrintable  # the router imports this module

    try:
        seller, buyer = copied_parties(fm, doc)
    except InvoiceReadRefused:
        refuse([NOT_READABLE])
        return
    rounds = _rounds(fm)
    try:
        codes = _judged(doc, seller, buyer, rounds)
    except UaeInvoiceNotPrintable as exc:  # fail closed
        codes = list(exc.codes)
    if trn_not_current(doc, seller):
        codes.insert(0, TRN_NOT_CURRENT)
    value = _dumped(seller, buyer, rounds)
    try:
        stored_copy({PARTY_FACTS_FIELD: value})
    except ValueError:
        codes.append(TOO_LONG)
    if codes:
        refuse(codes)
        return
    _set(doc, value)


def _text(value: Any) -> bool:
    return value is None or isinstance(value, str)


def _party(value: Any, keys: frozenset[str]) -> bool:
    if not isinstance(value, dict) or set(value) - keys:
        return False
    address = value.get("address", {})
    return (all(_text(v) for k, v in value.items() if k != "address") and isinstance(address, dict)
            and all(isinstance(k, str) and isinstance(v, str) for k, v in address.items()))


def stored_copy(doc: Any) -> dict[str, Any] | None:
    """The copy; None when the invoice holds none. Raises ``ValueError`` for a copy that is not one
    this code wrote: longer than ``MAX_CHARS``, not JSON (also nested too deep to read), another
    version (only the integer 1), another key or type, or a supplier outside the UAE."""
    raw = _get_attr_or_key(doc, PARTY_FACTS_FIELD)
    if raw in (None, ""):
        return None
    if not isinstance(raw, str) or len(raw) > MAX_CHARS:
        raise ValueError("not a copy of the parties")
    try:
        data = json.loads(raw)
    except RecursionError as exc:
        raise ValueError("not a copy of the parties") from exc
    if (not isinstance(data, dict) or set(data) != _KEYS or type(data["version"]) is not int
            or data["version"] != VERSION or not isinstance(data["rounds_tax_per_row"], bool)
            or not _party(data["seller"], _SELLER_KEYS) or data["seller"].get("country_code") != "AE"
            or not (data["buyer"] is None or _party(data["buyer"], _BUYER_KEYS))):
        raise ValueError("not a copy of the parties")
    return data


def stored_parties(doc: Any) -> tuple[dict[str, Any], dict[str, Any] | None] | None:
    """``(seller, buyer)`` of the copy; None when the invoice holds none (``stored_copy``)."""
    data = stored_copy(doc)
    return None if data is None else (data["seller"], data["buyer"])


def stored_rounding(doc: Any) -> bool:
    """Whether tax was rounded per row when the invoice was posted; True without a copy. Its one caller,
    the router, has refused a copy it cannot read (``with_fixed_parties``) and an invoice without one
    before it asks; a copy that cannot be read raises ``ValueError`` here (no page either way)."""
    data = stored_copy(doc)
    return True if data is None else data["rounds_tax_per_row"]


def with_fixed_parties(doc: Any, invoice: dict[str, Any]) -> dict[str, Any]:
    """``invoice`` with the parties of the copy; unchanged when there is no copy. A copy that cannot be
    read is refused (``MISSING``). The copy's buyer has no TRN: a copy always takes the UAE page, which
    reads the TRN from the invoice's ``tax_id`` (``_uae_payload``)."""
    from .uae_invoice_routing import UaeInvoiceNotPrintable  # the router imports this module

    try:
        parties = stored_parties(doc)
    except ValueError as exc:  # json.JSONDecodeError is one
        raise UaeInvoiceNotPrintable([MISSING]) from exc
    if parties is None:
        return invoice
    seller, buyer = parties
    return {**invoice, "seller": seller, "buyer": buyer}


__all__ = ["MAX_CHARS", "MISSING", "NOT_READABLE", "PARTY_FACTS_FIELD", "ROUNDING", "TOO_LONG", "TRN_NOT_CURRENT", "clear",
           "copied_parties",
           "copy_at_posting", "party_copy", "plain_sale", "print_refusals", "stored_copy", "stored_parties", "stored_rounding",
           "trn_not_current", "with_fixed_parties"]
