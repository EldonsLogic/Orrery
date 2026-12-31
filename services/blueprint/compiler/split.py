"""What cannot be undone goes first, in a plan of its own (engine-adapter.md 9.5, ADR-0192 Proposed, BPL-061).

A rollback runs the undo of the newest plan whole, so one step that cannot be undone exactly takes a module step in the same
plan with it. The compiler refuses the two together (CMP-ART-010, one issue for each such step). Whoever wants both asks
`compile_plans`: base to a revision in between, and from there to the target, both compiled or neither. No step is moved inside
a plan.

What compiling cannot promise: a site takes the second plan only when the first one has run, and it can still refuse it then
(open work, a value the adapter cannot take). The first plan then stays, for good. Whoever asks for the first yes says so
before it (9.5).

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
class Plans:
    """`artifacts`: every plan of the change in the order in which they run, one or two; with two, the first one cannot be undone
    and `between` is the revision it leads to. With `errors` there is none of them.
    `ahead`, only with two: what the second plan does, compiled from the base. The site is on the base before the first yes, so its
    `plan` can judge this one then; the second plan itself it cannot. It is a question and is never applied. When that does not
    compile there is none, and `unasked` says why."""

    artifacts: tuple[dict, ...] = ()
    between: dict | None = None
    ahead: dict | None = None
    unasked: list[Issue] = field(default_factory=list)
    errors: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.artifacts) and not self.errors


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
    return _sorted_out(base, first, registry)[1] if first else []


def compile_plans(base: Any, target: Any, registry: Any, engine_mapping: Any, *, environment: str, base_mapping: Any = None,
                  between_mapping: Any = None, adapter_features: Any = None, artifact_schemas: Any = None) -> Plans:
    """Every plan of the change from `base` to `target`, compiled before anybody approves one: one plan, or two when something in
    it cannot be undone and stands beside a module step that can (9.5). When one of the two does not compile there is none, with
    the reasons of that one. `between_mapping` is the mapping for the revision in between, by default that of the base; it is
    needed when the first plan binds a concept to another entity. The rest is as in compile_blueprint. Pure; never raises."""
    from .core import compile_blueprint  # core asks this file for its refusals

    def made(frm: Any, to: Any, before: Any, after: Any) -> Any:
        return compile_blueprint(to, registry, after, environment=environment, base=frm, base_mapping=before,
                                 adapter_features=adapter_features, artifact_schemas=artifact_schemas)

    split = revision_between(base, target, registry)
    if not split.ok:
        return Plans(errors=split.errors)
    if split.blueprint is None:
        only = made(base, target, base_mapping, engine_mapping)
        return Plans((only.artifact,)) if only.ok else Plans(errors=only.errors)
    middle = base_mapping if between_mapping is None else between_mapping
    found = []
    for name, way in (("first", (base, split.blueprint, base_mapping, middle)), ("second", (split.blueprint, target, middle, engine_mapping))):
        one = made(*way)
        if not one.ok:
            return Plans(errors=[Issue(i.code, i.path, f"{name} plan: {i.message}") for i in one.errors])
        found.append(one.artifact)
    ahead = made(base, _ahead(base, target), base_mapping, engine_mapping)
    return Plans(tuple(found), split.blueprint, ahead.artifact if ahead.ok else None, [] if ahead.ok else ahead.errors)


def _ahead(base: dict, target: dict) -> dict:
    """`target` without the changes that go first."""
    forward, inverse, _ = _both_ways(base, target)
    first, doc = {_key(s) for s in _first(forward, inverse)}, copy.deepcopy(target)
    for step in inverse:
        if _key(step) in first:
            _carry(doc, step)
    return doc


def revision_between(base: Any, target: Any, registry: Any) -> Between:
    """The Blueprint revision between `base` and `target`: `base` with only the changes that cannot be undone, numbered one
    higher and a draft, or None when one plan is enough. It is a real revision that somebody approves and stores, so the
    target needs a number after it (CMP-INC-003); it is not given another one here, because approvals are for its hash. When a
    change needs the rest there is none (CMP-ART-011). Only `compile_plans` hands it out: alone it says nothing about the
    second plan. Pure and deterministic; never raises for bad input."""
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
    forward, inverse, issues = _both_ways(base, target)
    if issues:
        return Between(errors=sort_issues(issues))
    first = _first(forward, inverse)
    if not first:
        return Between()
    if now["revision"] < was["revision"] + 2:
        return Between(errors=[Issue("CMP-INC-003", "/meta/revision", "a change in two plans is two revisions: the target needs "
                                                                      "a number after that of the revision in between")])
    doc, issues = _sorted_out(base, first, registry)
    return Between(doc) if doc is not None else Between(errors=sort_issues(issues))


def _both_ways(base: dict, target: dict) -> tuple[list[dict], list[dict], list[Issue]]:
    d = bpdiff.diff(base, target)
    forward, _, issues = steps_from_diff(d, base, target, backward=True, with_modules=True)
    inverse, _, more = steps_from_diff(bpdiff.invert(d), target, base, restores=True, backward=True, with_modules=True)
    return forward, inverse, issues + more


def _sorted_out(base: dict, first: list[dict], registry: Any) -> tuple[dict | None, list[Issue]]:
    """(`base` with these changes, or None when one of them needs the rest of the change; one issue for each of them)."""
    doc, wrong = _with(base, first, registry)
    alone, rest, why, asked = [], first if wrong else [], {}, None
    while len(rest) != asked:  # one that went in can be what another one needs, so the others are asked again
        asked, waiting = len(rest), []
        for step in rest:
            if faults := _with(base, [*alone, step], registry)[1]:
                why[id(step)] = "; ".join(sorted(f"{code} {path}" for code, path in faults))
                waiting.append(step)
            else:
                alone.append(step)
        rest = waiting
    late = {id(s) for s in rest}
    return doc if not wrong else None, [
        Issue("CMP-ART-011", s["pointer"], f"this change cannot be undone and is not valid without another part of the same change ({why[id(s)]}), "
              "so it cannot go first: compile the rest first, then this change alone; the module change can then not be rolled back any more")
        if id(s) in late else
        Issue("CMP-ART-010", s["pointer"], "this change cannot be undone, so it goes first, in a plan of its own, before the module steps "
              "(compile_plans gives both plans or none)") for s in first]


def _with(base: dict, steps: list[dict], registry: Any) -> tuple[dict, set[tuple[str, str]]]:
    """(`base` with only these changes, one number higher, and the faults the validator finds in it)."""
    doc = copy.deepcopy(base)
    doc["meta"].update(revision=base["meta"]["revision"] + 1, buildState="draft")
    doc["meta"].pop("updatedAt", None)  # there is no clock here
    for step in steps:
        _carry(doc, step)
    report = validate(doc, ValidationContext(registry=registry.as_validation_context_registry()))
    return doc, {(i.code, i.path) for i in report.errors}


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
