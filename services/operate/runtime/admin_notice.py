"""What people are told about a scheduled agent (OPR-013, ALP-026; ADR-0064 item 9 and ADR-0169, both Proposed).

The scheduler builds an `AgentNotice` from its own store, never from a request, and hands it to a notifier. A notice holds
ids and codes only: no text, amount, name, tool argument or model output. What a person reads comes from the i18n
catalogue through `message_key`. A notifier raises on any failure; the scheduler keeps the notice and tries again, so the
same notice can arrive twice with the same `notice_id`, and late: it tells what happened at `at`.

`AppNotifier` is the real one for the list inside the app: it asks at that moment who may know, and writes one event into
the company's own stream. That event is the delivery (`agui/outbox.py` shows it to the people it names) and its audit."""
from __future__ import annotations

import logging
import math
import re
from dataclasses import asdict, dataclass
from typing import Protocol

log = logging.getLogger("schedule")
PAUSES = {"owner_permission_lost": "paused_permission", "budget_exhausted": "paused_budget",
          "repeated_failures": "paused_failures"}                 # a pause: the owner and the admins are told
COST_UNKNOWN = "run_cost_unknown"       # it makes no model call until a cost is known or its owner starts it again
STATES = frozenset({"run_off", "run_not_allowed", "run_not_in_country", COST_UNKNOWN})   # told once while it lasts
RUN_ENDS = frozenset({"run_done", "run_drafts", "run_failed", "run_capped"}) | STATES    # how a run ended: only the owner
MESSAGE_KEY = "notifications.agents.{kind}"
MAX_RECIPIENTS = 100


class NoTenantAdmins(Exception):
    """The tenant has no admin on record: the notice stays pending for one. `owner_told`: the owner has it already."""

    def __init__(self, owner_told: bool = False):
        super().__init__()
        self.owner_told = owner_told


@dataclass(frozen=True)
class AgentNotice:
    notice_id: str
    tenant_id: str
    schedule_id: str
    owner_id: str
    reason: str
    version: int
    at: float | None
    agent_role: str = ""                                          # the owner needs it to see a run
    drafts: int = 0
    owner_told: bool = False                                      # of a pause: only the admins are still to be told

    def __post_init__(self):
        if self.reason not in PAUSES and self.reason not in RUN_ENDS:
            raise ValueError("unknown reason")
        if not (all(isinstance(v, str) and v for v in (self.tenant_id, self.schedule_id, self.owner_id))
                and type(self.version) is int and isinstance(self.agent_role, str)
                and (self.at is None or (type(self.at) in (int, float) and math.isfinite(self.at)))
                and type(self.owner_told) is bool and type(self.drafts) is int and (self.drafts > 0) == (self.reason == "run_drafts")
                and self._names_itself()):
            raise ValueError("malformed notice")

    def _names_itself(self) -> bool:
        if self.reason in PAUSES:
            return self.notice_id == f"{self.schedule_id}_v{self.version}_suspended"
        return bool(re.fullmatch(rf"srun_{re.escape(self.schedule_id)}_v\d+_\d+_end", str(self.notice_id)))

    @property
    def kind(self) -> str:
        return PAUSES.get(self.reason, self.reason)

    @property
    def message_key(self) -> str:
        return MESSAGE_KEY.format(kind=self.kind)                 # derived from the checked reason, never supplied

    def as_dict(self) -> dict:
        return asdict(self) | {"message_key": self.message_key}


def notice_for(tenant_id, schedule_id, owner_id, reason, version, at) -> AgentNotice:
    """The notice of a pause."""
    return AgentNotice(f"{schedule_id}_v{version}_suspended", tenant_id, schedule_id, owner_id, reason, version, at)


class Notifier(Protocol):
    def notify(self, notice: AgentNotice) -> None:
        """Deliver to the people of `notice.tenant_id` who may know, idempotent per (`tenant_id`, `notice_id`) and per
        person. Raise on any failure; never deliver across tenants. Called in a thread of its own and given up after
        `schedule.NOTIFY_TIMEOUT_S`; then the notice is tried again, so no step of it may wait that long."""


class AppNotifier:
    """`admins_of(tenant)` and `roles_of(tenant, user)` answer for this moment, as tuples of ids; `emit` is the way to the
    audit sink. The host gives all three a time limit, for the last with `Scheduler.audit`. A person who lost the role, or
    left the company, since the run is not told."""

    def __init__(self, admins_of, roles_of, emit):
        if not (callable(admins_of) and callable(roles_of) and callable(emit)):
            raise TypeError("admins_of, roles_of and emit are required")
        self._admins_of, self._roles_of, self._emit = admins_of, roles_of, emit

    def notify(self, notice: AgentNotice) -> None:
        """In a company without an admin the owner is told of a pause, once, and the notice waits for an admin."""
        roles, admins = _ids(self._roles_of(notice.tenant_id, notice.owner_id)), None
        if notice.reason in PAUSES:
            admins = _ids(self._admins_of(notice.tenant_id))
            people = [a for a in admins if not (notice.owner_told and a == notice.owner_id)]
            if roles and not notice.owner_told:
                people.insert(0, notice.owner_id)
        else:
            people = [notice.owner_id] if notice.agent_role in roles else []
        if people:
            self._tell(notice, people)
        elif admins != ():
            log.info("notice %s: nobody may see it any more", notice.notice_id)
        if admins == ():
            raise NoTenantAdmins(owner_told=bool(people))

    def _tell(self, notice: AgentNotice, people: list) -> None:
        people = list(dict.fromkeys(people))
        if len(people) > MAX_RECIPIENTS:                          # what one event may name; the owner is the first
            log.error("notice %s: %d of %d people are not told", notice.notice_id, len(people) - MAX_RECIPIENTS, len(people))
        self._emit({"type": "agent.notice_sent", "tenant_id": notice.tenant_id, "subject": notice.schedule_id, "data": {
            "notice_id": notice.notice_id, "schedule_id": notice.schedule_id, "owner_id": notice.owner_id,
            "kind": notice.kind, "drafts": notice.drafts, "at": notice.at,
            "recipients": people[:MAX_RECIPIENTS]}})


def _ids(answer) -> tuple:
    if not (isinstance(answer, tuple) and all(isinstance(v, str) and v for v in answer)):
        raise ValueError("not a tuple of ids")                    # unknown is not "nobody": the notice is tried again
    return answer


class FakeAdminNotifier:
    """In-memory notifier for tests: `admins` maps tenant id to that tenant's admin user ids. `sent` holds the pauses,
    `ends` the ends of runs."""

    def __init__(self, admins: dict):
        self._admins = {t: tuple(a) for t, a in admins.items()}
        self.sent: list = []
        self.ends: list = []
        self.inbox: dict = {}

    def notify(self, notice: AgentNotice) -> None:
        if not isinstance(notice, AgentNotice):
            raise TypeError("not a notice")
        if any((n.tenant_id, n.notice_id) == (notice.tenant_id, notice.notice_id) for n in self.sent + self.ends):
            return                                                # idempotent per tenant and notice id
        if notice.reason in RUN_ENDS:
            self.ends.append(notice)
            return
        admins = self._admins.get(notice.tenant_id, ())
        if not admins:
            raise NoTenantAdmins
        self.sent.append(notice)
        for user in admins:
            self.inbox.setdefault(user, []).append(notice)
