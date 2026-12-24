"""OPR-027, ADR-0097 item 9: every call to another service has a time limit. One that hangs shows nothing, gives the
stream's slot back and does not stop other tenants."""
import json
import threading
import time

import pytest

from agui import handle_updates_request
from agui.calls import BoundedCalls, CallRefused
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
    evs, raw = within(5, lambda: collect(updates(deps, cfg=cfg, polls=3)))
    assert notes(evs) == [] and "thr_1" not in raw and evs[-1]["type"] == "RUN_FINISHED"
    assert cfg._open == {} and cfg.call_refused_count == cfg.authorize_failed_count == 3
    assert cfg._calls.stuck() == 2  # the third question was refused at the cap, not given a thread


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


def test_stuck_calls_are_capped_per_key_and_in_total_and_free_the_cap_when_they_return():
    calls, over, ran = BoundedCalls(stuck_per_key=2, stuck_total=3), threading.Event(), []

    def stuck(key):
        with pytest.raises(CallRefused):
            calls.run(key, 0.02, lambda: (ran.append(key), over.wait(20)))

    for _ in range(4):
        stuck("a")
    assert ran == ["a", "a"]  # the third and fourth were refused without a thread
    assert calls.run("b", 5, lambda: "ok") == "ok"  # another key still gets answers
    stuck("b")
    with pytest.raises(CallRefused):
        calls.run("c", 5, lambda: "ok")  # the total is reached
    over.set()
    end = time.monotonic() + 5
    while calls.stuck() and time.monotonic() < end:
        time.sleep(0.005)
    assert calls.stuck() == 0 and calls.run("a", 5, lambda: "ok") == "ok"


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
