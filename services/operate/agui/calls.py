"""Time limits for what the updates stream asks of other services (OPR-027, ADR-0097 item 9).

Python cannot stop a running call. So each outside call runs on a thread of its own, and whoever asked stops waiting
after `seconds`. A call that is still running then is "stuck": it keeps its thread until it returns, and its answer
is thrown away.

A key (tenant and kind of call) has a few places. Running and stuck calls both take one; a further call waits for a
place inside its own time limit, and is refused at once when all places are stuck. So a service that hangs for one
tenant costs a few threads. When many calls are stuck in the whole process, only keys that have a stuck call
themselves are refused: the others are still served. A ceiling far above that protects the process when everything
hangs. What is refused because of the process and not because of its own key says so (`NotAsked`).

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
    """The call was not started, because too many others hang in this process. It says nothing about this tenant's
    service, so nobody may give up on it."""


class _Call:
    def __init__(self, key, fn, args):
        self.key, self.fn, self.args, self.context = key, fn, args, contextvars.copy_context()
        self.done, self.stuck = threading.Event(), False
        self.value = self.error = None


class _Worker(threading.Thread):
    """A daemon, unlike the threads of `ThreadPoolExecutor`: a stuck call must not keep the process from stopping."""

    def __init__(self, owner):
        super().__init__(name="agui-call", daemon=True)
        self._owner, self.calls = owner, queue.SimpleQueue()
        self.start()

    def run(self):
        while True:
            call = self.calls.get()
            try:
                call.value = call.context.run(call.fn, *call.args)
            except BaseException as exc:
                call.error = exc
            self._owner._finished(self, call)
            del call  # an idle worker holds on to nobody's answer


class BoundedCalls:
    def __init__(self, places: int = 4, stuck_total: int = 32, stuck_most: int = 256):
        """`places`: calls per key, running or stuck. From `stuck_total` stuck calls on, keys with one of them are
        refused; from `stuck_most` on, every key."""
        self._places, self._total, self._most = places, stuck_total, stuck_most
        self._open: Counter = Counter()  # key -> calls that hold a thread
        self._stuck: Counter = Counter()  # key -> those of them nobody waits for any more
        self._idle: list = []
        self._change = threading.Condition()

    def run(self, key, seconds: float, fn, *args):
        """`fn(*args)`: its answer, its error, or `CallRefused`, all within `seconds`."""
        end, call = time.monotonic() + seconds, _Call(key, fn, args)
        with self._change:
            while not self._has_place(key):
                left = end - time.monotonic()
                if left <= 0:
                    raise CallRefused("no place in time")
                self._change.wait(left)
            worker = self._idle.pop() if self._idle else _Worker(self)
            self._open[key] += 1
        worker.calls.put(call)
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
        if stuck >= self._places:
            raise CallRefused("every call of this key is stuck")
        if total >= self._most or (stuck and total >= self._total):
            raise NotAsked("too many calls are stuck in this process")
        return self._open.get(key, 0) < self._places

    def _finished(self, worker, call) -> None:
        with self._change:
            for counted in (self._open, self._stuck) if call.stuck else (self._open,):
                counted[call.key] -= 1
                if not counted[call.key]:
                    del counted[call.key]
            self._idle.append(worker)
            call.done.set()
            self._change.notify_all()

    def stuck(self) -> int:
        with self._change:
            return sum(self._stuck.values())
