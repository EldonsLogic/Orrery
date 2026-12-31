"""ADP-C-081 and ADP-C-079 (since 0.5.0, engine-adapter.md 5.6.6 and 9.4 item 8), the read of the mapping and the rights: an entity
that was removed while its module is off and comes back brings no right with it that its roles did not have last; an entity whose
module was never on; a right on an entity that no concept binds, or that the adapter has no record of; and the undo of a change of type
on an entity whose entry goes with the module.

The compiler makes the artifacts; the cases run on `WithCertified` (module_build.py), whatever ADAPTER_HARNESS names."""
import copy

import pytest

from adapter import testkit as t
from adapter.fake import FakeAdapter
from conftest import assert_no_effect
from module_build import H, M, WithCertified, apply, compile_blueprint, compiled, judged, new_site, next_plan, plan, revision, rollback, send, through, together_plan
from test_adp_module_off import (ALL, ENTITY, FULL, REP, WAITS, _changed, _drop_row, _granting, _mapping, _next, _off, _permission,
                                 _reach, _rep, _row, _scope, _set)

READ = {**FULL, "actions": ["read"]}


def _go(h, base, target):
    art = _next(h, base, target)
    assert apply(h, art)["status"] == "applied", plan(h, art)
    return art


def _away(bp, name=ENTITY):
    """The next revision without the entity and without every permission on it."""
    def edit(out):
        out["entities"] = [e for e in out["entities"] if e["id"] != name]
        for role in out["roles"]:
            role["permissions"] = [p for p in role["permissions"] if p["entity"] != name]
    return _changed(bp, edit)


def _back(bp, whole, edit=lambda bp: None):
    """The revision after `bp`, as `whole` was, edited."""
    return _changed({**whole, "meta": bp["meta"]}, edit)


def _waits(h, art, wanted=WAITS):
    """The role step is refused with the module's name, and nothing happens on the site."""
    before, events, right = t.snapshot(h), len(h.events()), _reach(h)
    planned = plan(h, art)
    role = next(p for p, s in zip(planned["steps"], art["steps"]) if s["pointer"] == "/roles/" + wanted[0]["role"])
    assert (planned["verdict"], role["disposition"], role["reasonCode"], role["moduleOff"]) == ("rejected", "blocked", "module_off", wanted)
    assert apply(h, art)["status"] == "rejected" and _reach(h) == right
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])


def _narrowed():
    """(site, the revision with every right, the one where the role may only read): crm is off all the time."""
    h, off = _off()
    less = _changed(off, _set(actions=["read"]))
    _go(h, off, less)
    return h, off, less


# ------------------------------------------------------------------ an entity that comes back while its module is off
def _removed(h, off, less):
    gone = _away(less)
    _go(h, less, gone)
    return gone


def _removed_twice(h, off, less):
    """The first removal is rolled back."""
    assert rollback(h, _go(h, less, _away(less)))["status"] == "applied" and _reach(h) == READ
    return _removed(h, off, less)


def _returned_and_undone(h, off, less):
    gone = _removed(h, off, less)
    assert rollback(h, _go(h, gone, _back(gone, less)))["status"] == "applied" and _reach(h) is None
    return gone


@pytest.mark.parametrize("way", [_removed, _removed_twice, _returned_and_undone], ids=lambda f: f.__name__.strip("_"))
def test_adp_c_081_an_entity_that_comes_back_brings_no_right_back_that_was_taken(way):
    h, off, less = _narrowed()
    gone = way(h, off, less)
    _waits(h, _next(h, gone, _back(gone, off)))
    _go(h, gone, _back(gone, less))  # the right that the role had last comes back with it
    assert _reach(h) == READ


@pytest.mark.parametrize("fault", ["finalize", "compensate"])
def test_adp_c_081_no_right_comes_back_after_a_removal_that_a_person_had_to_repair(fault):
    """The run took the entity away and ended `recovery_required`. A person releases the site as the run left it."""
    h, off, less = _narrowed()
    gone = _away(less)
    art = _next(h, less, gone)
    if fault == "finalize":
        h.fault("finalize")
    else:
        h.fault("reconcile", during_compensation=True)
    assert apply(h, art)["status"] == "recovery_required"
    site = h.adapter.sites["t_alpha"]
    assert ENTITY not in {e["id"] for e in site.config["entities"]}
    site.state, site.applied = "ready", {"artifactId": art["artifactId"], "revision": copy.deepcopy(art["blueprint"]["target"])}
    _waits(h, _next(h, gone, _back(gone, off)))
    _go(h, gone, _back(gone, less))
    assert _reach(h) == READ


def test_adp_c_081_the_last_right_is_looked_up_by_what_the_step_points_at():
    """No compiler makes it: the entity step names another subject, the role step another role. The pointer is what is carried out."""
    h, off, less = _narrowed()
    gone = _removed(h, off, less)
    art = _next(h, gone, _back(gone, off))
    for step in art["steps"]:
        if step["kind"] == "entity.add":
            step["subject"]["id"] = "another"
        if step["pointer"] == "/roles/" + REP:
            step["params"]["definition"]["id"] = "owner"
    assert plan(h, t.seal(art))["verdict"] == "rejected"


def test_adp_c_081_a_right_taken_in_a_plan_before_the_entity_is_not_the_last_one():
    """Two plans: the permission first, then the entity. The role had none when the entity left."""
    h, off = _off()
    less = _changed(off, _drop_row)
    _go(h, off, less)
    gone = _removed(h, off, less)
    _waits(h, _next(h, gone, _back(gone, off, _set(actions=["read"]))))


def test_adp_c_081_a_right_that_left_with_the_entity_comes_back_and_no_wider():
    """One plan takes the entity and with it every permission on it: the last right is the one from before that plan."""
    h, off = _off()
    gone = _removed(h, off, off)
    for edit in (_set(actions=[*ALL, "delete"]), _scope("company")):
        _waits(h, _next(h, gone, _back(gone, off, edit)))
    _go(h, gone, _back(gone, off))
    assert _reach(h) == FULL


def test_adp_c_081_a_field_that_was_hidden_last_is_not_open_when_the_entity_comes_back():
    h, off = _off()
    less = _changed(off, _set(hiddenFields=["subject"]))
    _go(h, off, less)
    gone = _removed(h, off, less)
    _waits(h, _next(h, gone, _back(gone, off)))


def test_adp_c_081_a_range_that_grew_while_the_entity_was_away_waits_with_it():
    h, off = _off()
    gone = _removed(h, off, off)
    wide = _changed(gone, _scope("company"))
    _go(h, gone, wide)  # it touches no record of the entity
    _waits(h, _next(h, wide, _back(wide, off, _scope("company"))))


def _stores(*values):
    return _scope("warehouse", *values)


@pytest.mark.parametrize("wide,narrow", [(_scope("company"), _scope("own_records")), (_stores("wip_store", "fg_store"), _stores("wip_store"))],
                         ids=["kind of range", "a location less"])
@pytest.mark.parametrize("way", ["with the entity", "in a plan after it", "and widened again"])
def test_adp_c_081_a_range_that_was_narrowed_while_the_entity_was_away_does_not_come_back_with_it(wide, narrow, way):
    """Range is the one part of a right that a role can lose while it has no permission on the entity."""
    h, off = _off(wide)
    gone = _away(off)
    if way == "with the entity":
        narrow(gone)
    _go(h, off, gone)
    now = gone
    for edit in {"with the entity": [], "in a plan after it": [narrow], "and widened again": [narrow, wide]}[way]:
        now, was = _changed(now, edit), now
        _go(h, was, now)  # it touches no record of the entity
    _waits(h, _next(h, now, _back(now, off)))
    _go(h, now, _back(now, off, narrow))
    assert _reach(h)["scope"] == _rep(_changed(off, narrow))["scope"]


def test_adp_c_081_a_range_waits_only_with_a_right_on_the_entity_that_comes_back():
    """The entity comes back, the role gets nothing on it and a wider range for its other records: nothing here waits."""
    h, off = _off(_scope("own_records"))
    gone = _removed(h, off, off)
    _go(h, gone, _back(gone, off, lambda bp: (_drop_row(bp), _scope("company")(bp))))
    assert _reach(h) is None


def test_adp_c_081_a_narrowing_that_was_rolled_back_while_the_entity_was_away_counts_no_more():
    h, off = _off(_scope("company"))
    before = _reach(h)
    gone = _removed(h, off, off)
    assert rollback(h, _go(h, gone, _changed(gone, _scope("own_records"))))["status"] == "applied"
    _go(h, gone, _back(gone, off))
    assert _reach(h) == before


def _with_helper(bp):
    bp["roles"].append({**copy.deepcopy(_rep(bp)), "id": "helper"})


def _no_helper(bp):
    bp["roles"] = [r for r in bp["roles"] if r["id"] != "helper"]


def test_adp_c_081_a_role_that_leaves_with_the_entity_comes_back_with_the_right_it_had():
    h, off = _off(_with_helper)
    gone = _away(off)
    _no_helper(gone)
    art = _go(h, off, gone)
    assert {"role.disable", "entity.quarantine"} <= {s["kind"] for s in art["steps"]}
    _go(h, gone, _back(gone, off))


def test_adp_c_081_a_role_that_was_gone_before_the_entity_has_no_last_right():
    h, off = _off(_with_helper)
    alone = _changed(off, _no_helper)
    _go(h, off, alone)
    gone = _removed(h, off, alone)
    _waits(h, _next(h, gone, _back(gone, off)), [{**WAITS[0], "role": "helper"}])


def test_adp_c_081_another_role_gets_no_right_on_an_entity_that_comes_back():
    h, off = _off()
    gone = _removed(h, off, off)
    _waits(h, _next(h, gone, _back(gone, off, _with_helper)), [{**WAITS[0], "role": "helper"}])


def test_adp_c_081_the_switch_on_in_the_same_plan_does_not_help_and_a_plan_before_does():
    h, off, less = _narrowed()
    gone = _removed(h, off, less)
    on = {"modules": revision(("crm",), 1)["modules"]}
    both = _next(h, gone, {**_back(gone, off), **on})
    assert WAITS in [s.get("moduleOff") for s in plan(h, both)["steps"]] and apply(h, both)["status"] == "rejected"
    there = _back(gone, less)
    _go(h, gone, there)
    with_crm = {**_changed(there, lambda bp: None), **on}
    _go(h, there, with_crm)
    assert _reach(h) == READ
    _go(h, with_crm, _changed(with_crm, _set(actions=ALL)))
    assert _reach(h) == FULL


def test_adp_c_081_an_entity_whose_entry_stays_comes_back_with_any_right():
    """`contact` has an entry without its concept, so nothing on it waits for crm (5.6.6)."""
    name = "contact"
    h, off = _off(lambda bp: _rep(bp)["permissions"].append({"entity": name, "actions": ["read"]}) if not [
        p for p in _rep(bp)["permissions"] if p["entity"] == name] else None)
    assert name in [e["blueprintEntity"] for e in M.mapping_for(off)["entities"]]
    gone = _away(off, name)
    _go(h, off, gone)
    art = compiled(_back(gone, off, lambda bp: _row(bp, name).update(actions=["create", "delete", "read", "update"])), gone, M.mapping_for(gone))
    h.adapter.use_mapping(M.mapping_for(gone), 4)  # rule 11: the one mapping of this plan fits both revisions
    assert {"entity.add", "role.upsert"} <= {s["kind"] for s in art["steps"]} and apply(h, art)["status"] == "applied"


def test_adp_c_081_an_entry_that_could_have_stayed_holds_no_right_back():
    """`contact` leaves in the plan that switches crm off. Only its concept is in the way of its return (9.3), not a right."""
    on, less = revision(("crm",), 1), _away(revision((), 1), "contact")
    h, _ = through(on, less)
    art = compiled(_back(less, revision((), 1), lambda bp: bp["roles"][0]["labels"].update(en="Boss")), less, M.mapping_for(less))
    h.adapter.use_mapping(M.mapping_for(less), 3)
    assert judged(h, art) == {("entity.add", "/entities/contact"): "definition_conflict"}


def test_adp_c_081_an_entry_that_could_have_stayed_comes_back_with_its_module_and_any_right():
    """The same entity in the plan that switches crm on again: nothing on it ever waited for the module, so no right does."""
    on = revision(("crm",), 1)
    less = _away(revision((), 1), "contact")
    h, _ = through(on, less)

    def more(bp):
        bp["roles"][0]["permissions"] = [p for p in bp["roles"][0]["permissions"] if p["entity"] != "contact"]
        bp["roles"][0]["permissions"].append({"entity": "contact", "actions": ["create", "delete", "read", "update"]})
    whole = _back(less, on, more)
    assert "delete" not in [a for p in on["roles"][0]["permissions"] if p["entity"] == "contact" for a in p["actions"]]
    art = next_plan(h, less, whole)
    assert {"entity.add", "role.upsert", "module.enable"} <= {s["kind"] for s in art["steps"]} and judged(h, art) == {}
    assert apply(h, art)["status"] == "applied"


def test_adp_c_081_an_entity_that_comes_back_while_its_module_is_on_works_as_always():
    name, on = "subcontracting_receipt", M._with(("manufacturing",), 1)
    _permission(on, name)["actions"] = ["read", "submit"]
    gone = _away(on, name)
    node = gone["modules"]["manufacturing"]
    del node["entities"][name]
    node.pop("subcontracting", None)
    h, _ = through(on, gone)
    more = _back(gone, on, lambda bp: _permission(bp, name).update(actions=["read", "submit", "update"]))
    assert apply(h, next_plan(h, gone, more))["status"] == "applied"


def test_adp_c_081_a_run_that_failed_leaves_no_last_right():
    """The entity never was on the site after a finished run: the retry of the same plan is a first time (5.6)."""
    base, target = M.revisions("enable-new-entities")
    h, _ = through(base)
    art = next_plan(h, base, target)
    h.fault("reconcile")
    assert apply(h, art)["status"] == "compensated" and apply(h, art)["status"] == "applied"


# ------------------------------------------------------------------ an entity whose module was never on
def _never_on():
    off = M._with((), 1)
    _permission(off)["actions"].remove("submit")
    return through(off)[0], off


def test_adp_c_081_a_right_on_an_entity_that_no_concept_binds_is_an_ordinary_plan():
    """Nothing that the adapter has says that `bom` belongs to a module, so it is a custom entity like any other."""
    h, off = _never_on()
    assert apply(h, next_plan(h, off, _changed(off, lambda bp: _permission(bp)["actions"].append("submit"))))["status"] == "applied"


def test_adp_c_081_an_entity_that_no_concept_binds_comes_back_with_any_right():
    h, off = _never_on()
    gone = _away(off, "bom")
    assert apply(h, next_plan(h, off, gone))["status"] == "applied"
    more = _back(gone, off, lambda bp: _permission(bp)["actions"].append("submit"))
    assert apply(h, next_plan(h, gone, more))["status"] == "applied"


def test_adp_c_081_only_the_entity_that_a_concept_binds_waits():
    h, off = _off()
    def more(bp):
        _set(actions=[*ALL, "delete"])(bp)
        _rep(bp)["permissions"].append({"entity": "bom", "actions": ["read"]})
    _waits(h, _next(h, off, _changed(off, more)))


@pytest.mark.parametrize("mapped", [True, False], ids=["with its mapping", "without a mapping"])
@pytest.mark.parametrize("adapter", [FakeAdapter, WithCertified])
def test_a_right_on_a_custom_entity_of_the_trading_template_passes(adapter, mapped):
    """`credit_note` has no entry in the mapping. The first build adds it with 6 rights, the next revision changes one."""
    base = H.blueprint()
    next(f for e in base["entities"] for f in e["fields"] if f["type"] == "attachment")["type"] = "text"  # the test adapter stores no files
    target = copy.deepcopy(base)
    target["meta"]["revision"] = 2
    next(p for r in target["roles"] if r["id"] == "sales_rep" for p in r["permissions"] if p["entity"] == "credit_note")["actions"].append("update")
    assert "credit_note" not in [e["blueprintEntity"] for e in H.mapping()["entities"]]
    h = new_site(base, adapter())
    if mapped:
        h.adapter.use_mapping(H.mapping(), 1)
    for bp, before in ((base, None), (target, base)):
        r = compile_blueprint(bp, H.registry(), H.mapping(), environment="sandbox", base=before, base_mapping=before and H.mapping())
        assert r.ok, [str(i) for i in r.errors]
        assert apply(h, r.artifact)["status"] == "applied", plan(h, r.artifact)
    assert [(s["kind"], s["pointer"]) for s in r.artifact["steps"]] == [("role.upsert", "/roles/sales_rep")]
    assert "update" in h.adapter.right_probe("t_alpha", "sales_rep", "credit_note")["actions"]


# ------------------------------------------------------------------ a right on what the adapter has no record of and builds none for
def _names_also(h, off, entity, actions=("read",)):
    """No compiler makes it: a role step that names an entity which is not in the Blueprint."""
    art = _next(h, off, _changed(off, _set(actions=["read"])))
    art["steps"][0]["params"]["definition"]["permissions"].append({"entity": entity, "actions": list(actions)})
    return t.seal(art)


@pytest.mark.parametrize("entity", ["general_ledger", "user_account", "price_list"])
def test_a_right_on_an_entity_without_an_entry_and_without_a_record_is_refused(entity):
    h, off = _off()
    before, events = t.snapshot(h), len(h.events())
    art = _names_also(h, off, entity)
    assert judged(h, art) == {("role.upsert", "/roles/" + REP): "protected_subject"} and "moduleOff" not in plan(h, art)["steps"][0]
    assert apply(h, art)["status"] == "rejected"
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])


def test_a_right_on_an_entity_without_a_record_passes_when_the_mapping_has_an_entry_for_it():
    h, off = _off()
    art = _names_also(h, off, "price_list")
    m = _mapping(off)
    m["entities"].append({"blueprintEntity": "price_list", "engineDocType": "Price List", "fields": []})
    h.adapter.use_mapping(m, 3)
    assert judged(h, art) == {}


@pytest.mark.parametrize("version", ["0.4.0", "0.3.0"])
def test_a_right_on_an_entity_that_was_removed_names_what_is_missing(version):
    """The adapter built its record, so it is no protected one; it is not on the site, whatever the version of the plan."""
    h, off = _off()
    gone = _removed(h, off, off)
    art = _next(h, gone, _changed(gone, lambda bp: bp["roles"][0]["labels"].update(en="Boss")))
    art["steps"][0]["params"]["definition"]["permissions"].append({"entity": ENTITY, "actions": ["read"]})
    for part in (art, art["inverse"]):
        part["artifactSchema"] = version
    planned = send(h, "plan", t.seal(art))
    assert planned["ok"] and [s.get("reasonCode") for s in planned["result"]["steps"]] == ["subject_missing"]


def test_what_no_module_brings_back_is_said_before_what_waits_for_one():
    h, off = _off()
    art = _names_also(h, off, "general_ledger")
    art["steps"][0]["params"]["definition"]["permissions"].append({"entity": ENTITY, "actions": ["delete"]})
    assert judged(h, t.seal(art)) == {("role.upsert", "/roles/" + REP): "protected_subject"}


@pytest.mark.parametrize("bad", ["x", [{"actions": ["read"]}], ["x"]])
def test_a_role_whose_entities_nobody_can_read_is_refused(bad):
    h, off = _never_on()
    art = next_plan(h, off, _changed(off, lambda bp: _permission(bp)["actions"].append("submit")))
    art["steps"][0]["params"]["definition"]["permissions"] = bad
    assert plan(h, t.seal(art))["verdict"] == "rejected"


# ------------------------------------------------------------------ a change of type on an entity whose entry goes with the module
def _field(bp, prop=None, value=None):
    field = next(f for e in bp["entities"] if e["id"] == "bom" for f in e["fields"] if f["id"] == "bom_item")
    if prop:
        field[prop] = value
    return field


def _switched_on_with(prop, was, then, made=next_plan):
    """Manufacturing comes on for the first time, and the same plan changes a field of `bom`."""
    off, on = M._with((), 1), M._with(("manufacturing",), 2)
    _field(off, prop, was), _field(on, prop, then)
    h, _ = through(off, mappings={1: _granting(off)})
    before = t.export(h)["export"]
    art = made(h, off, on)
    assert "field.set_property" in [s["kind"] for s in art["steps"]] and apply(h, art)["status"] == "applied"
    return h, art, before


@pytest.mark.parametrize("change", [("required", True, False), ("unique", False, True)], ids=lambda c: c[0])
def test_adp_c_079_the_first_switch_on_with_a_change_of_a_field_can_be_rolled_back(change):
    """Changes that 9.5 calls reversible. A change of `type` or `target` is not one, so its rollback is refused as `irreversible_step`."""
    h, art, before = _switched_on_with(*change)
    assert plan(h, art["inverse"])["verdict"] == "needs_gate_approval"
    assert rollback(h, art)["status"] == "applied" and t.export(h)["export"] == before


def _refused_undo(h, art, reason="unsupported_value_type"):
    before = t.snapshot(h)
    assert plan(h, art["inverse"])["verdict"] == "rejected"
    out = rollback(h, art)
    assert out["status"] == "rejected" and out["error"]["details"]["reasonCode"] == reason
    assert t.snapshot(h) == before


def test_adp_c_079_an_undo_step_that_is_not_reversible_is_refused():
    """The compiler marks the step from 60 back to 40 `reversible: false`: a longer value may be there by then."""
    h, art, _ = _switched_on_with("maxLength", 40, 60, together_plan)
    back = next(s for s in art["inverse"]["steps"] if s["kind"] == "field.set_property")
    assert not back["reversible"] and all(s["reversible"] for s in art["steps"])
    _refused_undo(h, art, "irreversible_step")


def test_adp_c_086_an_undo_step_that_is_not_reversible_refuses_the_rollback_of_every_plan():
    """5.7: without a module as well. Only the undo says so: the forward count is 0."""
    off, on = M._with((), 1), M._with((), 2)
    _field(off, "maxLength", 40), _field(on, "maxLength", 60)
    h, _ = through(off)
    art = next_plan(h, off, on)
    assert (art["artifactSchema"], art["risk"]["irreversibleSteps"], art["inverse"]["risk"]["irreversibleSteps"]) == ("0.4.0", 0, 1)
    assert apply(h, art)["status"] == "applied"
    _refused_undo(h, art, "irreversible_step")


@pytest.mark.parametrize("edit", [
    lambda s: s["params"].update(after=True), lambda s: s["params"].update(before=False), lambda s: s["params"].pop("before")], ids=["after", "before", "no before"])
def test_adp_c_079_an_undo_that_does_not_mirror_its_step_is_refused(edit):
    h, art, _ = _switched_on_with("unique", False, True)
    other = copy.deepcopy(art)
    edit(next(s for s in other["inverse"]["steps"] if s["kind"] == "field.set_property"))
    assert rollback(h, art)["status"] == apply(h, t.seal(other))["status"] == "applied"
    _refused_undo(h, other)


@pytest.mark.parametrize("now", [False, None, 1], ids=["another value", "nothing", "1 for true"])
def test_adp_c_079_an_undo_of_a_field_that_is_not_as_the_step_left_it_is_refused(now):
    h, art, _ = _switched_on_with("unique", False, True)
    field = _field(h.adapter.sites["t_alpha"].config)
    field["unique"] = now
    if now is None:
        del field["unique"]
    _refused_undo(h, art)


@pytest.mark.parametrize("value", ["absent", None], ids=["absent", "null"])
def test_adp_c_079_a_property_that_was_not_there_is_taken_out_again_and_not_set_to_null(value):
    off, on = M._with((), 1), M._with(("manufacturing",), 2)
    _field(on, "unique", True)
    h, _ = through(off, mappings={1: _granting(off)})
    art = next_plan(h, off, on)
    back = next(s for s in art["inverse"]["steps"] if s["kind"] == "field.set_property")
    assert "after" not in back["params"]
    if value is None:
        back["params"]["after"] = None
    assert apply(h, t.seal(art))["status"] == "applied"
    if value is None:
        return _refused_undo(h, art)
    assert rollback(h, art)["status"] == "applied" and "unique" not in _field(h.adapter.sites["t_alpha"].config)


def test_adp_c_087_an_undo_step_on_another_field_than_the_one_changed_is_refused_before_the_run():
    off, on = M._with((), 1), M._with(("manufacturing",), 2)
    for bp in (off, on):
        fields = next(e for e in bp["entities"] if e["id"] == "bom")["fields"]
        fields.append({**copy.deepcopy(fields[0]), "id": "bom_code", "unique": True})
    _field(on, "unique", True)
    h = new_site(off)
    for bp, before in ((off, None), (on, off)):
        h.adapter.use_mapping(_granting(bp), bp["meta"]["revision"])
        art = compiled(bp, before, _granting(bp))
        if before:
            next(s for s in art["inverse"]["steps"] if s["kind"] == "field.set_property")["pointer"] = "/entities/bom/fields/bom_code"
            break
        assert apply(h, art)["status"] == "applied"
    r = send(h, "plan", t.seal(art))
    assert t.code_of(r) == "invalid_request"
    assert r["error"]["details"] == {"fields": ["/entities/bom/fields/bom_code", "/entities/bom/fields/bom_item"]}


def test_adp_c_079_a_length_that_is_taken_out_in_a_plan_is_still_another_type():
    off = M._with((), 1)
    _field(off, "maxLength", 40)
    h, _ = through(M._with(("manufacturing",), 1) | {"entities": off["entities"]}, {**off, "meta": {**off["meta"], "revision": 2}})
    base = {**off, "meta": {**off["meta"], "revision": 2}}
    art = next_plan(h, base, _changed(base, lambda bp: _field(bp).pop("maxLength")))
    assert list(judged(h, art).values()) == ["unsupported_value_type"]


def test_adp_c_079_whether_a_field_is_required_builds_nothing_new():
    off = M._with((), 1)
    h, _ = through(off)
    target = _changed(off, lambda bp: _field(bp, "required", False))
    assert apply(h, next_plan(h, off, target))["status"] == "applied"


# ------------------------------------------------------------------ the plan of the undo and the rollback say the same
def test_adp_c_079_a_stated_count_of_irreversible_steps_refuses_the_plan_of_the_undo_as_well():
    base, target = revision(("projects",), 1), revision(("projects",), 2)
    target["modules"]["projects"]["taskStatuses"][0]["labels"]["en"] = "Later"
    h, _ = through(base)
    art = next_plan(h, base, target)
    assert art["steps"] and all(s["reversible"] for s in art["steps"])
    art["risk"]["irreversibleSteps"] = 1
    assert apply(h, t.seal(art))["status"] == "applied"
    assert plan(h, art["inverse"])["verdict"] == "rejected" == send(h, "preview", art["inverse"])["result"]["verdict"]
    assert rollback(h, art)["error"]["details"]["reasonCode"] == "irreversible_step"
