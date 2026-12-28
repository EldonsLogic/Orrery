"""OPR-013 (ADR-0064 items 4, 7 and 10, Proposed): what counts as a stop and what as the agent's own failure, and the
last look at a finished run's drafts before `tick` returns them."""
import math

import pytest

from runtime import schedule as S
from runtime.model_call_fake import ModelCallRefused
from runtime.schedule import CODES, Principal, ScheduleRefused, gateway_agent_id
from schedule_state import before_the_last_look, fails
from test_schedule import DAY, OWNER, call, digest_agent, refused
from test_schedule_kill import RICH, STOPS, at_day, make, of, regrant, runs

NOTE = ("customer_note.create", {"text": "x"})
OTHER = Principal("t_beta", "u_2", ("sales",))


# -- only the scheduler's own refusals carry a code out of a run -------------------------------------------------------
@pytest.mark.parametrize("own", [ScheduleRefused(c) for c in sorted(CODES)]
                         + [ModelCallRefused("call_1", "kill_switch_engaged", "platform")], ids=lambda e: e.code)
def test_a_refusal_the_agent_raises_itself_is_its_own_failure_and_counts(own):
    s, clock, events, _, _ = make()
    sch = s.create(OWNER, **RICH)

    def agent(ctx):
        call(ctx)
        raise own
    for day in range(S.MAX_FAILURES):
        rec = at_day(s, clock, day, agent)[0]
        assert (rec.outcome, rec.code, rec.detail) == ("failed", "run_failed", "") and rec.cost > 0
    assert {(e["data"]["code"], e["data"]["detail"]) for e in of(events, "agent.run_failed")} == {("run_failed", "")}
    assert not s.get(OWNER, sch.id).active, "paused after repeated failures, like any other error of the agent"


def test_a_stop_kept_from_an_earlier_run_does_not_stop_a_later_one():
    s, clock, _, _, ks = make()
    sch = s.create(OWNER, **RICH)
    kept = []

    def agent(ctx):
        if not kept:
            ks.engage("platform")
            try:
                call(ctx)
            except ScheduleRefused as exc:
                kept.append(exc)
        raise kept[0]
    assert at_day(s, clock, 0, agent)[0].code == "kill_switch_engaged"
    ks.release("platform")
    assert [at_day(s, clock, d, agent)[0].code for d in range(1, S.MAX_FAILURES + 1)] == ["run_failed"] * S.MAX_FAILURES
    assert not s.get(OWNER, sch.id).active


def test_a_refusal_of_a_step_keeps_its_code_when_the_agent_passes_it_on_later():
    s, clock, _, ports, _ = make()
    sch = s.create(OWNER, **RICH)

    def agent(ctx):
        ports[-1].complete, seen = lambda request: 1 / 0, []
        for _ in range(2):
            try:
                call(ctx)
            except ScheduleRefused as exc:
                seen.append(exc)
        raise seen[0]
    for day in range(S.MAX_FAILURES + 1):
        assert at_day(s, clock, day, agent)[0].code == "platform_unavailable"
    assert s.get(OWNER, sch.id).active, "an outage never counts"


class Loaded(dict):
    """Arguments whose copying raises what looks like a stop."""
    def __deepcopy__(self, memo=None):
        raise ScheduleRefused("kill_switch_engaged")
    items = __deepcopy__


@pytest.mark.parametrize("how,code,detail", [("tool", "tool_not_allowed", ""), ("arguments", "run_failed", ""),
                                             ("port", "port_refused", "budget_refused")])
def test_an_agent_cannot_turn_a_refusal_into_a_stop(how, code, detail):
    s, clock, events, ports, _ = make()
    sch = s.create(OWNER, **RICH)

    def refuse(request):
        raise ModelCallRefused("call_1", "budget_refused", "exceeded")

    def agent(ctx):
        ports[-1].complete = refuse
        try:
            if how == "port":
                call(ctx)
            ctx.draft(*(("not.a.tool", {}) if how == "tool" else (NOTE[0], Loaded(NOTE[1]))))
        except (ScheduleRefused, ModelCallRefused) as exc:
            exc.code, exc.detail = "kill_switch_engaged", "engaged"
            raise
    for day in range(S.MAX_FAILURES):
        rec = at_day(s, clock, day, agent)[0]
        assert (rec.outcome, rec.code, rec.detail) == ("failed", code, detail)
        assert (runs(events)[-1]["data"]["code"], runs(events)[-1]["data"]["detail"]) == (code, detail)
    assert s.get(OWNER, sch.id).active is (how == "port"), "paused like after any other failure of its own"


@pytest.mark.parametrize("request_", [None, 5, {"blocks": [{"trust": "untrusted", "text": "x", "flags": 5}]}])
def test_a_request_that_cannot_be_read_is_the_agents_failure_and_costs_nothing(request_):
    s, clock, _, ports, _ = make()
    sch = s.create(OWNER, **RICH)
    for day in range(S.MAX_FAILURES):
        rec = at_day(s, clock, day, lambda ctx: ctx.complete(request_))[0]
        assert (rec.outcome, rec.code, rec.cost, ports[-1].events) == ("failed", "run_failed", 0, [])
    assert not s.get(OWNER, sch.id).active


# -- a stop signal: the program's own, or the agent's ------------------------------------------------------------------
@pytest.mark.parametrize("signal", S.HARD_STOP)
def test_an_agent_that_raises_a_stop_signal_fails_alone_and_is_paused(signal, caplog):
    s, clock, events, _, _ = make()
    first, bad, last = (s.create(who, **RICH) for who in (OWNER, OTHER, OWNER))

    def agent(ctx):
        digest_agent(ctx)
        if bad.id in ctx.run_id:
            raise signal
    for day in range(S.MAX_FAILURES):
        try:
            recs = {r.schedule_id: (r.outcome, r.code, len(r.drafts)) for r in at_day(s, clock, day, agent)}
        except S.HARD_STOP:
            pytest.fail("one agent ended the tick of all")            # raised on, it would end the test run too
        done = ("completed", "", 1)
        assert recs == {first.id: done, bad.id: ("failed", "run_failed", 0), last.id: done}
    assert not s.get(OTHER, bad.id).active and s.get(OWNER, first.id).active and s.get(OWNER, last.id).active
    assert of(events, "agent.schedule_suspended")[0]["data"]["reason"] == "repeated_failures"
    assert s.period_held(OTHER, bad.id) == 0 and s.period_spent(OTHER, bad.id) > 0
    assert signal.__name__ in caplog.text and bad.id in caplog.text, "an unannounced stop is told to the host"


@pytest.mark.parametrize("signal", S.HARD_STOP)
def test_a_program_told_to_stop_during_a_run_does_not_count_against_the_schedule(signal):
    s, clock, events, _, _ = make()
    sch = s.create(OWNER, **RICH)

    def broken(ctx):
        raise RuntimeError("the agent's own error")

    def agent(ctx):
        call(ctx)
        s.announce_stop()                                             # the host's signal handler
        raise signal
    for day in range(S.MAX_FAILURES - 1):
        at_day(s, clock, day, broken)
    with pytest.raises(signal):
        at_day(s, clock, S.MAX_FAILURES, agent)
    assert [e["type"] for e in runs(events)][-2:] == ["agent.run_started", "agent.run_failed"]
    assert s.get(OWNER, sch.id).active and fails(s)[sch.id] == S.MAX_FAILURES - 1
    assert s.period_held(OWNER, sch.id) == 0 and s.period_spent(OWNER, sch.id) > 0
    refused("platform_unavailable", at_day, s, clock, S.MAX_FAILURES + 1)     # no run starts once the host is stopping


def test_a_stop_the_host_only_announces_lets_the_open_run_end_and_starts_no_other():
    s, clock, events, _, _ = make()
    first, second = s.create(OWNER, **RICH), s.create(OWNER, **RICH)
    recs = at_day(s, clock, 0, lambda ctx: (digest_agent(ctx), s.announce_stop()))
    assert [(r.schedule_id, r.outcome, len(r.drafts)) for r in recs] == [(first.id, "completed", 1)]
    assert second.id not in {e["subject"] for e in runs(events)}, "its slot is not used up"


# -- a wrong time is final for its run ---------------------------------------------------------------------------------
def reads(s, clock):
    """The scheduler's clock raises while `clock.t` is an error type."""
    def now():
        if isinstance(clock.t, type):
            raise clock.t("no time")
        return clock.t
    s._clock = now


@pytest.mark.parametrize("reading,code", [(999, "clock_fault"), (1001 + S.MAX_RUN_S, "run_timeout"),
                                          (math.nan, "clock_fault"), (OSError, "clock_fault"),
                                          pytest.param(10 ** 400, "clock_fault", id="huge")])
@pytest.mark.parametrize("ends", ["returns", "raises", "is stopped"])
def test_a_run_does_not_go_on_when_the_clock_recovers(reading, code, ends):
    s, clock, _, ports, ks = make()
    reads(s, clock)
    sch = s.create(OWNER, **RICH)
    told = []

    def agent(ctx):
        call(ctx)
        ctx.draft(*NOTE)
        clock.t = reading
        for step in (lambda: ctx.draft(*NOTE), lambda: call(ctx), lambda: ctx.draft(*NOTE)):
            try:
                step()
            except ScheduleRefused as exc:
                told.append(exc.code)
            clock.t = 1000
        if ends == "is stopped":
            ks.engage("platform")
        if ends == "raises":
            raise RuntimeError("the agent hides the refusal behind its own error")
    rec = at_day(s, clock, 0, agent)[0]
    assert told == [code] * 3 and len(ports[0].events) == 1
    assert rec.code == ("kill_switch_engaged" if ends == "is stopped" else code)
    assert (rec.outcome, rec.drafts) == ("failed", ())
    assert rec.cost > 0 and sch.id not in fails(s)


@pytest.mark.parametrize("reading", [OSError, math.nan, None, pytest.param(10 ** 400, id="huge")])
def test_no_time_ends_a_run_and_never_counts(reading):
    s, clock, _, ports, _ = make()
    reads(s, clock)
    sch = s.create(OWNER, **RICH)
    s._market_for = lambda t: (setattr(clock, "t", reading), "SA")[1]         # before the model port is made
    assert at_day(s, clock, 0)[0].code == "clock_fault" and ports == []
    s._market_for = lambda t: "SA"
    for day in range(1, S.MAX_FAILURES + 1):
        rec = at_day(s, clock, day, lambda ctx: (setattr(clock, "t", reading), ctx.draft(*NOTE)))[0]
        assert (rec.outcome, rec.code) == ("failed", "clock_fault")
    assert s.get(OWNER, sch.id).active and sch.id not in fails(s)


# -- before the run starts ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("how", STOPS)
def test_a_stop_after_the_claim_makes_no_model_port(how):
    s, clock, events, ports, ks = make()
    aid = gateway_agent_id(s.create(OWNER, **RICH).id)
    stop, reported = STOPS[how]
    s._market_for, ran = lambda t: (stop(ks, aid), "SA")[1], []
    rec = at_day(s, clock, 0, ran.append)[0]
    assert (rec.outcome, rec.code, rec.detail, rec.cost, ports, ran) == ("failed", *reported, 0, [], [])
    assert [e["type"] for e in runs(events)] == ["agent.run_failed"], "a run that never started has only its end entry"


def test_the_time_the_model_port_takes_counts_toward_the_runs_limit():
    s, clock, _, _, _ = make()
    s.create(OWNER, **RICH)
    factory, ran = s._factory, []

    def slow(principal, budgets):
        clock.t += S.MAX_RUN_S + 1
        return factory(principal, budgets)
    s._factory = slow
    assert at_day(s, clock, 0, ran.append)[0].code == "run_timeout" and ran == []


def test_a_stopped_slot_is_dropped_also_while_the_run_before_is_open():
    s, clock, _, _, ks = make()
    s.create(OWNER, **RICH)
    inner = []

    def long_run(ctx):
        ks.engage("platform")
        inner.extend(at_day(s, clock, 1))
        ks.release("platform")
        clock.t = 1000                                                # back inside this run's deadline
    assert at_day(s, clock, 0, long_run)[0].outcome == "completed"
    assert [(r.outcome, r.code, r.slot) for r in inner] == [("refused", "kill_switch_engaged", 1)], "not an overlap"
    assert at_day(s, clock, 1) == [], "dropped, not run later"
    assert at_day(s, clock, 2)[0].outcome == "completed"


# -- the last look, just before `tick` returns -------------------------------------------------------------------------
@pytest.mark.parametrize("how", STOPS)
@pytest.mark.parametrize("during", ["a later run", "the notices"])
def test_a_stop_after_a_run_finished_withholds_its_drafts(how, during):
    s, clock, events, _, ks = make()
    first = s.create(OWNER, **RICH)
    stop, (code, detail) = STOPS[how]
    if during == "the notices":
        before_the_last_look(s, lambda: stop(ks, gateway_agent_id(first.id)))
    else:
        s.create(OWNER, **RICH)

    def agent(ctx):
        digest_agent(ctx)
        if first.id not in ctx.run_id:
            stop(ks, gateway_agent_id(first.id))
    rec = at_day(s, clock, 0, agent)[0]
    assert (rec.schedule_id, rec.outcome, rec.code, rec.detail, rec.drafts) == (first.id, "failed", code, detail, ())
    mine = [e for e in runs(events) if e["subject"] == first.id]
    assert [e["type"] for e in mine] == ["agent.run_started", "agent.tool_proposed", "agent.run_completed",
                                         "agent.run_failed"]
    data = mine[-1]["data"]
    assert (data["run_id"], data["code"], data["detail"], data["withheld"]) == (rec.run_id, code, detail, 1)
    assert "cost" not in data and rec.cost == mine[2]["data"]["cost"] > 0, "the cost is told once"
    assert mine[-1]["trace"]["model_id"] and s.get(OWNER, first.id).active and first.id not in fails(s)


def test_a_grant_that_runs_out_after_a_run_finished_withholds_its_drafts():
    s, clock, _, _, ks = make()
    first, second = s.create(OWNER, **RICH), s.create(OWNER, **RICH)
    regrant(ks, gateway_agent_id(first.id), expires_at=1300)

    def agent(ctx):
        digest_agent(ctx)
        clock.t += 400 if second.id in ctx.run_id else 0
    recs = at_day(s, clock, 0, agent)
    assert [(r.code, r.detail, len(r.drafts)) for r in recs] == [("grant_not_active", "expired", 0), ("", "", 1)]


@pytest.mark.parametrize("later", ["finishes", "fails", "runs out of time", "is settled", "gets its last look"])
def test_a_clock_that_jumps_back_does_not_revive_a_grant_that_ran_out(later):
    s, clock, _, _, ks = make()
    first, second = s.create(OWNER, **RICH), s.create(OWNER, **RICH)
    if later == "gets its last look":
        first, second = second, first                                 # the one looked at first reads the later time
    regrant(ks, gateway_agent_id(first.id), expires_at=1100)

    def agent(ctx):
        digest_agent(ctx)
        if first.id not in ctx.run_id and later in ("finishes", "fails", "runs out of time"):
            clock.t = 1200 if later != "runs out of time" else 1001 + S.MAX_RUN_S
            ctx.draft(*NOTE)
            if later == "fails":
                raise RuntimeError("after it read the time")

    def emit(record):
        if later == "is settled" and record["type"] == "agent.run_completed" and record["subject"] == second.id:
            clock.t = 1200                                            # only the settlement reads it

    def meanwhile():
        clock.t = 1001
        if later == "gets its last look":
            readings.append(1200)
    readings = []
    s._clock = lambda: readings.pop() if readings else clock.t
    s._emit = emit
    before_the_last_look(s, meanwhile)
    rec = next(r for r in at_day(s, clock, 0, agent) if r.schedule_id == first.id)
    assert (rec.outcome, rec.code, rec.detail, rec.drafts) == ("failed", "clock_fault", "", ())


@pytest.mark.parametrize("change", [lambda s, i: s.disable(OWNER, i), lambda s, i: s.update(OWNER, i, run_cap=1_500)],
                         ids=["disabled", "edited"])
def test_a_schedule_changed_after_its_run_finished_hands_over_no_drafts(change):
    s, clock, events, _, _ = make()
    first, second = s.create(OWNER, **RICH), s.create(OWNER, **RICH)
    before_the_last_look(s, lambda: change(s, first.id))
    recs = at_day(s, clock, 0)
    assert [(r.code, len(r.drafts)) for r in recs] == [("schedule_changed", 0), ("", 1)] and recs[0].outcome == "failed"
    data = of(events, "agent.run_failed")[0]["data"]
    assert (data["run_id"], data["code"], data["withheld"]) == (recs[0].run_id, "schedule_changed", 1)
    assert first.id not in fails(s)


@pytest.mark.parametrize("reading", [999, math.nan, None, pytest.param(10 ** 400, id="huge"), S.MAX_EPOCH_S + 1,
                                     OSError])
@pytest.mark.parametrize("stopped", [False, True])
def test_drafts_are_withheld_when_the_time_of_the_last_look_is_unknown(reading, stopped):
    s, clock, _, _, ks = make()
    reads(s, clock)
    s.create(OWNER, **RICH)

    def later():
        if stopped:
            ks.engage("platform")
        clock.t = reading
    before_the_last_look(s, later)
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, rec.drafts) == ("failed", "kill_switch_engaged" if stopped else "clock_fault", ())


def test_drafts_are_withheld_also_when_that_cannot_be_audited():
    s, clock, events, _, ks = make()
    s.create(OWNER, **RICH)
    before_the_last_look(s, lambda: ks.engage("platform"))

    def emit(record):
        if record["type"] == "agent.run_failed":
            raise OSError("audit store down")
        events.append(record)
    s._emit = emit
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, rec.detail, rec.drafts) == ("failed", "audit_unavailable", "kill_switch_engaged", ())


def test_a_finished_run_of_a_released_agent_keeps_its_drafts_while_another_is_stopped():
    s, clock, _, _, ks = make()
    first, second = s.create(OWNER, **RICH), s.create(OWNER, **RICH)
    before_the_last_look(s, lambda: ks.engage("agent", OWNER.tenant_id, gateway_agent_id(second.id)))
    recs = at_day(s, clock, 0)
    assert [(r.schedule_id, r.outcome, len(r.drafts)) for r in recs] == [(first.id, "completed", 1),
                                                                         (second.id, "failed", 0)]
