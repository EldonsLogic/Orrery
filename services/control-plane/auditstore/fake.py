"""In-memory `AuditStore` for tests (SEC-030). Real SHA-256 chain, head anchor kept apart from the events,
one lock for atomic appends. Not durable and not for production: SEC-008 builds the real store."""
from __future__ import annotations

import threading
from typing import Any, Mapping

from .ports import (
    GENESIS_HASH,
    AuditEvent,
    AuditWriteError,
    canonical_payload,
    check_tenant_id,
    event_hash,
    verify_chain,
)


class FakeAuditStore:
    __slots__ = ("_lock", "_events", "_heads", "_fail_next")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, list[AuditEvent]] = {}
        self._heads: dict[str, tuple[int, str]] = {}  # tenant -> (count, head hash), the anchor
        self._fail_next: str | None = None

    def fail_next_write(self, point: str = "before_row") -> None:
        """Test hook: the next append fails at `point` ("before_row" or "after_row", the row written but not the
        anchor). Either way it raises `AuditWriteError` and rolls back, as a real store's transaction must."""
        if point not in ("before_row", "after_row"):
            raise ValueError(f"unknown fault point {point!r}")
        with self._lock:
            self._fail_next = point

    def append(self, tenant_id: str, payload: Mapping[str, Any]) -> AuditEvent:
        with self._lock:  # an armed fault applies to exactly this call, whatever happens next
            fault, self._fail_next = self._fail_next, None
        tenant_id = check_tenant_id(tenant_id)
        body = canonical_payload(payload)
        with self._lock:
            events = self._events.get(tenant_id, [])
            head = self._heads.get(tenant_id)
            count = verify_chain(tenant_id, events, head)
            prev = head[1] if head is not None else GENESIS_HASH
            event = AuditEvent(tenant_id, count, prev, body, event_hash(tenant_id, count, prev, body))
            if fault == "before_row":
                raise AuditWriteError("the audit write did not complete")
            self._events[tenant_id] = [*events, event]
            if fault == "after_row":
                self._events[tenant_id] = events  # roll back the row: nothing is left behind
                raise AuditWriteError("the audit write did not complete")
            self._heads[tenant_id] = (count + 1, event.event_hash)
            return event

    def read(self, tenant_id: str) -> tuple[AuditEvent, ...]:
        tenant_id = check_tenant_id(tenant_id)
        with self._lock:
            events = tuple(self._events.get(tenant_id, ()))
            verify_chain(tenant_id, events, self._heads.get(tenant_id))
            return events

    def verify(self, tenant_id: str) -> int:
        tenant_id = check_tenant_id(tenant_id)
        with self._lock:
            return verify_chain(tenant_id, self._events.get(tenant_id, []), self._heads.get(tenant_id))


class FakeTamperer:
    """Test-only: edits the fake's event lists below the port. The head anchor is left alone except through
    `set_anchor` and `drop_anchor`."""

    def __init__(self, store: FakeAuditStore) -> None:
        self._store = store

    def _list(self, tenant_id: str) -> list[AuditEvent]:
        return self._store._events.setdefault(tenant_id, [])

    def replace(self, tenant_id: str, index: int, event: AuditEvent) -> None:
        self._list(tenant_id)[index] = event

    def remove(self, tenant_id: str, index: int) -> None:
        del self._list(tenant_id)[index]

    def swap(self, tenant_id: str, i: int, j: int) -> None:
        events = self._list(tenant_id)
        events[i], events[j] = events[j], events[i]

    def move(self, from_tenant: str, index: int, to_tenant: str) -> None:
        self._list(to_tenant).append(self._list(from_tenant).pop(index))

    def append_row(self, tenant_id: str, event: AuditEvent) -> None:
        self._list(tenant_id).append(event)

    def drop_anchor(self, tenant_id: str) -> None:
        self._store._heads.pop(tenant_id, None)

    def set_anchor(self, tenant_id: str, count: int, head_hash: str) -> None:
        self._store._heads[tenant_id] = (count, head_hash)

    def fail_next_append(self, point: str) -> None:
        self._store.fail_next_write(point)
