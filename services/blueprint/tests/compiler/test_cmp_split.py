"""What cannot be undone goes first, in a plan of its own (engine-adapter.md 9.5, ADR-0192 Proposed, BPL-061): the compiler
refuses to put it beside a module step that can go back, `revision_between` gives the revision in between, and `compile_plans`
gives both plans or none.
Reference and samples: module_samples.py. Synthetic data only."""
import copy

import pytest

import cmp_helpers as H
import compiler
import module_samples as M
from compiler import compile_plans, split
from compiler.split import revision_between
from test_cmp_modules import CYCLES, REGISTRY, V5, _less, change, made, refused

FIRST = "CMP-ART-010"
NOT_ALONE = "CMP-ART-011"


def field(bp, entity, name):
    return next(f for e in bp["entities"] if e["id"] == entity for f in e["fields"] if f["id"] == name)


def pair(edit, on=("projects",), was=(), before=None):
    """(base, target): the example with the modules `was`, and with `on` after `edit`. The target is two revisions on, because
    a change in two plans is two approved changes."""
    base, target = M._with(was, 1), M._with(on, 3)
    for bp in (base, target):
        if before:
            before(bp)
    edit(target)
    return base, target


def length(entity="customer", name="customer_name", was=40, then=60):
    return {"before": lambda bp: field(bp, entity, name).update(maxLength=was),
            "edit": lambda bp: field(bp, entity, name).update(maxLength=then)}


LONGER = "/entities/customer/fields/customer_name"
ONCE = {
    "longer": (length(), [LONGER]),
    "shorter": (length(was=60, then=40), [LONGER]),
    "a limit where there was none": ({"edit": lambda bp: field(bp, "customer", "customer_name").update(maxLength=40)}, [LONGER]),
    "type": ({"edit": lambda bp: field(bp, "contact", "mobile").update(type="string")}, ["/entities/contact/fields/mobile"]),
    "link target": ({"edit": lambda bp: field(bp, "opportunity", "customer").update(target="contact")},
                    ["/entities/opportunity/fields/customer"]),
    "several": ({"before": length()["before"], "edit": lambda bp: (length()["edit"](bp), field(bp, "contact", "mobile").update(type="string"))},
                ["/entities/contact/fields/mobile", LONGER]),
    "on an entity the module binds": (length("task", "subject"), ["/entities/task/fields/subject"]),
}


@pytest.mark.parametrize("name", ONCE)
@pytest.mark.parametrize("was,on", [((), ("projects",)), (("projects",), ()), (("manufacturing",), ("projects",))],
                         ids=["on", "off", "one off and one on"])
def test_a_change_that_cannot_be_undone_is_refused_beside_a_module_step(name, was, on):
    edits, pointers = ONCE[name]
    errors = refused(change(*pair(**edits, on=on, was=was)), FIRST)
    assert [e.path for e in errors] == pointers  # one for each field, and nothing else


def test_it_is_refused_beside_a_changed_setting_as_well():
    edits = length()
    base, target = pair(edits["edit"], was=("projects",), before=edits["before"])
    target["modules"]["projects"]["taskStatuses"][0]["labels"]["en"] = "Later"
    assert [e.path for e in refused(change(base, target), FIRST)] == [LONGER]


@pytest.mark.parametrize("name", ONCE)
def test_the_two_plans_carry_everything_that_one_would(name):
    base, target = pair(**ONCE[name][0])
    r = revision_between(base, target, REGISTRY)
    assert r.ok and r.blueprint["meta"]["revision"] == 2 and "modules" not in r.blueprint
    first, second = made(base, r.blueprint), made(r.blueprint, target)
    assert [s["pointer"] for s in first["steps"]] == ONCE[name][1] and first["artifactSchema"] == "0.4.0"
    assert first["blueprint"]["target"] == second["blueprint"]["base"]
    assert second["artifactSchema"] == "0.5.0" and [s["kind"] for s in second["steps"]] == ["module.enable"]
    for part in (second, second["inverse"]):
        assert part["risk"]["irreversibleSteps"] == 0 and all(s["reversible"] for s in part["steps"])


def test_everything_that_can_go_back_stays_in_the_second_plan():
    edits = length()

    def edit(bp):
        edits["edit"](bp)
        field(bp, "contact", "full_name").update(required=False)
        bp["entities"][0]["fields"].append({"id": "note", "type": "string", "labels": {"ar": "ملاحظة", "en": "Note"}})
        bp["roles"][0]["labels"]["en"] = "Boss"
    base, target = pair(edit, before=lambda bp: (edits["before"](bp), field(bp, "contact", "full_name").update(required=True)))
    between = revision_between(base, target, REGISTRY).blueprint
    assert [s["pointer"] for s in made(base, between)["steps"]] == [LONGER]
    assert {s["kind"] for s in made(between, target)["steps"]} >= {"module.enable", "field.add", "field.set_property", "role.upsert"}


def test_a_right_that_needs_a_plan_of_its_own_needs_it_beside_a_split_as_well():
    """engine-adapter.md 5.6.6: a right on an entity that stays is not taken away in the plan that changes a module. The split
    does not carry it into the first plan, so the second one is refused as the single one was."""
    base, target = pair(**length())
    target, narrow = _less(target, 3)
    refused(change(base, target, engine_mapping=narrow), "CMP-MAP-013")
    between = revision_between(base, target, REGISTRY).blueprint
    assert [s["pointer"] for s in made(base, between)["steps"]] == [LONGER]
    refused(change(between, target, engine_mapping=narrow), "CMP-MAP-013")


# --- one plan stays one plan
def _new(entity_length):
    base, target = M._with((), 1), M._with(("projects",), 3)
    new = set(target["modules"]["projects"]["entities"].values())
    base["entities"] = [e for e in base["entities"] if e["id"] not in new]
    for role in base["roles"]:
        role["permissions"] = [p for p in role["permissions"] if p["entity"] not in new]
    field(target, "task", "subject")["maxLength"] = entity_length
    return base, target


ONE_PLAN = {
    "no module step": lambda: pair(**length(), on=()),
    "nothing that cannot be undone": lambda: pair(lambda bp: field(bp, "customer", "customer_name").update(required=False)),
    "a field of a new entity": lambda: _new(60),  # it goes with its entity
    "nothing at all": lambda: pair(lambda bp: None, on=()),
}


@pytest.mark.parametrize("name", ONE_PLAN)
def test_a_change_that_needs_no_second_plan_keeps_its_one(name):
    base, target = ONE_PLAN[name]()
    assert change(base, target).ok
    r = revision_between(base, target, REGISTRY)
    assert r.ok and r.blueprint is None


# --- a module step that cannot be undone itself
def _status(bp):
    bp["modules"]["projects"]["taskStatuses"][1]["engineStatus"] = "pending_review"


def test_a_module_step_that_cannot_be_undone_has_nothing_to_protect_when_it_is_alone():
    edits = length()
    base, target = pair(lambda bp: (_status(bp), edits["edit"](bp)), was=("projects",), before=edits["before"])
    assert made(base, target)["risk"]["irreversibleSteps"] == 1
    assert revision_between(base, target, REGISTRY).blueprint is None


def test_it_goes_first_when_another_module_comes_on():
    edits = length()
    base, target = pair(lambda bp: (_status(bp), edits["edit"](bp)), was=("projects",), on=("projects", "manufacturing"),
                        before=edits["before"])
    assert [e.path for e in refused(change(base, target), FIRST)] == [LONGER, "/modules/projects"]
    between = revision_between(base, target, REGISTRY).blueprint
    assert set(between["modules"]) == {"projects"}
    assert [s["pointer"] for s in made(base, between)["steps"]] == [LONGER, "/modules/projects"]
    second = made(between, target)
    assert [s["pointer"] for s in second["steps"]] == ["/modules/manufacturing"] and second["risk"]["irreversibleSteps"] == 0


# --- what needs the rest
def _partner(bp):
    """The opportunity links to an entity that comes with the same change."""
    new = copy.deepcopy(next(e for e in bp["entities"] if e["id"] == "contact"))
    bp["entities"].append({**new, "id": "partner_contact"})
    field(bp, "opportunity", "customer")["target"] = "partner_contact"


def _campaign_link(more=lambda bp: None, was=lambda bp: None):
    base, target = M._with(("crm",), 1), M._with(("crm", "manufacturing", "marketing"), 3)
    del base["modules"]["crm"]["entities"]["campaign"]
    base["modules"]["crm"]["campaignLink"] = False
    was(base), was(target), more(target)
    return base, target


def test_a_revision_in_between_that_is_not_valid_is_refused():
    """The link goes to an entity that comes with the same change, so the first plan alone would point at nothing."""
    not_alone(*pair(_partner), "/entities/opportunity/fields/customer", "BP-REF")


def not_alone(base, target, pointer, rule):
    """Both say the same: which change it is, and why it does not stand on its own."""
    r = revision_between(base, target, REGISTRY)
    assert r.blueprint is None and r.errors == refused(change(base, target), NOT_ALONE)
    assert [e.path for e in r.errors] == [pointer] and rule in r.errors[0].message, [str(e) for e in r.errors]


def test_a_module_link_that_needs_the_module_coming_on_does_not_go_first():
    """crm is on and marketing comes on, and crm binds the campaign that only marketing brings. Taking that binding away again is
    not an exact undo, so it cannot stay beside the switch-on, and without marketing it is not valid."""
    base, target = _campaign_link()
    not_alone(base, target, "/modules/crm", "BP-MOD-012")
    rest = copy.deepcopy(target)  # the way a person takes: everything else first, then this change alone
    rest["meta"]["revision"], rest["modules"]["crm"] = 2, copy.deepcopy(base["modules"]["crm"])
    assert made(base, rest)["inverse"]["risk"]["irreversibleSteps"] == 0
    assert [s["pointer"] for s in made(rest, target)["steps"]] == ["/modules/crm"]


def test_a_change_that_stands_on_its_own_still_goes_first_beside_one_that_does_not():
    """The longer customer field needs nothing of marketing, the campaign link does: each is told its own way."""
    edits = length()
    base, target = _campaign_link(edits["edit"], edits["before"])
    r = change(base, target)
    assert [(e.code, e.path) for e in r.errors] == [(FIRST, LONGER), (NOT_ALONE, "/modules/crm")]
    assert "BP-MOD-012" in r.errors[1].message and revision_between(base, target, REGISTRY).errors == r.errors
    rest = copy.deepcopy(target)  # the way a person takes: the field, the modules, and the link after them
    rest["modules"]["crm"] = copy.deepcopy(base["modules"]["crm"])
    [first, second] = plans(base, rest).artifacts
    assert [s["pointer"] for s in first["steps"]] == [LONGER] and second["inverse"]["risk"]["irreversibleSteps"] == 0
    target["meta"]["revision"] = 4
    assert [s["pointer"] for s in made(rest, target)["steps"]] == ["/modules/crm"]


def test_a_change_that_needs_only_another_such_change_goes_first_with_it(monkeypatch):
    """The order in which they are asked does not matter. No example has such a pair, so the faults are made here."""
    needs = {"a": {"b"}, "b": set(), "c": {"the rest"}, "d": {"c"}}

    def faults(base, steps, registry):
        there = {s["pointer"] for s in steps}
        return {}, {("X", p) for p in there if needs[p] - there}
    monkeypatch.setattr(split, "_with", faults)
    doc, issues = split._sorted_out({}, [{"pointer": p} for p in needs], REGISTRY)
    assert doc is None and [(i.code, i.path) for i in issues] == [(FIRST, "a"), (FIRST, "b"), (NOT_ALONE, "c"), (NOT_ALONE, "d")]


def test_the_refusal_says_what_going_last_costs():
    [e] = refused(change(*_campaign_link()), NOT_ALONE)
    assert "the module change can then not be rolled back" in e.message


def test_a_target_without_a_number_left_for_the_revision_in_between_is_refused():
    base, target = pair(**length())
    target["meta"]["revision"] = 2
    assert [(e.code, e.path) for e in revision_between(base, target, REGISTRY).errors] == [("CMP-INC-003", "/meta/revision")]


def test_a_precision_is_refused_as_before():
    base, target = pair(lambda bp: field(bp, "opportunity", "expected_value").update(precision=3))
    refused(change(base, target), "CMP-ART-001")
    r = revision_between(base, target, REGISTRY)
    assert r.blueprint is None and [e.code for e in r.errors] == ["CMP-ART-001"]


@pytest.mark.parametrize("base,target", [(None, {}), ({}, {}), ([], "x"), ({"meta": 1}, {"meta": 1.5})])
def test_what_nobody_can_read_is_refused_and_not_raised(base, target):
    r = revision_between(base, target, REGISTRY)
    assert not r.ok and r.blueprint is None


def test_two_blueprints_have_no_revision_in_between():
    base, target = pair(**length())
    target["meta"]["id"] = "another-company"
    assert [e.code for e in revision_between(base, target, REGISTRY).errors] == ["CMP-INC-001"]


# --- a pure function
def test_the_same_input_gives_the_same_bytes_and_is_left_alone():
    base, target = pair(**ONCE["several"][0])
    base["meta"].update(buildState="live", createdAt="2026-01-01T00:00:00Z", updatedAt="2026-01-02T00:00:00Z")
    kept = copy.deepcopy((base, target))
    one, two = (revision_between(base, target, REGISTRY).blueprint for _ in range(2))
    assert H.canonical(one) == H.canonical(two) and (base, target) == kept
    assert one["meta"] == {**{k: v for k, v in base["meta"].items() if k != "updatedAt"}, "revision": 2, "buildState": "draft"}
    one["entities"][0]["labels"]["en"] = "x"
    assert (base, target) == kept


# --- both plans or none
def plans(base, target, **kw):
    maps = {"engine_mapping": M.mapping_for(target), "base_mapping": M.mapping_for(base), **kw}
    return compile_plans(base, target, REGISTRY, environment="sandbox", artifact_schemas=V5, adapter_features=CYCLES, **maps)


def none_at_all(r):
    assert not r.ok and r.artifacts == () and r.between is None
    return r.errors


@pytest.mark.parametrize("name", ONCE)
def test_whoever_wants_both_plans_gets_both(name):
    base, target = pair(**ONCE[name][0])
    r = plans(base, target)
    assert r.ok and r.between == revision_between(base, target, REGISTRY).blueprint
    assert r.artifacts == (made(base, r.between), made(r.between, target))


def test_the_first_plan_is_not_given_when_the_second_does_not_compile():
    """The plan that cannot go back compiles, and the one after it takes a right away beside a module step (rule 11)."""
    base, target = pair(**length())
    target, narrow = _less(target, 3)
    [e] = none_at_all(plans(base, target, engine_mapping=narrow))
    assert e.code == "CMP-MAP-013" and e.message.startswith("second plan: ")


def test_a_first_plan_that_does_not_compile_is_named_as_the_first():
    base, target = pair(**length())
    errors = none_at_all(plans(base, target, base_mapping={}))
    assert errors and all(e.message.startswith("first plan: ") for e in errors)


@pytest.mark.parametrize("name", ONE_PLAN)
def test_a_change_that_needs_one_plan_gets_that_one(name):
    base, target = ONE_PLAN[name]()
    r = plans(base, target)
    assert r.ok and r.between is None and r.artifacts == (made(base, target),)


def test_there_is_no_plan_at_all_when_the_split_is_refused():
    base, target = _campaign_link()
    assert [e.code for e in none_at_all(plans(base, target))] == [NOT_ALONE]
    base, target = pair(**length())
    target["meta"]["revision"] = 2
    assert [e.code for e in none_at_all(plans(base, target))] == ["CMP-INC-003"]


def test_a_module_step_in_the_first_plan_brings_the_mapping_in_between():
    """crm lets go of its campaign, which is no exact undo, and marketing goes off. Neither the mapping before nor the one after
    fits the revision in between."""
    base, target = M._with(("crm", "manufacturing", "marketing"), 1), M._with(("crm", "manufacturing"), 3)
    del target["modules"]["crm"]["entities"]["campaign"]
    target["modules"]["crm"]["campaignLink"] = False
    between = revision_between(base, target, REGISTRY).blueprint
    assert {e.code for e in none_at_all(plans(base, target))} == {"CMP-MAP-010"}
    r = plans(base, target, between_mapping=M.mapping_for(between))
    assert r.ok and [[s["pointer"] for s in a["steps"]] for a in r.artifacts] == [["/modules/crm"], ["/modules/marketing"]]


@pytest.mark.parametrize("base,target", [(None, {}), ({}, {}), ([], "x"), ({"meta": 1}, {"meta": 1.5})])
def test_two_plans_of_what_nobody_can_read_are_refused_and_not_raised(base, target):
    assert none_at_all(compile_plans(base, target, REGISTRY, {}, environment="sandbox", base_mapping={}, artifact_schemas=V5, adapter_features=CYCLES))


def test_the_package_offers_no_way_to_the_revision_in_between_alone():
    """A caller that has the revision in between compiles the first plan without knowing whether the second one can be made."""
    assert "compile_plans" in compiler.__all__ and not hasattr(compiler, "revision_between")


def test_the_same_question_gives_the_same_two_plans_and_leaves_its_input_alone():
    base, target = pair(**ONCE["several"][0])
    kept = copy.deepcopy((base, target))
    assert H.canonical(list(plans(base, target).artifacts)) == H.canonical(list(plans(base, target).artifacts)) and (base, target) == kept


# --- what the site can be asked before the first yes (9.5)
@pytest.mark.parametrize("name", ONCE)
def test_the_question_holds_what_the_second_plan_does_and_starts_where_the_site_is(name):
    base, target = pair(**ONCE[name][0])
    r = plans(base, target)
    assert r.ahead["blueprint"]["base"] == r.artifacts[0]["blueprint"]["base"] and r.unasked == []
    assert [(s["kind"], s["pointer"]) for s in r.ahead["steps"]] == [(s["kind"], s["pointer"]) for s in r.artifacts[1]["steps"]]
    assert all(s["reversible"] for part in (r.ahead, r.ahead["inverse"]) for s in part["steps"])


def test_the_question_leaves_a_module_step_that_cannot_be_undone_out():
    """`projects` gives a task status another meaning, and another module comes on."""
    edits = length()
    base, target = pair(lambda bp: (_status(bp), edits["edit"](bp)), was=("projects",), on=("projects", "manufacturing"), before=edits["before"])
    r = plans(base, target)
    assert r.ok and [s["pointer"] for s in r.artifacts[0]["steps"]] == [LONGER, "/modules/projects"]
    assert [s["pointer"] for s in r.ahead["steps"]] == [s["pointer"] for s in r.artifacts[1]["steps"]] == ["/modules/manufacturing"]


@pytest.mark.parametrize("name", ONE_PLAN)
def test_one_plan_is_its_own_question(name):
    """The site can judge the only plan of a change as it is."""
    base, target = ONE_PLAN[name]()
    r = plans(base, target)
    assert r.ok and r.ahead is None and r.unasked == []


def test_a_question_that_does_not_compile_says_why_and_takes_no_plan_away(monkeypatch):
    base, target = pair(**length())
    real = split._ahead
    monkeypatch.setattr(split, "_ahead", lambda *a: {**real(*a), "roles": []})
    r = plans(base, target)
    assert r.ok and len(r.artifacts) == 2 and r.ahead is None and r.unasked
