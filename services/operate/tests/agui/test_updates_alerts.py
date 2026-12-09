"""OPR-027: every item of another tenant that a feed hands us is counted for an alert, with no foreign ids."""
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
