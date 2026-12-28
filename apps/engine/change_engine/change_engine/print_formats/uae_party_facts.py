"""The parties of a UAE tax invoice, copied when it is posted (CMP-046, ADR-0142 point 8).

When a UAE company's invoice passes every posting check, ``copy_at_posting`` writes what the UAE page
prints of the supplier and the buyer (names, Arabic names, the supplier's TRN and country, both
addresses) into a hidden field of the invoice, read from the records with the posting user's own rights:
a record that user may not read refuses posting. The buyer's address is copied only when the invoice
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
page reads it from the invoice (``uae_invoice_routing._uae_payload``).

Before posting, the draft is warned of the party details the UAE page will refuse for good
(``print_refusals``), from the same values the copy would hold, in the way of the warning Eldon asked for
on advances and several deliveries (ADR-0142, ``uae_invoice_facts.print_blockers``); extended to the
party details by #1161 review M1, with no founder's word yet. Nothing here is an amount (ADR-0031).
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
    Raises ``InvoiceReadRefused`` when the user may not read a record, and the engine's own error when
    the database is lost (``invoice_parties``)."""
    seller, buyer = invoice_parties(doc, fm, primary_address=False)
    return ({k: v for k, v in seller.items() if k in _SELLER_KEYS},
            None if buyer is None else {k: v for k, v in buyer.items() if k in _BUYER_KEYS})


def party_copy(fm: Any, doc: Any) -> str:
    """The copy as JSON text (``copied_parties`` and the per-row tax rounding setting)."""
    from .uae_invoice_routing import _rounds_tax_per_row  # the router imports this module

    seller, buyer = copied_parties(fm, doc)
    data = {"version": VERSION, "seller": seller, "buyer": buyer, "rounds_tax_per_row": _rounds_tax_per_row(fm)}
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def print_refusals(fm: Any, doc: Any) -> list[str]:
    """The codes of the party details the UAE page refuses, by its own rule (``_party_refusals``), on
    the values the copy would hold: the supplier's name and address, the supplier's TRN, the buyer's
    name and address. They cannot be corrected once posted. Empty when the user may not read a record:
    posting refuses that user (``NOT_READABLE``). The buyer's TRN and registration are the invoice's
    own fields, checked at posting already, and not judged here."""
    from .uae_invoice_routing import _ae_pack, _party, _party_refusals  # the router imports this module

    try:
        seller, buyer = copied_parties(fm, doc)
    except InvoiceReadRefused:
        return []
    payload = {"seller": _party(seller),
               "buyer": None if buyer is None else {**_party(buyer), "vat_number": None, "vat_registered": False}}
    return _party_refusals(payload, re.compile(_ae_pack()["tax"]["vatNumberPattern"]))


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
    be read or the print would not read the copy back (``TOO_LONG``, see ``MAX_CHARS``)."""
    try:
        value = party_copy(fm, doc)
    except InvoiceReadRefused:
        refuse([NOT_READABLE])
        return
    try:
        stored_copy({PARTY_FACTS_FIELD: value})
    except ValueError:
        refuse([TOO_LONG])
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


__all__ = ["MAX_CHARS", "MISSING", "NOT_READABLE", "PARTY_FACTS_FIELD", "TOO_LONG", "clear", "copied_parties",
           "copy_at_posting", "party_copy", "print_refusals", "stored_copy", "stored_parties", "stored_rounding",
           "with_fixed_parties"]
