"""BPL-033, #985 items 27, 28 and 6: a field order change that applied can be taken back when a person put a field of
their own after one of ours; when it could not be, the plan refuses it before any write.

Item 28 (and 6): the placement keeps the field of ours that carries a person's field and moves our others around it.
Item 27: the plan places the stored inverse's reorder on the order the forward would leave, and refuses the change when
the undo could not place it. Offline, on the simulated engine (its field sort copies the engine's own rules).
"""
from __future__ import annotations

import copy
import json
import sys

import pytest

from change_engine.adapter import frappe_backend as engine_backend
from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
from change_engine.api.endpoints import FrappeDeploymentAdapter, revert_configuration_change
from change_engine.guarded_apply.schema_reconciler import DurableEvidenceError
from change_engine.guarded_apply.report_engine import execute_report_deployment
from change_engine.tests.test_bpl_012_engine_adapter import _seal
from change_engine.tests.test_bpl_033_slice5b_field_order import (  # noqa: F401 - engine_env is an autouse fixture
    LIST, V1, _compiled, _engine, _forward_add, _h2_chain_1, _hand_field, _hand_order, _new, _reorder, _revise, _run, _site,
    engine_env)
from change_engine.tests.test_erp_046_component_binding import bound, call, snapshot

V2 = ["customer_name", "vat_number", "zone", "phone", "credit_limit"]  # V1 after the first add


def _move(before, after, rev, fail_later=False):
    """A change that only reorders the Customer list from `before` to `after` (its inverse the other way); with
    `fail_later`, a later step on `phone` that the test makes fail after the reorder was written."""
    art = copy.deepcopy(bound())
    base = {"hash": "sha256:" + f"{rev:x}" * 64, "revision": rev} if rev > 1 else art["blueprint"]["base"]
    target = {"hash": "sha256:" + f"{rev + 1:x}" * 64, "revision": rev + 1}
    art["blueprint"].update(base=base, target=target)
    art["steps"], art["postConditions"] = [_reorder(after, before, "phone", seq=1)], []
    art["inverse"]["blueprint"].update(base=target, target=base)
    art["inverse"]["steps"], art["inverse"]["postConditions"] = [_reorder(before, after, "phone", seq=1)], []
    if fail_later:
        ptr = f"{LIST}/phone"
        req = {"seq": 2, "phase": 6, "kind": "field.set_property", "pointer": ptr, "impact": "data_shape",
               "ddlImpact": "none", "subject": {"kind": "field", "id": "phone", "parents": [{"kind": "entity", "id": "customer"}]},
               "reversible": True, "params": {"property": "/required", "before": False, "after": True},
               "sourceOps": [ptr + "/required"]}
        art["steps"].append(req)
        back = dict(req, seq=1, params={"property": "/required", "before": True, "after": False})
        art["inverse"]["steps"] = [back, dict(art["inverse"]["steps"][0], seq=2)]
    return _seal(art)


def _fail_required(monkeypatch):
    real = engine_backend.FrappeRuntimeBackend.execute_step

    def fail(self, *args, **kwargs):
        step = next((x for x in args if isinstance(x, dict) and "kind" in x), kwargs.get("step"))
        if step and step.get("kind") == "field.set_property" and step["params"].get("after") is True:
            raise engine_backend.FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(engine_backend.FrappeRuntimeBackend, "execute_step", fail)


def _after(names, anchor):
    return names[names.index(anchor) + 1]


def _at_v2_with_a_note_after(anchor):
    a = _site()
    assert _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]["result"]["status"] == "applied"
    _hand_field(a, "custom_note", anchor)
    assert _after(_engine(a)[0], anchor) == "custom_note"
    return a


# ------------------------------------------------------------------ item 28: a swap of two of ours
def test_28_a_swap_of_two_of_ours_with_a_person_s_field_after_one_applies_and_goes_back():
    """Ours stand zone, phone and a person's `custom_note` after phone. The swap applies; before the fix its undo was
    refused (it kept zone and had to move phone with the note on it). Now phone stays and zone moves around it."""
    a = _at_v2_with_a_note_after("custom_phone")
    swapped = ["customer_name", "vat_number", "phone", "zone", "credit_limit"]
    art = _move(V2, swapped, 2)
    plan, out = _run(a, art)
    assert out["result"]["status"] == "applied", (out["result"].get("error"), out["result"]["steps"], plan["steps"])
    assert _after(_engine(a)[0], "custom_phone") == "custom_note"
    back = _run(a, art, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    names = _engine(a)[0]
    assert [n for n in names if n in {"custom_vat_number", "custom_zone", "custom_phone", "custom_credit_limit"}] == [
        "custom_vat_number", "custom_zone", "custom_phone", "custom_credit_limit"]
    assert _after(names, "custom_phone") == "custom_note"


def test_28_the_swap_with_a_failing_later_step_goes_back_clean(monkeypatch):
    a = _at_v2_with_a_note_after("custom_phone")
    before = _engine(a)[0]
    _fail_required(monkeypatch)
    plan, out = _run(a, _move(V2, ["customer_name", "vat_number", "phone", "zone", "credit_limit"], 2, fail_later=True))
    assert (out["result"]["status"], out["result"]["site"]["state"]) == ("compensated", "ready"), out
    names = _engine(a)[0]
    assert [n for n in names if n in before] == before and _after(names, "custom_phone") == "custom_note"


# ------------------------------------------------------------------ item 6: a person's field after the added one
def test_6_the_undo_of_an_add_with_a_person_s_field_after_the_new_field_applies():
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    _hand_field(a, "custom_note", "custom_zone")
    back = _run(a, fwd, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back
    names, _, hidden = _engine(a)
    assert _after(names, "custom_zone") == "custom_note" and "custom_zone" in hidden


# ------------------------------------------------------------------ item 27: the undo is placed at plan
def test_27_a_change_whose_undo_must_move_a_carrier_across_an_engine_field_is_refused_at_plan():
    """Before our first write ours stand at the top, above the engine's own `customer_name`, and a person inserted
    `custom_note` after `custom_vat_number`. A change that puts the Blueprint in the order the engine shows writes
    nothing; its undo would have to move vat_number (with the note on it) past customer_name, which never moves. Before
    the fix the change applied and its undo was refused. Now the plan refuses it, and nothing is written."""
    a = _site()
    _hand_field(a, "custom_note", "custom_vat_number")
    as_shown = ["credit_limit", "phone", "vat_number", "customer_name"]
    art = _move(V1, as_shown, 1)
    engine_before, site_before = _engine(a), snapshot(a)
    plan = call(a, "plan", art)["result"]
    assert (plan["steps"][0]["disposition"], plan["steps"][0]["reasonCode"]) == ("blocked", "definition_conflict"), plan
    assert plan["verdict"] == "rejected"
    assert _engine(a) == engine_before and snapshot(a) == site_before


def test_27_the_same_change_with_no_person_s_field_applies_and_goes_back():
    a = _site()
    art = _move(V1, ["credit_limit", "phone", "vat_number", "customer_name"], 1)
    assert _run(a, art)[1]["result"]["status"] == "applied"
    back = _run(a, art, "rollback")
    assert back["ok"] and back["result"]["status"] == "applied", back


def test_27_an_inverse_reorder_on_a_list_the_forward_does_not_reorder_marks_the_first_step():
    a = _site()
    _hand_field(a, "custom_note", "custom_vat_number")
    inv = [_reorder(V1, V1, "phone", seq=1)]
    assert a.frappe_backend.field_order_refusals("t_alpha", [{"kind": "field.set_property"}], inv) == {0: "definition_conflict"}
    assert a.frappe_backend.field_order_refusals("t_alpha", [{"kind": "field.set_property"}], []) == {}


def test_27_eldon_s_case_after_chain_1_a_change_that_writes_and_whose_undo_cannot_go_back_is_refused_at_plan():
    """#985 item 27 as reported: chain 1 (remove vat_number, add route, undo, undo) leaves vat_number before the engine's
    own customer_name; a person inserts `custom_note` after it; the Blueprint then puts vat_number where it stands and
    adds a field. The forward writes (the add); its undo would have to move vat_number, with the note, past
    customer_name. Before the fix it applied, and its undo, or a failing later step, could not go back."""
    a = _site()
    bp, compile_ = _h2_chain_1(a)
    assert _engine(a)[0][:2] == ["custom_vat_number", "customer_name"]
    _hand_field(a, "custom_note", "custom_vat_number")

    def where_it_stands_and_add(fs):
        fs.insert(0, fs.pop(1))  # vat_number first, as on the engine
        fs.insert(2, _new("zone"))

    art = _compiled(compile_, _revise(bp, where_it_stands_and_add), bp, 1)
    assert [s["kind"] for s in art["steps"]] == ["field.add", "field.reorder"], art["steps"]
    engine_before, site_before = _engine(a), snapshot(a)
    plan = call(a, "plan", art)["result"]
    assert [(s["disposition"], s.get("reasonCode")) for s in plan["steps"]] == [
        ("ok", None), ("blocked", "definition_conflict")], plan
    assert _engine(a) == engine_before and snapshot(a) == site_before


def test_15_a_field_the_engine_no_longer_holds_reads_subject_missing_not_a_conflict():
    a = _site()
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = f.current_site_db().rows["tabCustom Field"]
        rows.pop(next(k for k, r in rows.items() if r.get("dt") == "Customer" and r.get("fieldname") == "custom_phone"))
        f.db.commit()
    plan = call(a, "plan", _move(V1, ["customer_name", "phone", "vat_number", "credit_limit"], 1))["result"]
    assert (plan["steps"][0]["disposition"], plan["steps"][0]["reasonCode"]) == ("blocked", "subject_missing"), plan


# ------------------------------------------------------------------ #985 items 10, 11, 13: one test per rule
def _stamps(a):
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        return a.frappe_backend._field_order_stamps(f, "t_alpha", "Customer")


def test_10_a_field_order_row_with_no_value_is_never_read_as_none():
    a = _site()
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.current_site_db().rows["tabProperty Setter"]["Customer-main-field_order"] = {
            "name": "Customer-main-field_order", "doc_type": "Customer", "doctype_or_field": "DocType",
            "property": "field_order", "value": None}
        with pytest.raises(engine_backend.FieldOrderRowConflict):
            engine_backend.read_field_order(f, "Customer")


def test_10_a_setter_that_does_not_read_back_as_written_is_never_stamped(monkeypatch):
    real = SimulatedFrappeRuntime.make_property_setter

    def other_spelling(self, args=None, **kwargs):
        if isinstance(args, dict) and args.get("property") == "field_order":
            args = {**args, "value": json.dumps(json.loads(args["value"]), indent=1)}  # same order, other text
        return real(self, args, **kwargs)

    monkeypatch.setattr(SimulatedFrappeRuntime, "make_property_setter", other_spelling)
    a = _site()
    out = _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]
    assert out["result"]["status"] != "applied", out
    assert _stamps(a) == []


def test_10_a_stamp_with_no_place_taken_under_the_locks_is_never_stored(monkeypatch):
    real = engine_backend.FrappeRuntimeBackend._field_order_last
    monkeypatch.setattr(engine_backend.FrappeRuntimeBackend, "_field_order_last",
                        lambda self, *args: (real(self, *args)[0], "1"))
    a = _site()
    out = _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]
    assert out["result"]["status"] != "applied", out
    assert _stamps(a) == []


def test_11_locks_lost_before_the_field_order_write_write_nothing(monkeypatch):
    real_guard = FrappeDeploymentAdapter._require_guarded_write

    def guard(self):
        if sys._getframe(1).f_code.co_name == "apply_property_setter":
            raise DurableEvidenceError("a lock was lost")
        return real_guard(self)

    monkeypatch.setattr(FrappeDeploymentAdapter, "_require_guarded_write", guard)
    a = _site()
    out = _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]
    assert out["result"]["status"] != "applied", out
    assert _engine(a)[1] is None and _stamps(a) == []


def test_11_locks_lost_during_the_field_order_write_are_never_committed_as_applied(monkeypatch):
    real_set, real_guard = SimulatedFrappeRuntime.make_property_setter, FrappeDeploymentAdapter._require_guarded_write
    wrote: list[bool] = []

    def mark(self, args=None, **kwargs):
        if isinstance(args, dict) and args.get("property") == "field_order":
            wrote.append(True)
        return real_set(self, args, **kwargs)

    def guard(self):
        if wrote and sys._getframe(1).f_code.co_name == "apply_property_setter":
            raise DurableEvidenceError("a lock was lost")
        return real_guard(self)

    monkeypatch.setattr(SimulatedFrappeRuntime, "make_property_setter", mark)
    monkeypatch.setattr(FrappeDeploymentAdapter, "_require_guarded_write", guard)
    a = _site()
    out = _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]
    assert wrote and out["result"]["status"] != "applied", out
    assert _stamps(a) == []


@pytest.mark.parametrize("dep_id,prop", [("dep_fo_abc", None), ("dep_x1", "field_order")],
                         ids=["a_field_order_id_alone", "a_field_order_record_alone"])
def test_13_the_revert_endpoint_refuses_a_field_order_change_by_its_id_or_by_its_record(dep_id, prop):
    adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
    report = {"report_name": "r13", "ref_doctype": "Sales Invoice", "columns": [{"fieldname": "name"}], "roles": ["Accounts User"]}
    assert execute_report_deployment(adapter, dep_id, "site_a", "Sales Invoice", report, user_roles=["System Manager"])[
        "status"] == "APPLIED"
    if prop:
        adapter.audit_journal[dep_id]["property_name"] = prop
    kept = json.dumps(adapter.reports, sort_keys=True)
    rb = revert_configuration_change(dep_id, adapter=adapter, caller_roles=["System Manager"])
    assert (rb["status"], rb["reason_code"]) == ("REJECTED", "adapter_rollback_only"), rb
    assert adapter.audit_journal[dep_id]["status"] == "APPLIED" and json.dumps(adapter.reports, sort_keys=True) == kept


@pytest.mark.parametrize("site,doctype,fieldname", [("t_other", "Customer", ""), ("t_alpha", "customer", ""),
                                                    ("t_alpha", "Customer", "custom_zone")],
                         ids=["another_site", "another_type_spelling", "a_field_row"])
def test_13_a_stamp_row_of_another_site_type_or_field_is_never_our_last_order(site, doctype, fieldname):
    a = _site()
    assert _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]["result"]["status"] == "applied"
    be = a.frappe_backend
    with be._site_session("t_alpha") as (f, _):
        ours = be._field_order_last(f, "t_alpha", "Customer")
        real_sql = f.db.sql

        def sql(query, *args, **kwargs):
            rows = list(real_sql(query, *args, **kwargs) or [])
            if "outcome_json" in str(query):  # the stamp read: the SQL only narrows, so a forged row must not count
                rows.append(("dep_fo_" + "f" * 32, "APPLIED", json.dumps({"value": "[]", "fieldOrderSeq": 99}),
                             site, doctype, fieldname))
            return rows

        f.db.sql = sql
        try:
            assert be._field_order_last(f, "t_alpha", "Customer") == ours
        finally:
            del f.db.sql


def test_10_a_setter_changed_between_the_writer_s_read_back_and_the_stamp_is_never_stamped(monkeypatch):
    """The writer read its value back; a save lands before the final outcome is stored: the stamp is refused."""
    real = engine_backend._FieldDeploymentAdapter.persist_final_outcome_and_audit

    def save_first(self, deployment_id, outcome_record):
        if str(deployment_id).startswith(engine_backend.FIELD_ORDER_DEPLOYMENT_PREFIX) and (
                (outcome_record.get("outcome") or {}).get("status") == "APPLIED"):
            row = self._frappe.current_site_db().rows["tabProperty Setter"]["Customer-main-field_order"]
            row["value"] = json.dumps(json.loads(row["value"]), indent=1)  # same order, another text
        return real(self, deployment_id, outcome_record)

    monkeypatch.setattr(engine_backend._FieldDeploymentAdapter, "persist_final_outcome_and_audit", save_first)
    a = _site()
    out = _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]
    assert out["result"]["status"] != "applied", out
    assert _stamps(a) == []


def test_13_on_a_type_we_made_its_own_fields_are_ours_to_move_never_kept_as_the_engine_s(monkeypatch):
    a = _site()
    monkeypatch.setattr(type(a.frappe_backend), "_adapter_owns_doctype", lambda self, f, doctype: doctype == "Customer")
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        _, new, _, _ = a.frappe_backend._field_order_plan(
            f, "t_alpha", _reorder(["tax_id", "customer_name"], ["customer_name", "tax_id"], "phone"), set())
    assert new is not None and new.index("tax_id") < new.index("customer_name"), new


@pytest.mark.parametrize("stamped", [False, True], ids=["before_our_first_write", "after_it"])
def test_27_the_order_the_plan_projects_is_the_order_the_engine_shows_after_the_apply(stamped):
    """The inverse is judged on this projection: the forward's adds at the top of the type, then placed by its reorder,
    and our order saved by then."""
    a = _site()
    keys, rev = V1, 1
    if stamped:
        assert _run(a, _forward_add(V1, "zone", 2, 1)[0])[1]["result"]["status"] == "applied"
        keys, rev = V2, 2
        _hand_field(a, "custom_note", "custom_phone")  # before our first write it would refuse the change (all move)
    fwd, _ = _forward_add(keys, "area", 1, rev)
    be = a.frappe_backend
    with be._site_session("t_alpha") as (f, _):
        made, state = {}, {}
        for step in fwd["steps"]:
            if step["kind"] == "field.add":
                made[be._step_field(step)] = None
            if step["kind"] == "field.reorder":
                be._field_order_project(f, "t_alpha", step, made, state)
    assert _run(a, fwd)[1]["result"]["status"] == "applied"
    assert state["Customer"] == (_engine(a)[0], True)


def test_27_an_undo_that_names_a_field_nobody_adds_is_a_conflict_of_the_change():
    a = _site()
    inv = [_reorder(V1 + ["ghost"], V1 + ["ghost"], "phone", seq=1)]
    assert a.frappe_backend.field_order_refusals("t_alpha", [{"kind": "field.set_property"}], inv) == {0: "definition_conflict"}


# ------------------------------------------------------------------ #1055 fix round 1: the step the plan blames
def _other_type_reorder(seq):
    """A reorder of Supplier that names a field neither the engine holds nor a step adds: refused `subject_missing`."""
    ptr = "/entities/supplier/fields"
    return {"seq": seq, "phase": 6, "kind": "field.reorder", "pointer": ptr, "impact": "data_shape", "ddlImpact": "none",
            "subject": {"kind": "entity", "id": "supplier", "parents": []}, "reversible": True,
            "params": {"order": ["supplier_name", "ghost"], "previousOrder": ["ghost", "supplier_name"]}, "sourceOps": [],
            "derivedFrom": [f"{ptr}/ghost"]}


def test_1055_m1_a_refused_reorder_after_an_add_marks_its_own_step_with_its_own_reason():
    """Review M1: the forward reorder is itself refused (a Customer field gone from the engine). Its undo used to mark
    step 0, the innocent add, `definition_conflict`; the apply answer names the first blocked step."""
    a = _site()
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        rows = f.current_site_db().rows["tabCustom Field"]
        rows.pop(next(k for k, r in rows.items() if r.get("dt") == "Customer" and r.get("fieldname") == "custom_phone"))
        f.db.commit()
    plan = call(a, "plan", _forward_add(V1, "zone", 2, 1)[0])["result"]
    assert [(s["disposition"], s.get("reasonCode")) for s in plan["steps"]] == [
        ("ok", None), ("blocked", "subject_missing")], plan



def test_1055_eldon_a_field_added_after_a_person_saved_the_layout_answers_the_reorder_s_step():
    """Eldon's first Low on #1055: a person's layout save refuses the reorder; its undo then also marked step 1, so the
    plan blocked the innocent add and the apply answered step 1. Now only the reorder (seq 2) is named."""
    a = _site()
    fwd, _ = _forward_add(V1, "zone", 2, 1)
    token = call(a, "plan", fwd)["result"]["planToken"]
    names = _engine(a)[0]
    _hand_order(a, [names[1], names[0], *names[2:]])
    plan = call(a, "plan", fwd)["result"]
    assert [(s["disposition"], s.get("reasonCode")) for s in plan["steps"]] == [
        ("ok", None), ("blocked", "definition_conflict")], plan
    out = call(a, "apply", fwd, token=token)["result"]
    assert out["status"] == "rejected" and out["error"]["details"] == {"stepSeq": 2, "reasonCode": "definition_conflict"}, out

def test_1055_m1_two_types_only_the_second_reorder_refused_marks_only_it():
    a = _site()
    fwd = [_reorder(["credit_limit", "phone", "vat_number", "customer_name"], V1, "phone", seq=1), _other_type_reorder(2)]
    inv = [_other_type_reorder(1), _reorder(V1, fwd[0]["params"]["order"], "phone", seq=2)]
    assert a.frappe_backend.field_order_refusals("t_alpha", fwd, inv) == {1: "subject_missing"}


def test_1055_m1_a_refused_forward_never_hides_an_undo_refused_on_another_type():
    """The first type's undo cannot go back (test 27's case), the second type's forward is refused, and the inverse
    holds the second type's undo first: each step carries its own reason."""
    a = _site()
    _hand_field(a, "custom_note", "custom_vat_number")
    fwd = [_reorder(["credit_limit", "phone", "vat_number", "customer_name"], V1, "phone", seq=1), _other_type_reorder(2)]
    inv = [_other_type_reorder(1), _reorder(V1, fwd[0]["params"]["order"], "phone", seq=2)]
    assert a.frappe_backend.field_order_refusals("t_alpha", fwd, inv) == {0: "definition_conflict", 1: "subject_missing"}


def _set_required_with_inverse_reorder():
    """A change with one step (phone required) whose stored inverse also reorders the Customer list: only the inverse
    reorders, so the plan's forecast must still read it (engine.py, the `*inv_list` in its guard)."""
    art = copy.deepcopy(_move(V1, V1, 1, fail_later=True))
    req, back = art["steps"][1], art["inverse"]["steps"][0]
    art["steps"] = [dict(req, seq=1)]
    art["inverse"]["steps"] = [back, art["inverse"]["steps"][1]]
    return _seal(art)


@pytest.mark.parametrize("note", [False, True], ids=["no_person_s_field", "a_person_s_field_after_vat_number"])
def test_1055_l2_an_artifact_where_only_the_inverse_reorders_is_still_forecast_through_the_engine(note):
    a = _site()
    if note:
        _hand_field(a, "custom_note", "custom_vat_number")
    art = _set_required_with_inverse_reorder()
    assert [s["kind"] for s in art["steps"]] == ["field.set_property"]
    assert [s["kind"] for s in art["inverse"]["steps"]] == ["field.set_property", "field.reorder"]
    step = call(a, "plan", art)["result"]["steps"][0]
    if note:
        assert (step["disposition"], step["reasonCode"]) == ("blocked", "definition_conflict"), step
    else:  # the control: the step plans (gated, as a required field always is), so the block above is the forecast's
        assert step["disposition"] == "gated", step
