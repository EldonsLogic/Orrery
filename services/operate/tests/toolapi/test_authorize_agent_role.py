"""OPR-004 port duty (d): an agent works with the one role it was given, while its person still has it. Made-up data.

Every question goes to the real authorizer; the person's roles change between two calls, as they would while a run goes on."""
import dataclasses

import pytest
from authz_world import World, code
from test_authorize_agents import switch

from toolapi.authorize import AppliedPlan, Denied, ToolAuthorizer
from toolapi.controlplane import AgentTask, ControlPlaneAccess

AGENT = dict(agent_class=True, agent_id="agent-1")
TASK = AgentTask("t-a", "agent-1", "rep", "sales_rep")


@pytest.fixture
def w(bp, tmp_path):
    return world(bp, tmp_path)


def world(bp, tmp_path):
    out = World(bp, tmp_path, kill_switch=switch(), agent_may=lambda *a: True, agent_task=lambda *a: out.task(*a))
    out.asked = []
    out.task = lambda *a: out.asked.append(a) or TASK
    out.member("rep", "sales_rep")
    for entity in ("customer", "sales_order", "sales_quote", "sales_invoice"):
        out.data.put(entity, "MINE", owner="rep", places=("branch_jeddah",))
        out.data.put(entity, "HERS", owner="rep2", places=("branch_jeddah",))
    return out


def read(w, tool="customer.get", rid="MINE", **kw):
    return code(w.call("rep", tool, {"id": rid}, **{**AGENT, **kw}))


def last(w):
    rec = w.audit.records[-1]
    return rec["denied_by"], rec["role_ids"]


# ---- the person still has the role -------------------------------------------------------------------------------------
def test_an_agent_reads_with_the_role_it_was_given(w):
    assert read(w) == "ok" and set(w.asked) == {("t-a", "agent-1")}
    requires = w.data.tools[-1]["requires"]
    assert (requires["roles"], requires["scopes_by_role"]) == (["sales_rep"], {"sales_rep": {"type": "own_records"}})
    assert read(w, rid="HERS") == "not_found"


@pytest.mark.parametrize("left", [(), ("owner",), ("accountant", "general_manager")])
def test_a_role_lost_between_two_calls_of_a_run_stops_the_second(w, left):
    assert read(w) == "ok"
    before = len(w.data.calls)
    w.resolver.roles[("t-a", "rep")] = left
    assert read(w) == "permission_denied" and len(w.data.calls) == before
    assert last(w) == ("agent_role_lost", sorted(left))  # the audit names what the person has now
    w.resolver.roles[("t-a", "rep")] = ("sales_rep",)
    assert read(w) == "ok"


def test_a_role_lost_while_a_read_runs_shows_nothing(w):
    w.data.during = lambda: w.resolver.roles.update({("t-a", "rep"): ("owner",)})
    assert read(w) == "permission_denied" and last(w)[0] == "agent_role_lost"


def test_a_person_who_left_the_company_takes_the_agent_along(w):
    assert read(w) == "ok"
    before = len(w.data.calls)
    w.repo.remove_membership_recording_version("rep", "t-a")  # the role store still names the role
    assert w.repo.get_membership("rep", "t-a") is None and w.resolver.roles[("t-a", "rep")] == ("sales_rep",)
    assert read(w) == "unauthenticated" and last(w)[0] == "caller" and len(w.data.calls) == before


# ---- no more than that role ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("wider", ["owner", "accountant", "general_manager"])
def test_what_only_another_role_of_the_person_gives_stays_closed_to_the_agent(w, wider):
    w.member("rep", "sales_rep", wider)
    assert code(w.call("rep", "payment.list", {})) == "ok"  # the person may
    before = len(w.data.calls)
    assert code(w.call("rep", "payment.list", {}, **AGENT)) == "permission_denied"
    assert last(w) == ("role", sorted(["sales_rep", wider])) and len(w.data.calls) == before


def test_a_role_written_into_the_call_changes_nothing(w):
    assert code(w.call("rep", "payment.list", {}, role_ids=("owner",), **AGENT)) == "permission_denied"
    assert w.audit.records[-1]["claimed_role_ids"] == ["owner"]
    assert read(w, role_ids=()) == read(w, role_ids=("owner",)) == "ok"


def test_the_tool_that_reaches_the_engine_carries_that_role_alone(w):
    w.task = lambda *a: dataclasses.replace(TASK, role="accountant")
    w.member("rep", "accountant", "owner")  # both see the whole company
    assert read(w, rid="HERS") == "ok"
    requires = w.data.tools[-1]["requires"]
    assert (requires["roles"], list(requires["scopes_by_role"])) == (["accountant"], ["accountant"])
    assert last(w) == (None, ["accountant", "owner"])


def test_where_the_person_is_refused_for_two_scopes_so_is_the_agent(w):
    w.member("rep", "sales_rep", "accountant")
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "permission_denied"
    assert read(w) == "permission_denied" and last(w)[0] == "scope_conflict"


def test_a_field_that_another_role_of_the_person_hides_stays_hidden_from_the_agent(bp, tmp_path):
    grant = next(p for r in bp["roles"] if r["id"] == "accountant" for p in r["permissions"] if p["entity"] == "customer")
    grant["hiddenFields"] = ["credit_limit"]
    w = world(bp, tmp_path)
    w.task = lambda *a: dataclasses.replace(TASK, role="owner")
    w.data.put("customer", "C", owner="rep", credit_limit={"currency": "SAR", "value": "5.00"})
    w.member("rep", "owner")
    assert "credit_limit" in w.call("rep", "customer.get", {"id": "C"}, **AGENT)["result"]
    w.member("rep", "owner", "accountant")
    assert "credit_limit" not in w.call("rep", "customer.get", {"id": "C"}, **AGENT)["result"]


def test_a_record_named_in_a_field_is_read_with_that_role_too(w):
    """This role changes quotes and does not read customers; that the person's other role does is no help to the agent."""
    reader = next(t for t in w.plans["t-a"].tools if t["name"] == "customer.get")
    reader["requires"]["roles"] = ["owner"]
    w.member("rep", "sales_rep", "owner")
    tool, args = w.tool("sales_quote.update"), {"id": "MINE", "expected_version": 1, "customer": "MINE"}
    for entity in ("customer", "sales_quote"):  # one scope for both roles, so that only the reading differs
        for t in (*w.plans["t-a"].tools, tool):
            if t["entity"] == entity:
                t["requires"]["scopes_by_role"] = {r: {"type": "own_records"} for r in t["requires"]["scopes_by_role"]}
    assert w.authorizer.authorize_call(w.req("rep", tool["name"], args), tool)
    with pytest.raises(Denied) as e:
        w.authorizer.authorize_call(w.req("rep", tool["name"], args, **AGENT), tool)
    assert e.value.reason == "linked_record"


# ---- when nobody can say it --------------------------------------------------------------------------------------------------
def test_a_role_store_that_does_not_answer_denies(w):
    w.resolver.roles[("t-a", "rep")] = OSError("down")
    assert read(w) == "permission_denied" and w.data.calls == []


def _fails(*a):
    raise OSError("down")


@pytest.mark.parametrize("task,reason", [
    (_fails, "check_failed"), (lambda *a: None, "agent_no_task"), (lambda *a: "sales_rep", "agent_no_task"),
    (lambda *a: {"role": "sales_rep"}, "agent_no_task"),
    (lambda *a: dataclasses.replace(TASK, tenant_id="t-b"), "agent_no_task"),
    (lambda *a: dataclasses.replace(TASK, agent_id="agent-2"), "agent_no_task"),
    (lambda *a: dataclasses.replace(TASK, person_id="rep2"), "agent_no_task"),
    (lambda *a: dataclasses.replace(TASK, role=""), "agent_role_lost"),
    (lambda *a: dataclasses.replace(TASK, role=None), "agent_role_lost"),
    (lambda *a: dataclasses.replace(TASK, role=("sales_rep",)), "agent_role_lost")])
def test_an_agent_without_a_readable_task_of_its_own_runs_nothing(w, task, reason):
    w.task = task
    assert read(w) == "permission_denied" and w.data.calls == []
    assert last(w) == (reason, ["sales_rep"])


def test_without_a_source_of_tasks_no_agent_runs(bp, tmp_path):
    w = World(bp, tmp_path, kill_switch=switch(), agent_may=lambda *a: True)
    w.member("rep", "sales_rep")
    w.data.put("customer", "MINE", owner="rep")
    assert read(w) == "permission_denied" and last(w)[0] == "agent_no_task"
    assert code(w.call("rep", "customer.get", {"id": "MINE"})) == "ok"  # the person is not stopped with the agent


def test_a_call_without_the_persons_proven_identity_is_refused(w):
    """The agent's id and the person's name alone open nothing."""
    assert read(w, claims=None) != "ok" and last(w)[0] == "caller" and w.data.calls == []


def test_a_person_is_never_asked_about_a_task(w):
    w.member("rep", "sales_rep", "accountant")
    assert code(w.call("rep", "payment.list", {})) == "ok" and w.asked == []


# ---- a replay ------------------------------------------------------------------------------------------------------------------
def test_a_replay_after_the_role_is_gone_shows_nothing(w):
    args = {"id": "MINE", "expected_version": 1, "valid_until": "2030-01-15"}
    key = w.key()
    kw = dict(idempotency_key=key, **AGENT)
    assert code(w.call("rep", "sales_quote.update", args, **kw)) == "ok"
    again = w.call("rep", "sales_quote.update", args, **kw)
    assert code(again) == "ok" and again["replayed"]
    real, asked = w.access.role_ids, []

    def role_ids(req):
        asked.append(1)
        if len(asked) == 2:  # the first question of the call was still answered yes
            w.resolver.roles[("t-a", "rep")] = ("owner",)
        return real(req)
    w.access.role_ids = role_ids
    gone = w.call("rep", "sales_quote.update", args, **kw)
    assert code(gone) == "permission_denied" and "result" not in gone and len(asked) == 2
    assert last(w) == ("agent_role_lost", ["owner"]) and len(w.data.calls) == 1


def test_an_access_that_cannot_name_the_role_denies(w):
    class Old:
        role_ids = staticmethod(lambda req: ("sales_rep",))
    door = ToolAuthorizer(access=Old(), plans=lambda t: AppliedPlan(t, w.tools, w.bp["locations"]), records=w.data)
    with pytest.raises(Denied) as e:
        door.authorize_call(w.req("rep", "customer.get", {"id": "MINE"}, **AGENT), w.tool("customer.get"))
    assert e.value.reason == "check_failed"


class _Text(str):
    pass


@pytest.mark.parametrize("said", [None, "", True, "owner", "Sales_rep", "sales_rep ", _Text("sales_rep"), ("sales_rep",),
                                  ["sales_rep"], {"sales_rep": 1}, b"sales_rep"])
@pytest.mark.parametrize("tool,args", [("customer.get", {"id": "MINE"}),
                                       ("sales_quote.update", {"id": "MINE", "expected_version": 1, "valid_until": "2030-01-15"})])
def test_an_odd_answer_about_the_role_refuses_every_agent_call(w, said, tool, args):
    """Whatever the access says: only the plain name of a role that the person holds now is an answer."""
    w.member("rep", "sales_rep")
    w.access.agent_role = lambda req, held: said
    assert code(w.call("rep", tool, args, **AGENT)) == "permission_denied" and w.data.calls == []
    assert last(w) == ("agent_role_unclear", ["sales_rep"])
    assert code(w.call("rep", tool, args)) == "ok"  # the person is not asked


def test_the_role_is_asked_for_only_after_the_switch_and_the_grant(bp, tmp_path):
    asked = []
    w = World(bp, tmp_path, kill_switch=switch("agent"), agent_may=lambda *a: True, agent_task=lambda *a: asked.append(a))
    w.member("rep", "sales_rep")
    assert read(w) == "permission_denied" and last(w)[0] == "agent_stopped" and asked == []
    assert isinstance(w.access, ControlPlaneAccess)
