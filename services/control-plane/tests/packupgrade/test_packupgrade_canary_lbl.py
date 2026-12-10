"""CMP-059, Eldon's line-by-line of #527: a move this schedule cannot confirm is never a canary test; a stored
schedule with a short canary or gap holds `soak_too_short`; no move starts after its window ends. Fictional data."""
import copy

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


def test_slow_pin_read_never_lets_a_move_start_after_the_window_ends():
    """Sam #527 High: the clock was read before the pin read. A pin read that ends after the window must stop the
    move before the intent write and the mover call, and leave no 'moving' record behind."""
    w = World()
    sid = w.create()["schedule"]["id"]  # canary window 1 h to 3 h
    w.at(2.9)
    real = w.mover.current_version

    def slow(tenant, country):
        out = real(tenant, country)
        w.now = T0 + 3 * HOUR  # the read took until the window end
        return out

    w.mover.current_version = slow
    out = w.advance(sid)
    assert out["moved"] == [] and w.mover.calls == []
    assert w.mover.pins["tenant-c1"] == "0.2.0"
    assert "moving" not in {m["status"] for m in w.store.schedules[sid]["moves"].values()}
    w.mover.current_version = real
    assert w.advance(sid)["schedule"]["holdReason"] == "cohort_incomplete"


def test_clock_is_rechecked_just_before_the_mover_call():
    """The intent audit and save can also be slow: a window that ended meanwhile cancels the move and restores the
    tenant's earlier record, so a later advance sees no phantom 'moving' move."""
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(2.9)
    real_save = w.sched._save

    def slow_save(s):
        real_save(s)
        w.now = T0 + 3 * HOUR

    w.sched._save = slow_save
    out = w.advance(sid)
    w.sched._save = real_save
    assert out["moved"] == [] and w.mover.calls == []
    assert w.mover.pins["tenant-c1"] == "0.2.0"
    assert w.store.schedules[sid]["moves"].get("tenant-c1") is None
    assert "country_pack.upgrade.tenant_move_aborted" in w.actions()


def test_legacy_moved_record_without_confirmed_is_not_a_canary_test():
    """Sam #527 Medium: the base scheduler stored a discovered manual pin as `moved` with no `confirmed` key. Only
    a positive `confirmed: True` counts; the record stays `moved` so a roll-back still covers it."""
    w = World()
    _one_canary(w)
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    s = w.store.schedules[sid]
    assert s["moves"]["tenant-c1"]["confirmed"] is True  # a real move is positively confirmed
    del s["moves"]["tenant-c1"]["confirmed"]  # the legacy record
    w.at(5)
    out = w.advance(sid)
    assert out["schedule"]["state"] == "held" and out["schedule"]["holdReason"] == "canary_untested"
    assert w.mover.pins["tenant-g1"] == "0.2.0"
    assert w.store.schedules[sid]["moves"]["tenant-c1"]["status"] == "moved"


def _slow_save_past_window(w):
    """A save that ends after the window end, but only the one that stores a 'moving' intent."""
    real_save = w.sched._save

    def slow_save(s):
        real_save(s)
        if any(m["status"] == "moving" for m in s["moves"].values()):
            w.now = T0 + 3 * HOUR

    w.sched._save = slow_save
    return real_save


def _aborts(w):
    return [e for e in w.audit.entries.values() if e["action"] == "country_pack.upgrade.tenant_move_aborted"]


def test_window_end_after_a_refused_move_restores_the_failed_record():
    """Sam #527 round 5: the undo of the intent puts back the earlier record (failed, attempt 1), and the next
    advance holds `cohort_incomplete`."""
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.mover.fail = {"tenant-c1"}
    assert w.advance(sid)["schedule"]["holdReason"] == "move_failed"
    earlier = copy.deepcopy(w.store.schedules[sid]["moves"]["tenant-c1"])
    assert earlier["status"] == "failed" and earlier["attempt"] == 1
    w.mover.fail = set()
    w.release(sid)
    w.at(2.9)
    calls = len(w.mover.calls)
    real_save = _slow_save_past_window(w)
    w.advance(sid)
    w.sched._save = real_save
    assert len(w.mover.calls) == calls  # the mover was not asked again
    assert w.store.schedules[sid]["moves"]["tenant-c1"] == earlier
    assert w.advance(sid)["schedule"]["holdReason"] == "cohort_incomplete"
    assert [e["reasonCode"] for e in _aborts(w)] == ["window_ended"]


def test_window_end_after_a_lost_answer_does_not_say_the_intent_was_undone():
    """A 'moving' or 'unknown' earlier record may have landed: the abort audit says the outcome is unknown. The
    state is still restored and the schedule still holds."""
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.mover.boom = True
    assert w.advance(sid)["schedule"]["holdReason"] == "move_failed"
    w.mover.boom = False
    earlier = copy.deepcopy(w.store.schedules[sid]["moves"]["tenant-c1"])
    assert earlier["status"] == "unknown"
    w.release(sid)
    w.at(2.9)
    real_save = _slow_save_past_window(w)
    w.advance(sid)
    w.sched._save = real_save
    assert w.store.schedules[sid]["moves"]["tenant-c1"] == earlier
    assert [e["reasonCode"] for e in _aborts(w)] == ["window_ended_outcome_unknown"]
    assert w.advance(sid)["schedule"]["holdReason"] == "cohort_incomplete"


def test_only_a_moved_record_is_confirmed():
    """Sam #527 round 5: a `current` record already on the target is not marked confirmed by the mover."""
    w = World()
    _one_canary(w)
    w.mover.pins["tenant-c1"] = "0.3.0"  # already on the target when the move starts
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)
    m = w.store.schedules[sid]["moves"]["tenant-c1"]
    assert m["status"] == "current" and m.get("confirmed") is not True
