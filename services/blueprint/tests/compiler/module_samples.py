"""The four 0.5.0 samples (contracts/examples/compiled-artifact-v0-5-module-*.json), built from Blueprint revisions
with bpdiff and the compiler's own validation, component gate, checks and sealing (ADR-0187). The module steps and the
`concepts` of a new entity are written out here a second time, apart from `compiler/modules.py`: the compiler's output
for `revisions(name)` must equal these files, and its steps for every other pair must equal these
(test_cmp_modules.py). The ledger flag here is only as wide as the samples need.
Below the samples: the example mapping as each revision needs it, and the undo of a failed run (engine-adapter.md 9.4
item 8) for the test adapter to take over.

Data: contracts/examples/blueprint-modules-minimal.json and its mapping, the fixture registry, and synthetic manifests
for the three module components the registry has none for. Nothing here is a real company or component.
"""
from __future__ import annotations

import copy
import hashlib

import bpdiff
import cmp_helpers as H
from compiler import artifact as art
from compiler.components import resolve_components
from compiler.core import _ref
from compiler.backward import phase
from compiler.incremental import _SEVERITY, ledger_or_tax, steps_from_diff
from compiler.mapping import can_stay
from compiler.steps import post_conditions, risk
from validator import ValidationContext, validate

NAMES = ("enable", "configure", "disable", "enable-new-entities")
EXAMPLES = H.REPO / "contracts" / "examples"
CONCEPTS = {"crm": ("lead", "opportunity", "contact", "activity", "campaign"),
            "projects": ("project", "task", "timesheet", "activity_type"),
            "manufacturing": ("bom", "work_order", "job_card", "operation", "workstation", "routing",
                              "subcontracting_order", "subcontracting_receipt")}


def manifests() -> list[dict]:
    """The fixture registry plus crm.core, projects.core and manufacturing.core, copied from its marketing.core."""
    out = H.manifests()
    pattern = next(m for m in out if m["id"] == "marketing.core")
    for key, concepts in CONCEPTS.items():
        m = copy.deepcopy(pattern)
        m.update(id=f"{key}.core", name={"ar": "مكون تجريبي", "en": f"{key} (fixture)"},
                 description="Fictional component manifest used only by the compiler tests.",
                 provides=[{"capability": f"{key}.{c}", "artifacts": [{"type": "entity", "ref": c}]}
                           for c in ("module", *concepts)])
        if key == "manufacturing":  # it posts stock and cost (mapping entry of the subcontracting receipt)
            m["certification"]["touchesLedgerOrTax"] = True
        out.append(m)
    return out


def mapping() -> dict:
    return H.load(EXAMPLES / "engine-mapping-modules.json")


def _example() -> dict:
    bp = H.load(EXAMPLES / "blueprint-modules-minimal.json")
    bp["meta"]["engineTarget"] = {"adapter": "change_engine", "versionSet": "set-example"}
    bp["components"].append({"id": "core.supplier", "versionRange": "^0.1.0"})  # its purchase orders need it
    return bp


def _with(modules: tuple[str, ...], revision: int) -> dict:
    """The example with these modules only, and without the reports that need the others."""
    bp = _example()
    bp["meta"]["revision"], bp["reports"] = revision, []
    for role in bp["roles"]:
        role["homeView"]["reports"] = []
    on = {k: v for k, v in bp.pop("modules").items() if k in modules}
    return {**bp, "modules": on} if on else bp


def revisions(name: str) -> tuple[dict, dict]:
    """(base, target). enable: the first two modules on a plan that has none, which is one diff op. configure: two
    settings of one module. disable: one of two modules. enable-new-entities: one module together with the entities it
    binds, the ordinary case."""
    if name == "enable-new-entities":
        base, target = _with((), 1), _with(("projects",), 2)
        new = set(target["modules"]["projects"]["entities"].values())
        base["entities"] = [e for e in base["entities"] if e["id"] not in new]
        for role in base["roles"]:
            role["permissions"] = [p for p in role["permissions"] if p["entity"] not in new]
        return base, target
    if name == "enable":
        return _with((), 1), _with(("manufacturing", "projects"), 2)
    if name == "disable":
        return _with(("manufacturing", "projects"), 2), _with(("projects",), 3)
    base, target = _example(), _example()
    target["meta"]["revision"] += 1
    crm = target["modules"]["crm"]
    crm["pipeline"]["stages"][0]["probabilityPercent"] = 20
    crm["lostReasons"].append({"id": "timing", "labels": {"ar": "التوقيت", "en": "Timing"}})
    return base, target


def _step(key: str, frm: dict, to: dict, ops: list[dict]) -> dict:
    before, after = (doc.get("modules", {}).get(key) for doc in (frm, to))
    kind = "module.enable" if before is None else "module.disable" if after is None else "module.configure"
    params = {"before": before, "after": after} if kind == "module.configure" else {"definition": before or after}
    return {"seq": 0, "phase": 14 if kind == "module.disable" else 11, "kind": kind,
            "subject": {"kind": "module", "id": key, "parents": []}, "pointer": f"/modules/{key}",
            "impact": max((o["impact"] for o in ops), key=_SEVERITY.index),
            "ddlImpact": "none" if kind == "module.disable" else "additive", "reversible": True,
            "params": copy.deepcopy(params), "sourceOps": sorted(o["pointer"] for o in ops)}


def concepts(doc: dict, entity: str) -> list[str]:
    return sorted(f"{m}.{c}" for m, node in doc.get("modules", {}).items() for c, e in node["entities"].items() if e == entity)


def module_steps(ops: list[dict], frm: dict, to: dict) -> list[dict]:
    keys = sorted({k for o in ops for k in (o["path"][1:2] or {**frm.get("modules", {}), **to.get("modules", {})})})
    steps = [_step(k, frm, to, [o for o in ops if o["path"][1:2] in ([], [k])]) for k in keys]
    return sorted(steps, key=lambda s: (s["phase"], s["pointer"]))


def _side(d: dict, frm: dict, to: dict, resolved: dict, both: dict, inverse: dict | None) -> dict:
    ops = [o for o in d["ops"] if o["path"][0] == "modules"]
    rest, _, issues = steps_from_diff({**d, "ops": [o for o in d["ops"] if o["path"][0] != "modules"]}, frm, to,
                                      restores=inverse is None, backward=True)
    assert not issues
    for s in rest:  # the 0.4.0 steps with their 0.5.0 phases; a new entity says which concepts it is bound to
        s["phase"] = phase(s) + (0 if phase(s) < 11 else 1 if phase(s) < 13 else 2)
        if s["kind"] == "entity.add" and (bound := concepts(to, s["subject"]["id"])):
            s["params"]["concepts"] = bound
    own = module_steps(ops, frm, to)
    keys = {s["subject"]["id"] for s in own}
    steps = sorted(rest + own, key=lambda s: s["phase"])  # stable: each part is in its own order already
    for i, s in enumerate(steps, 1):
        s["seq"] = i
    ledger = "manufacturing" in keys or ledger_or_tax(steps, both, frm, to)
    a = {"artifactSchema": "0.5.0", "artifactId": "", "kind": "inverse" if inverse is None else "forward",
         "compiler": dict(art.COMPILER),
         "blueprint": {"id": to["meta"]["id"], "base": _ref(frm), "target": _ref(to),
                       "diffHash": "sha256:" + hashlib.sha256(H.canonical(d)).hexdigest()},
         "engineTarget": dict(to["meta"]["engineTarget"]), "components": art.component_entries(resolved, True),
         "steps": steps,
         "skippedOps": [{"pointer": o["pointer"], "reason": "meta"} for o in d["ops"] if o["path"][0] == "meta"],
         "postConditions": post_conditions(steps, to),
         "risk": risk(d["risk"], steps, ledger), "inverse": inverse, "integrity": {}}
    return art.seal(a)


def _resolve(bp: dict) -> dict:
    reg = H.registry(manifests())
    assert not validate(bp, ValidationContext(registry=reg.as_validation_context_registry())).errors
    resolved, issues = resolve_components(bp, reg, "sandbox")
    assert not issues, issues
    return resolved


def build(name: str) -> dict:
    return between(*revisions(name))


def between(base: dict, target: dict) -> dict:
    was, now = _resolve(base), _resolve(target)
    d = bpdiff.diff(base, target)
    both = {**was, **now}
    return _side(d, base, target, now, both, _side(bpdiff.invert(d), target, base, was, both, None))


def mapping_for(bp: dict) -> dict:
    """The example mapping as this revision needs it: the concepts it binds, and no entry for an entity it lacks or that
    cannot stay without a concept, nor what names such an entry."""
    m, there = mapping(), {e["id"] for e in bp["entities"]}
    m["entities"] = [e for e in m["entities"] if e["blueprintEntity"] in there]
    for e in m["entities"]:
        e["concepts"] = concepts(bp, e["blueprintEntity"])
    m["entities"] = [e for e in m["entities"] if e["concepts"] or can_stay(e)]
    for e in m["entities"]:
        if not e["concepts"]:
            del e["concepts"]
    kept = {e["blueprintEntity"] for e in m["entities"]}
    m["operations"] = [o for o in m["operations"] if o["toEntity"] in kept]
    for r in m["roles"]:
        r["grants"] = [g for g in r["grants"] if g["blueprintEntity"] in kept]
    m["unmapped"] = [u for u in m["unmapped"] if u["blueprintEntity"] in kept]
    on = bp.get("modules", {})
    m["moduleSettings"] = [s for s in m["moduleSettings"] if s["setting"].split(".")[0] in on]
    if "marketing" not in on:
        del m["marketingAudience"]
    return m


def returned_conflicts(built: tuple[dict, dict], base: tuple[dict, dict], target: tuple[dict, dict]) -> list[str]:
    """9.4 item 8: what has changed in the modules, and in the entries, that come back in this plan. Each argument is a
    mapping with its Blueprint revision: the one the records were built on, the one without the modules, and the one that
    brings them back. The adapter's check: the compiler has no `built`."""
    (held, first), (was, off), (back, now) = built, base, target
    on = [set(bp.get("modules", {})) for bp in (first, off, now)]
    returned, stayed = (on[0] - on[1]) & on[2], {e["blueprintEntity"] for e in was["entities"]}
    # an entry comes back with a module that it had, or under another one
    names = {n for k in returned for n in first["modules"][k]["entities"].values()}
    names |= {n for k in on[2] for n in now["modules"][k]["entities"].values()}
    names &= {e["blueprintEntity"] for e in held["entities"]} - stayed
    fields = [{e["id"]: {f["id"] for f in e["fields"]} for e in bp["entities"]} for bp in (first, now)]
    out = []
    for name in sorted(names & fields[0].keys() & fields[1].keys()):
        same = fields[0][name] & fields[1][name]  # also what was removed meanwhile and is added again: its values were kept
        out += _differ(_entry_parts(held, name, same), _entry_parts(back, name, same))
        roles = sorted({r["blueprintRole"] for m in (held, back) for r in m["roles"]})
        out += [f"grant {role}.{name}" for role in roles if _grant_conflict((held, first), (back, now), role, name, same)]
    return sorted(out + _differ(_module_parts(held, first, returned), _module_parts(back, now, returned)))


def _differ(a: list[tuple], b: list[tuple]) -> list[str]:
    """The names that two lists of (name, value) do not say the same of; what is given twice counts twice."""
    said: tuple[dict, dict] = ({}, {})
    for side, pairs in zip(said, (a, b)):
        for name, value in pairs:
            side.setdefault(name, []).append(H.canonical(value))  # 1 and true are two values
    return [k for k in said[0].keys() | said[1].keys() if said[0].get(k) != said[1].get(k)]


def _entry_parts(m: dict, name: str, same: set) -> list[tuple]:
    """The entry without its grants. A field counts when it is in `same`; the reason of an `unmapped` line is a remark."""
    entries = [e for e in m["entities"] if e["blueprintEntity"] == name]
    return ([(f"{name} {k}", v) for e in entries for k, v in e.items() if k not in ("concepts", "fields")]
            + [(f"field {name}.{f['blueprintField']}", f) for e in entries for f in e["fields"] if f["blueprintField"] in same]
            + [(f"operation {o['id']}", o) for o in m["operations"] if name in (o.get("fromEntity"), o.get("toEntity"))]
            + [(f"unmapped {name}.{f}", None) for f in sorted({u["blueprintField"] for u in m.get("unmapped", [])
                                                                if u["blueprintEntity"] == name} & same)])


def _module_parts(m: dict, bp: dict, keys: set) -> list[tuple]:
    return ([(f"module {k}", _without_provenance(bp["modules"][k])) for k in keys]
            + [(f"setting {s['setting']}", s) for s in m.get("moduleSettings", []) if s["setting"].split(".")[0] in keys]
            + [("marketingAudience", m.get("marketingAudience"))] * ("marketing" in keys))


def _without_provenance(node: dict) -> dict:
    return {k: [{n: v for n, v in e.items() if n != "provenance"} for e in part] if k in ("emailTemplates", "abTests") else part
            for k, part in node.items() if k != "provenance"}


CLOSED = {None: 0, "read": 1, "none": 2}  # how closed a field is for a role: open, read-only, hidden


def _role_right(bp: dict, role: str, name: str) -> tuple[set, dict | None]:
    return _right(next((r for r in bp["roles"] if r["id"] == role), None), name)


def _right(role: dict | None, name: str) -> tuple[set, dict | None]:
    """(actions, field -> how closed) that a Blueprint role has on an entity; no row for it: no action, every field hidden."""
    row = next((p for p in (role or {}).get("permissions", []) if p["entity"] == name), None)
    if row is None:
        return set(), None
    return set(row["actions"]), {**{f: 1 for f in row.get("readOnlyFields", [])}, **{f: 2 for f in row.get("hiddenFields", [])}}


def _granted(m: dict, role: str, name: str) -> tuple[set, list[dict]]:
    """(actions, the masks of each grant) that a mapping gives; what is given twice counts together."""
    grants = [g for r in m["roles"] if r["blueprintRole"] == role for g in r["grants"] if g["blueprintEntity"] == name]
    return {a for g in grants for a in g["actions"]}, [
        {f["blueprintField"]: CLOSED[f["access"]] for f in g.get("fieldMasks", [])} for g in grants]


def _grant_conflict(built: tuple, target: tuple, role: str, name: str, same: set) -> bool:
    """What the Blueprint did not change in the role comes back as it was. What it did change since the records were built,
    an action or how closed a field is, comes back no wider than the role says now."""
    (acts, masks), (again, now_masks) = _granted(built[0], role, name), _granted(target[0], role, name)
    (may, closed), (may_now, closed_now) = _role_right(built[1], role, name), _role_right(target[1], role, name)
    for action in acts | again:
        if (action in again) != (action in acts) if (action in may) == (action in may_now) else action in again - may_now:
            return True
    for field in {f["id"] for e in target[1]["entities"] if e["id"] == name for f in e["fields"]}:
        before, after = (2 if c is None else c.get(field, 0) for c in (closed, closed_now))
        mask, now = (min((g.get(field, 0) for g in given), default=2) for given in (masks, now_masks))
        if now != mask if field in same and before == after else now < after:
            return True
    return False


# --- a role step while a module is off (engine-adapter.md 5.6.6); the test adapter takes this over
def gone_entries(built: dict, now: dict) -> dict[str, str]:
    """Each entity whose mapping entry went with a module, and the (first) module that brings it back."""
    here = {e["blueprintEntity"] for e in now["entities"]}
    return {e["blueprintEntity"]: min(e["concepts"]).split(".")[0] for e in built["entities"] if e["blueprintEntity"] not in here}


def role_change(before: dict | None, after: dict, name: str) -> tuple[set, set]:
    """(what a `role.upsert` takes away on the records of this entity, what it adds): actions, fields, and "records", the
    range that the role's `scope` gives. Fields and range count only while the role has a permission on both sides."""
    (had, closed), (has, closed_now) = _right(before, name), _right(after, name)
    takes, adds = {f"action {a}" for a in had - has}, {f"action {a}" for a in has - had}
    if closed is None or closed_now is None:
        return takes, adds
    for f in closed.keys() | closed_now.keys():
        was, now = closed.get(f, 0), closed_now.get(f, 0)
        if was != now:
            (takes if now > was else adds).add(f"field {f}")
    less, more = _range_change(before["scope"], after["scope"])
    return takes | ({"records"} if less else set()), adds | ({"records"} if more else set())


def _range_change(was: dict, now: dict) -> tuple[bool, bool]:
    """(takes records away, adds records). Every range lies inside `company`, and fewer locations of one kind inside more of
    them. Of any other two ranges neither lies inside the other for sure, so that change counts as both."""
    if was["type"] != now["type"]:
        return now["type"] != "company", was["type"] != "company"
    a, b = set(was.get("values", [])), set(now.get("values", []))
    return bool(a - b), bool(b - a)


def role_refusal(before: dict | None, after: dict, gone: dict[str, str], undo_of: tuple | None = None) -> tuple[str, list] | None:
    """What a role step adds on an entity whose entry is gone is blocked, and the step with it. The one exception is the undo
    of a step (`undo_of`: its role before and after), which gives back exactly what that step took. With the reason code comes what a person has to know: `moduleOff` of the plan."""
    if undo_of and undo_of == (after, before):
        return None
    waits = [{"role": after["id"], "entity": name, "module": gone[name]} for name in sorted(gone) if role_change(before, after, name)[1]]
    return ("module_off", waits) if waits else None


# --- documents while a module goes off (engine-adapter.md 5.6.6, ADR-0187 open point 4); the test adapter takes this over
MODULE_OF = {"work_order": "manufacturing", "timesheet": "projects", "task": "projects", "opportunity": "crm", "send": "marketing"}
OPEN = {"task": {"open", "working", "pending_review"}, "opportunity": {"open"}, "send": {"approved"}}  # counted, and nothing more


def blocks(document: dict, on: dict) -> bool:
    """An open work order, or a timesheet with a billable hour that is not billed yet, while `projects` bills hours."""
    if document["kind"] == "work_order":
        return document["status"] not in ("draft", "completed", "stopped", "closed", "cancelled")
    bills = (on.get("projects", {}).get("timesheets") or {}).get("billable") is True
    return document["kind"] == "timesheet" and bills and document["status"] != "cancelled" and any(
        h["billable"] and not h["billed"] for h in document["hours"])


# --- a run on a site, modules only (engine-adapter.md 5.6 and 9.4 item 8); the test adapter takes this over
def refusal(on: dict, step: dict, steps: list[dict], opened: dict | None = None) -> str | None:
    """The reason code of "Refuses what cannot run", for the part that is about the modules themselves, and of the check for
    documents that block (ADR-0187 open point 4). `opened`: id to document."""
    key, kind = step["subject"]["id"], step["kind"]
    if kind == "module.enable":
        return "subject_exists" if key in on else "subject_missing" if key == "marketing" and "crm" not in on else None
    if key not in on:
        return "subject_missing"
    off = {s["subject"]["id"] for s in steps if s["kind"] == "module.disable"}
    needed = key == "crm" and "marketing" in on and "marketing" not in off
    return "subject_in_use" if kind == "module.disable" and (
        needed or any(MODULE_OF[d["kind"]] == key and blocks(d, on) for d in (opened or {}).values())) else None


def after(on: dict, step: dict) -> dict:
    p, rest = step["params"], {k: v for k, v in on.items() if k != step["subject"]["id"]}
    return rest if step["kind"] == "module.disable" else {**rest, step["subject"]["id"]: p.get("after", p.get("definition"))}


def failed_run(on: dict, steps: list[dict], undo: list[dict], ran: int, opened: dict | None = None) -> tuple[str, list, dict | None]:
    """A run that fails after `ran` steps, while people opened these documents: how it ends, the reason codes that its undo
    steps would get in a plan, and the outcome's `keptDocuments`, because the undo left their module off. Neither stops
    the undo: what counts is that the site is on its base again at the end (9.4 item 8)."""
    now, by_pointer, codes = on, {s["pointer"]: s for s in undo}, []
    nodes = dict(on)  # each module as it last was: whether it bills hours is read there
    for s in steps[:ran]:
        assert refusal(now, s, steps) is None
        now = after(now, s)
        nodes.update(now)
    for s in reversed(steps[:ran]):
        s = by_pointer[s["pointer"]]
        codes += [c for c in [refusal(now, s, undo, opened)] if c]
        now = after(now, s)
    return ("compensated" if now == on else "recovery_required"), codes, kept_documents(opened or {}, nodes, now)


def kept_documents(opened: dict, was: dict, on: dict) -> dict | None:
    """5.6.6: how many documents stay in each module that is off now: what blocks, and what is only counted. `was`: the
    modules as they were. None: the field is left out."""
    left = [MODULE_OF[d["kind"]] for d in opened.values() if MODULE_OF[d["kind"]] not in on
            and (blocks(d, was) or d["status"] in OPEN.get(d["kind"], ()))]
    return {module: left.count(module) for module in sorted(set(left))} or None
