"""Section 3.3 sanitisation: deterministic, pure functions."""
from __future__ import annotations

import re
import unicodedata

try:
    from . import confusables
except ImportError:  # loaded by file path (operate runtime untrusted.py), not as a package
    import importlib.util as _ilu
    from pathlib import Path as _Path

    _spec = _ilu.spec_from_file_location("_seshna_confusables", _Path(__file__).with_name("confusables.py"))
    confusables = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(confusables)

BIDI = set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A)) | {0x200E, 0x200F, 0x061C}
ZERO_WIDTH = {0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x180E, 0x00AD}
TAGS = range(0xE0000, 0xE0080)
# Other default-ignorable / invisible format characters (F3): variation selectors, fillers, invisible
# operators, combining grapheme joiner, Khmer inherent vowels, Mongolian selectors, musical formatting.
# ZWJ/ZWNJ stay in ZERO_WIDTH (stripped and flagged; the Arabic/Persian joiner question is open).
INVISIBLE = ({0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFFA0, 0x180B, 0x180C, 0x180D, 0x180F}
             | set(range(0x2061, 0x2065)) | set(range(0xFE00, 0xFE10)) | set(range(0xE0100, 0xE01F0))
             | set(range(0xFFF0, 0xFFF9)) | set(range(0x1D173, 0x1D17B)))
_KEEP_CC = {0x09, 0x0A, 0x0D}
_DIGITS = {**{0x0660 + i: ord("0") + i for i in range(10)}, **{0x06F0 + i: ord("0") + i for i in range(10)}}
_ARABIC_NORM = {0x0623: 0x0627, 0x0625: 0x0627, 0x0622: 0x0627, 0x0649: 0x064A, 0x0640: None}
_CONF = confusables.table()  # full UTS #39 data; raises (fails closed) on a missing or altered table
_SCRIPTS = ("LATIN", "CYRILLIC", "GREEK", "ARABIC", "HEBREW", "ARMENIAN")
_TOKEN = re.compile(r"[^\W_]+(?:[.\-@][^\W_]+)*", re.UNICODE)


def strip_controls(text: str) -> tuple:
    """Return (clean, counts) removing bidi, zero-width, tag, other invisible and control characters.
    VS15/VS16 are kept only directly after a symbol (emoji presentation)."""
    counts = {"bidi": 0, "zero_width": 0, "unicode_tag": 0, "invisible": 0, "control": 0}
    out = []
    for ch in text:
        o = ord(ch)
        if o in (0xFE0E, 0xFE0F) and out and unicodedata.category(out[-1]) == "So":
            out.append(ch)
        elif o in INVISIBLE:
            counts["invisible"] += 1
        elif unicodedata.category(ch) == "Cc" and o not in _KEEP_CC:
            counts["control"] += 1
        elif o in BIDI:
            counts["bidi"] += 1
        elif o in ZERO_WIDTH:
            counts["zero_width"] += 1
        elif o in TAGS:
            counts["unicode_tag"] += 1
        else:
            out.append(ch)
    return "".join(out), counts


def comparison_copy(text: str) -> str:
    """Comparison copy only: NFKC first (Q-93), then digits to ASCII, diacritics and tatweel dropped, alef
    forms unified. The display copy is never changed by this."""
    out = []
    for ch in unicodedata.normalize("NFKC", text).translate(_DIGITS):
        o = ord(ch)
        if 0xFF01 <= o <= 0xFF5E or 0x1D400 <= o <= 0x1D7FF:  # fullwidth, math alphanumerics (F7)
            ch = unicodedata.normalize("NFKC", ch)
        o = ord(ch[0])
        if o in _ARABIC_NORM:
            if _ARABIC_NORM[o] is None:
                continue
            ch = chr(_ARABIC_NORM[o])
        elif unicodedata.category(ch[0]) == "Mn":
            continue
        out.append(ch)
    return "".join(out).casefold()


def _script(ch: str) -> str:
    if not ch.isalpha():
        return ""
    name = unicodedata.name(ch, "")
    for s in _SCRIPTS:
        if name.startswith(s):
            return s
    return "OTHER"


def skeleton(token: str) -> str:
    """UTS #39 skeleton: compatibility-fold (fullwidth, math alphanumerics, ligatures), NFD, map each
    character to its prototype from the full table, NFD again, then casefold."""
    t = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", token))
    t = "".join(_CONF.get(ord(c), c) for c in t)
    return unicodedata.normalize("NFD", t).casefold()


def _variants(text: str):
    """Case variants: the confusables table maps lower- and upper-case letters differently (UTS #39), so a
    skeleton taken from one casing can miss the other ("АСМЕ" vs "acme")."""
    return {text, text.casefold(), text.upper(), text.lower()}


def _confusable(text: str, prot: dict) -> bool:
    """True when some case variant of `text` has the skeleton of a protected name and `text` is not that name."""
    names = set()
    for v in _variants(text):
        names |= prot.get(skeleton(v), set())
    return bool(names) and text.casefold() not in names


def script_flags(text: str, protected: tuple) -> list:
    """`mixed_script` for tokens mixing scripts; `confusable` when a token's skeleton equals a
    protected name but the token itself does not."""
    flags = set()
    prot: dict = {}  # skeleton -> every protected name (casefolded) with it; no overwrite on collision
    for p in protected:
        for v in _variants(p):
            prot.setdefault(skeleton(v), set()).add(p.casefold())
    for tok in _TOKEN.findall(text):
        scripts = {_script(c) for c in tok} - {""}
        if len(scripts) > 1:
            flags.add("mixed_script")
        if _confusable(tok, prot):
            flags.add("confusable")
    whole = text.strip()
    if whole and _confusable(whole, prot):
        flags.add("confusable")
    return sorted(flags)
