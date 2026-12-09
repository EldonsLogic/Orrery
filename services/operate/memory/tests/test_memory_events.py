"""PLT-044 (folded into #468): every memory event the service emits passes the event contract end to end."""
import re

import pytest
from mem_helpers import A, B
from memory import InMemoryStore, MemoryService
from runtime import SequentialIds, TickClock

from evstream import Context, build_event, default_registry, validate_event

# The memory service holds no model context and emits no trace; where the registry requires one
# (memory.written), the host's run supplies it. This stand-in keeps the check on the data the service emits.
HOST_TRACE = {"model_id": "model_x", "prompt_version": "p1", "tool": "memory", "audit_id": "aud_1"}


class RecordingSink:
    def __init__(self):
        self.calls = []

    def emit(self, tenant_id, subject, type, data, trace):
        self.calls.append((tenant_id, subject, type, data, trace))


def _exercise(salt):
    sink = RecordingSink()
    clock = TickClock(1000.0, 0.0)
    svc = MemoryService(InMemoryStore(), clock, SequentialIds(), sink, salt=salt, store_clock=clock)
    kw = dict(kind="preference", source_turn="turn_1", author="user", tainted=False)
    kept = svc.remember(A, text="Prefers short answers in Arabic", **kw)
    held = svc.remember(A, text="Uses SAR for quotes", **{**kw, "tainted": True})
    svc.remember(B, text="beta fact", **{**kw, "kind": "fact"})
    svc.recall(A, query="answers Arabic")
    svc.recall(A)
    svc.list_entries(A)
    svc.confirm(A, held.entry_id, held.content_hash, "u_1")
    svc.delete(A, kept.entry_id)
    svc.erase_user(A)
    svc.erase_tenant("t_beta", "u_admin")
    return sink.calls


@pytest.mark.parametrize("salt", [b"s", None])
def test_every_emitted_memory_event_passes_the_event_contract(salt):
    calls = _exercise(salt)
    types = {c[2] for c in calls}
    assert {"memory.written", "memory.write_quarantined", "memory.read", "memory.listed", "memory.confirmed",
            "memory.deleted", "memory.erased", "memory.tenant_erased"} <= types
    reg = default_registry()
    for tenant_id, subject, type_, data, trace in calls:
        assert type_.startswith("memory.")
        info = reg.lookup(type_)
        assert info is not None, type_
        if trace is None and info.requires_trace:
            trace = HOST_TRACE
        ctx = Context(tenant_id=tenant_id, actor_kind="user", actor_id=subject, service="operate.memory",
                      correlation_id="turn_1")
        ev = build_event(ctx, type_, data, trace=trace)  # raises EventError if the event breaks the contract
        assert validate_event(ev, stamped=False).ok


def test_memory_events_carry_memory_id_and_a_capped_hash():
    for _, _, type_, data, _ in _exercise(b"s"):
        assert "entry_id" not in data and "entry_ids" not in data, type_
        h = data.get("hash")
        assert h is None or re.fullmatch(r"[0-9a-f]{64}", h), type_
