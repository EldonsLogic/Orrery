"""CMP-059, Eldon's line-by-line of #527: a move this schedule cannot confirm is never a canary test; a stored
schedule with a short canary or gap holds `soak_too_short`; no move starts after its window ends. Fictional data."""
from pu_support import HOUR, T0, World, stamp


def _one_canary(w):
    w.registry.rows[:] = [r for r in w.registry.rows if r["tenantId"] != "tenant-c2"]


def test_pin_fixed_by_hand_after_a_lost_canary_move_is_not_a_canary_test():
    w = World()
    _one_canary(w)
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.mover.boom = True  # the mover call never arrives
    assert w.advance(sid)["schedule"]["holdReason"] == "move_failed"
    w.mover.boom = False
    w.mover.pins["tenant-c1"] = "0.3.0"  # a founder fixes the pin by hand
    w.release(sid)
    out = w.advance(sid)
    assert out["moved"] == []  # the schedule did not move it
    m = w.store.schedules[sid]["moves"]["tenant-c1"]
    assert m["status"] == "moved" and m["confirmed"] is False  # still rolled back on a roll-back
    unconfirmed = [e for e in w.audit.entries.values() if e["action"] == "country_pack.upgrade.tenant_move_unconfirmed"]
    assert len(unconfirmed) == 1 and unconfirmed[0]["tenantId"] == "tenant-c1"
    w.at(5)
    out = w.advance(sid)
    assert out["schedule"]["state"] == "held" and out["schedule"]["holdReason"] == "canary_untested"
    assert w.mover.pins["tenant-g1"] == "0.2.0" and w.mover.pins["tenant-g2"] == "0.2.0"


def test_unconfirmed_canary_move_is_rolled_back():
    w = World()
    _one_canary(w)
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.mover.boom = True
    w.advance(sid)
    w.mover.boom = False
    w.mover.pins["tenant-c1"] = "0.3.0"
    w.release(sid)
    w.advance(sid)
    w.rollback(sid)
    w.advance(sid)
    assert w.mover.pins["tenant-c1"] == "0.2.0"


def _store_windows(w, sid, canary_len, gap):
    s = w.store.schedules[sid]
    c0 = T0 + HOUR
    s["cohorts"] = [{"cohort": "canary", "start": stamp(c0), "end": stamp(c0 + canary_len)},
                    {"cohort": "general", "start": stamp(c0 + canary_len + gap),
                     "end": stamp(c0 + canary_len + gap + 4 * HOUR)}]


def test_stored_one_second_canary_holds_soak_too_short_and_moves_nothing():
    w = World()
    sid = w.create()["schedule"]["id"]
    _store_windows(w, sid, 1, 0)  # a bad record in the store, never through create
    w.at(1.5)
    out = w.advance(sid)
    assert out["schedule"]["holdReason"] == "soak_too_short" and out["moved"] == []
    w.release(sid)
    assert w.advance(sid)["schedule"]["holdReason"] == "soak_too_short"
    assert w.mover.calls == []


def test_stored_gap_one_second_short_holds_soak_too_short():
    w = World()
    sid = w.create()["schedule"]["id"]
    _store_windows(w, sid, HOUR, 1800 - 1)  # the scaled test values: 1 h canary, 30 min gap
    w.at(1.5)
    assert w.advance(sid)["schedule"]["holdReason"] == "soak_too_short"


def test_no_canary_move_starts_after_the_window_ends_during_a_slow_batch():
    w = World()
    sid = w.create()["schedule"]["id"]  # canary window 1 h to 3 h
    w.at(2.9)
    real = w.mover.check_upgrade

    def slow(*a, **k):
        out = real(*a, **k)
        w.now = T0 + 3 * HOUR  # this call took until the window end
        return out

    w.mover.check_upgrade = slow
    out = w.advance(sid)
    assert out["moved"] == ["tenant-c1"]  # tenant-c2 was not started after the end
    assert w.mover.pins["tenant-c2"] == "0.2.0"
    w.mover.check_upgrade = real
    assert w.advance(sid)["schedule"]["holdReason"] == "cohort_incomplete"
