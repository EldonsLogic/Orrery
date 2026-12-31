"""OPR-027: foreign-tenant items and authorizer failures are counted for an alert, with no foreign ids. The alert hook
never holds up a stream and is called a limited number of times (ADR-0097 item 9)."""
import threading
import time
from types import SimpleNamespace

import pytest

import agui.alerts
from agui.alerts import Alerts

from conftest import make  # noqa: F401  (make is a fixture)
from test_updates import FakeFeed, cfg_for, collect, note, notes, updates


def soon(condition, seconds=5):
    """The hook runs on a thread of its own: wait for what it does."""
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.005)
    return condition()


def foreign(seq):
    return note(seq, tenant_id="t_other", ref_id="thr_foreign", params={"name": "SECRET"})


def test_every_foreign_item_is_counted_not_once_per_stream(make):
    deps, store = make()
    seen = []
    cfg = cfg_for(FakeFeed([foreign(1), note(2), foreign(3), foreign(4)]), on_alert=lambda *a: seen.append(a))
    evs, raw = collect(updates(deps, cfg=cfg, polls=2))
    assert cfg.tenant_mismatch_count == 3
    assert soon(lambda: seen) and seen == [("tenant_mismatch", "t_acme")]  # once a minute, the caller's own tenant only
    assert cfg._alerts.held_back == 2
    assert [n["refId"] for n in notes(evs)] == ["thr_2"] and "SECRET" not in raw
    denied = [e for e in store.read("t_acme") if e["type"] == "permission.denied"]
    assert len(denied) == 1  # the audit stays once per reason per stream


def test_foreign_items_trimmed_from_the_first_backlog_are_still_counted(make):
    deps, _ = make()
    cfg = cfg_for(FakeFeed([foreign(1), note(2), note(3)]), initial_backlog=1)
    collect(updates(deps, cfg=cfg, polls=1))
    assert cfg.tenant_mismatch_count == 1


def test_a_failing_alert_hook_never_ends_the_stream(make):
    deps, _ = make()

    def boom(*a):
        raise RuntimeError("pager down")

    cfg = cfg_for(FakeFeed([foreign(1), note(2)]), on_alert=boom)
    evs, _ = collect(updates(deps, cfg=cfg))
    assert evs[-1]["type"] == "RUN_FINISHED" and [n["refId"] for n in notes(evs)] == ["thr_2"]
    assert cfg.tenant_mismatch_count == 1


def test_nothing_is_counted_for_own_tenant_items(make):
    deps, _ = make()
    cfg = cfg_for(FakeFeed([note(1)]))
    collect(updates(deps, cfg=cfg))
    assert cfg.tenant_mismatch_count == 0


def test_an_authorizer_that_raises_is_counted_alerted_and_still_denies(make, caplog):
    deps, store = make()
    seen = []

    def down(principal, n):
        raise RuntimeError("SECRET record thr_1")

    cfg = cfg_for(FakeFeed([note(1)]), authorize=down, on_alert=lambda *a: seen.append(a))
    evs, raw = collect(updates(deps, cfg=cfg, polls=1))
    assert notes(evs) == [] and evs[-1]["type"] == "RUN_FINISHED"
    assert cfg.authorize_failed_count == 1
    assert soon(lambda: seen) and seen == [("authorize_failed", "t_acme")]  # the caller's own tenant only
    assert [e for e in store.read("t_acme") if e["type"] == "permission.denied"] == []  # undecided is not denied
    assert "authorize_failed" in caplog.text and "RuntimeError" in caplog.text
    assert "SECRET" not in caplog.text and "SECRET" not in raw  # the error text may name a record


def test_an_authorizer_that_raises_between_frames_is_counted_and_stops_the_item(make):
    deps, _ = make()
    calls = []

    def once(principal, n):
        calls.append(1)
        if len(calls) > 2:  # the item check and the first frame pass, the second frame's re-check fails
            raise RuntimeError("down")
        return frozenset(n.params)

    cfg = cfg_for(FakeFeed([note(1)]), authorize=once)
    evs, _ = collect(updates(deps, cfg=cfg, polls=1))
    assert [e["name"] for e in evs if e.get("name") in ("notification.new", "live.update")] == ["notification.new"]
    assert cfg.authorize_failed_count == 1


@pytest.mark.parametrize("answer", [None, "name", [1], frozenset({1})])
def test_a_denial_or_a_bad_answer_is_not_an_authorizer_failure(make, answer):
    deps, _ = make()
    seen = []
    cfg = cfg_for(FakeFeed([note(1)]), authorize=lambda p, n: answer, on_alert=lambda *a: seen.append(a))
    evs, _ = collect(updates(deps, cfg=cfg, polls=1))
    assert notes(evs) == [] and cfg.authorize_failed_count == 0 and seen == []


def test_a_failing_alert_hook_on_authorizer_failure_never_ends_the_stream(make):
    deps, _ = make()

    def boom(*a):
        raise RuntimeError("down")

    cfg = cfg_for(FakeFeed([note(1)]), authorize=boom, on_alert=boom)
    evs, _ = collect(updates(deps, cfg=cfg, polls=1))
    assert evs[-1]["type"] == "RUN_FINISHED" and notes(evs) == [] and cfg.authorize_failed_count == 1


def test_a_failing_alert_hook_does_not_log_the_authorizer_error_text(make, caplog):
    deps, _ = make()

    def down(principal, n):
        raise RuntimeError("SECRET record thr_1")

    def hook(name, tenant_id):
        raise ValueError("pager down")

    cfg = cfg_for(FakeFeed([note(1)]), authorize=down, on_alert=hook)
    evs, _ = collect(updates(deps, cfg=cfg, polls=1))
    assert evs[-1]["type"] == "RUN_FINISHED" and notes(evs) == []
    assert soon(lambda: "ValueError" in caplog.text) and "SECRET" not in caplog.text


def test_an_item_given_up_is_alerted(make):
    deps, _ = make()
    seen = []

    def down(principal, n):
        raise RuntimeError("down")

    cfg = cfg_for(FakeFeed([note(1)]), authorize=down, on_alert=lambda *a: seen.append(a), undecided_tries=2)
    collect(updates(deps, cfg=cfg, polls=3))
    assert soon(lambda: len(seen) == 2)
    assert sorted(seen) == [("authorize_failed", "t_acme"), ("item_given_up", "t_acme")]


def test_a_hanging_alert_hook_does_not_hold_the_stream(make):
    deps, _ = make()
    entered, over = threading.Event(), threading.Event()

    def hangs(name, tenant_id):
        entered.set()
        over.wait(20)

    cfg = cfg_for(FakeFeed([foreign(1), note(2)]), on_alert=hangs)
    evs, _ = collect(updates(deps, cfg=cfg))  # would block for 20 s with the hook inline
    assert entered.wait(5) and not over.is_set()
    over.set()
    assert [n["refId"] for n in notes(evs)] == ["thr_2"] and evs[-1]["type"] == "RUN_FINISHED"


# -- the limits of the hook ------------------------------------------------------------------------------------------
class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def test_one_call_per_name_and_tenant_a_minute_then_again():
    seen, clock = [], Clock()
    alerts = Alerts(lambda *a: seen.append(a), clock=clock)
    for _ in range(100):
        alerts.send("a", "t_1")
    alerts.send("b", "t_1")
    alerts.send("a", "t_2")
    assert soon(lambda: len(seen) == 3) and seen == [("a", "t_1"), ("b", "t_1"), ("a", "t_2")]
    assert alerts.held_back == 99
    clock.now = 59.0
    alerts.send("a", "t_1")
    clock.now = 60.0
    alerts.send("a", "t_1")
    assert soon(lambda: len(seen) == 4) and alerts.held_back == 100


def test_the_total_a_minute_is_limited_and_a_tenant_held_back_comes_through_later():
    seen, clock = [], Clock()
    alerts = Alerts(lambda *a: seen.append(a), per_minute=3, clock=clock)
    for i in range(10):
        alerts.send("a", f"t_{i}")
    assert soon(lambda: len(seen) == 3)
    clock.now = 60.0
    alerts.send("a", "t_9")
    assert soon(lambda: len(seen) == 4) and seen[-1] == ("a", "t_9") and alerts.held_back == 7


def test_a_wide_outage_does_not_hide_a_foreign_item_or_a_given_up_one():
    seen, clock = [], Clock()
    alerts = Alerts(lambda *a: seen.append(a), clock=clock)
    for i in range(40):  # every company raises the same alerts
        for name in ("call_refused", "authorize_failed", "item_given_up"):
            alerts.send(name, f"t_{i}")
    alerts.send("tenant_mismatch", "t_1")
    assert soon(lambda: ("tenant_mismatch", "t_1") in seen)
    names = [name for name, _ in seen]
    assert names.count("item_given_up") >= 5 and len(seen) == 26  # four more places stay kept for a foreign item
    for i in range(2, 40):
        alerts.send("tenant_mismatch", f"t_{i}")
    assert soon(lambda: len(seen) == 30) and alerts.held_back == 40 * 3 + 39 - 30  # never more than 30 in all
    clock.now = 60.0
    alerts.send("call_refused", "t_39")
    assert soon(lambda: len(seen) == 31)


def test_a_hook_that_hangs_costs_one_thread_and_a_bounded_queue(caplog, monkeypatch):
    entered, over, started = threading.Event(), threading.Event(), []

    class Thread(threading.Thread):  # only those of the alerts: threads of earlier tests may end at any moment
        def start(self):
            started.append(self)
            super().start()
    monkeypatch.setattr(agui.alerts, "threading", SimpleNamespace(**vars(threading) | {"Thread": Thread}))
    alerts = Alerts(lambda *a: (entered.set(), over.wait(20)), waiting=2, per_minute=100)
    alerts.send("a", "t_0")
    assert entered.wait(5)
    for i in range(1, 50):
        alerts.send("a", f"t_{i}")
    assert len(started) == 1 and alerts.held_back == 47 and "not keeping up" in caplog.text
    over.set()
