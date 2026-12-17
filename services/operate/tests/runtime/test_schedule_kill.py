"""OPR-013, ALP-025: due slots of a killed scheduled agent are dropped, not deferred (ADR-0064 Proposed)."""
import pytest

from runtime import schedule as S
from runtime.kill_switch import FakeKillSwitch
from runtime.schedule import CODES, Scheduler, gateway_agent_id
from test_schedule import DAY, DEFS, OWNER, SPEC, Clock, call, digest_agent, fake_port


def make(kill=None, notifier=None):
    clock, events, ports = Clock(0), [], []
    ks = kill if kill is not None else FakeKillSwitch()

    def factory(p, b):
        ports.append(fake_port(p, b))
        return ports[-1]
    s = Scheduler(tool_defs=lambda t: DEFS, roles_of=lambda t, u: ("sales",), port_factory=factory, clock=clock,
                  emit=events.append, market_for=lambda t: "SA", kill_switch=ks, notifier=notifier)
    return s, clock, events, ports, ks


def at_day(s, clock, day, agent=digest_agent):
    clock.t = 1000 + day * DAY
    return s.tick(agent)


@pytest.mark.parametrize("level", ["platform", "tenant", "agent"])
def test_a_killed_agent_runs_nothing_and_its_slot_is_dropped(level):
    s, clock, events, ports, ks = make()
    sch = s.create(OWNER, **SPEC)
    ks.engage(level, tenant_id=OWNER.tenant_id, agent_id=gateway_agent_id(sch.id))
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, rec.drafts, rec.cost) == ("refused", "kill_switch_engaged", (), 0)
    assert "kill_switch_engaged" in CODES and ports == [], "no model port is made for a killed agent"
    ref = [e for e in events if e["type"] == "agent.run_refused"]
    assert ref and ref[-1]["data"]["code"] == "kill_switch_engaged" and ref[-1]["data"]["detail"] == "engaged"
    assert "scope" not in ref[-1]["data"] and "spent" not in ref[-1]["data"], "not a budget record"
    assert s.period_held(OWNER, sch.id) == 0 and s.period_spent(OWNER, sch.id) == 0
    assert s.get(OWNER, sch.id).active, "a kill is not a suspension; release restores the agent"
    ks.release(level, tenant_id=OWNER.tenant_id, agent_id=gateway_agent_id(sch.id))
    assert at_day(s, clock, 0) == [], "the dropped slot is not run after release (dropped, not deferred)"
    assert at_day(s, clock, 1)[0].outcome == "completed"


def test_a_kill_of_another_tenant_or_agent_does_not_stop_this_one():
    s, clock, _, _, ks = make()
    sch = s.create(OWNER, **SPEC)
    ks.engage("tenant", tenant_id="t_beta")
    ks.engage("agent", tenant_id=OWNER.tenant_id, agent_id="sch_other")
    assert at_day(s, clock, 0)[0].outcome == "completed" and s.get(OWNER, sch.id).active


@pytest.mark.parametrize("answer", [None, 1, "no", 0, Exception])
def test_an_unreadable_or_non_boolean_flag_counts_as_engaged(answer):
    class Broken:
        def engaged(self, tenant_id, agent_id):
            if answer is Exception:
                raise ConnectionError("flag store down")
            return answer
    s, clock, events, ports, _ = make(kill=Broken())
    s.create(OWNER, **SPEC)
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, ports) == ("refused", "kill_switch_engaged", [])
    assert [e for e in events if e["type"] == "agent.run_refused"][-1]["data"]["detail"] == "unreachable"


def test_a_kill_engaged_during_a_run_discards_its_drafts_and_never_counts_toward_suspension():
    s, clock, events, _, ks = make()
    sch = s.create(OWNER, **(SPEC | {"period_cap": 50_000}))

    def agent(ctx):
        call(ctx)
        ks.engage("agent", tenant_id=OWNER.tenant_id, agent_id=gateway_agent_id(sch.id))
        ctx.draft("customer_note.create", {"text": "x"})
    for day in range(S.MAX_FAILURES + 1):
        rec = at_day(s, clock, day, agent)[0]
        assert (rec.outcome, rec.code, rec.drafts) == ("failed", "kill_switch_engaged", ())
        assert rec.cost > 0, "spend is still settled"
        ks.release("agent", tenant_id=OWNER.tenant_id, agent_id=gateway_agent_id(sch.id))
    assert rec.detail == "engaged", "the mid-run kill keeps engaged vs unreachable"
    assert s.get(OWNER, sch.id).active, "a kill is a platform stop, not a failure the schedule caused"
    assert not [e for e in events if e["type"] == "agent.tool_proposed"]


def test_the_per_agent_flag_uses_the_id_the_gateway_sees():
    s, clock, _, ports, ks = make()
    sch = s.create(OWNER, **SPEC)
    assert gateway_agent_id(sch.id) == f"agent_{sch.id}"
    ks.engage("agent", tenant_id=OWNER.tenant_id, agent_id=sch.id)          # bare schedule id: not the gateway's id
    assert at_day(s, clock, 0)[0].outcome == "completed"
    ks.engage("agent", tenant_id=OWNER.tenant_id, agent_id=ports[0].principal["agent_id"])
    assert at_day(s, clock, 1)[0].code == "kill_switch_engaged"


def test_a_killed_agent_queues_no_admin_notice():
    from runtime.admin_notice import FakeAdminNotifier
    fake = FakeAdminNotifier({"t_acme": ("u_admin",)})
    s, clock, _, _, ks = make(notifier=fake)
    s.create(OWNER, **SPEC)
    ks.engage("tenant", tenant_id=OWNER.tenant_id)
    at_day(s, clock, 0)
    assert fake.inbox == {} and s.pending_notices("t_acme") == ()


def test_scheduler_needs_a_kill_switch():
    with pytest.raises(TypeError):
        Scheduler(lambda t: [], lambda t, u: (), lambda p, b: None, lambda: 0, lambda e: None,
                  market_for=lambda t: "SA")
    with pytest.raises(TypeError):
        Scheduler(lambda t: [], lambda t, u: (), lambda p, b: None, lambda: 0, lambda e: None,
                  market_for=lambda t: "SA", kill_switch=object())


def test_fake_kill_switch_levels_are_scoped():
    ks = FakeKillSwitch()
    assert ks.engaged("t_a", "sch_1") is False
    ks.engage("agent", tenant_id="t_a", agent_id="sch_1")
    assert ks.engaged("t_a", "sch_1") is True and ks.engaged("t_a", "sch_2") is False
    assert ks.engaged("t_b", "sch_1") is False, "an agent kill is keyed by tenant too"
    ks.engage("tenant", tenant_id="t_b")
    assert ks.engaged("t_b", "sch_9") is True and ks.engaged("t_c", "sch_9") is False
    ks.engage("platform")
    assert ks.engaged("t_c", "sch_9") is True
    with pytest.raises(ValueError):
        ks.engage("galaxy")
