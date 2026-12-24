"""CMP-059, Sam's review of #527 at 10719503 (Low): a roll-back with an unresolved forward move (`moving`/`unknown`,
pin not on the target) never keeps another tenant from rolling back, even with a batch of one. Fictional data."""
from pu_support import World


def _c1_unknown_c2_moved():
    """c2 is moved and confirmed; c1's forward call is lost before it lands, so c1 is `unknown` with its pin on the
    earlier version, and the registry cannot say what became of it. c1 sorts before c2 by tenant id."""
    w = World()
    w.sched.batch = 1
    w.registry.rows.sort(key=lambda r: r["tenantId"] != "tenant-c2")  # the registry answers c2 first
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)  # batch of one: c2 moves
    real = w.mover.check_upgrade

    def lost_before_landing(request_id, **kw):
        if kw["tenant_id"] == "tenant-c1":
            raise TimeoutError("lost before it landed")
        return real(request_id, **kw)

    w.mover.check_upgrade = lost_before_landing
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["moves"]["tenant-c1"]["status"] == "unknown"
    assert s["moves"]["tenant-c2"]["status"] == "moved" and s["moves"]["tenant-c2"]["confirmed"] is True
    assert (w.mover.pins["tenant-c1"], w.mover.pins["tenant-c2"]) == ("0.2.0", "0.3.0")
    w.mover.check_upgrade, w.mover.cancel_down = real, {"tenant-c1"}
    return w, sid


def _rolled_back_by_mover(w):
    return [c["tenantId"] for c in w.mover.calls if c["op"] == "rollback"]


def test_batch_of_one_rolls_back_the_confirmed_tenant_before_holding_on_the_unresolved_one():
    w, sid = _c1_unknown_c2_moved()
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert s["moves"]["tenant-c2"]["status"] == "rolled_back" and w.mover.pins["tenant-c2"] == "0.2.0"
    assert s["moves"]["tenant-c1"]["status"] == "unknown" and s["state"] == "rolling_back"  # batch spent on c2
    s = w.advance(sid)["schedule"]
    assert s["moves"]["tenant-c1"]["status"] == "unknown"  # never ended on a guess
    assert s["state"] == "held" and s["holdReason"] == "rollback_outcome_unknown"
    assert _rolled_back_by_mover(w) == ["tenant-c2"]
    hold = [e for e in w.audit.entries.values() if e.get("reasonCode") == "rollback_outcome_unknown"]
    assert hold and hold[-1]["tenants"] == ["tenant-c1"]


def test_a_held_tenant_does_not_use_the_batch_slot_of_one():
    """Both forward outcomes unconfirmed: c1's pin is not on the target (it holds), c2's is (it landed). c1 sorts
    first, but a hold uses no batch slot, so c2 is still rolled back in the same advance."""
    w, sid = _c1_unknown_c2_moved()
    w.store.schedules[sid]["moves"]["tenant-c2"]["status"] = "unknown"  # c2's answer was lost after it landed
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert s["moves"]["tenant-c2"]["status"] == "rolled_back" and w.mover.pins["tenant-c2"] == "0.2.0"
    assert s["moves"]["tenant-c1"]["status"] == "unknown"
    assert s["state"] == "held" and s["holdReason"] == "rollback_outcome_unknown"
    assert _rolled_back_by_mover(w) == ["tenant-c2"]


def test_an_unreadable_pin_does_not_use_the_batch_slot_of_one():
    """c1's request is cancelled but its pin read raises (it holds, no slot), c2's pin is on the target (its answer was lost after it landed):
    c2 is still rolled back and the schedule holds `rollback_failed` for c1."""
    w, sid = _c1_unknown_c2_moved()
    w.store.schedules[sid]["moves"]["tenant-c2"]["status"] = "unknown"
    real = w.mover.current_version

    def unreadable_for_c1(tenant, country):
        if tenant == "tenant-c1":
            raise TimeoutError("pin read failed")
        return real(tenant, country)

    w.mover.current_version, w.mover.cancel_down = unreadable_for_c1, set()
    w.rollback(sid)
    s = w.advance(sid)["schedule"]
    assert s["moves"]["tenant-c2"]["status"] == "rolled_back" and w.mover.pins["tenant-c2"] == "0.2.0"
    assert s["moves"]["tenant-c1"]["status"] == "unknown"
    assert s["state"] == "held" and s["holdReason"] == "rollback_failed"
    assert _rolled_back_by_mover(w) == ["tenant-c2"]
