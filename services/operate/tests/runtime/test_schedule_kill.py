"""OPR-013, ALP-025: due slots of a killed scheduled agent are dropped, not deferred (ADR-0064 Proposed), and the
switch and the grant are looked up again on every step of a run."""
import dataclasses
import json
import math
import threading
import time
from functools import partial

import pytest

from runtime import kill_switch as K
from runtime import schedule as S
from runtime.kill_switch import FakeKillSwitch, Grant, RunGate
from runtime.schedule import CODES, ScheduleRefused, Scheduler, gateway_agent_id
from runtime.schedule_store import ScheduleStore
from test_schedule import CLASSES, DAY, DEFS, OWNER, SPEC, Clock, call, digest_agent, fake_port


def make(kill=None, notifier=None):
    clock, events, ports = Clock(0), [], []
    ks = kill if kill is not None else FakeKillSwitch()

    def factory(p, b):
        ports.append(fake_port(p, b))
        return ports[-1]
    s = Scheduler(tool_defs=lambda t: DEFS, roles_of=lambda t, u: ("sales",), port_factory=factory, clock=clock,
                  emit=events.append, market_for=lambda t: "SA", kill_switch=ks, notifier=notifier,
                  store=ScheduleStore.in_memory(), **CLASSES)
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
    class Broken(FakeKillSwitch):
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
                  market_for=lambda t: "SA", store=ScheduleStore.in_memory(), **CLASSES)
    with pytest.raises(TypeError):
        Scheduler(lambda t: [], lambda t, u: (), lambda p, b: None, lambda: 0, lambda e: None,
                  market_for=lambda t: "SA", kill_switch=object(), store=ScheduleStore.in_memory(), **CLASSES)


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


# -- the switch is looked up on every step, from an injected source ----------------------------------------------------
RICH = SPEC | {"period_cap": 50_000}
STOPS = {                                                             # how each stop is set, and how the run reports it
    "platform": (lambda ks, a: ks.engage("platform"), ("kill_switch_engaged", "engaged")),
    "tenant": (lambda ks, a: ks.engage("tenant", OWNER.tenant_id), ("kill_switch_engaged", "engaged")),
    "agent": (lambda ks, a: ks.engage("agent", OWNER.tenant_id, a), ("kill_switch_engaged", "engaged")),
    "unreadable": (lambda ks, a: ks.source.flags.update({("platform",): None}), ("kill_switch_engaged", "unreachable")),
    "revoked": (lambda ks, a: regrant(ks, a, active=False), ("grant_not_active", "revoked")),
    "expired": (lambda ks, a: regrant(ks, a, expires_at=1), ("grant_not_active", "expired")),
    "granted anew": (lambda ks, a: regrant(ks, a, version=2), ("grant_not_active", "revoked")),
}


def regrant(ks, agent_id, **changes):
    key = (OWNER.tenant_id, agent_id)
    ks.source.grants[key] = dataclasses.replace(ks.source.grant(*key, 1), **changes)


def of(events, *types):
    return [e for e in events if e["type"] in types]


def runs(events):
    return [e for e in events if e["type"].startswith("agent.") and not e["type"].startswith("agent.schedule_")]


@pytest.mark.parametrize("how", STOPS)
@pytest.mark.parametrize("step", ["complete", "draft", "end"])
def test_a_stop_between_two_steps_stops_the_next_one(how, step):
    s, clock, events, ports, ks = make()
    aid = gateway_agent_id(s.create(OWNER, **RICH).id)
    stop, reported = STOPS[how]
    after = []

    def agent(ctx):
        call(ctx)
        ctx.draft("customer_note.create", {"text": "x"})
        stop(ks, aid)
        if step != "end":                                             # else the run's end is the next step
            call(ctx) if step == "complete" else ctx.draft("customer_note.create", {"text": "y"})
            after.append("went on")
    rec = at_day(s, clock, 0, agent)[0]
    assert (rec.outcome, rec.code, rec.detail, rec.drafts) == ("failed", *reported, ())
    assert after == [] and len(ports[0].events) == 1 and rec.cost > 0, "one call was made and its spend settled"
    assert [e["type"] for e in runs(events)] == ["agent.run_started", "agent.run_failed"], "one entry for the stop"


@pytest.mark.parametrize("how", STOPS)
def test_a_reply_that_arrives_after_the_stop_is_not_handed_over(how):
    s, clock, _, ports, ks = make()
    aid = gateway_agent_id(s.create(OWNER, **RICH).id)
    stop, reported = STOPS[how]
    got = []

    def agent(ctx):
        inner = ports[0].complete
        ports[0].complete = lambda request: (inner(request), stop(ks, aid))[0]
        got.append(call(ctx))
    rec = at_day(s, clock, 0, agent)[0]
    assert (rec.code, rec.detail, got) == (*reported, []) and rec.cost > 0


@pytest.mark.parametrize("how", STOPS)
def test_a_stop_between_the_claim_and_the_start_starts_nothing(how):
    s, clock, events, _, ks = make()
    aid = gateway_agent_id(s.create(OWNER, **RICH).id)
    stop, reported = STOPS[how]
    factory, ran = s._factory, []
    s._factory = lambda p, b: (factory(p, b), stop(ks, aid))[0]
    rec = at_day(s, clock, 0, ran.append)[0]
    assert (rec.outcome, rec.code, rec.detail, rec.cost, ran) == ("failed", *reported, 0, [])
    assert [e["type"] for e in runs(events)] == ["agent.run_failed"]


def test_a_stop_is_final_for_its_run_and_is_never_counted_as_the_schedules_failure():
    s, clock, events, ports, ks = make()
    sch = s.create(OWNER, **RICH)

    def stubborn(ctx):
        call(ctx)
        ks.engage("platform")
        with pytest.raises(ScheduleRefused):
            call(ctx)
        ks.release("platform")                                        # switched on again while the run is open
        for step in (lambda: call(ctx), lambda: ctx.draft("customer_note.create", {})):
            with pytest.raises(ScheduleRefused) as ei:
                step()
            assert ei.value.code == "kill_switch_engaged"
        if clock.t > 1000:
            raise RuntimeError("the agent hides the stop behind its own error")
    for day in range(S.MAX_FAILURES + 1):
        rec = at_day(s, clock, day, stubborn)[0]
        assert (rec.outcome, rec.code, rec.detail) == ("failed", "kill_switch_engaged", "engaged")
        assert len(ports[-1].events) == 1
    assert s.get(OWNER, sch.id).active and not of(events, "agent.schedule_suspended")
    assert at_day(s, clock, S.MAX_FAILURES + 1)[0].outcome == "completed", "the next slot runs"


def test_a_stop_seen_by_one_thread_of_a_run_is_not_undone_by_a_slower_lookup():
    class Interleaved(FakeKillSwitch):
        def engaged(self, tenant_id, agent_id):
            if not self.seen:
                self.seen.append(1)
                self.engage("platform")
                gate.check(0)                                         # the other thread's lookup, which sees the stop
                return False                                          # this one was answered before the switch
            return super().engaged(tenant_id, agent_id)
    ks = Interleaved()
    ks.seen = []
    gate = RunGate(ks, "t_a", "agent_1")
    assert gate.check(0) == ("kill_switch_engaged", "engaged")


@pytest.mark.parametrize("level", K.LEVELS)
@pytest.mark.parametrize("held", [None, "false", "", 0, 1, {}, {"engaged": False}, []])
def test_only_a_plain_false_at_every_level_lets_a_run_start(level, held):
    s, clock, events, ports, ks = make()
    aid = gateway_agent_id(s.create(OWNER, **RICH).id)
    ks.source.flags[ks.source.key(level, OWNER.tenant_id, aid)] = held
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, ports) == ("refused", "kill_switch_engaged", [])
    assert runs(events)[-1]["data"]["detail"] == "unreachable"
    with pytest.raises(K.KillSwitchUnreadable):
        ks.engaged(OWNER.tenant_id, aid)


@pytest.mark.parametrize("lookup", ["flag", "grant"])
def test_an_answer_that_comes_too_late_counts_as_switched_off(lookup, monkeypatch):
    s, clock, _, ports, ks = make()
    s.create(OWNER, **RICH)
    quick, asked = getattr(ks.source, lookup), []

    def slow(*args):
        asked.append(args[-1])
        time.sleep(0.5)
        return quick(*args)
    monkeypatch.setattr(ks.source, lookup, slow)
    monkeypatch.setattr(K, "LOOKUP_TIMEOUT_S", 0.2)
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, ports) == ("refused", "kill_switch_engaged", [])
    assert set(asked) == {0.2 / 4}, "the source is told how long it may take: a check asks four times"


def test_a_waiting_lookup_holds_up_no_schedule_change():
    s, clock, events, _, ks = make()
    sch = s.create(OWNER, **RICH)
    entered, go, quick, out = threading.Event(), threading.Event(), ks.source.flag, []

    def waiting(*args):
        entered.set()
        go.wait(10)
        return quick(*args)
    ks.source.flag = waiting
    clock.t = 1000
    tick = threading.Thread(target=lambda: out.extend(s.tick(digest_agent)), daemon=True)
    off = threading.Thread(target=lambda: s.disable(OWNER, sch.id), daemon=True)
    tick.start()
    assert entered.wait(5)
    off.start()
    off.join(5)
    held_up = off.is_alive()
    go.set()
    tick.join(5)
    assert not held_up and out == [] and runs(events) == [], "the schedule was disabled while its lookup waited"


def test_two_ticks_at_once_drop_a_killed_slot_once():
    s, clock, events, _, ks = make()
    s.create(OWNER, **RICH)
    ks.engage("platform")
    both, quick, out = threading.Barrier(2), ks.engaged, []
    ks.engaged = lambda *a: (both.wait(5), quick(*a))[1]              # both ticks look before either claims
    clock.t = 1000
    ticks = [threading.Thread(target=lambda: out.extend(s.tick(digest_agent)), daemon=True) for _ in range(2)]
    [t.start() for t in ticks]
    [t.join(10) for t in ticks]
    assert [r.code for r in out] == ["kill_switch_engaged"] and len(runs(events)) == 1


# -- a revoked, expired or unreadable grant runs nothing ---------------------------------------------------------------
OK = Grant("t_acme", "", 1, True, 10 ** 9)


@pytest.mark.parametrize("change,detail", [
    ({"active": False}, "revoked"), ({"expires_at": 1000}, "expired"), (None, "missing"),
    ({"tenant_id": "t_beta"}, "unreachable"), ({"agent_id": "agent_other"}, "unreachable"),
    ({"version": 0}, "unreachable"), ({"version": True}, "unreachable"), ({"active": 1}, "unreachable"),
    ({"active": "true"}, "unreachable"), ({"expires_at": None}, "unreachable"), ({"expires_at": math.inf}, "unreachable"),
    (dataclasses.asdict, "unreachable"), (lambda grant: 1 / 0, "unreachable")])
def test_without_a_good_grant_the_slot_is_dropped(change, detail):
    s, clock, events, ports, ks = make()
    sch = s.create(OWNER, **RICH)
    key = (OWNER.tenant_id, gateway_agent_id(sch.id))
    good, held = dataclasses.replace(OK, agent_id=key[1]), ks.source.grant
    ks.source.grant = lambda *_: (change(good) if callable(change) else
                                  change and dataclasses.replace(good, **change))
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, ports) == ("refused", "grant_not_active", []) and "grant_not_active" in CODES
    data = runs(events)[-1]["data"]
    assert (data["code"], data["detail"]) == ("grant_not_active", detail)
    ks.source.grant, ks.source.grants[key] = held, dataclasses.replace(good, version=2)
    assert at_day(s, clock, 0) == [] and at_day(s, clock, 1)[0].outcome == "completed", "dropped, and renewal restores"


class Alike(str):
    """A text that claims to equal every other one."""
    def __eq__(self, other):
        return True
    __hash__ = str.__hash__


@pytest.mark.parametrize("field,value", [("tenant_id", "t_beta"), ("agent_id", "agent_other")])
def test_a_grant_whose_ids_only_claim_to_match_is_no_grant(field, value):
    s, clock, _, ports, ks = make()
    aid = gateway_agent_id(s.create(OWNER, **RICH).id)
    key = (OWNER.tenant_id, aid)
    ks.source.grants[key] = dataclasses.replace(ks.source.grant(*key, 1), **{field: Alike(value)})
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, ports) == ("refused", "grant_not_active", [])


@pytest.mark.parametrize("step", ["complete", "draft", "end"])
def test_a_clock_earlier_than_the_runs_start_stops_the_run(step):
    s, clock, _, ports, ks = make()
    sch = s.create(OWNER, **RICH)
    after = []

    def agent(ctx):
        call(ctx)
        ctx.draft("customer_note.create", {"text": "x"})
        clock.t = 999
        if step != "end":
            call(ctx) if step == "complete" else ctx.draft("customer_note.create", {"text": "y"})
            after.append("went on")
    rec = at_day(s, clock, 0, agent)[0]
    assert (rec.outcome, rec.code, rec.drafts, after) == ("failed", "clock_fault", (), []) and rec.cost > 0
    assert len(ports[0].events) == 1 and "clock_fault" not in S.SELF_CAUSED and s.get(OWNER, sch.id).active


def test_expiry_is_judged_when_the_run_starts_not_when_the_tick_began():
    s, clock, _, _, ks = make()
    first, second = s.create(OWNER, **RICH), s.create(OWNER, **RICH)
    regrant(ks, gateway_agent_id(second.id), expires_at=1300)
    ran = []

    def long_run(ctx):
        ran.append(ctx.run_id)
        clock.t += 400
    recs = {r.schedule_id: r for r in at_day(s, clock, 0, long_run)}
    assert recs[first.id].outcome == "completed" and len(ran) == 1
    assert (recs[second.id].code, recs[second.id].detail) == ("grant_not_active", "expired")


# -- what a stop tells, and to whom ------------------------------------------------------------------------------------
@pytest.mark.parametrize("how", [h for h in STOPS if h != "granted anew"])       # a new grant is good for a new run
def test_a_stop_is_told_before_the_budget_and_shows_no_spend(how):
    s, clock, events, _, ks = make()
    sch = s.create(OWNER, **SPEC)
    assert [at_day(s, clock, d)[0].outcome for d in (0, 1)] == ["completed"] * 2      # the third run has no budget
    stop, (code, detail) = STOPS[how]
    stop(ks, gateway_agent_id(sch.id))
    assert at_day(s, clock, 2)[0].code == code and s.get(OWNER, sch.id).active, "refused, not paused for its budget"
    data = runs(events)[-1]["data"]
    assert (data["code"], data["detail"]) == (code, detail) and not {"spent", "scope", "budget_kind"} & set(data)


def test_a_stop_is_recorded_once_without_inside_detail(caplog):
    s, clock, events, _, ks = make()
    s.create(OWNER, **RICH)

    def down(level, *_):
        if level == "tenant":
            raise ConnectionError("flag db 10.0.0.7: t_beta other_agent")
        return False
    ks.source.flag = down
    at_day(s, clock, 0)
    assert len(runs(events)) == 1 and runs(events)[0]["tenant_id"] == OWNER.tenant_id
    told = json.dumps(runs(events)) + caplog.text
    assert not [w for w in ("10.0.0.7", "t_beta", "other_agent", "ConnectionError", "platform") if w in told]


def test_two_tenants_with_the_same_agent_id_are_kept_apart():
    ks = FakeKillSwitch()
    a, b = (partial(lambda t: RunGate(ks, t, "agent_1").check(0), t) for t in ("t_a", "t_b"))
    ks.engage("agent", "t_a", "agent_1")
    assert a() == ("kill_switch_engaged", "engaged") and b() is None
    ks.release("agent", "t_a", "agent_1")
    ks.source.grants["t_a", "agent_1"] = Grant("t_a", "agent_1", 1, False, 10)
    assert a() == ("grant_not_active", "revoked") and b() is None
    ks.source.grants["t_b", "agent_1"] = ks.source.grants["t_a", "agent_1"]
    seen = b()
    ks.source.grants["t_b", "agent_1"] = None
    assert (seen, b()) == (("grant_not_active", "unreachable"), ("grant_not_active", "missing")), "a wrong one is no answer"


def test_the_scheduler_needs_the_grant_lookup_too():
    class FlagsOnly:
        def engaged(self, tenant_id, agent_id):
            return False
    with pytest.raises(TypeError):
        make(kill=FlagsOnly())


@pytest.mark.parametrize("how", STOPS)
@pytest.mark.parametrize("fault", ["agent", "port"])
def test_a_stop_that_no_step_saw_is_still_what_ended_the_run(how, fault):
    s, clock, events, ports, ks = make()
    aid = gateway_agent_id(s.create(OWNER, **RICH).id)
    stop, reported = STOPS[how]

    def broken(*_):
        stop(ks, aid)
        raise RuntimeError("no connection")

    def agent(ctx):
        call(ctx)
        if fault == "agent":
            broken()
        ports[0].complete = broken
        call(ctx)
    rec = at_day(s, clock, 0, agent)[0]
    assert (rec.outcome, rec.code, rec.detail, rec.drafts) == ("failed", *reported, ()) and rec.cost > 0
    assert [e["type"] for e in runs(events)] == ["agent.run_started", "agent.run_failed"]


def test_a_stop_that_no_step_saw_never_counts_toward_suspension():
    s, clock, events, _, ks = make()
    sch = s.create(OWNER, **RICH)

    def agent(ctx):
        ks.engage("platform")
        raise RuntimeError("the agent fails before its next step")
    for day in range(S.MAX_FAILURES + 1):
        assert at_day(s, clock, day, agent)[0].code == "kill_switch_engaged"
        ks.release("platform")
    assert s.get(OWNER, sch.id).active and not of(events, "agent.schedule_suspended")


def test_a_disable_during_the_last_lookup_delivers_no_drafts():
    s, clock, events, _, ks = make()
    sch = s.create(OWNER, **RICH)
    ended, quick = [], ks.source.flag

    def flag(*args):
        if ended:
            ended.clear()
            s.disable(OWNER, sch.id)
        return quick(*args)
    ks.source.flag = flag
    rec = at_day(s, clock, 0, lambda ctx: (digest_agent(ctx), ended.append(1)))[0]
    assert (rec.outcome, rec.code, rec.drafts) == ("failed", "schedule_changed", ()) and rec.cost > 0
    assert not of(events, "agent.tool_proposed", "agent.run_completed")
