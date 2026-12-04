"""CMP-053: hold and roll-back are audited first, fail closed and need the right person."""
import copy

from pu_support import ACC, FDR, FDR2, OTHER, SVC, World, refused, staff


def _running():
    w = World()
    sid = w.create()["schedule"]["id"]
    w.at(1.5)
    w.advance(sid)  # canary moved
    return w, sid


# --- hold ------------------------------------------------------------------------------------------------------
def test_hold_is_audited_with_actor_reason_and_state():
    w, sid = _running()
    out = w.hold(sid, reason="reason:incident-07")
    assert out["schedule"]["state"] == "held"
    e = w.audit.entries[out["auditId"]]
    assert e["action"] == "country_pack.upgrade.hold"
    assert e["scheduleId"] == sid and e["reasonRef"] == "reason:incident-07"
    assert e["fromState"] == "scheduled" and e["toState"] == "held"
    assert e["actor"] == {"kind": "staff", "subject": ACC, "tokenId": "tok:acct-sa-01"}
    assert out["schedule"]["auditIds"][-1] == out["auditId"]


def test_hold_refused_when_audit_fails_and_nothing_changes():
    w, sid = _running()
    before = copy.deepcopy(w.store.schedules[sid])
    w.audit.fail = True
    assert refused(w.hold, sid) == "PU-030"
    assert w.store.schedules[sid] == before


def test_held_schedule_moves_nobody():
    w, sid = _running()
    w.hold(sid)
    w.at(5)
    calls = len(w.mover.calls)
    assert refused(w.advance, sid) == "PU-020"
    assert len(w.mover.calls) == calls and w.mover.pins["tenant-g1"] == "0.2.0"


def test_hold_needs_founder_or_market_accountant_and_fresh_step_up():
    w, sid = _running()
    assert refused(w.hold, sid, actor=staff(OTHER)) == "PU-011"
    assert refused(w.hold, sid, actor=SVC) == "PU-011"
    assert refused(w.hold, sid, step_up=w.step_up(age=301)) == "PU-012"
    assert refused(w.hold, sid, step_up=w.step_up(age=-5)) == "PU-012"
    assert refused(w.hold, sid, reason="bad reason") == "PU-001"
    assert w.store.schedules[sid]["state"] == "scheduled"
    assert "country_pack.upgrade.hold" not in w.actions()


def test_release_is_founder_only_and_audited():
    w, sid = _running()
    w.hold(sid)
    assert refused(w.release, sid, actor=staff(ACC)) == "PU-011"
    out = w.release(sid)
    assert out["schedule"]["state"] == "scheduled"
    e = w.audit.entries[out["auditId"]]
    assert e["action"] == "country_pack.upgrade.release" and e["fromState"] == "held"
    w.at(5)
    assert w.advance(sid)["schedule"]["moves"]["tenant-g1"]["status"] == "moved"


def test_release_refused_when_audit_fails():
    w, sid = _running()
    w.hold(sid)
    w.audit.fail = True
    assert refused(w.release, sid) == "PU-030"
    assert w.store.schedules[sid]["state"] == "held"


def test_hold_and_release_replay_on_same_request_id_and_refuse_a_different_body():
    w, sid = _running()
    su = w.step_up()
    a = w.hold(sid, rid="req:hold-x", step_up=su)
    b = w.hold(sid, rid="req:hold-x", step_up=su)
    assert b["replayed"] and b["auditId"] == a["auditId"]
    assert refused(w.hold, sid, rid="req:hold-x", reason="reason:other") == "PU-040"


# --- roll-back -------------------------------------------------------------------------------------------------
def test_rollback_request_is_audited_by_one_founder_with_reason_and_approval():
    w, sid = _running()
    out = w.rollback(sid, actor=staff(FDR2))
    assert out["schedule"]["state"] == "rolling_back"
    e = w.audit.entries[out["auditId"]]
    assert e["action"] == "country_pack.upgrade.rollback"
    assert e["reasonRef"] == "reason:bad-pack-01" and e["approvalRef"] == "approval:rollback-01"
    assert e["actor"]["subject"] == FDR2 and e["toState"] == "rolling_back"


def test_rollback_refused_without_founder_fresh_step_up_or_refs():
    w, sid = _running()
    assert refused(w.rollback, sid, actor=staff(ACC)) == "PU-011"
    assert refused(w.rollback, sid, actor=SVC) == "PU-011"
    assert refused(w.rollback, sid, step_up=w.step_up(age=400)) == "PU-012"
    assert refused(w.rollback, sid, reason="") == "PU-001"
    assert refused(w.rollback, sid, approval=None) == "PU-001"
    assert w.store.schedules[sid]["state"] == "scheduled"


def test_rollback_refused_when_audit_fails_and_nothing_changes():
    w, sid = _running()
    before = copy.deepcopy(w.store.schedules[sid])
    w.audit.fail = True
    assert refused(w.rollback, sid) == "PU-030"
    assert w.store.schedules[sid] == before


def test_rollback_moves_each_moved_tenant_back_with_one_audit_entry_each():
    w, sid = _running()
    w.rollback(sid)
    out = w.advance(sid)
    s = out["schedule"]
    assert s["state"] == "rolled_back"
    assert {t: m["status"] for t, m in s["moves"].items()} == {"tenant-c1": "rolled_back", "tenant-c2": "rolled_back"}
    assert w.mover.pins["tenant-c1"] == "0.2.0" and w.mover.pins["tenant-c2"] == "0.2.0"
    back = [e for e in w.audit.entries.values() if e["action"] == "country_pack.upgrade.tenant_rollback"]
    assert sorted(e["tenantId"] for e in back) == ["tenant-c1", "tenant-c2"]
    assert all(e["toVersion"] == "0.2.0" and e["fromVersion"] == "0.3.0" for e in back)
    # the founder approval travels with every pin move back
    rb = [c for c in w.mover.calls if c["op"] == "rollback"]
    assert all(c["approval"]["approvedBy"] == FDR and c["approval"]["reasonRef"] == "reason:bad-pack-01" for c in rb)


def test_rollback_runs_while_held_and_outside_any_window():
    w, sid = _running()
    w.hold(sid)
    w.at(3.5)  # between windows
    w.rollback(sid)
    assert w.advance(sid)["schedule"]["state"] == "rolled_back"


def test_rollback_tenant_move_not_attempted_when_its_audit_fails():
    w, sid = _running()
    w.rollback(sid)
    w.audit.fail = True
    calls = len(w.mover.calls)
    assert refused(w.advance, sid) == "PU-030"
    assert len(w.mover.calls) == calls and w.mover.pins["tenant-c1"] == "0.3.0"
    assert w.store.schedules[sid]["state"] == "rolling_back"


def test_rollback_failure_is_recorded_held_and_retried_after_release_not_hidden():
    w, sid = _running()
    w.rollback(sid)
    w.mover.fail.add("tenant-c2")
    s = w.advance(sid)["schedule"]
    assert s["state"] == "held" and s["holdReason"] == "rollback_failed"
    assert s["moves"]["tenant-c1"]["status"] == "rolled_back"
    assert s["moves"]["tenant-c2"]["status"] == "rollback_failed"
    w.mover.fail.clear()
    w.release(sid)
    assert w.advance(sid)["schedule"]["state"] == "rolled_back"


def test_rolled_back_schedule_is_final():
    w, sid = _running()
    w.rollback(sid)
    w.advance(sid)
    assert refused(w.advance, sid) == "PU-020"
    assert refused(w.hold, sid) == "PU-020"
    assert refused(w.release, sid) == "PU-020"
    assert refused(w.rollback, sid) == "PU-020"


def test_rollback_never_undoes_a_newer_move():
    w, sid = _running()
    w.rollback(sid)
    real = w.mover.current_version

    def moved_on_after_the_check(tenant, country):  # a newer move lands between the check and the mover call
        v = real(tenant, country)
        if tenant == "tenant-c1":
            w.mover.pins["tenant-c1"] = "0.4.0"
        return v

    w.mover.current_version = moved_on_after_the_check
    s = w.advance(sid)["schedule"]
    assert w.mover.pins["tenant-c1"] == "0.4.0"  # the mover's expected-version guard refused it
    assert s["moves"]["tenant-c1"]["status"] == "rollback_failed" and s["state"] == "held"
    assert all(c["expected"] == "0.3.0" for c in w.mover.calls if c["op"] == "rollback")
    w.mover.current_version = real
    w.release(sid)
    s = w.advance(sid)["schedule"]  # the next attempt sees the newer pin and ends as superseded
    assert s["moves"]["tenant-c1"]["status"] == "rollback_superseded" and s["state"] == "rolled_back"
