"""MetricService: permission check from the caller's roles, tenant-scoped event read, formula, per-tenant cache.

`event_loader(tenant_id)` is an injected port returning that tenant's events (Event stream envelopes). The
service never trusts the loader: every event must carry the caller's tenant id or the call is refused.
"""
from __future__ import annotations

import json
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from decimal import Decimal

from .errors import MetricError
from .registry import _DIM_VALUE, MINOR_UNITS, EventList, parse_window, quantize
from .rights import giving_roles

MAX_CACHE_PER_TENANT = 64  # proposed (ADR-0126 item 16 (b)); least recently used evicted, for every caller


@dataclass(frozen=True)
class Principal:
    tenant_id: str
    user_id: str
    role_ids: frozenset
    # (role, record type) pairs from the live setup; only `rights.with_rights` sets it. None: no figure for this person.
    reads: frozenset | None = None


@dataclass(frozen=True)
class EventSnapshot:
    """One tenant-checked load of a tenant's events (ADR-0126 item 16 (c)): a request computes every metric from it.
    What was read and computed from it stays on it, so it ends with the request."""
    tenant_id: str
    events: tuple
    # Filled by the service only; `init=False` also keeps `dataclasses.replace` from copying them.
    # times: the dates read so far, shared by its metrics. figures: (id, params) -> (definition, result).
    times: dict = field(default_factory=dict, init=False, compare=False, repr=False)
    figures: dict = field(default_factory=dict, init=False, compare=False, repr=False)


class MetricService:
    def __init__(self, registry: dict, event_loader):
        self._reg = registry
        self._load = event_loader
        self._cache: dict = {}  # tenant_id -> OrderedDict {(metric_id, params_json): (watermark, result)}, capped
        self._lock = threading.Lock()

    def catalog(self, principal) -> list:
        """Metric ids and label keys the caller may read (what the model is shown)."""
        p = self._principal(principal)
        return [{"id": m.id, "label_key": m.label_key, "unit": m.unit, "grain": m.grain,
                 "dimensions": list(m.dimensions)}
                for m in self._reg.values() if giving_roles(m, p)]

    def snapshot(self, principal) -> EventSnapshot:
        """Load the caller's tenant events once; a foreign event refuses MET-004 (never retryable)."""
        p = self._principal(principal)
        return EventSnapshot(p.tenant_id, tuple(self._checked(p.tenant_id, self._load(p.tenant_id))))

    @staticmethod
    def _checked(tenant_id, events):
        for e in events:
            if not isinstance(e, dict) or e.get("tenant_id") != tenant_id:
                raise MetricError("MET-004")
            yield e

    def cache_size(self, tenant_id) -> int:
        with self._lock:
            return len(self._cache.get(tenant_id, ()))

    def get(self, principal, metric_id, params=None, *, events=None, cache=True) -> dict:
        """Unknown and unreadable both refuse MET-001 before any parameter check (OPR-038), as `definition()`
        does, so a caller cannot probe which metric ids exist. MET-002 is no longer raised here.

        `events`: an `EventSnapshot` of the caller's tenant from `snapshot()` (anything else refuses MET-004), so a
        request loads once for all its metrics. `cache=False` never writes the cache (caller-chosen parameters)."""
        p = self._principal(principal)
        m = self._reg.get(metric_id) if isinstance(metric_id, str) else None
        if m is None or not giving_roles(m, p):
            raise MetricError("MET-001")
        params = self._check_params(m, params)
        window = parse_window(m.grain, params)
        if events is None:
            source = self._checked(p.tenant_id, self._load(p.tenant_id))
        elif isinstance(events, EventSnapshot) and events.tenant_id == p.tenant_id:
            source = events.events
        else:
            raise MetricError("MET-004")

        snap, key = events, (m.id, json.dumps(params, sort_keys=True))
        # a report may name one metric many times: an uncached figure is computed once per snapshot
        made = snap.figures.get(key) if snap is not None and not cache else None
        known = made[1] if made and made[0] is m else None  # only this very definition's own figure

        events, seen = EventList({} if snap is None else snap.times), set()
        for e in source if known is None else ():
            if e.get("event_id") in seen or e.get("type") not in m.sources:
                continue
            if not e.get("event_id"):  # a second one without an id would pass for a repeat and be left out
                raise MetricError("MET-006")
            seen.add(e.get("event_id"))
            events.append(e)
        try:
            watermark = known["watermark"] if known else max((e["sequence"] for e in events), default=0)
        except (KeyError, TypeError):
            raise MetricError("MET-006") from None

        with self._lock:
            tenant_cache = self._cache.get(p.tenant_id)
            hit = tenant_cache.get(key) if tenant_cache is not None else None
            if hit and hit[0] == watermark:
                tenant_cache.move_to_end(key)
                return dict(hit[1], cached=True)
        if known:
            return dict(known, params=params)

        filters = {k: params[k] for k in m.dimensions if k in params}
        raw = m.formula(events, window, params.get("currency"), filters)
        result = {"metric_id": m.id, "label_key": m.label_key, "unit": m.unit, "grain": m.grain,
                  "params": params, "currency": params.get("currency"),
                  "value": quantize(raw, params["currency"]) if m.unit == "money" else int(raw),
                  "watermark": watermark, "event_count": len(events), "cached": False}
        if cache:
            with self._lock:
                tenant_cache = self._cache.setdefault(p.tenant_id, OrderedDict())
                tenant_cache[key] = (watermark, result)
                tenant_cache.move_to_end(key)
                while len(tenant_cache) > MAX_CACHE_PER_TENANT:
                    tenant_cache.popitem(last=False)
        elif snap is not None:
            snap.figures[key] = (m, dict(result))
        return result

    @staticmethod
    def _principal(principal) -> Principal:
        if not isinstance(principal, Principal) or not principal.tenant_id or not principal.user_id:
            raise MetricError("MET-007")
        return principal

    def definition(self, principal, metric_id) -> dict:
        """Read-only view of one metric the caller may read (no formula, no event sources).

        Unknown and unreadable both refuse MET-001, so a caller cannot probe which metric ids exist.
        """
        p = self._principal(principal)
        m = self._reg.get(metric_id) if isinstance(metric_id, str) else None
        if m is None or not giving_roles(m, p):
            raise MetricError("MET-001")
        return {"id": m.id, "label_key": m.label_key, "unit": m.unit, "grain": m.grain,
                "dimensions": tuple(m.dimensions), "roles": frozenset(m.roles)}

    @staticmethod
    def _check_params(m, params) -> dict:
        allowed = {"period" if m.grain == "month" else "as_of"}
        if m.unit == "money":
            allowed.add("currency")
        params = {} if params is None else params
        if not isinstance(params, dict) or not allowed <= set(params) <= allowed | set(m.dimensions):
            raise MetricError("MET-003")
        for k in m.dimensions:
            if k in params and not (isinstance(params[k], str) and _DIM_VALUE.fullmatch(params[k])):
                raise MetricError("MET-003")
        if m.unit == "money" and params["currency"] not in MINOR_UNITS:
            raise MetricError("MET-003")
        return dict(params)
