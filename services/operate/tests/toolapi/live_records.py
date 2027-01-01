"""A record store that keeps its side of `engine_port.RecordStore` (OPR-004): made-up data, one lock, nothing on disk.

`before_write` runs after the port has looked and before the store compares: what another person does in between."""
import copy
import dataclasses
import threading

from toolapi.authorize import RecordFacts
from toolapi.engine_port import NotWritten, RecordSnapshot, Written


def _place(f: RecordFacts) -> tuple:
    return f.tenant_id, f.entity, f.id, f.owner, sorted(set(f.assignees)), sorted(set(f.places))


def _same(a: RecordSnapshot, b: RecordSnapshot) -> bool:
    return (_place(a.facts), a.version, a.state) == (_place(b.facts), b.version, b.state)


class LiveRecords:
    def __init__(self):
        self.rows, self.lock = {}, threading.RLock()
        self.orders, self.written = [], []
        self.before_write = self.after_look = self.answer = self.look = None
        self.plan_revision = 1  # of the plan that is applied where the records live

    def put(self, entity, rid, *, tenant="t-a", owner="", assignees=(), places=(), version=1, state="draft", **fields):
        facts = RecordFacts(tenant, entity, rid, owner, tuple(assignees), tuple(places))
        self.rows[(tenant, entity, rid)] = (RecordSnapshot(facts, version, state), fields)

    def change(self, entity, rid, tenant="t-a", *, facts=None, **changes):
        """What somebody else does to the record; every change is a new version."""
        with self.lock:
            snap, fields = self.rows[(tenant, entity, rid)]
            changed = dataclasses.replace(snap.facts, **(facts or {}))
            self.rows[(tenant, entity, rid)] = (
                dataclasses.replace(snap, **{"facts": changed, "version": snap.version + 1, **changes}), fields)

    def now(self, entity, rid, tenant="t-a"):
        return self.rows.get((tenant, entity, rid))

    # what the authorizer asks
    def facts(self, tenant_id, entity, ids):
        return {i: self.rows[(tenant_id, entity, i)][0].facts for i in ids if (tenant_id, entity, i) in self.rows}

    # what the port asks
    def snapshot(self, tenant_id, member_id, entity, record_id):
        if self.look is not None:
            return self.look()
        found = self.rows.get((tenant_id, entity, record_id))
        if self.after_look:
            self.after_look()
        return found and found[0]

    def write_if(self, order):
        self.orders.append(order)
        if self.before_write:
            self.before_write()
        with self.lock:
            key = (order.tenant_id, order.entity, order.id)
            snap, fields = self.rows.get(key, (None, None))
            named = [self.rows.get((f.tenant_id, f.entity, f.id), (None,))[0] for f in order.named]
            if snap is None or not _same(snap, order.expect) or order.plan_revision != self.plan_revision or \
                    not all(n and _place(n.facts) == _place(f) for n, f in zip(named, order.named)):
                return NotWritten("changed")
            if self.answer is not None:
                return self.answer() if callable(self.answer) else self.answer
            self.written.append(order)
            if order.action == "delete":
                del self.rows[key]
                return Written({"id": order.id, "deleted": True})
            fields = {**fields, **copy.deepcopy(order.values)}
            after = {"submit": "submitted", "cancel": "cancelled"}.get(order.action, order.to_state or snap.state)
            snap = dataclasses.replace(snap, version=snap.version + 1, state=after)
            self.rows[key] = (snap, fields)
            return Written({"id": order.id, "version": snap.version, "state": snap.state, **fields})
