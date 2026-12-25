"""OPR-013 (ADR-0064 item 9, ADR-0169, both Proposed): the owner is told how a scheduled run ended, the owner and the admins
are told of a pause, each only while they may know, once, and one company's channel never holds back another's."""
import json
import logging

import pytest

from runtime import schedule as S
from runtime.admin_notice import PAUSES, RUN_ENDS, AgentNotice, AppNotifier, notice_for
from runtime.kill_switch import Grant
from runtime.schedule import Principal, ReadRefused
from runtime.schedule_store import ScheduleStore
from schedule_state import rows
from schedule_worker import scheduler
from test_schedule import CLASSES, DAY, OWNER, SPEC, Clock, call, digest_agent, match_the_registry

OTHER = Principal("t_beta", "u_9", ("sales",))
ROOM = SPEC | {"period_cap": 50_000}
HOUR = 3600
STUCK_AFTER = 10                                                      # failures in a row: the longest interval is reached


class World:
    """One scheduler with the real notifier. What people are told are the `agent.notice_sent` records."""

    def __init__(self, store=None, **more):
        self.roles = {"u_1": ("sales",), "u_9": ("sales",)}
        self.admins = {"t_acme": ("u_boss", "u_1"), "t_beta": ("u_beta",)}
        self.clock, self.events, self.alerts, self.down = Clock(0), [], [], set()
        self.notifier = AppNotifier(lambda t: self.admins[t], self.roles_of, self.emit)
        self.s = scheduler(store or ScheduleStore.in_memory(), self.clock, self.events, **dict(
            emit=self.emit, roles_of=self.roles_of, notifier=self.notifier,
            on_alert=lambda *a: self.alerts.append(a)) | more)

    def roles_of(self, tenant_id, user_id):
        return self.roles[user_id]

    def emit(self, record):
        if record["type"] in self.down or (record["type"], record["tenant_id"]) in self.down:
            raise OSError("sink down")
        self.events.append(record)

    def tick(self, agent=digest_agent, at=None, **more):
        self.clock.t = self.clock.t if at is None else at
        return self.s.tick(agent, **more)

    @property
    def told(self):
        return [(e["data"]["kind"], e["data"]["recipients"]) for e in self.events if e["type"] == "agent.notice_sent"]


def quiet(ctx):
    call(ctx)


def boom(ctx):
    raise RuntimeError("x")


def capped(ctx):
    raise_from_port(ctx, "run_cap_reached")


def raise_from_port(ctx, code):
    ctx.read(SPEC["tools"][0], {"id": "r_1"})


# -- how a run ended ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("agent,kind,drafts", [(digest_agent, "run_drafts", 1), (quiet, "run_done", 0), (boom, "run_failed", 0)])
def test_the_owner_alone_is_told_how_the_run_ended(agent, kind, drafts):
    w = World()
    sch = w.s.create(OWNER, **ROOM)
    rec = w.tick(agent, 1000)[0]
    assert w.told == [(kind, ["u_1"])]
    told = w.events[-1]
    assert told == {"type": "agent.notice_sent", "tenant_id": "t_acme", "subject": sch.id, "data": {
        "notice_id": f"{rec.run_id}_end", "schedule_id": sch.id, "owner_id": "u_1", "kind": kind, "drafts": drafts,
        "at": 1000, "recipients": ["u_1"]}}
    match_the_registry([told])
    assert w.s.pending_notices("t_acme") == ()


@pytest.mark.parametrize("code", ["run_cap_reached", "run_cap_exceeded", "daily_cap_reached", "budget_refused"])
def test_a_run_that_a_limit_ended_says_so(code):
    class Desk:
        def read(self, tool, args):
            raise ReadRefused(code)

        def close(self):
            pass
    w = World(tool_port=lambda principal: Desk())
    w.s.create(OWNER, **ROOM)
    assert w.tick(capped, 1000)[0].detail == code and w.told == [("run_capped", ["u_1"])]


def test_the_host_says_what_became_of_the_drafts():
    """The host puts them away inside the tick; only what it kept is told."""
    for answer, kind, count in [((2, "", ""), "run_drafts", 2), ((0, "", ""), "run_done", 0),
                                ((0, "kill_switch_engaged", ""), "run_failed", 0), (RuntimeError("inbox down"), "run_failed", 0)]:
        w, seen = World(), []
        w.s.create(OWNER, **ROOM)

        def hand_over(rec):
            seen.append((rec.outcome, len(rec.drafts), w.told))
            if isinstance(answer, Exception):
                raise answer
            return answer
        w.tick(digest_agent, 1000, hand_over=hand_over)
        assert seen == [("completed", 1, [])] and w.told == [(kind, ["u_1"])]
        assert w.events[-1]["data"]["drafts"] == count


def test_the_same_news_comes_once_a_day_and_drafts_always():
    w = World()
    w.s.create(OWNER, **ROOM | {"cadence_s": 1800})
    for half_hour in range(8):
        w.tick(quiet if half_hour != 3 else digest_agent, 1000 + half_hour * 1800)
    assert [k for k, _ in w.told] == ["run_done", "run_drafts"]
    w.tick(digest_agent, 1000 + 8 * 1800)
    assert [k for k, _ in w.told] == ["run_done", "run_drafts", "run_drafts"]
    w.tick(quiet, 1000 + DAY - 60)                                    # a daily run is a little early or late
    assert [k for k, _ in w.told][3:] == ["run_done"]


def test_a_run_refused_because_the_one_before_is_still_open_is_no_news():
    w = World()
    w.s.create(OWNER, **ROOM)

    def agent(ctx):
        w.tick(quiet, 1000 + DAY)
        w.clock.t = 1000
        call(ctx)
    w.tick(agent, 1000)
    assert [k for k, _ in w.told] == ["run_done"]


def never_granted(w, sch):
    w.s._kill.source.grants["t_acme", S.gateway_agent_id(sch.id)] = None


def expired(w, sch):
    w.s._kill.source.grants["t_acme", S.gateway_agent_id(sch.id)] = Grant("t_acme", S.gateway_agent_id(sch.id), 1, True, 5)


def as_before(w, sch):
    w.s._kill.release("platform")
    w.s._kill.source.grants.clear()
    w.s._market_for, w.s._person_class = lambda t: "SA", CLASSES["person_class"]


def market(answer):
    return lambda w, sch: setattr(w.s, "_market_for", lambda t: answer)


STATES = {"stopped": (lambda w, sch: w.s._kill.engage("platform"), "run_off"),
          "no permission yet": (never_granted, "run_not_allowed"), "permission ended": (expired, "run_not_allowed"),
          "country not open": (market("EG"), "run_not_in_country"),
          "data class unknown": (lambda w, sch: setattr(w.s, "_person_class", lambda t, u: None), "run_not_allowed")}


@pytest.mark.parametrize("state", STATES)
def test_an_agent_that_may_not_run_is_told_as_that_once_until_it_runs_again(state):
    w = World()
    sch = w.s.create(OWNER, **ROOM)
    (begins, kind), notices = STATES[state], []
    begins(w, sch)
    for day in range(5):
        assert w.tick(quiet, 1000 + day * DAY)[0].outcome != "completed"
        notices.append(w.told)
    assert notices == [[(kind, ["u_1"])]] * 5, "once, and never as a run that failed"
    as_before(w, sch)
    w.tick(quiet, 1000 + 5 * DAY)
    begins(w, sch)
    w.tick(quiet, 1000 + 6 * DAY)
    assert [k for k, _ in w.told] == [kind, "run_done", kind], "it is news again"


class Meter:
    """The model port of `World(port_factory=...)`. Its feed shows what a call cost, says nothing, or cannot be read."""
    layers, feed = ("tenant", "run"), "shows"

    def __init__(self):
        self.all = []

    def __call__(self, principal, budgets):
        self.principal = principal
        return self

    @property
    def events(self):
        if self.feed == "down":
            raise OSError("the meter is down")
        return self.all if self.feed == "shows" else []

    def complete(self, request):
        self.all = [*self.all, {"type": "meter.ai_usage", "tenant_id": self.principal["tenant_id"],
                                "correlation_id": self.principal["run_id"], "data": {"cost_micro_usd": 7}}]
        return {"kind": "reply", "text": "x"}


def test_an_agent_that_waits_for_a_cost_is_told_as_paused_once_for_each_time_it_is_started():
    meter = Meter()
    w = World(port_factory=meter)
    sch, meter.feed = w.s.create(OWNER, **ROOM), "silent"
    for day in range(3):
        w.tick(quiet, 1000 + day * DAY)
        assert w.told == [("run_cost_unknown", ["u_1"])], "the owner alone: only the owner can switch it off and on"
    w.s.disable(OWNER, sch.id)
    w.s.resume(OWNER, sch.id)
    for day in range(3, 6):
        w.tick(quiet, 1000 + day * DAY)
    assert [k for k, _ in w.told] == ["run_cost_unknown"] * 2, "it made one more call, and is paused again"
    meter.feed = "shows"
    w.tick(quiet, 1000 + 6 * DAY)
    meter.feed, meter.all = "silent", []
    w.tick(quiet, 1000 + 7 * DAY)
    assert [k for k, _ in w.told][2:] == ["run_done", "run_cost_unknown"], "it went on by itself, so it is news again"


def test_an_agent_that_made_no_call_because_the_feed_is_down_is_not_told_as_paused():
    meter = Meter()
    w = World(port_factory=meter)
    w.s.create(OWNER, **ROOM)
    meter.feed = "down"
    assert w.tick(quiet, 1000)[0].detail == "cost_unreadable"
    assert w.told == [("run_failed", ["u_1"])], "it tries again by itself, and switching it off and on would not help"


def test_a_pause_for_a_cost_whose_run_was_cut_off_is_told_by_the_next_one():
    meter, store = Meter(), ScheduleStore.in_memory()
    w = World(store, port_factory=meter)
    _, meter.feed = w.s.create(OWNER, **ROOM), "silent"

    def cut(ctx):
        with pytest.raises(S.ScheduleRefused):
            call(ctx)
        w.s.announce_stop()
        raise SystemExit
    with pytest.raises(SystemExit):
        w.tick(cut, 1000)
    after = World(store, port_factory=meter)
    for day in (1, 2):
        after.tick(quiet, 1000 + day * DAY)
    assert w.told == [] and [k for k, _ in after.told] == ["run_failed", "run_cost_unknown"] and len(meter.all) == 1


def test_the_state_that_holds_now_is_the_one_that_is_told():
    w = World()
    sch = w.s.create(OWNER, **ROOM)
    for day, state in enumerate(("no permission yet", "stopped", "no permission yet", "stopped")):
        as_before(w, sch)
        STATES[state][0](w, sch)
        w.tick(quiet, 1000 + day * DAY)
    assert [k for k, _ in w.told] == ["run_not_allowed", "run_off"] * 2


def test_a_state_that_is_over_is_told_no_more():
    """Its notice could not be sent while it held. What follows takes its place and goes on counting its failures."""
    w = World()
    sch = w.s.create(OWNER, **ROOM)
    w.down.add("agent.notice_sent")
    never_granted(w, sch)
    w.tick(quiet, 1000)
    assert [n.reason for n in w.s.pending_notices("t_acme")] == ["run_not_allowed"]
    w.s._kill.engage("platform")
    w.tick(quiet, 1000 + DAY)
    assert [n.reason for n in w.s.pending_notices("t_acme")] == ["run_off"]
    as_before(w, sch)
    w.tick(quiet, 1000 + 2 * DAY)
    assert [n.reason for n in w.s.pending_notices("t_acme")] == ["run_done"]
    assert rows(w.s, "SELECT attempts FROM notice") == [(3,)]


@pytest.mark.parametrize("break_it", [lambda w: w.s._kill.source.flags.update({("platform",): None}),
                                      lambda w: setattr(w.s._kill.source, "grant", lambda *a: 1 / 0),
                                      lambda w: setattr(w.s, "_market_for", lambda t: 1 / 0),
                                      lambda w: setattr(w.s, "_person_class", lambda t, u: 1 / 0),
                                      lambda w: setattr(w.s, "_agent_classes", lambda t, role: [])],
                         ids=["switch", "grant", "market", "class", "our own definition"])
def test_what_we_could_not_look_up_is_no_state_of_the_agent(break_it):
    w = World()
    w.s.create(OWNER, **ROOM)
    break_it(w)
    w.tick(quiet, 1000)
    assert w.told == [("run_failed", ["u_1"])], "our fault: it tries again, and support helps if it stays"


def test_a_run_that_was_stopped_in_the_middle_did_not_finish():
    w = World()
    w.s.create(OWNER, **ROOM)

    def agent(ctx):
        w.s._kill.engage("platform")
        call(ctx)
    w.tick(agent, 1000)
    w.tick(quiet, 1000 + DAY)
    w.tick(quiet, 1000 + 2 * DAY)
    assert [k for k, _ in w.told] == ["run_failed", "run_off"]


def test_after_a_stop_of_their_own_or_a_pause_the_owner_is_not_told_twice():
    w = World()
    sch = w.s.create(OWNER, **ROOM)

    def stopping(ctx):
        w.s.disable(OWNER, sch.id)
    assert w.tick(stopping, 1000)[0].code == "schedule_changed" and w.told == []
    w.s.resume(OWNER, sch.id)
    for day in range(1, 4):
        w.tick(boom, 1000 + day * DAY)
    assert w.told == [("run_failed", ["u_1"]), ("run_failed", ["u_1"]), ("paused_failures", ["u_1", "u_boss"])]


def test_drafts_that_nobody_kept_because_the_worker_died_are_told_as_a_failure(tmp_path):
    ScheduleStore.create(tmp_path / "s.db")
    w = World(ScheduleStore(tmp_path / "s.db"))
    w.s.create(OWNER, **ROOM)

    def dies(rec):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        w.tick(digest_agent, 1000, hand_over=dies)
    assert w.told == []
    after = World(ScheduleStore(tmp_path / "s.db"))                   # the next process
    after.tick(quiet, 1000 + S.MAX_RUN_S + S.LOST_AFTER_S - 1)
    assert after.told == [], "the run could still be told by the one that made it"
    after.tick(quiet, 1000 + S.MAX_RUN_S + S.LOST_AFTER_S)
    assert after.told == [("run_failed", ["u_1"])]


def test_a_run_that_was_given_up_as_lost_is_told():
    w = World()
    sch = w.s.create(OWNER, **ROOM)
    w.roles["u_1"] = ("sales",)
    with w.s._store.tx() as db:                                       # its worker is gone in the middle of it
        db.mark(sch, 0, 1000)
        db.open_run(sch, f"srun_{sch.id}_v1_0", 0, 1900)
    w.tick(quiet, 1901)
    assert w.told == [("run_failed", ["u_1"])]


# -- who may know, at the moment it is sent ----------------------------------------------------------------------------
def test_a_pause_is_told_to_the_owner_and_to_every_admin_once():
    w = World()
    sch = w.s.create(OWNER, **ROOM)
    w.roles["u_1"] = ("viewer",)
    w.tick(quiet, 1000)
    assert w.told == [("paused_permission", ["u_1", "u_boss"])], "the owner is an admin too, and is named once"
    assert not w.s.get(OWNER, sch.id).active


def test_who_lost_the_role_or_left_before_it_was_sent_is_not_told():
    w = World()
    w.s.create(OWNER, **ROOM)
    w.down.add("agent.notice_sent")
    w.tick(quiet, 1000)
    w.down.clear()
    w.roles["u_1"] = ("viewer",)
    w.tick(quiet, 1000 + HOUR)
    assert w.told == [] and w.s.pending_notices("t_acme") == ()

    w = World()                                                       # a pause: an admin of now, not of then
    w.s.create(OWNER, **ROOM)
    w.down.add("agent.notice_sent")
    w.roles["u_1"] = ("viewer",)
    w.tick(quiet, 1000)
    w.down.clear()
    w.roles["u_1"], w.admins["t_acme"] = (), ("u_new",)
    w.tick(quiet, 1000 + HOUR)
    assert w.told == [("paused_permission", ["u_new"])]


@pytest.mark.parametrize("roles,admins", [(None, ("u_boss",)), (["sales"], ("u_boss",)), (("sales",), None),
                                          (("sales",), ["u_boss"]), (("sales",), ("",)), ("sales", ("u_boss",))])
def test_an_unknown_answer_is_not_nobody(roles, admins):
    sent = []
    n = AppNotifier(lambda t: admins, lambda t, u: roles, sent.append)
    with pytest.raises(ValueError):
        n.notify(notice_for("t_acme", "sch_1", "u_1", "budget_exhausted", 1, 0))
    assert sent == []


def test_one_event_names_a_hundred_people_at_most_and_the_log_says_how_many_are_left_out(caplog):
    sent, admins = [], tuple(f"u_{i}" for i in range(2, 122))
    n = AppNotifier(lambda t: admins + admins[:5], lambda t, u: ("sales",), sent.append)
    n.notify(notice_for("t_acme", "sch_1", "u_1", "repeated_failures", 1, 1000))
    assert sent[0]["data"]["recipients"] == ["u_1", *admins[:99]] and "21 of 121 people are not told" in caplog.text
    AppNotifier(lambda t: admins[:99], lambda t, u: ("sales",), sent.append).notify(
        notice_for("t_acme", "sch_1", "u_1", "repeated_failures", 1, 1000))
    assert len(sent[1]["data"]["recipients"]) == 100 and caplog.text.count("are not told") == 1


def test_in_a_company_without_an_admin_the_owner_is_told_of_the_pause_once_and_the_admins_when_there_is_one():
    w = World()
    sch = w.s.create(OWNER, **ROOM)
    w.admins["t_acme"], w.roles["u_1"] = (), ("viewer",)
    quarters(w, quiet, 0, 3)
    assert w.told == [("paused_permission", ["u_1"])] and w.alerts == [("notice_stuck", "t_acme", sch.id)]
    assert [n.owner_told for n in w.s.pending_notices("t_acme")] == [True], "kept for the admins"
    w.admins["t_acme"] = ("u_new", "u_1")
    quarters(w, quiet, 3, 5)
    assert w.told[1:] == [("paused_permission", ["u_new"])] and w.s.pending_notices("t_acme") == ()


def test_an_owner_who_left_a_company_without_an_admin_is_told_of_the_pause_only_when_they_are_back():
    w = World()
    w.s.create(OWNER, **ROOM)
    w.admins["t_acme"], w.roles["u_1"] = (), ()
    w.tick(quiet, 1000)
    assert w.told == [] and len(w.s.pending_notices("t_acme")) == 1
    w.roles["u_1"] = ("viewer",)
    w.tick(quiet, 1000 + HOUR)
    assert w.told == [("paused_permission", ["u_1"])]


def test_a_pause_that_the_owner_could_not_be_told_of_is_told_later():
    w = World()
    w.s.create(OWNER, **ROOM)
    w.admins["t_acme"], w.roles["u_1"] = (), ("viewer",)
    w.down.add("agent.notice_sent")
    w.tick(quiet, 1000)
    w.down.clear()
    w.tick(quiet, 1000 + HOUR)
    assert w.told == [("paused_permission", ["u_1"])]


def test_the_notifier_needs_all_three_ports():
    for missing in range(3):
        with pytest.raises(TypeError):
            AppNotifier(*[None if i == missing else (lambda *a: ()) for i in range(3)])


def test_a_notice_holds_ids_and_codes_and_never_an_amount_or_a_text():
    ok = dict(notice_id="srun_sch_1_v2_7_end", tenant_id="t", schedule_id="sch_1", owner_id="u", reason="run_drafts",
              version=3, at=0, agent_role="sales", drafts=2)
    assert AgentNotice(**ok).message_key == "notifications.agents.run_drafts"
    for bad in (dict(reason="free text"), dict(drafts=0), dict(drafts=True), dict(reason="run_done"),
                dict(notice_id="sch_1_v2_suspended"), dict(notice_id="srun_sch_2_v2_7_end"),
                dict(notice_id="srun_sch_1_v2_7_end\n"), dict(agent_role=None), dict(owner_told=1)):
        with pytest.raises(ValueError):
            AgentNotice(**ok | bad)
    assert not RUN_ENDS & set(PAUSES)


# -- when ---------------------------------------------------------------------------------------------------------------
def test_a_pause_is_told_before_the_next_agent_starts():
    w = World()
    first, second = w.s.create(OWNER, **ROOM), w.s.create(OTHER, **ROOM)
    w.roles["u_1"], at_start = ("viewer",), []
    w.tick(lambda ctx: at_start.append(w.told), 1000)
    assert at_start == [[("paused_permission", ["u_1", "u_boss"])]] and first.id != second.id


def test_a_company_whose_channel_hangs_or_fails_does_not_hold_back_the_others(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(S.time, "monotonic", lambda: now[0])
    asked = []

    class Channel:
        def notify(self, notice):
            asked.append(notice.tenant_id)
            if notice.tenant_id == "t_acme":
                now[0] += 60                                          # it hangs until its own time limit, then fails
                raise TimeoutError
    w = World(notifier=Channel())
    for _ in range(4):
        w.s.create(OWNER, **ROOM)
    for _ in range(2):
        w.s.create(OTHER, **ROOM)
    w.roles.update(u_1=("viewer",), u_9=("viewer",))
    w.tick(quiet, 1000)
    w.tick(quiet, 1001)
    assert asked.count("t_acme") == 1, "it has its next turn in 5 minutes, with all of its notices"
    assert asked.count("t_beta") == 2 and w.s.pending_notices("t_beta") == ()
    w.tick(quiet, 1001 + S.NOTICE_BASE_S)
    assert asked.count("t_acme") == 2 and len(w.s.pending_notices("t_acme")) == 4


def test_a_company_with_many_notices_leaves_room_for_the_others_in_the_same_round(monkeypatch):
    now, order = [0.0], []
    monkeypatch.setattr(S.time, "monotonic", lambda: now[0])

    class Slow:
        def notify(self, notice):
            now[0] += 1.5
            order.append(notice.tenant_id)
    w = World(notifier=None)
    for _ in range(5):
        w.s.create(OWNER, **ROOM)
    w.s.create(OTHER, **ROOM)
    w.roles.update(u_1=("viewer",), u_9=("viewer",))
    w.tick(quiet, 1000)
    w.s._notifier = Slow()
    w.tick(quiet, 1300)
    assert order == ["t_acme", "t_beta"]


def quarters(w, agent, first, last):
    """The scheduler looks every 15 minutes, from one day to another."""
    for at in range(1000 + first * DAY, 1000 + last * DAY, 900):
        w.tick(agent, at)


def count_calls(w):
    calls, send = [], w.notifier.notify
    w.notifier.notify = lambda notice: (calls.append(len(w.alerts)), send(notice))
    return calls


def test_a_notice_nobody_could_deliver_for_long_alerts_the_platform_once():
    w = World()
    sch = w.s.create(OWNER, **ROOM)
    w.admins["t_acme"], w.roles["u_1"] = (), ("viewer",)
    calls = count_calls(w)
    quarters(w, quiet, 0, 6)
    assert len(w.s.pending_notices("t_acme")) == 1, "never dropped"
    assert w.alerts == [("notice_stuck", "t_acme", sch.id)] and calls.count(0) == STUCK_AFTER


@pytest.mark.parametrize("agent,cadence", [(quiet, DAY), (digest_agent, DAY), (digest_agent, HOUR), (boom, DAY)],
                         ids=["daily", "daily drafts", "hourly drafts", "daily failure"])
def test_newer_news_does_not_hide_that_nobody_is_told(agent, cadence):
    """Every run replaces the notice of the one before. A channel that is down for ten days is still one alert."""
    w = World()
    sch = w.s.create(OWNER, **ROOM | {"cadence_s": cadence, "run_cap": 100})
    calls, stuck = count_calls(w), ("notice_stuck", "t_acme", sch.id)
    w.s._count_failure = lambda sch: None                             # no pause after three failures: only the news counts
    w.down.add("agent.notice_sent")
    quarters(w, agent, 0, 10)
    assert w.alerts == [stuck] and calls.count(0) == STUCK_AFTER, "at the tenth failure, and once"
    w.down.clear()
    quarters(w, agent, 10, 12)
    assert w.told and w.s.pending_notices("t_acme") == ()
    calls.clear()
    w.down.add("agent.notice_sent")
    quarters(w, agent, 12, 16)
    assert w.alerts == [stuck] * 2 and calls.count(1) == STUCK_AFTER, "after a delivery it counts from the start"


def test_newer_news_takes_the_place_of_a_notice_that_cannot_be_read():
    w = World()
    w.s.create(OWNER, **ROOM)
    w.down.add("agent.notice_sent")
    w.tick(quiet, 1000)
    with w.s._store.tx() as db:
        db.c.execute("UPDATE notice SET attempts='x'")
    w.down.clear()
    w.tick(quiet, 1000 + HOUR)
    assert w.told == [], "its next try is unknown"
    w.tick(quiet, 1000 + DAY)
    w.tick(quiet, 1000 + DAY + S.NOTICE_BASE_S)                       # after the pause that every failure costs
    assert w.told == [("run_done", ["u_1"])] and w.s.pending_notices("t_acme") == ()


def test_an_alert_that_did_not_get_through_is_given_again():
    w, heard = World(), []
    w.s.create(OWNER, **ROOM)
    w.down.add("agent.notice_sent")

    def on_alert(*a):
        heard.append(a)
        if len(heard) < 3:
            raise OSError("alerting down")
    w.s._on_alert = on_alert
    quarters(w, quiet, 0, 8)
    assert len(heard) == 3 and w.s.pending_notices("t_acme")


# -- the store ---------------------------------------------------------------------------------------------------------
def test_without_a_notifier_the_ends_of_runs_do_not_pile_up_and_with_a_broken_one_only_the_last_of_a_kind_waits():
    w = World(notifier=None)
    w.s.create(OWNER, **ROOM | {"cadence_s": 1800})
    for i in range(5):
        w.tick(digest_agent, 1000 + i * 1800)
    assert w.s.pending_notices("t_acme") == ()
    w = World()
    w.s.create(OWNER, **ROOM | {"cadence_s": 1800})
    w.down.add("agent.notice_sent")
    for i in range(5):
        rec = w.tick(digest_agent, 1000 + i * 1800)[0]
    assert [(n.notice_id, n.reason) for n in w.s.pending_notices("t_acme")] == [(f"{rec.run_id}_end", "run_drafts")]


def test_a_late_failure_told_by_another_worker_does_not_swallow_the_true_end(tmp_path):
    """The other worker sends "failed" for a run it takes for gone, while the first one says what really became of it."""
    ScheduleStore.create(tmp_path / "s.db")
    a, b = World(ScheduleStore(tmp_path / "s.db")), World(ScheduleStore(tmp_path / "s.db"))
    a.s.create(OWNER, **ROOM)
    ended = []

    class Slow:
        def notify(self, notice):
            b.notifier.notify(notice)
            if len(b.told) == 1:                                      # while it sends, the first worker ends its round
                a.s._end(ended[0], None)
    b.s._notifier, a.s._send_notices = Slow(), lambda now: None
    a.tick(digest_agent, 1000, hand_over=lambda rec: (ended.append(rec), 1 / 0))
    with a.s._store.tx() as db:                                       # as `_settle` left it, before the end was told
        db.c.execute("UPDATE notice SET due=1900")
    b.tick(quiet, 1000 + S.MAX_RUN_S + S.LOST_AFTER_S)
    assert [k for k, _ in b.told] == ["run_failed"], "the true end waits until the wrong news is out"
    b.tick(quiet, 1000 + S.MAX_RUN_S + S.LOST_AFTER_S + S.NOTICE_BASE_S)
    assert [k for k, _ in b.told] == ["run_failed", "run_drafts"] and b.s.pending_notices("t_acme") == ()


def test_a_failure_told_too_early_is_corrected_also_when_the_same_news_was_told_today():
    w = World()
    w.s.create(OWNER, **ROOM | {"cadence_s": 1800})
    w.tick(quiet, 1000)

    def hand_over(rec):
        with w.s._store.tx() as db:                                   # another worker took the run for gone and said so
            db.drop_notice("t_acme", f"{rec.run_id}_end", "run_failed")
        return 0, "", ""
    w.tick(quiet, 1000 + 1800, hand_over=hand_over)
    assert [k for k, _ in w.told] == ["run_done", "run_done"]


def test_a_worker_whose_round_takes_long_is_not_taken_for_gone(tmp_path):
    """Three runs of more than eight minutes each: the first end is told 25 minutes after its run, and only as it was."""
    ScheduleStore.create(tmp_path / "s.db")
    a, b = World(ScheduleStore(tmp_path / "s.db")), World(ScheduleStore(tmp_path / "s.db"))
    for who in (OWNER, OTHER, OTHER):
        a.s.create(who, **ROOM)
    b.s._run = lambda *_: None                                        # it starts no run, and sends what is due

    def slow(ctx):
        a.clock.t += 500
        b.tick(quiet, a.clock.t)                                      # the other worker looks every few minutes
        call(ctx)
    assert [r.outcome for r in a.tick(slow, 1000)] == ["completed"] * 3 and a.clock.t == 2500
    b.tick(quiet, 2500 + S.MAX_RUN_S + S.LOST_AFTER_S)
    assert b.told == [] and [k for k, _ in a.told] == ["run_done"] * 3


@pytest.mark.parametrize("sent", [True, False], ids=["sent", "being sent"])
@pytest.mark.parametrize("stopped", [True, False], ids=["switched off since", "still on"])
@pytest.mark.parametrize("code,kinds", [("", ["run_done"]), ("run_failed", [])], ids=["finished", "failed"])
def test_what_another_worker_told_too_early_is_put_right_once_and_only_when_it_was_wrong(sent, stopped, code, kinds):
    w = World()
    sch = w.s.create(OWNER, **ROOM | {"cadence_s": 1800})
    w.tick(quiet, 1000)                                               # so "finished" is no news today
    w.tick(boom, 2800)                                                # nor is "did not finish"

    def hand_over(rec):
        with w.s._store.tx() as db:
            if sent:
                db.drop_notice("t_acme", f"{rec.run_id}_end", "run_failed")
            else:
                assert db.take_notice("t_acme", f"{rec.run_id}_end", 10_000, S._notice_wait)
        if stopped:
            w.s.disable(OWNER, sch.id)
        return 0, code, ""
    w.tick(quiet, 4600, hand_over=hand_over)
    if not sent:
        assert len(w.told) == 2, "it waits until the other worker is done, else its wrong news would come last"
        w.tick(quiet, 10_000 + S.NOTICE_BASE_S)
    assert [k for k, _ in w.told] == ["run_done", "run_failed", *kinds] and w.s.pending_notices("t_acme") == ()


@pytest.mark.parametrize("answer", [None, (True, "", ""), (-1, "", ""), ("2", "", ""), (1,)])
def test_a_host_that_answers_nonsense_ends_the_round_of_nobody(answer):
    w = World()
    first, second = w.s.create(OWNER, **ROOM), w.s.create(OTHER, **ROOM)
    recs = w.tick(digest_agent, 1000, hand_over=lambda r: answer if r.schedule_id == first.id else (1, "", ""))
    assert len(recs) == 2 and ("run_drafts", ["u_9"]) in w.told
    w.tick(quiet, 1000 + S.MAX_RUN_S + S.LOST_AFTER_S)
    assert ("run_failed", ["u_1"]) in w.told and second.id != first.id


def test_a_notice_that_makes_no_sense_stops_neither_the_tick_nor_the_others():
    w = World()
    first = w.s.create(OWNER, **ROOM)
    w.s.create(OTHER, **ROOM)
    with w.s._store.tx() as db:
        db.c.execute("INSERT INTO notice (tenant_id, notice_id, schedule_id, owner_id, reason, version, at) VALUES "
                     "('t_acme', 'x', ?, 'u_1', 'no such reason', 1, 0)", (first.id,))
    assert len(w.tick(quiet, 1000)) == 2 and ("run_done", ["u_9"]) in w.told


def test_a_channel_that_is_down_for_weeks_keeps_one_notice_of_a_kind():
    w = World()
    w.s.create(OWNER, **ROOM)
    w.down.add("agent.notice_sent")
    for day in range(10):
        rec = w.tick(quiet, 1000 + day * DAY)[0]
    assert [n.notice_id for n in w.s.pending_notices("t_acme")] == [f"{rec.run_id}_end"]


def test_notices_of_the_store_before_this_change_are_still_sent(tmp_path, monkeypatch):
    from runtime import schedule_store as B
    monkeypatch.setattr(B, "MIGRATIONS", B.MIGRATIONS[:1])
    ScheduleStore.create(tmp_path / "s.db")
    monkeypatch.undo()
    import sqlite3
    c = sqlite3.connect(tmp_path / "s.db")
    c.execute("INSERT INTO schedule (id, tenant_id, owner_id, agent_role, tools, cadence_s, start_at, run_cap, period_s, "
              "period_cap, version, active) VALUES ('sch_1','t_acme','u_1','sales','[]',86400,0,1,86400,1,1,0)")
    c.execute("INSERT INTO notice (tenant_id, notice_id, schedule_id, owner_id, reason, version, at) VALUES "
              "('t_acme','sch_1_v1_suspended','sch_1','u_1','budget_exhausted',1,500)")
    c.commit()
    c.close()
    w = World(ScheduleStore(tmp_path / "s.db"))
    w.tick(quiet, 1000)
    assert w.told == [("paused_budget", ["u_1", "u_boss"])] and rows(w.s, "SELECT * FROM notice") == []


def test_what_is_logged_names_no_person(caplog):
    caplog.set_level(logging.INFO)
    w = World()
    w.s.create(OWNER, **ROOM)
    w.down.add("agent.notice_sent")
    w.tick(quiet, 1000)
    w.down.clear()
    w.roles["u_1"] = ("viewer",)
    w.tick(quiet, 5000)
    assert "nobody may see it" in caplog.text and "u_1" not in caplog.text and json.dumps(w.told) == "[]"


def test_a_notice_waits_no_longer_because_the_clock_ran_ahead():
    w = World()
    w.s.create(OWNER, **ROOM)
    w.down.add("agent.notice_sent")
    w.tick(quiet, 1000)
    w.tick(quiet, 1000 + 300 * DAY)                                   # a wrong clock: the next attempt lies far ahead
    w.down.clear()
    for later in (2000, 2060, 2120):                                  # it is set right again and followed
        try:
            w.tick(quiet, later)
        except S.ScheduleRefused:
            pass
    assert w.told == []
    w.tick(quiet, 2120 + S.MAX_RUN_S + S.LOST_AFTER_S)
    assert {k for k, _ in w.told} == {"run_done"} and w.s.pending_notices("t_acme") == ()
