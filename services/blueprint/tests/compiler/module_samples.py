"""The four 0.5.0 samples (contracts/examples/compiled-artifact-v0-5-module-*.json), built from Blueprint revisions
with bpdiff and the compiler's own validation, component gate, checks and sealing (ADR-0187). Only the module steps and
the `concepts` of a new entity are written out here, because the compiler has no rule for them yet; when it has, its output for `revisions(name)` must equal
these files. The mapping gate is left out: it holds one mapping against both revisions, so it refuses a module that is on
in only one of them (CMP-MAP-010; test_cmp_module_samples.py pins that).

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
    base, target = revisions(name)
    was, now = _resolve(base), _resolve(target)
    d = bpdiff.diff(base, target)
    both = {**was, **now}
    return _side(d, base, target, now, both, _side(bpdiff.invert(d), target, base, was, both, None))
