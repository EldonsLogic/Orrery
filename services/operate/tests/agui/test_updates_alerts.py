"""OPR-027: foreign-tenant items and authorizer failures are counted for an alert, with no foreign ids."""
import pytest

from conftest import make  # noqa: F401  (make is a fixture)
from test_updates import FakeFeed, cfg_for, collect, note, notes, updates


def foreign(seq):
    return note(seq, tenant_id="t_other", ref_id="thr_foreign", params={"name": "SECRET"})


def test_every_foreign_item_is_counted_not_once_per_stream(make):
    deps, store = make()
    seen = []
    cfg = cfg_for(FakeFeed([foreign(1), note(2), foreign(3), foreign(4)]), on_alert=lambda *a: seen.append(a))
    evs, raw = collect(updates(deps, cfg=cfg, polls=2))
    assert cfg.tenant_mismatch_count == 3
    assert seen == [("tenant_mismatch", "t_acme")] * 3  # the caller's own tenant only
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
    assert seen == [("authorize_failed", "t_acme")]  # the caller's own tenant only
    assert [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"] \
        == ["record_not_authorized"]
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
    assert "SECRET" not in caplog.text and "ValueError" in caplog.text
