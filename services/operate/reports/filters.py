"""The one filter a report can have: one branch of the company (OPR-008, ADR-0168 items 8 to 11).

Stored in the Blueprint's own shape, `[{"field": "branch_id", "type": "select", "default": "<branch id>"}]`. It means
"is exactly this branch"; there is no other operator. `branch_id` is a dimension the metrics declare
(docs/product/semantic-layer.md), and a value is an id from the company's live setup."""
from __future__ import annotations

import copy
import re
import unicodedata

from .errors import ReportError

FIELD = "branch_id"
_ID = re.compile(r"[a-z][a-z0-9_]{1,63}")
MAX_TEXT = 200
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


def narrowed(report: dict, filters) -> dict:
    """The definition with the filter somebody asks for. A saved filter stays: it cannot be swapped for another."""
    if not isinstance(filters, dict) or set(filters) != {FIELD}:
        raise ReportError("RPT-009")
    out = {**copy.deepcopy(report), "filters": [{"field": FIELD, "type": "select", "default": filters[FIELD]}]}
    if branch_of(out) is None or ("filters" in report and branch_of(out) != branch_of(report)):
        raise ReportError("RPT-012")
    return out
