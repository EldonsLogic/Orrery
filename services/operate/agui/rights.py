"""Who sees what in the live feed, from the tenant's real roles and rights (OPR-027, ADR-0097 item 3).

Nothing here is a list of roles of our own. Three sources decide, and the calling user's rights are the only ones used:
- the roles the person holds now: the identity service (control plane). The stream asks it before every item and
  every frame and hands the answer in as `principal.role_ids` (`ports.IdentityAdapter`);
- what a role may read: `plan(tenant_id).tools`, the generated Tool API definitions of the Blueprint revision applied
  now (`requires.roles`, `scopes_by_role`, `field_access`), the same source as for the chat's tools and the search. So
  the feed shows nothing the person could not read there. It is asked for every item: the host keeps the applied
  revision in memory. A plan has a `tenant_id`, its `tools` and the `locations` of the same revision;
- whose record it is: `record(tenant_id, entity, record_id)`, read again for every item, so a record that has just
  moved to another person or branch is judged as it is now.

A removal is told to exactly those who could see the record as it last was, without its name. For that the record
reader keeps the owner and the places of a deleted record; without them nobody is told, and nobody can tell from the
silence that there was a record.

A notice about a scheduled agent has no record of the Blueprint behind it. Who may read it is ADR-0169 item 2, asked again
for every item: only a person it names, and of those the end of a run is for the owner of the agent while they have the
agent's role, a pause for the owner while they are in the company and for the admins of this moment. Whose agent it is
comes from the store of the schedules, never from the event.

Any doubt denies. An error is not a no: it is passed on, and the stream asks again (ADR-0097 item 4)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from privacy.fields import filter_result
from search.service import _LOCATION_SCOPES, Scope, _scope

from .notifications import AGENT_KINDS, MAX_PARAM_CHARS, SURFACES, NameChanged, Notification
from .outbox import APPROVAL_REQUESTED, ENTITIES, Target
from .ports import Principal


@dataclass(frozen=True)
class Record:
    """Facts about one record, read with the platform's own access. Nothing of it is shown before `authorize` agreed."""
    tenant_id: str
    entity: str
    id: str  # our own id, the one in the event's subject; never the engine's name for the record
    owner: str = ""  # person id
    places: tuple = ()  # the plan's location ids in all its location fields: both warehouses of a transfer
    title_field: str = ""  # the Blueprint field the title comes from
    title: str = ""
    deleted: bool = False  # owner and places are the last ones it had; the title is not used


class FeedRights:
    """The three answers `UpdatesConfig` and `OutboxNotificationFeed` need: `surface_roles`, `resolve`, `authorize`."""

    def __init__(self, plan: Callable[[str], Any], record: Callable[[str, str, str], Optional[Record]], *,
                 agent: Callable[[str, str], Optional[tuple]], admins_of: Callable[[str], tuple]):
        """`agent(tenant_id, schedule_id)`: its owner and its role now, or None (`ScheduleStore.whose`).
        `admins_of(tenant_id)`: the ids of the company's admins now, the same port as the notifier's."""
        self._plan, self._record, self._agent, self._admins_of = plan, record, agent, admins_of

    def _applied(self, tenant_id: str) -> Any:
        """The plan every right here is read from. One that is not this company's is a fault that must be seen, not a no."""
        plan = self._plan(tenant_id)
        if plan.tenant_id != tenant_id:
            raise ValueError("the plan is not this company's")
        return plan

    def surface_roles(self, tenant_id: str) -> dict:
        """surface -> the roles it is open to: those that may read at least one kind of record shown there.
        `agents` is open to every role that the Blueprint gives any tool to: which of them owns an agent or is an admin is no
        matter of roles, and `authorize` asks it for each person and notice."""
        tools, out = list(self._applied(tenant_id).tools), {s: set() for s in SURFACES}
        for entity, (surface, _) in ENTITIES.items():
            out[surface] |= _audience(_reading(tools, entity))
        out["agents"] = set().union(*(_named(t) for t in tools))
        return {surface: frozenset(roles) for surface, roles in out.items()}

    def resolve(self, tenant_id: str, event: dict) -> Target | None:
        """The roles an event is for and the record's name. Only a first cut: `authorize` decides per person."""
        entity, tools = event["subject"]["entity"], list(self._applied(tenant_id).tools)
        roles = _audience(_reading(tools, entity))
        if event["type"] == APPROVAL_REQUESTED:
            roles = roles & _approvers(tools, entity)
        removal = event["type"] == f"{entity}.deleted"
        record = self._read(tenant_id, entity, event["subject"]["id"], removal) if roles else None
        if record is None:
            return None
        return Target(ref_id=record.id, audience_roles=tuple(sorted(roles)),
                      params={"name": record.title[:MAX_PARAM_CHARS]} if record.title and not removal else {})

    def authorize(self, principal: Principal, n: Notification) -> frozenset | None:
        """The parts of the text this person may see of this record now, or None: not this record."""
        if n.surface == "agents":
            return self._about_an_agent(principal, n)
        tools = list(self._applied(principal.tenant_id).tools)
        tool, held = _reading(tools, n.entity), frozenset(principal.role_ids)
        scopes = {scope for role, scope in _readers(tool).items() if role in held}
        if len(scopes) != 1 or None in scopes:  # no role that reads it, a scope we cannot apply, or roles whose scopes
            return None  # differ: their union would open too much (RM-015)
        if n.kind == "approval_needed" and not held & _approvers(tools, n.entity):
            return None
        removal = n.kind == "item_removed"
        record = self._read(principal.tenant_id, n.entity, n.ref_id, removal)
        if record is None or not _inside(scopes.pop(), record, principal.subject):
            return None
        if removal:
            return frozenset()
        shown = filter_result(tool, tuple(principal.role_ids), {record.title_field: record.title})
        if not record.title or shown.get(record.title_field) != record.title:
            return frozenset()
        if n.params.get("name") != record.title[:MAX_PARAM_CHARS]:  # renamed since: the old name may say what this person
            raise NameChanged  # was never to read
        return frozenset({"name"})

    def _about_an_agent(self, principal: Principal, n: Notification) -> frozenset | None:
        if n.tenant_id != principal.tenant_id or n.kind not in AGENT_KINDS or principal.subject not in n.audience_subjects:
            return None
        found = self._agent(principal.tenant_id, n.ref_id)
        if found is None:
            return None
        owner, role = found
        if n.kind.startswith("paused_"):
            admins = self._admins_of(principal.tenant_id)
            if not isinstance(admins, tuple):
                raise ValueError("not a tuple of ids")  # unknown is not "nobody": a fault that must be seen
            allowed = principal.subject in admins or principal.subject == owner and bool(principal.role_ids)
        else:
            allowed = principal.subject == owner and role in principal.role_ids
        return frozenset({"count"}) if allowed else None

    def _read(self, tenant_id: str, entity: str, record_id: str, removal: bool) -> Record | None:
        """The record; None if it is gone, or for a removal, if it is there (restored since) or nothing is known of it."""
        record = self._record(tenant_id, entity, record_id)
        if record is not None and (record.tenant_id, record.entity, record.id) != (tenant_id, entity, record_id):
            raise ValueError("the record reader answered with another record")  # a fault that must be seen, not a no
        return record if record is not None and record.deleted is removal else None


def _reading(tools: list, entity: str) -> dict | None:
    """The one definition that says who may read `entity`; none, or two, and nobody may."""
    found = [t for t in tools if isinstance(t, dict) and t.get("name") == f"{entity}.get"]
    tool = found[0] if len(found) == 1 else None
    if tool is None or tool.get("entity") != entity or tool.get("kind") != "read":
        return None
    return tool if isinstance(tool.get("requires"), dict) else None


def _named(tool) -> frozenset:
    """The roles a definition names, whatever it lets them do."""
    requires = tool.get("requires") if isinstance(tool, dict) else None
    roles = requires.get("roles") if isinstance(requires, dict) else None
    return frozenset(r for r in roles if isinstance(r, str) and r) if isinstance(roles, list) else frozenset()


def _readers(tool: dict | None) -> dict:
    """role -> its scope, for the roles that may read; None for a scope we cannot apply. `assigned_records` is one:
    nothing says yet who a record is assigned to (role-and-permission-mapping, D-3)."""
    requires = tool["requires"] if tool else {}
    roles, scopes = requires.get("roles"), requires.get("scopes_by_role")
    if not isinstance(roles, list) or not isinstance(scopes, dict):
        return {}
    known = {role: _scope(scopes.get(role)) for role in roles if isinstance(role, str)}
    return {role: None if scope is None or scope.type == "assigned_records" else scope for role, scope in known.items()}


def _audience(tool: dict | None) -> frozenset:
    return frozenset(role for role, scope in _readers(tool).items() if scope is not None)


def _approvers(tools: list, entity: str) -> frozenset:
    """The roles that approve something on `entity`. The event does not say which rule it is about."""
    blocks = [t.get("approval") for t in tools if isinstance(t, dict) and t.get("entity") == entity]
    return frozenset(r for b in blocks if isinstance(b, dict) for r in b.get("approver_roles") or () if isinstance(r, str))


def _inside(scope: Scope, record: Record, person: str) -> bool:
    """Each place of the record has to be one the role names itself. That is never more than the tool calls allow; their
    rule (`toolapi/authorize.py`, OPR-004) also knows which branch a warehouse belongs to, and takes the place of this
    one as soon as both are on one tree (ADR-0097 item 10)."""
    if scope.type == "company":
        return True
    if scope.type == "own_records":
        return bool(person) and record.owner == person
    return scope.type in _LOCATION_SCOPES and bool(record.places) and set(record.places) <= set(scope.values)
