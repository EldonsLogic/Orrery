"""Kill switch and agent grant, looked up by the scheduler on every step (OPR-013, ALP-022, ALP-025, ALP-035, ALP-036;
ADR-0064 Proposed). `KillSource` is the store behind it (no real one here), `SourceKillSwitch` judges the three levels,
`RunGate` is one run's check.

Only the exact value `False` at every level means released: anything else, an error or no answer within
`LOOKUP_TIMEOUT_S` counts as engaged (unreachable means engaged, ALP-036). A revoked, expired, replaced or unreadable
grant stops the agent the same way (agent-least-privilege section 8). `agent_id` is the id the gateway sees,
`agent_<schedule id>`, from `schedule.gateway_agent_id`. No answer is kept: every look asks again (agent-least-privilege
section 20, D-4; the partner's yes is pending, as for D-6). Engage and release rights, release reasons and their audit
belong to the flag store (section 12), not to this module; the scheduler only reads."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Protocol

log = logging.getLogger("kill_switch")
LEVELS = ("platform", "tenant", "agent")
LOOKUP_TIMEOUT_S = 2.0      # D-6: how long one check may take, so no step starts later than this after a stop


class KillSwitchUnreadable(Exception):
    """A level could not be read as a plain True or False."""


class NoAnswer(KillSwitchUnreadable):
    """Somebody waited, and the store said nothing in the time it had."""


@dataclass(frozen=True)
class Grant:
    """What the scheduler needs of the grant record (agent-least-privilege section 4.2)."""
    tenant_id: str
    agent_id: str
    version: int            # raised by the store on every change
    active: bool            # False when revoked, suspended or killed
    expires_at: int         # epoch seconds; every grant has one (section 7)


class KillSource(Protocol):
    """Both return what the store holds now, unconverted, raise when it cannot be read, and give up after `timeout_s`.
    A flag nobody ever set is `False` only when the store was really read; an agent without a grant is `None`.
    Both are called from a thread of their own, never two at once for one agent."""
    def flag(self, level: str, tenant_id: str, agent_id: str, timeout_s: float) -> bool: ...

    def grant(self, tenant_id: str, agent_id: str, timeout_s: float) -> Grant | None: ...


class KillSwitch(Protocol):
    def engaged(self, tenant_id: str, agent_id: str) -> bool: ...

    def grant(self, tenant_id: str, agent_id: str) -> Grant | None: ...


class SourceKillSwitch:
    """The switch over an injected source: every call reads the source again, in a thread of its own that is waited for
    at most `LOOKUP_TIMEOUT_S`. Lookups of one agent take turns, so a source that never returns holds one thread of that
    agent; until it does return, the agent counts as engaged without being looked up again."""

    def __init__(self, source: KillSource):
        self.source = source
        self._open: dict = {}       # (tenant, agent) -> when its running lookup is given up; removed when it returns
        self._turn = threading.Condition()

    def engaged(self, tenant_id: str, agent_id: str) -> bool:
        return self._ask(self._flags, (tenant_id, agent_id))

    def grant(self, tenant_id: str, agent_id: str) -> Grant | None:
        return self._ask(self.source.grant, (tenant_id, agent_id))

    def _flags(self, tenant_id: str, agent_id: str, timeout_s: float) -> bool:
        for level in LEVELS:
            held = self.source.flag(level, tenant_id, agent_id, timeout_s)
            if held is True:
                return True
            if held is not False:
                raise KillSwitchUnreadable(level)
        return False

    def _ask(self, read, ids: tuple):
        until, out, cut_off = time.monotonic() + LOOKUP_TIMEOUT_S, [], []
        share = LOOKUP_TIMEOUT_S / (len(LEVELS) + 1)              # one check asks for every level and the grant

        def work():
            with self._turn:                                      # held by the starter until it waits for the answer
                if cut_off:                                       # nobody waits, and the next lookup may be running
                    return
            try:
                answer = True, read(*ids, share)
            except BaseException as exc:                          # a stop signal reaches the waiting thread, never this
                answer = False, exc
            with self._turn:
                out.append(answer)                                # nobody reads it once the wait is over
                del self._open[ids]
                self._turn.notify_all()
        with self._turn:
            stuck = KillSwitchUnreadable                          # refused at once, which costs the others no time
            while ids in self._open:
                left = min(until, self._open[ids]) - time.monotonic()
                if left <= 0:
                    raise stuck("no answer")                      # logged by the lookup that is stuck, if there is one
                self._turn.wait(left)
                stuck = NoAnswer
            try:
                self._open[ids] = until                           # before the start: a stop signal may end this wait
                threading.Thread(target=work, name="kill-switch-lookup", daemon=True).start()
            except BaseException:                                 # no thread, or a stop signal before or after it began
                cut_off.append(True)                              # first: a thread that did begin then asks nothing
                self._open.pop(ids, None)
                raise
            answered = self._turn.wait_for(lambda: bool(out), until - time.monotonic())
        if not answered:
            log.error("kill switch lookup of %s gave no answer in time; counted as engaged", ids[1])
            raise NoAnswer("no answer")
        good, answer = out[0]
        if not good:
            raise (NoAnswer if isinstance(answer, TimeoutError) else KillSwitchUnreadable)("no answer") from answer
        return answer


class RunGate:
    """One run's check of the switch and the grant. It keeps no released answer, only the first stop, which is final:
    releasing the switch or granting anew lets the next run start, never this one go on.
    `silent` is shared by the runs of one tick: a tenant whose lookup got no answer is in it, and none of its agents is
    looked up again in that tick, so a tenant with many agents waits once and not once for each."""

    def __init__(self, switch: KillSwitch, tenant_id: str, agent_id: str, version: int | None = None,
                 silent: set | None = None):
        self._switch, self._ids = switch, (tenant_id, agent_id)
        self._silent = set() if silent is None else silent
        self._version = version                                   # the grant version this run started on
        self.stop: tuple | None = None                            # (code, detail), two closed words

    def check(self, now) -> tuple | None:
        """None when the agent may take one more step at `now` (the trusted clock), else the stop."""
        if self.stop is None:
            stop = self._look(now)
            if stop is not None:                                  # never cleared by another thread's older answer
                self.stop = stop
        return self.stop

    def _look(self, now) -> tuple | None:
        began, held, grant, answered = time.monotonic(), None, None, False
        if self._ids[0] in self._silent:
            return "kill_switch_engaged", "unreachable"
        try:
            held = self._switch.engaged(*self._ids)
        except Exception as exc:
            self._unheard(exc)
        if held is not False:
            return "kill_switch_engaged", "engaged" if held is True else "unreachable"
        try:
            grant, answered = self._switch.grant(*self._ids), True
        except Exception as exc:
            self._unheard(exc)
        if time.monotonic() - began > LOOKUP_TIMEOUT_S:
            self._silent.add(self._ids[0])
            return "kill_switch_engaged", "unreachable"           # the switch may have moved since it answered
        if answered and grant is None:
            return "grant_not_active", "missing"
        return self._judge(grant, now)

    def _unheard(self, exc: Exception) -> None:
        if isinstance(exc, NoAnswer):                             # an answer that makes no sense is this agent's alone
            self._silent.add(self._ids[0])

    def _judge(self, g, now) -> tuple | None:
        if not (type(g) is Grant and type(g.tenant_id) is str and type(g.agent_id) is str
                and (g.tenant_id, g.agent_id) == self._ids and type(g.version) is int and g.version > 0
                and type(g.active) is bool and type(g.expires_at) is int):
            return "grant_not_active", "unreachable"              # a grant that is not this agent's says nothing about it
        if self._version is None:
            self._version = g.version
        if not g.active or g.version != self._version:
            return "grant_not_active", "revoked"
        return None if now < g.expires_at else ("grant_not_active", "expired")


class InMemoryKillSource:
    """For tests. `flags` and `grants` hold raw values, so a test can store a broken one; an agent whose grant was
    never set has an active one, so tests about other rules need no setup."""

    def __init__(self):
        self.flags: dict = {}
        self.grants: dict = {}

    @staticmethod
    def key(level, tenant_id, agent_id):
        return (level, tenant_id, agent_id)[:LEVELS.index(level) + 1]     # an unknown level is a ValueError

    def flag(self, level, tenant_id, agent_id, timeout_s):
        return self.flags.get(self.key(level, tenant_id, agent_id), False)

    def grant(self, tenant_id, agent_id, timeout_s):
        return self.grants.get((tenant_id, agent_id), Grant(tenant_id, agent_id, 1, True, 4_102_444_800))


class FakeKillSwitch(SourceKillSwitch):
    """The real switch over the in-memory source, with a way to flip each level."""

    def __init__(self):
        super().__init__(InMemoryKillSource())

    def engage(self, level: str, tenant_id: str | None = None, agent_id: str | None = None) -> None:
        self.source.flags[self.source.key(level, tenant_id, agent_id)] = True

    def release(self, level: str, tenant_id: str | None = None, agent_id: str | None = None) -> None:
        self.source.flags[self.source.key(level, tenant_id, agent_id)] = False
