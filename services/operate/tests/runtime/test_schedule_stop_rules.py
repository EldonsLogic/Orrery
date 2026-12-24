"""OPR-013 (ADR-0064 items 4 and 10, Proposed): what counts as a stop and what as the agent's own failure, and the last
look at a finished run's drafts before `tick` returns them."""
import math

import pytest

from runtime import schedule as S
from runtime.model_call_fake import ModelCallRefused
from runtime.schedule import CODES, ScheduleRefused, gateway_agent_id
from test_schedule import DAY, OWNER, call, digest_agent
from test_schedule_kill import RICH, STOPS, at_day, make, of, regrant, runs

NOTE = ("customer_note.create", {"text": "x"})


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


@pytest.mark.parametrize("signal", S.HARD_STOP)
def test_a_program_told_to_stop_during_a_run_does_not_count_against_the_schedule(signal):
    s, clock, events, _, _ = make()
    sch = s.create(OWNER, **RICH)

    def agent(ctx):
        call(ctx)
        raise signal
    for day in range(S.MAX_FAILURES + 1):
        with pytest.raises(signal):
            at_day(s, clock, day, agent)
        assert [e["type"] for e in runs(events)][-2:] == ["agent.run_started", "agent.run_failed"]
    assert s.get(OWNER, sch.id).active and sch.id not in s._fails and s.period_held(OWNER, sch.id) == 0


# -- a wrong time is final for its run ---------------------------------------------------------------------------------
@pytest.mark.parametrize("reading,code", [(999, "clock_fault"), (1001 + S.MAX_RUN_S, "run_timeout"),
                                          (math.nan, "run_timeout")])
@pytest.mark.parametrize("ends", ["returns", "raises", "is stopped"])
def test_a_run_does_not_go_on_when_the_clock_recovers(reading, code, ends):
    s, clock, _, ports, ks = make()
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
    assert rec.cost > 0 and sch.id not in s._fails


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
        s._send_notices = lambda now: stop(ks, gateway_agent_id(first.id))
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
    assert mine[-1]["trace"]["model_id"] and s.get(OWNER, first.id).active and first.id not in s._fails


def test_a_grant_that_runs_out_after_a_run_finished_withholds_its_drafts():
    s, clock, _, _, ks = make()
    first, second = s.create(OWNER, **RICH), s.create(OWNER, **RICH)
    regrant(ks, gateway_agent_id(first.id), expires_at=1300)

    def agent(ctx):
        digest_agent(ctx)
        clock.t += 400 if second.id in ctx.run_id else 0
    recs = at_day(s, clock, 0, agent)
    assert [(r.code, r.detail, len(r.drafts)) for r in recs] == [("grant_not_active", "expired", 0), ("", "", 1)]


@pytest.mark.parametrize("reading", [999, math.nan, None, pytest.param(10 ** 400, id="huge"), S.MAX_EPOCH_S + 1,
                                     OSError])
@pytest.mark.parametrize("stopped", [False, True])
def test_drafts_are_withheld_when_the_time_of_the_last_look_is_unknown(reading, stopped):
    s, clock, _, _, ks = make()
    s.create(OWNER, **RICH)

    def later(now):
        if stopped:
            ks.engage("platform")
        s._clock = (lambda: open("/no/such/clock")) if reading is OSError else (lambda: reading)
    s._send_notices = later
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, rec.drafts) == ("failed", "kill_switch_engaged" if stopped else "clock_fault", ())


def test_drafts_are_withheld_also_when_that_cannot_be_audited():
    s, clock, events, _, ks = make()
    s.create(OWNER, **RICH)
    s._send_notices = lambda now: ks.engage("platform")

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
    s._send_notices = lambda now: ks.engage("agent", OWNER.tenant_id, gateway_agent_id(second.id))
    recs = at_day(s, clock, 0)
    assert [(r.schedule_id, r.outcome, len(r.drafts)) for r in recs] == [(first.id, "completed", 1),
                                                                         (second.id, "failed", 0)]
