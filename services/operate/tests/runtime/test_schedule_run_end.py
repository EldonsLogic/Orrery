"""OPR-013 (ADR-0064 items 2, 5 and 7, Proposed): how a run ends. Work that an agent leaves running gets no draft and no
model call through any more, a call still out costs the full hold and holds up nobody, and a Ctrl-C ends the run and the
program."""
import _thread
import os
import signal
import threading
import types

import pytest

from runtime import schedule as S
from schedule_state import fails
from test_schedule import OWNER, call, digest_agent, refused
from test_schedule_edges import DONE, NOTE, OTHER, tick_on, told
from test_schedule_kill import RICH, at_day, make, of, runs

WAIT = 10                                   # seconds: only a broken build waits this long
REFUSED = ("ScheduleRefused", "run_failed")
CAP = RICH["run_cap"]


def how_it_failed(events):
    return [(e["data"]["code"], e["data"]["detail"]) for e in of(events, "agent.run_failed")]


# -- work an agent leaves running --------------------------------------------------------------------------------------
class Left(threading.Thread):
    """One step in a thread of the agent; `said` is what it got back."""

    def __init__(self, step):
        super().__init__(daemon=True)
        self.step, self.said = step, None
        self.start()

    def run(self):
        try:
            self.step()
            self.said = "done"
        except Exception as exc:
            self.said = type(exc).__name__, getattr(exc, "code", None)


class Slow(dict):
    """What an agent hands over; reading it starts (`began`) and then takes until `go`."""

    def __init__(self, go, values):
        super().__init__(values)
        self.go, self.began = go, threading.Event()

    def items(self):
        self.began.set()
        self.go.wait(WAIT)
        return super().items()


def leave_a_draft(ctx, go):
    args = Slow(go, {"text": "late"})
    thread = Left(lambda: ctx.draft(NOTE[0], args))
    assert args.began.wait(WAIT)
    return thread


def leave_a_call(ctx, go):
    began = []

    def complete(request):
        began.append(Slow(go, request["blocks"][0]))
        ready.set()
        return ctx.complete(dict(request, blocks=began))
    ready = threading.Event()
    thread = Left(lambda: call(types.SimpleNamespace(run_id=ctx.run_id, caller=ctx.caller, complete=complete)))
    assert ready.wait(WAIT) and began[0].began.wait(WAIT)
    return thread


@pytest.mark.parametrize("moment", ["agent.tool_proposed", "agent.run_completed"])
def test_no_draft_gets_in_while_the_end_of_its_run_is_audited(moment):
    """The audit store is slow, and the step ends meanwhile: refused, not waiting for the store."""
    s, clock, events, _, _ = make()
    s.create(OWNER, **RICH)
    go, left, meanwhile = threading.Event(), [], []

    def emit(record):
        events.append(record)
        if record["type"] == moment and not go.is_set():
            go.set()
            left[0].join(WAIT)
            meanwhile.append(left[0].said)
    s._emit = emit

    def agent(ctx):
        left.append(leave_a_draft(ctx, go))
        digest_agent(ctx)
    rec = at_day(s, clock, 0, agent)[0]
    assert rec.outcome == "completed" and [d["args"] for d in rec.drafts] == [{"text": "follow up"}]
    assert len(of(events, "agent.tool_proposed")) == 1 == of(events, "agent.run_completed")[0]["data"]["drafts"]
    assert meanwhile == [REFUSED]


def test_no_model_call_goes_out_once_the_agent_has_returned():
    s, clock, _, ports, _ = make()
    sch = s.create(OWNER, **RICH)
    go, left = threading.Event(), []
    rec = at_day(s, clock, 0, lambda ctx: left.append(leave_a_call(ctx, go)))[0]
    go.set()
    left[0].join(WAIT)
    assert (rec.outcome, rec.cost, s.period_spent(OWNER, sch.id)) == ("completed", 0, 0)
    assert ports[0].events == [] and left[0].said == REFUSED


def hang(port, where, out, go):
    """The port's next call says `out` and waits for `go`: before it answers, or while its cost is read after that."""
    inner, ended = port.complete, []

    def wait():
        out.set()
        go.wait(WAIT)

    def complete(request):
        if where == "in the port":
            wait()
        reply = inner(request)
        ended.append(1)
        return reply

    def events(self):
        if where == "while its cost is read" and ended:
            wait()
        return self.__dict__["events"]
    port.complete, port.__class__ = complete, type("Hangs", (type(port),), {"events": property(events)})


@pytest.mark.parametrize("where", ["in the port", "while its cost is read"])
@pytest.mark.parametrize("outcome", ["completed", "failed"])
def test_a_call_still_out_when_the_agent_ends_costs_the_full_hold_and_holds_up_nobody(outcome, where):
    """Nobody knows yet what it cost, so there is no draft either, whatever the agent made of it."""
    s, clock, events, ports, _ = make()
    first, second = s.create(OWNER, **RICH), s.create(OTHER, **RICH)
    go, out, left = threading.Event(), threading.Event(), []

    def agent(ctx):
        if second.id in ctx.run_id:
            return digest_agent(ctx)
        hang(ports[-1], where, out, go)
        left.append(Left(lambda: call(ctx)))
        assert out.wait(WAIT)
        ctx.draft(*NOTE)
        if outcome == "failed":
            raise RuntimeError("gave up")
    recs = at_day(s, clock, 0, agent)
    assert left[0].is_alive(), "a call that hangs does not hang the tick"
    assert (recs[0].cost, recs[0].drafts, told(recs)) == (CAP, (), {first.id: ("failed", S.NO_COST[0], 0), second.id: DONE})
    ended = [e["data"] for e in of(events, "agent.run_failed")]
    assert [(d["code"], d["detail"], d["cost"]) for d in ended] == [(*S.NO_COST, CAP)] and fails(s) == {}
    assert (s.period_spent(OWNER, first.id), s.period_held(OWNER, first.id)) == (CAP, 0)
    go.set()
    left[0].join(WAIT)
    assert left[0].said == ("ScheduleRefused", "platform_unavailable"), "the reply comes too late"
    assert 0 < ports[0].events[-1]["data"]["cost_micro_usd"] < CAP
    assert s.period_spent(OWNER, first.id) == CAP, "settled once"


def test_a_call_that_ended_before_the_agent_did_costs_what_it_cost():
    s, clock, _, ports, _ = make()
    s.create(OWNER, **RICH)

    def agent(ctx):
        thread = Left(lambda: call(ctx))
        thread.join(WAIT)
        assert thread.said == "done"
    rec = at_day(s, clock, 0, agent)[0]
    assert 0 < rec.cost == sum(e["data"]["cost_micro_usd"] for e in ports[0].events) < CAP


def test_what_calls_of_several_threads_cost_is_all_counted():
    meet = threading.Barrier(2)

    class Meter(S._Meter):
        """Adding to `cost` is slow enough for the other thread to come between."""
        _cost = 0

        @property
        def cost(self):
            seen = self._cost
            try:
                meet.wait(0.3)
            except threading.BrokenBarrierError:
                pass
            return seen

        @cost.setter
        def cost(self, value):
            self._cost = value
    event = {"type": "meter.ai_usage", "tenant_id": "t_1", "correlation_id": "run_1", "data": {"cost_micro_usd": 5}}
    port, sch = types.SimpleNamespace(events=[event]), types.SimpleNamespace(tenant_id="t_1", run_cap=CAP)
    meter = Meter(port, sch, "run_1", S._TickTime(lambda: 0, 0), 0, None)
    threads = [Left(lambda: meter._attribute(0, True)) for _ in range(2)]
    for t in threads:
        t.join(WAIT)
    assert [t.said for t in threads] == ["done"] * 2 and meter._cost == 10


def test_the_lock_of_a_run_is_free_whenever_something_outside_it_is_asked():
    """The port, the audit, the switch, the clock and what the agent hands over may each hang: none may hold the lock
    that the end of the run needs."""
    s, clock, _, ports, ks = make()
    s.create(OWNER, **RICH)
    meters, asked = [], []

    def is_held(door):                                                # by this thread, or by the one that waits for this
        free = not door._is_owned() and door.acquire(blocking=False)
        if free:
            door.release()
        return not free

    def spied(what, inner):
        def spy(*args):
            asked.append((what, any(is_held(m._door) for m in meters)))
            return inner(*args)
        return spy
    s._emit, s._clock = spied("audit", s._emit), spied("clock", s._clock)
    ks.source.flag, ks.source.grant = spied("switch", ks.source.flag), spied("grant", ks.source.grant)

    class Read(dict):
        items = spied("the agent's data", dict.items)

    def agent(ctx):
        meters.append(next(iter(S._RUNS.values()))["complete"].__self__)
        ports[0].complete = spied("port", ports[0].complete)
        inner = ctx.complete
        ctx.complete = lambda r: inner(dict(r, blocks=[Read(b) for b in r["blocks"]]))
        call(ctx)
        ctx.draft(NOTE[0], Read(text="x"))
    assert at_day(s, clock, 0, agent)[0].outcome == "completed" and len(meters) == 1
    assert {what for what, _ in asked} == {"audit", "clock", "switch", "grant", "the agent's data", "port"}
    assert not [what for what, held in asked if held]


def test_a_step_from_inside_another_one_does_not_block_itself(monkeypatch):
    """Python may drop an object of the agent at any moment, also while the lock is held, and its `__del__` may draft.
    Here the limit on drafts stands for such an object: it is asked under the lock."""
    s, clock, _, _, _ = make()
    s.create(OWNER, **RICH)
    out, most = [], S.MAX_DRAFTS

    def agent(ctx):
        class Drafts:
            once = []

            def __le__(self, count):
                if not self.once:
                    self.once.append(1)
                    ctx.draft(NOTE[0], {"text": "inner"})
                return count >= most
        monkeypatch.setattr(S, "MAX_DRAFTS", Drafts())
        ctx.draft(NOTE[0], {"text": "outer"})
    tick = threading.Thread(target=lambda: out.extend(at_day(s, clock, 0, agent)), daemon=True)
    tick.start()
    tick.join(WAIT)
    assert not tick.is_alive() and [d["args"]["text"] for d in out[0].drafts] == ["inner", "outer"]


# -- Ctrl-C ------------------------------------------------------------------------------------------------------------
@pytest.fixture
def ctrl_c():
    """Python's own handler, as in a program that sets none (a test run in the background may have another)."""
    old = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield lambda: signal.raise_signal(signal.SIGINT)
    signal.signal(signal.SIGINT, old)


@pytest.mark.parametrize("then", ["lets it through", "swallows it", "raises its own error", "ends with another signal"])
def test_ctrl_c_stops_the_program_and_counts_against_no_agent(then, ctrl_c, caplog):
    s, clock, events, _, _ = make()
    first, second = s.create(OWNER, **RICH), s.create(OTHER, **RICH)

    def agent(ctx):
        call(ctx)
        try:
            ctrl_c()
        except KeyboardInterrupt:
            if then == "lets it through":
                raise
            if then == "raises its own error":
                raise RuntimeError("cleaning up failed")
            if then == "ends with another signal":
                raise SystemExit
    with pytest.raises((KeyboardInterrupt, SystemExit)):              # nobody called `announce_stop`
        at_day(s, clock, 0, agent)
    assert [(e["type"], e["subject"]) for e in runs(events)] == [("agent.run_started", first.id),
                                                                 ("agent.run_failed", first.id)]
    assert how_it_failed(events) == [("run_failed", "interrupted")]
    assert fails(s) == {} and s.period_held(OWNER, first.id) == 0 and s.period_spent(OWNER, first.id) > 0
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
    refused("platform_unavailable", at_day, s, clock, 1)              # the program is stopping: no further run starts


@pytest.mark.parametrize("when", ["in a later run", "while notices are sent", "in the last looks"])
def test_the_drafts_of_finished_runs_that_a_stop_loses_are_in_the_audit(when):
    """A stop during a later run or before it loses none of an earlier one: that is still handed over."""
    s, clock, events, _, ks = make()
    first, second = s.create(OWNER, **RICH), s.create(OTHER, **RICH)

    def stop(*_):
        s.announce_stop()
        raise SystemExit

    def agent(ctx):
        digest_agent(ctx)
        if when == "in a later run" and second.id in ctx.run_id:
            stop()
    if when == "while notices are sent":
        s._send_notices = stop
    if when == "in the last looks":
        s._send_notices = lambda now: setattr(s, "_last_look", stop)
    with pytest.raises(SystemExit):
        at_day(s, clock, 0, agent)
    lost = {e["subject"]: (e["data"]["code"], e["data"]["detail"], e["data"].get("withheld")) for e in of(events, "agent.run_failed")}
    gone = ("run_failed", "interrupted", 1)
    assert lost == {"in a later run": {second.id: gone[:2] + (None,)}, "while notices are sent": {},
                    "in the last looks": {first.id: gone, second.id: gone}}[when]
    assert fails(s) == {}


def test_a_tick_after_a_stop_says_that_nothing_runs_any_more():
    s, clock, events, _, _ = make()
    s.create(OWNER, **RICH)
    s.announce_stop()
    with pytest.raises(S.ScheduleRefused) as no:
        at_day(s, clock, 0)
    assert (no.value.code, no.value.detail) == ("platform_unavailable", "stopping") and runs(events) == []


INTERRUPTS = {"raise_signal": lambda: signal.raise_signal(signal.SIGINT),
              "kill": lambda: os.kill(os.getpid(), signal.SIGINT),
              "interrupt_main": _thread.interrupt_main}               # no signal of the system, the same handler


@pytest.mark.parametrize("how", [*INTERRUPTS, "the host's own handler"])
@pytest.mark.parametrize("late", [False, True], ids=["in time", "after its time"])
def test_a_run_that_an_interrupt_ended_says_so_in_the_audit(how, late, ctrl_c):
    """Nobody can tell who sent it, so an agent that does this at every slot has to stand out in the audit."""
    s, clock, events, _, _ = make()
    s.create(OWNER, **RICH)

    def hosts(*_):
        s.announce_stop()
        raise SystemExit
    if how not in INTERRUPTS:
        signal.signal(signal.SIGINT, hosts)

    def agent(ctx):
        if late:
            clock.t += S.MAX_RUN_S + 1
            with pytest.raises(S.ScheduleRefused):
                ctx.draft(*NOTE)
        INTERRUPTS.get(how, ctrl_c)()
        threading.Event().wait(WAIT)                                  # the handler runs here at the latest
    with pytest.raises((KeyboardInterrupt, SystemExit)):
        at_day(s, clock, 0, agent)
    assert how_it_failed(events) == [("run_timeout" if late else "run_failed", "interrupted")] and fails(s) == {}


@pytest.mark.parametrize("where", ["the same thread", "another thread"])
def test_after_a_swallowed_ctrl_c_its_run_gets_no_further_step(where, ctrl_c):
    s, clock, _, ports, _ = make()
    s.create(OWNER, **RICH)
    said, sent = [], []

    def agent(ctx):
        inner = ports[0].complete
        ports[0].complete = lambda r: (sent.append(1), inner(r))[1]
        call(ctx)
        try:
            ctrl_c()
        except KeyboardInterrupt:
            pass
        for step in (lambda: call(ctx), lambda: ctx.draft(*NOTE), lambda: call(ctx)):
            if where == "another thread":
                thread = Left(step)
                thread.join(WAIT)
                said.append(thread.said)
            else:
                with pytest.raises(S.ScheduleRefused) as refusal:
                    step()
                said.append(("ScheduleRefused", refusal.value.code))
    with pytest.raises(KeyboardInterrupt):
        at_day(s, clock, 0, agent)
    assert said == [REFUSED] * 3 and sent == [1]


def test_a_keyboard_interrupt_that_no_signal_caused_is_the_agents_own(ctrl_c):
    s, clock, _, _, _ = make()
    bad, good = s.create(OWNER, **RICH), s.create(OTHER, **RICH)

    def agent(ctx):
        digest_agent(ctx)
        if bad.id in ctx.run_id:
            raise KeyboardInterrupt
    for day in range(S.MAX_FAILURES):
        assert told(tick_on(s, clock, day, agent)) == {bad.id: ("failed", "run_failed", 0), good.id: DONE}
    assert not s.get(OWNER, bad.id).active


@pytest.mark.parametrize("own", [signal.SIG_IGN, lambda *_: None], ids=["ignored", "the host's"])
def test_a_handler_of_the_host_is_left_alone(own, ctrl_c):
    s, clock, _, _, _ = make()
    s.create(OWNER, **RICH)
    signal.signal(signal.SIGINT, own)
    seen = []
    assert at_day(s, clock, 0, lambda ctx: seen.append(signal.getsignal(signal.SIGINT)))[0].outcome == "completed"
    assert seen == [own] and signal.getsignal(signal.SIGINT) is own


def test_a_tick_outside_the_main_thread_leaves_ctrl_c_alone(ctrl_c):
    s, clock, _, _, _ = make()
    s.create(OWNER, **RICH)
    seen, out = [], []

    def agent(ctx):
        seen.append(signal.getsignal(signal.SIGINT))
        digest_agent(ctx)
    tick = threading.Thread(target=lambda: out.extend(at_day(s, clock, 0, agent)), daemon=True)
    tick.start()
    tick.join(10)
    assert [r.outcome for r in out] == ["completed"] and seen == [signal.default_int_handler]
