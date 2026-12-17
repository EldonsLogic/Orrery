"""Kill-switch flag read by the scheduler (OPR-013, ALP-025, ALP-035, ALP-036; ADR-0064 Proposed). Port plus fake.

`engaged(tenant_id, agent_id)` answers whether the platform-wide, tenant or per-agent switch stops this scheduled agent
(`agent_id` is the id the gateway sees, `agent_<schedule id>`, from `schedule.gateway_agent_id`). Only the exact value `False` means released: any other answer, or an error, counts as
engaged (unreachable means engaged, ALP-036). Engage and release rights, release reasons and their audit belong to the
flag store (agent-least-privilege section 12), not to this port; the scheduler only reads it."""
from __future__ import annotations

from typing import Protocol

LEVELS = frozenset({"platform", "tenant", "agent"})


class KillSwitch(Protocol):
    def engaged(self, tenant_id: str, agent_id: str) -> bool: ...


class FakeKillSwitch:
    """In-memory flags for tests: platform-wide, per tenant, and per (tenant, agent)."""

    def __init__(self):
        self._on: set = set()

    @staticmethod
    def _key(level, tenant_id, agent_id):
        if level not in LEVELS:
            raise ValueError("unknown kill-switch level")
        return {"platform": ("platform",), "tenant": ("tenant", tenant_id),
                "agent": ("agent", tenant_id, agent_id)}[level]

    def engage(self, level: str, tenant_id: str | None = None, agent_id: str | None = None) -> None:
        self._on.add(self._key(level, tenant_id, agent_id))

    def release(self, level: str, tenant_id: str | None = None, agent_id: str | None = None) -> None:
        self._on.discard(self._key(level, tenant_id, agent_id))

    def engaged(self, tenant_id: str, agent_id: str) -> bool:
        return bool({("platform",), ("tenant", tenant_id), ("agent", tenant_id, agent_id)} & self._on)
