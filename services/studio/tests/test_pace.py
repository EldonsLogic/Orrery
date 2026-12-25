"""How much one visitor of the online judge demo may take at once, and the line for the AI money (WEB-062, ADR-0141 item 8). What the
service does with it is tested in test_online_limits.py."""
from __future__ import annotations

import re
import threading
import time
from contextlib import ExitStack
from pathlib import Path

import pytest

from services.studio import pace
from services.studio.online_store import Limits, SpendRefused


def left(take, most):
    """How many of `most` tries are let in."""
    for n in range(most):
        try:
            take()
        except pace.Busy:
            return n
    return most


def test_requests_come_back_with_the_time_and_a_refused_visitor_takes_nothing_from_the_address():
    now = [0.0]
    p = pace.Pace(lambda: now[0])

    def once(space="a", address="home"):
        with p.one(space, address):
            pass
    assert left(once, 100) == pace.SPACE_RATE[0] == 60
    now[0] += 5
    assert left(once, 100) == 5 * pace.SPACE_RATE[1]
    p = pace.Pace(lambda: 0.0)
    assert left(once, 1000) == 60
    others = sum(left(lambda n=n: once(f"b{n}"), 60) for n in range(10))
    assert others == pace.ADDRESS_RATE[0] - 60  # the 940 refusals of "a" cost the address nothing
    assert left(lambda: once("c", "office"), 60) == 60


def test_the_places_of_one_visitor_one_address_and_all(monkeypatch):
    monkeypatch.setattr(pace, "PATIENCE", 0.01)

    def inside(who):
        p = pace.Pace(lambda: 0.0)
        with ExitStack() as open_:
            return left(lambda it=iter(who): open_.enter_context(p.one(*next(it))), 40), p
    for who, most in ((lambda n: ("a", "home"), pace.SPACE_AT_ONCE), (lambda n: (str(n), "home"), pace.ADDRESS_AT_ONCE), (lambda n: (str(n), str(n)), pace.ALL_AT_ONCE)):
        got, p = inside([who(n) for n in range(41)])
        assert got == most and not p._inside and not p._waiting  # every place is given back


@pytest.mark.parametrize("rooms", [("home", "home"), ("home", "office")])
def test_an_address_with_nobody_inside_finds_a_place_beside_two_full_rooms(monkeypatch, rooms):
    """Who waits for a place holds a thread too, and counts among the twelve."""
    monkeypatch.setattr(pace, "PATIENCE", 20)
    p, ends, come = pace.Pace(), threading.Event(), []

    def stay(n, address):
        try:
            with p.one(f"{address}{n}", address):
                ends.wait(20)
        except pace.Busy:
            come.append(address)
    threads = [threading.Thread(target=stay, args=(n, rooms[n % 2]), daemon=True) for n in range(24)]
    for t in threads:
        t.start()
    until = time.monotonic() + 10
    while p._inside["all"] + len(come) < 24 and time.monotonic() < until:
        time.sleep(0.01)
    assert p._inside["all"] == pace.ALL_AT_ONCE - pace.NEWCOMERS and len(come) == 14
    try:
        with p.one("a", "hotel"), p.one("b", "airport"):
            with pytest.raises(pace.Busy), p.one("c", "hotel"):
                pass
    finally:
        ends.set()
        for t in threads:
            t.join(20)
    assert not p._inside and not p._waiting


def test_one_room_alone_has_all_its_places_and_they_leave_threads_for_the_health_check():
    assert pace.ADDRESS_AT_ONCE + pace.WAITING == pace.ALL_AT_ONCE - pace.NEWCOMERS == 10
    assert pace.ALL_AT_ONCE + pace.MESSAGES_AT_ONCE == 36 < 48


def test_questions_and_approvals_have_counts_of_their_own_per_visitor_and_per_address():
    p = pace.Pace(lambda: 0.0)
    assert left(lambda: p.work("a", "home"), 100) == left(lambda: p.work("a", "home", "approves"), 100) == pace.WORK_SPACE[0]
    more = sum(left(lambda n=n: p.work(f"b{n}", "home"), 100) for n in range(20))
    assert more == pace.WORK_ADDRESS[0] - pace.WORK_SPACE[0]


def test_bodies_on_their_way_are_bounded_per_address_and_apart_for_who_signs_in():
    p = pace.Pace(lambda: 0.0)
    with ExitStack() as open_:
        def come(address, judge):
            return lambda: open_.enter_context(p.arriving(address, judge))
        assert left(come("home", False), 40) == pace.SIGNING_IN
        assert left(come("home", True), 40) == pace.ARRIVING  # people without the passcode took none of these
        assert left(come("office", True), 1) == 1
    assert not p._inside


def test_one_space_waits_for_the_ai_with_one_message():
    p = pace.Pace()
    with p.one("a", "x", long="message"):
        with pytest.raises(pace.Busy), p.one("a", "x", long="message"):
            pass
        with p.one("b", "x", long="message"), p.one("a", "x"):
            pass


def test_the_memory_of_visitors_has_an_end(monkeypatch):
    monkeypatch.setattr(pace, "KNOWN", 10)
    p = pace.Pace(lambda: 0.0)
    for i in range(100):
        with p.one(str(i), str(i)):
            pass
    assert len(p._left) == 10


class Money:
    """`attempt` for the line: `free` calls may go, the others are told to wait."""
    def __init__(self, limit="source"):
        self.free, self.limit, self.went = 0, limit, []

    def __call__(self, name, turn):
        if not turn or not self.free:
            raise SpendRefused(self.limit if turn else "", soon=True)
        self.free -= 1
        self.went.append(name)
        return name


def stand(line, money, name, address):
    t = threading.Thread(target=lambda: line.hold(address, lambda turn: money(name, turn), lambda: False), daemon=True)
    n = len(line._line)
    t.start()
    until = time.monotonic() + 5
    while (len(line._line) == n or not line._line[-1].waits) and time.monotonic() < until:
        time.sleep(0.005)
    return t


def test_first_come_first_served_and_nobody_new_goes_ahead():
    line, money = pace.Line(), Money()
    waiting = [stand(line, money, n, "home") for n in ("first", "second", "third")]
    with line._moved:  # money comes back, and at this moment somebody new asks who will not wait
        money.free = 1
        with pytest.raises(SpendRefused):
            line.hold("home", lambda turn: money("new", turn))
        money.free = 1
    for n in range(1, 4):
        line.moved()
        waiting[n - 1].join(5)
        assert money.went == ["first", "second", "third"][:n]
        money.free = 1


@pytest.mark.parametrize("limit,passes", [("source", True), ("day", False), ("total", False)])
def test_a_crowd_at_one_address_holds_another_address_up_only_for_the_money_of_all(limit, passes):
    line, money = pace.Line(), Money(limit)
    waiting = stand(line, money, "home", "home")
    with line._moved:
        money.free = 1
        if passes:
            assert line.hold("office", lambda turn: money("office", turn)) == "office"
            money.free = 1
        else:
            with pytest.raises(SpendRefused):
                line.hold("office", lambda turn: money("office", turn))
    waiting.join(5)
    assert money.went[-1] == "home"


def test_the_line_is_bounded_for_one_address_and_for_all_of_them(monkeypatch):
    monkeypatch.setattr(pace, "LINE_ADDRESS", 2)
    monkeypatch.setattr(pace, "LINE_ALL", 3)
    line, money = pace.Line(), Money()
    waiting = [stand(line, money, n, "home") for n in (1, 2)]
    for address, wait in (("home", False), ("office", True), ("shop", False)):
        if wait:
            waiting.append(stand(line, money, address, address))
            continue
        began = time.monotonic()
        with pytest.raises(SpendRefused):
            line.hold(address, lambda turn: money(address, turn), lambda: False)
        assert time.monotonic() - began < 0.4
    money.free = 3
    line.moved()
    for t in waiting:
        t.join(5)
    assert not line._line


def test_even_two_addresses_with_all_who_wait_leave_places_for_the_others():
    six = Limits().source_micro_usd // 156_000
    assert six == 6 and 2 * six + pace.LINE_ALL < pace.MESSAGES_AT_ONCE and pace.LINE_ADDRESS < pace.LINE_ALL
    assert pace.MESSAGES_AT_ONCE + pace.ALL_AT_ONCE < 48


def test_who_left_leaves_the_line_and_nothing_is_tried_for_them():
    line, money, left = pace.Line(), Money(), []
    t = threading.Thread(target=lambda: left.append(gone_from(line, money)), daemon=True)
    t.start()
    t.join(5)
    assert left == ["gone"] and not line._line and not money.went


def gone_from(line, money):
    try:
        return line.hold("home", lambda turn: money("me", turn), lambda: True)
    except pace.Gone:
        return "gone"


def test_nobody_waits_for_money_longer_than_the_line_allows():
    now, money = [0.0], Money()
    line = pace.Line(lambda: now[0])

    def attempt(turn):
        now[0] += pace.LINE_SECONDS / 2 + 1  # looked twice, and the time is over
        return money("me", turn)
    with pytest.raises(SpendRefused):
        line.hold("home", attempt, lambda: False)
    assert now[0] < 3 * pace.LINE_SECONDS and not line._line


def test_questions_leave_places_for_messages_and_approvals():
    p = pace.Pace(lambda: 0.0)
    with ExitStack() as open_:
        def come(kind, who):
            return lambda: open_.enter_context(p.one(who, "home", long=kind))
        asked = left(lambda it=iter(range(40)): come("question", f"q{next(it)}")(), 40)
        assert asked == pace.QUESTIONS_AT_ONCE >= 10  # a room of ten may all ask at one moment
        come("message", "m")()
        come("approval", "q0")()  # also while their own question is with the AI
        with pytest.raises(pace.Busy):
            come("message", "q0")()  # one message or question of one judge
    assert not p._inside and pace.QUESTIONS_AT_ONCE + pace.TURNS < pace.MESSAGES_AT_ONCE


# ------------------------------------------------------------------ approvals take turns
def test_turns_go_by_the_order_of_coming_and_one_at_a_time():
    turns, order, inside = pace.Turns(), [], []

    def go(n):
        with turns.mine():
            inside.append(n)
            assert len(inside) == 1
            order.append(n)
            time.sleep(0.01)
            inside.pop()
    threads = [threading.Thread(target=go, args=(n,), daemon=True) for n in range(6)]
    with turns.mine():
        for n, t in enumerate(threads):
            t.start()
            until = time.monotonic() + 5
            while turns.waiting() < n + 2 and time.monotonic() < until:
                time.sleep(0.002)
    for t in threads:
        t.join(5)
    assert order == [0, 1, 2, 3, 4, 5] and not turns.waiting()


@pytest.mark.parametrize("why,gone,seconds", [("late", lambda: False, 0.05), ("left", lambda: True, 5.0)])
def test_who_waited_too_long_or_left_gives_the_place_free(monkeypatch, why, gone, seconds):
    monkeypatch.setattr(pace, "TURN_SECONDS", seconds)
    turns = pace.Turns()
    with turns.mine():
        began = time.monotonic()
        with pytest.raises(pace.Busy, match=why), turns.mine(gone):
            raise AssertionError("it had no turn")
        assert turns.waiting() == 1 and time.monotonic() - began < 2
    with turns.mine():
        pass


@pytest.mark.parametrize("why", ["late", "left"])
@pytest.mark.parametrize("order", ["before the turn is free", "after it is free"])
def test_nobody_gets_a_turn_who_left_or_ran_out_of_time_in_the_last_moment(why, order):
    """Both within the half second between two looks: the place in front becomes free, and this one leaves or its time ends."""
    turns, ended, said = pace.Turns(lambda: 0.0), [], []

    def over(what):
        return what == why and bool(ended if order == "before the turn is free" else ended and turns.waiting() == 1)

    def go():
        try:
            with turns.mine(lambda: over("left")):
                said.append("it had a turn")
        except pace.Busy as exc:
            said.append(str(exc))
    t = threading.Thread(target=go, daemon=True)
    with turns.mine():
        t.start()
        until = time.monotonic() + 5
        while turns.waiting() < 2 and time.monotonic() < until:
            time.sleep(0.002)
        time.sleep(0.05)  # now it waits, and looks again when the place is free
        turns._clock = lambda: pace.TURN_SECONDS + 1 if over("late") else 0.0
        ended.append(True)
    t.join(5)
    assert said == [why] and not turns.waiting()


def test_who_left_before_coming_gets_no_turn_also_when_nobody_is_in_front():
    turns = pace.Turns()
    with pytest.raises(pace.Busy, match="left"), turns.mine(lambda: True):
        raise AssertionError("it had a turn")
    assert not turns.waiting()


def test_only_so_many_wait_for_a_turn_and_an_error_gives_it_back(monkeypatch):
    monkeypatch.setattr(pace, "TURNS", 1)
    turns = pace.Turns()
    with pytest.raises(KeyError), turns.mine():
        with pytest.raises(pace.Busy, match="full"), turns.mine():
            pass
        raise KeyError()
    with turns.mine():
        assert turns.waiting() == 1


def test_the_wait_for_a_turn_ends_before_the_page_gives_up():
    """After 20 seconds a page of the practice company says that something went wrong (WAIT_MS), and an approval must not go through after that."""
    api = (Path(__file__).parents[3] / "web/app/src/demo/api.ts").read_text(encoding="utf-8")
    limit = int(re.search(r"WAIT_MS = ([\d_]+);", api).group(1)) / 1000
    assert limit == 20 and pace.TURN_SECONDS <= limit - 5
    assert pace.TURNS >= 10 and pace.TURNS + 10 < pace.MESSAGES_AT_ONCE  # ten judges who approve and ten who wait for the AI


def test_the_share_of_one_address_holds_a_room_of_ten_and_leaves_places_for_judges_elsewhere():
    assert 10 <= pace.TURNS_ADDRESS < pace.TURNS


def test_one_address_has_its_share_of_the_line_and_no_more(monkeypatch):
    monkeypatch.setattr(pace, "TURNS", 3)
    monkeypatch.setattr(pace, "TURNS_ADDRESS", 2)
    turns, end, said = pace.Turns(), threading.Event(), []

    def one(address):
        try:
            with turns.mine(address=address):
                end.wait(10)
                said.append(address)
        except pace.Busy as exc:
            said.append(f"{address} {exc}")
    held = [threading.Thread(target=one, args=("room",), daemon=True) for _ in range(2)]
    for t in held:
        t.start()
    until = time.monotonic() + 5
    while turns.waiting() < 2 and time.monotonic() < until:
        time.sleep(0.002)
    one("room")
    assert said == ["room full"] and turns.waiting() == 2
    other = threading.Thread(target=one, args=("elsewhere",), daemon=True)
    other.start()
    while turns.waiting() < 3 and time.monotonic() < until:
        time.sleep(0.002)
    end.set()
    for t in (*held, other):
        t.join(5)
    assert sorted(said) == ["elsewhere", "room", "room", "room full"] and not turns.waiting()
