"""SEC-026 slice 2: ADR-0047 N2 (field-only session bump), N5 (factor change that
fails half-way still ends sessions; repair before issue), F2 (single-use,
action-bound step-up grant) and F4 (notices on lockout and factor change)."""

import hashlib
from dataclasses import replace

import pytest

from identity import IdentityError, InMemoryRepository, Realm, RoleInfo, StaffIdentity
from identity.bindings import ROLE_GRANT, role_change_digest
from identity.models import MembershipStatus
from identity.mfa import MfaService, totp
from mfa_helpers import FAST, MfaWorld


def code(fn):
    with pytest.raises(IdentityError) as exc:
        fn()
    return exc.value.code


@pytest.fixture
def m(w):
    return MfaWorld(w)


def enrolled(m, pid="p-clerk"):
    fid, _ = m.enrol_customer(pid)
    m.w.clock.advance(totp.PERIOD)
    return fid, m.passwords.set("customer", pid)


def signed_in(m, fid, pw, pid="p-clerk"):
    pair = m.svc.sign_in(Realm.CUSTOMER, pid, pw, m.code(fid), tenant_id="t-a", source="ip-1")
    return pair, m.w.idn.verify_customer_token(pair.access_token, "t-a")


class RaceOnce(InMemoryRepository):
    """Runs `hook(row)` once, right after a get_membership or get_person read
    returns, to interleave a concurrent writer between a read and its write."""

    member_hook = None
    person_hook = None

    def get_membership(self, person_id, tenant_id):
        row = super().get_membership(person_id, tenant_id)
        hook, self.member_hook = self.member_hook, None
        if hook and row is not None:
            hook(row)
        return row

    def get_person(self, person_id):
        row = super().get_person(person_id)
        hook, self.person_hook = self.person_hook, None
        if hook and row is not None:
            hook(row)
        return row


def racing(w):
    w.repo.__class__ = RaceOnce
    return w.repo


# -- N2: the session bump changes only the session version, on the current row ----
@pytest.mark.parametrize("revoke", [
    lambda w: w.repo.bump_membership_session("p-clerk", "t-a"),
    lambda w: w.idn._end_person_sessions("p-clerk"),
])
def test_session_bump_keeps_a_concurrent_suspension(w, revoke):
    repo = racing(w)
    before = repo.get_membership("p-clerk", "t-a").session_version
    repo.member_hook = lambda row: InMemoryRepository._store_membership(
        repo, replace(row, status=MembershipStatus.SUSPENDED))
    revoke(w)
    after = repo.get_membership("p-clerk", "t-a")
    assert after.status is MembershipStatus.SUSPENDED
    assert after.session_version > before


def test_suspension_bump_keeps_a_concurrent_session_bump(w):
    repo = racing(w)
    before = repo.get_membership("p-clerk", "t-a").session_version
    repo.member_hook = lambda row: InMemoryRepository._store_membership(
        repo, replace(row, session_version=row.session_version + 5))
    w.repo.bump_membership_session("p-clerk", "t-a", status=MembershipStatus.SUSPENDED)
    after = repo.get_membership("p-clerk", "t-a")
    assert after.status is MembershipStatus.SUSPENDED
    assert after.session_version == before + 6  # never down, never a lost bump


def test_mfa_flag_write_keeps_a_concurrent_deactivation(m):
    enrolled(m)
    repo = racing(m.w)
    repo._store_person(replace(repo.get_person("p-clerk"), mfa_enrolled=False))
    repo.person_hook = lambda row: InMemoryRepository._store_person(repo, replace(row, active=False))
    m.svc._after_change(Realm.CUSTOMER, "p-clerk")
    p = repo.get_person("p-clerk")
    assert p.active is False and p.mfa_enrolled is True


# -- N5: a factor change that fails after the write still ends every session -------
def _break_flag_write(w):
    def boom(*a, **k):
        raise RuntimeError("store down")
    w.repo.put_person = boom          # the flag write before this slice
    w.repo.set_person_mfa = boom      # the field-only flag write (N2)


def test_failed_follow_up_after_removal_still_ends_old_sessions(m):
    fid, pw = enrolled(m)
    pair, claims = signed_in(m, fid, pw)
    _break_flag_write(m.w)
    assert code(lambda: m.svc.remove_factor(claims, fid)) == "IDN-064"
    assert m.factors.get_factor(fid) is None  # the write itself happened
    assert code(lambda: m.w.idn.verify_customer_token(pair.access_token, "t-a")) == "IDN-009"
    assert code(lambda: m.w.idn.refresh(pair.refresh_token, "t-a")) in {"IDN-020", "IDN-009"}


def test_sign_in_repairs_a_half_done_change_before_issuing(m):
    fid, pw = enrolled(m)
    _, claims = signed_in(m, fid, pw)
    _break_flag_write(m.w)
    code(lambda: m.svc.remove_factor(claims, fid))
    assert m.w.repo.get_person("p-clerk").mfa_enrolled is True  # stale
    # still broken: the repair cannot complete, so nothing is issued
    m.w.clock.advance(totp.PERIOD)
    assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, tenant_id="t-a",
                                      source="ip-1")) == "IDN-064"
    del m.w.repo.put_person, m.w.repo.set_person_mfa
    m.w.clock.advance(m.svc.cfg.change_lease + 1)
    pair = m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, tenant_id="t-a", source="ip-1")
    assert m.w.repo.get_person("p-clerk").mfa_enrolled is False
    assert m.factors.pending_changes("customer", "p-clerk") == ()
    m.w.idn.verify_customer_token(pair.access_token, "t-a")


def test_a_failed_follow_up_still_sends_the_removal_notice(m):
    fid, pw = enrolled(m)
    _, claims = signed_in(m, fid, pw)
    _break_flag_write(m.w)
    assert code(lambda: m.svc.remove_factor(claims, fid)) == "IDN-064"
    assert events(m)[-1] == "mfa.factor_removed"


def test_a_malformed_change_mark_denies(m):
    fid, pw = enrolled(m)
    m.factors.pending_changes = lambda realm, sid: (("t",),)
    m.w.clock.advance(totp.PERIOD)
    assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid),
                                      tenant_id="t-a", source="ip-1")) == "IDN-064"


def staff_signed_in(m, sid="s-1"):
    m.w.repo.put_staff(StaffIdentity(sid, "S", mfa_enrolled=False), expected=m.w.repo.get_staff(sid))
    start = m.svc.begin_staff_bootstrap(sid, m.bootstrap.issue(sid), source="ip-1")
    m.svc.confirm_totp_enrolment(Realm.STAFF, sid, start.factor_id, m.code(start.factor_id))
    pw = m.passwords.set("staff", sid)
    m.w.clock.advance(totp.PERIOD)
    pair = m.svc.sign_in(Realm.STAFF, sid, pw, m.code(start.factor_id), source="ip-1")
    return start.factor_id, pw, pair, m.w.idn.verify_staff_human_token(pair.access_token)


def test_staff_failed_follow_up_still_ends_sessions_and_repairs(m):
    fid, pw, pair, claims = staff_signed_in(m)
    m.w.clock.advance(totp.PERIOD)
    # the last staff factor stays, and that known refusal ends no session
    assert code(lambda: m.svc.remove_factor(claims, fid)) == "IDN-062"
    # a second factor added, then its follow-up fails: the old staff token is dead
    s2 = m.svc.begin_totp_enrolment(claims)
    m.w.repo.set_staff_mfa = lambda *a: (_ for _ in ()).throw(RuntimeError("store down"))
    assert code(lambda: m.svc.confirm_totp_enrolment(
        Realm.STAFF, "s-1", s2.factor_id, m.code(s2.factor_id), claims=claims)) == "IDN-064"
    assert code(lambda: m.w.idn.verify_staff_human_token(pair.access_token)) == "IDN-009"
    del m.w.repo.set_staff_mfa
    m.w.clock.advance(m.svc.cfg.change_lease + totp.PERIOD)
    m.svc.sign_in(Realm.STAFF, "s-1", pw, m.code(fid), source="ip-1")
    assert m.factors.pending_changes("staff", "s-1") == ()


def test_staff_step_up_grant_is_bound_to_the_session(m):
    fid, pw, _, claims = staff_signed_in(m)
    m.w.clock.advance(totp.PERIOD)
    ticket = m.svc.step_up_for(claims, m.code(fid), "flag.change", "flag-1", DIGEST)
    m.w.clock.advance(totp.PERIOD)
    other = m.w.idn.verify_staff_human_token(
        m.svc.sign_in(Realm.STAFF, "s-1", pw, m.code(fid), source="ip-1").access_token)
    assert other.session_id != claims.session_id
    assert code(lambda: m.svc.redeem_step_up(other, ticket, "flag.change", "flag-1",
                                             DIGEST)) == "IDN-065"
    m.w.clock.advance(totp.PERIOD)
    ticket = m.svc.step_up_for(other, m.code(fid), "flag.change", "flag-1", DIGEST)
    m.svc.redeem_step_up(other, ticket, "flag.change", "flag-1", DIGEST)


def test_a_session_call_repairs_first_and_then_finds_its_session_ended(m):
    fid, pw = enrolled(m)
    _, claims = signed_in(m, fid, pw)
    m.factors.begin_change("customer", "p-clerk", "stale-1", m.w.clock() - 3600)
    assert code(lambda: m.svc.step_up(claims, m.code(fid))) == "IDN-009"
    assert m.factors.pending_changes("customer", "p-clerk") == ()


# -- F2: single-use, action-bound step-up --------------------------------------------
DIGEST = hashlib.sha256(b"payload-1").hexdigest()
OTHER = hashlib.sha256(b"payload-2").hexdigest()


def granted(m):
    fid, pw = enrolled(m)
    _, claims = signed_in(m, fid, pw)
    m.w.clock.advance(totp.PERIOD)
    ticket = m.svc.step_up_for(claims, m.code(fid), "review.decide", "item-1", DIGEST)
    return fid, pw, claims, ticket


def test_action_step_up_is_single_use(m):
    _, _, claims, ticket = granted(m)
    m.svc.redeem_step_up(claims, ticket, "review.decide", "item-1", DIGEST)
    assert code(lambda: m.svc.redeem_step_up(
        claims, ticket, "review.decide", "item-1", DIGEST)) == "IDN-065"


@pytest.mark.parametrize("bad", [dict(action="flag.change"), dict(target="item-2"),
                                 dict(digest=OTHER), dict(ticket="not-a-ticket")])
def test_action_step_up_is_bound_and_a_mismatch_burns_it(m, bad):
    _, _, claims, ticket = granted(m)
    args = dict(ticket=ticket, action="review.decide", target="item-1", digest=DIGEST)
    assert code(lambda: m.svc.redeem_step_up(claims, **{**args, **bad})) == "IDN-065"
    if "ticket" not in bad:
        assert code(lambda: m.svc.redeem_step_up(claims, **args)) == "IDN-065"


def test_action_step_up_is_bound_to_the_session(m):
    fid, pw, _, ticket = granted(m)
    m.w.clock.advance(totp.PERIOD)
    _, other = signed_in(m, fid, pw)  # a second sign-in: another session id
    assert code(lambda: m.svc.redeem_step_up(
        other, ticket, "review.decide", "item-1", DIGEST)) == "IDN-065"


def test_action_step_up_expires(m):
    _, _, claims, ticket = granted(m)
    m.w.clock.advance(m.svc.cfg.step_up_grant_ttl)
    assert code(lambda: m.svc.redeem_step_up(
        claims, ticket, "review.decide", "item-1", DIGEST)) == "IDN-065"


def test_action_step_up_needs_a_valid_code_and_counts_guesses(m):
    fid, pw = enrolled(m)
    _, claims = signed_in(m, fid, pw)
    assert code(lambda: m.svc.step_up_for(claims, "zz", "review.decide", "item-1",
                                          DIGEST)) == "IDN-060"
    for bad in ({"action": " x"}, {"target": ""}, {"digest": "ABC"}, {"digest": DIGEST.upper()}):
        args = {"action": "review.decide", "target": "item-1", "digest": DIGEST, **bad}
        assert code(lambda: m.svc.step_up_for(claims, m.code(fid), **args)) == "IDN-065"


def test_step_up_available_does_not_consume(m):
    fid, pw = enrolled(m)
    _, claims = signed_in(m, fid, pw)
    assert m.w.idn.step_up_available(claims) is True
    assert m.w.idn.step_up_available(claims) is True
    m.w.clock.advance(400)
    assert m.w.idn.step_up_available(claims) is False
    assert m.w.idn.step_up_available(m.w.claims("p-clerk", mfa=False)) is False


# -- F4: notices to the person on lockout and on factor change ------------------------
def events(m):
    return [n["event"] for n in m.notices.sent]


def test_notices_are_required(m):
    with pytest.raises(IdentityError) as exc:
        MfaService(idn=m.w.idn, factors=m.factors, box=m.box, passwords=m.passwords,
                   sources=m.sources, notices=None, config=FAST)
    assert exc.value.code == "IDN-051"


def test_factor_add_remove_and_regenerate_send_a_notice_with_ids_only(m):
    fid, pw = enrolled(m)
    assert events(m) == ["mfa.factor_added"]
    _, claims = signed_in(m, fid, pw)
    m.svc.regenerate_recovery_codes(claims)
    m.svc.remove_factor(claims, fid)
    assert events(m) == ["mfa.factor_added", "mfa.recovery_regenerated", "mfa.factor_removed"]
    for n in m.notices.sent:
        assert set(n) == {"event", "realm", "subject"}
        assert (n["realm"], n["subject"]) == ("customer", "p-clerk")


def test_lockout_notice_is_sent_once_per_lock(m):
    fid, pw = enrolled(m)
    m.notices.sent.clear()
    for i in range(m.svc.cfg.max_attempts + 3):  # fresh sources: the account key locks
        code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid, 5),
                                   tenant_id="t-a", source=f"ip-{i}"))
    assert events(m) == ["mfa.locked"]


def test_stranger_wrong_passwords_send_no_notice(m):
    enrolled(m)
    m.notices.sent.clear()
    for i in range(m.svc.cfg.max_attempts + 3):  # one source (pair key) and many (padding)
        for src in ("ip-9", f"ip-{i}"):
            code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", "wrong-pw", "123456",
                                       tenant_id="t-a", source=src))
    assert events(m) == []


def test_a_failed_notice_is_audited_and_the_change_stands(m):
    m.notices.fail = True
    fid, _ = enrolled(m)
    assert m.factors.get_factor(fid).status.value == "active"
    denies = [e for e in m.w.audit.events() if e.action == "mfa.notice"]
    assert denies and denies[-1].decision == "deny" and denies[-1].tenant is None


# -- review of #651 (Eldon's line-by-line at c73a7e7f) ---------------------------------
def test_sign_in_issues_nothing_while_a_young_mark_remains(m):
    """Item 1: a mark younger than change_lease may belong to a change still
    running; a token minted now could outlive that change if its follow-up fails."""
    fid, pw = enrolled(m)
    m.factors.begin_change("customer", "p-clerk", "running-1", m.w.clock())
    m.w.clock.advance(totp.PERIOD)
    assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid),
                                      tenant_id="t-a", source="ip-1")) == "IDN-064"
    m.w.clock.advance(m.svc.cfg.change_lease)
    m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid), tenant_id="t-a", source="ip-1")
    assert m.factors.pending_changes("customer", "p-clerk") == ()


def test_one_busy_membership_does_not_spare_the_others(w):
    class Busy(InMemoryRepository):
        def _cas_membership(self, expected, new):
            if new is not None and new.tenant_id == "t-a":
                return False
            return super()._cas_membership(expected, new)
    w.repo.__class__ = Busy
    before = w.repo.get_membership("p-acct", "t-b").session_version
    assert code(lambda: w.idn._end_person_sessions("p-acct")) == "IDN-075"
    assert w.repo.get_membership("p-acct", "t-b").session_version == before + 1


def test_bump_retry_exhaustion_is_idn_075(w):
    class Never(InMemoryRepository):
        def _swap_membership(self, expected, new):
            return False
    w.repo.__class__ = Never
    assert code(lambda: w.as_owner("revoke_sessions", "p-clerk", reason="admin")) == "IDN-075"


def test_repository_misuse_is_a_configuration_error(w):
    assert code(lambda: w.repo.bump_membership_session("p-clerk", "t-a", invited_by="x")) == "IDN-051"
    assert code(lambda: w.repo.set_person_mfa("p-clerk", True)) == "IDN-051"
    assert code(lambda: w.repo.set_person_mfa("p-clerk", lambda: 1)) == "IDN-051"


def test_remove_membership_counts_a_bump_that_lands_after_its_read(w):
    repo = racing(w)
    v = repo.get_membership("p-clerk", "t-a").session_version
    repo.member_hook = lambda row: InMemoryRepository._store_membership(
        repo, replace(row, session_version=row.session_version + 5))
    w.repo.remove_membership_recording_version("p-clerk", "t-a", at=w.clock())
    assert repo.get_membership("p-clerk", "t-a") is None
    assert repo.get_session_high_water("p-clerk", "t-a") == v + 5


def test_step_up_key_lock_sends_a_notice(m):
    fid, pw = enrolled(m)
    _, claims = signed_in(m, fid, pw)
    m.notices.sent.clear()
    for _ in range(m.svc.cfg.max_attempts + 2):
        code(lambda: m.svc.step_up(claims, m.code(fid, 5)))
    assert events(m) == ["mfa.locked"]


def test_code_lane_lock_sends_a_notice(w):
    m = MfaWorld(w)
    m.svc = MfaService(idn=w.idn, factors=m.factors, box=m.box, passwords=m.passwords,
                       sources=m.sources, notices=m.notices,
                       config=replace(FAST, backoff_free=1))
    fid, pw = enrolled(m)
    m.notices.sent.clear()
    for i in range(m.svc.cfg.max_attempts + 6):  # fresh sources; back-off sends them to the lane
        code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid, 5),
                                   tenant_id="t-a", source=f"lane-{i}"))
    assert events(m) == ["mfa.locked"]
    assert m.factors._attempts["lane:customer:p-clerk"].locked


def test_a_wrong_grant_code_is_counted(m):
    fid, pw = enrolled(m)
    _, claims = signed_in(m, fid, pw)
    code(lambda: m.svc.step_up_for(claims, m.code(fid, 5), "review.decide", "item-1", DIGEST))
    assert m.factors._attempts["stepup:customer:p-clerk"].count == 1


def test_failed_grant_or_unmark_write_denies(m):
    fid, pw = enrolled(m)
    _, claims = signed_in(m, fid, pw)
    m.w.clock.advance(totp.PERIOD)
    m.factors.put_step_up = lambda *a: (_ for _ in ()).throw(RuntimeError("store down"))
    assert code(lambda: m.svc.step_up_for(claims, m.code(fid), "review.decide", "item-1",
                                          DIGEST)) == "IDN-064"
    m.factors.end_change = lambda *a: (_ for _ in ()).throw(RuntimeError("store down"))
    assert code(lambda: m.svc.remove_factor(claims, fid)) == "IDN-064"
    assert m.factors.pending_changes("customer", "p-clerk") != ()


# -- delta review of #651 at ab569cc6 ----------------------------------------------------
def _change_starts_during_mint(m, realm):
    """A concurrent change writes its mark and ends sessions after the sign-in's
    mark check but before its token is minted (and its follow-up then fails)."""
    idn = m.w.idn
    name = "issue_customer_token" if realm is Realm.CUSTOMER else "issue_staff_token"
    original = getattr(idn, name)

    def racing_issue(subject, *a, **k):
        m.factors.begin_change(realm.value, subject, "racing-1", m.w.clock())
        if realm is Realm.CUSTOMER:
            idn._end_person_sessions(subject)
        else:
            idn.repo.bump_staff_session(subject, None)
        setattr(idn, name, original)
        return original(subject, *a, **k)
    setattr(idn, name, racing_issue)
    return idn


def test_a_change_starting_during_the_mint_hands_out_no_token(m):
    fid, pw = enrolled(m)
    _change_starts_during_mint(m, Realm.CUSTOMER)
    m.w.clock.advance(totp.PERIOD)
    assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid),
                                      tenant_id="t-a", source="ip-1")) == "IDN-064"
    # whatever was minted is already ended: a later valid session is the only way in
    m.w.clock.advance(m.svc.cfg.change_lease + totp.PERIOD)
    m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid), tenant_id="t-a", source="ip-1")


def test_staff_sign_in_refuses_a_young_mark_and_a_change_during_the_mint(m):
    fid, pw, _, _ = staff_signed_in(m)
    m.factors.begin_change("staff", "s-1", "running-1", m.w.clock())
    m.w.clock.advance(totp.PERIOD)
    assert code(lambda: m.svc.sign_in(Realm.STAFF, "s-1", pw, m.code(fid),
                                      source="ip-1")) == "IDN-064"
    m.w.clock.advance(m.svc.cfg.change_lease)
    m.svc.sign_in(Realm.STAFF, "s-1", pw, m.code(fid), source="ip-1")
    _change_starts_during_mint(m, Realm.STAFF)
    m.w.clock.advance(totp.PERIOD)
    version = m.w.repo.get_staff("s-1").session_version
    assert code(lambda: m.svc.sign_in(Realm.STAFF, "s-1", pw, m.code(fid),
                                      source="ip-1")) == "IDN-064"
    assert m.w.repo.get_staff("s-1").session_version > version + 1  # ended after the mint


def test_a_sign_in_refused_only_for_a_mark_is_not_counted(m):
    fid, pw = enrolled(m)
    m.factors.begin_change("customer", "p-clerk", "running-1", m.w.clock())
    for _ in range(m.svc.cfg.max_attempts + 3):  # the refused code is never consumed
        assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid),
                                          tenant_id="t-a", source="ip-1")) == "IDN-064"
    m.w.clock.advance(m.svc.cfg.change_lease)
    m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid), tenant_id="t-a", source="ip-1")


def test_remove_membership_retries_when_a_bump_lands_after_the_repository_read(w):
    class Late(InMemoryRepository):
        reads = 0

        def get_membership(self, person_id, tenant_id):
            row = super().get_membership(person_id, tenant_id)
            self.reads += 1
            if self.reads == 1 and row is not None:
                InMemoryRepository._store_membership(
                    self, replace(row, session_version=row.session_version + 5))
            return row
    w.repo.__class__ = Late
    v = w.repo._members[("p-clerk", "t-a")].session_version
    w.repo.remove_membership_recording_version("p-clerk", "t-a", at=w.clock())
    assert w.repo.reads == 2  # lost the compare once, re-read, deleted
    assert w.repo.get_session_high_water("p-clerk", "t-a") == v + 5
    assert w.repo._members.get(("p-clerk", "t-a")) is None


# -- partner review of #651 (M1, L1 to L5) ------------------------------------------------
def test_a_whole_factor_change_between_check_and_mint_hands_out_no_token(m):
    """M1: a removal that starts after the first mark read and finishes before
    the second leaves no mark; the active factor set read again after the mint
    shows it, so the sign-in that used the removed factor gets nothing."""
    fa, pw = enrolled(m)
    claims = m.w.claims("p-clerk", mfa=True)
    s = m.svc.begin_totp_enrolment(claims)
    m.svc.confirm_totp_enrolment(Realm.CUSTOMER, "p-clerk", s.factor_id, m.code(s.factor_id),
                                 claims=claims)
    m.w.clock.advance(totp.PERIOD)
    owner = m.w.claims("p-clerk", mfa=True)
    idn, original = m.w.idn, m.w.idn.issue_customer_token

    minted = []

    def remove_then_mint(*a, **k):
        idn.issue_customer_token = original
        m.svc.remove_factor(owner, fa)  # runs start to finish: mark, end, write, flag, unmark
        minted.append(original(*a, **k))
        return minted[-1]
    idn.issue_customer_token = remove_then_mint
    assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fa),
                                      tenant_id="t-a", source="ip-1")) == "IDN-064"
    assert m.factors.get_factor(fa) is None
    assert code(lambda: idn.verify_customer_token(minted[0].access_token, "t-a")) == "IDN-009"
    assert code(lambda: idn.refresh(minted[0].refresh_token, "t-a")) == "IDN-020"


def test_a_malformed_mark_answer_after_the_mint_denies(m):
    fid, pw = enrolled(m)
    real = m.factors.pending_changes
    calls = []

    def answers(realm, sid):
        calls.append(1)
        return real(realm, sid) if len(calls) == 1 else None
    m.factors.pending_changes = answers
    m.w.clock.advance(totp.PERIOD)
    assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid),
                                      tenant_id="t-a", source="ip-1")) == "IDN-064"


def test_a_mark_dated_in_the_future_does_not_block_sign_in(m):
    fid, pw = enrolled(m)
    m.factors.begin_change("customer", "p-clerk", "skewed-1", m.w.clock() + 86_400)
    m.w.clock.advance(totp.PERIOD)
    m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid), tenant_id="t-a", source="ip-1")
    assert m.factors.pending_changes("customer", "p-clerk") == ()


def test_role_grant_fails_when_the_membership_goes_before_the_bump(w):
    admin, c, bump = RoleInfo("it_admin", is_admin=True, scope_type="company"), w.claims("p-owner"), w.repo.bump_membership_session

    def late(*a, **kw):
        w.repo._drop_membership("p-acct", "t-a")
        return bump(*a, **kw)
    w.repo.bump_membership_session = late
    t = w.put_ticket(c, ROLE_GRANT, "p-acct", role_change_digest(ROLE_GRANT, "t-a", "p-acct", admin))
    assert code(lambda: w.idn.check_role_grant(c, "p-acct", "t-a", admin, t)) == "IDN-083"


def test_repair_of_a_stale_mark_sends_a_factor_change_notice(m):
    fid, pw = enrolled(m)
    m.factors.begin_change("customer", "p-clerk", "crashed-1", m.w.clock() - 3600)
    m.notices.sent.clear()
    m.w.clock.advance(totp.PERIOD)
    m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid), tenant_id="t-a", source="ip-1")
    assert events(m) == ["mfa.factor_changed"]


# -- line-by-line delta at 0aa42a4f ------------------------------------------------------
def test_a_mark_slightly_ahead_of_the_clock_still_refuses_sign_in(m):
    """A writer whose clock runs a little ahead keeps its mark (less than
    change_lease ahead); only a mark further ahead is cleared."""
    fid, pw = enrolled(m)
    m.factors.begin_change("customer", "p-clerk", "ahead-1", m.w.clock() + totp.PERIOD + 1)
    m.w.clock.advance(totp.PERIOD)
    assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid),
                                      tenant_id="t-a", source="ip-1")) == "IDN-064"


def test_a_malformed_factor_read_after_the_mint_ends_the_minted_session(m):
    fid, pw = enrolled(m)
    before = m.w.repo.get_membership("p-clerk", "t-a").session_version
    real, calls = m.factors.factors_for, []

    def answers(realm, sid):
        calls.append(1)
        return real(realm, sid) if len(calls) == 1 else object()
    m.factors.factors_for = answers
    m.w.clock.advance(totp.PERIOD)
    assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid),
                                      tenant_id="t-a", source="ip-1")) == "IDN-064"
    assert m.w.repo.get_membership("p-clerk", "t-a").session_version > before


def test_the_repair_notice_is_queued_before_the_mark_is_removed(m):
    fid, pw = enrolled(m)
    m.factors.begin_change("customer", "p-clerk", "crashed-1", m.w.clock() - 3600)
    seen = []
    real_end = m.factors.end_change

    def end_change(realm, sid, token):
        seen.append(list(n["event"] for n in m.notices.sent))
        return real_end(realm, sid, token)
    m.factors.end_change = end_change
    m.notices.sent.clear()
    m.w.clock.advance(totp.PERIOD)
    m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, m.code(fid), tenant_id="t-a", source="ip-1")
    assert seen and seen[0] == ["mfa.factor_changed"]
