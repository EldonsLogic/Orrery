"""PLT-038, the partner side's review of #1023: which answers of the event store refuse an event for good (F1), and who
releases or drops a dead letter (F2, F3). Made-up data."""
import re
import sys

import pytest

from test_outbox_checks import (  # noqa: E402
    NIGHT_0200, ROOT, SERVICE, T1, T2, TIMES, Refused, Sink, checks, dead, ev, evstream, outbox, relay, store_with)

HELD = {"EVS-ENV-002", "EVS-CAUSE-001", "EVS-READ-001", "EVS-SEQ-002", "EVS-SEQ-003", "EVS-TENANT-003",
        "EVS-TYPE-002", "EVS-CLASS-001"}
CONTEXT = evstream.Context(tenant_id=T1, actor_kind="user", actor_id="u_1", service="mappings", correlation_id="c1")


def made(record="r1", **more):
    """A valid event, as a producer makes it."""
    return evstream.build_event(CONTEXT, "mapping.updated", {"changes": {"code": "a"}},
                                subject={"entity": "mapping", "id": record}, **more)


# --- F1: every code of the event store is sorted -------------------------------------------------------------
def test_every_code_of_the_event_store_is_sorted():
    """A code that is new in the event store has no row here yet: decide whether it refuses the event for good."""
    code = "".join(p.read_text() for p in (ROOT / "services/blueprint/events/evstream").glob("*.py"))
    assert set(evstream.CODES) | set(re.findall(r"EVS-[A-Z]+-\d{3}", code)) == set(outbox.STORE_CODES)
    assert {c for c, how in outbox.STORE_CODES.items() if how != outbox.REFUSED} == HELD


def test_a_fault_inside_the_event_store_costs_a_valid_event_no_try(monkeypatch):
    events, store = evstream.MemoryStore(), store_with(made(), made(), made("r2"), at=NIGHT_0200 - 2 * 3600)
    ids = [r["event_id"] for r in store.report()]

    def broken(*_):
        raise OSError("the schema files cannot be read")
    monkeypatch.setattr(sys.modules["evstream.validate"], "_validate", broken)
    alerts = relay(store, events, 3 * TIMES)
    assert {(k, d["reason"]) for k, d in alerts} == {("outbox_event_refused", "EVS-ENV-002")}
    assert dead(store) == [] and events.read(T1) == []
    s, _, lasting = checks((T1, [store]))
    s.tick()
    assert [(k, d["waiting"]) for k, d in lasting] == [("outbox_aged", 3)], "a fault that lasts is an alert"
    monkeypatch.undo()
    assert relay(store, events) == [] and store.report() == []
    assert [e["event_id"] for e in events.read(T1)] == ids, "all sent, in the order written"


def test_an_event_the_store_can_never_check_holds_up_its_own_record_only():
    store, sink = store_with(ev("a1"), ev("a2"), ev("b1", "r2")), Sink(a1=Refused("EVS-ENV-002"))
    relay(store, sink, 3 * TIMES)
    assert sink.got == ["b1"] and dead(store) == [] and "a2" not in sink.asked


@pytest.mark.parametrize("code", sorted(HELD) + ["EVS-NEW-001"])  # the last one: a code nobody has sorted yet
def test_a_code_that_does_not_refuse_the_event_for_good_uses_no_try(code):
    store, sink = store_with(ev("a1")), Sink(a1=Refused(code))
    relay(store, sink, 3 * TIMES)
    sink.bad = {"a1": Refused("EVS-DATA-001")}
    relay(store, sink, TIMES - 1)
    assert dead(store) == []
    relay(store, sink)
    assert [r["reason"] for r in dead(store)] == ["EVS-DATA-001"]


def deep(n):
    return {"x": deep(n - 1)} if n else {}


@pytest.mark.parametrize("code, change", [
    ("EVS-ENV-001", {"actor": None}), ("EVS-DATA-001", {"data": {"changed_fields": "code"}}),
    ("EVS-DATA-002", {"data": {"changes": {"x": "a" * 70_000}}}), ("EVS-DATA-003", {"data": deep(9)}),
    ("EVS-DATA-004", {"data": {"row": {"code": "a"}}}), ("EVS-DATA-005", {"data": {"x": float("nan")}}),
    ("EVS-DATA-006", {"data_class": "personal", "data": {"email": "x"}}), ("EVS-SUBJ-001", {"subject": None}),
    ("EVS-TRACE-001", {"actor": {"kind": "agent", "id": "ag_1", "role_ids": [], "on_behalf_of": "u_1"}}),
    ("EVS-TENANT-001", {"data": {"tenant_id": T1}}), ("EVS-TENANT-002", {"type": "component.published", "data": {}}),
    ("EVS-SEQ-001", {"sequence": 7}), ("EVS-CAUSE-002", "itself"), ("EVS-DUP-001", "of another tenant"),
    ("EVS-DUP-002", "with other content")])
def test_what_the_reference_store_refuses_for_good_is_a_dead_letter(code, change):
    events, event = evstream.MemoryStore(), made()
    if isinstance(change, dict):
        event.update(change)
    elif code == "EVS-CAUSE-002":
        event["causation_id"] = event["event_id"]
    else:
        events.append({**event, **({"tenant_id": T2} if code == "EVS-DUP-001" else {"data": {}})})
    store = store_with(event)
    relay(store, events, TIMES)
    assert [r["reason"] for r in dead(store)] == [code]
