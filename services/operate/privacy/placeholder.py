"""Swap highly sensitive values for placeholders before a model call and put them back in the reply (OPR-045).

Pure, deterministic, no network, no logging, no per-value regex (nothing a value touches is cached past the call).
Tier 3: change it only with a security review and test updates. Eldon's decision (2026-12-10): only highly sensitive
details are hidden: national id and passport numbers, bank details, salaries and the legally sensitive categories.
Names and ordinary business details pass through.

Not wired to any model call. Q-880 and Q-881 were amended for Egypt on 2026-12-10 (Eldon's decision; the partner
chose option C on PR #707: all Egyptian customers, no pilot consent needed; ADR-0122, Q-891). The Egypt market gate
(market.py) still refuses, and a swapped block is still PD in the model-call contract (0.7.0, `transform: placeholder`),
so the gateway refuses it, until both founders accept ADR-0160: how the gateway may accept a placeholder item (it holds
neither the map nor the values); then the wiring under OPR-045. A placeholder item must go through a checked item type, never an
Egypt region policy with `pd_may_leave=True`.

Rules the wiring must follow (the code cannot enforce them alone):
- Order: swap, then the OPR-026 mask, then gateway admission, the model, restore, then link and image filtering
  (restore puts a value anywhere, including inside a URL).
- Every block sent to the model (history and earlier replies included) goes through `swap` with the same map; a block
  that skips it could carry `[[ID_1]]` for the model to echo and restore puts the real value back.
- One new map per model call, closed in a `finally`, never reused across calls or tenants (the map is not bound to a
  tenant or call id). Restore tool arguments only for tools and fields allowed to receive them.
- A refusal's traceback frames still hold the raw values: no locals-capturing error reporter on this path.
- Placeholders show the provider the class and equality: `[[SENSITIVE_1]]` beside a name says that person has a
  sensitive attribute, and equal values share a token. The tokens are counters, not hashes.

How it works:
- Text is read through one canonical view with an index back to the original: format and control characters
  (bidi marks, zero-width characters, soft hyphen) dropped, NFKC (Arabic presentation forms become letters), digits
  of any script folded to ASCII, Arabic diacritics and tatweel dropped, alef forms, yaa and alef maqsura, Persian yeh
  and keheh, taa marbuta and haa folded, lower case.
- Listed id, bank and category values (the caller passes them from the tagged fields of the records in the call) are
  found by plain substring search on the letters and digits only, so any separator inside a value is ignored.
- Salaries are compared as numbers over every run of digit groups joined by one or two punctuation or space
  characters (`12,000`, `12 000`, `12.000`, `EGP.12000`, `١٢،٠٠٠`, `Mona,12000`), also with a thousand word after
  it (`12k`, `12 thousand`, `12 ألف`, `12 آلاف`). A footnote, superscript, fraction or circled digit is a boundary,
  never part of a number. Known limits: a gap of 3 or more characters inside a number (`12 , 000`), and other
  multipliers (`1.2m`, `مليون`). Composed and decomposed letters match (NFKD, combining marks dropped), and Cyrillic
  or Greek letters that look like Latin ones are read as Latin. Also not caught: an unlisted id split by ` - ` or a
  newline, or followed by `.1` (read as a decimal amount), as in mask.py.
- Unlisted identifier shapes are swapped too: an 8+ digit number or IBAN (mask.py patterns, on the canonical view) and
  a run of digit groups of 2 or more digits joined by single separators with 8 or more digits that is not a grouped
  amount (`2851,2310,123456`). Dates, grouped amounts and decimal amounts are kept.
- Over-matching is safe: restore puts it back. A value the caller did not pass in (a diagnosis typed in free text)
  cannot be found, so the caller must pass every sensitive field of every record in the call.
- `PlaceholderMap` holds placeholder -> original text for one call, in memory only. Its repr hides the content, and
  pickling and copying refuse. `close()` empties it at the end of the call.
- `restore` accepts only exact placeholders this map issued; any other bracket pair, placeholder-like word or issued
  tag in capitals with an issued number nearby (`ID-1`, `[ID:1]`, `**ID**_1`) refuses the whole reply.
- Any doubt refuses with a closed reason that never carries content: input that already holds a placeholder shape,
  an unknown class, a value or leaf of the wrong type, a value under 3 characters, too many entries, or a residual."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from types import MappingProxyType

from .mask import _DATE, _IBAN, _INVISIBLE, _NUMBER, _iban_ok

MAX_CHARS = 100_000
MAX_ENTRIES = 500
MAX_DEPTH = 32
MIN_VALUE_CHARS = 3
MAX_TOTAL_CHARS = 100_000  # all keys and leaves of one swap_value or restore_value call together
MAX_VALUES = 5000  # listed values in one call
MAX_GROUPS = 8  # a salary is matched over at most this many digit groups
CLASSES = MappingProxyType({"identity_document": "ID", "bank_details": "BANK", "salary": "SALARY",
                            "sensitive_category": "SENSITIVE"})
REASONS = ("not_text", "too_large", "too_deep", "unknown_class", "bad_value", "placeholder_in_input",
           "too_many_values", "residual", "unknown_placeholder", "map_closed")
PLACEHOLDER_RE = re.compile(r"\[\[(ID|BANK|SALARY|SENSITIVE|NUM)_([1-9][0-9]{0,3})\]\]")
# Placeholder-like shapes, checked on the canonical view: other brackets, spaces, escapes, tags or digits
_LOOSE = re.compile(r"\[\s*\[|\]\s*\]|[⟦⟧【】]|\[\s*(?:id|bank|iban|salary|sensitive|num)\s*[_\-\s]?\s*\d+\s*\]")
_BARE = re.compile(r"(?<![a-z0-9])(?:id|bank|iban|salary|sensitive|num)_\d+(?![0-9])")
_FOLD = {**{c: "ا" for c in "أإآٱ"}, "ى": "ي", "ی": "ي", "ک": "ك", "ة": "ه", "ۀ": "ه",
         # Cyrillic and Greek letters that look like Latin ones (after lower case), so `А1234567` is `a1234567`
         **dict(zip("авекмнорстухіјѕԁ", "abekmhopctyxijsd")), **dict(zip("αβεζηικμνορτυχ", "abezhikmnoptyx"))}
_GROUPED = re.compile(r"\d{1,3}(?:([,. ])\d{3})(?:\1\d{3})*(?:[.,]\d{1,3})?|\d+[.]\d{1,3}")
_DIGITS = re.compile(r"\d+")
_THOUSAND = re.compile(r" ?(?:k|(?:thousands?|الفا?|الافا?)(?![^\W\d_]))")
_REST = re.compile(r" ?(?:و|and ) ?(\d+)(?![\d])")  # `12 ألف و500`, `12 thousand and 500`
# An issued tag in capitals with its number nearby (`ID-1`, `[ID:1]`, `SALARY 1`); lower case is ordinary text
_ALTERED = re.compile(r"(?<![A-Za-z0-9])(?:ID|BANK|IBAN|SALARY|SENSITIVE|NUM)\W{0,3}?(\d{1,4})(?![0-9])")


class PlaceholderRefused(Exception):
    """The text cannot be swapped or the reply cannot be restored. `reason` is one of REASONS, never content."""

    def __init__(self, reason: str):
        if reason not in REASONS:
            reason = "bad_value"
        super().__init__(reason)
        self.reason = reason


class PlaceholderMap:
    """Placeholder -> original text for one model call. In memory only; never logged, pickled or copied."""
    __slots__ = ("_orig", "_ph", "_n", "_closed")

    def __init__(self):
        self._orig, self._ph, self._n, self._closed = {}, {}, 0, False

    def __len__(self):
        return len(self._orig)

    def __repr__(self):
        return f"<PlaceholderMap entries={len(self._orig)}>"

    __str__ = __repr__

    def __reduce_ex__(self, protocol):
        raise TypeError("PlaceholderMap is per call and never serialised")

    def __copy__(self):
        raise TypeError("PlaceholderMap is per call and never copied")

    def __deepcopy__(self, memo):
        raise TypeError("PlaceholderMap is per call and never copied")

    def close(self) -> None:
        self._orig.clear()
        self._ph.clear()
        self._closed = True

    def _issue(self, original: str, tag: str) -> str:
        if self._closed:
            raise PlaceholderRefused("map_closed")
        if original in self._ph:
            return self._ph[original]
        if self._n >= MAX_ENTRIES:
            raise PlaceholderRefused("too_many_values")
        self._n += 1
        ph = f"[[{tag}_{self._n}]]"
        self._orig[ph], self._ph[original] = original, ph
        return ph

    def _original(self, ph: str) -> str:
        if self._closed:
            raise PlaceholderRefused("map_closed")
        if ph not in self._orig:
            raise PlaceholderRefused("unknown_placeholder")
        return self._orig[ph]


def _drop(c: str) -> bool:
    cat = unicodedata.category(c)
    return (cat == "Cf" or (cat == "Cc" and c not in "\t\n\r") or ord(c) in _INVISIBLE or c == "\u0640"
            or cat == "Mn")  # combining marks: Arabic diacritics and hamza above, Latin accents (after NFKD)


def _compat_digit(ch: str) -> bool:
    """A superscript, subscript, circled or other compatibility digit (not a decimal digit of any script)."""
    nf = unicodedata.normalize("NFKD", ch)
    return not ch.isdecimal() and nf.isdecimal()


def _canon(text: str, lower: bool = True) -> tuple[str, list]:
    """The canonical view of `text` and, for each of its characters, the index of the original character."""
    out, idx = [], []
    keep = [i for i, ch in enumerate(text) if not _drop(ch)]
    kinds = ["c" if _compat_digit(text[i]) else "d" if text[i].isdecimal() else "o" for i in keep]
    for k, i in enumerate(keep):
        ch, nf = text[i], unicodedata.normalize("NFKD", text[i])
        if kinds[k] == "c":  # a run of compatibility digits touching an ordinary digit is a footnote: a boundary
            a = b = k
            while a > 0 and kinds[a - 1] == "c":
                a -= 1
            while b + 1 < len(kinds) and kinds[b + 1] == "c":
                b += 1
            if (a > 0 and kinds[a - 1] == "d") or (b + 1 < len(kinds) and kinds[b + 1] == "d"):
                nf = " "
        elif not ch.isdecimal() and any(c.isdecimal() for c in nf):  # a fraction such as ½: a boundary
            nf = " "
        for c in nf:
            if _drop(c):
                continue
            if c.isdecimal():
                c = str(unicodedata.decimal(c))
            for c2 in (c.lower() if lower else c):
                out.append(_FOLD.get(c2, c2))
                idx.append(i)
    return "".join(out), idx


def _compact(c: str, idx: list) -> tuple[str, list]:
    keep = [k for k, ch in enumerate(c) if ch.isalnum()]
    return "".join(c[k] for k in keep), [idx[k] for k in keep]


def _text(v) -> str:
    try:
        return str(v)
    except ValueError:  # an int over the interpreter's digit limit
        raise PlaceholderRefused("too_large") from None


def _number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float, str, Decimal)):
        raise PlaceholderRefused("bad_value")
    t = _canon(_text(v).strip())[0].replace(",", "").replace("٬", "").replace("٫", ".")
    try:
        d = Decimal(t)
    except InvalidOperation:
        raise PlaceholderRefused("bad_value") from None
    if not d.is_finite() or d < 0:
        raise PlaceholderRefused("bad_value")
    return d


def _compile(sensitive) -> tuple[list, dict]:
    if not isinstance(sensitive, Mapping):
        raise PlaceholderRefused("bad_value")
    words, amounts = [], {}
    if sum(len(v) if isinstance(v, (list, tuple, set, frozenset)) else 0 for v in sensitive.values()) > MAX_VALUES:
        raise PlaceholderRefused("too_many_values")
    for cls, values in sensitive.items():
        if cls not in CLASSES:
            raise PlaceholderRefused("unknown_class")
        if not isinstance(values, (list, tuple, set, frozenset)):  # an iterator would be used up after one swap
            raise PlaceholderRefused("bad_value")
        for v in values:
            if cls == "salary":
                amounts[_number(v)] = CLASSES[cls]
                continue
            if isinstance(v, bool) or not isinstance(v, (str, int)):
                raise PlaceholderRefused("bad_value")
            w = _compact(*_canon(_text(v)))[0]
            if len(w) < MIN_VALUE_CHARS:
                raise PlaceholderRefused("bad_value")
            words.append((w, CLASSES[cls]))
    return words, amounts


def _clusters(c: str, max_gap: int):
    """Runs of digit groups in `c` joined by 1..max_gap non-alphanumeric characters other than a newline."""
    groups = [(m.start(), m.end()) for m in _DIGITS.finditer(c)]
    run = []
    for g in groups:
        gap = c[run[-1][1]:g[0]] if run else ""
        if run and not (0 < len(gap) <= max_gap and not any(x.isalnum() or x == "\n" for x in gap)):
            yield run
            run = []
        run.append(g)
    if run:
        yield run


def _salary_spans(c: str, amounts: dict) -> list:
    spans = []
    for run in _clusters(c, 2):
        for i in range(len(run)):
            for j in range(i, min(len(run), i + MAX_GROUPS)):
                digits = "".join(c[a:b] for a, b in run[i:j + 1])
                cands = [Decimal(digits)]
                if j > i and c[run[j - 1][1]:run[j][0]].strip() in (".", ",", "٫", "،"):
                    cands.append(Decimal("".join(c[a:b] for a, b in run[i:j]) + "." + c[run[j][0]:run[j][1]]))
                if any(d in amounts for d in cands):
                    spans.append((run[i][0], run[j][1], "SALARY"))
                t = _THOUSAND.match(c, run[j][1])
                if t and any(d * 1000 in amounts for d in cands):
                    spans.append((run[i][0], t.end(), "SALARY"))
                r = t and _REST.match(c, t.end())
                if r and any(d * 1000 + int(r.group(1)) in amounts for d in cands):
                    spans.append((run[i][0], r.end(), "SALARY"))
    return spans


def _shape_spans(c: str) -> list:
    dated = _DATE.sub(lambda m: "D" * len(m.group(0)), c)  # dates are kept, as in mask.py
    spans = [(m.start(), m.end(), "NUM") for m in _NUMBER.finditer(dated)]
    spans += [(m.start(), m.end(), "BANK") for m in _IBAN.finditer(dated) if _iban_ok(m.group(0))]
    for run in _clusters(dated, 1):
        a, b = run[0][0], run[-1][1]
        if (len(run) > 1 and sum(y - x for x, y in run) >= 8 and all(y - x >= 2 for x, y in run)
                and not _GROUPED.fullmatch(dated, a, b)):
            spans.append((a, b, "NUM"))
    return spans


def _word_spans(c: str, idx: list, words: list) -> list:
    """Listed values on the letters and digits only, as spans of the canonical view."""
    comp, cidx = _compact(c, list(range(len(c))))
    spans = []
    for w, tag in words:
        at = comp.find(w)
        while at >= 0:
            spans.append((cidx[at], cidx[at + len(w) - 1] + 1, tag))
            at = comp.find(w, at + 1)
    return spans


def _find(text: str, words: list, amounts: dict) -> list:
    """Spans of the original text to swap, merged; the first tag of a merged span wins."""
    c, idx = _canon(text)
    spans = _word_spans(c, idx, words) + _shape_spans(c) + (_salary_spans(c, amounts) if amounts else [])
    merged = []
    for s, e, tag in sorted((idx[s], idx[e - 1] + 1, tag) for s, e, tag in spans if e > s):
        if merged and s < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e, tag])
    return merged


def _placeholder_like(text: str) -> bool:
    c = _canon(text)[0].replace("\\", "")
    return bool(_LOOSE.search(c) or _BARE.search(c))


def swap(text, sensitive, pmap: PlaceholderMap) -> str:
    """`text` with every highly sensitive value replaced by a placeholder recorded in `pmap`. Refuses when unsure."""
    if not isinstance(text, str) or not isinstance(pmap, PlaceholderMap):
        raise PlaceholderRefused("not_text")
    return _swap(text, *_compile(sensitive), pmap)


def _swap(text, words: list, amounts: dict, pmap: PlaceholderMap) -> str:
    if not isinstance(text, str) or not isinstance(pmap, PlaceholderMap):
        raise PlaceholderRefused("not_text")
    if len(text) > MAX_CHARS:
        raise PlaceholderRefused("too_large")
    if _placeholder_like(text):
        raise PlaceholderRefused("placeholder_in_input")
    out, pos = [], 0
    for start, end, tag in _find(text, words, amounts):
        out += [text[pos:start], pmap._issue(text[start:end], tag)]
        pos = end
    out.append(text[pos:])
    result = "".join(out)
    if _find(PLACEHOLDER_RE.sub(" ", result), words, amounts):  # nothing sensitive left outside the placeholders
        raise PlaceholderRefused("residual")
    return result


def restore(reply, pmap: PlaceholderMap) -> str:
    """`reply` with every placeholder put back. Refuses an invented or altered placeholder (fail closed)."""
    if not isinstance(reply, str) or not isinstance(pmap, PlaceholderMap):
        raise PlaceholderRefused("not_text")
    if len(reply) > MAX_CHARS:
        raise PlaceholderRefused("too_large")
    rest = PLACEHOLDER_RE.sub(" ", reply)
    if _placeholder_like(rest):
        raise PlaceholderRefused("unknown_placeholder")
    flat = re.sub(r"[*_\\`~]", "", _canon(rest, lower=False)[0])  # markdown emphasis and escapes around an altered token
    if any(1 <= int(m.group(1)) <= pmap._n for m in _ALTERED.finditer(flat)):
        raise PlaceholderRefused("unknown_placeholder")  # an issued placeholder, altered (`ID-1`, `[ID:1]`)
    return PLACEHOLDER_RE.sub(lambda m: pmap._original(m.group(0)), reply)


def _size(value, depth: int = 0) -> int:
    """Characters in all keys and leaves (a leaf of another type counts 0; swap_value refuses it later)."""
    if depth > MAX_DEPTH:
        raise PlaceholderRefused("too_deep")
    if isinstance(value, dict):
        return sum(len(str(k)) + _size(v, depth + 1) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return sum(_size(v, depth + 1) for v in value)
    return len(value) if isinstance(value, str) else len(_text(value)) if type(value) in (int, float) else 0


def _check_total(value) -> None:
    if _size(value) > MAX_TOTAL_CHARS:
        raise PlaceholderRefused("too_large")


def swap_value(value, sensitive, pmap: PlaceholderMap):
    """A JSON-like tool result with every string leaf swapped; a salary number becomes its placeholder. A leaf that
    is not a string, int, float, bool or None refuses, and so does a total over MAX_TOTAL_CHARS (fail closed)."""
    _check_total(value)
    return _swap_value(value, *_compile(sensitive), pmap, 0)


def _swap_value(value, words, amounts, pmap, depth):
    if depth > MAX_DEPTH:
        raise PlaceholderRefused("too_deep")
    if isinstance(value, dict):
        for k in value:
            if not isinstance(k, str) or _placeholder_like(k) or _swap(k, words, amounts, PlaceholderMap()) != k:
                raise PlaceholderRefused("placeholder_in_input")  # keys are never swapped, so none may hold a value
        return {k: _swap_value(v, words, amounts, pmap, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_swap_value(v, words, amounts, pmap, depth + 1) for v in value]
    if isinstance(value, str):
        return _swap(value, words, amounts, pmap)
    if value is None or isinstance(value, bool):
        return value
    if type(value) in (int, float):
        s = _swap(_text(value), words, amounts, pmap)
        return value if s == _text(value) else s
    raise PlaceholderRefused("bad_value")


def restore_value(value, pmap: PlaceholderMap):
    """Tool-call arguments from the model with every placeholder put back; keys must hold none."""
    _check_total(value)
    return _restore_value(value, pmap, 0)


def _restore_value(value, pmap, depth):
    if depth > MAX_DEPTH:
        raise PlaceholderRefused("too_deep")
    if isinstance(value, dict):
        if any(not isinstance(k, str) or _placeholder_like(k) for k in value):
            raise PlaceholderRefused("unknown_placeholder")
        return {k: _restore_value(v, pmap, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_restore_value(v, pmap, depth + 1) for v in value]
    return restore(value, pmap) if isinstance(value, str) else value
