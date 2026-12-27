"""OPR-013 (ADR-0169, Proposed): the person of the reminder agent is told in the app how its runs ended. What is told is
what the host kept, not what the agent wrote."""
import threading

import pytest

from pilot_world import A, B, DAY, WHO, WHO_B
from test_pilot_host import items, world  # noqa: F401  (world is a fixture)


def told(w, tenant=A):
    return [(e["data"]["kind"], e["data"]["drafts"], e["data"]["recipients"]) for e in w.events
            if e["type"] == "agent.notice_sent" and e["tenant_id"] == tenant]


def test_the_owner_is_told_of_the_drafts_that_are_in_the_inbox(world):
    sch = world.pilot()
    world.host.tick()
    assert told(world) == [("run_drafts", len(items(world, sch)), ["u_owner"])] and len(items(world, sch)) == 4


def test_drafts_that_were_not_kept_are_not_announced(world):
    sch = world.pilot()
    world.inbox.put = lambda *a: 1 / 0
    world.host.tick()
    assert told(world) == [("run_failed", 0, ["u_owner"])] and items(world, sch) == []


def test_an_agent_without_permission_is_told_once_and_as_that(world):
    sch = world.host.set_up(WHO, "accountant")
    for _ in range(3):
        world.host.tick()
        world.later()
    assert told(world) == [("run_not_allowed", 0, ["u_owner"])]
    world.allow(sch)
    world.host.tick()
    assert [kind for kind, _, _ in told(world)] == ["run_not_allowed", "run_drafts"]


def test_a_role_that_is_gone_is_told_to_the_admins_and_to_the_owner_while_they_are_in_the_company(world):
    world.pilot()
    world.roles[(A, "u_owner")] = ("viewer",)
    world.host.tick()
    assert told(world) == [("paused_permission", 0, ["u_owner", "u_admin"])]


def test_a_company_whose_admins_cannot_be_read_holds_back_nobody(world):
    go, alerts = threading.Event(), []

    def admins_of(tenant):
        if tenant == A:
            go.wait(10)
        return ("u_admin",)
    world.host = world.another_host(admins_of=admins_of, call_timeout_s=0.3, on_alert=lambda *a: alerts.append(a))
    try:
        world.pilot()
        world.pilot(WHO_B)
        world.roles[(A, "u_owner")] = ("viewer",)
        world.host.tick()
        assert told(world) == [] and told(world, B) == [("run_drafts", 1, ["u_beta"])] and alerts == []
        assert len(world.host._scheduler.pending_notices(A)) == 1
    finally:
        go.set()
    world.t += DAY
    world.host.tick()
    assert told(world) == [("paused_permission", 0, ["u_owner", "u_admin"])]


def test_the_admins_are_a_required_port(world):
    with pytest.raises(TypeError, match="admins_of"):
        type(world.host)(**{k: v for k, v in world.ports.items() if k != "admins_of"})


@pytest.mark.parametrize("roles", [(), None, ("viewer",)])
def test_a_role_lost_while_the_drafts_are_handed_over_keeps_none_and_announces_none(world, roles):
    """The scheduler's last look said yes; the desk asks again before each read of the hand-over."""
    sch, real = world.pilot(), world.host._put

    def put(rec, session):
        assert len(rec.drafts) == 4
        world.roles[(A, "u_owner")] = roles
        return real(rec, session)
    world.host._put = put
    world.host.tick()
    assert told(world) == []
    world.roles[(A, "u_owner")] = ("accountant",)
    assert items(world, sch) == []
