"""What the factory would refuse, told to a person before they approve a request (Eldon on PR 921, item 56).

The host gives `warnings` to the BPL-016 store (`ComponentRequests(..., warnings=foresee.warnings)`), which approves
nothing until the approver has confirmed the list. These are the checks that `Drafter` runs on an approved record before
it asks the model, for both parts, and every reason instead of the first. Not told here: what only the model's reply, the
approval itself or the caller can cause, and characters nobody sees: with them the store refuses the approval. The drafter runs all of it again: a warning permits nothing."""
from __future__ import annotations

from .approval import SUPERSEDED, UNREADABLE, library_problems
from .drafting import COMPONENT, TESTS, request_of, request_problems
from .labels import warning_labels

# The same need with words nobody refuses: what is still refused then, no new draft can change.
_PLAIN = {"component_id": "neutral.record", "title": "Record", "description": "A plain record."}


def _of_request(req: dict) -> list:
    return [*library_problems(req["need"], req["component_id"]), *request_problems(req)]


def warnings(record: dict) -> list[dict]:
    """[{"part", "code", "reason", "hits", "way_out", "labels": {"en", "ar"}}], empty when the factory would draft it."""
    req = request_of(record)
    # the need itself, whatever the draft says; a library that cannot be read says nothing about the need
    stuck = {(p.code, p.reason) for p in request_problems({**req, **_PLAIN}) if p.code != UNREADABLE}
    found = [(COMPONENT, p) for p in _of_request(req)]
    found += [(part, p) for part in (COMPONENT, TESTS) for p in part.problems(record)]
    out: dict[tuple, dict] = {}
    for part, p in found:
        way = {SUPERSEDED: "use_library", UNREADABLE: "operator"}.get(p.code) or (
            "engineer" if (p.code, p.reason) in stuck or (stuck and part is TESTS) else "new_draft")
        item = out.setdefault((part.name, p.code, p.reason), {
            "part": part.name, "code": p.code, "reason": p.reason, "hits": [], "way_out": way,
            "labels": warning_labels(p.code, p.reason, way)})
        item["hits"] = sorted({*item["hits"], *p.hits})
    return list(out.values())
