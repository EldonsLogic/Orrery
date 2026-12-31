"""OPR-004 port duty (d): the pilot's desk in front of the real authorizer. Made-up data.

A scheduled run has no session of its person, and the run token that will stand in for it is not wired (PLT-056). `Service`
adds the person's own claims in its place; without them the last test shows that the authorizer refuses."""
import copy
import dataclasses
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolapi"))
import authz_world  # noqa: E402
from pilot_world import A, BLUEPRINT, TOOLS, World, customer, invoice  # noqa: E402

from identity import TenantState  # noqa: E402
from runtime.kill_switch import FakeKillSwitch  # noqa: E402
from runtime.schedule import gateway_agent_id  # noqa: E402
from toolapi.authorize import AppliedPlan, RecordFacts, ToolAuthorizer  # noqa: E402
from toolapi.controlplane import AgentTask  # noqa: E402

ME = (A, "u_owner")
BOOKS = {A: ([invoice(f"SI-{n}", f"C-{n}", "2026-11-01", "100.00") for n in (1, 2)],
             [customer(f"C-{n}", f"Customer {n}") for n in (1, 2)])}


class Records:
    @staticmethod
    def facts(tenant_id, entity, ids):
        return {i: RecordFacts(tenant_id, entity, i) for i in ids}


class Service:
    def __init__(self, inner, claims):
        self.inner, self.claims, self.sent, self.before = inner, claims, [], lambda n: None

    def call(self, req):
        self.sent.append(req)
        self.before(len(self.sent))
        return self.inner.call(dataclasses.replace(req, claims=self.claims))


@pytest.fixture
def w(tmp_path):
    world = World(tmp_path, copy.deepcopy(BOOKS))
    bp = json.loads(BLUEPRINT.read_text(encoding="utf-8"))
    (tmp_path / "authz").mkdir()
    ids = authz_world.World(bp, tmp_path / "authz", kill_switch=FakeKillSwitch(), agent_may=lambda *a: True,
                            agent_task=lambda t, a: AgentTask(t, a, "u_owner", "accountant"))
    ids.clock.t = int(world.t)
    ids.repo.put_tenant(TenantState(A))
    claims = ids.member("u_owner", "accountant", tenant=A)
    world.rights = ToolAuthorizer(access=ids.access, records=Records(),
                                  plans=lambda t: AppliedPlan(t, TOOLS, bp["locations"]))
    world.live, world.door = ids.resolver.roles, Service(world.service(A), claims)
    world.host = world.another_host(service_of=lambda tenant: world.door)
    return world


def test_the_desk_sends_the_agents_id_with_every_call(w):
    sch = w.pilot()
    w.host.tick()
    assert len(w.door.sent) > 3
    assert {(r.agent_id, r.agent_class, r.user_id, r.role_ids) for r in w.door.sent} == {
        (gateway_agent_id(sch.id), True, "u_owner", ("accountant",))}
    ended = [r for r in w.audit if r["status"] != "started"]
    assert {(r["agent_id"], r["status"], *r["role_ids"]) for r in ended} == {(gateway_agent_id(sch.id), "ok", "accountant")}


@pytest.mark.parametrize("left", [(), ("sales_rep", "general_manager"), OSError("down")])
def test_the_authorizer_stops_the_run_by_itself_when_the_role_goes(w, left):
    """The desk's own look still says that the person has the role: a copy of it that lags must not matter."""
    w.pilot()
    w.door.before = lambda n: n == 2 and w.live.update({ME: left})
    w.host.tick()
    assert w.roles[ME] == ("accountant",) and len(w.door.sent) == 2
    assert len({a[2] for a in w.engine.asked}) == 1  # only what the first call read
    assert w.audit[-1]["status"] == "error" and w.audit[-1]["denied_by"] in ("agent_role_lost", "caller")


def test_the_desks_own_look_stops_the_call_before_it_goes_out(w):
    w.pilot()
    w.door.before = lambda n: w.roles.update({ME: ("sales_rep",)})
    w.host.tick()
    assert len(w.door.sent) == 1


def test_without_proof_of_who_the_person_is_nothing_is_read(w):
    w.door.claims = None
    w.pilot()
    w.host.tick()
    assert w.engine.asked == [] and w.audit[-1]["denied_by"] == "caller"
