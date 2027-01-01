"""OPR-004 port duty (b), continued: the plan copy the port judges with, the proof in the store's answer, the order of the
named records, and what a refusal tells the person and the caller. Made-up data."""
import copy
import dataclasses

import pytest
from authz_world import code
from live_records import LiveRecords
from test_engine_port import EDIT, JED, MOVE, ORDER_EDIT, alone, edit, move, order_edit, w, with_customer  # noqa: F401

from toolapi.authorize import AppliedPlan, ToolAuthorizer
from toolapi.calls import EngineRefused, ToolCallService
from toolapi.engine_port import EnginePort, Written
from toolapi.errors import _FORBIDDEN, refusal_text


# ---- one revision of the plan ---------------------------------------------------------------------------------------------
def at_revision(plan: AppliedPlan, revision) -> AppliedPlan:
    """The same plan published as another revision, with approved orders open for an edit."""
    tools, flows = copy.deepcopy(plan.tools), copy.deepcopy(plan.workflows)
    for t in tools:
        t["source"]["blueprint_revision"] = revision
    for state in (s for f in flows if f["entity"] == "sales_order" for s in f["states"] if s["id"] == "approved"):
        state["locksEditing"] = False
    return dataclasses.replace(plan, tools=tools, workflows=flows)


def serve(w, tools=None, plans=None):
    """The service as a host builds it: `tools` and the authorizer's plan, and the plan copy that the port gets."""
    w.port = EnginePort(w.live, plans or w.plans.__getitem__)
    w.authorizer = ToolAuthorizer(access=w.access, plans=w.plans.__getitem__, records=w.live)
    w.service = ToolCallService(tools or w.tools, store=w.store, engine=w.port, authorizer=w.authorizer, audit=w.audit, clock=w.clock)


@pytest.mark.parametrize("state", ["approved", "draft"])
def test_the_port_judges_with_the_revision_of_the_tool_only(w, state):
    """The authorizer asked at revision 1; the copy the port gets is revision 2, which opens approved orders."""
    w.live.put("sales_order", "R-1", owner="rep", places=JED, version=3, state=state)
    newer = at_revision(w.plans["t-a"], 2)
    serve(w, plans=lambda tenant: newer)
    r = w.call("rep", ORDER_EDIT, order_edit())
    assert code(r) == "conflict" and w.live.orders == [] and w.audit.records[-1]["denied_by"] == "plan"


def test_an_older_copy_of_the_plan_is_refused_too(w):
    """An approved order that revision 2 locks and the older copy, revision 1, leaves open."""
    w.live.put("sales_order", "R-1", owner="rep", places=JED, version=3, state="approved")
    older = at_revision(w.plans["t-a"], 1)
    tool = alone(w, ORDER_EDIT, order_edit())
    tool["source"]["blueprint_revision"] = 2
    with pytest.raises(EngineRefused) as e:
        EnginePort(w.live, lambda tenant: older).execute("t-a", "rep", tool, order_edit())
    assert (e.value.code, e.value.reason) == ("conflict", "plan") and w.live.orders == []


def test_another_revision_tells_nothing_of_the_record(w):
    newer, told = at_revision(w.plans["t-a"], 2), []
    for who, rid in (("rep", "R-1"), ("rep2", "R-1"), ("rep", "NOPE")):
        with pytest.raises(EngineRefused) as e:
            EnginePort(w.live, lambda tenant: newer).execute("t-a", who, alone(w, MOVE, move()), move(rid))
        told.append((e.value.code, e.value.reason))
    assert told == [("conflict", "plan")] * 3


@pytest.mark.parametrize("spoil", [
    lambda p: dataclasses.replace(p, tools=[]), lambda p: dataclasses.replace(p, tools=p.tools + at_revision(p, 2).tools),
    lambda p: dataclasses.replace(p, tools=[{k: v for k, v in t.items() if k != "source"} for t in p.tools])])
def test_a_plan_copy_that_does_not_say_its_one_revision_writes_nothing(w, spoil):
    plan = spoil(w.plans["t-a"])
    with pytest.raises(EngineRefused) as e:
        EnginePort(w.live, lambda tenant: plan).execute("t-a", "rep", alone(w, MOVE, move()), move())
    assert (e.value.code, e.value.reason) == ("engine_error", "unreadable") and w.live.orders == []


def test_a_plan_applied_during_the_write_is_told_as_the_plan(w):
    """The second look, after the store said no, leans on the same revision as the first."""
    real = w.plans["t-a"]

    def applied():
        w.plans["t-a"], w.live.plan_revision = at_revision(real, 2), 2
    w.live.before_write = applied
    assert code(w.call("rep", ORDER_EDIT, order_edit())) == "conflict"
    assert w.audit.records[-1]["denied_by"] == "plan" and w.live.written == []


# ---- the answer shows the state ---------------------------------------------------------------------------------------------
def verb(w, action, **scope):
    tool = alone(w, EDIT, edit(), **(scope or {"type": "own_records"}))
    tool["requires"]["permission"]["action"] = action
    return tool


@pytest.mark.parametrize("action,before,after", [
    ("submit", "draft", "submitted"), ("cancel", "submitted", "cancelled"), ("update", "draft", "draft")])
def test_a_write_leaves_the_record_in_the_state_it_says(w, action, before, after):
    w.live.put("sales_quote", "R-1", owner="rep", places=JED, version=3, state=before)
    answer = w.port.execute("t-a", "rep", verb(w, action), {"id": "R-1", "expected_version": 3})
    assert (answer["state"], w.live.now("sales_quote", "R-1")[0].state, answer["version"]) == (after, after, 4)


@pytest.mark.parametrize("action,before,shown", [
    ("submit", "draft", "draft"), ("submit", "draft", "cancelled"), ("submit", "draft", None),
    ("cancel", "submitted", "submitted"), ("cancel", "submitted", "draft"), ("cancel", "submitted", None),
    ("update", "draft", "submitted"), ("update", "draft", "cancelled"), ("update", "draft", None)])
def test_an_answer_in_another_state_does_not_prove_the_write(w, action, before, shown):
    w.live.put("sales_quote", "R-1", owner="rep", places=JED, version=3, state=before)
    for record in ({"id": "R-1", "version": 4, "state": shown}, *([{"id": "R-1", "version": 4}] if shown is None else [])):
        w.live.answer = Written(record)
        with pytest.raises(Exception) as e:
            w.port.execute("t-a", "rep", verb(w, action), {"id": "R-1", "expected_version": 3})
        assert not isinstance(e.value, EngineRefused) and len(w.live.orders) > 0


def test_an_edit_that_shows_another_state_stays_unknown_for_its_key(w):
    w.live.answer, key = Written({"id": "R-1", "version": 4, "state": "approved"}), w.key()
    for _ in range(2):
        r = w.call("rep", ORDER_EDIT, order_edit(), idempotency_key=key)
        assert (code(r), r["error"]["details"]["outcome"]) == ("engine_error", "unknown")
    assert len(w.live.orders) == 1


def test_a_master_record_shows_no_state(w):
    w.live.put("customer", "C-1", owner="rep", version=3, state=None)
    args = {"id": "C-1", "expected_version": 3}
    w.live.answer = Written({"id": "C-1", "version": 4, "state": "draft"})
    with pytest.raises(Exception) as e:
        w.port.execute("t-a", "rep", alone(w, "customer.update", args), args)
    assert not isinstance(e.value, EngineRefused)
    w.live.answer = Written({"id": "C-1", "version": 4})
    assert w.port.execute("t-a", "rep", alone(w, "customer.update", args), args)["version"] == 4


# ---- the order of the named records --------------------------------------------------------------------------------------------
def test_named_records_reach_the_store_in_one_order_whatever_the_call_says(w):
    """The store locks them in this order, so two calls that name the same records do not wait for each other in a ring."""
    items = [f"I-{n}" for n in range(12)]
    for i in items:
        w.live.put("item", i, state=None)
    w.live.put("customer", "C-1", owner="rep", state=None)
    w.live.put("price_list", "P-1", state=None)
    company, seen = {"type": "company"}, []
    for turn in (items, items[::-1], items[5:] + items[:5]):
        args = {"lines": [{"item": i} for i in turn], "price_list": "P-1", "customer": "C-1", "id": "R-1",
                "expected_version": w.live.now("sales_order", "R-1")[0].version}
        tool = alone(w, ORDER_EDIT, args)
        tool["requires"]["linked_scopes"] = {"customer": company, "item": company, "price_list": company}
        w.port.execute("t-a", "rep", tool, args)
        seen.append([(f.entity, f.id) for f in w.live.written[-1].named])
    assert seen == [[("customer", "C-1"), *sorted(("item", i) for i in items), ("price_list", "P-1")]] * 3


# ---- what a refusal says, and what the same and a new key then do -----------------------------------------------------------------
def _old_version(w):
    return order_edit(version=2)


def _changed_in_between(w):
    w.live.before_write = lambda: w.live.change("sales_order", "R-1")
    return order_edit()


def _named_record_moved(w):
    args = with_customer(w)
    w.live.before_write = lambda: w.live.change("customer", "C-1", facts={"places": JED})
    return args


def _other_plan(w):
    newer = at_revision(w.plans["t-a"], 2)
    serve(w, plans=lambda tenant: newer)
    return order_edit()


@pytest.mark.parametrize("cause", [_old_version, _changed_in_between, _named_record_moved, _other_plan])
def test_after_a_conflict_a_fresh_look_and_a_new_key_work_and_the_old_key_does_not(w, cause):
    """That is what `retryable` says for a conflict: the person can do it, with a new call."""
    args, key = cause(w), w.key()
    first = w.call("rep", ORDER_EDIT, args, idempotency_key=key)
    assert (code(first), first["error"]["retryable"], first["error"]["details"]) == ("conflict", True, {})
    w.live.before_write = None
    serve(w)
    again = w.call("rep", ORDER_EDIT, args, idempotency_key=key)
    assert (again["error"], again["replayed"]) == (first["error"], True) and w.live.written == []
    now = w.live.now("sales_order", "R-1")[0].version
    assert code(w.call("rep", ORDER_EDIT, {**args, "expected_version": now})) == "ok" and len(w.live.written) == 1


def test_a_state_that_does_not_allow_it_is_not_worth_a_new_key(w):
    w.live.put("sales_order", "R-1", owner="rep", places=JED, version=3, state="approved")
    for _ in range(2):
        r = w.call("rep", ORDER_EDIT, order_edit())
        assert (code(r), r["error"]["retryable"]) == ("guard_failed", False)


def test_the_sentence_for_a_conflict_fits_every_cause():
    """The record itself, a record it names, or the plan: the sentence blames none of them alone."""
    en, ar = (refusal_text("conflict", x) for x in ("en", "ar"))
    assert "or something it depends on" in en and "أو شيء يعتمد عليه" in ar
    assert "new request" in en and "طلباً جديداً" in ar
    en, ar = (refusal_text("not_found", x) for x in ("en", "ar"))
    assert "or a record named in it" in en and "أو على سجل مذكور فيه" in ar


NOTHING = {"en": "nothing was saved", "ar": "لم يُحفظ أي شيء"}


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_nothing_saved_and_outcome_unknown_read_differently(w, locale):
    w.live.answer = None
    w.live.before_write = lambda: w.live.change("sales_order", "R-1", state="approved") or setattr(w.live, "look", lambda: 1 / 0)
    plain = w.call("rep", MOVE, move())["error"]
    w.live = LiveRecords()
    w.live.put("sales_order", "R-1", owner="rep", places=JED, version=3)
    w.live.answer = lambda: 1 / 0
    serve(w)
    lost = w.call("rep", MOVE, move())["error"]
    assert plain["code"] == lost["code"] == "engine_error"
    said, unsure = (refusal_text(e["code"], locale, e["details"]) for e in (plain, lost))
    assert NOTHING[locale] in said and NOTHING[locale] not in unsure
    assert not any(no in t for t in (said, unsure) for no in ("access", "صلاحية")) and not _FORBIDDEN.search(said + unsure)


@pytest.mark.parametrize("details", [None, {"outcome": "unknown"}, {"reason": "in_progress"}, {"reason": "upstream_timeout_unknown"}])
def test_nothing_was_saved_is_said_only_when_it_is_known(details):
    for locale, words in NOTHING.items():
        assert words not in refusal_text("engine_error", locale, details) and words in refusal_text("engine_error", locale, {})
