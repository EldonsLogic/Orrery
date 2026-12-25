"""Which of a company's names is written in the letters of a language: for the chat and for the letters of the practice company."""
from __future__ import annotations

import re


def in_letters_of(name: str, lang: str) -> bool:
    """The name is written, at least in part, in the letters of this language."""
    return bool(re.search(r"[\u0621-\u064a]" if lang == "ar" else r"[A-Za-z]", name))


def name_for(names: dict, lang: str) -> str:
    """Of a company's names, the one in the letters of `lang`. An owner who gave a single name has that one in both languages."""
    return next((n for n in (names[lang], *names.values()) if in_letters_of(n, lang)), names[lang])
