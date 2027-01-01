"""OPR-004: the switch over the whole path, and what an agent needs on top of its person. Made-up data."""
import dataclasses

import pytest
from authz_world import FLAG, ON, T0, World, code

from featureflags import FlagDef
from runtime.kill_switch import FakeKillSwitch, Grant
from toolapi.authorize import Denied, ToolAuthorizer
from toolapi.controlplane import AgentTask, ControlPlaneAccess

ACTIVE = Grant("t-a", "agent-1", 1, True, T0 + 60)
OWNER = dict(agent_task=lambda tenant, agent: AgentTask(tenant, agent, "boss", "owner"))
REP = dict(agent_task=lambda tenant, agent: AgentTask(tenant, agent, "rep", "sales_rep"))
YES = dict(OWNER, agent_may=lambda *a: True)


def switch(level=None, engaged=True, held=ACTIVE):
    """The real kill switch over a store in memory: one level engaged, or another grant than the active one."""
    out = FakeKillSwitch()
    if level:
        out.source.flags[out.source.key(level, "t-a", "agent-1")] = engaged
    out.source.grants[("t-a", "agent-1")] = held
    return out


def grant(**other):
    return switch(held=dataclasses.replace(ACTIVE, **other))


class Down(FakeKillSwitch):
    """One of its two answers cannot be read."""

    def __init__(self, name):
        super().__init__()
        self.source.grants[("t-a", "agent-1")] = ACTIVE

        def fail(*a):
            raise OSError("down")
        setattr(self, name, fail)


def denied_by(world):
    return world.audit.records[-1]["denied_by"]


@pytest.mark.parametrize("flag", [None, FlagDef(FLAG, category="agent_authority"), FlagDef(FLAG, "rollout")])
def test_the_flag_starts_off(bp, tmp_path, flag):
    world = World(bp, tmp_path, flag=flag)
    world.member("boss", "owner")
    world.data.put("customer", "C")
    assert code(world.call("boss", "customer.get", {"id": "C"})) == "permission_denied" and denied_by(world) == "switched_off"


@pytest.mark.parametrize("answer", ["yes", 1, None, OSError("down")])
def test_only_an_exact_yes_of_the_flag_counts(bp, tmp_path, answer):
    w = World(bp, tmp_path)
    w.member("boss", "owner")
    w.data.put("customer", "MINE")

    class Flags:
        def is_enabled(self, ctx, key):
            if isinstance(answer, Exception):
                raise answer
            return answer

    w.authorizer = ToolAuthorizer(access=ControlPlaneAccess(w.identity, Flags()), plans=w.plans.__getitem__, records=w.data)
    assert code(w.make_service(w.tools).call(w.req("boss", "customer.get", {"id": "MINE"}))) == "permission_denied"


@pytest.mark.parametrize("ports,agent_id,stopped", [
    (dict(YES, kill_switch=switch()), "agent-1", None),
    (dict(YES, kill_switch=switch()), "", "agent_unknown"),
    (dict(YES, kill_switch=switch("platform")), "agent-1", "agent_stopped"),
    (dict(YES, kill_switch=switch("agent")), "agent-1", "agent_stopped"),
    (dict(YES, kill_switch=switch("tenant", engaged=None)), "agent-1", "agent_stopped"),
    (dict(YES, kill_switch=Down("engaged")), "agent-1", "agent_stopped"),
    (dict(YES, kill_switch=Down("grant")), "agent-1", "agent_stopped"),
    (dict(YES, kill_switch=grant(active=False)), "agent-1", "agent_stopped"),
    (dict(YES, kill_switch=grant(expires_at=T0)), "agent-1", "agent_stopped"),
    (dict(YES, kill_switch=grant(tenant_id="t-b")), "agent-1", "agent_stopped"),
    (dict(YES, kill_switch=grant(agent_id="agent-2")), "agent-1", "agent_stopped"),
    (dict(YES, kill_switch=switch(held=None)), "agent-1", "agent_stopped"),
    (dict(YES), "agent-1", "agent_stopped"),
    (dict(kill_switch=switch()), "agent-1", "agent_not_granted"),
    (dict(kill_switch=switch(), agent_may=lambda *a: "yes"), "agent-1", "agent_not_granted"),
    (dict(kill_switch=switch(), agent_may=lambda *a: False), "agent-1", "agent_not_granted")])
def test_an_agent_needs_a_name_a_released_switch_and_its_own_grant(bp, tmp_path, ports, agent_id, stopped):
    world = World(bp, tmp_path, **ports)
    world.member("boss", "owner")
    world.data.put("customer", "C")
    r = world.call("boss", "customer.get", {"id": "C"}, agent_class=True, agent_id=agent_id)
    assert code(r) == ("permission_denied" if stopped else "ok") and denied_by(world) == stopped
    assert bool(world.data.calls) is (stopped is None)
    assert code(world.call("boss", "customer.get", {"id": "C"})) == "ok"  # the person is not stopped with the agent


def test_an_agent_never_does_more_than_the_person_it_works_for(bp, tmp_path):
    world = World(bp, tmp_path, kill_switch=switch(), agent_may=lambda *a: True, **REP)
    world.member("rep", "sales_rep")
    world.data.put("customer", "HERS", owner="rep2")
    kw = dict(agent_class=True, agent_id="agent-1")
    assert code(world.call("rep", "customer.get", {"id": "HERS"}, **kw)) == "not_found"
    assert code(world.call("rep", "payment.list", {}, **kw)) == "permission_denied"
    assert world.audit.records[-1]["agent_id"] == "agent-1"


def test_the_agents_own_grant_is_asked_about_the_tool_and_the_move(bp, tmp_path):
    asked = []
    world = World(bp, tmp_path, kill_switch=switch(), agent_may=lambda *a: asked.append(a) or a[-1] != "cancel_draft", **REP)
    world.member("rep", "sales_rep")
    world.data.put("sales_order", "SO", owner="rep")
    kw = dict(agent_class=True, agent_id="agent-1")
    assert code(world.call("rep", "sales_order.get", {"id": "SO"}, **kw)) == "ok"
    cancel = {"id": "SO", "transition_id": "cancel_draft", "expected_version": 1}
    assert code(world.call("rep", "sales_order.transition", cancel, **kw)) == "permission_denied"
    assert denied_by(world) == "agent_not_granted"
    assert set(asked) == {("t-a", "agent-1", "rep", "sales_order.get", None),
                          ("t-a", "agent-1", "rep", "sales_order.transition", "cancel_draft")}


@pytest.mark.parametrize("agent_class,agent_id,reason", [
    (False, "agent-1", "agent_unclear"), (False, None, "agent_unclear"), (None, "", "agent_unknown"), (None, "agent-1", None),
    (0, "", "agent_unknown"), ("no", None, "agent_unknown"), (True, "", "agent_unknown"), (False, "", None)])
def test_the_two_words_about_an_agent_must_agree(bp, tmp_path, agent_class, agent_id, reason):
    """Asked directly, without the call service that makes an exact yes or no of the first word."""
    w = World(bp, tmp_path, kill_switch=switch(), **YES)
    w.member("boss", "owner")
    req = w.req("boss", "customer.get", {"id": "C"}, agent_class=agent_class, agent_id=agent_id)
    if reason is None:
        assert w.access.role_ids(req) == ("owner",)
        return
    with pytest.raises(Denied) as e:
        w.access.role_ids(req)
    assert (e.value.reason, e.value.code) == (reason, "permission_denied")


def test_a_person_with_an_agent_id_runs_nothing(bp, tmp_path):
    w = World(bp, tmp_path, kill_switch=switch(), **YES)
    w.member("boss", "owner")
    w.data.put("customer", "C")
    assert code(w.call("boss", "customer.get", {"id": "C"}, agent_id="agent-1")) == "permission_denied"
    assert denied_by(w) == "agent_unclear" and w.data.calls == []


def test_the_audit_record_keeps_the_roles_when_the_switch_or_the_agent_stops_the_call(bp, tmp_path):
    for flag, kw, reason in ((None, {}, "switched_off"), (ON, {"agent_class": True, "agent_id": "agent-1"}, "agent_stopped")):
        w = World(bp, tmp_path, flag=flag)
        w.member("boss", "owner")
        assert code(w.call("boss", "customer.get", {"id": "C"}, **kw)) == "permission_denied"
        rec = w.audit.records[-1]
        assert (rec["denied_by"], rec["roles_loaded"], rec["role_ids"]) == (reason, True, ["owner"])
    assert code(w.call("boss", "customer.get", {"id": "C"}, user_id="somebody")) == "unauthenticated"
    assert w.audit.records[-1]["role_ids"] == []  # the roles read belong to the person of the session, not to this one
