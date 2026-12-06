"""CMP-053 Eldon's re-check 3: a roster tenant missing from a later registry answer holds the schedule."""
from pu_support import World


def _running(batch=50):
    w = World()
    w.sched.batch = batch
    return w, w.create()["schedule"]["id"]


def _drop(w, tenant):
    w.registry.rows[:] = [r for r in w.registry.rows if r["tenantId"] != tenant]


def test_roster_tenant_missing_while_the_window_is_open_holds_and_is_audited():
    w, sid = _running(batch=1)
    w.at(1.5)
    w.advance(sid)  # roster is recorded (c1, c2); c1 moved, c2 still pending
    _drop(w, "tenant-c2")
    w.at(2.0)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "registry_mismatch"
    hold = w.audit.entries[s["auditIds"][-1]]
    assert hold["action"] == "country_pack.upgrade.hold" and hold["reasonCode"] == "registry_mismatch"
    assert hold["missingTenants"] == ["tenant-c2"]


def test_roster_tenant_missing_after_the_window_never_lets_the_schedule_complete():
    w, sid = _running(batch=1)
    w.at(1.5)
    w.advance(sid)
    _drop(w, "tenant-c2")  # not moved, and gone from the answer
    w.at(8.5)
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "registry_mismatch"
    assert w.mover.pins["tenant-c2"] == "0.2.0"


def test_a_moved_roster_tenant_may_leave_the_cohort_without_a_hold():
    w, sid = _running()
    w.at(1.5)
    w.advance(sid)  # c1 and c2 both moved
    _drop(w, "tenant-c2")
    w.at(2.0)
    assert w.advance(sid)["schedule"]["state"] == "scheduled"
