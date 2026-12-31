"""ADP-C-079 (since 0.5.0, engine-adapter.md 9.4 item 8), third part: the mapping of each revision. The adapter checks the
concepts, keeps an entity on its record while its module is off, and takes a module back only as it was.

On the test adapter only (module_build.py): a harness has no way to give a mapping. Synthetic data only."""
import copy

import pytest

from adapter import testkit as t
from adapter.fake_mapping import records_of
from conftest import assert_no_effect
from module_build import (KEYS, M, apply, compiled, judged, new_site, next_plan, plan, reasons, revision, rollback, sample,
                          site_on, through)
from test_adp_members_events import A, member, sync
from test_adp_module_steps import SETS, between

CONFLICT = "definition_conflict"


def entry(m, name):
    return next(e for e in m["entities"] if e["blueprintEntity"] == name)


def grant(m, role, entity, **more):
    m["roles"][0]["grants"].append({"blueprintEntity": entity, "actions": ["read", "create"], **more})
    assert m["roles"][0]["blueprintRole"] == role


def permission(bp, entity, role=0):
    return next(p for p in bp["roles"][role]["permissions"] if p["entity"] == entity)


def refused(h, artifact, wanted):
    before, events = t.snapshot(h), len(h.events())
    assert judged(h, artifact) == wanted and plan(h, artifact)["verdict"] == "rejected"
    assert apply(h, artifact)["status"] == "rejected"
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])


def records(h):
    return {e: sorted(r) for e, r in records_of(h.adapter.sites["t_alpha"], h.adapter._mapping(t.status(h)["applied"]["revision"])).items()}


# ------------------------------------------------------------------ checks the concepts
def test_adp_c_079_a_new_entity_is_built_on_the_record_of_its_concept():
    base, target = M.revisions("enable-new-entities")
    h = site_on(base, sample("enable-new-entities"))
    h.adapter.use_mapping(M.mapping_for(base), 1), h.adapter.use_mapping(M.mapping_for(target), 2)
    assert "task" not in records(h) and apply(h, sample("enable-new-entities"))["status"] == "applied"
    assert {e: records(h)[e] for e in ("project", "task", "timesheet")} == {"project": ["Project"], "task": ["Task"], "timesheet": ["Timesheet"]}


@pytest.mark.parametrize("edit", [
    lambda c: c.append("projects.activity_type"), lambda c: c.__setitem__(0, "projects.project"), None])
@pytest.mark.parametrize("mapped", [True, False])
def test_adp_c_079_the_concepts_of_a_new_entity_are_exactly_what_the_module_steps_bind(edit, mapped):
    """One that no module step binds, another one, and none where one is bound: with and without a mapping."""
    base, target = M.revisions("enable-new-entities")
    art = sample("enable-new-entities")
    params = next(s for s in art["steps"] if s["pointer"] == "/entities/task")["params"]
    params.pop("concepts") if edit is None else edit(params["concepts"])
    h = site_on(base, t.seal(art))
    if mapped:
        h.adapter.use_mapping(M.mapping_for(base), 1), h.adapter.use_mapping(M.mapping_for(target), 2)
    refused(h, art, {("entity.add", "/entities/task"): CONFLICT})


def _record(name, record):
    return lambda m: entry(m, name).update(engineDocType=record)


def _drop(name):
    return lambda m: m["entities"].remove(entry(m, name))


@pytest.mark.parametrize("edit", [_record("task", "Issue"), _drop("task")], ids=["on another record", "on one of its own"])
def test_adp_c_079_a_concept_does_not_move_an_entity_to_another_record(edit):
    """The site was built with a mapping that gives the entity another record, or none although it can stand without a concept."""
    off, on = revision((), 1), revision(("projects",), 2)
    was = M.mapping_for(off)
    edit(was)
    h, _ = through(off, mappings={1: was})
    refused(h, next_plan(h, off, on), {("module.enable", "/modules/projects"): CONFLICT})


def test_adp_c_079_an_entity_that_only_a_concept_gives_a_record_gets_it_with_the_module():
    off, on = revision((), 1), revision(("manufacturing",), 2)
    h, _ = through(off)
    assert "subcontracting_receipt" not in records(h)
    assert apply(h, next_plan(h, off, on))["status"] == "applied"
    assert records(h)["subcontracting_receipt"] == ["Subcontracting Receipt"]


@pytest.mark.parametrize("edit", [
    lambda m: entry(m, "task").pop("concepts"),
    lambda m: (entry(m, "task").update(concepts=["projects.project"]), entry(m, "project").update(concepts=["projects.task"]))])
def test_adp_c_079_a_concept_without_an_entry_or_with_that_of_another_entity_is_refused(edit):
    off, on = revision((), 1), revision(("projects",), 2)
    h, now = through(off)[0], M.mapping_for(on)
    edit(now)
    refused(h, next_plan(h, off, on, now), {("module.enable", "/modules/projects"): CONFLICT})


def test_adp_c_079_a_module_whose_revision_has_no_mapping_of_its_own_is_refused():
    """The mapping of the revision before stays in force, and it knows nothing of the module (rule 11: one for each)."""
    off, on = revision((), 1), revision(("projects",), 2)
    h, _ = through(off)
    refused(h, compiled(on, off), {("module.enable", "/modules/projects"): CONFLICT})


def test_adp_c_079_a_configure_that_binds_a_concept_to_an_entity_on_another_record_is_refused():
    base, target = revision(("projects",), 1), revision(("projects",), 2)
    target["modules"]["projects"]["entities"]["task"] = "customer"
    art = M.between(base, target, valid=False)
    for part in (art, art["inverse"]):  # what it bound before is bound to another entity: 9.5
        part["steps"][0]["reversible"], part["risk"]["irreversibleSteps"] = False, 1
    h = site_on(base, t.seal(art))
    h.adapter.use_mapping(M.mapping_for(base), 1), h.adapter.use_mapping(M.mapping_for(target), 2)
    assert judged(h, art) == {}  # one entry, one record: only the concept moved
    now = M.mapping_for(target)
    entry(now, "customer")["engineDocType"] = "Task"
    h.adapter.use_mapping(now, 2)
    refused(h, art, {("module.configure", "/modules/projects"): CONFLICT})


def _late_grant(m):
    grant(m, "owner", "task", fieldMasks=[{"blueprintField": "subject", "access": "read"}])


LATE = {"nothing": (lambda m: None, True),
        "the place of a field": (lambda m: entry(m, "task")["fields"][0].update(engineField="other_field"), False),
        "the ledger effect": (lambda m: entry(m, "task").update(ledgerEffect="stock"), False),
        "whether it is submitted": (lambda m: entry(m, "task").update(submittable=not entry(m, "task").get("submittable", False)), False),
        "the kind": (lambda m: entry(m, "task").update(kind="other"), False),
        "an operation": (lambda m: m["operations"].append({"id": "close_task", "fromEntity": "task", "toEntity": "task"}), False),
        "a line of what is not mapped": (lambda m: m.setdefault("unmapped", []).append(
            {"blueprintEntity": "task", "blueprintField": entry(m, "task")["fields"][0]["blueprintField"], "reason": "x"}), False),
        "a grant": (_late_grant, False)}


@pytest.mark.parametrize("name", LATE)
def test_adp_c_079_an_entity_that_was_there_first_takes_the_concept_and_nothing_else(name):
    """`task` was added with an entry of its own; the module binds it later. Only the concept of the later entry may be new."""
    edit, ok = LATE[name]
    off, on = revision((), 1), revision(("projects",), 2)
    assert entry(M.mapping_for(off), "task").get("concepts") is None
    h, now = through(off)[0], M.mapping_for(on)
    edit(now)
    art = next_plan(h, off, on, None)
    h.adapter.use_mapping(now, 2)
    if ok:
        assert judged(h, art) == {} and apply(h, art)["status"] == "applied"
    else:
        refused(h, art, {("module.enable", "/modules/projects"): CONFLICT})


# ------------------------------------------------------------------ keeps an entity on its record without its module
def _field(fid="note", kind="string"):
    return {"id": fid, "type": kind, "labels": {"ar": "ملاحظة", "en": "Note"}}


def _entity(bp, name):
    return next(e for e in bp["entities"] if e["id"] == name)


def _off_again(on=("manufacturing", "projects")):
    """(site, revision) with these modules built and then switched off."""
    on, off = revision(on, 1), revision((), 2)
    return through(on, off)[0], off


def _next(bp):
    out = copy.deepcopy(bp)
    out["meta"]["revision"] += 1
    return out


def test_adp_c_079_an_entity_stays_on_its_record_while_its_entry_is_gone():
    h, off = _off_again()
    assert "subcontracting_receipt" not in [e["blueprintEntity"] for e in M.mapping_for(off)["entities"]]
    assert records(h)["subcontracting_receipt"] == ["Subcontracting Receipt"]
    later = _next(off)
    _entity(later, "subcontracting_receipt")["labels"]["en"] = "Receipt from a subcontractor"
    assert apply(h, next_plan(h, off, later))["status"] == "applied"  # a label builds nothing
    assert records(h)["subcontracting_receipt"] == ["Subcontracting Receipt"]


@pytest.mark.parametrize("entity,wanted", [("subcontracting_receipt", "unsupported_value_type"), ("item", None)])
def test_adp_c_079_nothing_new_is_built_on_an_entity_whose_entry_is_gone(entity, wanted):
    """`item` can stand without a concept, so its entry stayed and says how."""
    h, off = _off_again()
    later = _next(off)
    _entity(later, entity)["fields"].append(_field())
    art = next_plan(h, off, later)
    if wanted:
        refused(h, art, {("field.add", f"/entities/{entity}/fields/note"): wanted})
    else:
        assert apply(h, art)["status"] == "applied"


@pytest.mark.parametrize("prop,after", [("/type", "text"), ("/target", "item"), ("/unique", True), ("/maxLength", 9),
                                        ("/required", True), ("/labels/en", "Other")])
def test_adp_c_079_another_field_type_is_something_new_and_a_label_is_not(prop, after):
    h, off = _off_again()
    field = _entity(off, "subcontracting_receipt")["fields"][0]
    art = compiled(_labelled(off), off)
    for part in (art, art["inverse"]):
        part["steps"] = [{**s, "kind": "field.set_property", "pointer": f"/entities/subcontracting_receipt/fields/{field['id']}", "seq": 1,
                          "subject": {"kind": "field", "id": field["id"], "parents": [{"kind": "entity", "id": "subcontracting_receipt"}]},
                          "params": {"property": prop, "before": None, "after": after}} for s in part["steps"]]
        part["postConditions"] = [{"id": "pc_001", "check": "exists", "pointer": "/entities/subcontracting_receipt"}]
    blocked = {} if prop in ("/labels/en", "/required") else {("field.set_property", art["steps"][0]["pointer"]): "unsupported_value_type"}
    assert judged(h, t.seal(art)) == blocked


def _labelled(bp):
    out = _next(bp)
    _entity(out, "subcontracting_receipt")["labels"]["en"] = "Other"
    return out


def test_adp_c_079_a_field_that_was_removed_meanwhile_may_come_back():
    h, off = _off_again(("crm",))
    less = _next(off)
    _entity(less, "crm_activity")["fields"].pop()
    assert apply(h, next_plan(h, off, less))["status"] == "applied"
    art = next_plan(h, less, {**off, "meta": {**off["meta"], "revision": 4}})
    assert apply(h, art)["status"] == "applied"


def test_adp_c_079_a_field_that_comes_back_with_the_module_is_compared_with_how_it_was_built():
    h, off = _off_again(("crm",))
    less, again = _next(off), revision(("crm",), 4)
    _entity(less, "crm_activity")["fields"].pop()
    assert apply(h, next_plan(h, off, less))["status"] == "applied"
    now = M.mapping_for(again)
    assert judged(h, next_plan(h, less, again, now)) == {}
    entry(now, "crm_activity")["fields"][1]["engineType"] = "Date"
    refused(h, next_plan(h, less, again, now), {("module.enable", "/modules/crm"): CONFLICT})


def test_adp_c_079_an_entity_that_the_site_never_had_is_on_no_record_yet():
    first = revision((), 1)
    early, h = M.mapping_for(first), new_site(first)
    entry(early, "lead")["engineDocType"] = "Contact"
    h.adapter.use_mapping(early), h.adapter.use_mapping(M.mapping_for(first), 1)
    assert apply(h, compiled(first))["status"] == "applied" and records(h)["lead"] == ["Lead"]


def test_adp_c_079_two_entities_on_one_record_count_as_one_also_while_the_entry_is_gone():
    """5.9 compares the ranges of two roles for each engine record; the mapping in force names only one of the two entities."""
    on, off = revision(("manufacturing",), 1), revision((), 2)
    was = M.mapping_for(on)
    entry(was, "subcontracting_receipt")["engineDocType"] = "Item"
    h, _ = through(on, off, mappings={1: was})
    assert {"item", "subcontracting_receipt"} == {e for e, r in records(h).items() if r == ["Item"]}
    roles = h.adapter.sites["t_alpha"].config["roles"]
    for role, scope, entity in ((roles[0], "company", "item"), (roles[1], "own_records", "subcontracting_receipt")):
        role.update(scope={"type": scope}, permissions=[{"entity": entity, "actions": ["read"]}])
    r = sync(h, [member(A, [roles[0]["id"], roles[1]["id"]])])
    assert t.code_of(r) == "scope_conflict" and r["error"]["details"]["conflicts"][0]["entities"] == ["item", "subcontracting_receipt"]


# ------------------------------------------------------------------ takes a module back as it was
def _three(on=KEYS, off=()):
    """The revisions with these modules on, off and on again, and the mapping of the first with a grant that hides a field."""
    revisions = [revision(on, 1), revision(off, 2), revision(on, 3)]
    maps = [M.mapping_for(bp) for bp in revisions]
    for m in (maps[0], maps[2]):
        grant(m, "owner", "bom", fieldMasks=[{"blueprintField": "bom_item", "access": "none"}])
    return revisions, maps


def _setting(m, name):
    return next(s for s in m["moduleSettings"] if s["setting"] == name)


def _bom(m):
    return next(g for g in m["roles"][0]["grants"] if g["blueprintEntity"] == "bom")


BACK = {
    "nothing": (lambda m: None, None),
    "the reason of an unmapped line": (lambda m: next(u for u in m["unmapped"] if u["blueprintEntity"] == "bom").update(reason="Other."), None),
    "a field in another place": (lambda m: entry(m, "crm_activity")["engineRecords"][0]["fieldTargets"].update(subject="elsewhere"), "crm"),
    "a record less": (lambda m: entry(m, "crm_activity")["engineRecords"].pop(), "crm"),
    "another ledger effect": (lambda m: entry(m, "subcontracting_receipt").update(ledgerEffect="none"), "manufacturing"),
    "a step that a person no longer has to take": (lambda m: next(o for o in m["operations"] if o["id"] == "submit_subcontracting_receipt")
                                                   .update(humanFloor=False), "manufacturing"),
    "a grant with one more action": (lambda m: _bom(m)["actions"].append("submit"), "manufacturing"),
    "a grant without its field mask": (lambda m: _bom(m).pop("fieldMasks"), "manufacturing"),
    "a setting at another engine field": (lambda m: _setting(m, "projects.taskStatuses").update(engineTargets=[]), "projects"),
    "a missing consent flag": (lambda m: m["marketingAudience"]["consent"]["engineFlags"].pop(0), "marketing"),
}


@pytest.mark.parametrize("name", BACK)
def test_adp_c_079_a_module_comes_back_only_as_the_mapping_had_it(name):
    edit, module = BACK[name]
    revisions, maps = _three()
    h, _ = through(*revisions[:2], mappings={1: maps[0], 2: maps[1]})
    edit(maps[2])
    art = next_plan(h, revisions[1], revisions[2], maps[2])
    if module:
        refused(h, art, {("module.enable", f"/modules/{module}"): CONFLICT})
    else:
        assert apply(h, art)["status"] == "applied"


@pytest.mark.parametrize("since", [1, 2], ids=["with the switch-off", "with the switch-on"])
@pytest.mark.parametrize("actions,mask,ok", [(["read"], "none", True), (["read", "create"], "none", False), (["read"], None, False)])
def test_adp_c_079_what_the_blueprint_took_from_a_role_meanwhile_does_not_come_back(actions, mask, ok, since):
    revisions, maps = _three()
    for bp in revisions[since:]:
        permission(bp, "bom")["actions"] = ["read"]
    h, _ = through(*revisions[:2], mappings={1: maps[0], 2: maps[1]})
    _bom(maps[2]).update(actions=actions, fieldMasks=[{"blueprintField": "bom_item", "access": mask}] if mask else [])
    art = next_plan(h, revisions[1], revisions[2], maps[2])
    if ok:
        assert apply(h, art)["status"] == "applied"
    else:
        refused(h, art, {("module.enable", "/modules/manufacturing"): CONFLICT})


def test_adp_c_079_each_module_is_compared_with_the_mapping_it_went_off_with():
    """Two modules go off one after the other, the settings of the second changed in between; both come back in one plan."""
    both, one, none, again = (revision(on, n) for n, on in enumerate((("manufacturing", "projects"), ("projects",), (), ("manufacturing", "projects")), 1))
    maps = {bp["meta"]["revision"]: M.mapping_for(bp) for bp in (both, one, none, again)}
    _setting(maps[2], "projects.taskStatuses")["engineTargets"] = []
    h, _ = through(both, one, none, mappings=maps)
    art = next_plan(h, none, again, maps[4])
    assert judged(h, art) == {("module.enable", "/modules/projects"): CONFLICT}  # as it was first, not as it was last
    _setting(maps[4], "projects.taskStatuses")["engineTargets"] = []
    h.adapter.use_mapping(maps[4], 4)
    assert apply(h, art)["status"] == "applied"


@pytest.mark.parametrize("how", ["rollback", "fault", "fault before its step"])
def test_adp_c_079_a_module_that_was_undone_comes_back_as_it_was_made(how):
    """What a run built and its undo switched off is there, as it is after a switch-off; a step that never ran built nothing."""
    off, on = revision((), 1), revision(("manufacturing", "projects"), 2)
    h, _ = through(off)
    art = next_plan(h, off, on)
    step = next(s for s in art["steps"] if s["pointer"] == "/modules/" + ("manufacturing" if how == "fault before its step" else "projects"))
    if how == "rollback":
        assert apply(h, art)["status"] == rollback(h, art)["status"] == "applied"
    else:
        h.fault("reconcile") if how == "fault" else h.fault("execute", step_seq=step["seq"])
        assert apply(h, art)["status"] == "compensated"
    assert judged(h, art) == {}
    other = M.mapping_for(on)
    _setting(other, "manufacturing.materialTransfer")["engineTargets"][0]["engineField"] = "elsewhere"
    entry(other, "subcontracting_receipt")["ledgerEffect"] = "none"
    h.adapter.use_mapping(other, 2)
    assert judged(h, art) == ({} if how == "fault before its step" else {("module.enable", "/modules/manufacturing"): CONFLICT})
    h.adapter.use_mapping(M.mapping_for(on), 2)
    assert apply(h, art)["status"] == "applied"


@pytest.mark.parametrize("frm", SETS, ids="-".join)
def test_adp_c_079_unchanged_mappings_stop_no_change_of_modules(frm):
    """From this set of modules to each other one, back by a rollback, there again, and back by a plan of its own."""
    for to in (s for s in SETS if s != frm):
        base, art = between(frm, to)
        h = site_on(base, art)
        h.adapter.use_mapping(M.mapping_for(base), 1), h.adapter.use_mapping(M.mapping_for(M._with(to, 2)), 2)
        h.adapter.use_mapping(M.mapping_for(M._with(frm, 3)), 3)
        assert apply(h, art)["status"] == rollback(h, art)["status"] == apply(h, art)["status"] == "applied", (to, reasons(h, art))
        back = M.between(M._with(to, 2), M._with(frm, 3), valid=False)
        assert apply(h, back)["status"] == "applied", (to, judged(h, back))


@pytest.mark.parametrize("record,wanted", [("Lead", {}), ("Contact", {("entity.add", "/entities/lead"): CONFLICT})])
def test_adp_c_079_an_entity_that_was_removed_comes_back_on_its_own_record(record, wanted):
    """No module in it: no record moves, whatever the mapping of the later revision says."""
    first, less, again = revision((), 1), _without(revision((), 2), "lead"), revision((), 3)
    h, _ = through(first, less)
    now = M.mapping_for(again)
    entry(now, "lead")["engineDocType"] = record
    h.adapter.use_mapping(now, 2)  # from the revision on that no longer has it
    assert judged(h, compiled(again, less, M.mapping_for(less))) == wanted  # the compiler's mapping fits both, so it cannot name it


def _without(bp, name):
    bp["entities"] = [e for e in bp["entities"] if e["id"] != name]
    for role in bp["roles"]:
        role["permissions"] = [p for p in role["permissions"] if p["entity"] != name]
    return bp


# ------------------------------------------------------------------ the concepts are part of what a removed entity was
def test_adp_c_079_an_entity_that_was_undone_comes_back_with_its_concepts():
    base, target = M.revisions("enable-new-entities")
    art = sample("enable-new-entities")
    h = site_on(base, art)
    h.adapter.use_mapping(M.mapping_for(base), 1), h.adapter.use_mapping(M.mapping_for(target), 2)
    h.fault("execute", step_seq=len(art["steps"]))  # the module step: its entities are built, it is not switched on
    assert apply(h, art)["status"] == "compensated" and judged(h, art) == {}
    assert apply(h, art)["status"] == rollback(h, art)["status"] == "applied"
    held = h.adapter.sites["t_alpha"].retained
    assert held["/entities/task"]["concepts"] == ["projects.task"]
    h.fault("reconcile")
    assert apply(h, art)["status"] == "compensated" and held["/entities/task"]["concepts"] == ["projects.task"]
    assert apply(h, art)["status"] == "applied"


def test_adp_c_079_an_entity_removed_while_its_module_was_off_comes_back_without_a_concept_first():
    """9.3: the concepts are part of the definition that the restore rule (5.6) compares. In a plan of its own it comes back."""
    on, off = revision(("crm",), 1), revision((), 2)
    less, there, again = _without(revision((), 3), "crm_activity"), revision((), 4), revision(("crm",), 4)
    h, _ = through(on, off, less)
    assert judged(h, next_plan(h, less, again)) == {("entity.add", "/entities/crm_activity"): CONFLICT}
    assert apply(h, next_plan(h, less, there))["status"] == "applied"
    assert apply(h, next_plan(h, there, {**again, "meta": {**again["meta"], "revision": 5}}))["status"] == "applied"


@pytest.mark.parametrize("bad", [{"permissions": [{}]}, {"permissions": "x"}])
def test_adp_c_079_a_role_of_a_shape_no_compiler_makes_is_a_refusal_never_a_crash(bad):
    revisions, maps = _three()
    h, _ = through(*revisions[:2], mappings={1: maps[0], 2: maps[1]})
    permission(revisions[2], "bom")["actions"] = ["read"]
    art = next_plan(h, revisions[1], revisions[2], maps[2])
    next(s for s in art["steps"] if s["kind"] == "role.upsert")["params"]["definition"].update(bad)
    assert plan(h, t.seal(art))["verdict"] == "rejected"
