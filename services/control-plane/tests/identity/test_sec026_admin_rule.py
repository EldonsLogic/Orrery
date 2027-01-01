"""ADR-0194 point 9 (SEC-026, Q-975): when a role with admin rights is given or taken, one of the two people is an owner
of the whole company. Identity sees only the one who starts; `policy.check_role_change_people` is the rule for both, for
the role store to ask in its write."""
import dataclasses

import pytest
from conftest import ADMIN, FINANCE, OWNER, SALES
from test_plt034 import code
from test_sec026_caller_checks import pay, run, s, unspent  # noqa: F401  (s is a fixture)
from test_sec026_own_roles_and_owners import before_the_write
from test_sec026_reasons_and_roles import change
from test_sec026_role_scope import NOT_COMPANY, hold, scoped

from identity import IdentityError, MembershipStatus, RoleInfo
from identity.bindings import ROLE_GRANT, ROLE_REMOVE, role_change_digest
from identity.errors import MESSAGES, PUBLIC_TEXT, PUBLIC_TEXT_AR
from identity.policy import check_role_change_people, has_admin_rights

LEAD = RoleInfo("team_lead", is_admin=True, functions=frozenset({"sales"}), scope_type="branch")  # a company's own role
PLAIN = dataclasses.replace(LEAD, is_admin=False)
BOTH = [ROLE_GRANT, ROLE_REMOVE]


@pytest.fixture
def w(s):  # noqa: F811
    s.resolver.defined += (LEAD,)
    s.add_person("p-admin2", "admin2@example.test", mfa=True)
    hold(s, "p-admin2", ADMIN)
    return s


def ready(w, action, *roles):
    """p-acct holds the roles when they are to be taken, and not when they are to be given."""
    hold(w, "p-acct", FINANCE, *(roles if action == ROLE_REMOVE else ()))


def pause(w, *people, status=MembershipStatus.SUSPENDED):
    for pid in people:
        w.repo.bump_membership_session(pid, "t-a", None, status=status)


def two(w, starter, approver, role=ADMIN, person="p-acct", signed_in=lambda pid: True):
    check_role_change_people(w.resolver, "t-a", starter, approver, person, role, signed_in)


def fail(*a):
    raise RuntimeError("down")


# --- the rule for both people -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("action", BOTH)
@pytest.mark.parametrize("role", [ADMIN, LEAD], ids=["the admin role", "a role of the company with admin rights"])
def test_one_of_the_two_is_an_owner_when_admin_rights_move(w, action, role):
    ready(w, action, role)
    assert code(lambda: two(w, "p-admin", "p-admin2", role)) == "IDN-091"
    two(w, "p-owner", "p-admin", role)
    two(w, "p-admin", "p-owner", role)
    two(w, "p-owner", "p-owner2", role)


def test_an_owner_role_counts_as_admin_rights_without_the_admin_mark(w):
    for scope in ("company", "branch"):
        assert has_admin_rights(RoleInfo("boss", functions=frozenset({"owner"}), scope_type=scope))
    assert not has_admin_rights(SALES) and not has_admin_rights(FINANCE)
    boss = RoleInfo("boss", functions=frozenset({"owner"}), scope_type="branch")
    w.resolver.defined += (boss,)
    pause(w, "p-owner2")
    w.repo.bump_membership_session("p-owner", "t-a", None, owner_roles_ending=lambda names: names | {"owner"})
    assert code(lambda: change(w, ROLE_GRANT, w.claims("p-owner"), "p-acct", boss)) == "IDN-091"


def test_two_admins_still_change_a_role_without_admin_rights(w):
    two(w, "p-admin", "p-admin2", SALES)
    w.resolver.defined = (OWNER, ADMIN)
    hold(w, "p-acct", PLAIN)  # held, and no longer among the definitions: taking it is still judged as it is held
    two(w, "p-admin", "p-admin2", PLAIN)


def test_a_role_that_gained_admin_rights_is_judged_as_it_is_now(w):
    w.resolver.defined = (OWNER, ADMIN, PLAIN)
    two(w, "p-admin", "p-admin2", PLAIN)
    w.resolver.defined = (OWNER, ADMIN, LEAD)  # approved as it was, written after the company changed the role
    assert code(lambda: two(w, "p-admin", "p-admin2", PLAIN)) == "IDN-012"
    assert code(lambda: two(w, "p-admin", "p-admin2", LEAD)) == "IDN-091"
    hold(w, "p-acct", PLAIN)  # the store still says the old rights for the one who holds it
    assert code(lambda: two(w, "p-admin", "p-admin2", PLAIN)) == "IDN-091"


@pytest.mark.parametrize("scope", NOT_COMPANY)
def test_an_owner_of_a_part_of_the_company_is_not_the_owner_who_is_asked_for(w, scope):
    hold(w, "p-owner2", scoped(OWNER, scope))
    assert code(lambda: two(w, "p-admin", "p-owner2")) == "IDN-080"
    hold(w, "p-owner2", scoped(OWNER, scope), ADMIN)
    assert code(lambda: two(w, "p-admin", "p-owner2")) == "IDN-091"


def test_both_are_owner_or_admin_and_an_owner_starts_what_is_about_an_owner(w):
    hold(w, "p-clerk", SALES)
    for pair in (("p-clerk", "p-owner"), ("p-owner", "p-clerk")):
        assert code(lambda: two(w, *pair)) == "IDN-080"
    assert code(lambda: two(w, "p-admin", "p-owner", OWNER)) == "IDN-081"
    assert code(lambda: two(w, "p-admin", "p-owner", SALES, person="p-owner2")) == "IDN-081"
    two(w, "p-owner", "p-admin", OWNER)


def test_nobody_is_both_people_or_the_one_whose_role_it_is(w):
    assert code(lambda: two(w, "p-owner", "p-owner")) == "IDN-092"
    assert code(lambda: two(w, "p-owner", "p-admin", person="p-admin")) == "IDN-090"
    assert code(lambda: two(w, "p-owner", "p-admin", person="p-owner")) == "IDN-090"
    for nobody in (None, "", 7):
        for pair in ((nobody, "p-owner"), ("p-owner", nobody)):
            assert code(lambda: two(w, *pair)) == "IDN-012"


@pytest.mark.parametrize("answer", [RuntimeError("down"), None, "owner", (OWNER, "x"), (("owner", True),)], ids=str)
@pytest.mark.parametrize("who", ["p-owner", "p-admin", "p-acct"])
def test_what_cannot_be_read_is_refused(w, who, answer):
    w.resolver.roles[("t-a", who)] = answer
    assert code(lambda: two(w, "p-admin", "p-owner")) == "IDN-012"
    assert code(lambda: two(w, "p-owner", "p-admin")) == "IDN-012"


def test_a_role_that_nobody_can_judge_is_refused(w):
    for role in (None, "it_admin", scoped(ADMIN, None), scoped(ADMIN, ""), RoleInfo("it_admin", scope_type="company")):
        assert code(lambda: two(w, "p-owner", "p-admin", role)) == "IDN-012"
    for odd in (RoleInfo(None, scope_type="company"), RoleInfo("", scope_type="company"),
                RoleInfo("x", functions=frozenset({"sales", 7}), scope_type="company")):
        w.resolver.defined += (odd,)  # the company's own list says it, and it is refused all the same
        assert code(lambda: two(w, "p-owner", "p-admin", odd)) == "IDN-012"
        assert code(lambda: two(w, "p-owner", "p-admin", SALES)) == "IDN-012"
        w.resolver.defined = w.resolver.defined[:-1]
    w.resolver.role_definitions = fail
    assert code(lambda: two(w, "p-owner", "p-admin")) == "IDN-012"


def test_the_two_can_still_sign_in_when_the_role_is_written(w):
    for gone in ("p-owner", "p-admin"):
        for pair in (("p-owner", "p-admin"), ("p-admin", "p-owner")):
            assert code(lambda: two(w, *pair, signed_in=lambda pid: pid != gone)) == "IDN-009"
    assert code(lambda: two(w, "p-owner", "p-admin", signed_in=lambda pid: None)) == "IDN-009"
    assert code(lambda: two(w, "p-owner", "p-admin", signed_in=lambda pid: "yes")) == "IDN-009"
    assert code(lambda: two(w, "p-owner", "p-admin", signed_in=fail)) == "IDN-012"


# --- what identity can check when somebody starts ---------------------------------------------------------------------
@pytest.mark.parametrize("action", BOTH)
@pytest.mark.parametrize("role", [ADMIN, LEAD], ids=["admin", "custom"])
def test_an_admin_starts_only_while_an_owner_could_approve(w, action, role):
    ready(w, action, role)
    c, b = w.claims("p-admin"), (action, "p-acct", role_change_digest(action, "t-a", "p-acct", role))
    pause(w, "p-owner", "p-owner2")
    t, row = w.put_ticket(c, *b), w.repo.get_membership("p-acct", "t-a")
    assert code(lambda: change(w, action, c, "p-acct", role, t)) == "IDN-091"
    deny = w.audit.events()[-1]
    assert (deny.action, deny.decision, deny.code, deny.subject) == (action, "deny", "IDN-091", "p-admin")
    assert unspent(w, c, t, b) and w.repo.get_membership("p-acct", "t-a") == row  # no code and no session lost
    pause(w, "p-owner", status=MembershipStatus.ACTIVE)
    change(w, action, c, "p-acct", role)


@pytest.mark.parametrize("action, held, defined", [(ROLE_REMOVE, PLAIN, LEAD), (ROLE_GRANT, LEAD, PLAIN)])
def test_a_role_that_has_admin_rights_in_one_of_its_two_forms_needs_an_owner_to_start(w, action, held, defined):
    """As the member holds it from before, and as the company defines it now: judged like the store does, and no session
    ends for a change that the store would refuse."""
    hold(w, "p-acct", held)
    w.resolver.defined = (OWNER, ADMIN, SALES, defined)
    pause(w, "p-owner", "p-owner2")
    c, b = w.claims("p-admin"), (action, "p-acct", role_change_digest(action, "t-a", "p-acct", PLAIN))
    t, row = w.put_ticket(c, *b), w.repo.get_membership("p-acct", "t-a")
    assert code(lambda: change(w, action, c, "p-acct", PLAIN, t)) == "IDN-091"
    assert unspent(w, c, t, b) and w.repo.get_membership("p-acct", "t-a") == row
    pause(w, "p-owner", status=MembershipStatus.ACTIVE)
    change(w, action, c, "p-acct", PLAIN)


def test_an_admin_does_not_start_taking_a_role_that_is_an_owner_role_by_now(w):
    boss = dataclasses.replace(PLAIN, functions=frozenset({"owner"}))
    hold(w, "p-acct", PLAIN)
    w.resolver.defined = (OWNER, ADMIN, SALES, boss)
    row = w.repo.get_membership("p-acct", "t-a")
    assert code(lambda: two(w, "p-admin", "p-owner", PLAIN)) == "IDN-081"  # the store's answer
    assert code(lambda: change(w, ROLE_REMOVE, w.claims("p-admin"), "p-acct", PLAIN)) == "IDN-081"
    assert w.repo.get_membership("p-acct", "t-a") == row
    change(w, ROLE_REMOVE, w.claims("p-owner"), "p-acct", PLAIN)


ODD = [RoleInfo(None, scope_type="branch"), RoleInfo("", scope_type="branch"),
       RoleInfo("x", functions=frozenset({"sales", 7}), scope_type="branch")]


@pytest.mark.parametrize("odd", ODD, ids=["no name", "an empty name", "a function that is no text"])
def test_a_badly_stored_role_stops_a_role_change_and_not_the_end_of_access(w, odd):
    hold(w, "p-acct", SALES, odd)
    w.resolver.defined += (odd,)
    for action, role in ((ROLE_REMOVE, SALES), (ROLE_GRANT, PLAIN), (ROLE_REMOVE, odd), (ROLE_GRANT, odd)):
        assert code(lambda: change(w, action, w.claims("p-owner"), "p-acct", role, None)) == "IDN-012"
    w.login("p-acct")
    for act in ("revoke", "suspend", "remove"):
        c = w.claims("p-admin")
        run(w, act, c, "p-acct", pay(w, act, c, "p-acct"))
    assert w.repo.get_membership("p-acct", "t-a") is None


@pytest.mark.parametrize("scope", ["", None])
def test_a_role_that_the_company_now_defines_without_a_scope_is_not_taken(w, scope):
    hold(w, "p-acct", PLAIN)
    w.resolver.defined = (OWNER, ADMIN, SALES, scoped(PLAIN, scope))
    row = w.repo.get_membership("p-acct", "t-a")
    for role in (PLAIN, scoped(PLAIN, scope)):
        assert code(lambda: two(w, "p-owner", "p-admin", role)) == "IDN-012"
        assert code(lambda: change(w, ROLE_REMOVE, w.claims("p-owner"), "p-acct", role)) == "IDN-012"
    assert w.repo.get_membership("p-acct", "t-a") == row


def test_taking_a_role_while_the_definitions_cannot_be_read_ends_no_session(w):
    ready(w, ROLE_REMOVE, SALES)
    w.resolver.role_definitions = fail
    row = w.repo.get_membership("p-acct", "t-a")
    assert code(lambda: change(w, ROLE_REMOVE, w.claims("p-admin"), "p-acct", SALES)) == "IDN-012"
    assert w.repo.get_membership("p-acct", "t-a") == row


@pytest.mark.parametrize("action", BOTH)
def test_the_one_whose_role_it_is_is_not_the_owner_who_takes_part(w, action):
    """p-owner's own owner role is being taken, so p-owner2 is the only owner who counts, and the change is about them."""
    hold(w, "p-owner2", OWNER, *((ADMIN,) if action == ROLE_REMOVE else ()))
    w.repo.bump_membership_session("p-owner", "t-a", None, owner_roles_ending=lambda names: names | {"owner"})
    row = w.repo.get_membership("p-owner2", "t-a")
    assert code(lambda: change(w, action, w.claims("p-owner"), "p-owner2", ADMIN)) == "IDN-091"
    assert w.repo.get_membership("p-owner2", "t-a") == row


@pytest.mark.parametrize("action", BOTH)
def test_a_role_without_admin_rights_needs_no_owner_to_start(w, action):
    ready(w, action, SALES)
    pause(w, "p-owner", "p-owner2")
    change(w, action, w.claims("p-admin"), "p-acct", SALES)


@pytest.mark.parametrize("action", BOTH)
def test_a_company_with_one_owner(w, action):
    ready(w, action, ADMIN)
    hold(w, "p-owner2", SALES)
    change(w, action, w.claims("p-admin"), "p-acct", ADMIN)  # the owner approves
    change(w, action, w.claims("p-owner"), "p-acct", ADMIN)  # an admin approves
    two(w, "p-admin", "p-owner")
    two(w, "p-owner", "p-admin")
    pause(w, "p-owner")
    assert code(lambda: change(w, action, w.claims("p-admin"), "p-acct", ADMIN)) == "IDN-091"


@pytest.mark.parametrize("action", BOTH)
def test_an_owner_whose_role_is_being_taken_or_who_has_no_second_factor_does_not_count(w, action):
    ready(w, action, ADMIN)
    pause(w, "p-owner2")
    w.repo.bump_membership_session("p-owner", "t-a", None, owner_roles_ending=lambda names: names | {"owner"})
    for who in ("p-admin", "p-owner"):
        assert code(lambda: change(w, action, w.claims(who), "p-acct", ADMIN)) == "IDN-091"
    w.add_person("p-owner3", "owner3@example.test", mfa=False)
    hold(w, "p-owner3", OWNER)
    assert code(lambda: change(w, action, w.claims("p-admin"), "p-acct", ADMIN)) == "IDN-091"


@pytest.mark.parametrize("action", BOTH)
def test_owners_that_cannot_be_read_refuse_an_admin_who_starts(w, action):
    ready(w, action, ADMIN)
    for who in ("p-owner", "p-owner2"):
        w.resolver.roles[("t-a", who)] = RuntimeError("down")
    assert code(lambda: change(w, action, w.claims("p-admin"), "p-acct", ADMIN)) == "IDN-012"


@pytest.mark.parametrize("action", BOTH)
def test_the_owners_are_asked_again_after_the_ticket(w, action):
    ready(w, action, ADMIN)
    redeem = w.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        pause(w, "p-owner", "p-owner2")
    w.idn.step_up_redeemer = slow
    row = w.repo.get_membership("p-acct", "t-a")
    assert code(lambda: change(w, action, w.claims("p-admin"), "p-acct", ADMIN)) == "IDN-091"
    assert w.repo.get_membership("p-acct", "t-a") == row


def test_an_owner_who_stops_being_one_while_identity_answers_starts_as_an_admin(w):
    pause(w, "p-owner2")
    redeem = w.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        hold(w, "p-owner", ADMIN)
    w.idn.step_up_redeemer = slow
    assert code(lambda: change(w, ROLE_GRANT, w.claims("p-owner"), "p-acct", ADMIN)) == "IDN-091"


def test_owners_paused_in_the_last_moment_are_left_to_the_store(w):
    """Identity's answer is about the start and gives no role; the store asks about both people again."""
    before_the_write(w, lambda: pause(w, "p-owner", "p-owner2"))
    change(w, ROLE_GRANT, w.claims("p-admin"), "p-acct", ADMIN)
    assert code(lambda: two(w, "p-admin", "p-owner", signed_in=lambda pid: w.repo.get_membership(
        pid, "t-a").status is MembershipStatus.ACTIVE)) == "IDN-009"


def test_the_new_refusals_have_plain_words_in_both_languages():
    for c in ("IDN-091", "IDN-092"):
        assert c in MESSAGES and c in PUBLIC_TEXT and c in PUBLIC_TEXT_AR
    assert "authenticator app" in PUBLIC_TEXT["IDN-091"] and "تطبيق المصادقة" in PUBLIC_TEXT_AR["IDN-091"]
    assert "owner of the whole company" in PUBLIC_TEXT["IDN-091"] and "مالك للشركة كلها" in PUBLIC_TEXT_AR["IDN-091"]


# --- what identity lets start, the store can carry out ----------------------------------------------------------------
FORMS = {f"{kind}, {scope}": RoleInfo("x", is_admin=kind == "admin", functions=frozenset({"owner"} if kind == "owner" else ()),
                                      scope_type=scope) for kind in ("plain", "admin", "owner") for scope in ("company", "branch", None)}


def answer(act):
    """The code of the refusal, or None for a yes."""
    try:
        return act()
    except IdentityError as e:
        return e.code


@pytest.mark.parametrize("owners", ["owners there", "owners paused", "a bad entry in the list", "no list"])
@pytest.mark.parametrize("defined", FORMS)
def test_identity_starts_nothing_that_the_store_refuses_whoever_approves(w, owners, defined):
    """Else the member's sessions end for a change that can never be written. Every form of the role as the member holds
    it, as the company defines it and as it is asked for; started by an owner and by an admin."""
    w.resolver.defined = (OWNER, ADMIN, SALES, FORMS[defined], *((ODD[1],) if owners == "a bad entry in the list" else ()))
    if owners == "no list":
        w.resolver.role_definitions = fail
    started = 0
    for held in (None, *FORMS):
        for action, asked in ((ROLE_GRANT, FORMS[defined]), (ROLE_REMOVE, FORMS.get(held))):
            for starter in ("p-owner", "p-admin"):
                if asked is None:
                    continue
                pause(w, "p-owner", "p-owner2", status=MembershipStatus.ACTIVE)
                hold(w, "p-acct", SALES, *((FORMS[held],) if held else ()))
                c, row = w.claims(starter), w.repo.get_membership("p-acct", "t-a")
                if owners == "owners paused":
                    pause(w, *{"p-owner", "p-owner2"} - {starter})
                got = answer(lambda: change(w, action, c, "p-acct", asked))

                def here(pid):
                    return w.repo.get_membership(pid, "t-a").status is MembershipStatus.ACTIVE
                store = {answer(lambda: two(w, starter, other, FORMS[defined], signed_in=here))
                         for other in ("p-owner", "p-owner2", "p-admin", "p-admin2")}
                if None in store:
                    started += got is None
                else:
                    assert got is not None and w.repo.get_membership("p-acct", "t-a") == row, (action, held, starter, store)
    assert (started > 0) is (owners in ("owners there", "owners paused") and FORMS[defined].scope_type is not None)
