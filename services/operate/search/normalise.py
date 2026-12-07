"""Search keys for Arabic and English text (OPR-025). Pure, deterministic; for matching only, never for display.

`key(text)`: NFKC; drop bidi, zero-width and tag controls, tatweel and Arabic diacritics (harakat, superscript alef,
Quranic marks); alef forms (آ أ إ ٱ) to bare alef; ta marbuta to ha; alef maqsura and Farsi yeh to ya; Farsi kaf to
kaf; Arabic-Indic and Eastern digits to ASCII; casefold; punctuation to spaces; whitespace collapsed. Hamza on waw or
ya is kept (it changes the word). The definite article is handled in `words` and `terms`: a word or term starting with
ال (four letters or more) also counts without it, so شركة finds الشركة and الشركة finds شركة. The same function builds the stored normalised column and the query, so both sides
always agree; a backend that stores columns must use this function, never a second copy of the rules."""
from __future__ import annotations

import re
import unicodedata

NORMALISER_VERSION = 1  # stored with any normalised column; a change to these rules means a reindex
MAX_QUERY_CHARS = 200
MAX_TERMS = 8
MIN_TERM_CHARS = 2      # one-letter prefixes would enumerate records
MAX_TERM_CHARS = 64
_AL = "ال"

_BIDI = set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A)) | {0x200E, 0x200F, 0x061C}
_ZW = {0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x180E, 0x00AD, 0x034F}
_MARKS = set(range(0x0610, 0x061B)) | set(range(0x064B, 0x0660)) | {0x0670} | set(range(0x06D6, 0x06EE))
_DROP = _BIDI | _ZW | set(range(0xE0000, 0xE0080)) | {0x0640} | _MARKS
_MAP = {0x0622: "ا", 0x0623: "ا", 0x0625: "ا", 0x0671: "ا", 0x0629: "ه", 0x0649: "ي", 0x06CC: "ي", 0x06A9: "ك"}
_MAP.update({0x0660 + i: str(i) for i in range(10)})
_MAP.update({0x06F0 + i: str(i) for i in range(10)})
_PUNCT = re.compile(r"[^\w\s]|_", re.UNICODE)


def key(text) -> str:
    """The normalised search key of `text` ("" for anything that is not a string)."""
    if not isinstance(text, str):
        return ""
    t = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", text).casefold())  # casefold first: İ -> i̇
    t = "".join(_MAP.get(ord(c), c) for c in t if ord(c) not in _DROP and unicodedata.category(c) != "Mn")
    t = _PUNCT.sub(" ", t)
    return " ".join(t.split())


def _bare(word: str) -> str:
    return word[2:] if word.startswith(_AL) and len(word) >= 4 else word


def words(text_key: str) -> frozenset:
    """The matchable words of a normalised value: each word, plus the word without a leading ال."""
    ws = text_key.split()
    return frozenset(ws) | frozenset(_bare(w) for w in ws)


def terms(query) -> tuple:
    """Distinct query terms in order, or () when the query is empty, too long, has too many terms or a term shorter
    than MIN_TERM_CHARS or longer than MAX_TERM_CHARS (the caller refuses). A leading ال is dropped from a term."""
    if not isinstance(query, str) or len(query) > MAX_QUERY_CHARS:
        return ()
    out = tuple(dict.fromkeys(_bare(t) for t in key(query).split()))
    if not out or len(out) > MAX_TERMS or any(not MIN_TERM_CHARS <= len(t) <= MAX_TERM_CHARS for t in out):
        return ()
    return out


def matches(terms_, text_key: str) -> bool:
    """True when every term is a prefix of some word of `text_key` (a value already passed through `key`)."""
    ws = words(text_key)
    return bool(terms_) and all(any(w.startswith(t) for w in ws) for t in terms_)
