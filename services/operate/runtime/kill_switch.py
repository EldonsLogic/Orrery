"""Kill switch and agent grant, looked up by the scheduler on every step (OPR-013, ALP-022, ALP-025, ALP-035, ALP-036;
ADR-0064 Proposed). `KillSource` is the store behind it (no real one here), `SourceKillSwitch` judges the three levels,
`RunGate` is one run's check.

Only the exact value `False` at every level means released: anything else, an error or an answer that took longer than
`LOOKUP_TIMEOUT_S` counts as engaged (unreachable means engaged, ALP-036). A revoked, expired, replaced or unreadable
grant stops the agent the same way (agent-least-privilege section 8). `agent_id` is the id the gateway sees,
`agent_<schedule id>`, from `schedule.gateway_agent_id`. No answer is kept: the maximum age of a cached answer is an open
founder decision (agent-least-privilege section 20, D-4). Engage and release rights, release reasons and their audit
belong to the flag store (section 12), not to this module; the scheduler only reads."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol

LEVELS = ("platform", "tenant", "agent")
LOOKUP_TIMEOUT_S = 2.0      # placeholder: how long one check may take, not how long an answer may be kept


class KillSwitchUnreadable(Exception):
    """A level could not be read as a plain True or False."""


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
    A flag nobody ever set is `False` only when the store was really read; an agent without a grant is `None`."""
    def flag(self, level: str, tenant_id: str, agent_id: str, timeout_s: float) -> bool: ...

    def grant(self, tenant_id: str, agent_id: str, timeout_s: float) -> Grant | None: ...


class KillSwitch(Protocol):
    def engaged(self, tenant_id: str, agent_id: str) -> bool: ...

    def grant(self, tenant_id: str, agent_id: str) -> Grant | None: ...


class SourceKillSwitch:
    """The switch over an injected source: every call reads the source again."""

    def __init__(self, source: KillSource):
        self.source = source

    def engaged(self, tenant_id: str, agent_id: str) -> bool:
        for level in LEVELS:
            held = self.source.flag(level, tenant_id, agent_id, LOOKUP_TIMEOUT_S)
            if held is True:
                return True
            if held is not False:
                raise KillSwitchUnreadable(level)
        return False

    def grant(self, tenant_id: str, agent_id: str) -> Grant | None:
        return self.source.grant(tenant_id, agent_id, LOOKUP_TIMEOUT_S)


class RunGate:
    """One run's check of the switch and the grant. It keeps no released answer, only the first stop, which is final:
    releasing the switch or granting anew lets the next run start, never this one go on."""

    def __init__(self, switch: KillSwitch, tenant_id: str, agent_id: str):
        self._switch, self._ids = switch, (tenant_id, agent_id)
        self._version = None                                      # the grant version this run started on
        self.stop: tuple | None = None                            # (code, detail), two closed words

    def check(self, now) -> tuple | None:
        """None when the agent may take one more step at `now` (the trusted clock), else the stop."""
        if self.stop is None:
            stop = self._look(now)
            if stop is not None:                                  # never cleared by another thread's older answer
                self.stop = stop
        return self.stop

    def _look(self, now) -> tuple | None:
        began, held, grant = time.monotonic(), None, None
        try:
            held = self._switch.engaged(*self._ids)
        except Exception:
            pass
        if held is not False:
            return "kill_switch_engaged", "engaged" if held is True else "unreachable"
        try:
            grant = self._switch.grant(*self._ids)
        except Exception:
            pass
        if time.monotonic() - began > LOOKUP_TIMEOUT_S:
            return "kill_switch_engaged", "unreachable"           # the switch may have moved since it answered
        return self._judge(grant, now)

    def _judge(self, g, now) -> tuple | None:
        if not (type(g) is Grant and (g.tenant_id, g.agent_id) == self._ids and type(g.version) is int
                and g.version > 0 and type(g.active) is bool and type(g.expires_at) is int):
            return "grant_not_active", "unreachable"              # no grant and another tenant's grant look the same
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
