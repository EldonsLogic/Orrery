"""ADR-0118 items 1 to 3 and 5 (SEC-026): the identity core itself asks who ends sessions and who suspends or removes a
member. Own sessions are free; everything else needs the role and a single-use ticket for exactly this act, and a tenant
always keeps an active owner."""
import dataclasses
import threading

import pytest
from conftest import ADMIN, OWNER, SALES
from mfa_helpers import MfaWorld
from test_plt034 import Roles, code, staff

from identity import IdentityError, MembershipStatus, PrincipalKind, Realm, RoleInfo, TenantStatus
from identity.bindings import (MEMBER_REMOVE, MEMBER_SUSPEND, SESSION_REVOKE, STAFF_SESSION_REVOKE, member_act_digest,
                               staff_session_digest)
from identity.errors import MESSAGES, PUBLIC_TEXT, PUBLIC_TEXT_AR, public_text

SOON = 10
ACTS = {"revoke": (SESSION_REVOKE, "admin"), "suspend": (MEMBER_SUSPEND, ""), "remove": (MEMBER_REMOVE, "")}
ENDING = ("suspend", "remove")


@pytest.fixture
def s(w):
    w.add_person("p-owner2", "owner2@example.test", mfa=True)
    w.add_person("p-admin", "admin@example.test", mfa=True)
    w.resolver.roles[("t-a", "p-owner2")] = (OWNER,)
    w.resolver.roles[("t-a", "p-admin")] = (ADMIN,)
    w.mfa = MfaWorld(w)
    w.idn.step_up_redeemer = w.mfa.svc.redeem_step_up
    return w


def binding(act, target, tenant="t-a"):
    action, reason = ACTS[act]
    return action, target, member_act_digest(action, tenant, target, reason)


def run(w, act, caller, target, ticket=None, tenant="t-a"):
    if act == "revoke":
        return w.idn.revoke_sessions(caller, target, tenant, "admin", ticket)
    return (w.idn.suspend_membership if act == "suspend" else w.idn.remove_membership)(caller, target, tenant, ticket)


def pay(w, act, caller, target, tenant="t-a"):
    return w.put_ticket(caller, *binding(act, target, tenant))


def members(w):
    return dict(w.repo._members), set(w.repo._revoked_families)


def refused(w, act, caller, target, want, ticket=None, tenant="t-a"):
    before = members(w)
    assert code(lambda: run(w, act, caller, target, ticket, tenant)) == want
    assert members(w) == before
    deny = w.audit.events()[-1]
    assert (deny.decision, deny.code, deny.subject) == ("deny", want, getattr(caller, "subject", None))


def unspent(w, caller, ticket, b):
    try:
        w.mfa.svc.redeem_step_up(caller, ticket, *b)
    except IdentityError:
        return False
    return True


# --- own sessions ------------------------------------------------------------------------------
def test_everyone_ends_their_own_sessions_without_a_code(s):
    c = s.claims("p-clerk", mfa=False)
    s.idn.revoke_sessions(c, "p-clerk", "t-a", "logout")
    assert code(lambda: s.idn._live_member(c, "t-a")) == "IDN-009"
    event = s.audit.events()[-1]
    assert (event.action, event.decision, event.subject, event.tenant) == ("session.revoke", "allow", "p-clerk", "t-a")


def test_own_sessions_end_also_when_the_role_store_is_down(s):
    c = s.claims("p-clerk", mfa=False)
    s.resolver.roles[("t-a", "p-clerk")] = RuntimeError("down")
    s.idn.revoke_sessions(c, "p-clerk", "t-a", "logout")
    assert s.repo.get_membership("p-clerk", "t-a").session_version == c.session_version + 1


def test_only_a_live_session_of_this_tenant_ends_its_own_sessions(s):
    dead, live = s.claims("p-clerk", mfa=False), s.claims("p-acct")
    s.idn.revoke_sessions(dead, "p-clerk", "t-a", "logout")
    before = members(s)
    for caller, tenant, want in ((dead, "t-a", "IDN-009"), (live, "t-b", "IDN-006"),
                                 (s.staff_claims(), "t-a", "IDN-006")):
        assert code(lambda: s.idn.revoke_sessions(caller, caller.subject, tenant, "logout")) == want
    s.clock.advance(3600)
    assert code(lambda: s.idn.revoke_sessions(live, "p-acct", "t-a", "logout")) == "IDN-004"
    assert members(s) == before


def test_sign_out_everywhere_ends_the_sessions_in_every_tenant(s):
    a, b = s.login("p-acct"), s.claims("p-acct", "t-b")
    s.idn.end_own_sessions(b)
    assert code(lambda: s.idn.verify_customer_token(a.access_token, "t-a")) == "IDN-009"
    assert code(lambda: s.idn.refresh(a.refresh_token, "t-a")) == "IDN-020"
    assert code(lambda: s.idn.end_own_sessions(b)) == "IDN-009"  # this session ended too
    for bad in (None, "p-acct", s.staff_claims()):
        assert code(lambda: s.idn.end_own_sessions(bad)) in ("IDN-006", "ERROR")


# --- other people's: who ------------------------------------------------------------------------
@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("who", ["p-owner", "p-admin"])
def test_an_owner_or_admin_acts_on_a_member_with_a_ticket(s, act, who):
    c, version = s.claims(who), s.repo.get_membership("p-clerk", "t-a").session_version
    b = binding(act, "p-clerk")
    refused(s, act, c, "p-clerk", "IDN-065")
    t = pay(s, act, c, "p-clerk")
    run(s, act, c, "p-clerk", t)
    row = s.repo.get_membership("p-clerk", "t-a")
    if act == "remove":
        assert row is None and s.repo.get_session_high_water("p-clerk", "t-a") == version
    else:
        assert row.session_version == version + 1
        assert (row.status is MembershipStatus.SUSPENDED) == (act == "suspend")
    event = s.audit.events()[-1]
    assert (event.action, event.subject, event.tenant) == (b[0], who, "t-a") and "person=p-clerk" in event.detail
    assert not unspent(s, c, t, b)


@pytest.mark.parametrize("act", ACTS)
def test_a_member_without_the_role_is_refused_and_keeps_the_code(s, act):
    for who in ("p-acct", "p-clerk"):
        c = s.claims(who, mfa=who == "p-acct")
        t = pay(s, act, c, "p-owner")
        refused(s, act, c, "p-owner", "IDN-080", t)
        assert unspent(s, c, t, binding(act, "p-owner"))


@pytest.mark.parametrize("act", ENDING)
def test_a_member_does_not_leave_through_this_call(s, act):
    refused(s, act, s.claims("p-clerk", mfa=False), "p-clerk", "IDN-080")


@pytest.mark.parametrize("act", ACTS)
def test_only_an_owner_acts_on_an_owner(s, act):
    c = s.claims("p-admin")
    t = pay(s, act, c, "p-owner")
    refused(s, act, c, "p-owner", "IDN-081", t)
    assert unspent(s, c, t, binding(act, "p-owner"))
    c = s.claims("p-owner2")
    run(s, act, c, "p-owner", pay(s, act, c, "p-owner"))
    assert s.repo.get_membership("p-owner", "t-a") != dataclasses.replace(s.repo.get_membership("p-owner2", "t-a"),
                                                                          person_id="p-owner")


@pytest.mark.parametrize("act", ACTS)
def test_a_caller_from_elsewhere_is_refused(s, act):
    s.repo.put_membership(dataclasses.replace(s.repo.get_membership("p-clerk", "t-a"), tenant_id="t-b"))
    c = s.claims("p-owner")
    refused(s, act, c, "p-clerk", "IDN-006", pay(s, act, c, "p-clerk", "t-b"), tenant="t-b")
    refused(s, act, s.staff_claims(), "p-clerk", "IDN-006")
    refused(s, act, c, "p-new", "IDN-083")
    refused(s, act, c, 7, "IDN-083")
    for bad in (None, "p-owner", {"subject": "p-owner", "roles": ["owner"]}):
        before = members(s)
        with pytest.raises(Exception):
            run(s, act, bad, "p-clerk", "0" * 64)
        assert members(s) == before and s.audit.events()[-1].decision == "deny"


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("who", ["p-owner", "p-clerk"], ids=["the caller's", "the member's"])
def test_roles_that_cannot_be_read_refuse(s, act, who):
    c = s.claims("p-owner")
    s.resolver.roles[("t-a", who)] = RuntimeError("down")
    refused(s, act, c, "p-clerk", "IDN-012", pay(s, act, c, "p-clerk"))


@pytest.mark.parametrize("act", ACTS)
def test_a_session_without_mfa_is_refused(s, act):
    from identity.tokens import PrincipalKind, decode, encode
    c = s.claims("p-admin")
    token, _ = encode(s.customer_cfg, subject="p-admin", tenant="t-a", session_version=c.session_version,
                      mfa_satisfied=False, auth_time=s.clock(), now=s.clock(), kind=PrincipalKind.HUMAN,
                      session_id=c.session_id)
    refused(s, act, decode(token, s.customer_cfg, now=s.clock(), tenant="t-a"), "p-clerk", "IDN-013",
            pay(s, act, c, "p-clerk"))


# --- other people's: the ticket --------------------------------------------------------------------
@pytest.mark.parametrize("act", ACTS)
def test_the_ticket_is_for_this_act_this_person_and_this_session_once(s, act):
    c = s.claims("p-owner")
    others = [pay(s, other, c, "p-clerk") for other in ACTS if other != act]
    others += [pay(s, act, c, "p-acct"), pay(s, act, c, "p-clerk", "t-b"), pay(s, act, s.claims("p-owner"), "p-clerk"),
               pay(s, act, s.claims("p-owner2"), "p-clerk"), None, "", 7, "x" * 5000]
    if act == "revoke":
        others.append(s.put_ticket(c, SESSION_REVOKE, "p-clerk",
                                   member_act_digest(SESSION_REVOKE, "t-a", "p-clerk", "compromise")))
    for t in others:
        refused(s, act, c, "p-clerk", "IDN-065", t)
    t = pay(s, act, c, "p-clerk")
    s.mfa.svc.redeem_step_up(c, t, *binding(act, "p-clerk"))
    refused(s, act, c, "p-clerk", "IDN-065", t)
    s.idn.step_up_redeemer = None
    refused(s, act, c, "p-clerk", "IDN-064", "0" * 64)


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("change, want", [
    (lambda w: w.resolver.roles.update({("t-a", "p-owner"): (SALES,)}), "IDN-080"),
    (lambda w: w.repo.bump_membership_session("p-owner", "t-a"), "IDN-009"),
    (lambda w: w.resolver.roles.update({("t-a", "p-owner"): (ADMIN,), ("t-a", "p-clerk"): (OWNER,)}), "IDN-081"),
    (lambda w: w.suspend_tenant("t-a"), "IDN-011")], ids=["role", "sessions", "the member became an owner", "tenant"])
def test_what_changed_while_identity_answered_stops_the_act(s, act, change, want):
    c = s.claims("p-owner")
    t, redeem = pay(s, act, c, "p-clerk"), s.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        change(s)
    s.idn.step_up_redeemer = slow
    assert code(lambda: run(s, act, c, "p-clerk", t)) == want
    row = s.repo.get_membership("p-clerk", "t-a")
    assert row.status is MembershipStatus.ACTIVE and not s.repo._revoked_families


# --- the tenant keeps an active owner ------------------------------------------------------------------
def alone(w, how):
    if how == "never had one":
        w.resolver.roles[("t-a", "p-owner2")] = (ADMIN,)
    elif how == "suspended":
        w.repo.bump_membership_session("p-owner2", "t-a", status=MembershipStatus.SUSPENDED)
    elif how == "disabled":
        w.repo.put_person(dataclasses.replace(w.repo.get_person("p-owner2"), active=False))
    elif how == "no second factor":
        w.repo.put_person(dataclasses.replace(w.repo.get_person("p-owner2"), mfa_enrolled=False))
        assert code(lambda: w.login("p-owner2")) in ("IDN-013", "IDN-014")  # this owner could not come in
    else:
        w.resolver.roles[("t-a", "p-owner2")] = RuntimeError("down")


@pytest.mark.parametrize("act", ENDING)
@pytest.mark.parametrize("other", ["never had one", "suspended", "disabled", "no second factor", "unreadable"])
def test_the_last_owner_who_can_sign_in_stays(s, act, other):
    alone(s, other)
    c = s.claims("p-owner")
    t = pay(s, act, c, "p-owner")
    refused(s, act, c, "p-owner", "IDN-082", t)
    assert unspent(s, c, t, binding(act, "p-owner"))
    run(s, act, c, "p-clerk", pay(s, act, c, "p-clerk"))  # members can still be ended


@pytest.mark.parametrize("act", ENDING)
def test_an_owner_may_step_down_while_another_is_active(s, act):
    c = s.claims("p-owner")
    run(s, act, c, "p-owner", pay(s, act, c, "p-owner"))
    row = s.repo.get_membership("p-owner", "t-a")
    assert row is None or row.status is MembershipStatus.SUSPENDED


@pytest.mark.parametrize("act", ENDING)
def test_the_store_asks_for_the_second_factor_of_the_owner_who_stays(s, act):
    write, c = s.repo._write_membership, s.claims("p-owner")

    def late(*a):  # after every check of the service
        alone(s, "no second factor")
        return write(*a)
    s.repo._write_membership = late
    assert code(lambda: run(s, act, c, "p-owner", pay(s, act, c, "p-owner"))) == "IDN-082"
    assert s.repo.get_membership("p-owner", "t-a").status is MembershipStatus.ACTIVE


@pytest.mark.parametrize("first", ENDING)
@pytest.mark.parametrize("second", ENDING)
def test_two_owners_who_end_each_other_at_the_same_moment_leave_one(s, first, second):
    """Both have passed every check; only the store decides."""
    write, ready = s.repo._write_membership, threading.Barrier(2)

    def together(*a):
        ready.wait(SOON)
        return write(*a)
    s.repo._write_membership = together
    out = []

    def end(act, who, whom, c, t):
        try:
            out.append(run(s, act, c, whom, t))
        except IdentityError as e:
            out.append(e.code)
    plan = [(first, "p-owner", "p-owner2"), (second, "p-owner2", "p-owner")]
    threads = []
    for act, who, whom in plan:
        c = s.claims(who)
        threads.append(threading.Thread(target=end, args=(act, who, whom, c, pay(s, act, c, whom)), daemon=True))
    [t.start() for t in threads]
    [t.join(SOON) for t in threads]
    assert sorted(out, key=str) == ["IDN-082", None]
    assert s.repo.has_active_member("t-a", ("p-owner", "p-owner2"))


# --- the person who acts still counts inside the write ---------------------------------------------------
def row(w, get, put, *key, **now):
    """One field alone, so that each question of the store has its own test."""
    getattr(w.repo, put)(dataclasses.replace(getattr(w.repo, get)(*key), **now))


LOST = {  # how p-owner stops counting
    "suspended": lambda w: row(w, "get_membership", "put_membership", "p-owner", "t-a",
                               status=MembershipStatus.SUSPENDED),
    "removed": lambda w: w.repo.delete_membership("p-owner", "t-a"),
    "signed out": lambda w: w.repo.bump_membership_session("p-owner", "t-a"),
    "account closed": lambda w: row(w, "get_person", "put_person", "p-owner", active=False),
    "company suspended": lambda w: row(w, "get_tenant", "put_tenant", "t-a", status=TenantStatus.SUSPENDED)}


@pytest.mark.parametrize("lost", LOST.values(), ids=LOST)
@pytest.mark.parametrize("target", ["p-clerk", "p-owner2"])
@pytest.mark.parametrize("act", ACTS)
def test_somebody_who_lost_access_just_before_the_write_completes_nothing(s, act, target, lost):
    s.add_person("p-owner3", "owner3@example.test", mfa=True)  # so an owner stays, whoever goes
    s.resolver.roles[("t-a", "p-owner3")] = (OWNER,)
    c, write = s.claims("p-owner"), s.repo._write_membership
    t = pay(s, act, c, target)
    left = []

    def late(*a):  # after every check of the service
        s.repo._write_membership = write
        lost(s)
        left.append(s.repo.get_membership(target, "t-a"))
        return write(*a)
    s.repo._write_membership = late
    assert code(lambda: run(s, act, c, target, t)) == "IDN-009"
    assert s.repo.get_membership(target, "t-a") == left[0] and left[0].status is MembershipStatus.ACTIVE
    deny = s.audit.events()[-1]
    assert (deny.decision, deny.subject, deny.tenant) == ("deny", "p-owner", "t-a") and "caller_gone" in deny.detail


@pytest.mark.parametrize("act", ACTS)
def test_the_store_asks_for_the_person_who_acts_in_the_same_step_as_the_write(s, act):
    asks, held = s.repo.still_signed_in, []

    def watched(*a):
        held.append(s.repo._staff_lock.locked())
        return asks(*a)
    s.repo.still_signed_in = watched
    c = s.claims("p-owner")
    run(s, act, c, "p-clerk", pay(s, act, c, "p-clerk"))
    assert held == [True]


def test_the_store_skips_neither_question_when_only_one_is_handed_in(s):
    def write(**kw):
        return s.repo.bump_membership_session("p-clerk", "t-a", **kw)
    c = s.claims("p-owner")
    assert write(actor=c) is True  # not an owner's row
    assert code(lambda: write(actor=c, other_owners=())) == "IDN-082"
    assert code(lambda: write(other_owners=("p-owner2",))) == "IDN-009"  # nobody is named who acts


# --- staff sessions ---------------------------------------------------------------------------------
@pytest.fixture
def st(s):
    staff(s, "s-2")
    staff(s, "s-admin")
    s.idn.staff_roles = Roles({"s-admin": frozenset({"platform_admin"})})
    return s


def staff_ticket(w, c, target):
    return w.put_ticket(c, STAFF_SESSION_REVOKE, target, staff_session_digest(target))


def test_staff_end_their_own_sessions_without_a_code(st):
    c = st.staff_claims("s-2")
    st.idn.revoke_staff_sessions(c, "s-2")
    assert code(lambda: st.idn.revoke_staff_sessions(c, "s-2")) == "IDN-009"
    assert st.repo.get_staff("s-2").session_version == 2


def test_another_account_needs_a_platform_admin_and_a_ticket(st):
    c, admin = st.staff_claims("s-2"), st.staff_claims("s-admin")
    for caller, target, ticket, want in (
            (c, "s-1", staff_ticket(st, c, "s-1"), "IDN-071"), (admin, "s-1", None, "IDN-065"),
            (admin, "s-1", staff_ticket(st, admin, "s-2"), "IDN-065"), (admin, "s-9", None, "IDN-010"),
            (st.claims("p-owner"), "s-1", None, "IDN-006")):
        assert code(lambda: st.idn.revoke_staff_sessions(caller, target, ticket)) == want
    assert st.repo.get_staff("s-1").session_version == 1
    st.idn.revoke_staff_sessions(admin, "s-1", staff_ticket(st, admin, "s-1"))
    assert st.repo.get_staff("s-1").session_version == 2
    event = st.audit.events()[-1]
    assert (event.subject, event.tenant, event.detail) == ("s-admin", None, "staff=s-1")


@pytest.mark.parametrize("lost", [
    lambda w: w.repo.bump_staff_session("s-admin", None),
    lambda w: w.repo._store_staff(dataclasses.replace(w.repo.get_staff("s-admin"), active=False)),
    lambda w: w.repo._store_staff(dataclasses.replace(w.repo.get_staff("s-admin"), kind=PrincipalKind.SERVICE)),
    lambda w: w.repo._staff.pop("s-admin")], ids=["signed out", "account closed", "no person any more", "removed"])
@pytest.mark.parametrize("step", ["bump_staff_session", "_cas_staff_pair"], ids=["before the store", "inside it"])
def test_a_staff_admin_who_lost_access_just_before_the_write_ends_nobodys_sessions(st, step, lost):
    c = st.staff_claims("s-admin")
    t, write = staff_ticket(st, c, "s-1"), getattr(st.repo, step)

    def late(*a):  # after every check of the service; `inside it`: also after the store has read both rows
        setattr(st.repo, step, write)
        lost(st)
        return write(*a)
    setattr(st.repo, step, late)
    assert code(lambda: st.idn.revoke_staff_sessions(c, "s-1", t)) == "IDN-009"
    assert st.repo.get_staff("s-1").session_version == 1
    deny = st.audit.events()[-1]
    assert (deny.decision, deny.subject, deny.tenant) == ("deny", "s-admin", None) and "caller_gone" in deny.detail


def test_a_real_code_pays_for_the_act(s):
    """The one test here with `step_up_for` and a TOTP code; the others plant the ticket."""
    s.enable_step_up(("p-owner",))
    c = s.claims("p-owner")
    s.clock.advance(30)
    t = s.mfa.svc.step_up_for(c, s.mfa.code(s.factor["p-owner"]), *binding("remove", "p-clerk"))
    run(s, "remove", c, "p-clerk", t)
    assert s.repo.get_membership("p-clerk", "t-a") is None


# --- texts and vectors ---------------------------------------------------------------------------------
def test_each_refusal_of_these_acts_has_a_text_in_both_languages():
    codes = ["IDN-012", "IDN-013", "IDN-015", "IDN-040", "IDN-042", *(f"IDN-08{n}" for n in range(9))]
    for c in codes:
        assert c in MESSAGES and public_text(c) == PUBLIC_TEXT[c] and public_text(c, "ar") == PUBLIC_TEXT_AR[c]
        assert public_text(c) != public_text(c, "ar") and any("؀" <= ch <= "ۿ" for ch in public_text(c, "ar"))
    assert public_text("IDN-001", "ar") == public_text("nope", "ar") != public_text("nope")


@pytest.mark.parametrize("c, en, ar", [
    ("IDN-015", "owner of the whole company", "مالك للشركة كلها"),
    ("IDN-040", "owner or an admin of the whole company", "للشركة كلها"),
    ("IDN-080", "owner or an admin of the whole company", "على الشركة كلها"),
    ("IDN-081", "Only an owner of the whole company", "مالك للشركة كلها"),
    ("IDN-082", "another person is an owner of the whole company", "للشركة كلها مالك آخر"),
    ("IDN-012", "contact support", "تواصل مع الدعم")])
def test_a_refusal_names_who_can_really_do_it(c, en, ar):
    """An owner or admin of one branch cannot, and signing in again changes nothing."""
    assert en in public_text(c) and ar in public_text(c, "ar")
    assert "ign in again" not in public_text(c) and "سجّل الدخول" not in public_text(c, "ar")


def test_signing_in_again_with_the_second_factor_is_the_way_out_of_idn_013(s):
    """Somebody became an admin during a sign-in without one."""
    s.repo.put_person(dataclasses.replace(s.repo.get_person("p-clerk"), mfa_enrolled=True))
    c = s.claims("p-clerk", mfa=False)
    s.resolver.roles[("t-a", "p-clerk")] = (ADMIN,)
    with pytest.raises(IdentityError) as refusal:
        run(s, "suspend", c, "p-acct")
    assert refusal.value.code == "IDN-013" and "Sign in again" in refusal.value.public_message
    assert "سجّل الدخول من جديد" in public_text("IDN-013", "ar")
    c = s.claims("p-clerk")
    run(s, "suspend", c, "p-acct", pay(s, "suspend", c, "p-acct"))


def test_the_digests_are_pinned():
    import hashlib
    assert member_act_digest(SESSION_REVOKE, "t-a", "p-é", "admin") == hashlib.sha256(
        '["member.act/v1","session.revoke","t-a","p-é","admin"]'.encode()).hexdigest()
    assert staff_session_digest("s-1") == hashlib.sha256(b'["staff.session.revoke/v1","s-1"]').hexdigest()
    assert (MEMBER_SUSPEND, MEMBER_REMOVE, STAFF_SESSION_REVOKE) == (
        "membership.suspend", "membership.remove", "staff.session.revoke")
    assert Realm.CUSTOMER.value == "customer" and RoleInfo("x").is_admin is False
