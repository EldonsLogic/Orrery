"""ADP-C-085 and the role part of ADP-C-081 (since 0.5.0, 5.6.6 and 9.4 item 8): rights while a module is off, on an entity
that is on the site and whose mapping entry went with the module. What a role loses ends at once, what it gains waits until the
module is on, and the undo of a step, also in a rollback, gives back exactly what that step took.

The compiler makes the artifacts. An adapter that lists 0.5.0 has to pass ADP-C-085 itself, with the mapping that the harness gives it
and the right read through `right_probe` (harness.py); the test adapter does not list it yet, so the cases run on `WithCertified`
(module_build.py), and ADP-C-085 is red on it without the mapping that names the module."""
import copy

import pytest

from adapter import testkit as t
from adapter.fake_rights import MOST, role_refusal
from adapter.harness import FakeHarness
from conftest import CheckedHarness, assert_no_effect, optional
from module_build import M, WithCertified, apply, compiled, gives_mapping, new_site, next_plan, plan, revision, rollback, rollback_call, send, through


def _permission(bp, entity="bom"):
    return next(p for p in bp["roles"][0]["permissions"] if p["entity"] == entity)


def _send(h, op, artifact, **more):
    return h.call(op, t.ctx(version=artifact["artifactSchema"]), {"artifact": artifact, **more})


def _apply(h, artifact, planned):
    return _send(h, "apply", artifact, idempotencyKey=t.key(), planToken=planned["planToken"], approvals=t.approvals_for(planned, artifact))


def _applied(h, artifact):
    planned = _send(h, "plan", artifact)
    assert planned["ok"], planned
    out = _apply(h, artifact, planned["result"])
    assert out["ok"] and out["result"]["status"] == "applied", out


def _revisions():
    """bom is on the site and manufacturing is off; it is switched on; the owner may submit a bill of materials."""
    off, on = M._with((), 1), M._with(("manufacturing",), 2)
    for bp in (off, on):
        _permission(bp)["actions"].remove("submit")
    more = copy.deepcopy(on)
    more["meta"]["revision"] = 3
    _permission(more)["actions"].append("submit")
    return off, on, more


def _granting(bp):
    """The example mapping as this revision needs it. As long as `bom` has an entry, it grants the owner there what the role says."""
    m = M.mapping_for(bp)
    if "bom" in [e["blueprintEntity"] for e in m["entities"]]:
        assert m["roles"][0]["blueprintRole"] == "owner"
        m["roles"][0]["grants"].append({"blueprintEntity": "bom", "actions": list(_permission(bp)["actions"])})
    return m


def _submits(reach):
    return "submit" in (reach or {"actions": []})["actions"]


def right_too_early(h, mapped=True):
    off, on, more = _revisions()
    for bp in (off, on, more) if mapped else ():
        gives_mapping(h, bp, _granting(bp))
    build = compiled(off)
    assert t.provision(h, site_class="sandbox", target=build["engineTarget"], blueprint_id=build["blueprint"]["id"])["ok"]
    _applied(h, build)
    both = compiled({**more, "meta": on["meta"]}, off)
    assert [s["kind"] for s in both["steps"]] == ["role.upsert", "module.enable"]
    before, events = t.snapshot(h), len(h.events())
    planned = _send(h, "plan", both)
    assert planned["ok"], planned
    planned = planned["result"]
    role = planned["steps"][0]
    reach = optional(h.right_probe, "owner", "bom")
    assert not _submits(reach)
    assert planned["verdict"] == "rejected" and (role["disposition"], role.get("reasonCode")) == ("blocked", "module_off")
    assert role["moduleOff"] == [{"role": "owner", "entity": "bom", "module": "manufacturing"}]
    refused = _apply(h, both, planned)["result"]
    assert refused["status"] == "rejected" and refused["error"]["details"]["reasonCode"] == "module_off"
    assert t.snapshot(h) == before and optional(h.right_probe, "owner", "bom") == reach
    assert {e["type"] for e in h.events()[events:]} <= {"blueprint.apply_failed"}
    # the way out: the module in a plan of its own, and the right in the next one
    alone = compiled(on, off)
    if [s.get("reasonCode") for s in _send(h, "plan", alone)["result"]["steps"]] == ["unsupported_value_type"]:
        return False  # 9.4 item 8: no adapter can switch manufacturing on before BPL-058
    _applied(h, alone)
    assert not _submits(optional(h.right_probe, "owner", "bom"))
    _applied(h, compiled(more, on))
    assert _submits(optional(h.right_probe, "owner", "bom"))
    return True


@pytest.mark.usefixtures("module_steps")
def test_adp_c_085_a_right_does_not_come_with_the_module_it_waits_for(h):
    right_too_early(h)


def test_adp_c_085_the_reference_passes_and_without_the_mapping_it_does_not():
    assert right_too_early(CheckedHarness(FakeHarness(WithCertified())))
    with pytest.raises(AssertionError, match="needs_gate_approval"):
        right_too_early(CheckedHarness(FakeHarness(WithCertified())), mapped=False)


def test_adp_c_085_a_right_taken_away_or_on_an_entity_that_the_plan_adds_passes():
    """Beside a switch-on: what is taken away ends at once, and an entity that is new in this plan had no entry to lose."""
    off, on, more = _revisions()
    less = copy.deepcopy(on)
    _permission(less)["actions"].remove("update")
    for base, target in ((off, less), M.revisions("enable-new-entities")):
        h, _ = through(base)
        change = next_plan(h, base, target)
        assert {"role.upsert", "module.enable"} <= {s["kind"] for s in change["steps"]}
        assert apply(h, change)["status"] == "applied"


# ------------------------------------------------------------------ ADP-C-081: crm and marketing off, sales_rep on crm_activity
REP, ENTITY = "sales_rep", "crm_activity"
WAITS = [{"role": REP, "entity": ENTITY, "module": "crm"}]


def _rep(bp):
    return next(r for r in bp["roles"] if r["id"] == REP)


def _row(bp, entity=ENTITY):
    return next(p for p in _rep(bp)["permissions"] if p["entity"] == entity)


def _mapping(bp):
    """The example mapping as this revision needs it, with a grant for the role as long as the entity has an entry: what the
    role says, and `due_at` is read-only by the grant alone."""
    m = M.mapping_for(bp)
    if ENTITY in [e["blueprintEntity"] for e in m["entities"]] and (row := next((p for p in _rep(bp)["permissions"] if p["entity"] == ENTITY), None)):
        masks = {"due_at": "read", **{f: "read" for f in row.get("readOnlyFields", [])}, **{f: "none" for f in row.get("hiddenFields", [])}}
        m["roles"].append({"blueprintRole": REP, "grants": [{"blueprintEntity": ENTITY, "actions": list(row["actions"]), "fieldMasks": [
            {"blueprintField": f, "access": a} for f, a in masks.items()]}]})
    return m


def _off(edit=lambda bp: None):
    """(site, its revision): built with crm on, then switched off. `edit` changes the role in both revisions."""
    on, off = revision(("crm",), 1), revision((), 2)
    edit(on), edit(off)
    return through(on, off, mappings={1: _mapping(on), 2: _mapping(off)})[0], off


def _changed(bp, edit):
    out = copy.deepcopy(bp)
    out["meta"]["revision"] += 1
    edit(out)
    return out


def _next(h, base, target):
    return next_plan(h, base, target, _mapping(target))


def _reach(h, entity=ENTITY):
    return h.adapter.right_probe("t_alpha", REP, entity)


def _scope(kind, *values):
    return lambda bp: _rep(bp).update(scope={"type": kind, **({"values": list(values)} if values else {})})


def _set(**change):
    return lambda bp: _row(bp).update(change)


def _drop_row(bp):
    _rep(bp)["permissions"].remove(_row(bp))


ALL = ["create", "read", "update"]
FULL = {"actions": ALL, "closed": {"due_at": 1}, "scope": {"type": "own_records"}}


def test_adp_c_081_switching_a_module_off_and_on_takes_no_right_and_gives_none():
    on, off, again = revision(("crm",), 1), revision((), 2), revision(("crm",), 3)
    h, _ = through(on, mappings={1: _mapping(on)})
    before = t.export(h)["export"]["sections"]
    assert _reach(h) == FULL and _reach(h, "bom") is None
    assert h.adapter.right_probe("t_alpha", "owner", ENTITY) is None  # the Blueprint says so, but the mapping has no grant
    for base, target in ((on, off), (off, again)):
        assert apply(h, _next(h, base, target))["status"] == "applied"
        now = t.export(h)["export"]["sections"]
        assert _reach(h) == FULL and (now["roles"], now["entities"]) == (before["roles"], before["entities"])


def test_adp_c_081_a_role_step_that_leaves_the_right_alone_changes_nothing_there():
    h, off = _off()
    def other(bp):
        _rep(bp)["labels"]["en"] = "Seller"
        _row(bp, "lead")["actions"].append("delete")  # the entry of a lead stayed: a role step works there as always
    art = _next(h, off, _changed(off, other))
    assert [s["kind"] for s in art["steps"]] == ["role.upsert"] and apply(h, art)["status"] == "applied"
    assert _reach(h) == FULL


TAKES = {  # name -> (how the role was, what the step makes of it, what the role reaches then)
    "an action": (_set(), _set(actions=["read", "update"]), {**FULL, "actions": ["read", "update"]}),
    "a field hidden": (_set(), _set(hiddenFields=["subject"]), {**FULL, "closed": {"due_at": 1, "subject": 2}}),
    "a field read-only": (_set(), _set(readOnlyFields=["subject"]), {**FULL, "closed": {"due_at": 1, "subject": 1}}),
    "read-only to hidden": (_set(readOnlyFields=["subject"]), lambda bp: (_row(bp).pop("readOnlyFields"), _set(hiddenFields=["subject"])(bp)),
                            {**FULL, "closed": {"due_at": 1, "subject": 2}}),
    "a narrower range": (_scope("company"), _scope("own_records"), FULL),
    "a location less": (_scope("warehouse", "wip_store", "fg_store"), _scope("warehouse", "wip_store"),
                        {**FULL, "scope": {"type": "warehouse", "values": ["wip_store"]}}),
    "the whole permission": (_set(), _drop_row, None),
    "the permission, with another range": (_set(), lambda bp: (_drop_row(bp), _scope("company")(bp)), None),
}


@pytest.mark.parametrize("name", TAKES)
def test_adp_c_081_what_a_role_loses_ends_at_once_and_the_undo_gives_back_exactly_that(name):
    was, edit, then = TAKES[name]
    h, off = _off(was)
    before, there = _reach(h), t.export(h)["export"]
    less = _changed(off, edit)
    art = _next(h, off, less)
    assert apply(h, art)["status"] == "applied" and _reach(h) == then != before
    # the plan of the undo is judged as the rollback is; by hand it does not run
    undo = art["inverse"]
    assert plan(h, undo)["verdict"] == "needs_gate_approval"
    held = t.snapshot(h)
    out = _by_hand(h, undo)
    assert out["status"] == "rejected" and out["error"]["code"] == "plan_rejected" and t.snapshot(h) == held
    # the same change as a plan of its own waits for the module, when it gives anything back there
    back = _next(h, less, _changed({**off, "meta": less["meta"]}, lambda bp: None))
    assert plan(h, back)["verdict"] == "rejected"
    assert rollback(h, art)["status"] == "applied" and _reach(h) == before and t.export(h)["export"] == there


def _by_hand(h, artifact):
    planned = plan(h, artifact)
    r = send(h, "apply", artifact, idempotencyKey=t.key(), planToken=planned["planToken"], approvals=t.approvals_for(planned, artifact))
    assert r["ok"], r
    return r["result"]


GAINS = {
    "an action": (_set(), _set(actions=[*ALL, "delete"])),
    "one for another": (_set(), _set(actions=["read", "update", "delete"])),
    "hidden to read-only": (_set(hiddenFields=["subject"]), lambda bp: (_row(bp).pop("hiddenFields"), _set(readOnlyFields=["subject"])(bp))),
    "hidden to open": (_set(hiddenFields=["subject"]), lambda bp: _row(bp).pop("hiddenFields")),
    "read-only to open": (_set(readOnlyFields=["subject"]), lambda bp: _row(bp).pop("readOnlyFields")),
    "a wider range": (_set(), _scope("company")),
    "a location more": (_scope("warehouse", "wip_store"), _scope("warehouse", "wip_store", "fg_store")),
    "a range that is not surely narrower": (_set(), _scope("branch", "hq")),
    "a permission it did not have": (_drop_row, lambda bp: _rep(bp)["permissions"].append({"entity": ENTITY, "actions": ["read"]})),
}


@pytest.mark.parametrize("name", GAINS)
def test_adp_c_081_what_a_role_gains_waits_until_the_module_is_on(name):
    was, edit = GAINS[name]
    h, off = _off(was)
    before, events, right = t.snapshot(h), len(h.events()), _reach(h)
    more = _changed(off, edit)
    for art in (_next(h, off, more), _next(h, off, {**more, "modules": revision(("crm",), 3)["modules"]})):  # alone, and with the switch-on
        planned = plan(h, art)
        role = next(p for p, s in zip(planned["steps"], art["steps"]) if s["kind"] == "role.upsert")
        assert (planned["verdict"], role["disposition"], role["reasonCode"], role["moduleOff"]) == ("rejected", "blocked", "module_off", WAITS)
        out = apply(h, art)
        assert out["status"] == "rejected" and out["error"]["details"] == {"stepSeq": role["seq"], "reasonCode": "module_off"}
        assert t.snapshot(h) == before and _reach(h) == right
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"] * 2)
    on = revision(("crm",), 3)
    was(on)
    assert apply(h, _next(h, off, on))["status"] == "applied" and _reach(h) == right
    later = _changed(on, edit)
    assert apply(h, _next(h, on, later))["status"] == "applied" and _reach(h) != right


def test_adp_c_081_a_role_that_the_site_does_not_have_waits_too():
    h, off = _off()
    art = _next(h, off, _changed(off, lambda bp: bp["roles"].append({**copy.deepcopy(_rep(bp)), "id": "helper"})))
    assert [s["moduleOff"] for s in plan(h, art)["steps"]] == [[{**WAITS[0], "role": "helper"}]]


@pytest.mark.parametrize("first,second", [({"actions": ALL}, {"actions": ["read", "delete"]}),
                                          ({"actions": ALL, "hiddenFields": ["subject"]}, {"actions": ["read"]})], ids=["an action", "an open field"])
def test_adp_c_081_a_permission_given_twice_counts_together(first, second):
    """No compiler makes it; the wider of the two would hold on the record."""
    h, off = _off(_set(hiddenFields=["subject"]))
    art = _next(h, off, _changed(off, _set(actions=["read"])))
    role = art["steps"][0]["params"]["definition"]
    role["permissions"] = [p for p in role["permissions"] if p["entity"] != ENTITY] + [{"entity": ENTITY, **p} for p in (first, second)]
    if "hiddenFields" not in first:
        role["permissions"][-1]["hiddenFields"] = role["permissions"][-2]["hiddenFields"] = ["subject"]
    planned = plan(h, t.seal(art))
    assert planned["verdict"] == "rejected" and planned["steps"][0]["moduleOff"] == WAITS


def test_adp_c_085_a_base_revision_without_any_mapping_has_no_entry_for_the_entity():
    off, on, more = _revisions()
    h = new_site(off)
    assert apply(h, compiled(off))["status"] == "applied"
    art = next_plan(h, off, more)
    assert plan(h, art)["steps"][0]["moduleOff"] == [{"role": "owner", "entity": "bom", "module": "manufacturing"}]


def test_adp_c_081_an_entry_that_no_module_brings_back_holds_no_right():
    """Such a mapping does not pass the compiler (rule 11): the adapter has no module to name, and does not stop on it."""
    h, off = _off()
    m = _mapping(off)
    m["entities"] = [e for e in m["entities"] if e["blueprintEntity"] != "lead"]
    h.adapter.use_mapping(m, 2), h.adapter.sites["t_alpha"].built[0]["entities"].append({"blueprintEntity": "lead", "engineDocType": "Lead"})
    more = _changed(off, lambda bp: _row(bp, "lead")["actions"].append("delete"))
    assert plan(h, compiled(more, off))["verdict"] == "needs_gate_approval"


def test_adp_c_081_more_entities_than_a_plan_may_name_are_named_by_id():
    role = {"id": REP, "scope": {"type": "company"}, "permissions": [{"entity": f"e_{n:03d}", "actions": ["read"]} for n in range(MOST + 1)]}
    _, waits = role_refusal(None, role, {p["entity"]: "crm" for p in reversed(role["permissions"])})
    assert [w["entity"] for w in waits] == [f"e_{n:03d}" for n in range(MOST)]


@pytest.mark.parametrize("bad", [{"permissions": [{"entity": ENTITY}]}, {"scope": {"values": ["hq"]}}, {"permissions": "x"}])
def test_adp_c_081_a_role_of_a_shape_no_compiler_makes_is_a_refusal_never_a_crash(bad):
    h, off = _off()
    art = _next(h, off, _changed(off, _set(actions=["read"])))
    art["steps"][0]["params"]["definition"].update(bad)
    assert plan(h, t.seal(art))["verdict"] == "rejected"


# ------------------------------------------------------------------ the undo
def test_adp_c_081_a_rollback_gives_back_a_right_that_ended_with_the_switch_off():
    """One plan ends a right and switches the module off. Its undo gives the right back while the entry is still gone."""
    on, less = revision(("crm",), 1), revision((), 2)
    _set(actions=["read"])(less)
    h, _ = through(on, mappings={1: _mapping(on)})
    art = _next(h, on, less)
    assert {s["kind"] for s in art["steps"]} == {"role.upsert", "module.disable"}
    assert apply(h, art)["status"] == "applied" and _reach(h)["actions"] == ["read"]
    assert plan(h, art["inverse"])["verdict"] == "needs_gate_approval"
    assert rollback(h, art)["status"] == "applied" and _reach(h) == FULL


@pytest.mark.parametrize("stage", ["execute", "reconcile"])
def test_adp_c_081_the_undo_of_a_failed_run_gives_back_what_it_took(stage):
    h, off = _off()
    art = _next(h, off, _changed(off, lambda bp: (_set(actions=["read"])(bp), bp["roles"][0]["labels"].update(en="Boss"))))
    assert [s["subject"]["id"] for s in art["steps"]] == ["owner", REP]
    h.fault(stage, step_seq=2 if stage == "execute" else None)
    before = t.snapshot(h)
    assert apply(h, art)["status"] == "compensated" and _reach(h) == FULL and t.snapshot(h) == before


def test_adp_c_081_an_undo_that_gives_more_than_was_taken_is_not_one():
    h, off = _off()
    art = _next(h, off, _changed(off, _set(actions=["read"])))
    next(p for p in art["inverse"]["steps"][0]["params"]["definition"]["permissions"] if p["entity"] == ENTITY)["actions"].append("delete")
    assert apply(h, t.seal(art))["status"] == "applied"
    assert plan(h, art["inverse"])["steps"][0]["moduleOff"] == WAITS
    out = rollback(h, art)
    assert out["status"] == "rejected" and out["error"]["details"]["reasonCode"] == "module_off" and _reach(h)["actions"] == ["read"]


def _twin(art):
    """Another artifact of the same change: the same steps and revisions, another digest."""
    out = copy.deepcopy(art)
    for part in (out, out["inverse"]):
        part["compiler"]["version"] = "9.9.9"
    return t.seal(out)


def _same_id_other_content(h, art):
    h.adapter.sites["t_alpha"].undo[art["artifactId"]]["digest"] = "sha256:" + "0" * 64


@pytest.mark.parametrize("edit,reason", [(_set(actions=["read"]), "module_off"), (lambda bp: _rep(bp)["labels"].update(en="Seller"), "definition_conflict")],
                         ids=["a right", "a label"])
def test_adp_c_081_only_the_stored_undo_of_the_artifact_the_site_is_on_is_one(edit, reason):
    """The site stands on the same revision, reached by another artifact; or the digest is another one: no step of it can run."""
    h, off = _off()
    art = _next(h, off, _changed(off, edit))
    twin = _twin(art)
    assert apply(h, art)["status"] == rollback(h, art)["status"] == apply(h, twin)["status"] == "applied"
    assert plan(h, twin["inverse"])["verdict"] == "needs_gate_approval"
    for refused in (art["inverse"], None):
        if refused is None:
            _same_id_other_content(h, twin)
            refused = twin["inverse"]
        before, planned = t.snapshot(h), plan(h, refused)
        assert planned["verdict"] == "rejected" and [(s["disposition"], s["reasonCode"]) for s in planned["steps"]] == [("blocked", reason)]
        assert send(h, "preview", refused)["result"]["verdict"] == "rejected" and t.snapshot(h) == before


def test_adp_c_081_after_a_later_change_an_older_undo_is_not_one_any_more():
    h, off = _off()
    first = _changed(off, _set(actions=["read"]))
    art = _next(h, off, first)
    later = _changed(first, lambda bp: bp["roles"][0]["labels"].update(en="Boss"))
    assert apply(h, art)["status"] == apply(h, _next(h, first, later))["status"] == "applied"
    assert t.code_of(send(h, "plan", art["inverse"])) == "base_revision_mismatch"
    out = rollback(h, art)
    assert out["status"] == "rejected" and out["error"]["details"]["reasonCode"] == "not_latest"


def test_adp_c_081_the_plan_of_an_undo_that_is_not_exact_is_refused_like_the_rollback():
    base, target = revision(("projects",), 1), revision(("projects",), 2)
    next(s for s in target["modules"]["projects"]["taskStatuses"] if s["engineStatus"] == "working")["engineStatus"] = "pending_review"
    h, _ = through(base)
    art = next_plan(h, base, target)
    assert art["risk"]["irreversibleSteps"] == 1 and apply(h, art)["status"] == "applied"
    assert plan(h, art["inverse"])["verdict"] == "rejected"
    assert rollback(h, art)["error"]["details"]["reasonCode"] == "irreversible_step"


def test_adp_c_081_the_rollback_of_a_switch_on_waits_for_the_gate_and_the_undo_of_a_failed_run_does_not():
    """It switches the module off, which is always held for the gate (9.5)."""
    off, on = revision((), 1), revision(("crm",), 2)
    h, _ = through(off)
    art = next_plan(h, off, on)
    h.fault("reconcile")
    assert apply(h, art)["status"] == "compensated"
    assert apply(h, art)["status"] == "applied"
    r = h.call("rollback", t.ctx(version="0.5.0"), {"idempotencyKey": t.key(), "forwardArtifact": art, "reason": "owner_request",
                                                    "approvals": {"rollbackApproved": t.ulid()}})
    assert r["result"]["error"]["code"] == "approval_missing" and r["result"]["error"]["details"] == {"fields": ["/approvals/gateApproved"]}
    assert rollback_call(h, art)["result"]["status"] == "applied"
