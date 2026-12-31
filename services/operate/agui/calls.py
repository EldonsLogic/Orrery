"""Time limits for what the updates stream asks of other services (OPR-027, ADR-0097 item 9).

Python cannot stop a running call. So each outside call runs on a thread of its own, and whoever asked stops waiting
after `seconds`. A call that is still running then is "stuck": it keeps its thread until it returns, and its answer
is thrown away.

A key is a tenant and a kind of call. It has a place for every thread that may ask, so a service that is slow but well
makes nobody wait for somebody else's answer. Running and stuck calls both take a place. The limits are on stuck calls:
- a key with four, or a tenant with 16 over all its kinds, is refused at once. Calls that already run when the limit is
  reached can still get stuck, so one tenant holds at most 15 and the places of one key: 31;
- from 32 in all on, only keys that have a stuck call themselves are refused, the others are served;
- a ceiling far above that protects the process when everything hangs.
What is refused because of all and not because of its own tenant says so (`NotAsked`). "In all" is one `BoundedCalls`. A
process has three: what open streams ask, what connects ask (`updates.py`), and the resolver of the feed (`outbox.py`).

This is the second line of defence. Every real adapter also needs its own connect and read time limit: a call that
never returns keeps its key refused until the process restarts."""
from __future__ import annotations

import contextvars
import queue
import threading
import time
from collections import Counter


class CallRefused(Exception):
    """No answer in time, or no place for the call. Never a yes and never a no."""


class NotAsked(CallRefused):
    """The call was not started, because too many calls of others hang. It says nothing about this tenant's service, so
    nobody may give up on it."""


class _Call:
    def __init__(self, key, fn, args):
        self.key, self.fn, self.args, self.context = key, fn, args, contextvars.copy_context()
        self.done, self.stuck = threading.Event(), False
        self.value = self.error = None


class _Worker(threading.Thread):
    """A daemon, unlike the threads of `ThreadPoolExecutor`: a stuck call must not keep the process from stopping.
    It knows its pool only while it has a call, so a pool that nobody holds any more goes, and its idle threads end."""

    def __init__(self):
        super().__init__(name="agui-call", daemon=True)
        self.calls = queue.SimpleQueue()  # (pool, call), or None: the pool is gone
        self.start()

    def run(self):
        stays = True
        while stays:
            given = self.calls.get()
            if given is None:
                return
            pool, call = given
            try:
                call.value = call.context.run(call.fn, *call.args)
            except BaseException as exc:
                call.error = exc
            stays = pool._finished(self, call)
            del given, pool, call  # an idle worker holds on to nobody's answer and to no pool


class BoundedCalls:
    def __init__(self, places: int = 16, stuck_key: int = 4, stuck_tenant: int = 16, stuck_total: int = 32,
                 stuck_most: int = 256, idle: int = 16):
        """`places`: calls per key, running or stuck; at least as many as threads that ask. From `stuck_key` or
        `stuck_tenant` stuck calls on, that key or tenant is refused; from `stuck_total` on, every key with one of
        them; from `stuck_most` on, every key. `idle`: threads kept for the next calls; the others end."""
        self._places, self._per_key, self._per_tenant = places, min(stuck_key, places), stuck_tenant
        self._total, self._most, self._keep = stuck_total, stuck_most, idle
        self._open: Counter = Counter()  # key -> calls that hold a thread
        self._stuck: Counter = Counter()  # key -> those of them nobody waits for any more
        self._idle: list = []
        self._change = threading.Condition()

    def __del__(self):  # takes no lock: it can run on any thread, at any moment
        for worker in self._idle:
            worker.calls.put(None)

    def run(self, key, seconds: float, fn, *args):
        """`fn(*args)`: its answer, its error, or `CallRefused`, all within `seconds`. `key`: (tenant, kind)."""
        end, call = time.monotonic() + seconds, _Call(key, fn, args)
        with self._change:
            while not self._has_place(key):
                left = end - time.monotonic()
                if left <= 0:
                    raise CallRefused("no place in time")
                self._change.wait(left)
            worker = self._idle.pop() if self._idle else _Worker()
            self._open[key] += 1
        worker.calls.put((self, call))
        if not call.done.wait(max(0.0, end - time.monotonic())):
            with self._change:
                if not call.done.is_set():
                    call.stuck = True
                    self._stuck[key] += 1
                    self._change.notify_all()  # whoever waits for a place of this key may be refused now
                    raise CallRefused("no answer in time")
        if call.error is not None:
            raise call.error
        return call.value

    def _has_place(self, key) -> bool:
        stuck, total = self._stuck.get(key, 0), sum(self._stuck.values())
        if stuck >= self._per_key or sum(n for k, n in self._stuck.items() if k[0] == key[0]) >= self._per_tenant:
            raise CallRefused("too many calls of this tenant are stuck")
        if total >= self._most or (stuck and total >= self._total):
            raise NotAsked("too many calls of others are stuck")
        return self._open.get(key, 0) < self._places

    def _finished(self, worker, call) -> bool:
        """True: the worker is kept for the next call."""
        with self._change:
            for counted in (self._open, self._stuck) if call.stuck else (self._open,):
                counted[call.key] -= 1
                if not counted[call.key]:
                    del counted[call.key]
            kept = len(self._idle) < self._keep
            if kept:
                self._idle.append(worker)
            call.done.set()
            self._change.notify_all()
            return kept

    def stuck(self) -> int:
        with self._change:
            return sum(self._stuck.values())
