"""Agent grants, the schedules their owners confirmed, and agent runs (PLT-056; Proposed ADR-0120 item 7).

`agent_pg.py` is the durable store on PostgreSQL; the rules are in its SQL functions (`migrations/0001_agents.sql`).
`InMemoryAgentStore` here follows the same rules for tests, held to them by one contract test over both. Every write is
one transaction, refuses with IDN-077 (the grant) or IDN-079 (the schedule or the run), and any failure is IDN-078.

This layer checks no caller. The desk that verifies who asks comes with the second half of PLT-056; until then nothing
outside the tests calls it. **No chat run can be started:** identity has no source that says whose a chat thread is and
which agent it talks to (Q-936), so there is no function that writes one."""

import json
import threading
import time
from dataclasses import dataclass, replace
from typing import Optional, Protocol

from .agent_tokens import AgentGrant
from .errors import IdentityError
from .run_registry import RUN_MAX_AGE, AgentRun, RunStatus
from .tokens import _is_int, _is_str

STOPPED = frozenset({"paused", "suspended", "expired", "revoked", "killed"})  # agent-least-privilege section 15
ENDS = {"completed": RunStatus.FINISHED, "failed": RunStatus.FINISHED, "cancelled": RunStatus.CANCELLED,
        "killed": RunStatus.CANCELLED, "revoked": RunStatus.CANCELLED}


@dataclass(frozen=True)
class ConfirmedSchedule:
    """What the owner said yes to with their own session: the "stored schedule" of the second check (Q-936). A change of
    anything in it, the grant's version included, is a new version that the owner confirms again."""
    tenant_id: str
    schedule_id: str
    version: int
    owner_id: str
    agent_id: str
    grant_id: str
    grant_version: int
    start_at: int
    cadence_s: int
    window_s: int  # a slot may start this long after it is due
    session_version: int  # the owner's when they confirmed: when their sessions are revoked, they confirm again
    active: bool = True
    held: Optional[int] = None  # the number of the stop by another than the owner: only a release that names it confirms again

    def __post_init__(self):
        if (not all(_is_str(v) for v in (self.tenant_id, self.schedule_id, self.owner_id, self.agent_id, self.grant_id))
                or not all(_is_int(v) and v >= 1 for v in (self.version, self.grant_version, self.cadence_s, self.window_s,
                                                          self.session_version))
                or not _is_int(self.start_at) or self.start_at < 0 or self.window_s > self.cadence_s
                or type(self.active) is not bool or self.held is not None and not (_is_int(self.held) and self.held >= 1)):
            raise IdentityError("IDN-051")


@dataclass(frozen=True)
class AgentStop:
    """What a release of this agent lifts. `why` is the word of the refusal: agent_killed or agent_restored while the agent
    is held, also when its grant was suspended after that, otherwise grant_stopped (suspended). `number` is that of the last
    stop: what the release names."""
    why: str
    number: int


class AgentStore(Protocol):
    """With `AgentGrantPort` and `AgentRunPort`: what a method wrote is durable when it returns, and every method but
    `sweep` ends by itself in under 2 s."""

    def get_grant(self, tenant_id: str, grant_id: str) -> Optional[AgentGrant]: ...

    def grant_of_agent(self, tenant_id: str, agent_id: str) -> Optional[AgentGrant]:
        """The one grant of this agent that is not revoked. None says nothing of a kill: `stop_of_agent` does."""

    def stop_of_agent(self, tenant_id: str, agent_id: str) -> Optional[AgentStop]: ...

    def put_grant(self, grant: AgentGrant, *, release: Optional[int] = None) -> None:
        """Version 1 is new; any other replaces exactly the one before, unless that is revoked. Ends its open runs. A
        suspended grant needs `release` (grant_stopped), and so does any grant, a new one too, of an agent that was killed
        (agent_killed) or whose company was reopened after a restore (agent_restored). `release` is the
        number of the stop that the releaser saw (`stop_of_agent`): after a later stop it is release_stale. It ends the hold;
        who may release is for the caller to check (agent-least-privilege section 12)."""

    def stop_grant(self, tenant_id: str, grant_id: str, state: str) -> None:
        """Off, a new version and its open runs ended, in one write. A stop never weakens an earlier one. A
        kill is for the agent: it stops the grant the agent has now, and stays when that grant is revoked."""

    def get_schedule(self, tenant_id: str, schedule_id: str) -> Optional[ConfirmedSchedule]: ...

    def confirm_schedule(self, schedule: ConfirmedSchedule, *, release: Optional[int] = None) -> None:
        """On the owner's own grant as it is now. Ends the open run of an earlier version. A `held` schedule needs that
        number as `release`; who may give it is for the caller to check."""

    def stop_schedule(self, tenant_id: str, schedule_id: str, *, by_owner: bool = False) -> None:
        """Off, and its open run ended. Unless its owner stopped it (`by_owner`, which the caller checks), it is `held`."""

    def start_scheduled(self, tenant_id: str, schedule_id: str, version: int, slot: int,
                        session_version: int) -> AgentRun:
        """Agent, person and grant come from the confirmed schedule, the account from the caller's login, the id and the
        time from the store. Only the slot that is due, and each due moment once, however its run ended and whatever the
        version: after an edit only a moment later than the last one that ran. `session_version` is the owner's now."""

    def get_run(self, tenant_id: str, run_id: str) -> Optional[AgentRun]: ...

    def claim_mint(self, tenant_id: str, run_id: str, version: int) -> bool: ...

    def end_run(self, tenant_id: str, run_id: str, why: str, *, control: bool = False) -> bool:
        """False: it had ended before, and that end stands. Without `control`, only a run of the runtime's own account."""

    def sweep(self) -> tuple:
        """Ends the runs whose process is gone, company by company. The (company, run id) of each."""


def check_release(release) -> None:
    if release is not None and not (_is_int(release) and release >= 1):
        raise IdentityError("IDN-051", "release")


def check_terms(terms) -> None:
    """The rest of the grant (role, tools, scope, caps) as one JSON object in one spelling, so its text can be compared."""
    try:
        found = json.loads(terms) if _is_str(terms) else None
        good = isinstance(found, dict) and json.dumps(found, sort_keys=True, separators=(",", ":"),
                                                      ensure_ascii=False) == terms
    except (ValueError, RecursionError):
        good = False
    if not good:
        raise IdentityError("IDN-051", "terms")


_RANKS = ("active", "paused", "expired", "suspended", "killed", "revoked")  # a stop only goes to the right


class InMemoryAgentStore:
    """For tests: gone with its process, so no route may use it (Q-151)."""

    def __init__(self, runtime_id: str = "svc-runtime", clock=time.time):
        self._runtime, self._clock, self._lock = runtime_id, clock, threading.Lock()
        self._grants, self._states, self._schedules, self._runs = {}, {}, {}, {}
        self._last_due, self._stops, self._n = {}, {}, 0  # _stops: (company, agent) -> (why, number)

    def _now(self) -> int:
        return int(self._clock())

    def _live(self, key) -> bool:
        return key in self._grants and self._states[key] == "active" and self._now() < self._grants[key].expires_at

    def get_grant(self, tenant_id, grant_id):
        with self._lock:
            found = self._grants.get((tenant_id, grant_id))
            return found and replace(found, active=self._live((tenant_id, grant_id)))

    def grant_of_agent(self, tenant_id, agent_id):
        with self._lock:
            for key, g in self._grants.items():
                if key[0] == tenant_id and g.agent_id == agent_id and self._states[key] != "revoked":
                    return replace(g, active=self._live(key))

    def stop_of_agent(self, tenant_id, agent_id):
        found = self._stops.get((tenant_id, agent_id))
        return found and AgentStop(*found)

    def _next(self) -> int:
        self._n += 1
        return self._n

    def put_grant(self, grant, *, release=None):
        check_terms(grant.terms)
        check_release(release)
        key = (grant.tenant_id, grant.grant_id)
        with self._lock:
            if grant.expires_at <= self._now():
                raise IdentityError("IDN-077", "grant_expired")
            why, number = self._stops.get((key[0], grant.agent_id), (None, None))
            if release is None and why is not None:
                raise IdentityError("IDN-077", why)
            if release is not None and release != number:
                raise IdentityError("IDN-077", "release_stale")
            old = self._grants.get(key)
            taken = any(k[0] == key[0] and g.agent_id == grant.agent_id and self._states[k] != "revoked"
                        for k, g in self._grants.items())
            if (old is not None or taken) if grant.version == 1 else (
                    old is None or self._states[key] == "revoked" or old.version != grant.version - 1
                    or (old.agent_id, old.owner_id) != (grant.agent_id, grant.owner_id)):
                raise IdentityError("IDN-077", "grant_raced")
            self._stops.pop((key[0], grant.agent_id), None)
            self._grants[key], self._states[key] = grant, "active"
            self._end_open(key[0], grant_id=key[1])

    def stop_grant(self, tenant_id, grant_id, state):
        if state not in STOPPED:
            raise IdentityError("IDN-051")
        key = (tenant_id, grant_id)
        with self._lock:
            if key not in self._grants:
                raise IdentityError("IDN-077", "grant_unknown")
            whom = self._grants[key].agent_id
            if state == "killed":
                self._stops[(tenant_id, whom)] = ("agent_killed", self._next())
                key = next((k for k, g in self._grants.items() if k[0] == tenant_id and g.agent_id == whom
                            and self._states[k] != "revoked"), key)
            was = self._states[key]
            why, _ = self._stops.get((tenant_id, whom), ("grant_stopped", 0))
            counts = _RANKS.index(state) > _RANKS.index(was) or state == was and state in ("suspended", "killed")
            if state == "suspended" and (counts or why != "grant_stopped"):  # for a held agent always, and its word stays
                self._stops[(tenant_id, whom)] = (why, self._next())
            if counts:
                if was == "suspended" and state == "revoked" and why == "grant_stopped":
                    del self._stops[(tenant_id, whom)]  # a suspension ends with its grant, a hold does not
                self._grants[key] = replace(self._grants[key], version=self._grants[key].version + 1)
                self._states[key] = state
            self._end_open(tenant_id, grant_id=key[1])

    def _end_open(self, tenant_id, **which) -> None:
        for key, r in self._runs.items():
            if key[0] == tenant_id and r.status is RunStatus.RUNNING and all(getattr(r, k) == v for k, v in which.items()):
                self._runs[key] = replace(r, status=RunStatus.CANCELLED, version=r.version + 1)

    def get_schedule(self, tenant_id, schedule_id):
        return self._schedules.get((tenant_id, schedule_id))

    def confirm_schedule(self, schedule, *, release=None):
        check_release(release)
        s, key = schedule, (schedule.tenant_id, schedule.schedule_id)
        with self._lock:
            g = self._grants.get((s.tenant_id, s.grant_id))
            if not self._live((s.tenant_id, s.grant_id)) or (g.agent_id, g.owner_id, g.version) != (
                    s.agent_id, s.owner_id, s.grant_version):
                raise IdentityError("IDN-077", "grant_other")
            old = self._schedules.get(key)
            halted = old and old.held
            if release is None and halted is not None:
                raise IdentityError("IDN-079", "schedule_stopped")
            if release is not None and release != halted:
                raise IdentityError("IDN-079", "release_stale")
            if old is not None and (old.version >= s.version or old.owner_id != s.owner_id):
                raise IdentityError("IDN-079", "schedule_raced")
            self._schedules[key] = replace(s, active=True, held=None)
            self._end_open(s.tenant_id, schedule_id=s.schedule_id)

    def stop_schedule(self, tenant_id, schedule_id, *, by_owner=False):
        with self._lock:
            old = self._schedules.get((tenant_id, schedule_id))
            if old is None:
                raise IdentityError("IDN-079", "schedule_unknown")
            self._schedules[(tenant_id, schedule_id)] = replace(old, active=False, held=old.held if by_owner else self._next())
            self._end_open(tenant_id, schedule_id=schedule_id)

    def start_scheduled(self, tenant_id, schedule_id, version, slot, session_version):
        with self._lock:
            s, now = self._schedules.get((tenant_id, schedule_id)), self._now()
            for refused, why in ((s is None, "schedule_unknown"), (s and not s.active, "schedule_off"),
                                 (s and s.version != version, "schedule_other"),
                                 (s and s.session_version != session_version, "confirmation_ended"),
                                 (s and not (slot >= 0 and 0 <= now - s.start_at - slot * s.cadence_s < s.window_s),
                                  "slot_not_due"),
                                 (s and s.start_at + slot * s.cadence_s <= self._last_due.get((tenant_id, schedule_id), -1),
                                  "slot_used")):
                if refused:
                    raise IdentityError("IDN-079", why)
            g = self._grants[(tenant_id, s.grant_id)]
            if not self._live((tenant_id, s.grant_id)) or (g.owner_id, g.version) != (s.owner_id, s.grant_version):
                raise IdentityError("IDN-077", "grant_other")
            due = s.start_at + slot * s.cadence_s
            key = (tenant_id, f"srun_{schedule_id}_v{version}_{due}")
            if any(k[0] == tenant_id and r.schedule_id == schedule_id and r.status is RunStatus.RUNNING
                   for k, r in self._runs.items()):
                raise IdentityError("IDN-079", "run_open")
            self._runs[key] = AgentRun(*key, self._runtime, s.agent_id, s.grant_id, s.grant_version, s.owner_id,
                                       session_version, None, now, schedule_id=schedule_id)
            self._last_due[(tenant_id, schedule_id)] = due
            return self._runs[key]

    def get_run(self, tenant_id, run_id):
        return self._runs.get((tenant_id, run_id))

    def claim_mint(self, tenant_id, run_id, version):
        with self._lock:
            run = self._runs.get((tenant_id, run_id))
            if run is None or run.status is not RunStatus.RUNNING or run.version != version:
                return False
            self._runs[(tenant_id, run_id)] = replace(run, version=version + 1)
            return True

    def end_run(self, tenant_id, run_id, why, *, control=False):
        if why not in ENDS:
            raise IdentityError("IDN-051")
        with self._lock:
            run = self._runs.get((tenant_id, run_id))
            if run is None or not control and run.runtime_id != self._runtime:
                raise IdentityError("IDN-079", "run_unknown")
            if run.status is not RunStatus.RUNNING:
                return False
            self._runs[(tenant_id, run_id)] = replace(run, status=ENDS[why], version=run.version + 1)
            return True

    def sweep(self):
        with self._lock:
            gone = [k for k, r in self._runs.items()
                    if r.status is RunStatus.RUNNING and abs(r.started_at - self._now()) > RUN_MAX_AGE]
            for key in gone:
                run = self._runs[key]
                self._runs[key] = replace(run, status=RunStatus.FINISHED, version=run.version + 1)
            return tuple(gone)
