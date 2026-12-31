"""What cannot be undone goes first, in a plan of its own (engine-adapter.md 9.5, ADR-0192 Proposed, BPL-061): the compiler
refuses to put it beside a module step that can go back, and `revision_between` gives the revision in between.
Reference and samples: module_samples.py. Synthetic data only."""
import copy

import pytest

import cmp_helpers as H
import module_samples as M
from compiler import revision_between
from test_cmp_modules import REGISTRY, _less, change, made, refused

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


# --- no half plan
def test_a_revision_in_between_that_is_not_valid_is_refused():
    """The link goes to an entity that comes with the same change, so the first plan alone would point at nothing."""
    def edit(bp):
        new = copy.deepcopy(next(e for e in bp["entities"] if e["id"] == "contact"))
        bp["entities"].append({**new, "id": "partner_contact"})
        field(bp, "opportunity", "customer")["target"] = "partner_contact"
    not_alone(*pair(edit), "/entities/opportunity/fields/customer", "BP-REF")


def not_alone(base, target, pointer, rule):
    """Both say the same: which change it is, and why it does not stand on its own."""
    r = revision_between(base, target, REGISTRY)
    assert r.blueprint is None and r.errors == refused(change(base, target), NOT_ALONE)
    assert [e.path for e in r.errors] == [pointer] and rule in r.errors[0].message, [str(e) for e in r.errors]


def test_a_module_link_that_needs_the_module_coming_on_does_not_go_first():
    """crm is on and marketing comes on, and crm binds the campaign that only marketing brings. Taking that binding away again is
    not an exact undo, so it cannot stay beside the switch-on, and without marketing it is not valid."""
    base, target = M._with(("crm",), 1), M._with(("crm", "manufacturing", "marketing"), 3)
    del base["modules"]["crm"]["entities"]["campaign"]
    base["modules"]["crm"]["campaignLink"] = False
    not_alone(base, target, "/modules/crm", "BP-MOD-012")
    rest = copy.deepcopy(target)  # the way a person takes: everything else first, then this change alone
    rest["meta"]["revision"], rest["modules"]["crm"] = 2, copy.deepcopy(base["modules"]["crm"])
    assert made(base, rest)["inverse"]["risk"]["irreversibleSteps"] == 0
    assert [s["pointer"] for s in made(rest, target)["steps"]] == ["/modules/crm"]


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
