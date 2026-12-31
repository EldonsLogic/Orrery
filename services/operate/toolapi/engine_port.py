"""The engine port for writes to a stored record (OPR-004, port duty (b); ADR-0153; duties in `calls.py`).

`ToolCallService` has asked the authorizer a moment before. Until the write lands the record can still change, so the port
looks at the record, judges what it saw, and hands the write over with exactly that: `RecordStore.write_if` writes only
when the record still is what was judged, compared and written in one transaction. Judged is, in this order:
- the record is there and inside every scope on the tool, by the one rule of the tool calls (`authorize.reads`);
- it is at the call's `expected_version`;
- for a workflow move, it is in the move's `from` state.
The store compares and knows no rule of ours: the scope rule stays in one place.

Whatever stops a write before the store was asked, or that the store says it did not write, raises `EngineRefused`: nothing
was written. Everything else after the store was asked raises something else, and the call service keeps the outcome as
unknown. A record that is gone and one outside the scope get the same code, and version and state are told apart from it
only for a record the person may see.

Refused here until they are built: reads, new records, exports and the platform's own tools. No real store exists, so
nothing outside the tests builds this port."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from .authorize import AppliedPlan, RecordFacts, reads
from .calls import EngineRefused

_NOTED = ("submit", "cancel", "transition")  # their only free argument is the person's `reason`
_ACTIONS = ("update", "delete", *_NOTED)


@dataclass(frozen=True)
class RecordSnapshot:
    """One record as it is now, all of it read at one moment. `version` goes up by at least one with every change of the
    record, its rows, its owner, its assignees or its locations."""
    facts: RecordFacts
    version: int
    state: str | None = None  # the plan's state id; None for a record type without a workflow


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
    values: dict = field(default_factory=dict)  # the changed fields of an update
    transition_id: str | None = None
    to_state: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class Written:
    """The write is committed. `record`: the record after it with its new `version` and `state`; for a delete `id` and
    `deleted`."""
    record: dict


@dataclass(frozen=True)
class NotWritten:
    """Proof that nothing was written. `changed`: the record no longer equals `expect` or is gone. `refused`: a rule of the
    store itself said no."""
    reason: str


class RecordStore(Protocol):
    def snapshot(self, tenant_id: str, member_id: str, entity: str, record_id: str) -> RecordSnapshot | None:
        """Read live, never from a copy that can lag; None when there is no such record."""

    def write_if(self, order: RecordWrite) -> Written | NotWritten:
        """Compare with `order.expect` and write in one transaction that no other writer can come between. An error means
        that the outcome is not known."""


class _Unproven(Exception):
    """The store was asked and its answer does not prove what happened."""


def _need(ok: bool) -> None:
    if not ok:
        raise EngineRefused("unreadable")


def _text(value) -> bool:
    return isinstance(value, str) and bool(value)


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
            raise self._why(order, tool, answer)
        return self._proven(order, answer)

    def _order(self, tenant_id, user_id, tool, args) -> RecordWrite:
        _need(_text(tenant_id) and _text(user_id))
        entity, permission = tool["entity"], tool["requires"]["permission"]
        action, move = permission["action"], None
        if tool["kind"] != "write" or action not in _ACTIONS or "id" not in args:
            raise EngineRefused("not_built")
        _need(_text(entity) and permission["entity"] == entity and _text(args["id"]))
        version = args["expected_version"]
        _need(type(version) is int)
        _need((action == "transition") == ("transitions" in tool))
        if action == "transition":
            move, = tool["transitions"]  # the call service narrowed the tool to the one move
            _need(_text(move["id"]) and move["id"] == args["transition_id"] and _text(move["from"]) and _text(move["to"]))
        seen = self._judge(tenant_id, user_id, tool, args["id"])
        if seen.version != version or (move and seen.state != move["from"]):
            raise EngineRefused("changed", "conflict")
        noted = action in _NOTED
        values = {} if noted else {k: v for k, v in args.items() if k not in ("id", "expected_version")}
        return RecordWrite(tenant_id, user_id, entity, args["id"], action, seen, values,
                           transition_id=move and move["id"], to_state=move and move["to"],
                           note=args.get("reason") if noted else None)

    def _judge(self, tenant_id, user_id, tool, record_id) -> RecordSnapshot:
        """The record as it is now, when it is inside every scope on the tool."""
        plan, scopes = self._plans(tenant_id), tool["requires"]["scopes_by_role"]
        _need(type(plan) is AppliedPlan and plan.tenant_id == tenant_id and bool(scopes))
        seen = self._records.snapshot(tenant_id, user_id, tool["entity"], record_id)
        if seen is None:
            raise EngineRefused("record", "not_found")
        _need(type(seen) is RecordSnapshot and type(seen.version) is int and type(seen.facts) is RecordFacts)
        _need((seen.facts.tenant_id, seen.facts.entity, seen.facts.id) == (tenant_id, tool["entity"], record_id))
        if not all([reads(plan, seen.facts, scope, user_id) for scope in scopes.values()]):
            raise EngineRefused("record", "not_found")
        return seen

    def _why(self, order, tool, answer) -> EngineRefused:
        """What the person hears when the store wrote nothing. Looked up again, because the record may have left the scope;
        only the answer depends on it, the write is not tried again."""
        if answer.reason != "changed":
            return EngineRefused("refused")
        try:
            self._judge(order.tenant_id, order.member_id, tool, order.id)
        except EngineRefused as e:
            return e
        except Exception:
            return EngineRefused("unreadable")
        return EngineRefused("changed", "conflict")

    @staticmethod
    def _proven(order, answer) -> dict:
        record = answer.record if type(answer) is Written else None
        if not isinstance(record, dict) or record.get("id") != order.id:
            raise _Unproven
        if order.action == "delete":
            if record.get("deleted") is not True:
                raise _Unproven
        elif type(record.get("version")) is not int or record["version"] <= order.expect.version:
            raise _Unproven
        elif order.to_state is not None and record.get("state") != order.to_state:
            raise _Unproven
        return record
