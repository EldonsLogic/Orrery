"""Per-tenant and per-call AI token & cost metering for services/gateway (PLT-025).

Implements deterministic integer micro-USD cost attribution, builder session cost
tracking, fail-closed tenant/session budget enforcement, and Contract 4
`meter.ai_usage` event emission.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import logging
import re
import threading
from typing import Any, Callable, Mapping

from .pricing import (
    CostBreakdown,
    PriceBook,
    compute_call_cost,
    require_non_negative_int,
)
from .ulid import UlidGenerator, is_valid_ulid

_log = logging.getLogger(__name__)

TENANT_ID_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")
VALID_ACTOR_KINDS = frozenset({"user", "agent", "system", "support"})
VALID_PURPOSES = frozenset({"chat", "agent", "build", "simulation"})
_SPOOF_TENANT_KEYS = frozenset({"tenantid", "tenantids", "tenant"})


class GatewayMeteringError(Exception):
    """Base error for fail-closed gateway metering failures."""


class TenantContextError(GatewayMeteringError):
    """Raised when authenticated tenant/actor context is missing, invalid, or spoofed."""


class BudgetExceededError(GatewayMeteringError):
    """Raised when a tenant or session AI budget cap would be exceeded."""

    def __init__(
        self,
        message: str,
        *,
        scope: str,
        tenant_id: str,
        limit_kind: str,
        limit_value: int,
        current_value: int,
        projected_value: int,
    ) -> None:
        super().__init__(message)
        self.scope = scope
        self.tenant_id = tenant_id
        self.limit_kind = limit_kind
        self.limit_value = limit_value
        self.current_value = current_value
        self.projected_value = projected_value


class BudgetRefusedError(BudgetExceededError):
    """A contract `budget_refused` refusal (contracts/model-call.md sections 5 and 6, PLT-011).

    `reason` is one of the contract's closed reasons. It subclasses `BudgetExceededError` so existing
    callers that catch that error (for example the Operate gateway port) keep failing closed.
    """

    code = "budget_refused"

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        scope: str,
        tenant_id: str,
        limit_kind: str | None = None,
        limit_value: int = 0,
        current_value: int = 0,
        projected_value: int = 0,
        reservation_released: bool = True,
    ) -> None:
        if reason not in BUDGET_REFUSAL_REASONS:
            raise ValueError(f"unknown budget_refused reason {reason!r}")
        super().__init__(
            message,
            scope=scope,
            tenant_id=tenant_id,
            limit_kind=limit_kind or reason,
            limit_value=limit_value,
            current_value=current_value,
            projected_value=projected_value,
        )
        self.reason = reason
        self.reservation_released = reservation_released


BUDGET_REFUSAL_REASONS = frozenset({"exceeded", "policy_missing", "meter_unavailable", "layer_unbound"})
# Nested budget layers, outermost first (contract section 6.1): platform >= tenant >= session >= agent grant >= run.
LAYER_KINDS = ("platform", "tenant", "session", "grant", "run")


@dataclass(frozen=True)
class BudgetLayer:
    """One budget layer bound to an id taken from the verified principal or run token, never the body."""

    kind: str
    layer_id: str
    policy: BudgetPolicy


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _norm_key(key: str) -> str:
    return re.sub(r"[^a-z]", "", key.lower())


def validate_tenant_id(tenant_id: object) -> str:
    if not isinstance(tenant_id, str) or not TENANT_ID_RE.fullmatch(tenant_id):
        raise TenantContextError(f"Invalid tenant_id {tenant_id!r}; expected ^[A-Za-z0-9_]{{1,64}}$")
    if tenant_id == "platform":
        raise TenantContextError("Tenant metering cannot use reserved scope 'platform'")
    return tenant_id


def _require_short_str(name: str, value: object, *, max_len: int = 256) -> str:
    if not isinstance(value, str) or not value or len(value) > max_len:
        raise ValueError(f"{name} must be a non-empty string up to {max_len} chars")
    if "\x00" in value or not value.isprintable() and any("\ud800" <= ch <= "\udfff" for ch in value):
        # A NUL or a lone surrogate cannot be stored (PostgreSQL refuses both), so it is refused here, at the first
        # check, before anything is reserved or sent. The value is never echoed.
        raise ValueError(f"{name} must not contain NUL or a lone surrogate")
    return value


@dataclass(frozen=True)
class GatewayContext:
    """Authenticated caller identity stamped by the platform gateway.

    `tenant_id` and `actor` originate only from verified session/auth state, never from
    untrusted request payloads.
    """

    tenant_id: str
    actor_kind: str
    actor_id: str
    correlation_id: str
    role_ids: tuple[str, ...] = ()
    on_behalf_of: str | None = None
    session_id: str | None = None
    component: str | None = None
    blueprint_revision: int | None = None
    # From the signed run token only (contract section 1 rule 2); budget layers and attribution use these.
    agent_id: str | None = None
    run_id: str | None = None
    grant_id: str | None = None
    grant_version: str | None = None
    # Verified token id (a user actor) and thread id (run token); compared with the body `caller` only
    # (contract section 1 rule 2), never written into the usage event.
    token_id: str | None = None
    thread_id: str | None = None

    def __post_init__(self) -> None:
        validate_tenant_id(self.tenant_id)
        if self.actor_kind not in VALID_ACTOR_KINDS:
            raise TenantContextError(f"Invalid actor_kind {self.actor_kind!r}")
        _require_short_str("actor_id", self.actor_id)
        _require_short_str("correlation_id", self.correlation_id)
        if len(self.role_ids) > 50:
            raise ValueError("role_ids cannot contain more than 50 entries")
        for role_id in self.role_ids:
            _require_short_str("role_id", role_id)
        if self.on_behalf_of is not None:
            _require_short_str("on_behalf_of", self.on_behalf_of)
        if self.session_id is not None:
            _require_short_str("session_id", self.session_id)
        if self.component is not None:
            _require_short_str("component", self.component)
        if self.blueprint_revision is not None:
            require_non_negative_int("blueprint_revision", self.blueprint_revision)
        for name in ("agent_id", "run_id", "grant_id", "grant_version", "token_id", "thread_id"):
            if getattr(self, name) is not None:
                _require_short_str(name, getattr(self, name))
        if self.token_id is not None and self.actor_kind != "user":
            # Contract section 2: `token_id` is a user's verified token id, forbidden for any other actor kind. A
            # user context without one is still accepted here (PLT-025 and Operate build it); a regional router
            # refuses it through the required body `caller`.
            raise TenantContextError("token_id is only for a user actor")

    @property
    def effective_session_id(self) -> str:
        return self.session_id if self.session_id is not None else self.correlation_id


@dataclass(frozen=True)
class CallUsage:
    """Measured token & trace attributes for a single gateway model invocation."""

    model_id: str
    tier: str
    purpose: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0
    agent_id: str | None = None
    prompt_version: str | None = None
    tool: str | None = None
    audit_id: str | None = None
    latency_ms: int | None = None
    metadata: Mapping[str, Any] | None = None
    cache_hit: bool = False  # served from the response cache: no provider dispatch, zero usage
    # Contract 4 0.13.0: the budget hold of the charge (absent without a hold), and `estimate` when the cost is the
    # held amount because no usable usage came back (the input bound and output limit as tokens, cached 0).
    hold_id: str | None = None
    estimate: bool = False
    held_cost_micro_usd: int | None = None  # with `estimate` only: the hold's cost, the amount the store charges

    def __post_init__(self) -> None:
        _require_short_str("model_id", self.model_id)
        _require_short_str("tier", self.tier)
        if self.purpose not in VALID_PURPOSES:
            raise ValueError(f"purpose must be one of {sorted(VALID_PURPOSES)}, got {self.purpose!r}")
        inp = require_non_negative_int("input_tokens", self.input_tokens)
        require_non_negative_int("output_tokens", self.output_tokens)
        cached = require_non_negative_int("cached_tokens", self.cached_tokens)
        if cached > inp:
            raise ValueError(f"cached_tokens ({cached}) cannot exceed input_tokens ({inp})")
        if not isinstance(self.cache_hit, bool):
            raise ValueError("cache_hit must be a boolean")
        if self.cache_hit and (inp or self.output_tokens):
            raise ValueError("a response-cache hit must have zero usage")
        if self.hold_id is not None:
            _require_short_str("hold_id", self.hold_id)
        if not isinstance(self.estimate, bool):
            raise ValueError("estimate must be a boolean")
        if self.cache_hit and self.hold_id is not None:
            raise ValueError("a response-cache hit has no hold")
        if self.estimate and (self.hold_id is None or cached):
            raise ValueError("an estimate needs its hold and no cached tokens")
        if self.estimate:
            require_non_negative_int("held_cost_micro_usd", self.held_cost_micro_usd)
        elif self.held_cost_micro_usd is not None:
            raise ValueError("only an estimate has a held cost")
        if self.agent_id is not None:
            _require_short_str("agent_id", self.agent_id)
        if self.prompt_version is not None:
            _require_short_str("prompt_version", self.prompt_version)
        if self.tool is not None:
            _require_short_str("tool", self.tool)
        if self.audit_id is not None:
            _require_short_str("audit_id", self.audit_id)
        if self.latency_ms is not None:
            require_non_negative_int("latency_ms", self.latency_ms)
        if self.metadata is not None:
            for key in self.metadata:
                if not isinstance(key, str):
                    raise ValueError("metadata keys must be strings")
                if _norm_key(key) in _SPOOF_TENANT_KEYS:
                    raise TenantContextError(
                        f"Call metadata must not specify tenant key {key!r}; use GatewayContext"
                    )


@dataclass(frozen=True)
class BudgetPolicy:
    """Fail-closed token/cost cap for a tenant or session."""

    max_cost_micro_usd: int | None = None
    max_total_tokens: int | None = None
    alert_threshold_pct: int = 80

    def __post_init__(self) -> None:
        if self.max_cost_micro_usd is not None:
            require_non_negative_int("max_cost_micro_usd", self.max_cost_micro_usd)
        if self.max_total_tokens is not None:
            require_non_negative_int("max_total_tokens", self.max_total_tokens)
        if isinstance(self.alert_threshold_pct, bool) or not isinstance(self.alert_threshold_pct, int) or not (
            1 <= self.alert_threshold_pct <= 100
        ):
            raise ValueError("alert_threshold_pct must be an integer between 1 and 100")


@dataclass(frozen=True)
class BudgetAlert:
    """Threshold crossing notification emitted when spend or tokens pass alert_threshold_pct."""

    scope: str
    tenant_id: str
    session_id: str | None
    metric: str
    current_value: int
    limit_value: int
    threshold_pct: int
    triggered_at: str


@dataclass(frozen=True)
class MeteredCallRecord:
    """Immutable per-call metering record."""

    call_id: str
    event_id: str
    occurred_at: str
    tenant_id: str
    session_id: str
    correlation_id: str
    purpose: str
    tier: str
    model_id: str
    agent_id: str | None
    input_tokens: int
    uncached_input_tokens: int
    cached_tokens: int
    output_tokens: int
    total_tokens: int
    cost_micro_usd: int
    pico_usd: int
    rate_verified: bool
    latency_ms: int | None


@dataclass(frozen=True)
class UsageTotals:
    """Aggregated token and cost counters."""

    call_count: int = 0
    input_tokens: int = 0
    uncached_input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_micro_usd: int = 0


@dataclass(frozen=True)
class TenantUsageSummary:
    """Full tenant usage breakdown across calls, purposes, tiers, and models."""

    tenant_id: str
    totals: UsageTotals
    by_purpose: dict[str, UsageTotals]
    by_tier: dict[str, UsageTotals]
    by_model: dict[str, UsageTotals]
    sessions: dict[str, UsageTotals]
    budget: BudgetPolicy | None
    alerts: tuple[BudgetAlert, ...]


@dataclass(frozen=True)
class SessionUsageSummary:
    """Usage breakdown for one session (for example one Blueprint build session)."""

    tenant_id: str
    session_id: str
    totals: UsageTotals
    by_purpose: dict[str, UsageTotals]
    by_tier: dict[str, UsageTotals]
    by_model: dict[str, UsageTotals]
    budget: BudgetPolicy | None


def build_ai_usage_event(
    ctx: GatewayContext,
    usage: CallUsage,
    cost: CostBreakdown,
    *,
    event_id: str,
    occurred_at: datetime,
) -> dict[str, Any]:
    """Build an unstamped Contract 4 `meter.ai_usage` event conforming to envelope + data.meter schema."""
    if not is_valid_ulid(event_id):
        raise ValueError(f"Invalid ULID event_id: {event_id!r}")
    if usage.cache_hit and cost.cost_micro_usd:
        raise ValueError("a response-cache hit must have zero cost")

    source: dict[str, Any] = {"service": "gateway"}
    if ctx.component is not None:
        source["component"] = ctx.component
    if ctx.blueprint_revision is not None:
        source["blueprint_revision"] = ctx.blueprint_revision

    # Contract 4 closes `trace` to these four fields; anything else belongs in `data`.
    trace: dict[str, Any] = {"model_id": usage.model_id}
    if usage.prompt_version is not None:
        trace["prompt_version"] = usage.prompt_version
    if usage.tool is not None:
        trace["tool"] = usage.tool
    if usage.audit_id is not None:
        trace["audit_id"] = usage.audit_id

    data: dict[str, Any] = {
        "model_id": usage.model_id,
        "tier": usage.tier,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cached_tokens": usage.cached_tokens,
        "cost_micro_usd": cost.cost_micro_usd,
        "purpose": usage.purpose,
        "agent_id": usage.agent_id,
    }
    if usage.cache_hit:  # model-call contract section 8: absent on every other event
        data["cache_hit"] = True
    if usage.estimate:  # contract 4 0.13.0: `true` or absent, never `false`
        data["estimate"] = True
    if usage.hold_id is not None:
        data["hold_id"] = usage.hold_id

    ts = _iso_z(occurred_at)
    return {
        "event_id": event_id,
        "type": "meter.ai_usage",
        "schema_version": 1,
        "occurred_at": ts,
        "recorded_at": ts,
        "tenant_id": ctx.tenant_id,
        "actor": {
            "kind": ctx.actor_kind,
            "id": ctx.actor_id,
            "role_ids": list(ctx.role_ids),
            "on_behalf_of": ctx.on_behalf_of,
        },
        "source": source,
        "correlation_id": ctx.correlation_id,
        "causation_id": None,
        "subject": None,
        "data": data,
        "data_class": "operational",
        "trace": trace,
    }


def _priced(rate: Any, usage: CallUsage) -> CostBreakdown:
    """The cost of `usage` at `rate`; an estimate costs what its hold is charged, whatever the price is now."""
    cost = compute_call_cost(rate, input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                             cached_tokens=usage.cached_tokens)
    if usage.estimate:
        cost = replace(cost, cost_micro_usd=usage.held_cost_micro_usd, pico_usd=usage.held_cost_micro_usd * 1_000_000)
    return cost


def _accumulate(bucket: dict[str, list[int]], key: str, cost: CostBreakdown, usage: CallUsage) -> None:
    vals = bucket.setdefault(key, [0, 0, 0, 0, 0, 0, 0])
    vals[0] += 1
    vals[1] += usage.input_tokens
    vals[2] += cost.uncached_input_tokens
    vals[3] += usage.cached_tokens
    vals[4] += usage.output_tokens
    vals[5] += cost.total_tokens
    vals[6] += cost.cost_micro_usd


def _freeze_totals(vals: list[int]) -> UsageTotals:
    return UsageTotals(
        call_count=vals[0],
        input_tokens=vals[1],
        uncached_input_tokens=vals[2],
        cached_tokens=vals[3],
        output_tokens=vals[4],
        total_tokens=vals[5],
        cost_micro_usd=vals[6],
    )


@dataclass
class _ScopeState:
    totals: list[int] = field(default_factory=lambda: [0, 0, 0, 0, 0, 0, 0])
    by_purpose: dict[str, list[int]] = field(default_factory=dict)
    by_tier: dict[str, list[int]] = field(default_factory=dict)
    by_model: dict[str, list[int]] = field(default_factory=dict)

    def add(self, cost: CostBreakdown, usage: CallUsage) -> None:
        self.totals[0] += 1
        self.totals[1] += usage.input_tokens
        self.totals[2] += cost.uncached_input_tokens
        self.totals[3] += usage.cached_tokens
        self.totals[4] += usage.output_tokens
        self.totals[5] += cost.total_tokens
        self.totals[6] += cost.cost_micro_usd
        _accumulate(self.by_purpose, usage.purpose, cost, usage)
        _accumulate(self.by_tier, usage.tier, cost, usage)
        _accumulate(self.by_model, usage.model_id, cost, usage)


@dataclass
class _TenantLedger:
    aggregate: _ScopeState = field(default_factory=_ScopeState)
    sessions: dict[str, _ScopeState] = field(default_factory=dict)
    calls: list[MeteredCallRecord] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    alerts: list[BudgetAlert] = field(default_factory=list)
    alerted_keys: set[tuple[str, str | None, str]] = field(default_factory=set)


class GatewayMeter:
    """Thread-safe per-tenant & per-call token and micro-USD cost meter."""

    def __init__(
        self,
        *,
        price_book: PriceBook | None = None,
        default_budget: BudgetPolicy | None = None,
        event_sink: Callable[[dict[str, Any]], Any] | None = None,
        clock: Callable[[], datetime] = _utc_now,
        ulids: UlidGenerator | None = None,
        required_layers: frozenset[str] = frozenset(),
    ) -> None:
        unknown = set(required_layers) - set(LAYER_KINDS)
        if unknown:
            raise ValueError(f"unknown budget layers {sorted(unknown)}")
        self._required_layers = frozenset(required_layers)
        self._platform_budget: BudgetPolicy | None = None
        self._grant_budgets: dict[tuple[str, str], BudgetPolicy] = {}
        self._run_budgets: dict[tuple[str, str], BudgetPolicy] = {}
        # Tenants with at least one grant or run policy: for them that layer is configured (fail closed). Session
        # caps stay opt-in per session (PLT-025); a deployment can require the session layer via required_layers.
        self._configured: dict[str, set[str]] = {"grant": set(), "run": set()}
        self._price_book = price_book or PriceBook()
        self._default_budget = default_budget
        self._event_sink = event_sink
        self._clock = clock
        self._ulids = ulids or UlidGenerator()
        self._lock = threading.Lock()
        self._tenant_budgets: dict[str, BudgetPolicy] = {}
        self._session_budgets: dict[tuple[str, str], BudgetPolicy] = {}
        self._ledgers: dict[str, _TenantLedger] = {}
        from .budget_store import LocalBudgetStore  # deferred: budget_store imports this module

        # The default budget store belongs to the meter, so every router on one meter shares one set of caps.
        self._budget_store = LocalBudgetStore()

    @property
    def price_book(self) -> PriceBook:
        return self._price_book

    def event_ids(self) -> tuple[str, datetime]:
        """An event id and time for a `record_call` whose event may have to be kept with an unsettled charge."""
        return self._ulids.generate(), self._clock()

    def usage_event(self, ctx: GatewayContext, usage: CallUsage, *, event_id: str,
                    occurred_at: datetime) -> dict[str, Any]:
        """The `meter.ai_usage` event `record_call` writes for this usage with these ids (PLT-011 slice B: kept with
        an unsettled charge, so an owed event is sent later unchanged, and a repeat carries the same `event_id`)."""
        cost = _priced(self._price_book.resolve(usage.model_id, usage.tier), usage)
        return build_ai_usage_event(ctx, usage, cost, event_id=event_id, occurred_at=occurred_at)

    @property
    def has_event_sink(self) -> bool:
        return self._event_sink is not None

    def send_event(self, event: Mapping[str, Any]) -> None:
        """Send an owed `meter.ai_usage` event (PLT-011 slice C) to the event sink unchanged, with its own `event_id`,
        so a copy that did arrive is a repeat. Raises without a sink: the event then stays owed."""
        if self._event_sink is None:
            raise LookupError("no event sink")
        self._event_sink(copy.deepcopy(dict(event)))

    @property
    def required_layers(self) -> frozenset[str]:
        return self._required_layers

    @property
    def budget_store(self) -> Any:
        """The meter's in-process `LocalBudgetStore` (not durable, not regional)."""
        return self._budget_store

    def set_tenant_budget(self, tenant_id: str, policy: BudgetPolicy) -> None:
        tid = validate_tenant_id(tenant_id)
        with self._lock:
            self._tenant_budgets[tid] = policy

    def set_session_budget(self, tenant_id: str, session_id: str, policy: BudgetPolicy) -> None:
        tid = validate_tenant_id(tenant_id)
        sid = _require_short_str("session_id", session_id)
        with self._lock:
            self._session_budgets[(tid, sid)] = policy

    def set_platform_budget(self, policy: BudgetPolicy) -> None:
        with self._lock:
            self._platform_budget = policy

    def set_grant_budget(self, tenant_id: str, grant_id: str, policy: BudgetPolicy) -> None:
        tid = validate_tenant_id(tenant_id)
        gid = _require_short_str("grant_id", grant_id)
        with self._lock:
            self._grant_budgets[(tid, gid)] = policy
            self._configured["grant"].add(tid)

    def set_run_budget(self, tenant_id: str, run_id: str, policy: BudgetPolicy) -> None:
        tid = validate_tenant_id(tenant_id)
        rid = _require_short_str("run_id", run_id)
        with self._lock:
            self._run_budgets[(tid, rid)] = policy
            self._configured["run"].add(tid)

    def budget_layers(self, ctx: GatewayContext) -> tuple[BudgetLayer, ...]:
        """Resolve the nested budget layers for a call from the verified context only (PLT-011).

        A layer is configured when it is required, or, for grant and run, when the tenant has any policy on it. A configured layer with no id in the context is `layer_unbound`; a configured layer with no policy for
        the id is `policy_missing`. Any other layer is applied only when a policy exists for it. The session id is
        the verified `session_id` only, never the body's `correlation_id`.
        """
        layers, missing = self._resolve_layers(ctx)
        if missing:
            kind, reason = missing[0]
            detail = "has no id in the verified context" if reason == "layer_unbound" else "has no policy"
            raise BudgetRefusedError(f"{kind} budget layer {detail}", reason=reason, scope=kind,
                                     tenant_id=ctx.tenant_id)
        return layers

    def _resolve_layers(self, ctx: GatewayContext) -> tuple[tuple[BudgetLayer, ...], tuple[tuple[str, str], ...]]:
        """Every layer that resolves, and each configured layer that does not as (kind, reason), outermost first.
        `budget_layers` refuses on the first missing one; unenforced spend in `record_call` charges the rest."""
        tid = ctx.tenant_id
        with self._lock:
            candidates = (
                ("platform", "platform", self._platform_budget),
                ("tenant", tid, self._effective_tenant_budget(tid)),
                ("session", ctx.session_id,
                 self._session_budgets.get((tid, ctx.session_id)) if ctx.session_id else None),
                ("grant", ctx.grant_id, self._grant_budgets.get((tid, ctx.grant_id)) if ctx.grant_id else None),
                ("run", ctx.run_id, self._run_budgets.get((tid, ctx.run_id)) if ctx.run_id else None),
            )
            configured = {kind for kind, tenants in self._configured.items() if tid in tenants}
        layers: list[BudgetLayer] = []
        missing: list[tuple[str, str]] = []
        for kind, layer_id, policy in candidates:
            required = kind in self._required_layers or kind in configured
            if required and layer_id is None:
                missing.append((kind, "layer_unbound"))
                continue
            if policy is None:
                if required:
                    missing.append((kind, "policy_missing"))
                continue
            layers.append(BudgetLayer(kind=kind, layer_id=layer_id, policy=policy))
        return tuple(layers), tuple(missing)

    def _effective_tenant_budget(self, tenant_id: str) -> BudgetPolicy | None:
        return self._tenant_budgets.get(tenant_id, self._default_budget)

    def _check_policy(
        self,
        *,
        scope: str,
        tenant_id: str,
        policy: BudgetPolicy | None,
        current_totals: list[int],
        add_cost: int,
        add_tokens: int,
    ) -> None:
        if policy is None:
            return
        cur_tokens = current_totals[5]
        cur_cost = current_totals[6]
        if policy.max_cost_micro_usd is not None:
            proj_cost = cur_cost + add_cost
            if proj_cost > policy.max_cost_micro_usd or (
                add_cost == 0 and policy.max_cost_micro_usd == 0 and add_tokens > 0
            ):
                raise BudgetExceededError(
                    f"{scope} cost budget exceeded for tenant {tenant_id}: "
                    f"{proj_cost} > {policy.max_cost_micro_usd} micro_usd",
                    scope=scope,
                    tenant_id=tenant_id,
                    limit_kind="cost_micro_usd",
                    limit_value=policy.max_cost_micro_usd,
                    current_value=cur_cost,
                    projected_value=proj_cost,
                )
        if policy.max_total_tokens is not None:
            proj_tokens = cur_tokens + add_tokens
            if proj_tokens > policy.max_total_tokens:
                raise BudgetExceededError(
                    f"{scope} token budget exceeded for tenant {tenant_id}: "
                    f"{proj_tokens} > {policy.max_total_tokens} tokens",
                    scope=scope,
                    tenant_id=tenant_id,
                    limit_kind="total_tokens",
                    limit_value=policy.max_total_tokens,
                    current_value=cur_tokens,
                    projected_value=proj_tokens,
                )

    def _maybe_record_alert(
        self,
        ledger: _TenantLedger,
        *,
        scope: str,
        tenant_id: str,
        session_id: str | None,
        policy: BudgetPolicy | None,
        state: _ScopeState,
        occurred_at: str,
    ) -> None:
        if policy is None:
            return
        checks: list[tuple[str, int, int | None]] = [
            ("cost_micro_usd", state.totals[6], policy.max_cost_micro_usd),
            ("total_tokens", state.totals[5], policy.max_total_tokens),
        ]
        for metric, current, limit in checks:
            if limit is None or limit <= 0:
                continue
            key = (scope, session_id, metric)
            if key in ledger.alerted_keys:
                continue
            if current * 100 >= limit * policy.alert_threshold_pct:
                ledger.alerted_keys.add(key)
                ledger.alerts.append(
                    BudgetAlert(
                        scope=scope,
                        tenant_id=tenant_id,
                        session_id=session_id,
                        metric=metric,
                        current_value=current,
                        limit_value=limit,
                        threshold_pct=policy.alert_threshold_pct,
                        triggered_at=occurred_at,
                    )
                )

    def precheck_budget(
        self,
        ctx: GatewayContext,
        *,
        estimated_cost_micro_usd: int = 0,
        estimated_tokens: int = 0,
        tier: str | None = None,
    ) -> None:
        """Fail-closed check before dispatching a model request.

        Deterministic `tier == "code"` calls with zero estimated cost/tokens remain
        available even when the tenant's AI budget is exhausted.
        """
        est_cost = require_non_negative_int("estimated_cost_micro_usd", estimated_cost_micro_usd)
        est_tokens = require_non_negative_int("estimated_tokens", estimated_tokens)
        if tier == "code" and est_cost == 0 and est_tokens == 0:
            return

        with self._lock:
            ledger = self._ledgers.get(ctx.tenant_id)
            t_totals = ledger.aggregate.totals if ledger else [0, 0, 0, 0, 0, 0, 0]
            t_policy = self._effective_tenant_budget(ctx.tenant_id)
            self._check_policy(
                scope="tenant",
                tenant_id=ctx.tenant_id,
                policy=t_policy,
                current_totals=t_totals,
                add_cost=est_cost,
                add_tokens=est_tokens,
            )
            # Also block if tenant is already at/above cap when estimate is 0 for a metered tier
            if est_cost == 0 and est_tokens == 0 and t_policy is not None:
                if t_policy.max_cost_micro_usd is not None and t_totals[6] >= t_policy.max_cost_micro_usd:
                    raise BudgetExceededError(
                        f"tenant cost budget exhausted for {ctx.tenant_id}",
                        scope="tenant",
                        tenant_id=ctx.tenant_id,
                        limit_kind="cost_micro_usd",
                        limit_value=t_policy.max_cost_micro_usd,
                        current_value=t_totals[6],
                        projected_value=t_totals[6],
                    )
                if t_policy.max_total_tokens is not None and t_totals[5] >= t_policy.max_total_tokens:
                    raise BudgetExceededError(
                        f"tenant token budget exhausted for {ctx.tenant_id}",
                        scope="tenant",
                        tenant_id=ctx.tenant_id,
                        limit_kind="total_tokens",
                        limit_value=t_policy.max_total_tokens,
                        current_value=t_totals[5],
                        projected_value=t_totals[5],
                    )

            sid = ctx.effective_session_id
            s_policy = self._session_budgets.get((ctx.tenant_id, sid))
            if s_policy is not None:
                s_state = ledger.sessions.get(sid) if ledger else None
                s_totals = s_state.totals if s_state else [0, 0, 0, 0, 0, 0, 0]
                self._check_policy(
                    scope="session",
                    tenant_id=ctx.tenant_id,
                    policy=s_policy,
                    current_totals=s_totals,
                    add_cost=est_cost,
                    add_tokens=est_tokens,
                )
                if est_cost == 0 and est_tokens == 0:
                    if s_policy.max_cost_micro_usd is not None and s_totals[6] >= s_policy.max_cost_micro_usd:
                        raise BudgetExceededError(
                            f"session cost budget exhausted for {ctx.tenant_id}/{sid}",
                            scope="session",
                            tenant_id=ctx.tenant_id,
                            limit_kind="cost_micro_usd",
                            limit_value=s_policy.max_cost_micro_usd,
                            current_value=s_totals[6],
                            projected_value=s_totals[6],
                        )
                    if s_policy.max_total_tokens is not None and s_totals[5] >= s_policy.max_total_tokens:
                        raise BudgetExceededError(
                            f"session token budget exhausted for {ctx.tenant_id}/{sid}",
                            scope="session",
                            tenant_id=ctx.tenant_id,
                            limit_kind="total_tokens",
                            limit_value=s_policy.max_total_tokens,
                            current_value=s_totals[5],
                            projected_value=s_totals[5],
                        )

    def record_call(
        self,
        ctx: GatewayContext,
        usage: CallUsage,
        *,
        call_id: str | None = None,
        event_id: str | None = None,
        occurred_at: datetime | None = None,
        enforce_budget: bool = True,
        charge_store: bool = True,
        emit_event: bool = True,
    ) -> MeteredCallRecord:
        """Compute cost, enforce tenant/session budgets, emit `meter.ai_usage`, and store record.

        Spend recorded here also reaches the meter's own budget store (PLT-011), so later reservations see it: with
        `enforce_budget` it is held on every layer first (refused over a cap, nothing recorded) and committed after;
        without, it is charged unreserved. The router settles its own store and passes `charge_store=False`. A
        regional router's store is not the meter's and is not reached from here.

        Without `enforce_budget` the spend already happened, so the event is always written. A failed store write is
        written down as an `UnsettledCharge` (its event already out), which refuses the tenant's reservations until it
        is settled, instead of raising. A configuration gap (`policy_missing`, `layer_unbound`) is logged per missing
        layer and the spend is charged on every layer that resolves (platform and tenant included); only the
        missing layer stays off the store. With `enforce_budget` all of these refuse before anything is recorded (a
        tenant with an unsettled charge too), except a failed store write after the event, which is written down and
        refuses.

        With `emit_event=False` the record is kept but the event is not given to the sink: the router sends it itself,
        outside the meter's lock, because the store already owes it (migration 0004).
        """
        rate = self._price_book.resolve(usage.model_id, usage.tier)
        cost = _priced(rate, usage)
        eid = event_id or self._ulids.generate()
        cid = call_id or eid
        _require_short_str("call_id", cid)
        ts_dt = occurred_at or self._clock()
        event = build_ai_usage_event(ctx, usage, cost, event_id=eid, occurred_at=ts_dt)  # checked before any hold

        from .budget_store import (  # deferred: it imports this module
            Attribution, BudgetStoreUnavailable, Spend, UnsettledCharge, new_op_id)
        import time

        store, layers, hold = self._budget_store, (), None
        if charge_store and (cost.cost_micro_usd or cost.total_tokens):
            if enforce_budget:
                layers = self.budget_layers(ctx)  # outside self._lock, which it takes
            else:
                layers, missing = self._resolve_layers(ctx)
                for kind, reason in missing:
                    # FAIL-OPEN for this layer only: every layer that resolves is still charged. Ids only, no text.
                    _log.warning("unenforced spend not on budget layer: tenant=%s layer=%s reason=%s",
                                 ctx.tenant_id, kind, reason)
        attribution = Attribution(ctx.agent_id, ctx.grant_id)
        if layers and enforce_budget and usage.tier == "code":
            try:  # no hold for `code`, but a tenant with an unsettled charge is refused all the same
                latched = bool(store.settle_unsettled(ctx.tenant_id))
            except BudgetStoreUnavailable:
                latched = True
            if latched:
                raise BudgetRefusedError("budget store unavailable", reason="meter_unavailable", scope="store",
                                         tenant_id=ctx.tenant_id)
        if layers and enforce_budget and usage.tier != "code":
            try:  # refused for a tenant with an unsettled charge (`TenantLatched`) or a store that is out
                hold = store.reserve(ctx.tenant_id, layers, cost_micro_usd=cost.cost_micro_usd,
                                     tokens=cost.total_tokens, attribution=attribution, ttl_s=None)
            except BudgetStoreUnavailable as exc:
                raise BudgetRefusedError("budget store unavailable", reason="meter_unavailable", scope="store",
                                         tenant_id=ctx.tenant_id) from exc
        if hold is not None:  # the event of a charge that had a hold names it (contract 4 0.13.0)
            event["data"]["hold_id"] = hold.hold_id
        try:
            record = self._record_locked(ctx, usage, cost, rate, eid, cid, event, enforce_budget, emit_event)
        except BaseException:
            if hold is not None:
                store.release(hold.hold_id, tenant_id=ctx.tenant_id)
            raise
        if layers:
            op_id, started = new_op_id(), time.monotonic()
            try:
                if hold is not None:
                    store.commit(hold.hold_id, tenant_id=ctx.tenant_id, cost_micro_usd=cost.cost_micro_usd,
                                 tokens=cost.total_tokens, op_id=op_id)
                else:
                    store.charge_unreserved(ctx.tenant_id, layers, cost_micro_usd=cost.cost_micro_usd,
                                            tokens=cost.total_tokens, attribution=attribution, op_id=op_id)
            except Exception as exc:  # the event is out: written down, so no call runs on an under-counted store
                # No estimate: this hold is never marked sent, so it ends free and a lost hold record never means
                # that the cost was counted (the charge then waits for a person instead).
                store.record_unsettled(UnsettledCharge(
                    op_id, ctx.tenant_id, hold and hold.hold_id, cost.cost_micro_usd, cost.total_tokens,
                    Spend(), () if hold else layers,
                    attribution, False, cid, started=started, ctx=ctx, usage=usage))
                if enforce_budget:
                    raise BudgetRefusedError("budget store unavailable", reason="meter_unavailable",
                                             scope="store", tenant_id=ctx.tenant_id,
                                             reservation_released=False) from exc
        return record

    def _record_locked(self, ctx: GatewayContext, usage: CallUsage, cost: CostBreakdown, rate: Any, eid: str,
                       cid: str, event: dict[str, Any], enforce_budget: bool,
                       emit_event: bool = True) -> MeteredCallRecord:
        sid = ctx.effective_session_id
        record = MeteredCallRecord(
            call_id=cid,
            event_id=eid,
            occurred_at=event["occurred_at"],
            tenant_id=ctx.tenant_id,
            session_id=sid,
            correlation_id=ctx.correlation_id,
            purpose=usage.purpose,
            tier=usage.tier,
            model_id=usage.model_id,
            agent_id=usage.agent_id,
            input_tokens=usage.input_tokens,
            uncached_input_tokens=cost.uncached_input_tokens,
            cached_tokens=usage.cached_tokens,
            output_tokens=usage.output_tokens,
            total_tokens=cost.total_tokens,
            cost_micro_usd=cost.cost_micro_usd,
            pico_usd=cost.pico_usd,
            rate_verified=rate.verified,
            latency_ms=usage.latency_ms,
        )

        with self._lock:
            ledger = self._ledgers.setdefault(ctx.tenant_id, _TenantLedger())
            t_policy = self._effective_tenant_budget(ctx.tenant_id)
            s_policy = self._session_budgets.get((ctx.tenant_id, sid))
            s_state = ledger.sessions.setdefault(sid, _ScopeState())

            if enforce_budget and usage.tier != "code":
                self._check_policy(
                    scope="tenant",
                    tenant_id=ctx.tenant_id,
                    policy=t_policy,
                    current_totals=ledger.aggregate.totals,
                    add_cost=cost.cost_micro_usd,
                    add_tokens=cost.total_tokens,
                )
                self._check_policy(
                    scope="session",
                    tenant_id=ctx.tenant_id,
                    policy=s_policy,
                    current_totals=s_state.totals,
                    add_cost=cost.cost_micro_usd,
                    add_tokens=cost.total_tokens,
                )

            if emit_event and self._event_sink is not None:
                self._event_sink(copy.deepcopy(event))

            ledger.aggregate.add(cost, usage)
            s_state.add(cost, usage)
            ledger.calls.append(record)
            ledger.events.append(event)

            self._maybe_record_alert(
                ledger,
                scope="tenant",
                tenant_id=ctx.tenant_id,
                session_id=None,
                policy=t_policy,
                state=ledger.aggregate,
                occurred_at=event["occurred_at"],
            )
            self._maybe_record_alert(
                ledger,
                scope="session",
                tenant_id=ctx.tenant_id,
                session_id=sid,
                policy=s_policy,
                state=s_state,
                occurred_at=event["occurred_at"],
            )

        return record

    def tenant_summary(self, tenant_id: str) -> TenantUsageSummary:
        tid = validate_tenant_id(tenant_id)
        with self._lock:
            ledger = self._ledgers.get(tid)
            policy = self._effective_tenant_budget(tid)
            if ledger is None:
                return TenantUsageSummary(
                    tenant_id=tid,
                    totals=UsageTotals(),
                    by_purpose={},
                    by_tier={},
                    by_model={},
                    sessions={},
                    budget=policy,
                    alerts=(),
                )
            return TenantUsageSummary(
                tenant_id=tid,
                totals=_freeze_totals(ledger.aggregate.totals),
                by_purpose={k: _freeze_totals(v) for k, v in ledger.aggregate.by_purpose.items()},
                by_tier={k: _freeze_totals(v) for k, v in ledger.aggregate.by_tier.items()},
                by_model={k: _freeze_totals(v) for k, v in ledger.aggregate.by_model.items()},
                sessions={k: _freeze_totals(v.totals) for k, v in ledger.sessions.items()},
                budget=policy,
                alerts=tuple(ledger.alerts),
            )

    def session_summary(self, tenant_id: str, session_id: str) -> SessionUsageSummary:
        tid = validate_tenant_id(tenant_id)
        sid = _require_short_str("session_id", session_id)
        with self._lock:
            ledger = self._ledgers.get(tid)
            s_policy = self._session_budgets.get((tid, sid))
            s_state = ledger.sessions.get(sid) if ledger else None
            if s_state is None:
                return SessionUsageSummary(
                    tenant_id=tid,
                    session_id=sid,
                    totals=UsageTotals(),
                    by_purpose={},
                    by_tier={},
                    by_model={},
                    budget=s_policy,
                )
            return SessionUsageSummary(
                tenant_id=tid,
                session_id=sid,
                totals=_freeze_totals(s_state.totals),
                by_purpose={k: _freeze_totals(v) for k, v in s_state.by_purpose.items()},
                by_tier={k: _freeze_totals(v) for k, v in s_state.by_tier.items()},
                by_model={k: _freeze_totals(v) for k, v in s_state.by_model.items()},
                budget=s_policy,
            )

    def calls_for_tenant(self, tenant_id: str) -> tuple[MeteredCallRecord, ...]:
        tid = validate_tenant_id(tenant_id)
        with self._lock:
            ledger = self._ledgers.get(tid)
            return tuple(ledger.calls) if ledger else ()

    def calls_for_session(self, tenant_id: str, session_id: str) -> tuple[MeteredCallRecord, ...]:
        tid = validate_tenant_id(tenant_id)
        sid = _require_short_str("session_id", session_id)
        with self._lock:
            ledger = self._ledgers.get(tid)
            if not ledger:
                return ()
            return tuple(c for c in ledger.calls if c.session_id == sid)

    def events_for_tenant(self, tenant_id: str) -> list[dict[str, Any]]:
        """Every event this meter recorded for the tenant; one a router recorded may still be owed, not yet sent."""
        tid = validate_tenant_id(tenant_id)
        with self._lock:
            ledger = self._ledgers.get(tid)
            return copy.deepcopy(ledger.events) if ledger else []
