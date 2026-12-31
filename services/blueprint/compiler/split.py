"""What cannot be undone goes first, in a plan of its own (engine-adapter.md 9.5, ADR-0192 Proposed, BPL-061).

A rollback runs the undo of the newest plan whole, so one step that cannot be undone exactly takes a module step in the same
plan with it. The compiler refuses the two together (CMP-ART-010, one issue for each such step). Whoever wants both compiles
two plans: base to `revision_between(base, target, registry)`, and from there to the target. No step is moved inside a plan.

A step counts as one that cannot be undone when it, or its other half in the undo, is marked `reversible: false`: a longer text
field loses nothing itself, and its undo does. A module step that cannot be undone itself belongs to the first plan too; when
there is no other module step, nothing is left to protect and one plan is enough.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from ._deps import ValidationContext, bpdiff, validate
from .incremental import steps_from_diff
from .result import Issue, sort_issues

COLLECTION = {"field": "fields", "relation": "relations"}  # the subjects whose step can be marked `reversible: false`


@dataclass
class Between:
    """`blueprint`: the revision in between, or None when one plan is enough. With `errors` there is neither."""

    blueprint: dict | None = None
    errors: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _key(step: dict) -> tuple:
    return step["pointer"], step["params"].get("property")


def _first(forward: list[dict], inverse: list[dict]) -> list[dict]:
    """The forward steps that go into a plan of their own; none when one plan is enough."""
    lost = {_key(s) for s in inverse if not s["reversible"]}
    once = [s for s in forward if not s["reversible"] or _key(s) in lost]
    return once if any(s["subject"]["kind"] == "module" and s not in once for s in forward) else []


def refusals(artifact: dict, base: dict, registry: Any) -> list[Issue]:
    """What is wrong with one plan that has both, one issue for each step that cannot be undone and stands beside a module step
    that can: it goes first (CMP-ART-010), or it cannot, because it needs the rest (CMP-ART-011)."""
    first = _first(artifact["steps"], artifact["inverse"]["steps"])
    if not first:
        return []
    return _checked(base, first, registry)[1] or [
        Issue("CMP-ART-010", s["pointer"], "this change cannot be undone, so it goes first, in a plan of its own, before the "
                                           "module steps (revision_between gives the revision in between)") for s in first]


def revision_between(base: Any, target: Any, registry: Any) -> Between:
    """The Blueprint revision between `base` and `target`: `base` with only the changes that cannot be undone, numbered one
    higher and a draft, or None when one plan is enough. It is a real revision that somebody approves and stores, so the
    target needs a number after it (CMP-INC-003); it is not given another one here, because approvals are for its hash. A
    revision in between that is not a valid Blueprint is refused (CMP-ART-011), so there is never half of a change. Pure and
    deterministic; never raises for bad input. The two compiles check the rest."""
    try:
        return _between(base, target, registry)
    except bpdiff.BpdError as e:
        return Between(errors=[Issue("CMP-INPUT-001", "", f"Blueprint is not plain JSON ({e.code})")])
    except Exception as exc:  # not two readable revisions: refuse, never a guess
        return Between(errors=[Issue("CMP-INTERNAL-001", "", f"compiler could not run ({type(exc).__name__})")])


def _between(base: Any, target: Any, registry: Any) -> Between:
    was, now = base["meta"], target["meta"]
    if was["id"] != now["id"]:
        return Between(errors=[Issue("CMP-INC-001", "/meta/id", "base and target are different Blueprints")])
    d = bpdiff.diff(base, target)
    forward, _, issues = steps_from_diff(d, base, target, backward=True, with_modules=True)
    inverse, _, more = steps_from_diff(bpdiff.invert(d), target, base, restores=True, backward=True, with_modules=True)
    if issues or more:
        return Between(errors=sort_issues(issues + more))
    first = _first(forward, inverse)
    if not first:
        return Between()
    if now["revision"] < was["revision"] + 2:
        return Between(errors=[Issue("CMP-INC-003", "/meta/revision", "a change in two plans is two revisions: the target needs "
                                                                      "a number after that of the revision in between")])
    doc, issues = _checked(base, first, registry)
    return Between(errors=issues) if issues else Between(doc)


def _checked(base: dict, first: list[dict], registry: Any) -> tuple[dict, list[Issue]]:
    """(`base` with only these changes, CMP-ART-011 for each of them when that is not a valid Blueprint)."""
    doc = copy.deepcopy(base)
    doc["meta"].update(revision=base["meta"]["revision"] + 1, buildState="draft")
    doc["meta"].pop("updatedAt", None)  # there is no clock here
    for step in first:
        _carry(doc, step)
    report = validate(doc, ValidationContext(registry=registry.as_validation_context_registry()))
    why = "; ".join(sorted({f"{i.code} {i.path}" for i in report.errors}))
    return doc, [Issue("CMP-ART-011", s["pointer"], "this change cannot be undone and is not valid without another part of the same "
                       f"change ({why}), so it cannot go first: compile the rest first, then this change alone")
                 for s in first] if why else []


def _carry(doc: dict, step: dict) -> None:
    """What this step changes, written into `doc`."""
    subject, params = step["subject"], copy.deepcopy(step["params"])
    if subject["kind"] == "module":
        doc["modules"][subject["id"]] = params["after"]
        return
    entity = next(e for e in doc["entities"] if e["id"] == subject["parents"][0]["id"])
    node = next(n for n in entity[COLLECTION[subject["kind"]]] if n["id"] == subject["id"])
    name = params["property"][1:]  # /type, /target, /precision or /maxLength: one name, no nesting
    if "after" in params:
        node[name] = params["after"]
    else:
        del node[name]
