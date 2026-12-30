"""ADR-0118 with the scope of ADR-0159 (SEC-026): only a role for the whole company acts on other members. The
store says what kind of scope a role has and not which branch, so a narrower role acts on nobody else."""
import dataclasses

import pytest
from conftest import ADMIN, OWNER, SALES
from test_plt034 import code
from test_sec026_caller_checks import s  # noqa: F401  (a fixture)
from test_sec026_caller_checks import ACTS, ENDING, binding, members, pay, refused, run, unspent

from identity import GrantStatus, MembershipStatus
from identity.service import MFA_FOR_ALL_ACTION, tenant_mfa_digest
from identity.support import APPROVE_ACTION, REVOKE_ACTION, SupportGrantService, support_grant_digest

NOT_COMPANY = ["branch", "warehouse", "department", "own_records", "assigned_records", "Company", "", None]


def scoped(role, scope):
    return dataclasses.replace(role, scope_type=scope)


def hold(w, who, *roles):
    w.resolver.roles[("t-a", who)] = roles


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("role", [ADMIN, OWNER], ids=["admin", "owner"])
@pytest.mark.parametrize("scope", NOT_COMPANY)
def test_a_role_for_a_part_of_the_company_or_of_no_known_scope_acts_on_nobody_else(s, act, role, scope):
    hold(s, "p-admin", scoped(role, scope))
    c = s.claims("p-admin")
    for target in ("p-clerk", "p-owner"):
        t = pay(s, act, c, target)
        refused(s, act, c, target, "IDN-080", t)
        assert unspent(s, c, t, binding(act, target))


@pytest.mark.parametrize("act", ACTS)
def test_one_role_has_to_be_both_the_admin_and_for_the_whole_company(s, act):
    hold(s, "p-admin", scoped(ADMIN, "branch"), scoped(SALES, "company"))
    refused(s, act, s.claims("p-admin"), "p-clerk", "IDN-080")
    hold(s, "p-admin", ADMIN, scoped(OWNER, "branch"))  # an owner of one branch is no owner towards an owner
    refused(s, act, s.claims("p-admin"), "p-owner", "IDN-081")


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("scope", ["company", "branch", "warehouse", "department", "own_records", "assigned_records"])
def test_a_role_for_the_whole_company_acts_on_a_member_of_any_stated_scope(s, act, scope):
    hold(s, "p-clerk", scoped(SALES, scope))
    c = s.claims("p-admin")
    run(s, act, c, "p-clerk", pay(s, act, c, "p-clerk"))
    assert s.audit.events()[-1].decision == "allow"


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("scope", ["", None])
def test_a_member_with_a_role_of_no_stated_scope_is_left_alone(s, act, scope):
    hold(s, "p-clerk", SALES, scoped(SALES, scope))
    c = s.claims("p-owner")
    t = pay(s, act, c, "p-clerk")
    refused(s, act, c, "p-clerk", "IDN-012", t)
    assert "reason=role_scope_missing" in s.audit.events()[-1].detail and unspent(s, c, t, binding(act, "p-clerk"))


@pytest.mark.parametrize("act", ACTS)
def test_only_an_owner_of_the_whole_company_acts_on_the_owner_of_a_branch(s, act):
    hold(s, "p-owner2", scoped(OWNER, "branch"))
    refused(s, act, s.claims("p-admin"), "p-owner2", "IDN-081")
    c = s.claims("p-owner")
    run(s, act, c, "p-owner2", pay(s, act, c, "p-owner2"))
    assert s.audit.events()[-1].decision == "allow"


@pytest.mark.parametrize("act", ENDING)
@pytest.mark.parametrize("scope", NOT_COMPANY)
def test_the_last_owner_of_the_whole_company_stays_whoever_asks(s, act, scope):
    hold(s, "p-owner2", scoped(OWNER, scope))
    for who, want in (("p-owner", "IDN-082"), ("p-owner2", "IDN-080"), ("p-admin", "IDN-081")):
        c = s.claims(who)
        refused(s, act, c, "p-owner", want, pay(s, act, c, "p-owner"))


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("who, roles, want", [
    ("p-owner", (scoped(OWNER, "branch"),), "IDN-080"), ("p-clerk", (scoped(SALES, None),), "IDN-012")],
    ids=["the caller's became narrower", "the member's went missing"])
def test_a_scope_that_changed_while_identity_answered_stops_the_act(s, act, who, roles, want):
    c = s.claims("p-owner")
    t, redeem = pay(s, act, c, "p-clerk"), s.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        hold(s, who, *roles)
    s.idn.step_up_redeemer = slow
    assert code(lambda: run(s, act, c, "p-clerk", t)) == want
    assert s.repo.get_membership("p-clerk", "t-a").status is MembershipStatus.ACTIVE and not s.repo._revoked_families


@pytest.mark.parametrize("scope", NOT_COMPANY)
def test_everyone_still_ends_their_own_sessions(s, scope):
    hold(s, "p-admin", scoped(ADMIN, scope))
    version = s.repo.get_membership("p-admin", "t-a").session_version
    s.idn.revoke_sessions(s.claims("p-admin"), "p-admin", "t-a", "logout")
    s.idn.end_own_sessions(s.claims("p-admin"))
    assert s.repo.get_membership("p-admin", "t-a").session_version == version + 2


@pytest.mark.parametrize("scope", NOT_COMPANY)
def test_mfa_for_all_ends_every_session_so_it_takes_an_owner_of_the_whole_company(s, scope):
    hold(s, "p-owner2", scoped(OWNER, scope), ADMIN)
    c, before = s.claims("p-owner2"), members(s)
    b = MFA_FOR_ALL_ACTION, "t-a", tenant_mfa_digest("t-a", True)
    t = s.put_ticket(c, *b)
    assert code(lambda: s.idn.set_tenant_mfa_for_all(c, "t-a", True, t)) == "IDN-015"
    assert members(s) == before and s.repo.get_tenant("t-a").mfa_for_all is False and unspent(s, c, t, b)


# --- support visits: letting one in takes the whole company, ending one does not ------------------------------------
@pytest.fixture
def visit(s):  # noqa: F811
    s.support = SupportGrantService(s.idn, step_up=s.mfa.svc.redeem_step_up)
    s.gid = s.support.request(s.staff_claims(), "t-a", "Customer ticket 12", frozenset({"read:invoices"}), 3600)
    return s


def ticket_for(w, c, action):
    return w.put_ticket(c, action, w.gid, support_grant_digest(w.repo.get_grant(w.gid)))


def let_in(w):
    c = w.claims("p-owner")
    w.support.approve(c, w.gid, ticket_for(w, c, APPROVE_ACTION))


@pytest.mark.parametrize("role", [ADMIN, OWNER], ids=["admin", "owner"])
@pytest.mark.parametrize("scope", NOT_COMPANY)
def test_a_role_for_a_part_of_the_company_lets_no_support_in(visit, role, scope):
    hold(visit, "p-admin", scoped(role, scope), scoped(SALES, "company"))
    c, before = visit.claims("p-admin"), visit.repo.get_grant(visit.gid)
    t = ticket_for(visit, c, APPROVE_ACTION)
    assert code(lambda: visit.support.approve(c, visit.gid, t)) == "IDN-040"
    assert visit.repo.get_grant(visit.gid) == before and before.status is GrantStatus.PENDING
    assert unspent(visit, c, t, (APPROVE_ACTION, visit.gid, support_grant_digest(before)))
    assert code(lambda: visit.support.check_access(visit.staff_claims(), visit.gid, "t-a", "read:invoices")) == "IDN-042"


@pytest.mark.parametrize("who", ["p-owner", "p-admin"])
def test_an_owner_or_admin_of_the_whole_company_lets_support_in(visit, who):
    c = visit.claims(who)
    visit.support.approve(c, visit.gid, ticket_for(visit, c, APPROVE_ACTION))
    visit.support.check_access(visit.staff_claims(), visit.gid, "t-a", "read:invoices")


@pytest.mark.parametrize("role", [ADMIN, OWNER], ids=["admin", "owner"])
@pytest.mark.parametrize("scope", ["company", *NOT_COMPANY])
@pytest.mark.parametrize("live", [True, False], ids=["a visit", "a request"])
def test_an_admin_of_any_part_ends_a_visit_and_changes_nothing_else(visit, role, scope, live):
    if live:
        let_in(visit)
    hold(visit, "p-admin", scoped(role, scope))
    c, before, people = visit.claims("p-admin"), visit.repo.get_grant(visit.gid), members(visit)
    assert code(lambda: visit.support.revoke(c, visit.gid)) == "IDN-065"  # the code is still asked for
    visit.support.revoke(c, visit.gid, ticket_for(visit, c, REVOKE_ACTION))
    assert visit.repo.get_grant(visit.gid) == dataclasses.replace(before, status=GrantStatus.REVOKED)
    assert members(visit) == people and visit.audit.events()[-1].subject == "p-admin"
    owner = visit.claims("p-owner")  # an ended visit does not come back
    assert code(lambda: visit.support.approve(owner, visit.gid, ticket_for(visit, owner, APPROVE_ACTION))) == "IDN-042"


def test_somebody_who_is_neither_owner_nor_admin_ends_no_visit(visit):
    let_in(visit)
    c = visit.claims("p-acct")
    assert code(lambda: visit.support.revoke(c, visit.gid, ticket_for(visit, c, REVOKE_ACTION))) == "IDN-040"
    assert visit.repo.get_grant(visit.gid).status is GrantStatus.APPROVED
