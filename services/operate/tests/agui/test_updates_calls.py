"""OPR-027, ADR-0097 item 9: every call to another service has a time limit. One that hangs shows nothing, gives the
stream's slot back and does not stop other tenants."""
import json
import threading
import time

import pytest

from agui import handle_updates_request
from agui.calls import BoundedCalls, CallRefused, NotAsked
from agui.outbox import OutboxNotificationFeed
from evstream import MemoryStore

from conftest import HOST, make  # noqa: F401  (make is a fixture)
from test_outbox_feed import ALL, SALES, emit, resolve
from test_updates import FakeFeed, _need_web_stack, allow_all, cfg_for, collect, note, notes, updates

SOON = 0.05


@pytest.fixture
def hang():
    """A call that does not come back until the test is over."""
    over = threading.Event()

    def _hang(*args, **kw):
        over.wait(20)

    yield _hang
    over.set()


def within(seconds, fn):
    began = time.monotonic()
    out = fn()
    assert time.monotonic() - began < seconds
    return out


def limited(feed, **kw):
    return cfg_for(feed, call_seconds=SOON, feed_seconds=SOON, **kw)


def test_a_hanging_authorizer_shows_nothing_and_the_stream_goes_on(make, hang):
    deps, _ = make()
    cfg = limited(FakeFeed([note(1)]), authorize=hang)
    evs, raw = within(5, lambda: collect(updates(deps, cfg=cfg, polls=6)))
    assert notes(evs) == [] and "thr_1" not in raw and evs[-1]["type"] == "RUN_FINISHED"
    assert cfg._open == {} and cfg.call_refused_count == cfg.authorize_failed_count == 6
    assert cfg._calls.stuck() == 4  # the fifth and sixth question were refused: every place was stuck


def test_a_hanging_identity_service_at_connect_is_a_fault_not_a_sign_out(make, hang):
    deps, store = make()
    deps.verifier.verify = hang
    cfg = limited(FakeFeed([note(1)]))
    res = within(5, lambda: updates(deps, cfg=cfg))
    assert res.status == 500 and json.loads(b"".join(res.body))["error"]["code"] == "internal_error"
    assert cfg._open == {} and cfg.feed.calls == [] and store.read("t_acme") == []


def test_a_hanging_identity_service_mid_stream_ends_it_as_failed_with_nothing_more(make, hang):
    deps, _ = make()

    class Feed(FakeFeed):
        def read(self, *a):
            deps.verifier.verify = hang
            return super().read(*a)

    cfg = limited(Feed([note(1)]))
    evs, _ = within(5, lambda: collect(updates(deps, cfg=cfg)))
    assert notes(evs) == [] and evs[-1]["type"] == "RUN_ERROR" and evs[-1]["code"] == "internal_error"
    assert cfg._open == {}


def test_a_hanging_tenant_lookup_opens_nothing(make, hang):
    deps, _ = make()
    deps.resolve_tenant = hang
    cfg = limited(FakeFeed([note(1)]))
    assert within(5, lambda: updates(deps, cfg=cfg)).status == 500 and cfg._open == {}


@pytest.mark.parametrize("lazy", [False, True])
def test_a_hanging_feed_ends_the_stream_and_frees_its_slot(make, hang, lazy):
    deps, _ = make()

    class Feed(FakeFeed):
        def read(self, *a):
            return (hang() for _ in range(1)) if lazy else hang()

    cfg = limited(Feed())
    evs, _ = within(5, lambda: collect(updates(deps, cfg=cfg)))
    assert evs[-1]["type"] == "RUN_ERROR" and cfg._open == {}


def test_a_hanging_audit_store_does_not_hold_the_stream(make, hang):
    deps, store = make()
    store.append = hang
    cfg = limited(FakeFeed([note(1)]))
    evs, _ = within(5, lambda: collect(updates(deps, cfg=cfg)))
    assert len(notes(evs)) == 1 and evs[-1]["type"] == "RUN_FINISHED"


def test_a_hanging_resolver_is_an_event_to_ask_about_again(hang):
    store = MemoryStore()
    emit(store, "thread")
    back = []
    feed = OutboxNotificationFeed(store, lambda t, e: resolve(t, e) if back else hang(), resolve_seconds=SOON)
    items, scanned = within(5, lambda: feed.read_page(SALES, ALL, "0", 10))
    assert [type(n).__name__ for n in items] == ["Unresolved"] and scanned == 0
    back.append(1)
    assert [n.ref_id for n in feed.read_page(SALES, ALL, "0", 10)[0]] == ["thr_1"]


def test_one_tenants_hanging_authorizer_leaves_another_tenant_alone(make, hang):
    deps, _ = make()

    def authorize(principal, n):
        return hang() if principal.tenant_id == "t_acme" else allow_all(principal, n)

    cfg = limited(FakeFeed([note(1)]), authorize=authorize)
    collect(updates(deps, cfg=cfg, polls=4))
    cfg.call_seconds = 5
    cfg.feed.items = [note(1, tenant_id="t_other", audience_roles=("owner",))]
    cfg.surface_roles = lambda tenant_id: {"inbox": ("owner",)}
    res = handle_updates_request(deps, method="POST", headers={"authorization": "Bearer tok-b"}, max_polls=1,
                                 host="other.example.test", body=b'{"surfaces":["inbox"]}', sleep=lambda s: None)
    assert len(notes(collect(res)[0])) == 1


# -- the time limit itself ------------------------------------------------------------------------------------------
def test_an_answer_and_an_error_come_through_and_threads_are_used_again():
    calls = BoundedCalls()
    names = {calls.run("k", 5, lambda: threading.current_thread()) for _ in range(20)}
    assert len(names) == 1 and calls.run("k", 5, lambda a, b: a + b, 1, 2) == 3
    with pytest.raises(KeyError):
        calls.run("k", 5, {}.__getitem__, "x")


def together(calls, key, n, fn, seconds):
    """`n` calls of one key at the same moment; the answers, or the refusals."""
    out, start = [], threading.Barrier(n)

    def ask():
        start.wait()
        try:
            out.append(calls.run(key, seconds, fn))
        except CallRefused as exc:
            out.append(type(exc))

    threads = [threading.Thread(target=ask) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def until(condition, seconds=5):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.005)
    return condition()


def test_calls_at_the_same_moment_hold_no_more_threads_than_the_places_of_their_key(hang):
    calls, ran = BoundedCalls(), []
    out = within(5, lambda: together(calls, "a", 16, lambda: ran.append(1) or hang(), 0.2))
    assert out == [CallRefused] * 16 and len(ran) == calls.stuck() == 4
    assert within(2, lambda: together(calls, "a", 1, hang, 5)) == [CallRefused]  # no waiting: every place is stuck


def test_other_tenants_are_served_however_many_calls_of_one_tenant_hang(hang):
    calls = BoundedCalls()
    for kind in range(8):  # more kinds than there are: 32 stuck calls, the limit of the process
        together(calls, ("t_sick", kind), 16, hang, 0.02)
    assert calls.stuck() == 32
    for tenant in range(20):
        assert together(calls, (f"t_{tenant}", "verify"), 16, lambda: "ok", 5) == ["ok"] * 16


def test_a_slow_service_makes_calls_wait_for_a_place_and_answers_all():
    calls, now, most, lock = BoundedCalls(), [0], [0], threading.Lock()

    def slow():
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(0.01)
        with lock:
            now[0] -= 1
        return "ok"

    assert together(calls, "a", 16, slow, 5) == ["ok"] * 16 and most[0] <= 4


def test_at_the_limit_of_the_process_only_keys_with_a_stuck_call_are_refused_and_places_come_back():
    calls, over = BoundedCalls(places=2, stuck_total=3, stuck_most=4), threading.Event()

    def stuck(key, kind=CallRefused):
        assert together(calls, key, 1, lambda: over.wait(20), 0.02) == [kind]

    for key in ("a", "a", "b"):
        stuck(key)
    stuck("b", NotAsked)  # it has one stuck call and a free place: refused because of the process
    stuck("a")  # because of its own two
    assert calls.run("c", 5, lambda: "ok") == "ok"
    stuck("c")
    stuck("d", NotAsked)  # the ceiling: everything hangs
    over.set()
    assert until(lambda: calls.stuck() == 0) and calls.run("a", 5, lambda: "ok") == "ok"
    assert until(lambda: not calls._open and not calls._stuck)  # nothing is kept about a key that is quiet


def test_the_late_answer_of_a_stuck_call_is_never_handed_to_a_later_one():
    calls, over = BoundedCalls(), threading.Event()
    with pytest.raises(CallRefused):
        calls.run("k", 0.02, lambda: over.wait(20) and "late")
    over.set()
    assert [calls.run("k", 5, lambda i=i: i) for i in range(50)] == list(range(50))


def test_the_route_asks_the_identity_service_off_the_event_loop(make, monkeypatch):
    """A slow identity service must not hold up the other requests of the process while a stream connects."""
    _need_web_stack()
    import agui.app
    from fastapi.testclient import TestClient
    deps, _ = make()
    deps.updates = cfg_for(FakeFeed(), max_polls=1)
    ran_on, real = [], agui.app.handle_updates_request
    monkeypatch.setattr(agui.app, "handle_updates_request",
                        lambda *a, **kw: ran_on.append(threading.current_thread().name) or real(*a, **kw))
    r = TestClient(agui.app.create_app(deps)).post("/v1/agent/updates", json={"surfaces": ["inbox"]},
                                                   headers={"host": HOST, "authorization": "Bearer tok-a"})
    assert r.status_code == 200 and [name.split("_")[0] for name in ran_on] == ["agui-updates"]


def test_the_default_limits_together_stay_under_the_silence_the_web_client_accepts():
    """The longest way from one frame to the next: the pause, the screen map, the identity check, the feed, a full page,
    and the last item of it (identity and record check, twice, the audit of a refusal and a minute's count of checks)."""
    cfg = cfg_for(FakeFeed())
    assert cfg.poll_seconds + cfg.feed_seconds + cfg.page_seconds + 8 * cfg.call_seconds < 30  # ssePort.ts, idleTimeoutMs


def test_the_streams_of_one_tenant_cannot_hold_every_thread_the_streams_share(hang):
    cfg = cfg_for(FakeFeed())
    for _ in range(cfg.max_streams_per_tenant):
        cfg.executor().submit(hang)
    assert cfg.executor().submit(lambda: "served").result(timeout=5) == "served"
