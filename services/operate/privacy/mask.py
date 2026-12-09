"""One-way masking of identifier shapes before a model call (OPR-026). Pure, deterministic, no network.

E-mail addresses, IBANs, phone numbers and any run of 8 or more digits (space, hyphen or bracket separators allowed;
Arabic-Indic and other decimal digits included) become `[pd:email]`, `[pd:iban]`, `[pd:phone]` or `[pd:number]`.
The shapes follow the reviewed detector in runtime/redact.py (`find_identifiers`), which reports kinds only, so this
module finds the spans. Kept as they are (numbers come from code, so the model must see them unchanged): decimal
amounts (`12500000.00`, `1,250,000.00`), dates (`2026-12-07`, `07/12/2026`), document numbers with a reviewed
prefix (policy.DOC_PREFIXES) and at most 9 digits (`SO10420001`), engine naming series (`HR-EXP-2026-00001`).
Still masked: any other prefix (`A12345678`, `ID-123456789`, `mob-55123456`), a run of 8+ digits after a decimal
point (`1.0551234567`), a local phone written with dots or slashes (`055.123.4567`), after
letters or punctuation (`tel0551234567`, `tel.0551234567`, `Sara,2345678901`), an international phone with dots, and a
prefixed run of 10 or more digits (`NID1234567890`). Invisible format and control characters inside an identifier
(the ones runtime/untrusted.py strips later) are ignored when matching and dropped with it. An IBAN-shaped word is
masked only when it passes the mod-97 check or holds 8 or more digits, so `FY26 revenue` is kept. An e-mail's whole
local part is masked, however long. Text longer than
MAX_CHARS is withheld whole before any pattern runs. Known gap: unusual short formats (a 7-digit local number) are
not found. Masking does not clear the PD tag: a regex cannot find a name, so the item stays `pd` (model-call contract
section 3). Nothing is kept to reverse it. `mask_value` masks every string leaf of a JSON-like value under any key
(`email_id` holds an e-mail); keys and numbers are kept.

Amount rule (a deliberate trade, round 3 L1): when a `,ddd` group follows a masked run, the run's last 1 to 3 digits
after a space are given back so the amount keeps its figures (`2345678901 12,500.00`). The cut is made only when 10
digits (12 for an international phone) stay masked, so at most 3 digits of the number's own tail can show, as part of
the amount: `784 1990 1234567 1,234` gives `[pd:number] 1,234`. Residual: when the run has no short spaced tail, so no
cut is tried, a `,ddd` tail of the amount can stay after the mask (`050 123 4567,890` gives `[pd:number],890`); the
identifier is masked in full, but a model may read 890 as a figure."""
from __future__ import annotations

import re
import unicodedata

from . import policy as P

MAX_CHARS = 100_000
TOO_LONG = "[pd:withheld]"
_SEP = r"[ \t\-() ‐-―]"
_EMAIL = re.compile(r"[\w.%+\-]{1,64}@[\w\-]{1,63}(?:\.[\w\-]{1,63}){0,8}\.(?:[Xx][Nn]--[\w\-]{1,59}|[^\W\d_]{2,24})")
_IBAN = re.compile(r"\b[A-Za-z]{2}\d{2}(?: ?[A-Za-z0-9]){11,30}\b")
_PHONE = re.compile(r"\+ ?\d(?:[ \t\-()./ ‐-―]{0,2}\d){6,15}(?!\d)")
# Punctuation is a boundary: `.` or `٫` joins digits only as a decimal point with 1 to 3 digits after the run; a comma
# never does (no thousands-grouped amount has 8 digits in a row); a run of 8+ digits after a point is masked
_LOCAL_PHONE = re.compile(r"(?<!\d)(?:0[1-9]\d?|(?<!-)00\d?)(?:[ .\-/]?\d){7,8}(?!\d|[.٫]\d{1,3}(?!\d))")
_NUMBER = re.compile(rf"(?<!\d)\d(?:{_SEP}{{0,2}}\d){{7,}}(?!\d|[.٫]\d{{1,3}}(?!\d))")
_DOC_PREFIX = re.compile(r"(?<![A-Za-z])([A-Z]{2,4})-?\Z")
_SERIES = re.compile(r"(?<![\w\-])[A-Z]{2,5}(?:-[A-Z]{2,5}){0,2}-\Z")  # engine naming series: `HR-EXP-2026-00001`
_SERIES_NO = re.compile(rf"(?:19|20)\d{{2}}-(?:0\d{{0,5}}|[1-9]\d{{0,5}}(?!(?:{_SEP}|/){{1,2}}\d))(?!\d|-\d)")  # engine serials are zero-padded; `MOB-2010-123456 7890` is a phone
# what runtime/untrusted.py (discovery sanitise.strip_controls) removes besides Cf and Cc
_INVISIBLE = frozenset({0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFFA0, *range(0x180B, 0x1810),
                        *range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0), *range(0xFFF0, 0xFFF9),
                        *range(0xE0000, 0xE0080)})
_DATE = re.compile(r"(?<![\d\-./])(?:(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])"
                   r"|(?:0?[1-9]|[12]\d|3[01])[/.](?:0?[1-9]|1[0-2])[/.](?:19|20)\d{2})(?![\d\-./])")
_LONG_RUN = re.compile(r"[\d \t\-() ‐-―]{200,}")


def _fold_digits(text: str) -> str:
    """Same length: decimal digits of any script mapped to ASCII, so spans line up with the original."""
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() and not c.isascii() else c for c in text)


def _visible(c: str) -> bool:
    cat = unicodedata.category(c)
    return not (cat == "Cf" or (cat == "Cc" and c not in "\t\n\r") or ord(c) in _INVISIBLE)


def _iban_ok(s: str) -> bool:
    s = s.replace(" ", "").upper()
    if sum(c.isdigit() for c in s) >= 8:
        return True
    n = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(n) % 97 == 1


_GROUP_AFTER = re.compile(r"[,٬]\d{3}(?!\d)")  # a thousands group: what follows is an amount
_SHORT_TAIL = re.compile(r"[^\S\r\n]+\d{1,3}\Z")  # after a space, tab or no-break space only
_AMOUNT_REST = re.compile(r"(?:[,٬]\d{3}(?!\d))+(?:[.٫]\d+)?")  # the groups and decimals after a refused cut


def _end(folded, m, keep_digits: int = 10) -> int:
    """`m`'s end, less a short last group (1 to 3 digits after a space, tab or no-break space) when a `,ddd` group follows it: that
    group is the start of an amount (`2345678901 12,500.00`), so the amount keeps its digits. The cut is made only
    when what stays masked still holds `keep_digits` digits; otherwise the whole span is masked (fails closed), and the
    amount's `,ddd` groups and decimals with it, so no partial amount (`,890`) is left to be read as a figure."""
    tail = _SHORT_TAIL.search(m.group(0)) if _GROUP_AFTER.match(folded, m.end()) else None
    if not tail:
        return m.end()
    if sum(c.isdigit() for c in m.group(0)[:tail.start()]) < keep_digits:
        return _AMOUNT_REST.match(folded, m.end()).end()
    return m.start() + tail.start()


def mask(text) -> str:
    """`text` with every identifier shape replaced. Overlaps: the earliest span wins, then the longest."""
    if not isinstance(text, str):
        return ""
    if len(text) > MAX_CHARS:
        return TOO_LONG
    keep = [i for i, c in enumerate(text) if _visible(c)]  # spans are found on the visible text, mapped back
    folded = _DATE.sub(lambda m: "D" * len(m.group(0)), _fold_digits("".join(text[i] for i in keep)))
    # a huge digit run is masked whole, before the backtracking patterns run; NUL cannot be visible input
    spans = [(m.start(), -m.end(), "number") for m in _LONG_RUN.finditer(folded)
             if sum(c.isdigit() for c in m.group(0)) >= 8]
    for start, neg_end, _ in spans:
        folded = folded[:start] + "\0" * (-neg_end - start) + folded[-neg_end:]
    for m in _EMAIL.finditer(folded):  # a local part longer than the pattern's cap is masked whole
        start = m.start()
        while start > 0 and (folded[start - 1].isalnum() or folded[start - 1] in "_.%+-"):
            start -= 1
        spans.append((start, -m.end(), "email"))
    spans += [(m.start(), -m.end(), "iban") for m in _IBAN.finditer(folded) if _iban_ok(m.group(0))]
    spans += [(m.start(), -_end(folded, m, 12), "phone") for m in _PHONE.finditer(folded)]
    spans += [(m.start(), -_end(folded, m), "phone") for m in _LOCAL_PHONE.finditer(folded)]
    at = 0  # a document number keeps its digits: a naming series `PRE-YYYY-n` (what follows it is checked on its
    while m := _NUMBER.search(folded, at):  # own), or a reviewed prefix and at most 9 digits
        at, sn = m.end(), _SERIES_NO.match(folded, m.start())
        if sn and _SERIES.search(folded, max(0, m.start() - 18), m.start()):
            at = sn.end()
            continue
        p = _DOC_PREFIX.search(folded, max(0, m.start() - 5), m.start())
        end = _end(folded, m)
        if not (p and p.group(1) in P.DOC_PREFIXES and sum(c.isdigit() for c in m.group()) <= 9):
            spans.append((m.start(), -end, "number"))
    out, pos = [], 0
    for start, neg_end, kind in sorted(spans):
        if keep[start] < pos:  # starts inside the previous span: extend that mask over the rest, never skip it
            pos = max(pos, keep[-neg_end - 1] + 1)
            continue
        out += [text[pos:keep[start]], f"[pd:{kind}]"]
        pos = keep[-neg_end - 1] + 1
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
