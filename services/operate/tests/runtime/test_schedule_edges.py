"""OPR-013 (ADR-0064 items 2, 4, 7, 10 and 11, Proposed): what an agent leaves behind, a clock that is set back, a change
during the last looks, the data-class ceiling, and the founders' answers D-4 and D-6."""
import copy
import threading
import time

import pytest

from agentdefs.definition import load_definition
from runtime import kill_switch as K
from runtime import schedule as S
from runtime.kill_switch import FakeKillSwitch
from runtime.model_call_fake import FakeModelCallPort
from runtime.schedule import CODES, Principal, ScheduleRefused, Scheduler, gateway_agent_id
from runtime.schedule_store import ScheduleStore
from schedule_state import before_the_last_look, fails, ledger, schedules
from test_schedule import CLASSES, OWNER, REG, call, digest_agent, fake_port, refused
from test_schedule_kill import RICH, Alike, at_day, make, of, regrant, runs

WAIT = 10                                   # seconds: only a broken build waits this long
NOTE = ("customer_note.create", {"text": "x"})
OTHER = Principal("t_beta", "u_2", ("sales",))
KEY = ("t_acme", "u_1")
DONE = ("completed", "", 1)
NO_TIME = ("clock_fault", "", ())


def told(recs):
    return {r.schedule_id: (r.outcome, r.code, len(r.drafts)) for r in recs}


def ends(rec):
    return rec.code, rec.detail, rec.drafts


def tick_on(s, clock, day, agent):
    """One tick; a stop signal that gets out of it fails the test and does not end the test run. It fails outside the
    `except`: pytest must not meet the agent's exception while it writes the report."""
    try:
        return at_day(s, clock, day, agent)
    except S.HARD_STOP:
        pass
    return pytest.fail("one agent ended the tick of all")


# -- nothing of the agent is asked again once its run is over ----------------------------------------------------------
def raises(error):
    def method(*_):
        raise error
    return method


def left(how, error):
    """An exception of the agent that raises `error` when somebody asks it something."""
    if how == "hash":
        return type("Odd", (ScheduleRefused,), {"__hash__": raises(error)})("run_timeout")
    if how in ("class", "class of its own kind"):                     # the second is no `Exception`
        base = Exception if how == "class" else BaseException
        return type("Odd", (base,), {"__class__": property(raises(error))})()
    named = type("Named", (type,), {"__name__": property(raises(error))})
    return named("Odd", (SystemExit,), {})()


@pytest.mark.parametrize("error", [SystemExit(), KeyboardInterrupt(), ScheduleRefused("run_timeout")],
                         ids=lambda e: type(e).__name__)
@pytest.mark.parametrize("how", ["hash", "class", "class of its own kind", "name"])
def test_an_exception_of_the_agent_cannot_end_the_tick_or_pick_its_code(how, error):
    s, clock, _, _, _ = make()
    first, bad, last = (s.create(who, **RICH) for who in (OWNER, OTHER, OWNER))

    def agent(ctx):
        digest_agent(ctx)
        if bad.id in ctx.run_id:
            raise left(how, error)
    for day in range(S.MAX_FAILURES):
        assert told(tick_on(s, clock, day, agent)) == {first.id: DONE, bad.id: ("failed", "run_failed", 0),
                                                       last.id: DONE}
    assert not s.get(OTHER, bad.id).active and s.get(OWNER, first.id).active and s.get(OWNER, last.id).active


def test_an_exception_that_claims_to_be_a_refusal_is_the_agents_own_failure():
    s, clock, _, _, _ = make()
    sch = s.create(OWNER, **RICH)
    claim = type("Claim", (Exception,), {"__class__": ScheduleRefused, "code": "kill_switch_engaged", "detail": "x"})
    for day in range(S.MAX_FAILURES):
        assert ends(at_day(s, clock, day, lambda ctx: (_ for _ in ()).throw(claim()))[0]) == ("run_failed", "", ())
    assert not s.get(OWNER, sch.id).active


def test_a_refusal_made_where_an_old_one_was_is_not_taken_for_it():
    meter = S._Meter(None, None, "run_1", S._TickTime(lambda: 0, 0), 0, None)
    for _ in range(10_000):
        meter.refuse("run_timeout")                                   # dropped at once: its place in memory is free again
        own = ScheduleRefused("run_timeout")
        if id(own) in meter._told:
            break
    assert id(own) in meter._told and meter.told(own) == ("run_failed", "")


class Later(dict):
    """Arguments that can be read once; whoever reads or copies them again meets `error`."""
    error, reads = None, 0

    def _again(self, *_):
        self.reads += 1
        if self.reads > 1:
            raise self.error
        return dict(self)

    def items(self):
        return self._again().items()
    __deepcopy__ = _again


@pytest.mark.parametrize("error", [SystemExit, KeyboardInterrupt, ScheduleRefused("run_timeout")], ids=str)
def test_draft_arguments_are_read_once_and_kept_as_plain_values(error):
    s, clock, _, _, _ = make()
    first, odd = s.create(OWNER, **RICH), s.create(OTHER, **RICH)

    def agent(ctx):
        args = Later(text=Alike("x"), lines=(1, 2.5, None, True))
        args.error = error
        ctx.draft(Alike(NOTE[0]), args) if odd.id in ctx.run_id else digest_agent(ctx)
    recs = tick_on(s, clock, 0, agent)
    assert told(recs) == {first.id: DONE, odd.id: DONE}
    draft = recs[1].drafts[0]
    assert draft == {"tool": NOTE[0], "args": {"text": "x", "lines": [1, 2.5, None, True]}, "tainted": True}
    assert {type(v) for v in (draft["tool"], draft["args"]["text"])} == {str} and type(draft["args"]) is dict


def test_a_draft_that_is_no_tool_of_the_schedule_is_refused_at_that_step():
    s, clock, _, _, _ = make()
    s.create(OWNER, **RICH | {"tools": NOTE[:1]})
    said = []

    def agent(ctx):
        with pytest.raises(ScheduleRefused) as refusal:
            ctx.draft("sales_order.list", {})
        said.append(refusal.value.code)
        ctx.draft(*NOTE)
    assert at_day(s, clock, 0, agent)[0].outcome == "completed" and said == ["tool_not_allowed"]


def test_a_tool_name_that_only_claims_to_match_is_refused():
    s, clock, events, _, _ = make()
    sch = s.create(OWNER, **RICH)
    for day in range(S.MAX_FAILURES):
        rec = at_day(s, clock, day, lambda ctx: ctx.draft(Alike("payroll_run.create"), {}))[0]
        assert (rec.outcome, *ends(rec)) == ("failed", "tool_not_allowed", "", ())
    assert not s.get(OWNER, sch.id).active and not of(events, "agent.tool_proposed")


NOT_JSON = [float("nan"), float("inf"), -float("inf"), "\ud800", {"\ud800": 1}, {1: "a"}, {"1": "a", 1: "b"}, {None: 1}]


@pytest.mark.parametrize("step", ["draft", "complete"])
@pytest.mark.parametrize("value", NOT_JSON, ids=["nan", "inf", "-inf", "half a character", "half a one as a name",
                                                  "a number as a name", "two names that become one", "no name"])
def test_a_value_that_strict_json_or_utf_8_cannot_hold_is_the_agents_failure(value, step):
    s, clock, events, ports, _ = make()
    sch = s.create(OWNER, **RICH)

    def agent(ctx):
        ctx.draft(NOTE[0], {"x": [value]}) if step == "draft" else ctx.complete({"x": [value]})
    for day in range(S.MAX_FAILURES):
        assert ends(at_day(s, clock, day, agent)[0]) == ("run_failed", "", ()) and ports[-1].events == []
    assert not s.get(OWNER, sch.id).active and not of(events, "agent.tool_proposed")


def test_text_in_any_script_is_kept_as_it_is():
    s, clock, _, _, _ = make()
    s.create(OWNER, **RICH)
    text = {"text": "\u0645\u0631\u062d\u0628\u0627 \U0001f600 \u2028", "n": [0.1, 1e300, 2 ** 70]}
    assert at_day(s, clock, 0, lambda ctx: ctx.draft(NOTE[0], text))[0].drafts[0]["args"] == text


# -- a request the gateway could not copy ------------------------------------------------------------------------------
@pytest.mark.parametrize("value", [object(), {1, 2}, b"x", lambda: 0, Later(a=1)], ids=lambda v: type(v).__name__)
def test_a_request_holding_what_cannot_be_copied_is_the_agents_failure(value):
    s, clock, _, ports, _ = make()
    sch = s.create(OWNER, **RICH)

    def agent(ctx):
        if isinstance(value, Later):                                  # readable once: the second reader is the gateway
            value.reads, value.error = 1, TypeError("cannot copy")
        ctx.complete({"x": value})
    for day in range(S.MAX_FAILURES):
        rec = at_day(s, clock, day, agent)[0]
        assert (rec.outcome, rec.code, rec.cost, ports[-1].events) == ("failed", "run_failed", 0, [])
    assert not s.get(OWNER, sch.id).active and s.period_spent(OWNER, sch.id) == 0


# -- a clock that is set back ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", ["complete", "draft", "end"])
def test_a_clock_set_back_inside_a_run_ends_it(step):
    s, clock, events, ports, _ = make()
    sch = s.create(OWNER, **RICH)
    after = []

    def agent(ctx):
        clock.t = 1090
        call(ctx)
        clock.t = 1010                                                # still after the run's start
        if step != "end":
            try:
                call(ctx) if step == "complete" else ctx.draft(*NOTE)
            except ScheduleRefused as exc:
                after.append(exc.code)
        clock.t = 1095 if after else 1010                             # past the earlier reading: 80 s are missing
        ctx.draft(*NOTE) if step != "end" else None
        after.append("went on")
    rec = at_day(s, clock, 0, agent)[0]
    assert (rec.outcome, *ends(rec)) == ("failed", *NO_TIME) and rec.cost > 0 and len(ports[0].events) == 1
    assert after == (["went on"] if step == "end" else ["clock_fault"])
    assert sch.id not in fails(s) and ledger(s, KEY) == [(1000 + S.MAX_RUN_S, rec.cost)], "dated at the deadline"
    assert of(events, "agent.scheduler_clock_fault")


@pytest.mark.parametrize("seen_by", ["the start of a run that never starts", "a settlement after the deadline"])
def test_every_reading_of_a_tick_counts_when_the_clock_is_set_back(seen_by):
    s, clock, events, _, ks = make()
    first, second = s.create(OWNER, **RICH), s.create(OWNER, **RICH)
    late = 1200 if "start" in seen_by else 1002 + S.MAX_RUN_S
    regrant(ks, gateway_agent_id(first.id), expires_at=1100)
    if "start" in seen_by:                                            # only the second run's start reads the later time
        def market(tenant_id):
            clock.t = late if of(events, "agent.run_completed") else clock.t
            return "SA"
        factory, made = s._factory, []
        s._factory = lambda p, b: (made.append(p), factory(p, b) if len(made) == 1 else 1 / 0)[1]
        s._market_for = market
    else:                                                             # only the second run's settlement reads it
        def emit(record):
            events.append(record)
            if record["type"] == "agent.run_completed" and record["subject"] == second.id:
                clock.t = late
        s._emit = emit
    before_the_last_look(s, lambda: setattr(clock, "t", 1001))
    recs = {r.schedule_id: r for r in at_day(s, clock, 0)}
    assert ends(recs[first.id]) == NO_TIME, "its grant had run out when the later time was read"
    assert "start" in seen_by or ends(recs[second.id]) == NO_TIME


def test_once_set_back_the_time_stays_unknown_for_the_rest_of_the_tick():
    s, clock, _, _, ks = make()
    first, second = s.create(OWNER, **RICH), s.create(OWNER, **RICH)
    regrant(ks, gateway_agent_id(second.id), expires_at=1100)         # over at the second look: 80 s back and 85 s on
    readings = []
    s._clock = lambda: readings.pop() if readings else clock.t
    before_the_last_look(s, lambda: (readings.append(1010), setattr(clock, "t", 1095)))

    def agent(ctx):
        clock.t = 1090
        digest_agent(ctx)
    assert [ends(r) for r in at_day(s, clock, 0, agent)] == [NO_TIME] * 2 and readings == []


def test_steps_from_several_threads_are_no_clock_that_goes_back():
    count, out = iter(range(1000, 2000)), []

    def clock():
        t = next(count)
        time.sleep(0.002 * (t % 2))                                   # every other reading arrives late
        return t
    times = S._TickTime(clock, 1000)
    threads = [threading.Thread(target=lambda: out.extend(times.read() for _ in range(20))) for _ in range(4)]
    [t.start() for t in threads]
    [t.join(20) for t in threads]
    assert len(out) == 80 and None not in out


def test_a_step_taken_while_the_clock_is_read_blocks_nothing_and_is_no_clock_that_goes_back():
    """Python may drop an object of the agent while the host's clock runs, and its `__del__` may take a step. That step
    reads a later time than the one that waits to be returned."""
    s, clock, _, _, _ = make()
    s.create(OWNER, **RICH)
    steps, out = [], []

    def host_clock():
        t = clock()
        if steps:
            clock.t += 1
            steps.pop()()
        return t
    s._clock = host_clock

    def agent(ctx):
        steps.append(lambda: ctx.draft(NOTE[0], {"text": "inner"}))
        ctx.draft(NOTE[0], {"text": "outer"})
    clock.t = 1000
    tick = threading.Thread(target=lambda: out.extend(s.tick(agent)), daemon=True)
    tick.start()
    tick.join(WAIT)
    assert not tick.is_alive() and [d["args"]["text"] for d in out[0].drafts] == ["inner", "outer"]


def test_no_run_starts_once_the_clock_was_set_back_and_its_slot_waits_for_the_next_tick():
    s, clock, events, ports, _ = make()
    first, second, third = (s.create(who, **RICH) for who in (OWNER, OTHER, OWNER))

    def agent(ctx):
        if first.id in ctx.run_id:
            clock.t = 1300                                            # one wrong reading
            digest_agent(ctx)
            clock.t = 1002
        else:
            digest_agent(ctx)
    assert told(at_day(s, clock, 0, agent)) == {first.id: ("failed", "clock_fault", 0)}
    assert len(ports) == 1 and {e["subject"] for e in runs(events)} == {first.id, None}
    clock.t = 1310
    assert told(s.tick(agent)) == {second.id: DONE, third.id: DONE}, "nothing was lost for them"


def test_drafts_withheld_for_a_wrong_forward_reading_say_clock_fault():
    s, clock, events, _, ks = make()
    first, second = s.create(OTHER, **RICH), s.create(OWNER, **RICH)
    aid = gateway_agent_id(first.id)
    ks.source.grants["t_beta", aid] = K.Grant("t_beta", aid, 1, True, 1500)

    def agent(ctx):
        digest_agent(ctx)
        if second.id in ctx.run_id:
            clock.t = 3_000_000_000                                   # once, in another company's run
            try:
                ctx.draft(*NOTE)
            finally:
                clock.t = 1001
    recs = {r.schedule_id: r for r in at_day(s, clock, 0, agent)}
    assert ends(recs[second.id]) == ("run_timeout", "", ()) and ends(recs[first.id]) == NO_TIME
    data = of(events, "agent.run_failed")[-1]["data"]
    assert (data["code"], data["detail"], data["withheld"]) == ("clock_fault", "", 1), "not: the grant ran out"


# -- a change during the last looks ------------------------------------------------------------------------------------
@pytest.mark.parametrize("change", [lambda s, i: s.disable(OWNER, i), lambda s, i: s.update(OWNER, i, run_cap=1_500)],
                         ids=["disabled", "edited"])
def test_a_schedule_changed_during_a_later_last_look_hands_over_no_drafts(change):
    s, clock, events, _, ks = make()
    first, second = s.create(OWNER, **RICH), s.create(OTHER, **RICH)
    quick, armed = ks.source.grant, []

    def grant(tenant_id, agent_id, timeout_s):
        if armed and agent_id == gateway_agent_id(second.id):
            armed.clear()
            change(s, first.id)
        return quick(tenant_id, agent_id, timeout_s)
    ks.source.grant = grant
    before_the_last_look(s, lambda: armed.append(1))
    recs = at_day(s, clock, 0)
    assert told(recs) == {first.id: ("failed", "schedule_changed", 0), second.id: DONE} and armed == []
    data = of(events, "agent.run_failed")[0]["data"]
    assert (data["run_id"], data["code"], data["withheld"]) == (recs[0].run_id, "schedule_changed", 1)
    assert first.id not in fails(s) and recs[0].cost > 0


def test_a_change_waits_while_the_drafts_are_looked_at_for_the_last_time():
    s, clock, _, _, _ = make()
    first = s.create(OWNER, **RICH)
    changed, late = s._changed, []

    def looking(db, sch):
        off = threading.Thread(target=lambda: s.disable(OWNER, first.id), daemon=True)
        off.start()
        off.join(0.3)
        late.append(off.is_alive())
        return changed(db, sch)
    before_the_last_look(s, lambda: setattr(s, "_changed", looking))
    assert told(at_day(s, clock, 0)) == {first.id: DONE} and late == [True], "it takes effect after the hand-over"


# -- the data-class ceiling (ADR-0064 item 11, ALP-010, ALP-016) -------------------------------------------------------
def ports_as_given(s):
    """Model ports bound to the principal exactly as the scheduler hands it over (`fake_port` may add to it)."""
    ports = []

    def factory(principal, budgets):
        b = {"tenant": 1_000_000, **budgets}
        ports.append(FakeModelCallPort(principal=principal, registry=copy.deepcopy(REG), budgets=b, layers=tuple(b)))
        return ports[-1]
    s._factory = factory
    return ports


def test_the_shared_test_port_adds_no_ceiling_of_its_own():
    """Red when `fake_port` sets one (#1004, OPR-045 does): that hides what the scheduler names. Delete its line then."""
    given = {"tenant_id": "t_acme", "grant_max_data_class": "C1"}
    assert fake_port(given, {}).principal["grant_max_data_class"] == "C1"


def test_a_run_names_the_ceiling_of_the_agents_own_definition():
    s, clock, _, _, _ = make()
    asked, ports = [], ports_as_given(s)
    s._agent_classes = lambda t, role: (asked.append((t, role)), load_definition()["data_classes"])[1]
    s.create(OWNER, **RICH)
    seen = []
    assert at_day(s, clock, 0, lambda ctx: seen.append(ctx.caller()))[0].outcome == "completed"
    assert ports[0].principal["grant_max_data_class"] == "C2" and set(asked) == {("t_acme", "sales")}
    assert "grant_max_data_class" not in seen[0], "it comes from the principal, never from the request"


def test_the_gateway_refuses_what_is_above_the_ceiling():
    s, clock, _, _, _ = make()
    ports = ports_as_given(s)
    s._agent_classes = lambda t, role: ["C1"]
    s.create(OWNER, **RICH)

    def agent(ctx):
        inner = ports[0].complete
        ports[0].complete = lambda r: inner(dict(r, blocks=r["blocks"] + [
            {"content_id": "d1", "trust": "untrusted", "role": "tool", "turn": 0, "text": "Order 5", "data_class": "C2",
             "source": "tool:sales_order.list", "flags": ["pd_none"]}]))
        call(ctx)
    rec = at_day(s, clock, 0, agent)[0]
    assert (rec.outcome, *ends(rec)) == ("failed", "port_refused", "invalid_request", ()) and ports[0].events == []


@pytest.mark.parametrize("own,person,code", [
    *((own, "C3", "data_class_missing") for own in (None, [], "C2", ["C9"], ["C1", 3], ["C1", "C3"], ["C4"], [["C1"]])),
    *((["C1"], person, "data_class_missing") for person in (None, "", "C9", 2)),
    (["C0", "C2"], "C1", "data_class_above_owner"), (["C1"], "C0", "data_class_above_owner")])
def test_a_schedule_without_a_ceiling_or_above_its_owners_is_refused_at_set_up(own, person, code):
    s, _, events, _, _ = make()
    good = s.create(OWNER, **RICH)
    s._agent_classes, s._person_class = lambda t, role: own, lambda t, u: person
    refused(code, s.create, OWNER, **RICH)
    refused(code, s.update, OWNER, good.id, run_cap=1_500)
    s.disable(OWNER, good.id)
    refused(code, s.resume, OWNER, good.id)
    assert len(schedules(s)) == 1 and schedules(s)[good.id].version == 1
    assert [e["data"]["code"] for e in of(events, "agent.schedule_change_refused")] == [code] * 3


@pytest.mark.parametrize("store", ["_agent_classes", "_person_class"])
def test_a_class_store_that_fails_lets_nothing_run_and_counts_against_no_agent(store):
    s, clock, _, ports, _ = make()
    sch = s.create(OWNER, **RICH)
    setattr(s, store, lambda *_: 1 / 0)
    refused("platform_unavailable", s.create, OWNER, **RICH)
    for day in range(S.MAX_FAILURES + 1):
        assert (at_day(s, clock, day)[0].code, ports) == ("platform_unavailable", [])
    assert s.get(OWNER, sch.id).active


def test_an_owner_who_may_no_longer_read_that_class_pauses_the_agent():
    s, clock, events, ports, _ = make()
    sch = s.create(OWNER, **RICH)
    s._person_class = lambda t, u: "C1"
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, ports) == ("refused", "owner_permission_lost", [])
    assert not s.get(OWNER, sch.id).active, "a permission the agent needs is gone (ALP-026)"
    assert [n.reason for n in s.pending_notices("t_acme")] == ["owner_permission_lost"]
    refused("data_class_above_owner", s.resume, OWNER, sch.id)


def test_a_ceiling_that_went_missing_drops_the_slot():
    s, clock, events, ports, _ = make()
    sch = s.create(OWNER, **RICH)
    s._agent_classes = lambda t, role: None
    rec = at_day(s, clock, 0)[0]
    assert (rec.outcome, rec.code, ports) == ("refused", "data_class_missing", []) and "data_class_missing" in CODES
    assert runs(events)[-1]["data"]["detail"] == "agent" and s.get(OWNER, sch.id).active


LOST = {"class": ("_person_class", "C1", "owner_permission_lost"), "role": ("_roles_of", ("viewer",), "owner_permission_lost"),
        "roles unreadable": ("_roles_of", None, "roles_unavailable"), "class unreadable": ("_person_class", None, "data_class_missing"),
        "the agent's own classes": ("_agent_classes", ["C1"], "schedule_changed")}


@pytest.mark.parametrize("what", LOST)
def test_what_the_owner_lost_during_a_run_withholds_its_drafts(what):
    s, clock, events, _, _ = make()
    sch, (store, answer, code) = s.create(OWNER, **RICH), LOST[what]

    def agent(ctx):
        digest_agent(ctx)
        setattr(s, store, lambda *_: answer)
    rec = at_day(s, clock, 0, agent)[0]
    assert (rec.outcome, rec.code, rec.drafts) == ("failed", code, ()) and rec.cost > 0
    assert not of(events, "agent.tool_proposed") and not of(events, "agent.run_completed")
    assert fails(s) == {} and s.get(OWNER, sch.id).active, "the next slot pauses it, when it is still so"


# -- no other store is asked while the one of the schedules is held ------------------------------------------------------
CLASS_STORES = ["_agent_classes", "_person_class"]


@pytest.mark.parametrize("store,by", [(store, by) for by in ("create", "update", "resume", "tick")
                                      for store in [*CLASS_STORES, "_defs", *(["_roles_of"] if by == "tick" else [])]])
def test_switching_an_agent_off_waits_for_no_store(store, by):
    s, clock, _, _, _ = make()
    mine, others = s.create(OWNER, **RICH), s.create(OTHER, **RICH)
    if by == "resume":
        s.disable(OWNER, mine.id)
    clock.t, quick, asked, go = 1000, getattr(s, store), threading.Event(), threading.Event()

    def slow(tenant_id, *more):
        if tenant_id == "t_acme":
            asked.set()
            go.wait(WAIT)
        return quick(tenant_id, *more)
    setattr(s, store, slow)
    act = {"create": lambda: s.create(OWNER, **RICH), "update": lambda: s.update(OWNER, mine.id, run_cap=1_500),
           "resume": lambda: s.resume(OWNER, mine.id), "tick": lambda: s.tick(digest_agent)}[by]
    waits = threading.Thread(target=act, daemon=True)
    waits.start()
    assert asked.wait(WAIT)
    off = threading.Thread(target=lambda: s.disable(OTHER, others.id), daemon=True)
    off.start()
    off.join(2)
    done = not off.is_alive()
    go.set()
    waits.join(WAIT)
    assert done and not waits.is_alive() and not s.get(OTHER, others.id).active


@pytest.mark.parametrize("change", ["update", "resume"])
def test_a_change_that_a_stop_overtook_is_refused_and_the_stop_holds(change):
    s, _, events, _, _ = make()
    sch, quick, once = s.create(OWNER, **RICH), s._person_class, []
    if change == "resume":
        s.disable(OWNER, sch.id)

    def person_class(*who):
        if not once:
            once.append(1)
            s.resume(OWNER, sch.id) if change == "resume" else None
            s.disable(OWNER, sch.id)
        return quick(*who)
    s._person_class = person_class
    refused("schedule_changed", *((s.resume, OWNER, sch.id) if change == "resume" else (s.update, OWNER, sch.id)),
            **({} if change == "resume" else {"run_cap": 1_500}))
    assert not s.get(OWNER, sch.id).active and s.get(OWNER, sch.id).run_cap == RICH["run_cap"]
    assert of(events, "agent.schedule_change_refused")[-1]["data"]["code"] == "schedule_changed"


def test_a_schedule_edited_while_its_owner_is_looked_up_keeps_its_slot_for_the_next_tick():
    s, clock, events, ports, _ = make()
    sch, quick = s.create(OWNER, **RICH), s._roles_of

    def roles_of(*who):
        s._roles_of = quick
        s.update(OWNER, sch.id, run_cap=1_500)
        return quick(*who)
    s._roles_of = roles_of
    assert at_day(s, clock, 0) == [] and ports == [] and runs(events) == []
    assert at_day(s, clock, 0)[0].outcome == "completed" and ports[0].budgets["run"] == 1_500


def test_a_stopped_slot_is_dropped_also_when_its_schedule_is_edited_in_that_moment():
    s, clock, events, _, ks = make()
    sch = s.create(OWNER, **RICH)
    ks.engage("agent", tenant_id=OWNER.tenant_id, agent_id=gateway_agent_id(sch.id))
    flag = ks.source.flag

    def flag_and_edit(*args):
        ks.source.flag = flag
        s.update(OWNER, sch.id, run_cap=1_500)
        return flag(*args)
    ks.source.flag = flag_and_edit
    rec = at_day(s, clock, 0)[0]
    assert (rec.code, rec.run_id) == ("kill_switch_engaged", f"srun_{sch.id}_v2_0") and s.get(OWNER, sch.id).version == 2
    ks.release("agent", tenant_id=OWNER.tenant_id, agent_id=gateway_agent_id(sch.id))
    assert at_day(s, clock, 0) == [], "dropped, not kept for the time after the release (ALP-025)"


def test_an_owner_at_the_limit_cannot_resume_one_more():
    s, _, _, _, _ = make()
    first = s.create(OWNER, **RICH)
    s.disable(OWNER, first.id)
    for _ in range(S.MAX_SCHEDULES_PER_OWNER):
        s.create(OWNER, **RICH)
    s.create(OTHER, **RICH)
    refused("schedule_limit", s.resume, OWNER, first.id)
    assert not s.get(OWNER, first.id).active


@pytest.mark.parametrize("port", ["agent_classes", "person_class"])
def test_the_scheduler_needs_both_class_lookups(port):
    ports = dict(CLASSES, market_for=lambda t: "SA", kill_switch=FakeKillSwitch(), store=ScheduleStore.in_memory())
    for broken in ({k: v for k, v in ports.items() if k != port}, {**ports, port: None}):
        with pytest.raises(TypeError):
            Scheduler(lambda t: [], lambda t, u: (), lambda p, b: None, lambda: 0, lambda e: None, **broken)


# -- the founders' answers on the switch -------------------------------------------------------------------------------
def test_every_look_asks_the_source_again_and_remembers_nothing():
    """D-4: two agents of one company, one call and one draft each. Eight looks of four questions for each of them."""
    s, clock, _, _, ks = make()
    agents = [gateway_agent_id(s.create(OWNER, **RICH).id) for _ in range(2)]
    asked, flag, grant = [], ks.source.flag, ks.source.grant
    ks.source.flag = lambda *a: (asked.append((a[2], a[0])), flag(*a))[1]
    ks.source.grant = lambda *a: (asked.append((a[1], "grant")), grant(*a))[1]
    assert [r.outcome for r in at_day(s, clock, 0)] == ["completed"] * 2
    for agent in agents:
        assert [q for a, q in asked if a == agent] == [*K.LEVELS, "grant"] * 8


LIMIT = 0.4


@pytest.mark.parametrize("step", ["complete", "draft"])
@pytest.mark.parametrize("slow", ["the answer", "the answer comes too late", "reading what the agent hands over"])
def test_no_step_starts_later_than_the_limit_after_a_stop(step, slow, monkeypatch):
    """D-6: the stop falls right after the switch was read, or while the agent keeps the scheduler waiting."""
    assert K.LOOKUP_TIMEOUT_S == 2.0, "the founders' number: about 2 seconds"
    s, clock, _, ports, ks = make()
    s.create(OWNER, **RICH)
    stopped, began, quick, armed = [], [], ks.source.flag, []

    def stop():
        ks.engage("platform")
        stopped.append(time.monotonic())

    def flag(level, *args):
        held = quick(level, *args)
        if armed and level == "platform":
            armed.clear()
            stop()
            time.sleep(LIMIT * (0.5 if slow == "the answer" else 2.5))
        return held
    ks.source.flag = flag

    class Slow(dict):
        def items(self):
            stop()
            time.sleep(LIMIT * 2.5)
            return super().items()

    def agent(ctx):
        monkeypatch.setattr(K, "LOOKUP_TIMEOUT_S", LIMIT)
        inner = ports[0].complete
        ports[0].complete = lambda r: (began.append(time.monotonic()), inner(r))[1]
        extra = Slow(a=1) if slow.startswith("reading") else {}
        if not extra:
            armed.append(1)
        if step == "complete":
            ctx.complete({"metadata": extra})
        ctx.draft(NOTE[0], extra)
        began.append(time.monotonic())
    rec = at_day(s, clock, 0, agent)[0]
    assert rec.code == "kill_switch_engaged" and rec.drafts == () and len(stopped) == 1
    assert len(began) <= (slow == "the answer"), "at most the step whose look was open when the stop came"
    assert all(t - stopped[0] <= LIMIT * 2 for t in began)            # a busy machine may wake late
