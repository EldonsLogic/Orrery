"""One plain-text rule for free text a branded document takes from a record (ERP-025).

The same rule as the ERP-017 emails (``branded_emails.py``): a value is text, not blank, carries
no control, format (zero-width, bidi, tag), surrogate, private-use, unassigned, line or paragraph
separator character and none of the other invisible characters, and is not longer than a cap.
Escaping alone does not neutralise those characters: a direction override still reverses what a
reader sees. Unlike the email's names, zero-width joiners are refused here too, and so is a row of
more than ``MAX_MARKS`` characters that join the one before them (the emails have no such limit):
combining marks, and the letters in ``JOINING_RANGES`` (Hangul conjoining jamo, Thai and Lao
SARA AM, emoji skin tones), counted together, so a mixed row counts too. Such a row is one unit
to a browser, which cannot wrap it, and it pushed the receipt's amount off the page. Fully
vocalised Arabic, Thai, Indic and pointed Hebrew carry at most 3 marks on one letter, a Quranic
shadda with fatha, dagger alif and madda 4; ordinary Korean (precomposed syllables), a Thai or
Lao word with SARA AM and an emoji with one skin tone pass.

What the list does not cover (a row of these is not counted, so it is neither refused nor cut):
Indic consonants chained by a virama, halfwidth katakana sound marks (U+FF9E, U+FF9F), prepended
letters such as U+0D4E, regional indicator flags, and any other letter the Unicode grapheme rules
join that is not listed. Korean typed as separate jamo (decomposed, NFD) is refused once more
than 4 jamo stand together: two syllables where one has a final consonant, or any three; such
text must be stored precomposed (NFC).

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
MAX_MARKS = 4  # characters in a row that join the one before (combining marks, JOINING_RANGES)
# Letters that are not combining marks but that a browser keeps in one unit with the letter before.
JOINING_RANGES = (
    (0x1100, 0x11FF),  # Hangul conjoining jamo
    (0xA960, 0xA97F),  # Hangul jamo extended A
    (0xD7B0, 0xD7FF),  # Hangul jamo extended B
    (0x0E33, 0x0E33),  # Thai SARA AM
    (0x0EB3, 0x0EB3),  # Lao SARA AM
    (0x1F3FB, 0x1F3FF),  # emoji skin tones
)
# Every optional text field ``_render_party_card`` prints, and those of the address it formats.
PARTY_TEXT = ("name_ar", "vat_number", "cr_number", "buyer_id_type", "buyer_id_value")
ADDRESS_TEXT = ("building_no", "street", "district", "city", "postal_code", "country_code",
                "street_ar", "district_ar", "city_ar")


def joins_previous(char: str) -> bool:
    """True for a combining mark or a letter in ``JOINING_RANGES``."""
    point = ord(char)
    return (unicodedata.category(char) in ("Mn", "Mc", "Me")
            or any(low <= point <= high for low, high in JOINING_RANGES))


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
        run = run + 1 if joins_previous(char) else 0
        if run > MAX_MARKS:
            raise DocumentTextError(f"{where} has more than {MAX_MARKS} combining marks or joining "
                                    "letters in a row")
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


__all__ = ["ADDRESS_TEXT", "JOINING_RANGES", "MAX_MARKS", "MAX_TEXT", "PARTY_TEXT",
           "DocumentTextError", "check_party", "clean_text", "joins_previous", "optional_text"]
