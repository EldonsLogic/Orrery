"""OPR-004 port duty (b): a write to a stored record happens only on the record that was judged. Made-up data.

Through the real call service and authorizer where a person calls; on the port alone where it must hold by itself."""
import copy
import dataclasses
import threading
from types import SimpleNamespace

import pytest
from authz_world import World, code
from live_records import LiveRecords

from toolapi.authorize import ToolAuthorizer
from toolapi.calls import EngineRefused, ToolCallService
from toolapi.engine_port import EnginePort, NotWritten, Written
from toolapi.errors import _FORBIDDEN, refusal_text
from toolapi.transition_call import narrow_transition

JED, RIY = ("branch_jeddah",), ("hq_riyadh",)
MOVE, EDIT = "sales_order.transition", "sales_quote.update"


@pytest.fixture
def w(bp, tmp_path):
    world = World(bp, tmp_path)
    world.live = live = LiveRecords()
    world.port = EnginePort(live, world.plans.__getitem__)
    world.authorizer = ToolAuthorizer(access=world.access, plans=world.plans.__getitem__, records=live)
    world.service = ToolCallService(world.tools, store=world.store, engine=world.port, authorizer=world.authorizer,
                                    audit=world.audit, clock=world.clock)
    for pid, role in (("rep", "sales_rep"), ("rep2", "sales_rep"), ("boss", "owner"), ("branch", "branch_sales_manager")):
        world.member(pid, role)
    for entity in ("sales_order", "sales_quote"):
        live.put(entity, "R-1", owner="rep", places=JED, version=3)
    return world


def move(rid="R-1", version=3, tid="cancel_draft"):
    return {"id": rid, "transition_id": tid, "expected_version": version}


def edit(rid="R-1", version=3, **more):
    return {"id": rid, "expected_version": version, "valid_until": "2030-01-15", **more}


def untouched(w, before, entity="sales_order"):
    return w.live.written == [] and w.live.now(entity, "R-1") == before


def alone(w, name, args, role="sales_rep", **scope):
    """The tool as the call service hands it to the port, for one role."""
    tool = copy.deepcopy(narrow_transition(w.tool(name), args)[0])
    tool["requires"]["roles"] = [role]
    tool["requires"]["scopes_by_role"] = {role: scope or tool["requires"]["scopes_by_role"][role]}
    return tool


# ---- the state the move starts from ---------------------------------------------------------------------------------
def test_cancel_draft_cancels_a_draft(w):
    r = w.call("rep", MOVE, move())
    assert (code(r), r["result"]["state"], r["result"]["version"]) == ("ok", "cancelled", 4)
    order, = w.live.written
    assert (order.tenant_id, order.member_id, order.action, order.transition_id) == ("t-a", "rep", "transition", "cancel_draft")
    assert (order.expect.version, order.expect.state, order.to_state) == (3, "draft", "cancelled")


@pytest.mark.parametrize("state", ["approved", "pending_approval", "delivered", "cancelled", "Draft", "", None])
def test_cancel_draft_cannot_act_on_an_approved_record(w, state):
    """Nor on one in any other state than the one it starts from, with the right version and by its owner."""
    w.live.put("sales_order", "R-1", owner="rep", places=JED, version=3, state=state)
    before = w.live.now("sales_order", "R-1")
    r = w.call("rep", MOVE, move())
    assert (code(r), r["error"]["retryable"], r["error"]["details"]) == ("guard_failed", False, {})
    assert untouched(w, before) and w.live.orders == [] and w.audit.records[-1]["denied_by"] == "state"


def test_a_record_approved_between_the_look_and_the_write_stays_approved(w):
    w.live.before_write = lambda: w.live.change("sales_order", "R-1", state="approved")
    assert code(w.call("rep", MOVE, move())) == "conflict"
    assert w.live.written == [] and w.live.now("sales_order", "R-1")[0].state == "approved"


# ---- the state an edit is allowed in ------------------------------------------------------------------------------------
def plan(w, **changes):
    w.plans["t-a"] = dataclasses.replace(w.plans["t-a"], **changes)


def flow(w, state, **changes):
    """The plan with other words about one state of a sales order; None takes a word out."""
    flows = copy.deepcopy(w.plans["t-a"].workflows)
    entry = next(s for f in flows if f["entity"] == "sales_order" for s in f["states"] if s["id"] == state)
    entry.update(changes)
    for k in [k for k, v in entry.items() if v is None]:
        del entry[k]
    plan(w, workflows=flows)


ORDER_EDIT = "sales_order.update"


def order_edit(version=3, **more):
    return {"id": "R-1", "expected_version": version, "discount_percent": "1", **more}


def test_a_draft_is_edited(w):
    assert code(w.call("rep", ORDER_EDIT, order_edit())) == "ok" and w.live.written[0].expect.state == "draft"


@pytest.mark.parametrize("state", ["pending_approval", "approved", "delivered", "invoiced", "cancelled", "nowhere", "", None])
def test_a_record_past_its_draft_is_not_edited(w, state):
    w.live.put("sales_order", "R-1", owner="rep", places=JED, version=3, state=state)
    r = w.call("rep", ORDER_EDIT, order_edit())
    assert (code(r), r["error"]["retryable"]) == ("guard_failed", False) and w.live.orders == []


def test_a_record_that_leaves_its_draft_before_the_edit_lands_stays_as_it_is(w):
    w.live.before_write = lambda: w.live.change("sales_order", "R-1", state="approved")
    assert code(w.call("rep", ORDER_EDIT, order_edit())) == "conflict" and w.live.written == []


@pytest.mark.parametrize("state,said,edited", [
    ("approved", {"locksEditing": False}, True), ("approved", {"locksEditing": None}, False), ("approved", {"locksEditing": 0}, False),
    ("draft", {"locksEditing": True}, False), ("draft", {"locksEditing": "no"}, False), ("draft", {"locksEditing": False}, True),
    ("draft", {"kind": "normal"}, False)])
def test_the_plan_says_which_states_allow_an_edit(w, state, said, edited):
    """Where it does not say so, only the state a record starts in does."""
    flow(w, state, **said)
    w.live.put("sales_order", "R-1", owner="rep", places=JED, version=3, state=state)
    assert code(w.call("rep", ORDER_EDIT, order_edit())) == ("ok" if edited else "guard_failed")


def test_a_state_that_allows_an_edit_does_not_allow_a_delete(w):
    flow(w, "approved", locksEditing=False)
    tool = alone(w, ORDER_EDIT, order_edit(), type="own_records")
    tool["name"], tool["requires"]["permission"]["action"] = "sales_order.delete", "delete"
    for state, refused in (("approved", True), ("draft", False)):
        w.live.put("sales_order", "R-1", owner="rep", places=JED, version=3, state=state)
        if refused:
            with pytest.raises(EngineRefused) as e:
                w.port.execute("t-a", "rep", tool, {"id": "R-1", "expected_version": 3})
            assert (e.value.code, e.value.reason) == ("guard_failed", "state")
    flow(w, "draft", locksEditing=False)
    assert w.port.execute("t-a", "rep", tool, {"id": "R-1", "expected_version": 3})["deleted"] is True


def test_a_record_with_a_workflow_is_submitted_by_a_move_only(w):
    tool = alone(w, ORDER_EDIT, order_edit(), type="own_records")
    tool["requires"]["permission"]["action"] = "submit"
    with pytest.raises(EngineRefused) as e:
        w.port.execute("t-a", "rep", tool, {"id": "R-1", "expected_version": 3})
    assert e.value.reason == "state" and w.live.orders == []


def test_a_move_of_a_record_without_a_workflow_writes_nothing(w):
    tool = alone(w, MOVE, move())
    tool["entity"] = tool["requires"]["permission"]["entity"] = "sales_quote"
    with pytest.raises(EngineRefused) as e:
        w.port.execute("t-a", "rep", tool, move())
    assert e.value.code == "engine_error" and w.live.orders == []


@pytest.mark.parametrize("revision", [None, "1", True])
def test_a_tool_that_does_not_name_its_plan_revision_writes_nothing(w, revision):
    tool = alone(w, MOVE, move())
    tool["source"]["blueprint_revision"] = revision
    with pytest.raises(EngineRefused):
        w.port.execute("t-a", "rep", tool, move())
    assert w.live.orders == []


@pytest.mark.parametrize("action,state,ok", [
    ("update", "draft", True), ("update", "submitted", False), ("update", "cancelled", False), ("update", None, False),
    ("delete", "draft", True), ("delete", "submitted", False), ("submit", "draft", True), ("submit", "submitted", False),
    ("submit", None, False), ("cancel", "submitted", True), ("cancel", "draft", False), ("cancel", "cancelled", False)])
def test_a_document_without_a_workflow_has_three_states(w, action, state, ok):
    tool = alone(w, EDIT, edit(), type="own_records")
    tool["requires"]["permission"]["action"] = action
    w.live.put("sales_quote", "R-1", owner="rep", places=JED, version=3, state=state)
    args = {"id": "R-1", "expected_version": 3}
    if ok:
        assert w.port.execute("t-a", "rep", tool, args)["id"] == "R-1"
        return
    with pytest.raises(EngineRefused) as e:
        w.port.execute("t-a", "rep", tool, args)
    assert e.value.code == "guard_failed" and w.live.orders == []


@pytest.mark.parametrize("action,state,ok", [("update", None, True), ("update", "draft", False), ("submit", None, False),
                                             ("delete", None, False), ("delete", "draft", False)])
def test_a_master_record_has_no_state(w, action, state, ok):
    w.live.put("customer", "C-1", owner="rep", version=3, state=state)
    args = {"id": "C-1", "expected_version": 3}
    tool = alone(w, "customer.update", args)
    tool["requires"]["permission"]["action"] = action
    if ok:
        assert w.port.execute("t-a", "rep", tool, args)["id"] == "C-1"
        return
    with pytest.raises(EngineRefused) as e:
        w.port.execute("t-a", "rep", tool, args)
    assert e.value.code == "guard_failed" and w.live.orders == []


def _twice(rows):
    return [*rows, *copy.deepcopy(rows)]


@pytest.mark.parametrize("words", [
    lambda p: {"entities": ()}, lambda p: {"workflows": ()}, lambda p: {"entities": _twice(p.entities)},
    lambda p: {"workflows": _twice(p.workflows)}, lambda p: {"entities": [{**e, "kind": "child"} for e in p.entities]},
    lambda p: {"entities": None}])
def test_a_plan_that_does_not_say_what_the_record_is_writes_nothing(w, words):
    plan(w, **words(w.plans["t-a"]))
    for tool, args in ((MOVE, move()), (ORDER_EDIT, order_edit())):
        assert code(w.call("rep", tool, args)) == "engine_error"
    assert w.live.orders == []


# ---- the records and the plan a write leans on ---------------------------------------------------------------------------
def with_customer(w, **more):
    w.live.put("customer", "C-1", owner="rep", version=1, state=None, **more)
    return order_edit(customer="C-1")


def test_a_record_named_in_a_field_is_compared_with_the_write(w):
    assert code(w.call("rep", ORDER_EDIT, with_customer(w))) == "ok"
    assert [(f.entity, f.id, f.owner) for f in w.live.written[0].named] == [("customer", "C-1", "rep")]


def test_a_named_record_that_leaves_the_scope_before_the_write_stops_it(w):
    args = with_customer(w)
    w.live.before_write = lambda: w.live.change("customer", "C-1", facts={"owner": "rep2"})
    assert code(w.call("rep", ORDER_EDIT, args)) == "not_found" and w.live.written == []
    assert w.audit.records[-1]["denied_by"] == "linked_record"


def test_a_role_of_one_branch_names_the_records_of_that_branch(w):
    w.live.put("customer", "C-1", owner="rep2", places=JED, version=1, state=None)
    w.live.put("customer", "C-2", owner="rep2", places=RIY, version=1, state=None)
    assert code(w.call("branch", ORDER_EDIT, order_edit(customer="C-2"))) == "not_found" and w.live.orders == []
    assert code(w.call("branch", ORDER_EDIT, order_edit(customer="C-1"))) == "ok"
    w.live.before_write = lambda: w.live.change("customer", "C-1", facts={"places": RIY})
    assert code(w.call("branch", ORDER_EDIT, order_edit(version=4, customer="C-1"))) == "not_found"
    assert w.audit.records[-1]["denied_by"] == "linked_record" and len(w.live.written) == 1


def test_a_named_record_that_only_changed_its_content_does_not_stop_it(w):
    args = with_customer(w)
    w.live.before_write = lambda: w.live.change("customer", "C-1")
    assert code(w.call("rep", ORDER_EDIT, args)) == "ok"


def test_the_port_judges_named_records_by_itself(w):
    args = with_customer(w)
    tool = alone(w, ORDER_EDIT, args)
    with pytest.raises(EngineRefused) as e:  # the tool does not say in which scope a customer may be named
        w.port.execute("t-a", "rep", tool, args)
    assert e.value.code == "engine_error"
    tool["requires"]["linked_scopes"] = {"customer": {"type": "own_records"}}
    good = w.live.facts("t-a", "customer", ("C-1",))["C-1"]
    for wrong in ({}, {"C-1": None}, {"C-1": dataclasses.replace(good, owner="rep2")}, {"C-1": dataclasses.replace(good, id="C-2")},
                  {"C-1": dataclasses.replace(good, tenant_id="t-b")}, {"C-1": dataclasses.replace(good, entity="item")},
                  {"C-1": SimpleNamespace(**vars(good))}):
        w.live.facts = lambda *a, found=wrong: found
        with pytest.raises(EngineRefused) as e:
            w.port.execute("t-a", "rep", tool, args)
        assert (e.value.code, e.value.reason) == ("not_found", "linked_record") and w.live.orders == []


def test_the_tool_says_in_which_scope_a_named_record_is_read(w):
    seen, real = [], w.port.execute
    w.port.execute = lambda t, u, tool, args: seen.append(tool) or real(t, u, tool, args)
    w.live.put("item", "I-1", owner="rep2", version=1, state=None)
    w.call("rep", ORDER_EDIT, with_customer(w))
    assert seen[0]["requires"]["linked_scopes"] == {"customer": {"type": "own_records"}}
    w.member("rep", "branch_sales_manager")
    w.call("rep", MOVE, move())
    assert seen[1]["requires"]["linked_scopes"] == {}


def test_a_plan_applied_in_between_stops_the_write(w):
    w.live.before_write = lambda: setattr(w.live, "plan_revision", 2)
    assert code(w.call("rep", ORDER_EDIT, order_edit())) == "conflict" and w.live.written == []


# ---- the version the person saw ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("tool,args", [(MOVE, move), (EDIT, edit)])
@pytest.mark.parametrize("version", [1, 2, 4])
def test_another_version_than_the_one_that_was_read_writes_nothing(w, tool, args, version):
    """It comes before the state: a person with an old copy has to look again first."""
    before = w.live.now(tool.partition(".")[0], "R-1")
    r = w.call("rep", tool, args(version=version))
    assert (code(r), r["error"]["retryable"]) == ("conflict", True)
    assert untouched(w, before, tool.partition(".")[0]) and w.live.orders == []


def test_a_change_between_the_look_and_the_write_is_kept(w):
    w.live.before_write = lambda: w.live.change("sales_quote", "R-1")
    assert code(w.call("rep", EDIT, edit())) == "conflict" and w.live.written == []


def test_of_many_moves_at_one_version_one_is_written(w):
    gate, out = threading.Barrier(8), []
    w.live.before_write = gate.wait
    tool = alone(w, MOVE, move())

    def go():
        try:
            out.append(w.port.execute("t-a", "rep", tool, move())["version"])
        except EngineRefused as e:
            out.append(e.code)
    threads = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in threads]
    [t.join(10) for t in threads]
    assert sorted(map(str, out)) == ["4"] + ["conflict"] * 7 and len(w.live.written) == 1


# ---- the caller's scope -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("tool,args", [(MOVE, move), (EDIT, edit)])
def test_a_record_that_left_the_scope_before_the_write_reads_as_not_found(w, tool, args):
    entity = tool.partition(".")[0]
    w.live.before_write = lambda: w.live.change(entity, "R-1", facts={"owner": "rep2"})
    gone = w.call("rep", tool, args())
    missing = w.call("rep", tool, args("NOPE"))
    assert code(gone) == "not_found" and gone["error"] == missing["error"] and w.live.written == []


def test_a_change_of_owner_that_keeps_the_version_writes_nothing(w):
    """The store compares where the record sits too: a store that forgets the new version is still held."""
    w.live.before_write = lambda: w.live.change("sales_order", "R-1", facts={"owner": "rep2"}, version=3)
    assert code(w.call("rep", MOVE, move())) == "not_found" and w.live.written == []


@pytest.mark.parametrize("role,user,record", [
    ("sales_rep", "rep", {"owner": "rep2"}), ("sales_rep", "rep", {"owner": ""}),
    ("branch_sales_manager", "branch", {"places": RIY}), ("branch_sales_manager", "branch", {"places": ()}),
    ("branch_sales_manager", "branch", {"places": ("nowhere",)}), ("branch_sales_manager", "branch", {"places": JED + RIY})])
def test_the_port_holds_the_scope_by_itself(w, role, user, record):
    w.live.put("sales_order", "R-1", version=3, **record)
    with pytest.raises(EngineRefused) as e:
        w.port.execute("t-a", user, alone(w, MOVE, move(), role), move())
    assert e.value.code == "not_found" and w.live.orders == []


def test_a_wider_scope_that_holds_the_move_writes(w):
    assert code(w.call("branch", MOVE, move())) == "ok" and w.live.written[0].member_id == "branch"


def test_every_scope_on_the_tool_has_to_hold(w):
    tool = alone(w, MOVE, move())
    tool["requires"]["scopes_by_role"]["accountant"] = {"type": "company"}
    w.live.put("sales_order", "R-1", owner="rep2", places=JED, version=3)
    with pytest.raises(EngineRefused):
        w.port.execute("t-a", "rep", tool, move())
    assert w.live.orders == []


def test_out_of_scope_comes_before_version_and_state(w):
    """Version and state are said only of a record the person may see."""
    w.live.put("sales_order", "R-1", owner="rep2", places=JED, version=9, state="approved")
    with pytest.raises(EngineRefused) as e:
        w.port.execute("t-a", "rep", alone(w, MOVE, move()), move())
    assert e.value.code == "not_found"


# ---- what the port cannot read, it does not write -------------------------------------------------------------------------
def _no_move(t):
    t["transitions"] = []


def _two_moves(t):
    t["transitions"] = t["transitions"] * 2


def _other_move(t):
    t["transitions"][0]["id"] = "deliver"


def _no_from(t):
    del t["transitions"][0]["from"]


def _no_to(t):
    t["transitions"][0]["to"] = None


def _not_a_move(t):
    del t["transitions"]


def _no_scopes(t):
    t["requires"]["scopes_by_role"] = {}


def _odd_scope(t):
    t["requires"]["scopes_by_role"] = {"sales_rep": {"type": "company", "but": "x"}}


def _read(t):
    t["kind"] = "read"


def _other_action(t):
    t["requires"]["permission"]["action"] = "export"


def _move_as_an_edit(t):
    t["requires"]["permission"]["action"] = "update"


def _edit_as_a_move(t):
    del t["transitions"]
    t["requires"]["permission"]["action"] = "approve"


def _other_entity(t):
    t["requires"]["permission"]["entity"] = "customer"


@pytest.mark.parametrize("spoil", [_no_move, _two_moves, _other_move, _no_from, _no_to, _not_a_move, _no_scopes, _odd_scope,
                                   _read, _other_action, _move_as_an_edit, _edit_as_a_move, _other_entity])
def test_a_tool_the_port_cannot_read_writes_nothing(w, spoil):
    tool = alone(w, MOVE, move())
    spoil(tool)
    with pytest.raises(EngineRefused) as e:
        w.port.execute("t-a", "rep", tool, move())
    assert e.value.code == "engine_error" and w.live.orders == []


@pytest.mark.parametrize("args", [{"expected_version": None}, {"expected_version": True}, {"expected_version": "3"},
                                  {"expected_version": 3.0}, {"id": ""}, {"id": 7}, {"id": None}])
def test_arguments_the_port_cannot_read_write_nothing(w, args):
    with pytest.raises(EngineRefused) as e:
        w.port.execute("t-a", "rep", alone(w, MOVE, move()), {**move(), **args})
    assert e.value.code == "engine_error" and w.live.orders == []


@pytest.mark.parametrize("tenant,user", [("t-a", ""), ("t-a", None), ("", "boss"), (None, "boss")])
def test_nobody_and_no_company_write_nothing(w, tenant, user):
    w.plans[tenant] = dataclasses.replace(w.plans["t-a"], tenant_id=tenant)
    w.live.put("sales_order", "R-1", tenant=tenant, version=3)
    with pytest.raises(EngineRefused) as e:
        w.port.execute(tenant, user, alone(w, MOVE, move(), type="company"), move())
    assert e.value.code == "engine_error" and w.live.orders == []


def test_a_move_from_no_state_is_not_a_move_from_a_record_without_one(w):
    w.live.put("sales_order", "R-1", owner="rep", places=JED, version=3, state=None)
    tool = alone(w, MOVE, move())
    tool["transitions"][0]["from"] = None
    with pytest.raises(EngineRefused):
        w.port.execute("t-a", "rep", tool, move())
    assert w.live.orders == []


def _fails():
    raise OSError("down")


def _refuses():
    raise EngineRefused()


def test_a_look_that_fails_or_answers_something_else_writes_nothing(w):
    good = w.live.now("sales_order", "R-1")[0]
    other = [dataclasses.replace(good, facts=dataclasses.replace(good.facts, **x))
             for x in ({"tenant_id": "t-b"}, {"entity": "customer"}, {"id": "R-2"})]
    for look in (_fails, lambda: {"version": 3}, lambda: good.facts, lambda: dataclasses.replace(good, version=True),
                 lambda: dataclasses.replace(good, version="3"), *[lambda o=o: o for o in other]):
        w.live.look = look
        with pytest.raises(EngineRefused) as e:
            w.port.execute("t-a", "rep", alone(w, MOVE, move()), move())
        assert e.value.code == "engine_error"
    assert w.live.orders == []


@pytest.mark.parametrize("plan", [None, "x", "other", "alike", OSError])
def test_no_plan_or_another_companys_writes_nothing(w, plan):
    def plans(tenant):
        if plan is OSError:
            raise OSError("down")
        if plan == "alike":
            return SimpleNamespace(**vars(w.plans["t-a"]))
        return dataclasses.replace(w.plans["t-a"], tenant_id="t-b") if plan == "other" else plan
    with pytest.raises(EngineRefused) as e:
        EnginePort(w.live, plans).execute("t-a", "rep", alone(w, MOVE, move()), move())
    assert e.value.code == "engine_error" and w.live.orders == []


@pytest.mark.parametrize("name,args", [("customer.get", {"id": "R-1"}), ("sales_quote.list", {}), ("sales_quote.create", {})])
def test_what_is_not_built_is_refused(w, name, args):
    with pytest.raises(EngineRefused) as e:
        w.port.execute("t-a", "rep", copy.deepcopy(w.tool(name)), args)
    assert e.value.code == "engine_error" and w.live.orders == []


# ---- after the store was asked ----------------------------------------------------------------------------------------------
def test_the_stores_own_no_is_a_plain_failure(w):
    w.live.answer = NotWritten("refused")
    r = w.call("rep", MOVE, move())
    assert code(r) == "engine_error" and "outcome" not in r["error"]["details"] and w.live.written == []


class _AlmostNo(NotWritten):
    """Not the store's own word: whoever adds to it may mean something else."""


@pytest.mark.parametrize("answer", [
    _fails, _refuses, lambda: _AlmostNo("refused"), lambda: _AlmostNo("changed"), lambda: None, lambda: {"id": "R-1", "version": 4, "state": "cancelled"}, lambda: Written(None),
    lambda: Written({"id": "R-2", "version": 4, "state": "cancelled"}), lambda: Written({"id": "R-1", "version": 3, "state": "cancelled"}),
    lambda: Written({"id": "R-1", "version": True, "state": "cancelled"}), lambda: Written({"id": "R-1", "state": "cancelled"}),
    lambda: Written({"id": "R-1", "version": 4, "state": "approved"}), lambda: Written({"id": "R-1", "version": 4})])
def test_an_answer_that_does_not_prove_the_write_is_an_unknown_outcome(w, answer):
    w.live.answer = answer
    key = w.key()
    r = w.call("rep", MOVE, move(), idempotency_key=key)
    assert (code(r), r["error"]["details"].get("outcome"), r["error"]["retryable"]) == ("engine_error", "unknown", False)
    again = w.call("rep", MOVE, move(), idempotency_key=key)
    assert again["error"]["details"]["outcome"] == "unknown" and len(w.live.orders) == 1  # never sent twice


@pytest.mark.parametrize("answer", [
    Written({"id": "R-2", "version": 4, "state": "cancelled"}), Written({"id": "R-1", "version": 4.0, "state": "cancelled"}),
    SimpleNamespace(record={"id": "R-1", "version": 4, "state": "cancelled"})])
def test_the_port_itself_does_not_pass_such_an_answer_on(w, answer):
    w.live.answer = answer
    with pytest.raises(Exception) as e:
        w.port.execute("t-a", "rep", alone(w, MOVE, move()), move())
    assert not isinstance(e.value, EngineRefused)


def test_a_look_that_fails_after_a_refused_write_tells_nothing_of_the_record(w):
    def then():
        w.live.change("sales_order", "R-1", state="approved")
        w.live.look = _fails
    w.live.before_write = then
    r = w.call("rep", MOVE, move())
    assert code(r) == "engine_error" and "outcome" not in r["error"]["details"] and w.live.written == []


def test_a_refusal_is_final_for_its_key(w):
    key = w.key()
    first = w.call("rep", EDIT, edit(version=2), idempotency_key=key)
    w.live.put("sales_quote", "R-1", owner="rep", places=JED, version=2)
    again = w.call("rep", EDIT, edit(version=2), idempotency_key=key)
    assert code(first) == code(again) == "conflict" and again["replayed"] and w.live.written == []


# ---- the other writes to a stored record ---------------------------------------------------------------------------------------
def test_an_edit_sends_only_what_the_person_changed(w):
    r = w.call("rep", EDIT, edit())
    order, = w.live.written
    assert code(r) == "ok" and (order.action, order.values, order.note) == ("update", {"valid_until": "2030-01-15"}, None)
    assert (order.transition_id, order.to_state, order.expect.version) == (None, None, 3)


@pytest.mark.parametrize("verb", ["submit", "cancel", "delete"])
def test_verbs_without_a_workflow_are_held_the_same_way(w, verb):
    w.live.put("sales_quote", "R-1", owner="rep", places=JED, version=3, state="submitted" if verb == "cancel" else "draft")
    tool = alone(w, EDIT, edit(), type="own_records")
    tool["name"], tool["requires"]["permission"]["action"] = f"sales_quote.{verb}", verb
    tool["input_schema"]["properties"]["reason"] = {"type": "string"}
    args = {"id": "R-1", "expected_version": 3, **({} if verb == "delete" else {"reason": "made up"})}
    with pytest.raises(EngineRefused):
        w.port.execute("t-a", "rep", tool, {**args, "expected_version": 2})
    with pytest.raises(EngineRefused):
        w.port.execute("t-a", "rep2", tool, args)
    assert w.live.orders == []
    assert w.port.execute("t-a", "rep", tool, args)["id"] == "R-1"
    assert (w.live.written[0].action, w.live.written[0].values) == (verb, {})
    assert w.live.written[0].note == (None if verb == "delete" else "made up")


def test_an_edit_carries_no_note(w):
    tool = alone(w, EDIT, edit())
    tool["input_schema"]["properties"]["reason"] = {"type": "string"}  # a field of that name, as a credit note has
    w.port.execute("t-a", "rep", tool, edit(reason="made up"))
    assert (w.live.written[0].note, w.live.written[0].values["reason"]) == (None, "made up")


def test_a_record_that_is_gone_at_the_ports_own_look_reads_like_one_outside_the_scope(w):
    seen = []
    for who, rid in (("rep", "NOPE"), ("rep2", "R-1")):
        with pytest.raises(EngineRefused) as e:
            w.port.execute("t-a", who, alone(w, MOVE, move()), move(rid))
        seen.append((e.value.code, e.value.reason))
    assert seen == [("not_found", "record")] * 2 and w.live.orders == []


def test_a_delete_that_does_not_say_deleted_is_an_unknown_outcome(w):
    tool = alone(w, EDIT, edit(), type="own_records")
    tool["name"], tool["requires"]["permission"]["action"] = "sales_quote.delete", "delete"
    w.live.answer = Written({"id": "R-1"})
    with pytest.raises(Exception) as e:
        w.port.execute("t-a", "rep", tool, {"id": "R-1", "expected_version": 3})
    assert not isinstance(e.value, EngineRefused)


# ---- what is said and kept ---------------------------------------------------------------------------------------------------------
def test_the_audit_record_says_why_and_the_person_does_not_hear_it(w):
    w.live.before_write = lambda: w.live.change("sales_order", "R-1", facts={"owner": "rep2"})
    r = w.call("rep", MOVE, move())
    rec = w.audit.records[-1]
    assert (rec["error_code"], rec["denied_by"], rec["role_ids"]) == ("not_found", "record", ["sales_rep"])
    assert r["error"]["details"] == {}
    w.call("rep", EDIT, edit(version=2))
    assert (w.audit.records[-1]["error_code"], w.audit.records[-1]["denied_by"]) == ("conflict", "version")
    w.live.before_write = lambda: w.live.change("sales_quote", "R-1")
    w.call("rep", EDIT, edit())
    assert (w.audit.records[-1]["error_code"], w.audit.records[-1]["denied_by"]) == ("conflict", "changed")
    w.live.before_write, w.live.answer = None, NotWritten("refused")
    w.call("rep", EDIT, edit(version=4))
    assert (w.audit.records[-1]["error_code"], w.audit.records[-1]["denied_by"]) == ("engine_error", "refused")


def test_a_refusal_with_an_unknown_code_is_a_plain_failure():
    assert EngineRefused("anything", "ok").code == EngineRefused().code == "engine_error"
    assert EngineRefused("text of the store").reason == "refused" and EngineRefused("state").reason == "state"


def test_a_changed_record_and_a_wrong_state_have_sentences_of_their_own():
    changed, state = ([refusal_text(c, x) for x in ("en", "ar")] for c in ("conflict", "guard_failed"))
    assert "changed" in changed[0] and "تغيّر" in changed[1] and "changed" not in state[0] and "تغيّر" not in state[1]
    assert len({*changed, *state, refusal_text("permission_denied"), refusal_text("permission_denied", "ar")}) == 6
    assert not any(_FORBIDDEN.search(t) for t in changed + state)
