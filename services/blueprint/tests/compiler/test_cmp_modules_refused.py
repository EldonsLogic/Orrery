"""For an adapter that does not list compiled artifact 0.5.0, which is every adapter that exists, an added or changed
`modules` block must be refused with CMP-ART-001, never compiled or skipped (#395 review M3, ADR-0079). What the compiler
makes of it for an adapter that lists 0.5.0 is in test_cmp_modules.py (BPL-061). Synthetic data only."""
import copy
import json
import sys

import cmp_helpers as H
from bpdiff import diff
from compiler import rigid
from compiler.incremental import steps_from_diff
from compiler.steps import skeleton, steps_from_ops

CRM = {"crm": json.loads((H.REPO / "contracts" / "examples" / "blueprint-modules-minimal.json").read_text(
    encoding="utf-8"))["modules"]["crm"]}  # CRM only: later modules carry validator rules on fixture locations


def _with_modules(bp):
    t = copy.deepcopy(bp)
    t["meta"]["revision"] = bp["meta"]["revision"] + 1
    t["modules"] = copy.deepcopy(CRM)
    return t


def _module_issues(issues):
    return [(i.code, i.path) for i in issues if i.path.startswith("/modules")]


def test_initial_build_with_modules_is_refused():
    target = _with_modules(H.blueprint())
    ops = [o for o in diff(skeleton(target), target, from_empty=True)["ops"] if o["path"][:1] == ["modules"]]
    steps, skipped, issues = steps_from_ops(ops)
    assert ops and steps == [] and skipped == []
    assert _module_issues(issues) == [("CMP-ART-001", "/modules")]


def test_adding_modules_to_a_live_blueprint_is_refused():
    base = H.blueprint()
    target = _with_modules(base)
    steps, skipped, issues = steps_from_diff(diff(base, target), base, target)
    assert not [s for s in steps if any(p.startswith("/modules") for p in s["sourceOps"])]
    assert not [s for s in skipped if s["pointer"].startswith("/modules")]
    assert _module_issues(issues) == [("CMP-ART-001", "/modules")]


def test_changing_a_modules_block_is_refused():
    base = _with_modules(H.blueprint())
    target = copy.deepcopy(base)
    target["meta"]["revision"] += 1
    target["modules"]["crm"]["pipeline"]["stages"][0]["probabilityPercent"] = 20
    steps, skipped, issues = steps_from_diff(diff(base, target), base, target)
    assert not [s for s in steps if any(p.startswith("/modules") for p in s["sourceOps"])]
    assert _module_issues(issues) == [("CMP-ART-001", "/modules/crm/pipeline/stages/qualify/probabilityPercent")]


def test_full_compile_with_modules_is_refused(monkeypatch):
    # The trading fixture cannot carry a CRM module, so the validator refuses it (BPL-060). Leave those cross-rules
    # out here to pin the compiler's own refusal behind them.
    assert not H.compile_fixture(bp=_with_modules(H.blueprint())).ok
    validate_module = sys.modules["validator.validate"]
    monkeypatch.setattr(validate_module, "RULES", [r for r in validate_module.RULES if r[0] != "module_cross"])
    # The golden mapping carries no CRM concepts, so the mapping gate refuses the binding first (CMP-MAP-010,
    # BPL-062); leave that check out too to reach the step compiler's own refusal.
    r = H.compile_fixture(bp=_with_modules(H.blueprint()))
    assert {i.code for i in r.errors} == {"CMP-MAP-010"}
    monkeypatch.setattr(rigid, "check_concepts", lambda mapping, blueprint: [])
    r = H.compile_fixture(bp=_with_modules(H.blueprint()))
    assert not r.ok and r.artifact is None
    assert [(i.code, i.path) for i in r.errors] == [("CMP-ART-001", "/modules")]


def _defaults(node):
    """Every value stored under a `default` key anywhere in a compiled artifact."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "default":
                yield v
            yield from _defaults(v)
    elif isinstance(node, list):
        for v in node:
            yield from _defaults(v)


def test_compiler_writes_default_only_as_a_literal_scalar():
    """#396 line-by-line review item 13 (BPL-061 scope): a field `default` reaches the engine only as a literal
    string, number or boolean, never an object, list or null, and an expression default (eval:, = or :) never compiles."""
    bp = H.blueprint()
    cust = next(e for e in bp["entities"] if e["id"] == "customer")
    cust["fields"] += [{"id": "segment", "type": "string", "labels": {"ar": "شريحة", "en": "Segment"}, "default": "retail"},
                       {"id": "credit_days", "type": "integer", "labels": {"ar": "أيام", "en": "Days"}, "default": 30}]
    result = H.compile_fixture(bp)
    assert result.ok, [(i.code, i.path) for i in result.errors]
    found = list(_defaults(result.artifact))
    assert set(found) >= {"retail", 30}
    assert all(isinstance(v, (str, int, float, bool)) and not str(v).lstrip().startswith(("eval:", "=", ":"))
               for v in found), found
    for bad in ("eval:doc.qty * doc.rate", "=qty*rate", " :Company"):
        cust["fields"][-1]["default"] = bad
        assert not H.compile_fixture(bp).ok, bad


def test_a_manufacturing_only_modules_block_is_refused():
    """#397 round-2 fix-check (optional item): the pin is not CRM-only. Stock-shaping modules never compile yet."""
    mod = json.loads((H.REPO / "contracts" / "examples" / "blueprint-modules-minimal.json").read_text(
        encoding="utf-8"))["modules"]["manufacturing"]
    target = copy.deepcopy(H.blueprint())
    target["meta"]["revision"] += 1
    target["modules"] = {"manufacturing": mod}
    ops = [o for o in diff(skeleton(target), target, from_empty=True)["ops"] if o["path"][:1] == ["modules"]]
    steps, skipped, issues = steps_from_ops(ops)
    assert ops and steps == [] and skipped == []
    assert _module_issues(issues) == [("CMP-ART-001", "/modules")]
