"""OPR-027: the notification feed over the event store (the outbox events of ADR-0076 item 7), on MemoryStore."""
import pytest

from agui import Principal, handle_updates_request
from agui import cursor as cursors
from agui.audit import Auditor
from agui.notifications import Unresolved
from agui.outbox import ENTITIES, OutboxNotificationFeed, Target
from evstream import Context, MemoryStore, build_event

from conftest import HOST, FakeRuntime, make  # noqa: F401  (make is a fixture)
from test_updates import KEY, cfg_for, collect, notes, updates
from test_updates_alerts import soon

SALES = Principal("t_acme", "u_1", ("sales",), "s1")
ALL = ("board", "inbox", "hr")


def emit(store, entity, verb="updated", rid="1", tenant="t_acme", type=None):
    ctx = Context(tenant_id=tenant, actor_kind="user", actor_id="u_9", service="operate", correlation_id="c1")
    data = {}
    if verb == "transitioned":
        data = {"from": "a", "to": "b", "transition_id": "t1"}
    return store.append(build_event(ctx, type or f"{entity}.{verb}", data, subject={"entity": entity, "id": rid}))


def noise(store, n, tenant="t_acme"):
    """Events that are not notifications, such as the ones this stream writes about itself."""
    ctx = Context(tenant_id=tenant, actor_kind="system", actor_id="agui", service="operate.agui", correlation_id="c1")
    for _ in range(n):
        store.append(build_event(ctx, "permission.denied", {"action": "a", "resource": "r", "reason_code": "x"}))


def resolve(tenant_id, event):
    rid = event["subject"]["id"]
    prefix = {"card": "card", "task": "task", "thread": "thr", "leave_request": "leave", "employee": "emp",
              "expense": "exp"}[event["subject"]["entity"]]
    return Target(ref_id=f"{prefix}_{rid}", audience_roles=("sales",), params={"name": f"N{rid}"})


def feed_for(store, **kw):
    return OutboxNotificationFeed(store, resolve, **kw)


@pytest.mark.parametrize("entity,surface", [("card", "board"), ("task", "board"), ("thread", "inbox"),
                                            ("leave_request", "hr"), ("employee", "hr"), ("expense", "hr")])
def test_record_events_map_to_their_surface(entity, surface):
    store = MemoryStore()
    stored = emit(store, entity, "created")
    [n] = feed_for(store).read(SALES, ALL, None, 10)
    assert (n.surface, n.ref_type, n.kind, n.change) == (surface, entity, "item_created", "created")
    assert n.seq == stored["sequence"] and n.id == stored["event_id"] and n.tenant_id == "t_acme"


@pytest.mark.parametrize("verb,kind,change", [("updated", "item_updated", "updated"),
                                              ("submitted", "item_updated", "updated"),
                                              ("cancelled", "item_updated", "updated"),
                                              ("transitioned", "item_updated", "updated"),
                                              ("deleted", "item_removed", "removed")])
def test_verbs_map_to_kinds(verb, kind, change):
    store = MemoryStore()
    emit(store, "card", verb)
    [n] = feed_for(store).read(SALES, ALL, None, 10)
    assert (n.kind, n.change, n.severity) == (kind, change, "info")


def test_approval_request_asks_for_attention():
    store = MemoryStore()
    emit(store, "leave_request", type="approval.requested")
    [n] = feed_for(store).read(SALES, ALL, None, 10)
    assert (n.surface, n.kind, n.severity) == ("hr", "approval_needed", "attention")


def test_unmapped_entities_unasked_surfaces_and_unresolved_records_are_skipped():
    store = MemoryStore()
    emit(store, "sales_order")
    emit(store, "card")
    emit(store, "thread", rid="2")
    noise(store, 1)
    assert [n.ref_id for n in feed_for(store).read(SALES, ("inbox",), None, 10)] == ["thr_2"]
    assert OutboxNotificationFeed(store, lambda t, e: None).read(SALES, ALL, None, 10) == []


def test_a_resolver_failure_leaves_the_event_undecided_and_the_others_whole():
    store = MemoryStore()
    emit(store, "card", rid="1")
    emit(store, "card", rid="2")

    def flaky(tenant_id, event):
        if event["subject"]["id"] == "1":
            raise RuntimeError("lookup down")
        return resolve(tenant_id, event)

    alerts = []
    feed = OutboxNotificationFeed(store, flaky, on_alert=lambda *a: alerts.append(a))
    first, second = feed.read(SALES, ALL, None, 10)
    assert first == Unresolved(1) and second.ref_id == "card_2"
    assert feed.resolve_failure_count == 1
    assert soon(lambda: alerts) and alerts == [("resolve_failed", "t_acme")]  # own tenant only


def test_a_failing_alert_hook_does_not_stop_the_feed_and_a_none_is_not_a_failure():
    store = MemoryStore()
    emit(store, "card", rid="1")
    emit(store, "card", rid="2")

    def hook(name, tenant_id):
        raise RuntimeError("pager down")

    def flaky(tenant_id, event):
        if event["subject"]["id"] == "1":
            raise RuntimeError("lookup down")
        return None

    feed = OutboxNotificationFeed(store, flaky, on_alert=hook)
    assert feed.read(SALES, ALL, None, 10) == [Unresolved(1)] and feed.resolve_failure_count == 1


def test_entity_table_values_are_known_surfaces_and_wire_ref_types():
    from agui.notifications import REF_TYPES, SURFACES
    for entity, (surface, ref_type) in ENTITIES.items():
        assert surface in SURFACES and ref_type in REF_TYPES, entity


def test_a_producer_entity_name_may_differ_from_the_wire_ref_type(monkeypatch):
    store = MemoryStore()
    emit(store, "expense_claim", "created")
    monkeypatch.setitem(ENTITIES, "expense_claim", ("hr", "expense"))
    feed = OutboxNotificationFeed(store, lambda t, e: Target(ref_id="exp_1", audience_roles=("sales",)))
    [n] = feed.read(SALES, ALL, None, 10)
    assert (n.surface, n.ref_type, n.kind) == ("hr", "expense", "item_created")


def test_reads_only_the_callers_tenant():
    store = MemoryStore()
    emit(store, "card", rid="9", tenant="t_other")
    emit(store, "card", rid="1")
    assert [n.ref_id for n in feed_for(store).read(SALES, ALL, None, 10)] == ["card_1"]


def test_an_event_of_another_tenant_from_a_faulty_store_carries_no_content():
    store = MemoryStore()
    foreign = emit(store, "card", rid="9", tenant="t_other")

    class Leaky:
        def read(self, tenant_id, after_sequence=0, limit=100):
            return [foreign] if after_sequence < 1 else []

        def last_sequence(self, tenant_id):
            return 1

    asked = []
    [n] = OutboxNotificationFeed(Leaky(), lambda t, e: asked.append(e)).read(SALES, ALL, None, 10)
    assert n.tenant_id == "t_other" and asked == []  # the stream's tenant gate drops and counts it
    assert n.params == {} and "9" not in n.ref_id and n.audience_roles == ()


def test_cursor_none_returns_the_newest_oldest_first_within_a_window():
    store = MemoryStore()
    for i in range(1, 31):
        emit(store, "card", rid=str(i))
    items, scanned = feed_for(store, window=20, page=7).read_page(SALES, ALL, None, 5)
    assert [n.ref_id for n in items] == [f"card_{i}" for i in range(26, 31)] and scanned == 30


def test_resume_reads_forward_up_to_the_limit():
    store = MemoryStore()
    for i in range(1, 11):
        emit(store, "card", rid=str(i))
    items, scanned = feed_for(store, page=3).read_page(SALES, ALL, "4", 3)
    assert [n.seq for n in items] == [5, 6, 7] and scanned == 7


def test_scan_is_bounded_and_reports_how_far_it_got():
    store = MemoryStore()
    noise(store, 25)
    emit(store, "card")
    feed = feed_for(store, page=5, max_scan=10)
    items, scanned = feed.read_page(SALES, ALL, "1", 5)
    assert items == [] and scanned == 11
    items, scanned = feed.read_page(SALES, ALL, str(scanned), 5)
    assert items == [] and scanned == 21
    items, scanned = feed.read_page(SALES, ALL, str(scanned), 5)
    assert [n.seq for n in items] == [26] and scanned == 26


# -- the first backlog and the stream's own audit events ---------------------------------------------------------
def audit(store, n):
    """What the real auditor writes for `n` connections of one user."""
    auditor = Auditor(store, FakeRuntime())
    for i in range(n):
        assert auditor.run_event(SALES, f"r{i}", "started") and auditor.run_event(SALES, f"r{i}", "completed")


def others(store, n):
    """Events that are not notifications and that another service wrote."""
    ctx = Context(tenant_id="t_acme", actor_kind="system", actor_id="x", service="operate", correlation_id="c1")
    for _ in range(n):
        store.append(build_event(ctx, "permission.denied", {"action": "a", "resource": "r", "reason_code": "x"}))


def test_own_audit_events_do_not_use_up_the_first_backlog_window():
    store = MemoryStore()
    emit(store, "card", rid="1")
    audit(store, 15)
    noise(store, 5)
    items, scanned = feed_for(store, window=5, page=3).read_page(SALES, ALL, None, 10)
    assert [n.ref_id for n in items] == ["card_1"] and scanned == 36
    assert [e["sequence"] for e in store.read("t_acme", limit=100)] == list(range(1, 37))  # the trail is whole


def test_events_of_other_services_still_count_against_the_window():
    store = MemoryStore()
    emit(store, "card", rid="1")
    others(store, 4)
    audit(store, 10)
    assert [n.ref_id for n in feed_for(store, window=5, page=3).read(SALES, ALL, None, 10)] == ["card_1"]
    others(store, 1)
    assert feed_for(store, window=5, page=3).read(SALES, ALL, None, 10) == []


def test_a_record_event_is_never_left_out_for_coming_from_the_stream_service():
    store = MemoryStore()
    ctx = Context(tenant_id="t_acme", actor_kind="user", actor_id="u_9", service="operate.agui", correlation_id="c1")
    store.append(build_event(ctx, "card.updated", {}, subject={"entity": "card", "id": "1"}))
    assert [n.ref_id for n in feed_for(store).read(SALES, ALL, None, 10)] == ["card_1"]


def test_a_page_larger_than_the_store_read_cap_does_not_skip_the_newest_events():
    store = MemoryStore()
    audit(store, 600)
    emit(store, "card")
    feed = feed_for(store, window=2000, page=5000)
    assert [n.ref_id for n in feed.read(SALES, ALL, None, 10)] == ["card_1"]


@pytest.mark.parametrize("kw,look_back", [(dict(max_look_back=23), 23), (dict(), 50), (dict(max_look_back=1), 5)])
def test_the_look_back_is_hard_bounded(kw, look_back):
    store = MemoryStore()
    audit(store, 100)

    class Counting:
        seen = []

        def read(self, tenant_id, after_sequence=0, limit=100):
            events = store.read(tenant_id, after_sequence, limit)
            self.seen += [e["sequence"] for e in events]
            return events

        def last_sequence(self, tenant_id):
            return store.last_sequence(tenant_id)

    assert feed_for(Counting(), window=5, page=4, **kw).read_page(SALES, ALL, None, 10) == ([], 200)
    assert sorted(Counting.seen) == list(range(201 - look_back, 201))


def test_a_gap_in_the_sequences_neither_repeats_nor_skips_an_item():
    store = MemoryStore()
    for i in range(1, 11):
        emit(store, "card", rid=str(i))
    rows = [e for e in store.read("t_acme") if e["sequence"] not in (5, 6)]

    class Gappy:
        def read(self, tenant_id, after_sequence=0, limit=100):
            return [e for e in rows if e["sequence"] > after_sequence][:limit]

        def last_sequence(self, tenant_id):
            return 10

    items, scanned = feed_for(Gappy(), window=20, page=3).read_page(SALES, ALL, None, 20)
    assert [n.seq for n in items] == [1, 2, 3, 4, 7, 8, 9, 10] and scanned == 10


def test_an_unreadable_event_is_counted_not_taken_for_an_audit_event():
    store = MemoryStore()
    emit(store, "card")

    class Broken:
        def read(self, tenant_id, after_sequence=0, limit=100):
            return ["junk", {"tenant_id": "t_acme", "source": "operate.agui"}]

        def last_sequence(self, tenant_id):
            return 2

    feed = feed_for(Broken())
    assert feed.read(SALES, ALL, None, 10) == [] and feed.resolve_failure_count == 2  # both lost, both counted


def test_a_failing_store_read_on_the_first_backlog_is_not_swallowed():
    class Down:
        def read(self, tenant_id, after_sequence=0, limit=100):
            raise RuntimeError("store down")

        def last_sequence(self, tenant_id):
            return 9

    with pytest.raises(RuntimeError):
        feed_for(Down()).read_page(SALES, ALL, None, 10)


def test_an_audit_event_of_another_tenant_is_passed_on_to_the_tenant_gate():
    store = MemoryStore()
    noise(store, 1, tenant="t_other")
    foreign = store.read("t_other")

    class Leaky:
        def read(self, tenant_id, after_sequence=0, limit=100):
            return foreign

        def last_sequence(self, tenant_id):
            return 1

    assert [n.tenant_id for n in feed_for(Leaky()).read(SALES, ALL, None, 10)] == ["t_other"]


def test_the_backwards_read_stops_once_the_window_is_full(monkeypatch):
    store, reads = MemoryStore(), []
    for i in range(20):
        emit(store, "card", rid=str(i))
    real = store.read
    monkeypatch.setattr(store, "read", lambda *a, **kw: reads.append(kw) or real(*a, **kw))
    assert len(feed_for(store, window=4, page=2).read(SALES, ALL, None, 10)) == 4 and len(reads) == 2


# -- through the stream -----------------------------------------------------------------------------------------
def test_stream_over_the_feed_delivers(make):
    deps, _ = make()
    store = MemoryStore()
    emit(store, "thread", rid="1")
    evs, _ = collect(updates(deps, cfg=cfg_for(feed_for(store))))
    assert [n["refId"] for n in notes(evs)] == ["thr_1"] and evs[-1]["type"] == "RUN_FINISHED"
    assert notes(evs)[0]["message"].endswith("N1")


def test_stream_gets_past_a_long_run_of_other_events_without_stalling(make):
    deps, _ = make()
    store = MemoryStore()
    emit(store, "thread", rid="1")
    first, _ = collect(updates(deps, cfg=cfg_for(feed_for(store)), polls=1))
    token = notes(first)[0]["cursor"]
    noise(store, 40)
    emit(store, "thread", rid="2")
    cfg = cfg_for(feed_for(store, page=5, max_scan=10), batch=5)
    evs, _ = collect(updates(deps, cfg=cfg, polls=6, data={"surfaces": ["inbox", "board", "hr"], "cursor": token}))
    assert [n["refId"] for n in notes(evs)] == ["thr_2"] and evs[-1]["type"] == "RUN_FINISHED"


def test_reconnecting_on_heartbeat_cursors_crosses_a_gap_larger_than_one_connection_scans(make):
    """Review of 3850e72 item 6: the heartbeat must carry the scanned position, or every reconnect restarts at the
    last item shown and a long enough run of other events stops the user's notifications for good."""
    deps, _ = make()
    store = MemoryStore()
    emit(store, "thread", rid="1")
    first, _ = collect(updates(deps, cfg=cfg_for(feed_for(store)), polls=1))
    token = notes(first)[0]["cursor"]
    noise(store, 100)  # one connection below scans at most 2 polls x 10 events
    emit(store, "thread", rid="2")
    data = {"surfaces": ["inbox", "board", "hr"]}
    positions, got = [], []
    for _ in range(10):
        cfg = cfg_for(feed_for(store, page=5, max_scan=10), batch=5)
        evs, _ = collect(updates(deps, cfg=cfg, polls=2, data=dict(data, cursor=token)))
        assert evs[-1]["type"] == "RUN_FINISHED"
        got += [n["refId"] for n in notes(evs)]
        if got:
            break
        token = [e["value"]["cursor"] for e in evs if e.get("name") == "live.ping"][-1]
        positions.append(cursors.unseal(KEY, "t_acme", ["u_1", ["board", "inbox"], ["sales"]], token)[0])
    assert got == ["thr_2"]
    assert positions == sorted(set(positions))  # every reconnect resumed further on


def test_first_connection_on_a_long_history_is_bounded_and_does_not_fail(make):
    deps, _ = make()
    store = MemoryStore()
    for i in range(1, 301):
        emit(store, "thread", rid=str(i))
    cfg = cfg_for(feed_for(store, window=50), initial_backlog=3, batch=5, max_drain_reads=2)
    evs, _ = collect(updates(deps, cfg=cfg, polls=2))
    assert [n["refId"] for n in notes(evs)] == ["thr_298", "thr_299", "thr_300"]
    assert evs[-1]["type"] == "RUN_FINISHED"


def test_new_events_arrive_while_the_stream_is_open(make):
    deps, _ = make()
    store = MemoryStore()
    noise(store, 3)
    waits = []

    def sleep(seconds):
        if not waits:
            emit(store, "thread", rid="7")
        waits.append(seconds)

    cfg = cfg_for(feed_for(store))
    deps.updates = cfg
    res = handle_updates_request(deps, method="POST", headers={"authorization": "Bearer tok-a"}, host=HOST,
                                 body=b'{"surfaces":["inbox"]}', sleep=sleep, max_polls=3)
    evs, _ = collect(res)
    assert [n["refId"] for n in notes(evs)] == ["thr_7"]


@pytest.mark.parametrize("scanned", [10 ** 31, -5, "9", True, None])
def test_a_nonsense_scan_position_is_ignored(make, scanned):
    deps, _ = make()

    class Odd:
        calls = []

        def read_page(self, principal, surfaces, cursor, limit):
            self.calls.append(cursor)
            return [], scanned

    evs, _ = collect(updates(deps, cfg=cfg_for(Odd()), polls=3))
    assert Odd.calls[-1] is None and evs[-1]["type"] == "RUN_FINISHED"
    assert not [e for e in evs if e.get("name") == "live.ping"]  # no place, so no cursor that names one
