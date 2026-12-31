"""OPR-004 port duty (b): a write to a stored record happens only on the record that was judged. Made-up data.

Through the real call service and authorizer where a person calls; on the port alone where it must hold by itself."""
import copy
import dataclasses
import threading
from types import SimpleNamespace

import pytest
from authz_world import World, code
from live_records import LiveRecords

from toolapi.authorize import AppliedPlan, ToolAuthorizer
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
    assert code(w.call("rep", MOVE, move())) in ("conflict", "engine_error")
    assert untouched(w, before) and w.live.orders == []


def test_a_record_approved_between_the_look_and_the_write_stays_approved(w):
    w.live.before_write = lambda: w.live.change("sales_order", "R-1", state="approved")
    assert code(w.call("rep", MOVE, move())) == "conflict"
    assert w.live.written == [] and w.live.now("sales_order", "R-1")[0].state == "approved"


# ---- the version the person saw ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("tool,args", [(MOVE, move), (EDIT, edit)])
@pytest.mark.parametrize("version", [1, 2, 4])
def test_another_version_than_the_one_that_was_read_writes_nothing(w, tool, args, version):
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


@pytest.mark.parametrize("plan", [None, "x", "other", OSError])
def test_no_plan_or_another_companys_writes_nothing(w, plan):
    def plans(tenant):
        if plan is OSError:
            raise OSError("down")
        return AppliedPlan("t-b", [], []) if plan == "other" else plan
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


@pytest.mark.parametrize("answer", [
    _fails, _refuses, lambda: None, lambda: {"id": "R-1", "version": 4, "state": "cancelled"}, lambda: Written(None),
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
    tool = alone(w, EDIT, edit(), type="own_records")
    tool["name"], tool["requires"]["permission"]["action"] = f"sales_quote.{verb}", verb
    args = {"id": "R-1", "expected_version": 3, **({} if verb == "delete" else {"reason": "made up"})}
    with pytest.raises(EngineRefused):
        w.port.execute("t-a", "rep", tool, {**args, "expected_version": 2})
    with pytest.raises(EngineRefused):
        w.port.execute("t-a", "rep2", tool, args)
    assert w.live.orders == []
    assert w.port.execute("t-a", "rep", tool, args)["id"] == "R-1"
    assert (w.live.written[0].action, w.live.written[0].values) == (verb, {})
    assert w.live.written[0].note == (None if verb == "delete" else "made up")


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
    assert (w.audit.records[-1]["error_code"], w.audit.records[-1]["denied_by"]) == ("conflict", None)


def test_a_refusal_with_an_unknown_code_is_a_plain_failure():
    assert EngineRefused("anything", "ok").code == EngineRefused().code == "engine_error"


def test_the_sentence_for_a_changed_record_in_both_languages():
    en, ar = (refusal_text("conflict", x) for x in ("en", "ar"))
    assert "changed" in en and "تغيّر" in ar and refusal_text("permission_denied") != en
    assert not _FORBIDDEN.search(en) and not _FORBIDDEN.search(ar)
