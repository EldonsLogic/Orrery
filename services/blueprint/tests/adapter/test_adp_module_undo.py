"""ADP-C-086 and ADP-C-087 (since 0.5.0, engine-adapter.md 5.3, 9.4 item 8 and 9.6): the plan of an undo says that it stands for a
rollback, only the stored undo of the artifact the site is on is one, and an undo that lacks a step is refused before anything runs.

The compiler makes the artifacts; the cases run on `WithCertified` (module_build.py). Synthetic data only."""
import copy

import pytest

from adapter import testkit as t
from conftest import assert_no_effect
from module_build import M, apply, compiled, new_site, next_plan, plan, revision, rollback, sample, send, site_on, through, together_plan
from test_adp_module_off import _changed, _next, _off, _set

NOT_CURRENT = ("blocked", "undo_not_current")


def _on(*modules, frm=()):
    """(site on the revision before, its artifact to the revision with these modules)."""
    off, on = revision(frm, 1), revision(modules, 2)
    h, _ = through(off)
    return h, next_plan(h, off, on)


def _codes(planned):
    return {(s["disposition"], s.get("reasonCode")) for s in planned["steps"]}


# ------------------------------------------------------------------ the plan of an undo (ADP-C-086)
def test_adp_c_086_the_plan_of_the_stored_undo_says_that_it_stands_for_a_rollback():
    h, art = _on("crm")
    assert "carriedOutBy" not in plan(h, art)  # missing: `apply`
    assert apply(h, art)["status"] == "applied"
    planned = plan(h, art["inverse"])
    assert planned["carriedOutBy"] == "rollback" and planned["verdict"] == "needs_gate_approval"
    before, events = t.snapshot(h), len(h.events())
    out = send(h, "apply", art["inverse"], idempotencyKey=t.key(), planToken=planned["planToken"],
               approvals=t.approvals_for(planned, art["inverse"]))["result"]
    assert (out["status"], out["error"]["code"], out["error"]["details"]) == ("rejected", "plan_rejected", {"fields": ["/artifact/kind"]})
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])
    assert rollback(h, art)["status"] == "applied"


def test_adp_c_086_an_answer_at_an_older_version_does_not_have_the_field():
    """A change without a module step keeps its older version (4.3), and the closed answer of that version has no such field."""
    h, off = _off()
    art = _next(h, off, _changed(off, _set(actions=["read"])))
    assert art["artifactSchema"] == "0.4.0" and apply(h, art)["status"] == "applied"
    planned = plan(h, art["inverse"])
    assert planned["verdict"] == "needs_gate_approval" and "carriedOutBy" not in planned


def _twin(art):
    out = copy.deepcopy(art)
    for part in (out, out["inverse"]):
        part["compiler"]["version"] = "9.9.9"
    return t.seal(out)


def test_adp_c_086_an_undo_that_is_not_the_stored_one_is_blocked_at_every_step():
    """The right base, reached by another artifact of the same change."""
    h, art = _on("crm", "marketing")
    assert apply(h, _twin(art))["status"] == "applied"
    before, planned = t.snapshot(h), plan(h, art["inverse"])
    assert len(planned["steps"]) == 2 and _codes(planned) == {NOT_CURRENT} and planned["verdict"] == "rejected"
    assert not {"carriedOutBy", "cannotBeUndone"} & set(planned) and t.snapshot(h) == before


def test_adp_c_086_another_base_is_said_first_and_so_is_a_site_that_waits_for_a_person():
    h, art = _on("crm")
    other = _twin(art)["inverse"]
    assert t.code_of(send(h, "plan", other)) == "base_revision_mismatch"
    assert apply(h, art)["status"] == "applied"
    h.set_site_state("t_alpha", "recovery_required")
    assert _codes(plan(h, other)) == {("blocked", "recovery_required")}


def test_adp_c_086_the_stored_undo_that_does_not_give_the_exact_state_back_is_rejected_and_still_the_stored_one():
    base, target = revision(("projects",), 1), revision(("projects",), 2)
    next(s for s in target["modules"]["projects"]["taskStatuses"] if s["engineStatus"] == "working")["engineStatus"] = "pending_review"
    h, _ = through(base)
    art = next_plan(h, base, target)
    assert art["risk"]["irreversibleSteps"] == 1 and apply(h, art)["status"] == "applied"
    planned = plan(h, art["inverse"])
    assert (planned["verdict"], _codes(planned), planned["carriedOutBy"]) == ("rejected", {("blocked", "definition_conflict")}, "rollback")


def _longer(on=("crm",)):
    off, target = revision((), 1), revision(on, 2)
    for bp, length in ((off, 40), (target, 60)):
        bp["entities"][0]["fields"][0].update(type="string", maxLength=length)
    h, _ = through(off)
    return h, (together_plan if on else next_plan)(h, off, target)


def test_adp_c_086_a_plan_that_cannot_be_undone_says_so_before_anybody_approves():
    """By what the artifact is: a step of it or of its undo that is not reversible, or no undo at all."""
    h, art = _longer()
    assert art["risk"]["irreversibleSteps"] == 0 and plan(h, art)["cannotBeUndone"] is True
    assert apply(h, art)["status"] == "applied" and rollback(h, art)["error"]["details"]["reasonCode"] == "irreversible_step"
    assert "cannotBeUndone" not in plan(h, art["inverse"])  # an undo is carried out by `rollback`, which nothing undoes
    h, art = _on("crm")
    assert "cannotBeUndone" not in plan(h, art)
    first = revision(("crm",), 1)
    h = new_site(first)
    h.adapter.use_mapping(M.mapping_for(first), 1)
    assert plan(h, compiled(first))["cannotBeUndone"] is True


def test_adp_c_086_a_plan_at_an_older_version_says_it_too():
    """The first plan of two has no module step, so it is at 0.4.0, and it is the one that stays for good."""
    h, art = _longer(())
    assert art["artifactSchema"] == "0.4.0" and plan(h, art)["cannotBeUndone"] is True
    h, off = _off()
    assert "cannotBeUndone" not in plan(h, _next(h, off, _changed(off, _set(actions=["read"]))))


# ------------------------------------------------------------------ an undo that lacks a step (ADP-C-087)
def _refused(h, art, *pointers):
    before, events = t.snapshot(h), len(h.events())
    for op, more in (("plan", {}), ("preview", {}), ("apply", {"idempotencyKey": t.key(), "planToken": "pln_" + "x" * 20,
                                                               "approvals": {"changeApproved": t.ulid()}})):
        r = send(h, op, art, **more)
        assert t.code_of(r) == "invalid_request" and r["error"]["details"] == {"fields": sorted(pointers)}, (op, r)
    assert_no_effect(h, "t_alpha", before, events)


def _label(bp):
    bp["entities"][0]["labels"]["en"] = "Another name"


def _with_label():
    """Switches crm on and gives an entity another name: (site, artifact, pointer of the entity)."""
    off, on = revision((), 1), revision(("crm",), 2)
    _label(on)
    h, _ = through(off)
    return h, next_plan(h, off, on), "/entities/" + off["entities"][0]["id"]


@pytest.mark.parametrize("part", ["inverse", "forward"])
def test_adp_c_087_a_step_without_its_other_half_is_refused_on_both_sides(part):
    h, art, pointer = _with_label()
    assert plan(h, art)["verdict"] == "needs_gate_approval"
    side = art if part == "forward" else art["inverse"]
    side["steps"] = [s for s in side["steps"] if s["pointer"] != pointer]
    for n, s in enumerate(side["steps"], 1):
        s["seq"] = n
    _refused(h, t.seal(art), pointer)


def test_adp_c_087_the_other_half_is_of_the_same_property():
    h, art, pointer = _with_label()
    next(s for s in art["inverse"]["steps"] if s["pointer"] == pointer)["params"]["property"] = "/labels/ar"
    _refused(h, t.seal(art), pointer)


def test_adp_c_087_a_thing_that_one_run_adds_and_removes_needs_both_halves():
    """Only a hand-made artifact does this. Its undo has one step at the pointer, so a later failure could not be undone."""
    off, on = revision((), 1), revision(("crm",), 2)
    field = {"id": "note", "type": "string", "labels": {"ar": "ملاحظة", "en": "Note"}}
    entity = on["entities"][0]
    entity["fields"].append(field)
    h, _ = through(off)
    art = next_plan(h, off, on)
    pointer = f"/entities/{entity['id']}/fields/note"
    add = next(s for s in art["steps"] if s["pointer"] == pointer)
    quarantine = next(s for s in art["inverse"]["steps"] if s["pointer"] == pointer)
    art["steps"].append({**copy.deepcopy(quarantine), "sourceOps": add["sourceOps"]})
    art["steps"].sort(key=lambda s: s["phase"])
    for n, s in enumerate(art["steps"], 1):
        s["seq"] = n
    _refused(h, t.seal(art), pointer)


def test_adp_c_087_every_sample_and_an_artifact_without_an_undo_pass():
    for name in M.NAMES:
        base, _ = M.revisions(name)
        assert plan(site_on(base, sample(name)), sample(name))["verdict"] == "needs_gate_approval"
    first = revision(("crm",), 1)
    h = new_site(first)
    h.adapter.use_mapping(M.mapping_for(first), 1)
    art = compiled(first)
    assert art["inverse"] is None and plan(h, art)["verdict"] == "needs_gate_approval"


def _link(target, fid):
    return {"id": fid, "type": "link", "target": target, "labels": {"ar": "رابط", "en": "Link"}}


def _entity(like, eid, *links, relation=None):
    """The links stand before the title, so a split has to put the fields in order again (`field.reorder`)."""
    out = copy.deepcopy(like)
    out.update(id=eid, fields=[*links, {"id": "title", "type": "string", "labels": {"ar": "عنوان", "en": "Title"}}], relations=[])
    for key in ("workflow", "components"):
        out.pop(key, None)
    if relation:
        out["relations"] = [{"id": "part_of", "kind": "reference", "target": relation, "cardinality": "one", "labels": {"ar": "جزء من", "en": "Part of"}}]
    return out


def _new_things():
    """The module and three new entities: two that link each other (a split), one with a relation and a workflow (steps of their own)."""
    off, on = revision((), 1), revision(("crm",), 2)
    like = on["entities"][0]
    on["entities"] += [_entity(like, "visit_a", _link("visit_b", "other")), _entity(like, "visit_b", _link("visit_a", "other")),
                       _entity(like, "visit_c", relation=like["id"])]
    on["entities"][-1]["workflow"] = "visit_flow"
    states = [{"id": i, "kind": k, "labels": {"ar": "حالة", "en": i}} for i, k in (("draft", "initial"), ("closed", "final"))]
    off["workflows"] = []  # the compiler has a rule for one workflow, not for the first list of them
    on["workflows"] = [{
        "id": "visit_flow", "entity": "visit_c", "labels": {"ar": "مسار الزيارة", "en": "Visit flow"}, "states": states,
        "transitions": [{"id": "finish", "from": "draft", "to": "closed", "actionLabels": {"ar": "إنهاء", "en": "Finish"}, "allowedRoles": ["owner"]}],
        "provenance": {"source": "template", "ref": "example@0.1.0", "humanEdited": False}}]
    return off, on


def test_adp_c_087_what_goes_with_its_new_entity_needs_no_other_half():
    """A relation, a workflow link and a split Link of an entity that the same run adds are undone with that entity (5.6.3, 5.6.4)."""
    off, on = _new_things()
    h, _ = through(off)
    art = next_plan(h, off, on)
    kinds, undone = ([s["kind"] for s in part["steps"]] for part in (art, art["inverse"]))
    assert {"relation.add", "field.add", "field.reorder", "entity.set_property"} <= set(kinds) and "relation.quarantine" not in undone and "field.quarantine" not in undone
    before = t.export(h)["export"]
    for seq in range(1, len(kinds) + 1):
        h.fault("execute", step_seq=seq)
        assert apply(h, art)["status"] == "compensated" and t.export(h)["export"] == before
    assert apply(h, art)["status"] == "applied" and rollback(h, art)["status"] == "applied" and t.export(h)["export"] == before


def test_adp_c_087_the_undo_of_a_removal_has_steps_that_the_removal_lacks():
    """The other side: entities leave with the module, and their undo brings the relation and the split Link back in steps of their own."""
    off, on = _new_things()
    h, (_, art) = through(off, on)
    gone = copy.deepcopy(off)
    gone["meta"]["revision"] = 3
    out = next_plan(h, on, gone)
    assert {"relation.add", "field.add", "entity.set_property"} <= {s["kind"] for s in out["inverse"]["steps"]}
    before = t.export(h)["export"]
    assert apply(h, out)["status"] == "applied"
    for seq in range(1, len(out["inverse"]["steps"]) + 1):
        h.fault("execute", step_seq=seq)
        assert rollback(h, out)["status"] == "compensated"
    assert rollback(h, out)["status"] == "applied" and t.export(h)["export"] == before


def test_adp_c_087_an_older_version_is_judged_as_before():
    """The rule is new in 0.5.0. A 0.4.0 artifact that lacks a step keeps today's answer."""
    h, off = _off()
    art = _next(h, off, _changed(off, lambda bp: (_set(actions=["read"])(bp), bp["roles"][0]["labels"].update(en="Boss"))))
    art["inverse"]["steps"] = art["inverse"]["steps"][:1]
    assert art["artifactSchema"] == "0.4.0" and plan(h, t.seal(art))["verdict"] == "needs_gate_approval"
