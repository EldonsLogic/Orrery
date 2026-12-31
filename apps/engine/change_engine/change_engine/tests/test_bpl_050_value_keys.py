"""BPL-050 slice 1 (adapter side, ADR-0072 items 8 and 9, contracts/engine-adapter.md 9.3): the adapter keys option
elements by `value`, never by an `id` or an `order` they do not have, in `_walk`, the reorder, the quarantine and the
add or restore (which keeps the former index), the `order_equals` post-condition and the active-key check; the engine
backend refuses a kind it does not run in its final `else`. Offline: the in-memory adapter and the simulated runtime.
Slice 2a (below, "the engine writes the option kinds"): the engine backend writes `option.*` in dev and test, on the
fake engine; `field.reorder` stays refused. The 0.2 contract and the real bench are slice 2b.
"""
from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from change_engine.adapter import frappe_backend as engine_backend
from change_engine.adapter.engine import _MISSING, ChangeEngineAdapter, _RestoreConflict, _element_key, _segs, _walk
from change_engine.adapter.frappe_backend import FrappeBackendError, FrappeRuntimeBackend, FrappeSiteResolver
from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
from change_engine.adapter.harness import make_frappe_adapter
from change_engine.tests.test_bpl_012_engine_adapter import _make_initial_build, _seal
from change_engine.tests.test_erp_046_component_binding import (
    _OPTS, _at_rev1_with_options, _option_add, _option_reorder, _option_values, _option_variant, apply, at_rev1, call,
    ctx, snapshot,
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
    # a restore gives the definition held (contract 5.6 restore rule; the compiler copies the Blueprint node verbatim,
    # ADR-0072 item 5): another one, here the value alone, is refused before any write and leaves the option aside
    with pytest.raises(_RestoreConflict):
        run(_opt_step("option.add", definition={"value": "carton"}, ptr="/entities/item/fields/unit/options/carton"))
    assert _vals(site) == ["piece", "pallet", "box"] and list(site.retained) == ["/entities/item/fields/unit/options/carton"]
    run(_opt_step("option.add", definition=copy.deepcopy(held["definition"]),
                  ptr="/entities/item/fields/unit/options/carton"))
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


@pytest.mark.parametrize("kind", ["made.up", "binding.add", 7, None])  # slice 5 B: field.reorder has its branch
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


# ------------------------------------------------------------------ slice 2a: the engine writes the option kinds
_TIER = "/entities/customer/fields/tier/options"
_FIELD = [{"kind": "entity", "id": "customer"}, {"kind": "field", "id": "tier"}]


def _engine_site(values=("gold", "silver", "bronze")):
    """The engine adapter on the fake engine, with `tier`: a select field this adapter added to Customer."""
    a = make_frappe_adapter(simulated=True, test_hooks=True)
    init = copy.deepcopy(_make_initial_build())
    init["steps"][0]["params"]["definition"]["fields"].append({"id": "tier", "type": "select", "labels": {"ar": "t", "en": "Tier"},
                                                               "options": [{"value": v, "labels": {"ar": v, "en": v}} for v in values]})
    at_rev1(a, site_class="sandbox", initial=_seal(init))
    return a


def _engine_values(a):
    """What the engine itself holds (never the adapter's document): the field's options, newline-joined."""
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        raw = f.get_meta("Customer").get_field("custom_tier").options
    return raw.split("\n") if raw else []


def _tier_values(a):
    export = a.call("export_config", ctx(), {})["result"]["export"]["sections"]
    customer = next(e for e in export["entities"] if e["id"] == "customer")
    return [o["value"] for o in next(f for f in customer["fields"] if f["id"] == "tier")["options"]]


def _t_add(value, kind="option.add", phase=5):
    return {"seq": 1, "phase": phase, "kind": kind, "subject": {"kind": "option", "id": value, "parents": _FIELD},
            "pointer": f"{_TIER}/{value}", "impact": "config", "ddlImpact": "none", "reversible": True,
            "params": {"definition": {"value": value, "labels": {"ar": value, "en": value}}}, "sourceOps": [f"{_TIER}/{value}"]}


def _t_quarantine(value):
    return _t_add(value, "option.quarantine", 15)


def _t_reorder(order, derived_from=()):
    step = {"seq": 1, "phase": 6, "kind": "option.reorder", "subject": {"kind": "field", "id": "tier", "parents": _FIELD[:1]},
            "pointer": _TIER, "impact": "config", "ddlImpact": "none", "reversible": True,
            "params": {"order": list(order), "previousOrder": list(order)}, "sourceOps": [] if derived_from else [_TIER]}
    if derived_from:
        step["derivedFrom"] = [f"{_TIER}/{v}" for v in derived_from]
    return step


def _t_art(steps, inverse=None):
    art = copy.deepcopy(_option_variant(*steps))
    if inverse is not None:
        art["inverse"]["steps"] = [dict(s, seq=i) for i, s in enumerate(copy.deepcopy(inverse), 1)]
        art["inverse"]["postConditions"] = []
    return _seal(art)


@pytest.mark.parametrize("steps,expected", [
    ((_t_add("platinum"), _t_reorder(["platinum", "gold", "silver", "bronze"], ["platinum"])),
     ["platinum", "gold", "silver", "bronze"]),
    ((_t_reorder(["bronze", "silver", "gold"]),), ["bronze", "silver", "gold"]),
    ((_t_quarantine("silver"),), ["gold", "bronze"]),
], ids=["add_and_derived_reorder", "reorder", "quarantine"])
def test_on_the_engine_each_option_kind_writes_the_field_options_by_value(steps, expected, engine_env):
    a = _engine_site()
    assert _engine_values(a) == ["gold", "silver", "bronze"]
    out = apply(a, _t_art(steps))
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _tier_values(a) == _engine_values(a) == expected


def test_on_the_engine_an_added_option_rolls_back_to_the_prior_order_and_re_applies(engine_env):
    a = _engine_site()
    fwd = _t_art([_t_add("platinum"), _t_reorder(["platinum", "gold", "silver", "bronze"], ["platinum"])],
                 inverse=[_t_reorder(["gold", "silver", "bronze", "platinum"], ["platinum"]), _t_quarantine("platinum")])
    assert apply(a, fwd)["result"]["status"] == "applied"
    assert _engine_values(a) == ["platinum", "gold", "silver", "bronze"]
    out = call(a, "rollback", fwd)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _tier_values(a) == _engine_values(a) == ["gold", "silver", "bronze"]
    assert a.call("export_config", ctx(), {})["result"]["retained"] == [{"pointer": _TIER + "/platinum", "state": "quarantined"}]
    again = apply(a, fwd)
    assert again["ok"] and again["result"]["status"] == "applied", again
    assert _tier_values(a) == _engine_values(a) == ["platinum", "gold", "silver", "bronze"]
    assert a.call("export_config", ctx(), {})["result"]["retained"] == []


def test_on_the_engine_a_quarantined_option_comes_back_at_its_former_index_through_the_derived_reorder(engine_env):
    """The adapter keeps the retained copy; the engine drops the value, appends it on restore, and a reorder of the list
    after the restore puts it back at index 1 on both sides. This inverse is the shape once the compiler derives the
    reorder both ways (Eldon's option a on #837); today the compiler emits the restore alone, which the engine adapter
    refuses at plan (the H1 tests below)."""
    a = _engine_site()
    fwd = _t_art([_t_quarantine("silver")],
                 inverse=[_t_add("silver"), _t_reorder(["gold", "silver", "bronze"], ["silver"])])
    assert apply(a, fwd)["result"]["status"] == "applied"
    assert _tier_values(a) == _engine_values(a) == ["gold", "bronze"]
    held = a.call("export_config", ctx(), {})["result"]["retained"]
    assert held == [{"pointer": _TIER + "/silver", "state": "quarantined"}]
    out = call(a, "rollback", fwd)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _tier_values(a) == _engine_values(a) == ["gold", "silver", "bronze"]


@pytest.mark.parametrize("op", ["apply", "rollback"])
def test_on_the_engine_an_add_with_no_later_reorder_of_its_list_is_refused_before_any_step(op, engine_env, monkeypatch):
    """The engine cannot place a restore at its former index, so an add without its list's reorder (the shape the compiler
    gives today for the restore of a single removal) fails clean at prepare, with no effect on either side. For rollback this is the second line: plan refuses
    such a forward first (Eldon H1 on #837, below), so that check is forced open here to reach the prepare refusal."""
    a = _engine_site()
    if op == "apply":
        art = _t_art([_t_add("platinum")])
    else:
        art = _t_art([_t_quarantine("silver")], inverse=[_t_add("silver")])
        with monkeypatch.context() as m:  # only the plan check is forced open; CHANGE_ENGINE_ENV stays set
            m.setattr(engine_backend, "option_lists_without_reorder", lambda _steps: set())
            assert apply(a, art)["result"]["status"] == "applied"
    before, engine_before = snapshot(a), _engine_values(a)
    out = apply(a, art) if op == "apply" else call(a, "rollback", art)
    assert out["ok"] and out["result"]["status"] == "failed_clean", out
    assert (out["result"]["error"]["stage"], out["result"]["error"]["details"]) == ("prepare", {"reasonCode": "definition_conflict"})
    assert snapshot(a) == before and _engine_values(a) == engine_before


def test_the_reorder_check_wants_the_same_list_after_the_add():
    check = FrappeRuntimeBackend._check_option_reorders
    add, reorder = _t_add("platinum"), _t_reorder(["platinum", "gold"])
    check([add, reorder])
    check([_t_quarantine("silver"), reorder])  # only an add needs one
    for steps in ([reorder, add], [add, dict(reorder, pointer=_OPTS)], [add, dict(reorder, kind="field.reorder")]):
        with pytest.raises(FrappeBackendError) as err:
            check(steps)
        assert (err.value.code, err.value.details, err.value.side_effect_free) == (
            "plan_rejected", {"reasonCode": "definition_conflict"}, True)


def _direct(a, step):
    with pytest.raises(FrappeBackendError) as err:
        a.frappe_backend.execute_step("t_alpha", step)
    return err.value


@pytest.mark.parametrize("order", [["gold", "silver"], ["gold", "silver", "bronze", "ghost"], ["gold", "silver", "silver"],
                                   ["gold", "silver", "bronze", "gold"], [1, 2, 3], "gold", None])
def test_on_the_engine_a_reorder_that_is_not_exactly_the_engine_values_is_refused_with_no_write(order, engine_env):
    """The engine's own check (9.4 item 6 against what the engine holds): it catches an engine that drifted from the
    adapter's document, which the plan's check on the document cannot see."""
    a = _engine_site()
    step = _t_reorder([])
    step["params"]["order"] = order
    err = _direct(a, step)
    assert (err.code, err.details, err.side_effect_free) == ("plan_rejected", {"reasonCode": "definition_conflict"}, True)
    assert _engine_values(a) == ["gold", "silver", "bronze"]


@pytest.mark.parametrize("step", [
    _t_add("evil\nadmin"),  # pointer and definition agree; a newline would add a second engine option
    _t_add("Gold"),
    _t_add("x"),  # `$defs/id` wants two characters at least
    dict(_t_add("platinum"), params={"definition": {"value": "silver"}}),
    dict(_t_add("platinum"), params={"definition": "platinum"}),
    dict(_t_add("platinum"), pointer="/entities/customer/fields/tier/platinum"),
    dict(_t_add("platinum"), pointer="/entities/customer/fields/tier/choices/platinum"),
    dict(_t_add("platinum"), pointer="/entities/customer/columns/tier/options/platinum"),
    dict(_t_reorder(["gold", "silver", "bronze"]), pointer=_TIER + "/gold"),
], ids=["newline", "upper_case", "too_short", "value_differs", "no_definition", "short_pointer", "not_options",
        "not_fields", "reorder_of_one_option"])
def test_on_the_engine_an_option_step_that_is_not_one_blueprint_value_is_refused_before_any_write(step, engine_env):
    a = _engine_site()
    err = _direct(a, step)
    assert (err.code, err.details, err.side_effect_free) == ("plan_rejected", {"reasonCode": "definition_conflict"}, True)
    assert _engine_values(a) == ["gold", "silver", "bronze"]


def test_on_the_engine_a_list_this_adapter_did_not_write_is_never_rewritten(engine_env):
    """A leading blank line (the engine's own empty choice) is not a Blueprint value: refused, nothing written."""
    a = _engine_site()
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        row = next(r for r in f.current_site_db().rows["tabCustom Field"].values() if r.get("fieldname") == "custom_tier")
        row["options"] = "\ngold\nsilver\nbronze"
    err = _direct(a, _t_quarantine("silver"))
    assert (err.code, err.details) == ("plan_rejected", {"reasonCode": "definition_conflict"})
    assert _engine_values(a) == ["", "gold", "silver", "bronze"]


def test_on_the_engine_a_missing_or_non_select_field_is_refused(engine_env):
    a = _engine_site()
    gone = dict(_t_quarantine("silver"), pointer="/entities/customer/fields/ghost/options/silver")
    assert _direct(a, gone).details == {"reasonCode": "subject_missing"}
    not_select = dict(_t_quarantine("silver"), pointer="/entities/customer/fields/vat_number/options/silver")
    assert _direct(a, not_select).details == {"reasonCode": "protected_subject"}
    assert _engine_values(a) == ["gold", "silver", "bronze"]


def test_on_the_engine_a_select_field_of_the_type_itself_is_never_rewritten_even_under_our_custom_name(engine_env):
    """A field the engine type declares itself (not a custom field this adapter added, on a type it did not make) is
    refused even when its name looks like ours."""
    a = _engine_site()
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        f.current_site_db().doctype_meta["Customer"]["fields"].append(
            {"fieldname": "custom_grade", "fieldtype": "Select", "options": "aa\nbb", "permlevel": 0})
    step = dict(_t_reorder(["bb", "aa"]), pointer="/entities/customer/fields/grade/options")
    assert _direct(a, step).details == {"reasonCode": "protected_subject"}
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        assert f.get_meta("Customer").get_field("custom_grade").options == "aa\nbb"


def test_on_the_engine_a_select_field_of_a_type_this_adapter_made_is_written(engine_env):
    """The other owned case: an entity with no engine mapping becomes a type this adapter makes; its fields are not
    custom fields, and their options are written all the same."""
    backend = _engine_site().frappe_backend
    backend.execute_step("t_alpha", {"seq": 1, "kind": "entity.add", "pointer": "/entities/gadget", "params": {"definition": {
        "id": "gadget", "fields": [{"id": "size", "type": "select", "options": [{"value": "small"}, {"value": "large"}]}]}},
        "subject": {"kind": "entity", "id": "gadget", "parents": []}})
    backend.execute_step("t_alpha", dict(_t_reorder(["large", "small"]), pointer="/entities/gadget/fields/size/options"))
    with backend._site_session("t_alpha") as (f, _):
        assert f.get_meta(engine_backend.entity_to_doctype("gadget")).get_field("custom_size").options == "large\nsmall"


@pytest.mark.parametrize("kind", ["option.add", "option.reorder", "option.quarantine"])
@pytest.mark.parametrize("value", [None, "", "production", "staging"])
def test_outside_dev_and_test_the_engine_backend_refuses_the_option_kinds_before_any_session(kind, value, monkeypatch):
    """Until slice 2b's bench proof the option writes run only in dev and test: no production site changes behaviour."""
    if value is None:
        monkeypatch.delenv(engine_backend.ENGINE_ENV_VAR, raising=False)
    else:
        monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, value)
    backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={"t_alpha": "alpha.localhost"}),
                                   frappe_factory=SimulatedFrappeRuntime, auto_create_sites=True)

    def no_session(*_a, **_k):
        raise AssertionError("a session was opened for a kind the backend may not run here")

    monkeypatch.setattr(backend, "_site_session", no_session)
    assert not backend.accepts_step_kind(kind) and not engine_backend.engine_accepts_step_kind(kind)
    with pytest.raises(FrappeBackendError) as err:
        backend.execute_step("t_alpha", _t_add("platinum", kind))
    assert (err.value.code, err.value.details) == ("plan_rejected", {"reasonCode": "unsupported_step_kind"})


@pytest.mark.parametrize("kind", ["option.add", "option.reorder", "option.quarantine"])
def test_the_second_line_in_execute_step_refuses_an_option_kind_in_production(kind, engine_env, monkeypatch):
    backend, _sim = _backend()
    monkeypatch.setattr(backend, "_production", True)
    monkeypatch.setattr(backend, "accepts_step_kind", lambda _kind: True)
    with pytest.raises(FrappeBackendError) as err:
        backend.execute_step("t_alpha", _t_add("platinum", kind))
    assert (err.value.code, err.value.details) == ("plan_rejected", {"reasonCode": "unsupported_step_kind"})


def test_when_the_engine_backend_is_production_an_option_step_never_plans_or_applies(engine_env, monkeypatch):
    for steps in ((_t_add("platinum"), _t_reorder(["platinum", "gold", "silver", "bronze"], ["platinum"])),
                  (_t_reorder(["bronze", "silver", "gold"]),), (_t_quarantine("silver"),)):
        a = _engine_site()
        monkeypatch.setattr(a.frappe_backend, "_production", True)
        art = _t_art(steps)
        first = call(a, "plan", art)["result"]
        assert first["verdict"] == "rejected" and first["steps"][0]["reasonCode"] == "unsupported_step_kind", first
        before = snapshot(a)
        out = call(a, "apply", art, token=first["planToken"])
        assert out["ok"] and out["result"]["status"] == "rejected", out
        assert snapshot(a) == before and _engine_values(a) == ["gold", "silver", "bronze"]


# ------------------------------------------------------------------ fix round on #837 (Eldon's review, 2026-12-18)
@pytest.mark.parametrize("value", ["gold", "silver", "bronze"])
def test_h1_on_the_engine_a_single_option_removal_whose_inverse_has_no_reorder_never_plans_or_applies(value, engine_env):
    """Eldon H1 (option b): the compiler emits forward `[option.quarantine]` and inverse `[option.add]` with no reorder
    for one removed option (checked read-only against services/blueprint/compiler on 2026-12-18, `customer_type`, first,
    middle and last value). On the engine that rollback can never run, so the forward is refused at plan and at apply,
    with no effect on either side, wherever the value sits. The compiler fix (Eldon's option a) lifts this."""
    a = _engine_site()
    art = _t_art([_t_quarantine(value)], inverse=[_t_add(value)])
    for op in ("plan", "preview"):
        out = call(a, op, art)["result"]
        assert out["verdict"] == "rejected", out
    first = call(a, "plan", art)["result"]
    assert first["steps"] == [{"seq": 1, "disposition": "blocked", "ddlImpact": "none", "reasonCode": "definition_conflict"}]
    before = snapshot(a)
    out = call(a, "apply", art, token=first["planToken"])
    assert out["ok"] and out["result"]["status"] == "rejected", out
    assert out["result"]["error"]["details"] == {"stepSeq": 1, "reasonCode": "definition_conflict"}
    assert snapshot(a) == before and _engine_values(a) == ["gold", "silver", "bronze"]


def test_h1_the_refusal_is_engine_only_and_lifts_when_the_inverse_carries_the_reorder(engine_env):
    """The same removal with the reorder the compiler fix would add plans and applies on the engine; the in-memory adapter
    (no engine) restores at the former index itself and is not refused."""
    a = _engine_site()
    ok = _t_art([_t_quarantine("silver")], inverse=[_t_add("silver"), _t_reorder(["gold", "silver", "bronze"], ["silver"])])
    assert call(a, "plan", ok)["result"]["verdict"] != "rejected"
    plain = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(plain)
    removal = _option_variant({**_option_add(), "kind": "option.quarantine", "pointer": _OPTS + "/company", "phase": 15,
                               "subject": {**_option_add()["subject"], "id": "company"}})
    art = copy.deepcopy(removal)
    art["inverse"]["steps"] = [dict(_option_add(), pointer=_OPTS + "/company", seq=1,
                                    subject={**_option_add()["subject"], "id": "company"},
                                    params={"definition": {"value": "company", "labels": {"ar": "c", "en": "c"}}})]
    art["inverse"]["postConditions"] = []
    assert call(plain, "plan", _seal(art))["result"]["verdict"] != "rejected"


def test_h1_an_inverse_add_on_a_list_the_forward_does_not_touch_blocks_the_first_step(engine_env):
    """No forward option step names the list, so the first step carries the refusal (fail closed)."""
    a = _engine_site()
    other = dict(_t_add("silver"), pointer="/entities/customer/fields/other/options/silver")
    art = _t_art([_t_reorder(["bronze", "silver", "gold"])], inverse=[other])
    out = call(a, "plan", art)["result"]
    assert out["verdict"] == "rejected" and out["steps"][0]["reasonCode"] == "definition_conflict", out
    assert engine_backend.option_lists_without_reorder(None) is None
    assert engine_backend.option_lists_without_reorder([7]) is None
    assert engine_backend.option_lists_without_reorder([other]) == {"/entities/customer/fields/other/options"}


def test_m1_a_production_adapter_refuses_the_option_kinds_at_plan_whatever_the_backend_says(engine_env):
    """Eldon M1: this adapter's own lock (keyed on its `environment=`) covers the option kinds, so a production adapter
    over a backend built in test (which itself accepts them) still never plans one."""
    from change_engine.tests.erp_046_harness import DurableStandIn
    from change_engine.tests.test_erp_046_component_binding import bound_initial

    backend, _sim = _backend()
    assert backend.accepts_step_kind("option.reorder")  # the backend alone would let it through
    a = ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"), frappe_backend=backend)
    init = copy.deepcopy(bound_initial())
    init["steps"][0]["params"]["definition"]["fields"].append({"id": "tier", "type": "select", "labels": {"ar": "t", "en": "Tier"},
                                                               "options": [{"value": v, "labels": {"ar": v, "en": v}} for v in ("gold", "silver", "bronze")]})
    at_rev1(a, site_class="sandbox", initial=_seal(init))
    for steps in ((_t_reorder(["bronze", "silver", "gold"]),), (_t_quarantine("silver"),),
                  (_t_add("platinum"), _t_reorder(["platinum", "gold", "silver", "bronze"], ["platinum"]))):
        out = call(a, "plan", _t_art(steps))["result"]
        assert out["verdict"] == "rejected" and out["steps"][0]["reasonCode"] == "unsupported_step_kind", out
    assert _engine_values(a) == ["gold", "silver", "bronze"]


def test_l2_on_the_engine_an_option_step_on_a_protected_entity_is_refused_before_any_read(engine_env, monkeypatch):
    """Eldon L2: `_write_options` refuses a protected entity itself (second line behind plan's `_judge`), before it
    reads the engine, so the refusal is `protected_subject`, never the `subject_missing` the field lookup would give."""
    a = _engine_site()
    for entity in ("gl_entry", "account"):
        step = dict(_t_quarantine("silver"), pointer=f"/entities/{entity}/fields/tier/options/silver")
        err = _direct(a, step)
        assert (err.code, err.details, err.side_effect_free) == ("plan_rejected", {"reasonCode": "protected_subject"}, True)
    assert _engine_values(a) == ["gold", "silver", "bronze"]
