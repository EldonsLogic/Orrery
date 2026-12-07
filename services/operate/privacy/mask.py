"""One-way masking of identifier shapes before a model call (OPR-026). Pure, deterministic, no network.

E-mail addresses, IBANs, phone numbers and any run of 8 or more digits (space, hyphen or bracket separators allowed;
Arabic-Indic and other decimal digits included) become `[pd:email]`, `[pd:iban]`, `[pd:phone]` or `[pd:number]`.
The shapes follow the reviewed detector in runtime/redact.py (`find_identifiers`), which reports kinds only, so this
module finds the spans. Kept as they are (numbers come from code, so the model must see them unchanged): decimal
amounts (`12500000.00`, `1,250,000.00`), dates (`2026-12-07`, `07/12/2026`), document numbers with a letter prefix
and at most 9 digits (`INV-2026-00012`, `SO10420001`). Still masked: a local phone written with dots or slashes
(`055.123.4567`) or after letters (`tel0551234567`), an international phone with dots, and a letter-prefixed run of
10 or more digits (`NID1234567890`). An IBAN-shaped word is masked only when it passes the mod-97 check or holds 8 or
more digits, so `FY26 revenue` is kept. An e-mail's whole local part is masked, however long. Text longer than
MAX_CHARS is withheld whole before any pattern runs. Known gap: unusual short formats (a 7-digit local number) are
not found. Masking does not clear the PD tag: a regex cannot find a name, so the item stays `pd` (model-call contract
section 3). Nothing is kept to reverse it. `mask_value` masks every string leaf of a JSON-like value under any key
(`email_id` holds an e-mail); keys and numbers are kept."""
from __future__ import annotations

import re
import unicodedata

MAX_CHARS = 100_000
TOO_LONG = "[pd:withheld]"
_SEP = r"[ \t\-() ‐-―]"
_EMAIL = re.compile(r"[\w.%+\-]{1,64}@[\w\-]{1,63}(?:\.[\w\-]{1,63}){0,8}\.[^\W\d_]{2,24}")
_IBAN = re.compile(r"\b[A-Za-z]{2}\d{2}(?: ?[A-Za-z0-9]){11,30}\b")
_PHONE = re.compile(r"\+ ?\d(?:[ \t\-()./ ‐-―]{0,2}\d){6,15}(?!\d)")
_LOCAL_PHONE = re.compile(r"(?<![\d.,٫])0\d{1,2}(?:[ .\-/]?\d){7,8}(?![\d]|[.,٫]\d)")
_NUMBER = re.compile(rf"(?<![\d.,٫])\d(?:{_SEP}{{0,2}}\d){{7,}}(?![\d]|[.,٫]\d)")
_DOC_PREFIX = re.compile(r"[A-Za-z]-?$")
_DATE = re.compile(r"(?<![\d\-./])(?:(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])"
                   r"|(?:0?[1-9]|[12]\d|3[01])[/.](?:0?[1-9]|1[0-2])[/.](?:19|20)\d{2})(?![\d\-./])")
_LONG_RUN = re.compile(r"[\d \t\-() ‐-―]{200,}")


def _fold_digits(text: str) -> str:
    """Same length: decimal digits of any script mapped to ASCII, so spans line up with the original."""
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() and not c.isascii() else c for c in text)


def _iban_ok(s: str) -> bool:
    s = s.replace(" ", "").upper()
    if sum(c.isdigit() for c in s) >= 8:
        return True
    n = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(n) % 97 == 1


def mask(text) -> str:
    """`text` with every identifier shape replaced. Overlaps: the earliest span wins, then the longest."""
    if not isinstance(text, str):
        return ""
    if len(text) > MAX_CHARS:
        return TOO_LONG
    folded = _DATE.sub(lambda m: "D" * len(m.group(0)), _fold_digits(text))  # same length, dates kept
    # a huge digit run is masked whole, before the backtracking patterns run
    folded = _LONG_RUN.sub(lambda m: "#" * len(m.group(0)) if sum(c.isdigit() for c in m.group(0)) >= 8
                           else m.group(0), folded)
    spans = [(m.start(), -m.end(), "number") for m in re.finditer(r"#+", folded)]
    for m in _EMAIL.finditer(folded):  # a local part longer than the pattern's cap is masked whole
        start = m.start()
        while start > 0 and (folded[start - 1].isalnum() or folded[start - 1] in "_.%+-"):
            start -= 1
        spans.append((start, -m.end(), "email"))
    spans += [(m.start(), -m.end(), "iban") for m in _IBAN.finditer(folded) if _iban_ok(m.group(0))]
    spans += [(m.start(), -m.end(), "phone") for m in _PHONE.finditer(folded)]
    spans += [(m.start(), -m.end(), "phone") for m in _LOCAL_PHONE.finditer(folded)]
    for m in _NUMBER.finditer(folded):  # a document number keeps its digits: a letter prefix and at most 9 digits
        if _DOC_PREFIX.search(folded, max(0, m.start() - 2), m.start()) and sum(c.isdigit() for c in m.group()) <= 9:
            continue
        spans.append((m.start(), -m.end(), "number"))
    out, pos = [], 0
    for start, neg_end, kind in sorted(spans):
        if start < pos:
            continue
        out += [text[pos:start], f"[pd:{kind}]"]
        pos = -neg_end
    out.append(text[pos:])
    return "".join(out)


def mask_value(value, depth: int = 0):
    """A JSON-like value with every string leaf masked; keys, numbers, booleans and null unchanged. No key is exempt:
    record ids such as `SINV-0001` survive through the document-number rule, not through their key name."""
    if depth > 32:
        return TOO_LONG
    if isinstance(value, dict):
        return {k: mask_value(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [mask_value(v, depth + 1) for v in value]
    return mask(value) if isinstance(value, str) else value
