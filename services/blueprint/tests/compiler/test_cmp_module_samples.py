"""The 0.5.0 samples are what the Blueprint diff gives (ADR-0187, BPL-061), and nothing emits or takes one yet."""
import json

import pytest

import cmp_helpers as H
import bpdiff
import module_samples as M
from compiler import artifact as art
from compiler import compile_blueprint
from validator import ValidationContext, validate


def _file(name):
    return M.EXAMPLES / f"compiled-artifact-v0-5-module-{name}.json"


@pytest.mark.parametrize("name", M.NAMES)
def test_a_sample_is_built_from_its_revisions(name):
    built = M.build(name)
    assert _file(name).read_bytes() == art.to_bytes(built)
    assert art.check(built) == [] and art.check(built["inverse"]) == []


@pytest.mark.parametrize("name", M.NAMES)
def test_the_undo_holds_the_modules_of_the_base_word_for_word(name):
    base, target = M.revisions(name)
    held = json.loads(json.dumps(target.get("modules", {})))
    for s in json.loads(_file(name).read_text(encoding="utf-8"))["inverse"]["steps"]:
        if s["subject"]["kind"] != "module":
            continue
        key, p = s["subject"]["id"], s["params"]
        assert held.get(key) == (p["before"] if "before" in p else None if s["kind"] == "module.enable" else p["definition"])
        held.pop(key, None)
        if s["kind"] != "module.disable":
            held[key] = p["after"] if "after" in p else p["definition"]
    assert held == base.get("modules", {})


def test_one_op_for_the_first_modules_is_carried_by_a_step_for_each():
    a = json.loads(_file("enable").read_text(encoding="utf-8"))
    for side, kind in ((a, "module.enable"), (a["inverse"], "module.disable")):
        assert [(s["kind"], s["pointer"], s["sourceOps"]) for s in side["steps"]] == [
            (kind, "/modules/manufacturing", ["/modules"]), (kind, "/modules/projects", ["/modules"])]


@pytest.mark.parametrize("name,codes", [("configure", {"CMP-ART-001"}), ("enable", {"CMP-MAP-010"}),
                                        ("disable", {"CMP-MAP-010"}),
                                        ("enable-new-entities", {"CMP-MAP-002", "CMP-MAP-010"})])
def test_the_compiler_still_refuses_every_module_change(name, codes):
    """Also for an adapter that lists 0.5.0: the compiler gets its rules in BPL-061's next change. On and off stop
    earlier, at the mapping gate: one mapping is held against both revisions, and its concepts fit only one of them. With new entities it also maps entities the base does not have (CMP-MAP-002)."""
    base, target = M.revisions(name)
    r = compile_blueprint(target, H.registry(M.manifests()), M.mapping(), environment="sandbox", base=base,
                          artifact_schemas=["0.3.0", "0.4.0", "0.5.0"], adapter_features={"splitLinkCycles": True})
    assert not r.ok and r.artifact is None and {i.code for i in r.errors} == codes


def test_crm_comes_before_marketing_on_the_way_in_and_out():
    """9.4 item 8: pointer order in both phases, so marketing stays on after crm is off until its own step has run."""
    none, every = M._with((), 1), M._with(("crm", "projects", "manufacturing", "marketing"), 2)
    order = ["/modules/crm", "/modules/manufacturing", "/modules/marketing", "/modules/projects"]
    for frm, to, kind in ((none, every, "module.enable"), (every, none, "module.disable")):
        ops = [o for o in bpdiff.diff(frm, to)["ops"] if o["path"][0] == "modules"]
        assert [(s["kind"], s["pointer"]) for s in M.module_steps(ops, frm, to)] == [(kind, p) for p in order]


def test_switching_a_module_off_alone_changes_no_grant_entity_or_record():
    """5.6.6 rule 5: who may see and change the records of a switched-off module is what the roles say."""
    base, target = M.revisions("disable")
    assert base["roles"] == target["roles"] and base["entities"] == target["entities"]
    a = json.loads(_file("disable").read_text(encoding="utf-8"))
    assert [s["kind"] for s in a["steps"]] == ["module.disable"]
    assert [s["kind"] for s in a["inverse"]["steps"]] == ["module.enable"]


def test_a_report_cannot_keep_a_metric_of_a_module_that_is_off():
    """5.6.6 rule 2: the revision that switches the module off has to drop or change the report too."""
    bp = M._example()
    ctx = ValidationContext(registry=H.registry(M.manifests()).as_validation_context_registry())
    assert not validate(bp, ctx).errors
    metrics = {m["ref"].split(".")[0] for r in bp["reports"] for m in r["metrics"]}
    assert "projects" in metrics
    del bp["modules"]["projects"]
    assert any(i.path.startswith("/reports/") for i in validate(bp, ctx).errors)


def test_known_gap_a_plan_without_a_module_change_does_not_ask_for_team_review():
    """ADR-0187 open point 2: with manufacturing on, a new field on `item`, which it binds, is a 0.4.0 artifact and
    follows the 0.4.0 rule, so neither flag is set. The compiler change of BPL-061 has to turn this around if the
    founders choose that."""
    base = M._example()
    target = json.loads(json.dumps(base))
    target["meta"]["revision"] += 1
    item = next(e for e in target["entities"] if e["id"] == "item")
    item["fields"].append({"id": "shelf_note", "type": "text", "labels": {"ar": "ملاحظة", "en": "Shelf note"}})
    r = compile_blueprint(target, H.registry(M.manifests()), M.mapping(), environment="sandbox", base=base,
                          artifact_schemas=["0.3.0", "0.4.0", "0.5.0"], adapter_features={"splitLinkCycles": True})
    assert r.ok, r.errors
    assert r.artifact["artifactSchema"] == "0.4.0"
    assert not r.artifact["risk"]["touchesLedgerOrTax"] and not r.artifact["risk"]["requiresTeamReview"]
