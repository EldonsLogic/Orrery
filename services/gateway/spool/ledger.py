"""PLT-028 slice 2b-2: the in-memory state of 5.2 step 1 and the 5.4 writer queue (gateway-audit-spool.md 2.3).

`Ledger` holds the `usage` mirror, the buffer with its units per tenant, the write-through requests in flight and the
refusal counters. All of it, and the file's state flags, change only under `mutex`. A raise is applied with its check
and undone if the transaction does not commit; a lowering is applied after `COMMIT`. So a reader may overstate usage,
never understate it, and nobody holds `mutex` during an fsync.
"""
from __future__ import annotations

from collections import Counter, deque
import threading
from typing import Any, Callable, Mapping, NamedTuple

from .constants import IN_FLIGHT_CAP, SECURITY_SOURCE_TABLE, USAGE_TOTAL, WRITES_IN_FLIGHT_CAP
from .errors import RecordRefused, SpoolError


class AuditIdsExhausted(SpoolError):
    """Fix round 1, M1 (P, Q-938): `ISSUED_UNUSED_CAP` ids are issued and not used yet; no new one is issued."""


class FifoLock:
    """The 5.4 writer queue. `threading.Lock` promises no order, so a flusher that takes it again at once could pass
    every waiting commit; here `release` hands the lock to the longest waiter."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._held = False
        self._waiters: deque[threading.Lock] = deque()

    def __enter__(self) -> None:
        with self._guard:
            if not self._held:
                self._held = True
                return
            turn = threading.Lock()
            turn.acquire()
            self._waiters.append(turn)
        try:
            turn.acquire()
        except BaseException:  # interrupted while waiting: leave the queue, or pass on a lock handed over meanwhile
            with self._guard:
                waiting = turn in self._waiters
                if waiting:
                    self._waiters.remove(turn)
            if not waiting:
                self.__exit__()
            raise

    def __exit__(self, *_: Any) -> None:
        with self._guard:
            if self._waiters:
                self._waiters.popleft().release()
            else:
                self._held = False

    def locked(self) -> bool:
        return self._held


class Buffered(NamedTuple):
    audit_id: str
    tenant_id: str
    ts: str  # when the request was recorded, not when the batch committed
    fields: Mapping[str, Any]


class Ledger:
    """Entered once per transaction, under the writer lock: leaving it without `committed()` undoes the raises."""

    def __init__(self) -> None:
        self.mutex = threading.Condition(threading.Lock())
        self.units: Counter[tuple[str, str]] = Counter()  # mirror of `usage`
        self.buffer: deque[Buffered] = deque()
        self.buffer_ids: set[str] = set()
        self.buffered: Counter[str] = Counter()  # units per tenant; `len(buffer)` is the file total
        self.in_flight: dict[str, tuple[str, str]] = {}  # audit_id: (tenant, path W or T), 5.4
        self.unclosed = 0  # open rows found at start and not closed, as under `key_missing`
        self.refused: Counter[tuple[str, str, str]] = Counter()  # (tenant, path, reason), since start
        self.written: Counter[tuple[str, str, str]] = Counter()  # the part of `refused` that aggregates recorded
        self.sources: Counter[tuple[str, str]] = Counter()  # S counts not yet written, by (tenant, source digest)
        self.stop_reasons: set[str] = set()  # 4.8
        self.reconciled: set[str] = set()  # audit_ids with a `reconcile` record
        self.issued: set[str] = set()  # Q-925 (a): ids issued in this run and not used yet
        self.reads: dict[str, str] = {}  # audit_id: tenant, of each read that `begin_read` holds (5.4)
        self._took: set[str] = set()  # held reads this transaction took over
        self.unwritten_markers: dict[str, str] = {}  # suffix: reason
        self._undo: list[Callable[[], Any]] = []
        self._settle: list[Callable[[], Any]] = []

    def __enter__(self) -> "Ledger":
        self._undo, self._settle, self._took = [], [], set()
        return self

    def __exit__(self, *_: Any) -> None:
        self._run(self._undo)

    def committed(self) -> None:
        self._undo = []
        self._run(self._settle)

    def on_commit(self, step: Callable[[], Any]) -> None:
        self._settle.append(step)

    def _run(self, steps: list[Callable[[], Any]]) -> None:
        with self.mutex:
            for step in steps:
                step()

    # ---------------------------------------------------------------- the rest is called with `mutex` held
    def add_units(self, tenant_id: str, audit_class: str, delta: int) -> None:
        for tenant in (tenant_id, USAGE_TOTAL):
            self.units[(tenant, audit_class)] += delta
            if not self.units[(tenant, audit_class)]:
                del self.units[(tenant, audit_class)]  # as a `usage` row that reaches 0 (2)

    def raise_units(self, tenant_id: str, audit_class: str, units: int) -> None:
        self.add_units(tenant_id, audit_class, units)
        self._undo.append(lambda: self.add_units(tenant_id, audit_class, -units))

    def count(self, tenant_id: str, path: str, reason: str, source: str | None = None) -> None:
        """One refusal. Sources beyond the table's size are not kept apart: they count in the aggregate's `other`."""
        self.refused[(tenant_id, path, reason)] += 1
        if source is not None and ((tenant_id, source) in self.sources or len(self.sources) < SECURITY_SOURCE_TABLE):
            self.sources[(tenant_id, source)] += 1

    def check_issued(self, audit_id: str) -> None:
        """Q-925 (a): only an id that this file issued in this run and that is not used yet."""
        if audit_id not in self.issued:
            raise RecordRefused("audit_id was not issued by this spool file in this run, or is used already")

    def spend(self, audit_id: str) -> None:
        """Q-925 (a), inside a transaction: the id is used once it commits; a rollback gives it back ((P), Q-938)."""
        self.check_issued(audit_id)
        self.issued.discard(audit_id)
        self._undo.append(lambda: self.issued.add(audit_id))

    def take_read(self, audit_id: str, tenant_id: str) -> bool:
        """Inside a transaction (TX3, TX12): take over the read that `begin_read` holds for this id and tenant, if
        any; a rollback gives it back. Its place stays counted until the commit frees it (`free_place`)."""
        if self.reads.get(audit_id) != tenant_id:
            return False
        del self.reads[audit_id]
        self._took.add(audit_id)
        self._undo.append(lambda: self.reads.__setitem__(audit_id, tenant_id))
        return True

    def end_read(self, audit_id: str, tenant_id: str) -> None:
        """A held read is over: it holds no place any more. Nothing happens for an id it does not hold, so a TX3 in
        its transaction keeps its own place."""
        if self.reads.get(audit_id) == tenant_id:
            del self.reads[audit_id]
            self.free_place(audit_id, tenant_id)

    def free_place(self, audit_id: str, tenant_id: str) -> None:
        if self.in_flight.get(audit_id) == (tenant_id, "T"):
            del self.in_flight[audit_id]

    def claim(self, audit_id: str, tenant_id: str, path: str) -> str | None:
        """5.4: take one of the tenant's 8 places, or return the refusal reason. A place is freed by the outcome."""
        if audit_id in self.in_flight or audit_id in self.buffer_ids:
            raise RecordRefused(f"audit_id {audit_id!r} is already in use")
        if sum(tenant == tenant_id for tenant, _ in self.in_flight.values()) >= IN_FLIGHT_CAP:
            return "in_flight_cap"
        if path == "W" and sum(kind == "W" for _, kind in self.in_flight.values()) >= WRITES_IN_FLIGHT_CAP:
            return "writes_in_flight_cap"  # (P) slice 2b-7: bounds the outcomes that 4.2 keeps in memory
        self.in_flight[audit_id] = (tenant_id, path)
        return None

    def claim_in_transaction(self, audit_id: str, tenant_id: str, path: str) -> str | None:
        if path == "T" and audit_id in self._took and self.in_flight.get(audit_id) == (tenant_id, "T"):
            return None  # counted since `begin_read`
        reason = self.claim(audit_id, tenant_id, path)
        if reason is None:
            self._undo.append(lambda: self.in_flight.pop(audit_id, None))
        return reason

    def held(self) -> int:
        """Open rows: each belongs to a write in flight, or was found at start and not closed."""
        return self.unclosed + sum(path == "W" for _, path in self.in_flight.values())

    def enqueue(self, record: Buffered) -> None:
        self.buffer.append(record)
        self.buffer_ids.add(record.audit_id)
        self.buffered[record.tenant_id] += 1

    def dequeue(self, count: int) -> None:
        for _ in range(count):
            record = self.buffer.popleft()
            self.buffer_ids.discard(record.audit_id)
            self.buffered[record.tenant_id] -= 1
            if not self.buffered[record.tenant_id]:
                del self.buffered[record.tenant_id]
