"""ADP-C-081 and ADP-C-079 (since 0.5.0, engine-adapter.md 5.6.6 and 9.4 item 8), the read of the mapping and the rights: an entity
that was removed while its module is off and comes back brings no right with it that its roles did not have last; an entity whose
module was never on; and the undo of a change of type on an entity whose entry goes with the module.

The compiler makes the artifacts; the cases run on `WithCertified` (module_build.py), whatever ADAPTER_HARNESS names."""
import copy

import pytest

from adapter import testkit as t
from conftest import assert_no_effect
from module_build import M, apply, compiled, judged, next_plan, plan, revision, rollback, send, through
from test_adp_module_off import (ALL, ENTITY, FULL, REP, WAITS, _changed, _drop_row, _granting, _next, _off, _permission, _reach,
                                 _rep, _row, _scope, _set)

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


def test_adp_c_081_a_right_on_an_entity_without_any_entry_is_refused_also_when_nobody_can_name_the_module():
    """No mapping that the adapter has says which module `bom` waits for, and `moduleOff` has to name one: the refusal has the other
    reason of 9.4 item 8, that no entry says how."""
    h, off = _never_on()
    before, events = t.snapshot(h), len(h.events())
    art = next_plan(h, off, _changed(off, lambda bp: _permission(bp)["actions"].append("submit")))
    planned = plan(h, art)
    assert planned["verdict"] == "rejected" and [(s["disposition"], s["reasonCode"]) for s in planned["steps"]] == [("blocked", "unsupported_value_type")]
    assert apply(h, art)["status"] == "rejected"
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])


def test_adp_c_081_an_entity_without_any_entry_that_comes_back_brings_only_the_right_it_had():
    h, off = _never_on()
    gone = _away(off, "bom")
    assert apply(h, next_plan(h, off, gone))["status"] == "applied"
    more = _back(gone, off, lambda bp: _permission(bp)["actions"].append("submit"))
    assert judged(h, next_plan(h, gone, more)) == {("role.upsert", "/roles/owner"): "unsupported_value_type"}
    assert apply(h, next_plan(h, gone, _back(gone, off)))["status"] == "applied"


def test_adp_c_081_a_right_taken_on_an_entity_without_any_entry_ends_at_once():
    h, off = _never_on()
    assert apply(h, next_plan(h, off, _changed(off, lambda bp: _permission(bp)["actions"].remove("update"))))["status"] == "applied"


def test_adp_c_081_the_entities_whose_module_is_known_are_named_first():
    h, off = _off()
    def more(bp):
        _set(actions=[*ALL, "delete"])(bp)
        _rep(bp)["permissions"].append({"entity": "bom", "actions": ["read"]})
    _waits(h, _next(h, off, _changed(off, more)))


# ------------------------------------------------------------------ a change of type on an entity whose entry goes with the module
def _field(bp, prop=None, value=None):
    field = next(f for e in bp["entities"] if e["id"] == "bom" for f in e["fields"] if f["id"] == "bom_item")
    if prop:
        field[prop] = value
    return field


def _switched_on_with(prop, was, then):
    """Manufacturing comes on for the first time, and the same plan changes a field of `bom`."""
    off, on = M._with((), 1), M._with(("manufacturing",), 2)
    _field(off, prop, was), _field(on, prop, then)
    h, _ = through(off, mappings={1: _granting(off)})
    before = t.export(h)["export"]
    art = next_plan(h, off, on)
    assert "field.set_property" in [s["kind"] for s in art["steps"]] and apply(h, art)["status"] == "applied"
    return h, art, before


@pytest.mark.parametrize("change", [("required", True, False), ("maxLength", 40, 60), ("unique", False, True)], ids=lambda c: c[0])
def test_adp_c_079_the_first_switch_on_with_a_change_of_a_field_can_be_rolled_back(change):
    """Changes that 9.5 calls reversible. A change of `type` or `target` is not one, so its rollback is refused as `irreversible_step`."""
    h, art, before = _switched_on_with(*change)
    assert plan(h, art["inverse"])["verdict"] == "needs_gate_approval"
    assert rollback(h, art)["status"] == "applied" and t.export(h)["export"] == before


def test_adp_c_079_an_undo_of_a_type_that_gives_another_one_back_is_refused():
    h, art, _ = _switched_on_with("maxLength", 40, 60)
    other = copy.deepcopy(art)
    step = next(s for s in other["inverse"]["steps"] if s["kind"] == "field.set_property")
    step["params"]["after"] = 99
    assert rollback(h, art)["status"] == apply(h, t.seal(other))["status"] == "applied"
    out = rollback(h, other)
    assert out["status"] == "rejected" and out["error"]["details"]["reasonCode"] == "unsupported_value_type"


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
