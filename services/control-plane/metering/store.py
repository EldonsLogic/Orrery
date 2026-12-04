"""Meter store port and an in-memory fake. A real store must make `apply` one
atomic conditional write (compare-and-set on the counter)."""

import threading

from .errors import MeterError


class InMemoryMeterStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._used = {}      # (tenant, key, period) -> int
        self._requests = {}  # (tenant, request_id) -> (key, period, units)
        self._warned = {}    # (tenant, key, period) -> True

    def apply(self, tenant, key, period, request_id, units, cap):
        """Add units unless used+units would pass cap (None = no cap). Returns
        (applied, used). A repeated request id with the same key and units is a
        replay (applied, nothing added); with other values it is MTR-030."""
        with self._lock:
            seen = self._requests.get((tenant, request_id))
            if seen is not None:
                if seen != (key, period, units):
                    raise MeterError("MTR-030")
                return True, self._used.get((tenant, seen[0], seen[1]), 0)
            cur = self._used.get((tenant, key, period), 0)
            if cap is not None and cur + units > cap:
                return False, cur
            self._used[(tenant, key, period)] = cur + units
            self._requests[(tenant, request_id)] = (key, period, units)
            return True, cur + units

    def used(self, tenant, key, period):
        with self._lock:
            return self._used.get((tenant, key, period), 0)

    def mark_warning(self, tenant, key, period) -> bool:
        with self._lock:
            if (tenant, key, period) in self._warned:
                return False
            self._warned[(tenant, key, period)] = True
            return True

    def warnings(self, tenant):
        with self._lock:
            return [k for k in self._warned if k[0] == tenant]


class StaticPlanDirectory:
    """Fake plan directory: tenant id to Plan. Real plans come from PLT-006."""

    def __init__(self, plans):
        self._plans = dict(plans)

    def plan_for(self, tenant_id):
        return self._plans.get(tenant_id)
