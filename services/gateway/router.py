"""Metered tier-routing gateway wrapper (PLT-025).

Routes requests by logical tier (`frontier`, `mid`, `small`, `code`) without
exposing provider/model selection to tenants, reserves budgets on every layer
before dispatch and commits or releases them after (PLT-011, contract section 6),
measures latency, and records per-call and per-tenant token usage.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
import threading
import time
from typing import Any, Callable

from .budget_store import (
    STORE_FAILURES,
    Attribution,
    BudgetStore,
    CommitOutcome,
    Hold,
    HoldNotFound,
    OverrunAlert,
    RegionalBudgetStores,
    SingleBudgetStore,
    UnsettledCharge,
)
from .metering import (
    BudgetLayer,
    BudgetRefusedError,
    CallUsage,
    GatewayContext,
    GatewayMeter,
    GatewayMeteringError,
    MeteredCallRecord,
    _require_short_str,
)
from .pricing import compute_call_cost, require_non_negative_int


class ModelCallRefused(GatewayMeteringError):
    """A contract refusal other than `budget_refused` (contracts/model-call.md section 5)."""

    def __init__(self, message: str, *, code: str, reason: str, reservation_released: bool) -> None:
        super().__init__(message)
        self.code = code
        self.reason = reason
        self.reservation_released = reservation_released


class ProviderNotReached(Exception):
    """Raised by a transport only when the provider certainly received nothing (connection refused before the
    request was written, a 429 or overload answered before acceptance). Only this error releases the hold; any other
    transport error may follow a send and is charged at the hold (contract section 6.3)."""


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
        if budget_stores is not None:
            # A regional deployment fails closed on configuration: a TTL floor it can check, an alert sink, and
            # the platform and tenant layers required (a missing policy refuses, contract section 6.1).
            if hold_ttl_s is None or max_attempt_timeout_s is None:
                raise ValueError("a regional budget store needs hold_ttl_s and max_attempt_timeout_s (contract 6.3)")
            if alert_sink is None:
                raise ValueError("a regional budget store needs an alert_sink for overrun alerts")
            if not {"platform", "tenant"} <= meter.required_layers:
                raise ValueError("a regional budget store needs the platform and tenant layers required")
        if hold_ttl_s is not None:
            if hold_ttl_s <= 0:
                raise ValueError("hold_ttl_s must be positive")
            if max_attempt_timeout_s is not None and hold_ttl_s < 3 * max_attempt_timeout_s + ttl_margin_s:
                raise ValueError("hold_ttl_s must be at least 3 x the largest attempt timeout plus the margin")
        # Default: the meter's in-process store, no TTL (its holds die with the process). Not durable, not regional.
        self._stores = budget_stores or SingleBudgetStore(meter.budget_store)
        self._hold_ttl_s = hold_ttl_s
        self._alert_sink = alert_sink
        self._undelivered: list[OverrunAlert] = []  # alerts with no sink, or whose sink failed
        self._undelivered_lock = threading.Lock()

    def clear_store_failure(self, store: BudgetStore) -> tuple[UnsettledCharge, ...]:
        """Operator step after settling: clears the latch for every router and returns the unsettled charges."""
        return STORE_FAILURES.clear(store)

    def unsettled_charges(self, store: BudgetStore) -> tuple[UnsettledCharge, ...]:
        return STORE_FAILURES.unsettled(store)

    def undelivered_alerts(self) -> tuple[OverrunAlert, ...]:
        with self._undelivered_lock:
            return tuple(self._undelivered)

    def _deliver(self, alerts: tuple[OverrunAlert, ...]) -> None:
        # Never raises: a paid, metered reply is not turned into an error by the alert path, and no alert is lost.
        for alert in alerts:
            try:
                if self._alert_sink is None:
                    raise LookupError("no alert sink")
                self._alert_sink(alert)
            except Exception:
                with self._undelivered_lock:
                    self._undelivered.append(alert)

    def _settle(self, ctx: GatewayContext, store: BudgetStore, usage: CallUsage, call_id: str | None, *,
                cost: int, tokens: int, hold: Hold | None = None,
                layers: tuple[BudgetLayer, ...] = ()) -> tuple[CommitOutcome, MeteredCallRecord]:
        """Commit the cost once dispatch began, deliver its alerts, then meter it once (contract 6.3, section 8).

        A failed commit or a failed meter write latches the store for every router (`meter_unavailable`, content
        withheld) and records the unsettled charge for an operator.
        """
        attribution = Attribution(ctx.agent_id, ctx.grant_id)
        try:
            if hold is not None:
                try:
                    outcome = store.commit(hold.hold_id, tenant_id=ctx.tenant_id, cost_micro_usd=cost,
                                           tokens=tokens)
                except HoldNotFound:
                    # This router commits each of its holds once, so the hold was released at its TTL and then
                    # pruned: charge the late reply on the call's own layers (all overrun, alerted) instead of
                    # latching the store, which would refuse every tenant in the region over one slow reply.
                    outcome = store.charge_unreserved(ctx.tenant_id, layers, cost_micro_usd=cost, tokens=tokens,
                                                      attribution=attribution, late=True)
            else:
                outcome = store.charge_unreserved(ctx.tenant_id, layers, cost_micro_usd=cost, tokens=tokens,
                                                  attribution=attribution)
        except Exception as exc:
            STORE_FAILURES.latch(store, UnsettledCharge("commit", ctx.tenant_id, hold.hold_id if hold else None,
                                                        cost, tokens, call_id, ctx, usage))
            raise _meter_unavailable(ctx, False) from exc
        self._deliver(outcome.alerts)
        try:
            record = self._meter.record_call(ctx, usage, call_id=call_id, enforce_budget=False)
        except Exception as exc:
            STORE_FAILURES.latch(store, UnsettledCharge("meter", ctx.tenant_id, outcome.hold_id, cost, tokens,
                                                        call_id, ctx, usage))
            raise _meter_unavailable(ctx, False) from exc
        return outcome, record

    def _usage(self, request: ModelCallRequest, ctx: GatewayContext, model_id: str, tier: str, inp: int, out: int,
               cached: int, latency_ms: int) -> CallUsage:
        # A run-token context names the agent; the body value is a PLT-025 fallback for the event only when the
        # call has no run token at all, never a layer or attribution id.
        has_run_token = ctx.agent_id is not None or ctx.run_id is not None
        return CallUsage(
            model_id=model_id,
            tier=tier,
            purpose=request.purpose,
            input_tokens=inp,
            output_tokens=out,
            cached_tokens=cached,
            agent_id=ctx.agent_id if has_run_token else request.agent_id,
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
        # Every field the usage event needs is checked before anything is reserved or sent, so a call that was
        # dispatched can always be metered (contract section 1 rule 4). Charges after dispatch meter this template.
        try:
            if call_id:
                _require_short_str("call_id", call_id)
            planned = self._usage(request, ctx, route.model_id, route.tier, request.estimated_input_tokens,
                                  request.estimated_output_tokens, 0, 0)
        except ValueError as exc:
            raise ModelCallRefused("invalid request field", code="invalid_request", reason="schema",
                                   reservation_released=True) from exc
        rate = self._meter.price_book.resolve(route.model_id, route.tier)
        est_cost = compute_call_cost(
            rate,
            input_tokens=request.estimated_input_tokens,
            output_tokens=request.estimated_output_tokens,
            cached_tokens=0,
        )
        est_tokens = request.estimated_input_tokens + request.estimated_output_tokens
        store: BudgetStore | None = None
        hold: Hold | None = None
        layers: tuple[BudgetLayer, ...] | None = None
        if route.tier == "code" and est_cost.cost_micro_usd == 0 and est_tokens == 0:
            # Deterministic `code` calls with nothing to spend stay available when AI budgets are exhausted. If
            # one still reports usage, it is charged after the call so the caps see it.
            try:
                layers = self._meter.budget_layers(ctx)
                store = self._stores.store_for(ctx.tenant_id)
            except Exception:
                store, layers = None, None
        else:
            layers = self._meter.budget_layers(ctx)
            if layers and (request.estimated_input_tokens == 0 or request.estimated_output_tokens == 0):
                # A zero hold would let any number of concurrent calls past a cap (contract 6.1 and 6.6).
                raise ModelCallRefused("a budgeted call needs non-zero estimates", code="invalid_request",
                                       reason="schema", reservation_released=True)
            try:
                store = self._stores.store_for(ctx.tenant_id)
                if STORE_FAILURES.is_latched(store):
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
        except ProviderNotReached as exc:
            if hold is not None:
                try:
                    store.release(hold.hold_id, tenant_id=ctx.tenant_id)
                except Exception:
                    pass  # the TTL sweep still ends it
            raise ModelCallRefused("provider not reached", code="model_unavailable", reason="chain_exhausted",
                                   reservation_released=True) from exc
        except Exception as exc:
            # Only Exception: an interrupt or exit (KeyboardInterrupt, SystemExit) propagates untouched and its hold
            # stays open until `release` or the TTL sweep ends it (counted against the caps meanwhile).
            if hold is None:
                raise
            # The request may have reached the provider (a timeout or reset after send): charge the hold and
            # meter it once (contract section 6.3); no content.
            self._settle(ctx, store, dataclasses.replace(planned, latency_ms=_elapsed_ms(t0)), call_id,
                         cost=hold.cost_micro_usd, tokens=hold.tokens, hold=hold, layers=layers)
            raise ModelCallRefused("attempt failed after send", code="model_unavailable", reason="chain_exhausted",
                                   reservation_released=False) from exc
        latency_ms = _elapsed_ms(t0)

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
            # send (contract section 6.3), meter it once from the checked template, and return no content.
            self._settle(ctx, store, dataclasses.replace(planned, latency_ms=latency_ms), call_id,
                         cost=hold.cost_micro_usd, tokens=hold.tokens, hold=hold, layers=layers)
            raise ModelCallRefused("unusable provider response", code="model_unavailable", reason="chain_exhausted",
                                   reservation_released=False) from exc

        outcome = None
        if hold is not None:
            outcome, record = self._settle(ctx, store, usage, call_id, cost=actual.cost_micro_usd,
                                           tokens=actual.total_tokens, hold=hold, layers=layers)
        elif store is not None and layers is not None and (actual.cost_micro_usd or actual.total_tokens):
            _, record = self._settle(ctx, store, usage, call_id, cost=actual.cost_micro_usd,
                                     tokens=actual.total_tokens, layers=layers)
        else:
            try:
                record = self._meter.record_call(ctx, usage, call_id=call_id, enforce_budget=False)
            except Exception as exc:
                raise _meter_unavailable(ctx, False) from exc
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


def _elapsed_ms(t0: float) -> int:
    return max(0, int(round((time.monotonic() - t0) * 1000)))
