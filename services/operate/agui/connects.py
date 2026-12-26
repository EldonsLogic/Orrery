"""The threads on which a request to open the updates stream is answered (OPR-027, ADR-0097 item 9).

Opening a stream asks the tenant lookup and the identity service, and anybody can send such a request without signing
in. So connects have threads of their own: however many of them wait, the steps of the open streams go on. A company
has a share of the threads and the process a total. Past either a connect is refused at once, it never waits in a line.

A place is taken until the work has ended, also when it ends in an error or when nobody waits for the answer any more.
How long that is, the time limits of the calls decide (`calls.py`)."""
from __future__ import annotations

import asyncio
import threading
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor


class Connects:
    def __init__(self, per_company: int, total: int):
        self._share, self._total = per_company, total
        self._pool = ThreadPoolExecutor(max_workers=total, thread_name_prefix="agui-connect")  # starts no thread yet
        self._running: Counter = Counter()  # company -> connects that hold a place
        self._lock = threading.Lock()

    def running(self) -> int:
        with self._lock:
            return sum(self._running.values())

    def submit(self, company: str, fn) -> Future | None:
        """`fn` on a thread of the pool, or None when the company or the process has no place left."""
        with self._lock:
            if self._running.get(company, 0) >= self._share or sum(self._running.values()) >= self._total:
                return None
            self._running[company] += 1
        try:
            work = self._pool.submit(fn)
        except BaseException:
            self._give_back(company)
            raise
        work.add_done_callback(lambda _: self._give_back(company))
        return work

    def _give_back(self, company: str) -> None:
        with self._lock:
            self._running[company] -= 1
            if not self._running[company]:
                del self._running[company]

    async def answer(self, company: str, fn):
        """The response of `fn`, or None when it was refused."""
        work = self.submit(company, fn)
        if work is None:
            return None
        try:
            return await asyncio.wrap_future(work)
        except asyncio.CancelledError:
            work.add_done_callback(_close)
            raise


def _close(work: Future) -> None:
    """The client went away while it connected: a stream opened for it since gives its slot back."""
    if not work.cancelled() and work.exception() is None:
        close = getattr(work.result().body, "close", None)
        if close is not None:
            close()
