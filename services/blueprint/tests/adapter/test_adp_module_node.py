"""ADP-C-079 (since 0.5.0, engine-adapter.md 9.4 item 8), second part: "Knows the node" and "Checks the undo". A module node
is refused when it has a key or value the adapter does not know, or a setting that only a certified component writes; an
artifact is refused before anything else happens when its flags or its undo do not fit its module nodes.

On `Speaks05`, a build of the test adapter with the 0.5 pair in its lists (module_build.py). Synthetic data only."""
import copy

import pytest

from adapter import testkit as t
from adapter.fake_modules import exactly_undone
from conftest import assert_no_effect
from module_build import KEYS, M, Speaks05, apply, compiled, modules, plan, reasons, revision, rollback, rollback_call, sample, send, site_on
from compiler.modules import irreversible_reason  # noqa: E402  (module_build puts the compiler on the path)

UNKNOWN = ("blocked", "unsupported_value_type")


def edited(name, edit, key=None):
    """The sample with the same edit in every copy of its node (of `key`) that has the settings `edit` reaches, sealed again."""
    art = sample(name)
    for part in (art, art["inverse"]):
        for step in part["steps"]:
            if step["kind"].startswith("module.") and step["subject"]["id"] == (key or step["subject"]["id"]):
                for node in step["params"].values():
                    edit(node)
    return t.seal(art)


def on_base(name, art, edit=lambda node: None, adapter=None):
    """A site on the base revision of the sample; the module that the sample changes had the same edit."""
    base = copy.deepcopy(M.revisions(name)[0])
    for step in art["steps"]:
        if step["kind"].startswith("module.") and step["subject"]["id"] in base.get("modules", {}):
            edit(base["modules"][step["subject"]["id"]])
    return site_on(base, art, adapter or Speaks05())


def refused(h, art, code):
    """Blocked in a plan and in an apply, and nothing has changed."""
    before, events = t.snapshot(h), len(h.events())
    planned = plan(h, art)
    own = [(s["disposition"], s.get("reasonCode")) for s, step in zip(planned["steps"], art["steps"]) if step["kind"].startswith("module.")]
    assert planned["verdict"] == "rejected" and code in own
    assert send(h, "preview", art)["result"]["verdict"] == "rejected"
    assert apply(h, art)["error"]["details"]["reasonCode"] == code[1]
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])


# ------------------------------------------------------------------ knows the node
@pytest.mark.parametrize("edit", [
    lambda n: n.update(colour="blue"),
    lambda n: n["roles"].update(audit=["owner"]),
    lambda n: n["entities"].update(quote="customer"),
    lambda n: n["pipeline"].update(rotting=30),
    lambda n: n["pipeline"]["stages"][0].update(colour="blue"),
    lambda n: n["pipeline"]["stages"][0]["labels"].update(note={"en": "deep"}),
    lambda n: n["pipeline"]["stages"][0].update(kind="paused"),
    lambda n: n["activityTypes"].append("fax"),
    lambda n: n.update(campaignLink="yes"),
    lambda n: n.update(leadSources="referral"),
    lambda n: n.pop("roles"),
], ids=["key", "role part", "concept", "deeper key", "key in a list", "value of a label", "value in a list", "value", "type", "text for a list", "part gone"])
def test_adp_c_079_a_key_or_value_the_adapter_does_not_know_is_refused_at_any_depth(edit):
    art = edited("configure", edit)
    refused(on_base("configure", art, edit), art, UNKNOWN)


@pytest.mark.parametrize("node", [{}, {"component": 5}, {"component": "crm.core", "entities": [], "roles": 1}])
def test_adp_c_079_a_node_of_a_shape_no_compiler_makes_is_refused_and_raises_nothing(node):
    """What the artifact schema lets through and the Blueprint schema does not: also where the flag cannot be read."""
    art = sample("configure")
    step, undo = art["steps"][0], art["inverse"]["steps"][0]
    step["params"]["after"], undo["params"]["before"] = node, copy.deepcopy(node)
    r = send(on_base("configure", art), "plan", t.seal(art))
    if r["ok"]:
        assert [(s["disposition"], s["reasonCode"]) for s in r["result"]["steps"]] == [UNKNOWN]
    else:
        assert r["error"]["code"] == "invalid_request"  # the artifact schema or the flag stopped it before


def test_adp_c_079_a_setting_that_the_adapter_does_not_list_is_refused(monkeypatch):
    from adapter import fake_modules
    art = sample("configure")
    assert reasons(on_base("configure", art), art) != [UNKNOWN]
    monkeypatch.setattr(fake_modules, "EXPORTED_MODULE", [k for k in fake_modules.EXPORTED_MODULE if k != "lostReasons"])
    refused(on_base("configure", art), art, UNKNOWN)


def test_adp_c_079_every_module_of_the_example_is_known():
    from adapter.fake_modules import known
    for key, node in M._example()["modules"].items():
        assert known(key, node) and not known(key, {**node, "colour": "blue"})
        assert not known(next(k for k in KEYS if k != key), node)


# ------------------------------------------------------------------ settings that only a certified component writes
def test_adp_c_079_manufacturing_waits_for_its_certified_component():
    art = sample("enable")
    h = on_base("enable", art)
    refused(h, art, UNKNOWN)
    assert reasons(h, art) == [UNKNOWN, ("gated", "storage_not_additive")]  # projects alone could come on
    node = copy.deepcopy(M._example()["modules"]["manufacturing"])
    least = {k: node[k] for k in ("component", "entities", "roles", "warehouses", "provenance")}
    assert Speaks05.certified_only("manufacturing", least)


def _bills(node):
    node["timesheets"].update(billable=True, invoicingComponent="core.sales_invoice")


@pytest.mark.parametrize("edit,blocked", [
    (_bills, True), (lambda n: n["timesheets"].update(billable=True), True),
    (lambda n: n["timesheets"].update(invoicingComponent="core.sales_invoice"), True),
    (lambda n: n["timesheets"].update(billable=False), False), (lambda n: n.pop("timesheets"), False)])
def test_adp_c_079_projects_that_bills_hours_waits_and_other_projects_do_not(edit, blocked):
    node = copy.deepcopy(M._example()["modules"]["projects"])
    edit(node)
    assert Speaks05.certified_only("projects", node) is blocked


def test_adp_c_079_a_plan_that_starts_to_bill_hours_is_refused():
    base, target = M._with(("projects",), 1), M._with(("projects",), 2)
    _bills(target["modules"]["projects"])
    art = M.between(base, target, valid=False)
    for part in (art, art["inverse"]):
        part["risk"].update(touchesLedgerOrTax=True, requiresTeamReview=True)  # 9.5, as the compiler sets them
    t.seal(art)
    refused(site_on(base, art, Speaks05()), art, UNKNOWN)


def test_adp_c_079_the_modules_it_can_build_go_all_the_way():
    """crm, marketing and projects that bills nothing, on the adapter with every check of this file in force."""
    off, on = revision((), 1), revision(("crm", "marketing", "projects"), 2)
    art = compiled(on, off)
    h = site_on(off, art, Speaks05())
    before = t.export(h)["exportHash"]
    assert apply(h, art)["status"] == "applied" and set(modules(h)) == {"crm", "marketing", "projects"}
    assert rollback(h, art)["status"] == "applied" and t.export(h)["exportHash"] == before


# ------------------------------------------------------------------ checks the undo
def _twin(art):
    return art["steps"][0], art["inverse"]["steps"][0]


def _swaps_the_component(art):
    step, undo = _twin(art)
    step["params"]["after"]["component"] = undo["params"]["before"]["component"] = "marketing.core"


def _flag(art):
    _twin(art)[0]["reversible"] = False


def _flag_of_the_undo(art):
    _twin(art)[1]["reversible"] = False


def _undo_to_another_node(art):
    _twin(art)[1]["params"]["after"]["lostReasons"].append({"id": "x", "labels": {"ar": "س", "en": "X"}})


def _undo_from_another_node(art):
    _twin(art)[1]["params"]["before"]["lostReasons"].pop()


def _undo_not_turned_round(art):
    step, undo = _twin(art)
    undo["params"] = copy.deepcopy(step["params"])


def _undo_with_another_provenance(art):
    _twin(art)[1]["params"]["after"]["provenance"]["ref"] = "other@1.0.0"


BROKEN = [("configure", e) for e in (_swaps_the_component, _flag, _flag_of_the_undo, _undo_to_another_node, _undo_from_another_node,
                                     _undo_not_turned_round, _undo_with_another_provenance)]
BROKEN += [("enable-new-entities", lambda art: art["inverse"]["steps"][2]["params"]["definition"]["taskStatuses"].pop()),
           ("disable", lambda art: art["inverse"]["steps"][0]["params"]["definition"].update(materialTransfer="work_order"))]


@pytest.mark.parametrize("name,edit", BROKEN, ids=[f"{n}-{getattr(e, '__name__', '').strip('_')}" for n, e in BROKEN])
def test_adp_c_079_an_artifact_whose_undo_does_not_fit_is_refused_before_anything_happens(name, edit):
    art = sample(name)
    edit(art)
    t.seal(art)
    h = on_base(name, art)
    before = t.snapshot(h)
    pointer = next(s["pointer"] for s in art["steps"] if s["kind"].startswith("module."))
    more = {"idempotencyKey": t.key(), "planToken": "pln_" + "c" * 24, "approvals": {"changeApproved": t.ulid()}}
    for r in (send(h, "plan", art), send(h, "preview", art), send(h, "apply", art, **more), rollback_call(h, art)):
        assert not r["ok"] and r["error"]["code"] == "invalid_request" and r["error"]["details"] == {"fields": [pointer]}
    assert_no_effect(h, "t_alpha", before, 0)


def test_adp_c_079_an_undo_on_its_own_is_checked_too():
    """A stand-alone inverse has no undo to compare; its own flags are still read."""
    art = sample("configure")["inverse"]
    base, target = M.revisions("configure")
    h = site_on(target, sample("configure"), Speaks05(), applied=True)
    assert reasons(h, art) == [("gated", "storage_not_additive")]
    art["steps"][0]["reversible"] = False
    r = send(h, "plan", t.seal(art))
    assert r["error"]["code"] == "invalid_request" and r["error"]["details"] == {"fields": ["/modules/crm"]}


def test_adp_c_079_a_change_that_cannot_be_undone_exactly_is_applied_and_not_rolled_back():
    base, target = (revision(("crm", "projects"), n) for n in (1, 2))
    target["modules"]["crm"]["pipeline"]["stages"][0]["id"] = "first"
    status = next(s for s in target["modules"]["projects"]["taskStatuses"] if s["engineStatus"] == "working")
    status["engineStatus"] = "pending_review"
    art = compiled(target, base)
    assert [(s["pointer"], s["reversible"]) for s in art["steps"]] == [("/modules/crm", True), ("/modules/projects", False)]
    h = site_on(base, art, Speaks05())
    assert apply(h, art)["status"] == "applied"
    out = rollback(h, art)
    assert out["status"] == "rejected" and out["error"]["details"]["reasonCode"] == "irreversible_step"


def test_adp_c_079_a_step_that_cannot_be_undone_stops_the_rollback_whatever_the_artifact_counts():
    """9.5: rollback refuses an artifact with such a step. `risk.irreversibleSteps` is only what the artifact says of itself."""
    base, target = (revision(("crm", "projects"), n) for n in (1, 2))
    status = next(s for s in target["modules"]["projects"]["taskStatuses"] if s["engineStatus"] == "working")
    status["engineStatus"] = "pending_review"
    art = compiled(target, base)
    assert art["risk"]["irreversibleSteps"] == 1
    art["risk"]["irreversibleSteps"] = 0
    h = site_on(base, t.seal(art), Speaks05())
    assert apply(h, art)["status"] == "applied"
    before = t.snapshot(h)
    out = rollback(h, art)
    assert out["status"] == "rejected" and out["error"]["details"]["reasonCode"] == "irreversible_step" and t.snapshot(h) == before


@pytest.mark.parametrize("frm,to", [(("crm", "marketing"), ()), ((), ("crm", "marketing")), (("crm",), ("projects",))])
@pytest.mark.parametrize("part", ["the undo", "the change"])
def test_adp_c_079_module_steps_out_of_order_are_refused_before_anything_happens(frm, to, part):
    """9.4: what goes on before what goes off, and crm before marketing. The undo is checked with the change: one that cannot
    run would show only at the rollback."""
    base = M._with(frm, 1)
    art = M.between(base, M._with(to, 2), valid=False)
    side = art["inverse"] if part == "the undo" else art
    assert len(side["steps"]) == 2 and side["steps"][0]["pointer"] in ("/modules/crm", "/modules/projects")
    side["steps"].reverse()
    for seq, step in enumerate(side["steps"], 1):
        step["seq"] = seq
    h = site_on(base, t.seal(art))
    before, late = t.snapshot(h), side["steps"][1]["pointer"]
    more = {"idempotencyKey": t.key(), "planToken": "pln_" + "c" * 24, "approvals": {"changeApproved": t.ulid()}}
    for r in (send(h, "plan", art), send(h, "preview", art), send(h, "apply", art, **more), rollback_call(h, art)):
        assert t.code_of(r) == "invalid_request" and r["error"]["details"] == {"fields": [late]}
    assert_no_effect(h, "t_alpha", before, 0)


def _stage(**change):
    return lambda n: n["pipeline"]["stages"][0].update(change)


@pytest.mark.parametrize("key,edit,exact", [
    ("crm", lambda n: n.update(component="other.core"), False),
    ("crm", lambda n: n["entities"].update(lead="customer"), False),
    ("crm", lambda n: n["entities"].pop("campaign"), False),
    ("crm", lambda n: n["entities"].update(quote="customer"), True),
    ("crm", _stage(kind="won"), False), ("crm", _stage(probabilityPercent=20), True), ("crm", _stage(id="first"), True),
    ("crm", lambda n: n["pipeline"]["stages"].pop(1), True),
    ("projects", lambda n: n["taskStatuses"][0].update(engineStatus="cancelled"), False),
    ("projects", lambda n: n["taskStatuses"].pop(), True), ("projects", lambda n: n["taskStatuses"][0].update(id="first"), True),
    ("projects", lambda n: n["roles"].update(view=["owner"]), True),
])
def test_adp_c_079_what_can_be_undone_exactly_is_judged_as_the_compiler_does(key, edit, exact):
    before = M._example()["modules"][key]
    after = copy.deepcopy(before)
    edit(after)
    for a, b in ((before, after), (after, before)):
        step = {"kind": "module.configure", "subject": {"id": key}, "params": {"before": a, "after": b}}
        assert exactly_undone(step) is (irreversible_reason(step) is None)
    step["params"] = {"before": before, "after": after}
    assert exactly_undone(step) is exact
    assert all(exactly_undone({**step, "kind": f"module.{k}", "params": {"definition": before}}) for k in ("enable", "disable"))
