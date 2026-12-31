"""An added, changed or removed `modules.<key>` compiles to the steps of artifact 0.5.0 (ADR-0187 Proposed, BPL-061).
Reference and samples: module_samples.py. Synthetic data only."""
import copy
import json

import pytest

import cmp_helpers as H
import module_samples as M
from adapter import fake
from compiler import artifact as art
from compiler import compile_blueprint, modules
from compiler.backward import forward_refs
from compiler.incremental import irreversible_reason, steps_from_diff
from compiler.steps import skeleton, steps_from_ops
import bpdiff

V5 = ["0.3.0", "0.4.0", "0.5.0"]
CYCLES = {"splitLinkCycles": True}
REGISTRY = H.registry(M.manifests())
KEYS = ("crm", "manufacturing", "marketing", "projects")
# The sets of modules that the validator takes for the example: its campaign belongs to the marketing component, and its
# e-mail shows a product of the catalogue that manufacturing binds.
SETS = [(), ("manufacturing",), ("projects",), ("manufacturing", "projects"), ("crm", "manufacturing", "marketing"), KEYS]


def change(base, target, schemas=V5, features=CYCLES, **kw):
    """Compile a change with a mapping for each revision."""
    maps = {"engine_mapping": M.mapping_for(target), "base_mapping": M.mapping_for(base), **kw}
    return compile_blueprint(target, REGISTRY, maps["engine_mapping"], environment="sandbox", base=base,
                             base_mapping=maps["base_mapping"], artifact_schemas=schemas, adapter_features=features)


def made(base, target, **kw):
    r = change(base, target, **kw)
    assert r.ok, [str(i) for i in r.errors]
    assert art.check(r.artifact) == [] and art.check(r.artifact["inverse"]) == []
    return r.artifact


def edited(edit, on=KEYS):
    """(base, target): the example with these modules, and the same one revision later after `edit(modules)`."""
    base = M._with(on, 1)
    target = copy.deepcopy(base)
    target["meta"]["revision"] = 2
    edit(target["modules"])
    return base, target


def refused(r, code):
    assert not r.ok and r.artifact is None and {i.code for i in r.errors} == {code}, [str(i) for i in r.errors]
    return r.errors


# --- the steps
@pytest.mark.parametrize("name", M.NAMES)
def test_the_compiler_gives_the_sample_byte_for_byte(name):
    base, target = M.revisions(name)
    file = M.EXAMPLES / f"compiled-artifact-v0-5-module-{name}.json"
    assert art.to_bytes(made(base, target)) == file.read_bytes()
    assert art.to_bytes(made(base, target)) == file.read_bytes()  # the same bytes again


@pytest.mark.parametrize("frm", SETS, ids="+".join)
def test_every_switch_between_two_sets_of_modules_compiles_as_the_reference(frm):
    for to in SETS:
        if to != frm:
            base, target = M._with(frm, 1), M._with(to, 2)
            a, ref = made(base, target), M.between(base, target)
            for side, want in ((a, ref), (a["inverse"], ref["inverse"])):
                assert (side["steps"], side["skippedOps"], side["postConditions"]) == (
                    want["steps"], want["skippedOps"], want["postConditions"]), (frm, to)


def test_a_first_build_with_modules_switches_each_one_on():
    bp = M._example()
    r = first()
    assert r.ok, [str(i) for i in r.errors]
    a = r.artifact
    assert a["artifactSchema"] == "0.5.0" and a["inverse"] is None and art.check(a) == []
    on = [s for s in a["steps"] if s["subject"]["kind"] == "module"]
    assert [(s["kind"], s["subject"]["id"], s["sourceOps"]) for s in on] == [("module.enable", k, ["/modules"]) for k in KEYS]
    assert {s["subject"]["id"]: s["params"]["definition"] for s in on} == bp["modules"]
    bound = {e: sorted(c) for e, c in modules.bindings(bp).items()}
    assert {s["subject"]["id"]: s["params"]["concepts"] for s in a["steps"] if "concepts" in s["params"]} == bound
    assert {"check": "count_equals", "expected": 4, "pointer": "/modules"} in [
        {k: v for k, v in c.items() if k != "id"} for c in a["postConditions"]]
    assert a["risk"]["touchesLedgerOrTax"] and a["risk"]["requiresTeamReview"] and a["risk"]["needsDdlPlanGate"]


# --- where 0.5.0 is not understood
@pytest.mark.parametrize("name", M.NAMES)
@pytest.mark.parametrize("schemas", [None, [], ["0.1.0"], ["0.3.0"], ["0.3.0", "0.4.0"], ["0.3.0", "0.4.0", "0.6.0"], "0.5.0"])
def test_a_module_change_is_refused_for_an_adapter_that_does_not_list_0_5(name, schemas):
    errors = refused(change(*M.revisions(name), schemas=schemas), "CMP-ART-001")
    assert all(i.path.startswith("/modules") for i in errors)


def test_the_test_adapter_gets_no_module_step_until_it_lists_0_5():
    listed = fake.ARTIFACT_SCHEMA_VERSIONS
    for name in M.NAMES:
        r = change(*M.revisions(name), schemas=listed, features=fake.COMPILER_FEATURES)
        assert r.ok == ("0.5.0" in listed) and (r.ok or {i.code for i in r.errors} == {"CMP-ART-001"}), name


def test_a_first_build_with_modules_is_refused_for_an_adapter_that_does_not_list_0_5():
    assert [i.path for i in refused(first(schemas=V5[:2]), "CMP-ART-001")] == ["/modules"]


def first(schemas=V5, features=CYCLES, registry=REGISTRY, bp=None):
    bp = bp or M._example()
    return compile_blueprint(bp, registry, M.mapping_for(bp), environment="sandbox", artifact_schemas=schemas,
                             adapter_features=features)


@pytest.mark.parametrize("features", [None, {}, {"splitLinkCycles": "true"}])
def test_0_5_needs_the_feature_that_0_4_needs(features):
    refused(change(*M.revisions("disable"), schemas=["0.3.0", "0.5.0"], features=features), "CMP-ART-007")
    refused(first(schemas=["0.3.0", "0.5.0"], features=features), "CMP-ART-007")


def test_0_5_is_the_whole_format_also_for_an_adapter_that_lists_nothing_else():
    base, target = M.revisions("enable-new-entities")
    assert art.to_bytes(made(base, target, schemas=["0.5.0"])) == art.to_bytes(made(base, target))
    assert first(schemas=["0.5.0"]).ok and first(schemas=["0.5.0"]).artifact == first().artifact


def test_a_plan_without_a_module_change_keeps_its_bytes():
    """Decision 3: with modules on, a new field is the artifact it was, whether 0.5.0 is listed or not, and it has one
    mapping: the base mapping is for a module change only. The two review flags on what manufacturing binds are the
    exception (test_cmp_module_samples.py)."""
    base, target = edited(lambda m: None)
    lead = next(e for e in target["entities"] if e["id"] == "lead")
    lead["fields"].append({"id": "note", "type": "text", "labels": {"ar": "ملاحظة", "en": "Note"}})
    got = [change(base, target, schemas=s, base_mapping=b).artifact for s, b in (
        (V5[:2], None), (V5, None), (V5, {"not": "read"}))]
    assert got[0]["artifactSchema"] == "0.4.0" and len({art.to_bytes(a) for a in got}) == 1


# --- provenance
def test_a_change_of_provenance_alone_gives_no_step():
    def edit(m):
        m["crm"]["provenance"]["humanEdited"] = True
        m["marketing"]["emailTemplates"][0]["provenance"] = {"source": "template", "ref": "other@0.1.0", "humanEdited": False}
        m["marketing"]["abTests"][0]["provenance"] = {"source": "template", "ref": "other@0.1.0", "humanEdited": False}
    a = made(*edited(edit))
    for side in (a, a["inverse"]):
        assert side["steps"] == [] and side["postConditions"] == [] and side["artifactSchema"] == "0.5.0"
        skipped = {o["pointer"] for o in side["skippedOps"] if o["reason"] == "provenance"}
        assert {p.split("/")[2] for p in skipped} == {"crm", "marketing"} and all("/provenance" in p for p in skipped)


def test_a_change_beside_provenance_is_one_step_with_whole_nodes():
    def edit(m):
        m["crm"]["provenance"]["humanEdited"] = True
        m["crm"]["campaignLink"] = False
        m["crm"]["activityTypes"] = ["call"]
    base, target = edited(edit)
    a = made(base, target)
    [step] = a["steps"]
    assert step["kind"] == "module.configure" and step["sourceOps"] == ["/modules/crm/activityTypes", "/modules/crm/campaignLink"]
    assert step["params"] == {"before": base["modules"]["crm"], "after": target["modules"]["crm"]}
    assert [(o["pointer"], o["reason"]) for o in a["skippedOps"] if o["pointer"].startswith("/modules")] == [
        ("/modules/crm/provenance/humanEdited", "provenance")]


# --- what cannot be undone exactly
@pytest.mark.parametrize("key,edit,reason", [
    ("crm", lambda n: n.update(component="crm.other"), "module_component_change"),
    ("crm", lambda n: n["entities"].update(lead="contact"), "module_concept_change"),
    ("crm", lambda n: n["entities"].pop("campaign"), "module_concept_change"),
    ("crm", lambda n: n["pipeline"]["stages"][0].update(kind="lost"), "module_stage_kind_change"),
    ("projects", lambda n: n["taskStatuses"][0].update(engineStatus="working"), "module_status_change"),
    ("projects", lambda n: n["entities"].update(activity_type="item"), None),  # a binding added
    ("projects", lambda n: n["taskStatuses"].pop(0), None),
    ("projects", lambda n: n["taskStatuses"].reverse(), None),
    ("crm", lambda n: n["pipeline"]["stages"].pop(0), None),
    ("crm", lambda n: n["pipeline"]["stages"].append({"id": "new", "kind": "open"}), None),
    ("crm", lambda n: n.pop("lostReasons"), None),
    ("manufacturing", lambda n: n["warehouses"].update(scrap="fg_store"), None),
])
def test_what_makes_a_change_of_a_module_irreversible(key, edit, reason):
    before = M._example()["modules"][key]
    after = copy.deepcopy(before)
    edit(after)
    step = {"kind": "module.configure", "params": {"before": before, "after": after}}
    assert irreversible_reason(step) == reason
    for kind in ("module.enable", "module.disable"):
        assert irreversible_reason({"kind": kind, "params": {"definition": before}}) is None


def test_an_irreversible_change_is_marked_and_counted():
    a = made(*edited(lambda m: m["projects"]["taskStatuses"][1].update(engineStatus="pending_review")))
    for side in (a, a["inverse"]):
        assert [s["reversible"] for s in side["steps"]] == [False] and side["risk"]["irreversibleSteps"] == 1


# --- storage gate, ledger flag
@pytest.mark.parametrize("name,ddl", [("enable", "additive"), ("configure", "additive"), ("disable", "none")])
def test_every_module_change_asks_for_the_storage_gate(name, ddl):
    """On and change count as adding storage; off does not, and gets the gate from the diff's own rule."""
    a = made(*M.revisions(name))
    assert {s["ddlImpact"] for s in a["steps"]} == {ddl} and a["risk"]["needsDdlPlanGate"] is True


def _flags(base, target, registry=None):
    r = compile_blueprint(target, registry or REGISTRY, M.mapping_for(target), environment="sandbox", base=base,
                          base_mapping=M.mapping_for(base), artifact_schemas=V5, adapter_features=CYCLES)
    assert r.ok, [str(i) for i in r.errors]
    sides = [(s["risk"]["touchesLedgerOrTax"], s["risk"]["requiresTeamReview"]) for s in (r.artifact, r.artifact["inverse"])]
    assert sides[0][0] == sides[1][0]
    return sides[0]


def _ledger(*ids):
    """The registry with these components marked as ledger components."""
    out = M.manifests()
    for m in out:
        if m["id"] in ids:
            m["certification"]["touchesLedgerOrTax"] = True
    return H.registry(out)


LABEL = {"ar": "تجربة", "en": "Trial"}


def test_a_crm_label_touches_no_ledger():
    assert _flags(*edited(lambda m: m["crm"]["lostReasons"][0].update(labels=LABEL))) == (False, False)


def test_the_ledger_flag_of_a_module_change():
    label = lambda m: m["crm"]["lostReasons"][0].update(labels=LABEL)  # noqa: E731
    assert _flags(*edited(label), _ledger("crm.core")) == (True, True)  # the module's own component
    assert _flags(*edited(label), _ledger("core.customer")) == (True, True)  # one on an entity it binds
    assert _flags(*edited(label), _ledger("core.item")) == (False, False)  # an entity crm does not bind
    assert _flags(*edited(lambda m: m["manufacturing"].update(batchFromWorkOrder=not m["manufacturing"].get("batchFromWorkOrder", False)))) == (True, True)


def test_a_step_on_an_entity_that_manufacturing_binds_sets_the_flag_beside_any_module_change():
    """Also when manufacturing itself does not change."""
    def field(target):
        next(e for e in target["entities"] if e["id"] == "item")["fields"].append(
            {"id": "shelf_note", "type": "text", "labels": {"ar": "ملاحظة", "en": "Shelf note"}})
    base, target = edited(lambda m: m["projects"]["taskStatuses"][0].update(labels=LABEL), ("manufacturing", "projects"))
    field(target)
    assert _flags(base, target) == (True, True)
    del base["modules"]["manufacturing"], target["modules"]["manufacturing"]
    assert _flags(base, target) == (False, False)


def _module(key, node, **kw):
    return {"subject": {"kind": "module", "id": key, "parents": []}, "pointer": f"/modules/{key}", "params": {"definition": node}, **kw}


def test_each_part_of_the_ledger_rule_counts_alone():
    nodes = M._example()["modules"]
    crm, made_by = nodes["crm"], {"modules": {"manufacturing": nodes["manufacturing"]}}
    assert not modules.ledger_or_tax([_module("crm", crm)], set(), {}, {})
    assert modules.ledger_or_tax([_module("manufacturing", nodes["manufacturing"])], set(), {}, {})
    assert modules.ledger_or_tax([_module("crm", crm)], {"crm.core"}, {}, {})
    bound = {"entities": [{"id": "customer", "components": [{"component": "core.customer"}]}]}
    entity = {"subject": {"kind": "entity", "id": "item", "parents": []}, "pointer": "/entities/item", "params": {}}
    field = {"subject": {"kind": "field", "id": "note", "parents": [{"kind": "entity", "id": "item"}]},
             "pointer": "/entities/item/fields/note", "params": {}}
    for docs in ((bound, {}), ({}, bound)):  # in either revision
        assert modules.ledger_or_tax([_module("crm", crm)], {"core.customer"}, *docs)
        assert not modules.ledger_or_tax([_module("crm", crm)], {"core.item"}, *docs)
    for docs in ((made_by, {}), ({}, made_by)):
        for step in (entity, field):
            assert modules.ledger_or_tax([step], set(), *docs) and not modules.ledger_or_tax([step], set(), {}, {})


def test_manufacturing_sets_the_flag_in_a_first_build_too():
    """Without subcontracting no entity of it posts by itself, and its component need not be a ledger component."""
    bp = M._with(("manufacturing",), 1)
    node = bp["modules"]["manufacturing"]
    node.pop("subcontracting")
    gone = [node["entities"].pop(c) for c in ("subcontracting_order", "subcontracting_receipt")]
    bp["entities"] = [e for e in bp["entities"] if e["id"] not in gone]
    for role in bp["roles"]:
        role["permissions"] = [p for p in role["permissions"] if p["entity"] not in gone]
    registry = H.registry([{**m, "certification": {**m["certification"], "touchesLedgerOrTax": False}} for m in M.manifests()
                           if m["kind"] != "rigid"])
    r = first(bp=bp, registry=registry)
    assert r.ok, [str(i) for i in r.errors]
    assert r.artifact["risk"]["touchesLedgerOrTax"] and r.artifact["risk"]["requiresTeamReview"]
    del bp["modules"]
    assert not first(bp=bp, registry=registry).artifact["risk"]["touchesLedgerOrTax"]


@pytest.mark.parametrize("sheet", [{"enabled": True, "billable": True},
                                   {"enabled": True, "billable": False, "invoicingComponent": "core.sales_invoice"}])
def test_projects_that_bills_hours_sets_the_flag_in_either_revision(sheet):
    was, now = (M._example()["modules"]["projects"] for _ in range(2))
    now["timesheets"] = sheet
    step = _module("projects", was)
    for params in ({"before": was, "after": now}, {"before": now, "after": was}, {"definition": now}):
        assert modules.ledger_or_tax([{**step, "params": params}], set(), {}, {})
    assert not modules.ledger_or_tax([{**step, "params": {"before": was, "after": was}}], set(), {}, {})


# --- references, unknown modules
def test_a_module_names_what_it_needs_and_a_later_step_may_not_create_it():
    nodes = M._example()["modules"]
    nodes["projects"]["timesheets"]["invoicingComponent"] = "core.sales_invoice"
    nodes["projects"]["roles"]["view"] = ["auditor"]
    nodes["projects"]["views"][0]["visibleToRoles"], nodes["marketing"]["segments"][0]["visibleToRoles"] = ["planner"], ["agency"]
    refs = {k: modules.references({"kind": "module.enable", "params": {"definition": n}}) for k, n in nodes.items()}
    assert refs["projects"] == ["/components/core.sales_invoice", "/components/projects.core", "/entities/project",
                                "/entities/task", "/entities/timesheet", "/roles/auditor", "/roles/owner", "/roles/planner", "/roles/sales_rep"]
    assert "/roles/agency" in refs["marketing"]
    assert {"/locations/fg_store", "/locations/wip_store", "/components/manufacturing.core"} <= set(refs["manufacturing"])
    assert refs["crm"] == modules.references({"kind": "module.configure", "params": {"before": {}, "after": nodes["crm"]}})
    assert modules.references({"kind": "module.disable", "params": {"definition": nodes["crm"]}}) == []
    own = {"seq": 1, "kind": "module.enable", "pointer": "/modules/crm", "params": {"definition": nodes["crm"]}}
    for ref, kind in (("/entities/lead", "entity.add"), ("/roles/owner", "role.upsert"), ("/components/crm.core", "component.enable")):
        late = {"seq": 2, "kind": kind, "pointer": ref, "params": {"definition": {}}}
        assert [(i.code, i.path) for i in forward_refs([own, late])] == [("CMP-ART-009", "/modules/crm")], ref
        assert forward_refs([{**late, "seq": 1}, {**own, "seq": 2}]) == []


def test_a_fifth_module_stays_refused():
    base, target = edited(lambda m: m.update(fleet=copy.deepcopy(m["crm"])))
    steps, _, issues = steps_from_diff(bpdiff.diff(base, target), base, target, backward=True, with_modules=True)
    assert steps == [] and [(i.code, i.path) for i in issues] == [("CMP-ART-001", "/modules/fleet")]
    ops = bpdiff.diff(skeleton(target), target, from_empty=True)["ops"]
    _, _, issues = steps_from_ops(ops, backward=True, with_modules=target)
    assert [(i.code, i.path) for i in issues] == [("CMP-ART-001", "/modules/fleet")]


# --- the artifact's own checks
def _found(a, edit):
    a = copy.deepcopy(a)
    edit(a)
    if a["inverse"]:
        art.seal(a["inverse"])
    return [(i.code, i.path) for i in art.check(art.seal(a))]


def test_an_undo_that_does_not_mirror_the_forward_part_is_refused():
    on, conf = made(*M.revisions("enable")), made(*M.revisions("configure"))
    assert _found(on, lambda a: None) == [] and _found(conf, lambda a: None) == []
    for a, edit in (
            (on, lambda a: a["inverse"]["steps"][0]["params"]["definition"].update(batchFromWorkOrder="other")),
            (on, lambda a: a["steps"][0]["params"]["definition"]["warehouses"].update(scrap="fg_store")),
            (conf, lambda a: a["inverse"]["steps"][0]["params"]["after"]["lostReasons"].pop()),
            (conf, lambda a: a["inverse"]["steps"][0]["params"]["before"]["provenance"].update(ref="other@0.1.0")),
            (conf, lambda a: a["inverse"]["steps"][0].update(params=copy.deepcopy(a["steps"][0]["params"])))):
        assert _found(a, edit) == [("CMP-ART-004", "/inverse/steps/0")]


def test_a_flag_that_hides_an_irreversible_change_is_refused():
    a = made(*edited(lambda m: m["projects"]["taskStatuses"][1].update(engineStatus="pending_review")))
    assert _found(a, lambda a: a["steps"][0].update(reversible=True)) == [("CMP-ART-004", "/steps/0/reversible")]
    assert _found(a, lambda a: a["inverse"]["steps"][0].update(reversible=True)) == [
        ("CMP-ART-004", "/inverse/steps/0/reversible")]


def test_new_entities_and_module_steps_agree_on_the_concepts_both_ways():
    """engine-adapter.md 9.4 item 8, "Checks the concepts": one concept too many is refused like one that is missing."""
    base, target = M._with(("manufacturing", "projects"), 1), M._with(KEYS, 2)
    new = {"lead", "opportunity", "crm_activity", "campaign", "messaging_campaign", "email_campaign"}
    base["entities"] = [e for e in base["entities"] if e["id"] not in new]
    for role in base["roles"]:
        role["permissions"] = [p for p in role["permissions"] if p["entity"] not in new]
    a = made(base, target)
    adds = {s["subject"]["id"]: i for i, s in enumerate(a["steps"]) if s["kind"] == "entity.add"}
    assert a["steps"][adds["campaign"]]["params"]["concepts"] == ["crm.campaign", "marketing.campaign"]
    where = [("CMP-ART-004", f"/steps/{adds['campaign']}/params/concepts")]
    assert _found(a, lambda a: a["steps"][adds["campaign"]]["params"]["concepts"].append("projects.task")) == where
    assert _found(a, lambda a: a["steps"][adds["campaign"]]["params"]["concepts"].remove("marketing.campaign")) == where
    assert _found(a, lambda a: a["steps"][adds["campaign"]]["params"].pop("concepts")) == where


# --- a mapping for each revision (engine-mapping.md rule 11)
@pytest.mark.parametrize("name", M.NAMES)
def test_a_module_change_without_the_mapping_of_the_base_is_refused(name):
    assert [i.path for i in refused(change(*M.revisions(name), base_mapping=None), "CMP-MAP-013")] == [""]


def test_one_mapping_for_both_revisions_does_not_pass():
    base, target = M.revisions("enable")
    refused(change(base, target, base_mapping=M.mapping_for(target)), "CMP-MAP-010")
    refused(change(base, target, engine_mapping=M.mapping_for(base)), "CMP-MAP-010")


def test_the_two_mappings_are_compared():
    base, target = M.revisions("configure")
    other = M.mapping_for(base)
    next(e for e in other["entities"] if e["blueprintEntity"] == "lead")["fields"][0]["engineField"] = "other_name"
    [issue] = refused(change(base, target, base_mapping=other), "CMP-MAP-013")
    assert issue.path == "/entities" and issue.message.startswith("field lead.lead_name:")


def test_an_entry_goes_with_its_module_together_with_what_names_it():
    """Review of #1198, L2, with subcontracting_receipt: the whole compile, both ways."""
    base, target = M._with(("manufacturing",), 1), M._with((), 2)
    receipt = next(e for e in base["entities"] if e["id"] == "subcontracting_receipt")
    grant = {"blueprintEntity": "subcontracting_receipt", "actions": ["read"],
             "fieldMasks": [{"blueprintField": receipt["fields"][0]["id"], "access": "none"}]}
    was, now = M.mapping_for(base), M.mapping_for(target)
    was["roles"][0]["grants"].append(grant)
    a = made(base, target, base_mapping=was, engine_mapping=now)
    assert [s["kind"] for s in a["steps"]] == ["module.disable"]
    back = {**base, "meta": {**base["meta"], "revision": 3}}
    assert [s["kind"] for s in made(target, back, base_mapping=now, engine_mapping=was)["steps"]] == ["module.enable"]
    ops = [o for o in was["operations"] if o["toEntity"] == "subcontracting_receipt"]
    assert len(ops) == 2
    refused(change(base, target, base_mapping=was, engine_mapping={**now, "operations": now["operations"] + ops}), "CMP-MAP-009")
    for left in (grant, {k: v for k, v in grant.items() if k != "fieldMasks"}):  # the grant alone, without its mask, least of all
        kept = copy.deepcopy(now)
        kept["roles"][0]["grants"].append(left)
        [issue] = refused(change(base, target, base_mapping=was, engine_mapping=kept), "CMP-MAP-013")
        assert issue.path == "/roles" and issue.message.startswith("grant owner.subcontracting_receipt:")


def test_what_the_mapping_without_a_module_still_says_of_it_is_compared():
    """Read of #1206, Medium 1: the whole compile, a setting that points elsewhere and a consent flag that is gone."""
    base, target = M._with((), 1), M._with(KEYS, 2)
    was, now = M.mapping_for(base), M.mapping_for(target)
    was.update({k: copy.deepcopy(now[k]) for k in ("moduleSettings", "marketingAudience")})
    made(base, target, base_mapping=was, engine_mapping=now)
    transfer = next(s for s in now["moduleSettings"] if s["setting"] == "manufacturing.materialTransfer")
    transfer["engineTargets"][0]["engineField"] = "with_operations"
    now["marketingAudience"]["consent"]["engineFlags"].pop(0)
    issues = refused(change(base, target, base_mapping=was, engine_mapping=now), "CMP-MAP-013")
    assert {(i.path, i.message) for i in issues} == {
        ("/moduleSettings", "setting manufacturing.materialTransfer: the mappings of the two revisions differ"),
        ("/marketingAudience", "marketingAudience: the mappings of the two revisions differ")}


def _less(bp, revision):
    """The next revision, in which the owner may no longer update a customer, and its mapping with the narrower grant."""
    bp = copy.deepcopy(bp)
    bp["meta"]["revision"] = revision
    next(p for p in bp["roles"][0]["permissions"] if p["entity"] == "customer")["actions"].remove("update")
    m = M.mapping_for(bp)
    next(g for g in m["roles"][0]["grants"] if g["blueprintEntity"] == "customer")["actions"].remove("update")
    return bp, m


def test_a_right_on_an_entity_that_stays_is_taken_away_in_a_plan_of_its_own():
    """engine-adapter.md 5.6.6 rule 5: refused in the plan that switches the modules off; made before or after it."""
    base, off = M._with(KEYS, 1), M._with(("manufacturing",), 2)
    both, narrow = _less(off, 2)
    [issue] = refused(change(base, both, engine_mapping=M.mapping_for(off)), "CMP-MAP-006")
    assert issue.message == "grant exceeds Blueprint role 'owner' on 'customer': update"
    [issue] = refused(change(base, both, engine_mapping=narrow), "CMP-MAP-013")
    assert (issue.path, issue.message) == (
        "/roles", "grant owner.customer: the mappings of the two revisions differ")
    # before it
    less, mapping = _less(base, 2)
    assert [s["kind"] for s in made(base, less, engine_mapping=mapping, base_mapping=None)["steps"]] == ["role.upsert"]
    after, narrow = _less(off, 3)
    assert [s["kind"] for s in made(less, after, base_mapping=mapping, engine_mapping=narrow)["steps"]] == ["module.disable"] * 3
    # after it
    made(base, off)
    assert [s["kind"] for s in made(off, after, engine_mapping=narrow, base_mapping=None)["steps"]] == ["role.upsert"]
    # the bill of materials goes with manufacturing, so what a role may do with it may change in the same plan
    base, off = M._with(("manufacturing",), 1), M._with((), 2)
    was = M.mapping_for(base)
    was["roles"][0]["grants"].append({"blueprintEntity": "bom", "actions": ["read", "update"]})
    next(p for p in off["roles"][0]["permissions"] if p["entity"] == "bom")["actions"].remove("update")
    assert [s["kind"] for s in made(base, off, base_mapping=was)["steps"]] == ["role.upsert", "module.disable"]


def test_a_right_that_waits_for_a_module_compiles_beside_the_switch_on_and_the_adapter_refuses_it():
    """engine-adapter.md 5.6.6: the site as the role step finds it decides, and only the adapter sees the site (ADP-C-085)."""
    off, on = M._with((), 1), M._with(("manufacturing",), 2)
    next(p for p in off["roles"][0]["permissions"] if p["entity"] == "bom")["actions"].remove("submit")
    was, now = M.mapping_for(off), M.mapping_for(on)
    now["roles"][0]["grants"].append({"blueprintEntity": "bom", "actions": ["read", "submit"]})
    a = made(off, on, base_mapping=was, engine_mapping=now)
    assert [(s["phase"], s["kind"]) for s in a["steps"]] == [(7, "role.upsert"), (11, "module.enable")]
    before, after = off["roles"][0], a["steps"][0]["params"]["definition"]
    assert M.role_refusal(before, after, M.gone_entries(now, was)) == (
        "module_off", [{"role": "owner", "entity": "bom", "module": "manufacturing"}])
    assert M.role_refusal(before, after, M.gone_entries(now, now)) is None  # the next plan, once the module is on
    # a mapping of the base that names a grant on it too early is refused by the compiler
    for actions, code in ((["read"], "CMP-MAP-013"), (["read", "submit"], "CMP-MAP-006")):
        early = copy.deepcopy(was)
        early["roles"][0]["grants"].append({"blueprintEntity": "bom", "actions": actions})
        refused(change(off, on, base_mapping=early, engine_mapping=now), code)


def test_each_revision_passes_every_gate_with_its_own_mapping():
    base, target = M.revisions("disable")
    bad = M.mapping_for(base)
    bad["blueprintRef"]["contract"] = "0.0.1"
    [issue] = refused(change(base, target, base_mapping=bad), "CMP-MAP-004")
    assert issue.message.startswith("base revision: ")


def test_an_unreadable_revision_is_refused_and_not_raised():
    base, target = M.revisions("disable")
    for b, t in (([], target), (base, None), ({**base, "modules": 5}, target), ({**base, "meta": None}, target),
                 (base, {**target, "modules": {"projects": float("nan")}})):
        r = compile_blueprint(t, REGISTRY, M.mapping_for(target), environment="sandbox", base=b,
                              base_mapping=M.mapping_for(base), artifact_schemas=V5, adapter_features=CYCLES)
        assert not r.ok and r.artifact is None


def test_a_compile_changes_none_of_its_inputs():
    base, target = M.revisions("enable-new-entities")
    given = [base, target, M.mapping_for(base), M.mapping_for(target)]
    kept = json.dumps(given, sort_keys=True)
    change(base, target, base_mapping=given[2], engine_mapping=given[3])
    assert json.dumps(given, sort_keys=True) == kept
