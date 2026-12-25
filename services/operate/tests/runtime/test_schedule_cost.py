"""OPR-013 (ADR-0064 item 5, Proposed; Q-599): an agent with an AI model does not run while the cost of a run cannot be read.
The port's feed of `meter.ai_usage` events is the only way to read it; a contract method does not exist yet."""
import pytest

from runtime import schedule as S
from runtime.model_call_fake import FakeModelCallPort
from schedule_state import fails
from test_schedule import DAY, OWNER, call, digest_agent, fake_port, make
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
