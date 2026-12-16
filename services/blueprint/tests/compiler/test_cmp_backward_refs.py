"""Backward-only step references (compiled-artifact 0.4.0, ADR-0115 Proposed, Q-54): only for a target adapter that
lists artifact schema 0.4.0, every element a step names is created by an earlier step or exists before the artifact;
cycles are split into a create step and a later link step. Synthetic data only."""
import copy
import json
from pathlib import Path

import cmp_helpers as H
import pytest
from compiler import compile_blueprint, plan_view
from compiler.backward import forward_refs, step_references
from compiler.steps import _step, builtin_entities
from test_cmp_link_cycle_split import _revs

V3 = ["0.1.0", "0.2.0", "0.3.0"]  # the fake adapter today
V4 = V3 + ["0.4.0"]
SPLIT = {"splitLinkCycles": True}  # an adapter that lists 0.4.0 must state it (engine-adapter.md 4.3)


def _c(bp, base=None, schemas=V4, environment="sandbox", reg=None, mp=None, features=SPLIT):
    r = compile_blueprint(bp, reg or H.registry(), mp or H.mapping(), environment=environment, base=base,
                          artifact_schemas=schemas, adapter_features=features)
    assert r.ok, [str(i) for i in r.errors]
    return r.artifact


def _sides(a):
    return [a] + ([a["inverse"]] if a.get("inverse") else [])


def _backward(a):
    """The invariant on an artifact and its inverse: valid 0.4.0, nothing named before the step that creates it. For an
    initial build the plan view agrees; for a change its forwardRefs also list a later step that only modifies an
    element that already exists (a 0.4.0 workflow link on a kept entity), which is not a forward reference."""
    for side in _sides(a):
        assert side["artifactSchema"] == "0.4.0"
        assert not list(H.ARTIFACT_VALIDATOR.iter_errors(side))
        assert forward_refs(side["steps"]) == []
        if side["blueprint"]["base"] is None:
            assert all(r["forwardRefs"] == [] for r in plan_view(side))


def _seq(a, kind):
    return {s["pointer"]: s["seq"] for s in a["steps"] if s["kind"] == kind}


def _without_workflow(bp, wf_id, approvals=()):
    """`bp` minus one workflow, the entity's link to it and the given approvals (a base for an incremental test)."""
    out = copy.deepcopy(bp)
    entity = next(w["entity"] for w in out["workflows"] if w["id"] == wf_id)
    out["workflows"] = [w for w in out["workflows"] if w["id"] != wf_id]
    out["approvals"] = [a for a in out["approvals"] if a["id"] not in approvals]
    next(e for e in out["entities"] if e["id"] == entity).pop("workflow")
    gone = {t["id"] for w in bp["workflows"] if w["id"] == wf_id for t in w.get("transitions", [])}
    for r in out["roles"]:
        home = r.get("homeView") or {}
        if "quickActions" in home:
            home["quickActions"] = [q for q in home["quickActions"] if q not in gone]
    return out


def _target(base):
    t = copy.deepcopy(H.blueprint())
    t["meta"]["revision"] = base["meta"]["revision"] + 1
    return t


# ---------------------------------------------------------------------------------------------- default unchanged
@pytest.mark.parametrize("schemas", [None, V3, ["0.1.0"]])
def test_an_adapter_that_does_not_list_0_4_0_gets_no_0_4_0_artifact(schemas):
    a = compile_blueprint(H.blueprint(), H.registry(), H.mapping(), environment="sandbox",
                          artifact_schemas=schemas).artifact
    assert a["artifactSchema"] != "0.4.0"


@pytest.mark.parametrize("features", [None, {}, {"splitLinkCycles": False}, {"splitLinkCycles": "true"}])
def test_an_adapter_that_lists_0_4_0_without_split_link_cycles_is_refused(features):
    """The compiler never switches the feature on for the adapter: 0.4.0 splits (an inverse too), so it refuses."""
    r = compile_blueprint(H.blueprint(), H.registry(), H.mapping(), environment="sandbox", artifact_schemas=V4,
                          adapter_features=features)
    assert not r.ok and r.artifact is None and [i.code for i in r.errors] == ["CMP-ART-007"]


def test_the_same_0_4_0_input_compiles_to_the_same_artifact():
    assert _c(H.blueprint()) == _c(H.blueprint())


def test_production_with_0_4_0_is_bound_and_backward():
    bp, reg, mp = H.production_inputs()
    a = _c(bp, environment="production", reg=reg, mp=mp)
    _backward(a)
    assert all("certificationLevel" in c and "manifestDigest" in c for c in a["components"])


# ---------------------------------------------------------------------------------------------- initial build
def test_the_initial_build_has_no_forward_reference():
    before = compile_blueprint(H.blueprint(), H.registry(), H.mapping(), environment="sandbox").artifact
    assert any(r["forwardRefs"] for r in plan_view(before))  # the 0.1.0 shape had them (Q-54)
    _backward(_c(H.blueprint()))


def test_entity_add_is_created_then_linked():
    bp, a = H.blueprint(), _c(H.blueprint())
    adds = {s["pointer"]: s for s in a["steps"] if s["kind"] == "entity.add"}
    for s in adds.values():
        assert "workflow" not in s["params"]["definition"] and not s["params"]["definition"].get("relations")
    for e in bp["entities"]:
        ptr = "/entities/" + e["id"]
        rels = [s for s in a["steps"] if s["kind"] == "relation.add" and s["pointer"].startswith(ptr + "/relations/")]
        assert [s["params"]["definition"] for s in rels] == e.get("relations", [])
        links = [s for s in a["steps"] if s["kind"] == "entity.set_property" and s["pointer"] == ptr]
        if "workflow" in e:
            (link,) = links
            assert link["phase"] == 10 and link["params"] == {"property": "/workflow", "after": e["workflow"]}
            assert link["seq"] > _seq(a, "workflow.upsert")["/workflows/" + e["workflow"]]
        else:
            assert links == []
        for s in rels + links:  # the detached steps implement the entity.add's op (exactly-once exception)
            assert s["sourceOps"] == adds[ptr]["sourceOps"] and s["seq"] > adds[ptr]["seq"]


def test_approvals_before_workflows_einvoicing_after_its_component_locations_parent_first():
    a = _c(H.blueprint())
    assert max(_seq(a, "approval.upsert").values()) < min(_seq(a, "workflow.upsert").values())
    einv = next(s for s in a["steps"] if s["kind"] == "settings.set" and s["params"]["property"] == "/eInvoicing")
    assert step_references(einv) == ["/components/compliance.zatca_sa"]  # it names its component: linked after it
    assert einv["phase"] == 10 and einv["seq"] > _seq(a, "component.enable")[
        "/components/compliance.zatca_sa"]
    loc = _seq(a, "location.upsert")
    for l in H.blueprint()["locations"]:
        if l.get("parent"):
            assert loc["/locations/" + l["parent"]] < loc["/locations/" + l["id"]]


def test_a_link_into_a_builtin_entity_a_later_step_adds_is_allowed():
    """Item 7's third case: a built-in entity's engine type exists before any step, even when the artifact adds it."""
    bp = H.blueprint()
    link = next(f for e in bp["entities"] if e["id"] == "price_list_item" for f in e["fields"] if f.get("type") == "link")
    item = next(e for e in bp["entities"] if e["id"] == "item")
    item.setdefault("fields", []).append({**link, "id": "default_price_line", "target": "price_list_item"})
    assert {"item", "price_list_item"} <= builtin_entities()
    a = _c(bp)
    assert not list(H.ARTIFACT_VALIDATOR.iter_errors(a)) and forward_refs(a["steps"]) == []
    adds = _seq(a, "entity.add")
    early, late = sorted(["/entities/item", "/entities/price_list_item"], key=adds.get)
    first = next(s for s in a["steps"] if s["kind"] == "entity.add" and s["pointer"] == early)
    assert late in step_references(first)  # names an entity a later step adds: allowed for a built-in only


def test_a_location_parent_cycle_is_refused():
    bp = H.blueprint()
    next(loc for loc in bp["locations"] if loc["id"] == "hq_riyadh")["parent"] = "wh_riyadh"
    r = compile_blueprint(bp, H.registry(), H.mapping(), environment="sandbox", artifact_schemas=V4,
                          adapter_features=SPLIT)
    assert not r.ok and {i.code for i in r.errors} == {"CMP-ART-009"}


def test_an_einvoicing_change_below_the_property_is_linked_in_phase_10():
    base = H.blueprint()
    target = _target(base)
    target["compliance"]["eInvoicing"]["environment"] = "production"
    a = _c(target, base=base)
    _backward(a)
    (step,) = [s for s in a["steps"] if s["kind"] == "settings.set"]
    assert step["params"]["property"].startswith("/eInvoicing") and step["phase"] == 10


def test_a_link_retargeted_to_an_entity_the_change_adds_names_it_after_its_add():
    base = H.blueprint()
    target = _target(base)
    new = {**copy.deepcopy(next(e for e in base["entities"] if e["id"] == "customer")), "id": "customer_group"}
    new.pop("workflow", None)
    target["entities"].append(new)
    quote = next(e for e in target["entities"] if e["id"] == "sales_quote")
    next(f for f in quote["fields"] if f["id"] == "customer")["target"] = "customer_group"
    a = _c(target, base=base)
    _backward(a)
    (retarget,) = [s for s in a["steps"] if s["kind"] == "field.set_property" and s["params"]["property"] == "/target"]
    assert "/entities/customer_group" in step_references(retarget)
    assert retarget["seq"] > _seq(a, "entity.add")["/entities/customer_group"]
    early = copy.deepcopy(retarget)
    early["seq"] = 0  # the same step before the entity.add: a forward reference
    assert [i.code for i in forward_refs([early] + a["steps"])] == ["CMP-ART-009"]


def test_every_diff_op_still_appears():
    a3 = compile_blueprint(H.blueprint(), H.registry(), H.mapping(), environment="sandbox", artifact_schemas=V3).artifact
    a4 = _c(H.blueprint())
    ops = lambda a: {p for s in a["steps"] for p in s["sourceOps"]} | {s["pointer"] for s in a["skippedOps"]}  # noqa
    assert ops(a3) == ops(a4)


# ---------------------------------------------------------------------------------------------- incremental
def test_an_incremental_workflow_is_upserted_after_its_approvals_and_then_linked():
    base = _without_workflow(H.blueprint(), "sales_order_flow", ("discount_approval", "large_sales_order_approval"))
    a = _c(_target(base), base=base)
    _backward(a)
    fwd = {s["kind"]: s["seq"] for s in a["steps"]}
    assert fwd["approval.upsert"] < fwd["workflow.upsert"] < fwd["entity.set_property"]
    link = next(s for s in a["steps"] if s["kind"] == "entity.set_property")
    assert (link["phase"], link["params"]["property"]) == (10, "/workflow")
    inv = {s["kind"]: s["seq"] for s in a["inverse"]["steps"]}  # removals mirror: unlink, workflow, approvals
    assert inv["entity.set_property"] < inv["workflow.disable"] < inv["approval.disable"]


def test_an_inverse_restore_of_a_link_cycle_is_split_too():
    _, _, rev1, rev2, reg, mp = _revs()
    rev3 = copy.deepcopy(rev1)
    rev3["meta"]["revision"] = 3
    a = _c(rev3, base=rev2, reg=reg, mp=mp)  # the forward quarantines the cycle, its inverse restores it
    _backward(a)
    assert any(s["kind"] == "field.add" for s in a["inverse"]["steps"])


# ---------------------------------------------------------------------------------------------- fail closed
def test_a_forward_reference_left_refuses():
    wf = _step("workflow.upsert", {"kind": "workflow", "id": "w"}, "/workflows/w", "config",
               {"definition": {"id": "w", "entity": "x", "transitions": [{"approval": "ap"}]}}, "/workflows/w")
    ap = _step("approval.upsert", {"kind": "approval", "id": "ap"}, "/approvals/ap", "config",
               {"definition": {"id": "ap", "appliesTo": {"entity": "x"}}}, "/approvals/ap")
    for i, s in enumerate([wf, ap], 1):
        s["seq"] = i
    assert [i.code for i in forward_refs([wf, ap])] == ["CMP-ART-009"]
    assert step_references(wf) == ["/approvals/ap", "/entities/x"]


def test_the_schema_holds_each_version_to_its_phase_table():
    a4 = _c(H.blueprint())
    bad = copy.deepcopy(a4)
    next(s for s in bad["steps"] if s["kind"] == "entity.set_property")["phase"] = 6
    assert list(H.ARTIFACT_VALIDATOR.iter_errors(bad))
    a3 = compile_blueprint(H.blueprint(), H.registry(), H.mapping(), environment="sandbox", artifact_schemas=V3).artifact
    bad = copy.deepcopy(a3)
    next(s for s in bad["steps"] if s["kind"] == "approval.upsert")["phase"] = 8  # the 0.4.0 phase, not 0.3.0's
    assert list(H.ARTIFACT_VALIDATOR.iter_errors(bad))


@pytest.mark.parametrize("inline", [{"workflow": "sales_order_flow"}, {"workflow": None},
                                    {"relations": [{"id": "r", "target": "item"}]}, {"relations": {}},
                                    {"relations": "r"}, {"relations": None}])
def test_the_schema_refuses_an_inline_workflow_or_relation_on_a_0_4_0_entity_add(inline):
    bad = copy.deepcopy(_c(H.blueprint()))
    next(s for s in bad["steps"] if s["kind"] == "entity.add")["params"]["definition"].update(inline)
    assert list(H.ARTIFACT_VALIDATOR.iter_errors(bad))
    ok = copy.deepcopy(_c(H.blueprint()))
    next(s for s in ok["steps"] if s["kind"] == "entity.add")["params"]["definition"]["relations"] = []
    assert not list(H.ARTIFACT_VALIDATOR.iter_errors(ok))


# ---------------------------------------------------------------------------------------------- samples
SAMPLES = sorted((Path(__file__).resolve().parents[4] / "contracts" / "examples").glob("compiled-artifact-v0-4-*.json"))


def test_the_0_4_0_samples_exist_and_hold_the_rule():
    """contracts/examples carries an initial build and a change with its inverse at 0.4.0 (section 15)."""
    names = [p.name for p in SAMPLES]
    assert names == ["compiled-artifact-v0-4-add-workflow-with-approvals.json", "compiled-artifact-v0-4-initial-build.json"]
    for p in SAMPLES:
        a = json.loads(p.read_text(encoding="utf-8"))
        for side in _sides(a):
            assert side["artifactSchema"] == "0.4.0" and not list(H.ARTIFACT_VALIDATOR.iter_errors(side))
            assert forward_refs(side["steps"]) == []
    change = json.loads(SAMPLES[0].read_text(encoding="utf-8"))
    assert change["inverse"] and {"approval.upsert", "workflow.upsert", "entity.set_property"} <= {
        s["kind"] for s in change["steps"]}
    initial = json.loads(SAMPLES[1].read_text(encoding="utf-8"))
    assert initial["blueprint"]["base"] is None and any(s["kind"] == "relation.add" for s in initial["steps"])


# ---------------------------------------------------------------------------------------------- capabilities
def _caps(schemas, features):
    from adapter import fake as F
    from adapter.contract import schema_urn, validator_for
    caps = {"adapterId": F.ADAPTER_ID, "adapterVersion": F.ADAPTER_VERSION, "contractVersions": ["0.3.0", "0.4.0"],
            "artifactSchemaVersions": schemas, "versionSets": list(F.VERSION_SETS),
            "stepKinds": [{"kind": k, "support": v} for k, v in sorted(F.STEP_KINDS.items())],
            "limits": {"maxRequestBytes": F.MAX_REQUEST_BYTES, "maxStepsPerArtifact": F.MAX_STEPS,
                       "maxMembersPerSync": F.MAX_MEMBERS, "planTokenTtlSeconds": F.PLAN_TOKEN_TTL},
            "exportedProperties": copy.deepcopy(F.EXPORTED), "idempotencyRetentionSeconds": 30 * 86400,
            "features": {"signatureVerification": False, "previewPredictsExport": True, **features}}
    return list(validator_for(schema_urn("capabilities") + "#/$defs/capabilities").iter_errors(caps))


@pytest.mark.parametrize("schemas,features,ok", [
    (V3, {}, True), (V3, {"splitLinkCycles": True}, True), (V3, {"splitLinkCycles": False}, True),
    (V4, {"splitLinkCycles": True}, True), (V4, {}, False), (V4, {"splitLinkCycles": False}, False),
    (V4, {"splitLinkCycles": "true"}, False)])
def test_capabilities_that_list_0_4_0_must_state_split_link_cycles(schemas, features, ok):
    assert (not _caps(schemas, features)) is ok
