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
- Contract 9.4 items 1 and 2: steps out of the contract's phase order are refused.
- An embedded inverse has its forward's `artifactSchema`, with and without the schema validator.
"""
from __future__ import annotations

import copy
import itertools

import pytest

from change_engine.adapter import contracts_support as cs
from change_engine.adapter import frappe_backend as engine_backend
from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.adapter.harness import make_frappe_adapter
from change_engine.tests.erp_046_harness import DurableStandIn
from change_engine.tests.test_bpl_012_engine_adapter import _seal
from change_engine.tests.test_bpl_050_value_keys import (
    _FIELD, _TIER, _backend, _engine_site, _engine_values, _t_add, _t_art, _t_quarantine, _t_reorder, _tier_values,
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


def test_on_a_production_site_an_older_single_removal_is_still_refused_at_plan(engine_env, monkeypatch):
    """Forward quarantine, inverse add with no reorder (the compiler before ADR-0196)."""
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


# ------------------------------------------------------------------ every order of the steps keeps the phase order
def _order_steps(kinds, base, target, adds, removes):
    """The option steps in the order `kinds` names (`add`, `reorder`, `quarantine`): every add of `adds`, one reorder,
    every quarantine of `removes`; the reorder lists the keys active where it stands, `target` order first."""
    active, steps = list(base), []
    for kind in kinds:
        if kind == "add":
            for v in adds:
                steps.append(_t_add(v))
                active.append(v)
        elif kind == "quarantine":
            for v in removes:
                steps.append(_t_quarantine(v))
                active.remove(v)
        else:
            order = [k for k in target if k in active] + [k for k in active if k not in target]
            steps.append(dict(_t_reorder(order), params={"order": order, "previousOrder": list(active)}))
    return steps


_COMPILED = ("add", "reorder", "quarantine")
_ORDERS = sorted(set(itertools.permutations(_COMPILED)))
_CHANGES = {  # base GSB: (adds, removes, target)
    "add_and_remove": (["platinum"], ["silver"], ["platinum", "gold", "bronze"]),
    "remove_two": ([], ["silver", "bronze"], ["gold"]),  # its reorder names the list as it stands
    "remove_last_two": ([], ["bronze", "silver"], ["gold"]),
    "remove_one": ([], ["silver"], ["gold", "bronze"]),
}


def _option_order_case(change, fwd_kinds, inv_kinds):
    adds, removes, target = _CHANGES[change]
    fwd = _order_steps(fwd_kinds, GSB, target, adds, removes)
    inv = _order_steps(inv_kinds, target, GSB, removes, adds)
    art = copy.deepcopy(_t_art(fwd, inverse=inv))
    art["postConditions"] = [{"id": "pc_001", "check": "exists", "pointer": _TIER}]
    return _seal(art), len(fwd), len(inv)


def _every_order(case, site, orders_ok, fwd_kinds, held=lambda _a: None):
    """For each inverse order: plan once; a planned artifact runs with a fault at every step and after the last one, and
    a rollback with a fault at every step; `orders_ok(site, held(site) before the run)` must hold after each faulted run
    that does not stop for a person. Returns the end of each run."""
    ends = []
    for inv_kinds in _ORDERS:
        art, n_fwd, n_inv = case(fwd_kinds, inv_kinds)
        if call(site(), "plan", art)["result"]["verdict"] == "rejected":
            ends.append((inv_kinds, "refused"))
            continue
        for fault in [*range(1, n_fwd + 1), "reconcile", None]:
            a = site()
            before = held(a)
            if fault is not None:
                a.fault("execute", step_seq=fault) if fault != "reconcile" else a.fault("reconcile")
            out = apply(a, art)["result"]
            ends.append((inv_kinds, out["status"]))
            if out["status"] not in ("recovery_required", "applied"):
                assert orders_ok(a, before), (inv_kinds, fault, out["status"])
            if fault is not None or out["status"] != "applied":
                continue
            for back_fault in range(1, n_inv + 1):
                b = site()
                assert apply(b, art)["result"]["status"] == "applied"
                before = held(b)
                b.fault("execute", step_seq=back_fault)
                out = call(b, "rollback", art)["result"]
                ends.append((inv_kinds, "rollback_" + out["status"]))
                if out["status"] != "recovery_required":
                    assert orders_ok(b, before), (inv_kinds, "rollback", back_fault, out["status"])
    if fwd_kinds == _COMPILED:  # not vacuous: the compiler's order runs and compensates
        assert (_COMPILED, "compensated") in ends, ends
    return ends


@pytest.mark.parametrize("change", sorted(_CHANGES))
@pytest.mark.parametrize("fwd_kinds", _ORDERS, ids="-".join)
def test_option_steps_in_any_order_keep_the_contracts_phase_order_or_are_refused(change, fwd_kinds, engine_env):
    """Steps out of the contract's phase order are refused (option steps, each order, forward and inverse)."""
    def same(a, _before):
        return _tier_values(a) == _engine_values(a)

    _every_order(lambda f, i: _option_order_case(change, f, i), _engine_site, same, fwd_kinds)


def _field_order_case(fwd_kinds, inv_kinds):
    """Customer fields (rev 1 order `V1`): add `zone`, remove `phone`, target order with `zone` second; each reorder lists
    the fields active where it stands, `target` order first."""
    from change_engine.tests.test_bpl_033_slice5b_field_order import V1, _add, _quarantine, _reorder

    def build(kinds, base, target, adds, removes):
        active, steps = list(base), []
        for kind in kinds:
            if kind == "add":
                steps += [_add(v) for v in adds]
                active += adds
            elif kind == "quarantine":
                steps += [_quarantine(v) for v in removes]
                active = [k for k in active if k not in removes]
            else:
                order = [k for k in target if k in active] + [k for k in active if k not in target]
                steps.append(_reorder(order, active, (adds or removes)[0]))
        return [dict(step, seq=i) for i, step in enumerate(steps, 1)]

    target = ["customer_name", "zone", "vat_number", "credit_limit"]
    art = copy.deepcopy(bound())
    art["blueprint"]["target"] = {"hash": "sha256:" + "2" * 64, "revision": 2}
    art["inverse"]["blueprint"].update(base=art["blueprint"]["target"], target=art["blueprint"]["base"])
    art["steps"], art["inverse"]["steps"] = build(fwd_kinds, V1, target, ["zone"], ["phone"]), \
        build(inv_kinds, target, V1, ["phone"], ["zone"])
    art["postConditions"] = [{"id": "pc_001", "check": "exists", "pointer": "/entities/customer/fields"}]
    art["inverse"]["postConditions"] = []
    return _seal(art), len(art["steps"]), len(art["inverse"]["steps"])


def _field_orders(a):
    """(the record's Customer field order, the engine's), each over the Blueprint fields of this case; on the engine
    those it shows (a removed field stays there, hidden)."""
    from change_engine.tests.test_bpl_033_slice5b_field_order import _engine, _engine_name
    keys = ["customer_name", "vat_number", "phone", "credit_limit", "zone"]
    export = a.call("export_config", ctx(), {})["result"]["export"]["sections"]
    customer = next(e for e in export["entities"] if e["id"] == "customer")
    record = [f["id"] for f in customer["fields"] if f["id"] in keys]
    by_name = {_engine_name(k): k for k in keys}
    names, _, hidden = _engine(a)
    return record, [by_name[n] for n in names if n in by_name and n not in hidden]


@pytest.mark.parametrize("fwd_kinds", _ORDERS, ids="-".join)
def test_field_steps_in_any_order_keep_the_contracts_phase_order_or_are_refused(fwd_kinds, engine_env):
    """Steps out of the contract's phase order are refused (field steps of one type, each order, forward and inverse)."""
    from change_engine.tests.test_bpl_033_slice5b_field_order import _site

    def back(a, before):
        # a new site's engine may list its fields in another order than the record until a first reorder places them
        record, engine = _field_orders(a)
        return record == before[0] and engine in (record, before[1])

    _every_order(_field_order_case, _site, back, fwd_kinds, held=_field_orders)


# ------------------------------------------------------------------ the contract's phase order (9.4 items 1, 2 and 6)
def _phase_cases():
    q = _t_quarantine("silver")
    add, back = _t_add("silver"), _t_reorder(GSB)
    late = dict(_t_reorder(["gold", "bronze"]), params={"order": ["gold", "bronze"], "previousOrder": ["gold", "bronze"]})
    return {
        "forward_out_of_order": ([q, late], [add, back]),
        "inverse_out_of_order": (_order_steps(_COMPILED, GSB, ["platinum", "gold", "bronze"], ["platinum"], ["silver"]),
                                 _order_steps(("add", "quarantine", "reorder"), ["platinum", "gold", "bronze"], GSB,
                                              ["silver"], ["platinum"])),
        "false_phase_number": ([dict(q, phase=6), late], [add, back]),
    }


@pytest.mark.parametrize("schema", ["with_validator", "without_validator"])
@pytest.mark.parametrize("case", sorted(_phase_cases()))
def test_steps_out_of_the_contracts_phase_order_are_refused(case, schema, engine_env, monkeypatch):
    if schema == "without_validator":
        monkeypatch.setattr(cs, "_validator_for", lambda _ref: None)
    a = _engine_site()
    fwd, inv = _phase_cases()[case]
    before = (_tier_values(a), _engine_values(a))
    r = call(a, "plan", _t_art(fwd, inverse=inv))
    if not r["ok"]:  # the schema validator knows each kind's phase number
        assert case == "false_phase_number" and schema == "with_validator" and r["error"]["code"] == "invalid_request", r
    else:
        assert r["result"]["verdict"] == "rejected", r
        assert ("blocked", "definition_conflict") in _reasons(r["result"]), r
    assert (_tier_values(a), _engine_values(a)) == before


@pytest.mark.parametrize("schema", ["with_validator", "without_validator"])
def test_steps_whose_seq_is_not_their_place_are_refused(schema, engine_env, monkeypatch):
    if schema == "without_validator":
        monkeypatch.setattr(cs, "_validator_for", lambda _ref: None)
    a = _engine_site()
    fwd = [dict(_t_reorder(["gold", "bronze"]), params={"order": ["gold", "bronze", "silver"], "previousOrder": GSB}),
           _t_quarantine("silver")]
    art = copy.deepcopy(_t_art(fwd, inverse=[_t_add("silver"), _t_reorder(GSB)]))
    art["steps"][0]["seq"], art["steps"][1]["seq"] = 2, 1
    r = call(a, "plan", _seal(art))
    assert (not r["ok"] and r["error"]["code"] == "invalid_request") or r["result"]["verdict"] == "rejected", r


def test_steps_in_the_contracts_phase_order_still_plan(engine_env):
    a = _engine_site()
    fwd = [dict(_t_reorder(["gold", "bronze"]), params={"order": ["gold", "bronze", "silver"], "previousOrder": GSB}),
           _t_quarantine("silver")]
    assert call(a, "plan", _t_art(fwd, inverse=[_t_add("silver"), _t_reorder(GSB)]))["result"]["verdict"] != "rejected"


def test_the_adapter_s_phase_table_is_the_contract_s_for_every_artifact_schema_it_takes():
    import json
    import pathlib

    from change_engine.adapter.engine import ARTIFACT_SCHEMA_VERSIONS, STEP_PHASES_V1
    root = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "contracts").is_dir())
    schema = json.loads((root / "contracts" / "compiled-artifact.schema.json").read_text(encoding="utf-8"))
    table = {}
    for rule in schema["$defs"]["phasesV1"]["allOf"]:
        kind, phase = rule["if"]["properties"]["kind"], rule["then"]["properties"]["phase"]["const"]
        table.update({k: phase for k in ([kind["const"]] if "const" in kind else kind["enum"])})
    assert STEP_PHASES_V1 == table
    assert set(ARTIFACT_SCHEMA_VERSIONS) <= {"0.1.0", "0.2.0", "0.3.0"}  # the schemas phasesV1 applies to


# ------------------------------------------------------------------ the hand-set choice order: a witness of our last write
def _hand_options(a, values):
    """A person sets the select field's options by hand on the engine (their own property setter, not ours)."""
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.make_property_setter({"doctype": "Customer", "doctype_or_field": "DocField", "fieldname": "custom_tier",
                                "property": "options", "value": "\n".join(values), "property_type": "Text"},
                               is_system_generated=0)
        f.db.commit()


def _reorder_change(order, previous):
    return _t_art([dict(_t_reorder(order), params={"order": list(order), "previousOrder": list(previous)})],
                  inverse=[dict(_t_reorder(previous), params={"order": list(previous), "previousOrder": list(order)})])


def _next(a, art):
    """`art` moved to start at the site's applied revision."""
    art = copy.deepcopy(art)
    base = copy.deepcopy(a.call("site_status", ctx(), {})["result"]["applied"]["revision"])
    art["blueprint"]["base"], art["blueprint"]["target"] = base, {**base, "revision": base["revision"] + 1}
    art["inverse"]["blueprint"] = {**art["inverse"]["blueprint"], "base": art["blueprint"]["target"], "target": base}
    return _seal(art)


def _stamps(a):
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        return a.frappe_backend._option_last(f, "t_alpha", "Customer", "custom_tier")[:2]


BSG = ["bronze", "silver", "gold"]


def test_each_options_write_of_ours_is_stamped_with_its_place(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    assert _stamps(a) == (None, 1)
    art = _reorder_change(BSG, GSB)
    assert apply(a, art)["result"]["status"] == "applied"
    assert _stamps(a) == ("\n".join(BSG), 2)
    assert call(a, "rollback", art)["result"]["status"] == "applied"
    assert _stamps(a) == ("\n".join(GSB), 3) and _engine_values(a) == GSB
    assert apply(a, art)["result"]["status"] == "applied" and _stamps(a) == ("\n".join(BSG), 4)


def test_an_order_a_person_set_after_our_write_is_never_written_over(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    _hand_options(a, ["silver", "bronze", "gold"])
    before = snapshot(a)
    plan = call(a, "plan", _next(a, _reorder_change(GSB, BSG)))["result"]
    assert plan["verdict"] == "rejected" and _reasons(plan)[0] == ("blocked", "definition_conflict"), plan
    assert snapshot(a) == before and _engine_values(a) == ["silver", "bronze", "gold"]


def test_an_order_a_person_set_between_plan_and_apply_stops_the_apply_with_nothing_written(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    art = _next(a, _reorder_change(GSB, BSG))
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] != "rejected", plan
    _hand_options(a, ["silver", "bronze", "gold"])
    out = call(a, "apply", art, token=plan["planToken"])
    assert out["ok"] and out["result"]["status"] in ("rejected", "failed_clean"), out
    assert _engine_values(a) == ["silver", "bronze", "gold"] and _tier_values(a) == BSG


def test_an_order_a_person_set_between_apply_and_rollback_refuses_the_rollback(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    art = _reorder_change(BSG, GSB)
    assert apply(a, art)["result"]["status"] == "applied"
    _hand_options(a, ["silver", "bronze", "gold"])
    before = snapshot(a)
    back = call(a, "rollback", art)["result"]
    assert back["status"] == "rejected", back
    assert snapshot(a) == before and _engine_values(a) == ["silver", "bronze", "gold"]


def test_an_older_site_with_no_stamp_is_not_blocked(engine_env, monkeypatch):
    """A list set by hand before any stamped write of ours is not judged (no witness): the first write is ours."""
    a = _production_site(monkeypatch)
    _hand_options(a, ["silver", "gold", "bronze"])
    art = _reorder_change(BSG, ["silver", "gold", "bronze"])
    assert apply(a, art)["result"]["status"] == "applied"
    assert _engine_values(a) == BSG and _stamps(a) == ("\n".join(BSG), 2)


def test_two_option_steps_in_one_change_each_stamp_and_chain(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    art = _t_art([_t_add("platinum"), _t_reorder(["platinum", *GSB], ["platinum"])],
                 inverse=[_t_reorder([*GSB, "platinum"], ["platinum"]), _t_quarantine("platinum")])
    assert apply(a, art)["result"]["status"] == "applied"
    assert _engine_values(a) == ["platinum", *GSB] and _stamps(a) == ("\n".join(["platinum", *GSB]), 3)
    assert call(a, "rollback", art)["result"]["status"] == "applied"
    assert _engine_values(a) == GSB


@pytest.mark.parametrize("own_row", [False, True], ids=["setter", "own_row"])
@pytest.mark.parametrize("at", [1, 2, 3, 4, 5], ids=["the_step_s_first_read", "the_step_s_second_read", "before_the_write",
                                                  "under_the_locks", "locking_read_before_the_write"])
def test_a_person_s_save_at_each_later_read_of_the_write_stops_it_with_nothing_of_ours_written(at, own_row, engine_env,
                                                                                               monkeypatch):
    """The options write reads the engine again before the write, under the writer's locks and as a locking read just
    before it writes; a person's save that lands at any of them stops the write, and their list stays."""
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    art = _next(a, _reorder_change(GSB, BSG))
    plan = call(a, "plan", art)["result"]
    real, reads = engine_backend.read_option_rows, []

    def read(f, doctype, fieldname, for_update=False):
        reads.append(for_update)
        if len(reads) == at:  # fix round 1: or in the field's own row, as the engine's form saves it
            _set_engine_options(a, "\n".join(SBG)) if own_row else _hand_options(a, SBG)
        return real(f, doctype, fieldname, for_update)

    monkeypatch.setattr(engine_backend, "read_option_rows", read)
    out = call(a, "apply", art, token=plan["planToken"])
    assert out["ok"] and out["result"]["status"] in ("rejected", "failed_clean", "compensated"), out
    monkeypatch.setattr(engine_backend, "read_option_rows", real)
    assert _rows_now(a) == (("\n".join(BSG), "\n".join(SBG)) if own_row else ("\n".join(SBG), "\n".join(GSB)))
    assert _tier_values(a) == BSG
    assert reads[:at] == [False, False, False, False, True][:at]  # the save landed at that read, and the write stopped there


# ------------------------------------------------------------------ fix round 1: the field's own row, and the stamp's field
SBG = ["silver", "bronze", "gold"]


def _audit_rows(a):
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        return f.current_site_db().rows["tabChange Engine Audit"]


def _our_options_rows(a):
    """The stored `APPLIED` options writes of ours on the field: (row, its outcome)."""
    out = []
    for row in _audit_rows(a).values():
        outcome = engine_backend.json.loads(row["outcome_json"]) if isinstance(row.get("outcome_json"), str) else None
        if (str(row.get("deployment_id")).startswith("dep_ps_") and row.get("status") == "APPLIED"
                and isinstance(outcome, dict) and outcome.get("property_name") == "options"):
            out.append((row, outcome))
    return out


def _restamp(a, **keys):
    """Rewrite the stored outcome of each options write of ours (None removes the key)."""
    for row, outcome in _our_options_rows(a):
        for k, v in keys.items():
            outcome.pop(k, None) if v is None else outcome.__setitem__(k, v)
        row["outcome_json"] = engine_backend.json.dumps(outcome)


def _rows_now(a):
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        return engine_backend.read_option_rows(f, "Customer", "custom_tier")


def _touched(a):
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = engine_backend.read_option_rows(f, "Customer", "custom_tier")
        return a.frappe_backend._options_touched(f, "t_alpha", "Customer", "custom_tier", rows)[0]


def test_an_order_a_person_saved_in_the_field_s_own_row_after_our_first_write_is_never_written_over(engine_env, monkeypatch):
    """The engine's own form saves a custom field's options in the field's own row; our setter hides them there. After
    our first stamped write that row is judged too: plan, apply and rollback refuse with nothing written."""
    a = _production_site(monkeypatch)
    art = _reorder_change(BSG, GSB)
    assert apply(a, art)["result"]["status"] == "applied"
    nxt = _next(a, _reorder_change(GSB, BSG))
    token = call(a, "plan", nxt)["result"]["planToken"]
    _set_engine_options(a, "\n".join(SBG))
    before = snapshot(a)
    plan = call(a, "plan", nxt)["result"]
    assert plan["verdict"] == "rejected" and _reasons(plan)[0] == ("blocked", "definition_conflict"), plan
    out = call(a, "apply", nxt, token=token)
    assert out["ok"] and out["result"]["status"] in ("rejected", "failed_clean"), out
    back = call(a, "rollback", art)["result"]
    assert back["status"] == "rejected", back
    assert snapshot(a) == before and _rows_now(a) == ("\n".join(BSG), "\n".join(SBG))


def test_a_form_save_that_copies_the_options_shown_into_the_own_row_is_not_refused(engine_env, monkeypatch):
    """Any save of the engine's form writes the options it shows (ours) into the own row, even when only a label
    changed: a value one of our writes wrote is no change by a person."""
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    _set_engine_options(a, "\n".join(BSG))
    assert not _touched(a)
    assert apply(a, _next(a, _reorder_change(GSB, BSG)))["result"]["status"] == "applied"
    assert apply(a, _next(a, _reorder_change(SBG, GSB)))["result"]["status"] == "applied"
    assert _engine_values(a) == SBG and _stamps(a) == ("\n".join(SBG), 4)


def test_an_order_in_the_own_row_before_our_first_stamped_write_is_not_judged(engine_env, monkeypatch):
    """The limit: the options a field was created with are not stored, so before our first stamped write an order a
    person saved in the own row is taken as the list (as on an older site); our write then shows the Blueprint's."""
    a = _production_site(monkeypatch)
    _set_engine_options(a, "\n".join(SBG))
    assert apply(a, _reorder_change(BSG, SBG))["result"]["status"] == "applied"
    assert _rows_now(a) == ("\n".join(BSG), "\n".join(SBG)) and _stamps(a) == ("\n".join(BSG), 2)
    assert apply(a, _next(a, _reorder_change(GSB, BSG)))["result"]["status"] == "applied"  # its own row was found


def test_an_older_site_whose_writes_have_no_place_is_not_blocked_by_the_own_row(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    _restamp(a, optionSeq=None, optionOwn=None, fieldCreation=None)  # as written before the witness
    _set_engine_options(a, "\n".join(BSG))  # a form save copied our older value into the own row
    assert _stamps(a) == (None, 1) and not _touched(a)
    assert apply(a, _next(a, _reorder_change(GSB, BSG)))["result"]["status"] == "applied"
    assert apply(a, _next(a, _reorder_change(SBG, GSB)))["result"]["status"] == "applied"
    assert _stamps(a) == ("\n".join(SBG), 3)


def test_a_stamp_of_a_field_deleted_and_added_again_is_no_witness(engine_env, monkeypatch):
    """L3 of the first read: the field was deleted (the engine then drops its setters) and added again through the
    adapter with the options in another order; the old stamp stores the old field's `creation`, so it is ignored."""
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    new = "2031-01-02 03:04:05.000006"
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        db = f.current_site_db()
        cf = next(r for r in db.rows["tabCustom Field"].values() if r.get("fieldname") == "custom_tier")
        cf["creation"], cf["options"] = new, "\n".join(SBG)
        for k in [k for k, r in db.rows["tabProperty Setter"].items()
                  if r.get("field_name") == "custom_tier" and r.get("property") == "options"]:
            del db.rows["tabProperty Setter"][k]
        for row in db.rows["tabChange Engine Audit"].values():  # the new field.add stores the new creation
            if (str(row.get("deployment_id")).startswith("dep_cf_") and row.get("fieldname") == "custom_tier"
                    and isinstance(row.get("outcome_json"), str)):
                out = engine_backend.json.loads(row["outcome_json"])
                row["outcome_json"] = engine_backend.json.dumps({**out, "fieldCreation": new})
    assert _stamps(a) == (None, 1) and not _touched(a)
    plan = call(a, "plan", _next(a, _reorder_change(GSB, BSG)))["result"]
    assert plan["verdict"] != "rejected", plan


def test_a_stored_outcome_that_is_not_an_object_is_skipped(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    row, _ = _our_options_rows(a)[0]
    for i, text in enumerate(["[1]", "7", "\"options\"", "null"]):
        _audit_rows(a)[f"dep_ps_odd{i}"] = {**row, "name": f"dep_ps_odd{i}", "deployment_id": f"dep_ps_odd{i}",
                                             "outcome_json": text}
    assert _stamps(a) == ("\n".join(BSG), 2)


def test_a_crash_between_the_options_write_and_its_stamp_holds_and_the_next_write_waits_for_the_stamped_list(
        engine_env, monkeypatch):
    """The write is done but its `APPLIED` row (with the stamp) is not: the run is held for recovery. Until a person puts
    the options shown back to the last stamped list, the next options write refuses (`definition_conflict`)."""
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    real = engine_backend._FieldDeploymentAdapter.persist_final_outcome_and_audit

    def crash(self, deployment_id, record):
        outcome = record.get("outcome") or {}
        if str(deployment_id).startswith("dep_ps_") and outcome.get("status") == "APPLIED":
            raise RuntimeError("the process stopped")
        return real(self, deployment_id, record)

    monkeypatch.setattr(engine_backend._FieldDeploymentAdapter, "persist_final_outcome_and_audit", crash)
    out = apply(a, _next(a, _reorder_change(GSB, BSG)))
    monkeypatch.setattr(engine_backend._FieldDeploymentAdapter, "persist_final_outcome_and_audit", real)
    assert out["result"]["status"] != "applied", out
    assert _engine_values(a) == GSB and _stamps(a) == ("\n".join(BSG), 2)  # written, not stamped
    assert _touched(a)  # the next options write refuses
    _hand_options(a, BSG)  # a person puts the last stamped list back (run book)
    assert not _touched(a)


def _direct_options_write(a, value, monkeypatch):
    """An options write through `_apply_property_setter` (as `field.set_property /options` with an `after` does, with no
    option step read before it); the calls of the guarded writer are counted."""
    calls = []
    real = engine_backend.execute_property_setter_deployment
    monkeypatch.setattr(engine_backend, "execute_property_setter_deployment",
                        lambda **kw: calls.append(kw) or real(**kw))
    backend = a.frappe_backend
    with backend._site_session("t_alpha") as (f, _):
        dep = backend._deployment_adapter(f)
        try:
            backend._apply_property_setter(dep, "t_alpha", "Customer", "custom_tier", "options", "\n".join(value), "Text")
            return None, calls
        except engine_backend.FrappeBackendError as exc:
            return (exc.details or {}).get("reasonCode", exc.code), calls


def test_a_hand_set_list_refuses_the_write_before_the_guarded_writer_is_called(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    _hand_options(a, SBG)
    code, calls = _direct_options_write(a, GSB, monkeypatch)
    assert code == "definition_conflict" and calls == [] and _engine_values(a) == SBG


def test_a_stamp_that_lands_between_the_first_read_and_the_locks_stops_the_write(engine_env, monkeypatch):
    """The options shown stay as they were read; another write of ours took a place meanwhile: the check under the
    writer's locks sees the new witness and refuses, nothing written."""
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    row, outcome = _our_options_rows(a)[0]
    real, reads = engine_backend.read_option_rows, []

    def read(f, doctype, fieldname, for_update=False):
        reads.append(for_update)
        if len(reads) == 2:  # the check under the locks
            _audit_rows(a)["dep_ps_later"] = {**row, "name": "dep_ps_later", "deployment_id": "dep_ps_later",
                                              "outcome_json": engine_backend.json.dumps(
                                                  {**outcome, "value": "\n".join(SBG), "optionSeq": 2})}
        return real(f, doctype, fieldname, for_update)

    monkeypatch.setattr(engine_backend, "read_option_rows", read)
    code, calls = _direct_options_write(a, GSB, monkeypatch)
    monkeypatch.setattr(engine_backend, "read_option_rows", real)
    assert code == "definition_conflict" and len(calls) == 1 and reads == [False, False]
    assert _rows_now(a)[0] == "\n".join(BSG)


def test_a_stamp_with_no_place_above_zero_is_no_witness(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    assert apply(a, _reorder_change(BSG, GSB))["result"]["status"] == "applied"
    for place in (0, -1):
        _restamp(a, optionSeq=place)
        assert _stamps(a) == (None, 1)


def test_an_own_row_order_that_only_an_earlier_write_of_ours_held_is_still_a_person_s(engine_env, monkeypatch):
    """Only the last stamp counts: its value and the own row it found. After BSG and then GSB, a person who saves BSG in
    the own row is refused at plan, apply and rollback, although an earlier write of ours once wrote BSG."""
    a = _production_site(monkeypatch)
    first = _reorder_change(BSG, GSB)
    assert apply(a, first)["result"]["status"] == "applied"
    back = _next(a, _reorder_change(GSB, BSG))
    assert apply(a, back)["result"]["status"] == "applied"
    nxt = _next(a, _reorder_change(SBG, GSB))
    token = call(a, "plan", nxt)["result"]["planToken"]
    _set_engine_options(a, "\n".join(BSG))
    before = snapshot(a)
    plan = call(a, "plan", nxt)["result"]
    assert plan["verdict"] == "rejected" and _reasons(plan)[0] == ("blocked", "definition_conflict"), plan
    out = call(a, "apply", nxt, token=token)
    assert out["ok"] and out["result"]["status"] in ("rejected", "failed_clean"), out
    assert call(a, "rollback", back)["result"]["status"] == "rejected"
    assert snapshot(a) == before and _rows_now(a) == ("\n".join(GSB), "\n".join(BSG))
