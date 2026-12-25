"""OPR-013 (ADR-0064 item 5, Proposed; Q-599): an agent with an AI model does not run while the cost of a run cannot be read.
The port's feed of `meter.ai_usage` events is the only way to read it; a contract method does not exist yet."""
import copy
import threading

import pytest

from runtime import schedule as S
from runtime.model_call_fake import FakeModelCallPort, ModelCallRefused
from runtime.schedule_store import ScheduleStore
from schedule_state import fails
from schedule_worker import scheduler
from test_schedule import DAY, OWNER, REQ, Clock, call, digest_agent, fake_port, make
from test_schedule_kill import RICH
from test_schedule_tell import OTHER

CAP, WAIT = RICH["run_cap"], 10
UNREADABLE = ("failed", "platform_unavailable", "cost_unreadable")


class Port(FakeModelCallPort):
    """`feed(events)` is what the scheduler gets to read; `sent` counts the calls that went out."""
    feed, sent = staticmethod(lambda events: events), 0

    def __getattribute__(self, name):
        if name == "events" and not object.__getattribute__(self, "__dict__").get("inside"):
            return type(self).feed(object.__getattribute__(self, "events"))
        return object.__getattribute__(self, name)

    def complete(self, request):
        type(self).sent += 1
        self.__dict__["inside"] = True
        try:
            return super().complete(request)
        finally:
            self.__dict__["inside"] = False


def missing(events):
    raise AttributeError("events")


def broken(events):
    raise OSError("the meter is down")


def silent(events):
    return events[:0]


def later(events):
    """Readable until the first call has been made."""
    return missing(events) if events else events


def wrong(events):
    return [e | {"data": e["data"] | {"cost_micro_usd": "100"}} for e in events]


def world(feed):
    port = type("P", (Port,), {"feed": staticmethod(feed), "sent": 0})
    s, clock, events, _ = make(factory=lambda p, b: fake_port(p, b, cls=port))
    return s, clock, events, port, s.create(OWNER, **RICH)


def ends(recs):
    return [(r.outcome, r.code, r.detail) for r in recs]


@pytest.mark.parametrize("feed", [missing, broken, lambda events: None])
def test_an_agent_with_a_model_does_not_run_while_the_cost_of_a_run_cannot_be_read(feed):
    s, clock, events, port, sch = world(feed)
    for day in range(4):
        clock.t = 1000 + day * DAY
        recs = s.tick(digest_agent)
        assert ends(recs) == [UNREADABLE] and recs[0].drafts == () and recs[0].cost == 0
    assert port.sent == 0 and s.period_spent(OWNER, sch.id) == 0, "no call goes out, so nothing is owed"
    assert fails(s) == {} and s.get(OWNER, sch.id).active, "our outage, not the agent's failure"
    told = [e["data"] for e in events if e["type"] == "agent.run_failed"]
    assert {(d["code"], d["detail"]) for d in told} == {UNREADABLE[1:]} and len(told) == 4
    port.feed = staticmethod(lambda events: events)
    clock.t = 1000 + 4 * DAY
    assert ends(s.tick(digest_agent)) == [("completed", "", "")], "it runs as soon as the cost can be read"


@pytest.mark.parametrize("feed,sent", [(missing, 0), (silent, 1), (later, 1), (wrong, 1)])
def test_an_agent_that_goes_on_all_the_same_hands_over_nothing(feed, sent):
    s, clock, _, port, sch = world(feed)
    got, refused = [], []

    def stubborn(ctx):
        for _ in range(3):
            try:
                got.append(call(ctx))
            except S.ScheduleRefused as exc:
                refused.append((exc.code, exc.detail))
        ctx.draft("customer_note.create", {"text": "made up"})
    clock.t = 1000
    rec = s.tick(stubborn)[0]
    assert (rec.outcome, rec.code, rec.detail) == UNREADABLE and rec.drafts == ()
    assert got == [] and refused == [UNREADABLE[1:]] * 3 and port.sent == sent, "at most one call, and no answer"
    assert rec.cost == s.period_spent(OWNER, sch.id) == CAP * sent, "a call whose cost is not known costs the whole cap"
    assert fails(s) == {}


def test_an_agent_that_fails_after_it_is_not_blamed():
    s, clock, _, _, sch = world(missing)

    def falls_over(ctx):
        try:
            call(ctx)
        except S.ScheduleRefused:
            raise ValueError("no answer") from None
    clock.t = 1000
    assert ends(s.tick(falls_over)) == [UNREADABLE] and fails(s) == {}


def test_an_agent_without_a_model_needs_no_cost():
    s, clock, _, port, _ = world(missing)
    clock.t = 1000
    rec = s.tick(lambda ctx: ctx.draft("customer_note.create", {"text": "follow up"}))[0]
    assert (rec.outcome, len(rec.drafts), rec.cost, port.sent) == ("completed", 1, 0, 0)


# -- after a call whose cost never appeared: no second one ---------------------------------------------------------------
class Feed:
    """One feed for all runs, as a real one has it. An event is hidden while its place in the order is in `hidden`, or its
    company in `silent`. `ways`: how the calls of a company end. For one in `tears` the feed breaks once after each call."""

    def __init__(self, store=None):
        self.all, self.hidden, self.down, self.sent, self.alerts = [], set(), False, 0, []
        self.silent, self.ways, self.tears, self.torn, self.asked = set(), {}, set(), set(), []
        self.clock, self.audit, self.store = Clock(0), [], store or ScheduleStore.in_memory()
        self.s = self.worker()
        self.sch = self.s.create(OWNER, **RICH)

    def worker(self):
        return scheduler(self.store, self.clock, self.audit, port_factory=self.port, on_alert=lambda *a: self.alerts.append(a))

    def port(self, principal, budgets):
        real, feed, company = fake_port(principal, budgets), self, principal["tenant_id"]

        class Shared:
            layers = real.layers
            principal = real.principal

            @property
            def events(self):
                if feed.down or company in feed.torn:
                    feed.torn.discard(company)
                    raise OSError("the meter is down")
                return [e for i, e in enumerate(feed.all) if i not in feed.hidden and e["tenant_id"] not in feed.silent]

            def complete(self, request):
                feed.sent += 1
                feed.asked.append(company)
                known, way = len(real.events), feed.ways.get(company, "answered")
                try:
                    if way == "refused for free":
                        raise ModelCallRefused(None, "budget_refused", "exceeded")
                    reply = real.complete(request)
                finally:
                    feed.all += real.events[known:]
                    feed.torn |= feed.tears & {company}
                if way == "refused":                              # charged, and what the model wrote is withheld
                    raise ModelCallRefused(None, "filter_blocked", "flagged", reservation_released=False)
                if way == "broke off":
                    raise ConnectionError("gone")
                return reply
        return Shared()

    def day(self, n, agent=digest_agent):
        return self.companies(n, agent)["t_acme"]

    def companies(self, n, agent):
        self.clock.t = 1000 + n * DAY
        return {r.tenant_id: ends([r])[0] for r in self.s.tick(agent)}


OK = ("completed", "", "")


def test_one_call_whose_cost_never_appears_is_the_last_one_until_the_feed_answers_again():
    w = Feed()
    w.hidden = {0}
    assert [w.day(n) for n in range(6)] == [UNREADABLE] * 6
    assert w.sent == 1 and w.s.period_spent(OWNER, w.sch.id) == CAP, "six slots, one paid call"
    assert w.alerts == [("cost_unreadable", "t_acme", w.sch.id)], "we are told, once"
    w.s = w.worker()
    w.s.update(OWNER, w.sch.id, tools=("customer_note.create",))
    assert w.day(6) == UNREADABLE and w.sent == 1, "neither a new process nor an edit starts it again"
    w.hidden = set()
    assert w.day(7) == OK and w.day(8) == OK and w.sent == 3


def test_a_person_can_start_it_again_and_that_costs_one_call_at_most():
    w = Feed()
    w.hidden = {0, 1}
    for n in range(6):
        if n == 3:
            w.s.disable(OWNER, w.sch.id)
            w.s.resume(OWNER, w.sch.id)
        assert w.day(n) == UNREADABLE
    assert w.sent == 2
    w.s.disable(OWNER, w.sch.id)
    w.s.resume(OWNER, w.sch.id)
    assert w.day(6) == OK and w.day(7) == OK and w.sent == 4


def ask(ctx, key):
    """A model call with a key of its own: the same key again gets the same answer."""
    r = copy.deepcopy(REQ)
    r.update(caller=ctx.caller(), call_id=f"{ctx.run_id}_{key}", idempotency_key=f"{ctx.run_id}:{key}", tools=[],
             blocks=[{"content_id": "p_rules", "trust": "platform", "data_class": "C0"}], max_output_tokens=100,
             min_output_tokens=50, thread_tainted=True)
    return ctx.complete(r)


def five_tries(ctx):
    for n in range(5):
        try:
            ask(ctx, f"c{n}")
        except (S.ScheduleRefused, ModelCallRefused):
            pass
    ctx.draft("customer_note.create", {"text": "follow up"})


@pytest.mark.parametrize("way,feed", [("answered", "silent"), ("answered", "breaks"), ("refused", "silent"),
                                      ("refused", "breaks"), ("broke off", "silent"), ("broke off", "breaks")])
def test_a_call_whose_cost_cannot_be_read_is_the_last_one_however_it_ended(way, feed):
    """And the other company, whose costs can be read, goes on."""
    w = Feed()
    w.s.create(OTHER, **RICH)
    w.ways, w.silent, w.tears = {"t_acme": way}, {"t_acme"}, {"t_acme"} if feed == "breaks" else set()
    for n in range(3):
        assert w.companies(n, five_tries) == {"t_acme": UNREADABLE, "t_beta": OK}
    assert (w.asked.count("t_acme"), w.asked.count("t_beta")) == (1, 15)
    assert w.alerts == [("cost_unreadable", "t_acme", w.sch.id)] and w.s.period_spent(OWNER, w.sch.id) == CAP
    w.s.disable(OWNER, w.sch.id)
    w.s.resume(OWNER, w.sch.id)
    assert w.day(3, five_tries) == UNREADABLE and w.asked.count("t_acme") == 2, "one for each time a person starts it"


@pytest.mark.parametrize("way,feed", [("refused", "breaks"), ("broke off", "breaks"), ("refused", "silent"), ("broke off", "silent")])
def test_a_run_that_the_refusal_of_that_call_ended_says_that_its_cost_cannot_be_read(way, feed):
    w = Feed()
    w.ways, w.silent, w.tears = {"t_acme": way}, {"t_acme"}, {"t_acme"} if feed == "breaks" else set()
    assert w.day(0) == UNREADABLE and fails(w.s) == {}


@pytest.mark.parametrize("way,silent", [("refused", False), ("refused for free", True), ("refused for free", False)])
def test_a_refused_call_whose_cost_is_known_pauses_nothing(way, silent):
    """The feed has what it cost, or the port says that nothing was charged."""
    w = Feed()
    w.ways, w.silent = {"t_acme": way}, {"t_acme"} if silent else set()
    assert [w.day(n, five_tries) for n in range(3)] == [OK] * 3 and w.sent == 15 and w.alerts == []
    assert w.s.period_spent(OWNER, w.sch.id) == sum(e["data"]["cost_micro_usd"] for e in w.all) < 3 * CAP


def test_a_port_that_raises_while_the_feed_is_readable_but_empty_pauses_the_agent():
    """It may have been sent and charged before it broke off, and nobody can tell. Sent or not looks the same here."""
    w = Feed()
    w.ways, w.silent = {"t_acme": "broke off"}, {"t_acme"}
    assert [w.day(n, five_tries) for n in range(3)] == [UNREADABLE] * 3 and w.sent == 1
    w.ways, w.silent = {"t_acme": "broke off"}, set()
    assert w.day(3, five_tries) == OK and w.sent == 6, "a call that broke off and whose cost is there pauses nothing"


@pytest.mark.parametrize("way", ["answered", "refused", "broke off"])
def test_a_feed_that_is_late_but_complete_does_not_pause_the_agent_for_good(way):
    w = Feed()
    w.ways, w.silent = {"t_acme": way}, {"t_acme"}
    assert w.day(0, five_tries) == UNREADABLE and w.sent == 1
    w.ways, w.silent = {}, set()
    assert w.day(1, five_tries) == OK == w.day(2, five_tries) and w.sent == 11, "nobody has to start it"
    assert len(w.alerts) == 1


def no_room():
    """The budget holds one run in its period of seven days, and the call of the first day is not known to have cost less."""
    w = Feed()
    w.s.update(OWNER, w.sch.id, period_cap=CAP * 3 // 2)
    w.silent = {"t_acme"}
    assert w.day(0) == UNREADABLE and w.s.period_spent(OWNER, w.sch.id) == CAP
    return w


def test_switching_it_on_again_is_refused_while_the_budget_has_no_room_and_works_when_the_period_is_over():
    w = no_room()
    w.s.disable(OWNER, w.sch.id)
    with pytest.raises(S.ScheduleRefused) as no:
        w.s.resume(OWNER, w.sch.id)
    assert no.value.code == "budget_exhausted"
    w.silent, w.clock.t = set(), 1000 + RICH["period_s"] + 60
    assert w.s.tick(digest_agent) == []                               # it is off; the process ticks every 15 seconds
    w.s.resume(OWNER, w.sch.id)
    assert w.day(8) == OK and w.sent == 2


def test_without_room_in_the_budget_it_does_not_go_on_by_itself_when_the_cost_is_there():
    w = no_room()
    w.silent = set()
    assert w.day(1) == ("refused", "budget_exhausted", "") and w.sent == 1
    assert not w.s.get(OWNER, w.sch.id).active, "its owner has to switch it on again"


def test_a_feed_that_breaks_after_a_call_that_cost_nothing_ends_the_run_and_pauses_nothing():
    w = Feed()
    w.ways, w.tears = {"t_acme": "refused for free"}, {"t_acme"}
    assert [w.day(n, five_tries) for n in range(3)] == [UNREADABLE] * 3 and w.sent == 3 and w.alerts == []
    assert w.s.period_spent(OWNER, w.sch.id) == 3 * CAP, "a feed that cannot be read after a call costs the whole cap"
    w.ways, w.tears = {}, set()
    assert w.day(3) == OK, "nobody has to start it"


def twice(ctx):
    for n in range(2):
        ask(ctx, f"c{n}")
    ctx.draft("customer_note.create", {"text": "follow up"})


# -- one model call of a run at a time ------------------------------------------------------------------------------------
class Slow:
    """The first call of the run waits in the port (`out`) until `go`. `left` is a thread of the agent that made it."""

    def __init__(self, monkeypatch):
        self.out, self.go, self.left, self.said = threading.Event(), threading.Event(), None, []
        real, first = FakeModelCallPort.complete, []

        def complete(port, request):
            if not first:
                first.append(1)
                self.out.set()
                self.go.wait(WAIT)
            return real(port, request)
        monkeypatch.setattr(FakeModelCallPort, "complete", complete)

    def start(self, ctx):
        def step():
            try:
                ask(ctx, "slow")
                self.said.append("answered")
            except S.ScheduleRefused as exc:
                self.said.append((exc.code, exc.detail))
        self.left = threading.Thread(target=step, daemon=True)
        self.left.start()
        assert self.out.wait(WAIT)

    def end(self):
        self.go.set()
        self.left.join(WAIT)
        assert not self.left.is_alive()


@pytest.mark.parametrize("cost", ["known", "hidden"])
def test_a_second_model_call_is_refused_while_one_is_out_so_no_cost_passes_for_that_of_another(cost, monkeypatch):
    """The feed shows the cost of the second one only: with two calls out it would pass for that of the first."""
    w, slow, second = Feed(), Slow(monkeypatch), []
    w.hidden = {0} if cost == "hidden" else set()

    def overlapping(ctx):
        slow.start(ctx)
        for _ in range(2):
            with pytest.raises(S.ScheduleRefused) as no:
                ask(ctx, "second")
            second.append((no.value.code, no.value.detail))
        slow.end()
        if cost == "known":
            ask(ctx, "second")
        ctx.draft("customer_note.create", {"text": "follow up"})
    assert w.day(0, overlapping) == (OK if cost == "known" else UNREADABLE)
    assert second == [("run_failed", "model_call_open")] * 2 and w.sent == (2 if cost == "known" else 1)
    assert slow.said == (["answered"] if cost == "known" else [UNREADABLE[1:]])
    assert w.s.period_spent(OWNER, w.sch.id) == (sum(e["data"]["cost_micro_usd"] for e in w.all) if cost == "known" else CAP)
    assert w.day(1) == (OK if cost == "known" else UNREADABLE) and w.sent == (3 if cost == "known" else 1)


def test_an_agent_that_lets_that_refusal_end_its_run_has_failed_by_itself(monkeypatch):
    w, slow = Feed(), Slow(monkeypatch)

    def overlapping(ctx):
        slow.start(ctx)
        try:
            ask(ctx, "second")
        finally:
            slow.end()
    assert w.day(0, overlapping) == ("failed", "run_failed", "model_call_open") and fails(w.s) == {w.sch.id: 1}


def test_a_model_call_from_inside_a_model_call_is_refused_and_blocks_nothing(monkeypatch):
    """Python may drop an object of the agent while the port runs, and its `__del__` may ask the model."""
    w, real, said, ctxs = Feed(), FakeModelCallPort.complete, [], []

    def complete(port, request):
        try:
            ask(ctxs[0], "inner")
        except S.ScheduleRefused as exc:
            said.append(exc.detail)
        return real(port, request)
    monkeypatch.setattr(FakeModelCallPort, "complete", complete)
    assert w.day(0, lambda ctx: (ctxs.append(ctx), digest_agent(ctx))) == OK
    assert said == ["model_call_open"] and w.sent == 1


def test_a_call_still_out_when_the_agent_ends_pauses_it_until_its_cost_is_there(monkeypatch):
    w, slow = Feed(), Slow(monkeypatch)

    def leaves(ctx):
        slow.start(ctx)
        ctx.draft("customer_note.create", {"text": "without an answer"})
    assert w.day(0, leaves) == UNREADABLE and w.s.period_spent(OWNER, w.sch.id) == CAP
    assert w.alerts == [("cost_unreadable", "t_acme", w.sch.id)] and fails(w.s) == {}
    assert w.day(1) == UNREADABLE and w.sent == 1, "nothing new goes out while the first call may still cost something"
    slow.end()
    assert slow.said == [("run_timeout", "")] and w.day(2) == OK and w.sent == 2, "nobody has to start it: the cost is there"


@pytest.mark.parametrize("cost", ["known", "hidden"])
def test_a_call_that_ends_between_the_agent_and_the_settling_pauses_only_when_its_cost_is_not_there(cost, monkeypatch):
    w, slow = Feed(), Slow(monkeypatch)
    w.hidden = {0} if cost == "hidden" else set()
    check = w.s._check_tools                                          # the first thing asked after the agent has returned

    def late(sch):
        if slow.left is not None and not slow.go.is_set():
            slow.end()
        return check(sch)
    w.s._check_tools = late
    assert w.day(0, slow.start) == UNREADABLE and w.s.period_spent(OWNER, w.sch.id) == CAP
    assert w.day(1) == (OK if cost == "known" else UNREADABLE) and len(w.alerts) == (0 if cost == "known" else 1)
    w.hidden = set()
    assert w.day(2) == OK, "one cost is missing at most, and it is not asked for twice"


def test_a_step_that_only_looks_at_the_feed_when_the_agent_ends_owes_nothing():
    w, looks, go = Feed(), threading.Event(), threading.Event()
    port, left = w.port, []

    def slow_feed(principal, budgets):
        inner = port(principal, budgets)

        class Looks:
            layers, principal, complete = inner.layers, inner.principal, staticmethod(inner.complete)

            @property
            def events(self):
                looks.set()
                go.wait(WAIT)
                return inner.events
        return Looks()

    def leaves(ctx):
        left.append(threading.Thread(target=lambda: pytest.raises(S.ScheduleRefused, ask, ctx, "c0"), daemon=True))
        left[0].start()
        assert looks.wait(WAIT)
    w.s._factory = slow_feed
    assert w.day(0, leaves) == OK
    go.set()
    left[0].join(WAIT)
    w.s._factory = port
    assert w.sent == 0 and w.alerts == [] and w.day(1) == OK


def test_the_cost_of_the_first_call_does_not_pass_for_that_of_the_second():
    w = Feed()
    w.hidden = {1}
    assert w.day(0, twice) == UNREADABLE and w.sent == 2
    assert w.day(1) == UNREADABLE and w.sent == 2, "one of the two costs is there, and one is not"
    w.hidden = set()
    assert w.day(2) == OK


@pytest.mark.parametrize("port_too", [False, True])
def test_a_feed_that_breaks_during_a_call_starts_the_agent_again_when_the_cost_is_there(port_too, monkeypatch):
    w, real = Feed(), FakeModelCallPort.complete

    def breaks(self, request):
        w.down = True
        if port_too:
            raise ConnectionError("gone")
        return real(self, request)
    monkeypatch.setattr(FakeModelCallPort, "complete", breaks)
    assert w.day(0) == w.day(1) == UNREADABLE and w.sent == 1 and len(w.all) == (0 if port_too else 1)
    assert w.s.period_spent(OWNER, w.sch.id) == CAP
    monkeypatch.setattr(FakeModelCallPort, "complete", real)
    w.down = False
    if port_too:
        assert w.day(2) == UNREADABLE and w.sent == 1, "nobody can say whether that call was charged"
        w.s.disable(OWNER, w.sch.id)
        w.s.resume(OWNER, w.sch.id)
    assert w.day(3) == OK == w.day(4) and w.sent == 3, "else nobody has to start it: what the first call cost is there"
    assert len(w.alerts) == 1


def test_an_agent_that_waits_for_a_cost_may_work_without_a_model():
    w = Feed()
    w.hidden = {0}
    assert w.day(0) == UNREADABLE
    assert w.day(1, lambda ctx: ctx.draft("customer_note.create", {"text": "follow up"})) == OK
    assert w.day(2) == UNREADABLE and w.sent == 1, "the cost is still not there"


def test_a_mark_that_cannot_be_read_lets_no_call_go_out():
    w = Feed()
    w.hidden = {0}
    assert w.day(0) == UNREADABLE
    with w.store.tx() as db:
        db.c.execute("UPDATE schedule SET owed_events='x'")
    w.hidden = set()
    assert w.day(1) == UNREADABLE and w.sent == 1


# -- the feed can be read, so nothing is called unreadable -----------------------------------------------------------------
def test_the_same_request_again_owes_nothing_and_ends_no_run():
    w, got = Feed(), []

    def again(ctx):
        got.extend(ask(ctx, "c1")["replayed"] for _ in range(2))
        ctx.draft("customer_note.create", {"text": "follow up"})
    assert w.day(0, again) == OK and got == [False, True] and len(w.all) == 1
    assert w.s.period_spent(OWNER, w.sch.id) == w.all[0]["data"]["cost_micro_usd"] < CAP
