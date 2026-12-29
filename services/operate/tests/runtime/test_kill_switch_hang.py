"""OPR-013: a kill-switch source that never answers, answers late or breaks stops its own agent and holds up nothing
else (ADR-0064 item 10, Proposed; ALP-036)."""
import logging
import signal
import threading
import time

import pytest

from runtime import kill_switch as K
from runtime.kill_switch import FakeKillSwitch, RunGate
from runtime.schedule import Principal, ScheduleRefused, gateway_agent_id
from schedule_state import fails
from test_schedule import OWNER, call, digest_agent
from test_schedule_kill import RICH, at_day, make, of, runs

OTHER = Principal("t_beta", "u_2", ("sales",))
NO_ANSWER = ("kill_switch_engaged", "unreachable")
NOTE = ("customer_note.create", {"text": "x"})


class Hang:
    """While `on`, a lookup of `agent` reads the store and then keeps its answer until `go`."""

    def __init__(self, ks, lookup, agent, on):
        self.entered, self.go, self.calls, self.on = threading.Event(), threading.Event(), 0, on
        quick = getattr(ks.source, lookup)

        def held(*args):
            answer = quick(*args)
            if self.on and args[-2] == agent:
                self.calls += 1
                self.daemon = threading.current_thread().daemon
                self.entered.set()
                self.go.wait(20)
            return answer
        setattr(ks.source, lookup, held)


@pytest.fixture
def hang(monkeypatch):
    monkeypatch.setattr(K, "LOOKUP_TIMEOUT_S", 0.5)
    made = []

    def start(ks, agent, lookup="flag", on=True):
        made.append(Hang(ks, lookup, agent, on))
        return made[-1]
    yield start
    [h.go.set() for h in made]


def at_once(*jobs):
    """Each job in a thread of its own: a wait without end fails the test and does not hold up the suite."""
    out = [[] for _ in jobs]
    threads = [threading.Thread(target=lambda j=j, o=o: o.append(j()), daemon=True) for j, o in zip(jobs, out)]
    [t.start() for t in threads]
    [t.join(8) for t in threads]
    assert all(out), "still waiting for the source"
    return [o[0] for o in out]


def in_time(job, *args):
    return at_once(lambda: job(*args))[0]


def returned(ks):
    """Wait until no lookup is running any more."""
    with ks._turn:
        assert ks._turn.wait_for(lambda: not ks._open, 8)


def errors(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


def three(s):
    """Three schedules of two tenants; the middle one is the one whose source misbehaves."""
    return [s.create(who, **RICH).id for who in (OWNER, OWNER, OTHER)]


def outcomes(recs):
    return {r.schedule_id: (r.outcome, r.code) for r in recs}


@pytest.mark.parametrize("lookup", ["flag", "grant"])
def test_a_source_that_never_answers_stops_its_agent_and_for_one_tick_its_company(lookup, hang, caplog):
    """The wait of the first day costs the company its other drafts of that tick (ADR-0064 item 10). After that the
    agent is refused without a wait, and the other one works."""
    s, clock, events, _, ks = make()
    first, stuck, last = three(s)
    h = hang(ks, gateway_agent_id(stuck), lookup)
    done, dropped, withheld = ("completed", ""), ("refused", "kill_switch_engaged"), ("failed", "kill_switch_engaged")
    for day in range(3):
        assert outcomes(in_time(at_day, s, clock, day)) == {first: done if day else withheld, stuck: dropped, last: done}
    told = of(events, "agent.run_refused")
    assert [(e["subject"], e["data"]["code"], e["data"]["detail"]) for e in told] == [(stuck, *NO_ANSWER)] * 3
    assert h.calls == 1 and len(ks._open) == 1, "one thread is stuck, however many slots came due"
    assert h.daemon, "it does not hold up the end of the process"
    assert len(errors(caplog)) == 1 and gateway_agent_id(stuck) in errors(caplog)[0]
    assert "t_acme" not in caplog.text and s.get(OWNER, stuck).active
    h.go.set()
    returned(ks)
    assert outcomes(in_time(at_day, s, clock, 3)) == {first: done, stuck: done, last: done} and ks._open == {}


@pytest.mark.parametrize("step", ["complete", "reply", "draft", "end"])
def test_a_source_that_hangs_during_a_run_ends_it_and_frees_its_budget(step, hang):
    s, clock, events, ports, ks = make()
    sch = s.create(OWNER, **RICH)
    h = hang(ks, gateway_agent_id(sch.id), on=False)
    after = []

    def agent(ctx):
        call(ctx)
        ctx.draft(*NOTE)
        if step == "reply":
            inner = ports[0].complete
            ports[0].complete = lambda request: (inner(request), setattr(h, "on", True))[0]
        else:
            h.on = True
        if step != "end":
            ctx.draft(*NOTE) if step == "draft" else call(ctx)
            after.append("went on")
    rec = in_time(at_day, s, clock, 0, agent)[0]
    assert (rec.outcome, rec.code, rec.detail, rec.drafts, after) == ("failed", *NO_ANSWER, (), [])
    assert [e["type"] for e in runs(events)] == ["agent.run_started", "agent.run_failed"]
    assert rec.cost > 0 and s.period_spent(OWNER, sch.id) == rec.cost and s.period_held(OWNER, sch.id) == 0
    assert in_time(at_day, s, clock, 1)[0].code == "kill_switch_engaged" and h.calls == 1, "not an overlap"
    h.go.set()
    returned(ks)
    assert in_time(at_day, s, clock, 2)[0].outcome == "completed" and s.get(OWNER, sch.id).active


def test_an_answer_that_comes_after_all_is_never_used(hang, monkeypatch):
    ks = FakeKillSwitch()
    h = hang(ks, "agent_1")
    gate = RunGate(ks, "t_a", "agent_1")
    assert in_time(gate.check, 0) == NO_ANSWER
    monkeypatch.setattr(K, "LOOKUP_TIMEOUT_S", 60)
    assert in_time(RunGate(ks, "t_a", "agent_1").check, 0) == NO_ANSWER, "refused at once while the old one is stuck"
    assert in_time(RunGate(ks, "t_b", "agent_2").check, 0) is None
    ks.engage("platform")
    h.go.set()                                                        # the stuck lookup had read "not engaged"
    returned(ks)
    assert in_time(RunGate(ks, "t_a", "agent_1").check, 0) == ("kill_switch_engaged", "engaged"), "asked again"
    ks.release("platform")
    assert in_time(RunGate(ks, "t_a", "agent_1").check, 0) is None and gate.check(0) == NO_ANSWER


def test_a_late_not_engaged_does_not_let_a_stopped_run_go_on(hang):
    s, clock, _, ports, ks = make()
    h = hang(ks, gateway_agent_id(s.create(OWNER, **RICH).id), on=False)

    def stubborn(ctx):
        call(ctx)
        h.on = True
        with pytest.raises(ScheduleRefused):
            ctx.draft(*NOTE)
        h.go.set()
        returned(ks)
        for step in (lambda: call(ctx), lambda: ctx.draft(*NOTE)):
            with pytest.raises(ScheduleRefused):
                step()
    rec = in_time(at_day, s, clock, 0, stubborn)[0]
    assert (rec.outcome, rec.code, rec.detail, rec.drafts) == ("failed", *NO_ANSWER, ()) and len(ports[0].events) == 1


def test_two_ticks_at_once_leave_one_stuck_lookup_and_drop_the_slot_once(hang, caplog):
    s, clock, events, _, ks = make()
    h = hang(ks, gateway_agent_id(s.create(OWNER, **RICH).id))
    both, look = threading.Barrier(2), ks.engaged
    ks.engaged = lambda *ids: (both.wait(5), look(*ids))[1]
    clock.t = 1000
    recs = sum(at_once(*[lambda: s.tick(digest_agent)] * 2), [])
    assert [(r.outcome, r.code) for r in recs] == [("refused", "kill_switch_engaged")] and len(runs(events)) == 1
    assert h.calls == 1 and len(errors(caplog)) == 1


def test_two_lookups_of_one_agent_take_turns_and_each_reads_for_itself(hang, monkeypatch):
    ks = FakeKillSwitch()
    h = hang(ks, "agent_1")
    monkeypatch.setattr(K, "LOOKUP_TIMEOUT_S", 5)

    def second():
        assert h.entered.wait(5)
        ks.engage("platform")                                         # after the first lookup read its flag
        threading.Timer(0.2, lambda: (seen.append(h.calls), h.go.set())).start()
        return ks.engaged("t_a", "agent_1")
    seen = []
    assert at_once(lambda: ks.engaged("t_a", "agent_1"), second) == [False, True]
    assert seen == [1] and ks._open == {}, "the second waited for its turn"


class Cancelled(BaseException):
    pass


@pytest.mark.parametrize("error", [SystemExit, KeyboardInterrupt, GeneratorExit, Cancelled])
def test_whatever_a_source_raises_stops_only_its_own_agent(error):
    s, clock, events, _, ks = make()
    first, broken, last = three(s)
    quick = ks.source.flag

    def flag(level, tenant_id, agent_id, timeout_s):
        if agent_id == gateway_agent_id(broken):
            raise error("flag store")
        return quick(level, tenant_id, agent_id, timeout_s)
    ks.source.flag = flag
    done = ("completed", "")
    assert outcomes(at_day(s, clock, 0)) == {first: done, broken: ("refused", "kill_switch_engaged"), last: done}
    assert of(events, "agent.run_refused")[0]["data"]["detail"] == "unreachable" and ks._open == {}


def test_a_stop_signal_ends_a_run_that_waits_for_the_source(hang, monkeypatch):
    s, clock, events, _, ks = make()
    sch = s.create(OWNER, **RICH)
    h = hang(ks, gateway_agent_id(sch.id), on=False)
    monkeypatch.setattr(K, "LOOKUP_TIMEOUT_S", 60)

    def agent(ctx):
        call(ctx)
        h.on = True
        ctx.draft(*NOTE)

    hit = threading.Event()

    def interrupt(*_):
        if not hit.is_set():  # raise once, however often it is sent
            hit.set()
            s.announce_stop()
            raise KeyboardInterrupt
    old = signal.signal(signal.SIGUSR1, interrupt)
    main, began = threading.main_thread().ident, time.monotonic()

    def send():
        if h.entered.wait(5):
            while not hit.is_set():  # one signal can land just before the wait
                signal.pthread_kill(main, signal.SIGUSR1)
                hit.wait(0.05)
    sender = threading.Thread(target=send, daemon=True)
    sender.start()
    try:
        with pytest.raises(KeyboardInterrupt):
            at_day(s, clock, 0, agent)
    finally:
        hit.set()
        sender.join(5)  # no signal once the old handler is back
        signal.signal(signal.SIGUSR1, old)
    assert time.monotonic() - began < 15 and h.calls == 1, "it does not wait, and nothing is looked up again"
    assert runs(events)[-1]["type"] == "agent.run_failed" and s.period_held(OWNER, sch.id) == 0
    assert s.period_spent(OWNER, sch.id) > 0
    h.go.set()
    returned(ks)


def test_no_thread_for_a_lookup_counts_as_switched_off_and_blocks_nothing_later(monkeypatch):
    class NoThread(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")
    ks = FakeKillSwitch()
    with monkeypatch.context() as m:
        m.setattr(K.threading, "Thread", NoThread)
        assert RunGate(ks, "t_a", "agent_1").check(0) == NO_ANSWER
    assert ks._open == {} and RunGate(ks, "t_a", "agent_1").check(0) is None


@pytest.mark.parametrize("started", [False, True])
def test_a_stop_signal_while_a_lookup_starts_leaves_its_agent_free(started, monkeypatch):
    class CutOff(threading.Thread):
        def start(self):
            if started:
                super().start()
                threads.append(self)
            raise KeyboardInterrupt
    ks, asked, threads = FakeKillSwitch(), [], []
    quick = ks.source.flag
    ks.source.flag = lambda *args: (asked.append(args), quick(*args))[1]
    with monkeypatch.context() as m:
        m.setattr(K.threading, "Thread", CutOff)
        with pytest.raises(KeyboardInterrupt):
            ks.engaged("t_a", "agent_1")
    [t.join(5) for t in threads]
    assert asked == [] and ks._open == {}, "a thread that did start asks nothing: the next lookup may be running"
    assert RunGate(ks, "t_a", "agent_1").check(0) is None and len(asked) == 3


def test_the_times_the_source_is_told_add_up_to_what_one_check_may_take():
    ks, told = FakeKillSwitch(), []
    for lookup in ("flag", "grant"):
        quick = getattr(ks.source, lookup)
        setattr(ks.source, lookup, lambda *args, quick=quick: (told.append(args[-1]), quick(*args))[1])
    assert RunGate(ks, "t_a", "agent_1").check(0) is None
    assert len(told) == 4 and min(told) > 0 and sum(told) == pytest.approx(K.LOOKUP_TIMEOUT_S)


def test_answers_that_are_late_only_together_count_as_switched_off(monkeypatch):
    monkeypatch.setattr(K, "LOOKUP_TIMEOUT_S", 0.6)
    ks = FakeKillSwitch()
    flag, grant = ks.source.flag, ks.source.grant
    ks.source.flag = lambda *args: (time.sleep(0.4 if args[0] == "platform" else 0), flag(*args))[1]
    ks.source.grant = lambda *args: (time.sleep(0.4), grant(*args))[1]
    assert RunGate(ks, "t_a", "agent_1").check(0) == NO_ANSWER


@pytest.mark.parametrize("error", [KeyboardInterrupt, Cancelled])
def test_a_stop_signal_during_the_look_after_a_failure_still_records_the_end_of_the_run(error, monkeypatch):
    s, clock, events, _, ks = make()
    sch = s.create(OWNER, **RICH)

    def interrupt(*_):
        raise error

    def agent(ctx):
        call(ctx)
        monkeypatch.setattr(ks, "engaged", interrupt)
        raise RuntimeError("the agent's own error")
    with pytest.raises(error):
        at_day(s, clock, 0, agent)
    assert [e["type"] for e in runs(events)] == ["agent.run_started", "agent.run_failed"]
    assert s.period_held(OWNER, sch.id) == 0 and s.period_spent(OWNER, sch.id) > 0
    assert sch.id not in fails(s)                                     # it may have been a stop: not counted
