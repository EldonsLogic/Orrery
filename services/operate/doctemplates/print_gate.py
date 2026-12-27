"""Before a tax invoice is printed with a company's branding: the check of the buyer's VAT number (WEB-009, from #678).

Everything is read from the invoice's own data, in the shape the renderers take, never from a title, a label or a name.
The one rule that is applied exists already: the number must match `tax.vatNumberPattern` of the seller's country pack.
Both founders decided on #678 that a standard tax invoice without the buyer's number is refused. No tax is worked out.
The kind of invoice counts only when it is stated on the document. A kind that a reader worked out, for example from a
sale at the till or from missing buyer data, says nothing about the buyer and is refused like no kind at all.

`print_invoice` is the only door to a tax invoice renderer in this lane; a test looks for any other one."""
from __future__ import annotations

import copy
import re
from typing import Any, Callable, Mapping

# Countries whose branded tax invoice is ready. The UAE layout waits for CMP-046, which also has to say what holds for
# a buyer who is stated as not registered; Egypt has no layout, and its pack still takes almost any text as a number
# (ADR-0170 item 7, nine digits); Qatar has no VAT.
OPEN_COUNTRIES = frozenset({"SA"})
KINDS, STATED = ("standard", "simplified"), "stated"
OK, NOT_NEEDED = "ok", "not_needed"
PRINTABLE = frozenset({OK, NOT_NEEDED})
CODES = (OK, NOT_NEEDED, "missing", "invalid", "type_unknown", "country_closed", "unavailable")


class PrintRefused(Exception):
    """The invoice is not printed. `code` is one of CODES."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _part(value: Any, key: str) -> Any:
    return value.get(key) if isinstance(value, Mapping) else None


def verdict(invoice: Any, pack_of: Callable[[str], Mapping]) -> str:
    """One of CODES. `invoice` holds `invoice_type` with its `invoice_type_source`, `buyer.vat_number` and the seller's
    country, beside its name or in its address; `pack_of(country)` gives the country pack."""
    seller = _part(invoice, "seller")
    stated = [c for c in (_part(seller, "country_code"), _part(_part(seller, "address"), "country_code")) if c]
    country = stated[0] if stated else None
    if any(c != country for c in stated) or not isinstance(country, str) or country not in OPEN_COUNTRIES:
        return "country_closed"
    kind = _part(invoice, "invoice_type")
    if kind not in KINDS or _part(invoice, "invoice_type_source") != STATED:
        return "type_unknown"
    if kind == "simplified":
        return NOT_NEEDED
    number = _part(_part(invoice, "buyer"), "vat_number")
    if number is None or (isinstance(number, str) and not number.strip()):
        return "missing"
    try:
        pack = pack_of(country)
        if pack["countryCode"] != country:
            return "unavailable"
        pattern = re.compile(pack["tax"]["vatNumberPattern"])
    except Exception:  # noqa: BLE001  no rule to check against: not printed
        return "unavailable"
    return OK if isinstance(number, str) and pattern.fullmatch(number.strip()) else "invalid"


def print_invoice(invoice: Mapping, pack_of: Callable[[str], Mapping], render: Callable[[dict], Any]) -> Any:
    """`render(invoice)` after the check, or `PrintRefused`. What is checked is the copy that is printed."""
    snapshot = copy.deepcopy(dict(invoice))
    code = verdict(snapshot, pack_of)
    if code not in PRINTABLE:
        raise PrintRefused(code)
    return render(snapshot)
