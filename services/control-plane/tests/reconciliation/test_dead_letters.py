"""PLT-038, the partner side's review of #1023: which answers of the event store refuse an event for good (F1), and who
releases or drops a dead letter (F2, F3). Made-up data."""
import re
import sys

import pytest

from test_outbox_checks import (  # noqa: E402
    NIGHT_0200, ROOT, SERVICE, T1, T2, TIMES, Refused, Sink, checks, dead, ev, evstream, outbox, relay, store_with)

from auditstore import FakeAuditStore  # noqa: E402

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


# --- F2, F3: a person releases or drops one ------------------------------------------------------------------
class Entries(list):
    """Takes what `AuditStore.append` takes."""

    def __call__(self, tenant_id, entry):
        assert tenant_id == entry["tenant_id"]
        self.append(entry)


def letter(*later, code="EVS-DATA-001"):
    """A store whose event a1 is refused for good, or held under another code; the relay has done all it can."""
    store, sink = store_with(ev("a1"), ev("a2"), *later), Sink(a1=Refused(code))
    relay(store, sink, TIMES)
    return store, sink


def ready(act):
    """A store on which person staff_8 may do `act` with event a1."""
    store, _ = letter(ev("b1", "r2"))
    if act in ("drop", "cancel_drop"):
        store.ask_drop("a1", "staff_7", Entries())
    return store


ACTS = ["requeue", "ask_drop", "cancel_drop", "drop"]


def test_a_release_names_the_person_in_an_entry_and_keeps_the_place():
    store, sink = letter()
    entries, sink.bad = Entries(), {}
    store.requeue("a1", "staff_7", entries)
    assert entries == [{"action": "outbox.event_released", "tenant_id": T1, "service": SERVICE, "event_id": "a1",
                        "person_id": "staff_7", "reason": "EVS-DATA-001", "asked_by": None, "at": 100}]
    relay(store, sink)
    assert sink.got == ["a1", "a2"]


def test_dropping_takes_two_people_and_an_entry_each_and_lets_the_record_go_on():
    store, sink = letter()
    entries, log = Entries(), FakeAuditStore()

    def audit(tenant_id, entry):
        entries(tenant_id, entry)
        log.append(tenant_id, entry)
    with pytest.raises(ValueError):
        store.drop("a1", "staff_8", audit)  # nobody has asked for it
    store.ask_drop("a1", "staff_7", audit)
    relay(store, sink)
    assert sink.got == [] and len(dead(store)) == 1, "asked for is not dropped"
    for act, person in ((store.drop, "staff_7"), (store.ask_drop, "staff_8")):
        with pytest.raises(ValueError):
            act("a1", person, audit)
    store.drop("a1", "staff_8", audit)
    assert [(e["action"], e["person_id"], e["asked_by"]) for e in entries] == [
        ("outbox.drop_asked", "staff_7", None), ("outbox.event_dropped", "staff_8", "staff_7")]
    assert log.verify(T1) == 2 and "example-payload-value" not in repr(entries)
    relay(store, sink)
    assert sink.got == ["a2"] and store.report() == []
    [row] = [r for r in store.outbox if r["status"] == outbox.DROPPED]
    assert (row["event"]["event_id"], row["drop_asked_by"], row["dropped_by"]) == ("a1", "staff_7", "staff_8")
    for act in ACTS:
        with pytest.raises(ValueError):
            getattr(store, act)("a1", "staff_9", audit)
    with pytest.raises(ValueError), store.transaction() as tx:
        tx.emit(ev("a1"))  # the row stays, so its id is never used again


def test_a_release_ends_the_wish_to_drop():
    store, sink = letter()
    store.ask_drop("a1", "staff_7", Entries())
    store.requeue("a1", "staff_8", Entries())
    assert store.outbox[0]["drop_asked_by"] is None
    relay(store, sink, TIMES)
    with pytest.raises(ValueError):
        store.drop("a1", "staff_8", Entries())


@pytest.mark.parametrize("act", ACTS)
def test_without_its_entry_nothing_is_released_or_dropped(act):
    store = ready(act)
    before = repr(store.outbox)

    def down(tenant_id, entry):
        raise OSError
    with pytest.raises(OSError):
        getattr(store, act)("a1", "staff_8", down)
    with pytest.raises(TypeError):
        getattr(store, act)("a1", "staff_8")  # person and entry are not optional
    assert repr(store.outbox) == before
    getattr(store, act)("a1", "staff_8", Entries())  # and the outbox is free again
    assert repr(store.outbox) != before


NO_PERSON = [None, "", 7, "a" * 129, "Sara Example", "sara@example.com", "staff_7\n", "staff\u200b7"]


@pytest.mark.parametrize("person", NO_PERSON)
@pytest.mark.parametrize("act", ACTS)
def test_an_act_needs_the_id_of_a_person_never_a_name_or_an_address(act, person):
    store = ready(act)
    before, entries = repr(store.outbox), Entries()
    with pytest.raises(ValueError):
        getattr(store, act)("a1", person, entries)
    assert repr(store.outbox) == before and entries == []


def test_the_audit_store_takes_the_entry_of_each_act_as_it_is():
    log = FakeAuditStore()
    for act in ACTS:
        getattr(ready(act), act)("a1", "staff_8", log.append)
    assert log.verify(T1) == len(ACTS)


def test_a_wish_to_drop_can_be_taken_back_and_the_event_stays():
    store, sink = letter()
    entries = Entries()
    with pytest.raises(ValueError):
        store.cancel_drop("a1", "staff_7", entries)  # there is no wish
    store.ask_drop("a1", "staff_7", Entries())
    store.cancel_drop("a1", "staff_9", entries)
    assert [(e["action"], e["person_id"], e["asked_by"]) for e in entries] == [
        ("outbox.drop_cancelled", "staff_9", "staff_7")]
    with pytest.raises(ValueError):
        store.drop("a1", "staff_8", Entries())
    assert len(dead(store)) == 1
    store.ask_drop("a1", "staff_8", Entries())  # and it can be asked for again


# --- an event that waits for its cause -----------------------------------------------------------------------
def drop(store, name, **more):
    store.ask_drop(name, "staff_7", Entries(), **more)
    store.drop(name, "staff_8", Entries(), **more)


def effect(cause="a0", *others):
    """A store whose event a1 waits for `cause`, with a2 of the same record behind it."""
    store = store_with(*others, ev("a1", causation_id=cause), ev("a2"))
    sink = Sink(a0=Refused("EVS-DATA-001"), a1=Refused("EVS-CAUSE-001"), b1=Refused("EVS-CAUSE-001"))
    relay(store, sink, TIMES)
    return store, sink


def test_an_event_can_be_dropped_once_its_cause_was_dropped_and_not_before():
    store, sink = effect("a0", ev("a0", "r0"), ev("b1", "r2", causation_id="a1"))
    before, entries = repr(store.outbox), Entries()
    for name in ("a1", "b1"):
        with pytest.raises(outbox.CauseNotDropped):
            store.ask_drop(name, "staff_7", entries)
    assert repr(store.outbox) == before and entries == [], "its cause may still be released"
    drop(store, "a0")
    with pytest.raises(outbox.CauseNotDropped):
        store.ask_drop("b1", "staff_7", entries)  # its own cause a1 only waits
    with pytest.raises(ValueError):
        store.requeue("a1", "staff_7", entries)  # it is sent again by itself
    drop(store, "a1")
    drop(store, "b1")
    relay(store, sink)
    assert sink.got == ["a2"] and store.report() == []


def test_the_dropped_cause_may_be_in_another_outbox_of_the_same_tenant():
    (store, sink), (other, _) = effect(), effect("x", ev("a0", "r0"))
    foreign = store_with(ev("a0", tenant=T2), tenant=T2)
    relay(foreign, Sink(a0=Refused("EVS-DATA-001")), TIMES)
    drop(foreign, "a0")
    with pytest.raises(outbox.CauseNotDropped):
        store.ask_drop("a1", "staff_7", Entries(), others=[other])  # there it is a dead letter
    drop(other, "a0")
    with pytest.raises(outbox.CauseNotDropped):
        store.ask_drop("a1", "staff_7", Entries())  # nobody looked there
    with pytest.raises(ValueError, match="another tenant"):
        store.ask_drop("a1", "staff_7", Entries(), others=[foreign])
    drop(store, "a1", others=[other])
    relay(store, sink)
    assert sink.got == ["a2"]


@pytest.mark.parametrize("code", ["EVS-CAUSE-001", "EVS-ENV-002", "EVS-NEW-001", "EVS-DATA-001"])
@pytest.mark.parametrize("cause", [None, "never_seen", "late"])
def test_no_other_waiting_event_can_be_dropped(code, cause):
    """A cause that is late or known nowhere, a fault of the store, a refusal that has tries left."""
    store = store_with(ev("late", "r0"), ev("a1", causation_id=cause))
    relay(store, Sink(late=Refused("EVS-ENV-002"), a1=Refused(code)))
    before, entries = repr(store.outbox), Entries()
    with pytest.raises(ValueError) as refused:
        store.ask_drop("a1", "staff_7", entries)
    assert (refused.type is outbox.CauseNotDropped) == (code == "EVS-CAUSE-001"), "a reason of its own"
    assert repr(store.outbox) == before and entries == []


def test_a_wish_ends_when_the_event_waits_for_another_reason():
    store, sink = effect("a0", ev("a0", "r0"))
    drop(store, "a0")
    store.ask_drop("a1", "staff_7", Entries())
    sink.bad["a1"] = Refused("EVS-ENV-002")
    relay(store, sink)
    sink.bad["a1"] = Refused("EVS-CAUSE-001")
    relay(store, sink)
    with pytest.raises(ValueError):
        store.drop("a1", "staff_8", Entries())


def test_an_event_that_was_sent_is_never_marked_as_dropped():
    store, sink = effect("a0", ev("a0", "r0"))
    drop(store, "a0")
    store.ask_drop("a1", "staff_7", Entries())
    del sink.bad["a1"]
    relay(store, sink)
    assert sink.got == ["a1", "a2"]
    before = repr(store.outbox)
    for act in ACTS:
        with pytest.raises(ValueError):
            getattr(store, act)("a1", "staff_8", Entries())
    assert repr(store.outbox) == before


@pytest.mark.parametrize("act", ACTS)
def test_nothing_is_released_or_dropped_while_events_are_sent(act):
    store, refused = ready(act), []

    class Slow(Sink):
        def append(self, event):
            with pytest.raises(outbox.OutboxBusy):
                getattr(store, act)("a1", "staff_8", Entries())
            refused.append(event["event_id"])
            return super().append(event)
    with store.transaction() as tx:
        tx.emit(ev("c1", "r3"))
    relay(store, Slow())
    assert refused == ["c1"] and len(dead(store)) == 1
