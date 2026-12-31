"""The 0.5.0 samples are what the Blueprint diff gives, and a mapping for each revision (ADR-0187, BPL-061). What the
compiler makes of a module change is in test_cmp_modules.py."""
import copy
import itertools
import json

import pytest

import cmp_helpers as H
import bpdiff
import module_samples as M
from compiler import artifact as art
from compiler import compile_blueprint
from compiler.components import resolve_components
from compiler.mapping import check_mapping, mapping_conflicts
from validator import ValidationContext, validate


KEYS = ("crm", "manufacturing", "marketing", "projects")
SETS = [c for n in range(5) for c in itertools.combinations(KEYS, n) if "marketing" not in c or "crm" in c]  # BP-MOD-019
PAIRS = list(itertools.permutations(SETS, 2))
REGISTRY = H.registry(M.manifests())


def _file(name):
    return M.EXAMPLES / f"compiled-artifact-v0-5-module-{name}.json"


@pytest.mark.parametrize("name", M.NAMES)
def test_a_sample_is_built_from_its_revisions(name):
    built = M.build(name)
    assert _file(name).read_bytes() == art.to_bytes(built)
    assert art.check(built) == [] and art.check(built["inverse"]) == []


@pytest.mark.parametrize("name", M.NAMES)
def test_the_undo_holds_the_modules_of_the_base_word_for_word(name):
    base, target = M.revisions(name)
    held = json.loads(json.dumps(target.get("modules", {})))
    for s in json.loads(_file(name).read_text(encoding="utf-8"))["inverse"]["steps"]:
        if s["subject"]["kind"] != "module":
            continue
        key, p = s["subject"]["id"], s["params"]
        assert held.get(key) == (p["before"] if "before" in p else None if s["kind"] == "module.enable" else p["definition"])
        held.pop(key, None)
        if s["kind"] != "module.disable":
            held[key] = p["after"] if "after" in p else p["definition"]
    assert held == base.get("modules", {})


def test_one_op_for_the_first_modules_is_carried_by_a_step_for_each():
    a = json.loads(_file("enable").read_text(encoding="utf-8"))
    for side, kind in ((a, "module.enable"), (a["inverse"], "module.disable")):
        assert [(s["kind"], s["pointer"], s["sourceOps"]) for s in side["steps"]] == [
            (kind, "/modules/manufacturing", ["/modules"]), (kind, "/modules/projects", ["/modules"])]


def test_crm_comes_before_marketing_on_the_way_in_and_out():
    """9.4 item 8: pointer order in both phases, so marketing stays on after crm is off until its own step has run."""
    none, every = M._with((), 1), M._with(("crm", "projects", "manufacturing", "marketing"), 2)
    order = ["/modules/crm", "/modules/manufacturing", "/modules/marketing", "/modules/projects"]
    for frm, to, kind in ((none, every, "module.enable"), (every, none, "module.disable")):
        ops = [o for o in bpdiff.diff(frm, to)["ops"] if o["path"][0] == "modules"]
        assert [(s["kind"], s["pointer"]) for s in M.module_steps(ops, frm, to)] == [(kind, p) for p in order]


def test_switching_a_module_off_alone_changes_no_grant_entity_or_record():
    """5.6.6 rule 5: who may see and change the records of a switched-off module is what the roles say."""
    base, target = M.revisions("disable")
    assert base["roles"] == target["roles"] and base["entities"] == target["entities"]
    a = json.loads(_file("disable").read_text(encoding="utf-8"))
    assert [s["kind"] for s in a["steps"]] == ["module.disable"]
    assert [s["kind"] for s in a["inverse"]["steps"]] == ["module.enable"]


def test_a_report_cannot_keep_a_metric_of_a_module_that_is_off():
    """5.6.6 rule 2: the revision that switches the module off has to drop or change the report too."""
    bp = M._example()
    ctx = ValidationContext(registry=H.registry(M.manifests()).as_validation_context_registry())
    assert not validate(bp, ctx).errors
    metrics = {m["ref"].split(".")[0] for r in bp["reports"] for m in r["metrics"]}
    assert "projects" in metrics
    del bp["modules"]["projects"]
    assert any(i.path.startswith("/reports/") for i in validate(bp, ctx).errors)


def test_known_gap_a_plan_without_a_module_change_does_not_ask_for_team_review():
    """ADR-0187 open point 2: with manufacturing on, a new field on `item`, which it binds, is a 0.4.0 artifact and
    follows the 0.4.0 rule, so neither flag is set. The compiler change of BPL-061 has to turn this around if the
    founders choose that."""
    base = M._example()
    target = json.loads(json.dumps(base))
    target["meta"]["revision"] += 1
    item = next(e for e in target["entities"] if e["id"] == "item")
    item["fields"].append({"id": "shelf_note", "type": "text", "labels": {"ar": "ملاحظة", "en": "Shelf note"}})
    r = compile_blueprint(target, H.registry(M.manifests()), M.mapping(), environment="sandbox", base=base,
                          artifact_schemas=["0.3.0", "0.4.0", "0.5.0"], adapter_features={"splitLinkCycles": True})
    assert r.ok, r.errors
    assert r.artifact["artifactSchema"] == "0.4.0"
    assert not r.artifact["risk"]["touchesLedgerOrTax"] and not r.artifact["risk"]["requiresTeamReview"]


def _module_steps(frm, to):
    return M.module_steps([o for o in bpdiff.diff(frm, to)["ops"] if o["path"][0] == "modules"], frm, to)


def test_a_failed_run_that_switched_crm_and_marketing_off_is_undone():
    """5.6 and 9.4 item 8: the undo runs newest first, so marketing comes on while crm is still off. The site has to end
    on the base revision, wherever the run stopped, and not in recovery_required."""
    base, target = M._with(KEYS, 1), M._with(("manufacturing", "projects"), 2)
    a = M.between(base, target)
    assert art.check(a) == [] and not list(H.ARTIFACT_VALIDATOR.iter_errors(a))
    assert [(s["kind"], s["pointer"]) for s in a["steps"]] == [
        ("module.disable", "/modules/crm"), ("module.disable", "/modules/marketing")]
    for ran in (1, 2):
        assert M.failed_run(base["modules"], a["steps"], a["inverse"]["steps"], ran)[0] == "compensated", ran
    # a rollback runs the undo in its own order: crm first, nothing refused
    assert [s["pointer"] for s in a["inverse"]["steps"]] == ["/modules/crm", "/modules/marketing"]
    # and a rollback of the switch-on that fails is undone like the run above
    on = M.between(target, {**base, "meta": {**base["meta"], "revision": 3}})
    for ran in (1, 2):
        assert M.failed_run(base["modules"], on["inverse"]["steps"], on["steps"], ran)[0] == "compensated", ran


def test_every_failed_run_over_the_four_modules_ends_on_its_base():
    docs = {c: M._with(c, 1) for c in SETS}
    would_be_refused = set()
    for frm, to in PAIRS:
        steps, undo = _module_steps(docs[frm], docs[to]), _module_steps(docs[to], docs[frm])
        for ran in range(len(steps) + 1):
            end, codes, _ = M.failed_run(docs[frm].get("modules", {}), steps, undo, ran)
            assert end == "compensated", (frm, to, ran)
            if codes:
                would_be_refused.add((frozenset(frm) - frozenset(to) >= {"crm", "marketing"}, *codes))
    # the only refusal a run meets on its own way back is marketing before crm, after both were switched off
    assert would_be_refused == {(True, "subject_missing")}


def test_an_undo_that_does_not_end_on_the_base_is_not_called_undone():
    a = M.between(M._with(KEYS, 1), M._with(("manufacturing", "projects"), 2))
    base, undo = M._with(KEYS, 1)["modules"], copy.deepcopy(a["inverse"]["steps"])
    assert M.failed_run(base, a["steps"], undo, 2)[0] == "compensated"
    undo[0]["params"]["definition"]["pipeline"]["stages"].pop()
    assert M.failed_run(base, a["steps"], undo, 2)[0] == "recovery_required"


WORK_ORDER, TASK = {"kind": "work_order", "status": "not_started"}, {"kind": "task", "status": "working"}


def _sheet(*hours, status="submitted"):
    return {"kind": "timesheet", "status": status, "hours": [{"billable": b, "billed": done} for b, done in hours]}


@pytest.mark.parametrize("document,blocks,counted", [
    (WORK_ORDER, True, True),  # submitted, and nobody has started it
    ({"kind": "work_order", "status": "in_process"}, True, True),
    *(({"kind": "work_order", "status": s}, False, False) for s in ("draft", "completed", "stopped", "closed", "cancelled")),
    (_sheet((True, False)), True, True),
    (_sheet((True, False), status="draft"), True, True),
    (_sheet((True, True), (True, False), (True, False)), True, True),  # one timesheet is one document
    (_sheet((True, True)), False, False),
    (_sheet((False, False), (True, True)), False, False),  # hours that nobody bills block nothing
    (_sheet((True, False), status="cancelled"), False, False),
    (TASK, False, True),
    ({"kind": "task", "status": "completed"}, False, False),
    ({"kind": "opportunity", "status": "open"}, False, True),
    ({"kind": "send", "status": "approved"}, False, True),
])
def test_what_blocks_a_switch_off_and_what_is_only_counted(document, blocks, counted):
    """engine-adapter.md 5.6.6; what blocks is Eldon's side of ADR-0187 open point 4: open work orders and unbilled hours."""
    on = copy.deepcopy(M._with(KEYS, 1)["modules"])
    on["projects"]["timesheets"].update(billable=True)
    module = M.MODULE_OF[document["kind"]]
    del on["marketing"]  # crm cannot go off while it is on
    on.setdefault(module, {})
    off = {"kind": "module.disable", "subject": {"id": module}}
    assert M.refusal(on, off, [off], {"doc": document}) == ("subject_in_use" if blocks else None)
    assert M.kept_documents({"doc": document}, on, {}) == ({module: 1} if counted else None)


def test_hours_count_only_while_the_module_bills_them():
    on = M._with(("projects",), 1)["modules"]
    off = {"kind": "module.disable", "subject": {"id": "projects"}}
    assert on["projects"]["timesheets"]["billable"] is False
    assert M.refusal(on, off, [off], {"doc": _sheet((True, False))}) is None
    assert M.kept_documents({"doc": _sheet((True, False)), "task": TASK}, on, {}) == {"projects": 1}


def test_work_opened_during_a_failed_run_does_not_stop_its_undo():
    """ADR-0187 open point 4: such work blocks a plan that switches the module off, but not the undo of a failed run,
    which ends on the base revision, keeps the documents and names them for a person."""
    base, target = M._with((), 1), M._with(("manufacturing", "projects"), 2)
    a = M.between(base, target)
    opened = {"work_order_7": WORK_ORDER}
    assert M.refusal(target["modules"], a["inverse"]["steps"][0], a["inverse"]["steps"], opened) == "subject_in_use"
    assert M.failed_run({}, a["steps"], a["inverse"]["steps"], 2, opened) == (
        "compensated", ["subject_in_use"], {"manufacturing": 1})
    # nothing to name when the undo leaves the module of the document on
    both = M.between(M._with(("manufacturing",), 1), target)
    on = M._with(("manufacturing",), 1)["modules"]
    assert M.failed_run(on, both["steps"], both["inverse"]["steps"], 1, opened) == ("compensated", [], None)
    # a number for each module that is off now; an id never leaves the site
    more = {**opened, "work_order_8": WORK_ORDER, "Order of Huda": TASK}
    assert M.failed_run({}, a["steps"], a["inverse"]["steps"], 2, more)[2] == {"manufacturing": 2, "projects": 1}
    assert M.failed_run({}, a["steps"], a["inverse"]["steps"], 1, opened)[2] == {"manufacturing": 1}


def _conflicts(was, now, base, target):
    """What CMP-MAP-013 names, without the reason."""
    issues = mapping_conflicts(was, now, base, target)
    assert {i.code for i in issues} <= {"CMP-MAP-013"}
    return [i.message.split(":")[0] for i in issues]


def _checked(bp, mapping):
    """The compiler's own mapping gate. (The example's campaign belongs to the marketing component, so the validator does
    not take crm without marketing; the mapping gate does not depend on that.)"""
    return check_mapping(mapping, bp, resolve_components(bp, REGISTRY, "sandbox")[0], "sandbox")


def test_an_entry_that_needs_a_concept_cannot_stay_without_its_module():
    """engine-mapping.schema.json: several engine records, no engine record, or no mapped field only with a concept."""
    bp, cannot = M._with((), 1), set()
    for e in M.mapping()["entities"]:
        m = M.mapping()
        m["entities"] = [{k: v for k, v in e.items() if k != "concepts"}]
        if "CMP-MAP-001" in {i.code for i in _checked(bp, m)}:
            cannot.add(e["blueprintEntity"])
    assert cannot == {"crm_activity", "messaging_campaign", "email_campaign",
                      "bom", "subcontracting_order", "subcontracting_receipt"}


def test_a_mapping_for_each_revision_lets_every_module_be_switched():
    """ADR-0187 open point 1 (a): each revision passes every gate with its own mapping, and the two agree."""
    docs = {c: M._with(c, 1) for c in SETS}
    maps = {c: M.mapping_for(d) for c, d in docs.items()}
    for c in SETS:
        assert _checked(docs[c], maps[c]) == [], c
    for frm, to in PAIRS:
        assert _conflicts(maps[frm], maps[to], docs[frm], docs[to]) == [], (frm, to)


def _entry(m, name):
    return next(e for e in m["entities"] if e["blueprintEntity"] == name)


def _drop(m, name):
    m["entities"].remove(_entry(m, name))


@pytest.mark.parametrize("on,edit,found", [
    # an entry is missing although the module of one of its concepts is on in both revisions
    (("crm", "projects"), lambda m: _drop(m, "crm_activity"), "entity crm_activity"),
    (("crm", "projects"), lambda m: _drop(m, "campaign"), "entity campaign"),
    (("projects",), lambda m: _entry(m, "lead").update(engineDocType="Contact"), "entity lead"),
    (("projects",), lambda m: _entry(m, "timesheet").update(ledgerEffect="gl"), "entity timesheet"),
    (("projects",), lambda m: _entry(m, "lead")["fields"][0].update(engineField="other_name"), "field lead.lead_name"),
    (("projects",), lambda m: _entry(m, "lead")["fields"][0].update(blueprintType="number"), "field lead.lead_name"),
    (("projects",), lambda m: _entry(m, "lead")["fields"].pop(0), "field lead.lead_name"),
    (("projects",), lambda m: m["unmapped"].pop(0), "unmapped contact.mobile"),
    (("projects",), lambda m: m["roles"][0].update(engineRole="other_role"), "role owner"),
    (("projects",), lambda m: m["roles"][0]["grants"][0]["actions"].remove("update"), "grant owner.customer"),
    (("projects",), lambda m: m["operations"][0].update(engineMethod="submit"), "operation create_customer"),
    (("projects",), lambda m: m["engine"].update(versionSet="set-other"), "file engine"),
    (("projects",), lambda m: m["moduleSettings"][0].update(notes="other"), "setting projects.taskStatuses"),
    (("projects",), lambda m: m["moduleSettings"].pop(0), "setting projects.taskStatuses"),
    (("crm", "marketing"), lambda m: m["marketingAudience"]["consent"]["engineFlags"].pop(), "marketingAudience"),
])
def test_anything_else_mapped_two_ways_is_a_conflict(on, edit, found):
    base, target = M._with(("crm", "marketing", "projects"), 1), M._with(on, 2)
    was, now = M.mapping_for(base), M.mapping_for(target)
    assert _conflicts(was, now, base, target) == []
    edit(now)
    assert found in _conflicts(was, now, base, target)
    assert found in _conflicts(now, was, target, base)


@pytest.mark.parametrize("name", ["customer", "contact", "lead", "opportunity", "campaign"])
def test_an_entry_that_can_stay_without_its_concept_stays(name):
    """ADR-0187 open point 1 (a): sales use the customer whether crm is on or not, so its entry does not go with crm."""
    base, target = M._with(("crm", "marketing"), 1), M._with((), 2)
    was, now = M.mapping_for(base), M.mapping_for(target)
    assert "concepts" in _entry(was, name) and "concepts" not in _entry(now, name)
    _drop(now, name)
    assert f"entity {name}" in _conflicts(was, now, base, target)
    assert f"entity {name}" in _conflicts(now, was, target, base)


def test_an_entry_without_concepts_is_missing_on_no_side():
    base, target = M._with(("crm",), 1), M._with((), 2)
    was, now = M.mapping_for(base), M.mapping_for(target)
    del _entry(was, "item")["fields"][0]  # item is bound by manufacturing, which neither revision has
    _drop(was, "item")
    assert "entity item" in _conflicts(was, now, base, target)


def _operation(m, name):
    return next(o for o in m["operations"] if o["id"] == name)


def _again(on=KEYS, off=()):
    """The mapping and the revision that the records were built on, the ones with the modules off, and the ones that bring
    them back: three pairs for `returned_conflicts`. The bill of materials carries a grant with a field mask."""
    docs = [M._with(on, 1), M._with(off, 2), M._with(on, 3)]
    pairs = [(M.mapping_for(bp), bp) for bp in docs]
    if "manufacturing" in on:
        for m, _ in (pairs[0], pairs[2]):
            m["roles"][0]["grants"].append({"blueprintEntity": "bom", "actions": ["read", "create"],
                                            "fieldMasks": [{"blueprintField": "bom_item", "access": "none"}]})
    assert M.returned_conflicts(*pairs) == []
    return pairs


def _passes(base, target):
    """Neither the mapping gate nor the comparison of the two mappings finds anything."""
    return _checked(target[1], target[0]) == [] and _conflicts(base[0], target[0], base[1], target[1]) == []


def _setting(m, name):
    return next(s for s in m["moduleSettings"] if s["setting"] == name)


def _bom(m):
    return next(g for g in m["roles"][0]["grants"] if g["blueprintEntity"] == "bom")


@pytest.mark.parametrize("edit,found", [
    (lambda m: _entry(m, "crm_activity")["engineRecords"][0]["fieldTargets"].update(subject="elsewhere"), ["crm_activity engineRecords"]),
    (lambda m: _entry(m, "subcontracting_receipt").update(ledgerEffect="none"), ["subcontracting_receipt ledgerEffect"]),
    (lambda m: _entry(m, "subcontracting_receipt").update(kind="master"), ["subcontracting_receipt kind"]),
    (lambda m: (_entry(m, "subcontracting_receipt").update(ledgerEffect="none"),
                _operation(m, "submit_subcontracting_receipt").update(humanFloor=False)),
     ["operation submit_subcontracting_receipt", "subcontracting_receipt ledgerEffect"]),
    (lambda m: _entry(m, "bom").update(submittable=not _entry(m, "bom")["submittable"]), ["bom submittable"]),
    (lambda m: _entry(m, "crm_activity")["fields"][0].update(engineType="Text"), ["field crm_activity.subject"]),
    (lambda m: m["operations"].append({**_operation(m, "submit_subcontracting_receipt"), "id": "submit_again"}), ["operation submit_again"]),
    # a right of a role: one more action, one less, a mask that is gone, a mask that shows more, no grant at all
    (lambda m: _bom(m)["actions"].append("submit"), ["grant owner.bom"]),
    (lambda m: _bom(m)["actions"].remove("create"), ["grant owner.bom"]),
    (lambda m: _bom(m).pop("fieldMasks"), ["grant owner.bom"]),
    (lambda m: _bom(m)["fieldMasks"][0].update(access="read"), ["grant owner.bom"]),
    (lambda m: m["roles"][0]["grants"].append({"blueprintEntity": "bom", "actions": ["read"]}), ["grant owner.bom"]),
    (lambda m: m["roles"][0]["grants"].remove(_bom(m)), ["grant owner.bom"]),
    (lambda m: m["roles"][0]["grants"].append({"blueprintEntity": "subcontracting_order", "actions": ["read"]}),
     ["grant owner.subcontracting_order"]),
    (lambda m: m["unmapped"].remove(next(u for u in m["unmapped"] if u["blueprintEntity"] == "bom")), ["unmapped bom.bom_item"]),
    # what the mapping says of the module itself
    (lambda m: _setting(m, "manufacturing.materialTransfer")["engineTargets"][0].update(engineField="with_operations"),
     ["setting manufacturing.materialTransfer"]),
    (lambda m: m["moduleSettings"].remove(_setting(m, "projects.taskStatuses")), ["setting projects.taskStatuses"]),
    (lambda m: m["marketingAudience"]["consent"]["engineFlags"].pop(0), ["marketingAudience"]),
    # given twice
    (lambda m: m["moduleSettings"].insert(0, {**_setting(m, "projects.taskStatuses"), "engineTargets": []}), ["setting projects.taskStatuses"]),
])
def test_only_the_adapter_sees_what_comes_back_changed(edit, found):
    """engine-adapter.md 9.4 item 8: the mapping without the modules says nothing of these parts, so neither the mapping
    gate nor the comparison of the two mappings finds the change."""
    built, base, target = _again()
    edit(target[0])
    assert _passes(base, target)
    assert M.returned_conflicts(built, base, target) == found


def test_a_number_and_a_yes_are_two_values_for_the_adapter_too():
    built, base, target = _again()
    for (m, _), value in ((built, 1), (target, True)):
        _entry(m, "crm_activity")["engineRecords"][1]["fixedValues"]["all_day"] = value
    assert M.returned_conflicts(built, base, target) == ["crm_activity engineRecords"]


def test_the_reason_of_an_unmapped_line_may_change_while_the_module_is_off():
    built, base, target = _again()
    next(u for u in target[0]["unmapped"] if u["blueprintEntity"] == "bom")["reason"] = "Another remark."
    assert M.returned_conflicts(built, base, target) == []


def test_a_module_that_stays_on_or_is_new_does_not_come_back():
    """The compiler compares a module that is on in both revisions; one that was never on has nothing to be compared with."""
    built, base, target = _again(on=("manufacturing", "projects"), off=("projects",))
    _setting(target[0], "projects.taskStatuses")["engineTargets"].pop()
    assert M.returned_conflicts(built, base, target) == []
    assert _conflicts(base[0], target[0], base[1], target[1]) == ["setting projects.taskStatuses"]
    _entry(target[0], "lead")["engineDocType"] = "Contact"  # an entry that stayed is the compiler's as well
    assert M.returned_conflicts(built, base, target) == []
    assert "entity lead" in _conflicts(base[0], target[0], base[1], target[1])
    never = M._with((), 1)
    now = M._with(("manufacturing",), 3)
    assert M.returned_conflicts((M.mapping_for(never), never), base, (M.mapping_for(now), now)) == []


def test_switching_modules_with_unchanged_mappings_reports_nothing_in_any_order():
    """Whatever was on when the records were built, whatever went off, and whatever comes back, alone or with others."""
    pairs = {c: (M.mapping_for(bp), bp) for c in SETS for bp in [M._with(c, 1)]}
    assert [o for o in itertools.product(SETS, repeat=3) if M.returned_conflicts(*(pairs[c] for c in o))] == []


def test_what_belongs_to_a_module_that_stays_off_is_not_compared():
    docs = M._with(("manufacturing", "projects"), 1), M._with((), 2), M._with(("projects",), 3)
    built, base, target = ((M.mapping_for(bp), bp) for bp in docs)
    target[0]["moduleSettings"].append({**_setting(built[0], "manufacturing.materialTransfer"), "engineTargets": []})
    assert M.returned_conflicts(built, base, target) == []
    _setting(target[0], "projects.taskStatuses")["engineTargets"] = []
    assert M.returned_conflicts(built, base, target) == ["setting projects.taskStatuses"]


def _without(pair, name):
    """The revision without this entity, as when it is removed while its module is off, and its mapping."""
    bp = pair[1]
    bp["entities"] = [e for e in bp["entities"] if e["id"] != name]
    for role in bp["roles"]:
        role["permissions"] = [p for p in role["permissions"] if p["entity"] != name]
    return M.mapping_for(bp), bp


def test_an_entity_removed_while_its_module_was_off_and_added_again_is_compared():
    """Its records were kept (5.6, restore rule), so its entry and its grants come back as they were."""
    built, base, target = _again()
    base = _without(base, "bom")
    assert M.returned_conflicts(built, base, target) == []
    _entry(target[0], "bom")["submittable"] = not _entry(target[0], "bom")["submittable"]
    _bom(target[0])["actions"].append("submit")
    assert M.returned_conflicts(built, base, target) == ["bom submittable", "grant owner.bom"]


def test_an_entry_that_could_have_stayed_is_compared_when_its_entity_was_removed_meanwhile():
    built, base, target = _again(on=("crm", "marketing"))
    base = _without(base, "lead")
    _entry(target[0], "lead")["engineDocType"] = "Contact"
    assert M.returned_conflicts(built, base, target) == ["lead engineDocType"]
    off = M._with(("manufacturing",), 3)  # added again while its module stays off: no module comes back
    m = M.mapping_for(off)
    _entry(m, "lead")["engineDocType"] = "Contact"
    assert M.returned_conflicts(built, base, (m, off)) == []


def test_an_entry_that_stayed_while_its_module_was_off_is_left_to_the_compiler():
    built, base, target = _again(on=("crm", "marketing"))
    _entry(target[0], "lead")["engineDocType"] = "Contact"
    assert _conflicts(base[0], target[0], base[1], target[1]) == ["entity lead"]
    assert M.returned_conflicts(built, base, target) == []


def test_an_entry_that_comes_back_under_another_module_is_compared():
    built, base, _ = _again(on=("crm", "marketing"))
    bp = M._with(("projects",), 3)
    bp["modules"]["projects"]["entities"]["task"] = "crm_activity"
    m = M.mapping_for(bp)
    assert "crm_activity engineRecords" not in M.returned_conflicts(built, base, (m, bp))
    _entry(m, "crm_activity")["engineRecords"].pop()
    assert "crm_activity engineRecords" in M.returned_conflicts(built, base, (m, bp))
    # also when that module was on all the time and only its concept moved
    base = M._with(("projects",), 2)
    assert "crm_activity engineRecords" in M.returned_conflicts(built, (M.mapping_for(base), base), (m, bp))


def test_a_field_counts_when_the_records_have_it_and_the_newest_revision_still_does():
    def fields(pair, *names):
        entity = next(e for e in pair[1]["entities"] if e["id"] == "crm_activity")
        entity["fields"] = [f for f in entity["fields"] if f["id"] in names]
        entry = [e for e in pair[0]["entities"] if e["blueprintEntity"] == "crm_activity"]
        for e in entry:
            e["fields"] = [f for f in e["fields"] if f["blueprintField"] in names]

    built, base, target = _again()  # removed for good
    fields(base, "subject"), fields(target, "subject")
    assert M.returned_conflicts(built, base, target) == []
    built, base, target = _again()  # removed while the module was off, and added again with it: its values were kept
    fields(base, "subject")
    assert M.returned_conflicts(built, base, target) == []
    _entry(target[0], "crm_activity")["fields"][1]["engineType"] = "Date"
    assert M.returned_conflicts(built, base, target) == ["field crm_activity.due_at"]


def test_the_provenance_of_a_template_or_a_test_is_left_out():
    built, base, target = _again()
    marketing = target[1]["modules"]["marketing"]
    for part in ("emailTemplates", "abTests"):
        marketing[part][0]["provenance"] = {"source": "human", "humanEdited": True}
    assert M.returned_conflicts(built, base, target) == []
    marketing["abTests"][0]["testAudiencePercent"] += 1
    assert M.returned_conflicts(built, base, target) == ["module marketing"]


def test_the_module_itself_comes_back_as_it_was_its_viewers_included():
    built, base, target = _again()
    crm = target[1]["modules"]["crm"]
    crm["provenance"] = {"source": "template", "humanEdited": True}  # left out of every comparison of two nodes
    assert M.returned_conflicts(built, base, target) == []
    crm["roles"]["view"] = ["sales_rep"]
    assert M.returned_conflicts(built, base, target) == ["module crm"]


def _right(bp, **change):
    """Change what the owner role may do with the bill of materials: its actions, hidden or read-only fields."""
    next(p for p in bp["roles"][0]["permissions"] if p["entity"] == "bom").update(change)


def _masked(m, access):
    _bom(m)["fieldMasks"] = [{"blueprintField": "bom_item", "access": access}] if access else []


@pytest.mark.parametrize("before,after,back,mask,ok", [
    # an action the Blueprint took away does not come back; one it added may, or may stay out
    ({}, {"actions": ["read"]}, ["read"], "none", True),
    ({}, {"actions": ["read"]}, ["read", "create"], "none", False),
    ({"actions": ["read", "create"]}, {"actions": ["read", "create", "submit"]}, ["read", "create", "submit"], "none", True),
    ({"actions": ["read", "create"]}, {"actions": ["read", "create", "submit"]}, ["read", "create"], "none", True),
    # beside such a change, an action the Blueprint did not touch comes back as it was
    ({"actions": ["read", "create", "update"]}, {"actions": ["read", "create", "update", "submit"]},
     ["read", "create", "update"], "none", False),
    ({"actions": ["read", "create"]}, {"actions": ["read", "create", "submit"]}, ["read", "submit"], "none", False),
    # and so does the mask of a field the Blueprint did not touch
    ({}, {"actions": ["read", "create"]}, ["read", "create"], None, False),
    # a field that is hidden or read-only since then is at least that closed; one that was opened may open
    ({}, {"hiddenFields": ["bom_item"]}, ["read", "create"], "none", True),
    ({}, {"hiddenFields": ["bom_item"]}, ["read", "create"], "read", False),
    ({}, {"readOnlyFields": ["bom_item"]}, ["read", "create"], None, False),
    ({"hiddenFields": ["bom_item"]}, {"readOnlyFields": ["bom_item"]}, ["read", "create"], "read", True),
    ({"hiddenFields": ["bom_item"]}, {"readOnlyFields": ["bom_item"]}, ["read", "create"], None, False),
    ({"hiddenFields": ["bom_item"]}, {}, ["read", "create"], None, True),
])
def test_a_role_that_the_blueprint_changed_meanwhile_wins_and_nothing_comes_back_wider(before, after, back, mask, ok):
    built, base, target = _again()
    _right(built[1], **before)
    _right(target[1], **after)
    _bom(target[0])["actions"] = back
    _masked(target[0], mask)
    assert (M.returned_conflicts(built, base, target) == []) is ok


def test_a_field_that_is_new_since_then_has_nothing_to_be_compared_with():
    built, base, target = _again()
    bom = next(e for e in target[1]["entities"] if e["id"] == "bom")
    bom["fields"].append({"id": "note", "type": "text", "labels": {"ar": "ملاحظة", "en": "Note"}})
    _entry(target[0], "bom")["fields"].append({"blueprintField": "note", "blueprintType": "text",
                                               "engineField": "company_note", "engineType": "Small Text"})
    _bom(target[0])["fieldMasks"].append({"blueprintField": "note", "access": "read"})
    assert M.returned_conflicts(built, base, target) == []
    _right(target[1], hiddenFields=["note"])  # but it is as closed as the role says
    assert M.returned_conflicts(built, base, target) == ["grant owner.bom"]


def test_a_role_that_gained_the_entity_meanwhile_may_get_a_grant_on_it():
    built, base, target = _again()
    role = built[1]["roles"][0]
    role["permissions"] = [p for p in role["permissions"] if p["entity"] != "bom"]
    built[0]["roles"][0]["grants"].remove(_bom(built[0]))
    _masked(target[0], None)
    assert M.returned_conflicts(built, base, target) == []


def test_a_role_that_lost_the_entity_gets_no_grant_on_it_back():
    built, base, target = _again()
    role = target[1]["roles"][0]
    role["permissions"] = [p for p in role["permissions"] if p["entity"] != "bom"]
    assert M.returned_conflicts(built, base, target) == ["grant owner.bom"]
    assert "CMP-MAP-006" in {i.code for i in _checked(target[1], target[0])}
    target[0]["roles"][0]["grants"].remove(_bom(target[0]))
    assert M.returned_conflicts(built, base, target) == []


def _role(bp, name):
    return next(r for r in bp["roles"] if r["id"] == name)


def test_a_record_range_that_gets_narrower_while_the_module_is_off_takes_effect_at_once():
    """engine-adapter.md 5.6.6, re-read of #1206: CRM and marketing off, sales_rep from the whole company to own records."""
    base, target = M._with(("manufacturing",), 1), M._with(("manufacturing",), 2)
    _role(base, "sales_rep")["scope"] = {"type": "company"}
    a = M.between(base, target)
    assert [(s["kind"], s["pointer"]) for s in a["steps"]] == [("role.upsert", "/roles/sales_rep")]
    gone = M.gone_entries(M.mapping_for(M._with(KEYS, 1)), M.mapping_for(target))
    assert {"crm_activity"} == gone.keys() & {p["entity"] for p in _role(target, "sales_rep")["permissions"]}
    assert gone["crm_activity"] == "crm" and gone["email_campaign"] == "marketing"
    before, after = _role(base, "sales_rep"), a["steps"][0]["params"]["definition"]
    assert M.role_change(before, after, "crm_activity") == ({"records"}, set())
    assert M.role_refusal(before, after, gone) is None
    # the way back: the undo of this step gives back exactly what it took; a new plan waits until the module is on
    back = a["inverse"]["steps"][0]["params"]["definition"]
    assert M.role_change(after, back, "crm_activity") == (set(), {"records"})
    assert M.role_refusal(after, back, gone, undo_of=(before, after)) is None
    assert M.role_refusal(after, back, gone) == ("module_off", [{"role": "sales_rep", "entity": "crm_activity", "module": "crm"}])
    assert M.role_refusal(after, back, {}) is None  # nothing waits on an entity whose entry stayed
    wider = copy.deepcopy(back)
    next(p for p in wider["permissions"] if p["entity"] == "crm_activity")["actions"].append("delete")
    assert M.role_refusal(after, wider, gone, undo_of=(before, after))[0] == "module_off"


GONE = {"crm_activity": "crm"}  # an entity whose entry is gone, and the module that brings it back
WAITS = ("module_off", [{"role": "sales_rep", "entity": "crm_activity", "module": "crm"}])


def _scope(kind, *values):
    return {"type": kind, **({"values": list(values)} if values else {})}


@pytest.mark.parametrize("was,now,takes,adds", [
    (_scope("company"), _scope("own_records"), True, False),
    (_scope("company"), _scope("assigned_records"), True, False),
    (_scope("company"), _scope("branch", "hq"), True, False),
    (_scope("own_records"), _scope("company"), False, True),
    (_scope("warehouse", "wip_store"), _scope("company"), False, True),
    # location values: one less, one more, one for another, the same in another order
    (_scope("warehouse", "wip_store", "fg_store"), _scope("warehouse", "wip_store"), True, False),
    (_scope("warehouse", "wip_store"), _scope("warehouse", "wip_store", "fg_store"), False, True),
    (_scope("warehouse", "wip_store"), _scope("warehouse", "fg_store"), True, True),
    (_scope("warehouse", "wip_store", "fg_store"), _scope("warehouse", "fg_store", "wip_store"), False, False),
    (_scope("own_records"), _scope("own_records"), False, False),
    # neither lies inside the other for sure
    (_scope("own_records"), _scope("branch", "hq"), True, True),
    (_scope("branch", "hq"), _scope("own_records"), True, True),
    (_scope("own_records"), _scope("assigned_records"), True, True),
    (_scope("branch", "hq"), _scope("warehouse", "wip_store"), True, True),
])
def test_a_record_range_that_is_not_surely_narrower_waits_for_the_module(was, now, takes, adds):
    role = _role(M._with((), 1), "sales_rep")
    before, after = {**role, "scope": was}, {**role, "scope": now}
    assert M.role_change(before, after, "crm_activity") == ({"records"} if takes else set(), {"records"} if adds else set())
    assert M.role_refusal(before, after, GONE) == (WAITS if adds else None)


ALL = ["read", "create", "update"]


@pytest.mark.parametrize("was,now,takes,adds", [
    ({"actions": ALL}, {"actions": ["read"]}, {"action create", "action update"}, set()),
    ({"actions": ["read"]}, {"actions": ["read", "create"]}, set(), {"action create"}),
    ({"actions": ["read", "create"]}, {"actions": ["read", "update"]}, {"action create"}, {"action update"}),
    ({"actions": ALL}, {"actions": ALL, "hiddenFields": ["subject"]}, {"field subject"}, set()),
    ({"actions": ALL}, {"actions": ALL, "readOnlyFields": ["subject"]}, {"field subject"}, set()),
    ({"actions": ALL, "readOnlyFields": ["subject"]}, {"actions": ALL, "hiddenFields": ["subject"]}, {"field subject"}, set()),
    ({"actions": ALL, "hiddenFields": ["subject"]}, {"actions": ALL, "readOnlyFields": ["subject"]}, set(), {"field subject"}),
    ({"actions": ALL, "readOnlyFields": ["subject"]}, {"actions": ALL}, set(), {"field subject"}),
    ({"actions": ALL, "hiddenFields": ["subject"]}, {"actions": ALL}, set(), {"field subject"}),
    ({"actions": ["read"]}, None, {"action read"}, set()),
    (None, {"actions": ["read"], "hiddenFields": ["subject"]}, set(), {"action read"}),
    (None, None, set(), set()),
])
def test_what_a_role_step_takes_away_and_adds_while_the_module_is_off(was, now, takes, adds):
    role = _role(M._with((), 1), "sales_rep")
    before, after = ({**role, "permissions": [{"entity": "customer", "actions": ["read"]}]
                      + ([{"entity": "crm_activity", **p}] if p else [])} for p in (was, now))
    assert M.role_change(before, after, "crm_activity") == (takes, adds)
    assert M.role_refusal(before, after, GONE) == (WAITS if adds else None)


def test_a_wider_range_adds_nothing_on_records_the_role_no_longer_has():
    """The way to end a range at once when the new one is not surely narrower: take the permission away with it."""
    before = {**_role(M._with((), 1), "sales_rep"), "scope": _scope("own_records")}
    after = {**before, "scope": _scope("company"), "permissions": [p for p in before["permissions"] if p["entity"] != "crm_activity"]}
    assert M.role_change(before, after, "crm_activity") == ({"action create", "action read", "action update"}, set())
    assert M.role_refusal(before, after, GONE) is None
    assert M.role_refusal(before, after, {**GONE, "customer": "crm"}) == ("module_off", [{**WAITS[1][0], "entity": "customer"}])


def test_a_new_role_with_a_right_on_such_an_entity_waits():
    role = _role(M._with((), 1), "sales_rep")
    assert M.role_refusal(None, role, GONE) == WAITS
    assert M.role_refusal(None, role, {"bom": "manufacturing"}) is None
    # every entity is named, by id
    assert [w["entity"] for w in M.role_refusal(None, role, {"task": "projects", **GONE, "lead": "crm"})[1]] == ["crm_activity", "lead", "task"]


@pytest.mark.parametrize("edit,found", [
    (lambda m: _setting(m, "manufacturing.materialTransfer")["engineTargets"][0].update(engineField="with_operations"),
     "setting manufacturing.materialTransfer"),
    (lambda m: m["moduleSettings"].remove(_setting(m, "manufacturing.materialTransfer")), "setting manufacturing.materialTransfer"),
    (lambda m: m["marketingAudience"]["consent"]["engineFlags"].pop(0), "marketingAudience"),
    (lambda m: m.pop("marketingAudience"), "marketingAudience"),
])
def test_what_the_mapping_without_the_module_still_says_of_it_is_compared(edit, found):
    """Rule 11: a mapping may leave the settings and the audience of a module out when its revision does not have the module.
    What it does say is the same on the side that has the module."""
    base, target = M._with((), 1), M._with(KEYS, 2)
    was, now = M.mapping_for(base), M.mapping_for(target)
    assert not was["moduleSettings"] and "marketingAudience" not in was
    was["moduleSettings"] = [copy.deepcopy(_setting(now, "manufacturing.materialTransfer"))]  # one of them is enough
    was["marketingAudience"] = copy.deepcopy(now["marketingAudience"])
    assert _checked(base, was) == [] and _conflicts(was, now, base, target) == []
    edit(now)
    assert _conflicts(was, now, base, target) == [found] == _conflicts(now, was, target, base)


def test_a_setting_of_a_module_that_neither_revision_has_is_compared():
    base, target = M._with(("crm", "marketing"), 1), M._with((), 2)
    was, now = M.mapping_for(base), M.mapping_for(target)
    was["moduleSettings"] = [copy.deepcopy(_setting(M.mapping(), "projects.taskStatuses"))]
    assert _conflicts(was, now, base, target) == ["setting projects.taskStatuses"] == _conflicts(now, was, target, base)


def test_an_entry_given_twice_hides_no_difference():
    """The mapping schema takes two entries for one entity, one field or one operation; each one counts."""
    base, target = M._with(("projects",), 1), M._with((), 2)
    was, now = M.mapping_for(base), M.mapping_for(target)
    now["entities"].insert(0, {**_entry(now, "lead"), "engineDocType": "Contact"})
    assert "entity lead" in _conflicts(was, now, base, target) and "entity lead" in _conflicts(now, was, target, base)
    now = M.mapping_for(target)
    now["operations"].insert(0, {**now["operations"][0], "engineMethod": "submit"})
    assert "operation create_customer" in _conflicts(was, now, base, target)


def _receipt(m, grant=True, mask=True, ops=True):
    """The mapping with a grant and a field mask on the subcontracting receipt, or with parts of it."""
    if grant:
        m["roles"][0]["grants"].append({"blueprintEntity": "subcontracting_receipt", "actions": ["read"], **(
            {"fieldMasks": [{"blueprintField": "supplier_name", "access": "none"}]} if mask else {})})
    if ops and not any(o.get("toEntity") == "subcontracting_receipt" for o in m["operations"]):
        m["operations"] += [o for o in M.mapping()["operations"] if o.get("toEntity") == "subcontracting_receipt"]
    return m


def test_what_names_an_entry_goes_with_it_and_nothing_else_does():
    """Review of #1198, L2: the operations, grants and field masks of an entry that goes with its module go too."""
    base, target = M._with(("manufacturing",), 1), M._with((), 2)
    was = _receipt(M.mapping_for(base))
    now = M.mapping_for(target)
    assert {o["id"] for o in was["operations"]} - {o["id"] for o in now["operations"]} == {
        "submit_subcontracting_receipt", "cancel_subcontracting_receipt"}
    assert _conflicts(was, now, base, target) == [] and _conflicts(now, was, target, base) == []
    grant, ops = ["grant owner.subcontracting_receipt"], ["operation cancel_subcontracting_receipt", "operation submit_subcontracting_receipt"]
    for left, found in ((dict(ops=False), grant), (dict(ops=False, mask=False), grant), (dict(grant=False), ops),
                        ({}, grant + ops)):
        now = _receipt(M.mapping_for(target), **left)
        assert sorted(_conflicts(was, now, base, target)) == sorted(found) == sorted(_conflicts(now, was, target, base)), left
    now = M.mapping_for(target)
    now["unmapped"].append({"blueprintEntity": "subcontracting_receipt", "blueprintField": "supplier_name", "reason": "x"})
    assert _conflicts(was, now, base, target) == ["unmapped subcontracting_receipt.supplier_name"]
    now = M.mapping_for(target)
    now["operations"].append({**now["operations"][0], "id": "make_customer", "fromEntity": "subcontracting_receipt"})
    assert _conflicts(was, now, base, target) == ["operation make_customer"]
    now = M.mapping_for(target)
    now["roles"][0]["grants"], now["operations"] = [], []
    assert _conflicts(was, now, base, target) == ["operation create_customer", "grant owner.customer"]


def test_a_grant_and_a_field_mask_are_compared_while_the_entry_is_on_both_sides():
    base, target = M._with(("manufacturing",), 1), M._with(("manufacturing", "projects"), 2)
    was, now = _receipt(M.mapping_for(base)), _receipt(M.mapping_for(target))
    assert _conflicts(was, now, base, target) == []
    now["roles"][0]["grants"][-1]["fieldMasks"][0]["access"] = "read"
    assert _conflicts(was, now, base, target) == ["grant owner.subcontracting_receipt"]
    now["roles"][0]["grants"][-1].pop("fieldMasks")
    assert _conflicts(was, now, base, target) == ["grant owner.subcontracting_receipt"]


def test_a_number_and_a_yes_are_two_values():
    base, target = M._with(("crm", "marketing"), 1), M._with(("crm", "marketing", "projects"), 2)
    was, now = M.mapping_for(base), M.mapping_for(target)
    for m, value in ((was, 1), (now, True)):
        _entry(m, "crm_activity")["engineRecords"][1]["fixedValues"]["all_day"] = value
    assert _conflicts(was, now, base, target) == ["entity crm_activity"]


def test_a_part_of_the_mapping_that_the_rule_does_not_know_is_compared():
    base, target = M._with(("projects",), 1), M._with((), 2)
    was, now = M.mapping_for(base), M.mapping_for(target)
    now["later"] = {"a": 1}
    assert _conflicts(was, now, base, target) == ["file later"]
    del now["later"]
    now.update(mappingId="other", version="9.9.9", status="verified")  # these describe the file
    assert _conflicts(was, now, base, target) == []
