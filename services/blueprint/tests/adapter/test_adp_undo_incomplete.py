"""ADP-C-090 (engine-adapter.md 5.7 since 0.4.3, ADR-0186 Proposed): a rollback never answers `applied` while part of the change
stays. The undo of an artifact may be made by hand: its digest proves that it is whole, not who made it.

The first part runs on every adapter, through the harness; the rest on the test adapter. Synthetic data only."""

import pytest

from adapter import testkit as t
from conftest import assert_no_effect
from module_build import apply, modules, next_plan, plan, revision, rollback, send, through

NOTE_A, NOTE_B = "/entities/customer/fields/note_a", "/entities/customer/fields/note_b"


def with_undo(art, edit):
    """The artifact with an undo that somebody changed: `edit(steps)` gives the steps it has then."""
    undo = art["inverse"]
    undo["steps"] = edit(undo["steps"])
    for n, step in enumerate(undo["steps"], 1):
        step["seq"] = n
    undo["postConditions"] = []
    return t.seal(art)


def _location(name):
    node = t.blueprint()["locations"][0]
    return t.make_step("location.upsert", f"/locations/{node['id']}", "location", node["id"], {"definition": {**node, "labels": {"ar": "موقع", "en": name}}})


def _entity():
    """An entity with a field of its own: the entity stands for all that is in it."""
    step = t.entity_step("visit")
    step["params"]["definition"]["fields"] = [{"id": "place", "type": "string", "labels": {"ar": "مكان", "en": "Place"}}]
    return step


PLACE = f"/locations/{t.blueprint()['locations'][0]['id']}"
LEFT = {
    "one of two added fields": (lambda: with_undo(t.two_fields(), lambda steps: [s for s in steps if s["pointer"] == NOTE_A]), [NOTE_B]),
    "an undo without steps": (lambda: with_undo(t.two_fields(), lambda steps: []), [NOTE_A, NOTE_B]),
    "a label that the site never had": (lambda: with_undo(t.variant([_location("Main store")]), lambda steps: [_location("Somewhere")]), [PLACE]),
    "an added entity": (lambda: with_undo(t.variant([_entity(), t.field_step("customer", "note_a")]), lambda steps: [s for s in steps if s["pointer"] == NOTE_A]),
                        ["/entities/visit"]),
}


@pytest.mark.parametrize("name", LEFT)
def test_adp_c_090_an_undo_that_would_leave_something_is_refused_and_says_what(h, name):
    make, fields = LEFT[name]
    t.site_at_rev1(h)
    art = make()
    assert t.apply_artifact(h, art)["result"]["status"] == "applied"
    before, events = t.snapshot(h), len(h.events())
    r = t.rollback(h, art, approvals={"rollbackApproved": t.ulid(), "gateApproved": t.ulid()})
    err = t.rejected_error(r)
    assert (err["code"], err["stage"], err["details"]) == ("rollback_not_possible", "inspect", {
        "reasonCode": "undo_incomplete", "fields": fields, "actual": len(fields)})
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])
    assert t.status(h)["state"] == "ready"  # open for the change that takes the rest away


def test_adp_c_090_a_new_change_takes_the_rest_away(h):
    t.site_at_rev1(h)
    art = LEFT["one of two added fields"][0]()
    assert t.apply_artifact(h, art)["result"]["status"] == "applied"
    assert t.rejected_error(t.rollback(h, art))["details"]["reasonCode"] == "undo_incomplete"
    away = t.variant([t.field_step("customer", n, "field.quarantine") for n in ("note_a", "note_b")], pcs=[])
    was, now = art["blueprint"]["target"], {"hash": "sha256:" + "7" * 64, "revision": art["blueprint"]["target"]["revision"] + 1}
    away["blueprint"].update(base=was, target=now)
    away["inverse"]["blueprint"].update(base=now, target=was)
    assert t.apply_artifact(h, t.seal(away))["result"]["status"] == "applied"


# ------------------------------------------------------------------ on the test adapter
def _changed_status(back=None):
    """(a site on which the labels of a task status changed, the artifact). `back`: what its undo gives back, when that is wrong."""
    base, target = revision(("projects",), 1), revision(("projects",), 2)
    target["modules"]["projects"]["taskStatuses"][0]["labels"]["en"] = "Later"
    target["entities"][0]["labels"]["en"] = "Client"
    h, _ = through(base)
    art = next_plan(h, base, target)
    if back:
        def edit(steps):
            next(s for s in steps if s["kind"] == "entity.set_property")["params"]["after"] = back
            return steps
        with_undo(art, edit)
    return h, art


def test_adp_c_090_a_part_that_comes_back_as_something_else_is_named():
    h, art = _changed_status("Somebody")
    assert apply(h, art)["status"] == "applied"
    before = t.snapshot(h)
    assert rollback(h, art)["error"]["details"] == {"reasonCode": "undo_incomplete", "fields": ["/entities/customer"], "actual": 1}
    assert t.snapshot(h) == before


def test_adp_c_090_the_plan_and_the_preview_of_such_an_undo_say_it_too():
    """5.3: judged as the rollback, so both give the same answer."""
    h, art = _changed_status("Somebody")
    assert apply(h, art)["status"] == "applied"
    planned = plan(h, art["inverse"])
    assert planned["verdict"] == "rejected" and planned["carriedOutBy"] == "rollback"
    assert {(s["disposition"], s["reasonCode"]) for s in planned["steps"]} == {("blocked", "definition_conflict")}
    assert send(h, "preview", art["inverse"])["result"]["verdict"] == "rejected"


def test_adp_c_090_an_exact_undo_is_no_leftover_and_neither_is_what_it_puts_aside():
    h, art = _changed_status()
    assert apply(h, art)["status"] == "applied" and plan(h, art["inverse"])["verdict"] == "needs_gate_approval"
    assert rollback(h, art)["status"] == "applied"
    base, target = revision((), 1), revision(("projects",), 2)
    target["entities"][0]["fields"].append({"id": "note", "type": "string", "labels": {"ar": "ملاحظة", "en": "Note"}})
    h, _ = through(base)
    art = next_plan(h, base, target)
    for _ in range(2):  # the second apply keeps its own record
        assert apply(h, art)["status"] == "applied" and rollback(h, art)["status"] == "applied" and modules(h) is None
    assert {r["pointer"] for r in t.export(h)["retained"]} == {"/modules/projects", "/entities/customer/fields/note"}


def _moved(back):
    """The change moves the last field of a contact to the front, and its undo gives the order `back`."""
    base, target = revision((), 1), revision((), 2)
    fields = target["entities"][1]["fields"]
    fields.insert(0, fields.pop())
    h, _ = through(base)
    art = next_plan(h, base, target)
    assert [s["kind"] for s in art["steps"]] == ["field.reorder"]
    if back:
        with_undo(art, lambda steps: [{**steps[0], "params": {**steps[0]["params"], "order": back(steps[0]["params"]["order"])}}])
    assert apply(h, art)["status"] == "applied"
    return h, rollback(h, art)


def test_adp_c_090_a_list_that_the_change_moved_has_to_be_in_its_old_order_again():
    assert _moved(None)[1]["status"] == "applied"
    out = _moved(lambda order: order[::-1])[1]
    assert out["error"]["details"] == {"reasonCode": "undo_incomplete", "fields": ["/entities/contact/fields"], "actual": 1}


@pytest.mark.parametrize("record", [None, {}, {"settings": []}], ids=str)
def test_adp_c_090_a_record_that_nobody_can_read_refuses_with_every_pointer_of_the_change(record):
    h, art = _changed_status()
    assert apply(h, art)["status"] == "applied"
    h.adapter.sites["t_alpha"].undo[art["artifactId"]]["before"] = record
    out = rollback(h, art)
    assert out["error"]["details"] == {"reasonCode": "undo_incomplete", "fields": ["/entities/customer", "/modules/projects"], "actual": 2}


def test_adp_c_090_at_most_32_pointers_are_named_and_all_are_counted(h):
    t.site_at_rev1(h)
    art = with_undo(t.variant([t.field_step("customer", f"note_{n:02d}") for n in range(40)]), lambda steps: [])
    assert t.apply_artifact(h, art)["result"]["status"] == "applied"
    details = t.rejected_error(t.rollback(h, art))["details"]
    assert len(details["fields"]) == 32 and details["actual"] == 40


def test_adp_c_090_what_blocks_the_undo_for_another_reason_is_said_first():
    h, art = _changed_status("Somebody")
    assert apply(h, art)["status"] == "applied"
    config = h.adapter.sites["t_alpha"].config
    config["entities"] = [e for e in config["entities"] if e["id"] != "customer"]
    out = rollback(h, art)
    assert (out["error"]["code"], out["error"]["details"]["reasonCode"]) == ("plan_rejected", "subject_missing")
