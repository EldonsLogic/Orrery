"""Module steps: an added, changed or removed `modules.<key>` (compiled artifact 0.5.0, ADR-0187 Proposed, BPL-061;
engine-adapter.md 9.3 to 9.6).

One step for each module: `module.enable` with the whole target node, `module.disable` with the whole base node, or one
`module.configure` with both, because the settings of a module depend on each other. Nodes are copied word for word and
no figure is computed. A change of provenance alone is skipped. The compiler comes here only for a target adapter that
lists artifact schema 0.5.0 and a diff with an op at or below /modules; otherwise the op stays uncovered (CMP-ART-001).
"""
from __future__ import annotations

import copy

from ._deps import bpdiff, canonical
from .result import Issue, ptr
from .rigid import bindings
from .steps import _esc

KEYS = ("crm", "manufacturing", "marketing", "projects")  # each has its ledger rule below; another one is refused
PHASE = {"module.enable": 11, "module.configure": 11, "module.disable": 14}  # after 0.4.0's phases 10 and 12
_SEVERITY = list(reversed(bpdiff.classify._SEVERITY))  # lowest first
WITH_PROVENANCE = ("emailTemplates", "abTests")  # entries of a module node that carry a provenance of their own


def touched(diff: dict) -> bool:
    return any(op["path"][:1] == ["modules"] for op in diff["ops"])


def _nodes(doc: dict) -> dict:
    return doc.get("modules") or {}


def _provenance(path: list) -> bool:
    return path[2:3] == ["provenance"] or (path[2:3] and path[2] in WITH_PROVENANCE and path[4:5] == ["provenance"])


def steps_from_ops(ops: list[dict], frm: dict, to: dict) -> tuple[list[dict], list[dict], list[Issue]]:
    """(module steps in pointer order within a phase, skippedOps, issues) for the ops at or below /modules. The first
    modules switched on, or the last ones off, are one op at /modules, which the step of each module repeats."""
    by_key: dict[str, list[dict]] = {}
    skipped, issues = [], []
    for op in ops:
        path = op["path"]
        if path[:1] != ["modules"]:
            continue
        if _provenance(path):
            skipped.append({"pointer": op["pointer"], "reason": "provenance"})
            continue
        for key in path[1:2] or {**_nodes(frm), **_nodes(to)}:
            by_key.setdefault(key, []).append(op)
    steps = []
    for key in sorted(by_key):
        if key in KEYS:
            steps.append(_step(key, _nodes(frm).get(key), _nodes(to).get(key), by_key[key]))
        else:
            issues.append(Issue("CMP-ART-001", ptr("modules", key), "no compile rule covers this module"))
    return sorted(steps, key=lambda s: s["phase"]), skipped, issues


def _step(key: str, before: dict | None, after: dict | None, ops: list[dict]) -> dict:
    kind = "module.enable" if before is None else "module.disable" if after is None else "module.configure"
    params = {"before": before, "after": after} if kind == "module.configure" else {"definition": before or after}
    step = {"seq": 0, "phase": PHASE[kind], "kind": kind, "subject": {"kind": "module", "id": key, "parents": []},
            "pointer": ptr("modules", key), "impact": max((op["impact"] for op in ops), key=_SEVERITY.index),
            # a module may need storage of the adapter's own, which the artifact cannot know (ADR-0187 decision 4)
            "ddlImpact": "none" if kind == "module.disable" else "additive", "reversible": True,
            "params": copy.deepcopy(params), "sourceOps": sorted(op["pointer"] for op in ops)}
    step["reversible"] = irreversible_reason(step) is None
    return step


def irreversible_reason(step: dict) -> str | None:
    """Why the undo of a module step cannot restore the exact prior state (9.5). Dropping a stage, status, source or
    reason can be undone, because the adapter retires it and keeps the data."""
    if step["kind"] != "module.configure":
        return None
    before, after = step["params"]["before"], step["params"]["after"]
    if before["component"] != after["component"]:
        return "module_component_change"
    if any(after["entities"].get(concept) != entity for concept, entity in before["entities"].items()):
        return "module_concept_change"
    for entries, key, reason in ((lambda n: (n.get("pipeline") or {}).get("stages"), "kind", "module_stage_kind_change"),
                                 (lambda n: n.get("taskStatuses"), "engineStatus", "module_status_change")):
        now = {e["id"]: e.get(key) for e in entries(after) or []}
        if any(e["id"] in now and now[e["id"]] != e.get(key) for e in entries(before) or []):
            return reason
    return None


def weave(steps: list[dict], own: list[dict], to: dict) -> list[dict]:
    """The 0.4.0 steps, in their order, and the module steps as one 0.5.0 list ($defs.phasesV3). A new entity says which
    concepts it is bound to, because the adapter picks its engine record by concept before the module step runs."""
    bound = bindings(to)
    for s in steps:
        s["phase"] += 0 if s["phase"] < 11 else 1 if s["phase"] < 13 else 2
        if s["kind"] == "entity.add" and s["subject"]["id"] in bound:
            s["params"]["concepts"] = sorted(bound[s["subject"]["id"]])
    return sorted(steps + own, key=lambda s: s["phase"])  # stable: both parts are in their own order already


def references(step: dict) -> list[str]:
    """Pointers of the elements that the node a module step puts in place names (9.4 item 8)."""
    if step["kind"] not in ("module.enable", "module.configure"):
        return []
    node = step["params"]["after" if step["kind"] == "module.configure" else "definition"]
    roles = [r for names in node["roles"].values() for r in names]
    roles += [r for part in ("views", "segments") for entry in node.get(part) or [] for r in entry.get("visibleToRoles") or []]
    named = {"components": [node["component"], (node.get("timesheets") or {}).get("invoicingComponent")],
             "entities": node["entities"].values(), "roles": roles, "locations": (node.get("warehouses") or {}).values()}
    return sorted({f"/{section}/{_esc(i)}" for section, ids in named.items() for i in ids if i is not None})


def ledger_or_tax(steps: list[dict], hot: set[str], *docs: dict) -> bool:
    """What the modules add to risk.touchesLedgerOrTax (9.5), in either revision and every artifact version: a step on
    manufacturing or on an entity it binds; a module step whose projects node bills hours; a module step with a ledger or tax component
    (`hot`) on the module or on an entity it binds."""
    made = {e for d in docs for e in (_nodes(d).get("manufacturing") or {"entities": {}})["entities"].values()}
    under_hot = {e["id"] for d in docs for e in d.get("entities", []) if {b["component"] for b in e.get("components", [])} & hot}
    for s in steps:
        subject = s["subject"]
        if s["pointer"] == "/modules/manufacturing" or made & {
                p["id"] for p in (subject, *subject["parents"]) if p["kind"] == "entity"}:
            return True
        for node in s["params"].values() if subject["kind"] == "module" else ():
            sheet = node.get("timesheets") or {}
            if sheet.get("billable") or "invoicingComponent" in sheet or node["component"] in hot \
                    or under_hot & set(node["entities"].values()):
                return True
    return False


def check(artifact: dict) -> list[Issue]:
    """The x-validator-rules on module steps, for an artifact that has passed the schema: concepts that agree both ways,
    the `reversible` flag, and an undo that mirrors the forward part node by node (9.4 item 8, 9.6)."""
    inverse = artifact.get("inverse")
    issues = _check_steps(artifact["steps"], "")
    if not inverse:
        return issues
    issues += _check_steps(inverse["steps"], "/inverse")
    forward = {s["pointer"]: s["params"] for s in artifact["steps"] if s["subject"]["kind"] == "module"}
    for i, s in enumerate(inverse["steps"]):  # the schema has checked that both sides have the same modules
        if s["subject"]["kind"] == "module":
            p = forward[s["pointer"]]
            mirror = {"before": p["after"], "after": p["before"]} if "after" in p else p
            if canonical(s["params"]) != canonical(mirror):
                issues.append(Issue("CMP-ART-004", ptr("inverse", "steps", i), "the undo of a module does not mirror its step"))
    return issues


def _check_steps(steps: list[dict], where: str) -> list[Issue]:
    issues, bound = [], {}
    for i, s in enumerate(steps):
        if s["subject"]["kind"] != "module":
            continue
        if s["reversible"] is not (irreversible_reason(s) is None):
            issues.append(Issue("CMP-ART-004", f"{where}/steps/{i}/reversible", "the flag does not fit the two module nodes"))
        if s["kind"] != "module.disable":
            node = s["params"].get("after") or s["params"]["definition"]
            for concept, entity in node["entities"].items():
                bound.setdefault(entity, set()).add(f"{s['subject']['id']}.{concept}")
    for i, s in enumerate(steps):
        if s["kind"] == "entity.add" and s["params"].get("concepts", []) != sorted(bound.get(s["subject"]["id"], ())):
            issues.append(Issue("CMP-ART-004", f"{where}/steps/{i}/params/concepts",
                                "a new entity and the module steps name different concepts for it"))
    return issues
