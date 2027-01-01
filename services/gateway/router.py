"""Metered tier-routing gateway wrapper (PLT-025).

Routes requests by logical tier (`frontier`, `mid`, `small`, `code`) without
exposing provider/model selection to tenants, reserves budgets on every layer
before dispatch and commits or releases them after (PLT-011, contract section 6),
measures latency, and records per-call and per-tenant token usage.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
import json
import logging
import threading
import time
from typing import Any, Callable, Mapping, Sequence

from .budget_store import (
    Attribution,
    BudgetStore,
    CommitOutcome,
    Hold,
    HoldNotFound,
    Spend,
    OverrunAlert,
    RegionalBudgetStores,
    SingleBudgetStore,
    UnsettledCharge,
    new_op_id,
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


class TransportFailure(Exception):
    """A transport failure that allows a fallback (contract section 7, ADR-0053 decision 3): a timeout, a connection
    error, a provider 5xx, 429 or overload. `TimeoutError` and `ConnectionError` count as well. Any other exception
    from a transport (a provider refusal, a filter block, a schema failure, a bug) never falls back: the attempt is
    charged once and the call ends `model_unavailable`/`chain_exhausted`, released `false`, never re-sent.

    Adapter mapping rule (PLT-009 transports): the router recognises only this class, its subclass
    `ProviderNotReached`, and the built-in `TimeoutError` and `ConnectionError`. An adapter must catch its HTTP
    library's own exception classes and its provider's status codes and raise one of these `from` the original:
    nothing written yet (for example `ConnectionRefusedError` on connect, or a 429 or overload answered before the
    request was accepted) raises `ProviderNotReached`, which releases the hold; a timeout or connection loss after
    the request may have been sent (for example an HTTP client's read timeout), a 5xx, or a 429 or overload after
    acceptance raises `TransportFailure`, which is charged at the hold. Anything else (a 4xx refusal, a filter
    block, a reply that fails the schema) must not be raised as either class.

    An unmapped exception that subclasses the built-in `ConnectionError` or `TimeoutError` (a raw
    `ConnectionRefusedError` included) still falls back, but is charged at the hold and never released: so a refused
    connect must be mapped to `ProviderNotReached`. Any other unmapped class ends the call without fallback (fails
    closed, costs availability only). httpx 0.29.0 (checked locally 2026-12-18): `httpx.ReadTimeout` and
    `httpx.ConnectError` derive from `httpx.TransportError`, not from the built-ins, so an httpx adapter must map
    them."""


class ProviderNotReached(TransportFailure):
    """Raised by a transport only when the provider certainly received nothing (connection refused before the
    request was written, a 429 or overload answered before acceptance). Only this error releases the hold; any other
    transport error may follow a send and is charged at the hold (contract section 6.3)."""


_FALLBACK_ERRORS = (TransportFailure, TimeoutError, ConnectionError)
_log = logging.getLogger(__name__)


MAX_REQUEST_BYTES = 1024 * 1024  # contract section 2: 1 MiB on the canonical unescaped UTF-8 form
# Contract section 2: "nesting too deep to serialize" is `schema`. Counted in JSON containers (a dict, list or
# tuple): a bare list is depth 1. Explicit, so the refusal never depends on the interpreter's recursion limit.
MAX_NESTING_DEPTH = 100
MAX_OUTPUT_TOKENS = 32000
MAX_ATTEMPTS = 3  # contract section 7
_TIER_RANK = {"small": 0, "mid": 1, "frontier": 2}
# After a call delivered its own usage event, up to 3 of the tenant's owed usage events, then up to 3 owed items of any
# kind, are sent, each pass stopping at its first failure; no new item is taken after this long in all, so a call waits
# at most this plus one send. A call whose own event failed sends no backlog (the path is out).
_CALL_DELIVERY_S = 0.5
_CALL_BACKLOG = 3
_CALLER_IDS = ("tenant_id", "actor_kind", "actor_id", "token_id", "session_id", "on_behalf_of", "agent_id", "run_id",
               "thread_id")
_CALLER_KEYS = frozenset(_CALLER_IDS + ("correlation_id", "role_ids"))


def _invalid(reason: str) -> ModelCallRefused:
    # A refusal carries no caller text (contract section 5).
    return ModelCallRefused("invalid request", code="invalid_request", reason=reason, reservation_released=True)


def _check_caller(request: "ModelCallRequest", ctx: GatewayContext, required: bool) -> None:
    """The body is only compared with the verified principal (contract section 1 rule 2): any difference, or an id
    on one side only, is `caller_mismatch`. `correlation_id` is the one field taken from the body, so not compared."""
    run_token = ctx.agent_id is not None or ctx.run_id is not None
    if run_token and request.agent_id is not None and request.agent_id != ctx.agent_id:
        raise _invalid("caller_mismatch")
    caller = request.caller
    if caller is None:
        if required:
            raise _invalid("schema")  # the contract requires `caller` (section 2)
        # FAIL-OPEN on a default router: PLT-025 and Operate callers send no body caller, so the context is the
        # only identity and nothing is compared (nor is a user context without `token_id` noticed).
        return
    if not isinstance(caller, Mapping) or not set(caller) <= _CALLER_KEYS:
        raise _invalid("schema")
    roles = caller.get("role_ids", ())
    if (any(caller.get(k) is not None and not isinstance(caller.get(k), str) for k in _CALLER_IDS + ("correlation_id",))
            or not isinstance(roles, (list, tuple)) or not all(isinstance(r, str) for r in roles)):
        raise _invalid("schema")
    if ((caller.get("actor_kind") == "user") != (caller.get("token_id") is not None)  # Q-672(a)
            or any(caller.get(k) != getattr(ctx, k) for k in _CALLER_IDS)
            or sorted(roles) != sorted(ctx.role_ids)
            or (request.agent_id is not None and request.agent_id != caller.get("agent_id"))):
        raise _invalid("caller_mismatch")


def _input_bound(payload: Any, per_item: int, strict: bool = True) -> int:
    """UTF-8 bytes of the canonical payload plus a framing allowance per block and per tool (contract section 6.1).
    No token is shorter than one byte for a byte-level tokenizer (UNVERIFIED per provider, checked at admission).

    What it covers: the request `payload` only. Not yet counted (left until the gateway assembles the prompt
    itself): platform and tenant blocks resolved from `prompt_version`, content resolved by reference, data
    wrappers and delimiters, and tool specs resolved from the release manifest. Framing is counted per item of a
    top-level `blocks` or `tools` list only; any other shape gets one allowance. `strict=False` (a default router
    with no framing allowance, validation only) writes values JSON cannot hold with `str`, as the Operate port's own
    estimate does, so only the 1 MiB limit, lone surrogates, nesting deeper than `MAX_NESTING_DEPTH` (a cycle
    included) and a value whose `str` raises refuse there.
    """
    body = dataclasses.asdict(payload) if dataclasses.is_dataclass(payload) and not isinstance(payload, type) \
        else payload
    if isinstance(body, (bytes, str)) and len(body) > MAX_REQUEST_BYTES:
        raise ValueError("request too large")  # a str has at least one UTF-8 byte per character
    if isinstance(body, bytes):
        size = len(body)
    elif isinstance(body, str):
        size = len(body.encode("utf-8"))  # strict: a lone surrogate raises
    else:
        _check_shape(body)
        # Encoded piece by piece, so an oversized body stops at the limit instead of being built whole first.
        encoder = json.JSONEncoder(sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
                                   default=None if strict else str)
        size = 0
        for chunk in encoder.iterencode(body):
            size += len(chunk.encode("utf-8"))
            if size > MAX_REQUEST_BYTES:
                break
    if size > MAX_REQUEST_BYTES:
        raise ValueError("request too large")
    items = 1
    if isinstance(body, Mapping):
        items = max(1, sum(len(body[k]) for k in ("blocks", "tools") if isinstance(body.get(k), (list, tuple))))
    return size + items * per_item


def _check_shape(body: Any) -> None:
    """Refuses a body nested deeper than `MAX_NESTING_DEPTH` (a cycle included) before it is encoded. The walk is
    iterative and descends only where the JSON encoder does (dict, list, tuple). It stops once it has seen more
    values than `MAX_REQUEST_BYTES`: each JSON value is at least one byte, so that body is too large anyway."""
    stack = [(body, 1)]
    seen = 0
    while stack:
        value, depth = stack.pop()
        seen += 1
        if seen > MAX_REQUEST_BYTES:
            raise ValueError("request too large")
        if isinstance(value, dict):
            children = value.values()
        elif isinstance(value, (list, tuple)):
            children = value
        else:
            continue
        if depth > MAX_NESTING_DEPTH:
            raise ValueError("request nested too deep")
        if seen + len(stack) + len(children) > MAX_REQUEST_BYTES:  # bounds the walk's own memory too
            raise ValueError("request too large")
        stack.extend((child, depth + 1) for child in children)


def _is_count(value: object, low: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= MAX_OUTPUT_TOKENS


def _output_limits(request: "ModelCallRequest") -> tuple[int, int]:
    """(highest, lowest) output limit (contract section 2). With no `max_output_tokens` the caller's output estimate
    is a fixed limit (PLT-025 callers)."""
    mx, mn = request.max_output_tokens, request.min_output_tokens
    if mx is None:
        if mn is not None:
            raise _invalid("schema")
        return request.estimated_output_tokens, request.estimated_output_tokens
    if not _is_count(mx, 1) or (mn is not None and not (isinstance(mn, int) and not isinstance(mn, bool) and mn >= 1)):
        raise _invalid("schema")
    if mn is not None and mn > mx:
        raise _invalid("limit")
    return mx, mx if mn is None else mn


def _affordable(room: Spend | None, in_bound: int, low: int, high: int, cost_of: Callable[[int], int]) -> int:
    """Largest output limit in [low, high] that fits the headroom; `low` when none does (the reservation then
    refuses with the store's own figures). Searched, not solved, because of cost rounding."""
    def fits(out: int) -> bool:
        return ((room.cost_micro_usd < 0 or cost_of(out) <= room.cost_micro_usd)
                and (room.tokens < 0 or in_bound + out <= room.tokens))

    if room is None or fits(high):
        return high
    if not fits(low):
        return low
    while high - low > 1:
        mid = (low + high) // 2
        low, high = (mid, high) if fits(mid) else (low, mid)
    return low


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
    # Model-call contract fields (sections 1 and 2); absent for PLT-025 callers.
    caller: Mapping[str, Any] | None = None
    max_output_tokens: int | None = None
    min_output_tokens: int | None = None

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
    attempts: int = 1
    fallback_used: bool = False


class MeteredGatewayRouter:
    """Thin metered gateway dispatcher enforcing tier routing and budgets."""

    def __init__(
        self,
        *,
        meter: GatewayMeter,
        routes: Mapping[str, ModelRoute | Sequence[ModelRoute]],
        transport: Callable[[ModelRoute, ModelCallRequest, GatewayContext], ProviderResponse],
        budget_stores: RegionalBudgetStores | None = None,
        hold_ttl_s: float | None = None,
        max_attempt_timeout_s: float | None = None,
        ttl_margin_s: float = 0.0,
        alert_sink: Callable[[OverrunAlert], Any] | None = None,
        input_framing_tokens: int | None = None,
    ) -> None:
        self._meter = meter
        # Each tier has an ordered fallback chain; an entry is never a weaker tier (contract section 7, ALP-034).
        self._routes: dict[str, tuple[ModelRoute, ...]] = {}
        for tier, chain in routes.items():
            entries = (chain,) if isinstance(chain, ModelRoute) else tuple(chain)
            if not entries or any(not isinstance(e, ModelRoute) or (
                    e.tier != "code" if tier == "code" else _TIER_RANK.get(e.tier, -1) < _TIER_RANK.get(tier, 99))
                    for e in entries):
                raise ValueError(f"route chain for tier {tier!r} is empty or has a weaker entry")
            if len(entries) > MAX_ATTEMPTS:
                raise ValueError(f"route chain for tier {tier!r} is longer than {MAX_ATTEMPTS} attempts")
            for entry in entries:  # an unpriced entry fails at start, not per call (each call prices again)
                try:
                    meter.price_book.resolve(entry.model_id, entry.tier)
                except (KeyError, ValueError) as exc:
                    raise ValueError(f"route chain for tier {tier!r} has an unpriced entry") from exc
            self._routes[tier] = entries
        self._transport = transport
        if input_framing_tokens is not None and (not isinstance(input_framing_tokens, int)
                                                 or isinstance(input_framing_tokens, bool) or input_framing_tokens < 0):
            raise ValueError("input_framing_tokens must be a non-negative int")
        if budget_stores is not None:
            # A regional deployment fails closed on configuration: a TTL floor it can check, an alert sink, and
            # the platform and tenant layers required (a missing policy refuses, contract section 6.1).
            if hold_ttl_s is None or max_attempt_timeout_s is None:
                raise ValueError("a regional budget store needs hold_ttl_s and max_attempt_timeout_s (contract 6.3)")
            if alert_sink is None:
                raise ValueError("a regional budget store needs an alert_sink for overrun alerts")
            if not meter.has_event_sink:  # it would acknowledge a stored usage event that nobody sent
                raise ValueError("a regional budget store needs a meter with an event sink")
            if not {"platform", "tenant"} <= meter.required_layers:
                raise ValueError("a regional budget store needs the platform and tenant layers required")
            if input_framing_tokens is None:  # set per entry at admission; no value is chosen here
                raise ValueError("a regional budget store needs input_framing_tokens (contract 6.1)")
        if hold_ttl_s is not None:
            if hold_ttl_s <= 0:
                raise ValueError("hold_ttl_s must be positive")
            if max_attempt_timeout_s is not None and hold_ttl_s < 3 * max_attempt_timeout_s + ttl_margin_s:
                raise ValueError("hold_ttl_s must be at least 3 x the largest attempt timeout plus the margin")
        # Default: the meter's in-process store, no TTL (its holds die with the process). Not durable, not regional.
        self._stores = budget_stores or SingleBudgetStore(meter.budget_store)
        self._hold_ttl_s = hold_ttl_s
        # The byte bound applies once a framing allowance is configured, always on a regional router. A default
        # router without one keeps the PLT-025 caller estimate (the Operate port and its tests, Eldon's lane).
        self._framing = input_framing_tokens
        # A regional router requires the body `caller` (contract section 2); a default router does not (fail-open).
        self._caller_required = budget_stores is not None
        self._alert_sink = alert_sink
        # Alerts with no sink, or whose sink failed, by (hold id, kind): one entry each, dropped once a sink takes it.
        self._undelivered: dict[tuple[str, str], OverrunAlert] = {}
        self._undelivered_lock = threading.Lock()

    @property
    def budget_stores(self) -> RegionalBudgetStores | SingleBudgetStore:
        """The store selector this router uses (the budget housekeeper runs one schedule per store)."""
        return self._stores

    @staticmethod
    def unsettled_charges(store: BudgetStore, tenant_id: str) -> tuple[UnsettledCharge, ...]:
        """Settles what it can of the tenant's unsettled charges and returns what is still due (README)."""
        return store.settle_unsettled(tenant_id)

    @staticmethod
    def event_written(store: BudgetStore, tenant_id: str, charge: UnsettledCharge, event_id: str) -> bool:
        """Operator step for a charge whose usage event could not be built (an event that was built is owed in the
        store and sent by itself, `deliver_owed`): after the operator built and sent one by hand, this lifts that part
        of the tenant's latch and keeps the time and `event_id` with the charge. A charge still due keeps it."""
        return store.mark_event_written(tenant_id, charge.charge_id, event_id)

    def undelivered_alerts(self) -> tuple[OverrunAlert, ...]:
        with self._undelivered_lock:
            return tuple(self._undelivered.values())

    def _send_alert(self, alert: OverrunAlert) -> bool:
        """Never raises. True only when a sink took the alert; otherwise it is kept once in `undelivered_alerts` and
        stays owed in the store, so a router that has a sink sends it."""
        key = (alert.hold_id, alert.kind)
        try:
            if self._alert_sink is not None:
                self._alert_sink(alert)
                with self._undelivered_lock:
                    self._undelivered.pop(key, None)
                return True
        except Exception:
            pass
        with self._undelivered_lock:
            self._undelivered[key] = alert
        return False

    def deliver_owed(self, store: BudgetStore, tenant_id: str | None = None, *, limit: int = 100,
                     events_only: bool = False, stop_at_failure: bool = False,
                     deadline_s: float | None = None) -> int:
        """Send what the store owes (README, "Owed events and alerts"), one item at a time: claims an item of one
        tenant, or of any tenant of the store with None (the budget housekeeper, slice D), sends it and acknowledges it,
        up to `limit` items and, with `deadline_s`, no new item after that many seconds (a send that hangs is bounded
        only by the sink's own timeout). A router with no alert sink claims usage events only. A usage event that fails is freed
        at the end (`release_owed`), so the next call may try it at once; an alert that fails keeps its lease. At
        least once: a process killed between the sink and the acknowledgement, or slower than its lease, leaves the
        item to be sent again, with the same event id, or the same hold id and kind for an alert. Raises only when the
        store cannot be asked."""
        claim, acked, failed, alerts_failed = new_op_id(), 0, [], 0
        events_only = events_only or self._alert_sink is None
        end = None if deadline_s is None else time.monotonic() + deadline_s
        try:
            for _ in range(limit):
                if end is not None and time.monotonic() >= end:
                    break
                items = store.claim_owed(tenant_id, claim=claim, limit=1, events_only=events_only)
                if not items:
                    break
                item = items[0]
                if item.kind == "event":
                    try:
                        if item.event is None:  # a row the store could not read whole (logged there): never sent
                            raise LookupError("owed event not whole")
                        self._meter.send_event(item.event)
                        ok = True
                    except Exception:
                        ok = False
                        failed.append(item)
                else:
                    ok = item.alert is not None and self._send_alert(item.alert)
                    alerts_failed += not ok
                if ok:
                    try:
                        acked += store.ack_owed(item.tenant_id, claim, (item.key,))
                    except Exception:
                        _log.warning("owed item not acknowledged: tenant=%s claim=%s", item.tenant_id, claim)
                elif stop_at_failure:
                    break
        finally:
            for item in failed:
                try:
                    store.release_owed(item.tenant_id, claim, (item.key,))
                except Exception:
                    _log.warning("owed item not freed: tenant=%s claim=%s", item.tenant_id, claim)
            if failed or alerts_failed:  # one line per run, ids and numbers only
                _log.warning("owed items not delivered: tenant=%s sent=%d events_failed=%d alerts_failed=%d",
                             tenant_id or "*", acked, len(failed), alerts_failed)
        return acked

    def _deliver_for_call(self, store: BudgetStore, tenant_id: str) -> None:
        # On a customer's call: briefly, stopping at the first failure. Usage events first, so alerts that keep failing
        # never hold them back, then the rest. Never raises.
        try:
            end = time.monotonic() + _CALL_DELIVERY_S
            self.deliver_owed(store, tenant_id, limit=_CALL_BACKLOG, events_only=True, stop_at_failure=True,
                              deadline_s=_CALL_DELIVERY_S)
            # Always, within what is left of the time: an event the sink keeps rejecting never holds back alerts.
            self.deliver_owed(store, tenant_id, limit=_CALL_BACKLOG, stop_at_failure=True,
                              deadline_s=max(0.0, end - time.monotonic()))
        except Exception:
            _log.warning("owed items not delivered: tenant=%s", tenant_id)

    def _acknowledge(self, store: BudgetStore, ctx: GatewayContext, claim: str, keys: list[tuple[str, str]],
                     backlog: bool) -> None:
        # Never raises: what is not acknowledged here is sent again when the claim ends (at least once).
        try:
            if keys:
                store.ack_owed(ctx.tenant_id, claim, tuple(keys))
        except Exception:
            _log.warning("owed events or alerts not acknowledged: tenant=%s claim=%s", ctx.tenant_id, claim)
        if backlog:  # what other calls of this tenant left owed is sent by this one
            self._deliver_for_call(store, ctx.tenant_id)

    def _settle(self, ctx: GatewayContext, store: BudgetStore, usage: CallUsage, call_id: str | None, *,
                cost: int, tokens: int, hold: Hold | None = None,
                layers: tuple[BudgetLayer, ...] = ()) -> tuple[CommitOutcome, MeteredCallRecord]:
        """Commit the cost once dispatch began, deliver its alerts, then meter it once (contract 6.3, section 8).

        Three cases refuse the call (`meter_unavailable`, content withheld), each written down in the store as an
        `UnsettledCharge` with the original operation id. A failed commit latches the tenant in every process until
        its replay lands (`stage == "commit"`); its usage event is written at once, the cost is real either way. A
        usage event that could not be built, when the meter's own record then fails too, latches the tenant until a
        person writes the event (`stage == "meter"`). A meter record that fails after the commit, with the event
        built, latches nobody: cost and event are already stored in one commit, so the cost counts and the event
        stays owed and is sent later; the tenant's next calls run and are charged up to its caps (fix round 2 of
        #988). If the store cannot take that record, this process refuses the tenant until it is written.

        The commit keeps its usage event and alerts owed in the store in the same step, held by this call's operation
        id, and this call acknowledges what it delivered; a process killed in between leaves them owed, and any
        process sends them once the claim ends (`deliver_owed`). When the event sink fails, the event is stored with
        its cost, so the answer is returned and the event stays owed, freed at once for a later call or `deliver_owed`
        (fix round 1 of #988, Eldon: option A); this call then sends no backlog. A commit that landed but lost its
        answer: the event is written at once and its owed copy acknowledged.
        """
        attribution = Attribution(ctx.agent_id, ctx.grant_id)
        if hold is not None:  # every event of a charge that had a hold names the original hold (contract 4 0.13.0)
            usage = dataclasses.replace(usage, hold_id=hold.hold_id)
        op_id = new_op_id()
        event_id, occurred_at = self._meter.event_ids()  # fixed first: an owed event is kept and sent unchanged
        charge = UnsettledCharge(op_id, ctx.tenant_id, hold and hold.hold_id, cost, tokens,
                                 Spend(hold.cost_micro_usd, hold.tokens) if hold else Spend(), () if hold else layers,
                                 attribution, False, call_id, ctx=ctx, usage=usage)

        def meter(emit: bool = True) -> MeteredCallRecord:
            return self._meter.record_call(ctx, usage, call_id=call_id, event_id=event_id, occurred_at=occurred_at,
                                           enforce_budget=False, charge_store=False, emit_event=emit)

        try:
            event = self._meter.usage_event(ctx, usage, event_id=event_id, occurred_at=occurred_at)
        except Exception:  # never stops the charge (the usage was checked before dispatch, so not expected)
            event = None

        def owed(**flags: bool) -> UnsettledCharge:
            # A charge's event is kept only while it is owed (ADR-0138 decision 4); the store then owes it (0004).
            return dataclasses.replace(charge, event=event if flags["event_due"] else None, **flags)
        try:
            if hold is not None:
                try:
                    outcome = store.commit(hold.hold_id, tenant_id=ctx.tenant_id, cost_micro_usd=cost,
                                           tokens=tokens, op_id=op_id, event=event, owed_by=op_id)
                except HoldNotFound:
                    # This router marks every hold sent and commits it once, so the hold ended at its TTL, was
                    # charged its estimate (Q-923) and then pruned. Charge only what the cost exceeds the estimate
                    # by (late, overrun, alerted), never the whole cost again; latching instead would refuse every
                    # tenant in the region over one slow reply. A cost below the estimate cannot be given back.
                    charge = dataclasses.replace(  # a new operation: only the excess, without a hold
                        charge, charge_id=new_op_id(), hold_id=None, cost_micro_usd=max(0, cost - hold.cost_micro_usd),
                        tokens=max(0, tokens - hold.tokens), estimate=Spend(), layers=layers, late=True)
                    outcome = store.charge_unreserved(
                        ctx.tenant_id, layers, cost_micro_usd=charge.cost_micro_usd, tokens=charge.tokens,
                        attribution=attribution, late=True, op_id=charge.charge_id, event=event, owed_by=op_id)
            else:
                outcome = store.charge_unreserved(ctx.tenant_id, layers, cost_micro_usd=cost, tokens=tokens,
                                                  attribution=attribution, op_id=op_id, event=event, owed_by=op_id)
        except Exception as exc:
            try:
                meter()
                written = True
            except Exception:
                written = False
            store.record_unsettled(owed(event_due=not written))
            if written and event is not None:  # a commit that landed but lost its answer owes the event just written
                self._acknowledge(store, ctx, op_id, [(charge.hold_id or charge.charge_id, "event")], False)
            raise _meter_unavailable(ctx, False) from exc
        sent = [(outcome.hold_id, a.kind) for a in outcome.alerts if self._send_alert(a)]
        # The commit stored the event with its cost: it is sent here, outside the meter's lock, so a slow sink never
        # holds up other tenants. Without an event (not built) or without a sink, the meter writes as before.
        stored = event is not None and self._meter.has_event_sink
        try:
            record = meter(emit=not stored)
        except Exception as exc:
            # Refused and written down: a usage event that could not be built latches the tenant (a person decides);
            # one that was built is already stored with the cost, stays owed and is sent later, and latches nobody
            # (migration 0004, fix round 2 of #988).
            store.record_unsettled(owed(charge_due=False, event_due=True))
            self._acknowledge(store, ctx, op_id, sent, False)
            raise _meter_unavailable(ctx, False) from exc
        if stored:
            try:
                self._meter.send_event(event)
            except Exception:
                # Stored with its cost, so the customer gets the answer; the event stays owed and is sent later.
                _log.warning("usage event owed, not sent: tenant=%s owed_id=%s", ctx.tenant_id, outcome.hold_id)
                self._acknowledge(store, ctx, op_id, sent, False)
                try:
                    store.release_owed(ctx.tenant_id, op_id, ((outcome.hold_id, "event"),))
                except Exception:  # its lease ends by itself
                    _log.warning("owed item not freed: tenant=%s claim=%s", ctx.tenant_id, op_id)
                return outcome, record
        self._acknowledge(store, ctx, op_id, sent + [(outcome.hold_id, "event")] * (event is not None),
                          outcome.owed_backlog)
        return outcome, record

    @staticmethod
    def _release(store: BudgetStore, hold: Hold, ctx: GatewayContext) -> bool:
        """True only when the store confirms the hold ended free."""
        try:
            return store.release(hold.hold_id, tenant_id=ctx.tenant_id)
        except Exception:
            # Fails closed (a marked hold is charged its estimate after its TTL, an unmarked one ends free; a default
            # router has no TTL, so it stays until an operator releases it). The PostgreSQL store writes such a release
            # down and retries it with the same operation id; once written down, its hold is never charged by the sweep
            # and ends free when the release lands (slice C2, README). Logged with ids only, no caller text.
            _log.warning("budget hold release failed: tenant=%s hold=%s", ctx.tenant_id, hold.hold_id)
            return False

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
        return self._chain_for(tier)[0]

    def _chain_for(self, tier: str) -> tuple[ModelRoute, ...]:
        if tier not in self._routes:
            raise KeyError(f"No route configured for tier {tier!r}")
        return self._routes[tier]

    def _reserve(self, ctx: GatewayContext, route: ModelRoute, rate: Any, in_bound: int, out_high: int,
                 out_low: int) -> tuple[Hold | None, BudgetStore | None, tuple[BudgetLayer, ...] | None, int]:
        """Reserve one attempt at its entry's price (contract 6.1, 6.2, 6.5): (hold, store, layers, output limit)."""
        def cost_of(out: int) -> int:
            return compute_call_cost(rate, input_tokens=in_bound, output_tokens=out, cached_tokens=0).cost_micro_usd

        if route.tier == "code" and cost_of(out_high) == 0 and in_bound + out_high == 0:
            # Deterministic `code` calls with nothing to spend stay available when AI budgets are exhausted. If
            # one still reports usage, it is charged after the call so the caps see it.
            try:
                return None, self._stores.store_for(ctx.tenant_id), self._meter.budget_layers(ctx), out_high
            except Exception:
                return None, None, None, out_high
        layers = self._meter.budget_layers(ctx)
        if layers and (in_bound == 0 or out_high == 0):
            # A zero hold would let any number of concurrent calls past a cap (contract 6.1 and 6.6).
            raise _invalid("schema")
        try:
            store = self._stores.store_for(ctx.tenant_id)  # a latched tenant is refused by `store.reserve`
            out = out_high
            own = tuple(layer for layer in layers if layer.kind != "platform")
            if own and out_low < out_high:
                # Lowered on the tenant's own layers only: a limit set by the shared platform layer would tell the
                # caller other tenants' spend (as slice 1 L2 zeroes platform totals). The platform layer still
                # refuses in the reservation below.
                out = _affordable(store.headroom(ctx.tenant_id, own), in_bound, out_low, out_high, cost_of)
            # Attribution ids come from the verified context only, never from the request body. A race between the
            # headroom read and this reservation can only refuse, never overshoot.
            hold = store.reserve(ctx.tenant_id, layers, cost_micro_usd=cost_of(out), tokens=in_bound + out,
                                 attribution=Attribution(ctx.agent_id, ctx.grant_id), ttl_s=self._hold_ttl_s)
        except BudgetRefusedError:
            raise
        except Exception as exc:
            raise _meter_unavailable(ctx, True) from exc
        return hold, store, layers, out

    def execute(
        self,
        ctx: GatewayContext,
        request: ModelCallRequest,
        *,
        call_id: str | None = None,
    ) -> ModelCallResult:
        chain = self._chain_for(request.tier)
        # Every entry is priced before anything is reserved: an unpriced fallback entry must not surface after an
        # earlier attempt was charged, hiding the charge (contract 6.5).
        rates = [self._meter.price_book.resolve(route.model_id, route.tier) for route in chain]
        # Every check on the body runs before anything is reserved or sent: the caller against the principal, the
        # input bound and output limits, and every field the usage event needs, so a dispatched call can always be
        # metered (contract section 1 rules 2 and 4). Charges after dispatch meter these templates.
        try:
            if call_id:
                _require_short_str("call_id", call_id)
            _check_caller(request, ctx, self._caller_required)
            out_high, out_low = _output_limits(request)
            in_bound = request.estimated_input_tokens
            if request.tier != "code":  # `code` is never a model
                # Always checked (1 MiB, lone surrogates, nesting depth); the hold uses the bound only once a
                # framing allowance is set. FAIL-OPEN on a default router without one: its hold stays the caller's
                # estimate.
                try:
                    bound = _input_bound(request.payload, self._framing or 0, strict=self._framing is not None)
                except Exception as exc:
                    # Any failure to measure the payload is `schema`, never a raw exception (a `__str__` that
                    # raises on a default router's lenient path, a dataclass field that cannot be copied).
                    raise _invalid("schema") from exc
                if self._framing is not None:
                    in_bound = max(in_bound, bound)
            planned = [self._usage(request, ctx, route.model_id, route.tier, in_bound, out_high, 0, 0)
                       for route in chain]
        except ModelCallRefused:
            raise
        except (ValueError, TypeError, RecursionError) as exc:
            raise _invalid("schema") from exc

        # An earlier attempt was committed and metered (contract 6.5), or its hold is not known to have ended free.
        charged = False
        for attempt, (route, rate, template) in enumerate(zip(chain, rates, planned), start=1):
            try:
                hold, store, layers, out_limit = self._reserve(ctx, route, rate, in_bound, out_high, out_low)
            except (BudgetRefusedError, ModelCallRefused) as exc:
                if charged:
                    exc.reservation_released = False
                raise
            if hold is not None:
                # The store must know the call is being sent before the provider is: a gateway that dies after this
                # leaves a hold that is charged its estimate at its TTL, never lost (Q-923). No mark, no send. The
                # mark keeps the usage event that charge owes (migration 0010): the hold's estimate, marked.
                try:
                    crash_id, crash_at = self._meter.event_ids()  # the store stamps the time of its charge
                    crash_event = self._meter.usage_event(ctx, _estimate(template, hold, out_limit, 0),
                                                          event_id=crash_id, occurred_at=crash_at)
                    store.mark_sent(hold.hold_id, tenant_id=ctx.tenant_id, event=crash_event)
                except Exception as exc:
                    ended = self._release(store, hold, ctx)
                    raise _meter_unavailable(ctx, ended and not charged) from exc
            sent = request if request.max_output_tokens is None else dataclasses.replace(
                request, max_output_tokens=out_limit)  # the provider is told the lowered limit
            t0 = time.monotonic()
            try:
                resp = self._transport(route, sent, ctx)
            except ProviderNotReached:
                if hold is not None and not self._release(store, hold, ctx):
                    charged = True  # not known to be free: a marked hold is charged its estimate after its TTL
                continue  # nothing was sent: fall back (contract section 7)
            except Exception as exc:
                # Only Exception: an interrupt or exit (KeyboardInterrupt, SystemExit) propagates untouched. Its hold
                # was marked sent, so it counts against the caps and is charged its estimate after its TTL (Q-923).
                if hold is None:
                    raise
                # The request may have reached the provider (a timeout or reset after send): charge the hold and
                # meter it once (contract section 6.3), no content. Every attempt's event shares the call's
                # `call_id` and has its own `event_id`; an attempt number lands with `fallback_from` logging.
                self._settle(ctx, store, _estimate(template, hold, out_limit, _elapsed_ms(t0)), call_id,
                             cost=hold.cost_micro_usd, tokens=hold.tokens, hold=hold, layers=layers)
                charged = True
                if isinstance(exc, _FALLBACK_ERRORS):
                    continue  # a transport failure: fall back (contract section 7)
                # Not a transport failure (a provider refusal, a filter block, a schema failure, a bug): never
                # re-sent to another entry (ADR-0053 decision 3).
                raise ModelCallRefused("model call failed", code="model_unavailable", reason="chain_exhausted",
                                       reservation_released=False) from exc
            return self._finish(ctx, request, route, resp, call_id, t0, hold, store, layers,
                                dataclasses.replace(template, output_tokens=out_limit), attempt)
        raise ModelCallRefused("model chain exhausted", code="model_unavailable", reason="chain_exhausted",
                               reservation_released=not charged)

    def _finish(self, ctx: GatewayContext, request: ModelCallRequest, route: ModelRoute, resp: ProviderResponse,
                call_id: str | None, t0: float, hold: Hold | None, store: BudgetStore | None,
                layers: tuple[BudgetLayer, ...] | None, planned: CallUsage, attempt: int) -> ModelCallResult:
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
            self._settle(ctx, store, _estimate(planned, hold, planned.output_tokens, latency_ms), call_id,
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
                record = self._meter.record_call(ctx, usage, call_id=call_id, enforce_budget=False,
                                             charge_store=False)
            except Exception as exc:
                raise _meter_unavailable(ctx, False) from exc
        if outcome is not None and outcome.late:
            # The hold's TTL passed while the call ran: the attempt counts as timed out, the actual cost replaces the
            # estimate (only what exceeds it is an overrun, Q-923), and the late content is discarded.
            raise ModelCallRefused("late reply after hold release", code="model_unavailable",
                                   reason="chain_exhausted", reservation_released=False)
        return ModelCallResult(
            output=resp.output,
            tier=route.tier,
            model_id=actual_model,
            metering=record,
            attempts=attempt,
            fallback_used=attempt > 1,
        )


def _estimate(template: CallUsage, hold: Hold, out_limit: int, latency_ms: int) -> CallUsage:
    """The usage of a charge at the hold (no usable usage came back, contract 4 0.13.0): the input bound and the output
    limit the hold was made with, cached 0, and the hold's cost, so its tokens and cost are the hold's, marked
    `estimate`."""
    return dataclasses.replace(template, output_tokens=out_limit, cached_tokens=0, latency_ms=latency_ms,
                               hold_id=hold.hold_id, estimate=True, held_cost_micro_usd=hold.cost_micro_usd)


def _elapsed_ms(t0: float) -> int:
    return max(0, int(round((time.monotonic() - t0) * 1000)))
