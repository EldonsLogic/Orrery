"""The one filter a report can have: one branch of the company (OPR-008, ADR-0168 items 9 to 12).

Stored in the Blueprint's own shape, `[{"field": "branch_id", "type": "select", "default": "<branch id>"}]`. It means
"is exactly this branch"; there is no other operator. `branch_id` is a dimension the metrics declare
(docs/product/semantic-layer.md), and a value is an id from the company's live setup.

A model never sees or picks an id: it hands over the words of the person, and code finds the branch (`named`). One clear
match counts; several are asked about by name, and none is said to be unknown."""
from __future__ import annotations

import copy
import re
import unicodedata

from search.normalise import key, words

from .errors import ReportError

FIELD, ASKED = "branch_id", "branch"  # in the stored report, and what a person's words come in as
_ID = re.compile(r"[a-z][a-z0-9_]{1,63}")
MAX_TEXT, SHOWN = 200, 5
_NOT_A_NAME = frozenset(key(w) for w in ("the", "branch", "of", "in", "فرع", "الفرع", "في"))
# Arabic is UNREVIEWED.
_WHICH = {
    "en": {"ask": "More than one branch fits that name: {names}. Which one do you mean?", "name": "\u201c{name}\u201d", "more": " and others",
           "same": "Some of them have the same name, so ask the owner to give each branch its own name."},
    "ar": {"ask": "أكثر من فرع يطابق هذا الاسم: {names}. أي فرع تقصد؟", "name": "«{name}»", "more": " وغيرها",
           "same": "بعضها يحمل الاسم نفسه، لذلك اطلب من المالك أن يعطي كل فرع اسمًا خاصًا به."},
}
_DROP = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})  # control, format (bidi), surrogate, private use, unassigned


def _plain(v: str) -> str:
    """A name from the setup as one line of text: control, bidi and unassigned characters removed."""
    return " ".join("".join(ch for ch in v if unicodedata.category(ch) not in _DROP).split())[:MAX_TEXT]


def branches(blueprint: dict) -> dict:
    """Branch id -> its names in a setup. Raises if one of them cannot be read: a list with a hole is not offered."""
    out = {}
    for place in blueprint.get("locations") or []:
        if place["kind"] == "branch":
            names = {lang: _plain(place["labels"][lang]) for lang in ("ar", "en")}
            if place["id"] in out or not _ID.fullmatch(place["id"]) or not all(names.values()):
                raise ValueError("branch")
            out[place["id"]] = names
    return out


def branch_of(report: dict) -> str | None:
    """The branch a report is limited to. None when it has no filter, and for a filter of any other shape: whoever
    calls this refuses a report that has `filters` and no branch."""
    held = report.get("filters")
    f = held[0] if isinstance(held, list) and len(held) == 1 else None
    if isinstance(f, dict) and set(f) == {"field", "type", "default"} and f["field"] == FIELD \
            and f["type"] == "select" and isinstance(f["default"], str) and _ID.fullmatch(f["default"]):
        return f["default"]
    return None


def named(words_of_person, known: dict) -> list:
    """The ids of the branches that fit what a person called one, in either language, spelt as search spells names.
    First the name as it stands, also with the other language beside it as `_which` shows it: so every name in a question
    is an answer to it, "Riyadh" and "Riyadh Branch" too. Then without the words of `_NOT_A_NAME`: the full name is
    enough, also when another name begins with it, and otherwise every word must be a word of the name, so nothing
    half-typed or left over is guessed at."""
    if not isinstance(words_of_person, str) or len(words_of_person) > MAX_TEXT:
        return []
    said, asked = key(words_of_person), _words(words_of_person)
    exact = [i for i, n in known.items() if said and said in [
        key(name) for name in (n["ar"], n["en"], f"{n['ar']} {n['en']}", f"{n['en']} {n['ar']}")]]
    if exact or not asked:
        return exact
    full = [i for i, names in known.items() if asked in [_words(n) for n in names.values()]]
    return full or [i for i, names in known.items() if all(words(w) & words(key(" ".join(names.values()))) for w in asked)]


def _words(text: str) -> list:
    return [w for w in key(text).split() if w not in _NOT_A_NAME]


def _which(fits: list) -> dict:
    """The question back to the person, with the names that fit. The names go to nobody else: the model reads only the
    fixed sentence of the error catalog."""
    out = {}
    for lang, other, sep in (("en", "ar", ", "), ("ar", "en", "، ")):
        t, same = _WHICH[lang], [key(n[lang]) for n in fits]
        shown = [n[lang] if same.count(key(n[lang])) == 1 else f"{n[lang]} ({n[other]})" for n in fits]
        out[lang] = t["ask"].format(names=sep.join(t["name"].format(name=x) for x in shown[:SHOWN]) + t["more"] * (len(fits) > SHOWN))
        if len({(key(n["ar"]), key(n["en"])) for n in fits}) < len(fits):
            out[lang] += " " + t["same"]
    return out


def narrowed(report: dict, filters, known: dict) -> dict:
    """The definition limited to the branch a person asked for by name (`{"branch": their words}`). `known`: the live
    branches. A report that was saved for a branch keeps it: the name of the report speaks of it."""
    if not isinstance(filters, dict) or set(filters) != {ASKED}:
        raise ReportError("RPT-009")
    fits = named(filters[ASKED], known)
    if "filters" in report:
        if branch_of(report) not in fits:
            raise ReportError("RPT-014")
        return report
    if not fits:
        raise ReportError("RPT-012")
    if len(fits) > 1:
        raise ReportError("RPT-013", _which([known[i] for i in fits]))
    return {**copy.deepcopy(report), "filters": [{"field": FIELD, "type": "select", "default": fits[0]}]}
