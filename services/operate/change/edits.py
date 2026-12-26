"""The model's draft: a short list of typed edits, decoded strictly, applied by code to a copy of the Blueprint.

The model never writes the Blueprint. It names pointers and values; this module checks the shape, refuses
forbidden areas (permissions, approvals, compliance, computed or ledger logic) and applies the edits to a deep copy.
This check is only an early exit: the binding decision is `policy.check_diff` on the resulting diff, after the validator."""
from __future__ import annotations

import copy
import json
import unicodedata
from dataclasses import dataclass
from typing import Any

from router.text import normalise

from .errors import ChangeRefused

MAX_EDITS = 20
MAX_DEPTH = 12
MAX_VALUE_CHARS = 20_000
MAX_REPORTS = 100  # per tenant: what the report list serves (readroutes MAX_LIST)
OPS = ("set", "add", "remove")
# Areas a chat change may touch. Everything else (meta, company, compliance, components, roles, approvals, assistants,
# integrations) is refused here, before any diff: those are reviewed in Studio (ADR-0027, action-policy R3/R4).
ALLOWED_ROOTS = frozenset({"entities", "workflows", "reports", "locations", "i18n", "branding"})
# Any path segment or value key with one of these names is logic or authority, never a chat edit.
FORBIDDEN_KEYS = frozenset({"computed", "guards", "approval", "approvals", "visibleToRoles", "allowedRoles",
                            "hiddenFields", "readOnlyFields", "permissions", "provenance", "readOnly", "locksEditing"})
# A `set` this shallow replaces a whole section or element (every entity, one whole workflow...): never from chat.
WHOLE_SECTIONS = frozenset({"entities", "workflows", "reports", "locations"})


@dataclass(frozen=True)
class Edit:
    op: str
    pointer: tuple      # path segments; a segment inside a list is the element's `id`
    value: Any = None
    report: bool = False  # set only by `new_report`, never decoded: the one edit that may add a report (ADR-0154)

    def to_json(self) -> dict:
        return {"op": self.op, "path": list(self.pointer), "value": self.value, **({"report": True} if self.report else {})}


def _deep_keys(v, depth=0):
    if depth > MAX_DEPTH + 8:
        raise ChangeRefused("change_draft_invalid")
    if isinstance(v, dict):
        for k, x in v.items():
            yield k
            yield from _deep_keys(x, depth + 1)
    elif isinstance(v, list):
        for x in v:
            yield from _deep_keys(x, depth + 1)


def _json_only(v) -> bool:
    return isinstance(v, (str, int, float, bool, type(None), list, dict)) and _json_ok(v, 0)


def _json_ok(v, depth) -> bool:
    if depth > MAX_DEPTH + 8:
        return False
    if isinstance(v, dict):
        return all(type(k) is str and _json_ok(x, depth + 1) for k, x in v.items())
    if isinstance(v, list):
        return all(_json_ok(x, depth + 1) for x in v)
    if isinstance(v, float):
        return v == v and v not in (float("inf"), float("-inf"))
    return isinstance(v, (str, int, bool, type(None)))


def decode_draft(raw) -> tuple:
    """Closed-shape decode of the drafter's output. Anything else is refused; no raw text survives."""
    if isinstance(raw, dict):
        raw = raw.get("edits")
    if not isinstance(raw, (list, tuple)) or not raw:
        raise ChangeRefused("change_draft_failed")
    if len(raw) > MAX_EDITS:
        raise ChangeRefused("change_draft_invalid")
    out = []
    for item in raw:
        if not isinstance(item, dict) or not set(item) <= {"op", "path", "value"} or "op" not in item \
                or "path" not in item:
            raise ChangeRefused("change_draft_invalid")
        op, path, value = item["op"], item["path"], item.get("value")
        if op not in OPS or not isinstance(path, (list, tuple)) or not 1 <= len(path) <= MAX_DEPTH \
                or not all(isinstance(s, str) and s and len(s) <= 128 for s in path):
            raise ChangeRefused("change_draft_invalid")
        if (op == "remove") != ("value" not in item):
            raise ChangeRefused("change_draft_invalid")
        if not _json_only(value) or len(json.dumps(value, ensure_ascii=False)) > MAX_VALUE_CHARS:
            raise ChangeRefused("change_draft_invalid")
        out.append(Edit(op, tuple(path), copy.deepcopy(value)))
    return tuple(out)


# What a person cannot see in a name: the categories the report list drops (readroutes/wire.py `clean_text`), and the
# blanks that count as letters or signs.
_HIDDEN = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})
_BLANK = frozenset("\u115f\u1160\u2800")
# Letters that look like the Arabic ones, and Latin letters without a plain form after `normalise`.
_ALIKE = str.maketrans({"ی": "ي", "ې": "ي", "ک": "ك", "ہ": "ه", "ە": "ه", "ھ": "ه", "ۀ": "ه", "ے": "ي", "ı": "i", "ø": "o",
                        "ł": "l", "đ": "d", "ð": "d", "ħ": "h", "þ": "th", "æ": "ae", "œ": "oe"})
_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyz" + "ءؤئابةتثجحخدذرزسشصضطظعغفقكلمنهوي" + "پچژڤگ")


def _key(name: str) -> str:
    """A name as a person reads it, for comparing two of them."""
    seen = "".join(" " if ch.isspace() else ch for ch in unicodedata.normalize("NFKC", name)
                   if ch.isspace() or not (ch in _BLANK or unicodedata.category(ch) in _HIDDEN))
    return normalise(seen).translate(_ALIKE)


def _names(labels) -> set:
    return {(loc, _key(v)) for loc, v in labels.items() if isinstance(v, str)} if isinstance(labels, dict) else set()


def name_taken(labels, reports) -> bool:
    """Whether one of `reports` has one of these names. Case, spacing, accents, hidden characters and Persian spellings
    of an Arabic letter do not make two names different: a person could not tell the reports apart."""
    return any(_names(labels) & _names(r.get("labels")) for r in reports if isinstance(r, dict))


def check_letters(labels) -> None:
    """A new name is written in Latin or Arabic letters: a Cyrillic "а" would pass for a Latin one. Asked for a new and
    a changed name only, so no stored report is hidden by it."""
    if any(ch.isalpha() and ch not in _LETTERS for _, name in _names(labels) for ch in name):
        raise ChangeRefused("change_report_name")


def new_report(report: dict, blueprint: dict) -> Edit:
    """The edit that adds a report the report builder checked. A taken id gets a number; a taken name is refused, so
    two reports never look the same to a person."""
    held = blueprint.get("reports")
    if not isinstance(held, list):
        raise ChangeRefused("change_needs_review")  # a whole new part of the setup: the compiler has no step for it
    if len(held) >= MAX_REPORTS:
        raise ChangeRefused("change_report_limit")
    check_letters(report["labels"])
    if name_taken(report["labels"], held):
        raise ChangeRefused("change_report_exists")
    ids, n = {r.get("id") for r in held if isinstance(r, dict)}, 2
    rid = report["id"]
    while rid in ids:
        rid, n = f"{report['id'][:58]}_{n}", n + 1
    return Edit("add", ("reports",), {**copy.deepcopy(report), "id": rid}, report=True)


def check_allowed(edits: tuple) -> None:
    for e in edits:
        if e.report:  # decided by `policy.check_new_report` and the person's metric rights (service)
            continue
        if e.pointer[0] not in ALLOWED_ROOTS or len(e.pointer) == 1:
            raise ChangeRefused("change_forbidden_path")
        if e.op == "set" and e.pointer[0] in WHOLE_SECTIONS and len(e.pointer) <= 2:
            raise ChangeRefused("change_forbidden_path")
        if FORBIDDEN_KEYS & set(e.pointer) or (e.value is not None and FORBIDDEN_KEYS & set(_deep_keys(e.value))):
            raise ChangeRefused("change_forbidden_path")


def _find(lst: list, key: str):
    hits = [i for i, x in enumerate(lst) if isinstance(x, dict) and x.get("id") == key]
    if len(hits) != 1:
        raise ChangeRefused("change_draft_invalid")
    return hits[0]


def apply_edits(blueprint: dict, edits: tuple) -> dict:
    """Apply to a deep copy; the input is never modified. Any irregularity refuses the whole draft."""
    bp = copy.deepcopy(blueprint)
    for e in edits:
        node: Any = bp
        for seg in e.pointer[:-1]:
            if isinstance(node, dict) and seg in node:
                node = node[seg]
            elif isinstance(node, list):
                node = node[_find(node, seg)]
            else:
                raise ChangeRefused("change_draft_invalid")
        last = e.pointer[-1]
        if isinstance(node, dict):
            if e.op == "set" and last in node:
                node[last] = copy.deepcopy(e.value)  # a plain-value array is replaced whole
            elif e.op == "add" and last not in node:
                node[last] = copy.deepcopy(e.value)
            elif e.op == "add" and isinstance(node[last], list):
                if not (isinstance(e.value, dict) and isinstance(e.value.get("id"), str)):
                    raise ChangeRefused("change_draft_invalid")
                if any(isinstance(x, dict) and x.get("id") == e.value["id"] for x in node[last]):
                    raise ChangeRefused("change_draft_invalid")
                node[last].append(copy.deepcopy(e.value))
            elif e.op == "remove" and last in node:
                del node[last]
            else:
                raise ChangeRefused("change_draft_invalid")
        elif isinstance(node, list):
            i = _find(node, last)
            if e.op == "set" and isinstance(e.value, dict) and e.value.get("id") == last:
                node[i] = copy.deepcopy(e.value)
            elif e.op == "remove":
                del node[i]
            else:
                raise ChangeRefused("change_draft_invalid")
        else:
            raise ChangeRefused("change_draft_invalid")
    return bp
