"""ADR-0118 (SEC-026): a decision on a support visit and the switch of the second factor for everybody ask, in the same
step as the write, whether the person who acts is still signed in; the role is asked for again after the ticket. The
same for acts on members and staff: `test_sec026_caller_checks.py`."""
import dataclasses

import pytest
from conftest import ADMIN, SALES
from test_plt034 import code
from test_sec026_caller_checks import LOST, members, s  # noqa: F401  (s is a fixture)
from test_sec026_role_scope import hold, let_in, ticket_for, visit  # noqa: F401  (visit is a fixture)

from identity import GrantStatus, IdentityError
from identity.errors import public_text
from identity.service import MFA_FOR_ALL_ACTION, tenant_mfa_digest
from identity.support import APPROVE_ACTION, REVOKE_ACTION

DECIDE = {"approve": APPROVE_ACTION, "revoke": REVOKE_ACTION}


def just_before(w, step, change):
    """`change` lands after every check of the service, when the store is asked to write."""
    write = getattr(w.repo, step)

    def late(*a, **kw):
        setattr(w.repo, step, write)
        change(w)
        return write(*a, **kw)
    setattr(w.repo, step, late)


def while_identity_answers(w, change):
    redeem = w.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        change(w)
    w.idn.step_up_redeemer = w.support._step_up = slow


def decide(w, act, c):
    getattr(w.support, act)(c, w.gid, ticket_for(w, c, DECIDE[act]))


def switch(w, c, on):
    w.idn.set_tenant_mfa_for_all(c, "t-a", on, w.put_ticket(c, MFA_FOR_ALL_ACTION, "t-a", tenant_mfa_digest("t-a", on)))


def flag(w):
    return w.repo.get_tenant("t-a").mfa_for_all


# --- a support visit ---------------------------------------------------------------------------------
@pytest.mark.parametrize("lost", LOST.values(), ids=LOST)
@pytest.mark.parametrize("act", DECIDE)
def test_somebody_who_lost_access_just_before_the_write_decides_no_visit(visit, act, lost):  # noqa: F811
    if act == "revoke":
        let_in(visit)
    c, before = visit.claims("p-owner"), visit.repo.get_grant(visit.gid)
    just_before(visit, "transition_grant", lost)
    assert code(lambda: decide(visit, act, c)) == "IDN-009"
    assert visit.repo.get_grant(visit.gid) == before
    deny = visit.audit.events()[-1]
    assert (deny.decision, deny.subject, deny.tenant) == ("deny", "p-owner", "t-a") and "caller_gone" in deny.detail
    assert not [e for e in visit.audit.events() if e.action == "support.granted" and act == "approve"]


def test_an_approver_whose_role_went_while_identity_answered_lets_nobody_in(visit):  # noqa: F811
    c = visit.claims("p-admin")
    while_identity_answers(visit, lambda w: hold(w, "p-admin", SALES))
    assert code(lambda: decide(visit, "approve", c)) == "IDN-040"
    assert visit.repo.get_grant(visit.gid).status is GrantStatus.PENDING


# --- the second factor for everybody --------------------------------------------------------------------
@pytest.mark.parametrize("was, on", [(False, True), (True, False), (True, True)])
@pytest.mark.parametrize("lost", LOST.values(), ids=LOST)
def test_an_owner_who_lost_access_just_before_the_write_switches_nothing(s, lost, was, on):  # noqa: F811
    s.repo.put_tenant(dataclasses.replace(s.repo.get_tenant("t-a"), mfa_for_all=was))
    c, clerk = s.claims("p-owner"), s.repo.get_membership("p-clerk", "t-a")
    just_before(s, "set_tenant_fields", lost)
    assert code(lambda: switch(s, c, on)) == "IDN-009"
    assert flag(s) is was and s.repo.get_membership("p-clerk", "t-a") == clerk  # nobody is signed out either
    deny = s.audit.events()[-1]
    assert (deny.decision, deny.subject, deny.tenant) == ("deny", "p-owner", "t-a") and "caller_gone" in deny.detail


def test_an_owner_whose_role_went_while_identity_answered_switches_nothing(s):  # noqa: F811
    c, before = s.claims("p-owner"), members(s)
    redeem = s.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        hold(s, "p-owner", ADMIN)
    s.idn.step_up_redeemer = slow
    assert code(lambda: switch(s, c, True)) == "IDN-015"
    assert flag(s) is False and members(s) == before


# --- the store ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("act", [lambda w, c: decide(w, "approve", c), lambda w, c: decide(w, "revoke", c),
                                 lambda w, c: switch(w, c, True), lambda w, c: switch(w, c, False)],
                         ids=["approve", "revoke", "switch on", "switch off"])
def test_the_store_asks_for_the_person_in_the_same_step_as_the_write(visit, act):  # noqa: F811
    asks, held = visit.repo.still_signed_in, []

    def watched(*a):
        held.append(visit.repo._staff_lock.locked())
        return asks(*a)
    visit.repo.still_signed_in = watched
    act(visit, visit.claims("p-owner"))
    assert held == [True]


def test_the_store_refuses_a_write_that_names_nobody(visit):  # noqa: F811
    before = visit.repo.get_grant(visit.gid), visit.repo.get_tenant("t-a")
    assert code(lambda: visit.repo.transition_grant(visit.gid, frozenset({GrantStatus.PENDING}),
                                                    {"status": GrantStatus.APPROVED}, None)) == "IDN-009"
    assert code(lambda: visit.repo.set_tenant_fields("t-a", None, mfa_for_all=True)) == "IDN-009"
    assert (visit.repo.get_grant(visit.gid), visit.repo.get_tenant("t-a")) == before


# --- the text of a refused visit -------------------------------------------------------------------------
def test_support_that_comes_too_early_reads_that_the_company_has_to_say_yes_first(visit):  # noqa: F811
    """The request is open and only waits; the same text also answers one that is over."""
    with pytest.raises(IdentityError) as refusal:
        visit.support.check_access(visit.staff_claims(), visit.gid, "t-a", "read:invoices")
    en, ar = refusal.value.public_message, public_text("IDN-042", "ar")
    assert refusal.value.code == "IDN-042" and visit.repo.get_grant(visit.gid).status is GrantStatus.PENDING
    assert "If it is still waiting, an owner or an admin of the whole company has to say yes first" in en
    assert "If it was turned down or is over, support has to send a new request" in en
    assert "إذا كان الطلب لا يزال ينتظر" in ar and "مالك أو مشرف للشركة كلها" in ar and "طلب جديد" in ar
    assert "any more" not in en and "لم يعد" not in ar
