"""CMP-059, Sam's review of #527 at 48e06e45: a mover call still in flight at the canary window end lands late and the
72 h soak is counted from that landing (High); a move whose abort audit or restore write failed is undone before
anything acts on it (Medium). Fictional data."""
import pytest

from packupgrade import UpgradeError
from pu_support import HOUR, T0, World, refused


def _one_canary(w):
    w.registry.rows[:] = [r for r in w.registry.rows if r["tenantId"] != "tenant-c2"]


def _late_landing_world(late):
    """One canary tenant; its mover call starts at 24.9 h and returns `late` seconds after the 25 h window end."""
    w = World()
    _one_canary(w)
    sid = w.create(cohorts=w.cohorts(canary=(1, 25), general=(97, 105)))["schedule"]["id"]
    w.at(24.9)
    real = w.mover.check_upgrade

    def slow(*a, **k):
        out = real(*a, **k)
        w.now = T0 + 25 * HOUR + late  # the pin landed after the window ended
        return out

    w.mover.check_upgrade = slow
    assert w.advance(sid)["moved"] == ["tenant-c1"]
    w.mover.check_upgrade = real
    return w, sid


@pytest.mark.real_soak
def test_general_waits_the_full_soak_after_a_canary_move_that_landed_after_the_window_end():
    w, sid = _late_landing_world(2)
    assert w.store.schedules[sid]["moves"]["tenant-c1"]["landedAt"] == T0 + 25 * HOUR + 2
    w.now = T0 + 97 * HOUR  # the general window opens exactly 72 h after the window end: 259198 s after the landing
    out = w.advance(sid)
    assert out["moved"] == [] and out["schedule"]["state"] == "scheduled"
    assert w.mover.pins["tenant-g1"] == "0.2.0" and w.mover.pins["tenant-g2"] == "0.2.0"
    w.now = T0 + 97 * HOUR + 1  # still one second short
    assert w.advance(sid)["moved"] == []
    w.now = T0 + 97 * HOUR + 2  # 72 h after the landing
    assert sorted(w.advance(sid)["moved"]) == ["tenant-g1", "tenant-g2"]


@pytest.mark.real_soak
def test_a_move_landed_inside_the_window_does_not_delay_general():
    w, sid = _late_landing_world(-60)  # landed a minute before the window end
    w.now = T0 + 97 * HOUR
    assert sorted(w.advance(sid)["moved"]) == ["tenant-g1", "tenant-g2"]


@pytest.mark.real_soak
def test_a_legacy_confirmed_move_without_landed_at_holds_instead_of_counting_from_the_window_end():
    """Sam #527 recheck (High): a stored `confirmed: True` canary move of the older format has no `landedAt`, so
    when it landed is unknown; it is no proof and no soak start. The rollout holds, general never moves."""
    w, sid = _late_landing_world(0)
    m = w.store.schedules[sid]["moves"]["tenant-c1"]
    del m["landedAt"]  # a record from before this check
    assert m["confirmed"] is True
    w.now = T0 + 97 * HOUR
    out = w.advance(sid)
    assert out["moved"] == [] and out["schedule"]["state"] == "held"
    assert out["schedule"]["holdReason"] == "canary_landing_unknown"
    assert w.mover.pins["tenant-g1"] == "0.2.0" and w.mover.pins["tenant-g2"] == "0.2.0"
    held = [e for e in w.audit.entries.values() if e.get("reasonCode") == "canary_landing_unknown"]
    assert held and held[-1]["tenants"] == ["tenant-c1"]
    w.release(sid)  # a release cannot make general start: the landing time never becomes known
    out = w.advance(sid)
    assert out["moved"] == [] and out["schedule"]["holdReason"] == "canary_landing_unknown"


@pytest.mark.real_soak
def test_release_never_clears_canary_landing_unknown_only_a_roll_back_ends_it():
    w, sid = _late_landing_world(0)
    del w.store.schedules[sid]["moves"]["tenant-c1"]["landedAt"]
    w.now = T0 + 97 * HOUR
    assert w.advance(sid)["schedule"]["holdReason"] == "canary_landing_unknown"
    for _ in range(2):
        assert w.release(sid)["schedule"]["state"] == "scheduled"
        out = w.advance(sid)
        assert out["moved"] == [] and out["schedule"]["holdReason"] == "canary_landing_unknown"
    assert w.mover.pins["tenant-g1"] == "0.2.0" and w.mover.pins["tenant-g2"] == "0.2.0"
    w.rollback(sid)
    out = w.advance(sid)
    assert out["schedule"]["state"] == "rolled_back" and w.mover.pins["tenant-c1"] == "0.2.0"


@pytest.mark.real_soak
def test_the_late_landing_that_never_soaked_leaves_general_window_incomplete_not_run():
    """The canary move lands 9 h after its window end, so the soak ends at +106 h, after the general window closes
    at +105 h: general never moves and the closed window holds `cohort_incomplete` (Sam #527 recheck, Low)."""
    w, sid = _late_landing_world(9 * HOUR)
    soak_end = w.store.schedules[sid]["moves"]["tenant-c1"]["landedAt"] + 72 * HOUR
    assert soak_end == T0 + 106 * HOUR > T0 + 105 * HOUR
    for hours in (97, 100, 104):  # the general window is open but the soak is not over
        w.at(hours)
        out = w.advance(sid)
        assert out["moved"] == [] and out["schedule"]["state"] == "scheduled"
    w.now = T0 + 105 * HOUR  # the general window closed while the soak was still open: fail closed
    out = w.advance(sid)
    assert out["moved"] == [] and out["schedule"]["holdReason"] == "cohort_incomplete"
    assert w.mover.pins["tenant-g1"] == "0.2.0" and w.mover.pins["tenant-g2"] == "0.2.0"


def _fail_abort_audit(w):
    real = w.sched._audit

    def audit(audit_id, entry):
        if entry["action"].endswith("tenant_move_aborted") and entry.get("reasonCode") != "dispatch_not_made":
            raise OSError("audit store down")
        return real(audit_id, entry)

    w.sched._audit = audit
    return real


def _slow_intent_save(w):
    real_save = w.sched._save

    def slow_save(s):
        real_save(s)
        if any(m["status"] == "moving" for m in s["moves"].values()):
            w.now = T0 + 3 * HOUR

    w.sched._save = slow_save
    return real_save


def test_a_failed_abort_audit_leaves_an_intent_that_the_next_advance_undoes():
    w = World()
    _one_canary(w)
    sid = w.create()["schedule"]["id"]
    w.at(2.9)
    real_save, real_audit = _slow_intent_save(w), _fail_abort_audit(w)
    with pytest.raises(UpgradeError):
        w.advance(sid)  # the window ended before the mover call, the abort audit failed
    w.sched._save, w.sched._audit = real_save, real_audit
    assert w.mover.calls == []  # the mover was never asked
    m = w.store.schedules[sid]["moves"]["tenant-c1"]
    assert m["status"] == "moving" and m["dispatch"] == "intent"  # durable, but provably not dispatched
    out = w.advance(sid)
    assert "tenant-c1" not in w.store.schedules[sid]["moves"] or w.store.schedules[sid]["moves"]["tenant-c1"]["status"] != "moving"
    reasons = [e["reasonCode"] for e in w.audit.entries.values() if e["action"].endswith("tenant_move_reconciled")]
    assert reasons == ["dispatch_not_made"] and out["schedule"]["holdReason"] == "cohort_incomplete"


def test_rollback_never_acts_on_a_move_that_was_not_dispatched():
    w = World()
    _one_canary(w)
    sid = w.create()["schedule"]["id"]
    w.at(2.9)
    real_save, real_audit = _slow_intent_save(w), _fail_abort_audit(w)
    with pytest.raises(UpgradeError):
        w.advance(sid)
    w.sched._save, w.sched._audit = real_save, real_audit
    w.rollback(sid)
    out = w.advance(sid)
    assert [c for c in w.mover.calls if c["op"] == "rollback"] == [] and w.mover.calls == []
    assert out["schedule"]["state"] == "rolled_back"


def test_an_ambiguous_earlier_attempt_stays_eligible_after_a_failed_abort():
    """The earlier record was a lost answer (`unknown`): undoing the undispatched intent puts it back, so a roll-back
    still covers it."""
    w = World()
    _one_canary(w)
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.mover.boom = True
    assert w.advance(sid)["schedule"]["holdReason"] == "move_failed"
    w.mover.boom = False
    earlier_status = w.store.schedules[sid]["moves"]["tenant-c1"]["status"]
    assert earlier_status == "unknown"
    w.release(sid)
    w.at(2.9)
    calls = len(w.mover.calls)
    real_save, real_audit = _slow_intent_save(w), _fail_abort_audit(w)
    with pytest.raises(UpgradeError):
        w.advance(sid)
    w.sched._save, w.sched._audit = real_save, real_audit
    assert len(w.mover.calls) == calls
    w.advance(sid)
    assert w.store.schedules[sid]["moves"]["tenant-c1"]["status"] == "unknown"


def test_the_sent_mark_is_saved_before_the_mover_is_called():
    w = World()
    _one_canary(w)
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    seen = []
    real = w.mover.check_upgrade

    def spy(*a, **k):
        seen.append(w.store.schedules[sid]["moves"]["tenant-c1"].get("dispatch"))
        return real(*a, **k)

    w.mover.check_upgrade = spy
    w.advance(sid)
    assert seen == ["sent"]
    done = w.store.schedules[sid]["moves"]["tenant-c1"]
    assert done["status"] == "moved" and "prior" not in done
