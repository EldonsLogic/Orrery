"""Swap highly sensitive values for placeholders before a model call and put them back in the reply (OPR-045).

Pure, deterministic, no network, no logging. Tier 3: change it only with a security review and test updates.
Eldon's decision (2026-12-10): only highly sensitive details are hidden: national id and passport numbers, bank
details, salaries and the legally sensitive categories. Names and ordinary business details pass through.

Not wired to any model call. The Egypt market gate (market.py) stays closed until the partner agrees to amend Q-881.
Even then, a placeholder item is still PD under model-call 0.4.0 until an ADR and model-call 0.5.0 say otherwise.

How it works:
- `swap` takes the text and the sensitive values the caller read from the tagged fields of the records in the call
  (class -> values). It replaces every occurrence with `[[ID_1]]`, `[[BANK_2]]`, `[[SALARY_3]]` or
  `[[SENSITIVE_4]]`, and any number of 8 or more digits or IBAN left in the text with `[[NUM_n]]` or `[[BANK_n]]`
  (dates and decimal amounts are kept, as in mask.py). Matching ignores separators, invisible characters and Arabic
  diacritics inside a value, folds Arabic-Indic digits and the alef, yaa and taa marbuta variants, and compares
  salaries as numbers (`12,000.00` and `١٢٠٠٠` both match 12000). Over-matching is safe: restore puts it back.
- A regex cannot find a name or a diagnosis the caller did not pass in. Free text is only as safe as the values
  given, so the caller must pass every sensitive field of every record in the call.
- `PlaceholderMap` holds placeholder -> original text for one call, in memory only. Its repr hides the content, and
  pickling and copying refuse. `close()` empties it at the end of the call.
- `restore` accepts only exact placeholders this map issued. Anything that looks like a placeholder but is not an
  exact issued one (invented, other digits, other brackets, spaces inside) refuses the whole reply.
- Any doubt refuses with a closed reason that never carries content: input that already holds a placeholder shape,
  an unknown class, a value of the wrong type or under 3 characters, too many entries, or a residual after swapping."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from types import MappingProxyType

from .mask import _DATE, _IBAN, _NUMBER, _fold_digits, _iban_ok

MAX_CHARS = 100_000
MAX_ENTRIES = 500
MAX_DEPTH = 32
MIN_VALUE_CHARS = 3
CLASSES = MappingProxyType({"identity_document": "ID", "bank_details": "BANK", "salary": "SALARY",
                            "sensitive_category": "SENSITIVE"})
REASONS = ("not_text", "too_large", "too_deep", "unknown_class", "bad_value", "placeholder_in_input",
           "too_many_values", "residual", "unknown_placeholder", "map_closed")
PLACEHOLDER_RE = re.compile(r"\[\[(ID|BANK|SALARY|SENSITIVE|NUM)_([1-9][0-9]{0,3})\]\]")
# Anything a model might produce from a placeholder: other brackets, spaces, case or digits. Checked on NFKC text.
_LOOSE = re.compile(r"[\[⟦【]\s*[\[⟦]?\s*(?:id|bank|salary|sensitive|num)\s*[_\-\s]?\s*\d+\s*[\]⟧】]",
                    re.IGNORECASE)
_BARE = re.compile(r"(?<![A-Za-z0-9])(?:id|bank|salary|sensitive|num)_\d+(?![0-9])", re.IGNORECASE)
# Between two characters of a value: separators, invisible characters, Arabic diacritics and tatweel
_GAP = r"[\s\-./_() ­ـً-ٰٟ​-‏‐-―⁠﻿]*"
_ARABIC = {"ا": "[اأإآٱ]", "أ": "[اأإآٱ]", "إ": "[اأإآٱ]", "آ": "[اأإآٱ]", "ٱ": "[اأإآٱ]",
           "ي": "[يى]", "ى": "[يى]", "ة": "[ةه]", "ه": "[ةه]"}
_STRIP = re.compile(_GAP.replace("*", "+"))
_AMOUNT = re.compile(r"(?<![\d.,٫٬])\d{1,3}(?:[,٬]\d{3})+(?:[.٫]\d+)?(?![\d,٬])|(?<![\d.,٫٬])\d+(?:[.٫]\d+)?(?![\d])")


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


def _has_loose(text: str) -> bool:
    return bool(_LOOSE.search(_fold_digits(unicodedata.normalize("NFKC", text))))


def _number(v):
    if isinstance(v, bool):
        raise PlaceholderRefused("bad_value")
    try:
        d = Decimal(_fold_digits(str(v).strip()).replace(",", "").replace("٬", "").replace("٫", "."))
    except InvalidOperation:
        raise PlaceholderRefused("bad_value") from None
    if not d.is_finite() or d < 0:
        raise PlaceholderRefused("bad_value")
    return d


def _pattern(value: str) -> re.Pattern:
    """A value as a pattern: separators and invisible characters dropped, digits folded, Arabic variants joined."""
    canon = _STRIP.sub("", _fold_digits(unicodedata.normalize("NFKC", value)))
    if len(canon) < MIN_VALUE_CHARS:
        raise PlaceholderRefused("bad_value")
    return re.compile(_GAP.join(_ARABIC.get(c, re.escape(c)) for c in canon), re.IGNORECASE)


def _compile(sensitive) -> tuple[list, dict]:
    if not isinstance(sensitive, Mapping):
        raise PlaceholderRefused("bad_value")
    patterns, amounts = [], {}
    for cls, values in sensitive.items():
        if cls not in CLASSES:
            raise PlaceholderRefused("unknown_class")
        if isinstance(values, (str, bytes)) or not hasattr(values, "__iter__"):
            raise PlaceholderRefused("bad_value")
        for v in values:
            if cls == "salary":
                amounts[_number(v)] = CLASSES[cls]
            elif isinstance(v, str):
                patterns.append((_pattern(v), CLASSES[cls]))
            elif isinstance(v, int) and not isinstance(v, bool):
                patterns.append((_pattern(str(v)), CLASSES[cls]))
            else:
                raise PlaceholderRefused("bad_value")
    return patterns, amounts


def _spans(folded: str, patterns, amounts) -> list:
    spans = [(m.start(), m.end(), tag) for pat, tag in patterns for m in pat.finditer(folded) if m.end() > m.start()]
    for m in _AMOUNT.finditer(folded):
        tag = amounts.get(_number(m.group(0))) if amounts else None
        if tag:
            spans.append((m.start(), m.end(), tag))
    dated = _DATE.sub(lambda m: "D" * len(m.group(0)), folded)  # dates are kept, as in mask.py
    spans += [(m.start(), m.end(), "NUM") for m in _NUMBER.finditer(dated)]
    spans += [(m.start(), m.end(), "BANK") for m in _IBAN.finditer(dated) if _iban_ok(m.group(0))]
    return spans


def swap(text, sensitive, pmap: PlaceholderMap) -> str:
    """`text` with every highly sensitive value replaced by a placeholder recorded in `pmap`. Refuses when unsure."""
    if not isinstance(text, str) or not isinstance(pmap, PlaceholderMap):
        raise PlaceholderRefused("not_text")
    if len(text) > MAX_CHARS:
        raise PlaceholderRefused("too_large")
    if _has_loose(text):
        raise PlaceholderRefused("placeholder_in_input")
    patterns, amounts = _compile(sensitive)
    folded = _fold_digits(text)  # same length as text, so spans line up
    merged = []  # overlapping spans become one placeholder over their union; the first tag wins
    for start, end, tag in sorted(_spans(folded, patterns, amounts)):
        if merged and start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end, tag])
    out, pos = [], 0
    for start, end, tag in merged:
        out += [text[pos:start], pmap._issue(text[start:end], tag)]
        pos = end
    out.append(text[pos:])
    result = "".join(out)
    rest = PLACEHOLDER_RE.sub(" ", result)  # nothing sensitive may be left outside the placeholders
    if _spans(_fold_digits(rest), patterns, amounts):
        raise PlaceholderRefused("residual")
    return result


def restore(reply, pmap: PlaceholderMap) -> str:
    """`reply` with every placeholder put back. Refuses an invented or altered placeholder (fail closed)."""
    if not isinstance(reply, str) or not isinstance(pmap, PlaceholderMap):
        raise PlaceholderRefused("not_text")
    if len(reply) > MAX_CHARS:
        raise PlaceholderRefused("too_large")
    rest = _fold_digits(unicodedata.normalize("NFKC", PLACEHOLDER_RE.sub(" ", reply)))
    if _LOOSE.search(rest) or _BARE.search(rest):  # a placeholder the model invented or altered
        raise PlaceholderRefused("unknown_placeholder")
    return PLACEHOLDER_RE.sub(lambda m: pmap._original(m.group(0)), reply)


def swap_value(value, sensitive, pmap: PlaceholderMap, depth: int = 0):
    """A JSON-like tool result with every string leaf swapped; a salary number becomes its placeholder."""
    if depth > MAX_DEPTH:
        raise PlaceholderRefused("too_deep")
    if isinstance(value, dict):
        for k in value:
            if not isinstance(k, str) or _has_loose(k) or swap(k, sensitive, PlaceholderMap()) != k:
                raise PlaceholderRefused("placeholder_in_input")  # keys are never swapped, so none may hold a value
        return {k: swap_value(v, sensitive, pmap, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [swap_value(v, sensitive, pmap, depth + 1) for v in value]
    if isinstance(value, str):
        return swap(value, sensitive, pmap)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        s = swap(str(value), sensitive, pmap)
        return value if s == str(value) else s
    return value


def restore_value(value, pmap: PlaceholderMap, depth: int = 0):
    """Tool-call arguments from the model with every placeholder put back; keys must hold none."""
    if depth > MAX_DEPTH:
        raise PlaceholderRefused("too_deep")
    if isinstance(value, dict):
        if any(not isinstance(k, str) or _has_loose(k) for k in value):
            raise PlaceholderRefused("unknown_placeholder")
        return {k: restore_value(v, pmap, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [restore_value(v, pmap, depth + 1) for v in value]
    return restore(value, pmap) if isinstance(value, str) else value
