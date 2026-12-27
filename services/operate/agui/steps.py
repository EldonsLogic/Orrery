"""The threads on which the steps of the open updates streams run, with a share for each company (OPR-027, ADR-0097
item 9).

All streams of the process share one pool. A step takes as long as the services it asks, and a service that is slow but
answers in time is not stuck (`calls.py`). So a company runs at most `per_company` steps at the same moment, and never
as many as there are threads. Its further steps wait in a line of the company's own and take no thread. A line is short:
a stream has one step at a time, and a company has a limited number of streams.

When several companies together use every thread, the next step starts when one of theirs ends, in the order in which
the steps came to the pool."""
from __future__ import annotations

import threading
from collections import Counter, deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass


class _Step:
    def __init__(self, company: str, fn, args):
        self.company, self.fn, self.args, self.work = company, fn, args, Future()
        self.taken = False  # by the thread that runs it, or by whoever found that no thread will


class Steps:
    def __init__(self, per_company: int, total: int):
        self.share = max(1, min(per_company, total - 1))
        self._pool = ThreadPoolExecutor(max_workers=total, thread_name_prefix="agui-updates")  # starts no thread yet
        self._running: Counter = Counter()  # company -> steps handed to the pool that have not ended
        self._lines: dict = {}  # company -> steps that wait for a place of its share
        self._lock = threading.Lock()

    def waiting(self, company: str) -> int:
        with self._lock:
            return len(self._lines.get(company, ()))

    def submit(self, company: str, fn, *args) -> Future:
        step = _Step(company, fn, args)
        with self._lock:
            if self._running.get(company, 0) >= self.share:
                self._lines.setdefault(company, deque()).append(step)
                return step.work
            self._running[company] += 1
        try:
            self._pool.submit(self._run, step)
        except BaseException:
            if self._take(step):
                self._next(company)
                raise
        return step.work

    def _take(self, step: _Step) -> bool:
        """True once per step. The pool can keep a step in its line although it raised, when it could not start one more
        thread; a thread that is there already then still finds it."""
        with self._lock:
            mine, step.taken = not step.taken, True
            return mine

    def _run(self, step: _Step) -> None:
        if not self._take(step):
            return
        if not step.work.set_running_or_notify_cancel():
            self._next(step.company)
            return
        try:
            result = step.fn(*step.args)
        except BaseException as exc:
            self._next(step.company)
            step.work.set_exception(exc)
        else:
            self._next(step.company)
            step.work.set_result(result)

    def _next(self, company: str) -> None:
        """A step has ended: its place goes to the first one in the line of its company."""
        while True:
            with self._lock:
                line = self._lines.get(company)
                if not line:
                    self._running[company] -= 1
                    if not self._running[company]:
                        del self._running[company]
                    return
                step = line.popleft()
                if not line:
                    del self._lines[company]
            try:
                self._pool.submit(self._run, step)
                return
            except BaseException as exc:  # the process is stopping, or no thread can start: whoever waits is told, and
                # the step that has ended still gets its answer (`_run`)
                if not self._take(step):
                    return
                if step.work.set_running_or_notify_cancel():
                    step.work.set_exception(exc)


@dataclass(frozen=True)
class Share:
    """The pool as one company sees it: what `loop.run_in_executor` needs, no more."""
    steps: Steps
    company: str

    def submit(self, fn, *args) -> Future:
        return self.steps.submit(self.company, fn, *args)
