"""Platform security counter, deadlines and concurrency slots for the read routes (ADR-0126 items 6 and 16).

Both are per process until Q-562's shared store exists."""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger("readroutes")

ROUTES = ("/v1/reports", "/v1/reports/run", "/v1/departments", "/v1/departments/{id}")
REASONS = ("no_session", "browser_headers", "rate_limited_repeat", "audit_failed", "cross_tenant_event",
           "list_cut")
KEEP_MINUTES = 60
ALERT_THRESHOLD = 100  # proposed: a per-minute count for one route and reason that raises an alert


class SecurityCounter:
    """Per-minute counts by route template and reason. No token, no tenant, no ids, never the raw path.
    `alert(route, reason, minute)` is the sink (SEC-008, PLT-028; not built, a switch-on condition); until then a
    spike is logged. A counter fault is logged and never changes the answer."""

    def __init__(self, clock=time.time, alert=None, threshold: int = ALERT_THRESHOLD):
        self._clock, self._alert, self._threshold = clock, alert, threshold
        self._counts: dict = {}
        self._lock = threading.Lock()

    def incr(self, route: str, reason: str) -> None:
        route = route if route in ROUTES else "other"
        reason = reason if reason in REASONS else "other"
        try:
            minute = int(self._clock() // 60)
            with self._lock:
                key = (minute, route, reason)
                n = self._counts[key] = self._counts.get(key, 0) + 1
                for old in [k for k in self._counts if k[0] <= minute - KEEP_MINUTES]:
                    del self._counts[old]
            if n == self._threshold or reason == "cross_tenant_event":
                log.error("read route security alert route=%s reason=%s count=%d", route, reason, n)
                if self._alert is not None:
                    self._alert(route, reason, minute)
        except Exception:
            log.exception("read route security counter failed")

    def total(self, route: str, reason: str) -> int:
        with self._lock:
            return sum(n for (_, r, why), n in self._counts.items() if r == route and why == reason)


class Deadline:
    """A time limit the computation checks itself (a running thread cannot be stopped from outside)."""

    def __init__(self, seconds: float, clock=time.monotonic):
        self._clock, self._end = clock, clock() + seconds

    def check(self) -> None:
        if self._clock() >= self._end:
            raise TimeoutError("read route time limit")


class SlotPool:
    """Per-tenant and process-wide caps on concurrent runs and homes. A slot is taken before the work starts and
    given back exactly once, when the work ends (not when a timed-out refusal is sent), so timed-out runs cannot
    stack past the cap. The executor has exactly `process` workers, so admitted work never queues."""

    def __init__(self, per_tenant: int = 4, process: int = 16):
        if not (type(per_tenant) is int and type(process) is int and per_tenant >= 1 and process >= 1):
            raise ValueError("slot caps")
        self.per_tenant, self.process = per_tenant, process
        self._used: dict = {}
        self._total = 0
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=process, thread_name_prefix="readroutes")

    def submit(self, tenant_id: str, fn):
        """A Future for `fn()`, or None when a cap is full."""
        with self._lock:
            if self._total >= self.process or self._used.get(tenant_id, 0) >= self.per_tenant:
                return None
            self._total += 1
            self._used[tenant_id] = self._used.get(tenant_id, 0) + 1

        def work():
            try:
                return fn()
            finally:
                self._release(tenant_id)
        try:
            return self._executor.submit(work)
        except Exception:
            self._release(tenant_id)
            raise

    def _release(self, tenant_id: str) -> None:
        with self._lock:
            self._total -= 1
            left = self._used.get(tenant_id, 1) - 1
            if left > 0:
                self._used[tenant_id] = left
            else:
                self._used.pop(tenant_id, None)

    def in_use(self, tenant_id: str | None = None) -> int:
        with self._lock:
            return self._total if tenant_id is None else self._used.get(tenant_id, 0)
