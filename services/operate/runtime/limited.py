"""A time limit on what the scheduler waits for in the middle of a round: a record on its way into a company's audit, and
a notice on its way to people (OPR-013; ADR-0173 item 9, Proposed).

Python cannot end a call from outside. So each call has a thread of its own, and whoever asked goes on after `limit_s` as
after a failure. What the call says later is thrown away, whatever it says. While a call of a company is out past its
limit, no other call of that company goes out: a hang keeps one thread waiting, however many rounds pass, and a try again
never runs beside the call that it repeats. Calls that several threads had already made together may all hang, so then it is
one for each of them. `call` has at most `MOST_OF_ONE` of a company out, and the thread that `later` starts can be one more:
one company never takes the places of all. Until one is late they do not wait for each other. A call above that number waits
for a place inside its own `limit_s`, and once it goes out it has only what is left of it. So a sink that is slow but well
refuses nobody as long as it gets through what comes at the same moment within that time. When it does not, the last call
can be given up although the sink is well: its company counts as late until that call is back, and its record is written
although whoever asked got a failure. That touches its own company only, lets nothing through, and ends by itself.

A record that says what happened, and was refused for an earlier call that is late, can still be written (`later`): right
after the last late call of its company is back, in the order in which they came, by the thread of that call. So a record
that was given up and is written after all never has the last word. While they are written, one after another, every other
call of the company is still refused: a sink that is back but slow refuses it for as long as refused records come in faster
than it writes them. They wait in memory: a call that never comes back, or the end of the process, loses them.

This is the second line of defence. The adapter behind it needs a time limit of its own: a call that never comes back
keeps its company refused until the process starts again."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from contextlib import contextmanager

log = logging.getLogger("schedule")
MOST_LATE = 300                         # calls of all companies past their limit, as `desk.CALLS_LATE`
MOST_OF_ONE = 20                        # calls of one company that `call` has out at the same moment, in time or late
MOST_KEPT = 1000                        # records of one company that wait until its late calls are back
LOOK_S = 0.01                           # how often a call that waits for a place looks for one


class NotAsked(TimeoutError):
    """The call did not go out: nothing of it can arrive later."""


class Limited:
    def __init__(self, limit_s: float):
        self.limit_s, self._lock = limit_s, threading.Lock()
        self._out: dict = {}            # company -> its calls that are not back, in time or late
        self._late: dict = {}           # company -> its calls that are out past their limit
        self._kept: dict = {}           # company -> what is still to be called when none of them is late any more
        self._silent: set = set()       # companies with such a call in this round, also when it came back meanwhile
        self._in_round = False

    @contextmanager
    def round(self):
        """One round over all companies: each costs the others one limit in it at most, however many records it has and
        however often its calls come back just too late."""
        self._in_round = True
        try:
            yield
        finally:
            with self._lock:
                self._in_round = False
                self._silent.clear()

    def call(self, tenant_id, ask, *args):
        """What `ask(*args)` gives or raises, or `TimeoutError` when it is not back in time, or `NotAsked`."""
        over = time.monotonic() + self.limit_s
        while not self._goes_out(tenant_id, over):                # asleep without the lock: a stop signal may end it anywhere
            time.sleep(LOOK_S)
        said, back, late = [], threading.Event(), []

        def work():
            try:
                said.append((ask(*args), None))
            except BaseException as exc:                          # for the thread that waits, never for this one
                said.append((None, exc))
            with self._lock:
                back.set()
                _one_less(self._out, tenant_id)
            if late:                                              # decided under the lock, before `back` was set or never
                self._last_words(tenant_id)
        try:
            threading.Thread(target=work, name="limited-call", daemon=True).start()
        except BaseException:                                     # no thread: the call never went out
            with self._lock:
                _one_less(self._out, tenant_id)
            raise
        if not back.wait(max(0.0, over - time.monotonic())):      # a stop signal that ends the wait makes no call late
            with self._lock:
                if not back.is_set():                             # an answer that is there by now counts
                    late.append(True)
                    self._late[tenant_id] = self._late.get(tenant_id, 0) + 1
                    if self._in_round:
                        self._silent.add(tenant_id)
                    raise TimeoutError("not back in time")
        answer, error = said[0]
        if error is not None:
            raise error
        return answer

    def _goes_out(self, tenant_id, over: float) -> bool:
        """Takes a place for the call. False while all places of its company are taken by calls that are still in time."""
        with self._lock:
            if tenant_id in self._late or tenant_id in self._silent:
                raise NotAsked("an earlier call of this company was not back in time")
            if self._out.get(tenant_id, 0) >= MOST_OF_ONE:
                if time.monotonic() < over:
                    return False
                if self._in_round:                                # this wait was the one limit of its company
                    self._silent.add(tenant_id)
                raise NotAsked("too many calls of this company at the same moment")
            if not self._place():
                raise NotAsked("too many calls of all companies hang")
            self._out[tenant_id] = self._out.get(tenant_id, 0) + 1
            return True

    def later(self, tenant_id, ask, *args) -> bool:
        """For a call that was `NotAsked` and still has to be made: nobody waits for it. False when there is no place."""
        with self._lock:
            kept = self._kept.setdefault(tenant_id, deque())
            if len(kept) >= MOST_KEPT:
                return False
            if tenant_id in self._late:                           # the thread of its last late call takes it along
                kept.append((ask, args))
                return True
            if not self._place():
                if not kept:
                    del self._kept[tenant_id]
                return False
            kept.append((ask, args))
            self._late[tenant_id] = 1                             # as if it were late: nothing new of the company goes out
        try:
            threading.Thread(target=self._last_words, args=(tenant_id,), name="limited-later", daemon=True).start()
        except BaseException:
            with self._lock:
                _one_less(self._late, tenant_id)
                lost = len(self._kept.pop(tenant_id, ()))
            log.error("no thread to write %d records that had waited for their company", lost)
            return False
        return True

    def _last_words(self, tenant_id) -> None:
        """At the end of a late call. While others are late the last of them does it; until it is done the company counts as
        late, so what is kept meanwhile goes out here too, and no other call comes in between."""
        while True:
            with self._lock:
                kept = self._kept.get(tenant_id)
                if not kept or self._late[tenant_id] > 1:
                    _one_less(self._late, tenant_id)
                    if not kept:
                        self._kept.pop(tenant_id, None)
                    return
                ask, args = kept.popleft()
            try:
                ask(*args)
            except BaseException as exc:                          # whoever kept it has logged what it was
                log.error("a record that had waited for its company was not written: %s", type(exc).__name__)

    def _place(self) -> bool:
        if sum(self._late.values()) < MOST_LATE:
            return True
        log.error("no place for a call: %d of all companies are out past their limit", MOST_LATE)
        return False


def _one_less(count: dict, tenant_id) -> None:
    count[tenant_id] -= 1
    if not count[tenant_id]:
        del count[tenant_id]
