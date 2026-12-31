"""The four 0.5.0 samples (contracts/examples/compiled-artifact-v0-5-module-*.json), built from Blueprint revisions
with bpdiff and the compiler's own validation, component gate, checks and sealing (ADR-0187). Only the module steps and
the `concepts` of a new entity are written out here, because the compiler has no rule for them yet; when it has, its output for `revisions(name)` must equal
these files. The mapping gate is left out: it holds one mapping against both revisions, so it refuses a module that is on
in only one of them (CMP-MAP-010; test_cmp_module_samples.py pins that).
Below the samples, three rules as code for the compiler and the test adapter to take over: one mapping for each revision
(ADR-0187 open point 1), the undo of a failed run, and concepts that agree both ways (engine-adapter.md 9.4 item 8).

Data: contracts/examples/blueprint-modules-minimal.json and its mapping, the fixture registry, and synthetic manifests
for the three module components the registry has none for. Nothing here is a real company or component.
"""
from __future__ import annotations

import copy
import hashlib

from jsonschema import Draft202012Validator

import bpdiff
import cmp_helpers as H
from compiler import artifact as art
from compiler.components import resolve_components
from compiler.core import _ref
from compiler.backward import phase
from compiler.incremental import _SEVERITY, ledger_or_tax, steps_from_diff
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
    checks = [{k: v for k, v in c.items() if k != "id"} for c in post_conditions(steps, to)]
    checks.append({"check": "count_equals", "pointer": "/modules", "expected": len(to.get("modules", {}))})
    checks.sort(key=lambda c: (c["pointer"], c["check"]))
    ledger = "manufacturing" in keys or ledger_or_tax(steps, both, frm, to)
    a = {"artifactSchema": "0.5.0", "artifactId": "", "kind": "inverse" if inverse is None else "forward",
         "compiler": dict(art.COMPILER),
         "blueprint": {"id": to["meta"]["id"], "base": _ref(frm), "target": _ref(to),
                       "diffHash": "sha256:" + hashlib.sha256(H.canonical(d)).hexdigest()},
         "engineTarget": dict(to["meta"]["engineTarget"]), "components": art.component_entries(resolved, True),
         "steps": steps,
         "skippedOps": [{"pointer": o["pointer"], "reason": "meta"} for o in d["ops"] if o["path"][0] == "meta"],
         "postConditions": [{"id": f"pc_{i:03d}", **c} for i, c in enumerate(checks, 1)],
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


# --- one mapping for each revision (ADR-0187 open point 1 (a)); the compiler takes this over
FILE_KEYS = {"$schema", "version", "mappingId", "status", "verification", "blueprintRef"}  # they describe the file
_ENTRY = Draft202012Validator({"$ref": "#/$defs/entityMapping",
                               "$defs": H.load(H.REPO / "contracts" / "engine-mapping.schema.json")["$defs"]})


def can_stay(entry: dict) -> bool:
    """The mapping schema takes this entry without its concepts: one engine record and at least one mapped field."""
    return _ENTRY.is_valid({k: v for k, v in entry.items() if k != "concepts"})


def mapping_for(bp: dict) -> dict:
    """The example mapping as this revision needs it: the concepts it binds, and no entry that cannot stay without one,
    nor what names such an entry."""
    m = mapping()
    for e in m["entities"]:
        e["concepts"] = concepts(bp, e["blueprintEntity"])
    m["entities"] = [e for e in m["entities"] if e["concepts"] or can_stay(e)]
    for e in m["entities"]:
        if not e["concepts"]:
            del e["concepts"]
    kept = {e["blueprintEntity"] for e in m["entities"]}
    m["operations"] = [o for o in m["operations"] if o["toEntity"] in kept]
    m["unmapped"] = [u for u in m["unmapped"] if u["blueprintEntity"] in kept]
    on = bp.get("modules", {})
    m["moduleSettings"] = [s for s in m["moduleSettings"] if s["setting"].split(".")[0] in on]
    if "marketing" not in on:
        del m["marketingAudience"]
    return m


def mapping_conflicts(was: dict, now: dict, base: dict, target: dict) -> list[str]:
    """What both revisions have and the two mappings do not map the same, concepts apart. An entry may be in one mapping
    only when every concept it carries belongs to a module that the other revision does not have, and the mapping schema
    does not take the entry without a concept."""
    fields = [{e["id"]: {f["id"] for f in e.get("fields", [])} for e in bp["entities"]} for bp in (base, target)]
    entries = [{e["blueprintEntity"]: e for e in m["entities"]} for m in (was, now)]
    one_sided = {e for e in fields[0].keys() & fields[1].keys() if (e in entries[0]) != (e in entries[1])}
    modules = [set(bp.get("modules", {})) for bp in (base, target)]
    out = []
    for name in one_sided:
        side = 0 if name in entries[0] else 1
        entry = entries[side][name]
        if can_stay(entry) or {c.split(".")[0] for c in entry["concepts"]} & modules[1 - side]:
            out.append(f"entity {name}")
    both = {e: fields[0][e] & fields[1][e] for e in fields[0].keys() & fields[1].keys() - one_sided}
    roles = {r["id"] for r in base["roles"]} & {r["id"] for r in target["roles"]}

    def shared(m: dict) -> dict:
        part = {f"file {k}": v for k, v in m.items() if k not in FILE_KEYS | {
            "entities", "roles", "operations", "moduleSettings", "marketingAudience", "unmapped"}}
        for e in m["entities"]:
            if (name := e["blueprintEntity"]) in both:
                part[f"entity {name}"] = {k: v for k, v in e.items() if k not in ("concepts", "fields")}
                part.update({f"field {name}.{f['blueprintField']}": f for f in e["fields"] if f["blueprintField"] in both[name]})
        for u in m.get("unmapped", []):
            if u["blueprintField"] in both.get(u["blueprintEntity"], ()):
                part[f"unmapped {u['blueprintEntity']}.{u['blueprintField']}"] = True
        for r in m["roles"]:
            if r["blueprintRole"] in roles:
                part[f"role {r['blueprintRole']}"] = r["engineRole"]
                part.update({f"grant {r['blueprintRole']}.{g['blueprintEntity']}": g for g in r["grants"] if g["blueprintEntity"] in both})
        part.update({f"operation {o['id']}": o for o in m["operations"]
                     if all(o[k] in both for k in ("fromEntity", "toEntity") if k in o)})
        part.update({f"setting {s['setting']}": s for s in m.get("moduleSettings", [])
                     if s["setting"].split(".")[0] in modules[0] & modules[1]})
        if "marketing" not in modules[0] ^ modules[1]:
            part["marketingAudience"] = m.get("marketingAudience")
        return part

    a, b = shared(was), shared(now)
    return sorted(out + [k for k in a.keys() | b.keys() if a.get(k) != b.get(k)])


def returned_conflicts(held: dict, back: dict, base: dict, target: dict, name: str) -> list[str]:
    """9.4 item 8: what has changed in an entry, or in an operation on it, that comes back with its module. `held` is the mapping the records were built
    on. A field counts when the entity has it before and after this plan. The adapter's check: the compiler has no `held`."""
    same = set.intersection(*({f["id"] for e in bp["entities"] if e["id"] == name for f in e["fields"]} for bp in (base, target)))

    def parts(m: dict) -> dict:
        entry = next(e for e in m["entities"] if e["blueprintEntity"] == name)
        part = {k: v for k, v in entry.items() if k not in ("concepts", "fields")}
        part.update({f"field {f['blueprintField']}": f for f in entry["fields"] if f["blueprintField"] in same})
        part.update({f"operation {o['id']}": o for o in m["operations"] if name in (o.get("fromEntity"), o.get("toEntity"))})
        return part

    a, b = parts(held), parts(back)
    return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))


# --- a run on a site, modules only (engine-adapter.md 5.6 and 9.4 item 8); the test adapter takes this over
def refusal(on: dict, step: dict, steps: list[dict], opened: dict | None = None) -> str | None:
    """The reason code of "Refuses what cannot run", for the part that is about the modules themselves, and of the check for
    unfinished documents (ADR-0187 open point 4). `opened`: document to the module it is a document of."""
    key, kind = step["subject"]["id"], step["kind"]
    if kind == "module.enable":
        return "subject_exists" if key in on else "subject_missing" if key == "marketing" and "crm" not in on else None
    if key not in on:
        return "subject_missing"
    off = {s["subject"]["id"] for s in steps if s["kind"] == "module.disable"}
    needed = key == "crm" and "marketing" in on and "marketing" not in off
    return "subject_in_use" if kind == "module.disable" and (needed or key in (opened or {}).values()) else None


def after(on: dict, step: dict) -> dict:
    p, rest = step["params"], {k: v for k, v in on.items() if k != step["subject"]["id"]}
    return rest if step["kind"] == "module.disable" else {**rest, step["subject"]["id"]: p.get("after", p.get("definition"))}


def failed_run(on: dict, steps: list[dict], undo: list[dict], ran: int, opened: dict | None = None) -> tuple[str, list, list]:
    """A run that fails after `ran` steps, while people opened these documents: how it ends, the reason codes that its undo
    steps would get in a plan, and the documents to name for a person because the undo left their module off. Neither stops
    the undo: what counts is that the site is on its base again at the end (9.4 item 8)."""
    now, by_pointer, codes = on, {s["pointer"]: s for s in undo}, []
    for s in steps[:ran]:
        assert refusal(now, s, steps) is None
        now = after(now, s)
    for s in reversed(steps[:ran]):
        s = by_pointer[s["pointer"]]
        codes += [c for c in [refusal(now, s, undo, opened)] if c]
        now = after(now, s)
    left = sorted(d for d, module in (opened or {}).items() if module not in now)
    return ("compensated" if now == on else "recovery_required"), codes, left


def concept_conflicts(steps: list[dict]) -> list[str]:
    """The new entities whose `params.concepts` differ from what the module steps of the same artifact bind."""
    bound: dict[str, set] = {}
    for s in steps:
        if s["kind"] in ("module.enable", "module.configure"):
            for concept, entity in s["params"].get("after", s["params"].get("definition"))["entities"].items():
                bound.setdefault(entity, set()).add(f"{s['subject']['id']}.{concept}")
    return sorted(s["subject"]["id"] for s in steps if s["kind"] == "entity.add"
                  and sorted(bound.get(s["subject"]["id"], [])) != s["params"].get("concepts", []))
