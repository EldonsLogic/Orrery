"""Budget store port, local in-process store and regional store selection (PLT-011; folds in the PLT-009 port).

Design: ADR-0053 decision 4 (Proposed), docs/architecture/model-gateway.md section 3.3, binding contract
contracts/model-call.md section 6. A call reserves its estimated cost on every budget layer at once (all or
none), then commits the actual cost or releases the hold. Each hold ends exactly once. Before the provider is called the
gateway marks the hold sent (`mark_sent`); if the mark fails, nothing is sent. Past its TTL a hold that was never sent
ends free, and a sent one keeps counting at its estimate until a commit corrects it to the actual cost or `sweep`
charges the estimate once (Q-923, partner 2026-12-20, option A). A commit above the hold, or after a TTL release, is
an overrun: it is committed, alerted, and refuses later reservations only on layers actually over their cap. On the
shared platform layer another tenant's overrun never counts against a tenant (contract section 6.4).

The durable regional store is `budget_postgres.PostgresBudgetStore` (ADR-0138); `LocalBudgetStore` is in-process and
for tests and single-process use only. `RegionalBudgetStores` picks the store for a tenant's region and fails closed.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from collections import OrderedDict
import copy
import heapq
import itertools
import json
import logging
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from .metering import BudgetLayer, BudgetPolicy, BudgetRefusedError, GatewayMeteringError, _iso_z
from .pricing import require_non_negative_int
from .ulid import is_valid_ulid

_log = logging.getLogger(__name__)


class BudgetStoreUnavailable(GatewayMeteringError):
    """The budget store cannot be reached, has no entry for the tenant's region, or failed a write."""


class TenantLatched(BudgetStoreUnavailable):
    """The tenant has an unsettled charge (`UnsettledCharge`): no new reservation until it is settled."""


class HoldNotFound(ValueError):
    """No open or TTL-released hold with this id for this tenant: never existed, already ended, pruned after its
    retention, or owned by another tenant. One error for all four, so a caller cannot probe other tenants' holds."""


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
    overrunning commit takes the platform layer from at or under its cap to above it (contract section 6.4);
    `estimate_charged` once when `sweep` charges a sent hold its estimate after its TTL (a crash charge, migration
    0006): its amounts are the estimate charged, not an overrun, and `late` is True. A late reply after a crash charge
    raises its own `overrun` as well; the two come in any order and their amounts are never added together."""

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
    owed_backlog: bool = False  # the tenant has owed events or alerts that no process holds (`claim_owed`)


@dataclass(frozen=True)
class Spend:
    cost_micro_usd: int = 0
    tokens: int = 0


@dataclass(frozen=True)
class OldestItem:
    """The oldest owed item (`item_id` the owed id, `kind` its kind), the oldest due release (`item_id` its operation
    id, `kind` "release", `hold_id` its hold) or the oldest unsettled charge still due (`item_id` its charge id, `kind`
    its stage, "commit", "stuck" or "meter"): ids and its age in seconds only (the housekeeper's alarm, slice D)."""

    item_id: str
    kind: str
    tenant_id: str
    age_s: float
    hold_id: str | None = None


@dataclass(frozen=True)
class Backlog:
    """What a store still owes or has due, for the alarm: counts and the oldest of each, never an amount."""

    owed: int
    releases_due: int
    oldest_owed: OldestItem | None
    oldest_release: OldestItem | None
    charges_due: int = 0  # unsettled charges still due, the charge or its usage event (any stage, stuck included)
    oldest_charge: OldestItem | None = None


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
    def commit(self, hold_id: str, *, tenant_id: str, cost_micro_usd: int, tokens: int,
               op_id: str | None = None, event: Mapping[str, Any] | None = None,
               owed_by: str | None = None) -> CommitOutcome:
        """Commit the actual cost once. Raises `HoldNotFound` for an unknown, ended, pruned or other tenant's hold.
        `op_id` names the operation: the caller keeps it, so a commit whose outcome is unknown can be settled later
        with the same id (`record_unsettled`) and lands once. With `owed_by` (a claim token) the commit's usage
        `event` and its alerts are kept owed in the same step (`OwedItem`), held by that claim until the caller has
        delivered them and calls `ack_owed`; a repeat owes nothing again."""

    @abstractmethod
    def mark_sent(self, hold_id: str, *, tenant_id: str, event: Mapping[str, Any] | None = None) -> None:
        """Record durably that the call of this open hold is about to be sent, before the provider is called, with
        `event`: the usage event a charge of the hold at its TTL owes (`check_crash_event`; migration 0010), kept with
        the hold and owed by the `sweep` that charges it, stamped with the time of that charge. A repeat is harmless
        and keeps the first event. Raises `HoldNotFound` for a hold that may not be sent (ended, past its TTL and never
        marked, or another tenant's), and `BudgetStoreUnavailable` when the mark is not known to have landed: in
        both cases the provider must not be called."""

    @abstractmethod
    def charge_unreserved(self, tenant_id: str, layers: tuple[BudgetLayer, ...], *, cost_micro_usd: int,
                          tokens: int, attribution: Attribution, late: bool = False,
                          op_id: str | None = None, event: Mapping[str, Any] | None = None,
                          owed_by: str | None = None) -> CommitOutcome:
        """Commit spend that had no hold (a zero-estimate `code` call that reported usage, or, with `late=True`,
        what a late reply exceeds the estimate by after its hold was charged at its TTL and pruned): no cap check, the
        whole amount is overrun over a zero hold, so later reservations see it. `op_id`, `event` and `owed_by` as for
        `commit`."""

    @abstractmethod
    def release(self, hold_id: str, *, tenant_id: str) -> bool:
        """Release an open hold of this tenant; False for any other hold (nothing changes). Raises when the outcome is
        unknown; a durable store then writes the release down and retries it with the same operation id until the hold
        has ended (slice C2), never refusing the tenant for it."""

    @abstractmethod
    def headroom(self, tenant_id: str, layers: tuple[BudgetLayer, ...]) -> Spend | None:
        """What a reservation for this tenant could still hold on every layer at once, judged as `reserve` judges
        (on the platform layer, net of other tenants' overrun); None when no layer has a cap. Internal to the
        gateway's output-limit step (contract section 6.2); never returned to a caller. A field is -1 when that
        dimension has no cap."""

    @abstractmethod
    def sweep(self) -> tuple[str, ...]:
        """End holds past their TTL: an unsent one ends free, a sent one is charged its estimate once and owes one
        unclaimed `estimate_charged` alert in the same step (`OwedItem`), and the usage event kept at its mark
        (migration 0010), if any. Returns their ids. Caps do not depend on it:
        a sent hold counts at its estimate until it is charged or committed. A store may fail a call
        (BudgetStoreUnavailable) and then charge nothing in it, for example while it keeps a release it could not write
        down yet (the PostgreSQL store)."""

    @abstractmethod
    def attribution(self, tenant_id: str) -> AttributionSummary: ...

    @abstractmethod
    def record_unsettled(self, charge: "UnsettledCharge") -> None:
        """Write down an operation that could not be finished after dispatch. From then on `reserve` refuses the
        charge's tenant (`TenantLatched`) in every process using this store, until the charge is settled. Never
        raises: a store that cannot take it keeps it in this process and refuses the tenant here (fail closed)."""

    @abstractmethod
    def settle_unsettled(self, tenant_id: str) -> tuple["UnsettledCharge", ...]:
        """Replay this tenant's due operations once each, with their original ids, and return what is still due. Safe
        to repeat and to run in several processes at once. `reserve` calls it first when the tenant is latched."""

    @abstractmethod
    def settle_all(self, limit: int) -> tuple["UnsettledCharge", ...]:
        """The housekeeper's settle step: replay, as `settle_unsettled` does, the due charges of up to `limit` (1 to
        1000) tenants of the store, those waiting longest first, and return what is still due of the tenants it tried.
        A charge that waits for an administrator (`stuck`) is not replayed. Safe to run in several processes at once
        and beside the tenants' own calls: the same operation ids, so a charge lands once."""

    @abstractmethod
    def mark_event_written(self, tenant_id: str, charge_id: str, event_id: str) -> bool:
        """The operator wrote this charge's usage event with this `event_id` (README); the time and the id are kept with
        the charge. False for another tenant's or an unknown charge."""

    @abstractmethod
    def claim_owed(self, tenant_id: str | None, *, claim: str, limit: int = 100,
                   events_only: bool = False) -> tuple["OwedItem", ...]:
        """Claim up to `limit` owed events and alerts (usage events only with `events_only`) that no process holds,
        never tried first, then the longest since its last try, for one tenant (or, with None, the whole store: the
        scheduled delivery). A claim is a lease: one killed before `ack_owed` is replaced once it ends. Two claimers
        at once never get the same item."""

    @abstractmethod
    def ack_owed(self, tenant_id: str, claim: str, keys: tuple[tuple[str, str], ...]) -> int:
        """Delivered: clear these (owed_id, kind) items of this tenant still held by `claim`. Returns how many."""

    @abstractmethod
    def release_owed(self, tenant_id: str, claim: str, keys: tuple[tuple[str, str], ...]) -> int:
        """Not delivered: free these items of this tenant still held by `claim` at once (kept, never cleared)."""

    @abstractmethod
    def owed(self, tenant_id: str) -> tuple["OwedItem", ...]:
        """This tenant's owed events and alerts, held or not (README: who is owed what)."""

    @abstractmethod
    def backlog(self) -> Backlog:
        """How many owed items (held or not), written-down releases still due and unsettled charges still due (the
        charge or its usage event) the whole store has, and the oldest of each, aged from when it was owed or written
        down, never from its last try. Changes nothing."""

    def refused_charges(self) -> tuple[int, OldestItem | None]:
        """Unsettled charges this process keeps because the store refused them for their content (they need a person):
        how many, and the oldest by when its operation was first tried (`item_id` its charge id, `kind` "refused").
        From memory only, so it answers while the store is out. A store that never refuses one answers (0, None)."""
        return 0, None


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
    # open -> committed | released (TTL, never sent) | charged (TTL, sent: estimate counted as spent); a released or
    # charged hold can still take one late commit, then it is dropped.
    state: str = "open"
    sent: bool = False
    event: Mapping[str, Any] | None = None  # the usage event a crash charge owes (migration 0010)


def _layer_key(tenant_id: str, layer: BudgetLayer) -> tuple[str, ...]:
    # Every layer below platform is keyed by tenant, so equal session or run ids never collide across tenants.
    return ("platform",) if layer.kind == "platform" else (layer.kind, tenant_id, layer.layer_id)


def _add(bucket: dict[str, list[int]], key: str | None, cost: int, tokens: int) -> None:
    if key is not None:
        vals = bucket.setdefault(key, [0, 0])
        vals[0] += cost
        vals[1] += tokens


class LocalBudgetStore(BudgetStore):
    """Thread-safe in-process store. Holds and counters die with the process: not a durable store.

    A hold ended at its TTL (released, or charged its estimate) is kept so a late reply can still be committed, but
    only for `released_retention_s` and at most `max_released_holds` of them, oldest pruned first. Both are memory
    bounds for this in-process store, not a contract value; a late commit after pruning gets `HoldNotFound`, and the
    router then charges what the cost exceeds the estimate by (an overrun, alerted).
    """

    def __init__(self, *, clock: Callable[[], float] = time.monotonic, released_retention_s: float = 3600.0,
                 max_released_holds: int = 10_000, owed_lease_s: float = 60.0,
                 wall_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        if released_retention_s <= 0 or max_released_holds < 1 or not 0 < owed_lease_s <= 3600:
            raise ValueError("released_retention_s, max_released_holds and owed_lease_s must be positive")
        self._clock = clock
        self._wall_clock = wall_clock  # the time a crash charge's event carries (`clock` is monotonic)
        self._lock = threading.Lock()
        self._seq = itertools.count(1)  # tie-breaker in the expiry heap only; hold ids are random
        self._layers: dict[tuple[str, ...], _LayerState] = {}
        # Open holds, plus TTL-released holds within retention (a late commit must still find them). A committed
        # hold, or one released by `release`, is dropped at once.
        self._holds: dict[str, _HoldState] = {}
        self._expiries: list[tuple[float, int, str]] = []  # (expires_at, seq, hold_id) of holds with a TTL
        self._ttl_open = 0  # open holds with a TTL, i.e. live entries in `_expiries`
        self._released: OrderedDict[str, float] = OrderedDict()  # TTL-ended hold id -> ended at, oldest first
        self._overdue: dict[str, None] = {}  # sent holds past their TTL, charged by the next explicit `sweep`
        self._retention_s = released_retention_s
        self._max_released = max_released_holds
        self._committed: dict[str, dict[str, dict[str, list[int]]]] = {}
        self._held: dict[str, dict[str, dict[str, list[int]]]] = {}
        self.alerts: list[OverrunAlert] = []
        self._unsettled: dict[str, UnsettledCharge] = {}  # due charges by charge id; a settled one is dropped
        self._recorded_at: dict[str, float] = {}  # by the same charge id: when it was written down (`backlog`)
        self._settling = threading.Lock()  # one settler at a time, so an operation is replayed once
        # Operation id -> (request, outcome), as PostgreSQL keeps a hold's `op_id`: a repeat gets the first answer.
        self._ops: OrderedDict[str, tuple[tuple[Any, ...], CommitOutcome]] = OrderedDict()
        self._latch_log = LatchLog(_log)
        # Owed events and alerts by (owed_id, kind) -> [item, claim, leased until], as migration 0004's `owed`. Only
        # commits made with `owed_by`, and replays, owe: the meter's own commits (GatewayMeter.record_call) have no
        # deliverer.
        self._owed: dict[tuple[str, str], list[Any]] = {}
        self._owed_at: dict[tuple[str, str], float] = {}  # by the same key: when it was first owed (`backlog`)
        self._owed_lease_s = owed_lease_s

    def reserve(self, tenant_id: str, layers: tuple[BudgetLayer, ...], *, cost_micro_usd: int, tokens: int,
                attribution: Attribution, ttl_s: float | None) -> Hold:
        require_non_negative_int("cost_micro_usd", cost_micro_usd)  # never a float
        require_non_negative_int("tokens", tokens)
        if ttl_s is not None and ttl_s <= 0:
            raise ValueError("ttl_s must be positive")
        if self._due(tenant_id) and self.settle_unsettled(tenant_id):
            raise TenantLatched("the tenant has an unsettled charge")
        self._latch_log.clear(tenant_id)
        with self._lock:
            now = self._clock()
            self._sweep_locked(now)
            keys = tuple(_layer_key(tenant_id, layer) for layer in layers)
            for layer, key in zip(layers, keys):  # check every layer before holding any: all or none
                cur_cost, cur_tokens = self._current_locked(key, tenant_id)
                over = _over_cap(layer.policy, cur_cost, cur_tokens, cost_micro_usd, tokens)
                if over is not None:
                    kind, limit, current, projected = over
                    if layer.kind == "platform":  # the shared layer's cap and spend include other tenants
                        limit = current = projected = 0
                    raise BudgetRefusedError(
                        f"{layer.kind} budget would be exceeded", reason="exceeded", scope=layer.kind,
                        tenant_id=tenant_id, limit_kind=kind, limit_value=limit, current_value=current,
                        projected_value=projected)
            for key in keys:
                st = self._layers.setdefault(key, _LayerState())
                st.held[0] += cost_micro_usd
                st.held[1] += tokens
            hold = Hold(hold_id=_new_hold_id(), tenant_id=tenant_id, cost_micro_usd=cost_micro_usd,
                        tokens=tokens, expires_at=None if ttl_s is None else now + ttl_s)
            self._holds[hold.hold_id] = _HoldState(hold, keys, tuple(layer.policy for layer in layers), attribution)
            if hold.expires_at is not None:
                heapq.heappush(self._expiries, (hold.expires_at, next(self._seq), hold.hold_id))
                self._ttl_open += 1
            self._attribute(self._held, tenant_id, attribution, cost_micro_usd, tokens)
            return hold

    def _current_locked(self, key: tuple[str, ...], tenant_id: str) -> tuple[int, int]:
        # Spent plus held, minus every other tenant's overrun (contract section 6.4, Q-679).
        st = self._layers.get(key) or _LayerState()
        others = [v for t, v in st.overrun_by_tenant.items() if t != tenant_id]
        return (st.spent[0] + st.held[0] - sum(v[0] for v in others),
                st.spent[1] + st.held[1] - sum(v[1] for v in others))

    def headroom(self, tenant_id: str, layers: tuple[BudgetLayer, ...]) -> Spend | None:
        free: list[int | None] = [None, None]
        with self._lock:
            self._sweep_locked(self._clock())
            for layer in layers:
                cur = self._current_locked(_layer_key(tenant_id, layer), tenant_id)
                for i, cap in enumerate((layer.policy.max_cost_micro_usd, layer.policy.max_total_tokens)):
                    if cap is not None:
                        free[i] = cap - cur[i] if free[i] is None else min(free[i], cap - cur[i])
        if free == [None, None]:
            return None
        return Spend(-1 if free[0] is None else max(0, free[0]), -1 if free[1] is None else max(0, free[1]))

    def charge_unreserved(self, tenant_id: str, layers: tuple[BudgetLayer, ...], *, cost_micro_usd: int,
                          tokens: int, attribution: Attribution, late: bool = False,
                          op_id: str | None = None, event: Mapping[str, Any] | None = None,
                          owed_by: str | None = None, _replay: bool = False) -> CommitOutcome:
        require_non_negative_int("cost_micro_usd", cost_micro_usd)  # never a float
        require_non_negative_int("tokens", tokens)
        _check_owing(tenant_id, event, owed_by)
        request = ("charge", tenant_id, layers, cost_micro_usd, tokens, attribution, late)
        with self._lock:
            if op_id is not None and op_id in self._ops:
                return self._backlog_locked(tenant_id, self._repeat_locked(op_id, request))
            keys = tuple(_layer_key(tenant_id, layer) for layer in layers)
            for key in keys:
                self._layers.setdefault(key, _LayerState())
            hs = _HoldState(Hold(op_id or _new_hold_id(), tenant_id, 0, 0, None), keys,
                            tuple(layer.policy for layer in layers), attribution,
                            state="released" if late else "open")  # a zero hold: nothing held to end
            self._holds[hs.hold.hold_id] = hs
            outcome = self._commit_locked(hs, cost_micro_usd, tokens, self._clock())
            self._owe_locked(outcome, tenant_id, event, owed_by, _replay)
            return self._backlog_locked(tenant_id, self._keep_op_locked(op_id, request, outcome))

    def _repeat_locked(self, op_id: str, request: tuple[Any, ...]) -> CommitOutcome:
        first, outcome = self._ops[op_id]
        if first != request:
            raise ValueError("operation id already used")
        return outcome  # its alerts were raised the first time

    def _keep_op_locked(self, op_id: str | None, request: tuple[Any, ...], outcome: CommitOutcome) -> CommitOutcome:
        if op_id is not None:
            self._ops[op_id] = (request, outcome)
            for old in list(itertools.islice(self._ops, max(0, len(self._ops) - self._max_released))):
                if old not in self._unsettled:  # an operation still due keeps its answer, as a due hold its record
                    del self._ops[old]
        return outcome

    def mark_sent(self, hold_id: str, *, tenant_id: str, event: Mapping[str, Any] | None = None) -> None:
        # In-process, a mark without an event is taken (its holds die with the process): a charge of that hold at its
        # TTL then owes its alert only. The PostgreSQL store refuses one.
        with self._lock:
            self._sweep_locked(self._clock())  # an unsent hold past its TTL is released first, so it is refused
            hs = self._holds.get(hold_id)
            if hs is None or hs.state != "open" or hs.hold.tenant_id != tenant_id:
                raise HoldNotFound("hold is unknown, already ended, or not this tenant's")
            if event is not None:
                check_crash_event(hs.hold, event)
                if not hs.sent and any(o is not hs and o.event is not None and o.event["event_id"] == event["event_id"]
                                       for o in self._holds.values()):
                    raise ValueError("another hold keeps this event")  # as migration 0010's unique index
            if not hs.sent:
                hs.sent, hs.event = True, None if event is None else copy.deepcopy(dict(event))

    def commit(self, hold_id: str, *, tenant_id: str, cost_micro_usd: int, tokens: int,
               op_id: str | None = None, event: Mapping[str, Any] | None = None,
               owed_by: str | None = None, _replay: bool = False) -> CommitOutcome:
        require_non_negative_int("cost_micro_usd", cost_micro_usd)  # never a float
        require_non_negative_int("tokens", tokens)
        _check_owing(tenant_id, event, owed_by)
        request = ("commit", hold_id, tenant_id, cost_micro_usd, tokens)
        with self._lock:
            if op_id is not None and op_id in self._ops:
                return self._backlog_locked(tenant_id, self._repeat_locked(op_id, request))
            now = self._clock()
            self._sweep_locked(now)  # an unsent hold past its TTL is released before its commit is judged
            hs = self._holds.get(hold_id)
            # Checked before any state change; the same error for unknown, ended and other-tenant holds.
            if hs is None or hs.state not in ("open", "released", "charged") or hs.hold.tenant_id != tenant_id:
                raise HoldNotFound("hold is unknown, already ended, or not this tenant's")
            outcome = self._commit_locked(hs, cost_micro_usd, tokens, now)
            self._owe_locked(outcome, tenant_id, event, owed_by, _replay)
            return self._backlog_locked(tenant_id, self._keep_op_locked(op_id, request, outcome))

    def _owe_locked(self, outcome: CommitOutcome, tenant_id: str, event: Mapping[str, Any] | None,
                    owed_by: str | None, replay: bool) -> None:
        # As migration 0004: in the same step as the commit, held by the committing caller if it gives a claim.
        if owed_by is None and event is None and not replay:
            return
        items = [OwedItem(outcome.hold_id, "event", tenant_id, event=dict(event))] if event is not None else []
        items += [OwedItem(outcome.hold_id, a.kind, tenant_id, alert=a) for a in outcome.alerts]
        until = None if owed_by is None else self._clock() + self._owed_lease_s
        for item in items:
            self._owed.setdefault(item.key, [item, owed_by, until])
            self._owed_at.setdefault(item.key, self._clock())

    def _backlog_locked(self, tenant_id: str, outcome: CommitOutcome) -> CommitOutcome:
        now = self._clock()
        backlog = any(i.tenant_id == tenant_id and (u is None or u <= now) for i, _, u in self._owed.values())
        return replace(outcome, owed_backlog=backlog)

    def claim_owed(self, tenant_id: str | None, *, claim: str, limit: int = 100,
                   events_only: bool = False) -> tuple[OwedItem, ...]:
        if not claim or not 1 <= limit <= 1000:
            raise ValueError("a claim needs a token and a limit from 1 to 1000")
        with self._lock:
            now, got = self._clock(), []
            # Never tried first, then the longest since its last try; insertion order (oldest) breaks ties.
            for entry in sorted(self._owed.values(), key=lambda e: (e[2] is not None, e[2] or 0.0)):
                item, _, until = entry
                if len(got) < limit and (tenant_id is None or item.tenant_id == tenant_id) and (
                        until is None or until <= now) and (not events_only or item.kind == "event"):
                    entry[0] = item = replace(item, tries=item.tries + 1)
                    entry[1:] = [claim, now + self._owed_lease_s]
                    got.append(item)
            return tuple(got)

    def ack_owed(self, tenant_id: str, claim: str, keys: tuple[tuple[str, str], ...]) -> int:
        with self._lock:
            done = [k for k in set(keys) if (e := self._owed.get(k)) and e[0].tenant_id == tenant_id and e[1] == claim]
            for k in done:
                del self._owed[k]
                self._owed_at.pop(k, None)
            return len(done)

    def release_owed(self, tenant_id: str, claim: str, keys: tuple[tuple[str, str], ...]) -> int:
        with self._lock:
            done = [e for k in set(keys) if (e := self._owed.get(k)) and e[0].tenant_id == tenant_id and e[1] == claim]
            for e in done:
                e[1:] = [None, self._clock()]
            return len(done)

    def owed(self, tenant_id: str) -> tuple[OwedItem, ...]:
        with self._lock:
            return tuple(e[0] for e in self._owed.values() if e[0].tenant_id == tenant_id)

    def backlog(self) -> Backlog:
        # A release here never fails, so none is ever due.
        with self._lock:
            now = self._clock()
            oldest = min(self._owed, key=lambda k: (self._owed_at.get(k, now), k), default=None)
            item = None if oldest is None else OldestItem(oldest[0], oldest[1], self._owed[oldest][0].tenant_id,
                                                          now - self._owed_at.get(oldest, now))
            due = [c for c in self._unsettled.values() if c.charge_due or c.event_due]
            first = min(due, key=lambda c: (self._recorded_at.get(c.charge_id, now), c.charge_id), default=None)
            charge = None if first is None else OldestItem(first.charge_id, first.stage, first.tenant_id,
                                                           max(0.0, now - self._recorded_at.get(first.charge_id, now)))
            return Backlog(len(self._owed), 0, item, None, len(due), charge)

    def _commit_locked(self, hs: _HoldState, cost_micro_usd: int, tokens: int, now: float) -> CommitOutcome:
        h = hs.hold
        hold_id = h.hold_id
        # Late: the TTL passed first. Only a sent hold can still be open then (an unsent one was released).
        late = hs.state != "open" or (h.expires_at is not None and h.expires_at <= now)
        # A charged hold's estimate is already spent: the actual cost corrects it, never adds to it.
        base = (h.cost_micro_usd, h.tokens) if hs.state == "charged" else (0, 0)
        if hs.state == "open":
            self._end_hold_locked(hs, "committed")
        else:
            hs.state = "committed"  # a late hold ends here too: a second commit is refused, never counted again
            self._released.pop(hold_id, None)
        self._overdue.pop(hold_id, None)
        del self._holds[hold_id]  # ended for good: a second commit or a release finds nothing
        # A released hold's room may have gone to other calls, so its whole late cost is overrun; a sent hold kept
        # its room, so only what exceeds the estimate is.
        full = late and not hs.sent
        over_cost = cost_micro_usd if full else max(0, cost_micro_usd - h.cost_micro_usd)
        over_tokens = tokens if full else max(0, tokens - h.tokens)
        add_cost, add_tokens = cost_micro_usd - base[0], tokens - base[1]
        alerts: list[OverrunAlert] = []
        for key, policy in zip(hs.keys, hs.policies):
            st = self._layers.setdefault(key, _LayerState())
            was_over = _strictly_over(policy, st.spent)
            st.spent[0] += add_cost
            st.spent[1] += add_tokens
            if over_cost or over_tokens:
                _add(st.overrun_by_tenant, h.tenant_id, over_cost, over_tokens)
                if key == ("platform",) and not was_over and _strictly_over(policy, st.spent):
                    alerts.append(OverrunAlert("platform_over_cap", h.tenant_id, hold_id, over_cost,
                                               over_tokens, late))
        if over_cost or over_tokens or late:  # a late reply always alerts (contract section 6.3)
            alerts.insert(0, OverrunAlert("overrun", h.tenant_id, hold_id, over_cost, over_tokens, late))
        self._attribute(self._committed, h.tenant_id, hs.attribution, add_cost, add_tokens)
        self.alerts.extend(alerts)
        return CommitOutcome(hold_id, late, over_cost, over_tokens, tuple(alerts))

    def release(self, hold_id: str, *, tenant_id: str) -> bool:
        with self._lock:
            hs = self._holds.get(hold_id)
            if hs is None or hs.state != "open" or hs.hold.tenant_id != tenant_id:
                return False
            self._end_hold_locked(hs, "released")
            self._overdue.pop(hold_id, None)
            del self._holds[hold_id]  # the caller released it: no reply can follow, so no late commit
            return True

    def sweep(self) -> tuple[str, ...]:
        with self._lock:
            return self._sweep_locked(self._clock(), charge=True)

    def attribution(self, tenant_id: str) -> AttributionSummary:
        def freeze(src: dict[str, dict[str, dict[str, list[int]]]], dim: str) -> dict[str, Spend]:
            return {k: Spend(v[0], v[1]) for k, v in src.get(tenant_id, {}).get(dim, {}).items()}

        with self._lock:
            return AttributionSummary(tenant_id, freeze(self._committed, "agent"), freeze(self._committed, "grant"),
                                      freeze(self._held, "agent"), freeze(self._held, "grant"))

    def record_unsettled(self, charge: UnsettledCharge) -> None:
        with self._lock:
            new = charge.charge_id not in self._unsettled
            if new and charge.event_due and isinstance(charge.event, Mapping) and (
                    charge.event.get("tenant_id") == charge.tenant_id):  # owed and sent automatically (0004)
                key = (charge.hold_id or charge.charge_id, "event")
                entry = self._owed.get(key)
                if entry is None:  # failed once: any process may send it
                    self._owed[key] = [OwedItem(*key, charge.tenant_id, event=dict(charge.event), tries=1), None, None]
                    self._owed_at.setdefault(key, self._clock())
                elif entry[0].tenant_id == charge.tenant_id:  # held by the call that failed to send it: given up
                    entry[:] = [replace(entry[0], tries=max(entry[0].tries, 1)), None, self._clock()]
                charge = replace(charge, event_due=False)
            # A charge's event only while it is owed (ADR-0138 decision 4): it carries actor and correlation ids.
            self._unsettled.setdefault(charge.charge_id, charge if charge.event_due else replace(charge, event=None))
            self._recorded_at.setdefault(charge.charge_id, self._clock())
        if new and (charge.charge_due or charge.event_due):  # an owed event stops nobody (fix round 1 of #988)
            self._latch_log.tell(charge.tenant_id, (charge,), "recorded")

    def _due(self, tenant_id: str) -> bool:
        with self._lock:
            return any(c.tenant_id == tenant_id and (c.charge_due or c.event_due) for c in self._unsettled.values())

    def settle_unsettled(self, tenant_id: str) -> tuple[UnsettledCharge, ...]:
        with self._settling:
            with self._lock:
                due = sorted((c for c in self._unsettled.values() if c.tenant_id == tenant_id and c.charge_due),
                             key=lambda c: c.charge_id)
            for c in due:
                try:  # the public methods, so a store that still fails keeps the charge due
                    if c.hold_id is None:
                        self.charge_unreserved(tenant_id, c.layers, cost_micro_usd=c.cost_micro_usd, tokens=c.tokens,
                                               attribution=c.attribution, late=c.late, op_id=c.charge_id,
                                               _replay=True)
                    else:
                        self.commit(c.hold_id, tenant_id=tenant_id, cost_micro_usd=c.cost_micro_usd, tokens=c.tokens,
                                    op_id=c.charge_id, _replay=True)
                    done = True
                except HoldNotFound:  # as in migration 0003: nothing more is owed only within the estimate
                    done = c.cost_micro_usd <= c.estimate.cost_micro_usd and c.tokens <= c.estimate.tokens
                except Exception:
                    continue
                with self._lock:
                    if done and not c.event_due:
                        del self._unsettled[c.charge_id]
                        self._recorded_at.pop(c.charge_id, None)
                    else:
                        self._unsettled[c.charge_id] = replace(c, charge_due=not done, hold_missing=not done)
            with self._lock:
                left = tuple(c for c in self._unsettled.values()
                             if c.tenant_id == tenant_id and (c.charge_due or c.event_due))
            self._latch_log.tell(tenant_id, left)
            return left

    def mark_event_written(self, tenant_id: str, charge_id: str, event_id: str) -> bool:
        if not isinstance(event_id, str) or not event_id:
            raise ValueError("the event id that was written is required")
        with self._lock:  # in-process: nothing outlives the process, so the record ends with the entry
            c = self._unsettled.get(charge_id)
            if c is None or c.tenant_id != tenant_id or not c.event_due:
                return False
            if c.charge_due:
                self._unsettled[charge_id] = replace(c, event_due=False, event=None)
            else:
                del self._unsettled[charge_id]
                self._recorded_at.pop(charge_id, None)
            return True

    def settle_all(self, limit: int) -> tuple[UnsettledCharge, ...]:
        # In-process: tenants by their oldest due charge (no try time is kept here), each replayed by settle_unsettled.
        check_settle_limit(limit)
        with self._lock:
            first: dict[str, tuple[float, str]] = {}
            for c in self._unsettled.values():
                if c.charge_due and not c.hold_missing:
                    at = (self._recorded_at.get(c.charge_id, 0.0), c.charge_id)
                    first[c.tenant_id] = min(first.get(c.tenant_id, at), at)
        left: tuple[UnsettledCharge, ...] = ()
        for tenant_id in sorted(first, key=lambda t: (first[t], t))[:limit]:
            left += self.settle_unsettled(tenant_id)
        return left

    def _sweep_locked(self, now: float, charge: bool = False) -> tuple[str, ...]:
        # Releases unsent holds whose TTL has passed; sent ones keep counting until an explicit sweep (`charge`)
        # charges their estimate, as the PostgreSQL store does. Then prunes: ended holds past retention or over the
        # count bound, and heap entries of holds that ended before their TTL.
        expired: list[str] = []
        while self._expiries and self._expiries[0][0] <= now:
            _, _, hold_id = heapq.heappop(self._expiries)
            hs = self._holds.get(hold_id)
            if hs is not None and hs.state == "open" and hs.sent:
                self._overdue[hold_id] = None
            elif hs is not None and hs.state == "open":
                self._end_hold_locked(hs, "released")
                self._released[hold_id] = now
                expired.append(hold_id)
        for hold_id in list(self._overdue) if charge else ():
            hs = self._holds[hold_id]
            del self._overdue[hold_id]
            self._end_hold_locked(hs, "charged")
            for key in hs.keys:
                spent = self._layers[key].spent
                spent[0] += hs.hold.cost_micro_usd
                spent[1] += hs.hold.tokens
            self._attribute(self._committed, hs.hold.tenant_id, hs.attribution, hs.hold.cost_micro_usd,
                            hs.hold.tokens)
            # One alert per crash charge, in the same step and unclaimed, as migration 0006's sweep (any caller
            # delivers it). Not in `self.alerts`, which lists what commits answered.
            alert = OverrunAlert("estimate_charged", hs.hold.tenant_id, hold_id, hs.hold.cost_micro_usd, hs.hold.tokens,
                                 True)
            self._owed.setdefault((hold_id, alert.kind), [OwedItem(hold_id, alert.kind, alert.tenant_id, alert=alert),
                                                         None, None])
            self._owed_at.setdefault((hold_id, alert.kind), now)
            if hs.event is not None:  # and the usage event kept at its mark, under its own event id (migration 0010)
                event = copy.deepcopy(dict(hs.event))
                event["occurred_at"] = event["recorded_at"] = _iso_z(self._wall_clock())
                key = (event["event_id"], "event")
                self._owed.setdefault(key, [OwedItem(*key, hs.hold.tenant_id, event=event), None, None])
                self._owed_at.setdefault(key, now)
            self._released[hold_id] = now
            expired.append(hold_id)
        while self._released:
            oldest, released_at = next(iter(self._released.items()))
            if len(self._released) <= self._max_released and now - released_at < self._retention_s:
                break
            del self._released[oldest]
            del self._holds[oldest]
        if len(self._expiries) > 2 * self._ttl_open + 64:  # stale entries outnumber live ones: rebuild
            self._expiries = [e for e in self._expiries
                              if (hs := self._holds.get(e[2])) is not None and hs.state == "open"]
            heapq.heapify(self._expiries)
        return tuple(expired)

    def _end_hold_locked(self, hs: _HoldState, state: str) -> None:
        h = hs.hold
        if h.expires_at is not None:
            self._ttl_open -= 1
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


def _new_hold_id() -> str:
    # Unguessable, so a hold id seen in one tenant's logs or errors cannot be used to end another's hold.
    return f"hold_{secrets.token_urlsafe(16)}"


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

    @property
    def stores(self) -> Mapping[str, BudgetStore]:
        """Each region's store, as configured (the housekeeper runs one per store)."""
        return dict(self._stores)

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

    @property
    def stores(self) -> Mapping[str, BudgetStore]:
        return {"single": self._store}

    def store_for(self, tenant_id: str) -> BudgetStore:
        return self._store


@dataclass(frozen=True)
class UnsettledCharge:
    """An operation the gateway could not finish after dispatch (contract section 6.3), kept by the store per tenant.

    `charge_id` is the original operation id: the `op_id` of the failed `commit` of `hold_id`, or, with no `hold_id`,
    of the failed `charge_unreserved` on `layers`. Settling replays exactly that operation, so it lands once.
    `charge_due`: the operation is not known to have landed. `event_due`: the `meter.ai_usage` event was not written;
    `event` is that event, built before the first attempt, which the operator sends unchanged (its `event_id` makes a
    repeat harmless) before calling `mark_event_written`. `hold_missing`: the record of the hold (or of a charge
    without a hold) is gone and the operation may have landed: an administrator decides (README). `started` is when
    the operation was first tried (monotonic), so the store can tell a missing record from a pruned one. `ctx` and
    `usage` are kept only on the object in the process that made it, never stored.
    """

    charge_id: str
    tenant_id: str
    hold_id: str | None
    cost_micro_usd: int
    tokens: int
    estimate: Spend = Spend()  # the hold's estimate; zero without a hold
    layers: tuple[BudgetLayer, ...] = ()
    attribution: Attribution = Attribution()
    late: bool = False
    call_id: str | None = None
    charge_due: bool = True
    event_due: bool = False
    hold_missing: bool = False
    event: Mapping[str, Any] | None = None
    started: float = field(default_factory=time.monotonic, compare=False)
    ctx: Any = field(default=None, compare=False)
    usage: Any = field(default=None, compare=False)

    @property
    def stage(self) -> str:
        """`stuck` (an administrator decides), `commit` (the cost is not in the store yet) or `meter` (event owed)."""
        return "stuck" if self.hold_missing else "commit" if self.charge_due else "meter"


@dataclass(frozen=True)
class OwedItem:
    """A usage event or alert owed for a charge (migration 0004): `owed_id` is the hold id, or the charge id of a
    charge without a hold, or for the usage event of a crash charge its own `event_id` (migration 0010), so a late
    reply's event of the same hold is owed beside it; `kind` is `event`, `overrun`, `platform_over_cap` or
    `estimate_charged` (migration 0006). Delivered at least once: the event keeps its `event_id`, and an alert its
    hold id and kind, so a receiver drops a repeat."""

    owed_id: str
    kind: str
    tenant_id: str
    event: Mapping[str, Any] | None = None
    alert: OverrunAlert | None = None
    tries: int = 0

    @property
    def key(self) -> tuple[str, str]:
        return (self.owed_id, self.kind)


def check_crash_event(hold: Hold, event: Mapping[str, Any]) -> None:
    """The usage event kept at a mark must be the hold's own estimate (contract 4 0.13.0, as migration 0010 checks): the
    tenant's `meter.ai_usage` event naming this hold, marked `estimate`, with the hold's cost, input plus output equal
    to the hold's tokens, and no cached tokens; its id a ULID and its JSON text at most 256 KiB. Raises ValueError
    otherwise."""
    data = event.get("data") if isinstance(event, Mapping) else None
    def count(key: str) -> int:
        value = data.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("not a count")
        return value
    try:
        size = len(json.dumps(event, ensure_ascii=False).encode())
    except (TypeError, ValueError):
        raise ValueError("the kept event must be JSON") from None
    if not (isinstance(data, Mapping) and size <= 262144 and event.get("tenant_id") == hold.tenant_id
            and event.get("type") == "meter.ai_usage" and is_valid_ulid(event.get("event_id"))
            and data.get("hold_id") == hold.hold_id and data.get("estimate") is True
            and count("cost_micro_usd") == hold.cost_micro_usd and count("cached_tokens") == 0
            and count("input_tokens") + count("output_tokens") == hold.tokens):
        raise ValueError("the kept event must be this hold's own estimate")


def _check_owing(tenant_id: str, event: Mapping[str, Any] | None, owed_by: str | None) -> None:
    # Never owe a tenant another tenant's event (the SQL check_owing does the same).
    if (event is not None and (not isinstance(event, Mapping) or event.get("tenant_id") != tenant_id)) or owed_by == "":
        raise ValueError("an owed event must be the tenant's own, and a claim must not be empty")


class LatchLog:
    """Error log of a tenant's unsettled charges, ids and a fixed reason code only (never amounts, names or caller
    text): each charge and reason once per latch, so a refused tenant is not logged once per call. A reservation that
    goes through clears the tenant, so a later latch is logged again."""

    def __init__(self, log: logging.Logger) -> None:
        self._log = log
        self._lock = threading.Lock()
        self._told: dict[str, set[tuple[str, str]]] = {}

    def tell(self, tenant_id: str, charges: tuple[UnsettledCharge, ...], reason: str | None = None) -> None:
        with self._lock:
            told = self._told.setdefault(tenant_id, set()) if charges else set()
            new = [(c.charge_id, reason or c.stage) for c in charges if (c.charge_id, reason or c.stage) not in told]
            told.update(new)
        for charge_id, why in new:
            self._log.error("unsettled budget charge, tenant refused until it is settled: tenant=%s charge=%s "
                            "reason=%s", tenant_id, charge_id, why)

    def clear(self, tenant_id: str) -> None:
        with self._lock:
            self._told.pop(tenant_id, None)


def check_settle_limit(limit: object) -> None:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("the settle limit must be a whole number from 1 to 1000")


def new_op_id() -> str:
    """An operation id for `commit` or `charge_unreserved`, made once per operation by its caller."""
    return f"op_{secrets.token_urlsafe(16)}"
