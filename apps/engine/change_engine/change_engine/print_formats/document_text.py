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

``DocumentTextError`` carries a reason that names the field only, never the value; each document
turns it into its own refusal code.
"""

from __future__ import annotations

import unicodedata
from typing import Any

from .branded_emails import _HIDDEN, _INVISIBLE

MAX_TEXT = 140  # the engine's longest document name
MAX_MARKS = 4  # combining marks in a row (Unicode categories Mn, Mc, Me)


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


__all__ = ["MAX_MARKS", "MAX_TEXT", "DocumentTextError", "clean_text"]
