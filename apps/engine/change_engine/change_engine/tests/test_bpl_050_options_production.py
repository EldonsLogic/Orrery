"""BPL-050, the rest of the row, offline (the engine backend on the simulated runtime; the in-memory adapter where named).

- The option kinds run on a production adapter and a production-class site (certified 0.3.0 artifacts), after the bench
  proof in test_bpl_050_options_real_bench; every no-write kind and an unknown kind are still refused there.
- L1: an add of a value the engine already holds, or a quarantine of one it does not hold, is refused (plan and
  execute), never reported as a change.
- L3: the plan reads every option step on the engine (and the stored inverse on the lists the forward leaves), so it
  never approves a step that apply refuses.
- Reorders come in pairs (compiled-artifact x-validator-rules): a forward derived reorder needs an inverse reorder at
  its pointer; on the engine so does every forward reorder, and an inverse option reorder, derived or not, needs a
  forward reorder at its pointer.
- Contract 9.4 item 6: a field reorder that names a key the Blueprint does not hold is `definition_conflict`.
- An embedded inverse has its forward's `artifactSchema`, with and without the schema validator.
"""
from __future__ import annotations

import copy

import pytest

from change_engine.adapter import contracts_support as cs
from change_engine.adapter import frappe_backend as engine_backend
from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.adapter.harness import make_frappe_adapter
from change_engine.tests.erp_046_harness import DurableStandIn
from change_engine.tests.test_bpl_012_engine_adapter import _seal
from change_engine.tests.test_bpl_050_value_keys import (
    _TIER, _backend, _engine_site, _engine_values, _t_add, _t_art, _t_quarantine, _t_reorder, _tier_values,
)
from change_engine.tests.test_erp_046_component_binding import (
    _at_rev1_with_options, _no_write_artifact, _option_add, _option_reorder, _option_variant, _seed_widgets, apply, at_rev1,
    bound, bound_initial, call, ctx, pre_binding, snapshot,
)

GSB = ["gold", "silver", "bronze"]


@pytest.fixture
def engine_env(monkeypatch):
    monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, "test")  # the simulated runtime is refused outside dev and test


def _tier_initial():
    init = copy.deepcopy(bound_initial())
    init["steps"][0]["params"]["definition"]["fields"].append({"id": "tier", "type": "select", "labels": {"ar": "t", "en": "Tier"},
                                                               "options": [{"value": v, "labels": {"ar": v, "en": v}} for v in GSB]})
    return _seal(init)


def _production_site(monkeypatch):
    """A production adapter (no hooks, durable store) over a production backend, on a production-class site."""
    backend, _sim = _backend()
    monkeypatch.setattr(backend, "_production", True)
    a = ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"), frappe_backend=backend)
    assert a._production and not backend.accepts_step_kind("component.enable")
    at_rev1(a, site_class="production", initial=_tier_initial())
    assert a.call("site_status", ctx(), {})["result"]["siteClass"] == "production"
    return a


def _set_engine_options(a, raw):
    """A person changes the list on the engine by hand (the select field's stored options)."""
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        row = next(r for r in f.current_site_db().rows["tabCustom Field"].values() if r.get("fieldname") == "custom_tier")
        row["options"] = raw


def _reasons(plan):
    return [(s["disposition"], s.get("reasonCode")) for s in plan["steps"]]


# ------------------------------------------------------------------ the gate is lifted, the no-write lock is not
def test_a_production_adapter_on_a_production_site_plans_applies_and_rolls_back_each_option_kind(engine_env, monkeypatch):
    cases = (
        ((_t_add("platinum"), _t_reorder(["platinum", *GSB], ["platinum"])),
         (_t_reorder([*GSB, "platinum"], ["platinum"]), _t_quarantine("platinum")), ["platinum", *GSB]),
        ((_t_reorder(["bronze", "silver", "gold"]),), (_t_reorder(GSB),), ["bronze", "silver", "gold"]),
        ((_t_reorder(["gold", "bronze", "silver"], ["silver"]), _t_quarantine("silver")),
         (_t_add("silver"), _t_reorder(GSB, ["silver"])), ["gold", "bronze"]),
    )
    for steps, inverse, expected in cases:
        a = _production_site(monkeypatch)
        art = _t_art(steps, inverse)
        assert art["artifactSchema"] == "0.3.0" and {c["certificationLevel"] for c in art["components"]} == {"certified"}
        plan = call(a, "plan", art)["result"]
        assert plan["verdict"] != "rejected", plan
        out = call(a, "apply", art, token=plan["planToken"])
        assert out["ok"] and out["result"]["status"] == "applied", out
        assert _tier_values(a) == _engine_values(a) == expected
        back = call(a, "rollback", art)
        assert back["ok"] and back["result"]["status"] == "applied", back
        assert _tier_values(a) == _engine_values(a) == GSB


@pytest.mark.parametrize("kind", sorted(engine_backend.ENGINE_NO_WRITE_KINDS))
def test_a_production_adapter_still_refuses_every_no_write_kind_and_an_unknown_kind_whatever_the_backend_says(engine_env, kind):
    """Eldon's lock (#674 item 9) stays: this adapter's own `no_write` keys on its environment, so a production adapter
    over a backend built in test (which itself accepts the no-write kinds) never plans one. An unknown kind never runs."""
    backend, _sim = _backend()
    assert backend.accepts_step_kind(kind)  # the backend alone would
    a = ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"), frappe_backend=backend)
    at_rev1(a, site_class="production", initial=_tier_initial())
    _seed_widgets(a)
    assert not a._engine_runs("made.up") and not a._engine_runs("binding.add")
    plan = call(a, "plan", _no_write_artifact(kind))["result"]  # a whole plan with one step of this kind
    assert plan["verdict"] == "rejected" and _reasons(plan)[0] == ("unsupported", "unsupported_step_kind"), plan


def test_on_a_production_site_the_single_removal_is_still_refused_at_plan(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    art = _t_art([_t_quarantine("silver")], inverse=[_t_add("silver")])
    plan = call(a, "plan", art)["result"]
    assert _reasons(plan) == [("blocked", "definition_conflict")], plan
    before = snapshot(a)
    out = call(a, "apply", art, token=plan["planToken"])
    assert out["ok"] and out["result"]["status"] == "rejected", out
    assert snapshot(a) == before and _engine_values(a) == GSB


# ------------------------------------------------------------------ L1: a step that changes nothing is refused
@pytest.mark.parametrize("raw,steps", [
    ("gold\nsilver\nbronze\nplatinum", (_t_add("platinum"), _t_reorder(["platinum", *GSB], ["platinum"]))),
    ("gold\nbronze", (_t_quarantine("silver"),)),
], ids=["add_of_a_value_the_engine_holds", "quarantine_of_a_value_it_lacks"])
def test_l1_an_option_step_that_would_change_nothing_on_the_engine_is_refused_at_plan_and_at_execute(raw, steps, engine_env,
                                                                                                    monkeypatch):
    a = _engine_site()
    _set_engine_options(a, raw)
    inverse = ((_t_reorder([*GSB, "platinum"], ["platinum"]), _t_quarantine("platinum")) if len(steps) == 2 else None)
    art = _t_art(steps, inverse)
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] == "rejected" and _reasons(plan)[0] == ("blocked", "definition_conflict"), plan
    before = snapshot(a)
    monkeypatch.setattr(a.frappe_backend, "option_refusals", lambda *_a: {})  # the plan's read forced open: execute holds
    out = apply(a, art)
    assert out["ok"] and out["result"]["status"] in ("failed_clean", "compensated"), out
    assert out["result"]["error"]["details"]["reasonCode"] == "definition_conflict", out
    assert snapshot(a) == before and _engine_values(a) == raw.split("\n")


# ------------------------------------------------------------------ L3: plan never approves what apply refuses
@pytest.mark.parametrize("steps,reason", [
    ((_option_add(),), "definition_conflict"),  # an add with no later reorder of its list (prepare would refuse it)
    ((_option_reorder(["government", "individual", "company"]),), "protected_subject"),  # the engine's own select field
], ids=["add_without_reorder", "native_field"])
def test_l3_an_option_step_apply_would_refuse_is_refused_at_plan(steps, reason, engine_env):
    a = make_frappe_adapter(simulated=True, test_hooks=True)
    _at_rev1_with_options(a)
    plan = call(a, "plan", _option_variant(*steps))["result"]
    assert plan["verdict"] == "rejected" and _reasons(plan)[0] == ("blocked", reason), plan


def test_l3_a_missing_field_gives_subject_missing_at_plan(engine_env):
    a = _engine_site()
    other = dict(_t_reorder(["b", "a"]), pointer="/entities/customer/fields/ghost/options",
                 subject={"kind": "field", "id": "ghost", "parents": [{"kind": "entity", "id": "customer"}]})
    plan = call(a, "plan", _t_art([other]))["result"]
    assert plan["verdict"] == "rejected" and _reasons(plan)[0][0] == "blocked", plan
    assert a.frappe_backend.option_refusals("t_alpha", [other]) == {0: "subject_missing"}


def test_l3_a_forward_whose_stored_inverse_could_not_run_is_refused_before_any_write(engine_env):
    """The inverse's reorder misses a value the forward leaves on the engine: its rollback (or a compensation) would be
    refused, so the forward is refused at plan, on its option step."""
    a = _engine_site()
    art = _t_art([_t_add("platinum"), _t_reorder(["platinum", *GSB], ["platinum"])],
                 inverse=[_t_reorder(["gold", "silver", "bronze", "ghost"], ["platinum"]), _t_quarantine("platinum")])
    refused = a.frappe_backend.option_refusals("t_alpha", art["steps"], art["inverse"]["steps"])
    assert refused == {0: "definition_conflict"}
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] == "rejected" and _reasons(plan)[0] == ("blocked", "definition_conflict"), plan
    assert _engine_values(a) == GSB


def test_l3_each_step_is_judged_on_the_list_the_earlier_steps_leave(engine_env):
    a = _engine_site()
    steps = [_t_add("platinum"), _t_reorder(["platinum", *GSB], ["platinum"])]
    assert a.frappe_backend.option_refusals("t_alpha", steps) == {}
    assert a.frappe_backend.option_refusals("t_alpha", [_t_reorder(["platinum", *GSB])]) == {0: "definition_conflict"}


# ------------------------------------------------------------------ derived reorders come in pairs
def _derived_add_variant(inverse_steps):
    art = copy.deepcopy(_option_variant(_option_add(), _option_reorder(["company", "individual", "government", "zz_new"],
                                                                       derived=True)))
    art["inverse"]["steps"] = [dict(s, seq=i) for i, s in enumerate(copy.deepcopy(inverse_steps), 1)]
    art["inverse"]["postConditions"] = []
    return _seal(art)


def _unadd():
    return {**_option_add(), "kind": "option.quarantine", "phase": 15}


@pytest.mark.parametrize("adapter", ["in_memory", "engine"])
def test_a_forward_derived_reorder_with_no_inverse_reorder_at_its_pointer_is_blocked(adapter, engine_env):
    a = ChangeEngineAdapter(test_hooks=True)
    if adapter == "engine":
        a = _engine_site()
        art = _t_art([_t_add("platinum"), _t_reorder(["platinum", *GSB], ["platinum"])], inverse=[_t_quarantine("platinum")])
    else:
        _at_rev1_with_options(a)
        art = _derived_add_variant([_unadd()])
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] == "rejected" and _reasons(plan)[1] == ("blocked", "definition_conflict"), plan
    if adapter == "in_memory":  # with the pair it plans
        paired = _derived_add_variant([_option_reorder(["company", "individual", "government", "zz_new"], derived=True),
                                       _unadd()])
        assert call(a, "plan", paired)["result"]["verdict"] != "rejected"


@pytest.mark.parametrize("kind", ["option.reorder", "field.reorder"])
def test_on_the_engine_a_forward_reorder_without_derived_from_also_needs_an_inverse_reorder_at_its_pointer(kind,
                                                                                                         engine_env):
    """The compiler turns a reorder op into a reorder step in both directions, so a forward reorder, derived or not,
    has a partner at its pointer in the inverse; on the engine one without it is blocked, with it it plans."""
    a = _engine_site()
    if kind == "option.reorder":
        fwd, back, other = _t_reorder(["bronze", "silver", "gold"]), _t_reorder(GSB), _t_quarantine("bronze")
    else:
        fields = {"pointer": "/entities/customer/fields", "kind": kind,
                  "subject": {"kind": "entity", "id": "customer", "parents": []}, "impact": "data_shape"}
        fwd = dict(_t_reorder(["tier"]), **fields)
        back, other = dict(fwd), _t_quarantine("bronze")
    lone, paired = _t_art([fwd], inverse=[other]), _t_art([fwd], inverse=[back])
    assert a._unpaired_reorders(lone) == {0}
    assert a._unpaired_reorders(paired) == set()
    if kind == "option.reorder":
        plan = call(a, "plan", lone)["result"]
        assert plan["verdict"] == "rejected" and _reasons(plan) == [("blocked", "definition_conflict")], plan
        assert call(a, "plan", paired)["result"]["verdict"] != "rejected"


def test_on_the_engine_a_field_reorder_after_its_type_is_added_also_needs_an_inverse_reorder(engine_env):
    """No exception for a type the same forward adds: the undo pairs by pointer, so the reorder needs its partner."""
    a = _engine_site()
    add = {"seq": 1, "phase": 4, "kind": "entity.add", "pointer": "/entities/widget", "params": {"definition": {}}}
    reorder = dict(_t_reorder(["b", "a"]), seq=2, kind="field.reorder", pointer="/entities/widget/fields")
    art = {"steps": [add, reorder], "inverse": {"steps": [dict(add, kind="entity.quarantine", phase=16)]}}
    assert a._unpaired_reorders(art) == {1}
    art["inverse"]["steps"].insert(0, dict(reorder, params={"order": ["a", "b"], "previousOrder": ["b", "a"]}))
    assert a._unpaired_reorders(art) == set()


@pytest.mark.parametrize("schema", ["with_validator", "without_validator"])
def test_on_the_engine_a_forward_reorder_with_a_base_needs_a_stored_inverse_to_pair_with(schema, engine_env, monkeypatch):
    """A change from a base carries its inverse (compiled-artifact allOf); without one a reorder has no partner either.
    With the schema validator the artifact is `invalid_request`; without it the pairing check blocks the reorder. An
    initial build (no base) is not judged here."""
    from change_engine.tests.test_bpl_033_order_undo import _move
    from change_engine.tests.test_bpl_033_slice5b_field_order import V1, _site
    if schema == "without_validator":
        monkeypatch.setattr(cs, "_validator_for", lambda _ref: None)
    a = _site()
    art = copy.deepcopy(_move(V1, ["customer_name", "phone", "vat_number", "credit_limit"], 1))
    art["inverse"] = None
    r = call(a, "plan", _seal(art))
    if schema == "with_validator":
        assert not r["ok"] and r["error"]["code"] == "invalid_request", r
    else:
        assert _reasons(r["result"]) == [("blocked", "definition_conflict")], r
    assert a._unpaired_reorders(art) == {0}
    art["blueprint"]["base"] = None
    assert a._unpaired_reorders(art) == set()


@pytest.mark.parametrize("derived", [True, False], ids=["derived", "not_derived"])
def test_on_the_engine_an_inverse_option_reorder_with_no_forward_reorder_is_blocked(derived, engine_env, monkeypatch):
    """The compensation runs only the inverse steps paired with a forward step, so it never runs this reorder: the
    restored option stays last on the engine while the record puts it back in place and answers `compensated`
    (shown here with the check forced open). The check refuses that forward at plan, whether or not the inverse
    reorder carries `derivedFrom`."""
    converse = ([_t_quarantine("silver")], [_t_add("silver"), _t_reorder(GSB, ["silver"] if derived else ())])
    a = _engine_site()
    plan = call(a, "plan", _t_art(*converse))["result"]
    assert _reasons(plan) == [("blocked", "definition_conflict")], plan
    # what it prevents
    b = _engine_site()
    monkeypatch.setattr(ChangeEngineAdapter, "_unpaired_reorders", lambda _self, _art: set())
    b.fault("reconcile")
    art = _t_art(*converse)
    art = copy.deepcopy(art)
    art["postConditions"] = [{"id": "pc_001", "check": "order_equals", "pointer": _TIER, "expected": ["gold", "bronze"]}]
    out = apply(b, _seal(art))
    assert out["ok"] and out["result"]["status"] == "compensated", out
    assert _tier_values(b) == GSB and _engine_values(b) == ["gold", "bronze", "silver"]  # the engine is out of place
    # the in-memory adapter restores in place itself: not refused there
    c = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(c)
    removal = {**_option_add(), "kind": "option.quarantine", "phase": 15, "pointer": "/entities/customer/fields/customer_type/options/company",
               "subject": {**_option_add()["subject"], "id": "company"}}
    readd = {**_option_add(), "pointer": removal["pointer"], "subject": removal["subject"],
             "params": {"definition": {"value": "company", "labels": {"ar": "c", "en": "c"}}}}
    reorder = dict(_option_reorder(["company", "individual", "government"], derived=True), derivedFrom=[removal["pointer"]])
    art = copy.deepcopy(_option_variant(removal))
    art["inverse"]["steps"] = [dict(readd, seq=1), dict(reorder, seq=2)]
    art["inverse"]["postConditions"] = []
    assert call(c, "plan", _seal(art))["result"]["verdict"] != "rejected"


def test_an_inverse_derived_field_reorder_alone_is_not_refused_by_the_pairing_check(engine_env):
    """Only the option case is shown to misplace a restore on the engine (BPL-033's #1055 L2 shape stays allowed)."""
    a = _engine_site()
    art = _t_art([_t_reorder(["bronze", "silver", "gold"])],
                 inverse=[_t_reorder(GSB), dict(_t_reorder(["a"]), kind="field.reorder", pointer="/entities/customer/fields",
                                                derivedFrom=["/entities/customer/fields/x"])])
    assert a._unpaired_reorders(art) == set()


def test_a_field_reorder_that_names_a_key_the_blueprint_does_not_hold_is_a_definition_conflict(engine_env):
    """Contract 9.4 item 6: `order` must list exactly the active keys, else `definition_conflict` (the engine's own
    `subject_missing` for a field it does not hold stays the answer for a Blueprint field, BPL-033 #985 item 15)."""
    from change_engine.tests.test_bpl_033_order_undo import _move
    from change_engine.tests.test_bpl_033_slice5b_field_order import V1, _site
    a = _site()
    plan = call(a, "plan", _move(V1, ["customer_name", "phone", "vat_number", "ghost"], 1))["result"]
    assert _reasons(plan) == [("blocked", "definition_conflict")], plan


# ------------------------------------------------------------------ an embedded inverse has its forward's schema
@pytest.mark.parametrize("schema", ["with_validator", "without_validator"])
@pytest.mark.parametrize("op", ["plan", "preview", "apply", "rollback"])
def test_an_inverse_whose_artifact_schema_differs_is_invalid_request_with_no_effect(op, schema, engine_env, monkeypatch):
    if schema == "without_validator":
        monkeypatch.setattr(cs, "_validator_for", lambda _ref: None)
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a, site_class="sandbox", initial=bound_initial())
    art = copy.deepcopy(bound())
    art["inverse"]["artifactSchema"] = "0.1.0"
    before, events = snapshot(a), len(a.events())
    r = call(a, op, _seal(art))
    assert not r["ok"] and r["error"]["code"] == "invalid_request", r
    assert "/input/" + ("forwardArtifact" if op == "rollback" else "artifact") + "/inverse/artifactSchema" in r["error"]["details"]["fields"]
    assert snapshot(a) == before and len(a.events()) == events


@pytest.mark.parametrize("version,shape", [("0.3.0", "0.1.0"), ("0.1.2", "0.3.0")])
def test_on_the_engine_adapter_contract_and_artifact_minors_must_match(version, shape, engine_env):
    """4.3 (ADP-C-072, ADP-C-074) on the engine adapter too: mixed minors are refused before anything else, no effect."""
    a = _engine_site()
    art = copy.deepcopy(bound())
    if shape == "0.1.0":
        art = pre_binding()
    before = snapshot(a)
    r = a.call("plan", ctx(version=version), {"artifact": art})
    assert not r["ok"] and r["error"]["code"] == "unsupported_contract_version", r
    assert snapshot(a) == before
