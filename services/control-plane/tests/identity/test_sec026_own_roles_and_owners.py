"""ADR-0118 (SEC-026): nobody changes their own roles, a grant names a role the company has, a company keeps an owner
also when roles move during another act, and no act of our staff lacks its line in the log."""
import dataclasses

import pytest
from conftest import ADMIN, OWNER, SALES
from test_plt034 import code
from test_sec026_caller_checks import pay, refused, run, s, unspent  # noqa: F401  (s is a fixture)
from test_sec026_reasons_and_roles import INTENT, change, store, take, told
from test_sec026_role_scope import hold
from test_sec026_tenant_suspension import WHY, ask, failing
from test_sec026_tenant_suspension import s as admins  # noqa: F401  (a fixture)

from identity import RoleInfo
from identity.bindings import ROLE_GRANT, ROLE_REMOVE, role_change_digest
from identity.errors import public_text

PARTNER = RoleInfo("partner", functions=frozenset({"owner"}), scope_type="company")  # a second owner role


def before_the_write(w, act):
    """`act` lands after every check of the service, once, when the store is asked to write."""
    write = w.repo._write_membership

    def late(*a):
        w.repo._write_membership = write
        act()
        return write(*a)
    w.repo._write_membership = late


def leave(w, who):
    c = w.claims(who)
    run(w, "remove", c, who, pay(w, "remove", c, who))


# --- one's own roles --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("who, role", [("p-owner", OWNER), ("p-owner", SALES), ("p-admin", ADMIN), ("p-admin", OWNER),
                                       ("p-admin", SALES), ("p-acct", SALES), ("p-clerk", SALES)])
@pytest.mark.parametrize("action", [ROLE_GRANT, ROLE_REMOVE])
def test_nobody_gives_themselves_a_role_or_takes_one_of_their_own(s, action, who, role):  # noqa: F811
    s.resolver.roles[("t-a", who)] = (*s.resolver.roles[("t-a", who)], role)
    c, row = s.claims(who, mfa=who != "p-clerk"), s.repo.get_membership(who, "t-a")
    b = action, who, role_change_digest(action, "t-a", who, role)
    t = s.put_ticket(c, *b)
    assert code(lambda: change(s, action, c, who, role, t)) == "IDN-090"
    deny = s.audit.events()[-1]
    assert (deny.action, deny.decision, deny.code, deny.subject, deny.tenant) == (action, "deny", "IDN-090", who, "t-a")
    assert unspent(s, c, t, b) and s.repo.get_membership(who, "t-a") == row


def test_the_refusal_says_who_can_do_it():
    en, ar = public_text("IDN-090"), public_text("IDN-090", "ar")
    assert "another owner or admin of the whole company" in en and "another owner of the whole company" in en
    assert "مالك آخر أو مشرف آخر للشركة كلها" in ar and "من مالك آخر للشركة كلها" in ar


# --- the role as the company defines it --------------------------------------------------------------------------------
@pytest.mark.parametrize("role", [dataclasses.replace(OWNER, functions=frozenset(), is_admin=False),
                                  dataclasses.replace(SALES, functions=frozenset()), RoleInfo("none", scope_type="company")],
                         ids=["an owner role in disguise", "another definition", "a role nobody defined"])
def test_a_role_the_company_does_not_define_like_this_is_not_given(s, role):  # noqa: F811
    c = s.claims("p-admin")
    b = ROLE_GRANT, "p-acct", role_change_digest(ROLE_GRANT, "t-a", "p-acct", role)
    t = s.put_ticket(c, *b)
    assert code(lambda: change(s, ROLE_GRANT, c, "p-acct", role, t)) == "IDN-012"
    assert "reason=role_not_defined" in s.audit.events()[-1].detail and unspent(s, c, t, b)


def no_answer(w):
    w.resolver.role_definitions = lambda tenant_id: (_ for _ in ()).throw(RuntimeError("down"))


@pytest.mark.parametrize("broken", [no_answer, lambda w: setattr(w.resolver, "role_definitions", None),
                                    lambda w: setattr(w.resolver, "defined", None),
                                    lambda w: setattr(w.resolver, "defined", (SALES, "sales"))],
                         ids=["down", "cannot say", "nothing", "not only roles"])
def test_without_a_sure_answer_about_the_definitions_no_role_is_given(s, broken):  # noqa: F811
    broken(s)
    assert code(lambda: change(s, ROLE_GRANT, s.claims("p-owner"), "p-acct", SALES)) == "IDN-012"


def test_what_another_company_defines_does_not_count(s):  # noqa: F811
    s.resolver.role_definitions = {"t-a": (SALES,), "t-b": (ADMIN,)}.get
    change(s, ROLE_GRANT, s.claims("p-owner"), "p-acct", SALES)
    assert code(lambda: change(s, ROLE_GRANT, s.claims("p-owner"), "p-acct", ADMIN)) == "IDN-012"


def test_a_role_that_the_company_redefines_while_identity_answers_is_not_given(s):  # noqa: F811
    redeem = s.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        s.resolver.defined = (dataclasses.replace(SALES, is_admin=True),)
    s.idn.step_up_redeemer = slow
    assert code(lambda: change(s, ROLE_GRANT, s.claims("p-owner"), "p-acct", SALES)) == "IDN-012"


# --- a company keeps an owner ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("act, who", [("remove", "p-admin"), ("suspend", "p-admin"), ("remove", "p-acct")],
                         ids=["removed", "paused", "leaves"])
@pytest.mark.parametrize("moment", ["_other_owners", "the write"])
def test_somebody_who_becomes_the_only_owner_meanwhile_stays(s, act, who, moment):  # noqa: F811
    hold(s, "p-owner2", SALES)

    def handed_over():
        change(s, ROLE_GRANT, s.claims("p-owner"), "p-acct", OWNER)
        hold(s, "p-acct", OWNER)
        leave(s, "p-owner")
    c = s.claims(who)
    t = pay(s, act, c, "p-acct")
    ask, calls = s.idn._other_owners, []

    def between(*a):  # the last check has read the roles of the member, and now asks who else is an owner
        calls.append(a)
        if len(calls) == 2:
            s.idn._other_owners = ask
            handed_over()
        return ask(*a)
    if moment == "the write":
        before_the_write(s, handed_over)
    else:
        s.idn._other_owners = between
    assert code(lambda: run(s, act, c, "p-acct", t)) == "IDN-082"
    assert s.repo.get_membership("p-owner", "t-a") is None
    s.idn.active_membership("p-acct", "t-a")


def test_a_company_whose_owners_cannot_sign_in_can_still_remove_a_member(s):  # noqa: F811
    for pid in ("p-owner", "p-owner2"):
        s.repo._store_person(dataclasses.replace(s.repo.get_person(pid), mfa_enrolled=False))
    c = s.claims("p-admin")
    run(s, "remove", c, "p-clerk", pay(s, "remove", c, "p-clerk"))
    assert s.repo.get_membership("p-clerk", "t-a") is None


@pytest.fixture
def two(s):  # noqa: F811
    """p-owner2 is an owner twice; the role store still answers as before, whatever is taken."""
    s.resolver.defined += (PARTNER,)
    hold(s, "p-owner2", OWNER, PARTNER)
    return s


def test_somebody_with_a_second_owner_role_is_still_the_owner_who_stays(two):
    change(two, ROLE_REMOVE, two.claims("p-owner"), "p-owner2", OWNER)
    leave(two, "p-owner")
    assert code(lambda: leave(two, "p-owner2")) == "IDN-082"


def test_somebody_whose_two_owner_roles_go_is_not_the_owner_who_stays(two):
    for role in (OWNER, PARTNER):
        change(two, ROLE_REMOVE, two.claims("p-owner"), "p-owner2", role)
    assert code(lambda: leave(two, "p-owner")) == "IDN-082"
    change(two, ROLE_GRANT, two.claims("p-owner"), "p-owner2", PARTNER)  # one of them given again is enough
    leave(two, "p-owner")


def test_an_owner_role_counts_only_once_it_is_there(two):
    hold(two, "p-owner2", OWNER)
    change(two, ROLE_REMOVE, two.claims("p-owner"), "p-owner2", OWNER)
    change(two, ROLE_GRANT, two.claims("p-owner"), "p-owner2", PARTNER)
    assert code(lambda: leave(two, "p-owner")) == "IDN-082"
    hold(two, "p-owner2", PARTNER)
    leave(two, "p-owner")


# --- the log ----------------------------------------------------------------------------------------------------------
def test_no_suspension_waits_for_a_second_admin_without_its_line(admins):  # noqa: F811
    failing(admins, lambda kw: kw["action"] == "tenant.suspend.request" and kw["decision"] == "allow")
    with pytest.raises(RuntimeError):
        ask(admins)
    assert not admins.repo._tenant_changes


def test_the_line_of_a_request_names_it_also_when_the_store_fails(admins):  # noqa: F811
    cid = ask(admins)
    line = admins.audit.events()[-1]
    assert (line.decision, line.detail, line.reason) == ("allow", f"tenant=t-a change={cid}", WHY)
    admins.repo.put_tenant_change = lambda change: (_ for _ in ()).throw(RuntimeError("down"))
    with pytest.raises(RuntimeError):
        ask(admins)
    first, then = admins.audit.events()[-2:]
    assert (first.decision, then.decision, then.code) == ("allow", "deny", "ERROR") and first.detail == then.detail


def test_a_staff_role_whose_last_line_fails_is_not_confirmed_and_a_second_call_finishes_it(admins):  # noqa: F811
    calls, real = store(admins), admins.audit.record
    failing(admins, lambda kw: kw["action"] == "staff.role.remove")
    assert code(lambda: take(admins)) == "IDN-074"
    assert calls and told(admins) == [INTENT]
    admins.audit.record = real
    take(admins)
    assert told(admins) == [INTENT, INTENT, ("staff.role.remove", *INTENT[1:])]


def test_the_text_about_a_reason_names_the_line_break():
    assert "without line breaks" in public_text("IDN-089") and "Extra spaces do not count towards the 10" in public_text("IDN-089")
    assert "دون فواصل أسطر" in public_text("IDN-089", "ar") and "المسافات الزائدة ضمن الحد الأدنى" in public_text("IDN-089", "ar")
