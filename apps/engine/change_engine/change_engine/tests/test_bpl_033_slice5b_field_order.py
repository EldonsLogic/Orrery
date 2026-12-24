"""BPL-033 slice 5 B: the owner adds a field, so `field.reorder` is written on the engine.

Before this slice the engine adapter refused every `field.reorder` (`unsupported_step_kind`), so a compiled field add
(a `field.add` and the derived reorder of its list, contract 9.4) could not apply. The step now writes the type's whole
field order as the engine's own type-level setter, through the guarded property setter writer, and only moves fields this
adapter placed. A field order a person set is kept: the plan refuses it (`definition_conflict`), and the drift check runs
again under the writer's locks. Offline, on the simulated engine (whose field sort copies the engine's own rules); the
real-bench proof is test_16 to test_19 of the BPL-027 class.
"""
from __future__ import annotations

import copy
import json

import pytest

from change_engine.adapter import frappe_backend as engine_backend
from change_engine.adapter.frappe_backend import (
    FIELD_ORDER_DEPLOYMENT_PREFIX, _FieldDeploymentAdapter, field_order_conflict, placed_field_order)
from change_engine.adapter.harness import make_frappe_adapter
from change_engine.guarded_apply.property_setter_engine import execute_property_setter_deployment
from change_engine.guarded_apply.rollback_engine import execute_rollback
from change_engine.tests.test_bpl_012_engine_adapter import _seal
from change_engine.tests.test_erp_046_component_binding import at_rev1, bound, call, snapshot

V1 = ["customer_name", "vat_number", "phone", "credit_limit"]  # the rev 1 Customer fields (customer_name is native)
LIST = "/entities/customer/fields"


@pytest.fixture(autouse=True)
def engine_env(monkeypatch):
    monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, "test")


def _engine_name(key):
    return key if key == "customer_name" else "custom_" + key


def _add(fid, seq=1):
    ptr = f"{LIST}/{fid}"
    return {"seq": seq, "phase": 5, "kind": "field.add", "pointer": ptr, "impact": "data_shape", "ddlImpact": "additive",
            "subject": {"kind": "field", "id": fid, "parents": [{"kind": "entity", "id": "customer"}]}, "reversible": True,
            "params": {"definition": {"id": fid, "type": "string", "labels": {"en": fid, "ar": "حقل"}}}, "sourceOps": [ptr]}


def _quarantine(fid, seq=2):
    return dict(_add(fid, seq), phase=15, kind="field.quarantine", impact="destructive", ddlImpact="none")


def _reorder(order, previous, fid, seq=2):
    return {"seq": seq, "phase": 6, "kind": "field.reorder", "pointer": LIST, "impact": "data_shape", "ddlImpact": "none",
            "subject": {"kind": "entity", "id": "customer", "parents": []}, "reversible": True,
            "params": {"order": list(order), "previousOrder": list(previous)}, "sourceOps": [],
            "derivedFrom": [f"{LIST}/{fid}"]}


def _forward_add(before, fid, at, rev):
    """The compiler's shape (probed on the trading fixture): add `fid` at index `at` of `before`; the derived reorder's
    `previousOrder` is the list with `fid` appended; its inverse reorders (target keys, then the removed key) and quarantines."""
    after = before[:at] + [fid] + before[at:]
    art = copy.deepcopy(bound())
    base = {"hash": "sha256:" + f"{rev:x}" * 64, "revision": rev} if rev > 1 else art["blueprint"]["base"]
    target = {"hash": "sha256:" + f"{rev + 1:x}" * 64, "revision": rev + 1}
    art["blueprint"].update(base=base, target=target)
    art["steps"] = [_add(fid), _reorder(after, before + [fid], fid)]
    art["postConditions"] = []
    inv = art["inverse"]
    inv["blueprint"].update(base=target, target=base)
    inv["steps"] = [_reorder(before + [fid], after, fid, seq=1), _quarantine(fid)]
    inv["postConditions"] = []
    return _seal(art), after


def _site():
    a = make_frappe_adapter(simulated=True, test_hooks=True)
    at_rev1(a, site_class="sandbox")
    return a


def _run(a, art, op="apply"):
    if op == "rollback":
        return call(a, "rollback", art)
    plan = call(a, "plan", art)
    assert plan["ok"], plan
    return plan["result"], call(a, "apply", art, token=plan["result"]["planToken"])


def _engine(a):
    """The Customer field order and the type's field order setter as the engine holds them (never the adapter's record)."""
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.clear_cache(doctype="Customer")
        names = [df.fieldname for df in f.get_meta("Customer").fields]
        held = engine_backend.read_field_order(f, "Customer")
        hidden = {df.fieldname for df in f.get_meta("Customer").fields if int(getattr(df, "hidden", 0) or 0)}
    return names, held, hidden


def _blueprint_order(a, keys):
    names, _, _ = _engine(a)
    want = [_engine_name(k) for k in keys]
    return [n for n in names if n in want] == want


def _hand_order(a, value):
    """A person's form layout save: the engine replaces the type's field order row (not ours)."""
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        if value is None:
            f.current_site_db().rows["tabProperty Setter"].pop("Customer-main-field_order")  # the layout reset
        else:
            f.make_property_setter({"doctype": "Customer", "doctype_or_field": "DocType", "property": "field_order",
                                    "value": json.dumps(value), "property_type": "Data"}, is_system_generated=0)
        f.db.commit()


# ------------------------------------------------------------------ the field add applies, reads back, goes back
def test_v1_on_the_engine_is_not_in_blueprint_order_until_a_reorder_writes_it():
    """Our custom fields carry no `insert_after`, so the engine sorts them to the top in its own order (frappe
    model/meta.py sort_fields). A reorder is the first write that puts them in Blueprint order."""
    a = _site()
    names, held, _ = _engine(a)
    assert held is None and not _blueprint_order(a, V1)


def test_a_field_added_in_the_middle_applies_and_the_engine_holds_the_blueprint_order():
    a = _site()
    fwd, after = _forward_add(V1, "zone", 2, 1)
    plan, out = _run(a, fwd)
    assert [s["disposition"] for s in plan["steps"]] == ["ok", "ok"], plan
    assert out["ok"] and out["result"]["status"] == "applied", out
    names, held, hidden = _engine(a)
    assert _blueprint_order(a, after) and held is not None and json.loads(held) == names
    assert "custom_zone" not in hidden


def test_the_rollback_puts_the_blueprint_order_of_v1_back_and_hides_the_field():
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    back = _run(a, fwd, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    _, held, hidden = _engine(a)
    assert _blueprint_order(a, V1) and "custom_zone" in hidden and held is not None  # our setter stays, as written last


def test_two_field_adds_in_a_row_then_back_newest_first_then_the_first_again():
    a = _site()
    first, after1 = _forward_add(V1, "zone", 1, 1)
    second, after2 = _forward_add(after1, "route", 4, 2)
    assert _run(a, first)[1]["result"]["status"] == "applied"
    assert _run(a, second)[1]["result"]["status"] == "applied"
    assert _blueprint_order(a, after2)
    assert _run(a, second, "rollback")["result"]["status"] == "applied"
    assert _blueprint_order(a, after1)
    assert _run(a, first, "rollback")["result"]["status"] == "applied"
    assert _blueprint_order(a, V1)
    again = _run(a, first)[1]  # the restore of a hidden field of ours, then its reorder
    assert again["result"]["status"] == "applied", again
    assert _blueprint_order(a, after1) and "custom_zone" not in _engine(a)[2]


def test_a_refused_second_step_puts_the_first_back_and_leaves_the_engine_order_as_it_was(monkeypatch):
    """The engine refuses the field order write itself: the guarded writer reads the target back as before (clean), so
    the add is compensated (hidden), the site stays ready and no field order row appears."""
    a = _site()
    before = _engine(a)

    real = _FieldDeploymentAdapter.apply_property_setter

    def refuse(self, doctype, fieldname, property_name, value, property_type="Data"):
        if property_name == "field_order":
            raise RuntimeError("engine refused")
        return real(self, doctype, fieldname, property_name, value, property_type)  # the compensation's own writes

    monkeypatch.setattr(_FieldDeploymentAdapter, "apply_property_setter", refuse)
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    out = _run(a, fwd)[1]
    assert out["ok"] and (out["result"]["status"], out["result"]["site"]["state"]) == ("compensated", "ready"), out
    names, held, hidden = _engine(a)
    assert held is None and [n for n in names if n != "custom_zone"] == before[0] and "custom_zone" in hidden


# ------------------------------------------------------------------ a person's order is kept: the plan refuses it
@pytest.mark.parametrize("when", ["before_our_first_write", "after_our_write", "reset_after_our_write"])
def test_a_field_order_a_person_set_is_refused_at_plan_and_left_as_it_was(when):
    a = _site()
    fwd, after = _forward_add(V1, "zone", 2, 1)
    nxt = fwd
    if when != "before_our_first_write":
        assert _run(a, fwd)[1]["result"]["status"] == "applied"
        nxt, _ = _forward_add(after, "route", 0, 2)
    names = _engine(a)[0]
    hand = None if when == "reset_after_our_write" else [names[1], names[0], *names[2:]]
    _hand_order(a, hand)
    engine_before, site_before = _engine(a), snapshot(a)
    plan, out = _run(a, nxt)
    assert (plan["verdict"], plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]) == (
        "rejected", "blocked", "definition_conflict"), plan
    assert out["result"]["status"] == "rejected" and _engine(a) == engine_before and snapshot(a) == site_before


def test_an_insert_after_a_person_set_on_one_of_our_fields_is_refused():
    a = _site()
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.db.set_value("Custom Field", "Customer-custom_phone", "insert_after", "customer_name")
        f.db.commit()
    plan, _ = _run(a, _forward_add(V1, "zone", 2, 1)[0])
    assert (plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]) == ("blocked", "definition_conflict"), plan


def test_a_person_s_order_set_between_plan_and_apply_is_refused_before_any_write():
    """The apply judges the plan again on the engine before step 1: refused, nothing ran."""
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    plan = call(a, "plan", fwd)["result"]
    names = _engine(a)[0]
    _hand_order(a, list(reversed(names)))
    held_before = _engine(a)[1]
    out = call(a, "apply", fwd, token=plan["planToken"])
    assert out["result"]["status"] == "rejected", out
    assert [s["status"] for s in out["result"]["steps"]] == ["not_run", "not_run"], out
    assert _engine(a)[1] == held_before and "custom_zone" not in _engine(a)[0]


def test_the_writer_refuses_when_the_order_moved_after_the_check():
    """Under the writer's locks the baseline must still be what the backend read: a change in that gap is refused there,
    before any intent, and nothing is written."""
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    step = fwd["steps"][1]
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        dep = a.frappe_backend._deployment_adapter(f)
        real = dep.get_property_setter
        dep.get_property_setter = lambda dt, fn, prop: {"name": "x", "value": "[\"moved\"]"} if prop == "field_order" else real(dt, fn, prop)
        assert a.frappe_backend._field_order_plan(f, "t_alpha", dict(step, params={"order": V1, "previousOrder": V1}), set())[1]
        with pytest.raises(engine_backend.FrappeBackendError) as err:
            a.frappe_backend._write_field_order(f, dep, "t_alpha", dict(step, params={"order": V1, "previousOrder": V1}))
    assert (err.value.details, err.value.side_effect_free) == ({"reasonCode": "definition_conflict"}, True)
    assert _engine(a)[1] is None


def test_the_write_refuses_when_the_order_moved_after_the_writer_s_check():
    """The last guard: the write's own locking read must still see the order the backend read. A person's save after the
    writer's check (inside the guarded write) stops the write, and the person's order is left as they set it."""
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    step = dict(fwd["steps"][1], params={"order": V1, "previousOrder": V1})
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        dep = a.frappe_backend._deployment_adapter(f)
        real = engine_backend.execute_field_order_deployment

        def person_saves_after_the_check(**kw):
            check = kw["db"].field_order_check

            def then_a_person_saves(baseline):
                check(baseline)
                f.make_property_setter({"doctype": "Customer", "doctype_or_field": "DocType", "property": "field_order",
                                        "value": json.dumps(["by_hand"]), "property_type": "Data"}, is_system_generated=0)
            kw["db"].field_order_check = then_a_person_saves
            return real(**kw)

        engine_backend.execute_field_order_deployment = person_saves_after_the_check
        try:
            with pytest.raises(engine_backend.FrappeBackendError):
                a.frappe_backend._write_field_order(f, dep, "t_alpha", step)
        finally:
            engine_backend.execute_field_order_deployment = real
        assert engine_backend.read_field_order(f, "Customer") == json.dumps(["by_hand"])


def test_only_an_applied_write_of_ours_counts_as_our_order():
    """A field order deployment of ours that did not apply is no stamp: a person who sets that same order is refused."""
    a = _site()
    assert _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]["result"]["status"] == "applied"
    names = _engine(a)[0]
    by_hand = [n for n in names if n == "tax_id"] + [n for n in names if n != "tax_id"]  # ours keep their order
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = f.current_site_db().rows["tabChange Engine Audit"]
        ours = next(r for r in rows.values() if str(r["deployment_id"]).startswith(FIELD_ORDER_DEPLOYMENT_PREFIX))
        failed_id = FIELD_ORDER_DEPLOYMENT_PREFIX + "f" * 32
        rows[failed_id] = dict(ours, name=failed_id, deployment_id=failed_id, status="FAILED",
                               outcome_json=json.dumps({"status": "FAILED", "value": json.dumps(by_hand)}))
        f.db.commit()
    _hand_order(a, by_hand)
    plan = call(a, "plan", _forward_add(V1[:2] + ["zone"] + V1[2:], "zone2", 1, 2)[0])["result"]
    assert (plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]) == ("blocked", "definition_conflict"), plan
    assert _engine(a)[1] == json.dumps(by_hand)


def test_an_order_the_engine_does_not_show_after_the_write_is_never_reported_as_applied():
    a = _site()
    step = dict(_forward_add(V1, "zone", 2, 1)[0]["steps"][1], params={"order": V1, "previousOrder": V1})
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        dep = a.frappe_backend._deployment_adapter(f)
        real = engine_backend.execute_field_order_deployment

        def written_then_changed(**kw):
            out = real(**kw)
            f.make_property_setter({"doctype": "Customer", "doctype_or_field": "DocType", "property": "field_order",
                                    "value": json.dumps(list(reversed(json.loads(out["value"])))), "property_type": "Data"})
            return out

        engine_backend.execute_field_order_deployment = written_then_changed
        try:
            with pytest.raises(engine_backend.FrappeBackendError) as err:
                a.frappe_backend._write_field_order(f, dep, "t_alpha", step)
        finally:
            engine_backend.execute_field_order_deployment = real
    assert (err.value.code, err.value.side_effect_free) == ("engine_unavailable", False)


def test_two_field_order_rows_on_one_type_are_never_read_as_one():
    a = _site()
    _hand_order(a, V1)
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = f.current_site_db().rows["tabProperty Setter"]
        rows["Customer-other-field_order"] = dict(rows["Customer-main-field_order"], name="Customer-other-field_order")
        with pytest.raises(engine_backend.DurableEvidenceError):
            engine_backend.read_field_order(f, "Customer")


def test_the_write_s_locking_read_runs_even_before_any_field_order_row(monkeypatch):
    """The last guard is a locking read even on a type with no field order row yet (our first write): a plain read
    could come from the transaction's snapshot and miss a layout a person has just saved."""
    from change_engine.adapter.simulated_frappe import SimulatedFrappeDB

    calls, real = [], SimulatedFrappeDB.get_values

    def spy(self, doctype, filters, fieldname, for_update=False):
        out = real(self, doctype, filters, fieldname, for_update=for_update)
        calls.append((doctype, filters.get("property"), for_update, len(out)))
        return out

    monkeypatch.setattr(SimulatedFrappeDB, "get_values", spy)
    a = _site()
    assert _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]["result"]["status"] == "applied"
    assert ("Property Setter", "field_order", True, 0) in calls, calls


def _hand_field(a, fieldname, insert_after):
    """A custom field a person made on Customer (its row only, no audit row), inserted after `insert_after`."""
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.get_doc({"doctype": "Custom Field", "dt": "Customer", "fieldname": fieldname, "label": fieldname,
                   "fieldtype": "Data", "insert_after": insert_after}).insert(ignore_permissions=True)
        f.db.commit()


def test_a_hand_made_field_inserted_after_one_of_ours_stays_with_it_when_a_field_is_added():
    """After our first write a person inserts `custom_note` after `custom_phone` (no field order row is written). The next
    add moves only the new field: the note keeps its place right after the phone, every other field stays put."""
    a = _site()
    first, after1 = _forward_add(V1, "zone", 2, 1)
    assert _run(a, first)[1]["result"]["status"] == "applied"
    _hand_field(a, "custom_note", "custom_phone")
    before = _engine(a)[0]
    assert before[before.index("custom_phone") + 1] == "custom_note"
    second, after2 = _forward_add(after1, "route", after1.index("phone") + 1, 2)  # right after phone
    assert _run(a, second)[1]["result"]["status"] == "applied"
    names = _engine(a)[0]
    assert _blueprint_order(a, after2)
    assert names[names.index("custom_phone") + 1] == "custom_note"
    assert [n for n in names if n != "custom_route"] == before


def test_a_field_of_ours_that_would_move_with_a_hand_made_field_after_it_is_refused():
    """Before our first write our fields stand in the engine's own order, so putting them in Blueprint order moves
    `custom_phone`; a person's `custom_note` inserted after it would be torn off, so the plan refuses."""
    a = _site()
    _hand_field(a, "custom_note", "custom_phone")
    engine_before = _engine(a)
    plan, out = _run(a, _forward_add(V1, "zone", 2, 1)[0])
    assert (plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]) == ("blocked", "definition_conflict"), plan
    assert out["result"]["status"] == "rejected" and _engine(a) == engine_before


def test_the_rollback_after_a_person_saved_the_layout_is_refused_and_runs_nothing():
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    names = _engine(a)[0]
    _hand_order(a, [names[1], names[0], *names[2:]])
    engine_before, site_before = _engine(a), snapshot(a)
    back = _run(a, fwd, "rollback")
    assert back["ok"] and back["result"]["status"] == "rejected", back
    assert [x["status"] for x in back["result"]["steps"]] == ["not_run", "not_run"], back
    assert back["result"]["error"]["details"] == {"stepSeq": 1, "reasonCode": "definition_conflict"}, back
    assert _engine(a) == engine_before and snapshot(a) == site_before  # site_status included: still ready, still v2


def test_a_later_step_failing_after_the_reorder_puts_the_order_back(monkeypatch):
    """A third step fails after the reorder was written: compensation runs the inverse reorder (our stamp is still the
    engine's row), then hides the added field. The engine order of v1's fields is back."""
    a = _site()
    fwd, after = _forward_add(V1, "zone", 2, 1)
    art = copy.deepcopy(fwd)
    ptr = f"{LIST}/phone"

    def required(before, after_):
        return {"seq": 3, "phase": 6, "kind": "field.set_property", "pointer": ptr, "impact": "data_shape",
                "ddlImpact": "none", "subject": {"kind": "field", "id": "phone", "parents": [{"kind": "entity", "id": "customer"}]},
                "reversible": True, "params": {"property": "/required", "before": before, "after": after_}, "sourceOps": [ptr + "/required"]}

    art["steps"].append(required(False, True))
    art["inverse"]["steps"] = [dict(required(True, False), seq=1)] + [dict(s, seq=s["seq"] + 1) for s in art["inverse"]["steps"]]
    art = _seal(art)
    real = engine_backend.FrappeRuntimeBackend.execute_step

    def fail_third(self, *args, **kwargs):
        step = next((x for x in args if isinstance(x, dict) and "kind" in x), kwargs.get("step"))
        if step and step.get("kind") == "field.set_property" and step["params"].get("after") is True:
            raise engine_backend.FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)  # clean
        return real(self, *args, **kwargs)

    monkeypatch.setattr(engine_backend.FrappeRuntimeBackend, "execute_step", fail_third)
    plan, out = _run(a, art)
    assert [s["disposition"] for s in plan["steps"]] == ["ok", "ok", "gated"], plan["steps"]  # gate approved below
    assert (out["result"]["status"], out["result"]["site"]["state"]) == ("compensated", "ready"), out
    assert [s["status"] for s in out["result"]["steps"]] == ["compensated", "compensated", "failed"], out
    _, held, hidden = _engine(a)
    assert _blueprint_order(a, V1) and "custom_zone" in hidden and held is not None


def test_on_a_type_the_adapter_made_its_own_fields_must_stand_as_the_previous_order_says(monkeypatch):
    """On a type the adapter made (no setter yet), the type's own fields were made in Blueprint order, so the engine must
    still show them as `previousOrder` lists them; otherwise a person moved them and the plan refuses. Unit-level: the
    offline fixture has no such type, and the bench class does not prove this branch."""
    a = _site()
    monkeypatch.setattr(type(a.frappe_backend), "_adapter_owns_doctype", lambda self, f, doctype: doctype == "Customer")
    order = ["customer_name", "tax_id", "phone"]
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        assert a.frappe_backend._field_order_plan(f, "t_alpha", _reorder(order, order, "phone"), set())[0] == "Customer"
        with pytest.raises(engine_backend.FrappeBackendError) as err:
            a.frappe_backend._field_order_plan(f, "t_alpha", _reorder(order, ["tax_id", "customer_name", "phone"], "phone"), set())
    assert err.value.details == {"reasonCode": "definition_conflict"}


def test_a_field_order_row_that_is_not_type_level_is_never_read_as_the_type_s_order():
    a = _site()
    _hand_order(a, V1)
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.current_site_db().rows["tabProperty Setter"]["Customer-main-field_order"]["doctype_or_field"] = "DocField"
        with pytest.raises(engine_backend.DurableEvidenceError):
            engine_backend.read_field_order(f, "Customer")


def test_a_native_field_the_order_would_move_is_refused():
    """`tax_id` and `customer_name` are the engine's own fields: an order that puts them the other way round would move a
    field we did not place, so it never plans."""
    a = _site()
    art, _ = _forward_add(V1, "zone", 2, 1)
    art = copy.deepcopy(art)
    art["steps"][1]["params"] = {"order": ["vat_number", "tax_id", "customer_name", "zone", "phone", "credit_limit"],
                                 "previousOrder": ["vat_number", "tax_id", "customer_name", "phone", "credit_limit", "zone"]}
    plan = call(a, "plan", _seal(art))["result"]
    assert plan["steps"][1]["disposition"] in ("blocked", "unsupported"), plan
    # the backend's own rule, without the plan's other checks: the two engine fields stand the other way round
    step = dict(_reorder(["tax_id", "customer_name", "phone"], ["tax_id", "customer_name", "phone"], "phone"))
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        with pytest.raises(engine_backend.FrappeBackendError) as err:
            a.frappe_backend._field_order_plan(f, "t_alpha", step, set())
    assert err.value.details == {"reasonCode": "definition_conflict"}
    assert _engine(a)[1] is None


# ------------------------------------------------------------------ only through the adapter
def test_the_public_property_setter_path_never_writes_a_field_order():
    a = _site()
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        dep = a.frappe_backend._deployment_adapter(f)
        for extra in ({}, {"field_order": True}):
            out = execute_property_setter_deployment(db=dep, deployment_id="dep_ps_" + "1" * 32, site_id="t_alpha",
                                                     doctype="Customer", fieldname=None, property_name="field_order",
                                                     value=json.dumps(V1), user_roles=["System Manager"], **extra)
            assert (out["status"], out["disposition"]) == ("REJECTED", "ZONE_SAFETY_VIOLATION"), out
    assert _engine(a)[1] is None


def test_the_revert_endpoint_refuses_a_field_order_deployment_before_any_hold():
    a = _site()
    assert _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]["result"]["status"] == "applied"
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = f.db.sql("SELECT deployment_id, status, outcome_json, site_id, doctype, fieldname FROM "
                        "`tabChange Engine Audit` WHERE site_id IN (%s) AND doctype = %s AND fieldname = %s",
                        ("t_alpha", "Customer", ""))
        dep_id = next(r[0] for r in rows if str(r[0]).startswith(FIELD_ORDER_DEPLOYMENT_PREFIX))
        held = engine_backend.read_field_order(f, "Customer")
        out = execute_rollback(dep_id, caller_roles=["System Manager"], db=a.frappe_backend._deployment_adapter(f))
        assert (out["status"], out["reason_code"]) == ("REJECTED", "adapter_rollback_only"), out
        assert engine_backend.read_field_order(f, "Customer") == held
        assert next(r[1] for r in f.db.sql("SELECT deployment_id, status, outcome_json, site_id, doctype, fieldname FROM "
                                           "`tabChange Engine Audit` WHERE site_id IN (%s) AND doctype = %s AND fieldname = %s",
                                           ("t_alpha", "Customer", "")) if r[0] == dep_id) == "APPLIED"


# ------------------------------------------------------------------ the placement rule and the step's shape
@pytest.mark.parametrize("engine,wanted,movable,expected", [
    (["c", "b", "a", "n1", "x", "n2"], ["a", "n1", "b", "n2", "c"], {"a", "b", "c"}, ["a", "n1", "b", "x", "n2", "c"]),
    (["c", "n1", "a"], ["a", "c", "n1"], {"a", "c"}, ["a", "c", "n1"]),
    (["x", "b", "a", "y"], ["a", "b"], {"a", "b"}, ["x", "a", "b", "y"]),
    (["n2", "n1", "a"], ["n1", "a", "n2"], {"a"}, None),
], ids=["interleaved", "leading_before_first_fixed", "no_fixed_field", "fixed_fields_reversed"])
def test_placement_moves_only_our_fields(engine, wanted, movable, expected):
    assert placed_field_order(engine, wanted, movable) == expected


@pytest.mark.parametrize("engine,wanted,movable,attached,expected", [
    (["b", "a", "h", "c"], ["a", "b", "c"], {"a", "b", "c"}, {"h": "a"}, ["a", "h", "b", "c"]),
    (["c", "h", "a"], ["a", "c"], {"a", "c"}, {"h": "c"}, None),
    (["z", "a", "x", "b", "y", "c"], ["a", "b", "n", "c"], {"a", "b", "c", "n"}, {}, ["z", "a", "x", "b", "y", "c"]),
    (["n", "z", "a", "x", "b", "y", "c"], ["a", "b", "n", "c"], {"a", "b", "c", "n"}, {"x": "a", "y": "b"},
     ["z", "a", "x", "b", "y", "n", "c"]),
    (["x", "a", "h"], ["a", "x", "h"], {"a", "x"}, {"h": "a"}, ["a", "x", "h"]),
    (["n", "a", "h1", "h2", "c"], ["a", "n", "c"], {"a", "n", "c"}, {"h1": "a", "h2": "a"}, ["a", "h1", "h2", "n", "c"]),
], ids=["after_the_hand_field_of_its_predecessor", "never_tears_a_hand_field_off", "in_order_moves_nothing",
        "only_the_new_field_moves", "never_past_a_blueprint_field", "past_every_hand_field_of_the_predecessor"])
def test_placement_moves_as_few_of_ours_as_it_can_and_keeps_hand_fields_with_theirs(engine, wanted, movable, attached, expected):
    assert placed_field_order(engine, [n for n in wanted if n in engine], movable & set(engine), attached) == expected


@pytest.mark.parametrize("change", [
    {"pointer": "/entities/customer/fields/x"}, {"pointer": "/entities/supplier/fields"},
    {"pointer": "/entities/customer/options"},
    {"subject": {"kind": "field", "id": "customer", "parents": []}},
    {"subject": {"kind": "entity", "id": "customer", "parents": [{"kind": "entity", "id": "customer"}]}},
    {"params": {"order": ["a", "a"], "previousOrder": ["a"]}}, {"params": {"order": ["Phone"], "previousOrder": ["phone"]}},
    {"params": {"order": ["phone"]}},
], ids=["field_pointer", "other_entity", "not_the_field_list", "subject_kind", "parents", "repeated_key", "not_an_id", "no_previous"])
def test_a_reorder_that_does_not_name_one_entity_list_is_a_conflict(change):
    step = _reorder(V1, V1, "phone")
    assert not field_order_conflict(step)
    assert field_order_conflict({**step, **change})
