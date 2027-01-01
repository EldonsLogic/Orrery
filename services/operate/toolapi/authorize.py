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
(ADR-0039 item 23), and every platform tool (reports, metrics, approval lists) for such a caller.

A field rule counts on the record and on the rows inside it (`lines.unit_price`). What one of the caller's roles hides
stays hidden, whichever role gives the tool, also when that role may not read the record or the chat may not act for it.
What code makes out of something hidden (a total, a margin) is hidden with it, and so is what the plan does not explain.
`made_of.py` answers this once over the whole plan. The item list is shared: whoever may read items reads all of them
(`SHARED`). What a caller does not get of a record stays out of the rows of a document made of it too.

An agent works with one role of its person. It gets what that role alone gives, less whatever its person does not get."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from functools import cached_property, partial
from types import SimpleNamespace
from typing import Callable, Mapping, Protocol

from .made_of import SHARED, Hidden, paid, rows_of, rules
from .result import canonical
from .transition_call import narrow_transition

CODES = ("permission_denied", "not_found", "unauthenticated", "invalid_arguments")
PLACES = ("branch", "warehouse", "department")


class Denied(Exception):
    """`code` and `fields` (pointers the caller sent) reach the caller; `reason` goes to the audit record only, and so do
    `role_ids`: the roles that were loaded before the denial, None when they were not."""

    def __init__(self, reason: str, code: str = "permission_denied", fields=(), role_ids: tuple | None = None):
        super().__init__(reason)
        self.role_ids = role_ids
        self.reason, self.code, self.fields = reason, code if code in CODES else "permission_denied", tuple(fields)


@dataclass(frozen=True)
class Allowed:
    """`tool` holds only the caller's own roles and scope: the engine port applies `requires.scopes_by_role` to every
    read. `role_ids` are all the roles that were loaded, for the audit record. `disclose` turns the engine's answer into
    what this caller may see, or raises `Denied`."""
    tool: dict
    role_ids: tuple
    disclose: Callable


@dataclass(frozen=True)
class AppliedPlan:
    """The tenant's live plan: `tools` from `signing.load_signed_set`; `locations`, `entities` and `workflows` of the same
    Blueprint revision. The last two say in which state a record may be changed (`engine_port.py`): without them no stored
    record is written."""
    tenant_id: str
    tools: list
    locations: list
    entities: list = ()
    workflows: list = ()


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


def _names(value, name: str = "", at: str = ""):
    """(`lines.unit_price`, `/lines/0/unit_price`, its value) for every key in the arguments, empty ones included."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield name + k, f"{at}/{k}", v
            yield from _names(v, f"{name}{k}.", f"{at}/{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _names(v, name, f"{at}/{i}")


def _visible(value, schema: dict, hidden: frozenset, at: str = ""):
    """Only what the output schema declares, without the caller's hidden fields. An answer of another form raises: no field
    rule can tell what stands in a text where the record has rows."""
    props, items = schema.get("properties"), schema.get("items")
    if isinstance(value, dict) and isinstance(props, dict):
        return {k: _visible(v, props[k], hidden, f"{at}{k}.") for k, v in value.items()
                if k in props and at + k not in hidden}
    if isinstance(value, (list, tuple)) and isinstance(items, dict):
        return [_visible(v, items, hidden, at) for v in value]
    if value is not None and (isinstance(value, (dict, list, tuple)) or props is not None or items is not None):
        raise Denied("result_unreadable")
    return value


class ToolAuthorizer:
    def __init__(self, *, access, plans: Callable[[str], AppliedPlan], records: RecordReader):
        """`access.role_ids(req)`: the caller's live roles or `Denied`. `access.agent_role(req, held)`, asked for every call
        that is not exactly a person's: the one of them that the agent works with, or `Denied`."""
        self._access, self._plans, self._records = access, plans, records

    def authorize_call(self, req, tool: dict) -> Allowed:
        return self._decide(req, tool, None)

    def authorize_replay(self, req, tool: dict, stored: dict) -> Allowed:
        return self._decide(req, tool, stored)

    def _decide(self, req, tool, stored) -> Allowed:
        held = None
        try:
            held = self._access.role_ids(req)
            agent = req.agent_class is not False
            role = self._access.agent_role(req, held) if agent else None
            if agent and (type(role) is not str or role not in held):
                raise Denied("agent_role_unclear")  # only a role that the person holds now is an answer
            plan = self._plans(req.tenant_id)
            if type(plan) is not AppliedPlan or plan.tenant_id != req.tenant_id:
                raise Denied("plan_unreadable")
            person = _Check(req, plan, held, self._records)
            return self._agent(person, role, tool, stored) if agent else person.run(tool, stored)
        except Denied as d:
            d.role_ids = d.role_ids if held is None else held
            raise
        except Exception:
            raise Denied("check_failed", role_ids=held) from None  # a store that is down, a shape we cannot read, a bug

    @staticmethod
    def _agent(person: _Check, role: str, tool, stored) -> Allowed:
        """An agent gets what its one role gives to somebody who holds nothing else, less whatever its person does not get.
        So the whole question is asked two times, by the same rules: for that role alone, whose answer makes the tool for the
        engine, and for the person with all their roles, which can only take away. Of two refusals the one that came earlier
        in the order of `run` is the answer, the role's when both came at the same question: so the agent hears nothing that
        its person, or somebody with that role alone, would not have come to hear."""
        given, refused = [], []
        for check in (_Check(person.req, person.plan, (role,), person.records), person):
            try:
                given.append(check.run(tool, stored))
            except Exception as e:  # what could not be read is a refusal too, and `_decide` makes one of it
                refused.append((check.passed, e))
        if refused:
            raise min(refused, key=lambda r: r[0])[1]
        own, whole = given
        return Allowed(own.tool, person.held, lambda result: own.disclose(whole.disclose(result)))


class _Check:
    """One decision. Nothing here outlives the call. `passed` counts the questions that were answered yes so far. They come in
    one order that the tool and the arguments alone decide, so the counts of two callers can be compared (`_agent`)."""

    def __init__(self, req, plan, held, records):
        self.req, self.plan, self.held, self.records = req, plan, held, records
        self.places = {loc["id"]: loc for loc in plan.locations}
        self.linked: dict = {}  # entity -> the scope in which this caller may name its records
        self.passed = 0

    def run(self, tool: dict, stored) -> Allowed:
        args, live = self.req.arguments, self.tool(self.req.tool)
        mine = narrow_transition(live, args)[0] or live  # the same narrowing as the call service, on the plan's copy
        if canonical(mine) != canonical(tool):
            raise Denied("tool_changed")  # renamed, edited or of another revision or tenant
        roles = self.granting(mine)
        self.passed += 1
        scope, entity = self.scope(mine, roles), mine["entity"]
        self.passed += 1
        if entity is None:
            # reports, metrics and lists of the platform: their rows name no record that could be checked here
            if scope != COMPANY or any(self.hidden.of(self.held).values()):
                raise Denied("scope_not_provable")
            hidden = frozenset()
        else:
            hidden = self.check_fields(mine, roles, args)
            self.check_records(mine, scope, hidden, args, stored)
        cut, given = copy.deepcopy(mine), mine["requires"]["scopes_by_role"]
        cut["requires"]["roles"] = list(roles)
        cut["requires"]["scopes_by_role"] = {r: {"type": "company"} if self.shared(mine) else given[r] for r in roles}
        cut["requires"]["linked_scopes"] = self.linked  # the engine port asks once more, together with the write
        return Allowed(cut, self.held, partial(self.show, mine, scope, hidden))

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
        scopes = self.scopes(tool, roles)
        if self.shared(tool):
            return COMPANY
        if len(scopes) != 1:
            raise Denied("scope_conflict")
        return scopes.pop()

    @staticmethod
    def scopes(tool: dict, roles: tuple) -> set:
        return {_scope(tool["requires"]["scopes_by_role"][r]) for r in roles}

    @staticmethod
    def shared(tool: dict) -> bool:
        return tool["entity"] in SHARED and tool["name"].rpartition(".")[2] in ("get", "list")

    @cached_property
    def hidden(self) -> Hidden:
        return Hidden(self.plan.tools)

    def check_fields(self, tool: dict, roles: tuple, args: dict) -> frozenset:
        """The fields to keep from this caller. Every role of the caller counts, not only those that give this tool; a
        locked field is one that a role giving this tool may not write."""
        entity, fixed = tool["entity"], rules(tool, roles, "read_only_by_role")
        record = self.tool(f"{entity}.get")["output_schema"]["properties"]
        for table in record.values():
            if rows_of(table) is not None and not (isinstance(table.get("x-rows-of"), str) and table["x-rows-of"]):
                raise Denied("tool_unreadable")
        narrow = self.hidden.narrow(self.held, tool, roles)
        shown_less = hidden = self.hidden.of(self.held, narrow)[entity]
        if entity in narrow and not self.shared(tool):
            # the answer to a change shows no more than `get`; what the person typed there is not refused
            hidden = shown_less - (paid(record) - self.hidden.of(self.held)[entity])
        given = list(_names(args))
        names = {n for n, _, _ in given}
        asked = {at.rpartition("/")[0] for n, at, _ in given if n in hidden}
        if tool["kind"] == "read":  # a filter or an order on a field tells its value too
            asked |= {at for n, at, v in given if n in ("filter.field", "order_by.field") and v in hidden}
        if asked:  # the caller may not know the field: the same answer as for one the input schema does not have
            raise Denied("field_hidden", "invalid_arguments", sorted(asked))
        self.passed += 1
        if fixed & names:
            raise Denied("field_read_only", fields=[at for n, at, _ in given if n in fixed])
        self.passed += 1
        if "id" in args:
            # rows carry no id, so a change sends them all: what this caller may not send would be lost
            for name in hidden | fixed:
                table, _, field = name.partition(".")
                if field and table in args and field in tool["input_schema"]["properties"][table]["items"]["properties"]:
                    raise Denied("rows_incomplete", fields=[f"/{table}"])
        self.passed += 1
        return shown_less

    def check_records(self, tool: dict, scope: _Scope, hidden: frozenset, args: dict, stored) -> None:
        entity, action = tool["entity"], tool["requires"]["permission"]["action"]
        named = "id" in tool["input_schema"]["properties"]
        if action == "export" and (scope != COMPANY or hidden):
            raise Denied("export_not_provable")
        self.passed += 1
        if named and not self.inside(entity, [args["id"]], scope):
            raise Denied("record", "not_found")
        self.passed += 1
        if tool["kind"] == "read" or action == "export":
            return
        if not named and stored is not None and stored.get("status") == "ok" \
                and not self.inside(entity, [stored["result"]["id"]], scope):
            raise Denied("record", "not_found")  # the record this key created has left the caller's scope
        self.passed += 1
        leaves = list(_leaves(tool["input_schema"], args))
        # A person attaches only what they uploaded, and nothing here can prove that yet. An id sent back unchanged is no
        # exception: no look says which files a record holds, so "unchanged" would be the caller's word (ADR-0153, W4).
        files = [at for s, _, at in leaves if "x-attachment" in s]
        if named:  # rows are sent whole: one sent without its file would lose it, so the table stays out of the change
            fields = tool["input_schema"]["properties"]
            files += [f"/{k}" for k in args if any("x-attachment" in c for c in (rows_of(fields[k]) or {}).values())]
        if files:
            raise Denied("file_unproven", "invalid_arguments", files)
        self.passed += 1
        self.check_links([(s["x-entity-ref"], v, at) for s, v, at in leaves if "x-entity-ref" in s])
        typed = [(v, at, {self.places[o]["kind"] for o in s.get("enum") or () if o in self.places}) for s, v, at in leaves]
        self.check_place(scope, [t for t in typed if t[2]], new=not named)

    def check_place(self, scope: _Scope, typed: list, new: bool) -> None:
        """A write never puts a record outside the caller's own scope."""
        if scope.type == "assigned_records" and new:
            raise Denied("place")  # nobody is assigned to a record that does not exist yet
        if scope.type in PLACES:
            away = [at for v, at, offers in typed if not self.own(v, scope, offers)]
            if away or (new and not self.near([v for v, _, _ in typed], scope.type)):
                raise Denied("place", fields=away)

    def own(self, value: str, scope: _Scope, offers: set) -> bool:
        """Does this place fit the scope? One with no location of the scope's kind at or above it only as the branch above
        the caller's own, and for a write only in a field that offers no location of that kind."""
        near = self.near([value], scope.type)
        if near:
            return near <= set(scope.values)
        return scope.type not in offers and any(value in self.above(v) for v in scope.values)

    def above(self, place: str) -> list:
        out = []
        while place is not None and place not in out:
            out.append(place)
            place = self.places[place].get("parent")
        return out

    def check_links(self, links: list) -> None:
        for entity in sorted({e for e, _, _ in links}):
            refs = [(v, at) for e, v, at in links if e == entity]
            try:
                reader = self.tool(f"{entity}.get")
                scope = self.scope(reader, self.granting(reader))
                ok = self.inside(entity, [v for v, _ in refs], scope)
                self.linked[entity] = {"type": scope.type, **({"values": list(scope.values)} if scope.values else {})}
            except Denied:
                ok = False
            if not ok:
                raise Denied("linked_record", "not_found", [at for _, at in refs])
            self.passed += 1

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
            # every place has to fit: a transfer between two warehouses needs both
            return bool(self.near(facts.places, scope.type)) and all(self.own(p, scope, set()) for p in facts.places)
        return scope == COMPANY

    def near(self, ids, kind: str) -> set:
        """For each location the nearest one of `kind` at or above it: the branch a warehouse belongs to."""
        out = set()
        for i in ids:
            of_kind = [p for p in self.above(i) if self.places[p]["kind"] == kind]
            if of_kind:
                out.add(of_kind[0])
            elif kind == "branch":
                out.add(None)  # belongs to no branch: never inside a branch scope
        return out

    def show(self, tool: dict, scope: _Scope, hidden: frozenset, result):
        if not isinstance(result, dict):
            raise Denied("result_unreadable")
        if tool["entity"] is None:
            return {k: v for k, v in result.items() if k in tool["output_schema"]["properties"]}
        named = "id" in tool["input_schema"]["properties"]
        listed = tool["kind"] == "read" and not named
        ids = [result["id"]] if named else [r["id"] for r in result["rows"]] if listed else []
        if named and ids != [self.req.arguments["id"]]:
            raise Denied("result_other_record", "not_found")
        if tool["kind"] == "read" and not self.inside(tool["entity"], ids, scope):
            raise Denied("result_outside_scope", "not_found")
        return _visible(result, tool["output_schema"], frozenset(f"rows.{f}" for f in hidden) if listed else hidden)


def reads(plan: AppliedPlan, facts: RecordFacts, scope: dict, user_id: str) -> bool:
    """Is this record inside this scope of this person? The rule of the tool calls, for the live feed (`agui/rights.py`). A
    place the plan does not know is a no, as for a call. Locations that cannot be read raise: that is no answer."""
    check = _Check(SimpleNamespace(tenant_id=plan.tenant_id, user_id=user_id), plan, (), None)
    try:
        return bool(user_id) and check.holds(facts, facts.entity, facts.id, _scope(scope))
    except KeyError:
        if all(p in check.places for p in facts.places):
            raise
        return False
