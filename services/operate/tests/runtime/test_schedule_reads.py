"""OPR-016 (ADR-0064 items 3 and 4, Proposed): a scheduled agent reads records through the scheduler, step by step, and
drafts texts of its own kind. Fake record port, no engine."""
import threading

import pytest

from runtime import schedule as S
from runtime.schedule import ReadRefused, ScheduleRefused, gateway_agent_id
from schedule_state import before_the_last_look
from test_schedule import OWNER, refused
from test_schedule_kill import RICH, at_day, make, of
from test_schedule_run_end import REFUSED, WAIT, Left, Slow

LIST, KIND = "sales_order.list", "digest.draft"


class Desk:
    """The record port: one session per run. `on_read` runs inside a read, before the answer."""

    def __init__(self, on_read=None, refuse=None, on_open=None):
        self.opened, self.asked, self.closed = [], [], []
        self.on_read, self.refuse, self.on_open = on_read, refuse, on_open

    def __call__(self, principal):
        self.opened.append(principal)
        if self.on_open:
            raise self.on_open
        return self

    def read(self, tool, args):
        self.asked.append((tool, args))
        if self.on_read:
            self.on_read()
        if self.refuse:
            raise self.refuse
        return {"rows": [{"id": "SO-1"}]}

    def close(self):
        self.closed.append(len(self.asked))


def world(desk, kinds=frozenset()):
    s, clock, events, ports, ks = make()
    s._tool_port, s._own_drafts = desk, kinds
    return s, clock, events, ks, s.create(OWNER, **RICH)


def ends(rec):
    return rec.outcome, rec.code, rec.detail, rec.drafts


def reader(got):
    return lambda ctx: got.append(ctx.read(LIST, {"limit": 5}))


def test_a_read_goes_to_the_port_of_its_run_and_the_port_is_closed_after_it():
    desk, got = Desk(), []
    s, clock, _, _, sch = world(desk)
    assert at_day(s, clock, 0, reader(got))[0].outcome == "completed"
    assert got == [{"rows": [{"id": "SO-1"}]}] and desk.asked == [(LIST, {"limit": 5})] and desk.closed == [1]
    who = desk.opened[0]
    assert (who["tenant_id"], who["on_behalf_of"], who["agent_id"], who["role_ids"]) == \
        ("t_acme", "u_1", gateway_agent_id(sch.id), ["sales"]) and who["run_id"].startswith("srun_")


def test_only_the_tools_of_the_schedule_can_be_read():
    desk = Desk()
    s, clock, _, _, _ = world(desk)
    assert ends(at_day(s, clock, 0, lambda ctx: ctx.read("payroll_run.get", {}))[0])[:2] == ("failed", "tool_not_allowed")
    assert desk.asked == [] and desk.closed == [0]


def test_without_a_record_port_nothing_can_be_read():
    s, clock, _, _, _ = world(None)
    assert ends(at_day(s, clock, 0, reader([]))[0]) == ("failed", "platform_unavailable", "", ())


@pytest.mark.parametrize("where", ["open", "read"])
@pytest.mark.parametrize("error,code,detail", [(ReadRefused("daily_cap_reached"), "port_refused", "daily_cap_reached"),
                                               (ReadRefused("Free text!"), "port_refused", ""),
                                               (ConnectionError("x"), "platform_unavailable", "")], ids=str)
def test_a_refusal_of_the_port_ends_the_run_with_its_word_and_is_not_held_against_the_agent(where, error, code, detail):
    desk = Desk(**({"on_open": error} if where == "open" else {"refuse": error}))
    s, clock, events, _, sch = world(desk)
    ran = []

    def agent(ctx):
        ran.append(1)
        ctx.draft("customer_note.create", {"text": "x"})
        ctx.read(LIST, {})
    for day in range(S.MAX_FAILURES + 1):
        assert ends(at_day(s, clock, day, agent)[0]) == ("failed", code, detail, ())
    assert s.get(OWNER, sch.id).active and bool(ran) == (where == "read")
    assert not of(events, "agent.tool_proposed")


def test_a_refusal_the_agent_makes_up_is_its_own_failure():
    s, clock, _, _, _ = world(Desk())

    def agent(ctx):
        raise ReadRefused("daily_cap_reached")
    assert ends(at_day(s, clock, 0, agent)[0]) == ("failed", "run_failed", "", ())


@pytest.mark.parametrize("moment", ["before the read", "during the read"])
def test_a_stopped_agent_reads_nothing_more_and_gets_no_answer(moment):
    desk, got = Desk(), []
    s, clock, _, ks, _ = world(desk)
    if moment == "during the read":
        desk.on_read = lambda: ks.engage("platform")

    def agent(ctx):
        if moment == "before the read":
            ks.engage("platform")
        got.append(ctx.read(LIST, {}))
    assert ends(at_day(s, clock, 0, agent)[0]) == ("failed", "kill_switch_engaged", "engaged", ())
    assert got == [] and len(desk.asked) == (moment == "during the read") and desk.closed == [len(desk.asked)]


def test_a_read_after_the_time_limit_is_refused():
    desk = Desk()
    s, clock, _, _, _ = world(desk)

    def agent(ctx):
        clock.t += S.MAX_RUN_S + 1
        ctx.read(LIST, {})
    assert at_day(s, clock, 0, agent)[0].code == "run_timeout" and desk.asked == []


def test_a_thread_left_behind_reads_nothing_after_the_run():
    desk, go, left = Desk(), threading.Event(), []
    s, clock, _, _, _ = world(desk)

    def agent(ctx):
        args = Slow(go, {"limit": 1})
        left.append(Left(lambda: ctx.read(LIST, args)))
        assert args.began.wait(WAIT)
    assert at_day(s, clock, 0, agent)[0].outcome == "completed"
    go.set()
    left[0].join(WAIT)
    assert left[0].said == REFUSED and desk.asked == []


def test_a_port_that_fails_to_close_does_not_undo_the_run(caplog):
    desk = Desk()
    desk.close = lambda: (_ for _ in ()).throw(ConnectionError("x"))
    s, clock, _, _, _ = world(desk)
    assert at_day(s, clock, 0, reader([]))[0].outcome == "completed" and "not closed" in caplog.text
    assert at_day(s, clock, 1, reader([]))[0].outcome == "completed", "the schedule is free again"


# -- drafts of the agent's own kind ------------------------------------------------------------------------------------
def test_an_agent_with_a_kind_of_its_own_drafts_that_and_no_tool_call():
    s, clock, events, _, _ = world(Desk(), frozenset({KIND}))
    rec = at_day(s, clock, 0, lambda ctx: ctx.draft(KIND, {"text": "x"}))[0]
    assert rec.drafts == ({"tool": KIND, "args": {"text": "x"}, "tainted": True},)
    assert [e["data"]["tool"] for e in of(events, "agent.tool_proposed")] == [KIND]
    said = []

    def other(ctx):
        with pytest.raises(ScheduleRefused) as e:
            ctx.draft("customer_note.create", {})
        said.append(e.value.code)
    assert at_day(s, clock, 1, other)[0].drafts == () and said == ["tool_not_allowed"], "refused where it is drafted"


def test_a_kind_nobody_named_is_no_kind():
    s, clock, _, _, _ = world(Desk())
    assert ends(at_day(s, clock, 0, lambda ctx: ctx.draft(KIND, {}))[0])[1] == "tool_not_allowed"


# -- the owner's role at the hand-over ---------------------------------------------------------------------------------
@pytest.mark.parametrize("roles,code", [(("hr",), "owner_permission_lost"), (None, "roles_unavailable"),
                                        (ConnectionError("x"), "roles_unavailable")], ids=str)
def test_a_role_lost_after_the_last_step_withholds_the_drafts(roles, code):
    s, clock, events, _, sch = world(Desk())
    now = [("sales",)]

    def roles_of(tenant, user):
        if isinstance(now[0], Exception):
            raise now[0]
        return now[0]
    s._roles_of = roles_of
    before_the_last_look(s, lambda: now.__setitem__(0, roles))

    def agent(ctx):
        ctx.draft("customer_note.create", {"text": "x"})
    assert ends(at_day(s, clock, 0, agent)[0]) == ("failed", code, "", ())
    assert of(events, "agent.run_failed")[-1]["data"]["withheld"] == 1 and s.get(OWNER, sch.id).active


def test_a_scheduler_refuses_ports_and_kinds_it_cannot_use():
    s, *_ = make()
    given = dict(tool_defs=s._defs, roles_of=s._roles_of, port_factory=s._factory, clock=s._clock, emit=s._emit,
                 market_for=s._market_for, agent_classes=s._agent_classes, person_class=s._person_class, kill_switch=s._kill,
                 store=s._store)
    for wrong in ({"tool_port": 1}, {"own_drafts": {KIND}}, {"own_drafts": frozenset({1})}):
        with pytest.raises(TypeError):
            S.Scheduler(**given, **wrong)
    assert S.Scheduler(**given, tool_port=Desk(), own_drafts=frozenset({KIND}))
    refused("not_found", s.get, OWNER, "sch_x")
    assert issubclass(ScheduleRefused, Exception)
