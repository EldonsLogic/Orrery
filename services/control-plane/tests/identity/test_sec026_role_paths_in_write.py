"""ADR-0118 (SEC-026): leaving, giving a role, taking one and taking a staff role ask, in the store's own write, whether
the person who acts still counts; and these paths keep the scope rule of `test_sec026_role_scope.py`."""
import dataclasses

import pytest
from conftest import ADMIN, OWNER, SALES
from test_plt034 import code
from test_sec026_actor_in_write import just_before
from test_sec026_caller_checks import LOST, pay, refused, run, s, unspent  # noqa: F401  (s is a fixture)
from test_sec026_reasons_and_roles import INTENT, change, store, take, told
from test_sec026_role_scope import NOT_COMPANY, hold, scoped
from test_sec026_tenant_suspension import s as admins  # noqa: F401  (a fixture)

from identity import PrincipalKind
from identity.bindings import ROLE_GRANT, ROLE_REMOVE, role_change_digest

BRANCH_OWNER = scoped(OWNER, "branch")


def leave(w, c, who):
    run(w, "remove", c, who, pay(w, "remove", c, who))


# --- the person who acts still counts inside the write ------------------------------------------------------------
# path: whose row it is, the last step before the store writes, the act of p-owner
PATHS = {
    "an owner leaves": ("p-owner", "remove_membership_recording_version", lambda w, c: leave(w, c, "p-owner")),
    "a member leaves": ("p-owner", "remove_membership_recording_version", lambda w, c: (
        hold(w, "p-owner", SALES), leave(w, c, "p-owner"))),  # no owner's row, so only the person who acts is asked for
    "give a role that needs the second factor": (
        "p-acct", "bump_membership_session", lambda w, c: change(w, ROLE_GRANT, c, "p-acct", ADMIN)),
    "give another role": ("p-clerk", "confirm_membership", lambda w, c: change(w, ROLE_GRANT, c, "p-clerk", SALES)),
    "take a role": ("p-clerk", "bump_membership_session", lambda w, c: change(w, ROLE_REMOVE, c, "p-clerk", SALES)),
    "take the owner role": (
        "p-owner2", "bump_membership_session", lambda w, c: change(w, ROLE_REMOVE, c, "p-owner2", OWNER)),
    "step down": ("p-owner", "bump_membership_session", lambda w, c: change(w, ROLE_REMOVE, c, "p-owner", OWNER))}


@pytest.fixture
def three(s):  # noqa: F811
    """An owner stays, whoever goes, so only the question about the person who acts can refuse."""
    s.add_person("p-owner3", "owner3@example.test", mfa=True)
    s.resolver.roles[("t-a", "p-owner3")] = (OWNER,)
    return s


@pytest.mark.parametrize("lost", LOST)
@pytest.mark.parametrize("path", PATHS)
def test_somebody_who_lost_access_just_before_the_write_completes_none_of_these(three, path, lost):
    target, step, act = PATHS[path]
    c, left = three.claims("p-owner"), []

    def late(w):
        LOST[lost](w)
        left.append(w.repo.get_membership(target, "t-a"))
    just_before(three, step, late)
    gone = lost == "removed" and target == "p-owner"  # their own row is not there any more
    assert code(lambda: act(three, c)) == ("IDN-083" if gone else "IDN-009")
    assert three.repo.get_membership(target, "t-a") == left[0]
    deny = three.audit.events()[-1]
    assert (deny.decision, deny.subject, deny.tenant) == ("deny", "p-owner", "t-a") and (gone or "caller_gone" in deny.detail)


@pytest.mark.parametrize("path", PATHS)
def test_the_store_asks_in_the_same_step_as_the_write(three, path):
    asks, held = three.repo.still_signed_in, []

    def watched(*a):
        held.append(three.repo._staff_lock.locked())
        return asks(*a)
    three.repo.still_signed_in = watched
    PATHS[path][2](three, three.claims("p-owner"))
    assert held == [True]


def test_a_role_without_the_second_factor_changes_nothing_on_the_row(s):  # noqa: F811
    before = s.repo.get_membership("p-clerk", "t-a")
    change(s, ROLE_GRANT, s.claims("p-owner"), "p-clerk", SALES)
    assert s.repo.get_membership("p-clerk", "t-a") == before
    assert code(lambda: s.repo.confirm_membership("p-clerk", "t-a", None)) == "IDN-009"  # nobody is named who acts
    assert s.repo.confirm_membership("p-new", "t-a", s.claims("p-owner")) is False


@pytest.mark.parametrize("lost", [
    lambda w: w.repo.bump_staff_session("s-admin3", None),
    lambda w: w.repo._store_staff(dataclasses.replace(w.repo.get_staff("s-admin3"), active=False)),
    lambda w: w.repo._store_staff(dataclasses.replace(w.repo.get_staff("s-admin3"), kind=PrincipalKind.SERVICE)),
    lambda w: w.repo._staff.pop("s-admin3")], ids=["signed out", "account closed", "no person any more", "removed"])
@pytest.mark.parametrize("step", ["bump_staff_session", "_cas_staff_pair"], ids=["before the store", "inside it"])
def test_an_admin_who_lost_access_just_before_the_write_takes_no_staff_role(admins, step, lost):  # noqa: F811
    calls, before = store(admins), admins.repo.get_staff("s-admin")
    just_before(admins, step, lost)
    assert code(lambda: take(admins)) == "IDN-009"
    assert not calls and admins.repo.get_staff("s-admin") == before
    assert told(admins) == [INTENT, ("staff.role.remove", "deny", "IDN-009", "reason=caller_gone " + INTENT[3])]


def test_a_sign_in_while_the_role_store_answers_does_not_stay(admins):  # noqa: F811
    store(admins)
    real, theirs = admins.idn.staff_roles.remove_staff_role, []

    def slow(*a):
        theirs.append(admins.staff_claims("s-admin"))
        admins.repo.bump_staff_session("s-admin3", None)  # and the admin who acts goes: what was allowed is finished
        real(*a)
    admins.idn.staff_roles.remove_staff_role = slow
    take(admins)
    assert code(lambda: admins.idn._live_staff(theirs[0])) == "IDN-009"
    assert told(admins)[-1][:3] == ("staff.role.remove", "allow", "OK")


def test_an_admin_takes_another_role_of_their_own(admins):  # noqa: F811
    calls = store(admins)
    take(admins, who="s-admin")
    assert calls == [("s-admin", "component_reviewer")] and told(admins)[-1][:2] == ("staff.role.remove", "allow")


# --- the scope of a role ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("action", [ROLE_GRANT, ROLE_REMOVE])
@pytest.mark.parametrize("role", [ADMIN, OWNER], ids=["admin", "owner"])
@pytest.mark.parametrize("scope", NOT_COMPANY)
def test_a_role_for_a_part_of_the_company_changes_nobodys_role(s, action, role, scope):  # noqa: F811
    hold(s, "p-admin", scoped(role, scope))
    assert code(lambda: change(s, action, s.claims("p-admin"), "p-clerk", SALES)) == "IDN-080"


@pytest.mark.parametrize("scope", ["company", "branch", "warehouse", "own_records"])
def test_only_an_owner_of_the_whole_company_gives_or_takes_an_owner_role_of_any_scope(s, scope):  # noqa: F811
    role = scoped(OWNER, scope)
    hold(s, "p-admin", ADMIN, BRANCH_OWNER)  # an owner of one branch is no owner here
    hold(s, "p-owner2", role)
    c, owner = s.claims("p-admin"), s.claims("p-owner")
    assert code(lambda: change(s, ROLE_GRANT, c, "p-acct", role)) == "IDN-081"
    assert code(lambda: change(s, ROLE_REMOVE, c, "p-owner2", role)) == "IDN-081"
    change(s, ROLE_GRANT, owner, "p-acct", role)
    change(s, ROLE_REMOVE, owner, "p-owner2", role)


@pytest.mark.parametrize("role", [SALES, ADMIN, OWNER], ids=["member", "admin", "owner"])
@pytest.mark.parametrize("scope", ["", None])
def test_a_role_of_no_stated_scope_is_not_given(s, role, scope):  # noqa: F811
    """Its holder could not be signed out, paused or removed by anybody afterwards."""
    c, role = s.claims("p-owner"), scoped(role, scope)
    b = ROLE_GRANT, "p-acct", role_change_digest(ROLE_GRANT, "t-a", "p-acct", role)
    t = s.put_ticket(c, *b)
    assert code(lambda: change(s, ROLE_GRANT, c, "p-acct", role, t)) == "IDN-012"
    assert "reason=role_scope_missing" in s.audit.events()[-1].detail and unspent(s, c, t, b)


@pytest.mark.parametrize("field, value", [("scope_type", 7), ("functions", ["sales"]), ("functions", None),
                                          ("is_admin", 0)])
def test_a_role_that_nobody_could_read_afterwards_is_not_given(s, field, value):  # noqa: F811
    """`resolve_roles` refuses such a role, so its holder could not sign in any more."""
    c = s.claims("p-owner")
    assert code(lambda: change(s, ROLE_GRANT, c, "p-acct", dataclasses.replace(SALES, **{field: value}), None)) == "IDN-012"


@pytest.mark.parametrize("action, pid", [(ROLE_GRANT, "p-clerk"), (ROLE_REMOVE, "p-admin")])
def test_a_ticket_for_a_branch_does_not_pay_for_the_whole_company(s, action, pid):  # noqa: F811
    wide, c = scoped(SALES, "company"), s.claims("p-owner")
    hold(s, "p-admin", SALES, wide)
    t = s.put_ticket(c, action, pid, role_change_digest(action, "t-a", pid, SALES))
    assert code(lambda: change(s, action, c, pid, wide, t)) == "IDN-065"


def test_the_owner_role_with_another_scope_is_not_the_role_they_hold(s):  # noqa: F811
    """Taken for a role of a branch, the last owner's own role could go without the question who stays."""
    hold(s, "p-owner2", ADMIN)
    assert code(lambda: change(s, ROLE_REMOVE, s.claims("p-owner"), "p-owner", BRANCH_OWNER)) == "IDN-012"


def test_an_owner_role_of_a_branch_does_not_make_somebody_the_owner_who_stays(s):  # noqa: F811
    """One steps down and gets a branch; until the role store is written they still look like an owner there."""
    change(s, ROLE_REMOVE, s.claims("p-owner"), "p-owner", OWNER)
    two = s.claims("p-owner2")
    change(s, ROLE_GRANT, two, "p-owner", BRANCH_OWNER)
    assert s.repo.get_membership("p-owner", "t-a").owner_role_ending is True
    refused(s, "remove", two, "p-owner2", "IDN-082", pay(s, "remove", two, "p-owner2"))


def test_the_last_owner_gives_a_branch_back_and_stays_the_owner(s):  # noqa: F811
    hold(s, "p-owner", OWNER, BRANCH_OWNER)
    hold(s, "p-owner2", ADMIN)
    change(s, ROLE_REMOVE, s.claims("p-owner"), "p-owner", BRANCH_OWNER)
    assert s.repo.get_membership("p-owner", "t-a").owner_role_ending is False
    assert code(lambda: change(s, ROLE_REMOVE, s.claims("p-owner"), "p-owner", OWNER)) == "IDN-082"


# --- leaving ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("scope", ["branch", "warehouse", "own_records"])
@pytest.mark.parametrize("role", [SALES, ADMIN, OWNER], ids=["member", "admin", "owner"])
def test_a_member_of_any_part_of_the_company_leaves_on_their_own(s, role, scope):  # noqa: F811
    hold(s, "p-acct", scoped(role, scope))
    leave(s, s.claims("p-acct"), "p-acct")
    assert s.repo.get_membership("p-acct", "t-a") is None


def test_the_owner_of_a_branch_leaves_only_while_an_owner_of_the_whole_company_can_sign_in(s):  # noqa: F811
    hold(s, "p-acct", BRANCH_OWNER)
    hold(s, "p-owner2", ADMIN)
    s.repo._store_person(dataclasses.replace(s.repo.get_person("p-owner"), mfa_enrolled=False))
    c = s.claims("p-acct")
    refused(s, "remove", c, "p-acct", "IDN-082", pay(s, "remove", c, "p-acct"))


@pytest.mark.parametrize("scope", ["", None])
def test_somebody_with_a_role_of_no_stated_scope_does_not_leave_this_way(s, scope):  # noqa: F811
    hold(s, "p-acct", scoped(SALES, scope))
    c = s.claims("p-acct")
    refused(s, "remove", c, "p-acct", "IDN-012", pay(s, "remove", c, "p-acct"))
