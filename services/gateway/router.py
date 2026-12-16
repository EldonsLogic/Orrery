"""Metered tier-routing gateway wrapper (PLT-025).

Routes requests by logical tier (`frontier`, `mid`, `small`, `code`) without
exposing provider/model selection to tenants, reserves budgets on every layer
before dispatch and commits or releases them after (PLT-011, contract section 6),
measures latency, and records per-call and per-tenant token usage.
"""
from __future__ import annotations

from dataclasses import dataclass
import threading
import time
from typing import Any, Callable

from .budget_store import (
    Attribution,
    BudgetStore,
    Hold,
    OverrunAlert,
    RegionalBudgetStores,
    SingleBudgetStore,
)
from .metering import (
    BudgetRefusedError,
    CallUsage,
    GatewayContext,
    GatewayMeter,
    GatewayMeteringError,
    MeteredCallRecord,
)
from .pricing import compute_call_cost, require_non_negative_int


class ModelCallRefused(GatewayMeteringError):
    """A contract refusal other than `budget_refused` (contracts/model-call.md section 5)."""

    def __init__(self, message: str, *, code: str, reason: str, reservation_released: bool) -> None:
        super().__init__(message)
        self.code = code
        self.reason = reason
        self.reservation_released = reservation_released


def _meter_unavailable(ctx: GatewayContext, released: bool) -> BudgetRefusedError:
    return BudgetRefusedError("budget store unavailable", reason="meter_unavailable", scope="store",
                              tenant_id=ctx.tenant_id, reservation_released=released)


@dataclass(frozen=True)
class ModelRoute:
    """Internal mapping from platform tier to a configured provider/model target."""

    tier: str
    model_id: str
    provider: str = "unconfigured"


@dataclass(frozen=True)
class ModelCallRequest:
    """Internal gateway call envelope routed by tier and purpose."""

    tier: str
    purpose: str
    payload: Any
    agent_id: str | None = None
    prompt_version: str | None = None
    tool: str | None = None
    audit_id: str | None = None
    estimated_input_tokens: int = 0
    estimated_output_tokens: int = 0

    def __post_init__(self) -> None:
        require_non_negative_int("estimated_input_tokens", self.estimated_input_tokens)
        require_non_negative_int("estimated_output_tokens", self.estimated_output_tokens)


@dataclass(frozen=True)
class ProviderResponse:
    """Normalized provider response returned by a pluggable transport callable."""

    output: Any
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0
    model_id: str | None = None


@dataclass(frozen=True)
class ModelCallResult:
    """Gateway response paired with its immutable metering record."""

    output: Any
    tier: str
    model_id: str
    metering: MeteredCallRecord


class MeteredGatewayRouter:
    """Thin metered gateway dispatcher enforcing tier routing and budgets."""

    def __init__(
        self,
        *,
        meter: GatewayMeter,
        routes: dict[str, ModelRoute],
        transport: Callable[[ModelRoute, ModelCallRequest, GatewayContext], ProviderResponse],
        budget_stores: RegionalBudgetStores | None = None,
        hold_ttl_s: float | None = None,
        max_attempt_timeout_s: float | None = None,
        ttl_margin_s: float = 0.0,
        alert_sink: Callable[[OverrunAlert], Any] | None = None,
    ) -> None:
        self._meter = meter
        self._routes = dict(routes)
        self._transport = transport
        if budget_stores is not None and hold_ttl_s is None:
            raise ValueError("a regional budget store needs hold_ttl_s (contract section 6.3)")
        if hold_ttl_s is not None:
            if hold_ttl_s <= 0:
                raise ValueError("hold_ttl_s must be positive")
            if max_attempt_timeout_s is not None and hold_ttl_s < 3 * max_attempt_timeout_s + ttl_margin_s:
                raise ValueError("hold_ttl_s must be at least 3 x the largest attempt timeout plus the margin")
        # Default: the meter's in-process store, no TTL (its holds die with the process). Not durable, not regional.
        self._stores = budget_stores or SingleBudgetStore(meter.budget_store)
        self._hold_ttl_s = hold_ttl_s
        self._alert_sink = alert_sink
        self._failed_stores: set[int] = set()  # stores whose commit failed: refuse until an operator clears
        self._failed_lock = threading.Lock()

    def clear_store_failure(self, store: BudgetStore) -> None:
        with self._failed_lock:
            self._failed_stores.discard(id(store))

    def _commit(self, ctx: GatewayContext, store: BudgetStore, hold: Hold, cost: int, tokens: int):
        try:
            return store.commit(hold.hold_id, cost_micro_usd=cost, tokens=tokens)
        except Exception as exc:
            # Fail closed: withhold the content, emit no usage event, refuse later calls on this store.
            with self._failed_lock:
                self._failed_stores.add(id(store))
            raise _meter_unavailable(ctx, False) from exc

    def _usage(self, request: ModelCallRequest, ctx: GatewayContext, model_id: str, tier: str, inp: int, out: int,
               cached: int, latency_ms: int) -> CallUsage:
        return CallUsage(
            model_id=model_id,
            tier=tier,
            purpose=request.purpose,
            input_tokens=inp,
            output_tokens=out,
            cached_tokens=cached,
            # Prefer the run-token agent; the body value is a PLT-025 fallback for the event only, never a layer id.
            agent_id=ctx.agent_id if ctx.agent_id is not None else request.agent_id,
            prompt_version=request.prompt_version,
            tool=request.tool,
            audit_id=request.audit_id,
            latency_ms=latency_ms,
        )

    def route_for(self, tier: str) -> ModelRoute:
        if tier not in self._routes:
            raise KeyError(f"No route configured for tier {tier!r}")
        return self._routes[tier]

    def execute(
        self,
        ctx: GatewayContext,
        request: ModelCallRequest,
        *,
        call_id: str | None = None,
    ) -> ModelCallResult:
        route = self.route_for(request.tier)
        rate = self._meter.price_book.resolve(route.model_id, route.tier)
        est_cost = compute_call_cost(
            rate,
            input_tokens=request.estimated_input_tokens,
            output_tokens=request.estimated_output_tokens,
            cached_tokens=0,
        )
        est_tokens = request.estimated_input_tokens + request.estimated_output_tokens
        store, hold = None, None
        # Deterministic `code` calls with nothing to spend stay available when AI budgets are exhausted.
        if not (route.tier == "code" and est_cost.cost_micro_usd == 0 and est_tokens == 0):
            layers = self._meter.budget_layers(ctx)
            try:
                store = self._stores.store_for(ctx.tenant_id)
                with self._failed_lock:
                    latched = id(store) in self._failed_stores
                if latched:
                    raise _meter_unavailable(ctx, True)
                # Attribution ids come from the verified context only, never from the request body.
                hold = store.reserve(ctx.tenant_id, layers, cost_micro_usd=est_cost.cost_micro_usd,
                                     tokens=est_tokens, attribution=Attribution(ctx.agent_id, ctx.grant_id),
                                     ttl_s=self._hold_ttl_s)
            except BudgetRefusedError:
                raise
            except Exception as exc:
                raise _meter_unavailable(ctx, True) from exc

        t0 = time.monotonic()
        try:
            resp = self._transport(route, request, ctx)
        except BaseException:
            # Slice 1 treats a transport error as "provider received nothing": release the hold. The TTL
            # sweep still ends it if this release fails. Charging a timeout after send is the PLT-009 chain.
            if hold is not None:
                try:
                    store.release(hold.hold_id)
                except Exception:
                    pass
            raise
        latency_ms = max(0, int(round((time.monotonic() - t0) * 1000)))

        outcome = None
        try:
            actual_model = resp.model_id or route.model_id
            usage = self._usage(request, ctx, actual_model, route.tier, resp.input_tokens, resp.output_tokens,
                                resp.cached_tokens, latency_ms)
            actual = compute_call_cost(self._meter.price_book.resolve(actual_model, route.tier),
                                       input_tokens=resp.input_tokens, output_tokens=resp.output_tokens,
                                       cached_tokens=resp.cached_tokens)
        except Exception as exc:
            if hold is None:
                raise
            # Dispatch began, so the cost is committed whatever happens: charge the hold, as for a timeout after
            # send (contract section 6.3), meter it once, and return no content.
            self._commit(ctx, store, hold, hold.cost_micro_usd, hold.tokens)
            self._meter.record_call(ctx, self._usage(request, ctx, route.model_id, route.tier,
                                                     request.estimated_input_tokens,
                                                     request.estimated_output_tokens, 0, latency_ms),
                                    call_id=call_id, enforce_budget=False)
            raise ModelCallRefused("unusable provider response", code="model_unavailable", reason="chain_exhausted",
                                   reservation_released=False) from exc
        if hold is not None:
            outcome = self._commit(ctx, store, hold, actual.cost_micro_usd, actual.total_tokens)
        # The actual spend is committed; the in-process meter records it and emits `meter.ai_usage` once.
        record = self._meter.record_call(ctx, usage, call_id=call_id, enforce_budget=False)
        if outcome is not None and self._alert_sink is not None:
            for alert in outcome.alerts:
                self._alert_sink(alert)
        if outcome is not None and outcome.late:
            # The hold was released at its TTL while the call ran: the attempt counts as timed out, the cost
            # is committed as an overrun, and the late content is discarded (contract section 6.3).
            raise ModelCallRefused("late reply after hold release", code="model_unavailable",
                                   reason="chain_exhausted", reservation_released=False)
        return ModelCallResult(
            output=resp.output,
            tier=route.tier,
            model_id=actual_model,
            metering=record,
        )
