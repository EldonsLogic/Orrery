"""R-OUTBOX (record-ownership.md 4.5 and 6.4, PLT-038): how long events wait in each outbox of a tenant, its dead
letters, and gaps in the event store's sequence. One scheduler job per source and one for the sequence, so a source
that hangs or fails is a failed job of its own (lease, time limit and alerts of `scheduler.py`).

Every run journals its figures, also when nothing is wrong, so a solved problem ends in the journal. Only counts,
times and event-store codes leave a source, never an event; the codes stand in the journal, not in the alert. An
answer that cannot be read is a failed check, never "nothing found". Not seen here: events lost from the end of the
sequence (a restore), which leave no gap, and the engine outbox, which gives counts but no age (4.5)."""
from __future__ import annotations

from collections import Counter
from typing import Iterable, Protocol

from .outbox import DEAD, PENDING, REFUSAL
from .reconcile import CLEAR, DEAD_LETTER, OUTBOX_AGED, SEQUENCE_GAP, ReconcileError, _nonneg_int
from .scheduler import HOUR, Collector, RunContext, Scheduler

MODULE = "R-OUTBOX"
EVENT_STORE = "event_store"  # the writer of fact S8 (owners.py); the chain of the sequence check
# Kept until the first real event store (record-ownership.md section 8 point 11). The check runs hourly before the first
# customer, nightly until then: hourly takes a `Scheduler` of its own with its own run ledger (4.5).
MAX_WAIT_SECONDS = HOUR


class OutboxSource(Protocol):
    """One outbox of one tenant (`outbox.ServiceStore`). `report` gives each unsent row without its event."""
    service: str
    tenant_id: str
    def report(self) -> list[dict]: ...


class SequenceSource(Protocol):
    def gaps(self, tenant_id: str) -> list: ...  # missing (first, last) pairs, as the event store's `gaps`


def enrol(scheduler: Scheduler, tenant_id: str, sources: Iterable[OutboxSource], events: SequenceSource,
          max_wait_seconds: int = MAX_WAIT_SECONDS) -> None:
    """Every check of the tenant or none (`Scheduler.enrol_all`)."""
    sources = list(sources)
    _nonneg_int("max_wait_seconds", max_wait_seconds)
    if any(s.tenant_id != tenant_id for s in sources):
        raise ReconcileError("outbox of another tenant")
    scheduler.enrol_all([
        *((tenant_id, s.service, MODULE, waiting_check(s, max_wait_seconds), s.service) for s in sources),
        (tenant_id, EVENT_STORE, MODULE, sequence_check(events), EVENT_STORE)])


def _finding(ctx: RunContext, key: str, result: str, **figures: int) -> dict:
    return {"tenant_id": ctx.tenant_id, "account": ctx.account, "key": key, "result": result, "figures": figures}


def waiting_check(source: OutboxSource, max_wait_seconds: int) -> Collector:
    def collect(ctx: RunContext) -> list[dict]:
        rows = source.report()
        if not isinstance(rows, list) or any(r["tenant_id"] != ctx.tenant_id or r["status"] not in (PENDING, DEAD)
                                             for r in rows):
            raise ReconcileError("an outbox gave no usable answer, or a row of another tenant")
        times = [r["written_at"] for r in rows if r["status"] == PENDING]
        ages = [ctx.now - t for t in times if type(t) is int and t <= ctx.now + ctx.skew_seconds]
        unreadable, oldest = len(times) - len(ages), max([0, *ages])
        dead = [r["reason"] for r in rows if r["status"] == DEAD]
        reasons = dict(Counter(x if isinstance(x, str) and REFUSAL.fullmatch(x) else "other" for x in dead))
        return [
            # a time that is missing or in the future counts as too old, as in `Scheduler.check_missed`
            _finding(ctx, "waiting", OUTBOX_AGED if unreadable or oldest > max_wait_seconds else CLEAR,
                     waiting=len(times), oldest_seconds=oldest, unreadable_times=unreadable),
            {**_finding(ctx, "dead_letters", DEAD_LETTER if dead else CLEAR, dead=len(dead)), "reasons": reasons}]
    return collect


def sequence_check(events: SequenceSource) -> Collector:
    def collect(ctx: RunContext) -> list[dict]:
        gaps = events.gaps(ctx.tenant_id)
        if not isinstance(gaps, list) or not all(1 <= first <= last for first, last in gaps):
            raise ReconcileError("the event store gave no usable answer")
        return [_finding(ctx, "sequence", SEQUENCE_GAP if gaps else CLEAR, gaps=len(gaps),
                         missing=sum(last - first + 1 for first, last in gaps),
                         first_missing=min((g[0] for g in gaps), default=0))]
    return collect
