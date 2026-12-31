"""The scheduler's side of agent run tokens (PLT-056, ADR-0120): each run is registered with identity before its first
model call, and its end is saved before it is reported.

`desk` is identity's `AgentRunDesk`, or the client of the service that holds it; `service_token()` gives this process's own
service token, fresh enough for one call. Every call is given up after `LIMIT_S`. This side sends which schedule, slot,
agent and owner it means to run; identity compares them with what the owner confirmed there, and answers with the id."""
from __future__ import annotations

from .limited import Limited

LIMIT_S = 2.0


class RunIdentity:
    def __init__(self, desk, service_token, limit_s: float = LIMIT_S):
        if not callable(service_token):
            raise TypeError("service_token must be callable")
        self._desk, self._token, self._limited = desk, service_token, Limited(limit_s)

    def start(self, sch, agent_id: str, run_id: str, slot: int) -> None:
        """Raises unless exactly this run is registered now."""
        run = self._limited.call(sch.tenant_id, lambda: self._desk.start_scheduled(
            self._token(), tenant=sch.tenant_id, schedule_id=sch.id, version=sch.version, slot=slot, agent_id=agent_id,
            on_behalf_of=sch.owner_id))
        if (run.tenant_id, run.run_id) != (sch.tenant_id, run_id):
            raise ValueError("another run was registered")

    def end(self, tenant_id: str, run_id: str, how: str) -> None:
        """Returns when the run has ended there, now or before."""
        self._limited.call(tenant_id, lambda: self._desk.end(self._token(), tenant_id, run_id, how))

    def sweep(self) -> None:
        self._limited.call(None, lambda: self._desk.sweep(self._token()))
