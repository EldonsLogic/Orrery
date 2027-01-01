"""Every change of an option list's members carries a derived option.reorder in the forward and in the inverse (BPL-050,
ADR-0196), so an undo puts a removed option back at its old place on any adapter. Each case is compiled, applied and rolled
back on the reference adapter. Synthetic data only."""
import copy

import pytest

import cmp_helpers as H
from bpdiff import diff, invert
from compiler import artifact as art
from compiler import compile_blueprint
from compiler.incremental import steps_from_diff
from test_cmp_incremental import _fake, _field, _inputs, _refused, _rev2, _rollback_approvals

THREE = ("supplier", "supplier_type")  # local, importer, manufacturer
FOUR = ("payment", "method")
TWO = ("payment", "payment_type")  # receive, pay
SCHEMAS = {"0.2.0": None, "0.3.0": ["0.3.0"], "0.4.0": ["0.3.0", "0.4.0"], "0.5.0": ["0.3.0", "0.4.0", "0.5.0"]}


def _new(value):
    return {"value": value, "labels": {"ar": "خيار جديد", "en": "New " + value}}


def _values(bp, where):
    return [o["value"] for o in _field(bp, *where)["options"]]


def _to(where, *wanted):
    """The list `where` holds exactly `wanted`, in this order; a value it did not hold is a new option."""
    def edit(t):
        field = _field(t, *where)
        held = {o["value"]: o for o in field["options"]}
        field["options"] = [held.get(v) or _new(v) for v in wanted]
    return edit


def _both(*edits):
    def edit(t):
        for one in edits:
            one(t)
    return edit


# name: (edit, the lists whose members change)
MEMBERS = {
    "remove_first": (_to(THREE, "importer", "manufacturer"), [THREE]),
    "remove_middle": (_to(THREE, "local", "manufacturer"), [THREE]),
    "remove_last": (_to(THREE, "local", "importer"), [THREE]),
    "remove_first_of_two": (_to(TWO, "pay"), [TWO]),
    "remove_last_of_two": (_to(TWO, "receive"), [TWO]),
    "remove_all_but_the_middle_one": (_to(THREE, "importer"), [THREE]),
    "add_first": (_to(THREE, "agent", "local", "importer", "manufacturer"), [THREE]),
    "add_middle": (_to(THREE, "local", "agent", "importer", "manufacturer"), [THREE]),
    "add_last": (_to(THREE, "local", "importer", "manufacturer", "agent"), [THREE]),
    "add_and_remove": (_to(THREE, "local", "manufacturer", "agent"), [THREE]),
    "replace_in_place": (_to(THREE, "local", "agent", "manufacturer"), [THREE]),
    "replace_every_option": (_to(TWO, "in", "out"), [TWO]),
    "one_removal_in_each_of_two_lists": (_both(_to(THREE, "local", "manufacturer"), _to(FOUR, "cash", "cheque", "mada")),
                                         [FOUR, THREE]),
    "a_removal_and_an_add_in_two_lists": (_both(_to(THREE, "importer", "manufacturer"),
                                                _to(TWO, "receive", "pay", "refund")), [TWO, THREE]),
}


def _pointer(where):
    return f"/entities/{where[0]}/fields/{where[1]}/options"


def _change(base, target, reg, mp, schemas=None):
    r = compile_blueprint(target, reg, mp, environment="sandbox", base=base, artifact_schemas=schemas,
                          adapter_features={"splitLinkCycles": True})
    assert r.ok, [str(i) for i in r.errors]
    return r.artifact


def _reorders(a):
    return {s["pointer"]: s for s in a["steps"] if s["kind"] == "option.reorder"}


def _assert_pair(fwd, base, target, lists):
    """One complete derived reorder for each list, in both directions, between the additions and the removals."""
    d = diff(base, target)
    for a, frm, to, source in ((fwd, base, target, d), (fwd["inverse"], target, base, invert(d))):
        assert not list(H.ARTIFACT_VALIDATOR.iter_errors(a)) and art.check(a) == []
        assert set(_reorders(a)) == {_pointer(w) for w in lists}
        for where in lists:
            pointer, before, after = _pointer(where), _values(frm, where), _values(to, where)
            step = _reorders(a)[pointer]
            members = sorted(op["pointer"] for op in source["ops"] if op["pointer"].startswith(pointer + "/"))
            assert step["sourceOps"] == [] and step["derivedFrom"] == members
            assert step["subject"] == {"kind": "field", "id": where[1], "parents": [{"kind": "entity", "id": where[0]}]}
            assert step["params"]["order"] == after + [v for v in before if v not in after]
            assert step["params"]["previousOrder"] == before + sorted(v for v in after if v not in before)
            own = {s["kind"]: s for s in a["steps"] if s["pointer"].startswith(pointer + "/")}
            assert own and all(s["phase"] < step["phase"] and s["seq"] < step["seq"] for k, s in own.items() if k == "option.add")
            assert all(s["phase"] > step["phase"] and s["seq"] > step["seq"] for k, s in own.items() if k == "option.quarantine")


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("name", MEMBERS)
def test_a_change_of_members_carries_a_complete_derived_reorder_in_both_directions(name, schema):
    edit, lists = MEMBERS[name]
    base, reg, mp = _inputs()
    target = _rev2(base, edit)
    fwd = _change(base, target, reg, mp, SCHEMAS[schema])
    # a change with no op at /modules stays 0.4.0 for an adapter that lists 0.5.0
    assert fwd["artifactSchema"] == fwd["inverse"]["artifactSchema"] == ("0.4.0" if schema == "0.5.0" else schema)
    _assert_pair(fwd, base, target, lists)


def _site(base, reg, mp):
    h, tk, _ = _fake()
    initial = H.compile_fixture(bp=base, reg=reg, mp=mp).artifact
    assert tk.provision(h, blueprint_id=base["meta"]["id"], target=initial["engineTarget"], site_class="sandbox")["ok"]
    assert tk.apply_artifact(h, initial)["result"]["status"] == "applied"
    return h, tk


def _on_site(h, tk, where):
    entity = next(e for e in tk.export(h)["export"]["sections"]["entities"] if e["id"] == where[0])
    return next(f for f in entity["fields"] if f["id"] == where[1])["options"]


@pytest.mark.parametrize("name", MEMBERS)
def test_forward_then_undo_gives_the_exact_old_list_on_the_reference_adapter(name):
    edit, lists = MEMBERS[name]
    base, reg, mp = _inputs(_fake()[2])
    target = _rev2(base, edit)
    h, tk = _site(base, reg, mp)
    before, old = tk.export(h)["exportHash"], [_on_site(h, tk, w) for w in lists]
    fwd = _change(base, target, reg, mp)
    out = tk.apply_artifact(h, fwd)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert [[o["value"] for o in _on_site(h, tk, w)] for w in lists] == [_values(target, w) for w in lists]
    back = tk.rollback(h, fwd, approvals=_rollback_approvals(tk))
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert [_on_site(h, tk, w) for w in lists] == old and tk.export(h)["exportHash"] == before


@pytest.mark.parametrize("name", ["remove_first", "remove_middle", "remove_last", "remove_first_of_two"])
def test_a_removal_that_fails_at_the_end_is_compensated_to_the_exact_old_list(name):
    edit, (where,) = MEMBERS[name]
    base, reg, mp = _inputs(_fake()[2])
    h, tk = _site(base, reg, mp)
    before, old = tk.export(h)["exportHash"], _on_site(h, tk, where)
    h.fault("reconcile")
    out = tk.apply_artifact(h, _change(base, _rev2(base, edit), reg, mp))
    assert out["ok"] and out["result"]["status"] == "compensated", out
    assert _on_site(h, tk, where) == old and tk.export(h)["exportHash"] == before


def test_two_removals_in_two_plans_are_undone_one_after_the_other():
    base, reg, mp = _inputs(_fake()[2])
    second = _rev2(base, _to(THREE, "local", "manufacturer"))
    third = _rev2(second, _to(THREE, "manufacturer"))
    h, tk = _site(base, reg, mp)
    plans = [_change(base, second, reg, mp), _change(second, third, reg, mp)]
    for plan in plans:
        assert tk.apply_artifact(h, plan)["result"]["status"] == "applied"
    for plan, revision in zip(reversed(plans), (second, base)):
        back = tk.rollback(h, plan, approvals=_rollback_approvals(tk))
        assert back["ok"] and back["result"]["status"] == "applied", back
        assert [o["value"] for o in _on_site(h, tk, THREE)] == _values(revision, THREE)


def test_the_only_option_left_cannot_be_removed_but_its_steps_would_pair():
    """The Blueprint schema asks for at least one option, so the compile refuses an empty list. The rule itself has no gap there."""
    base, reg, mp = _inputs()
    one = _rev2(base, _to(TWO, "receive"))
    none = _rev2(one, _to(TWO))
    assert _refused(none, one, reg, mp)
    d = diff(one, none)
    for source, frm, to, restores in ((d, one, none, False), (invert(d), none, one, True)):
        steps, _, issues = steps_from_diff(source, frm, to, restores=restores)
        (step,) = [s for s in steps if s["kind"] == "option.reorder"]
        assert issues == [] and step["params"] == {"order": ["receive"], "previousOrder": ["receive"]}
        assert step["derivedFrom"] == [_pointer(TWO) + "/receive"]


def test_an_artifact_approved_before_this_rule_still_applies_and_undoes_on_the_reference_adapter():
    """What a compile gave before ADR-0196: a quarantine forward, an add in the inverse, no reorder and no check that the
    list exists, schema 0.1.0."""
    base, reg, mp = _inputs(_fake()[2])
    old = copy.deepcopy(_change(base, _rev2(base, MEMBERS["remove_middle"][0]), reg, mp))
    for part in (old["inverse"], old):  # the inverse first: the forward's hash covers it
        part["artifactSchema"] = "0.1.0"
        part["steps"] = [dict(s, seq=i) for i, s in enumerate((s for s in part["steps"] if "derivedFrom" not in s), 1)]
        checks = [c for c in part["postConditions"] if (c["check"], c["pointer"]) != ("exists", _pointer(THREE))]
        assert len(checks) == len(part["postConditions"]) - 1
        part["postConditions"] = [dict(c, id=f"pc_{i:03d}") for i, c in enumerate(checks, 1)]
        art.seal(part)
    assert [s["kind"] for s in old["steps"]] == ["option.quarantine"] and art.check(old) == []
    h, tk = _site(base, reg, mp)
    before = tk.export(h)["exportHash"]
    assert tk.apply_artifact(h, old)["result"]["status"] == "applied"
    back = tk.rollback(h, old, approvals=_rollback_approvals(tk))
    assert back["ok"] and back["result"]["status"] == "applied", back
    assert tk.export(h)["exportHash"] == before


def test_a_removal_that_the_diff_does_not_name_is_refused():
    base, _, _ = _inputs()
    target = _rev2(base, MEMBERS["remove_middle"][0])
    d = diff(base, target)
    d["ops"] = [op for op in d["ops"] if not op["pointer"].startswith(_pointer(THREE))]
    assert [(i.code, i.path) for i in steps_from_diff(d, base, target)[2]] == [("CMP-ART-001", _pointer(THREE))]


def _reordered(t):
    _field(t, *THREE)["options"].reverse()


def test_a_change_of_order_alone_keeps_the_step_of_its_own_op():
    base, reg, mp = _inputs()
    fwd = _change(base, _rev2(base, _reordered), reg, mp)
    assert fwd["artifactSchema"] == fwd["inverse"]["artifactSchema"] == "0.1.0"
    for a in (fwd, fwd["inverse"]):
        (step,) = a["steps"]
        assert step["kind"] == "option.reorder" and step["sourceOps"] == [_pointer(THREE)] and "derivedFrom" not in step


def test_a_removal_with_a_reorder_op_of_its_own_keeps_that_one_reorder():
    base, reg, mp = _inputs()
    fwd = _change(base, _rev2(base, _to(THREE, "manufacturer", "local")), reg, mp)
    for a, order in ((fwd, ["manufacturer", "local", "importer"]), (fwd["inverse"], ["local", "importer", "manufacturer"])):
        (step,) = _reorders(a).values()
        assert step["sourceOps"] == [_pointer(THREE)] and "derivedFrom" not in step and step["params"]["order"] == order


def test_a_change_beside_the_list_or_a_single_field_removal_derives_nothing():
    base, reg, mp = _inputs()

    def label(t):
        _field(t, *THREE)["labels"]["en"] = "Kind of supplier"

    def drop_field(t):
        entity = next(e for e in t["entities"] if e["id"] == "supplier")
        entity["fields"] = [f for f in entity["fields"] if f["id"] != "supplier_type"]  # its list leaves with the field

    for edit in (label, drop_field):
        fwd = _change(base, _rev2(base, edit), reg, mp)
        assert fwd["artifactSchema"] == "0.1.0"
        assert all("derivedFrom" not in s for a in (fwd, fwd["inverse"]) for s in a["steps"])


def test_the_compile_of_a_removal_gives_the_same_bytes_twice():
    base, reg, mp = _inputs()
    target = _rev2(base, MEMBERS["one_removal_in_each_of_two_lists"][0])
    first, again = (_change(copy.deepcopy(base), copy.deepcopy(target), reg, mp) for _ in range(2))
    assert art.to_bytes(first) == art.to_bytes(again)
