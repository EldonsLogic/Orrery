"""OPR-027, review of 78f5e8e5 L1 and L2: a resolver error's text stays out of the logs, and one badly shaped
event from a faulty store is skipped, counted and alerted instead of ending every stream that reads past it."""
import logging

import pytest

from agui.notifications import Unresolved
from agui.outbox import OutboxNotificationFeed
from evstream import MemoryStore

from conftest import make  # noqa: F401  (make is a fixture)
from test_outbox_feed import ALL, SALES, emit, resolve
from test_updates import cfg_for, collect, notes, updates
from test_updates_alerts import soon


class Faulty:
    """Hands out the given events as a store would, without validating them."""

    def __init__(self, events):
        self.events, self.reads = events, 0

    def read(self, tenant_id, after_sequence=0, limit=100):
        self.reads += 1

        def after(e):
            s = e.get("sequence") if isinstance(e, dict) else None
            return type(s) is not int or s > after_sequence

        return [e for e in self.events if after(e)][:limit]

    def last_sequence(self, tenant_id):
        return len(self.events)


def three_threads():
    store = MemoryStore()
    for i in ("1", "2", "3"):
        emit(store, "thread", rid=i)
    return [dict(e) for e in store.read("t_acme")]


BROKEN = {
    "subject_not_an_object": lambda e: dict(e, subject="thread"),
    "type_not_a_string": lambda e: dict(e, type=7),
    "sequence_missing": lambda e: {k: v for k, v in e.items() if k != "sequence"},
    "sequence_not_an_int": lambda e: dict(e, sequence="2"),
    "event_not_an_object": lambda e: "thread.updated",
}


@pytest.mark.parametrize("how", sorted(BROKEN))
@pytest.mark.parametrize("cursor", [None, "0"])
def test_a_badly_shaped_event_is_skipped_counted_and_alerted(how, cursor):
    first, second, third = three_threads()
    alerts = []
    feed = OutboxNotificationFeed(Faulty([first, BROKEN[how](second), third]), resolve,
                                  on_alert=lambda *a: alerts.append(a))
    items, scanned = feed.read_page(SALES, ALL, cursor, 10)
    assert [n.ref_id for n in items] == ["thr_1", "thr_3"] and scanned == 3
    assert feed.resolve_failure_count == 1
    assert soon(lambda: alerts) and alerts == [("resolve_failed", "t_acme")]


@pytest.mark.parametrize("how", ["sequence_missing", "sequence_not_an_int", "event_not_an_object"])
def test_a_page_with_no_usable_sequence_is_read_once_and_the_position_stays(how):
    bad = BROKEN[how](three_threads()[1])
    store = Faulty([bad, bad])
    feed = OutboxNotificationFeed(store, resolve, page=2, max_scan=100)
    assert feed.read_page(SALES, ALL, "1", 10) == ([], 1)
    assert store.reads == 1 and feed.resolve_failure_count == 2


def test_the_stream_delivers_what_is_around_a_badly_shaped_event(make):
    deps, _ = make()
    first, second, third = three_threads()
    feed = OutboxNotificationFeed(Faulty([first, BROKEN["subject_not_an_object"](second), third]), resolve)
    evs, _ = collect(updates(deps, cfg=cfg_for(feed), polls=2))
    assert [n["refId"] for n in notes(evs)] == ["thr_1", "thr_3"] and evs[-1]["type"] == "RUN_FINISHED"


def test_a_resolver_error_logs_its_type_only(caplog):
    store = MemoryStore()
    emit(store, "card")

    def down(tenant_id, event):
        raise RuntimeError("no row for employee emp_secret")

    with caplog.at_level(logging.DEBUG, logger="agui"):
        assert OutboxNotificationFeed(store, down).read(SALES, ALL, None, 10) == [Unresolved(1)]
    assert "emp_secret" not in caplog.text and "RuntimeError" in caplog.text
    assert all(r.exc_info is None for r in caplog.records)


def test_a_failing_alert_hook_does_not_log_the_resolver_error_text(caplog):
    store = MemoryStore()
    emit(store, "card")

    def down(tenant_id, event):
        raise RuntimeError("no row for employee emp_secret")

    def hook(name, tenant_id):
        raise ValueError("pager down")

    with caplog.at_level(logging.DEBUG, logger="agui"):
        assert OutboxNotificationFeed(store, down, on_alert=hook).read(SALES, ALL, None, 10) == [Unresolved(1)]
        assert soon(lambda: "ValueError" in caplog.text)
    assert "emp_secret" not in caplog.text
    assert all(r.exc_info is None for r in caplog.records)
