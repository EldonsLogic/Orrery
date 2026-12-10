"""Transactional outbox for a Seshna service store, its relay and consumer de-duplication (record-ownership.md
sections 3.2 and 4; PLT-038). In-memory fake: a real store does the same in one database transaction.

- One store per Seshna service and tenant; every event names that tenant, and the relay checks it again.
- The record and its outbox row commit together or not at all.
- The relay takes rows still pending (never "after the last id sent") and marks one sent only after the sink
  acknowledged it; the sink must append idempotently on `event_id` (the events MemoryStore does). Dead letters
  for an event the sink rejects for good are R-OUTBOX work, not built here.
- Delivery is at least once; consumers drop a (tenant, `event_id`) they have already handled."""
from __future__ import annotations

import copy
import threading
from contextlib import contextmanager
from typing import Callable, Iterator, Protocol

from .owners import check_write


class EventSink(Protocol):
    def append(self, event: dict) -> dict: ...


class _Tx:
    def __init__(self, service: str, tenant_id: str) -> None:
        self.service, self.tenant_id, self.records, self.events = service, tenant_id, {}, []

    def put(self, fact_id: str, key: str, value: dict) -> None:
        check_write(fact_id, self.service)  # one writer per fact, checked on every write
        self.records[(fact_id, key)] = copy.deepcopy(value)

    def emit(self, event: dict) -> None:
        if not isinstance(event.get("event_id"), str) or not event["event_id"]:
            raise ValueError("an outbox event needs its event_id at write time")
        if event.get("tenant_id") != self.tenant_id:
            raise ValueError("an outbox event must name the store's tenant")
        self.events.append(copy.deepcopy(event))


class ServiceStore:
    """One Seshna service's store for one tenant: its records plus its outbox table."""

    def __init__(self, service: str, tenant_id: str) -> None:
        if not service.startswith("seshna.") or not isinstance(tenant_id, str) or not tenant_id:
            raise ValueError("a service store belongs to one Seshna service and one tenant")
        self.service, self.tenant_id = service, tenant_id
        self._lock = threading.Lock()
        self.records: dict[tuple[str, str], dict] = {}
        self.outbox: list[dict] = []  # {"event": ..., "status": "pending" | "sent"}

    @contextmanager
    def transaction(self) -> Iterator[_Tx]:
        tx = _Tx(self.service, self.tenant_id)
        yield tx  # an exception here leaves neither the record nor its event
        with self._lock:
            ids = [e["event_id"] for e in tx.events]
            if len(set(ids)) != len(ids) or set(ids) & {r["event"]["event_id"] for r in self.outbox}:
                raise ValueError("event_id already used in this outbox")  # nothing of the transaction commits
            self.records.update(tx.records)
            self.outbox.extend({"event": e, "status": "pending"} for e in tx.events)

    def pending(self) -> list[dict]:
        with self._lock:
            return [r for r in self.outbox if r["status"] == "pending"]

    def mark_sent(self, row: dict) -> None:
        with self._lock:
            row["status"] = "sent"


def relay(store: ServiceStore, sink: EventSink, on_alert: Callable[[str, dict], None]) -> int:
    """Send pending rows in order; returns how many were acknowledged. A failed send, or a row of another tenant,
    leaves that row and every later one pending for the next run and raises an alert naming service and tenant:
    it never skips ahead, so per-store order holds."""
    sent = 0
    for row in store.pending():
        detail = {"service": store.service, "tenant_id": store.tenant_id}
        if row["event"].get("tenant_id") != store.tenant_id:
            on_alert("outbox_wrong_tenant", detail)
            break
        try:
            sink.append(copy.deepcopy(row["event"]))
        except Exception as exc:  # the row stays pending; R-OUTBOX ages it
            on_alert("outbox_send_failed", {**detail, "error": type(exc).__name__})
            break
        store.mark_sent(row)
        sent += 1
    return sent


class Deduplicator:
    """Consumer side: handle each (tenant, event_id) once, one at a time. A real consumer stores the seen ids with
    its own effect, in the same transaction."""

    def __init__(self, handle: Callable[[dict], None]) -> None:
        self._handle, self._seen, self._lock = handle, set(), threading.Lock()

    def __call__(self, event: dict) -> bool:
        eid, tenant = event.get("event_id"), event.get("tenant_id")
        if not all(isinstance(x, str) and x for x in (eid, tenant)):
            raise ValueError("event without event_id or tenant_id")
        with self._lock:
            if (tenant, eid) in self._seen:
                return False
            self._handle(event)
            self._seen.add((tenant, eid))
            return True
