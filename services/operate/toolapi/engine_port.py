"""The engine port for writes to a stored record (OPR-004, port duty (b); ADR-0153; duties in `calls.py`).

`ToolCallService` has asked the authorizer a moment before. Until the write lands the record can still change, so the port
looks at the record, judges what it saw, and hands the write over with exactly that: `RecordStore.write_if` writes only
when the record still is what was judged, compared and written in one transaction. The plan copy it judges with is of the
same revision as the tool, or nothing is judged. Judged is, in this order:
- the record is there and inside every scope on the tool, by the one rule of the tool calls (`authorize.reads`);
- it is at the call's `expected_version`;
- it is in a state in which the plan allows this (`_allows`): for a workflow move the move's `from` state;
- every record named in a field is there and inside the scope in which this caller may name it.
The store compares and knows no rule of ours: the scope rule stays in one place. What the store owes is in
`services/operate/README.md`, "What the record store behind the engine port owes".

Whatever stops a write before the store was asked, or that the store says it did not write, raises `EngineRefused`: nothing
was written. Everything else after the store was asked raises something else, and the call service keeps the outcome as
unknown. A record that is gone and one outside the scope get the same code, and version and state are told apart from it
only for a record the person may see.

Refused here until they are built: reads, new records, exports and the platform's own tools. No real store exists, so
nothing outside the tests builds this port."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from .authorize import AppliedPlan, RecordFacts, RecordReader, _leaves, reads
from .calls import EngineRefused

_NOTED = ("submit", "cancel", "transition")  # their only free argument is the person's `reason`
_ACTIONS = ("update", "delete", *_NOTED)
_ENDS = {"submit": "submitted", "cancel": "cancelled"}  # an edit keeps the state, a move names its own


@dataclass(frozen=True)
class RecordSnapshot:
    """One record as it is now, all of it read at one moment. `version` goes up by at least one with every change of the
    record, its rows, its owner, its assignees or its locations."""
    facts: RecordFacts
    version: int
    state: str | None = None  # the plan's state id; without a workflow a document is `draft`, `submitted` or `cancelled`
                              # and a master record has none


@dataclass(frozen=True)
class RecordWrite:
    """One write as this member, never as a service. Nothing in it comes unchecked from the caller except `values` and
    `note`, which are data."""
    tenant_id: str
    member_id: str
    entity: str
    id: str
    action: str             # one of `_ACTIONS`
    expect: RecordSnapshot  # write only when the record equals this; the order of assignees and places does not count
    plan_revision: int      # write only while this Blueprint revision is the applied one
    named: tuple = ()       # `RecordFacts` of every record named in `values`: write only when each still sits there
    values: dict = field(default_factory=dict)  # the changed fields of an update
    transition_id: str | None = None
    to_state: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class Written:
    """The write is committed. `record`: the record after it with its new `version` and its `state` (none for a master
    record without a workflow); for a delete `id` and `deleted`."""
    record: dict


@dataclass(frozen=True)
class NotWritten:
    """Proof that nothing was written. `changed`: the record no longer equals `expect` or is gone. `refused`: a rule of the
    store itself said no."""
    reason: str


class RecordStore(RecordReader, Protocol):
    def snapshot(self, tenant_id: str, member_id: str, entity: str, record_id: str) -> RecordSnapshot | None:
        """Read live, never from a copy that can lag; None only when there is no such record. A look that fails, or meets
        something it cannot translate into the plan's words, raises."""

    def write_if(self, order: RecordWrite) -> Written | NotWritten:
        """Lock the record, every record in `order.named` and the applied plan revision until the commit, compare with
        `order.expect`, `order.named` and `order.plan_revision`, and carry out the order's action and nothing else, in one
        transaction that no other writer can come between. An error means that the outcome is not known."""


class _Unproven(Exception):
    """The store was asked and its answer does not prove what happened."""


def _need(ok: bool) -> None:
    if not ok:
        raise EngineRefused("unreadable")


def _text(value) -> bool:
    return isinstance(value, str) and bool(value)


def _allows(plan: AppliedPlan, entity: str, action: str, state: str | None, move: dict | None) -> bool:
    """Does the plan allow this on a record in this state? An edit where the plan says that the state does not lock it
    (`locksEditing` is false). Where the plan does not say it, only in the state a record starts in; a delete always only
    there, because the plan has no word about deleting. A master record without a workflow has no such state: it is edited
    and not deleted."""
    kind, = [e for e in plan.entities if e["id"] == entity]
    flows = [w for w in plan.workflows if w["entity"] == entity]
    _need(len(flows) <= 1 and bool(kind.get("workflow")) == bool(flows) and kind["kind"] in ("master", "document"))
    if flows:
        states = [s for s in flows[0]["states"] if s["id"] == state]
        if len(states) != 1 or move:
            return len(states) == 1 and state == move["from"]
        locks, first = states[0].get("locksEditing"), states[0]["kind"] == "initial"
        return action in ("update", "delete") and (
            (first and (locks is None or locks is False)) or (action == "update" and locks is False))
    _need(move is None)
    if kind["kind"] == "master":
        return state is None and action == "update"
    return state == ("submitted" if action == "cancel" else "draft")


class EnginePort:
    def __init__(self, records: RecordStore, plans: Callable[[str], AppliedPlan]):
        self._records, self._plans = records, plans

    def execute(self, tenant_id: str, user_id: str, tool: dict, arguments: dict) -> dict:
        try:
            order = self._order(tenant_id, user_id, tool, arguments)
        except EngineRefused:
            raise
        except Exception:
            raise EngineRefused("unreadable") from None  # the store was not asked to write
        try:
            answer = self._records.write_if(order)
        except EngineRefused:
            raise _Unproven from None  # only `NotWritten` says that nothing was written
        if type(answer) is NotWritten:
            raise self._why(order, tool, arguments, answer)
        return self._proven(order, answer)

    def _order(self, tenant_id, user_id, tool, args) -> RecordWrite:
        _need(_text(tenant_id) and _text(user_id))
        entity, permission = tool["entity"], tool["requires"]["permission"]
        action, move = permission["action"], None
        if tool["kind"] != "write" or action not in _ACTIONS:
            raise EngineRefused("not_built")
        _need(permission["entity"] == entity and _text(args["id"]))
        version = args["expected_version"]
        _need(type(version) is int)
        _need((action == "transition") == ("transitions" in tool))
        if action == "transition":
            move, = tool["transitions"]  # the call service narrowed the tool to the one move
            _need(move["id"] == args["transition_id"] and _text(move["to"]))
        revision = tool["source"]["blueprint_revision"]
        _need(type(revision) is int)
        plan = self._plan(tenant_id, revision)
        seen = self._judge(plan, user_id, tool, args["id"])
        if seen.version != version:
            raise EngineRefused("version", "conflict")
        if not _allows(plan, entity, action, seen.state, move):
            raise EngineRefused("state", "guard_failed")
        named = self._named(plan, user_id, tool, args)
        noted = action in _NOTED
        values = {} if noted else {k: v for k, v in args.items() if k not in ("id", "expected_version")}
        return RecordWrite(tenant_id, user_id, entity, args["id"], action, seen, revision, named, values,
                           transition_id=move and move["id"], to_state=move and move["to"],
                           note=args.get("reason") if noted else None)

    def _plan(self, tenant_id, revision) -> AppliedPlan:
        """The plan to judge with: the revision the tool was made from. The authorizer asked for its own copy a moment
        before, and a plan can be applied in between. Asked before the record, so the answer tells nothing of it."""
        plan = self._plans(tenant_id)
        _need(type(plan) is AppliedPlan and plan.tenant_id == tenant_id)
        stated = {t["source"]["blueprint_revision"] for t in plan.tools}
        _need(len(stated) == 1)
        if stated != {revision}:
            raise EngineRefused("plan", "conflict")
        return plan

    def _named(self, plan, user_id, tool, args) -> tuple:
        """Where the records named in the fields sit now, when this caller may name each of them. Sorted: the store locks them
        in this order."""
        links = sorted({(s["x-entity-ref"], v) for s, v, _ in _leaves(tool["input_schema"], args) if "x-entity-ref" in s})
        out = []
        for entity in dict.fromkeys(e for e, _ in links):
            ids = tuple(v for e, v in links if e == entity)
            scope = tool["requires"]["linked_scopes"][entity]
            found = self._records.facts(plan.tenant_id, entity, ids)
            for i in ids:
                facts = found.get(i)
                if facts is None or (facts.tenant_id, facts.entity, facts.id) != (plan.tenant_id, entity, i) \
                        or not reads(plan, facts, scope, user_id):
                    raise EngineRefused("linked_record", "not_found")
                out.append(facts)
        return tuple(out)

    def _judge(self, plan, user_id, tool, record_id) -> RecordSnapshot:
        """The record as it is now, when it is inside every scope on the tool."""
        tenant_id, scopes = plan.tenant_id, tool["requires"]["scopes_by_role"]
        _need(bool(scopes))
        seen = self._records.snapshot(tenant_id, user_id, tool["entity"], record_id)
        if seen is None:
            raise EngineRefused("record", "not_found")
        _need(type(seen) is RecordSnapshot and type(seen.version) is int and type(seen.facts) is RecordFacts)
        _need((seen.facts.tenant_id, seen.facts.entity, seen.facts.id) == (tenant_id, tool["entity"], record_id))
        if not all([reads(plan, seen.facts, scope, user_id) for scope in scopes.values()]):
            raise EngineRefused("record", "not_found")
        return seen

    def _why(self, order, tool, args, answer) -> EngineRefused:
        """What the person hears when the store wrote nothing. Looked up again, because the record may have left the scope;
        only the answer depends on it, the write is not tried again."""
        if answer.reason != "changed":
            return EngineRefused("refused")
        try:
            plan = self._plan(order.tenant_id, order.plan_revision)
            self._judge(plan, order.member_id, tool, order.id)
            self._named(plan, order.member_id, tool, args)
        except EngineRefused as e:
            return e
        except Exception:
            return EngineRefused("unreadable")
        return EngineRefused("changed", "conflict")

    @staticmethod
    def _proven(order, answer) -> dict:
        if type(answer) is not Written:
            raise _Unproven
        record = answer.record
        if record.get("id") != order.id:
            raise _Unproven
        if order.action == "delete":
            if record.get("deleted") is not True:
                raise _Unproven
        elif type(record.get("version")) is not int or record["version"] <= order.expect.version:
            raise _Unproven
        elif record.get("state") != (order.to_state or _ENDS.get(order.action, order.expect.state)):
            raise _Unproven
        return record
