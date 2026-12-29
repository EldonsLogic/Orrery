"""A `NotificationFeed` over the tenant's event stream, the outbox events of ADR-0076 item 7 (OPR-027).

Read-only and a coarse pre-filter only (ADR-0097 item 3): the stream still checks tenant, surface, audience and
shape, and asks the record and field authorizer, for every item.

What an event cannot say comes from `resolve(tenant_id, event) -> Target | None`, supplied by the host: our own
resource id (engine record ids never go on the wire), the audience and the display params. None skips the event. An
error, or no answer in `resolve_seconds`, is not a None: the page ends there with an `Unresolved` in the event's place
and the position before it, and the stream asks again (a bounded number of times). An event too badly shaped to read
is skipped, since asking again cannot help. Both are counted and passed to `on_alert(name, own tenant id)`, on a
thread of its own and limited in number (`alerts.py`). Only the error's type is logged. Entities outside the closed
`ENTITIES` table and every other event type are skipped. `agent.notice_sent` (ADR-0169) says all of it by
itself: the people it names were looked up when it was sent, so nobody is asked.

With no cursor the newest `window` events are looked at, newest first. If one of them cannot be looked up, or the time is
up, the older ones have not been asked about yet. Then the read starts again at the oldest event that belongs to the
backlog and goes forward, as with a cursor, so nothing from there on is passed over without a look-up. Which event that is
is counted without asking anybody, so such a backlog can hold fewer items than a healthy one (`_start`). The stream's own
audit events share the store (they stay there; this is a read) and do not count against the window, so reconnecting does
not push other users' notifications out of their first backlog. Nor do notices about an agent that name other people, so an
owner's notice is not pushed out by those of colleagues. Record events do count before the rights are asked, so many of them
that the reader may not see can still push older notifications out. The look-back is still hard-bounded at `max_look_back`
events of any kind: audit events beyond that bound do push older notifications out (same tenant only).

The store holds every event of the tenant, so most of them are not notifications. `read_page` therefore also says
how far it scanned, and the stream continues from there instead of re-reading the same events on every poll."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional, Protocol

from .alerts import Alerts
from .calls import BoundedCalls, NotAsked
from .notifications import Notification, Unresolved
from .ports import Principal

log = logging.getLogger("agui")
# producer entity name -> (surface, wire ref_type). An assumption until real producers exist (OPR-027): the
# producer's name may differ from ours on the wire, which is always one of `notifications.REF_TYPES`.
ENTITIES = {"card": ("board", "card"), "task": ("board", "task"), "thread": ("inbox", "thread"),
            "leave_request": ("hr", "leave_request"), "employee": ("hr", "employee"), "expense": ("hr", "expense")}
VERBS = {"created": ("item_created", "created"), "updated": ("item_updated", "updated"),
         "submitted": ("item_updated", "updated"), "cancelled": ("item_updated", "updated"),
         "transitioned": ("item_updated", "updated"), "deleted": ("item_removed", "removed")}
APPROVAL_REQUESTED = "approval.requested"
NOTICE_SENT = "agent.notice_sent"
NEEDS_SOMEBODY = frozenset({"run_drafts", "run_not_allowed", "run_cost_unknown", "paused_permission", "paused_budget",
                            "paused_failures"})
AUDIT_SERVICE = "operate.agui"  # the `source.service` that `audit.Auditor` stamps on the stream's own events


class TenantEventReader(Protocol):
    """The two reads the feed needs from the event store (`evstream.MemoryStore` has both).

    `read` must return up to `min(page, 1000)` events when that many exist; a lower cap leaves holes in the first
    backlog."""

    def read(self, tenant_id: str, after_sequence: int = 0, limit: int = 100) -> list: ...

    def last_sequence(self, tenant_id: str) -> int: ...


@dataclass(frozen=True)
class Target:
    ref_id: str
    audience_subjects: tuple = ()
    audience_roles: tuple = ()
    params: dict = field(default_factory=dict)


def _own_audit(tenant: str, event) -> bool:
    """True only when the event is clearly this stream's own audit record; anything doubtful is looked at."""
    if not isinstance(event, dict) or event.get("tenant_id") != tenant:
        return False
    source = event.get("source")
    return isinstance(source, dict) and source.get("service") == AUDIT_SERVICE and event.get("subject") is None


def _for_others(principal: Principal, event) -> bool:
    """True only when the event is clearly a notice of the person's company that names other people and not this one."""
    if not isinstance(event, dict) or event.get("tenant_id") != principal.tenant_id or event.get("type") != NOTICE_SENT:
        return False
    data = event.get("data")
    named = data.get("recipients") if isinstance(data, dict) else None
    return isinstance(named, (list, tuple)) and principal.subject not in named


def _agent_notice(event: dict) -> dict:
    """Its id is the notice's: one that was sent twice, or replaced by what really happened, stays one item."""
    d = event["data"]
    return {"id": d["notice_id"], "surface": "agents", "kind": d["kind"], "ref_type": "agent", "ref_id": d["schedule_id"],
            "severity": "attention" if d["kind"] in NEEDS_SOMEBODY else "info",
            "params": {"count": str(d["drafts"])} if d["drafts"] else {}, "audience_subjects": tuple(d["recipients"])}


class OutboxNotificationFeed:
    def __init__(self, store: TenantEventReader, resolve: Callable[[str, dict], Optional[Target]], *,
                 window: int = 1000, page: int = 200, max_scan: int = 1000, on_alert=None,
                 max_look_back: Optional[int] = None, resolve_seconds: float = 1.0, read_seconds: float = 2.0,
                 clock=time.monotonic):
        """`window`: events, the stream's own audit aside, looked at with no cursor. `max_look_back`: the most events
        of any kind read for that (default ten windows, never below one). `max_scan`: events read in one resumed call.
        `on_alert(name, caller_tenant_id)`: told of events with a fault. `resolve_seconds`: the longest wait for one
        answer of `resolve`. `read_seconds`: a read that takes longer ends with what it has; together with two
        `resolve_seconds` it stays below `UpdatesConfig.feed_seconds`."""
        self._store, self._resolve = store, resolve
        self._window, self._page, self._max_scan = window, page, max_scan
        self._look_back = max(window, 10 * window if max_look_back is None else max_look_back)
        self._resolve_seconds, self._read_seconds, self._clock = resolve_seconds, read_seconds, clock
        self._calls, self._alerts, self._lock = BoundedCalls(), Alerts(on_alert), threading.Lock()
        self.resolve_failure_count = 0  # per feed, every event with a fault, per read

    def read(self, principal: Principal, surfaces: Iterable[str], cursor: str | None, limit: int) -> list:
        return self.read_page(principal, surfaces, cursor, limit)[0]

    def read_page(self, principal: Principal, surfaces: Iterable[str], cursor: str | None, limit: int) -> tuple:
        """Return (notifications oldest first, last sequence scanned). With no cursor: the newest `limit` of the
        first backlog (see the module docstring). With a cursor: the next `limit` after it, scanning at most
        `max_scan` events. An `Unresolved` has the position before it. Nothing is left out from the place on where a
        first backlog starts; after a fault or a slow look-up it can start later than a healthy one (`_start`)."""
        tenant, wanted, end = principal.tenant_id, frozenset(surfaces), self._clock() + self._read_seconds
        if cursor is None:
            left, position = self._backlog(principal)
            newest: deque = deque()
            while left and len(newest) < limit:  # newest first, so no more is looked up than is shown
                n = self._notification(tenant, wanted, left.pop())
                if n is not None:
                    newest.appendleft(n)
                if isinstance(n, Unresolved) or self._clock() > end:
                    break
            cursor = self._start(tenant, wanted, left, limit - len(newest))
            if cursor is None:  # nothing older belongs to the backlog
                undecided = newest and isinstance(newest[0], Unresolved)
                return list(newest), newest[0].seq - 1 if undecided else position
        position, found, budget = int(cursor), [], self._max_scan
        while budget > 0:
            size = min(self._page, budget)
            events, before = self._store.read(tenant, after_sequence=position, limit=size), position
            for event in events:
                budget -= 1
                n = self._notification(tenant, wanted, event)
                if isinstance(n, Unresolved):
                    return found + [n], position
                sequence = event.get("sequence") if isinstance(event, dict) else None
                if type(sequence) is int:  # without one the position stays; a later event moves it past
                    position = sequence
                if n is not None:
                    found.append(n)
                if len(found) >= limit or self._clock() > end:
                    return found, position
            if len(events) < size or position == before:  # no way forward: reading again returns the same page
                break
        return found, position

    def _backlog(self, principal: Principal) -> tuple:
        """The newest `window` events that are neither the stream's own audit nor a notice for other people, oldest first,
        and the last sequence scanned. Reads backwards a page at a time and never further than the look-back bound."""
        tenant = principal.tenant_id
        end = int(self._store.last_sequence(tenant))
        floor = max(0, end - self._look_back)
        kept, high, position = deque(), end, floor
        while high > floor and len(kept) < self._window:
            low = max(floor, high - min(self._page, 1000))  # 1000: the store's own cap on one read
            chunk = []
            for event in self._store.read(tenant, after_sequence=low, limit=high - low):
                sequence = event.get("sequence") if isinstance(event, dict) else None
                if type(sequence) is int:
                    if sequence > high:  # past a gap in the sequences: a later page already had it
                        continue
                    position = max(position, sequence)
                if not _own_audit(tenant, event) and not _for_others(principal, event):
                    chunk.append(event)
            kept.extendleft(reversed(chunk[-(self._window - len(kept)):]))
            high = low
        return kept, position

    def _start(self, tenant: str, wanted: frozenset, events, count: int) -> int | None:
        """The position before the newest `count` of `events` that can be a notification, or before all of them when
        there are fewer. None: there is not one. Nobody is asked, so an event that turns out to be for nobody counts
        too, and the backlog can hold fewer items than a healthy one. What is older is neither looked up nor counted."""
        start = None
        for event in reversed(events):
            if count <= 0:
                break
            try:
                if event.get("tenant_id") == tenant and self._shape(wanted, event) is None:
                    continue
                start, count = event["sequence"] - 1, count - 1
            except Exception as exc:  # it can never be read, so it holds nobody up, but is not silent
                self._resolve_failed(tenant, exc)
        return start

    def _notification(self, tenant: str, wanted: frozenset, event: dict) -> Notification | Unresolved | None:
        try:
            return self._build(tenant, wanted, event)
        except Exception as exc:  # one event that cannot be read never stalls the feed, but is not silent
            self._resolve_failed(tenant, exc)
            return None

    def _build(self, tenant: str, wanted: frozenset, event: dict) -> Notification | Unresolved | None:
        if event.get("tenant_id") != tenant:  # a store fault: pass on no content, the stream drops and counts it
            return Notification(id="foreign", tenant_id=str(event.get("tenant_id")), surface="inbox",
                                kind="item_updated", ref_type="thread", ref_id="thr_0", seq=event.get("sequence"))
        shape = self._shape(wanted, event)
        if shape is None:
            return None
        if event.get("type") == NOTICE_SENT:  # it says all of it: nothing to look up
            return Notification(tenant_id=tenant, seq=event["sequence"], **shape)
        try:
            target = self._calls.run((tenant, "resolve"), self._resolve_seconds, self._resolve, tenant, event)
        except Exception as exc:
            self._resolve_failed(tenant, exc)
            return Unresolved(event["sequence"], asked=not isinstance(exc, NotAsked))
        if target is None:
            return None
        return Notification(id=event["event_id"], tenant_id=event["tenant_id"], ref_id=target.ref_id,
                            seq=event["sequence"], params=dict(target.params), **shape,
                            audience_subjects=target.audience_subjects, audience_roles=target.audience_roles)

    @staticmethod
    def _shape(wanted: frozenset, event: dict) -> dict | None:
        """What the event itself says of its notification, or None when it is none for these surfaces."""
        if type(event.get("sequence")) is not int:
            raise TypeError("event without a usable sequence")
        if event.get("type") == NOTICE_SENT:
            return _agent_notice(event) if "agents" in wanted else None
        subject = event.get("subject") or {}
        entity = subject.get("entity")
        mapped = ENTITIES.get(entity) if isinstance(entity, str) else None
        if mapped is None or mapped[0] not in wanted:
            return None
        surface, ref_type = mapped
        type_ = event.get("type", "")
        if type_ == APPROVAL_REQUESTED:
            kind, change, severity = "approval_needed", "updated", "attention"
        else:
            domain, _, verb = type_.partition(".")
            if domain != entity or verb not in VERBS:
                return None
            (kind, change), severity = VERBS[verb], "info"
        return {"surface": surface, "ref_type": ref_type, "kind": kind, "change": change, "severity": severity,
                "entity": entity}

    def _resolve_failed(self, tenant: str, error: Exception) -> None:
        with self._lock:
            self.resolve_failure_count += 1
        # the type only: the error's text may name a record
        log.error("agui alert name=resolve_failed tenant=%s error=%s", tenant, type(error).__name__)
        self._alerts.send("resolve_failed", tenant)
