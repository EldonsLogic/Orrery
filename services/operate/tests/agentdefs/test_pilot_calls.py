"""OPR-016 (ADR-0130 item 10): what one company may have under way next to the total of all, and what a call that never
comes back takes from whom."""
import threading
import time
from datetime import date

import pytest

from agentdefs import desk
from agentdefs.desk import Bounded
from agentdefs.turns import Turns

WAIT = 10


@pytest.fixture
def hung():
    """`hung(ask, tenant)` leaves a call of that company behind that has not come back when its time is over."""
    go = threading.Event()

    def leave(ask, tenant, timeout_s=0.01):
        with pytest.raises(TimeoutError):
            ask.call(tenant, go.wait, WAIT, timeout_s=timeout_s)
    leave.go = go
    yield leave
    go.set()


def counts(ask):
    return ask._in_time, ask._late, sum(ask._out.values())


def test_companies_that_hang_take_no_place_of_a_company_with_a_free_share(hung, monkeypatch):
    monkeypatch.setattr(desk, "CALLS_IN_TIME", 4)
    ask = Bounded(WAIT)
    for i in range(20):
        hung(ask, f"t_{i}")
        assert ask.call("t_free", lambda: "answer") == "answer"
    assert counts(ask) == (0, 20, 20)


def test_there_is_a_total_of_calls_under_way_next_to_the_share(monkeypatch):
    monkeypatch.setattr(desk, "CALLS_IN_TIME", 4)
    ask, go, started = Bounded(WAIT), threading.Event(), threading.Barrier(5, timeout=WAIT)
    threads = [threading.Thread(target=ask.call, args=(f"t_{i // 2}", lambda: (started.wait(), go.wait(WAIT))))
               for i in range(4)]
    [t.start() for t in threads]
    started.wait()
    with pytest.raises(TimeoutError, match="all companies"):
        ask.call("t_free", lambda: pytest.fail("a fifth thread"))
    go.set()
    [t.join(WAIT) for t in threads]
    assert ask.call("t_free", lambda: "answer") == "answer" and counts(ask) == (0, 0, 0)


def test_there_is_a_total_of_calls_that_never_came_back(hung, monkeypatch, caplog):
    monkeypatch.setattr(desk, "CALLS_LATE", 5)
    ask = Bounded(WAIT)
    for i in range(5):
        hung(ask, f"t_{i}")
    with pytest.raises(TimeoutError, match="all companies"):
        ask.call("t_free", lambda: pytest.fail("one more thread"))
    assert "5 late" in caplog.text


def test_a_company_keeps_its_share_until_its_calls_come_back(hung):
    ask, back = Bounded(WAIT), threading.Event()
    for _ in range(desk.CALLS_PER_COMPANY):
        hung(ask, "t_a")
    with pytest.raises(TimeoutError, match="this company"):
        ask.call("t_a", back.set)
    hung.go.set()
    for _ in range(100):
        if counts(ask) == (0, 0, 0):
            break
        back.wait(0.05)
    assert counts(ask) == (0, 0, 0) and not back.is_set() and ask.call("t_a", lambda: 1) == 1


def test_a_look_into_a_store_waits_no_longer_than_the_shorter_limit(monkeypatch):
    monkeypatch.setattr(desk, "LOOKUP_TIMEOUT_S", 0.05)
    go, began = threading.Event(), time.monotonic()
    with pytest.raises(TimeoutError):
        Bounded(WAIT).lookup(lambda tenant: go.wait(WAIT))("t_a")
    go.set()
    assert time.monotonic() - began < WAIT / 2
    assert Bounded(WAIT).lookup(lambda tenant, user: (tenant, user))("t_a", "u_1") == ("t_a", "u_1")


def test_the_list_goes_on_from_the_last_date_or_from_the_tools_own_place():
    day, turns = date(2026, 11, 1), Turns()
    asked = turns.query(day)
    assert "cursor" not in asked and [f["op"] for f in asked["filter"]] == ["lte", "gt"]
    turns.page([(day, "M-1")], "c2")
    went_on = turns.query(day.replace(day=5))
    assert went_on["cursor"] == "c2", "a page of one date goes on at the tool's own place"
    assert went_on["filter"] == asked["filter"], "and with the question that place belongs to"
    turns.page([(day, "M-2"), (day.replace(day=2), "M-3")], "c3")
    went_on = turns.query(day.replace(day=5))
    assert "cursor" not in went_on and went_on["filter"][-1] == {"field": "due_date", "op": "gte", "value": "2026-11-02"}
    assert went_on["filter"][0]["value"] == "2026-11-05"


def test_the_numbers_are_those_of_the_decision():
    assert (desk.CALLS_PER_COMPANY, desk.CALLS_IN_TIME, desk.CALLS_LATE) == (3, 60, 300)
    assert (desk.CALL_TIMEOUT_S, desk.LOOKUP_TIMEOUT_S) == (10.0, 2.0)
