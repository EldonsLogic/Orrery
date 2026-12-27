"""A time limit on what the scheduler waits for in the middle of a round: a record on its way into a company's audit, and
a notice on its way to people (OPR-013; ADR-0173 item 9, Proposed).

Python cannot end a call from outside. So each call has a thread of its own, and whoever asked goes on after `limit_s` as
after a failure. What the call says later is thrown away, whatever it says. While a call of a company is out past its
limit, no other call of that company goes out: a hang keeps one thread waiting, however many rounds pass, and a try again
never runs beside the call that it repeats. Calls that several threads had already made together may all hang, so then it is
one for each of them. Until one is late they do not wait for each other: a sink that is slow but well refuses nobody.

This is the second line of defence. The adapter behind it needs a time limit of its own: a call that never comes back
keeps its company refused until the process starts again."""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager

log = logging.getLogger("schedule")
MOST_LATE = 300                         # calls of all companies past their limit, as `desk.CALLS_LATE`


class Limited:
    def __init__(self, limit_s: float):
        self.limit_s, self._lock = limit_s, threading.Lock()
        self._late: dict = {}           # company -> its calls that are out past their limit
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
        """What `ask(*args)` gives or raises, or `TimeoutError` when it is not back in time or was not called at all."""
        with self._lock:
            if tenant_id in self._late or tenant_id in self._silent:
                raise TimeoutError("an earlier call of this company was not back in time")
            if sum(self._late.values()) >= MOST_LATE:
                log.error("no place for a call: %d of all companies are out past their limit", MOST_LATE)
                raise TimeoutError("too many calls of all companies hang")
        said, back, late = [], threading.Event(), []

        def work():
            try:
                said.append((ask(*args), None))
            except BaseException as exc:                          # for the thread that waits, never for this one
                said.append((None, exc))
            with self._lock:
                back.set()
                if late:
                    self._late[tenant_id] -= 1
                    if not self._late[tenant_id]:
                        del self._late[tenant_id]
        threading.Thread(target=work, name="limited-call", daemon=True).start()
        if not back.wait(self.limit_s):                           # a stop signal that ends the wait makes no call late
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
