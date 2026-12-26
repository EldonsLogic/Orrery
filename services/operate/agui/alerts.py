"""Hands alerts of the updates stream to the host's hook without ever waiting for it (OPR-027, ADR-0097 item 9).

The stream's threads are shared by every tenant, and one fault can repeat for every item and frame. So the hook runs
on a thread of its own, and it is called at most once per alert name and tenant in `every` seconds and at most
`per_minute` times in all. A part of those is kept for each name in `KEPT`, so that a wide outage, which raises other
names for every tenant, cannot hide them. The counters and the log lines still see every occurrence. A hook that hangs
or raises loses alerts, which is logged; it never slows or ends a stream."""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections import Counter

log = logging.getLogger("agui")
KEPT = ("tenant_mismatch", "item_given_up")  # another tenant's item was handed out; somebody may have missed a notice


class Alerts:
    def __init__(self, hook, *, every: float = 60.0, per_minute: int = 30, waiting: int = 100, clock=time.monotonic):
        self._hook, self._every, self._per_minute, self._clock = hook, every, per_minute, clock
        self._queue: queue.Queue = queue.Queue(maxsize=waiting)
        self._last: dict = {}  # (name, tenant) -> when it was last handed over
        self._minute, self._sent = None, Counter()  # name -> calls in this minute
        self._kept = min(5, per_minute // 6)  # calls a minute only this one name may use
        self._thread = None
        self._lock = threading.Lock()
        self.held_back = 0  # occurrences the hook was not called for

    def send(self, name: str, tenant_id: str) -> None:
        """Returns at once and never raises. The tenant is always the caller's own."""
        if self._hook is None:
            return
        with self._lock:
            now, key = self._clock(), (name, tenant_id)
            if self._minute is None or now - self._minute >= 60:
                self._minute, self._sent = now, Counter()
                self._last = {k: t for k, t in self._last.items() if now - t < self._every}
            if now - self._last.get(key, float("-inf")) < self._every or not self._room(name):
                self.held_back += 1
                return
            try:
                self._queue.put_nowait(key)
            except queue.Full:  # the hook hangs: the next minute tries again
                self.held_back += 1
                log.error("agui alert hook is not keeping up, alert lost name=%s tenant=%s", name, tenant_id)
                return
            self._last[key] = now
            self._sent[name] += 1
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="agui-alerts", daemon=True)
                self._thread.start()

    def _room(self, name: str) -> bool:
        if name in KEPT and self._sent[name] < self._kept:
            return True
        shared = sum(max(0, n - self._kept) if k in KEPT else n for k, n in self._sent.items())
        return shared < self._per_minute - self._kept * len(KEPT)

    def _run(self) -> None:
        while True:
            name, tenant_id = self._queue.get()
            try:
                self._hook(name, tenant_id)
            except Exception as exc:  # type only: its text may name a record
                log.error("agui alert hook failed error=%s", type(exc).__name__)
