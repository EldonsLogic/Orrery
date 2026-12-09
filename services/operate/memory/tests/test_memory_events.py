"""PLT-044 (folded into #468): every memory event the service emits passes the event contract end to end."""
import re
from pathlib import Path

import pytest
from mem_helpers import A, B
from memory import AdminClaims, InMemoryStore, MemoryConfig, MemoryService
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


# Q-845: the OPR-022 admin and purge audit types (#472) are registered in events 0.4.0 too.
SERVICE_PY = Path(__file__).resolve().parents[1] / "service.py"
# Documented in docs/architecture/tenant-memory.md but not emittable until OPR-022 part (a); registered now so the
# contract does not trail the code.
NOT_YET_EMITTED = {"memory.admin_revealed", "memory.admin_reveal_limited", "memory.purge_override"}


def test_every_memory_type_the_service_names_is_registered():
    named = set(re.findall(r'"(memory\.[a-z_]+)"', SERVICE_PY.read_text(encoding="utf-8")))
    assert {"memory.admin_listed", "memory.purge_halted", "memory.purge_override_used",
            "memory.store_clock_missing"} <= named
    reg = default_registry()
    assert sorted(t for t in named | NOT_YET_EMITTED if reg.lookup(t) is None) == []


class ValidatingSink(RecordingSink):
    """Builds and validates every event as the platform sink would. Failures are collected, not raised, because the
    service swallows a failed startup emit (memory.store_clock_missing) and turns other sink errors into refusals."""

    def __init__(self):
        super().__init__()
        self.broken = []

    def emit(self, tenant_id, subject, type, data, trace):
        super().emit(tenant_id, subject, type, data, trace)
        info = default_registry().lookup(type)
        if info is None:
            self.broken.append((type, "unregistered"))
            return
        ctx = Context(tenant_id=tenant_id, actor_kind="user", actor_id=subject, service="operate.memory",
                      correlation_id="sweep_1")
        try:
            ev = build_event(ctx, type, data, trace=HOST_TRACE if info.requires_trace else trace)
            res = validate_event(ev, stamped=False)
            if not res.ok:
                self.broken.append((type, res.as_dict()["errors"]))
        except Exception as exc:  # EventError: the event breaks the contract
            self.broken.append((type, repr(exc)))


@pytest.mark.parametrize("type_,data", [
    ("memory.admin_listed", {"count": 1, "truncated": False, "text": "x"}),
    ("memory.purge_halted", {"reason": "operator said so", "count": 1}),
    ("memory.purge_override_used", {"count": 1, "reason_text": "cleanup"}),
    ("memory.store_clock_missing", {"note": "x"}),
])
def test_admin_and_purge_data_is_closed(type_, data):
    sink = ValidatingSink()
    sink.emit("platform" if type_ == "memory.store_clock_missing" else "t_acme", "u_admin", type_, data, None)
    assert sink.broken, type_


def _put(svc, text, ttl_s):
    return svc.remember(A, kind="preference", text=text, source_turn="turn_1", author="user", tainted=False,
                        ttl_s=ttl_s)


def test_admin_and_purge_events_as_emitted_pass_the_contract():
    sink, clock, store = ValidatingSink(), TickClock(1000.0, 0.0), InMemoryStore()
    MemoryService(store, clock, SequentialIds(), sink, salt=b"s")  # memory.store_clock_missing
    no2 = MemoryService(store, clock, SequentialIds(), sink, salt=b"s")
    capped = MemoryService(store, clock, SequentialIds(), sink, MemoryConfig(purge_cap_floor=2, purge_cap_share=0.5),
                           salt=b"s", store_clock=clock)
    for i in range(3):
        _put(capped, f"short {i}", 10)
    _put(capped, "keeper", 10_000)
    clock.advance(11); no2.sweep("t_acme"); capped.sweep("t_acme"); clock.advance(61)
    no2.sweep("t_acme")  # purge_halted, no_second_clock
    capped.sweep("t_acme")  # purge_halted, cap_exceeded (3 of 4 rows)
    capped._override["t_acme"] = ("u_admin", capped._now() + capped._cfg.purge_override_ttl_s)  # as _grant in test_memory
    capped.sweep("t_acme")  # memory.purge_override_used
    capped.admin_list("t_acme", AdminClaims("t_acme", "u_admin", clock(), "admin"))  # memory.admin_listed
    assert sink.broken == []
    assert {"memory.store_clock_missing", "memory.purge_halted", "memory.purge_override_used",
            "memory.admin_listed"} <= {c[2] for c in sink.calls}
    assert {c[3]["reason"] for c in sink.calls if c[2] == "memory.purge_halted"} == {"no_second_clock", "cap_exceeded"}
