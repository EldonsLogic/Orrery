"""Time limits for what the updates stream asks of other services (OPR-027, ADR-0097 item 9).

Python cannot stop a running call. So each outside call runs on a thread of its own, and whoever asked stops waiting
after `seconds`. A call that is still running then is "stuck": it keeps its thread until it returns, and its answer
is thrown away. Stuck calls are capped per key (tenant and kind of call) and in total. At a cap a new call is refused
at once, so a service that hangs costs a few threads and never the threads all tenants share.

This is the second line of defence. Every real adapter also needs its own connect and read time limit: a call that
never returns keeps its key refused until the process restarts."""
from __future__ import annotations

import contextvars
import queue
import threading


class CallRefused(Exception):
    """No answer in time, or too many calls like this one are still stuck. Never a yes and never a no."""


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
    def __init__(self, stuck_per_key: int = 2, stuck_total: int = 32):
        self._per_key, self._total = stuck_per_key, stuck_total
        self._stuck: dict = {}  # key -> calls nobody waits for any more
        self._idle: list = []
        self._lock = threading.Lock()

    def run(self, key, seconds: float, fn, *args):
        """`fn(*args)`: its answer, its error, or `CallRefused`."""
        call = _Call(key, fn, args)
        with self._lock:
            if self._stuck.get(key, 0) >= self._per_key or sum(self._stuck.values()) >= self._total:
                raise CallRefused("too many calls are stuck")
            worker = self._idle.pop() if self._idle else None
        if worker is None:
            worker = _Worker(self)
            worker.start()
        worker.calls.put(call)
        if not call.done.wait(seconds):
            with self._lock:
                if not call.done.is_set():
                    call.stuck = True
                    self._stuck[key] = self._stuck.get(key, 0) + 1
                    raise CallRefused("no answer in time")
        if call.error is not None:
            raise call.error
        return call.value

    def _finished(self, worker, call) -> None:
        with self._lock:
            if call.stuck:
                left = self._stuck[call.key] - 1
                if left:
                    self._stuck[call.key] = left
                else:
                    del self._stuck[call.key]
            self._idle.append(worker)
            call.done.set()

    def stuck(self) -> int:
        with self._lock:
            return sum(self._stuck.values())
