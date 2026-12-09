"""A `NotificationFeed` over the tenant's event stream, the outbox events of ADR-0076 item 7 (OPR-027).

Read-only and a coarse pre-filter only (ADR-0097 item 3): the stream still checks tenant, surface, audience and
shape, and asks the record and field authorizer, for every item.

What an event cannot say comes from `resolve(tenant_id, event) -> Target | None`, supplied by the host: our own
resource id (engine record ids never go on the wire), the audience and the display params. None, or an error, skips
the event. Entities outside the closed `ENTITIES` table and every other event type are skipped.

The store holds every event of the tenant, so most of them are not notifications. `read_page` therefore also says
how far it scanned, and the stream continues from there instead of re-reading the same events on every poll."""
from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional, Protocol

from .notifications import Notification
from .ports import Principal

log = logging.getLogger("agui")
# event entity -> surface. The entity name is also the notification's ref_type.
ENTITIES = {"card": "board", "task": "board", "thread": "inbox",
            "leave_request": "hr", "employee": "hr", "expense": "hr"}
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
                 window: int = 1000, page: int = 200, max_scan: int = 1000):
        """`window`: events looked back over with no cursor. `max_scan`: events read in one resumed call."""
        self._store, self._resolve = store, resolve
        self._window, self._page, self._max_scan = window, page, max_scan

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
            events = self._store.read(tenant, after_sequence=position, limit=size)
            for event in events:
                position = event["sequence"]
                budget -= 1
                n = self._notification(tenant, wanted, event)
                if n is not None:
                    found.append(n)
                    if cursor is not None and len(found) >= limit:
                        return list(found), position
            if len(events) < size:
                break
        return list(found), position

    def _notification(self, tenant: str, wanted: frozenset, event: dict) -> Notification | None:
        if event.get("tenant_id") != tenant:  # a store fault: pass on no content, the stream drops and counts it
            return Notification(id="foreign", tenant_id=str(event.get("tenant_id")), surface="inbox",
                                kind="item_updated", ref_type="thread", ref_id="thr_0", seq=event["sequence"])
        subject = event.get("subject") or {}
        entity = subject.get("entity")
        surface = ENTITIES.get(entity)
        if surface is None or surface not in wanted:
            return None
        type_ = event.get("type", "")
        if type_ == APPROVAL_REQUESTED:
            kind, change, severity = "approval_needed", "updated", "attention"
        else:
            domain, _, verb = type_.partition(".")
            if domain != entity or verb not in VERBS:
                return None
            (kind, change), severity = VERBS[verb], "info"
        try:
            target = self._resolve(tenant, event)
            if target is None:
                return None
            return Notification(id=event["event_id"], tenant_id=event["tenant_id"], surface=surface, kind=kind,
                                ref_type=entity, ref_id=target.ref_id, seq=event["sequence"], change=change,
                                severity=severity, params=dict(target.params),
                                audience_subjects=target.audience_subjects, audience_roles=target.audience_roles)
        except Exception:  # one record that cannot be resolved never stalls the feed
            log.exception("agui outbox feed could not resolve an event")
            return None
