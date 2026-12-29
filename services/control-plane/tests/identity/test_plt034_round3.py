"""Partner round 3 on PR #473 (PLT-034): staff writes race with revocation, the
kind check shares one audit decision, missing staff fails closed, and a staff
change is audited before it applies."""

import dataclasses

import pytest

from identity import IdentityError, PrincipalKind
from identity.repository import AUDITED, InMemoryRepository

from test_plt034 import admin_world, code, second_admin, service, staff, workload


def reason(fn):
    with pytest.raises(IdentityError) as e:
        fn()
    return e.value.code, e.value.reason


def _swap_repo(w, cls):
    racing = cls()
    racing.__dict__.update(w.repo.__dict__)
    w.repo = w.idn.repo = racing
    return racing


# -- High 2: whole-row writes against revocation ------------------------------
def test_stale_row_cannot_undo_a_revocation(w):
    staff(w, "s-2")
    stale = w.repo.get_staff("s-2")
    w.repo.bump_staff_session("s-2", None)
    assert w.repo.get_staff("s-2").session_version == stale.session_version + 1
    assert code(lambda: w.repo.put_staff(dataclasses.replace(stale, display_name="x"))) == "IDN-071"
    assert code(lambda: w.repo.put_staff_audited(dataclasses.replace(stale, founder=True), AUDITED)) == "IDN-071"
    assert w.repo.get_staff("s-2").session_version == stale.session_version + 1


class RevokeDuringApply(InMemoryRepository):
    """A revocation of `target` lands once between the writer's read and its write:
    the stored row's session version goes up just before the first write of it."""
    target, armed, fired = None, False, False

    def _race(self, *ids):
        if self.armed and not self.fired and self.target in ids:
            self.fired = True
            cur = self._staff[self.target]
            self._staff[self.target] = dataclasses.replace(cur, session_version=cur.session_version + 1)

    def _store_staff(self, staff):
        self._race(staff.staff_id)
        super()._store_staff(staff)

    def _store_staff_pair(self, first, second):
        self._race(first.staff_id, second.staff_id)
        super()._store_staff_pair(first, second)

    def _cas_staff(self, expected, new):
        self._race(new.staff_id)
        return super()._cas_staff(expected, new)

    def _cas_staff_pair(self, exp_a, new_a, exp_b, new_b):
        self._race(new_a.staff_id, new_b.staff_id)
        return super()._cas_staff_pair(exp_a, new_a, exp_b, new_b)

    def _cas_apply(self, writes, exp_change, new_change):
        self._race(*(new.staff_id for _, new in writes))
        return super()._cas_apply(writes, exp_change, new_change)


def test_founder_apply_racing_a_revocation_keeps_both(w):
    admin = admin_world(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    racing = _swap_repo(w, RevokeDuringApply)
    before = racing.get_staff("s-2").session_version
    racing.target, racing.armed = "s-2", True
    w.idn.approve_staff_change(second_admin(w), cid)
    row = racing.get_staff("s-2")
    assert racing.fired and row.founder is True and row.session_version == before + 1


def test_link_apply_racing_a_revocation_keeps_both(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    racing = _swap_repo(w, RevokeDuringApply)
    before = racing.get_staff("s-3").session_version
    racing.target, racing.armed = "s-3", True
    w.idn.approve_staff_change(second_admin(w), cid)
    assert racing.fired
    assert racing.get_staff("s-3").session_version == before + 1
    assert racing.get_staff("s-3").linked_staff_ids == frozenset({"s-2"})
    assert racing.get_staff("s-2").linked_staff_ids == frozenset({"s-3"})


def test_revocation_racing_another_revocation_counts_both(w):
    admin_world(w)
    racing = _swap_repo(w, RevokeDuringApply)
    before = racing.get_staff("s-2").session_version
    racing.target, racing.armed = "s-2", True
    w.repo.bump_staff_session("s-2", None)
    assert racing.fired and racing.get_staff("s-2").session_version == before + 2


# -- Medium 1: one audit decision for a wrong-kind token ----------------------
def test_wrong_kind_token_writes_no_allow(w):
    service(w)
    tok = w.idn.issue_service_token("svc-1", workload=workload(w=w), auth_time=w.clock()).access_token
    n = len(w.audit.events())
    assert code(lambda: w.idn.verify_staff_human_token(tok)) == "IDN-070"
    new = [e for e in w.audit.events()[n:] if e.action == "token.verify"]
    assert [e.decision for e in new] == ["deny"]


def test_wrong_kind_human_token_on_service_route_writes_no_allow(w):
    service(w)
    tok = w.idn.issue_staff_token("s-1", mfa_satisfied=True, auth_time=w.clock()).access_token
    n = len(w.audit.events())
    assert code(lambda: w.idn.verify_service_token(tok)) == "IDN-070"
    assert [e.decision for e in w.audit.events()[n:] if e.action == "token.verify"] == ["deny"]


# -- Medium 2: roles of a missing staff record fail closed --------------------
def test_staff_roles_of_missing_staff_fails_closed(w):
    admin_world(w)
    w.idn.staff_roles.table["s-ghost"] = frozenset({"platform_admin"})
    assert reason(lambda: w.idn.staff_roles_of("s-ghost")) == ("IDN-071", "staff_record_missing")


# -- Medium 3: audited before applied, with the transition ---------------------
class FailingApplyAudit:
    def __init__(self, inner):
        self.inner = inner

    def record(self, **kw):
        if kw["action"] == "staff.change.apply_intent":
            raise RuntimeError("audit store down")
        return self.inner.record(**kw)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def test_change_is_not_applied_when_its_audit_cannot_be_written(w):
    admin = admin_world(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    real = w.idn.audit
    w.idn.audit = FailingApplyAudit(real)
    with pytest.raises(RuntimeError):
        w.idn.approve_staff_change(second_admin(w), cid)
    w.idn.audit = real
    assert not w.repo.get_staff("s-2").founder
    w.idn.approve_staff_change(second_admin(w), cid)  # still pending: nothing was spent
    assert w.repo.get_staff("s-2").founder


def test_apply_audit_names_action_parties_and_founder_transition(w):
    admin = admin_world(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    w.idn.approve_staff_change(second_admin(w), cid)
    applied = [e for e in w.audit.events() if e.action == "staff.change.apply_intent"]
    assert len(applied) == 1 and applied[0].decision == "allow"
    d = applied[0].detail
    for part in ("action=founder", "staff_a=s-2", "founder=False->True",
                 "requested_by=s-admin", "approved_by=s-admin2"):
        assert part in d, d
    req = [e for e in w.audit.events() if e.action == "staff.founder.request"]
    assert req and "action=founder" in req[-1].detail


def test_staff_mfa_change_racing_a_revocation_counts_both(w):
    from identity import Realm
    from mfa_helpers import MfaWorld
    m = MfaWorld(w)
    staff(w, "s-2")
    racing = _swap_repo(w, RevokeDuringApply)
    before = racing.get_staff("s-2").session_version
    racing.target, racing.armed = "s-2", True
    m.svc._after_change(Realm.STAFF, "s-2")  # factor set changed: re-derive and end sessions
    row = racing.get_staff("s-2")
    assert racing.fired and row.session_version == before + 2 and row.mfa_enrolled is False


def test_apply_intent_and_failure_are_audited_apart(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    real = w.repo.apply_staff_change
    w.repo.apply_staff_change = lambda *a: (_ for _ in ()).throw(IdentityError("IDN-071", "staff_row_busy"))
    assert code(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == "IDN-071"
    w.repo.apply_staff_change = real
    names = [(e.action, e.decision) for e in w.audit.events() if e.action.startswith("staff.change.apply")]
    assert names == [("staff.change.apply_intent", "allow"), ("staff.change.apply_failed", "deny")]


class DownApplyAudit(FailingApplyAudit):
    """The whole audit store is down for apply records, not only the intent write."""

    def record(self, **kw):
        if kw["action"].startswith("staff.change.apply"):
            raise RuntimeError("audit store down")
        return self.inner.record(**kw)


def test_request_returns_to_pending_when_both_apply_audits_fail(w):
    # Eldon re-check on #473 at 02876fbd: the failure record raised too, so the
    # request stayed APPLYING for good and could not be approved again
    admin = admin_world(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    real = w.idn.audit
    w.idn.audit = DownApplyAudit(real)
    with pytest.raises(RuntimeError):
        w.idn.approve_staff_change(second_admin(w), cid)
    w.idn.audit = real
    assert not w.repo.get_staff("s-2").founder
    w.idn.approve_staff_change(second_admin(w), cid)
    assert w.repo.get_staff("s-2").founder


def test_original_apply_error_is_kept_when_the_failure_audit_raises(w):
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    class FailureRecordDown(FailingApplyAudit):
        def record(self, **kw):
            if kw["action"] == "staff.change.apply_failed":
                raise RuntimeError("audit store down")
            return self.inner.record(**kw)
    w.idn.audit = FailureRecordDown(w.idn.audit)
    w.repo.apply_staff_change = lambda *a: (_ for _ in ()).throw(IdentityError("IDN-071", "staff_row_busy"))
    assert reason(lambda: w.idn.approve_staff_change(second_admin(w), cid)) == ("IDN-071", "staff_row_busy")


def test_intent_detail_keeps_requester_and_approver_within_the_audit_cap(w):
    from identity.audit import MAX_DETAIL
    admin = admin_world(w)
    cid = w.idn.request_staff_link(admin, "s-2", "s-3")
    w.idn.approve_staff_change(second_admin(w), cid)
    e = [x for x in w.audit.events() if x.action == "staff.change.apply_intent"][0]
    assert len(e.detail) <= MAX_DETAIL
    assert "requested_by=s-admin" in e.detail and "approved_by=s-admin2" in e.detail


def test_applied_change_is_not_denied_when_marking_it_applied_fails(w):
    # PLT-048: the apply and its mark are one write; a lost reply after the commit is
    # found applied on re-read and recorded as applied_late
    admin = admin_world(w)
    cid = w.idn.request_founder_change(admin, "s-2", True)
    real = w.repo.apply_staff_change

    def flaky(*a):
        real(*a)
        raise RuntimeError("store down")
    w.repo.apply_staff_change = flaky
    w.idn.approve_staff_change(second_admin(w), cid)  # the change is live: no deny, no raise
    w.repo.apply_staff_change = real
    assert w.repo.get_staff("s-2").founder
    assert any(e.action == "staff.change.applied_late" for e in w.audit.events())
    assert not any(e.action == "staff.change.approve" and e.decision == "deny" for e in w.audit.events())
