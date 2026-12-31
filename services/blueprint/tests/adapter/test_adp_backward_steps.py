"""ADP-C-077 (since 0.4.0, 9.4 item 7 and 5.6.4): every element a step names is there when the step runs, and an entity's
relations and workflow link are steps of their own, also when the entity is undone, restored or added again.

An adapter that lists artifact schema 0.4.0 runs every case itself. For any other one the first case holds it to the
refusal, and the rest runs on `Speaks04`, the test adapter with the 0.4 pair in its lists: that proves nothing about the
adapter that ADAPTER_HARNESS names. The artifacts are the compiler's. Synthetic data only."""
import copy
import sys
from functools import lru_cache
from pathlib import Path

import pytest

from adapter import testkit as t
from adapter.fake import ARTIFACT_SCHEMA_VERSIONS, CONTRACT_VERSIONS, FakeAdapter
from adapter.harness import FakeHarness
from conftest import CheckedHarness, assert_no_effect

sys.path += [str(Path(__file__).resolve().parents[1] / "compiler"), str(Path(__file__).resolve().parents[2] / "diff")]
import cmp_helpers as H  # noqa: E402
from compiler import compile_blueprint  # noqa: E402
from compiler.backward import step_references  # noqa: E402

V3 = ["0.1.0", "0.2.0", "0.3.0"]
VISIT, FLOW, CALL = "/entities/site_visit", "/workflows/visit_flow", "/entities/visit_call"


class Speaks04(FakeAdapter):
    contract_versions = [*CONTRACT_VERSIONS, "0.4.2"]
    artifact_schemas = [*ARTIFACT_SCHEMA_VERSIONS, "0.4.0"]


def lists_04(h) -> bool:
    caps = h.call("capabilities", t.ctx("platform"), {})["result"]
    speaks = any(v.split(".")[:2] == ["0", "4"] for v in caps["contractVersions"])
    assert speaks == ("0.4.0" in caps["artifactSchemaVersions"])
    return speaks


@pytest.fixture
def b(h):
    return h if lists_04(h) else CheckedHarness(FakeHarness(Speaks04()))


# ------------------------------------------------------------------ revisions and artifacts
def _labels(en):
    return {"ar": "تجربة", "en": en}


def _entity(eid, *fields, **more):
    return {"id": eid, "labels": _labels(eid), "kind": "master", "provenance": {"source": "interview", "humanEdited": False},
            "fields": [{"id": "title", "type": "string", "labels": _labels("Title")}, *fields], **more}


def _link(fid, target):
    return {"id": fid, "type": "link", "target": target, "labels": _labels(fid)}


def _relation(rid, target):
    return {"id": rid, "target": target, "kind": "reference", "cardinality": "many", "labels": _labels(rid)}


def _revision(n, visits=False):
    """The trading example; with `visits` also two new entities that link each other (a split), one of them with two
    relations and a workflow."""
    bp = H.blueprint()
    bp["meta"]["revision"] = n
    for e in bp["entities"]:
        e["fields"] = [f for f in e["fields"] if f["type"] != "attachment"]  # the test adapter does not support the type
    if visits:
        bp["entities"] += [
            _entity("site_visit", _link("call", "visit_call"), workflow="visit_flow",
                    relations=[_relation("buyers", "customer"), _relation("goods", "item")]),
            _entity("visit_call", _link("visit", "site_visit"))]
        flow = copy.deepcopy(next(w for w in bp["workflows"] if w["id"] == "stock_transfer_flow"))
        for tr in flow["transitions"]:
            tr["id"], tr["guards"] = "visit_" + tr["id"], []
        bp["workflows"].append({**flow, "id": "visit_flow", "entity": "site_visit"})
    return bp


def _compile(target, base=None, schemas=(*V3, "0.4.0")):
    r = compile_blueprint(target, H.registry(), H.mapping(), environment="sandbox", base=base, artifact_schemas=list(schemas),
                          adapter_features={"splitLinkCycles": True})
    assert r.ok, [str(i) for i in r.errors]
    return r.artifact


@lru_cache(maxsize=None)
def _artifact(name):
    return {"first": lambda: _compile(_revision(1)), "first in 0.3": lambda: _compile(_revision(1), schemas=V3),
            "all at once": lambda: _compile(_revision(1, True)),
            "add": lambda: _compile(_revision(2, True), _revision(1)), "remove": lambda: _compile(_revision(3), _revision(2, True)),
            "add again": lambda: _compile(_revision(4, True), _revision(3))}[name]()


def art(name):
    return copy.deepcopy(_artifact(name))


# ------------------------------------------------------------------ calls (each states the contract version of its artifact)
def send(h, op, artifact, version=None, **more):
    return h.call(op, t.ctx(version=version or artifact["artifactSchema"]), {"artifact": artifact, **more})


def plan(h, artifact):
    r = send(h, "plan", artifact)
    assert r["ok"], r
    return r["result"]


def run(h, artifact, expect="applied"):
    p = plan(h, artifact)
    r = send(h, "apply", artifact, idempotencyKey=t.key(), planToken=p["planToken"], approvals=t.approvals_for(p, artifact))
    assert r["ok"] and r["result"]["status"] == expect, (r, [s for s in p["steps"] if s["disposition"] == "blocked"])
    return r["result"]


def rollback(h, forward, expect="applied"):
    r = h.call("rollback", t.ctx(version=forward["artifactSchema"]), {
        "idempotencyKey": t.key(), "forwardArtifact": forward, "reason": "owner_request",
        "approvals": {"rollbackApproved": t.ulid(), "gateApproved": t.ulid()}})
    assert r["ok"] and r["result"]["status"] == expect, r
    return r["result"]


_BUILT: dict = {}  # the state of the test adapter after these artifacts, so that each case does not build it again


def site(h, *applied):
    fake = getattr(h.inner, "adapter", None) if isinstance(h.inner, FakeHarness) else None
    if fake is None:
        return _build(h, *applied)
    made = (type(fake), applied)
    if made not in _BUILT:
        _BUILT[made] = vars(_build(CheckedHarness(FakeHarness(type(fake)())), *applied).adapter)
    vars(fake).update(copy.deepcopy(_BUILT[made]))
    return h


def _build(h, *applied):
    first = _artifact("first")
    assert t.provision(h, site_class="sandbox", target=first["engineTarget"], blueprint_id=first["blueprint"]["id"])["ok"]
    for name in applied:
        run(h, art(name))
    return h


def step(artifact, kind, pointer):
    return next(s for s in artifact["steps"] if (s["kind"], s["pointer"]) == (kind, pointer))


def sections(h):
    return t.export(h)["export"]["sections"]


def blocked(p):
    return [(s["seq"], s["reasonCode"]) for s in p["steps"] if s["disposition"] == "blocked"]


# ------------------------------------------------------------------ the pair of versions (4.3)
def test_adp_c_077_the_0_4_pair_is_listed_together_and_a_mixed_pair_refused(h):
    speaks = lists_04(h)
    if speaks:
        assert h.call("capabilities", t.ctx("platform"), {})["result"]["features"]["splitLinkCycles"] is True
    site(h)
    before, events, new, old = t.snapshot(h), len(h.events()), art("first"), art("first in 0.3")
    assert (new["artifactSchema"], old["artifactSchema"]) == ("0.4.0", "0.3.0")
    pairs = [(new, "0.3.0"), (new, "0.1.2"), (old, "0.4.0")] + ([] if speaks else [(new, "0.4.0")])
    for artifact, version in pairs:
        for op, more in (("plan", {}), ("preview", {}), ("apply", {"idempotencyKey": t.key(), "planToken": "pln_" + "c" * 24,
                                                                   "approvals": {"changeApproved": t.ulid()}})):
            assert t.code_of(send(h, op, artifact, version, **more)) == "unsupported_contract_version", (op, version)
        back = h.call("rollback", t.ctx(version=version), {"idempotencyKey": t.key(), "forwardArtifact": artifact,
                                                          "reason": "owner_request", "approvals": {"rollbackApproved": t.ulid()}})
        assert t.code_of(back) == "unsupported_contract_version", version
    assert_no_effect(h, "t_alpha", before, events)


# ------------------------------------------------------------------ the first build
def test_adp_c_077_a_first_build_names_nothing_too_early_and_gives_the_export_of_0_3(b):
    first = art("first")
    preview = send(site(b), "preview", first)["result"]
    assert blocked(plan(b, first)) == []
    run(b, first)
    old = CheckedHarness(FakeHarness(Speaks04()))
    run(site(old), art("first in 0.3"))
    assert t.export(b)["export"] == t.export(old)["export"]
    assert t.export(b)["exportHash"] == preview["predictedExportHash"]


# ------------------------------------------------------------------ what a step names (9.4 item 7)
def _set(path, value):
    def edit(params):
        node = params
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
    return edit


def _first(kind, has):
    """The pointer of the first step of `kind` in the first build for which `has(definition)` holds."""
    return next(s["pointer"] for s in _artifact("first")["steps"] if s["kind"] == kind and has(s["params"]["definition"]))


D = "definition"
NAMES = {
    "parent of a location": ("location.upsert", lambda d: "parent" in d, _set((D, "parent"), "gone")),
    "component of an entity": ("entity.add", lambda d: d.get("components"), _set((D, "components", 0, "component"), "core.gone")),
    "target of a link": ("entity.add", lambda d: d["fields"], lambda p: p[D]["fields"].append(_link("extra", "gone"))),
    "target of a relation": ("relation.add", lambda d: True, _set((D, "target"), "gone")),
    "entity of a permission": ("role.upsert", lambda d: True, _set((D, "permissions", 0, "entity"), "gone")),
    "location of a role": ("role.upsert", lambda d: d["scope"].get("values"), _set((D, "scope", "values", 0), "gone")),
    "entity of an approval": ("approval.upsert", lambda d: True, _set((D, "appliesTo", "entity"), "gone")),
    "approver": ("approval.upsert", lambda d: True, _set((D, "steps", 0, "approverRole"), "gone")),
    "role it escalates to": ("approval.upsert", lambda d: True, _set((D, "steps", 0, "escalateToRole"), "gone")),
    "entity of a workflow": ("workflow.upsert", lambda d: True, _set((D, "entity"), "gone")),
    "approval of a transition": ("workflow.upsert", lambda d: True, _set((D, "transitions", 0, "approval"), "gone")),
    "role of a transition": ("workflow.upsert", lambda d: True, _set((D, "transitions", 0, "allowedRoles"), ["owner", "gone"])),
    "role that is told": ("workflow.upsert", lambda d: True, _set((D, "transitions", 0, "notify"), ["gone"])),
    "entity of a report": ("report.upsert", lambda d: True, _set((D, "entity"), "gone")),
    "role that sees a report": ("report.upsert", lambda d: True, _set((D, "visibleToRoles"), ["owner", "gone"])),
}


def refused_step(h, artifact, wrong):
    """`plan` blocks exactly this step with subject_missing, and an `apply` changes nothing."""
    before, events, p = t.snapshot(h), len(h.events()), plan(h, t.seal(artifact))
    assert blocked(p) == [(wrong["seq"], "subject_missing")] and p["verdict"] == "rejected"
    assert run(h, artifact, "rejected")["error"]["details"] == {"stepSeq": wrong["seq"], "reasonCode": "subject_missing"}
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])


@pytest.mark.parametrize("name", NAMES)
def test_adp_c_077_a_named_element_that_is_not_there_blocks_the_step(b, name):
    kind, has, edit = NAMES[name]
    artifact = art("first")
    wrong = step(artifact, kind, _first(kind, has))
    edit(wrong["params"])
    refused_step(site(b), artifact, wrong)


def test_adp_c_077_a_workflow_that_no_step_creates_blocks_the_link(b):
    artifact = art("first")
    wrong = step(artifact, "entity.set_property", "/entities/sales_order")
    wrong["params"]["after"] = "gone"
    refused_step(site(b), artifact, wrong)


@pytest.mark.parametrize("kind,wrong", [("role.upsert", {"permissions": [{}]}), ("role.upsert", {"scope": []}), ("entity.add", {"fields": [{"id": "x"}]}),
                                        ("workflow.upsert", {"transitions": ["x"]}), ("approval.upsert", {"appliesTo": None})])
def test_adp_c_077_a_definition_whose_names_cannot_be_read_blocks_the_step(b, kind, wrong):
    """The schema leaves a definition open, so the adapter meets shapes that no compiler makes: a refusal, never a crash."""
    artifact = art("first")
    bad = step(artifact, kind, _first(kind, lambda d: True))
    bad["params"][D].update(wrong)
    refused_step(site(b), artifact, bad)


def test_adp_c_077_a_name_is_never_looked_up_in_a_later_step(b):
    """The same steps with the link before the workflow it names: the phase is right for its kind, the order is not."""
    artifact = art("first")
    link, flow = step(artifact, "entity.set_property", "/entities/sales_order"), step(artifact, "workflow.upsert", "/workflows/sales_order_flow")
    artifact["steps"].remove(link)
    artifact["steps"].insert(artifact["steps"].index(flow), link)
    for seq, s in enumerate(artifact["steps"], 1):
        s["seq"] = seq
    refused_step(site(b), artifact, link)


@pytest.mark.parametrize("prop,after", [("/eInvoicing", {"mode": "zatca_phase2", "environment": "sandbox", "componentId": "core.gone"}),
                                        ("/eInvoicing/componentId", "core.gone")])
def test_adp_c_077_a_component_that_is_not_there_blocks_the_e_invoicing_setting(b, prop, after):
    artifact = art("first")
    wrong = next(s for s in artifact["steps"] if s["params"].get("property") == "/eInvoicing")
    wrong["params"].update(property=prop, after=after)
    refused_step(site(b), artifact, wrong)


@pytest.mark.parametrize("kind", ["field.add", "field.set_property", "relation.set_property"])
def test_adp_c_077_a_target_that_a_change_names_has_to_be_there(b, kind):
    base, target = _revision(1), _revision(2)
    quote = next(e for e in target["entities"] if e["id"] == "sales_quote")
    target["entities"].append(_entity("customer_group"))
    if kind == "field.add":
        quote["fields"].append(_link("group", "customer_group"))
    elif kind == "field.set_property":
        next(f for f in quote["fields"] if f["id"] == "customer")["target"] = "customer_group"
    else:
        quote["relations"][0]["target"] = "customer_group"
    artifact = _compile(target, base)
    assert blocked(plan(site(b, "first"), artifact)) == []
    wrong = next(s for s in artifact["steps"] if s["kind"] == kind and "customer_group" in (
        s["params"].get("after"), s["params"].get(D, {}).get("target")))
    if kind == "field.add":
        wrong["params"][D]["target"] = "gone"
    else:
        wrong["params"]["after"] = "gone"
    refused_step(b, artifact, wrong)


def test_adp_c_077_an_element_that_is_switched_off_is_not_there(b):
    """The workflow left with its entity, so it is retained as disabled; a link to it does not bring it back."""
    site(b, "first", "add", "remove")
    artifact = _compile({**_revision(4), "company": {**_revision(4)["company"], "tradeName": _labels("Other")}}, _revision(3))
    link = copy.deepcopy(step(_artifact("add"), "entity.set_property", VISIT))
    link.update(pointer="/entities/customer", subject={"kind": "entity", "id": "customer", "parents": []})
    link["params"]["before"] = None
    artifact["steps"].append({**link, "seq": len(artifact["steps"]) + 1})
    assert blocked(plan(b, t.seal(artifact))) == [(len(artifact["steps"]), "subject_missing")]


def test_adp_c_077_a_built_in_entity_is_always_there(b):
    """Named before the step that adds it, by a link and by a relation, and named when no step ever adds it."""
    bp = _revision(1)
    next(e for e in bp["entities"] if e["id"] == "item")["fields"].append(_link("price_line", "price_list_item"))
    next(e for e in bp["entities"] if e["id"] == "price_list_item")["fields"].append(_link("of_item", "item"))
    artifact = _compile(bp)
    assert blocked(plan(site(b), artifact)) == []
    step(artifact, "relation.add", _first("relation.add", lambda d: True))["params"][D]["target"] = "tax_ledger"
    assert blocked(plan(b, t.seal(artifact))) == []


def test_adp_c_077_an_entity_may_link_to_itself(b):
    bp = _revision(1)
    bp["entities"].append(_entity("site_team", _link("lead_team", "site_team")))
    run(site(b), _compile(bp))


@pytest.mark.parametrize("name", ["first", "all at once", "add", "remove"])
def test_adp_c_077_the_compiler_and_the_adapter_read_the_same_names(name):
    """Two lists of the same rule, each written from 9.4 item 7: the adapter does not trust the compiler's (15.3)."""
    from adapter.fake_backward import named
    for side in (_artifact(name), _artifact(name)["inverse"] or {"steps": []}):
        for s in side["steps"]:
            assert sorted(set(named(s)) - {s["pointer"]}) == [r for r in step_references(s)], s["pointer"]


# ------------------------------------------------------------------ relations and workflow link (5.6.4)
def _own_steps(artifact):
    """The steps that make the new entity, by name: what a fault can hit."""
    return {"split field": step(artifact, "field.add", VISIT + "/fields/call"),
            "first relation": step(artifact, "relation.add", VISIT + "/relations/buyers"),
            "second relation": step(artifact, "relation.add", VISIT + "/relations/goods"),
            "reorder": next((s for s in artifact["steps"] if s["kind"] == "field.reorder" and s["pointer"].startswith(VISIT)), None),
            "workflow": step(artifact, "workflow.upsert", FLOW), "link": step(artifact, "entity.set_property", VISIT)}


FAULTS = ["split field", "first relation", "second relation", "workflow", "link", "reconcile"]


def _fault(h, artifact, at):
    if at == "reconcile":
        h.fault("reconcile")
    else:
        h.fault("execute", step_seq=_own_steps(artifact)[at]["seq"])


@pytest.mark.parametrize("at", FAULTS)
@pytest.mark.parametrize("name", ["add", "all at once"])
def test_adp_c_077_a_fault_is_undone_and_the_retry_applies(b, name, at):
    """With a stored inverse and without one (a first build)."""
    artifact = art(name)
    site(b, *(["first"] if name == "add" else []))
    before = t.export(b)["exportHash"]
    _fault(b, artifact, at)
    out = run(b, artifact, "compensated")
    assert out["exportHash"] == t.export(b)["exportHash"] == before
    assert {s["status"] for s in out["steps"]} <= {"compensated", "failed", "not_run"}
    assert blocked(plan(b, artifact)) == []
    run(b, artifact)
    clean = CheckedHarness(FakeHarness(Speaks04()))
    site(clean, *(["first"] if name == "add" else []), name)
    assert sections(b) == sections(clean)


@pytest.mark.parametrize("first,second", [("second relation", "first relation"), ("reconcile", "first relation"),
                                          ("reconcile", "workflow"), ("link", "second relation")])
def test_adp_c_077_a_second_fault_loses_nothing_that_the_first_left(b, first, second):
    """The retry stops before the kept relations and link are active again: they stay with the entity."""
    artifact = art("add")
    site(b, "first")
    for at in (first, second):
        _fault(b, artifact, at)
        run(b, artifact, "compensated")
        assert blocked(plan(b, artifact)) == []
    run(b, artifact)
    assert sections(b) == sections(site(CheckedHarness(FakeHarness(Speaks04())), "first", "add"))


def test_adp_c_077_a_rolled_back_entity_comes_back_with_the_same_artifact(b):
    site(b, "first", "add")
    export = t.export(b)
    assert rollback(b, art("add"))
    assert {"pointer": VISIT, "state": "quarantined"} in t.export(b)["retained"]
    assert blocked(plan(b, art("add"))) == []
    run(b, art("add"))
    assert t.export(b)["exportHash"] == export["exportHash"] and t.export(b)["retained"] == export["retained"]


def test_adp_c_077_an_entity_that_was_removed_comes_back(b):
    site(b, "first", "add")
    there = sections(b)
    b.data_probe(VISIT + "/fields/title", "kept")
    run(b, art("remove"))
    assert VISIT not in [f"/entities/{e['id']}" for e in sections(b)["entities"]]
    run(b, art("add again"))
    assert sections(b) == there and b.data_probe(VISIT + "/fields/title") == "kept"


def test_adp_c_077_a_restored_entity_is_kept_later_as_it_is_then(b):
    """After the restore one relation and the workflow are taken away, then the entity: it is kept without them."""
    site(b, "first", "add", "remove", "add again")
    less = _revision(5, True)
    visit = next(e for e in less["entities"] if e["id"] == "site_visit")
    visit["relations"].pop()
    del visit["workflow"]
    less["workflows"] = [w for w in less["workflows"] if w["id"] != "visit_flow"]
    run(b, _compile(less, _revision(4, True)))
    there = sections(b)
    run(b, _compile(_revision(6), less))
    run(b, _compile({**less, "meta": {**less["meta"], "revision": 7}}, _revision(6)))
    assert sections(b) == there


def test_adp_c_077_a_0_4_artifact_is_checked_for_certification_too(b):
    """4.3: who lists 0.4.0 owes the checks of 0.3."""
    artifact = art("first")
    artifact["components"][0]["certificationLevel"] = "draft"
    r = send(site(b), "plan", t.seal(artifact))
    assert t.code_of(r) == "component_not_eligible" and r["error"]["details"] == {"pointer": "/components/0"}


def test_adp_c_077_a_fault_after_the_entity_was_removed_gives_all_of_it_back(b):
    """The inverse has the relations and the link as steps of their own, which no forward step matches: the undo of the
    quarantine gives the entity back whole."""
    site(b, "first", "add")
    before = t.export(b)
    b.fault("reconcile")
    run(b, art("remove"), "compensated")
    assert t.export(b) == before
    run(b, art("remove"))


@pytest.mark.parametrize("at", FAULTS)
def test_adp_c_077_a_fault_in_a_rollback_that_brings_the_entity_back_is_undone(b, at):
    site(b, "first", "add", "remove")
    before = t.export(b)
    _fault(b, art("remove")["inverse"], at)
    rollback(b, art("remove"), "compensated")
    assert t.export(b) == before
    rollback(b, art("remove"))
    assert sections(b) == sections(site(CheckedHarness(FakeHarness(Speaks04())), "first", "add"))


def test_adp_c_077_a_kept_relation_and_link_wait_for_their_own_steps(b):
    """A restore must not name a workflow that is still off. Seen on a run whose undo fails as well, so the site stays as
    the entity.add and the steps before the fault left it."""
    site(b, "first", "add", "remove")
    artifact = art("add again")
    b.fault("execute", step_seq=_own_steps(artifact)["second relation"]["seq"], during_compensation=True)
    run(b, artifact, "recovery_required")
    visit = next(e for e in sections(b)["entities"] if e["id"] == "site_visit")
    assert [r["id"] for r in visit["relations"]] == ["buyers"] and "workflow" not in visit


def _other(what):
    bp = _revision(4, True)
    visit = next(e for e in bp["entities"] if e["id"] == "site_visit")
    if what == "a relation changed":
        visit["relations"][1]["target"] = "supplier"
    elif what == "a relation less":
        visit["relations"].pop()
    elif what == "another workflow":
        flow = next(w for w in bp["workflows"] if w["id"] == "visit_flow")
        flow["id"] = visit["workflow"] = "other_flow"
    elif what == "no workflow":
        del visit["workflow"]
        bp["workflows"] = [w for w in bp["workflows"] if w["id"] != "visit_flow"]
    else:
        visit["labels"]["en"] = "Other"
    return bp


@pytest.mark.parametrize("what", ["a relation changed", "a relation less", "another workflow", "no workflow", "another label"])
def test_adp_c_077_a_removed_entity_with_another_definition_is_a_conflict(b, what):
    site(b, "first", "add", "remove")
    artifact = _compile(_other(what), _revision(3))
    assert (step(artifact, "entity.add", VISIT)["seq"], "definition_conflict") in blocked(plan(b, artifact))


def test_adp_c_077_a_relation_more_than_the_kept_entity_had_is_added(b):
    """The kept relations are a leading part of the new ones, but the link was there: a fault never leaves that, so it is a
    conflict (5.6.4). Without the link it is what a fault leaves, and the missing relation is added."""
    artifact = art("add")
    site(b, "first")
    _fault(b, artifact, "second relation")
    run(b, artifact, "compensated")
    run(b, artifact)
    visit = next(e for e in sections(b)["entities"] if e["id"] == "site_visit")
    assert [r["id"] for r in visit["relations"]] == ["buyers", "goods"]
    run(b, _compile(_revision(3), _revision(2, True)))
    more = _revision(4, True)
    next(e for e in more["entities"] if e["id"] == "site_visit")["relations"].append(_relation("other_goods", "item"))
    artifact = _compile(more, _revision(3))
    assert (step(artifact, "entity.add", VISIT)["seq"], "definition_conflict") in blocked(plan(b, artifact))


def _moved(artifact, what):
    """The new entity's own steps in an order that no compiler gives (9.4 items 1 and 7)."""
    own, steps = _own_steps(artifact), artifact["steps"]
    if what == "relations swapped":
        a, b = steps.index(own["first relation"]), steps.index(own["second relation"])
        steps[a], steps[b] = steps[b], steps[a]
    else:
        steps.remove(own["link"])
        steps.insert(steps.index(own["second relation"]), own["link"])
    for seq, s in enumerate(steps, 1):
        s["seq"] = seq
    return t.seal(artifact)


@pytest.mark.parametrize("what,pointers", [("relations swapped", [VISIT + "/relations/buyers"]),
                                           ("link before a relation", [VISIT + "/relations/goods"])])
def test_adp_c_077_steps_of_a_new_entity_out_of_order_are_refused_the_same_before_and_after_a_fault(b, what, pointers):
    """15.3: the adapter checks the order again. Run as they stand, a fault would leave an entity that 5.6.4 cannot restore."""
    site(b, "first")
    before, events = t.snapshot(b), len(b.events())
    wrong = _moved(art("add"), what)
    behind = art("remove")  # the same in an inverse: the undo of a removal adds the entity again
    _moved(behind["inverse"], what)
    calls = [("plan", wrong, {}), ("preview", wrong, {}), ("plan", t.seal(behind), {}), ("apply", wrong, {
        "idempotencyKey": t.key(), "planToken": "pln_" + "0" * 40, "approvals": {"changeApproved": t.ulid()}})]

    def refused():
        for op, artifact, more in calls:
            r = send(b, op, artifact, **more)
            assert t.code_of(r) == "invalid_request" and r["error"]["details"] == {"fields": pointers}, (op, r)
    refused()
    assert_no_effect(b, "t_alpha", before, events)
    _fault(b, art("add"), "second relation")
    run(b, art("add"), "compensated")
    refused()
    run(b, art("add"))
