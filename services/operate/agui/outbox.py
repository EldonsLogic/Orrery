"""A `NotificationFeed` over the tenant's event stream, the outbox events of ADR-0076 item 7 (OPR-027).

Read-only and a coarse pre-filter only (ADR-0097 item 3): the stream still checks tenant, surface, audience and
shape, and asks the record and field authorizer, for every item.

What an event cannot say comes from `resolve(tenant_id, event) -> Target | None`, supplied by the host: our own
resource id (engine record ids never go on the wire), the audience and the display params. None, or an error, skips
the event; an error, or an event too badly shaped to read, is also counted and passed to `on_alert(name, own tenant
id)`, since that notification is lost for good. Only the error's type is logged. Entities outside the closed
`ENTITIES` table and every other event type are skipped. `agent.notice_sent` (ADR-0169) says all of it by itself: the
people it names were looked up when it was sent.

With no cursor the newest `window` events are looked at. The stream's own audit events share the store (they stay
there; this is a read) and do not count against the window, so reconnecting does not push other users' notifications
out of their first backlog. The look-back is still hard-bounded at `max_look_back` events of any kind: audit events
beyond that bound do push older notifications out (same tenant only).

The store holds every event of the tenant, so most of them are not notifications. `read_page` therefore also says
how far it scanned, and the stream continues from there instead of re-reading the same events on every poll."""
from __future__ import annotations

import logging
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional, Protocol

from .notifications import Notification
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


class OutboxNotificationFeed:
    def __init__(self, store: TenantEventReader, resolve: Callable[[str, dict], Optional[Target]], *,
                 window: int = 1000, page: int = 200, max_scan: int = 1000, on_alert=None,
                 max_look_back: Optional[int] = None):
        """`window`: events, the stream's own audit aside, looked at with no cursor. `max_look_back`: the most events
        of any kind read for that (default ten windows, never below one). `max_scan`: events read in one resumed call.
        `on_alert(name, caller_tenant_id)`: told of every event lost to a fault; must not block."""
        self._store, self._resolve = store, resolve
        self._window, self._page, self._max_scan = window, page, max_scan
        self._look_back = max(window, 10 * window if max_look_back is None else max_look_back)
        self._on_alert, self._lock = on_alert, threading.Lock()
        self.resolve_failure_count = 0  # per feed, every event lost to a fault, per read

    def read(self, principal: Principal, surfaces: Iterable[str], cursor: str | None, limit: int) -> list:
        return self.read_page(principal, surfaces, cursor, limit)[0]

    def read_page(self, principal: Principal, surfaces: Iterable[str], cursor: str | None, limit: int) -> tuple:
        """Return (notifications oldest first, last sequence scanned). With no cursor: the newest `limit` of the
        first backlog (see the module docstring). With a cursor: the next `limit` after it, scanning at most
        `max_scan` events."""
        tenant, wanted = principal.tenant_id, frozenset(surfaces)
        if cursor is None:
            events, position = self._backlog(tenant)
            found = deque(maxlen=limit)
            for event in events:
                n = self._notification(tenant, wanted, event)
                if n is not None:
                    found.append(n)
            return list(found), position
        position, found, budget = int(cursor), [], self._max_scan
        while budget > 0:
            size = min(self._page, budget)
            events, before = self._store.read(tenant, after_sequence=position, limit=size), position
            for event in events:
                budget -= 1
                sequence = event.get("sequence") if isinstance(event, dict) else None
                if type(sequence) is int:  # without one the position stays; a later event moves it past
                    position = sequence
                n = self._notification(tenant, wanted, event)
                if n is not None:
                    found.append(n)
                    if len(found) >= limit:
                        return found, position
            if len(events) < size or position == before:  # no way forward: reading again returns the same page
                break
        return found, position

    def _backlog(self, tenant: str) -> tuple:
        """The newest `window` events that are not the stream's own audit, oldest first, and the last sequence
        scanned. Reads backwards a page at a time and never further than the look-back bound."""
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
                if not _own_audit(tenant, event):
                    chunk.append(event)
            kept.extendleft(reversed(chunk[-(self._window - len(kept)):]))
            high = low
        return kept, position

    def _notification(self, tenant: str, wanted: frozenset, event: dict) -> Notification | None:
        try:
            return self._build(tenant, wanted, event)
        except Exception as exc:  # one event that cannot be read or resolved never stalls the feed, but is not silent
            self._resolve_failed(tenant, exc)
            return None

    def _build(self, tenant: str, wanted: frozenset, event: dict) -> Notification | None:
        if event.get("tenant_id") != tenant:  # a store fault: pass on no content, the stream drops and counts it
            return Notification(id="foreign", tenant_id=str(event.get("tenant_id")), surface="inbox",
                                kind="item_updated", ref_type="thread", ref_id="thr_0", seq=event.get("sequence"))
        if type(event.get("sequence")) is not int:
            raise TypeError("event without a usable sequence")
        if event.get("type") == NOTICE_SENT:
            return self._agent_notice(event) if "agents" in wanted else None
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
        target = self._resolve(tenant, event)
        if target is None:
            return None
        return Notification(id=event["event_id"], tenant_id=event["tenant_id"], surface=surface, kind=kind,
                            ref_type=ref_type, ref_id=target.ref_id, seq=event["sequence"], change=change,
                            severity=severity, params=dict(target.params),
                            audience_subjects=target.audience_subjects, audience_roles=target.audience_roles)

    @staticmethod
    def _agent_notice(event: dict) -> Notification:
        """Its id is the notice's: one that was sent twice, or replaced by what really happened, stays one item."""
        d = event["data"]
        return Notification(id=d["notice_id"], tenant_id=event["tenant_id"], surface="agents", kind=d["kind"],
                            ref_type="agent", ref_id=d["schedule_id"], seq=event["sequence"],
                            severity="attention" if d["kind"] in NEEDS_SOMEBODY else "info",
                            params={"count": str(d["drafts"])} if d["drafts"] else {},
                            audience_subjects=tuple(d["recipients"]))

    def _resolve_failed(self, tenant: str, error: Exception) -> None:
        with self._lock:
            self.resolve_failure_count += 1
        # the type only: the error's text may name a record
        log.error("agui alert name=resolve_failed tenant=%s error=%s", tenant, type(error).__name__)
        if self._on_alert is not None:
            try:
                self._on_alert("resolve_failed", tenant)
            except Exception as exc:  # type only: the chained traceback would carry the first error's text
                log.error("agui alert hook failed error=%s", type(exc).__name__)
