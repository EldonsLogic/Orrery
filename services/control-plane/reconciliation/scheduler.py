"""Nightly reconciliation scheduler on fakes (PLT-038, record-ownership.md sections 6.3 and 8 point 1).

One job per (tenant, provider account, module). A run takes the lease on its chain (tenant and provider account:
modules on one account share one journal chain), reads the journal through a fence that checks the lease before
every append, asks the module's collector for findings and hands them to `run_job`. A held lease refuses the run
(overlap); a lease lost mid-run stops every further append. `check_missed` alerts on any job with no successful run
for a cadence plus a tolerance; it is separate so a watchdog can call it while the scheduler itself is down.

Thresholds are founder decisions (section 8 point 1, still open). `ScheduleConfig` defaults are placeholders on the
cautious side: a wrong value gives a human an extra alert or a refused run, never a silent miss.
Not built here: a real lease store, a durable run ledger, tenant time zones for the nightly slot, the
`journal_head` audit entry at the end of a run (section 6.3, SEC-040) and the money-kill read-only mode."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

from .reconcile import Approvals, Journal, JournalState, ReconcileError, _nonneg_int, read_state, run_job

HOUR = 3600
OK, FAILED, OVERLAP_REFUSED, FAILED_ALERT_LOST = "ok", "failed", "overlap_refused", "failed_alert_lost"


@dataclass(frozen=True)
class ScheduleConfig:
    """Placeholders until founder point 8.1; each errs toward an extra human alert:
    cadence one day (nightly); a missed run alerts one hour after it was due; grace one hour (a provider late to
    report shows as a discrepancy for a human sooner, and a posting proposal still needs a human approval and is
    refused a second effect by its natural key, section 6.5); skew five minutes (a provider time further ahead is a
    mismatch); a discrepancy re-alerts as aged after one day; a lease lasts two hours (a run that outlives it fails
    and alerts, and a crashed holder blocks the next run for at most that long)."""
    cadence_seconds: int = 24 * HOUR
    missed_tolerance_seconds: int = HOUR
    grace_seconds: int = HOUR
    skew_seconds: int = 300
    max_age_seconds: int = 24 * HOUR
    lease_ttl_seconds: int = 2 * HOUR

    def __post_init__(self) -> None:
        for name in ("cadence_seconds", "missed_tolerance_seconds", "grace_seconds", "skew_seconds",
                     "max_age_seconds", "lease_ttl_seconds"):
            _nonneg_int(name, getattr(self, name))
        if self.cadence_seconds == 0 or self.lease_ttl_seconds == 0:
            raise ReconcileError("cadence and lease must be positive")
        if self.lease_ttl_seconds >= self.cadence_seconds:
            raise ReconcileError("a lease must end before the next run is due")


class Lease(Protocol):
    """One holder per (tenant, provider account). `acquire` returns a fresh token or None while another holds it."""
    def acquire(self, tenant_id: str, account: str, now: int, ttl: int) -> str | None: ...
    def holds(self, tenant_id: str, account: str, token: str, now: int) -> bool: ...
    def release(self, tenant_id: str, account: str, token: str) -> None: ...  # a no-op unless token holds it


class RunLedger(Protocol):
    """Durable per-job record, outside the journal (a run with no findings appends nothing)."""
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

    def append(self, tenant_id: str, account: str, expected_head: int, entry: dict) -> int:
        self._own(tenant_id, account)
        if not self._lease.holds(tenant_id, account, self._token, self._clock()):
            raise ReconcileError("lease lost: the run writes nothing further")
        return self._j.append(tenant_id, account, expected_head, entry)


@dataclass(frozen=True)
class RunContext:
    tenant_id: str
    account: str
    module: str
    now: int
    grace_seconds: int
    skew_seconds: int
    state: JournalState
    journal: FencedJournal


Collector = Callable[[RunContext], list]


def _id_ok(value: object) -> bool:
    return isinstance(value, str) and bool(value)


class Scheduler:
    def __init__(self, config: ScheduleConfig, journal: Journal, approvals: Approvals, lease: Lease,
                 ledger: RunLedger, on_alert: Callable[[str, dict], None], clock: Callable[[], int]) -> None:
        if not isinstance(config, ScheduleConfig):
            raise ReconcileError("config must be a ScheduleConfig")
        self.config, self.journal, self.approvals, self.lease = config, journal, approvals, lease
        self.ledger, self._on_alert, self._clock = ledger, on_alert, clock
        self._collectors: dict[tuple[str, str, str], Collector] = {}

    def _now(self) -> int:
        now = self._clock()
        if type(now) is not int:
            raise ReconcileError("clock must give integer seconds")
        return now

    def _alert(self, kind: str, detail: dict) -> bool:
        try:
            self._on_alert(kind, detail)
            return True
        except Exception:
            return False

    def enrol(self, tenant_id: str, account: str, module: str, collect: Collector) -> None:
        key = (tenant_id, account, module)
        if not all(_id_ok(x) for x in key) or not callable(collect):
            raise ReconcileError("tenant, account and module must be non-empty strings, collector callable")
        if key in self._collectors:
            raise ReconcileError("job already enrolled")
        self._collectors[key] = collect
        self.ledger.enrol(key, self._now())

    def due(self, now: int) -> list[tuple[str, str, str]]:
        out = []
        for key in sorted(self._collectors):
            last = self.ledger.last_attempt(key)
            if last is None or now - last >= self.config.cadence_seconds:
                out.append(key)
        return out

    def tick(self) -> dict[tuple[str, str, str], str]:
        """Run every due job once, each on its own: one failing, refused or losing its alert never stops another."""
        status = {}
        for key in self.due(self._now()):
            tenant_id, account, module = key
            detail = {"tenant_id": tenant_id, "account": account, "module": module}
            try:
                status[key] = self._run(key)
                if status[key] == OVERLAP_REFUSED and not self._alert(OVERLAP_REFUSED, detail):
                    status[key] = FAILED_ALERT_LOST
            except Exception as exc:
                status[key] = FAILED
                if not self._alert("job_failed", {**detail, "error": type(exc).__name__}):
                    status[key] = FAILED_ALERT_LOST
        return status

    def _run(self, key: tuple[str, str, str]) -> str:
        tenant_id, account, module = key
        cfg, now = self.config, self._now()
        token = self.lease.acquire(tenant_id, account, now, cfg.lease_ttl_seconds)
        if token is None:
            return OVERLAP_REFUSED  # not an attempt: the next tick tries again; `check_missed` covers a stuck holder
        try:
            self.ledger.record_attempt(key, now)
            fenced = FencedJournal(self.journal, self.lease, token, tenant_id, account, self._clock)
            state = read_state(fenced, tenant_id, account)
            ctx = RunContext(tenant_id, account, module, now, cfg.grace_seconds, cfg.skew_seconds, state, fenced)
            findings = self._collectors[key](ctx)
            if not isinstance(findings, list):
                raise ReconcileError("collector must return a list of findings")
            run_job(tenant_id, account, module, findings, state, now, fenced, self.approvals, self._on_alert,
                    cfg.max_age_seconds)
            if not self.lease.holds(tenant_id, account, token, self._now()):
                raise ReconcileError("lease lost before the run finished")
            self.ledger.record_success(key, now)
            return OK
        finally:
            self.lease.release(tenant_id, account, token)

    def check_missed(self) -> list[tuple[str, str, str]]:
        """Jobs with no successful run for cadence plus tolerance, counted from enrolment if they never ran. Reads
        only the ledger, so a watchdog can call it while `tick` is not running; each missed job is alerted on its
        own."""
        now, cfg = self._now(), self.config
        limit = cfg.cadence_seconds + cfg.missed_tolerance_seconds
        missed = []
        for key in sorted(self.ledger.keys()):
            last = self.ledger.last_success(key)
            since = self.ledger.enrolled_at(key) if last is None else last
            if now - since > limit:
                missed.append(key)
                self._alert("run_missed", {"tenant_id": key[0], "account": key[1], "module": key[2],
                                           "since": since})
        return missed
