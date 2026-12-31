"""Backward-only step references (compiled-artifact 0.4.0, ADR-0115 Proposed, answers Q-54 under ADR-0086 decision 1).

In a 0.4.0 artifact every Blueprint element a step's definition names is created by an earlier step or already exists
on the site; the adapter resolves no forward reference and refuses, fail closed, a step whose reference does not exist
when it runs (engine-adapter.md 9.4). Cycles are split into a create step and a later link step:

- entity.add carries no `workflow` and no `relations`. Each relation becomes a phase 5 `relation.add`; the workflow
  becomes a phase 10 `entity.set_property` with property `/workflow`, after the phase 9 `workflow.upsert` (create
  then link: a workflow names its entity, so entity and workflow are always a cycle). Both repeat the entity.add's
  `sourceOps`. A Link cycle among new entities is split as before (ADR-0075), in an inverse too.
- Phases (PHASE_V2): approvals before the workflows that name them; every `entity.set_property /workflow` and the
  compliance `settings.set` of `/eInvoicing` (it names its component) in the link phase; removals mirror it
  (workflow.disable before approval.disable).
- Locations are upserted parent first.
The compile then checks the invariant (`forward_refs`) and refuses an artifact that still has a forward reference
(CMP-ART-009), so a reference graph this module does not order is never emitted.
"""
from __future__ import annotations

import copy
import heapq

from .plan import references
from .result import Issue
from .steps import _esc, _step, builtin_entities

LINK_PROPERTY = "/workflow"
PHASE_V2 = {"settings.set": 1, "component.enable": 2, "component.configure": 2, "location.upsert": 3, "entity.add": 4,
            "field.add": 5, "relation.add": 5, "option.add": 5, "binding.add": 5, "entity.set_property": 6,
            "field.set_property": 6, "relation.set_property": 6, "binding.set_property": 6, "field.reorder": 6,
            "option.reorder": 6, "role.upsert": 7, "approval.upsert": 8, "workflow.upsert": 9,
            "report.upsert": 11, "report.disable": 12, "workflow.disable": 13, "approval.disable": 14,
            "role.disable": 15, "binding.disable": 16, "option.quarantine": 16, "relation.quarantine": 16,
            "field.quarantine": 16, "entity.quarantine": 17, "location.disable": 18, "component.disable": 19}
LINK_PHASE = 10  # entity.set_property /workflow, and settings.set /compliance /eInvoicing (names its component)
EINVOICING = "/eInvoicing"
CREATES = {"location.upsert", "component.enable", "entity.add", "field.add", "relation.add", "option.add",
           "binding.add", "role.upsert", "approval.upsert", "workflow.upsert", "report.upsert"}


def _einvoicing(step: dict) -> bool:
    prop = step["params"].get("property")
    return step["kind"] == "settings.set" and step["pointer"] == "/compliance" and isinstance(prop, str) and (
        prop == EINVOICING or prop.startswith(EINVOICING + "/"))


def phase(step: dict) -> int:
    if (step["kind"] == "entity.set_property" and step["params"].get("property") == LINK_PROPERTY) or _einvoicing(step):
        return LINK_PHASE
    return PHASE_V2[step["kind"]]


def _link(step: dict, workflow) -> dict:
    out = {"seq": 0, "phase": LINK_PHASE, "kind": "entity.set_property", "subject": copy.deepcopy(step["subject"]),
           "pointer": step["pointer"], "impact": step["impact"], "ddlImpact": "none", "reversible": True,
           "params": {"property": LINK_PROPERTY, "after": copy.deepcopy(workflow)}, "sourceOps": list(step["sourceOps"])}
    return out


def detach(steps: list[dict]) -> list[dict]:
    """Move relations and the workflow out of every entity.add into their own later steps; set the 0.4.0 phases.
    Order is left to the caller's sort."""
    out = []
    for s in steps:
        d = s["params"].get("definition") if s["kind"] == "entity.add" else None
        if isinstance(d, dict) and (d.get("relations") or "workflow" in d):
            d = copy.deepcopy(d)
            rels, wf = d.get("relations") or [], d.pop("workflow", None)
            if rels:
                d["relations"] = []
            head = {**s, "subject": copy.deepcopy(s["subject"]), "params": {"definition": d},
                    "sourceOps": list(s["sourceOps"])}
            out.append(head)
            e = s["subject"]["id"]
            for r in rels:
                rid = r.get("id") if isinstance(r, dict) else None
                add = _step("relation.add", {"kind": "relation", "id": rid, "parents": [{"kind": "entity", "id": e}]},
                            f"{s['pointer']}/relations/{_esc(rid)}", s["impact"], {"definition": copy.deepcopy(r)}, "")
                out.append({**add, "sourceOps": list(s["sourceOps"])})
            if wf is not None:
                out.append(_link(s, wf))
        else:
            out.append(s)
    for s in out:
        s["phase"] = phase(s)
    return out


def order_locations(steps: list[dict]) -> list[dict]:
    """Phase 3 location.upsert steps parent first (Kahn's algorithm, smallest ready pointer first). A parent cycle is
    left in pointer order; forward_refs then refuses it."""
    idx = [i for i, s in enumerate(steps) if s["kind"] == "location.upsert"]
    group = {steps[i]["pointer"]: steps[i] for i in idx}
    if len(group) != len(idx):
        return steps  # a duplicate pointer: CMP-ART-006 refuses it
    parent = {}
    for p, s in group.items():
        d = s["params"].get("definition")
        par = d.get("parent") if isinstance(d, dict) else None
        parent[p] = "/locations/" + _esc(par) if isinstance(par, str) and "/locations/" + _esc(par) in group \
            and "/locations/" + _esc(par) != p else None
    need = {p: int(parent[p] is not None) for p in group}
    ready = [p for p in group if not need[p]]
    heapq.heapify(ready)
    order, done = [], set()
    while ready:
        p = heapq.heappop(ready)
        order.append(group[p])
        done.add(p)
        for c in sorted(c for c in group if parent[c] == p):
            need[c] -= 1
            if not need[c]:
                heapq.heappush(ready, c)
    order += [group[p] for p in sorted(group) if p not in done]
    out = list(steps)
    for i, s in zip(idx, order):
        out[i] = s
    return out


def step_references(step: dict) -> list[str]:
    """plan.references plus what a 0.4.0 step adds: the target of a link field.add or relation.add, the component of a
    binding.add, the entity a field or relation retarget (set_property /target) names, the component a
    binding.set_property /component names, the workflow an entity.set_property /workflow names and the e-invoicing component a compliance
    settings.set names. What a module step names (0.5.0) is in modules.references, through plan.references. A role's homeView (reports, transitions) is not listed: no adapter persists it (5.1)."""
    refs = set(references(step))
    kind, params = step["kind"], step["params"]
    d = params.get("definition")
    if kind in ("field.add", "relation.add") and isinstance(d, dict) and isinstance(d.get("target"), str) \
            and (kind == "relation.add" or d.get("type") == "link"):
        refs.add("/entities/" + _esc(d["target"]))
    elif kind == "binding.add" and isinstance(d, dict) and isinstance(d.get("component"), str):
        refs.add("/components/" + _esc(d["component"]))
    elif kind in ("field.set_property", "relation.set_property") and params.get("property") == "/target" \
            and isinstance(params.get("after"), str):
        refs.add("/entities/" + _esc(params["after"]))
    elif kind == "binding.set_property" and params.get("property") == "/component" and isinstance(params.get("after"), str):
        refs.add("/components/" + _esc(params["after"]))
    elif kind == "entity.set_property" and params.get("property") == LINK_PROPERTY and isinstance(params.get("after"), str):
        refs.add("/workflows/" + _esc(params["after"]))
    elif _einvoicing(step):
        after = params.get("after")
        cid = after.get("componentId") if params["property"] == EINVOICING and isinstance(after, dict) else \
            after if params["property"] == EINVOICING + "/componentId" else None
        if isinstance(cid, str):
            refs.add("/components/" + _esc(cid))
    own = step["pointer"]
    return sorted(r for r in refs if r != own and not own.startswith(r + "/"))


def forward_refs(steps: list[dict]) -> list[Issue]:
    """CMP-ART-009 for every reference to an element a later step of the same artifact creates. A reference to an
    element no step creates names one that already exists (the validator proved it resolves) and needs no order; so
    does a reference to an entity in engine-builtin-entities.json, whose engine type exists before any step (9.4)."""
    created: dict[str, int] = {}
    for s in steps:
        if s["kind"] in CREATES:
            created.setdefault(s["pointer"], s["seq"])
    exists = {"/entities/" + _esc(e) for e in builtin_entities()}  # the engine type exists before any step (Q-722)
    issues = []
    for s in steps:
        for ref in step_references(s):
            if ref not in exists and created.get(ref, 0) > s["seq"]:
                issues.append(Issue("CMP-ART-009", s["pointer"], f"step {s['seq']} names {ref}, which a later step "
                                    "creates; a 0.4.0 artifact has backward references only (ADR-0115)"))
    return issues
