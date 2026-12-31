"""The four 0.5.0 samples (contracts/examples/compiled-artifact-v0-5-module-*.json), built from Blueprint revisions
with bpdiff and the compiler's own validation, component gate, checks and sealing (ADR-0187). The module steps and the
`concepts` of a new entity are written out here a second time, apart from `compiler/modules.py`: the compiler's output
for `revisions(name)` must equal these files, and its steps for every other pair must equal these
(test_cmp_modules.py). The ledger flag here is only as wide as the samples need.
Below the samples: the example mapping as each revision needs it, and the rules of engine-adapter.md 5.6.6 and 9.4 item 8
that the test adapter has still to take over. The ones it has are in adapter/fake_modules.py and fake_mapping.py.

Data: contracts/examples/blueprint-modules-minimal.json and its mapping, the fixture registry, and synthetic manifests
for the three module components the registry has none for. Nothing here is a real company or component.
"""
from __future__ import annotations

import copy
import hashlib

import bpdiff
import cmp_helpers as H
from adapter import fake_modules
from adapter.fake_mapping import _right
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


def _resolve(bp: dict, valid: bool) -> dict:
    reg = H.registry(manifests())
    assert not valid or not validate(bp, ValidationContext(registry=reg.as_validation_context_registry())).errors
    resolved, issues = resolve_components(bp, reg, "sandbox")
    assert not issues, issues
    return resolved


def build(name: str) -> dict:
    return between(*revisions(name))


def between(base: dict, target: dict, valid: bool = True) -> dict:
    """`valid` false: also for a set of modules that the example cannot have alone, because one names what another binds."""
    was, now = _resolve(base, valid), _resolve(target, valid)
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


def refusal(on: dict, step: dict, steps: list[dict], opened: dict | None = None) -> str | None:
    """The test adapter's own answer, and then the check for documents that block, which it takes over as well. `opened`: id to document."""
    key = step["subject"]["id"]
    return fake_modules.refusal(on, step, steps) or ("subject_in_use" if step["kind"] == "module.disable" and any(
        MODULE_OF[d["kind"]] == key and blocks(d, on) for d in (opened or {}).values()) else None)


def kept_documents(opened: dict, was: dict, on: dict) -> dict | None:
    """5.6.6: how many documents stay in each module that is off now: what blocks, and what is only counted. `was`: the
    modules as they were. None: the field is left out."""
    left = [MODULE_OF[d["kind"]] for d in opened.values() if MODULE_OF[d["kind"]] not in on
            and (blocks(d, was) or d["status"] in OPEN.get(d["kind"], ()))]
    return {module: left.count(module) for module in sorted(set(left))} or None
