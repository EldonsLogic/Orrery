"""OPR-013, ALP-026: a suspended schedule notifies its tenant's admins (port plus fake; ADR-0064 Proposed)."""
import json

import pytest

from runtime import schedule as S
from runtime.admin_notice import (REASONS, FakeAdminNotifier, NoTenantAdmins, SuspensionNotice, notice_for)
from runtime.schedule import Principal, Scheduler
from test_schedule import DAY, DEFS, OWNER, SPEC, Clock, call, digest_agent, fake_port

OTHER = Principal("t_beta", "u_9", ("sales",))
ADMINS = {"t_acme": ("u_admin1", "u_admin2"), "t_beta": ("u_beta_admin",)}


def make(notifier="fake", roles=None, emit=None):
    clock, events = Clock(0), []
    fake = FakeAdminNotifier(ADMINS) if notifier == "fake" else notifier
    s = Scheduler(tool_defs=lambda t: DEFS, roles_of=roles or (lambda t, u: ("sales",)),
                  port_factory=lambda p, b: fake_port(p, b), clock=clock, emit=emit or events.append,
                  market_for=lambda t: "SA", notifier=fake)
    return s, clock, events, fake


def lose_role(s, clock, roles, who=OWNER):
    sch = s.create(who, **SPEC)
    roles[who.tenant_id] = ("viewer",)
    clock.t = 1000
    return sch, s.tick(digest_agent)


def test_owner_losing_the_role_notifies_each_tenant_admin_once():
    roles = {"t_acme": ("sales",)}
    s, clock, events, fake = make(roles=lambda t, u: roles[t])
    sch, recs = lose_role(s, clock, roles)
    assert recs[0].code == "owner_permission_lost" and not s.get(OWNER, sch.id).active
    assert sorted(fake.inbox) == ["u_admin1", "u_admin2"]
    n = fake.inbox["u_admin1"][0]
    assert (n.tenant_id, n.schedule_id, n.owner_id, n.reason) == ("t_acme", sch.id, "u_1", "owner_permission_lost")
    assert n.message_key == "operate.schedule.suspended.owner_permission_lost"
    clock.t = 1000 + DAY
    assert s.tick(digest_agent) == [] and len(fake.sent) == 1 and s.pending_notices() == ()


def test_budget_exhaustion_and_repeated_failures_also_notify():
    s, clock, _, fake = make()
    s.create(OWNER, **SPEC)
    for day in range(3):
        clock.t = 1000 + day * DAY
        s.tick(digest_agent)
    assert [n.reason for n in fake.sent] == ["budget_exhausted"]

    s, clock, _, fake = make()
    s.create(OWNER, **(SPEC | {"period_cap": 50_000}))

    def boom(ctx):
        call(ctx)
        raise RuntimeError("x")
    for day in range(S.MAX_FAILURES):
        clock.t = 1000 + day * DAY
        s.tick(boom)
    assert [n.reason for n in fake.sent] == ["repeated_failures"]


def test_notices_stay_inside_their_tenant():
    roles = {"t_acme": ("sales",), "t_beta": ("sales",)}
    s, clock, _, fake = make(roles=lambda t, u: roles[t])
    s.create(OWNER, **SPEC)
    s.create(OTHER, **SPEC)
    roles["t_beta"] = ("viewer",)
    clock.t = 1000
    s.tick(digest_agent)
    assert list(fake.inbox) == ["u_beta_admin"] and fake.sent[0].tenant_id == "t_beta"


def test_owner_disable_and_resume_send_nothing():
    s, clock, _, fake = make()
    sch = s.create(OWNER, **SPEC)
    s.disable(OWNER, sch.id)
    s.resume(OWNER, sch.id)
    assert fake.sent == [] and s.pending_notices() == ()


def test_a_failing_notifier_never_reactivates_and_the_notice_is_retried():
    class Down(FakeAdminNotifier):
        up = False

        def notify(self, notice):
            if not self.up:
                raise OSError("channel down")
            super().notify(notice)
    down = Down(ADMINS)
    roles = {"t_acme": ("sales",)}
    s, clock, events, _ = make(notifier=down, roles=lambda t, u: roles[t])
    sch, recs = lose_role(s, clock, roles)
    assert recs[0].code == "owner_permission_lost" and not s.get(OWNER, sch.id).active
    assert "agent.schedule_suspended" in [e["type"] for e in events]
    assert [n.reason for n in s.pending_notices()] == ["owner_permission_lost"]
    down.up = True
    clock.t = 1000 + DAY
    s.tick(digest_agent)
    assert [n.reason for n in down.sent] == ["owner_permission_lost"] and s.pending_notices() == ()


def test_no_admins_on_record_keeps_the_notice_pending():
    roles = {"t_acme": ("sales",)}
    s, clock, _, fake = make(notifier=FakeAdminNotifier({}), roles=lambda t, u: roles[t])
    lose_role(s, clock, roles)
    assert fake.sent == [] and len(s.pending_notices()) == 1


def test_audit_sink_down_still_suspends_and_notifies():
    roles = {"t_acme": ("sales",)}
    state = {"up": True}

    def emit(rec):
        if not state["up"]:
            raise OSError("audit down")
    s, clock, _, fake = make(roles=lambda t, u: roles[t], emit=emit)
    sch = s.create(OWNER, **SPEC)
    roles["t_acme"] = ("viewer",)
    state["up"] = False
    clock.t = 1000
    s.tick(digest_agent)
    state["up"] = True
    assert not s.get(OWNER, sch.id).active and [n.reason for n in fake.sent] == ["owner_permission_lost"]


def test_no_notifier_keeps_the_notice_pending_and_the_schedule_suspended():
    roles = {"t_acme": ("sales",)}
    s, clock, _, _ = make(notifier=None, roles=lambda t, u: roles[t])
    sch, _ = lose_role(s, clock, roles)
    assert not s.get(OWNER, sch.id).active and len(s.pending_notices()) == 1


def test_a_notifier_without_notify_is_refused():
    with pytest.raises(TypeError):
        Scheduler(lambda t: [], lambda t, u: (), lambda p, b: None, lambda: 0, lambda e: None,
                  market_for=lambda t: "SA", notifier=object())


def test_notice_carries_ids_and_codes_only():
    n = notice_for("t_acme", "sch_1", "u_1", "budget_exhausted", 2, 1000)
    assert set(json.loads(json.dumps(n.as_dict()))) == {"notice_id", "tenant_id", "schedule_id", "owner_id", "reason",
                                                         "version", "at", "message_key"}
    assert n.notice_id == "sch_1_v2_suspended" and REASONS == {"owner_permission_lost", "budget_exhausted",
                                                               "repeated_failures"}
    with pytest.raises(ValueError):
        notice_for("t_acme", "sch_1", "u_1", "free text", 2, 1000)
    with pytest.raises(ValueError):
        notice_for("", "sch_1", "u_1", "budget_exhausted", 2, 1000)


def test_fake_delivers_only_to_the_notice_tenant_and_dedups():
    fake = FakeAdminNotifier(ADMINS)
    n = notice_for("t_beta", "sch_1", "u_9", "budget_exhausted", 1, 1000)
    fake.notify(n)
    fake.notify(n)
    assert fake.inbox == {"u_beta_admin": [n]} and len(fake.sent) == 1
    with pytest.raises(NoTenantAdmins):
        FakeAdminNotifier({"t_acme": ()}).notify(notice_for("t_acme", "s", "u", "budget_exhausted", 1, 0))
    with pytest.raises(TypeError):
        fake.notify({"tenant_id": "t_beta"})
    assert isinstance(n, SuspensionNotice)
