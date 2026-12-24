"""Nightly reconciliation scheduler on fakes (PLT-038, record-ownership.md sections 6.3 and 8 point 1).

One job per (tenant, provider account, module). Time is cut into slots of one cadence from the epoch (for a day:
UTC midnight to midnight); a job is due once per slot. The slot is the one in which the tick started, and every job
of that tick is recorded in it even when the jobs ahead push its start past midnight, so a slow job ahead of it or a
late night never moves later nights while a tick lasts less than a slot. `tick` must be called at least once per
slot and should be called every few minutes: each call runs every job not yet attempted in its slot. Two ticks
either side of midnight can run a job twice within minutes, once for each slot. A run takes the lease on its chain
(tenant and provider account: modules on one account share one journal chain), checks again that the job is due,
reads the journal through a fence that checks the lease before every append, asks the module's collector for
findings from the journal state (the collector gets no journal) and hands them to `run_job`. A held lease refuses
the run (overlap); a lease lost mid-run stops every further append. `check_missed` alerts on any job with no
successful run in the slot that was due, counted `missed_tolerance_seconds` after the slot starts; it is separate so
a watchdog can call it while the scheduler is down.
Each call raises its alerts again (a held lease, a refused start, a missed job): grouping repeats per job and night
is left to the alert service.

Thresholds are founder decisions (section 8 point 1, still open). `ScheduleConfig` defaults are placeholders on the
cautious side: a wrong value gives a human an extra alert or a refused run, never a silent miss.
A real lease store must enforce the fencing token inside the append transaction (here the check and the append
are two calls, so a lease can expire between them; compare-and-append still stops a fork), use its own clock and
random tokens. Not built here: a real lease store, a durable run ledger, tenant time zones for the nightly slot, the
`journal_head` audit entry at the end of a run (section 6.3, SEC-040), the money-kill read-only mode, and removing a
job (a tenant that leaves is read until a restart, then raises `run_missed` until its ledger row goes).
A tick still listing jobs two slots after it started stops and alerts `tick_overran`: its slot is too old to tell
another host's newer attempt from a clock stepped back.

A collector runs in a daemon thread of its own and is waited for at most `collector_limit_seconds`. Past that the job
fails like any other (`job_failed`, `CollectorTimeout`), its lease is released and the next job starts. It gets no
port to write with, so nothing it answers later is used. Its answer is copied in its own thread, so an answer that
loads while it is read is under the same limit. From the next slot until its thread returns, that job is refused
(`CollectorStuck`). Running threads are counted per process: a second scheduler host would start the job again beside a
stuck one (it cannot write, so nothing is written twice). With `max_running_collectors_per_tenant` threads running,
every job of the tenant is (`TenantCollectorsFull`), with `max_running_collectors` every job of all (`CollectorsFull`);
each further tick at the same moment can pass either by one. A refused start is not an attempt: the next tick tries
again. Only a restart ends a thread that never returns.
A tick always goes on with the tenant whose jobs have taken the least time in it. So one tenant, whether its
collectors hang or are slow, holds up another's jobs by at most one limit and one job's store calls, plus the time
those jobs take themselves. Several such tenants add up (one provider that hangs for all of them), and the tick ends
only after their last job. A tick called meanwhile runs the jobs behind a hung one, up to the next newly hung one,
except those on the hung job's own chain, which wait for its lease.
A collector given up while it asks the engine to `reconcile_unknown` may go on asking; the contract makes that safe at
any time (business-operations section 7 rule 3).
Required before real collectors are connected: one scheduler host, or a stuck mark in the run ledger; running
`check_missed` in its own process; stores and an alert channel that give up by themselves (they are called in the tick's
thread without a limit here, because a write given up from outside could still land later); network time limits of its
own in every collector; no call in a collector that keeps Python's lock (for example a slow regular expression on
provider text), because it stops the tick and its limit too; and no `ThreadPoolExecutor` inside a collector, because the
process waits for its threads when it exits, so a hung one would hold up the restart."""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from heapq import heappop, heappush
from time import monotonic
from typing import Callable, Protocol

from .reconcile import Approvals, Journal, JournalState, ReconcileError, _nonneg_int, read_state, run_job

HOUR = 3600
OK, FAILED, OVERLAP_REFUSED, FAILED_ALERT_LOST = "ok", "failed", "overlap_refused", "failed_alert_lost"
NOT_DUE = "not_due"  # another tick ran the job in this slot after this tick listed it


class AlertLost(ReconcileError):
    """Every finding was journaled, but at least one alert could not be delivered."""


class CollectorTimeout(ReconcileError):
    """The collector gave no answer within its limit. The run failed: what the provider holds is unknown."""


class CollectorStuck(ReconcileError):
    """An earlier collector of this job has not returned yet."""


class CollectorsFull(ReconcileError):
    """Too many collectors have not returned yet."""


class TenantCollectorsFull(ReconcileError):
    """Too many collectors of this tenant have not returned yet; other tenants still run."""


@dataclass(frozen=True)
class ScheduleConfig:
    """Placeholders until founder point 8.1; each errs toward an extra human alert:
    cadence one day (nightly); a missed run alerts one hour after it was due; grace one hour (a provider late to
    report shows as a discrepancy for a human sooner, and a posting proposal still needs a human approval and is
    refused a second effect by its natural key, section 6.5); skew five minutes (a provider time further ahead is a
    mismatch); a discrepancy re-alerts as aged after one day; a lease lasts two hours (a run that outlives it fails
    and alerts, and a crashed holder blocks the next run for at most that long).
    `missed_tolerance_seconds` is counted from the start of the slot (00:00 UTC for a day), not from the planned
    tick, so it must cover the tick's time in the slot plus the whole nightly queue. With the one-hour placeholder a
    tick after 01:00 UTC makes `check_missed` alert on healthy jobs every night until it succeeds.
    `collector_limit_seconds` is a quarter of that tolerance, so one hung job does not make the jobs behind it count
    as missed; it must end before the lease does. A healthy collector that needs longer fails and alerts.
    `max_running_collectors` guards the process, not a business limit: 64 threads with the usual 8 MB of stack
    address space reserve half a gigabyte. `max_running_collectors_per_tenant` is a sixteenth of it and must be below
    it, so one tenant can never use up the threads of all."""
    cadence_seconds: int = 24 * HOUR
    missed_tolerance_seconds: int = HOUR
    grace_seconds: int = HOUR
    skew_seconds: int = 300
    max_age_seconds: int = 24 * HOUR
    lease_ttl_seconds: int = 2 * HOUR
    collector_limit_seconds: float = HOUR / 4
    max_running_collectors: int = 64
    max_running_collectors_per_tenant: int = 4

    def __post_init__(self) -> None:
        for name in ("cadence_seconds", "missed_tolerance_seconds", "grace_seconds", "skew_seconds",
                     "max_age_seconds", "lease_ttl_seconds", "max_running_collectors",
                     "max_running_collectors_per_tenant"):
            _nonneg_int(name, getattr(self, name))
        if self.cadence_seconds == 0 or self.lease_ttl_seconds == 0:
            raise ReconcileError("cadence and lease must be positive")
        if not 0 < self.max_running_collectors_per_tenant < self.max_running_collectors:
            raise ReconcileError("running collectors per tenant must be positive and fewer than those of all tenants")
        limit = self.collector_limit_seconds
        if type(limit) not in (int, float) or not 0 < limit < self.lease_ttl_seconds:
            raise ReconcileError("a collector limit must be positive and end before the lease")
        if self.lease_ttl_seconds >= self.cadence_seconds:
            raise ReconcileError("a lease must end before the next run is due")


class Lease(Protocol):
    """One holder per (tenant, provider account). `acquire` returns a fresh token or None while another holds it."""
    def acquire(self, tenant_id: str, account: str, now: int, ttl: int) -> str | None: ...
    def holds(self, tenant_id: str, account: str, token: str, now: int) -> bool: ...
    def release(self, tenant_id: str, account: str, token: str) -> None: ...  # a no-op unless token holds it


class RunLedger(Protocol):
    """Durable per-job record, outside the journal (a run with no findings appends nothing). `enrol` on a key that
    is already there keeps its first `enrolled_at`: resetting it on a restart would hide a job that never succeeded.
    `record_attempt`, `record_success` and the scheduler clock must use one time source (the store's); with per-host
    clocks an attempt stamped in the next slot suppresses that slot's run."""
    def enrol(self, key: tuple[str, str, str], at: int) -> None: ...
    def keys(self) -> list[tuple[str, str, str]]: ...
    def enrolled_at(self, key: tuple[str, str, str]) -> int: ...
    def record_attempt(self, key: tuple[str, str, str], at: int) -> None: ...
    def record_success(self, key: tuple[str, str, str], at: int) -> None: ...
    def last_attempt(self, key: tuple[str, str, str]) -> int | None: ...
    def last_success(self, key: tuple[str, str, str]) -> int | None: ...


class FencedJournal:
    """The run's view of one chain: other chains are refused, and every append first checks the run's lease."""

    def __init__(self, journal: Journal, lease: Lease, token: str, tenant_id: str, account: str,
                 clock: Callable[[], int]) -> None:
        self._j, self._lease, self._token, self._bound, self._clock = journal, lease, token, (tenant_id, account), clock

    def _own(self, tenant_id: str, account: str) -> None:
        if (tenant_id, account) != self._bound:
            raise ReconcileError("journal of another tenant or provider account")

    def entries(self, tenant_id: str, account: str) -> list[dict]:
        self._own(tenant_id, account)
        return self._j.entries(tenant_id, account)

    def verify(self, tenant_id: str, account: str) -> int:
        self._own(tenant_id, account)
        return self._j.verify(tenant_id, account)

    def check(self) -> None:
        if not self._lease.holds(self._bound[0], self._bound[1], self._token, self._clock()):
            raise ReconcileError("lease lost: the run writes nothing further")

    def append(self, tenant_id: str, account: str, expected_head: int, entry: dict) -> int:
        self._own(tenant_id, account)
        self.check()
        return self._j.append(tenant_id, account, expected_head, entry)


class FencedApprovals:
    """The run's approval port: its own tenant only, and only while the run holds its lease."""

    def __init__(self, approvals: Approvals, fence: FencedJournal, tenant_id: str) -> None:
        self._a, self._fence, self._tenant = approvals, fence, tenant_id

    def propose(self, tenant_id: str, proposal_id: str, detail: dict) -> None:
        if tenant_id != self._tenant:
            raise ReconcileError("proposal for another tenant")
        self._fence.check()
        self._a.propose(tenant_id, proposal_id, detail)


@dataclass(frozen=True)
class RunContext:
    tenant_id: str
    account: str
    module: str
    now: int
    grace_seconds: int
    skew_seconds: int
    state: JournalState  # what the run read; the collector gets no journal, so it cannot append around the checks


# In a thread of its own; a real one also sets its own network timeouts. Its findings are plain JSON values: lists, and
# dicts with text keys; an answer with a tuple or a number as a key is refused.
Collector = Callable[[RunContext], list]


def _id_ok(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _key_ok(key: object) -> bool:
    return isinstance(key, tuple) and len(key) == 3 and all(_id_ok(x) for x in key)


class Scheduler:
    def __init__(self, config: ScheduleConfig, journal: Journal, approvals: Approvals, lease: Lease,
                 ledger: RunLedger, on_alert: Callable[[str, dict], None], clock: Callable[[], int]) -> None:
        if not isinstance(config, ScheduleConfig):
            raise ReconcileError("config must be a ScheduleConfig")
        self.config, self.journal, self.approvals, self.lease = config, journal, approvals, lease
        self.ledger, self._on_alert, self._clock = ledger, on_alert, clock
        self._collectors: dict[tuple[str, str, str], Collector] = {}
        self.alert_lost: list[tuple[str, str, str]] = []
        self._running: set[tuple[str, str, str]] = set()  # jobs whose collector thread has not returned
        self._turn = threading.Condition()  # guards `_running` and each answer

    def _now(self) -> int:
        now = self._clock()
        if type(now) is not int:
            raise ReconcileError("clock must give integer seconds")
        return now

    def _alert(self, kind: str, detail: dict) -> bool:
        try:
            self._on_alert(kind, detail)
            return True
        except KeyboardInterrupt:
            raise
        except BaseException:
            return False

    def enrol(self, tenant_id: str, account: str, module: str, collect: Collector) -> None:
        key = (tenant_id, account, module)
        if not all(_id_ok(x) for x in key) or not callable(collect):
            raise ReconcileError("tenant, account and module must be non-empty strings, collector callable")
        if key in self._collectors:
            raise ReconcileError("job already enrolled")
        self.ledger.enrol(key, self._now())
        self._collectors[key] = collect  # only once the ledger holds the job, so `check_missed` always sees it

    def _is_due(self, key: tuple[str, str, str], now: int) -> bool:
        last = self.ledger.last_attempt(key)
        if last is not None and type(last) is not int:
            raise ReconcileError("ledger time must be integer seconds")
        # due if the attempt is in an earlier slot, or two or more slots ahead (clock stepped back, a bad row; the
        # missed check alerts on a future success). Not due in this slot or the next one: an overlapping tick, or
        # another host whose clock runs ahead across midnight, already ran it.
        slot = self.config.cadence_seconds
        return last is None or last // slot < now // slot or last // slot > now // slot + 1

    def due(self, now: int) -> list[tuple[str, str, str]]:
        """Due jobs. A job whose ledger row cannot be read counts as due: its run reads the row again under the lease,
        fails before the collector is called, and alerts."""
        out = []
        for key in sorted(self._collectors):
            try:
                due = self._is_due(key, now)
            except Exception:
                due = True
            if due:
                out.append(key)
        return out

    def tick(self) -> dict[tuple[str, str, str], str]:
        """Run every due job once, each on its own: one failing, refused or losing its alert never stops another."""
        status, slot_now = {}, self._now()  # the slot every job of this tick runs for, however late it starts
        slot, jobs = self.config.cadence_seconds, {}
        for key in self.due(slot_now):
            jobs.setdefault(key[0], []).append(key)
        turns = [(0.0, tenant_id) for tenant_id in jobs]  # a heap: the time a tenant's jobs took in this tick
        while turns:
            if self._now() // slot > slot_now // slot + 1:  # two slots on, a newer attempt reads as a step back
                self._alert("tick_overran", {})  # the rest is left to a current tick; `check_missed` covers a loss
                break
            (used, tenant_id), began = heappop(turns), monotonic()
            key = _, account, module = jobs[tenant_id].pop(0)
            detail = {"tenant_id": tenant_id, "account": account, "module": module}
            try:
                status[key] = self._run(key, slot_now)
                if status[key] == OVERLAP_REFUSED and not self._alert(OVERLAP_REFUSED, detail):
                    status[key] = FAILED_ALERT_LOST
            except AlertLost:
                status[key] = FAILED_ALERT_LOST  # the channel already failed; the missed check escalates
            except KeyboardInterrupt:
                raise  # an operator stop; the run's lease is already released
            except BaseException as exc:  # SystemExit from a collector included: contained per job
                status[key] = FAILED
                if not self._alert("job_failed", {**detail, "error": type(exc).__name__}):
                    status[key] = FAILED_ALERT_LOST
            if jobs[tenant_id]:
                heappush(turns, (used + monotonic() - began, tenant_id))
        return status

    def _run(self, key: tuple[str, str, str], slot_now: int) -> str:
        """`slot_now` (the tick's start) decides the slot: the due check and the attempt and success stamps. The
        lease, the fence and the run itself use the real time."""
        tenant_id, account, module = key
        cfg, now = self.config, self._now()
        token = self.lease.acquire(tenant_id, account, now, cfg.lease_ttl_seconds)
        if token is None:
            return OVERLAP_REFUSED  # not an attempt: the next tick tries again; `check_missed` covers a stuck holder
        try:
            now = self._now()  # read again under the lease
            if not self._is_due(key, slot_now):  # under the lease: another tick may have run it; a bad row raises
                return NOT_DUE
            with self._turn:
                if key in self._running:
                    raise CollectorStuck("an earlier collector of this job is still running")
                if len(self._running) >= cfg.max_running_collectors:
                    raise CollectorsFull("too many collectors are still running")
                if sum(k[0] == tenant_id for k in self._running) >= cfg.max_running_collectors_per_tenant:
                    raise TenantCollectorsFull("too many collectors of this tenant are still running")
            self.ledger.record_attempt(key, slot_now)
            fenced = FencedJournal(self.journal, self.lease, token, tenant_id, account, self._clock)
            state = read_state(fenced, tenant_id, account)
            ctx = RunContext(tenant_id, account, module, now, cfg.grace_seconds, cfg.skew_seconds, state)
            findings = self._collect(key, ctx)
            lost = []

            def alert(kind: str, detail: dict) -> None:  # a lost alert never stops the rest of the job's journal
                if not self._alert(kind, detail):
                    lost.append(kind)
            run_job(tenant_id, account, module, findings, state, now, fenced,
                    FencedApprovals(self.approvals, fenced, tenant_id), alert, cfg.max_age_seconds)
            if not self.lease.holds(tenant_id, account, token, self._now()):
                raise ReconcileError("lease lost before the run finished")
            if lost:
                raise AlertLost("an alert of this run was not delivered")  # not a success: `check_missed` escalates
            self.ledger.record_success(key, slot_now)
            return OK
        finally:
            self.lease.release(tenant_id, account, token)

    def _collect(self, key: tuple[str, str, str], ctx: RunContext) -> list:
        """A copy of the collector's answer or its own exception, or `CollectorTimeout` once the limit is over."""
        collect, out = self._collectors[key], []
        until = monotonic() + self.config.collector_limit_seconds

        def work() -> None:
            try:
                answer = collect(ctx)
                if not isinstance(answer, list):
                    raise ReconcileError("collector must return a list of findings")
                given, answer = answer, json.loads(json.dumps(answer))  # plain values only: reading them cannot hang
                if answer != given:
                    raise ReconcileError("a finding holds a value that is not plain JSON")
                good = True
            except (KeyboardInterrupt, AlertLost) as exc:  # never the operator's (Ctrl-C reaches the main thread) and
                good, answer = False, ReconcileError(f"the collector raised {type(exc).__name__}")  # never this run's
            except BaseException as exc:  # raised again in the tick, which contains it per job
                good, answer = False, exc
            with self._turn:
                out.append((monotonic() <= until, good, answer))  # nobody reads it once the wait is over
                self._running.discard(key)
                self._turn.notify_all()
        with self._turn:
            self._running.add(key)
            try:
                threading.Thread(target=work, name="reconcile-collector", daemon=True).start()
            except Exception:  # no thread to be had; after an operator stop the thread may run, so the job stays
                self._running.discard(key)
                raise
            self._turn.wait_for(lambda: out, until - monotonic())
            in_time, good, answer = out[0] if out else (False, False, None)
        if not in_time:
            raise CollectorTimeout("the collector gave no answer in time")
        if not good:
            raise answer
        return answer

    def check_missed(self) -> list[tuple[str, str, str]]:
        """Jobs with no successful run in the slot that was due: the current slot once `missed_tolerance_seconds` of it
        have passed, before that the previous slot. A job that never ran counts from its enrolment slot. Reads
        only the ledger, so a watchdog can call it while `tick` is not running; each missed job is alerted on its
        own. A row that cannot be read or lies in the future counts as missed; a malformed key is reported as
        `run_ledger_invalid` with none of its content. `self.alert_lost` lists the missed jobs whose alert could not
        be delivered, for the watchdog to escalate another way."""
        now, cfg = self._now(), self.config
        required = (now - cfg.missed_tolerance_seconds) // cfg.cadence_seconds  # the slot that must have succeeded
        missed, self.alert_lost = [], []
        keys = list(self.ledger.keys())
        for key in [k for k in keys if not _key_ok(k)]:
            missed.append(key)
            if not self._alert("run_ledger_invalid", {}):
                self.alert_lost.append(key)
        for key in sorted(k for k in keys if _key_ok(k)):
            try:
                last = self.ledger.last_success(key)
                since = self.ledger.enrolled_at(key) if last is None else last
                late = type(since) is not int or since > now or since // cfg.cadence_seconds < required
            except Exception:
                since, late = None, True
            if late:
                missed.append(key)
                if not self._alert("run_missed", {"tenant_id": key[0], "account": key[1], "module": key[2],
                                                  "since": since if type(since) is int else None}):
                    self.alert_lost.append(key)
        return missed
