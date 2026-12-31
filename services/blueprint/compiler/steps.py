"""From diff ops to neutral steps, post-conditions and risk (contracts/engine-adapter.md section 9).

An initial build (base null) has no base revision, so its source diff is bpdiff's diff from an empty skeleton to the
target (open question 1 in __init__). Every op lands exactly once in a step's sourceOps or in skippedOps; an op no
rule covers refuses the compile.
"""
from __future__ import annotations

import copy
import heapq
import json
from functools import lru_cache
from typing import Any

from ._deps import CONTRACTS
from .components import touches_ledger_or_tax
from .result import Issue

# Contract 9.4 phases.
PHASE = {"settings.set": 1, "component.enable": 2, "component.configure": 2, "location.upsert": 3, "entity.add": 4,
         "field.add": 5, "relation.add": 5, "option.add": 5, "binding.add": 5, "entity.set_property": 6,
         "field.set_property": 6, "relation.set_property": 6, "binding.set_property": 6, "field.reorder": 6,
         "option.reorder": 6, "role.upsert": 7, "workflow.upsert": 8, "approval.upsert": 9, "report.upsert": 10,
         "report.disable": 11, "approval.disable": 12, "workflow.disable": 13, "role.disable": 14,
         "binding.disable": 15, "option.quarantine": 15, "relation.quarantine": 15, "field.quarantine": 15,
         "entity.quarantine": 16, "location.disable": 17, "component.disable": 18}
# Contract 9.3: `add` of a top-level element.
ADD_KIND = {"locations": "location.upsert", "components": "component.enable", "entities": "entity.add",
            "roles": "role.upsert", "workflows": "workflow.upsert", "approvals": "approval.upsert",
            "reports": "report.upsert"}
SETTINGS_SECTIONS = ("company", "compliance")
I18N_SETTINGS = ("defaultLocale", "labelOverrides")  # contract 9.3 (ADR-0057 Q-52)
# Contract 9.3 "Skipped": first pointer segment -> reason.
SKIP = {"meta": "meta", "branding": "branding", "integrations": "integration", "provenance": "provenance"}
KEYED_COLLECTIONS = tuple(ADD_KIND) + ("integrations",)
ADDITIVE = ("entity.add", "field.add", "relation.add")
# Order-significant child collections checked with order_equals; their elements are keyed by `id` (bpdiff model).
ORDER_CHECKS = (("entities", "fields"), ("workflows", "states"))


def skeleton(target: dict) -> dict:
    """The empty revision an initial build starts from: same top-level containers, no content. `$schema` is copied
    (it names the contract file, not tenant configuration); meta and branding are absent, so each is one skipped op."""
    sk: dict[str, Any] = {}
    if "$schema" in target:
        sk["$schema"] = copy.deepcopy(target["$schema"])
    for key in KEYED_COLLECTIONS:
        if key in target:
            sk[key] = []
    for key in SETTINGS_SECTIONS + ("i18n",):
        if key in target:
            sk[key] = {}
    return sk


def _esc(seg: Any) -> str:
    return str(seg).replace("~", "~0").replace("/", "~1")


def _step(kind: str, subject: dict, pointer: str, impact: str, params: dict, source: str) -> dict:
    return {"seq": 0, "phase": PHASE[kind], "kind": kind, "subject": copy.deepcopy(subject), "pointer": pointer,
            "impact": impact, "ddlImpact": "additive" if kind in ADDITIVE else "none", "reversible": True,
            "params": params, "sourceOps": [source]}


def steps_from_ops(ops: list[dict], *, backward: bool = False,
                   with_modules: dict | None = None) -> tuple[list[dict], list[dict], list[Issue]]:
    """(steps sorted and numbered, skippedOps sorted, issues for ops no rule covers). `backward`: the 0.4.0 order with
    backward references only (backward.py, ADR-0115). `with_modules`: the target Blueprint, when its modules compile to
    0.5.0 steps (modules.py, ADR-0187)."""
    from . import modules
    steps, skipped, issues = [], [], []
    own, more, refused = modules.steps_from_ops(ops, {}, with_modules) if with_modules else ([], [], [])
    for op in ops:
        path, pointer = op["path"], op["pointer"]
        if with_modules and path[:1] == ["modules"]:
            continue
        head = path[0] if path else None
        if op["op"] != "add":
            issues.append(Issue("CMP-ART-001", pointer, f"an initial build cannot contain a '{op['op']}' operation"))
        elif head in SKIP:
            skipped.append({"pointer": pointer, "reason": SKIP[head]})
        elif head == "i18n" and len(path) >= 2 and path[1] == "glossary":
            skipped.append({"pointer": pointer, "reason": "i18n_glossary"})
        elif (head in SETTINGS_SECTIONS and len(path) >= 2) or (head == "i18n" and len(path) >= 2 and path[1] in I18N_SETTINGS):
            prop = "".join("/" + _esc(s) for s in path[1:])
            steps.append(_step("settings.set", op["subject"], "/" + head, op["impact"],
                               {"property": prop, "after": copy.deepcopy(op["after"])}, pointer))
        elif head in ADD_KIND and len(path) == 2:
            steps.append(_step(ADD_KIND[head], op["subject"], pointer, op["impact"],
                               {"definition": copy.deepcopy(op["after"])}, pointer))
        else:
            issues.append(Issue("CMP-ART-001", pointer, "no compile rule covers this Blueprint operation"))
    if backward:
        from .backward import detach
        steps = detach(steps)
    # Contract 9.4 orders by (phase, pointer, kind); several settings.set steps share one subject pointer, so the
    # property breaks the tie (ADR-0057 Q-51).
    steps.sort(key=lambda s: (s["phase"], s["pointer"], s["kind"],
                              s["params"]["property"] if s["kind"] == "settings.set" else ""))
    steps, cycles = order_by_links(steps, backward=backward)
    issues += cycles + refused
    skipped += more
    if with_modules:
        steps = modules.weave(steps, own, with_modules)
    for i, s in enumerate(steps, 1):
        s["seq"] = i
    skipped.sort(key=lambda s: s["pointer"])
    return steps, skipped, issues


@lru_cache(maxsize=1)
def builtin_entities() -> frozenset[str]:
    """Entities that map to a document type the engine ships with (contracts/engine-builtin-entities.json, Q-722): the
    type exists before any step, so a Link into one needs no order."""
    doc = json.loads((CONTRACTS / "engine-builtin-entities.json").read_text(encoding="utf-8"))
    return frozenset(doc["entities"])


def _edges(by_id: dict, builtin_soft: bool = False) -> tuple[list[tuple], list[tuple]]:
    """(hard, soft) edges among the entities of `by_id`, each (pointer, target, entity, element id): the target must
    come before the entity. Hard: a field of type `link`, which the adapter creates with the entity. Soft: a relation, an
    ordering preference only, because the adapter does not create inline relations on entity.add (#391 review). A
    self-link, a link outside the group and a link into a built-in type add no edge; with `builtin_soft` (0.4.0,
    ADR-0115) a link into a built-in type is a soft edge, so it points backward unless that would close a cycle."""
    hard, soft = [], []
    for e, s in by_id.items():
        d = s["params"]["definition"]
        if not isinstance(d, dict):
            continue
        into = set(by_id) - {e}
        for coll in ("fields", "relations"):
            for el in d.get(coll) or []:
                if isinstance(el, dict) and isinstance(el.get("target"), str) and el["target"] in into \
                        and (coll == "relations" or el.get("type") == "link"):
                    builtin = el["target"] in builtin_entities()
                    if builtin and not builtin_soft:
                        continue
                    out = hard if coll == "fields" and not builtin else soft
                    out.append((f"{s['pointer']}/{coll}/{_esc(el.get('id'))}", el["target"], e, el.get("id")))
    return sorted(hard), sorted(soft)


def _reaches(after: dict[str, set[str]], src: str, dst: str) -> bool:
    seen, todo = set(), [src]
    while todo:
        e = todo.pop()
        if e == dst:
            return True
        if e not in seen:
            seen.add(e)
            todo += after[e]
    return False


def _graph(by_id: dict, hard: list[tuple], soft: list[tuple]) -> dict[str, set[str]]:
    """target -> entities that come after it: every hard edge, then each soft edge in pointer order unless it would
    close a cycle (dropped)."""
    after: dict[str, set[str]] = {e: set() for e in by_id}
    for _, t, e, _ in hard:
        after[t].add(e)
    for _, t, e, _ in soft:
        if not _reaches(after, e, t):
            after[t].add(e)
    return after


def _cycles(edges: list[tuple]) -> list[set[str]]:
    """Strongly connected components of more than one entity (Tarjan, iterative) of the edges (pointer, target,
    entity, element id), target -> entity: an edge is on a cycle exactly when both its ends are in one of them."""
    adj: dict[str, list[str]] = {}
    for _, t, e, _ in edges:
        adj.setdefault(t, []).append(e)
        adj.setdefault(e, [])
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    out = []
    for root in sorted(adj):
        if root in index:
            continue
        index[root] = low[root] = len(index)
        stack.append(root)
        on.add(root)
        work = [(root, iter(adj[root]))]
        while work:
            v, it = work[-1]
            for w in it:
                if w not in index:
                    index[w] = low[w] = len(index)
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(adj[w])))
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    comp = set()
                    while True:
                        w = stack.pop()
                        on.discard(w)
                        comp.add(w)
                        if w == v:
                            break
                    if len(comp) > 1:
                        out.append(comp)
    return out


def _closing_links(by_id: dict) -> list[tuple]:
    """The hard edges to move out of their entity.add so no hard cycle remains: while one does, the edge on a cycle with
    the smallest pointer (deterministic; one per cycle unless cycles share it). Removing an edge changes only the cycles
    of its own component, so each component is solved on its own: O(V + E) per moved Link, not per edge (#391 review)."""
    hard, _ = _edges(by_id)
    out, todo = [], [hard]
    while todo:
        edges = todo.pop()
        for comp in _cycles(edges):
            inner = [x for x in edges if x[1] in comp and x[2] in comp]  # sorted: edges is sorted
            out.append(inner[0])
            todo.append(inner[1:])
    return sorted(out)


def split_links(steps: list[dict]) -> list[str]:
    """Pointers of the Links a split moved (ADR-0075): a field.add on an entity the same steps add. A diff never makes
    one (an added entity carries its fields), so only order_by_links does."""
    added = {s["pointer"] for s in steps if s["kind"] == "entity.add"}
    return sorted(s["pointer"] for s in steps
                  if s["kind"] == "field.add" and s["pointer"].rsplit("/fields/", 1)[0] in added)


def split_gate(steps: list[dict], adapter_features: Any) -> list[Issue]:
    """CMP-ART-007 per split Link unless the target adapter states `features.splitLinkCycles` (contract 5.1, 0.2.1,
    ADR-0075): plan in step order, restore a split entity and compensate a split. Absent or not true: refuse."""
    if isinstance(adapter_features, dict) and adapter_features.get("splitLinkCycles") is True:
        return []
    return [Issue("CMP-ART-007", p, "a Link cycle among new entities needs an adapter that states "
                  "features.splitLinkCycles (ADR-0075)") for p in split_links(steps)]


def _hard_edges(doc: dict) -> tuple[set[tuple], set[tuple]]:
    """(all, on a cycle): the hard Link edges (pointer, target, entity) among all of `doc`'s entities, as a compile
    with no base sees them (every entity an entity.add)."""
    by_id = {e["id"]: {"pointer": "/entities/" + _esc(e["id"]), "params": {"definition": e}}
             for e in doc.get("entities") or [] if isinstance(e, dict) and isinstance(e.get("id"), str)}
    hard, _ = _edges(by_id)
    comps = _cycles(hard)
    return {x[:3] for x in hard}, {x[:3] for x in hard if any(x[1] in c and x[2] in c for c in comps)}


def closed_cycle_gate(base: dict, target: dict, adapter_features: Any) -> list[Issue]:
    """BPL-079 (ADR-0075 known limit): CMP-ART-007 per Link this change adds (or retargets) on an entity the base
    already has, when that Link lies on a hard Link cycle the base did not have, unless the target adapter states
    `features.splitLinkCycles`. The incremental field.add needs no split, but a compile of the target with no base (a
    Studio rebuild) splits that cycle and refuses without the feature, so the incremental compile refuses too: both
    compiles agree. Every new cycle has such a Link or lies wholly among added entities (split_gate's). A cycle the
    base already has does not refuse a later change."""
    if isinstance(adapter_features, dict) and adapter_features.get("splitLinkCycles") is True:
        return []
    old = {e.get("id") for e in base.get("entities") or [] if isinstance(e, dict)}
    base_all, _ = _hard_edges(base)
    new = _hard_edges(target)[1] - base_all
    return [Issue("CMP-ART-007", p, "this Link closes a Link cycle that a rebuild with no base must split; it needs "
                  "an adapter that states features.splitLinkCycles (ADR-0075)") for p, _, e in sorted(new) if e in old]


def _split(step: dict, links: list[tuple]) -> list[dict]:
    """The entity.add without the closing Link fields, a phase 5 field.add per Link (pointer order) and, when appending
    them leaves the fields out of Blueprint order, a phase 6 field.reorder. The new steps implement the same diff op,
    so they repeat the entity.add's sourceOps (ADR-0075)."""
    e, defn = step["subject"]["id"], copy.deepcopy(step["params"]["definition"])
    moved = {fid for *_, fid in links}
    order = [f.get("id") for f in defn["fields"]]
    fields = {f.get("id"): f for f in defn["fields"]}
    defn["fields"] = [f for f in defn["fields"] if f.get("id") not in moved]
    head = {**step, "subject": copy.deepcopy(step["subject"]), "params": {"definition": defn},
            "sourceOps": list(step["sourceOps"])}
    out = [head]
    for ptr, _, _, fid in sorted(links):
        add = _step("field.add", {"kind": "field", "id": fid, "parents": [{"kind": "entity", "id": e}]}, ptr,
                    step["impact"], {"definition": copy.deepcopy(fields[fid])}, "")
        out.append({**add, "sourceOps": list(step["sourceOps"])})
    previous = [f.get("id") for f in defn["fields"]] + [fid for *_, fid in sorted(links)]
    if previous != order:
        ro = _step("field.reorder", {"kind": "entity", "id": e, "parents": []}, step["pointer"] + "/fields",
                   step["impact"], {"order": order, "previousOrder": previous}, "")
        out.append({**ro, "sourceOps": list(step["sourceOps"])})
    return out


def _topo(group: list[dict], dependants_first: bool, builtin_soft: bool = False) -> list[dict]:
    """Kahn's algorithm over the edges among `group` (_edges, _graph), ties by pointer. A hard cycle left here (a
    quarantine, or a restore) is broken at the smallest remaining pointer."""
    by_id = {s["subject"]["id"]: s for s in group}
    if len(by_id) != len(group):  # a duplicate subject: leave the order alone, CMP-ART-006 refuses it
        return group
    before = _graph(by_id, *_edges(by_id, builtin_soft))
    after = before if not dependants_first else {e: {t for t in by_id if e in before[t]} for e in by_id}
    need = {e: sum(e in a for a in after.values()) for e in by_id}
    ptr = {e: by_id[e]["pointer"] for e in by_id}
    ready = [(ptr[e], e) for e in by_id if not need[e]]
    heapq.heapify(ready)
    order, left = [], set(by_id)
    while left:
        if not ready:
            heapq.heappush(ready, min((ptr[e], e) for e in left))
        _, e = heapq.heappop(ready)
        if e not in left:
            continue
        order.append(by_id[e])
        left.discard(e)
        for d in sorted(after[e]):
            need[d] -= 1
            if need[d] == 0 and d in left:
                heapq.heappush(ready, (ptr[d], d))
    return order


def order_by_links(steps: list[dict], *, restores: bool = False, backward: bool = False) -> tuple[list[dict], list[Issue]]:
    """BPL-051 (Q-691, ADR-0075): reorder the entity.add steps (phase 4) so every Link target is created before the
    entities that link to it, and the entity.quarantine steps (phase 16) so dependants go first. `steps` must already
    be in the 9.4 sort order; every other step keeps its place. A hard Link cycle among new entities is split: its
    closing Link fields (_closing_links) move to a later field.add, so the compile never refuses for a cycle. A
    quarantine cycle is broken by pointer, as quarantine keeps the stored entity; so is an add cycle when `restores`
    (an inverse, whose entity.add steps only re-activate entities the forward quarantined: the stored types still
    exist, so their Links resolve in any order). Returns (steps, issues); no Link graph refuses, so issues is empty.
    `backward` (0.4.0, ADR-0115): an inverse's cycle is split too, and locations are ordered parent first."""
    out = list(steps)
    adds = {s["subject"]["id"]: s for s in out if s["kind"] == "entity.add"}
    links = _closing_links(adds) if (not restores or backward) and \
        len(adds) == sum(s["kind"] == "entity.add" for s in out) else []
    if links:
        by_entity: dict[str, list[tuple]] = {}
        for link in links:
            by_entity.setdefault(link[2], []).append(link)
        split = {e: _split(adds[e], ls) for e, ls in by_entity.items()}
        out = [x for s in out for x in (split[s["subject"]["id"]] if s["kind"] == "entity.add" and
                                         s["subject"]["id"] in split else [s])]
        out.sort(key=lambda s: (s["phase"], s["pointer"], s["kind"]))  # stable: settings.set keep their property order
    for kind, dependants_first in (("entity.add", False), ("entity.quarantine", True)):
        idx = [i for i, s in enumerate(out) if s["kind"] == kind]
        for i, s in zip(idx, _topo([out[i] for i in idx], dependants_first, backward)):
            out[i] = s
    if backward:
        from .backward import order_locations
        out = order_locations(out)
    return out, []


def post_conditions(steps: list[dict], target: dict) -> list[dict]:
    """At least one check per step subject (9.7), using only ids and counts, never properties the adapter may not
    export (15.2): `exists` per subject (`quarantined` or `disabled` for a removal), `count_equals` per top-level
    collection, `order_equals` for the fields and states of entities and workflows a step touches, and for the options
    of a field an option step touches."""
    rows: dict[tuple, dict] = {}
    for s in steps:
        check = "quarantined" if s["kind"].endswith(".quarantine") else "disabled" if s["kind"].endswith(".disable") \
            else "exists"
        rows[(s["pointer"], check)] = {"check": check, "pointer": s["pointer"]}
    for section in ADD_KIND:
        if any(s["pointer"].startswith("/" + section + "/") for s in steps):
            rows[("/" + section, "count_equals")] = {"check": "count_equals", "pointer": "/" + section,
                                                     "expected": len(target[section])}
    if any(s["subject"]["kind"] == "module" for s in steps):
        rows[("/modules", "count_equals")] = {"check": "count_equals", "pointer": "/modules",
                                              "expected": len(target.get("modules", {}))}
    for section, child in ORDER_CHECKS:
        for node in target.get(section, []):
            keys = [c["id"] for c in node.get(child, [])]
            own = f"/{section}/{_esc(node['id'])}"
            if keys and any(s["pointer"] == own or s["pointer"].startswith(own + "/") for s in steps):
                pointer = f"/{section}/{_esc(node['id'])}/{child}"
                rows[(pointer, "order_equals")] = {"check": "order_equals", "pointer": pointer, "expected": keys}
    for s in steps:  # option order (keyed by `value`) for every option list an option step touches
        if s["kind"].startswith("option."):
            pointer = s["pointer"] if s["kind"] == "option.reorder" else s["pointer"].rsplit("/", 1)[0]
            node = _options(target, pointer)
            if node is not None:
                rows[(pointer, "order_equals")] = {"check": "order_equals", "pointer": pointer,
                                                   "expected": [o["value"] for o in node]}
    out = []
    for i, key in enumerate(sorted(rows), 1):
        out.append({"id": f"pc_{i:03d}", **rows[key]})
    return out


def _options(doc: dict, pointer: str) -> list | None:
    """The option list at /entities/{e}/fields/{f}/options in `doc`, or None."""
    segs = [p.replace("~1", "/").replace("~0", "~") for p in pointer.split("/")[1:]]
    if len(segs) != 5 or segs[0] != "entities" or segs[2] != "fields" or segs[4] != "options":
        return None
    ent = next((e for e in doc.get("entities", []) if e.get("id") == segs[1]), {})
    fld = next((f for f in ent.get("fields", []) if f.get("id") == segs[3]), {})
    opts = fld.get("options")
    return opts if isinstance(opts, list) else None


def ledger_or_tax_subjects(steps: list[dict], resolved: dict[str, dict]) -> bool:
    """Contract risk.touchesLedgerOrTax: a step's subject is, or is bound to, a ledger or tax component."""
    hot = {cid for cid, m in resolved.items() if touches_ledger_or_tax(m)}
    for s in steps:
        if s["kind"] == "component.enable" and s["subject"]["id"] in hot:
            return True
        if s["kind"] == "entity.add":
            bound = {b.get("component") for b in s["params"]["definition"].get("components", []) if isinstance(b, dict)}
            if bound & hot:
                return True
    return False


def risk(diff_risk: dict, steps: list[dict], ledger_or_tax: bool) -> dict:
    """counts, total, maxImpact, touchesCompliance, touchesAccess are copied from the diff's risk (9.2)."""
    out = {k: copy.deepcopy(diff_risk[k]) for k in ("counts", "total", "maxImpact", "touchesCompliance", "touchesAccess")}
    out["needsDdlPlanGate"] = bool(diff_risk["needsDdlPlanGate"]) or any(s["ddlImpact"] != "none" for s in steps)
    out["touchesLedgerOrTax"] = ledger_or_tax
    out["requiresTeamReview"] = bool(out["touchesCompliance"]) or ledger_or_tax
    out["irreversibleSteps"] = sum(1 for s in steps if not s["reversible"])
    return out


def duplicate_step_keys(steps: list[dict]) -> list[tuple]:
    """Uniqueness keys used by more than one step (contract 9.4): (kind, pointer); settings.set adds params.property."""
    seen, dup = set(), []
    for s in steps:
        key = (s["kind"], s["pointer"]) + ((s["params"].get("property"),) if s["kind"] == "settings.set" else ())
        if key in seen and key not in dup:
            dup.append(key)
        seen.add(key)
    return dup
