"""OPR-013 (ADR-0064 item 10, ADR-0173, both Proposed): what the scheduler does for the process around it. A company whose
switch or grant gives no answer waits once in a tick, and an agent that keeps ending its process is told."""
import signal
import threading

import pytest

from runtime import kill_switch as K
from runtime import schedule as S
from runtime.kill_switch import FakeKillSwitch
from runtime.schedule import Principal, ScheduleRefused, gateway_agent_id
from runtime.schedule_store import ScheduleStore
from schedule_state import fails, rows
from schedule_worker import scheduler
from test_schedule import DAY, OWNER, SPEC, Clock, digest_agent

OTHER = Principal("t_beta", "u_9", ("sales",))
ROOM = SPEC | {"period_cap": 50_000}


@pytest.fixture
def world(monkeypatch):
    """Two agents or more of company A, one of company B; `hang` holds the agents whose lookup gets no answer."""
    monkeypatch.setattr(K, "LOOKUP_TIMEOUT_S", 1.0)       # an honest answer has to fit, on a slow machine too
    ks, go, asked, hang = FakeKillSwitch(), threading.Event(), [], set()
    real = ks.source.flag

    def flag(level, tenant_id, agent_id, timeout_s):
        if level == "platform":
            asked.append((tenant_id, agent_id))
            if agent_id in hang:
                go.wait(10)
        return real(level, tenant_id, agent_id, timeout_s)
    ks.source.flag = flag
    clock, alerts, events = Clock(0), [], []
    s = scheduler(ScheduleStore.in_memory(), clock, events, kill_switch=ks, on_alert=lambda *a: alerts.append(a))
    yield s, clock, ks, asked, hang, events, alerts
    go.set()


def ends(recs):
    return [(r.tenant_id, r.outcome, r.code, r.detail, len(r.drafts)) for r in recs]


NO = ("t_acme", "refused", "kill_switch_engaged", "unreachable", 0)
B_OK = ("t_beta", "completed", "", "", 1)


def test_a_company_without_an_answer_waits_once_and_the_other_works(world):
    s, clock, _, asked, hang, _, _ = world
    ours = [gateway_agent_id(s.create(OWNER, **ROOM).id) for _ in range(5)]
    s.create(OTHER, **ROOM)
    hang.update(ours)
    clock.t = 1000
    assert ends(s.tick(digest_agent)) == [NO] * 5 + [B_OK]
    assert [a for a in asked if a[0] == "t_acme"] == [("t_acme", ours[0])], "the other four are not even asked for"
    hang.clear()
    clock.t += DAY
    del asked[:]
    assert [e[1] for e in ends(s.tick(digest_agent))] == ["refused"] + ["completed"] * 5, "asked anew in the next tick"
    assert {a[1] for a in asked if a[0] == "t_acme"} == set(ours[1:]), "the old lookup still hangs: its agent alone"


def test_finished_drafts_of_a_company_that_fell_silent_are_withheld_without_a_lookup(world):
    s, clock, _, asked, hang, events, _ = world
    first, second = s.create(OWNER, **ROOM), s.create(OWNER, **ROOM)
    s.create(OTHER, **ROOM)
    hang.add(gateway_agent_id(second.id))
    clock.t = 1000
    recs = s.tick(digest_agent)
    assert ends(recs) == [("t_acme", "failed", "kill_switch_engaged", "unreachable", 0), NO, B_OK]
    waited = asked.index(("t_acme", gateway_agent_id(second.id)))
    assert ("t_acme", gateway_agent_id(first.id)) not in asked[waited:]
    assert [e["data"]["withheld"] for e in events if e["type"] == "agent.run_failed"] == [1]


@pytest.mark.parametrize("answer", ["yes", None, OSError("x")], ids=str)
def test_an_answer_that_makes_no_sense_concerns_one_agent_only(world, answer):
    s, clock, ks, _, _, _, _ = world
    first = s.create(OWNER, **ROOM)
    s.create(OWNER, **ROOM)
    real = ks.source.flag

    def flag(level, tenant_id, agent_id, timeout_s):
        if agent_id != gateway_agent_id(first.id):
            return real(level, tenant_id, agent_id, timeout_s)
        if isinstance(answer, Exception):
            raise answer
        return answer
    ks.source.flag = flag
    clock.t = 1000
    assert [e[1] for e in ends(s.tick(digest_agent))] == ["refused", "completed"]


def test_a_store_that_gives_up_in_time_counts_as_no_answer(world):
    s, clock, ks, _, _, _, _ = world
    for _ in range(3):
        s.create(OWNER, **ROOM)
    tried = []

    def grant(tenant_id, agent_id, timeout_s):
        tried.append(agent_id)
        raise TimeoutError
    ks.source.grant = grant
    clock.t = 1000
    assert {e[1] for e in ends(s.tick(digest_agent))} == {"refused"} and len(tried) == 1


# -- an agent that keeps ending its process ------------------------------------------------------------------------------
def stop_signal(s):
    def agent(ctx):
        s.announce_stop()
        raise SystemExit
    return agent


def test_the_third_run_in_a_row_that_ended_with_its_process_is_an_alert(world):
    s, clock, _, _, _, events, alerts = world
    sch = s.create(OWNER, **ROOM)
    told = []
    for day, agent in enumerate([stop_signal(s), stop_signal(s), digest_agent] + [stop_signal(s)] * 4):
        s._stopping, clock.t = False, 1000 + day * DAY                # each time a new process
        try:
            s.tick(agent)
        except SystemExit:
            pass
        told.append(len(alerts))
    assert told == [0, 0, 0, 0, 0, 1, 2] and set(alerts) == {("runs_interrupted", "t_acme", sch.id)}
    assert s.get(OWNER, sch.id).active, "nobody knows that it is the agent's fault"


def test_a_run_that_was_lost_with_its_worker_counts_too(world):
    s, clock, _, _, _, _, alerts = world
    sch = s.create(OWNER, **ROOM)
    with s._store.tx() as db:
        db.mark(sch, 99, clock.t)                                     # nothing else is due
    for n in range(3):
        with s._store.tx() as db:
            db.open_run(sch, f"srun_{sch.id}_v1_{100 + n}", 100 + n, clock.t + 900)
        clock.t += 1000
        s.tick(lambda ctx: None)
        assert alerts == ([] if n < 2 else [("runs_interrupted", "t_acme", sch.id)])


def test_a_ctrl_c_during_the_last_look_of_a_failed_run_counts_too(world):
    s, clock, ks, _, _, _, _ = world
    sch = s.create(OWNER, **ROOM)

    def agent(ctx):
        ks.engaged = lambda *a: signal.raise_signal(signal.SIGINT)
        raise RuntimeError("its own failure")
    clock.t = 1000
    with pytest.raises(KeyboardInterrupt):
        s.tick(agent)
    with s._store.tx() as db:
        assert db.count_interrupted(sch, True) == 2


def test_what_others_had_finished_is_handed_over_before_a_stop_ends_the_tick(world):
    s, clock, _, _, _, events, _ = world
    first, second = s.create(OWNER, **ROOM), s.create(OTHER, **ROOM)
    s.create(OWNER, **ROOM)
    handed = []

    def agent(ctx):
        if ctx.caller()["tenant_id"] == "t_beta":
            stop_signal(s)(ctx)
        digest_agent(ctx)

    def hand_over(rec):
        handed.append((rec.schedule_id, rec.outcome, len(rec.drafts)))
        return len(rec.drafts), rec.code, rec.detail
    clock.t = 1000
    with pytest.raises(SystemExit):
        s.tick(agent, hand_over)
    assert handed == [(first.id, "completed", 1)], "the cut one has nothing, and the third never started"
    assert [e["subject"] for e in events if e["data"].get("detail") == "interrupted"] == [second.id]


def test_a_stop_while_a_notice_is_sent_between_two_runs_loses_no_finished_draft(world):
    s, clock, _, _, _, _, _ = world
    first, _ = s.create(OWNER, **ROOM), s.create(OTHER, **ROOM)
    handed = []

    def cut(now):
        s.announce_stop()
        raise SystemExit
    s._send_notices, clock.t = cut, 1000
    with pytest.raises(SystemExit):
        s.tick(digest_agent, lambda rec: (handed.append((rec.schedule_id, len(rec.drafts))), 1, "", "")[1:])
    assert handed == [(first.id, 1)]


@pytest.mark.parametrize("where", ["look", "keeping", "after"])
def test_finished_drafts_that_a_stop_leaves_behind_are_in_the_audit(world, where):
    """Three finished runs. The stop comes while their owners' roles are looked at, while the second is handed over, or
    when all are handed over."""
    s, clock, _, _, _, events, _ = world
    runs, handed = [s.create(who, **ROOM).id for who in (OWNER, OWNER, OTHER)], []

    def stop(*_):
        s.announce_stop()
        raise SystemExit

    def hand_over(rec):
        if where == "keeping" and rec.schedule_id == runs[1]:
            stop()
        handed.append(rec.schedule_id)
        return len(rec.drafts), "", ""
    if where == "look":
        s._last_look = stop
    if where == "after":
        s._hold_back = stop
    clock.t = 1000
    with pytest.raises(SystemExit):
        s.tick(digest_agent, hand_over)
    left = {e["subject"]: (e["data"]["code"], e["data"]["detail"], e["data"].get("withheld")) for e in events
            if e["type"] == "agent.run_failed"}
    gone = ("run_failed", "interrupted", 1)
    assert (handed, left) == {
        "look": ([], dict.fromkeys(runs, gone)),
        "keeping": (runs[:1], {runs[1]: gone[:2] + (None,), runs[2]: gone}),       # nobody knows whether the host kept it
        "after": (runs, {})}[where]
    assert fails(s) == {} and [r for r in rows(s, "SELECT reason FROM notice")] == []


def test_the_host_sees_which_runs_are_open(world):
    s, clock, _, _, _, _, _ = world
    first, second, seen = s.create(OWNER, **ROOM), s.create(OTHER, **ROOM), []
    clock.t = 1000
    s.tick(lambda ctx: seen.append(s.open_runs()))
    assert seen == [(("t_acme", first.id),), (("t_beta", second.id),)] and s.open_runs() == ()
    with pytest.raises(ScheduleRefused):
        s.get(OTHER, first.id)
    assert S.MAX_INTERRUPTED == 3
