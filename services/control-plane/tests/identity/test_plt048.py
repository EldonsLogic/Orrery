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
    # the hand-back failed too: the outcome is unknown, not a failure (PR #636 review item 1)
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-074"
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
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-3"), founder=True), AUDITED, expected=w.repo.get_staff("s-3"))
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
    w.repo.put_staff_audited(dataclasses.replace(w.repo.get_staff("s-3"), founder=True), AUDITED, expected=w.repo.get_staff("s-3"))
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


# -- review of #636 (Eldon line-by-line) --------------------------------------------
class CommitThenStoreDown:
    """The apply committed, then the reply and every later change-row call failed (one outage)."""

    def __init__(self, w):
        self.w = w
        self.real_apply, self.real_get, self.real_tr = (w.repo.apply_staff_change, w.repo.get_change,
                                                        w.repo.transition_change)

    def __enter__(self):
        def apply(*a, **k):
            self.real_apply(*a, **k)
            self.w.repo.get_change = self.down
            self.w.repo.transition_change = self.down
            raise RuntimeError("connection lost after commit")
        self.w.repo.apply_staff_change = apply
        return self

    @staticmethod
    def down(*a, **k):
        raise RuntimeError("store down")

    def __exit__(self, *exc):
        self.w.repo.apply_staff_change, self.w.repo.get_change, self.w.repo.transition_change = (
            self.real_apply, self.real_get, self.real_tr)


def test_unknown_outcome_is_not_recorded_as_a_failure_and_settles_later(w):
    # item 1 (blocking): apply committed, the re-read and the hand-back both fail
    admin = admin_world(w)
    third = third_admin(w)
    sent = []
    w.idn.notifier = sent.append
    cid = w.idn.request_founder_change(admin, "s-2", True)
    with CommitThenStoreDown(w):
        assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-074"
    actions = [(e.action, e.decision) for e in w.audit.events()]
    assert ("staff.change.apply_outcome_unknown", "allow") in actions
    assert not any(a == "staff.change.apply_failed" for a, _ in actions)
    assert ("staff.change.approve", "deny") not in actions
    assert w.repo.get_staff("s-2").founder and [m["event"] for m in sent] == ["requested"]
    # the next approve call finds it applied with no applied record: records and notifies once,
    # then answers IDN-073 (the request is no longer open; delta review N2)
    assert code(lambda: w.idn.approve_staff_change(third, cid)) == "IDN-073"
    assert [e.action for e in w.audit.events()].count("staff.change.applied_late") == 1
    assert [m["event"] for m in sent] == ["requested", "applied"]
    assert code(lambda: w.idn.approve_staff_change(w.staff_claims("s-admin3"), cid)) == "IDN-073"
    assert [m["event"] for m in sent] == ["requested", "applied"]


def test_failure_is_recorded_only_after_the_hand_back(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    order = []
    real_tr = w.repo.transition_change

    def tr(change_id, from_status, changes, expect=None):
        out = real_tr(change_id, from_status, changes, expect)
        if changes.get("status") is StaffChangeStatus.PENDING:
            order.append("hand_back")
        return out
    real_rec = w.idn.audit.record

    def rec(**kw):
        if kw["action"] == "staff.change.apply_failed":
            order.append("apply_failed")
        return real_rec(**kw)
    w.repo.transition_change, w.idn.audit.record = tr, rec
    w.repo.apply_staff_change = lambda *a: (_ for _ in ()).throw(RuntimeError("down"))
    with pytest.raises(RuntimeError):
        w.idn.approve_staff_change(second_admin(w), cid)
    assert order == ["hand_back", "apply_failed"]


def test_interrupt_after_commit_is_recorded_notified_and_reraised(w):
    # item 2: a shutdown signal in the window after the commit is not swallowed
    admin = admin_world(w)
    sent = []
    w.idn.notifier = sent.append
    cid = w.idn.request_founder_change(admin, "s-2", True)
    real = w.repo.apply_staff_change

    def apply(*a):
        real(*a)
        raise KeyboardInterrupt
    w.repo.apply_staff_change = apply
    with pytest.raises(KeyboardInterrupt):
        w.idn.approve_staff_change(second_admin(w), cid)
    assert w.repo.get_staff("s-2").founder
    assert any(e.action == "staff.change.applied_late" for e in w.audit.events())
    assert [m["event"] for m in sent] == ["requested", "applied"]


def test_audited_writes_compare_against_the_row_the_caller_read(w):
    # item 3: put_staff_audited and put_staff_pair take the caller's row too
    staff(w, "s-2")
    staff(w, "s-3")
    read = w.repo.get_staff("s-2")
    phone = frozenset({Channel("phone", "+10000000002")})
    w.repo.put_staff(dataclasses.replace(read, verified_channels=phone), expected=read)
    assert code(lambda: w.repo.put_staff_audited(dataclasses.replace(read, founder=True), AUDITED,
                                                 expected=read)) == "IDN-071"
    assert code(lambda: w.repo.put_staff_audited(dataclasses.replace(read, founder=True), AUDITED)) == "IDN-071"
    b = w.repo.get_staff("s-3")
    la = dataclasses.replace(read, linked_staff_ids=frozenset({"s-3"}))
    lb = dataclasses.replace(b, linked_staff_ids=frozenset({"s-2"}))
    assert code(lambda: w.repo.put_staff_pair(la, lb, AUDITED, expected=(read, b))) == "IDN-071"
    assert code(lambda: w.repo.put_staff_pair(la, lb, AUDITED)) == "IDN-071"
    assert w.repo.get_staff("s-2").verified_channels == phone and not w.repo.get_staff("s-2").founder


def test_claim_carries_a_random_id(w):
    # item 4: two claims by the same approver in the same second differ
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    claims = []
    real = w.repo.apply_staff_change

    def capture(claimed, *a):
        claims.append(claimed)
        raise RuntimeError("down")
    w.repo.apply_staff_change = capture
    for _ in range(2):
        with pytest.raises(RuntimeError):
            w.idn.approve_staff_change(second_admin(w), cid)
    w.repo.apply_staff_change = real
    a, b = claims
    assert (a.claimed_by, a.claimed_at) == (b.claimed_by, b.claimed_at)
    assert a.claim_id and b.claim_id and a.claim_id != b.claim_id
    assert w.repo.apply_staff_change(a, "s-admin2", AUDITED) is None  # an old try's late write misses


def test_applying_without_a_claim_time_is_never_reclaimed(w):
    # item 5
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    w.repo.transition_change(cid, StaffChangeStatus.PENDING, {"status": StaffChangeStatus.APPLYING})
    w.clock.advance(STAFF_CHANGE_LEASE * 10)
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-073"
    assert w.idn.linked_staff_ids("s-2") == frozenset()


def test_applied_is_terminal_in_the_repository(w):
    # item 9
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    w.idn.approve_staff_change(second_admin(w), cid)
    for target in (StaffChangeStatus.PENDING, StaffChangeStatus.APPLYING):
        assert w.repo.transition_change(cid, StaffChangeStatus.APPLIED, {"status": target}) is None
    assert status(w, cid) is StaffChangeStatus.APPLIED


# -- delta review of #636 at 4324ff66 (Eldon line-by-line, N1 to N5) -------------------
def unknown_outcome(w, admin, sent):
    cid = w.idn.request_founder_change(admin, "s-2", True)
    with CommitThenStoreDown(w):
        assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-074"
    assert w.repo.get_change(cid).notice_pending is True
    return cid


def test_n1_lost_reply_and_clear_error_still_records_and_notifies(w):
    admin = admin_world(w)
    sent = []
    w.idn.notifier = sent.append
    cid = w.idn.request_founder_change(admin, "s-2", True)
    real_apply, real_tr = w.repo.apply_staff_change, w.repo.transition_change

    def apply(*a):
        real_apply(*a)
        raise RuntimeError("reply lost")

    def tr(change_id, from_status, changes, expect=None):
        if changes.get("notice_pending") is False:
            raise RuntimeError("store down")
        return real_tr(change_id, from_status, changes, expect)
    w.repo.apply_staff_change, w.repo.transition_change = apply, tr
    # never plain success with nothing recorded: it records, notifies and answers IDN-074
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-074"
    w.repo.apply_staff_change, w.repo.transition_change = real_apply, real_tr
    assert any(e.action == "staff.change.applied_late" for e in w.audit.events())
    assert [m["event"] for m in sent] == ["requested", "applied"]
    assert w.repo.get_change(cid).notice_pending is True  # cleared last, so a later call repeats it


def test_n2_requester_cannot_settle_and_settle_names_both(w):
    admin = admin_world(w)
    third = third_admin(w)
    sent = []
    w.idn.notifier = sent.append
    cid = unknown_outcome(w, admin, sent)
    n = len(w.audit.events())
    assert code(lambda: w.idn.approve_staff_change(w.staff_claims("s-admin"), cid)) == "IDN-071"
    assert not any(e.action == "staff.change.applied_late" for e in w.audit.events()[n:])
    assert code(lambda: w.idn.approve_staff_change(third, cid)) == "IDN-073"
    late = [e for e in w.audit.events() if e.action == "staff.change.applied_late"]
    assert len(late) == 1 and "approved_by=s-admin2" in late[0].detail and "settled_by=s-admin3" in late[0].detail
    assert not any(e.action == "staff.change.approve" and e.decision == "allow" for e in w.audit.events()[n:])


def test_n2_notice_and_clear_happen_inside_the_lock(w):
    import threading
    admin = admin_world(w)
    third_admin(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    results, threads, sent = [], [], []

    def second():
        try:
            w.idn.approve_staff_change(w.staff_claims("s-admin3"), cid)
            results.append("ok")
        except IdentityError as e:
            results.append(e.code)

    def notifier(msg):
        sent.append(msg["event"])
        if msg["event"] == "applied" and not threads:
            t = threading.Thread(target=second)
            threads.append(t)
            t.start()
            t.join(0.2)  # the second call waits on the apply lock
    w.idn.notifier = notifier
    w.idn.approve_staff_change(second_admin(w), cid)
    threads[0].join()
    assert results == ["IDN-073"] and sent == ["applied"]
    assert not any(e.action == "staff.change.applied_late" for e in w.audit.events())


def test_n3_flag_is_cleared_only_after_the_record_is_written(w):
    admin = admin_world(w)
    third = third_admin(w)
    sent = []
    w.idn.notifier = sent.append
    cid = unknown_outcome(w, admin, sent)
    real = w.idn.audit.record

    def rec(**kw):
        if kw["action"] == "staff.change.applied_late":
            raise RuntimeError("audit store down")
        return real(**kw)
    w.idn.audit.record = rec
    assert code(lambda: w.idn.approve_staff_change(third, cid)) == "IDN-074"
    w.idn.audit.record = real
    assert w.repo.get_change(cid).notice_pending is True
    assert code(lambda: w.idn.approve_staff_change(w.staff_claims("s-admin3"), cid)) == "IDN-073"
    assert [e.action for e in w.audit.events()].count("staff.change.applied_late") == 1
    assert w.repo.get_change(cid).notice_pending is False


def test_n4_known_not_applied_is_a_failure_not_unknown(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")

    def apply(claimed, *a):
        # another process took the claim over, then this call failed: it wrote nothing
        w.repo.transition_change(cid, StaffChangeStatus.APPLYING,
                                 {"status": StaffChangeStatus.APPLYING, "claim_id": "other"})
        raise RuntimeError("down")
    w.repo.apply_staff_change = apply
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-073"
    actions = [e.action for e in w.audit.events()]
    assert "staff.change.apply_failed" in actions and "staff.change.apply_outcome_unknown" not in actions


def test_n5_applied_row_only_clears_its_notice(w):
    admin = admin_world(w)
    sent = []
    cid = unknown_outcome(w, admin, sent)
    A = StaffChangeStatus.APPLIED
    for changes in ({"status": A, "approved_by": "s-x"}, {"status": A, "claim_id": "x"},
                    {"status": A, "claimed_by": "s-x"}, {"status": A, "notice_pending": True}):
        assert w.repo.transition_change(cid, A, changes) is None
    assert w.repo.transition_change(cid, A, {"status": A, "notice_pending": False}) is not None
    assert w.repo.transition_change(cid, A, {"status": A, "notice_pending": True}) is None


def test_staff_change_approver_counts_linked_person_channels(w):
    # delta review open point: the staff-change gate uses the same rule as the other two gates
    from identity import Person
    admin_world(w)
    third = third_admin(w)
    ch = Channel("email", "same@example.test")
    w.repo.put_person(Person("p-1", "p-1", frozenset({ch})))
    cur = w.repo.get_staff("s-admin2")
    w.repo._store_staff(dataclasses.replace(cur, linked_person_ids=frozenset({"p-1"})))
    cur = w.repo.get_staff("s-admin")
    w.repo.put_staff(dataclasses.replace(cur, verified_channels=frozenset({ch})), expected=cur)
    cid = w.idn.request_staff_link(w.staff_claims("s-admin"), "s-2", "s-3")
    assert code(lambda: w.idn.approve_staff_change(w.staff_claims("s-admin2"), cid)) == "IDN-071"
    w.idn.approve_staff_change(third, cid)
