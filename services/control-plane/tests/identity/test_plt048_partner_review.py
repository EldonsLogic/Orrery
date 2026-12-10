"""PLT-048: fixes for the partner's review of PR #636 (H1, M1, M2, L1, L2, L5). Once a change is applied
the approve call never writes a deny; the applied record is written inside the apply lock before
`notice_pending` is cleared; a failed founder notice keeps the flag set; the repository keeps `applied`
reachable only through the apply write; an applied change answers IDN-076. Synthetic data only."""
import dataclasses
import threading

import pytest
from test_plt034 import admin_world, code, second_admin
from test_plt048 import third_admin, unknown_outcome

from identity import IdentityError, StaffChangeStatus
from identity.errors import MESSAGES, PUBLIC_TEXT


def events(w, action, decision=None):
    return [e for e in w.audit.events() if e.action == action and decision in (None, e.decision)]


def fail_once(w, action, decision="allow"):
    real = w.idn.audit.record
    left = {"n": 1}

    def rec(**kw):
        if kw["action"] == action and kw["decision"] == decision and left["n"]:
            left["n"] = 0
            raise RuntimeError("audit store down")
        return real(**kw)
    w.idn.audit.record = rec


# -- H1: applied record before the flag is cleared --------------------------------------
def test_happy_path_writes_one_approve_allow_inside_the_lock(w):
    admin = admin_world(w)
    sent = []
    w.idn.notifier = sent.append
    cid = w.idn.request_founder_change(admin, "s-2", True)
    w.idn.approve_staff_change(second_admin(w), cid)
    assert len(events(w, "staff.change.approve", "allow")) == 1
    assert not events(w, "staff.change.approve", "deny")
    assert w.repo.get_change(cid).notice_pending is False
    assert [m["event"] for m in sent] == ["requested", "applied"]


def test_applied_record_failure_keeps_the_flag_and_is_never_a_deny(w):
    admin = admin_world(w)
    third = third_admin(w)
    sent = []
    w.idn.notifier = sent.append
    cid = w.idn.request_founder_change(admin, "s-2", True)
    fail_once(w, "staff.change.approve")
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-074"
    assert w.repo.get_staff("s-2").founder
    assert w.repo.get_change(cid).notice_pending is True
    assert not events(w, "staff.change.approve")
    # the next eligible call settles: one applied_late, one notice, flag cleared
    assert code(lambda: w.idn.approve_staff_change(third, cid)) == "IDN-076"
    assert len(events(w, "staff.change.applied_late")) == 1
    assert [m["event"] for m in sent].count("applied") == 1
    assert w.repo.get_change(cid).notice_pending is False
    assert not events(w, "staff.change.approve", "deny")


def test_no_error_after_the_apply_reaches_the_deny_record(w):
    # the notice failure record itself cannot be written: still no approve deny
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")

    def boom(_):
        raise RuntimeError("send failed")
    w.idn.notifier = boom
    fail_once(w, "staff.change.notify", "deny")
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-074"
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-3"})
    assert not events(w, "staff.change.approve", "deny")
    assert w.repo.get_change(cid).notice_pending is True


# -- M1: apply returns None for a change this claim applied -------------------------------
def test_apply_that_ran_twice_is_settled_as_applied(w):
    admin = admin_world(w)
    sent = []
    w.idn.notifier = sent.append
    cid = w.idn.request_founder_change(admin, "s-2", True)
    real = w.repo.apply_staff_change

    def twice(*a, **k):
        real(*a, **k)  # committed, reply lost, the store retried
        return real(*a, **k)
    w.repo.apply_staff_change = twice
    w.idn.approve_staff_change(second_admin(w), cid)
    w.repo.apply_staff_change = real
    assert w.repo.get_staff("s-2").founder
    assert len(events(w, "staff.change.approve", "allow")) == 1
    assert not events(w, "staff.change.approve", "deny")
    assert [m["event"] for m in sent] == ["requested", "applied"]
    assert w.repo.get_change(cid).notice_pending is False


def test_apply_returning_none_under_another_claim_is_still_refused(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")

    def taken(claimed, *a):
        w.repo.transition_change(cid, StaffChangeStatus.APPLYING,
                                 {"status": StaffChangeStatus.APPLYING, "claim_id": "other"})
        return None
    w.repo.apply_staff_change = taken
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-073"
    assert w.idn.linked_staff_ids("s-2") == frozenset()


# -- M2: a failed founder notice keeps the flag ------------------------------------------
def test_failed_notice_keeps_the_flag_and_is_repeated(w):
    admin = admin_world(w)
    third = third_admin(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    sent = []
    w.idn.notifier = lambda m: (_ for _ in ()).throw(RuntimeError("send failed"))
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-074"
    assert w.repo.get_staff("s-2").founder and w.repo.get_change(cid).notice_pending is True
    assert len(events(w, "staff.change.approve", "allow")) == 1
    w.idn.notifier = sent.append
    assert code(lambda: w.idn.approve_staff_change(third, cid)) == "IDN-076"
    assert [m["event"] for m in sent] == ["applied"]
    assert w.repo.get_change(cid).notice_pending is False


def test_failed_notice_during_a_settle_keeps_the_flag(w):
    admin = admin_world(w)
    third = third_admin(w)
    sent = []
    w.idn.notifier = sent.append
    cid = unknown_outcome(w, admin, sent)
    w.idn.notifier = lambda m: (_ for _ in ()).throw(RuntimeError("send failed"))
    assert code(lambda: w.idn.approve_staff_change(third, cid)) == "IDN-074"
    assert w.repo.get_change(cid).notice_pending is True
    w.idn.notifier = sent.append
    assert code(lambda: w.idn.approve_staff_change(third, cid)) == "IDN-076"
    assert [m["event"] for m in sent] == ["requested", "applied"]
    assert w.repo.get_change(cid).notice_pending is False


# -- L1: applied only through the apply write ------------------------------------------
def test_transition_cannot_mark_a_change_applied(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    assert w.repo.transition_change(cid, StaffChangeStatus.PENDING,
                                    {"status": StaffChangeStatus.APPLIED}) is None
    w.repo.transition_change(cid, StaffChangeStatus.PENDING,
                             {"status": StaffChangeStatus.APPLYING, "claimed_by": "s-x"})
    assert w.repo.transition_change(cid, StaffChangeStatus.APPLYING,
                                    {"status": StaffChangeStatus.APPLIED}) is None
    assert w.repo.get_change(cid).status is StaffChangeStatus.APPLYING


def test_put_change_refuses_an_existing_id(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    w.idn.approve_staff_change(second_admin(w), cid)
    applied = w.repo.get_change(cid)
    with pytest.raises(IdentityError):
        w.repo.put_change(dataclasses.replace(applied, status=StaffChangeStatus.PENDING))
    assert w.repo.get_change(cid) == applied


# -- L2: an applied change has its own answer -------------------------------------------
def test_applied_change_answers_already_applied(w):
    admin = admin_world(w)
    third = third_admin(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    w.idn.approve_staff_change(second_admin(w), cid)
    assert code(lambda: w.idn.approve_staff_change(third, cid)) == "IDN-076"
    assert "IDN-076" in MESSAGES and "already" in PUBLIC_TEXT["IDN-076"]
    assert "new request" not in PUBLIC_TEXT["IDN-076"]


# -- L5: two approvers race on one change with real threads --------------------------------
def test_two_approvers_race_on_one_change(w):
    admin = admin_world(w)
    third_admin(w)
    sent = []
    w.idn.notifier = sent.append
    for i in range(40):
        a, b = ("s-2", "s-3") if i % 2 == 0 else ("s-3", "s-2")
        cid = (w.idn.request_staff_link if i % 4 < 2 else w.idn.request_staff_unlink)(admin, a, b)
        gate = threading.Barrier(2)
        results = []

        def go(sid):
            claims = w.staff_claims(sid)
            gate.wait()
            try:
                w.idn.approve_staff_change(claims, cid)
                results.append("ok")
            except IdentityError as e:
                results.append(e.code)
        ts = [threading.Thread(target=go, args=(s,)) for s in ("s-admin2", "s-admin3")]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert sorted(results) == ["IDN-076", "ok"], results
        allows = [e for e in events(w, "staff.change.approve", "allow") if e.detail == cid]
        assert len(allows) == 1
        assert sum(1 for m in sent if m["event"] == "applied" and m["change_id"] == cid) == 1
        assert w.repo.get_change(cid).notice_pending is False
