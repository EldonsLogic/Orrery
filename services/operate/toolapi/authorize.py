"""Who may call which tool, for which record (OPR-004; contracts/tool-api.md section 4 steps 2 to 5; ADR-0153, Proposed).

`ToolCallService` asks before a call, again just before a write reaches the engine or a read is shown, and before a
replay is disclosed. Every question is answered from live sources, never from the request:
- the caller's roles, the on/off flag and the agent's own right: the control plane (`controlplane.py`);
- the tool, its roles, scopes and field rules: the tenant's applied plan. The tool handed over must equal the plan's;
- where a record sits (owner, assignees, locations): the record reader.
Answers: `Allowed`, or `Denied` with a code for the caller and one closed word for the audit record. A missing record
and one outside the caller's scope give the same answer, also for a record that is only named in a field (a customer on
an order). Anything unreadable or unexpected denies.

A caller's roles on a tool must share one scope; differing scopes deny (RM-015: a union would fail open). Denied until
someone can prove the scope was applied: an export with a narrower scope than the company or with hidden fields
(ADR-0039 item 23), and every platform tool (reports, metrics, approval lists) for such a caller. Not checked here:
hidden fields a plan sets on a child table's own entity, because the generator does not carry them into the tools."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from functools import partial
from typing import Callable, Mapping, Protocol

from .result import canonical
from .transition_call import narrow_transition

CODES = ("permission_denied", "not_found", "unauthenticated")
PLACES = ("branch", "warehouse", "department")


class Denied(Exception):
    """`code` and `fields` (pointers the caller sent) reach the caller; `reason` goes to the audit record only."""

    def __init__(self, reason: str, code: str = "permission_denied", fields=()):
        super().__init__(reason)
        self.reason, self.code, self.fields = reason, code if code in CODES else "permission_denied", tuple(fields)


@dataclass(frozen=True)
class Allowed:
    """`tool` holds only the caller's own roles and scope: the engine port applies `requires.scopes_by_role` to every
    read. `disclose` turns the engine's answer into what this caller may see, or raises `Denied`."""
    tool: dict
    role_ids: tuple
    disclose: Callable


@dataclass(frozen=True)
class AppliedPlan:
    """The tenant's live plan: `tools` from `signing.load_signed_set`, `locations` of the same Blueprint revision."""
    tenant_id: str
    tools: list
    locations: list


@dataclass(frozen=True)
class RecordFacts:
    tenant_id: str
    entity: str
    id: str
    owner: str = ""        # the member who created it
    assignees: tuple = ()  # member ids
    places: tuple = ()     # the plan's location ids in its location fields


class RecordReader(Protocol):
    def facts(self, tenant_id: str, entity: str, ids: tuple) -> Mapping[str, RecordFacts]:
        """Read live, never from a copy that can lag. A record that does not exist is left out."""


@dataclass(frozen=True)
class _Scope:
    type: str
    values: tuple = ()


COMPANY = _Scope("company")


def _scope(raw) -> _Scope:
    kind, values = raw.get("type"), raw.get("values")
    if set(raw) <= {"type", "values"}:
        if kind in PLACES and isinstance(values, list) and values and all(isinstance(v, str) and v for v in values):
            return _Scope(kind, tuple(sorted(set(values))))
        if kind in ("company", "own_records", "assigned_records") and values is None:
            return _Scope(kind)
    raise Denied("scope_unreadable")


def _leaves(schema: dict, value, at: str = ""):
    """(schema, value, pointer) of every single value in checked arguments; a shape the schema lacks raises."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _leaves(schema["properties"][k], v, f"{at}/{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _leaves(schema["items"], v, f"{at}/{i}")
    else:
        yield schema, value, at


def _visible(value, schema: dict, hidden: frozenset):
    """Only what the output schema declares, without the caller's hidden fields."""
    props, items = schema.get("properties"), schema.get("items")
    if isinstance(value, dict) and isinstance(props, dict):
        return {k: _visible(v, props[k], hidden) for k, v in value.items() if k in props and k not in hidden}
    if isinstance(value, (list, tuple)) and isinstance(items, dict):
        return [_visible(v, items, hidden) for v in value]
    return None if isinstance(value, (dict, list, tuple)) else value


class ToolAuthorizer:
    def __init__(self, *, access, plans: Callable[[str], AppliedPlan], records: RecordReader, shared=()):
        """`access.role_ids(req)`: the caller's live roles or `Denied`. `shared`: entity ids every member who may read
        the entity reads whole, whatever their scope (items, price lists). Empty until the founders answer (ADR-0153)."""
        self._access, self._plans, self._records, self._shared = access, plans, records, frozenset(shared)

    def authorize_call(self, req, tool: dict) -> Allowed:
        return self._decide(req, tool, None)

    def authorize_replay(self, req, tool: dict, stored: dict) -> Allowed:
        return self._decide(req, tool, stored)

    def _decide(self, req, tool, stored) -> Allowed:
        try:
            held = self._access.role_ids(req)
            plan = self._plans(req.tenant_id)
            if type(plan) is not AppliedPlan or plan.tenant_id != req.tenant_id:
                raise Denied("plan_unreadable")
            return _Check(req, plan, held, self._records, self._shared).run(tool, stored)
        except Denied:
            raise
        except Exception:
            raise Denied("check_failed") from None  # a store that is down, a shape we cannot read, a bug


class _Check:
    """One decision. Nothing here outlives the call."""

    def __init__(self, req, plan, held, records, shared):
        self.req, self.plan, self.held, self.records, self.shared = req, plan, held, records, shared
        self.places = {loc["id"]: loc for loc in plan.locations}

    def run(self, tool: dict, stored) -> Allowed:
        args, live = self.req.arguments, self.tool(self.req.tool)
        mine = narrow_transition(live, args)[0] or live  # the same narrowing as the call service, on the plan's copy
        if canonical(mine) != canonical(tool):
            raise Denied("tool_changed")  # renamed, edited or of another revision or tenant
        roles = self.granting(mine)
        scope, entity = self.scope(mine, roles), mine["entity"]
        if entity is None:
            # reports, metrics and lists of the platform: their rows name no record that could be checked here
            if scope != COMPANY or any(self.hides(t, roles) for t in self.plan.tools if t["entity"] is not None):
                raise Denied("scope_not_provable")
            hidden = frozenset()
        else:
            hidden = self.check_fields(mine, roles, args)
            self.check_records(mine, scope, hidden, args, stored)
        cut = copy.deepcopy(mine)
        cut["requires"]["roles"] = list(roles)
        cut["requires"]["scopes_by_role"] = {r: mine["requires"]["scopes_by_role"][r] for r in roles}
        return Allowed(cut, roles, partial(self.show, mine, scope, hidden))

    def tool(self, name: str) -> dict:
        found = [t for t in self.plan.tools if t["name"] == name]
        if len(found) != 1:
            raise Denied("tool_not_in_plan")
        return found[0]

    def granting(self, tool: dict) -> tuple:
        """The caller's roles that give this tool (for a report or metric: this one). A role that may not read the
        entity gives none of its tools: every tool answers with the record."""
        requires, by_value = tool["requires"], tool.get("requires_by_value")
        names = set(requires["roles"])
        if tool["entity"] is not None:
            if requires["permission"]["entity"] != tool["entity"]:
                raise Denied("tool_unreadable")
            names &= set(self.tool(f"{tool['entity']}.get")["requires"]["roles"])
        elif by_value is not None:
            names &= set(by_value["roles"][self.req.arguments[by_value["argument"]]])
        roles = tuple(r for r in self.held if r in names)
        if not roles:
            raise Denied("role")
        return roles

    def scope(self, tool: dict, roles: tuple) -> _Scope:
        scopes = {_scope(tool["requires"]["scopes_by_role"][r]) for r in roles}
        if len(scopes) != 1:
            raise Denied("scope_conflict")
        return scopes.pop()

    @staticmethod
    def hides(tool: dict, roles: tuple, rule: str = "hidden_by_role") -> set:
        return {f for r in roles for f in tool["field_access"][rule].get(r, [])}

    def check_fields(self, tool: dict, roles: tuple, args: dict) -> frozenset:
        hidden, fixed = self.hides(tool, roles), self.hides(tool, roles, "read_only_by_role")
        if hidden & set(args):
            raise Denied("field_hidden")  # not named: the caller may not know the field
        if fixed & set(args):
            raise Denied("field_read_only", fields=[f"/{f}" for f in sorted(fixed & set(args))])
        return frozenset(hidden)

    def check_records(self, tool: dict, scope: _Scope, hidden: frozenset, args: dict, stored) -> None:
        entity, action = tool["entity"], tool["requires"]["permission"]["action"]
        named = "id" in tool["input_schema"]["properties"]
        if action == "export" and (scope != COMPANY or hidden):
            raise Denied("export_not_provable")
        if named and not self.inside(entity, [args["id"]], scope):
            raise Denied("record", "not_found")
        if tool["kind"] == "read" or action == "export":
            return
        if not named and stored is not None and stored.get("status") == "ok" \
                and not self.inside(entity, [stored["result"]["id"]], scope):
            raise Denied("record", "not_found")  # the record this key created has left the caller's scope
        leaves = list(_leaves(tool["input_schema"], args))
        self.check_links([(s["x-entity-ref"], v, at) for s, v, at in leaves if "x-entity-ref" in s])
        typed = [(v, at) for s, v, at in leaves if set(s.get("enum") or ()) & set(self.places)]
        self.check_place(scope, typed, new=not named)

    def check_place(self, scope: _Scope, typed: list, new: bool) -> None:
        """A write never puts a record outside the caller's own scope."""
        if scope.type == "assigned_records" and new:
            raise Denied("place")  # nobody is assigned to a record that does not exist yet
        if scope.type in PLACES:
            away = [at for v, at in typed if not self.near([v], scope.type) <= set(scope.values)]
            if away or (new and not self.near([v for v, _ in typed], scope.type)):
                raise Denied("place", fields=away)

    def check_links(self, links: list) -> None:
        for entity in sorted({e for e, _, _ in links}):
            refs = [(v, at) for e, v, at in links if e == entity]
            try:
                reader = self.tool(f"{entity}.get")
                roles = self.granting(reader)
                ok = self.inside(entity, [v for v, _ in refs],
                                 COMPANY if entity in self.shared else self.scope(reader, roles))
            except Denied:
                ok = False
            if not ok:
                raise Denied("linked_record", "not_found", [at for _, at in refs])

    def inside(self, entity: str, ids: list, scope: _Scope) -> bool:
        """True only when every id is a record of this tenant inside the scope."""
        if not all(isinstance(i, str) and i for i in ids):
            return False
        ids = tuple(dict.fromkeys(ids))
        found = self.records.facts(self.req.tenant_id, entity, ids) if ids else {}
        try:
            return all(self.holds(found.get(i), entity, i, scope) for i in ids)
        except Exception:
            return False  # a record we cannot place looks like one that is not there, never like another refusal

    def holds(self, facts, entity: str, rid: str, scope: _Scope) -> bool:
        if type(facts) is not RecordFacts or (facts.tenant_id, facts.entity, facts.id) != (self.req.tenant_id, entity, rid):
            return False
        if scope.type == "own_records":
            return facts.owner == self.req.user_id
        if scope.type == "assigned_records":
            return isinstance(facts.assignees, tuple) and self.req.user_id in facts.assignees
        if scope.type in PLACES:
            near = self.near(facts.places, scope.type)
            return bool(near) and near <= set(scope.values)  # a transfer between two warehouses needs both
        return scope == COMPANY

    def near(self, ids, kind: str) -> set:
        """For each location the nearest one of `kind` at or above it: the branch a warehouse belongs to."""
        out = set()
        for i in ids:
            seen = set()
            while i is not None and i not in seen:
                seen.add(i)
                if self.places[i]["kind"] == kind:
                    out.add(i)
                    break
                i = self.places[i].get("parent")
            else:
                if kind == "branch":
                    out.add(None)  # belongs to no branch: never inside a branch scope
        return out

    def show(self, tool: dict, scope: _Scope, hidden: frozenset, result):
        if tool["entity"] is None:
            return result
        named = "id" in tool["input_schema"]["properties"]
        ids = [result["id"]] if named else [r["id"] for r in result["rows"]] if tool["kind"] == "read" else []
        if named and ids != [self.req.arguments["id"]]:
            raise Denied("result_other_record", "not_found")
        if tool["kind"] == "read" and not self.inside(tool["entity"], ids, scope):
            raise Denied("result_outside_scope", "not_found")
        return _visible(result, tool["output_schema"], hidden)
