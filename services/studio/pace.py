"""How much of the online judge demo one visitor may take at once (WEB-062, ADR-0141 item 8).

Every request of a signed-in visitor may build a plan or open a space, and Python works out one thing at a time. So each
passes three limits: one per space, a wide one per address, because judges may sit in one room behind one address, and one for
the whole service, which always leaves threads for `/healthz`, the pages and signing in. A chat message, or a question to the
practice company, may wait for the AI for seconds, so these have places of their own: many judges who wait for the AI keep nobody
from the pages. A visitor who is over a limit of
their own is refused before anything is counted for their address, so nobody uses up the share of the people beside them."""
from __future__ import annotations

import threading
import time
from collections import Counter, OrderedDict
from contextlib import contextmanager

from .online_store import SpendRefused

SPACE_RATE, SPACE_AT_ONCE = (60, 2.0), 3  # (requests at one moment, then this many a second); requests being answered
ADDRESS_RATE, ADDRESS_AT_ONCE = (300, 10.0), 6  # more than the four practice companies that may be made or wait, so a room can still read
ALL_AT_ONCE = 12  # of the 48 threads (Dockerfile), counting those that wait
MESSAGES_AT_ONCE = 24  # chat messages and questions, one per space; the other 12 threads are for `/healthz`, the pages and signing in
# Request bodies of one address on their way at one moment, of judges and of visitors who sign in: a slow one holds a thread (online.py, BODY_SECONDS).
ARRIVING, SIGNING_IN = 16, 8
WAITING, PATIENCE = 4, 2.0  # requests of one address that may wait for one of its places, and for how many seconds
# Questions and lists of reminders, and beside them approvals in the company: (at one moment, then this many a second). 19 judges at one
# address asked 153 times in a minute.
WORK_SPACE, WORK_ADDRESS = (20, 0.2), (200, 3.0)
# Chat messages that may wait until money set aside for others is free again (`Line`): of one address, of all, and for how many seconds. An
# address has money for six at once, so even two of them together, with everybody who waits, leave places of MESSAGES_AT_ONCE free.
LINE_ADDRESS, LINE_ALL, LINE_SECONDS, LOOK_SECONDS = 8, 10, 20.0, 0.5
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
        """Counts one question or one list of reminders, or one approval in the company ("approves"), or raises `Busy`. Each of the two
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
    def one(self, space: str, address: str, long: bool = False):
        """A place for one request, or `Busy`. `long`: a chat message or a question. It has limits of its own (one at a time per space, the
        day's messages, the AI money), so it takes no place of its address and none of the pages."""
        mine, ours, message = ("space", space), ("address", address), ("message", space)
        every, most, places = ("messages", MESSAGES_AT_ONCE, (message,)) if long else ("all", ALL_AT_ONCE, (mine, ours))

        def room() -> bool:
            return self._inside[message] < 1 if long else self._inside[mine] < SPACE_AT_ONCE and self._inside[ours] < ADDRESS_AT_ONCE
        with self._room:
            if not self._take(mine, *SPACE_RATE) or not self._take(ours, *ADDRESS_RATE) or self._inside[every] >= most:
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
