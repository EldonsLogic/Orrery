"""PLT-048: staff change apply recovery. A request left `applying` (store failure, process stop) is reclaimed by
the next approver after a short lease and re-applied (the apply is idempotent and writes the change and its
`applied` mark in one transaction); a change whose mark is confirmed late records and notifies without a deny;
reclaiming never re-applies a change already applied, even after a later unlink or un-found. Unrestricted staff
fields (`verified_channels`) get a real compare-and-set against the row the caller read, and the staff factor flag
is derived inside the write. Synthetic data only."""
import dataclasses

import pytest
from test_plt034 import Roles, admin_world, code, second_admin, staff

from identity import Channel, IdentityError, StaffChangeStatus, StaffIdentity
from identity.repository import AUDITED
from identity.service import STAFF_CHANGE_LEASE


def third_admin(w):
    staff(w, "s-admin3")
    w.idn.staff_roles = Roles({s: frozenset({"platform_admin"}) for s in ("s-admin", "s-admin2", "s-admin3")})
    return w.staff_claims("s-admin3")


def stranded(w, cid, by="s-admin2"):
    """The approver claimed the request, then its process stopped: the row stays applying."""
    c = w.repo.transition_change(cid, StaffChangeStatus.PENDING,
                                 {"status": StaffChangeStatus.APPLYING, "claimed_by": by,
                                  "claimed_at": w.clock()})
    assert c is not None
    return c


def status(w, cid):
    return w.repo.get_change(cid).status


# -- lease reclaim -------------------------------------------------------------
def test_stranded_request_is_reclaimed_after_the_lease(w):
    admin = admin_world(w)
    third = third_admin(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    stranded(w, cid)
    assert code(lambda: w.idn.approve_staff_change(third, cid)) == "IDN-073"  # lease still live
    assert w.idn.linked_staff_ids("s-2") == frozenset()
    w.clock.advance(STAFF_CHANGE_LEASE)
    w.idn.approve_staff_change(w.staff_claims("s-admin3"), cid)
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-3"})
    assert status(w, cid) is StaffChangeStatus.APPLIED
    assert w.repo.get_change(cid).approved_by == "s-admin3"
    assert any(e.action == "staff.change.reclaimed" for e in w.audit.events())


def test_lease_is_short(w):
    assert 0 < STAFF_CHANGE_LEASE <= 300


def test_reclaim_reruns_every_approver_check(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    stranded(w, cid)
    w.clock.advance(STAFF_CHANGE_LEASE)
    # the requester cannot use a stranded request to approve their own change
    assert code(lambda: w.idn.approve_staff_change(w.staff_claims("s-admin"), cid)) == "IDN-071"
    assert status(w, cid) is StaffChangeStatus.APPLYING


def test_expired_request_is_not_reclaimed(w):
    admin = admin_world(w)
    third_admin(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    stranded(w, cid)
    w.clock.advance(24 * 3600 + 1)
    assert code(lambda: w.idn.approve_staff_change(w.staff_claims("s-admin3"), cid)) == "IDN-073"
    assert not w.repo.get_staff("s-2").founder


def test_store_failure_that_cannot_revert_is_reclaimed_later(w):
    admin = admin_world(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    real_apply, real_transition = w.repo.apply_staff_change, w.repo.transition_change

    def apply_down(*a, **k):
        raise RuntimeError("store down")

    def revert_down(change_id, from_status, changes, expect=None):
        if changes.get("status") is StaffChangeStatus.PENDING:
            raise RuntimeError("store down")
        return real_transition(change_id, from_status, changes, expect)

    w.repo.apply_staff_change, w.repo.transition_change = apply_down, revert_down
    with pytest.raises(RuntimeError):
        w.idn.approve_staff_change(second_admin(w), cid)
    w.repo.apply_staff_change, w.repo.transition_change = real_apply, real_transition
    assert status(w, cid) is StaffChangeStatus.APPLYING and not w.repo.get_staff("s-2").founder
    w.clock.advance(STAFF_CHANGE_LEASE)
    w.idn.approve_staff_change(w.staff_claims("s-admin2"), cid)  # the same approver may retry
    assert w.repo.get_staff("s-2").founder and status(w, cid) is StaffChangeStatus.APPLIED


def test_reapply_is_idempotent(w):
    # the link already exists (applied by another request); the reclaimed request applies it again harmlessly
    admin = admin_world(w)
    third = third_admin(w)
    first = w.idn.request_staff_link(admin, "s-2", "s-3")
    again = w.idn.request_staff_link(admin, "s-2", "s-3")
    stranded(w, again)
    w.idn.approve_staff_change(third, first)
    w.clock.advance(STAFF_CHANGE_LEASE)
    w.idn.approve_staff_change(second_admin(w), again)
    assert w.idn.linked_staff_ids("s-2") == frozenset({"s-3"})
    assert w.idn.linked_staff_ids("s-3") == frozenset({"s-2"})
    assert status(w, again) is StaffChangeStatus.APPLIED


def test_late_writer_after_a_reclaim_applies_nothing(w):
    admin = admin_world(w)
    third = third_admin(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    old = stranded(w, cid)
    w.clock.advance(STAFF_CHANGE_LEASE)
    w.idn.approve_staff_change(third, cid)
    # un-found, then the stranded first approver's process wakes and tries to write
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-3"), founder=True), AUDITED)
    unf = w.idn.request_founder_change(admin, "s-2", False)
    w.idn.approve_staff_change(w.staff_claims("s-3"), unf)
    assert not w.repo.get_staff("s-2").founder
    assert w.repo.apply_staff_change(old, "s-admin2", AUDITED) is None
    assert not w.repo.get_staff("s-2").founder


# -- applied, mark confirmed late -----------------------------------------------
class CommitThenRaise:
    """The store committed the apply and its mark, then the call failed (lost reply)."""

    def __init__(self, repo):
        self.real = repo.apply_staff_change

    def __call__(self, *a, **k):
        self.real(*a, **k)
        raise RuntimeError("connection lost after commit")


def test_applied_change_with_a_lost_reply_records_and_notifies_without_deny(w):
    admin = admin_world(w)
    sent = []
    w.idn.notifier = sent.append
    cid = w.idn.request_founder_change(admin, "s-2", True)
    real = w.repo.apply_staff_change
    w.repo.apply_staff_change = CommitThenRaise(w.repo)
    w.idn.approve_staff_change(second_admin(w), cid)  # no raise
    w.repo.apply_staff_change = real
    assert w.repo.get_staff("s-2").founder and status(w, cid) is StaffChangeStatus.APPLIED
    assert any(e.action == "staff.change.applied_late" and e.decision == "allow" for e in w.audit.events())
    assert not any(e.action == "staff.change.approve" and e.decision == "deny" for e in w.audit.events())
    assert not any(e.action == "staff.change.apply_failed" for e in w.audit.events())
    assert [m["event"] for m in sent] == ["requested", "applied"]


def test_applied_change_is_never_reapplied_after_a_later_unlink(w):
    admin = admin_world(w)
    third = third_admin(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    real = w.repo.apply_staff_change
    w.repo.apply_staff_change = CommitThenRaise(w.repo)
    w.idn.approve_staff_change(second_admin(w), cid)
    w.repo.apply_staff_change = real
    unlink = w.idn.request_staff_unlink(admin, "s-2", "s-3")
    w.idn.approve_staff_change(third, unlink)
    w.clock.advance(STAFF_CHANGE_LEASE)
    for sid in ("s-admin2", "s-admin3"):
        assert code(lambda: w.idn.approve_staff_change(w.staff_claims(sid), cid)) == "IDN-073"
    assert w.idn.linked_staff_ids("s-2") == frozenset()


def test_applied_founder_change_is_never_reapplied_after_a_later_unfound(w):
    admin = admin_world(w)
    third_admin(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    real = w.repo.apply_staff_change
    w.repo.apply_staff_change = CommitThenRaise(w.repo)
    w.idn.approve_staff_change(second_admin(w), cid)
    w.repo.apply_staff_change = real
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-3"), founder=True), AUDITED)
    unf = w.idn.request_founder_change(admin, "s-2", False)
    w.idn.approve_staff_change(w.staff_claims("s-3"), unf)
    w.clock.advance(STAFF_CHANGE_LEASE)
    assert code(lambda: w.idn.approve_staff_change(w.staff_claims("s-3"), cid)) == "IDN-073"
    assert not w.repo.get_staff("s-2").founder


def test_apply_and_mark_are_one_write(w):
    # a store that fails the combined write leaves neither the staff change nor the mark
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    w.repo._cas_apply = lambda *a, **k: False
    with pytest.raises(IdentityError):
        w.idn.approve_staff_change(second_admin(w), cid)
    assert w.idn.linked_staff_ids("s-2") == frozenset() and w.idn.linked_staff_ids("s-3") == frozenset()
    assert status(w, cid) is StaffChangeStatus.PENDING


# -- compare-and-set on the row the caller read ----------------------------------
def test_put_staff_compares_against_the_row_the_caller_read(w):
    staff(w, "s-2")
    read = w.repo.get_staff("s-2")
    phone = frozenset({Channel("phone", "+10000000001")})
    w.repo.put_staff(dataclasses.replace(read, verified_channels=phone), expected=read)
    # a second writer still holding the old row cannot overwrite the channel change
    assert code(lambda: w.repo.put_staff(dataclasses.replace(read, display_name="x"), expected=read)) == "IDN-071"
    assert w.repo.get_staff("s-2").verified_channels == phone


def test_put_staff_on_an_existing_row_needs_the_row_read(w):
    staff(w, "s-2")
    cur = w.repo.get_staff("s-2")
    assert code(lambda: w.repo.put_staff(dataclasses.replace(cur, display_name="x"))) == "IDN-071"
    assert w.repo.get_staff("s-2") == cur


def test_put_staff_create_refuses_when_a_row_appeared(w):
    staff(w, "s-2")
    assert code(lambda: w.repo.put_staff(StaffIdentity("s-2", "other"), expected=None)) == "IDN-071"


# -- factor flag derived inside the write ------------------------------------------
def test_staff_mfa_flag_is_derived_inside_the_write(w):
    staff(w, "s-2")
    state = {"active": 1}
    calls = []
    real = w.repo._cas_staff
    fail_once = {"n": 1}

    def cas(expected, new):
        if fail_once["n"]:
            fail_once["n"] = 0
            state["active"] = 0  # a factor was removed between derive and write
            return False
        return real(expected, new)

    def derive():
        calls.append(1)
        return state["active"] > 0

    w.repo._cas_staff = cas
    assert w.repo.set_staff_mfa("s-2", derive) is True
    assert len(calls) == 2 and w.repo.get_staff("s-2").mfa_enrolled is False


def test_staff_mfa_refuses_a_precomputed_flag(w):
    staff(w, "s-2")
    assert code(lambda: w.repo.set_staff_mfa("s-2", True)) == "IDN-071"

    def bad():
        return "yes"
    assert code(lambda: w.repo.set_staff_mfa("s-2", bad)) == "IDN-071"
