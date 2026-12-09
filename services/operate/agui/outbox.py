"""A `NotificationFeed` over the tenant's event stream, the outbox events of ADR-0076 item 7 (OPR-027).

Read-only and a coarse pre-filter only (ADR-0097 item 3): the stream still checks tenant, surface, audience and
shape, and asks the record and field authorizer, for every item.

What an event cannot say comes from `resolve(tenant_id, event) -> Target | None`, supplied by the host: our own
resource id (engine record ids never go on the wire), the audience and the display params. None, or an error, skips
the event; an error, or an event too badly shaped to read, is also counted and passed to `on_alert(name, own tenant
id)`, since that notification is lost for good. Only the error's type is logged. Entities outside the closed
`ENTITIES` table and every other event type are skipped.

With no cursor only the last `window` events are looked at, and the stream's own audit events share the store, so one
user reconnecting in a loop can push real notifications out of other users' first backlog (same tenant only). A real
feed must not count those against the window (OPR-027).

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


class TenantEventReader(Protocol):
    """The two reads the feed needs from the event store (`evstream.MemoryStore` has both)."""

    def read(self, tenant_id: str, after_sequence: int = 0, limit: int = 100) -> list: ...

    def last_sequence(self, tenant_id: str) -> int: ...


@dataclass(frozen=True)
class Target:
    ref_id: str
    audience_subjects: tuple = ()
    audience_roles: tuple = ()
    params: dict = field(default_factory=dict)


class OutboxNotificationFeed:
    def __init__(self, store: TenantEventReader, resolve: Callable[[str, dict], Optional[Target]], *,
                 window: int = 1000, page: int = 200, max_scan: int = 1000, on_alert=None):
        """`window`: events looked back over with no cursor. `max_scan`: events read in one resumed call.
        `on_alert(name, caller_tenant_id)`: told of every event lost to a fault; must not block."""
        self._store, self._resolve = store, resolve
        self._window, self._page, self._max_scan = window, page, max_scan
        self._on_alert, self._lock = on_alert, threading.Lock()
        self.resolve_failure_count = 0  # per feed, every event lost to a fault, per read

    def read(self, principal: Principal, surfaces: Iterable[str], cursor: str | None, limit: int) -> list:
        return self.read_page(principal, surfaces, cursor, limit)[0]

    def read_page(self, principal: Principal, surfaces: Iterable[str], cursor: str | None, limit: int) -> tuple:
        """Return (notifications oldest first, last sequence scanned). With no cursor: the newest `limit` of the
        last `window` events. With a cursor: the next `limit` after it, scanning at most `max_scan` events."""
        tenant, wanted = principal.tenant_id, frozenset(surfaces)
        if cursor is None:
            position = max(0, int(self._store.last_sequence(tenant)) - self._window)
            found, budget = deque(maxlen=limit), self._window
        else:
            position, found, budget = int(cursor), deque(), self._max_scan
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
                    if cursor is not None and len(found) >= limit:
                        return list(found), position
            if len(events) < size or position == before:  # no way forward: reading again returns the same page
                break
        return list(found), position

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
