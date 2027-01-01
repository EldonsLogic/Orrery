"""BPL-050, the rest of the row (offline: the engine backend on the simulated runtime; the in-memory adapter where named).

- On a production adapter over the engine, a new field on a type the site's record already holds comes with the reorder
  of that type's fields (the compiler derives one for every add since schema 0.2.0); without it the change never plans,
  applies or rolls back. With it, the engine holds the record's field order after the apply. A restore of a removed field
  and a field of a type the same change adds are not judged by this rule; neither is an adapter that is not production.
  A pre-binding 0.1.0 artifact, which a production adapter takes on a sandbox site only, is judged the same way (this
  adapter does not take schema 0.2.0).
- The phase order (contract 9.4 items 1 and 2): a step whose `phase` number is not its kind's is refused even when the
  numbers still rise; the stored inverse decides too whether an artifact has an order step.
"""
from __future__ import annotations

import copy

import pytest

from change_engine.adapter import frappe_backend as engine_backend
from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.tests.test_bpl_012_engine_adapter import _seal
from change_engine.tests.erp_046_harness import DurableStandIn
from change_engine.tests.test_bpl_050_options_production import GSB, _production_site, _reasons, _tier_initial
from change_engine.tests.test_bpl_050_value_keys import _backend, _engine_site, _t_add, _t_art, _t_quarantine, _t_reorder
from change_engine.tests.test_erp_046_component_binding import (
    _at_rev1_with_options, _entity_change, _one_step_each, _option_variant, at_rev1, bound, call, ctx, refused, snapshot,
)

CUSTOMER = "/entities/customer/fields"
HELD = ["customer_name", "vat_number", "phone", "credit_limit", "tier"]  # the production site's customer fields, in order


@pytest.fixture
def engine_env(monkeypatch):
    monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, "test")  # the simulated runtime is refused outside dev and test


def _sample():
    """The 0.3.0 sample with its field.add only (no reorder), whether or not the sample carries the derived reorder."""
    return _seal(_one_step_each(bound()))


def _field_add(field_id="payment_terms_days"):
    step = copy.deepcopy(_sample()["steps"][0])  # the sample's field.add (an integer field), under another id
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
    for art in (_sample(), other_list):  # the 0.3.0 sample: one field.add and no reorder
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


def test_the_rule_is_for_a_production_adapter_only(engine_env, monkeypatch):
    """Scope, as the README says: a sandbox engine site under a test adapter is not judged by this rule."""
    plan = call(_engine_site(), "plan", _sample())["result"]
    assert plan["verdict"] != "rejected", plan
    b = _production_site(monkeypatch)
    assert b._evaluate(b.store.get_site("t_alpha"), _sample())["steps"][0].get("reasonCode") == "definition_conflict"


def _production_adapter(monkeypatch, site_class, initial):
    """A production adapter over a production backend, on a site of `site_class` built from `initial`."""
    backend, _sim = _backend()
    monkeypatch.setattr(backend, "_production", True)
    a = ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"), frappe_backend=backend)
    assert a._production and a.require_binding
    at_rev1(a, site_class=site_class, initial=initial)
    return a


def _production_adapter_on_a_sandbox_site(monkeypatch):
    """A sandbox-class site: the only place a production adapter takes a pre-binding artifact (contract 4.4)."""
    return _production_adapter(monkeypatch, "sandbox", _tier_initial())


def _pre_binding(art, schema):
    old = copy.deepcopy(art)
    for part in (old, old["inverse"]):
        part["artifactSchema"] = schema
        part["components"] = [{k: v for k, v in c.items() if k in ("id", "version")} for c in part["components"]]
    return _seal(old)


def test_a_pre_binding_artifact_on_a_production_adapter_needs_the_reorder_of_that_type_too(engine_env, monkeypatch):
    """Schema 0.1.0 on a sandbox site: a new field on a held type without the reorder of that type never plans or
    applies; with an explicit reorder it applies and the engine holds the record's order. Schema 0.2.0 is not taken by
    this adapter at all."""
    a = _production_adapter_on_a_sandbox_site(monkeypatch)
    before = snapshot(a)
    art = _pre_binding(_sample(), "0.1.0")
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] == "rejected" and _reasons(plan)[0] == ("blocked", "definition_conflict"), plan
    out = call(a, "apply", art, token=plan["planToken"])
    assert out["ok"] and out["result"]["status"] == "rejected", out
    assert snapshot(a) == before
    refused = call(a, "plan", _pre_binding(_sample(), "0.2.0"))
    assert not refused["ok"] and refused["error"]["code"] == "unsupported_contract_version", refused
    after = [*HELD, "payment_terms_days"]
    explicit = {k: v for k, v in _field_reorder(after, after).items() if k != "derivedFrom"} | {"sourceOps": [CUSTOMER]}
    art = _pre_binding(_art([_field_add(), explicit], [copy.deepcopy(explicit), _field_quarantine()]), "0.1.0")
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] != "rejected", plan
    out = call(a, "apply", art, token=plan["planToken"])
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _engine_fields(a, _record_fields(a)) == _record_fields(a) == after


def test_a_relation_added_after_the_first_reorder_leaves_the_field_order_the_record_and_the_engine_share(engine_env, monkeypatch):
    """A relation is not part of the field order (the record keeps relations in their own list; there is no relation
    reorder): its reference field goes where the engine puts a new field, and the order of the record's fields on the
    engine does not change, at apply and at rollback. So `relation.add` is not judged by the field rule."""
    initial = copy.deepcopy(_tier_initial())
    initial["steps"][0]["params"]["definition"]["relations"] = []  # the type holds a relation list
    a = _production_adapter(monkeypatch, "production", _seal(initial))
    first = _add_with_reorder()
    assert call(a, "apply", first, token=call(a, "plan", first)["result"]["planToken"])["result"]["status"] == "applied"
    order = _record_fields(a)
    assert _engine_fields(a, order) == order
    rev = a.call("site_status", ctx(), {})["result"]["applied"]["revision"]
    relation = {"seq": 1, "phase": 5, "kind": "relation.add", "pointer": "/entities/customer/relations/referrer",
                "subject": {"kind": "relation", "id": "referrer", "parents": [{"kind": "entity", "id": "customer"}]},
                "impact": "data_shape", "ddlImpact": "additive", "reversible": True,
                "params": {"definition": {"id": "referrer", "target": "customer", "cardinality": "one", "kind": "reference",
                                          "labels": {"ar": "r", "en": "Referrer"}}},
                "sourceOps": ["/entities/customer/relations/referrer"]}
    art = copy.deepcopy(_art([relation], [dict(relation, phase=15, kind="relation.quarantine", ddlImpact="none")]))
    art["blueprint"]["base"], art["blueprint"]["target"] = copy.deepcopy(rev), {**rev, "revision": rev["revision"] + 1}
    art["inverse"]["blueprint"] = {**art["inverse"]["blueprint"], "base": art["blueprint"]["target"], "target": rev}
    art = _seal(art)
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] != "rejected", plan
    out = call(a, "apply", art, token=plan["planToken"])
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _record_fields(a) == order and _engine_fields(a, order) == order
    back = call(a, "rollback", art)
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert _record_fields(a) == order and _engine_fields(a, order) == order


def test_only_a_field_reorder_of_the_same_type_places_the_new_field(engine_env, monkeypatch):
    """A field reorder of another held type, an option step at the type's field list, or a field reorder at an option
    list leaves the new field unplaced; the reorder of the same type places it."""
    a = _production_site(monkeypatch)
    site = copy.deepcopy(a.store.get_site("t_alpha"))
    site.config["entities"].append({"id": "supplier", "fields": [{"id": "supplier_name", "type": "text"}]})
    supplier = dict(_field_reorder(["supplier_name"], ["supplier_name"]), pointer="/entities/supplier/fields",
                    subject={"kind": "entity", "id": "supplier", "parents": []})
    after = [*HELD, "payment_terms_days"]
    assert a._unplaced_field_adds(site, [_field_add(), _field_reorder(after, after, ["payment_terms_days"])]) == set()
    assert a._unplaced_field_adds(site, [_field_add(), supplier]) == {0}
    assert a._unplaced_field_adds(site, [_field_add(), dict(_field_reorder(after, after), kind="option.reorder")]) == {0}
    assert a._unplaced_field_adds(site, [_field_add(), dict(_field_reorder(GSB, GSB), pointer=f"{CUSTOMER}/tier/options")]) == {0}
    judged = a._evaluate(site, _art([_field_add(), supplier], [supplier, _field_quarantine()]))
    assert judged["steps"][0].get("reasonCode") == "definition_conflict", judged


def test_only_a_step_at_a_fields_own_pointer_is_judged_as_a_new_field(engine_env, monkeypatch):
    """A `field.add` names its field at four pointer segments; any other pointer is left to the pointer checks."""
    a = _production_site(monkeypatch)
    site = a.store.get_site("t_alpha")
    for pointer in (CUSTOMER, f"{CUSTOMER}/payment_terms_days/options"):
        assert a._unplaced_field_adds(site, [dict(_field_add(), pointer=pointer)]) == set(), pointer


def test_a_field_of_a_type_the_record_does_not_hold_yet_is_left_to_its_first_build(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    site = a.store.get_site("t_alpha")
    widget = dict(_field_add("size"), pointer="/entities/widget/fields/size")
    widget["subject"] = {**widget["subject"], "parents": [{"kind": "entity", "id": "widget"}]}
    assert a._unplaced_field_adds(site, [widget]) == set()  # `widget` is not in the record
    assert a._unplaced_field_adds(site, [_field_add()]) == {0}  # `customer` is


def test_a_stored_inverse_that_adds_a_field_the_forward_never_removed_never_plans(engine_env, monkeypatch):
    """Refused by the older rule that the stored inverse undoes its forward, with or without this rule."""
    a = _production_site(monkeypatch)
    before = snapshot(a)
    art = _art([_t_reorder(list(reversed(GSB)))], [_field_add("zz_new"), _t_reorder(GSB)])
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] == "rejected", plan
    assert snapshot(a) == before


def test_at_rollback_the_stored_inverse_is_judged_too(engine_env, monkeypatch):
    """A rollback whose inverse adds a field the record no longer retains, on a held type and without its reorder, is
    refused before any write; the same rollback restores the field while the record retains it (the test above)."""
    a = _production_site(monkeypatch)
    assert call(a, "apply", _add_with_reorder(), token=call(a, "plan", _add_with_reorder())["result"]["planToken"])[
        "result"]["status"] == "applied"
    definition = copy.deepcopy(_field_add()["params"]["definition"])
    removal = copy.deepcopy(_art([_field_quarantine("payment_terms_days", definition)], [_field_add()]))
    removal["blueprint"]["base"] = copy.deepcopy(a.call("site_status", ctx(), {})["result"]["applied"]["revision"])
    removal["blueprint"]["target"] = {**removal["blueprint"]["base"], "revision": removal["blueprint"]["base"]["revision"] + 1}
    removal["inverse"]["blueprint"] = {**removal["inverse"]["blueprint"], "base": removal["blueprint"]["target"],
                                       "target": removal["blueprint"]["base"]}
    removal = _seal(removal)
    assert call(a, "apply", removal, token=call(a, "plan", removal)["result"]["planToken"])["result"]["status"] == "applied"
    site = a.store.get_site("t_alpha")
    assert site.retained.pop(f"{CUSTOMER}/payment_terms_days")["state"] == "quarantined"
    a.store.save_site(site)
    before = snapshot(a)
    back = call(a, "rollback", removal)["result"]
    assert back["status"] == "rejected", back
    assert (back["error"]["code"], back["error"]["details"]["reasonCode"]) == ("plan_rejected", "definition_conflict"), back
    assert snapshot(a) == before


# ------------------------------------------------------------------ a removed field goes back to its old place
def _held_definition(a, field_id):
    export = a.call("export_config", ctx(), {})["result"]["export"]["sections"]
    fields = next(e for e in export["entities"] if e["id"] == "customer")["fields"]
    return copy.deepcopy(next(f for f in fields if f["id"] == field_id))


def _next_change(a, art):
    """`art` moved to start at the site's applied revision."""
    art = copy.deepcopy(art)
    base = copy.deepcopy(a.call("site_status", ctx(), {})["result"]["applied"]["revision"])
    art["blueprint"]["base"], art["blueprint"]["target"] = base, {**base, "revision": base["revision"] + 1}
    art["inverse"]["blueprint"] = {**art["inverse"]["blueprint"], "base": art["blueprint"]["target"], "target": base}
    return _seal(art)


def _field_removal(a, field_id, with_reorder=True):
    """One field removed. With the reorder derived both ways (contract 9.3: a `field.reorder` whose `derivedFrom` names
    the removal): forward reorder (the rest, then the removed field) then the quarantine; inverse the restore, then the
    reorder back to the old order. Without it: forward quarantine, inverse restore (the shape compiled today)."""
    held, definition = _record_fields(a), _held_definition(a, field_id)
    rest = [k for k in held if k != field_id]
    restore = dict(_field_add(field_id), params={"definition": definition})
    quarantine = _field_quarantine(field_id, definition)
    if not with_reorder:
        return _next_change(a, _art([quarantine], [restore]))
    return _next_change(a, _art([_field_reorder([*rest, field_id], held, [field_id]), quarantine],
                                [restore, _field_reorder(held, [*rest, field_id], [field_id])]))


def _hand_layout(a, order):
    """A person's form layout save on the engine: a field order row the adapter did not write."""
    import json
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.make_property_setter({"doctype": "Customer", "doctype_or_field": "DocType", "property": "field_order",
                                "value": json.dumps(order), "property_type": "Data"}, is_system_generated=0)
        f.db.commit()


@pytest.mark.parametrize("field_id", ["vat_number", "tier"])
def test_a_field_removal_with_its_reorder_both_ways_puts_the_field_back_in_its_old_place_on_the_engine(field_id, engine_env, monkeypatch):
    """The undo restores the field and its reorder puts it back where it stood, in the record and on the engine; a middle
    field and the last one."""
    a = _production_site(monkeypatch)
    held = _record_fields(a)
    art = _field_removal(a, field_id)
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] != "rejected", plan
    assert call(a, "apply", art, token=plan["planToken"])["result"]["status"] == "applied"
    rest = [k for k in held if k != field_id]
    assert _record_fields(a) == rest and _engine_fields(a, held) == [*rest, field_id]
    back = call(a, "rollback", art)
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert _record_fields(a) == held and _engine_fields(a, held) == held


def test_a_field_removal_with_its_reorder_both_ways_puts_the_field_back_in_the_record_without_an_engine(engine_env):
    a = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(a)
    held = _record_fields(a)
    field_id = held[1]
    art = _field_removal(a, field_id)
    plan = call(a, "plan", art)["result"]
    assert plan["verdict"] != "rejected", plan
    assert call(a, "apply", art, token=plan["planToken"])["result"]["status"] == "applied"
    assert _record_fields(a) == [k for k in held if k != field_id]
    assert call(a, "rollback", art)["result"]["status"] == "applied"
    assert _record_fields(a) == held


def test_a_field_removal_without_its_reorder_still_applies_and_rolls_back(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    held = _record_fields(a)
    art = _field_removal(a, "vat_number", with_reorder=False)
    assert call(a, "apply", art, token=call(a, "plan", art)["result"]["planToken"])["result"]["status"] == "applied"
    assert call(a, "rollback", art)["result"]["status"] == "applied"
    assert _record_fields(a) == held


def test_a_layout_a_person_saved_refuses_the_removal_with_its_reorder_and_not_the_one_without(engine_env, monkeypatch):
    """The adapter never writes over a form layout a person saved: the removal that carries a reorder is refused at plan
    with nothing written, while the removal without one, which writes no order, still plans."""
    a = _production_site(monkeypatch)
    _hand_layout(a, list(reversed(_record_fields(a))))
    before = snapshot(a)
    plan = call(a, "plan", _field_removal(a, "vat_number"))["result"]
    assert plan["verdict"] == "rejected" and ("blocked", "definition_conflict") in _reasons(plan), plan
    assert snapshot(a) == before
    held, plain = _record_fields(a), _field_removal(a, "vat_number", with_reorder=False)
    plan = call(a, "plan", plain)["result"]
    assert plan["verdict"] != "rejected", plan
    assert call(a, "apply", plain, token=plan["planToken"])["result"]["status"] == "applied"
    assert call(a, "rollback", plain)["result"]["status"] == "applied"
    assert _record_fields(a) == held


def test_a_layout_a_person_saved_after_the_removal_refuses_its_rollback_with_nothing_written(engine_env, monkeypatch):
    a = _production_site(monkeypatch)
    art = _field_removal(a, "vat_number")
    assert call(a, "apply", art, token=call(a, "plan", art)["result"]["planToken"])["result"]["status"] == "applied"
    _hand_layout(a, list(reversed(_record_fields(a))))
    before = snapshot(a)
    back = call(a, "rollback", art)["result"]
    assert back["status"] == "rejected" and back["error"]["details"]["reasonCode"] == "definition_conflict", back
    assert snapshot(a) == before


# ------------------------------------------------------------------ a fault between the new field and its reorder
@pytest.mark.parametrize("fault,status", [("refusal", "compensated"), ("error", "recovery_required")])
def test_a_fault_at_the_reorder_after_the_new_field_compensates_or_stops_for_a_person(fault, status, engine_env, monkeypatch):
    """Under the new-field rule the field is added, then its type's reorder fails once. A clean refusal (nothing
    written) is compensated: the record and the engine are as before. An unexpected error may have written, so the run
    stops as `recovery_required` for a person (ADR-0028), never a blind undo. The compensation puts the new field aside
    on the engine (hidden, kept with its data), as the undo of any new field does."""
    a = _production_site(monkeypatch)
    art = _add_with_reorder()
    plan = call(a, "plan", art)["result"]
    engine_before = _engine_fields(a, HELD)
    write = engine_backend.FrappeRuntimeBackend._write_field_order
    calls = []

    def once(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            if fault == "refusal":
                raise engine_backend.FrappeRuntimeBackend._refuse("definition_conflict")
            raise RuntimeError("engine fault")
        return write(self, *args, **kwargs)

    monkeypatch.setattr(engine_backend.FrappeRuntimeBackend, "_write_field_order", once)
    out = call(a, "apply", art, token=plan["planToken"])
    assert out["ok"] and out["result"]["status"] == status, out
    assert [s["status"] for s in out["result"]["steps"]] == [("compensated" if status == "compensated" else "applied"),
                                                             "failed"], out
    if status == "compensated":
        assert _record_fields(a) == HELD and _engine_fields(a, HELD) == engine_before
        with a.frappe_backend._site_session("t_alpha") as (f, _):  # the new field is put aside on the engine, not shown
            assert int(f.get_meta("Customer").get_field("custom_payment_terms_days").hidden) == 1
    else:
        assert a.call("site_status", ctx(), {})["result"]["state"] == "recovery_required"


# ------------------------------------------------------------------ a bound document type names its component
def test_on_the_engine_a_document_type_that_posts_needs_a_binding_that_names_its_component(engine_env, monkeypatch):
    """The production adapter over the engine: refused before the engine is read, with nothing written; with a binding
    that names its component the check lets the plan go on."""
    a = _production_site(monkeypatch)
    before = snapshot(a)
    for op in ("plan", "apply"):
        refused(call(a, op, _entity_change()), pointer="/steps/0")
        assert snapshot(a) == before
    # fix round 1: a rollback runs only the inverse, so the check judges the inverse, the part that runs
    refused(call(a, "rollback", _entity_change(where="inverse")), pointer="/inverse/steps/0")
    back = call(a, "rollback", _entity_change())
    assert not (back.get("ok") is False and back["error"]["code"] == "component_not_eligible"), back
    assert snapshot(a) == before
    assert call(a, "plan", _entity_change(components=[{"component": "core.sales_invoice", "mode": "implements"}]))["ok"]


# ------------------------------------------------------------------ the phase order: the two remaining checks
def test_a_phase_number_other_than_the_kinds_is_refused_even_when_the_numbers_still_rise(engine_env, monkeypatch):
    """In phase order by kind, both numbers rising, but the reorder says 7 where its kind says 6."""
    a = _engine_site()
    steps = (_t_add("platinum"), dict(_t_reorder(["platinum", *GSB], ["platinum"]), phase=7))
    art = _t_art(steps, (_t_reorder([*GSB, "platinum"], ["platinum"]), _t_quarantine("platinum")))
    assert a._out_of_phase(art["steps"]) == {1}
    plan = a._evaluate(a.store.get_site("t_alpha"), art)
    assert plan["verdict"] == "rejected" and plan["steps"][1].get("reasonCode") == "definition_conflict", plan


def test_an_order_step_only_in_the_stored_inverse_makes_the_forwards_phase_order_count_at_plan(engine_env):
    """The forward has no order step and is out of phase order; its stored inverse has a field reorder. The artifact
    counts as one with an order step, so its plan judges the forward's phase order and refuses it."""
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
