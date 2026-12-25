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
from change_engine.guarded_apply.property_setter_engine import ZoneSafetyViolation, execute_property_setter_deployment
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


def test_a_native_field_the_order_would_move_is_never_moved():
    """`tax_id` and `customer_name` are the engine's own fields. An order that names `tax_id`, which is no key of the site's
    Blueprint, never plans. #985 item 4: an order that puts the two the other way round no longer refuses; they keep the
    engine's order, each of ours goes right after its Blueprint predecessor, and no engine field moves."""
    a = _site()
    art, _ = _forward_add(V1, "zone", 2, 1)
    art = copy.deepcopy(art)
    art["steps"][1]["params"] = {"order": ["vat_number", "tax_id", "customer_name", "zone", "phone", "credit_limit"],
                                 "previousOrder": ["vat_number", "tax_id", "customer_name", "phone", "credit_limit", "zone"]}
    plan = call(a, "plan", _seal(art))["result"]
    assert plan["steps"][1]["disposition"] in ("blocked", "unsupported"), plan
    # the backend's own rule, without the plan's other checks: the two engine fields stand the other way round
    step = dict(_reorder(["tax_id", "customer_name", "phone"], ["tax_id", "customer_name", "phone"], "phone"))
    names = _engine(a)[0]
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        _, new, held, wanted = a.frappe_backend._field_order_plan(f, "t_alpha", step, set())
    assert wanted == ["customer_name", "custom_phone", "tax_id"] and held is None
    natives = [n for n in names if not n.startswith("custom_")]
    assert new is not None and [n for n in new if n in natives] == natives
    assert [n for n in new if n in wanted] == wanted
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
    # #985 item 28: the field that carries a hand-made field stays and the other moves (this case was refused before;
    # it pinned the old choice, not the promise: `h` still stands right after `c`)
    (["c", "h", "a"], ["a", "c"], {"a", "c"}, {"h": "c"}, ["a", "c", "h"]),
    (["c", "h", "a", "k"], ["a", "c"], {"a", "c"}, {"h": "c", "k": "a"}, None),
    (["z", "a", "x", "b", "y", "c"], ["a", "b", "n", "c"], {"a", "b", "c", "n"}, {}, ["z", "a", "x", "b", "y", "c"]),
    (["n", "z", "a", "x", "b", "y", "c"], ["a", "b", "n", "c"], {"a", "b", "c", "n"}, {"x": "a", "y": "b"},
     ["z", "a", "x", "b", "y", "n", "c"]),
    (["x", "a", "h"], ["a", "x", "h"], {"a", "x"}, {"h": "a"}, ["a", "x", "h"]),
    (["n", "a", "h1", "h2", "c"], ["a", "n", "c"], {"a", "n", "c"}, {"h1": "a", "h2": "a"}, ["a", "h1", "h2", "n", "c"]),
], ids=["after_the_hand_field_of_its_predecessor", "the_carrier_stays_and_the_other_moves", "never_tears_a_hand_field_off",
        "in_order_moves_nothing",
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


# ------------------------------------------------------------------ #985 fix round 1: lists from the real compiler
# H1 (with M1): the compiler writes the fields a change adds, restores or removes at the END of `order` and `previousOrder`,
# forward in list order, in the inverse's `previousOrder` sorted. The steps below are the real compiler's (BPL-004), on the
# trading fixture with Customer as the simulated site holds it (the sample build's rev 1 fields), grafted into the sample
# artifact's envelope as `_forward_add` does (the site's base hash is the sample's, not the fixture's).
def _compiler():
    from change_engine.adapter.engine import ARTIFACT_SCHEMA_VERSIONS
    from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
    from change_engine.tests.test_erp_046_component_binding import _make_initial_build

    compile_blueprint, Registry = bpl027._import_compiler()
    reg = Registry.from_manifests([json.loads(p.read_text(encoding="utf-8"))
                                   for p in sorted((bpl027.SERVICES_BP_DIR / "fixtures" / "registry").glob("*.json"))])
    mapping = json.loads(bpl027.MAPPING.read_text(encoding="utf-8"))
    # the fixture's notes on its other Customer fields, which this Customer does not have; nothing else is changed
    mapping["unmapped"] = [u for u in mapping["unmapped"] if u["blueprintEntity"] != "customer"]
    bp = json.loads(bpl027.FIXTURE.read_text(encoding="utf-8"))
    bp.pop("integrations", None)  # they map the fixture's `customer.city`
    cust = next(s for s in _make_initial_build()["steps"] if s["pointer"] == "/entities/customer")["params"]["definition"]
    bp["entities"] = [copy.deepcopy(cust) if e["id"] == "customer" else e for e in bp["entities"]]
    assert [f["id"] for f in cust["fields"]] == V1

    def compile_(target, base):
        out = compile_blueprint(target, reg, mapping, environment="sandbox", base=base,
                                artifact_schemas=list(ARTIFACT_SCHEMA_VERSIONS))
        assert out.ok, [str(e) for e in out.errors]
        return out.artifact

    return bp, cust, compile_


def _revise(bp, edit):
    bp = copy.deepcopy(bp)
    bp["meta"]["revision"] += 1
    edit(next(e for e in bp["entities"] if e["id"] == "customer")["fields"])
    return bp


def _new(fid):
    return {"id": fid, "type": "string", "labels": {"en": fid.title(), "ar": "حقل"}}


def _compiled(compile_, target, base, rev):
    """The compiled forward and inverse steps of `base` -> `target`, in the sample envelope at revision `rev`."""
    compiled = compile_(target, base)
    assert compiled["artifactSchema"] == "0.3.0", compiled["artifactSchema"]
    art = copy.deepcopy(bound())
    old = {"hash": "sha256:" + f"{rev:x}" * 64, "revision": rev} if rev > 1 else art["blueprint"]["base"]
    new = {"hash": "sha256:" + f"{rev + 1:x}" * 64, "revision": rev + 1}
    art["blueprint"].update(base=old, target=new)
    art["steps"], art["postConditions"] = copy.deepcopy(compiled["steps"]), []
    art["inverse"]["blueprint"].update(base=new, target=old)
    art["inverse"]["steps"], art["inverse"]["postConditions"] = copy.deepcopy(compiled["inverse"]["steps"]), []
    return _seal(art)


def _reorders(art):
    return [s["params"] for s in art["steps"] + art["inverse"]["steps"] if s["kind"] == "field.reorder"]


def _remove_two_add_route(fields):
    fields[:] = [f for f in fields if f["id"] not in ("vat_number", "phone")]  # list order vat_number, phone: not sorted
    fields.insert(1, _new("route"))


def _remove_two_add_route_art():
    bp, _, compile_ = _compiler()
    fwd = _compiled(compile_, _revise(bp, _remove_two_add_route), bp, 1)
    (f_ro, i_ro) = _reorders(fwd)
    assert (f_ro["order"][-2:], i_ro["previousOrder"][-2:]) == (["vat_number", "phone"], ["phone", "vat_number"]), (f_ro, i_ro)
    assert [s["kind"] for s in fwd["steps"]] == ["field.add", "field.reorder", "field.quarantine", "field.quarantine"]
    return fwd


def _refused(result, code="definition_conflict"):
    assert result["status"] == "rejected" and result["error"]["details"]["reasonCode"] == code, result
    assert {s["status"] for s in result["steps"]} == {"not_run"}, result


def test_985_h1_remove_two_fields_and_add_one_then_its_rollback_goes_back():
    """Refused before the fix (`definition_conflict`, nothing run): the inverse's `previousOrder` lists the two restored
    fields sorted, while our write left them in list order."""
    a = _site()
    fwd = _remove_two_add_route_art()
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    assert _blueprint_order(a, ["customer_name", "route", "credit_limit", "vat_number", "phone"])
    back = _run(a, fwd, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    _, held, hidden = _engine(a)
    assert _blueprint_order(a, V1) and "custom_route" in hidden and not {"custom_vat_number", "custom_phone"} & hidden
    assert held is not None


def test_985_h1_a_step_failing_after_the_reorder_ends_compensated_never_recovery_required(monkeypatch):
    """The first quarantine (after the reorder) fails clean: compensation runs the inverse reorder, whose `previousOrder`
    tail is sorted. Before the fix it was refused there and the site ended `recovery_required`."""
    a = _site()
    fwd = _remove_two_add_route_art()
    real = engine_backend.FrappeRuntimeBackend.execute_step

    def fail_quarantine(self, tenant_id, step, *args, **kwargs):
        if step.get("kind") == "field.quarantine" and step["pointer"].endswith("/phone"):
            raise engine_backend.FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)
        return real(self, tenant_id, step, *args, **kwargs)

    monkeypatch.setattr(engine_backend.FrappeRuntimeBackend, "execute_step", fail_quarantine)
    out = _run(a, fwd)[1]["result"]
    assert (out["status"], out["site"]["state"]) == ("compensated", "ready"), out
    assert [s["status"] for s in out["steps"]][:3] == ["compensated", "compensated", "failed"], out
    _, held, hidden = _engine(a)
    assert _blueprint_order(a, V1) and "custom_route" in hidden and held is not None


def test_985_m1_a_middle_field_removed_then_added_again_applies_and_goes_back():
    """`previousOrder` puts the re-added field last while our setter keeps it where it stood: refused before the fix,
    as if a person had changed the layout."""
    bp, cust, compile_ = _compiler()
    a = _site()
    v2 = _revise(bp, lambda fs: fs.insert(2, _new("zone")))
    v3 = _revise(v2, lambda fs: fs.pop(1))  # vat_number
    v4 = _revise(v3, lambda fs: fs.insert(1, copy.deepcopy(cust["fields"][1])))
    arts = [_compiled(compile_, v2, bp, 1), _compiled(compile_, v3, v2, 2), _compiled(compile_, v4, v3, 3)]
    assert [s["kind"] for s in arts[1]["steps"]] == ["field.quarantine"]
    assert _reorders(arts[2])[0]["previousOrder"][-1] == "vat_number"
    for art in arts:
        assert _run(a, art)[1]["result"]["status"] == "applied"
    assert _blueprint_order(a, ["customer_name", "vat_number", "zone", "phone", "credit_limit"])
    assert "custom_vat_number" not in _engine(a)[2]
    back = _run(a, arts[2], "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert "custom_vat_number" in _engine(a)[2]


def test_985_two_adds_in_one_change_undo_then_apply_again_and_undo_again():
    bp, _, compile_ = _compiler()
    a = _site()

    def two(fs):
        fs.insert(2, _new("zone"))
        fs.insert(3, _new("area"))

    fwd = _compiled(compile_, _revise(bp, two), bp, 1)
    (f_ro, i_ro) = _reorders(fwd)
    assert (f_ro["previousOrder"][-2:], i_ro["order"][-2:]) == (["area", "zone"], ["zone", "area"]), (f_ro, i_ro)
    want = ["customer_name", "vat_number", "zone", "area", "phone", "credit_limit"]
    for _ in range(2):
        assert _run(a, fwd)[1]["result"]["status"] == "applied"
        assert _blueprint_order(a, want) and not {"custom_zone", "custom_area"} & _engine(a)[2]
        back = _run(a, fwd, "rollback")
        assert back["ok"] and back["result"]["status"] == "applied", back
        assert _blueprint_order(a, V1) and {"custom_zone", "custom_area"} <= _engine(a)[2]


# A person's move changes the setter: our stamp of the LAST order we wrote is the only witness (`_field_order_last`: the
# setter must equal it, checked first).
def test_985_a_person_who_moves_only_the_added_field_stops_its_undo():
    a = _site()
    fwd = _remove_two_add_route_art()
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    names = _engine(a)[0]
    _hand_order(a, ["custom_route"] + [n for n in names if n != "custom_route"])
    before = _engine(a)
    back = _run(a, fwd, "rollback")
    assert back["ok"], back
    _refused(back["result"])
    assert _engine(a) == before


def test_985_a_person_who_moves_only_a_removed_field_stops_its_re_add():
    bp, cust, compile_ = _compiler()
    a = _site()
    v2 = _revise(bp, lambda fs: fs.insert(2, _new("zone")))
    v3 = _revise(v2, lambda fs: fs.pop(1))
    v4 = _revise(v3, lambda fs: fs.insert(1, copy.deepcopy(cust["fields"][1])))
    for art in (_compiled(compile_, v2, bp, 1), _compiled(compile_, v3, v2, 2)):
        assert _run(a, art)[1]["result"]["status"] == "applied"
    names = _engine(a)[0]
    _hand_order(a, [n for n in names if n != "custom_vat_number"] + ["custom_vat_number"])
    before = _engine(a)
    plan = call(a, "plan", _compiled(compile_, v4, v3, 3))["result"]
    assert (plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]) == ("blocked", "definition_conflict"), plan
    assert _engine(a) == before


def test_985_an_older_order_of_ours_set_again_is_not_our_last_and_is_refused():
    """Add (our order A), undo (order B), a person sets A again by hand (the field moved back where A had it): equal to a
    stamp of ours, but not the last one. Before the fix any stamp counted, and with the added field left out of the
    comparison this applied unseen."""
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    order_a = _engine(a)[1]
    assert _run(a, fwd, "rollback")["result"]["status"] == "applied"
    assert _engine(a)[1] != order_a
    _hand_order(a, json.loads(order_a))
    plan = call(a, "plan", fwd)["result"]
    assert (plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]) == ("blocked", "definition_conflict"), plan
    assert _engine(a)[1] == order_a


def test_985_a_stamp_with_no_place_is_never_our_last_order():
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = f.current_site_db().rows["tabChange Engine Audit"]
        ours = next(r for r in rows.values() if str(r["deployment_id"]).startswith(FIELD_ORDER_DEPLOYMENT_PREFIX))
        stored = json.loads(ours["outcome_json"])
        assert stored[engine_backend.FIELD_ORDER_SEQ_KEY] == 1
        del stored[engine_backend.FIELD_ORDER_SEQ_KEY]
        ours["outcome_json"] = json.dumps(stored)
        f.db.commit()
    back = _run(a, fwd, "rollback")
    assert back["ok"], back
    _refused(back["result"])


def test_985_l1_two_field_order_rows_refuse_the_plan_as_a_conflict_never_as_a_retry():
    a = _site()
    _hand_order(a, V1)
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = f.current_site_db().rows["tabProperty Setter"]
        rows["Customer-other-field_order"] = dict(rows["Customer-main-field_order"], name="Customer-other-field_order")
        f.db.commit()
    res = call(a, "plan", _forward_add(V1, "zone", 2, 1)[0])
    assert res["ok"], res
    assert (res["result"]["steps"][1]["disposition"], res["result"]["steps"][1]["reasonCode"]) == ("blocked", "definition_conflict")


def test_985_l2_a_person_s_save_inside_the_write_ends_clean_and_holds_nothing(monkeypatch):
    """A person's layout save lands after the writer read its `target_before` and before the write's locking read (on a
    real engine the earlier reads are the transaction's snapshot: bench test_18d). The write stops before writing:
    FAILED_CLEAN, the step is refused `definition_conflict`, the add is compensated, the site stays ready, no field order
    row is held and the person's order stays. Before the fix the writer saw the target changed and held the type
    (`recovery_required`), with no tool to clear it."""
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    real = _FieldDeploymentAdapter.apply_property_setter
    person = json.dumps(["by_hand"])

    def a_person_saves_first(dep, doctype, fieldname, property_name, value, property_type="Data"):
        if property_name == "field_order":
            dep._frappe.make_property_setter({"doctype": doctype, "doctype_or_field": "DocType", "property": "field_order",
                                              "value": person, "property_type": "Data"}, is_system_generated=0)
            dep._frappe.db.commit()
        return real(dep, doctype, fieldname, property_name, value, property_type)

    monkeypatch.setattr(_FieldDeploymentAdapter, "apply_property_setter", a_person_saves_first)
    out = _run(a, fwd)[1]["result"]
    assert (out["status"], out["site"]["state"]) == ("compensated", "ready"), out
    assert out["error"]["details"] == {"stepSeq": 2, "reasonCode": "definition_conflict"}, out
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = [r for r in f.current_site_db().rows["tabChange Engine Audit"].values()
                if str(r["deployment_id"]).startswith(FIELD_ORDER_DEPLOYMENT_PREFIX)]
    assert [r["status"] for r in rows] == ["FAILED_CLEAN"], rows
    assert _engine(a)[1] == person


def test_985_l3_readiness_alone_refuses_a_person_s_order():
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    _hand_order(a, list(reversed(_engine(a)[0])))
    with pytest.raises(engine_backend.FrappeBackendError) as err:
        a.frappe_backend.check_ready("t_alpha", fwd["steps"])
    assert (err.value.details, err.value.side_effect_free) == ({"reasonCode": "definition_conflict"}, True)


def test_985_l3_a_stored_inverse_whose_reorder_names_another_type_never_plans():
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    art = copy.deepcopy(fwd)
    art["inverse"]["steps"][0]["pointer"] = "/entities/supplier/fields"  # the subject still says customer
    art = _seal(art)
    before = snapshot(a)
    res = call(a, "plan", art)
    assert res["ok"] and res["result"]["verdict"] == "rejected", res
    assert res["result"]["steps"][0] == {"seq": 1, "disposition": "blocked", "ddlImpact": "additive",
                                         "reasonCode": "definition_conflict"}, res
    assert snapshot(a) == before
    assert engine_backend.field_order_conflict(art["inverse"]["steps"][0])


def test_985_l3_a_reorder_of_a_protected_entity_is_refused_as_protected():
    a = _site()
    step = dict(_reorder(["name"], ["name"], "name"), pointer="/entities/general_ledger/fields",
                subject={"kind": "entity", "id": "general_ledger", "parents": []})
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        with pytest.raises(engine_backend.FrappeBackendError) as err:
            a.frappe_backend._field_order_plan(f, "t_alpha", step, set())
    assert err.value.details == {"reasonCode": "protected_subject"}


def _h2_chain_1(a):
    """#985 H2 chain 1: change 1 removes `vat_number`, change 2 adds `route`, undo 2, undo 1. The undo of a removal has no
    reorder, so `vat_number` comes back out of the place `previousOrder` gives it while the setter stays our last stamp."""
    bp, _, compile_ = _compiler()
    v2 = _revise(bp, lambda fs: fs.pop(1))
    v3 = _revise(v2, lambda fs: fs.insert(1, _new("route")))
    arts = [_compiled(compile_, v2, bp, 1), _compiled(compile_, v3, v2, 2)]
    for art in arts:
        assert _run(a, art)[1]["result"]["status"] == "applied"
    for art in reversed(arts):
        back = _run(a, art, "rollback")
        assert back["ok"] and back["result"]["status"] == "applied", back
    names, held, _ = _engine(a)
    assert held == _field_order_last(a) and not _blueprint_order(a, V1), names  # our own order, the field out of place
    return bp, compile_


def _field_order_last(a):
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        return a.frappe_backend._field_order_last(f, "t_alpha", "Customer")[0]


def test_985_h2_chain_1_remove_add_undo_undo_then_a_later_add_applies():
    """Before the fix the later add was refused `definition_conflict` at plan, with no person involved."""
    a = _site()
    bp, compile_ = _h2_chain_1(a)
    later = _compiled(compile_, _revise(bp, lambda fs: fs.insert(2, _new("zone"))), bp, 1)
    assert _run(a, later)[1]["result"]["status"] == "applied"
    assert _blueprint_order(a, ["customer_name", "vat_number", "zone", "phone", "credit_limit"])


def test_985_h2_chain_2_add_remove_re_add_undo_undo_then_a_later_add_and_the_first_undo_apply():
    """Add `zone`; remove `vat_number`; add it again; undo, undo. Before the fix the later add and the undo of `zone`
    were refused `definition_conflict` at plan, with no person involved."""
    bp, cust, compile_ = _compiler()
    a = _site()
    v2 = _revise(bp, lambda fs: fs.insert(2, _new("zone")))
    v3 = _revise(v2, lambda fs: fs.pop(1))
    v4 = _revise(v3, lambda fs: fs.insert(1, copy.deepcopy(cust["fields"][1])))
    arts = [_compiled(compile_, v2, bp, 1), _compiled(compile_, v3, v2, 2), _compiled(compile_, v4, v3, 3)]
    for art in arts:
        assert _run(a, art)[1]["result"]["status"] == "applied"
    for art in reversed(arts[1:]):
        assert _run(a, art, "rollback")["result"]["status"] == "applied"
    later = _compiled(compile_, _revise(v2, lambda fs: fs.insert(3, _new("area"))), v2, 2)
    assert _run(a, later)[1]["result"]["status"] == "applied"
    assert _blueprint_order(a, ["customer_name", "vat_number", "zone", "area", "phone", "credit_limit"])
    for art in (later, arts[0]):
        back = _run(a, art, "rollback")
        assert back["ok"] and back["result"]["status"] == "applied", back
    assert _blueprint_order(a, V1) and {"custom_zone", "custom_area"} <= _engine(a)[2]


def test_985_h2_a_person_s_move_after_chain_1_still_stops_the_later_add():
    a = _site()
    bp, compile_ = _h2_chain_1(a)
    _hand_order(a, list(reversed(_engine(a)[0])))
    before = _engine(a)
    plan = call(a, "plan", _compiled(compile_, _revise(bp, lambda fs: fs.insert(2, _new("zone"))), bp, 1))["result"]
    assert (plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]) == ("blocked", "definition_conflict"), plan
    assert _engine(a) == before


def test_985_h2_a_move_and_a_move_back_leave_our_layout_and_the_undo_applies():
    """The setter equal to our last stamp again: the layout is the one we wrote, nothing of a person's to keep."""
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    ours = _engine(a)[1]
    _hand_order(a, list(reversed(json.loads(ours))))
    _hand_order(a, json.loads(ours))
    assert _engine(a)[1] == ours
    back = _run(a, fwd, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert _blueprint_order(a, V1)


def test_985_two_stamps_at_the_top_place_with_different_values_are_no_last_order():
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = f.current_site_db().rows["tabChange Engine Audit"]
        ours = next(r for r in rows.values() if str(r["deployment_id"]).startswith(FIELD_ORDER_DEPLOYMENT_PREFIX))
        twin = FIELD_ORDER_DEPLOYMENT_PREFIX + "e" * 32
        rows[twin] = dict(ours, name=twin, deployment_id=twin,
                          outcome_json=json.dumps({**json.loads(ours["outcome_json"]), "value": json.dumps(["other"])}))
        f.db.commit()
        with pytest.raises(engine_backend.FrappeBackendError) as err:
            a.frappe_backend._field_order_last(f, "t_alpha", "Customer")
    assert err.value.details == {"reasonCode": "definition_conflict"}
    back = _run(a, fwd, "rollback")
    assert back["ok"], back
    _refused(back["result"])


def test_985_the_writer_s_check_refuses_when_our_last_order_changed_after_the_plan_read():
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    step = fwd["inverse"]["steps"][0]
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        dep = a.frappe_backend._deployment_adapter(f)
        real = engine_backend.execute_field_order_deployment

        def another_write_of_ours_lands_first(**kw):
            rows = f.current_site_db().rows["tabChange Engine Audit"]
            ours = next(r for r in rows.values() if str(r["deployment_id"]).startswith(FIELD_ORDER_DEPLOYMENT_PREFIX))
            later = FIELD_ORDER_DEPLOYMENT_PREFIX + "d" * 32
            rows[later] = dict(ours, name=later, deployment_id=later, outcome_json=json.dumps(
                {**json.loads(ours["outcome_json"]), "value": json.dumps(["later"]), engine_backend.FIELD_ORDER_SEQ_KEY: 9}))
            return real(**kw)

        engine_backend.execute_field_order_deployment = another_write_of_ours_lands_first
        try:
            with pytest.raises(engine_backend.FrappeBackendError) as err:
                a.frappe_backend._write_field_order(f, dep, "t_alpha", step)
        finally:
            engine_backend.execute_field_order_deployment = real
    assert (err.value.details, err.value.side_effect_free) == ({"reasonCode": "definition_conflict"}, True)


def test_985_on_a_type_we_made_every_field_counts_when_the_step_writes_and_none_when_it_writes_nothing(monkeypatch):
    """No stamp proves who moved a field of a type we made (no setter yet), so every field counts there (`tax_id` stands
    for a field of the type that this artifact quarantines); a step that would write nothing overwrites nothing and is
    not judged."""
    a = _site()
    monkeypatch.setattr(type(a.frappe_backend), "_adapter_owns_doctype", lambda self, f, doctype: doctype == "Customer")
    out_of_place = ["tax_id", "customer_name", "phone"]
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        names = [df.fieldname for df in f.get_meta("Customer").fields]
        as_now = sorted(["customer_name", "tax_id", "phone"], key=lambda k: names.index(_engine_name(k) if k != "tax_id" else k))
        assert a.frappe_backend._field_order_plan(f, "t_alpha", _reorder(as_now, out_of_place, "phone"), set())[1] is None
        moved = [k for k in as_now if k != "phone"]
        moved.insert(1 if as_now.index("phone") != 1 else 0, "phone")
        with pytest.raises(engine_backend.FrappeBackendError) as err:
            a.frappe_backend._field_order_plan(f, "t_alpha", _reorder(moved, out_of_place, "phone"), set())
    assert err.value.details == {"reasonCode": "definition_conflict"}


# ------------------------------------------------------------------ #985 item 4: the engine's own fields in its order
# The trading Blueprint puts `paid_amount` before `outstanding_amount` on `sales_invoice` and `purchase_invoice`; the engine
# holds both natively the other way round (ERPNext 15.129.2, as Eldon's review read it). The simulated invoices get the two
# native fields in the engine's order, and the site an entity of each with `total_amount` (ours, a custom field) first.
INVOICES = {"sales_invoice": "Sales Invoice", "purchase_invoice": "Purchase Invoice"}
INV = ["total_amount", "paid_amount", "outstanding_amount"]


@pytest.fixture
def invoices(monkeypatch):
    defs = {e: {"id": e, "labels": {"en": e, "ar": "فاتورة"},
                "fields": [{"id": k, "type": "money", "labels": {"en": k, "ar": "مبلغ"}} for k in INV]} for e in INVOICES}
    return _invoice_site(monkeypatch, defs)


def _invoice_site(monkeypatch, defs):
    from change_engine.adapter import simulated_frappe as sim
    from change_engine.tests.test_erp_046_component_binding import _make_initial_build

    for doctype in INVOICES.values():
        spec = copy.deepcopy(sim._CORE_DOCTYPES[doctype])
        spec["fields"] = [f for f in spec["fields"] if f["fieldname"] not in ("outstanding_amount", "paid_amount")] + [
            {"fieldname": "outstanding_amount", "fieldtype": "Currency", "permlevel": 0},
            {"fieldname": "paid_amount", "fieldtype": "Currency", "permlevel": 0}]
        monkeypatch.setitem(sim._CORE_DOCTYPES, doctype, spec)
    init = copy.deepcopy(_make_initial_build())
    for i, entity in enumerate(INVOICES, start=len(init["steps"]) + 1):
        defn = copy.deepcopy(defs[entity])
        init["steps"].append({"seq": i, "phase": 4, "kind": "entity.add", "subject": {"kind": "entity", "id": entity, "parents": []},
                              "pointer": f"/entities/{entity}", "impact": "data_shape", "ddlImpact": "additive",
                              "reversible": True, "params": {"definition": defn}, "sourceOps": [f"/entities/{entity}"]})
    a = make_frappe_adapter(simulated=True, test_hooks=True)
    at_rev1(a, site_class="sandbox", initial=_seal(init))
    for doctype in INVOICES.values():
        with a.frappe_backend._site_session("t_alpha") as (f, _):
            assert not f.db.exists("Custom Field", {"dt": doctype, "fieldname": "paid_amount"})
            assert not f.db.exists("Custom Field", {"dt": doctype, "fieldname": "outstanding_amount"})
            assert f.db.exists("Custom Field", {"dt": doctype, "fieldname": "custom_total_amount"})
    return a


def _inv_name(key):
    return key if key in ("paid_amount", "outstanding_amount") else "custom_" + key


def _inv_step(entity, step):
    """`step` (a Customer step of the helpers above) addressed to `entity`."""
    step = json.loads(json.dumps(step).replace("/entities/customer", f"/entities/{entity}")
                      .replace('"id": "customer"', f'"id": "{entity}"'))
    return step


def _inv_add(entity, before, fid, at, order=None, rev=1):
    """A field add on `entity` at index `at` of `before`; its reorder asks `order` (default: `before` with `fid` at `at`),
    `previousOrder` is `before` with `fid` appended (the compiler's shape); the inverse reorders back and quarantines."""
    after = order or before[:at] + [fid] + before[at:]
    art = copy.deepcopy(bound())
    base = {"hash": "sha256:" + f"{rev:x}" * 64, "revision": rev} if rev > 1 else art["blueprint"]["base"]
    target = {"hash": "sha256:" + f"{rev + 1:x}" * 64, "revision": rev + 1}
    art["blueprint"].update(base=base, target=target)
    art["steps"] = [_inv_step(entity, _add(fid)), _inv_step(entity, _reorder(after, before + [fid], fid))]
    art["postConditions"] = []
    inv = art["inverse"]
    inv["blueprint"].update(base=target, target=base)
    inv["steps"] = [_inv_step(entity, _reorder(before + [fid], after, fid, seq=1)), _inv_step(entity, _quarantine(fid))]
    inv["postConditions"] = []
    return art, after


def _inv_engine(a, doctype):
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.clear_cache(doctype=doctype)
        fields = f.get_meta(doctype).fields
        return ([str(df.fieldname) for df in fields], engine_backend.read_field_order(f, doctype),
                {str(df.fieldname) for df in fields if int(getattr(df, "hidden", 0) or 0)})


def _inv_shown(a, doctype, keys):
    names = _inv_engine(a, doctype)[0]
    want = {_inv_name(k) for k in keys}
    return [n for n in names if n in want]


@pytest.mark.parametrize("entity", list(INVOICES))
@pytest.mark.parametrize("at,shown", [
    (1, ["custom_total_amount", "custom_zone", "outstanding_amount", "paid_amount"]),  # before both
    (2, ["custom_total_amount", "outstanding_amount", "paid_amount", "custom_zone"]),  # after the first: between them
    (3, ["custom_total_amount", "outstanding_amount", "custom_zone", "paid_amount"]),  # after the second
], ids=["before_both", "after_paid_amount", "after_outstanding_amount"])
def test_985_item4_a_field_add_applies_with_the_engine_s_own_fields_in_its_order_and_goes_back(invoices, entity, at, shown):
    """Before the fix every field add on these forms was refused `definition_conflict` at plan, with no person involved.
    The new field stands right after the field the Blueprint puts before it, never after the wrong one of the two."""
    a, doctype = invoices, INVOICES[entity]
    art, after = _inv_add(entity, INV, "zone", at)
    plan, out = _run(a, _seal(art))
    assert [s["disposition"] for s in plan["steps"]] == ["ok", "ok"], plan
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _inv_shown(a, doctype, after) == shown
    back = _run(a, _seal(art), "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert _inv_shown(a, doctype, INV) == ["custom_total_amount", "outstanding_amount", "paid_amount"]
    assert "custom_zone" in _inv_engine(a, doctype)[2]


def _swap_add(entity):
    """One change that puts the two engine fields in the engine's order and adds `zone` after `paid_amount`."""
    return _inv_add(entity, INV, "zone", 0, order=["total_amount", "outstanding_amount", "paid_amount", "zone"])[0]


@pytest.mark.parametrize("entity", list(INVOICES))
def test_985_item4_the_change_that_swaps_the_two_applies_and_its_undo_applies(invoices, entity):
    """Before the fix the change applied and its undo was refused `definition_conflict`."""
    a, doctype = invoices, INVOICES[entity]
    art = _seal(_swap_add(entity))
    assert _run(a, art)[1]["result"]["status"] == "applied"
    assert _inv_shown(a, doctype, INV + ["zone"]) == ["custom_total_amount", "outstanding_amount", "paid_amount", "custom_zone"]
    back = _run(a, art, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert _inv_shown(a, doctype, INV) == ["custom_total_amount", "outstanding_amount", "paid_amount"]
    assert "custom_zone" in _inv_engine(a, doctype)[2]


@pytest.mark.parametrize("entity", list(INVOICES))
def test_985_item4_the_swap_with_a_failing_later_step_goes_back_clean(invoices, entity, monkeypatch):
    """Before the fix the inverse reorder was refused during compensation and the site ended `recovery_required`."""
    a, doctype = invoices, INVOICES[entity]
    art = _swap_add(entity)
    ptr = f"/entities/{entity}/fields/total_amount"

    def required(before, after_):
        return {"seq": 3, "phase": 6, "kind": "field.set_property", "pointer": ptr, "impact": "data_shape", "ddlImpact": "none",
                "subject": {"kind": "field", "id": "total_amount", "parents": [{"kind": "entity", "id": entity}]},
                "reversible": True, "params": {"property": "/required", "before": before, "after": after_},
                "sourceOps": [ptr + "/required"]}

    art["steps"].append(required(False, True))
    art["inverse"]["steps"] = [dict(required(True, False), seq=1)] + [dict(s, seq=s["seq"] + 1) for s in art["inverse"]["steps"]]
    art = _seal(art)
    real = engine_backend.FrappeRuntimeBackend.execute_step

    def fail_third(self, *args, **kwargs):
        step = next((x for x in args if isinstance(x, dict) and "kind" in x), kwargs.get("step"))
        if step and step.get("kind") == "field.set_property" and step["params"].get("after") is True:
            raise engine_backend.FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(engine_backend.FrappeRuntimeBackend, "execute_step", fail_third)
    _, out = _run(a, art)
    assert (out["result"]["status"], out["result"]["site"]["state"]) == ("compensated", "ready"), out
    assert [s["status"] for s in out["result"]["steps"]] == ["compensated", "compensated", "failed"], out
    assert _inv_shown(a, doctype, INV) == ["custom_total_amount", "outstanding_amount", "paid_amount"]
    assert "custom_zone" in _inv_engine(a, doctype)[2]


@pytest.mark.parametrize("entity", list(INVOICES))
def test_985_item4_a_person_s_swap_of_the_two_engine_fields_is_still_refused_with_nothing_written(invoices, entity):
    a, doctype = invoices, INVOICES[entity]
    assert _run(a, _seal(_inv_add(entity, INV, "zone", 2)[0]))[1]["result"]["status"] == "applied"
    names = _inv_engine(a, doctype)[0]
    i, j = names.index("outstanding_amount"), names.index("paid_amount")
    names[i], names[j] = names[j], names[i]
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.make_property_setter({"doctype": doctype, "doctype_or_field": "DocType", "property": "field_order",
                                "value": json.dumps(names), "property_type": "Data"}, is_system_generated=0)
        f.db.commit()
    before = _inv_engine(a, doctype)
    plan = call(a, "plan", _seal(_inv_add(entity, INV + ["zone"], "area", 1, rev=2)[0]))["result"]
    assert (plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]) == ("blocked", "definition_conflict"), plan
    assert _inv_engine(a, doctype) == before


@pytest.mark.parametrize("wanted,expected", [
    (["p", "x", "o"], ["o", "p", "x"]),  # a new field after the first: a plain swap of the slots would give o, x, p
    (["p", "o", "x"], ["o", "x", "p"]),  # after the second: a plain swap would give o, p, x
    (["x", "p", "o"], ["x", "o", "p"]),  # before both
    (["p", "x", "o", "y"], ["o", "y", "p", "x"]),  # between them and after the second
    (["o", "x", "p", "y"], ["o", "x", "p", "y"]),  # already in the engine's order: unchanged
], ids=["after_the_first", "after_the_second", "before_both", "between_and_after", "in_order"])
def test_985_item4_each_of_ours_stays_right_after_its_blueprint_predecessor(wanted, expected):
    assert engine_backend.with_engine_order(["a", "o", "b", "p"], wanted, {"o", "p"}) == expected


def test_985_item4_a_hand_made_blueprint_field_out_of_order_is_still_refused():
    """Only the engine's own fields are put in the engine's order; a field a person made is never moved, so an order
    that puts it before the engine field it stands after is refused, as before."""
    a = _site()
    _hand_field(a, "custom_route", "customer_name")
    step = _reorder(["route", "customer_name"], ["customer_name", "route"], "route")
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        with pytest.raises(engine_backend.FrappeBackendError) as err:
            a.frappe_backend._field_order_plan(f, "t_alpha", step, set())
    assert err.value.details == {"reasonCode": "definition_conflict"}


def test_985_item5_an_insert_after_setter_on_one_of_our_fields_is_refused():
    """The engine reads an `insert_after` property setter before it sorts; the plan reads it from the engine's field list."""
    a = _site()
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.make_property_setter({"doctype": "Customer", "doctype_or_field": "DocField", "fieldname": "custom_phone",
                                "property": "insert_after", "value": "customer_name", "property_type": "Data"})
        f.db.commit()
    plan, _ = _run(a, _forward_add(V1, "zone", 2, 1)[0])
    assert (plan["steps"][1]["disposition"], plan["steps"][1]["reasonCode"]) == ("blocked", "definition_conflict"), plan


def test_985_item9_the_field_order_writer_refuses_with_no_drift_check_and_writes_nothing():
    a = _site()
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        dep = a.frappe_backend._deployment_adapter(f)
        assert getattr(dep, "field_order_check", None) is None
        with pytest.raises(ZoneSafetyViolation, match="no drift check"):
            engine_backend.execute_field_order_deployment(db=dep, deployment_id="dep_fo_nocheck", site_id="t_alpha",
                                                          doctype="Customer", order=list(reversed(_engine(a)[0])),
                                                          user_roles=["System Manager"], idempotency_key="idemp-nocheck")
        assert engine_backend.read_field_order(f, "Customer") is None
        audit = a.frappe_backend._AUDIT_TABLE
        assert not f.db.table_exists(audit) or not [r for r in f.db.sql(f"SELECT deployment_id FROM `{audit}`") or []
                                                    if r[0] == "dep_fo_nocheck"]


@pytest.mark.parametrize("entity", list(INVOICES))
def test_985_item4_a_change_that_only_moves_the_engine_fields_with_none_of_ours_after_them_writes_nothing(invoices, entity):
    """The engine's own fields keep the engine's order (README): a reorder that only puts them the other way round, with
    no field of ours after either, moves nothing, applies and writes no field order; its undo applies too."""
    a, doctype = invoices, INVOICES[entity]
    art = _inv_add(entity, INV, "zone", 3)[0]
    swapped = ["total_amount", "outstanding_amount", "paid_amount"]
    art["steps"] = [_inv_step(entity, _reorder(swapped, INV, "paid_amount", seq=1))]
    art["inverse"]["steps"] = [_inv_step(entity, _reorder(INV, swapped, "paid_amount", seq=1))]
    art = _seal(art)
    before = _inv_engine(a, doctype)
    assert _run(a, art)[1]["result"]["status"] == "applied"
    assert _inv_engine(a, doctype) == before and before[1] is None
    back = _run(a, art, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert _inv_engine(a, doctype) == before


# ------------------------------------------------------------------ #985 item 4 with the trading Blueprint, compiled
# The real compiler on the trading fixture (as `_compiler`), with both invoices as the fixture has them, minus what this
# adapter does not build here: `purchase_invoice.invoice_scan` (an attachment), and on the site the invoice relations (the
# line tables; the compiler keeps them, unchanged, as the line types name them). The site holds the same two definitions (an initial build entity.add of each), with `customer` / `supplier`,
# `outstanding_amount` and `paid_amount` the engine's own fields.
NATIVE_PAIR = ["outstanding_amount", "paid_amount"]  # the engine's order


def _trading_invoices():
    bp, _, compile_ = _compiler()
    for e in bp["entities"]:
        if e["id"] in INVOICES:
            e["fields"] = [f for f in e["fields"] if f["type"] != "attachment"]
    defs = {e["id"]: {k: copy.deepcopy(v) for k, v in e.items() if k != "relations"}
            for e in bp["entities"] if e["id"] in INVOICES}  # the compiler keeps the relations (the line types name them)
    return bp, defs, compile_


@pytest.fixture
def trading(monkeypatch):
    bp, defs, compile_ = _trading_invoices()
    a = _invoice_site(monkeypatch, defs)
    return a, bp, compile_


def _revise_entity(bp, entity, edit):
    bp = copy.deepcopy(bp)
    bp["meta"]["revision"] += 1
    edit(next(e for e in bp["entities"] if e["id"] == entity)["fields"])
    return bp


def _keys(bp, entity):
    return [f["id"] for f in next(e for e in bp["entities"] if e["id"] == entity)["fields"]]


def _trading_name(a, doctype, key):
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        meta = f.get_meta(doctype)
        return "custom_" + key if meta.get_field("custom_" + key) is not None else key


def _trading_order_ok(a, doctype, keys):
    """Every Blueprint field on the form in the order the fix promises: the engine's own fields in the engine's order,
    each other field right after the field the Blueprint puts before it."""
    names = [_trading_name(a, doctype, k) for k in keys]
    shown = [n for n in _inv_engine(a, doctype)[0] if n in set(names)]
    natives = [n for n in names if not n.startswith("custom_")]
    assert [n for n in shown if n in NATIVE_PAIR] == NATIVE_PAIR, shown
    for p, k in zip(names, names[1:]):
        if k not in natives:
            assert shown.index(k) == shown.index(p) + 1, (p, k, shown)
    assert shown == engine_backend.with_engine_order(_inv_engine(a, doctype)[0], names, set(natives)), shown


def _swap(fs):
    i, j = [k for k, f in enumerate(fs) if f["id"] in NATIVE_PAIR]
    fs[i], fs[j] = fs[j], fs[i]


def _place(fs, where, new):
    at = {"before_both": min(k for k, f in enumerate(fs) if f["id"] in NATIVE_PAIR),
          "after_paid_amount": next(k for k, f in enumerate(fs) if f["id"] == "paid_amount") + 1,
          "after_outstanding_amount": next(k for k, f in enumerate(fs) if f["id"] == "outstanding_amount") + 1}[where]
    fs.insert(at, new)


PLACES = ["before_both", "after_paid_amount", "after_outstanding_amount"]


@pytest.mark.parametrize("entity", list(INVOICES))
@pytest.mark.parametrize("where", PLACES)
@pytest.mark.parametrize("swap", [False, True], ids=["add", "swap_and_add"])
def test_985_item4_trading_compiled_add_and_swap_apply_and_go_back(trading, entity, where, swap):
    """The compiled field add on each invoice of the trading Blueprint, at each place around the two engine fields, alone
    and in one change with the swap of the two; then its undo. Before the fix: the add refused at plan, the undo of the
    swap refused."""
    a, bp, compile_ = trading
    doctype = INVOICES[entity]
    assert _trading_name(a, doctype, "paid_amount") == "paid_amount"

    def edit(fs):
        if swap:
            _swap(fs)
        _place(fs, where, _new("zone"))

    v2 = _revise_entity(bp, entity, edit)
    art = _compiled(compile_, v2, bp, 1)
    plan, out = _run(a, art)
    assert out["ok"] and out["result"]["status"] == "applied", (plan["steps"], out)
    _trading_order_ok(a, doctype, _keys(v2, entity))
    back = _run(a, art, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    _trading_order_ok(a, doctype, _keys(bp, entity))
    assert "custom_zone" in _inv_engine(a, doctype)[2]


@pytest.mark.parametrize("entity", list(INVOICES))
def test_985_item4_trading_compiled_swap_and_add_with_a_failing_later_step_goes_back_clean(trading, entity, monkeypatch):
    """Before the fix the inverse reorder was refused in compensation and the site ended `recovery_required`."""
    a, bp, compile_ = trading
    doctype = INVOICES[entity]

    def edit(fs):
        _swap(fs)
        _place(fs, "after_paid_amount", _new("zone"))

    art = copy.deepcopy(_compiled(compile_, _revise_entity(bp, entity, edit), bp, 1))
    ptr = f"/entities/{entity}/fields/total_amount"

    def required(before, after_):
        return {"seq": len(art["steps"]) + 1, "phase": 6, "kind": "field.set_property", "pointer": ptr, "impact": "data_shape",
                "ddlImpact": "none", "subject": {"kind": "field", "id": "total_amount", "parents": [{"kind": "entity", "id": entity}]},
                "reversible": True, "params": {"property": "/required", "before": before, "after": after_},
                "sourceOps": [ptr + "/required"]}

    art["steps"].append(required(False, True))
    art["inverse"]["steps"] = [dict(required(True, False), seq=1)] + [dict(s, seq=s["seq"] + 1) for s in art["inverse"]["steps"]]
    art = _seal(art)
    real = engine_backend.FrappeRuntimeBackend.execute_step

    def fail_last(self, *args, **kwargs):
        step = next((x for x in args if isinstance(x, dict) and "kind" in x), kwargs.get("step"))
        if step and step.get("kind") == "field.set_property" and step["params"].get("after") is True:
            raise engine_backend.FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(engine_backend.FrappeRuntimeBackend, "execute_step", fail_last)
    _, out = _run(a, art)
    assert (out["result"]["status"], out["result"]["site"]["state"]) == ("compensated", "ready"), out
    _trading_order_ok(a, doctype, _keys(bp, entity))
    assert "custom_zone" in _inv_engine(a, doctype)[2]


@pytest.mark.parametrize("entity", list(INVOICES))
def test_985_item4_trading_compiled_swap_only_moves_no_engine_field_and_places_ours_after_them(trading, entity):
    """The trading lists have fields of ours after the pair (`notes` and, on the sales invoice, the e-invoicing fields):
    a change that only swaps the two moves neither, places ours after the field the Blueprint now puts before them (so it
    writes an order), and its undo applies."""
    a, bp, compile_ = trading
    doctype = INVOICES[entity]
    v2 = _revise_entity(bp, entity, _swap)
    art = _compiled(compile_, v2, bp, 1)
    assert [s["kind"] for s in art["steps"]] == ["field.reorder"], art["steps"]
    _, out = _run(a, art)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _inv_engine(a, doctype)[1] is not None
    _trading_order_ok(a, doctype, _keys(v2, entity))
    back = _run(a, art, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    _trading_order_ok(a, doctype, _keys(bp, entity))
