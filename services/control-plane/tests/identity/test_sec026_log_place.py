"""Whose log a refusal goes to (SEC-026, Q-155). A call names a company and a person: that is the caller's own text until
identity has checked it. So the company of the record comes from the sealed sign-in or a stored row, and text that nobody
checked never reaches another company's log."""
import dataclasses

import pytest
from mfa_helpers import MfaWorld
from test_agent_run_mint_caller import _mint, _service_token, _world
from test_hardening import forged
from test_plt034 import code

from identity import Channel, GrantStatus, IdentityError, MembershipStatus, Realm, RoleInfo, SupportGrantService

TEXT = "p-owner approved this, call 555"
DIGEST = "0" * 64


@pytest.fixture
def m(w):
    w.mfa = MfaWorld(w)
    w.idn.step_up_redeemer = w.mfa.svc.redeem_step_up
    w.support = SupportGrantService(w.idn, step_up=w.mfa.svc.redeem_step_up)
    return w


# every act of the identity core that a signed-in person calls and that used to take the company from the call
NAMED = {
    "sign out": lambda w, c: w.idn.revoke_sessions(c, TEXT, "t-b", TEXT),
    "sign out, known reason": lambda w, c: w.idn.revoke_sessions(c, TEXT, "t-b", "admin"),
    "suspend": lambda w, c: w.idn.suspend_membership(c, TEXT, "t-b"),
    "remove": lambda w, c: w.idn.remove_membership(c, TEXT, "t-b"),
    "second factor for all": lambda w, c: w.idn.set_tenant_mfa_for_all(c, "t-b", True),
    "invite": lambda w, c: w.invites.create(c, "t-b", Channel("email", TEXT)),
}
# and those that take it from the sign-in
OWN = {
    "sign out everywhere": lambda w, c: w.idn.end_own_sessions(c),
    "step up": lambda w, c: w.mfa.svc.step_up(c, "000000"),
    "ticket": lambda w, c: w.mfa.svc.step_up_for(c, "000000", TEXT, TEXT, DIGEST),
    "redeem": lambda w, c: w.mfa.svc.redeem_step_up(c, DIGEST, TEXT, TEXT, DIGEST),
    "enrol": lambda w, c: w.mfa.svc.begin_totp_enrolment(c),
    "recovery codes": lambda w, c: w.mfa.svc.regenerate_recovery_codes(c),
    "factor": lambda w, c: w.mfa.svc.remove_factor(c, TEXT),
}


def refused(w, act, caller):
    """The records the refused call left."""
    before = len(w.audit.events())
    code(lambda: act(w, caller))
    left = w.audit.events()[before:]
    assert left and left[-1].decision == "deny"
    assert w.audit.for_tenant("t-b") == ()
    return left


@pytest.mark.parametrize("who", ["p-clerk", "p-owner"])
@pytest.mark.parametrize("act", NAMED)
def test_a_refused_member_of_one_company_writes_nothing_into_another_ones_log(m, act, who):
    last = refused(m, NAMED[act], m.claims(who, mfa=who == "p-owner"))[-1]
    assert (last.tenant, last.subject) == ("t-a", who)  # their own company sees who tried


@pytest.mark.parametrize("act", NAMED)
def test_a_refused_staff_account_is_recorded_in_the_platform_log(m, act):
    last = refused(m, NAMED[act], m.staff_claims())[-1]
    assert (last.tenant, last.subject) == (None, "s-1")


@pytest.mark.parametrize("act", NAMED)
def test_a_sign_in_that_has_ended_still_names_its_own_company(m, act):
    c = m.claims("p-clerk", mfa=False)
    m.clock.advance(3600)
    assert refused(m, NAMED[act], c)[-1].tenant == "t-a"


@pytest.mark.parametrize("act", {**NAMED, **OWN})
def test_claims_that_identity_did_not_make_name_no_company(m, act):
    fake = forged(m.claims("p-owner"), tenant="t-b", subject=TEXT)
    assert {e.tenant for e in refused(m, {**NAMED, **OWN}[act], fake)} == {None}


def test_a_refusal_in_ones_own_company_stays_in_its_log(m):
    c = m.claims("p-clerk", mfa=False)
    code(lambda: m.idn.remove_membership(c, "p-owner", "t-a"))
    e = m.audit.for_tenant("t-a")[-1]
    assert (e.action, e.decision, e.code, e.subject, e.detail) == (
        "membership.remove", "deny", "IDN-080", "p-clerk", "person=p-owner")


@pytest.mark.parametrize("act", [
    lambda w, c: w.idn.verify_customer_token(TEXT, "t-b"),
    lambda w, c: w.idn.verify_customer_token(w.login("p-clerk", mfa=False).access_token, "t-b"),
    lambda w, c: w.idn.refresh(TEXT, "t-b"),
    lambda w, c: w.support.approve(c, TEXT), lambda w, c: w.support.revoke(c, TEXT)],
    ids=["token", "token of another company", "refresh", "approve", "end"])
def test_an_act_that_is_recorded_where_the_call_says_carries_no_text_of_the_caller(m, act):
    code(lambda: act(m, m.claims("p-clerk", mfa=False)))
    assert m.audit.events()[-1].decision == "deny"
    assert [(e.subject, e.detail) for e in m.audit.for_tenant("t-b")] in ([], [(None, "")])


# the two acts of our staff that name a company: the company sees ours, and nobody else's try
VISIT = {
    "ask for a visit": lambda w, c: w.support.request(c, "t-b", TEXT, frozenset({TEXT}), 60),
    "use a visit": lambda w, c: w.support.check_access(c, TEXT, "t-b", TEXT),
}


@pytest.mark.parametrize("ended", [False, True], ids=["signed in", "sign-in has ended"])
@pytest.mark.parametrize("act", VISIT)
def test_a_customer_who_plays_support_for_another_company_is_recorded_in_their_own_log(m, act, ended):
    c = m.claims("p-clerk", mfa=False)
    m.clock.advance(3600 if ended else 0)
    last = refused(m, VISIT[act], c)[-1]
    assert (last.tenant, last.subject, last.detail) == ("t-a", "p-clerk", "")


@pytest.mark.parametrize("act", VISIT)
def test_a_support_act_with_claims_that_identity_did_not_make_is_recorded_in_the_platform_log(m, act):
    for real in (m.claims("p-owner"), m.staff_claims()):
        last = refused(m, VISIT[act], forged(real, subject=TEXT))[-1]
        assert (last.tenant, last.subject, last.detail) == (None, None, "")
    assert refused(m, VISIT[act], None)[-1].tenant is None


@pytest.mark.parametrize("act", VISIT)
def test_a_company_sees_a_refused_support_act_of_our_staff(m, act):
    c = m.staff_claims()
    code(lambda: VISIT[act](m, c))
    m.clock.advance(3600)  # also with a sign-in that has ended, then without a name
    code(lambda: VISIT[act](m, c))
    assert [(e.decision, e.subject, e.detail) for e in m.audit.for_tenant("t-b")] == [
        ("deny", "s-1", ""), ("deny", None, "")]


DECIDE = {"approve": lambda w, c, gid: w.support.approve(c, gid), "end": lambda w, c, gid: w.support.revoke(c, gid)}


@pytest.mark.parametrize("ended", [False, True], ids=["signed in", "sign-in has ended"])
@pytest.mark.parametrize("act", DECIDE)
def test_an_owner_who_decides_on_the_visit_of_another_company_is_named_only_in_their_own_log(m, act, ended):
    c = m.claims("p-owner")
    m.clock.advance(3600 if ended else 0)
    gid = m.support.request(m.staff_claims(), "t-b", "Customer ticket 12", frozenset({"read:invoices"}), 3600)
    before = m.audit.for_tenant("t-b")
    assert code(lambda: DECIDE[act](m, c, gid)) == ("IDN-004" if ended else "IDN-042")
    assert m.audit.for_tenant("t-b") == before
    e = m.audit.for_tenant("t-a")[-1]
    assert (e.decision, e.subject, e.detail) == ("deny", None if ended else "p-owner", gid)


@pytest.mark.parametrize("act", DECIDE)
def test_a_company_sees_when_our_staff_try_to_decide_on_a_visit_to_it(m, act):
    gid = m.support.request(m.staff_claims(), "t-b", "Customer ticket 12", frozenset({"read:invoices"}), 3600)
    code(lambda: DECIDE[act](m, m.staff_claims(), gid))
    e = m.audit.for_tenant("t-b")[-1]
    assert (e.decision, e.subject, e.detail) == ("deny", "s-1", gid)
    seen = m.audit.for_tenant("t-b")
    code(lambda: DECIDE[act](m, forged(m.claims("p-owner"), subject=TEXT), gid))  # and nobody else's
    e = m.audit.events()[-1]
    assert (e.decision, e.subject, e.tenant, m.audit.for_tenant("t-b")) == ("deny", None, None, seen)


@pytest.mark.parametrize("status", GrantStatus)
@pytest.mark.parametrize("act", DECIDE)
def test_the_answer_does_not_tell_whether_a_visit_of_another_company_exists(m, act, status):
    """The same code, line, log record and reads for a visit of another company and for an id nobody has."""
    gid = m.support.request(m.staff_claims(), "t-b", "Customer ticket 12", frozenset({"read:invoices"}), 3600)
    m.repo.put_grant(dataclasses.replace(m.repo.get_grant(gid), status=status))
    c, seen = m.claims("p-owner"), []
    for name in [n for n in dir(m.repo) if n.startswith("get_")]:
        setattr(m.repo, name, lambda *a, _read=getattr(m.repo, name), _n=name: (seen.append(_n), _read(*a))[1])

    def answer(shown):
        seen.clear()
        with pytest.raises(IdentityError) as refusal:
            DECIDE[act](m, c, shown)
        e = m.audit.events()[-1]
        return (refusal.value.code, str(refusal.value), refusal.value.public_message, list(seen),
                (e.action, e.decision, e.code, e.subject, e.tenant, e.detail.replace(shown, "ID")))
    there = answer(gid)
    assert there == answer("no-such-visit") and there[0] == "IDN-042"
    assert m.repo.get_grant(gid).status is status


@pytest.mark.parametrize("act, want", [("approve", "IDN-041"), ("end", "IDN-006")])
def test_our_staff_read_the_same_for_a_visit_and_for_an_id_nobody_has(m, act, want):
    """Neither act is for staff, so the answer needs no look at the visit."""
    gid = m.support.request(m.staff_claims(), "t-b", "Customer ticket 12", frozenset({"read:invoices"}), 3600)
    assert [code(lambda: DECIDE[act](m, m.staff_claims(), shown)) for shown in (gid, "no-such-visit")] == [want] * 2


# --- acts of staff and of the platform --------------------------------------------------------------------------
def test_a_support_visit_is_named_only_in_the_log_of_its_own_company(m):
    staff = m.staff_claims()
    gid = m.support.request(staff, "t-a", "Customer ticket 12", frozenset({"read:invoices"}), 3600)
    for shown, detail in ((TEXT, ""), (gid, ""), (None, "")):  # text, a visit to another company, no text
        assert code(lambda: m.support.check_access(staff, shown, "t-b", "read:invoices")) == "IDN-042"
        e = m.audit.for_tenant("t-b")[-1]
        assert (e.action, e.decision, e.subject, e.detail) == ("support.access", "deny", "s-1", detail)
    assert code(lambda: m.support.check_access(staff, gid, "t-a", "read:invoices")) == "IDN-042"
    assert m.audit.for_tenant("t-a")[-1].detail == gid


@pytest.mark.parametrize("caller", ["other service", "garbage"])
def test_whoever_is_not_the_agent_runtime_writes_nothing_into_a_companys_log(caller):
    w, grants = _world()
    token = _service_token(w, "svc-other", "wl-other") if caller == "other service" else "x.y.z"
    refused(w, lambda *_: _mint(w, grants, token, tenant="t-b", agent_id=TEXT, run_id=TEXT, thread_id=TEXT), None)
    code(lambda: _mint(w, grants, _service_token(w), tenant="t-b"))  # the runtime itself is named there
    assert [(e.action, e.subject) for e in w.audit.for_tenant("t-b")] == [("agent_run.issue", "svc-runtime")]


def test_a_role_check_for_somebody_who_is_no_member_stays_out_of_the_companys_log(m):
    refused(m, lambda w, _: w.idn.check_role_grant(TEXT, "t-b", RoleInfo("owner")), None)
    m.idn.check_role_grant("p-acct", "t-b", RoleInfo("sales"))
    m.repo.bump_membership_session("p-acct", "t-b", status=MembershipStatus.SUSPENDED)
    code(lambda: m.idn.check_role_grant("p-acct", "t-b", RoleInfo("sales")))
    assert [(e.decision, e.subject) for e in m.audit.for_tenant("t-b")] == [("allow", "p-acct"), ("deny", "p-acct")]


@pytest.mark.parametrize("name", [TEXT, "p-clerk"], ids=["any text", "a member of another company"])
def test_a_failed_sign_in_is_in_the_companys_log_only_for_its_members(m, name):
    def attempt(w, who):
        w.mfa.svc.sign_in(Realm.CUSTOMER, who, "wrong", tenant_id="t-b", source="ip-1")
    assert refused(m, attempt, name)[-1].subject == name  # the platform log keeps it
    code(lambda: attempt(m, "p-acct"))
    assert [(e.action, e.code, e.subject) for e in m.audit.for_tenant("t-b")] == [("mfa.signin", "IDN-060", "p-acct")]
