"""CMP-053 Eldon's line-by-line, round 2: a lost answer the mover later reports as `current` is still this
schedule's move and is rolled back; the accountant's step-up is spent before the audit and schedule writes, so a
create that fails after that point is retried with the same request id (a new request id is refused)."""
import pytest
from packupgrade import approval_statement
from pu_support import ACC, D3, FDR, World, refused, staff, stamp


def _create(w, su, rid):
    return w.create(step_up=su, approver=ACC, rid=rid)


def test_failed_audit_write_spends_the_step_up_and_only_a_same_request_retry_succeeds():
    w = World()
    su = w.step_up(subject=ACC)
    w.audit.fail = True
    assert refused(_create, w, su, "req:create-a") == "PU-030"
    assert w.store.schedules == {}
    w.audit.fail = False
    assert refused(_create, w, su, "req:create-b") == "PU-011"  # spent on request a's statement
    assert _create(w, su, "req:create-a")["schedule"]["state"] == "scheduled"


def test_create_that_loses_the_open_schedule_race_spends_the_step_up_and_opens_nothing():
    w = World()
    su = w.step_up(subject=ACC)
    rival = {"countryCode": "SA", "state": "scheduled", "seq": 1}
    w.store.on_put = lambda: w.store.schedules.__setitem__("upgrade:rival", rival)
    assert refused(_create, w, su, "req:create-a") == "PU-023"
    assert list(w.store.schedules) == ["upgrade:rival"]
    del w.store.schedules["upgrade:rival"]
    assert refused(_create, w, su, "req:create-b") == "PU-011"
    assert _create(w, su, "req:create-a")["schedule"]["state"] == "scheduled"


def test_retry_that_sees_current_after_a_lost_answer_is_stored_as_moved_and_rolled_back():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(2)
    w.mover.boom_after.add("tenant-c1")
    assert w.advance(sid)["schedule"]["state"] == "held"
    assert w.mover.pins["tenant-c1"] == "0.3.0"  # the pin moved, the answer was lost
    w.mover.done.clear()  # the registry no longer replays the first answer: the retry reads the pin as it is
    w.release(sid)
    w.advance(sid)
    upgrades = [c for c in w.mover.calls if c["op"] == "upgrade" and c["tenantId"] == "tenant-c1"]
    assert len(upgrades) == 2  # the retry really reached the mover and got `current`
    m = w.store.schedules[sid]["moves"]["tenant-c1"]
    assert m["status"] == "moved" and m["fromVersion"] == "0.2.0"
    w.rollback(sid)
    w.advance(sid)
    assert w.mover.pins["tenant-c1"] == "0.2.0"


def _held(w):
    """A held SA schedule; returns its id."""
    sid = w.create()["schedule"]["id"]
    w.hold(sid)
    return sid


def test_release_step_up_is_spent_and_cannot_release_again_or_roll_back():
    w = World()
    sid = _held(w)
    su = w.step_up(subject=FDR)
    w.release(sid, step_up=su)
    w.hold(sid)
    assert refused(w.release, sid, step_up=su) == "PU-012"
    assert refused(w.rollback, sid, step_up=su) == "PU-012"
    assert w.store.schedules[sid]["state"] == "held"


def test_rollback_step_up_is_spent_and_cannot_release():
    w = World()
    sid = _held(w)
    su = w.step_up(subject=FDR)
    w.rollback(sid, step_up=su)
    s = w.store.schedules[sid]
    assert s["state"] == "rolling_back" and len(s["rollback"]["statementDigest"]) > 0
    w.hold(sid)
    assert refused(w.release, sid, step_up=su) == "PU-012"


def test_same_request_retry_of_a_release_replays_without_a_second_spend():
    w = World()
    sid = _held(w)
    su = w.step_up(subject=FDR)
    first = w.release(sid, step_up=su, rid="req:rel-1")
    again = w.release(sid, step_up=su, rid="req:rel-1")
    assert again["replayed"] is True and again["auditId"] == first["auditId"]


def test_hold_stays_verify_only_so_a_spent_step_up_can_still_stop_moves():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.hold(sid)
    su = w.step_up(subject=FDR)
    w.release(sid, step_up=su)
    assert w.hold(sid, actor=staff(FDR), step_up=su)["schedule"]["state"] == "held"


def test_step_up_issued_for_other_windows_is_refused_and_not_spent():
    w = World()
    ref = "stepup:issued-01"
    windows, other = w.cohorts(), w.cohorts(canary=(1, 2))
    statement = approval_statement("SA", "0.3.0", D3, "01JD000000000000000000000C", windows, "approval:boundary-01", "req:create-x")
    w.stepups.add(ref, ACC, stamp(w.now - 10), statement=statement)
    su = {"ref": ref, "authTime": stamp(w.now - 10)}
    assert refused(w.create, cohorts=other, step_up=su, rid="req:create-x") == "PU-011"
    assert w.create(cohorts=windows, step_up=su, rid="req:create-x")["schedule"]["state"] == "scheduled"


def _fail_audit(w):
    w.audit.fail = True
    return lambda: setattr(w.audit, "fail", False)


def _fail_store(w):
    w.store.fail_put = True
    return lambda: setattr(w.store, "fail_put", False)


@pytest.mark.parametrize("op", ["release", "rollback"])
@pytest.mark.parametrize("breaker,expected", [(_fail_audit, "PU-030"), (_fail_store, "PU-031")])
def test_release_or_rollback_failing_at_the_writes_is_retried_only_with_the_same_request(op, breaker, expected):
    w = World()
    sid = _held(w)
    su = w.step_up(subject=FDR)
    act = getattr(w, op)
    heal = breaker(w)
    assert refused(act, sid, step_up=su, rid=f"req:{op}-a") == expected
    assert w.store.schedules[sid]["state"] == "held"
    heal()
    assert refused(act, sid, step_up=su, rid=f"req:{op}-b") == "PU-012"  # spent on request a's statement
    want = "scheduled" if op == "release" else "rolling_back"
    assert act(sid, step_up=su, rid=f"req:{op}-a")["schedule"]["state"] == want


# Delta line-by-line of #503: the lost-race and lost compare-and-set retries, and the step-up freshness window.
def test_rollback_that_loses_the_open_schedule_race_is_retried_only_with_the_same_request():
    w = World()
    sid = w.create()["schedule"]["id"]
    for hours in (1.5, 3.5, 4.5, 8.5):  # canary window, then general window, then the close: it completes
        w.at(hours)
        w.advance(sid)
    assert w.store.schedules[sid]["state"] == "completed"
    su = w.step_up(subject=FDR)
    rival = {"countryCode": "SA", "state": "scheduled", "seq": 1}
    w.store.on_put = lambda: w.store.schedules.__setitem__("upgrade:rival", rival)
    assert refused(w.rollback, sid, step_up=su, rid="req:rb-a") == "PU-023"
    assert w.store.schedules[sid]["state"] == "completed"
    del w.store.schedules["upgrade:rival"]
    assert refused(w.rollback, sid, step_up=su, rid="req:rb-b") == "PU-012"  # spent on request a's statement
    assert w.rollback(sid, step_up=su, rid="req:rb-a")["schedule"]["state"] == "rolling_back"


@pytest.mark.parametrize("op", ["release", "rollback"])
def test_release_or_rollback_that_loses_the_compare_and_set_is_retried_only_with_the_same_request(op):
    w = World()
    sid = _held(w)
    su = w.step_up(subject=FDR)
    act = getattr(w, op)
    w.store.on_put = lambda: w.store.schedules[sid].__setitem__("seq", w.store.schedules[sid]["seq"] + 1)  # someone else wrote first
    assert refused(act, sid, step_up=su, rid=f"req:{op}-a") == "PU-031"
    assert w.store.schedules[sid]["state"] == "held"
    assert refused(act, sid, step_up=su, rid=f"req:{op}-b") == "PU-012"
    want = "scheduled" if op == "release" else "rolling_back"
    assert act(sid, step_up=su, rid=f"req:{op}-a")["schedule"]["state"] == want


@pytest.mark.parametrize("op", ["release", "rollback"])
def test_same_request_retry_after_the_step_up_went_stale_needs_a_new_step_up(op):
    w = World()
    sid = _held(w)
    su = w.step_up(subject=FDR)
    act = getattr(w, op)
    w.audit.fail = True
    assert refused(act, sid, step_up=su, rid=f"req:{op}-a") == "PU-030"
    w.audit.fail = False
    w.now += 301  # past STEP_UP_SECONDS
    assert refused(act, sid, step_up=su, rid=f"req:{op}-a") == "PU-012"  # no longer fresh
    fresh = w.step_up(subject=FDR)
    want = "scheduled" if op == "release" else "rolling_back"
    assert act(sid, step_up=fresh, rid=f"req:{op}-a")["schedule"]["state"] == want
