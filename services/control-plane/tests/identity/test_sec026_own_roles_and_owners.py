"""ADR-0118 (SEC-026): nobody changes their own roles, a grant names a role the company has, a company keeps an owner
also when roles move during another act, and no act of our staff lacks its line in the log."""
import dataclasses

import pytest
from conftest import ADMIN, OWNER, SALES
from test_plt034 import code
from test_sec026_caller_checks import ACTS, pay, refused, run, s, unspent  # noqa: F401  (s is a fixture)
from test_sec026_reasons_and_roles import INTENT, change, store, take, told
from test_sec026_role_scope import hold
from test_sec026_tenant_suspension import WHY, approve, ask, failing, suspended
from test_sec026_tenant_suspension import s as admins  # noqa: F401  (a fixture)

from identity import IdentityError, RoleInfo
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
    assert "only owner, this works once another person is an owner" in en and "إذا كنت المالك الوحيد" in ar


def test_the_only_owner_gets_another_role_once_there_is_a_second_owner(s):  # noqa: F811
    hold(s, "p-owner2", SALES)
    assert code(lambda: change(s, ROLE_GRANT, s.claims("p-owner"), "p-owner", SALES)) == "IDN-090"
    assert code(lambda: change(s, ROLE_GRANT, s.claims("p-admin"), "p-owner", SALES)) == "IDN-081"
    change(s, ROLE_GRANT, s.claims("p-owner"), "p-owner2", OWNER)
    hold(s, "p-owner2", OWNER)
    change(s, ROLE_GRANT, s.claims("p-owner2"), "p-owner", SALES)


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


def unread(w, who, times=99):
    """The role store does not answer for `who`, `times` times."""
    ask, left = w.resolver.roles_for, [times]

    def roles_for(tenant_id, person_id):
        if person_id == who and left[0]:
            left[0] -= 1
            raise RuntimeError("down")
        return ask(tenant_id, person_id)
    w.resolver.roles_for = roles_for


@pytest.mark.parametrize("act, who", [("remove", "p-admin"), ("suspend", "p-admin"), ("remove", "p-acct")],
                         ids=["removed", "paused", "leaves"])
def test_nobody_goes_while_the_roles_of_the_only_other_owner_cannot_be_read(s, act, who):  # noqa: F811
    hold(s, "p-owner2", SALES)
    c, b, redeem = s.claims(who), ACTS[act][0], s.idn.step_up_redeemer
    t = pay(s, act, c, "p-acct")

    def late(*a):  # the store fails once, in the last check; then the owner hands over and leaves
        redeem(*a)
        unread(s, "p-owner", 1)
    s.idn.step_up_redeemer = late
    row = s.repo.get_membership("p-acct", "t-a")
    refused(s, act, c, "p-acct", "IDN-012", t)
    assert s.repo.get_membership("p-acct", "t-a") == row and s.audit.events()[-1].action == b


def test_an_owner_role_stays_while_the_roles_of_the_only_other_owner_cannot_be_read(s):  # noqa: F811
    c = s.claims("p-owner")
    unread(s, "p-owner")
    s.idn.caller_roles = lambda *a: (OWNER,)
    assert code(lambda: change(s, ROLE_REMOVE, c, "p-owner2", OWNER)) == "IDN-012"


@pytest.mark.parametrize("act", ["remove", "suspend"])
def test_one_broken_role_record_stops_nobody_else_while_an_owner_can_sign_in(s, act):  # noqa: F811
    hold(s, "p-owner2", SALES)
    unread(s, "p-owner2")
    for who, target in (("p-owner", "p-clerk"), ("p-admin", "p-acct")):
        c = s.claims(who)
        run(s, act, c, target, pay(s, act, c, target))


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


def fails(w, save, err):
    """The store of the requests answers with `err`, after it has saved the row or without."""
    real = w.repo.put_tenant_change

    def put(change):
        if save:
            real(change)
        raise err
    w.repo.put_tenant_change = put


def test_the_line_of_a_request_names_it_with_its_reason(admins):  # noqa: F811
    cid = ask(admins)
    line = admins.audit.events()[-1]
    assert (line.decision, line.detail, line.reason) == ("allow", f"tenant=t-a change={cid}", WHY)


@pytest.mark.parametrize("save", [True, False], ids=["saved, answer lost", "not saved"])
@pytest.mark.parametrize("suspend", [True, False], ids=["suspend", "lift"])
def test_a_request_whose_store_fails_is_unknown_and_never_logged_as_refused(admins, suspend, save):  # noqa: F811
    """If the row was saved, a second admin can still approve it: a refusal in the log would be wrong then."""
    if not suspend:
        approve(admins, ask(admins))
    before = len(admins.audit.events())
    fails(admins, save, RuntimeError("down"))
    assert code(lambda: ask(admins, suspend)) == "IDN-087"
    act = "tenant.suspend.request" if suspend else "tenant.lift.request"
    new = admins.audit.events()[before:]  # with the lines of the sign-in and of the ticket
    assert all(e.decision == "allow" for e in new)
    line, then = [e for e in new if e.action.startswith("tenant.")]
    assert (line.action, line.decision, line.code) == (act, "allow", "OK")
    assert (then.action, then.decision, then.code) == (f"{act}.outcome_unknown", "allow", "IDN-087")
    assert then.detail == line.detail and then.tenant is None and not then.reason
    waiting = admins.idn.waiting_tenant_changes(admins.staff_claims("s-admin2"))
    assert [f"tenant=t-a change={c.change_id}" for c in waiting] == ([line.detail] if save else [])
    if save:
        approve(admins, waiting[0].change_id)
        assert suspended(admins) is suspend


def test_a_request_that_the_store_itself_refuses_is_a_refusal(admins):  # noqa: F811
    fails(admins, False, IdentityError("IDN-085", "change_exists"))
    assert code(lambda: ask(admins)) == "IDN-085"
    first, then = admins.audit.events()[-2:]
    assert (first.decision, then.decision, then.code) == ("allow", "deny", "IDN-085")
    assert then.detail == f"reason=change_exists {first.detail}"


def test_the_text_for_an_unknown_result_helps_the_one_who_asked_too():
    assert "waiting requests" in public_text("IDN-087") and "send it again" in public_text("IDN-087")
    assert "الطلبات المنتظرة" in public_text("IDN-087", "ar") and "فأرسله مرة أخرى" in public_text("IDN-087", "ar")


@pytest.mark.parametrize("action", [ROLE_GRANT, ROLE_REMOVE])
@pytest.mark.parametrize("who, pid, want", [("p-acct", "p-clerk", "IDN-080"), ("p-owner", "p-clerk", "IDN-012"),
                                            ("p-owner", "p-owner", "IDN-090")])
def test_a_role_name_is_logged_only_if_the_company_defines_it(s, action, who, pid, want):  # noqa: F811
    """The name comes from the caller: any text would stand in the company's own log otherwise."""
    made_up = RoleInfo("x tenant=t-b approved_by=p-owner2", scope_type="y role=owner")
    assert code(lambda: change(s, action, s.claims(who), pid, made_up)) == want
    event = s.audit.events()[-1]
    assert (event.action, event.decision, event.code, event.tenant) == (action, "deny", want, "t-a")
    assert event.detail.endswith(f"person={pid}") and "role=" not in event.detail and "x tenant" not in event.detail


def test_a_refusal_after_the_role_was_found_names_it(s):  # noqa: F811
    c = s.claims("p-owner")
    for action, pid, role in ((ROLE_GRANT, "p-acct", SALES), (ROLE_REMOVE, "p-clerk", SALES)):
        assert code(lambda: change(s, action, c, pid, role, None)) == "IDN-065"
        assert s.audit.events()[-1].detail.endswith(f"person={pid} role=sales scope=branch")


@pytest.mark.parametrize("action", [ROLE_GRANT, ROLE_REMOVE])
@pytest.mark.parametrize("who, pid, role, want", [("p-admin", "p-clerk", OWNER, "IDN-081"), ("p-admin", "p-owner", SALES, "IDN-081"),
                                                  ("p-acct", "p-clerk", SALES, "IDN-080"), ("p-owner", "p-owner", OWNER, "IDN-090")])
def test_a_refused_try_names_the_role_the_company_defines(s, action, who, pid, role, want):  # noqa: F811
    """An admin who tries to make somebody an owner looks different in the log from one who gives an owner a sales role."""
    if action == ROLE_REMOVE and role is OWNER and pid == "p-clerk":
        hold(s, pid, OWNER)
    assert code(lambda: change(s, action, s.claims(who), pid, role)) == want
    event = s.audit.events()[-1]
    assert (event.decision, event.code, event.tenant) == ("deny", want, "t-a")
    assert event.detail.endswith(f"person={pid} role={role.name} scope={role.scope_type}")


def test_the_log_asks_only_the_company_it_belongs_to_about_a_role(s):  # noqa: F811
    """The log of one company must not tell what another one defines, and a sign-in of our staff has no company."""
    s.resolver.role_definitions = {"t-a": (SALES,), "t-b": (ADMIN,)}.get
    for c, tenant, want in ((s.claims("p-owner"), "t-b", "IDN-006"), (s.claims("p-acct"), "t-a", "IDN-080"),
                            (s.staff_claims(), "t-b", "IDN-006")):
        assert code(lambda: change(s, ROLE_GRANT, c, "p-clerk", ADMIN, tenant=tenant)) == want
        assert "person=p-clerk" in s.audit.events()[-1].detail and "role=" not in s.audit.events()[-1].detail


def test_a_store_that_cannot_say_its_roles_changes_no_refusal(s):  # noqa: F811
    no_answer(s)
    assert code(lambda: change(s, ROLE_GRANT, s.claims("p-admin"), "p-clerk", OWNER)) == "IDN-081"
    assert s.audit.events()[-1].detail == "person=p-clerk"


def test_a_staff_role_whose_last_line_fails_is_not_confirmed_and_a_second_call_finishes_it(admins):  # noqa: F811
    calls, real = store(admins), admins.audit.record
    failing(admins, lambda kw: kw["action"] == "staff.role.remove")
    assert code(lambda: take(admins)) == "IDN-074"
    assert calls and told(admins) == [INTENT]
    admins.audit.record = real
    take(admins)
    assert told(admins) == [INTENT, INTENT, ("staff.role.remove", *INTENT[1:])]


def test_the_text_about_a_reason_names_the_line_break():
    assert "without line breaks" in public_text("IDN-089") and "spaces and vowel marks do not count towards the 10" in public_text("IDN-089")
    assert "دون فواصل أسطر" in public_text("IDN-089", "ar") and "المسافات الزائدة ولا علامات التشكيل ضمن الحد الأدنى" in public_text("IDN-089", "ar")
