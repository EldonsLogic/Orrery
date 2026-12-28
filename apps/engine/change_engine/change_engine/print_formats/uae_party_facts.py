"""The parties of a UAE tax invoice, copied when it is posted (CMP-046, ADR-0142 point 8).

When a UAE company's invoice passes every posting check, ``copy_at_posting`` writes what the UAE page
prints of the supplier and the buyer (names, Arabic names, the supplier's TRN and country, both
addresses) into a hidden field of the invoice, read from the records with the posting user's own rights:
a record that user may not read refuses posting. The copy also keeps whether tax was rounded per row,
read with the system's rights (ordinary users cannot read that setting; unreadable counts as on), so
a later change of the setting neither lets an invoice print nor stops it. The engine locks the field after posting. Every save
before that blanks it (``clear``): the engine keeps a value a client sends for a read-only field, and its
Amend button copies it.

The page prints the parties from the copy (``with_fixed_parties``), so a later change to the company,
the customer or an address never changes a reprint. It still reads those records with the printing
user's own rights first and refuses when one may not be read (ERP-025 slice 8); only the values come from
the copy. An invoice without a usable copy (posted before it existed, or changed outside the engine's
checks) is refused (``MISSING``), never filled from the records. The buyer's TRN is the invoice's own
``tax_id``, fixed at posting already; the copy does not hold it. Nothing here is an amount (ADR-0031).
"""

from __future__ import annotations

import json
from typing import Any

from .bilingual_tax_invoice import _get_attr_or_key, invoice_parties

PARTY_FACTS_FIELD = "custom_uae_party_facts"
VERSION = 1
MISSING = "uae_party_facts_missing"  # no copy, or one that cannot be read: refused at print
NOT_READABLE = "uae_party_facts_not_readable"  # a party record the posting user may not read
_SELLER_KEYS = frozenset({"name", "name_ar", "vat_number", "country_code", "address"})
_BUYER_KEYS = frozenset({"name", "name_ar", "address"})
_KEYS = {"version", "seller", "buyer", "rounds_tax_per_row"}


def party_copy(fm: Any, doc: Any) -> str:
    """The copy as JSON text. Raises ``InvoiceReadRefused`` when the user may not read a record, and
    the engine's own error when the database is lost (``invoice_parties``)."""
    from .uae_invoice_routing import _rounds_tax_per_row  # the router imports this module

    seller, buyer = invoice_parties(doc, fm)
    data = {"version": VERSION, "seller": {k: v for k, v in seller.items() if k in _SELLER_KEYS},
            "buyer": None if buyer is None else {k: v for k, v in buyer.items() if k in _BUYER_KEYS},
            "rounds_tax_per_row": _rounds_tax_per_row(fm)}
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def _set(doc: Any, value: str) -> None:
    if isinstance(doc, dict):
        doc[PARTY_FACTS_FIELD] = value
    else:
        setattr(doc, PARTY_FACTS_FIELD, value)


def clear(doc: Any) -> None:
    """Blank the field on a save (``validate``); only posting writes it."""
    _set(doc, "")


def copy_at_posting(fm: Any, doc: Any, refuse: Any) -> None:
    """Write the copy; ``refuse(codes)`` stops posting when a record may not be read."""
    from .bilingual_tax_invoice import InvoiceReadRefused

    try:
        value = party_copy(fm, doc)
    except InvoiceReadRefused:
        refuse([NOT_READABLE])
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
    this code wrote: not JSON, another version, another key or type."""
    raw = _get_attr_or_key(doc, PARTY_FACTS_FIELD)
    if raw in (None, ""):
        return None
    data = json.loads(raw) if isinstance(raw, str) else None
    if (not isinstance(data, dict) or set(data) != _KEYS or data["version"] != VERSION
            or not isinstance(data["rounds_tax_per_row"], bool) or not _party(data["seller"], _SELLER_KEYS)
            or not (data["buyer"] is None or _party(data["buyer"], _BUYER_KEYS))):
        raise ValueError("not a copy of the parties")
    return data


def stored_parties(doc: Any) -> tuple[dict[str, Any], dict[str, Any] | None] | None:
    """``(seller, buyer)`` of the copy; None when the invoice holds none (``stored_copy``)."""
    data = stored_copy(doc)
    return None if data is None else (data["seller"], data["buyer"])


def stored_rounding(doc: Any) -> bool:
    """Whether tax was rounded per row when the invoice was posted; True without a usable copy."""
    try:
        data = stored_copy(doc)
    except ValueError:
        return True
    return True if data is None else data["rounds_tax_per_row"]


def with_fixed_parties(doc: Any, invoice: dict[str, Any]) -> dict[str, Any]:
    """``invoice`` with the parties of the copy, the buyer's TRN from the invoice's ``tax_id``;
    unchanged when there is no copy. A copy that cannot be read is refused (``MISSING``)."""
    from .uae_invoice_routing import UaeInvoiceNotPrintable  # the router imports this module

    try:
        parties = stored_parties(doc)
    except ValueError as exc:  # json.JSONDecodeError is one
        raise UaeInvoiceNotPrintable([MISSING]) from exc
    if parties is None:
        return invoice
    seller, buyer = parties
    if buyer is not None:
        buyer = {**buyer, "vat_number": str(_get_attr_or_key(doc, "tax_id") or "").strip() or None}
    return {**invoice, "seller": seller, "buyer": buyer}


__all__ = ["MISSING", "NOT_READABLE", "PARTY_FACTS_FIELD", "clear", "copy_at_posting", "party_copy",
           "stored_copy", "stored_parties", "stored_rounding", "with_fixed_parties"]
