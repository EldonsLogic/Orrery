"""Search keys for Arabic and English text (OPR-025). Pure, deterministic; for matching only, never for display.

`key(text)`: NFKC; drop bidi, zero-width and tag controls, tatweel and Arabic diacritics (harakat, superscript alef,
Quranic marks); alef forms (آ أ إ ٱ) to bare alef; ta marbuta to ha; alef maqsura and Farsi yeh to ya; Farsi kaf to
kaf; Arabic-Indic and Eastern digits to ASCII; casefold; punctuation to spaces; whitespace collapsed. Hamza on waw or
ya is kept (it changes the word). The definite article is handled in `words` and `terms`: a word or term starting with
ال (four letters or more) also counts without it, so شركة finds الشركة and الشركة finds شركة. A term keeps its original
form beside the bare one (`terms` returns alternatives), so a word that only looks like it starts with the article
(إلغاء, إلكتروني, إلهام) is still found by its stored column; a query that is only the article is refused. The same
function builds the stored normalised column and the query, so both sides always agree; a backend that stores columns
must use this function, never a second copy of the rules. `clean(text)` removes the bidi, zero-width and tag
controls from a value shown back to the caller (display, not matching)."""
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
_CONTROLS = _BIDI | _ZW | set(range(0xE0000, 0xE0080))
_DROP = _CONTROLS | {0x0640} | _MARKS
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


def clean(value, depth: int = 0):
    """`value` with bidi, zero-width and tag controls removed from every string in it, nested objects and lists
    included (to a depth of 8; anything deeper is dropped); other values unchanged."""
    if isinstance(value, str):
        return "".join(c for c in value if ord(c) not in _CONTROLS)
    if isinstance(value, (dict, list)) and depth >= 8:
        return None
    if isinstance(value, dict):
        return {k: clean(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v, depth + 1) for v in value]
    return value


def _bare(word: str) -> str:
    return word[2:] if word.startswith(_AL) and len(word) >= 4 else word


def words(text_key: str) -> frozenset:
    """The matchable words of a normalised value: each word, plus the word without a leading ال."""
    ws = text_key.split()
    return frozenset(ws) | frozenset(_bare(w) for w in ws)


def terms(query) -> tuple:
    """Distinct query terms in order, each a tuple of alternatives: `(word,)`, or `(word, word without ال)` when it
    starts with the article. () when the query is empty, too long, has too many terms, a term shorter than
    MIN_TERM_CHARS or longer than MAX_TERM_CHARS, or a term that is only the article (the caller refuses)."""
    if not isinstance(query, str) or len(query) > MAX_QUERY_CHARS:
        return ()
    ws = tuple(dict.fromkeys(key(query).split()))
    if not ws or len(ws) > MAX_TERMS or any(_AL in (w, _bare(w)) or not MIN_TERM_CHARS <= len(w) <= MAX_TERM_CHARS
                                            for w in ws):
        return ()  # the article alone, or a word whose bare form is the article (الال), would match every ال word
    return tuple(tuple(dict.fromkeys((w, _bare(w)))) for w in ws)


def term_matches(alts, text_key: str) -> bool:
    """True when one alternative of a term is a prefix of some word of `text_key`."""
    ws = words(text_key)
    return any(w.startswith(a) for a in alts for w in ws)


def term_matches_any(terms_, text_key: str) -> bool:
    """True when at least one term matches `text_key` (which fields a hit matched on)."""
    return any(term_matches(t, text_key) for t in terms_)


def matches(terms_, text_key: str) -> bool:
    """True when every term (tuple of alternatives) is a prefix of some word of `text_key` (a value already passed
    through `key`)."""
    return bool(terms_) and all(term_matches(t, text_key) for t in terms_)
