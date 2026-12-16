"""Budget store port, local in-process store and regional store selection (PLT-011; folds in the PLT-009 port).

Design: ADR-0053 decision 4 (Proposed), docs/architecture/model-gateway.md section 3.3, binding contract
contracts/model-call.md section 6. A call reserves its estimated cost on every budget layer at once (all or
none), then commits the actual cost or releases the hold. Each hold ends exactly once; an open hold past its
TTL is released by `sweep`. A commit above the hold, or after a TTL release, is an overrun: it is committed,
alerted, and refuses later reservations only on layers actually over their cap. On the shared platform layer
another tenant's overrun never counts against a tenant (contract section 6.4).

The durable regional store technology is not chosen here; `LocalBudgetStore` is in-process and for tests and
single-process use only. `RegionalBudgetStores` picks the store for a tenant's region and fails closed.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import itertools
import threading
import time
from typing import Callable, Mapping

from .metering import BudgetLayer, BudgetPolicy, BudgetRefusedError, GatewayMeteringError


class BudgetStoreUnavailable(GatewayMeteringError):
    """The budget store cannot be reached, has no entry for the tenant's region, or failed a write."""


@dataclass(frozen=True)
class Attribution:
    """Who a hold and its committed cost are charged to; ids come from the verified run token only."""

    agent_id: str | None = None
    grant_id: str | None = None


@dataclass(frozen=True)
class Hold:
    hold_id: str
    tenant_id: str
    cost_micro_usd: int
    tokens: int
    expires_at: float | None


@dataclass(frozen=True)
class OverrunAlert:
    """`overrun` for every commit above its hold (or after a TTL release); `platform_over_cap` once when an
    overrunning commit takes the platform layer from at or under its cap to above it (contract section 6.4)."""

    kind: str
    tenant_id: str
    hold_id: str
    overrun_cost_micro_usd: int
    overrun_tokens: int
    late: bool


@dataclass(frozen=True)
class CommitOutcome:
    hold_id: str
    late: bool  # the hold had already been released (TTL sweep) when the actual cost arrived
    overrun_cost_micro_usd: int
    overrun_tokens: int
    alerts: tuple[OverrunAlert, ...]


@dataclass(frozen=True)
class Spend:
    cost_micro_usd: int = 0
    tokens: int = 0


@dataclass(frozen=True)
class AttributionSummary:
    tenant_id: str
    committed_by_agent: dict[str, Spend]
    committed_by_grant: dict[str, Spend]
    held_by_agent: dict[str, Spend]
    held_by_grant: dict[str, Spend]


class BudgetStore(ABC):
    """The port: reserve, commit, release, TTL sweep, plus the per-agent and per-grant attribution read."""

    @abstractmethod
    def reserve(self, tenant_id: str, layers: tuple[BudgetLayer, ...], *, cost_micro_usd: int, tokens: int,
                attribution: Attribution, ttl_s: float | None) -> Hold: ...

    @abstractmethod
    def commit(self, hold_id: str, *, cost_micro_usd: int, tokens: int) -> CommitOutcome: ...

    @abstractmethod
    def release(self, hold_id: str) -> bool: ...

    @abstractmethod
    def sweep(self) -> tuple[str, ...]: ...

    @abstractmethod
    def attribution(self, tenant_id: str) -> AttributionSummary: ...


def _over_cap(policy: BudgetPolicy, cur_cost: int, cur_tokens: int, add_cost: int,
              add_tokens: int) -> tuple[str, int, int, int] | None:
    """Same cap rules as PLT-025 `precheck_budget`: (limit_kind, limit, current, projected) or None."""
    zero = add_cost == 0 and add_tokens == 0
    cap = policy.max_cost_micro_usd
    if cap is not None and (cur_cost + add_cost > cap or (add_cost == 0 and cap == 0 and add_tokens > 0)
                            or (zero and cur_cost >= cap)):
        return "cost_micro_usd", cap, cur_cost, cur_cost + add_cost
    cap = policy.max_total_tokens
    if cap is not None and (cur_tokens + add_tokens > cap or (zero and cur_tokens >= cap)):
        return "total_tokens", cap, cur_tokens, cur_tokens + add_tokens
    return None


@dataclass
class _LayerState:
    spent: list[int] = field(default_factory=lambda: [0, 0])  # [cost_micro_usd, tokens]
    held: list[int] = field(default_factory=lambda: [0, 0])
    overrun_by_tenant: dict[str, list[int]] = field(default_factory=dict)


@dataclass
class _HoldState:
    hold: Hold
    keys: tuple[tuple[str, ...], ...]
    policies: tuple[BudgetPolicy, ...]
    attribution: Attribution
    state: str = "open"  # open -> committed | released, exactly once


def _layer_key(tenant_id: str, layer: BudgetLayer) -> tuple[str, ...]:
    # Every layer below platform is keyed by tenant, so equal session or run ids never collide across tenants.
    return ("platform",) if layer.kind == "platform" else (layer.kind, tenant_id, layer.layer_id)


def _add(bucket: dict[str, list[int]], key: str | None, cost: int, tokens: int) -> None:
    if key is not None:
        vals = bucket.setdefault(key, [0, 0])
        vals[0] += cost
        vals[1] += tokens


class LocalBudgetStore(BudgetStore):
    """Thread-safe in-process store. Holds and counters die with the process: not a durable store."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._layers: dict[tuple[str, ...], _LayerState] = {}
        self._holds: dict[str, _HoldState] = {}
        self._committed: dict[str, dict[str, dict[str, list[int]]]] = {}
        self._held: dict[str, dict[str, dict[str, list[int]]]] = {}
        self.alerts: list[OverrunAlert] = []

    def reserve(self, tenant_id: str, layers: tuple[BudgetLayer, ...], *, cost_micro_usd: int, tokens: int,
                attribution: Attribution, ttl_s: float | None) -> Hold:
        if cost_micro_usd < 0 or tokens < 0:
            raise ValueError("reservation amounts must be non-negative")
        if ttl_s is not None and ttl_s <= 0:
            raise ValueError("ttl_s must be positive")
        with self._lock:
            now = self._clock()
            self._sweep_locked(now)
            keys = tuple(_layer_key(tenant_id, layer) for layer in layers)
            for layer, key in zip(layers, keys):  # check every layer before holding any: all or none
                st = self._layers.get(key) or _LayerState()
                others = [v for t, v in st.overrun_by_tenant.items() if t != tenant_id]
                cur_cost = st.spent[0] + st.held[0] - sum(v[0] for v in others)
                cur_tokens = st.spent[1] + st.held[1] - sum(v[1] for v in others)
                over = _over_cap(layer.policy, cur_cost, cur_tokens, cost_micro_usd, tokens)
                if over is not None:
                    kind, limit, current, projected = over
                    raise BudgetRefusedError(
                        f"{layer.kind} budget would be exceeded", reason="exceeded", scope=layer.kind,
                        tenant_id=tenant_id, limit_kind=kind, limit_value=limit, current_value=current,
                        projected_value=projected)
            for key in keys:
                st = self._layers.setdefault(key, _LayerState())
                st.held[0] += cost_micro_usd
                st.held[1] += tokens
            hold = Hold(hold_id=f"hold_{next(self._ids)}", tenant_id=tenant_id, cost_micro_usd=cost_micro_usd,
                        tokens=tokens, expires_at=None if ttl_s is None else now + ttl_s)
            self._holds[hold.hold_id] = _HoldState(hold, keys, tuple(layer.policy for layer in layers), attribution)
            self._attribute(self._held, tenant_id, attribution, cost_micro_usd, tokens)
            return hold

    def commit(self, hold_id: str, *, cost_micro_usd: int, tokens: int) -> CommitOutcome:
        if cost_micro_usd < 0 or tokens < 0:
            raise ValueError("committed amounts must be non-negative")
        with self._lock:
            self._sweep_locked(self._clock())  # a hold past its TTL is released before its commit is judged
            hs = self._holds.get(hold_id)
            if hs is None or hs.state == "committed":
                raise ValueError(f"hold {hold_id!r} is unknown or already committed")
            late = hs.state == "released"  # a released hold stays released; its cost is all overrun
            h = hs.hold
            if not late:
                self._end_hold_locked(hs, "committed")
            over_cost = cost_micro_usd if late else max(0, cost_micro_usd - h.cost_micro_usd)
            over_tokens = tokens if late else max(0, tokens - h.tokens)
            alerts: list[OverrunAlert] = []
            for key, policy in zip(hs.keys, hs.policies):
                st = self._layers.setdefault(key, _LayerState())
                was_over = _strictly_over(policy, st.spent)
                st.spent[0] += cost_micro_usd
                st.spent[1] += tokens
                if over_cost or over_tokens:
                    _add(st.overrun_by_tenant, h.tenant_id, over_cost, over_tokens)
                    if key == ("platform",) and not was_over and _strictly_over(policy, st.spent):
                        alerts.append(OverrunAlert("platform_over_cap", h.tenant_id, hold_id, over_cost,
                                                   over_tokens, late))
            if over_cost or over_tokens:
                alerts.insert(0, OverrunAlert("overrun", h.tenant_id, hold_id, over_cost, over_tokens, late))
            self._attribute(self._committed, h.tenant_id, hs.attribution, cost_micro_usd, tokens)
            self.alerts.extend(alerts)
            return CommitOutcome(hold_id, late, over_cost, over_tokens, tuple(alerts))

    def release(self, hold_id: str) -> bool:
        with self._lock:
            hs = self._holds.get(hold_id)
            if hs is None or hs.state != "open":
                return False
            self._end_hold_locked(hs, "released")
            return True

    def sweep(self) -> tuple[str, ...]:
        with self._lock:
            return self._sweep_locked(self._clock())

    def attribution(self, tenant_id: str) -> AttributionSummary:
        def freeze(src: dict[str, dict[str, dict[str, list[int]]]], dim: str) -> dict[str, Spend]:
            return {k: Spend(v[0], v[1]) for k, v in src.get(tenant_id, {}).get(dim, {}).items()}

        with self._lock:
            return AttributionSummary(tenant_id, freeze(self._committed, "agent"), freeze(self._committed, "grant"),
                                      freeze(self._held, "agent"), freeze(self._held, "grant"))

    def _sweep_locked(self, now: float) -> tuple[str, ...]:
        expired = [hs for hs in self._holds.values()
                   if hs.state == "open" and hs.hold.expires_at is not None and hs.hold.expires_at <= now]
        for hs in expired:
            self._end_hold_locked(hs, "released")
        return tuple(hs.hold.hold_id for hs in expired)

    def _end_hold_locked(self, hs: _HoldState, state: str) -> None:
        h = hs.hold
        for key in hs.keys:
            st = self._layers[key]
            st.held[0] -= h.cost_micro_usd
            st.held[1] -= h.tokens
        self._attribute(self._held, h.tenant_id, hs.attribution, -h.cost_micro_usd, -h.tokens)
        hs.state = state

    @staticmethod
    def _attribute(target: dict[str, dict[str, dict[str, list[int]]]], tenant_id: str, attribution: Attribution,
                   cost: int, tokens: int) -> None:
        dims = target.setdefault(tenant_id, {"agent": {}, "grant": {}})
        _add(dims["agent"], attribution.agent_id, cost, tokens)
        _add(dims["grant"], attribution.grant_id, cost, tokens)


def _strictly_over(policy: BudgetPolicy, spent: list[int]) -> bool:
    return ((policy.max_cost_micro_usd is not None and spent[0] > policy.max_cost_micro_usd)
            or (policy.max_total_tokens is not None and spent[1] > policy.max_total_tokens))


class RegionalBudgetStores:
    """Selects the budget store for a tenant's region. No region, or no store for it, fails closed.

    `tenant_region` must come from the tenant registry (never a request). No cloud, region or store product is
    chosen here: the deployment configures the mapping.
    """

    def __init__(self, stores: Mapping[str, BudgetStore], tenant_region: Callable[[str], str | None]) -> None:
        self._stores = dict(stores)
        self._tenant_region = tenant_region

    def store_for(self, tenant_id: str) -> BudgetStore:
        try:
            region = self._tenant_region(tenant_id)
        except Exception as exc:
            raise BudgetStoreUnavailable("tenant region lookup failed") from exc
        store = self._stores.get(region) if isinstance(region, str) else None
        if store is None:
            raise BudgetStoreUnavailable("no budget store configured for the tenant's region")
        return store


class SingleBudgetStore:
    """Selector for one store serving every tenant: the router's default, with `LocalBudgetStore`."""

    def __init__(self, store: BudgetStore) -> None:
        self._store = store

    def store_for(self, tenant_id: str) -> BudgetStore:
        return self._store
