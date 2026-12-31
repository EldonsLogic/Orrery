"""BPL-050, the rest of the row (offline: the engine backend on the simulated runtime; the in-memory adapter where named).

- On a production adapter over the engine, a new field on a type the site's record already holds comes with the reorder
  of that type's fields (the compiler derives one for every add since schema 0.2.0); without it the change never plans
  or applies. With it, the engine holds the record's field order after the apply. A restore of a removed field, a field
  of a type the same change adds, and pre-binding artifacts are not judged by this rule; neither is an adapter that is
  not production.
- The phase order (contract 9.4 items 1 and 2): a step whose `phase` number is not its kind's is refused even when the
  numbers still rise; the stored inverse decides too whether an artifact has an order step.
"""
from __future__ import annotations

import copy

import pytest

from change_engine.adapter import frappe_backend as engine_backend
from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.tests.test_bpl_012_engine_adapter import _seal
from change_engine.tests.test_bpl_050_options_production import GSB, _production_site, _reasons
from change_engine.tests.test_bpl_050_value_keys import _engine_site, _t_add, _t_art, _t_quarantine, _t_reorder
from change_engine.tests.test_erp_046_component_binding import (
    _at_rev1_with_options, _option_variant, bound, call, ctx, snapshot,
)

CUSTOMER = "/entities/customer/fields"
HELD = ["customer_name", "vat_number", "phone", "credit_limit", "tier"]  # the production site's customer fields, in order


@pytest.fixture
def engine_env(monkeypatch):
    monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, "test")  # the simulated runtime is refused outside dev and test


def _field_add(field_id="payment_terms_days"):
    step = copy.deepcopy(bound()["steps"][0])  # the sample's field.add (an integer field), under another id
    step["pointer"], step["subject"]["id"] = f"{CUSTOMER}/{field_id}", field_id
    step["params"]["definition"]["id"], step["sourceOps"] = field_id, [f"{CUSTOMER}/{field_id}"]
    return step


def _field_quarantine(field_id="payment_terms_days", definition=None):
    step = dict(_field_add(field_id), phase=15, kind="field.quarantine", impact="destructive", ddlImpact="none")
    if definition is not None:
        step["params"] = {"definition": definition}
    return step


def _field_reorder(order, previous, derived=()):
    return {"seq": 1, "phase": 6, "kind": "field.reorder", "subject": {"kind": "entity", "id": "customer", "parents": []},
            "pointer": CUSTOMER, "impact": "data_shape", "ddlImpact": "none", "reversible": True,
            "params": {"order": list(order), "previousOrder": list(previous)}, "sourceOps": [],
            "derivedFrom": [f"{CUSTOMER}/{f}" for f in derived]}


def _art(steps, inverse):
    art = copy.deepcopy(_option_variant(*steps))
    art["inverse"]["steps"] = [dict(s, seq=i) for i, s in enumerate(copy.deepcopy(inverse), 1)]
    art["inverse"]["postConditions"] = []
    return _seal(art)


def _record_fields(a):
    export = a.call("export_config", ctx(), {})["result"]["export"]["sections"]
    return [f["id"] for f in next(e for e in export["entities"] if e["id"] == "customer")["fields"]]


def _engine_fields(a, keys):
    """The engine's own order of these Blueprint fields (ours under their custom names, the type's own under theirs),
    read on the engine, never from the record."""
    names = {**{k: k for k in keys}, **{f"custom_{k}": k for k in keys}}
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.clear_cache(doctype="Customer")
        return [names[str(d.fieldname)] for d in f.get_meta("Customer").fields if str(d.fieldname) in names]


def _add_with_reorder(field_id="payment_terms_days"):
    after = [*HELD, field_id]
    return _art([_field_add(field_id), _field_reorder(after, after, [field_id])],
                [_field_reorder(after, after, [field_id]), _field_quarantine(field_id)])


# ------------------------------------------------------------------ a new field on a held type needs its reorder
def test_on_a_production_adapter_a_new_field_on_a_held_type_needs_the_reorder_of_that_type(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    before = snapshot(a)
    other_list = _art([_field_add(), _t_reorder(GSB)], [_t_reorder(GSB), _field_quarantine()])  # reorders another list only
    for art in (bound(), other_list):  # bound(): the 0.3.0 sample, one field.add and no reorder
        plan = call(a, "plan", art)["result"]
        assert plan["verdict"] == "rejected" and _reasons(plan)[0] == ("blocked", "definition_conflict"), plan
        out = call(a, "apply", art, token=plan["planToken"])
        assert out["ok"] and out["result"]["status"] == "rejected", out
        assert snapshot(a) == before


def test_with_the_reorder_both_ways_the_engine_holds_the_records_field_order_and_the_rollback_applies(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    art = _add_with_reorder()
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] != "rejected", plan
    out = call(a, "apply", art, token=plan["planToken"])
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _record_fields(a) == [*HELD, "payment_terms_days"]
    assert _engine_fields(a, _record_fields(a)) == _record_fields(a)
    back = call(a, "rollback", art)
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert _record_fields(a) == HELD


def test_a_restore_is_not_judged_so_the_rollback_of_a_single_field_removal_applies(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    assert call(a, "apply", _add_with_reorder(), token=call(a, "plan", _add_with_reorder())["result"]["planToken"])[
        "result"]["status"] == "applied"
    held = _record_fields(a)
    definition = copy.deepcopy(_field_add()["params"]["definition"])
    removal = copy.deepcopy(_art([_field_quarantine("payment_terms_days", definition)], [_field_add()]))
    removal["blueprint"]["base"] = copy.deepcopy(a.call("site_status", ctx(), {})["result"]["applied"]["revision"])
    removal["blueprint"]["target"] = {**removal["blueprint"]["base"], "revision": removal["blueprint"]["base"]["revision"] + 1}
    removal["inverse"]["blueprint"] = {**removal["inverse"]["blueprint"], "base": removal["blueprint"]["target"],
                                       "target": removal["blueprint"]["base"]}
    removal = _seal(removal)
    plan = call(a, "plan", removal)["result"]
    assert plan["verdict"] != "rejected", plan
    out = call(a, "apply", removal, token=plan["planToken"])
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert "payment_terms_days" not in _record_fields(a)
    back = call(a, "rollback", removal)  # the inverse is a field.add of the retained field: a restore
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert _record_fields(a) == held


def test_the_rule_is_for_a_production_adapter_and_bound_artifacts_only(engine_env, monkeypatch):
    """Scope, as the README says: a sandbox engine site under a test adapter, and a pre-binding artifact, are not judged
    by this rule."""
    plan = call(_engine_site(), "plan", bound())["result"]
    assert plan["verdict"] != "rejected", plan
    b = _production_site(monkeypatch)
    old = copy.deepcopy(bound())
    old["artifactSchema"] = old["inverse"]["artifactSchema"] = "0.1.0"
    judged = b._evaluate(b.store.get_site("t_alpha"), _seal(old))
    assert judged["steps"][0].get("reasonCode") is None, judged
    assert b._evaluate(b.store.get_site("t_alpha"), bound())["steps"][0].get("reasonCode") == "definition_conflict"


def test_a_field_of_a_type_the_record_does_not_hold_yet_is_left_to_its_first_build(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    site = a.store.get_site("t_alpha")
    widget = dict(_field_add("size"), pointer="/entities/widget/fields/size")
    widget["subject"] = {**widget["subject"], "parents": [{"kind": "entity", "id": "widget"}]}
    assert a._unplaced_field_adds(site, [widget]) == set()  # `widget` is not in the record
    assert a._unplaced_field_adds(site, [_field_add()]) == {0}  # `customer` is


def test_a_stored_inverse_that_adds_a_field_the_forward_never_removed_never_plans(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    before = snapshot(a)
    art = _art([_t_reorder(list(reversed(GSB)))], [_field_add("zz_new"), _t_reorder(GSB)])
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] == "rejected", plan
    assert snapshot(a) == before


# ------------------------------------------------------------------ the phase order: the two remaining checks
def test_a_phase_number_other_than_the_kinds_is_refused_even_when_the_numbers_still_rise(engine_env, monkeypatch):
    """In phase order by kind, both numbers rising, but the reorder says 7 where its kind says 6."""
    a = _engine_site()
    steps = (_t_add("platinum"), dict(_t_reorder(["platinum", *GSB], ["platinum"]), phase=7))
    art = _t_art(steps, (_t_reorder([*GSB, "platinum"], ["platinum"]), _t_quarantine("platinum")))
    assert a._out_of_phase(art["steps"]) == {1}
    plan = a._evaluate(a.store.get_site("t_alpha"), art)
    assert plan["verdict"] == "rejected" and plan["steps"][1].get("reasonCode") == "definition_conflict", plan


def test_an_order_step_only_in_the_stored_inverse_makes_the_forwards_phase_order_count_at_apply(engine_env):
    """The forward has no order step and is out of phase order; its stored inverse has a field reorder. The artifact
    counts as one with an order step, so its apply is refused before any write."""
    a = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(a)
    rename = {"seq": 1, "phase": 6, "kind": "field.set_property",
              "subject": {"kind": "field", "id": "customer_type", "parents": [{"kind": "entity", "id": "customer"}]},
              "pointer": f"{CUSTOMER}/customer_type", "impact": "config", "ddlImpact": "none", "reversible": True,
              "params": {"property": "/labels/en", "before": "Customer Type", "after": "Kind"},
              "sourceOps": [f"{CUSTOMER}/customer_type"]}
    location = {"seq": 2, "phase": 3, "kind": "location.upsert", "subject": {"kind": "location", "id": "wh_x", "parents": []},
                "pointer": "/locations/wh_x", "impact": "config", "ddlImpact": "none", "reversible": True,
                "params": {"definition": {"id": "wh_x", "kind": "warehouse", "labels": {"ar": "x", "en": "x"}}},
                "sourceOps": ["/locations/wh_x"]}
    art = _art([rename, location], [dict(rename, params={**rename["params"], "before": "Kind", "after": "Customer Type"}),
                                    _field_reorder(["customer_type"], ["customer_type"])])
    site = a.store.get_site("t_alpha")
    assert a._out_of_phase(art["steps"]) and not any(s["kind"].endswith("reorder") for s in art["steps"])
    judged = a._evaluate(site, art)
    assert judged["verdict"] == "rejected", judged
    assert judged["steps"][1].get("reasonCode") == "definition_conflict", judged
