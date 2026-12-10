"""Transactional outbox for a Seshna service store, its relay and consumer de-duplication (record-ownership.md
sections 3.2 and 4; PLT-038). In-memory fake: a real store does the same in one database transaction.

- The record and its outbox row commit together or not at all.
- The relay takes rows still pending (never "after the last id sent") and marks one sent only after the sink
  acknowledged it; the sink must append idempotently on `event_id` (the events MemoryStore does).
- Delivery is at least once; consumers drop an `event_id` they have already handled."""
from __future__ import annotations

import copy
import threading
from contextlib import contextmanager
from typing import Callable, Iterator, Protocol

from .owners import check_write


class EventSink(Protocol):
    def append(self, event: dict) -> dict: ...


class _Tx:
    def __init__(self, service: str) -> None:
        self.service, self.records, self.events = service, {}, []

    def put(self, fact_id: str, key: str, value: dict) -> None:
        check_write(fact_id, self.service)  # one writer per fact, checked on every write
        self.records[(fact_id, key)] = copy.deepcopy(value)

    def emit(self, event: dict) -> None:
        if not isinstance(event.get("event_id"), str) or not event["event_id"]:
            raise ValueError("an outbox event needs its event_id at write time")
        self.events.append(copy.deepcopy(event))


class ServiceStore:
    """One Seshna service's store: its records plus its outbox table."""

    def __init__(self, service: str) -> None:
        self.service = service
        self._lock = threading.Lock()
        self.records: dict[tuple[str, str], dict] = {}
        self.outbox: list[dict] = []  # {"event": ..., "status": "pending" | "sent"}

    @contextmanager
    def transaction(self) -> Iterator[_Tx]:
        tx = _Tx(self.service)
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


def relay(store: ServiceStore, sink: EventSink, on_alert: Callable[[str, str], None]) -> int:
    """Send pending rows in order; returns how many were acknowledged. A failed send leaves that row and every
    later one pending for the next run and raises an alert: it never skips ahead, so per-store order holds."""
    sent = 0
    for row in store.pending():
        try:
            sink.append(copy.deepcopy(row["event"]))
        except Exception as exc:  # the row stays pending; R-OUTBOX ages it
            on_alert("outbox_send_failed", type(exc).__name__)
            break
        store.mark_sent(row)
        sent += 1
    return sent


class Deduplicator:
    """Consumer side: handle each event_id once. A real consumer stores the seen ids with its own effect."""

    def __init__(self, handle: Callable[[dict], None]) -> None:
        self._handle, self._seen = handle, set()

    def __call__(self, event: dict) -> bool:
        eid = event.get("event_id")
        if not isinstance(eid, str) or not eid:
            raise ValueError("event without event_id")
        if eid in self._seen:
            return False
        self._handle(event)
        self._seen.add(eid)
        return True
