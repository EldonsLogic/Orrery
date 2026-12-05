"""Meter store, audit and plan directory ports, with in-memory fakes. A real store
must make `apply` one atomic conditional write (compare-and-set on the counter,
the warning flag and the request record together)."""

import threading

from .errors import MeterError


class InMemoryMeterStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._used = {}      # (tenant, key, period) -> int
        self._requests = {}  # (tenant, request_id) -> (key, period, units, new_warning)
        self._warned = {}    # (tenant, key, period) -> True

    def apply(self, tenant, key, period, request_id, units, cap, warn_at):
        """Atomically add units unless used+units would pass cap (None = no cap),
        and raise the meter's one-time warning for this period once used reaches
        warn_at. Returns (applied, used, new_warning, replay). A repeated request
        id with the same key and units is a replay: nothing is added, and it
        returns the stored period's used and the stored new_warning, even when the
        clock has since moved into another month. Other values are MTR-030."""
        with self._lock:
            seen = self._requests.get((tenant, request_id))
            if seen is not None:
                s_key, s_period, s_units, s_warn = seen
                if (s_key, s_units) != (key, units):
                    raise MeterError("MTR-030")
                return True, self._used.get((tenant, s_key, s_period), 0), s_warn, True
            cur = self._used.get((tenant, key, period), 0)
            if cap is not None and cur + units > cap:
                return False, cur, False, False
            used = cur + units
            new_warning = used >= warn_at and (tenant, key, period) not in self._warned
            if new_warning:
                self._warned[(tenant, key, period)] = True
            self._used[(tenant, key, period)] = used
            self._requests[(tenant, request_id)] = (key, period, units, new_warning)
            return True, used, new_warning, False

    def used(self, tenant, key, period):
        with self._lock:
            return self._used.get((tenant, key, period), 0)

    def warnings(self, tenant):
        with self._lock:
            return [k for k in self._warned if k[0] == tenant]


class InMemoryMeterAudit:
    """Append-only audit port fake. A real one writes durably; a failed write must
    raise so the service refuses."""

    def __init__(self):
        self._lock = threading.Lock()
        self._events = []

    def record(self, **event):
        with self._lock:
            self._events.append(dict(event))

    def events(self, tenant):
        with self._lock:
            return [dict(e) for e in self._events if e.get("tenant") == tenant]


class StaticPlanDirectory:
    """Fake plan directory: tenant id to Plan. Real plans come from PLT-006."""

    def __init__(self, plans):
        self._plans = dict(plans)

    def plan_for(self, tenant_id):
        return self._plans.get(tenant_id)
