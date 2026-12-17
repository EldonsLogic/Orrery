"""BPL-050 slice 1 (adapter side, ADR-0072 items 8 and 9, contracts/engine-adapter.md 9.3): the adapter keys option
elements by `value`, never by an `id` or an `order` they do not have, in `_walk`, the reorder, the quarantine and the
add or restore (which keeps the former index), the `order_equals` post-condition and the active-key check; the engine
backend refuses a kind it does not run in its final `else`. Offline: the in-memory adapter and the simulated runtime.
The engine writes for `option.*` and `*.reorder`, the 0.2 contract and the real bench are slice 2.
"""
from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from change_engine.adapter import frappe_backend as engine_backend
from change_engine.adapter.engine import _MISSING, ChangeEngineAdapter, _element_key, _segs, _walk
from change_engine.adapter.frappe_backend import FrappeBackendError, FrappeRuntimeBackend, FrappeSiteResolver
from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
from change_engine.tests.test_bpl_012_engine_adapter import _seal
from change_engine.tests.test_erp_046_component_binding import (
    _OPTS, _at_rev1_with_options, _option_add, _option_reorder, _option_values, _option_variant, apply, call, ctx,
    snapshot,
)

# Each option carries a decoy `id` and `order` that must never be used as its key (9.3: options are keyed by `value`).
def _options(*values):
    return [{"value": v, "id": f"decoy_{i}", "order": 100 + i, "labels": {"en": v, "ar": v}} for i, v in enumerate(values)]


def _site(*values, field_id="unit"):
    config = {"entities": [{"id": "item", "fields": [{"id": field_id, "type": "select", "options": _options(*values)}]}]}
    return SimpleNamespace(config=config, retained={})


def _vals(site):
    return [o["value"] for o in site.config["entities"][0]["fields"][0]["options"]]


def _runner(site):
    adapter = ChangeEngineAdapter(test_hooks=True)
    return lambda step: adapter._exec(site, step, persist_storage=False)  # noqa: E731


def _opt_step(kind, order=None, definition=None, ptr="/entities/item/fields/unit/options"):
    params = {k: v for k, v in (("order", order), ("definition", definition)) if v is not None}
    return {"kind": kind, "pointer": ptr, "params": params}


def test_element_key_options_by_value_everything_else_by_id_then_order():
    opt = {"value": "piece", "id": "decoy", "order": 3}
    assert _element_key("options", opt) == _element_key("option.add", opt) == _element_key("option.reorder", opt) == "piece"
    assert _element_key("fields", {"id": "unit", "value": "x"}) == _element_key("field.add", {"id": "unit"}) == "unit"
    assert _element_key("steps", {"order": 2}) == "2"
    # no usable key: an option without a string `value` has none, never the string "None"
    assert _element_key("options", {"id": "decoy"}) is None and _element_key("options", {"value": 7}) is None
    assert _element_key("options", "piece") is None and _element_key("fields", {}) is None


def test_walk_finds_an_option_by_value_not_by_id_or_order():
    site = _site("piece", "carton")
    base = _segs("/entities/item/fields/unit/options")
    assert _walk(site.config, base + ["carton"])["value"] == "carton"
    assert _walk(site.config, base + ["decoy_0"]) is _MISSING  # the decoy id is no key
    assert _walk(site.config, base + ["101"]) is _MISSING  # nor is the decoy order
    assert _walk(site.config, _segs("/entities/item/fields/unit"))["id"] == "unit"  # fields still by id


def test_exec_option_add_quarantine_and_restore_keep_value_keys_and_the_former_index():
    site = _site("piece", "carton", "pallet")
    run = _runner(site)
    run(_opt_step("option.quarantine", ptr="/entities/item/fields/unit/options/carton"))
    assert _vals(site) == ["piece", "pallet"]
    held = site.retained["/entities/item/fields/unit/options/carton"]
    assert held["state"] == "quarantined" and held["index"] == 1 and held["definition"]["value"] == "carton"
    # a new option is appended; the quarantined one is put back at its former index (ADR-0072 item 5)
    run(_opt_step("option.add", definition={"value": "box"}, ptr="/entities/item/fields/unit/options/box"))
    assert _vals(site) == ["piece", "pallet", "box"]
    run(_opt_step("option.add", definition={"value": "carton"}, ptr="/entities/item/fields/unit/options/carton"))
    assert _vals(site) == ["piece", "carton", "pallet", "box"] and site.retained == {}
    # adding a value that is already active replaces it in place, by value
    run(_opt_step("option.add", definition={"value": "pallet", "labels": {"en": "P"}},
                  ptr="/entities/item/fields/unit/options/pallet"))
    assert _vals(site) == ["piece", "carton", "pallet", "box"]
    assert site.config["entities"][0]["fields"][0]["options"][2] == {"value": "pallet", "labels": {"en": "P"}}


def test_exec_option_reorder_sorts_by_value_and_a_stray_key_raises():
    site = _site("piece", "carton", "pallet")
    run = _runner(site)
    run(_opt_step("option.reorder", order=["pallet", "piece", "carton"]))
    assert _vals(site) == ["pallet", "piece", "carton"]
    with pytest.raises(ValueError):  # a key outside `order`: the trial run fails, the plan says definition_conflict
        run(_opt_step("option.reorder", order=["pallet", "piece"]))


def test_order_equals_post_condition_on_an_option_list_is_keyed_by_value():
    adapter = ChangeEngineAdapter(test_hooks=True)
    site = _site("piece", "carton")
    doc = {"sections": {"settings": {}, "entities": site.config["entities"]}}
    pc = {"id": "pc1", "pointer": "/entities/item/fields/unit/options", "check": "order_equals", "expected": ["piece", "carton"]}
    assert adapter._evaluate_pc(doc, {}, pc) is True
    assert adapter._evaluate_pc(doc, {}, dict(pc, expected=["carton", "piece"])) is False
    assert adapter._evaluate_pc(doc, {}, dict(pc, expected=["decoy_0", "decoy_1"])) is False  # never the decoy ids
    fields = {"id": "pc2", "pointer": "/entities/item/fields", "check": "order_equals", "expected": ["unit"]}
    assert adapter._evaluate_pc(doc, {}, fields) is True  # fields stay keyed by id


@pytest.mark.parametrize("order,expected", [
    (["carton", "piece"], True), (["piece"], False), (["piece", "carton", "ghost"], False),
    (["piece", "piece"], False), (["decoy_0", "decoy_1"], False), ([], False), ("piece", False),
])
def test_the_active_key_check_for_an_option_list_uses_values_each_once(order, expected):
    site = _site("piece", "carton")
    step = {"kind": "option.reorder", "pointer": "/entities/item/fields/unit/options", "params": {"order": order}}
    assert ChangeEngineAdapter._order_is_active(site, step) is expected


def test_the_active_key_check_fails_closed_on_an_element_without_a_key_and_on_a_field_list_too():
    site = SimpleNamespace(config={"entities": [{"id": "item", "fields": [{"id": "a"}, {"id": "b"}, "not a field"]}]})
    step = {"kind": "field.reorder", "pointer": "/entities/item/fields", "params": {"order": ["a", "b"]}}
    assert ChangeEngineAdapter._order_is_active(site, step) is False  # an element with no key is never "active"
    site.config["entities"][0]["fields"].pop()
    assert ChangeEngineAdapter._order_is_active(site, step) is True
    assert ChangeEngineAdapter._order_is_active(site, dict(step, params={"order": ["a", "a"]})) is False


def _inverse_of_add_and_reorder(art, inverse_order=None):
    """The inverse the compiler emits for option.add zz_new + its derived reorder: the derived reorder back to the base
    order (plus the added key, still active), then the quarantine (ADR-0072 item 6)."""
    base = inverse_order or ["company", "individual", "government", "zz_new"]
    inv_reorder = _option_reorder(base, derived=True)
    inv_reorder.update(seq=1, derivedFrom=[_OPTS + "/zz_new"])
    quarantine = {"seq": 2, "phase": 15, "kind": "option.quarantine", "subject": _option_add()["subject"],
                  "pointer": _OPTS + "/zz_new", "impact": "config", "ddlImpact": "none", "reversible": True,
                  "params": {"definition": _option_add()["params"]["definition"]}, "sourceOps": [_OPTS + "/zz_new"]}
    art = copy.deepcopy(art)
    art["inverse"]["steps"], art["inverse"]["postConditions"] = [inv_reorder, quarantine], []
    return _seal(art)


def test_the_in_memory_adapter_applies_rolls_back_and_re_applies_an_option_add_in_target_order():
    a = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(a)
    forward = _inverse_of_add_and_reorder(_option_variant(
        _option_add(), _option_reorder(["zz_new", "company", "individual", "government"], derived=True)))
    assert apply(a, forward)["result"]["status"] == "applied"
    assert _option_values(a) == ["zz_new", "company", "individual", "government"]
    out = call(a, "rollback", forward)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _option_values(a) == ["company", "individual", "government"]
    retained = a.call("export_config", ctx(), {})["result"]["retained"]
    assert retained == [{"pointer": _OPTS + "/zz_new", "state": "quarantined"}]
    # applying the forward again restores the quarantined option (former index), then the derived reorder fixes the order
    again = apply(a, forward)
    assert again["ok"] and again["result"]["status"] == "applied", again
    assert _option_values(a) == ["zz_new", "company", "individual", "government"]
    assert a.call("export_config", ctx(), {})["result"]["retained"] == []


@pytest.mark.parametrize("inverse_order", [["company", "individual", "zz_new"], ["company", "individual", "government", "zz_new", "ghost"]],
                         ids=["a_key_dropped", "an_unknown_key"])
def test_a_rollback_whose_inverse_reorder_is_not_exactly_the_active_keys_is_refused_with_no_effect(inverse_order):
    """9.4 item 6 on the rollback side: the inverse is checked like the forward (the active keys when it runs: the four
    options, the added one still active before the quarantine), so a wrong inverse never half-rolls-back."""
    a = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(a)
    forward = _inverse_of_add_and_reorder(_option_variant(
        _option_add(), _option_reorder(["zz_new", "company", "individual", "government"], derived=True)), inverse_order)
    assert apply(a, forward)["result"]["status"] == "applied"
    before = snapshot(a)
    out = call(a, "rollback", forward)
    assert out["ok"] and out["result"]["status"] == "rejected", out
    assert out["result"]["error"]["code"] == "plan_rejected" and out["result"]["error"]["details"]["reasonCode"] == "definition_conflict", out
    assert snapshot(a) == before and _option_values(a) == ["zz_new", "company", "individual", "government"]


# ------------------------------------------------------------------ review round 1 (M1, L1, L2, L3)
_UNIT = "/entities/item/fields/unit/options"


def _judge_opt(site, kind, ptr, subject_id="__same__", definition=None, order=None):
    """`_judge` of one hand-built option step (the in-memory adapter has no engine backend); the subject is the option."""
    sid = ptr.rsplit("/", 1)[-1] if subject_id == "__same__" else subject_id
    subject = {"kind": "option", "id": sid, "parents": [{"kind": "entity", "id": "item"}, {"kind": "field", "id": "unit"}]}
    if subject_id is None:
        subject = {"kind": "option", "parents": subject["parents"]}
    params = {k: v for k, v in (("definition", definition), ("order", order)) if v is not None}
    step = {"kind": kind, "pointer": ptr, "subject": subject, "params": params, "ddlImpact": "none"}
    return ChangeEngineAdapter(test_hooks=True)._judge(_site("piece", "carton"), step, {"item"})


def test_option_add_with_a_value_that_differs_from_its_pointer_is_a_definition_conflict():
    """9.3: the last pointer segment, `subject.id` and `definition.value` are one key. Else `zz_new` would add a second
    active `piece`."""
    ok = _judge_opt(None, "option.add", _UNIT + "/zz_new", definition={"value": "zz_new"})
    assert ok[:2] == ("ok", None)
    bad = _judge_opt(None, "option.add", _UNIT + "/zz_new", definition={"value": "piece"})
    assert bad[:2] == ("blocked", "definition_conflict")
    for definition in ({}, {"value": 7}, {"id": "zz_new"}, "zz_new", None):
        assert _judge_opt(None, "option.add", _UNIT + "/zz_new", definition=definition)[:2] == ("blocked", "definition_conflict")


def test_option_add_and_quarantine_with_a_subject_id_that_differs_from_the_pointer_are_a_definition_conflict():
    assert _judge_opt(None, "option.add", _UNIT + "/zz_new", subject_id="piece", definition={"value": "zz_new"})[:2] == (
        "blocked", "definition_conflict")
    assert _judge_opt(None, "option.quarantine", _UNIT + "/carton", subject_id="piece")[:2] == ("blocked", "definition_conflict")
    # the matching subject is judged as before; a step with no subject id is not refused for it
    assert _judge_opt(None, "option.quarantine", _UNIT + "/carton")[:2] == ("ok", None)
    assert _judge_opt(None, "option.quarantine", _UNIT + "/carton", subject_id=None)[:2] == ("ok", None)


def test_option_reorder_with_a_subject_id_that_is_not_the_field_is_a_definition_conflict():
    subject = {"kind": "field", "id": "other", "parents": [{"kind": "entity", "id": "item"}]}
    step = {"kind": "option.reorder", "pointer": _UNIT, "subject": subject, "ddlImpact": "none",
            "params": {"order": ["carton", "piece"]}}
    adapter = ChangeEngineAdapter(test_hooks=True)
    assert adapter._judge(_site("piece", "carton"), step, {"item"})[:2] == ("blocked", "definition_conflict")
    step["subject"] = dict(subject, id="unit")
    assert adapter._judge(_site("piece", "carton"), step, {"item"})[:2] == ("ok", None)


def test_through_the_adapter_a_mismatched_option_add_or_quarantine_is_blocked_with_no_effect():
    a = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(a)
    wrong_value = _option_add()
    wrong_value["params"]["definition"]["value"] = "company"  # pointer `.../zz_new`, value of an active option
    wrong_subject = _option_add()
    wrong_subject["subject"]["id"] = "company"
    before = snapshot(a)
    for step in (wrong_value, wrong_subject):
        plan = call(a, "plan", _option_variant(step))["result"]
        assert plan["steps"][0]["disposition"] == "blocked" and plan["steps"][0]["reasonCode"] == "definition_conflict", plan
        out = call(a, "apply", _option_variant(step), token=plan.get("planToken"))
        assert out["result"]["status"] == "rejected", out
        assert snapshot(a) == before and _option_values(a) == ["company", "individual", "government"]


def test_a_restore_never_inserts_a_value_that_is_already_active():
    """L1: a value quarantined and later made active again (for example by a `field.set_property /options`) is retained
    AND active; `option.add` of it must refuse `subject_exists`, never put a second copy in."""
    adapter = ChangeEngineAdapter(test_hooks=True)
    site = _site("piece", "carton", "pallet")
    run = _runner(site)
    run(_opt_step("option.quarantine", ptr=_UNIT + "/carton"))
    held = site.retained[_UNIT + "/carton"]
    site.config["entities"][0]["fields"][0]["options"].append(copy.deepcopy(held["definition"]))  # active again
    step = {"kind": "option.add", "pointer": _UNIT + "/carton", "ddlImpact": "none", "params": {"definition": held["definition"]},
            "subject": {"kind": "option", "id": "carton", "parents": [{"kind": "entity", "id": "item"}, {"kind": "field", "id": "unit"}]}}
    assert adapter._judge(site, step, {"item"})[:2] == ("blocked", "subject_exists")
    # with no active copy the same step is a plain restore
    site.config["entities"][0]["fields"][0]["options"].pop()
    assert adapter._judge(site, step, {"item"})[:2] == ("ok", None)


@pytest.mark.parametrize("order,keys", [(["a", "a"], ["a", "a"]), (["a", "b"], ["a", "a"]), (["a", "a"], ["a", "b"])])
def test_the_active_key_check_enforces_each_key_once_in_either_list(order, keys):
    """L2: sorted-list equality alone accepts `[a, a]` against a list that holds `a` twice."""
    site = SimpleNamespace(config={"entities": [{"id": "item", "fields": [{"id": "u", "type": "select",
                                   "options": [{"value": k} for k in keys]}]}]})
    step = {"kind": "option.reorder", "pointer": "/entities/item/fields/u/options", "params": {"order": order}}
    assert ChangeEngineAdapter._order_is_active(site, step) is False


def test_apply_of_a_middle_option_removal_then_rollback_restores_it_at_its_former_index():
    """L3, end to end: option.quarantine of the middle option, then a rollback (the inverse is the restoring add)."""
    a = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(a)
    subject = {"kind": "option", "id": "individual", "parents": _option_add()["subject"]["parents"]}
    definition = {"value": "individual", "labels": {"ar": "individual", "en": "individual"}}
    removal = {"seq": 1, "phase": 15, "kind": "option.quarantine", "subject": subject, "pointer": _OPTS + "/individual",
               "impact": "config", "ddlImpact": "none", "reversible": True, "params": {"definition": definition},
               "sourceOps": [_OPTS + "/individual"]}
    restore = dict(removal, phase=5, kind="option.add")
    art = _option_variant(removal)
    art = copy.deepcopy(art)
    art["inverse"]["steps"], art["inverse"]["postConditions"] = [restore], []
    art = _seal(art)
    assert apply(a, art)["result"]["status"] == "applied"
    assert _option_values(a) == ["company", "government"]
    assert a.call("export_config", ctx(), {})["result"]["retained"] == [{"pointer": _OPTS + "/individual", "state": "quarantined"}]
    out = call(a, "rollback", art)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _option_values(a) == ["company", "individual", "government"]  # the former index (1), not appended
    assert a.call("export_config", ctx(), {})["result"]["retained"] == []


# ------------------------------------------------------------------ the engine backend fails closed on an unknown kind
@pytest.fixture
def engine_env(monkeypatch):
    monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, "test")


def _backend():
    sim = SimulatedFrappeRuntime()
    sim.ensure_site("alpha.localhost")
    return FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={"t_alpha": "alpha.localhost"}),
                                frappe_factory=lambda: sim, auto_create_sites=True, offline_ddl_simulator=True), sim


@pytest.mark.parametrize("kind", ["made.up", "option.add", "option.reorder", "option.quarantine", "field.reorder", 7, None])
def test_the_final_else_refuses_a_kind_the_branches_do_not_run_even_if_the_first_check_is_bypassed(kind, engine_env, monkeypatch):
    """The first line (`accepts_step_kind`, before a session) is forced open here, so only the closing `else` of
    `execute_step` stands between the step and a silent success: it must raise, never return."""
    backend, sim = _backend()
    monkeypatch.setattr(backend, "accepts_step_kind", lambda _kind: True)
    step = {"seq": 1, "kind": kind, "pointer": _OPTS + "/zz_new", "subject": {"kind": "option", "id": "zz_new"},
            "params": {"definition": {"value": "zz_new"}, "order": ["zz_new"]}}
    with pytest.raises(FrappeBackendError) as err:
        backend.execute_step("t_alpha", step)
    assert (err.value.code, err.value.details, err.value.side_effect_free) == (
        "plan_rejected", {"reasonCode": "unsupported_step_kind"}, True)


def test_an_option_or_reorder_step_never_reports_applied_on_the_engine_adapter(engine_env):
    """Slice 2 owns the engine writes (see the module docstring): until then the engine adapter refuses the kinds at plan
    and at apply, with the in-memory adapter now running them (so the refusal here is the backend's, not a bug's)."""
    from change_engine.adapter.harness import make_frappe_adapter

    for steps in ((_option_add(),), (_option_reorder(["company", "individual", "government"]),)):
        a = make_frappe_adapter(simulated=True, test_hooks=True)
        _at_rev1_with_options(a)
        art = _option_variant(*steps)
        first = call(a, "plan", art)["result"]
        assert first["verdict"] == "rejected" and first["steps"][0]["reasonCode"] == "unsupported_step_kind", first
        before = a.call("export_config", ctx(), {})["result"]["exportHash"]
        out = call(a, "apply", art, token=first["planToken"])
        assert out["ok"] and out["result"]["status"] == "rejected", out
        assert a.call("export_config", ctx(), {})["result"]["exportHash"] == before
