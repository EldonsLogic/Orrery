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
each further tick at the same moment can pass either by one. Once the collectors of `max_hung_tenants_per_provider`
tenants were given up at one `provider` in a tick, its other jobs are refused for the rest of that tick
(`ProviderDown`, the alert names the provider): a provider that is down holds up a tick for that many limits (or for
those of one tenant that is alone there). A thread left from an earlier tick does not count there, so a few tenants
whose collectors never return cannot keep the provider from the others. It counts in one more rule: the threads of one
provider are never more than half of `max_running_collectors`. A refused start is not an attempt: the next tick tries
again. Only a restart ends a thread that never returns.
Known limits, for as long as a collector may never return (with the placeholders of `ScheduleConfig`):
- 32 hung threads at one provider, half of all, keep it refused for every tenant until a restart: eight tenants with
  four jobs each, or 32 tenants in R-OUTBOX, which has one job per tenant and service. The other half is left to the
  other providers.
- Two providers that hang this way fill all 64 threads. Then every job of every provider is refused (`CollectorsFull`)
  until a restart.
- `ProviderDown` stands for both: "the next tick tries again" after the collectors of two tenants were given up in this
  tick, and "only a restart helps" at half of all threads. What tells them apart from the next slot on: each tick raises
  one `CollectorStuck` for every hung job, so the second has 32 of them for that provider beside it.
Jobs whose last attempt did not succeed start after all others. Apart from that, a tick always goes on with the tenant
whose jobs have taken the least time in it. So one tenant, whether its collectors hang or are slow, holds up another's
jobs by at most one limit and one job's store calls, plus the time those jobs take themselves. Several such tenants
add up, and the tick ends only after their last job. A tick called meanwhile runs the jobs behind a hung one, up to the
next newly hung one, except those on the hung job's own chain, which wait for its lease.
A collector given up while it asks the engine to `reconcile_unknown` may go on asking; the contract makes that safe at
any time (business-operations section 7 rule 3).

A run that a stop or a killed process cut off has not failed: its attempt stays open in the ledger, and the job runs
once more in the same slot when its chain's lease is free (after a kill, when the lease is over). `run_again` runs one
job at once because a person asked for it.

Required before real collectors are connected:
- one scheduler host with one `Scheduler` per process, or a stuck mark in the run ledger;
- `tick` and `check_missed` each in a process of its own under `host.serve`, which turns SIGTERM into the same stop as
  Ctrl-C, so that a restart frees the leases; and an alert by whoever receives `on_alive` when that sign stays away;
- every job enrolled with its `provider`;
- stores and an alert channel that give up by themselves (they are called in the tick's thread without a limit here,
  because a write given up from outside could still land later), and well within the time that the supervisor leaves
  between SIGTERM and SIGKILL, because a stop waits for up to three of these calls in a row (`stop.py`);
- in every collector: its own connection, session and client; a total time limit of its own that ends its thread (a
  limit per network call does not stop endless paging or a slow drip); an error when it could not read everything; no
  call that keeps Python's lock (for example a slow regular expression on provider text), because it stops the tick
  and its limit too; and no `ThreadPoolExecutor`, because the process waits for its threads when it exits, so a hung
  one would hold up the restart."""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from heapq import heappop, heappush
from time import monotonic
from typing import Callable, Iterable, Protocol

from .owners import person_ok
from .reconcile import CLEAR, Approvals, Journal, JournalState, ReconcileError, _nonneg_int, read_state, run_job
from .stop import SLICE_SECONDS, STOP

HOUR = 3600
OK, FAILED, OVERLAP_REFUSED, FAILED_ALERT_LOST = "ok", "failed", "overlap_refused", "failed_alert_lost"
NOT_DUE = "not_due"  # another tick runs the job in this slot, or ran it after this tick listed it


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


class ProviderDown(ReconcileError):
    """Too many collectors hang at this provider; the jobs of other providers still run."""


class TooManyFindings(ReconcileError):
    """The collector gave more findings than one run may journal. The run failed and used none of them."""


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
    it, so one tenant can never use up the threads of all. `max_hung_tenants_per_provider`: one
    tenant's collectors may hang because of its own data; when a second tenant's hang in the same tick, it is taken for
    the provider, and the others wait for the next tick.
    `max_findings` guards the journal: a job over it fails and alerts, so the collector must read a smaller window.
    `missed_check_limit_seconds`: the watch reads one small table, and it must end well before it is called again."""
    cadence_seconds: int = 24 * HOUR
    missed_tolerance_seconds: int = HOUR
    grace_seconds: int = HOUR
    skew_seconds: int = 300
    max_age_seconds: int = 24 * HOUR
    lease_ttl_seconds: int = 2 * HOUR
    collector_limit_seconds: float = HOUR / 4
    max_running_collectors: int = 64
    max_running_collectors_per_tenant: int = 4
    max_hung_tenants_per_provider: int = 2
    max_findings: int = 10_000
    missed_check_limit_seconds: float = 60

    def __post_init__(self) -> None:
        for name in ("cadence_seconds", "missed_tolerance_seconds", "grace_seconds", "skew_seconds",
                     "max_age_seconds", "lease_ttl_seconds", "max_running_collectors",
                     "max_running_collectors_per_tenant", "max_hung_tenants_per_provider", "max_findings"):
            _nonneg_int(name, getattr(self, name))
        if self.max_hung_tenants_per_provider == 0 or self.max_findings == 0:
            raise ReconcileError("hung tenants per provider and findings per run must be positive")
        if self.cadence_seconds == 0 or self.lease_ttl_seconds == 0:
            raise ReconcileError("cadence and lease must be positive")
        if not 0 < self.max_running_collectors_per_tenant < self.max_running_collectors:
            raise ReconcileError("max_running_collectors_per_tenant must be positive and below max_running_collectors")
        limit = self.collector_limit_seconds
        if type(limit) not in (int, float) or not 0 < limit < self.lease_ttl_seconds:
            raise ReconcileError("a collector limit must be positive and end before the lease")
        limit = self.missed_check_limit_seconds
        if type(limit) not in (int, float) or not 0 < limit < self.cadence_seconds:
            raise ReconcileError("the limit of the missed check must be positive and shorter than a slot")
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
    clocks an attempt stamped in the next slot suppresses that slot's run.
    `record_attempt` opens an attempt and `record_success` or `close_attempt` closes it. One left open was cut off (a
    stop, a killed process)."""
    def enrol(self, key: tuple[str, str, str], at: int) -> None: ...
    def keys(self) -> list[tuple[str, str, str]]: ...
    def enrolled_at(self, key: tuple[str, str, str]) -> int: ...
    def record_attempt(self, key: tuple[str, str, str], at: int) -> None: ...
    def close_attempt(self, key: tuple[str, str, str]) -> None: ...
    def record_success(self, key: tuple[str, str, str], at: int) -> None: ...
    def last_attempt(self, key: tuple[str, str, str]) -> int | None: ...
    def attempt_open(self, key: tuple[str, str, str]) -> bool: ...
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
        STOP.check()  # a store may have swallowed the stop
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


# In a thread of its own. A real one ends by itself, within a total time limit of its own. It opens its own connection,
# session and client and shares none with another job: a collector that was given up runs on beside the next one, which
# may belong to another tenant. It raises when it could not read everything (a page limit, a cut answer). Its findings
# are plain JSON values: lists, and dicts with text keys; an answer with a tuple or a number as a key is refused.
Collector = Callable[[RunContext], list]


def _id_ok(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _key_ok(key: object) -> bool:
    return isinstance(key, tuple) and len(key) == 3 and all(_id_ok(x) for x in key)


class Scheduler:
    def __init__(self, config: ScheduleConfig, journal: Journal, approvals: Approvals, lease: Lease,
                 ledger: RunLedger, on_alert: Callable[[str, dict], None], clock: Callable[[], int],
                 on_alive: Callable[[str, int], None] = lambda what, at: None) -> None:
        if not isinstance(config, ScheduleConfig):
            raise ReconcileError("config must be a ScheduleConfig")
        self.config, self.journal, self.approvals, self.lease = config, journal, approvals, lease
        self.ledger, self._on_alert, self._clock, self._on_alive = ledger, on_alert, clock, on_alive
        self._providers: dict[tuple[str, str, str], str] = {}
        self._watch: threading.Thread | None = None  # the last read of `check_missed`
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
        STOP.check()  # an alert channel may have swallowed the stop
        return self._sent(self._on_alert, kind, detail)

    def _sent(self, channel: Callable, *message: object) -> bool:
        try:
            channel(*message)
            return True
        except KeyboardInterrupt:
            raise
        except BaseException as exc:
            if STOP.caused(exc):
                raise KeyboardInterrupt from None
            return False

    def enrol(self, tenant_id: str, account: str, module: str, collect: Collector,
              provider: str | None = None) -> None:
        """`provider` is what the collector calls; jobs that name the same one share `max_hung_tenants_per_provider`."""
        self.enrol_all([(tenant_id, account, module, collect, provider)])

    def enrol_all(self, jobs: Iterable[tuple[str, str, str, Collector, str | None]]) -> None:
        """Enrol every job (the arguments of `enrol`) or none. If the ledger fails half way, no job runs; the rows it
        holds by then stay and count as missed, until a next try enrols all."""
        new: dict[tuple[str, str, str], tuple[Collector, str | None]] = {}
        for tenant_id, account, module, collect, provider in jobs:
            key = (tenant_id, account, module)
            if provider is not None and not _id_ok(provider):
                raise ReconcileError("a provider must be a non-empty string")
            if not all(_id_ok(x) for x in key) or not callable(collect):
                raise ReconcileError("tenant, account and module must be non-empty strings, collector callable")
            if key in self._collectors or key in new:
                raise ReconcileError("job already enrolled")
            new[key] = (collect, provider)
        now = self._now()
        for key in new:
            self.ledger.enrol(key, now)
        for key, (collect, provider) in new.items():
            self._collectors[key] = collect  # only once the ledger holds the job, so `check_missed` always sees it
            if provider is not None:
                self._providers[key] = provider

    def _last_attempt(self, key: tuple[str, str, str]) -> int | None:
        last = self.ledger.last_attempt(key)
        if last is not None and type(last) is not int:
            raise ReconcileError("ledger time must be integer seconds")
        return last

    def _open_in_slot(self, key: tuple[str, str, str], now: int) -> bool:
        """The job began in this slot and did not end: it still runs, or it was cut off."""
        last, slot = self._last_attempt(key), self.config.cadence_seconds
        return last is not None and last // slot == now // slot and self.ledger.attempt_open(key) is True

    def _is_due(self, key: tuple[str, str, str], now: int) -> bool:
        last = self._last_attempt(key)
        # due if the attempt is in an earlier slot, or two or more slots ahead (clock stepped back, a bad row; the
        # missed check alerts on a future success). Not due in this slot or the next one: an overlapping tick, or
        # another host whose clock runs ahead across midnight, already ran it. In this slot a run that was cut off is
        # due once more; the lease tells it from one that still runs.
        slot = self.config.cadence_seconds
        return (last is None or last // slot < now // slot or last // slot > now // slot + 1
                or self._open_in_slot(key, now))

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
        slot, jobs, hung = self.config.cadence_seconds, {}, {}
        for key in self.due(slot_now):
            jobs.setdefault((self._failed_before(key), key[0]), []).append(key)
        # a heap: jobs that failed before come last, and the time the tenant's jobs took in this tick
        turns = sorted((failed, 0.0, tenant_id) for failed, tenant_id in jobs)
        while turns:
            STOP.check()  # a stop that a store or the alert channel swallowed starts no further job
            if self._now() // slot > slot_now // slot + 1:  # two slots on, a newer attempt reads as a step back
                self._alert("tick_overran", {})  # the rest is left to a current tick; `check_missed` covers a loss
                break
            (failed, used, tenant_id), began = heappop(turns), monotonic()
            key = jobs[failed, tenant_id].pop(0)
            status[key] = self._contained(key, slot_now, hung)
            if jobs[failed, tenant_id]:
                heappush(turns, (failed, used + monotonic() - began, tenant_id))
        return status

    def _failed_before(self, key: tuple[str, str, str]) -> bool:
        try:
            last = self.ledger.last_attempt(key)
            return last is not None and self.ledger.last_success(key) != last
        except Exception:
            return True  # its run reads the row again, and fails

    def run_again(self, tenant_id: str, account: str, module: str, person_id: str) -> str:
        """Run one job now because a person asked for it (after a provider was down, for example), under the same
        lease, limits and checks as in a tick, and as this slot's run. Every alert names the person, and so does the
        journal once the collector has answered; a run that failed before that names the person in its alert only. The
        caller takes `person_id` from the verified session and checks the permission; the first one is to be the staff
        screen of plan row PLT-019."""
        key = (tenant_id, account, module)
        if key not in self._collectors or not person_ok(person_id):
            raise ReconcileError("a run by hand needs an enrolled job and the id of the person who asks for it")
        return self._contained(key, self._now(), {}, person_id)

    def _contained(self, key: tuple[str, str, str], slot_now: int, hung: dict[str | None, set[str]],
                   person_id: str | None = None) -> str:
        """One run and its status; whatever goes wrong in it is an alert of this job only. `hung` holds, for each
        provider, the tenants whose collector was given up in this tick."""
        detail = {"tenant_id": key[0], "account": key[1], "module": key[2]}
        if key in self._providers:
            detail["provider"] = self._providers[key]
        if person_id is not None:
            detail["person_id"] = person_id
        try:
            status = self._run(key, slot_now, hung, person_id)
            if status == OVERLAP_REFUSED and not self._alert(OVERLAP_REFUSED, detail):
                return FAILED_ALERT_LOST
            return status
        except AlertLost:
            return FAILED_ALERT_LOST  # the channel already failed; the missed check escalates
        except KeyboardInterrupt:
            raise  # an operator stop; the run's lease is already released
        except BaseException as exc:  # SystemExit from a collector included: contained per job
            STOP.held = True  # a real failure is reported, also beside a stop
            try:
                if STOP.caused(exc):
                    raise KeyboardInterrupt from None
                if isinstance(exc, CollectorTimeout):
                    hung.setdefault(self._providers.get(key), set()).add(key[0])
                sent = self._alert("job_failed", {**detail, "error": type(exc).__name__})
                return FAILED if sent else FAILED_ALERT_LOST
            finally:
                STOP.held = False

    def _refuse_start(self, key: tuple[str, str, str], hung: dict[str | None, set[str]]) -> None:
        cfg, provider = self.config, self._providers.get(key)
        with self._turn:
            if key in self._running:
                raise CollectorStuck("an earlier collector of this job is still running")
            running = sum(self._providers.get(k) == provider for k in self._running)
            if provider is not None and (len(hung.get(provider, ())) >= cfg.max_hung_tenants_per_provider
                                         or 2 * running >= cfg.max_running_collectors):
                raise ProviderDown("collectors of this provider hang")
            if len(self._running) >= cfg.max_running_collectors:
                raise CollectorsFull("too many collectors are still running")
            if sum(k[0] == key[0] for k in self._running) >= cfg.max_running_collectors_per_tenant:
                raise TenantCollectorsFull("too many collectors of this tenant are still running")

    def _run(self, key: tuple[str, str, str], slot_now: int, hung: dict[str | None, set[str]],
             person_id: str | None) -> str:
        """`slot_now` (the tick's start) decides the slot: the due check and the attempt and success stamps. The
        lease, the fence and the run itself use the real time."""
        tenant_id, account, module = key
        cfg, now = self.config, self._now()
        token = None
        STOP.held = True  # a lease that was taken is always given back, so a stop waits for either call
        try:
            token = self.lease.acquire(tenant_id, account, now, cfg.lease_ttl_seconds)
            STOP.held = False
            STOP.check()
            if token is None:
                if person_id is None and self._open_in_slot(key, slot_now):
                    return NOT_DUE  # its own run still goes on, or was cut off and is due again once that lease is over
                return OVERLAP_REFUSED  # not an attempt: the next tick tries again; `check_missed` covers a stuck one
            now = self._now()  # read again under the lease
            if person_id is None and not self._is_due(key, slot_now):
                return NOT_DUE  # under the lease: another tick may have run it; a bad row raises
            self._refuse_start(key, hung)
            if self._open_in_slot(key, slot_now):
                self.ledger.close_attempt(key)  # the second run of a job that was cut off is its last in this slot
            else:
                self.ledger.record_attempt(key, slot_now)
            try:
                self._reconcile(key, slot_now, now, token, person_id)
            except KeyboardInterrupt:
                raise  # cut off, as by a kill: the attempt stays open
            except BaseException as exc:
                STOP.held = True  # until `_contained` has reported it
                if not STOP.caused(exc):  # else it was cut off too
                    try:
                        self.ledger.close_attempt(key)  # failed is an end too: the job is due again in the next slot
                    except Exception:
                        pass  # it stays open and runs once more; the alert names the first error
                raise
            return OK
        finally:
            # First line on purpose. A stop cannot land before it: Python 3.12 runs a signal handler only at the start
            # of a function, after a call and at a loop's jump back, and none of these lies between the `try` and here.
            STOP.held = True
            try:
                if token is not None:
                    self.lease.release(tenant_id, account, token)
            except BaseException as exc:
                exc.__context__ = None  # the stop waits here and cannot have caused it, so `_contained` reports it
                raise
            finally:
                STOP.held = False

    def _reconcile(self, key: tuple[str, str, str], slot_now: int, now: int, token: str,
                   person_id: str | None) -> None:
        (tenant_id, account, module), cfg = key, self.config
        fenced = FencedJournal(self.journal, self.lease, token, tenant_id, account, self._clock)
        state = read_state(fenced, tenant_id, account)
        ctx = RunContext(tenant_id, account, module, now, cfg.grace_seconds, cfg.skew_seconds, state)
        findings, lost = self._collect(key, ctx), []
        if person_id is not None:
            findings.append({"tenant_id": tenant_id, "account": account, "key": "run_by_hand", "result": CLEAR,
                             "person_id": person_id})

        def alert(kind: str, detail: dict) -> None:  # a lost alert never stops the rest of the job's journal
            if not self._alert(kind, detail if person_id is None else {**detail, "person_id": person_id}):
                lost.append(kind)
        run_job(tenant_id, account, module, findings, state, now, fenced,
                FencedApprovals(self.approvals, fenced, tenant_id), alert, cfg.max_age_seconds)
        if not self.lease.holds(tenant_id, account, token, self._now()):
            raise ReconcileError("lease lost before the run finished")
        if lost:
            raise AlertLost("an alert of this run was not delivered")  # not a success: `check_missed` escalates
        self.ledger.record_success(key, slot_now)

    def _collect(self, key: tuple[str, str, str], ctx: RunContext) -> list:
        """A copy of the collector's answer or its own exception, or `CollectorTimeout` once the limit is over."""
        collect, out = self._collectors[key], []
        until = monotonic() + self.config.collector_limit_seconds

        def work() -> None:
            try:
                answer = collect(ctx)
                if not isinstance(answer, list):
                    raise ReconcileError("collector must return a list of findings")
                if len(answer) > self.config.max_findings:
                    raise TooManyFindings("the collector gave more findings than one run may journal")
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
            except Exception as exc:  # no thread to be had; after a stop the thread may run, so the job stays
                if not STOP.caused(exc):
                    self._running.discard(key)
                raise
            while not out and (left := until - monotonic()) > 0:
                self._turn.wait_for(lambda: out, min(left, SLICE_SECONDS))
                STOP.check()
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
        be delivered, for the watchdog to escalate another way.
        The ledger is read for at most `missed_check_limit_seconds`. A read that fails or takes longer raises, with the
        alert `missed_check_failed`. After a whole check whose alerts all went out, `on_alive` gets
        `("check_missed", now)`: whoever receives it alerts when it stays away, which also covers a watch that never
        runs, or that hangs in the alert channel."""
        now, cfg = self._now(), self.config
        required = (now - cfg.missed_tolerance_seconds) // cfg.cadence_seconds  # the slot that must have succeeded
        rows = self._read_ledger()
        if rows is None:
            self._alert("missed_check_failed", {})
            raise ReconcileError("the run ledger could not be read in time")
        missed, self.alert_lost = [], []
        for key in [k for k, _ in rows if not _key_ok(k)]:
            missed.append(key)
            if not self._alert("run_ledger_invalid", {}):
                self.alert_lost.append(key)
        for key, since in sorted((r for r in rows if _key_ok(r[0])), key=lambda r: r[0]):
            if type(since) is not int or since > now or since // cfg.cadence_seconds < required:
                missed.append(key)
                if not self._alert("run_missed", {"tenant_id": key[0], "account": key[1], "module": key[2],
                                                  "since": since if type(since) is int else None}):
                    self.alert_lost.append(key)
        STOP.check()
        if not self.alert_lost:
            self._sent(self._on_alive, "check_missed", now)  # a sign that is lost makes its receiver alert
        return missed

    def _read_ledger(self) -> list[tuple[object, object]] | None:
        """Every ledger key with its last success, or its enrolment if it never succeeded (None if that row cannot be
        read); None for all when the ledger fails or takes too long. One reading thread at a time."""
        until, out = monotonic() + self.config.missed_check_limit_seconds, []

        def since(key: tuple[str, str, str]) -> object:
            try:
                last = self.ledger.last_success(key)
                return self.ledger.enrolled_at(key) if last is None else last
            except Exception:
                return None

        def read() -> None:
            try:
                out.append([(k, since(k) if _key_ok(k) else None) for k in self.ledger.keys()])
            except Exception:
                pass  # nothing in `out`: the check fails

        def join() -> None:
            while self._watch.is_alive() and (left := until - monotonic()) > 0:
                self._watch.join(min(left, SLICE_SECONDS))
                STOP.check()
        if self._watch is not None:
            join()  # an earlier read that has not come back
            if self._watch.is_alive():
                return None
        self._watch = threading.Thread(target=read, name="reconcile-watch", daemon=True)
        self._watch.start()
        join()
        return out[0] if out else None
