"""Run registry port (PLT-034, Q-853 "for a run it started"; Proposed ADR-0120).

The registry holds one row per agent run the runtime started. `issue_run_token` reads
the row first and claims it last, so a token leaves only for a run that was started by
the calling runtime account with the same agent, grant and version, person, session
version and thread, and that is still running at the claim. A run of another tenant is
refused exactly like one that does not exist. The durable registry is `agent_pg.PostgresAgentStore`;
what it guarantees is on the port below and in the README."""

import threading
from dataclasses import dataclass, replace
from enum import Enum
from typing import Optional, Protocol

from .errors import IdentityError
from .tokens import _is_int, _is_str

RUN_MAX_AGE = 600  # seconds; the longest run the scheduler allows (its MAX_RUN_S)
REGISTRY_MAX_WAIT = 2  # whole seconds for one registry call, from asking to its answer


class RunStatus(Enum):
    RUNNING = "running"
    FINISHED = "finished"  # completed or failed
    CANCELLED = "cancelled"  # stopped by a person, a kill or a revoked grant


@dataclass(frozen=True)
class AgentRun:
    tenant_id: str
    run_id: str
    runtime_id: str  # the verified service account that started the run
    agent_id: str
    grant_id: str
    grant_version: int  # at the start: a grant changed mid-run ends minting for the run
    on_behalf_of: str
    obo_session_version: int  # of the session (or schedule owner) that started the run
    thread_id: Optional[str]
    started_at: int
    status: RunStatus = RunStatus.RUNNING
    version: int = 1  # raised by every change of the row: a claim, the end
    # What the start was checked against (Q-936): exactly one is set. A scheduled run has no thread (Q-937).
    session_id: Optional[str] = None
    schedule_id: Optional[str] = None

    def __post_init__(self):
        if not _well_formed(self):
            raise IdentityError("IDN-051")


def _well_formed(run) -> bool:
    return (type(run) is AgentRun
            and all(_is_str(v) for v in (run.tenant_id, run.run_id, run.runtime_id,
                                         run.agent_id, run.grant_id, run.on_behalf_of))
            and all(_is_int(v) and v >= 1 for v in (run.grant_version, run.version,
                                                    run.obo_session_version))
            and (run.thread_id is None or _is_str(run.thread_id))
            and ((_is_str(run.session_id) and run.schedule_id is None)
                 or (_is_str(run.schedule_id) and run.session_id is None and run.thread_id is None))
            and _is_int(run.started_at) and type(run.status) is RunStatus)


class AgentRunPort(Protocol):
    """Each call ends by itself, with an error, in under REGISTRY_MAX_WAIT seconds: the
    mint can refuse a late answer but cannot stop a call that hangs."""

    def get_run(self, tenant_id: str, run_id: str) -> Optional[AgentRun]:
        """The current row of this tenant's run, or None (also for another tenant's)."""

    def claim_mint(self, tenant_id: str, run_id: str, version: int) -> bool:
        """One atomic conditional write: if the run is still running at exactly
        `version`, raise the version and return True; otherwise change nothing and
        return False. The end of a run is atomic with this and raises the version too."""


class InMemoryAgentRuns:
    """Reference port for tests. Not durable: no route may use it (Q-151)."""

    def __init__(self):
        self._runs, self._lock = {}, threading.Lock()

    def start(self, run: AgentRun) -> None:
        with self._lock:
            if (run.tenant_id, run.run_id) in self._runs:
                raise IdentityError("IDN-051", "run_id_used")  # an ended run never restarts
            self._runs[(run.tenant_id, run.run_id)] = run

    def end(self, tenant_id: str, run_id: str, status: RunStatus) -> None:
        with self._lock:
            run = self._runs[(tenant_id, run_id)]
            if run.status is RunStatus.RUNNING:  # the first end stands
                self._runs[(tenant_id, run_id)] = replace(run, status=status,
                                                          version=run.version + 1)

    def get_run(self, tenant_id, run_id):
        return self._runs.get((tenant_id, run_id))

    def claim_mint(self, tenant_id, run_id, version):
        with self._lock:
            run = self._runs.get((tenant_id, run_id))
            if run is None or run.status is not RunStatus.RUNNING or run.version != version:
                return False
            self._runs[(tenant_id, run_id)] = replace(run, version=version + 1)
            return True


def _ask(call, clock, now: int):
    """The registry's answer, or IDN-078 when it fails, answers late or the clock went
    back below the mint's start (`now`) or during this call. Only this call is timed, not
    the grant reads or the signing before it."""
    asked = clock()
    try:
        answer = call()
    except Exception:
        raise IdentityError("IDN-078", "run_lookup") from None
    if not now <= asked <= clock() <= asked + REGISTRY_MAX_WAIT:
        raise IdentityError("IDN-078", "run_late")
    return answer


def read_running(runs, clock, now: int, tenant: str, run_id: str, **started_with) -> int:
    """The version of the run's row, only if it is running, recent and was started with
    exactly `started_with`. Reasons are for the audit line; the code is the same for each."""
    if not _is_str(tenant) or not _is_str(run_id):
        raise IdentityError("IDN-051")
    run = _ask(lambda: runs.get_run(tenant, run_id), clock, now)
    _check(run, tenant, run_id, started_with)
    if not 0 <= now - run.started_at <= RUN_MAX_AGE:
        raise IdentityError("IDN-079", "run_time")
    return run.version


def check_open(runs, tenant: str, run_id: str, **started_with) -> None:
    """For verify: the run is still going, and is the one the token names. Its age is not asked, so a token
    minted near RUN_MAX_AGE can outlive it (Q-934), but only until the store's sweep ends the run: from then on it is
    refused (PLT-056)."""
    try:
        run = runs.get_run(tenant, run_id)
    except Exception:
        raise IdentityError("IDN-078", "run_lookup") from None
    _check(run, tenant, run_id, started_with)


def _check(run, tenant: str, run_id: str, started_with: dict) -> None:
    if run is None:
        raise IdentityError("IDN-079", "run_unknown")
    if not _well_formed(run):
        raise IdentityError("IDN-078", "run_row")
    if run.tenant_id != tenant or run.run_id != run_id:
        raise IdentityError("IDN-079", "run_unknown")  # never hint at another tenant's run
    if run.status is not RunStatus.RUNNING:
        raise IdentityError("IDN-079", "run_ended")
    if any(getattr(run, name) != value for name, value in started_with.items()):
        raise IdentityError("IDN-079", "run_other")


def claim(runs, clock, now: int, tenant: str, run_id: str, version: int) -> None:
    """The mint's last step: refuse if the run ended, or another mint claimed it, since
    `version` was read. It takes no row, so a row the port changes after the read cannot
    move the claim. A claim whose token is then refused only costs a version."""
    won = _ask(lambda: runs.claim_mint(tenant, run_id, version), clock, now)
    if type(won) is not bool:
        raise IdentityError("IDN-078", "run_claim")
    if not won:
        raise IdentityError("IDN-079", "run_raced")
