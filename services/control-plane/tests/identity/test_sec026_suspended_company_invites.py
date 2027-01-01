"""SEC-026: a suspension ends the open invites of the company, and its reopening brings none back (Eldon, 2027-01-01;
ADR-0159, "When an invite ends"). The write that suspends the company ends them, so nothing is left to be done after it."""
import dataclasses

import pytest
from conftest import email
from test_plt034 import Roles, code, staff
from test_sec026_invites import accept, before_the_write, invite, why
from test_sec026_stopped_halfway import fails, in_t_a, log_of, works, world
from test_sec026_tenant_suspension import ADMINS, approve, ask, busy, s, suspended, ticket  # noqa: F401  (s is a fixture)

from identity import IdentityError, Membership, TenantStatus
from identity.errors import PUBLIC_TEXT, PUBLIC_TEXT_AR
from identity.models import TenantState
from identity.service import secret_hash

ANYWHERE = frozenset({("member.invite", "company")})


def suspend(w):
    approve(w, ask(w))


def reopen(w):
    approve(w, ask(w, False))


def both(w):
    suspend(w)
    reopen(w)


def admins(w):
    for sid in ADMINS:
        staff(w, sid)
    w.idn.staff_roles = Roles({sid: frozenset({"platform_admin"}) for sid in ADMINS})
    return w


def is_member(w, who="p-new", tenant="t-a"):
    return w.repo.get_membership(who, tenant) is not None


@pytest.mark.parametrize("was", [TenantStatus.ACTIVE, TenantStatus.TRIAL])
def test_a_suspension_ends_the_open_invites_and_the_reopening_brings_none_back(s, was):  # noqa: F811
    s.repo.put_tenant(TenantState("t-a", was))
    secret = invite(s)
    suspend(s)
    assert code(lambda: accept(s, secret)) == "IDN-031"
    assert why(s) == ("invite.accept", "deny", "IDN-031", "reason=company_suspended_since")
    reopen(s)
    assert s.repo.get_tenant("t-a").status is was
    assert code(lambda: accept(s, secret)) == "IDN-031" and not is_member(s)
    assert s.repo.invite_refused(s.repo.get_invite(secret_hash(secret))) == "company_suspended_since"  # the list asks this
    accept(s, invite(s))  # a new one works
    assert is_member(s)


def test_an_invite_sent_between_two_suspensions_ends_with_the_second(s):  # noqa: F811
    both(s)
    secret = invite(s)
    both(s)
    assert code(lambda: accept(s, secret)) == "IDN-031" and not is_member(s)


def test_a_suspension_leaves_the_invites_of_other_companies_open(s):  # noqa: F811
    s.resolver.permissions[("t-b", "p-acct")] = ANYWHERE
    secret = s.invites.create(s.claims("p-acct", "t-b"), "t-b", email("new@example.test"))
    both(s)
    accept(s, secret)
    assert is_member(s, tenant="t-b") and not is_member(s)


# --- in the same moment -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("act", [suspend, both], ids=["suspended", "suspended and reopened"])
def test_an_invite_used_while_the_company_is_being_suspended_lets_nobody_in(s, act):  # noqa: F811
    secret = invite(s)
    before_the_write(s, lambda: act(s))
    assert code(lambda: accept(s, secret)) == "IDN-031" and not is_member(s)
    assert why(s) == ("invite.accept", "deny", "IDN-031", "reason=company_suspended_since")
    assert s.repo.get_invite(secret_hash(secret)).used_at is None


def test_who_joined_right_before_the_suspension_is_a_member_whose_sessions_end_with_it(s):  # noqa: F811
    accept(s, invite(s))
    token = s.login("p-new", mfa=False)
    both(s)
    assert is_member(s) and code(lambda: s.idn.verify_customer_token(token.access_token, "t-a")) == "IDN-009"


@pytest.mark.parametrize("act", [suspend, both], ids=["suspended", "suspended and reopened"])
def test_no_invite_is_stored_from_a_session_of_before_the_suspension(s, act):  # noqa: F811
    c, put = s.claims("p-owner"), s.repo.put_invite

    def late(*a):
        act(s)
        return put(*a)
    s.repo.put_invite = late
    assert code(lambda: s.invites.create(c, "t-a", email("new@example.test"))) == "IDN-009"
    assert not s.repo._invites


# --- a suspension that is not finished --------------------------------------------------------------------------------
def test_the_invites_end_also_where_the_sessions_could_not_be_ended(s):  # noqa: F811
    secret = invite(s)
    free = busy(s)
    suspend(s)
    assert ("tenant.suspend.sessions", "deny", "IDN-075") in [(e.action, e.decision, e.code) for e in s.audit.events()]
    assert suspended(s) and code(lambda: accept(s, secret)) == "IDN-031"
    assert code(lambda: reopen(s)) == "IDN-075" and suspended(s)  # it stays closed until every session has ended
    free()
    reopen(s)
    assert code(lambda: accept(s, secret)) == "IDN-031" and not is_member(s)


@pytest.mark.parametrize("saved", [False, True], ids=["not saved", "saved, the answer lost"])
def test_a_suspension_that_fails_is_whole_or_has_not_happened(s, saved):  # noqa: F811
    secret, cid, real = invite(s), ask(s), s.repo._cas_tenant_change

    def fail(*a):
        if saved:
            real(*a)
        raise ConnectionError
    s.repo._cas_tenant_change = fail
    assert code(lambda: approve(s, cid)) == "IDN-087"
    s.repo._cas_tenant_change = real
    assert suspended(s) is saved
    if saved:
        reopen(s)
        assert code(lambda: accept(s, secret)) == "IDN-031" and not is_member(s)
    else:
        accept(s, secret)
        assert is_member(s)


# --- what the store keeps ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("count", [None, -1, 1, False, 0.0, "0"], ids=repr)
def test_an_invite_without_the_count_of_its_company_lets_nobody_in(s, count):  # noqa: F811
    secret = invite(s)
    h = secret_hash(secret)
    s.repo._invites[h] = dataclasses.replace(s.repo._invites[h], suspension_seq=count)
    assert code(lambda: accept(s, secret)) == "IDN-031" and not is_member(s)
    s.repo._invites[h] = dataclasses.replace(s.repo._invites[h], suspension_seq=0)
    accept(s, secret)


def test_an_invite_of_a_company_that_is_not_stored_lets_nobody_in(s):  # noqa: F811
    secret = invite(s)
    del s.repo._tenants["t-a"]
    assert s.repo.invite_refused(s.repo.get_invite(secret_hash(secret))) == "company_suspended_since"
    assert s.repo.accept_invite(secret_hash(secret), s.clock(), Membership("p-new", "t-a")) == "company_suspended_since"


def test_the_store_itself_writes_the_count_of_the_company(s):  # noqa: F811
    both(s)
    c = s.claims("p-owner")
    old = dataclasses.replace(s.repo.get_invite(secret_hash(s.invites.create(c, "t-a", email("new@example.test")))),
                              invite_hash="h", suspension_seq=0)
    s.repo.put_invite(old, c)
    assert s.repo.get_invite("h").suspension_seq == s.repo.get_tenant("t-a").suspension_seq == 2


# --- what the company reads -------------------------------------------------------------------------------------------
def test_the_log_of_the_company_says_that_its_open_invites_have_ended(s):  # noqa: F811
    invite(s)
    before = len(s.audit.events())
    both(s)
    assert log_of(s, "t-a", before) == [("tenant.suspend", "allow", "OK", "platform_admin", "open_invites=ended"),
                                        ("tenant.lift", "allow", "OK", "platform_admin", "")]
    assert log_of(s, "t-b", before) == []


def test_a_line_that_is_written_later_says_it_too(s):  # noqa: F811
    cid, real = ask(s), s.audit.record

    def fail(**k):
        if k["tenant"] == "t-a":
            raise OSError
        return real(**k)
    s.audit.record = fail
    assert code(lambda: approve(s, cid)) == "IDN-087" and suspended(s)
    s.audit.record = real
    assert code(lambda: approve(s, cid, t=None)) == "IDN-088"
    assert log_of(s, "t-a") == [("tenant.suspend", "allow", "OK", "platform_admin", "open_invites=ended")]


def test_the_refusal_names_the_suspension_in_both_languages():
    assert "the company was suspended after it was sent" in PUBLIC_TEXT["IDN-031"]
    assert "الشركة أُوقفت بعد إرسال الدعوة" in PUBLIC_TEXT_AR["IDN-031"]


# --- the sessions of a company that is reopened -----------------------------------------------------------------------
def test_no_session_from_before_the_reopening_works_after_it(s):  # noqa: F811
    """Also one that signing out everywhere could not end while the company was suspended."""
    here, there = s.login("p-acct"), s.claims("p-acct", "t-b")
    free = busy(s)
    suspend(s)
    free()
    was, cleanup = s.repo._cas_membership, s.repo.revoke_family
    fails(s, "_cas_membership", in_t_a)
    fails(s, "revoke_family")
    before = len(s.audit.events())
    assert code(lambda: s.idn.end_own_sessions(there)) == "IDN-094"
    assert log_of(s, "t-a", before) == []
    s.repo.revoke_family = cleanup
    with pytest.raises(ConnectionError):
        reopen(s)  # the row still cannot be written
    assert suspended(s)
    s.repo._cas_membership = was
    reopen(s)
    assert code(lambda: s.idn.verify_customer_token(here.access_token, "t-a")) == "IDN-009"
    assert code(lambda: s.idn.refresh(here.refresh_token, "t-a")) == "IDN-009"
    s.login("p-acct")


@pytest.mark.parametrize("how", ["refused", "lost", "down"])
@pytest.mark.parametrize("act", ["suspend", "reopen"])
def test_an_act_on_the_company_cut_at_any_step_brings_no_invite_and_no_session_back(act, how):
    """Each step that the store is asked for is stopped once. The company is open with everything as it was, or what is
    from before the suspension has ended for good."""
    seen, at, done = set(), 0, False
    while not done:
        at += 1
        w = admins(world())
        secret, pair = invite(w), w.login("p-acct")
        if act == "reopen":
            suspend(w)
        cid = ask(w, act == "suspend")
        c = w.staff_claims("s-admin2")
        t = ticket(w, c, cid)
        w.repo.at, w.repo.how, w.repo.steps = at, how, 0
        try:
            w.idn.approve_tenant_change(c, cid, t)
        except (IdentityError, ConnectionError):
            pass
        done, w.repo.at = w.repo.steps < at, None
        closed = suspended(w)
        untouched = act == "suspend" and not closed
        seen.add(closed)
        if closed:
            reopen(w)
        assert works(lambda: w.idn.verify_customer_token(pair.access_token, "t-a")) is untouched
        assert works(lambda: w.idn.refresh(pair.refresh_token, "t-a")) is untouched
        assert works(lambda: accept(w, secret)) is untouched is is_member(w)
        w.login("p-acct")
    assert seen == {True, False} and at > 5
