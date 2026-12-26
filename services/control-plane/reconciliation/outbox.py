"""Transactional outbox for a Seshna service store, its relay and consumer de-duplication (record-ownership.md
sections 3.2 and 4; PLT-038). In-memory fake: a real store does the same in one database transaction.

- One store per Seshna service and tenant; every event names that tenant, and the relay checks it again.
- The record and its outbox row commit together or not at all.
- The relay takes rows still pending (never "after the last id sent") and marks one sent only after the sink
  acknowledged it; the sink must append idempotently on `event_id` (the events MemoryStore does).
- Order holds per record (section 4.4). An event the sink answers with one of its codes holds up the later events of its
  own record and no other. `STORE_CODES` says which codes refuse it for good: after `MAX_REFUSALS` of them it is a dead
  letter and still holds its record up, until `requeue` puts it back in its old place. Under every other code it waits
  without limit and is sent again at each run, with an alert each time; R-OUTBOX reports it once it waits too long.
- A person releases a dead letter (`requeue`); dropping one takes two (`ask_drop`, then `drop` by another person), and
  then its record goes on without it. The wish has no time limit; any person may take it back (`cancel_drop`). An event
  whose cause was dropped can be dropped the same way. For any other waiting event there is no way out by hand: a cause
  that no store knows, a store check that fails each time or a code nobody has sorted needs a correction there, and
  until then its record waits and every run of the relay alerts.
- Each act writes its entry in the audit log first (record-ownership.md section 8 point 11). Nothing here checks a
  right: the caller (the staff screen, plan row PLT-019) takes the person from the verified staff session, checks the
  support grant and that two ids are not two accounts of one human.
- Any other fault is one of the event store, not of the event: the run ends, every row stays as it is and the next
  run tries again. So an event that always makes the store fail without a refusal code holds up the whole outbox: the
  alert names it, and `outbox_check.py` (R-OUTBOX) reports what waits too long.
- Delivery is at least once; consumers drop a (tenant, `event_id`) they have already handled."""
from __future__ import annotations

import copy
import re
import threading
import time
from contextlib import contextmanager
from typing import Callable, Iterable, Iterator, Protocol

from .owners import check_write, person_ok


PENDING, SENT, DEAD, DROPPED = "pending", "sent", "dead", "dropped"
# The event store answers with one of its error codes (services/blueprint/events/evstream/errors.py).
REFUSAL = re.compile(r"EVS-[A-Z]+-[0-9]{3}")
CAUSE_NOT_STORED = "EVS-CAUSE-001"
# What each code says about the event. REFUSED: the event itself breaks a rule, so the same event gets the same answer
# each time. HELD: the event may be right, so it waits, holds up its own record and uses no try. A code that has no row
# here is HELD too, and a test asks for its row.
REFUSED, HELD = "refused", "held"
STORE_CODES = {
    "EVS-ENV-001": REFUSED,  # breaks the envelope schema
    "EVS-TYPE-001": REFUSED,  # a type the registry does not have
    "EVS-DATA-001": REFUSED,  # breaks the data schema of its type
    "EVS-DATA-002": REFUSED,  # too large
    "EVS-DATA-003": REFUSED,  # nested too deep
    "EVS-DATA-004": REFUSED,  # a whole record
    "EVS-DATA-005": REFUSED,  # not plain JSON
    "EVS-DATA-006": REFUSED,  # personal data that does not belong in it
    "EVS-SUBJ-001": REFUSED,  # no subject
    "EVS-TRACE-001": REFUSED,  # no trace of the model
    "EVS-TENANT-001": REFUSED,  # a tenant id inside its data
    "EVS-TENANT-002": REFUSED,  # the wrong scope for its type
    "EVS-SEQ-001": REFUSED,  # sets its own sequence
    "EVS-FIELD-001": REFUSED,  # sets a field only the platform sets
    "EVS-DUP-001": REFUSED,  # its id belongs to another tenant's event
    "EVS-DUP-002": REFUSED,  # its id belongs to an event with other content
    "EVS-CAUSE-002": REFUSED,  # names itself as its cause
    CAUSE_NOT_STORED: HELD,  # its cause may still wait in this or another outbox
    "EVS-ENV-002": HELD,  # the store's own check failed ("not an object" cannot be: the relay sends one)
    "EVS-TYPE-002": HELD,  # a warning
    "EVS-CLASS-001": HELD,  # a warning
    "EVS-READ-001": HELD,  # answers a read
    "EVS-SEQ-002": HELD,  # answers a check of the stream, as the next two do
    "EVS-SEQ-003": HELD,
    "EVS-TENANT-003": HELD,
}
# Refused for good this often, an event is a dead letter: the rule and the number of the engine outbox
# (record-ownership.md 3.1 rule 5, `_MAX_DELIVERY_ATTEMPTS`). The tries are runs of the relay: with one run a minute, an
# event is dead four minutes after its first refusal. An event store that learns a new type later than that after its
# producer makes dead letters, which `requeue` releases.
MAX_REFUSALS = 5


# `AuditStore.append` (`auditstore`): takes the tenant and the entry, and raises when it could not write it. It must
# give up by itself, because this outbox sends nothing while an act waits for it.
Audit = Callable[[str, dict], object]


class EventSink(Protocol):
    def append(self, event: dict) -> dict: ...  # the stored event, with its sequence


class OutboxBusy(Exception):
    """The relay sends right now, or another person acts: nothing was done, try again."""


class CauseNotDropped(ValueError):
    """The event waits for a cause that no outbox given here has dropped: the cause can still come, so it stays."""


class BadAcknowledgement(Exception):
    """The sink did not answer with this event, this tenant and a sequence: whether it stored the event is unknown."""


def _record(event: dict) -> tuple[str, str]:
    """The record an event is about (`subject`, contracts/events.md); an event without one is a record of its own."""
    subject = event.get("subject")
    if subject is None:
        return "", event["event_id"]
    names = (subject.get("entity"), subject.get("id")) if isinstance(subject, dict) else (None, None)
    if not all(isinstance(x, str) and x for x in names):
        raise ValueError("the subject of an outbox event must name its record")
    return names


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

    def __init__(self, service: str, tenant_id: str, clock: Callable[[], int] = lambda: int(time.time())) -> None:
        if not service.startswith("seshna.") or not isinstance(tenant_id, str) or not tenant_id:
            raise ValueError("a service store belongs to one Seshna service and one tenant")
        self.service, self.tenant_id = service, tenant_id
        self._lock, self._clock = threading.Lock(), clock
        self.relaying = threading.Lock()  # one relay at a time, as the engine outbox: two could pass each other
        self.records: dict[tuple[str, str], dict] = {}
        self.outbox: list[dict] = []  # in the order written; the keys of a row are in `transaction`

    @contextmanager
    def transaction(self) -> Iterator[_Tx]:
        tx = _Tx(self.service, self.tenant_id)
        yield tx  # an exception here leaves neither the record nor its event
        with self._lock:
            ids = [e["event_id"] for e in tx.events]
            if len(set(ids)) != len(ids) or set(ids) & {r["event"]["event_id"] for r in self.outbox}:
                raise ValueError("event_id already used in this outbox")  # nothing of the transaction commits
            now = self._clock()
            # before the first write: an event that cannot be written stops its record too
            rows = [{"event": e, "record": _record(e), "status": PENDING, "written_at": now, "refusals": 0,
                     "reason": None, "drop_asked_by": None} for e in tx.events]
            self.records.update(tx.records)
            self.outbox.extend(rows)

    def pending(self) -> list[dict]:
        with self._lock:
            return [r for r in self.outbox if r["status"] == PENDING]

    def unsent(self) -> list[dict]:
        with self._lock:
            return [r for r in self.outbox if r["status"] in (PENDING, DEAD)]

    def report(self) -> list[dict]:
        """Every unsent row without its event: all that R-OUTBOX reads."""
        return [{"tenant_id": r["event"].get("tenant_id"), "event_id": r["event"]["event_id"], "status": r["status"],
                 "written_at": r.get("written_at"), "reason": r.get("reason"), "dead_at": r.get("dead_at")}
                for r in self.unsent()]

    def mark_sent(self, row: dict) -> None:
        with self._lock:
            row["status"] = SENT

    def refuse(self, row: dict, reason: str) -> bool:
        """Note the event store's code. One that refuses the event for good uses up a try, and the last one makes the
        row a dead letter. True when it did."""
        with self._lock:
            if row["reason"] != reason:
                row.update(reason=reason, drop_asked_by=None)  # a wish to drop holds for the reason it was asked under
            if STORE_CODES.get(reason) != REFUSED:
                return False
            row["refusals"] += 1
            if row["refusals"] < MAX_REFUSALS:
                return False
            row.update(status=DEAD, dead_at=self._clock())
            return True

    def requeue(self, event_id: str, person_id: str, audit: Audit) -> None:
        """Send a dead letter again, in its old place, before the later events of its record."""
        self._by_hand("outbox.event_released", event_id, person_id, audit, lambda row: row["status"] == DEAD,
                      {"status": PENDING, "refusals": 0, "reason": None, "dead_at": None, "drop_asked_by": None})

    def ask_drop(self, event_id: str, person_id: str, audit: Audit, others: Iterable[ServiceStore] = ()) -> None:
        """Ask that an event is never sent: a dead letter, or an event that waits for a cause that was dropped. Nothing
        changes until a second person agrees (`drop`). `others` are the tenant's other outboxes, where the cause may
        have been dropped."""
        others = list(others)
        self._by_hand("outbox.drop_asked", event_id, person_id, audit, lambda row: self._droppable(row, others)
                      and row["drop_asked_by"] is None, {"drop_asked_by": person_id})

    def cancel_drop(self, event_id: str, person_id: str, audit: Audit) -> None:
        """Take back the wish to drop an event, one's own or another person's."""
        self._by_hand("outbox.drop_cancelled", event_id, person_id, audit, lambda row: row["status"] in (PENDING, DEAD)
                      and row["drop_asked_by"] is not None, {"drop_asked_by": None})

    def drop(self, event_id: str, person_id: str, audit: Audit, others: Iterable[ServiceStore] = ()) -> None:
        """The second person agrees: the event is never sent and the later ones of its record go on. Its row stays."""
        others = list(others)
        self._by_hand("outbox.event_dropped", event_id, person_id, audit, lambda row: self._droppable(row, others)
                      and row["drop_asked_by"] not in (None, person_id), {"status": DROPPED, "dropped_by": person_id})

    def was_dropped(self, event_id: str | None) -> bool:
        with self._lock:
            return any(r["status"] == DROPPED and r["event"]["event_id"] == event_id for r in self.outbox)

    def _droppable(self, row: dict, others: list[ServiceStore]) -> bool:
        if any(store.tenant_id != self.tenant_id for store in others):
            raise ValueError("outbox of another tenant")
        if row["status"] != PENDING or row["reason"] != CAUSE_NOT_STORED:
            return row["status"] == DEAD
        if not any(store.was_dropped(row["event"].get("causation_id")) for store in (self, *others)):
            raise CauseNotDropped("the cause this event waits for was not dropped")
        return True

    def _by_hand(self, action: str, event_id: str, person_id: str, audit: Audit, allowed: Callable[[dict], bool],
                 change: dict) -> None:
        """One act of a person. Its entry comes first, so a crash can leave an entry without its act, never an act
        without its entry. It takes the relay's place, so no event is on its way while it is dropped and nothing else
        changes a row."""
        if not person_ok(person_id):
            raise ValueError("an act by hand needs the id of the person who does it")
        if not self.relaying.acquire(blocking=False):
            raise OutboxBusy("the outbox is in use: try again")
        try:
            with self._lock:
                row = next((r for r in self.outbox if r["event"]["event_id"] == event_id), None)
            if row is None or not allowed(row):
                raise ValueError(f"{action} is not possible for this event, or not for this person")
            audit(self.tenant_id, {"action": action, "tenant_id": self.tenant_id, "service": self.service,
                                   "event_id": event_id, "person_id": person_id, "reason": row["reason"],
                                   "asked_by": row["drop_asked_by"], "at": self._clock()})
            with self._lock:
                row.update(change)
        finally:
            self.relaying.release()


def relay(store: ServiceStore, sink: EventSink, on_alert: Callable[[str, dict], None]) -> int:
    """Send pending rows in the order written; returns how many were acknowledged. A refused event or a dead letter
    holds up the later rows of its record only. Any other fault, and a row of another tenant, ends the run. Alerts name
    service, tenant, event id and code, never the event or the error's text. They go out after the sending, so an alert
    channel that is down holds up no event; one lost with it is still a row that R-OUTBOX reports."""
    if not store.relaying.acquire(blocking=False):
        return 0
    own, sent, held, alerts = {"service": store.service, "tenant_id": store.tenant_id}, 0, set(), []
    try:
        for row in store.unsent():
            event, record = row["event"], row.get("record")
            if event.get("tenant_id") != store.tenant_id:
                alerts.append(("outbox_wrong_tenant", own))
                break
            if row["status"] == DEAD or record in held:
                held.add(record)
                continue
            try:
                stored = sink.append(copy.deepcopy(event))
                if not (isinstance(stored, dict) and type(stored.get("sequence")) is int and stored["sequence"] >= 1
                        and all(stored.get(k) == event[k] for k in ("event_id", "tenant_id"))):
                    raise BadAcknowledgement
            except Exception as exc:
                code = getattr(exc, "code", None)
                if not isinstance(code, str) or not REFUSAL.fullmatch(code):
                    alerts.append(("outbox_send_failed", {**own, "event_id": event["event_id"],
                                                          "error": type(exc).__name__}))
                    break
                held.add(record)
                dead = store.refuse(row, code)
                alerts.append(("outbox_dead_letter" if dead else "outbox_event_refused",
                               {**own, "event_id": event["event_id"], "reason": code}))
                continue
            store.mark_sent(row)
            sent += 1
    finally:
        store.relaying.release()
        for kind, detail in alerts:
            on_alert(kind, detail)
    return sent


class Deduplicator:
    """Consumer side: handle each (tenant, event_id) once, one at a time; a handler may hand on further events. A real
    consumer stores the seen ids with its own effect, in the same transaction."""

    def __init__(self, handle: Callable[[dict], None]) -> None:
        self._handle, self._seen, self._lock = handle, set(), threading.RLock()

    def __call__(self, event: dict) -> bool:
        eid, tenant = event.get("event_id"), event.get("tenant_id")
        if not all(isinstance(x, str) and x for x in (eid, tenant)):
            raise ValueError("event without event_id or tenant_id")
        with self._lock:
            if (tenant, eid) in self._seen:
                return False
            self._seen.add((tenant, eid))  # before the handler, so one that hands the same event back ends here
            try:
                self._handle(event)
            except BaseException:
                self._seen.discard((tenant, eid))  # not handled: it is taken again
                raise
            return True
