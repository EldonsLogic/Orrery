"""One plain-text rule for free text a branded document takes from a record (ERP-025).

The same rule as the ERP-017 emails (``branded_emails.py``): a value is text, not blank, carries
no control, format (zero-width, bidi, tag), surrogate, private-use, unassigned, line or paragraph
separator character and none of the other invisible characters, and is not longer than a cap.
Escaping alone does not neutralise those characters: a direction override still reverses what a
reader sees. Unlike the email's names, zero-width joiners are refused here too, and so is a row of
more than ``MAX_MARKS`` combining marks (the emails have no such limit): such a row gets no break
point, so the browser cannot wrap it, and it pushed the receipt's amount off the page. Fully
vocalised Arabic, Thai, Indic and pointed Hebrew carry at most 3 marks on one letter, a
Quranic shadda with fatha, dagger alif and madda 4.

``check_party`` applies the rule to every text field the shared party card
(``bilingual_tax_invoice._render_party_card``) prints, before the card is rendered.

``DocumentTextError`` carries a reason that names the field only, never the value; each document
turns it into its own refusal code.
"""

from __future__ import annotations

import unicodedata
from typing import Any, Mapping

from .branded_emails import _HIDDEN, _INVISIBLE

MAX_TEXT = 140  # the engine's longest document name
MAX_MARKS = 4  # combining marks in a row (Unicode categories Mn, Mc, Me)
# Every optional text field ``_render_party_card`` prints, and those of the address it formats.
PARTY_TEXT = ("name_ar", "vat_number", "cr_number", "buyer_id_type", "buyer_id_value")
ADDRESS_TEXT = ("building_no", "street", "district", "city", "postal_code", "country_code",
                "street_ar", "district_ar", "city_ar")


class DocumentTextError(ValueError):
    """A free-text value a document cannot print; the message names the field, not the value."""


def clean_text(where: str, value: Any, max_len: int = MAX_TEXT) -> str:
    """The value stripped, or ``DocumentTextError`` if it is not plain text within ``max_len``."""
    if not isinstance(value, str) or not value.strip():
        raise DocumentTextError(f"{where} is required and must be text")
    if _INVISIBLE.search(value) or any(unicodedata.category(c) in _HIDDEN for c in value):
        raise DocumentTextError(f"{where} contains control, invisible or bidi characters")
    run = 0
    for char in value:
        run = run + 1 if unicodedata.category(char) in ("Mn", "Mc", "Me") else 0
        if run > MAX_MARKS:
            raise DocumentTextError(f"{where} has more than {MAX_MARKS} combining marks in a row")
    if len(value.strip()) > max_len:
        raise DocumentTextError(f"{where} is longer than {max_len}")
    return value.strip()


def optional_text(where: str, value: Any, max_len: int = MAX_TEXT) -> str:
    """Absent (None or "") gives ""; anything else, 0, False, [] and {} too, must be plain text."""
    return "" if value is None or value == "" else clean_text(where, value, max_len)


def check_party(key: str, party: Any) -> None:
    """``DocumentTextError`` unless the party card ``key`` holds only plain text where it prints.

    The party and its address must be mappings (an absent or empty address is allowed); the name
    is required; every other field the card prints is optional plain text.
    """
    if not isinstance(party, Mapping):
        raise DocumentTextError(f"{key} must be a mapping")
    clean_text(f"{key} name", party.get("name"))
    for field in PARTY_TEXT:
        optional_text(f"{key} {field}", party.get(field))
    address = party.get("address")
    if address is None or address == {}:
        return
    if not isinstance(address, Mapping):
        raise DocumentTextError(f"{key} address must be a mapping")
    for field in ADDRESS_TEXT:
        optional_text(f"{key} address {field}", address.get(field))


__all__ = ["ADDRESS_TEXT", "MAX_MARKS", "MAX_TEXT", "PARTY_TEXT", "DocumentTextError", "check_party",
           "clean_text", "optional_text"]
