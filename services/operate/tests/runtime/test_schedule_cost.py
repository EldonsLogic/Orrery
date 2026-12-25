"""OPR-013 (ADR-0064 item 5, Proposed; Q-599): an agent with an AI model does not run while the cost of a run cannot be read.
The port's feed of `meter.ai_usage` events is the only way to read it; a contract method does not exist yet."""
import copy

import pytest

from runtime import schedule as S
from runtime.model_call_fake import FakeModelCallPort
from runtime.schedule_store import ScheduleStore
from schedule_state import fails
from schedule_worker import scheduler
from test_schedule import DAY, OWNER, REQ, Clock, call, digest_agent, fake_port, make
from test_schedule_kill import RICH

CAP = RICH["run_cap"]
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
    """One feed for all runs, as a real one has it. An event is hidden while its place in the order is in `hidden`."""

    def __init__(self, store=None):
        self.all, self.hidden, self.down, self.sent, self.alerts = [], set(), False, 0, []
        self.clock, self.audit, self.store = Clock(0), [], store or ScheduleStore.in_memory()
        self.s = self.worker()
        self.sch = self.s.create(OWNER, **RICH)

    def worker(self):
        return scheduler(self.store, self.clock, self.audit, port_factory=self.port, on_alert=lambda *a: self.alerts.append(a))

    def port(self, principal, budgets):
        real, feed = fake_port(principal, budgets), self

        class Shared:
            layers = real.layers
            principal = real.principal

            @property
            def events(self):
                if feed.down:
                    raise OSError("the meter is down")
                return [e for i, e in enumerate(feed.all) if i not in feed.hidden]

            def complete(self, request):
                feed.sent += 1
                known = len(real.events)
                try:
                    return real.complete(request)
                finally:
                    feed.all += real.events[known:]
        return Shared()

    def day(self, n, agent=digest_agent):
        self.clock.t = 1000 + n * DAY
        return ends(self.s.tick(agent))[0]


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


def twice(ctx):
    for _ in range(2):
        call(ctx)
    ctx.draft("customer_note.create", {"text": "follow up"})


def test_the_cost_of_the_first_call_does_not_pass_for_that_of_the_second():
    w = Feed()
    w.hidden = {1}
    assert w.day(0, twice) == UNREADABLE and w.sent == 2
    assert w.day(1) == UNREADABLE and w.sent == 2, "one of the two costs is there, and one is not"
    w.hidden = set()
    assert w.day(2) == OK


@pytest.mark.parametrize("port_too,sent,cost", [(False, 1, 1), (True, 0, 0)])
def test_a_feed_that_breaks_during_a_call_starts_the_agent_again_when_it_is_back(port_too, sent, cost, monkeypatch):
    w, real = Feed(), FakeModelCallPort.complete

    def breaks(self, request):
        w.down = True
        if port_too:
            raise ConnectionError("gone")
        return real(self, request)
    monkeypatch.setattr(FakeModelCallPort, "complete", breaks)
    assert w.day(0) == (("failed", "platform_unavailable", "") if port_too else UNREADABLE)
    assert w.day(1) == UNREADABLE and w.sent == 1 and len(w.all) == sent
    assert w.s.period_spent(OWNER, w.sch.id) == CAP
    monkeypatch.setattr(FakeModelCallPort, "complete", real)
    w.down = False
    assert w.day(2) == OK == w.day(3) and w.sent == 3, "nobody has to start it: what the first call cost is there"
    assert len(w.alerts) == cost, "an alert when a call was made and its cost is owed"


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
        r = copy.deepcopy(REQ)
        r.update(caller=ctx.caller(), call_id=f"{ctx.run_id}_c1", idempotency_key=f"{ctx.run_id}:c1", tools=[],
                 blocks=[{"content_id": "p_rules", "trust": "platform", "data_class": "C0"}], max_output_tokens=100,
                 min_output_tokens=50, thread_tainted=True)
        got.extend(ctx.complete(r)["replayed"] for _ in range(2))
        ctx.draft("customer_note.create", {"text": "follow up"})
    assert w.day(0, again) == OK and got == [False, True] and len(w.all) == 1
    assert w.s.period_spent(OWNER, w.sch.id) == w.all[0]["data"]["cost_micro_usd"] < CAP


def test_an_error_of_the_port_with_a_second_try_ends_no_run_and_costs_the_whole_cap():
    w = Feed()
    real, broken = w.port, [True]

    def port(principal, budgets):
        p = real(principal, budgets)
        go = p.complete

        def complete(request):
            if broken and broken.pop():
                raise ConnectionError("gone")
            return go(request)
        p.complete = complete
        return p
    w.s._factory = port

    def tries_again(ctx):
        try:
            call(ctx)
        except S.ScheduleRefused as exc:
            assert (exc.code, exc.detail) == ("platform_unavailable", "")
        digest_agent(ctx)
    assert w.day(0, tries_again) == OK and w.sent == 1 and w.alerts == []
    assert w.s.period_spent(OWNER, w.sch.id) == CAP, "what the first try cost is not known"
    assert w.day(1) == OK
