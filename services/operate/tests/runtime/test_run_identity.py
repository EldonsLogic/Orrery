"""PLT-056: the scheduler registers its runs with the real desk and store of identity (ADR-0120 item 7)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "services/control-plane"))
from identity import (AuditLog, IdentityService, InMemoryRepository, Membership, Person, PrincipalKind,  # noqa: E402
                      Realm, RealmConfig, StaffIdentity, TenantState, TestOnlyHmacSha256Signer, VerifiedWorkload)
from identity.agent_runs import AgentRunDesk  # noqa: E402
from identity.agent_store import AgentStore, HeadWitness  # noqa: E402
from identity.agent_tokens import AgentRunConfig  # noqa: E402
from identity.run_registry import RunStatus  # noqa: E402
from runtime.kill_switch import FakeKillSwitch  # noqa: E402
from runtime.run_identity import RunIdentity  # noqa: E402
from runtime.schedule import Scheduler, gateway_agent_id  # noqa: E402
from runtime.schedule_store import ScheduleStore  # noqa: E402
from test_schedule import CLASSES, DAY, DEFS, OWNER, SPEC, Clock, digest_agent, fake_port  # noqa: E402

SIGNER = TestOnlyHmacSha256Signer(b"o" * 32, "op-1")
NOW = 1000


class NoRoles:
    def roles_for(self, *_):
        return ()

    def permissions_for(self, *_):
        return frozenset()


class World:
    def __init__(self, tmp):
        self.clock, self.events, self.alerts, self.seen = Clock(NOW), [], [], []
        repo = InMemoryRepository()
        repo.put_tenant(TenantState("t_acme"))
        repo.put_person(Person("u_1", "Owner"))
        repo.put_membership(Membership("u_1", "t_acme"))
        repo.put_staff(StaffIdentity("svc-runtime", "Runtime", kind=PrincipalKind.SERVICE, workload_id="wl"))
        self.idn = IdentityService(
            repo=repo, customer=RealmConfig(Realm.CUSTOMER, "https://id.test", "https://app.test", SIGNER),
            staff=RealmConfig(Realm.STAFF, "https://staff.test", "https://console.test", SIGNER), roles=NoRoles(),
            audit=AuditLog(), clock=lambda: int(self.clock()))
        self.idn.workload_issuers = frozenset({"iss"})
        self.store = AgentStore.create(tmp / "agents.db", HeadWitness.create(tmp / "witness.db"))
        self.desk = AgentRunDesk(self.idn, AgentRunConfig("https://id.test", "https://agents.test", SIGNER,
                                                          runtime_staff_id="svc-runtime"), self.store,
                                 max_grant_s=DAY, approved=lambda *a: True)
        self.kill = FakeKillSwitch()
        self.s = Scheduler(tool_defs=lambda t: DEFS, roles_of=lambda t, u: ("sales",), port_factory=self.port,
                           clock=self.clock, emit=self.emit, market_for=lambda t: "SA", kill_switch=self.kill,
                           store=ScheduleStore.in_memory(), on_alert=lambda *a: self.alerts.append(a),
                           runs=RunIdentity(self.desk, self.service), **CLASSES)
        self.sch = self.s.create(OWNER, **SPEC)
        self.run_id = f"srun_{self.sch.id}_v1_0"

    def port(self, principal, budgets):
        self.seen.append(("thread_id" in principal, self.status()))
        return fake_port(principal, budgets)

    def emit(self, record):
        self.events.append((record["type"], self.status() if record["type"].startswith("agent.run_") else None))

    def status(self):
        run = self.store.get_run("t_acme", self.run_id)
        return run and run.status

    def service(self):
        work = VerifiedWorkload("wl", "iss", self.idn.now() + 60)
        return self.idn.issue_service_token("svc-runtime", workload=work, auth_time=self.idn.now()).access_token

    def confirm(self):
        me = self.idn.issue_customer_token("u_1", "t_acme", mfa_satisfied=True, auth_time=self.idn.now()).access_token
        agent = gateway_agent_id(self.sch.id)
        self.desk.write_grant(me, "t_acme", grant_id="gr_1", agent_id=agent, max_data_class="C2", expires_at=NOW + DAY)
        self.desk.confirm_schedule(me, "t_acme", schedule_id=self.sch.id, version=1, agent_id=agent, start_at=1000,
                                   cadence_s=DAY)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_a_run_is_registered_before_its_model_port_and_ended_before_it_is_reported(world):
    world.confirm()
    rec, = world.s.tick(digest_agent)
    assert (rec.outcome, rec.run_id) == ("completed", world.run_id)
    assert world.seen == [(False, RunStatus.RUNNING)]              # and no thread is sent (Q-937)
    assert world.events[-1] == ("agent.run_completed", RunStatus.FINISHED)


def test_a_schedule_its_owner_did_not_confirm_with_identity_does_not_run(world):
    rec, = world.s.tick(digest_agent)
    assert (rec.outcome, rec.code, rec.detail) == ("failed", "platform_unavailable", "run_not_registered")
    assert world.seen == [] and world.status() is None


def test_a_failure_and_a_kill_are_ended_there_first(world):
    world.confirm()

    def killed(ctx):
        world.kill.engage("agent", "t_acme", gateway_agent_id(world.sch.id))
        ctx.draft("customer_note.create", {"text": "x"})
    rec, = world.s.tick(killed)
    assert rec.outcome == "failed" and rec.code == "kill_switch_engaged"
    assert world.events[-1] == ("agent.run_failed", RunStatus.CANCELLED)


def test_an_end_that_cannot_be_saved_is_no_finished_run(world, monkeypatch):
    world.confirm()
    monkeypatch.setattr(world.desk, "end", lambda *a: 1 / 0)
    rec, = world.s.tick(digest_agent)
    assert (rec.outcome, rec.detail, rec.drafts) == ("failed", "run_not_ended", ())
    assert "agent.run_completed" not in [e[0] for e in world.events]


def test_the_tick_sweeps_a_run_whose_process_is_gone_and_alerts_once_when_it_cannot(world, monkeypatch):
    world.confirm()
    world.desk.start_scheduled(world.service(), tenant="t_acme", schedule_id=world.sch.id, version=1, slot=0,
                               agent_id=gateway_agent_id(world.sch.id), on_behalf_of="u_1")
    world.clock.t += 601
    world.s.tick(digest_agent)
    assert world.status() is RunStatus.FINISHED
    monkeypatch.setattr(world.desk, "sweep", lambda *a: 1 / 0)
    for _ in range(3):
        world.clock.t += 15
        world.s.tick(digest_agent)
    assert world.alerts.count(("run_sweep_failed", None, None)) == 1


def test_identity_that_gives_no_answer_costs_two_seconds_and_no_run(world, monkeypatch):
    import threading
    hold = threading.Event()
    world.confirm()
    monkeypatch.setattr(world.desk, "start_scheduled", lambda *a, **k: hold.wait(20))
    world.s._runs._limited.limit_s = 0.2
    try:
        rec, = world.s.tick(digest_agent)
    finally:
        hold.set()
    assert (rec.outcome, rec.detail) == ("failed", "run_not_registered") and world.seen == []


def test_off_by_default_nothing_is_registered(world):
    s = Scheduler(tool_defs=lambda t: DEFS, roles_of=lambda t, u: ("sales",), port_factory=fake_port, clock=world.clock,
                  emit=lambda r: None, market_for=lambda t: "SA", kill_switch=FakeKillSwitch(),
                  store=ScheduleStore.in_memory(), **CLASSES)
    s.create(OWNER, **SPEC)
    rec, = s.tick(digest_agent)
    assert rec.outcome == "completed" and s._runs is None
