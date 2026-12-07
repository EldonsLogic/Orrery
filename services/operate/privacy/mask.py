"""One-way masking of identifier shapes before a model call (OPR-026). Pure, deterministic, no network.

E-mail addresses, IBANs, phone numbers and any run of 8 or more digits (separators allowed; Arabic-Indic and other
decimal digits included) become `[pd:email]`, `[pd:iban]`, `[pd:phone]` or `[pd:number]`. The shapes follow the
reviewed detector in runtime/redact.py (`find_identifiers`), which reports kinds only, so this module finds the spans.
A standalone ISO date (2026-12-07) is not masked. Masking does not clear the PD tag: a regex cannot find a name,
so the item stays `pd` (model-call contract section 3). Nothing is kept to reverse it."""
from __future__ import annotations

import re
import unicodedata

_SEPS = r"[\s\-.()/_,\u00a0\u2010-\u2015]"
_SPANS = (
    ("email", re.compile(r"[^\s@\[\]<>()\"']+@[^\s@\[\]<>()\"']+\.[^\s@\[\]<>()\"']+")),
    ("iban", re.compile(r"\b[A-Za-z]{2}\d{2}(?:\s?[A-Za-z0-9]){11,30}\b")),
    ("phone", re.compile(rf"\+\s?\d(?:{_SEPS}{{0,2}}\d){{6,}}")),
    ("number", re.compile(rf"\d(?:{_SEPS}{{0,2}}\d){{7,}}")),
)
_ISO_DATE = re.compile(r"(?<![\d\-.])(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?![\d\-.])")


def _fold_digits(text: str) -> str:
    """Same length: decimal digits of any script mapped to ASCII, so spans line up with the original."""
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() and not c.isascii() else c for c in text)


def mask(text) -> str:
    """`text` with every identifier shape replaced. Overlaps: the earliest span wins, then the longest."""
    if not isinstance(text, str):
        return ""
    folded = _ISO_DATE.sub(lambda m: "D" * len(m.group(0)), _fold_digits(text))  # same length, dates kept
    spans = []
    for kind, rx in _SPANS:
        spans += [(m.start(), -m.end(), kind) for m in rx.finditer(folded)]
    out, pos = [], 0
    for start, neg_end, kind in sorted(spans):
        if start < pos:
            continue
        out += [text[pos:start], f"[pd:{kind}]"]
        pos = -neg_end
    out.append(text[pos:])
    return "".join(out)
