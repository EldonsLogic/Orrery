"""How much of the online judge demo one visitor may take at once (WEB-062, ADR-0141 item 8).

Every request of a signed-in visitor may build a plan or open a space, and Python works out one thing at a time. So each
passes three limits: one per space, a wide one per address, because judges may sit in one room behind one address, and one for
the whole service, which always leaves threads for `/healthz`, the pages and signing in. A chat message, or a question to the
practice company, may wait for the AI for seconds, and an approval for its turn, so these have places of their own: many judges
who wait keep nobody from the pages. A visitor who is over a limit of their own is refused before anything is counted for their
address, so nobody uses up the share of the people beside them."""
from __future__ import annotations

import threading
import time
from collections import Counter, OrderedDict
from contextlib import contextmanager

from .online_store import SpendRefused

SPACE_RATE, SPACE_AT_ONCE = (60, 2.0), 3  # (requests at one moment, then this many a second); requests being answered
ADDRESS_RATE, ADDRESS_AT_ONCE = (300, 10.0), 6  # more than the four practice companies that may be made or wait, so a room can still read
ALL_AT_ONCE = 12  # of the server's 48 threads, counting those that wait. Companies being made and lists being read take 8 at most (online_practice.py)
NEWCOMERS = 2  # the last of these places are for addresses that have nobody inside, so two full rooms do not keep a third visitor out
MESSAGES_AT_ONCE = 24  # what may wait for seconds: chat messages, questions and approvals. The other 12 threads are for `/healthz`, the pages and signing in
# Request bodies of one address on their way at one moment, of judges and of visitors who sign in: a slow one holds a thread (online.py, BODY_SECONDS).
ARRIVING, SIGNING_IN = 16, 8
WAITING, PATIENCE = 4, 2.0  # requests of one address that may wait for one of its places, and for how many seconds
# Questions and lists of reminders, and beside them approvals, of the plan and in the company: (at one moment, then this many a second). 19 judges at one
# address asked 153 times in a minute.
WORK_SPACE, WORK_ADDRESS = (20, 0.2), (200, 3.0)
# Chat messages that may wait until money set aside for others is free again (`Line`): of one address, of all, and for how many seconds. An
# address has money for six chat messages at once, so even two of them together, with everybody who waits, are fewer than MESSAGES_AT_ONCE.
LINE_ADDRESS, LINE_ALL, LINE_SECONDS, LOOK_SECONDS = 8, 10, 20.0, 0.5
# Questions cost a fifth of a message, so the money alone would let 30 of one address in. All together they keep to these places, for a room of
# ten who ask at one moment, and leave the others to messages and approvals. There is no share per address: the judges sit behind one address,
# and only who has the passcode can take a place.
QUESTIONS_AT_ONCE = 10
# Approvals, of the plan and in the company, are worked out one after the other: how many there may be with the one at work, and for how many
# seconds one waits. A room of ten may press at one moment. A page gives up after 20 seconds, and an approval must not go through after that.
# One address has 10 of the 12 places at most, so it leaves some to judges elsewhere.
TURNS, TURN_SECONDS, TURNS_ADDRESS = 12, 15.0, 10
KNOWN = 10_000  # visitors remembered; the longest silent one is forgotten first


class Busy(Exception):
    """Nothing was done for this request; it can be sent again."""


class Gone(BaseException):
    """The visitor left, or started again, while their message waited. No part between here and the request may answer in its place, so it is no `Exception`."""


class _Waiting:
    def __init__(self, address: str):
        self.address, self.limit, self.waits = address, "", False


class Line:
    """First come, first served, for the AI money of an address and of the day. The worst case is set aside while a message is read, so for some
    seconds there may be none left for the next judge in the same room."""

    def __init__(self, clock=time.monotonic):
        self._clock, self._moved, self._line = clock, threading.Condition(), []

    def moved(self) -> None:
        """Money came back."""
        with self._moved:
            self._moved.notify_all()

    def hold(self, address: str, attempt, gone=None):
        """What `attempt(turn)` returns once it is this message's turn and there is money, or its `SpendRefused`: at once when the money is
        spent, when too many wait or without `gone`, and after LINE_SECONDS. `gone()` tells that nobody waits for it any more."""
        me = _Waiting(address)
        with self._moved:
            until = self._clock() + LINE_SECONDS
            self._line.append(me)
            try:
                while True:
                    if me.waits and gone():  # looked at before the money, so nothing goes to the AI that nobody waits for
                        raise Gone()
                    before = self._line[:self._line.index(me)]
                    try:
                        return attempt(not any(w.address == address or w.limit in ("day", "total") for w in before))
                    except SpendRefused as exc:
                        others = [w for w in before if w.waits]
                        full = len(others) >= LINE_ALL or sum(w.address == address for w in others) >= LINE_ADDRESS
                        left = until - self._clock()
                        if not exc.soon or gone is None or left <= 0 or (full and not me.waits):
                            raise
                        me.limit, me.waits = exc.limit, True
                    self._moved.wait(min(left, LOOK_SECONDS))
            finally:
                self._line.remove(me)
                self._moved.notify_all()


class Turns:
    """One approval at a time, first come, first served. Side by side they would all end as late as the last one."""

    def __init__(self, clock=time.monotonic):
        self._clock, self._moved, self._line = clock, threading.Condition(), []

    def waiting(self) -> int:
        """How many there are, with the one at work."""
        return len(self._line)

    def quiet(self, seconds: float) -> None:
        """Returns when no approval is at work or waiting, or after so many seconds."""
        with self._moved:
            self._moved.wait_for(lambda: not self._line, seconds)

    @contextmanager
    def mine(self, gone=None, address: str = ""):
        """Around the work of one turn, or `Busy` with the reason: "full" at once, "late" after TURN_SECONDS, "left" when `gone()` tells that
        nobody waits for the answer any more. "full" also when `address` has TURNS_ADDRESS places. The place is given back however it ends."""
        me = _Waiting(address)
        with self._moved:
            if len(self._line) >= TURNS or (address and sum(w.address == address for w in self._line) >= TURNS_ADDRESS):
                raise Busy("full")
            until = self._clock() + TURN_SECONDS
            self._line.append(me)
        try:
            with self._moved:
                while True:
                    left = until - self._clock()
                    if left <= 0 or (gone and gone()):  # looked at last of all, so also when the turn has just come
                        raise Busy("late" if left <= 0 else "left")
                    if self._line[0] is me:
                        break
                    self._moved.wait(min(left, LOOK_SECONDS))
            yield
        finally:
            with self._moved:
                self._line.remove(me)
                self._moved.notify_all()


class Pace:
    def __init__(self, clock=time.monotonic):
        self._clock, self._room = clock, threading.Condition()
        self._left: OrderedDict = OrderedDict()  # visitor -> (requests left, when that was true)
        self._inside: Counter = Counter()  # visitor, or "all" -> requests being answered
        self._waiting: Counter = Counter()

    def _take(self, who: tuple, burst: int, per_second: float) -> bool:
        now = self._clock()
        left, then = self._left.pop(who, (burst, now))
        left = min(burst, left + (now - then) * per_second)
        self._left[who] = (left - 1 if left >= 1 else left, now)
        while len(self._left) > KNOWN:
            self._left.popitem(last=False)
        return left >= 1

    def work(self, space: str, address: str, what: str = "asks") -> None:
        """Counts one question or one list of reminders, or one approval, of the plan or in the company ("approves"), or raises `Busy`. Each of the two
        has its own count, so no question uses up an approval."""
        with self._room:
            if not self._take((what, space), *WORK_SPACE) or not self._take((what, "of", address), *WORK_ADDRESS):
                raise Busy()

    @staticmethod
    def _add(counts: Counter, n: int, *keys) -> None:
        for key in keys:
            counts[key] += n
            if not counts[key]:
                del counts[key]

    @contextmanager
    def arriving(self, address: str, judge: bool):
        """Around the reading of one request body, or `Busy`. Somebody without the passcode takes nothing from the judges on their network."""
        key = ("arriving" if judge else "signing in", address)
        with self._room:
            if self._inside[key] >= (ARRIVING if judge else SIGNING_IN):
                raise Busy()
            self._add(self._inside, 1, key)
        try:
            yield
        finally:
            with self._room:
                self._add(self._inside, -1, key)

    @contextmanager
    def one(self, space: str, address: str, long: str = ""):
        """A place for one request, or `Busy`. `long` names what may wait for seconds: a "message", a "question" or an "approval". It has
        limits of its own (one message or question and one approval at a time per space, the day's messages, the AI money, `Turns`), so it
        takes no place of its address and none of the pages."""
        mine, ours, message = ("space", space), ("address", address), ("approval" if long == "approval" else "message", space)
        asks = long == "question"
        every, most, places = ("messages", MESSAGES_AT_ONCE, (message, "questions") if asks else (message,)) if long else ("all", ALL_AT_ONCE, (mine, ours))

        def room() -> bool:
            return self._inside[message] < 1 if long else self._inside[mine] < SPACE_AT_ONCE and self._inside[ours] < ADDRESS_AT_ONCE
        with self._room:
            if not long and (self._inside[ours] or self._waiting[ours]):
                most -= NEWCOMERS
            if not self._take(mine, *SPACE_RATE) or not self._take(ours, *ADDRESS_RATE) or self._inside[every] >= most or (asks and self._inside["questions"] >= QUESTIONS_AT_ONCE):
                raise Busy()
            if not room():
                if long or self._waiting[ours] >= WAITING:
                    raise Busy()
                self._add(self._waiting, 1, ours)
                self._add(self._inside, 1, "all")
                try:
                    found = self._room.wait_for(room, PATIENCE)
                finally:
                    self._add(self._waiting, -1, ours)
                    self._add(self._inside, -1, "all")
                if not found:
                    raise Busy()
            self._add(self._inside, 1, every, *places)
        try:
            yield
        finally:
            with self._room:
                self._add(self._inside, -1, every, *places)
                self._room.notify_all()
