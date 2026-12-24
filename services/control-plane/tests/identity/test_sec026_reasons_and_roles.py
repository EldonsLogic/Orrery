"""ADR-0118 (SEC-026): leaving on one's own, the reason of a suspension, who changes roles, and the list of open
suspension requests."""
import dataclasses

import pytest
from conftest import ADMIN, OWNER, SALES
from test_plt034 import code, staff
from test_sec026_caller_checks import pay, refused, run, s, unspent  # noqa: F401 (s: fixture)
from test_sec026_tenant_suspension import WHY, approve, ask, failing, suspended, ticket
from test_sec026_tenant_suspension import s as admins  # noqa: F401 (fixture)

from identity import IdentityError, Membership, MembershipStatus, Person
from identity.audit import AuditLog
from identity.bindings import (MEMBER_REMOVE, ROLE_GRANT, ROLE_REMOVE, STAFF_ROLE_REMOVE, TENANT_REQUEST, digest,
                               member_act_digest, role_change_digest, staff_role_digest, tenant_request_digest)
from identity.revocation import TENANT_CHANGE_TTL


# --- leaving on one's own ---------------------------------------------------------------------
def test_a_member_leaves_on_their_own_with_a_ticket(s):
    c, stays = s.claims("p-acct"), s.claims("p-acct", "t-b")
    refused(s, "remove", c, "p-acct", "IDN-065")
    run(s, "remove", c, "p-acct", pay(s, "remove", c, "p-acct"))
    assert s.repo.get_membership("p-acct", "t-a") is None
    event = s.audit.events()[-1]
    assert (event.action, event.subject, event.tenant, event.detail) == (MEMBER_REMOVE, "p-acct", "t-a", "person=p-acct")
    s.idn._live_member(stays, "t-b")  # the other company is not touched


def test_leaving_is_not_a_way_to_act_on_someone_else_or_to_pause_oneself(s):
    c = s.claims("p-acct")
    t = pay(s, "remove", c, "p-clerk")
    refused(s, "remove", c, "p-clerk", "IDN-080", t)
    assert unspent(s, c, t, (MEMBER_REMOVE, "p-clerk", member_act_digest(MEMBER_REMOVE, "t-a", "p-clerk")))
    refused(s, "suspend", c, "p-acct", "IDN-080", pay(s, "suspend", c, "p-acct"))
    weak = s.claims("p-clerk", mfa=False)
    refused(s, "remove", weak, "p-clerk", "IDN-013", pay(s, "remove", weak, "p-clerk"))


def test_an_owner_leaves_only_while_another_owner_stays(s):
    c = s.claims("p-owner")
    run(s, "remove", c, "p-owner", pay(s, "remove", c, "p-owner"))
    c = s.claims("p-owner2")
    refused(s, "remove", c, "p-owner2", "IDN-082", pay(s, "remove", c, "p-owner2"))


# --- roles in a tenant ----------------------------------------------------------------------------
def change(w, action, c, pid, role, t=..., tenant="t-a"):
    if t is ...:
        t = w.put_ticket(c, action, pid, role_change_digest(action, tenant, pid, role))
    (w.idn.check_role_grant if action == ROLE_GRANT else w.idn.check_role_removal)(c, pid, tenant, role, t)


HELD = {ROLE_GRANT: ("p-clerk", SALES), ROLE_REMOVE: ("p-clerk", SALES)}


@pytest.mark.parametrize("action", HELD)
def test_only_an_owner_or_admin_of_this_tenant_changes_a_role(s, action):
    pid, role = HELD[action]
    for who, want in (("p-acct", "IDN-080"), ("p-clerk", "IDN-080")):
        c = s.claims(who, mfa=who == "p-acct")
        t = s.put_ticket(c, action, pid, role_change_digest(action, "t-a", pid, role))
        assert code(lambda: change(s, action, c, pid, role, t)) == want
        assert unspent(s, c, t, (action, pid, role_change_digest(action, "t-a", pid, role)))
    assert code(lambda: change(s, action, s.staff_claims(), pid, role)) == "IDN-006"
    assert code(lambda: change(s, action, s.claims("p-owner"), pid, role, tenant="t-b")) == "IDN-006"
    assert code(lambda: change(s, action, s.claims("p-owner"), "p-new", role)) == "IDN-083"
    for bad in (None, "p-owner"):
        with pytest.raises((IdentityError, AttributeError)):
            change(s, action, bad, pid, role, None)
    for who in ("p-owner", "p-admin"):
        change(s, action, s.claims(who), pid, role)
        event = s.audit.events()[-1]
        assert (event.action, event.decision, event.subject) == (action, "allow", who)
        assert event.detail == "person=p-clerk role=sales"


@pytest.mark.parametrize("action", HELD)
def test_a_role_change_costs_a_ticket_for_exactly_this_change(s, action):
    pid, role = HELD[action]
    c, other = s.claims("p-owner"), ROLE_REMOVE if action == ROLE_GRANT else ROLE_GRANT
    for t in (None, "0" * 64, s.put_ticket(c, other, pid, role_change_digest(other, "t-a", pid, role)),
              s.put_ticket(c, action, pid, role_change_digest(action, "t-a", pid, ADMIN)),
              s.put_ticket(c, action, "p-acct", role_change_digest(action, "t-a", "p-acct", role))):
        assert code(lambda: change(s, action, c, pid, role, t)) == "IDN-065"
    for wrong in (None, "sales", {"name": "sales"}):
        assert code(lambda: change(s, action, c, pid, wrong, None)) == "IDN-012"


@pytest.mark.parametrize("action", HELD)
def test_a_right_that_goes_while_identity_answers_changes_no_role(s, action):
    pid, role = HELD[action]
    c, redeem = s.claims("p-admin"), s.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        s.resolver.roles[("t-a", "p-admin")] = (SALES,)
    s.idn.step_up_redeemer = slow
    assert code(lambda: change(s, action, c, pid, role)) == "IDN-080"


def test_only_an_owner_gives_or_takes_the_owner_role(s):
    admin, owner = s.claims("p-admin"), s.claims("p-owner")
    assert code(lambda: change(s, ROLE_GRANT, admin, "p-acct", OWNER)) == "IDN-081"
    assert code(lambda: change(s, ROLE_REMOVE, admin, "p-owner2", OWNER)) == "IDN-081"
    assert code(lambda: change(s, ROLE_GRANT, admin, "p-owner2", SALES)) == "IDN-081"
    change(s, ROLE_GRANT, owner, "p-acct", OWNER)
    change(s, ROLE_REMOVE, owner, "p-owner2", OWNER)


def test_someone_paused_or_switched_off_gets_no_role(s):
    s.repo.bump_membership_session("p-clerk", "t-a", status=MembershipStatus.SUSPENDED)
    assert code(lambda: change(s, ROLE_GRANT, s.claims("p-owner"), "p-clerk", SALES)) == "IDN-009"
    change(s, ROLE_REMOVE, s.claims("p-owner"), "p-clerk", SALES)  # taking one away still works
    s.repo._store_person(dataclasses.replace(s.repo.get_person("p-acct"), active=False))
    assert code(lambda: change(s, ROLE_GRANT, s.claims("p-owner"), "p-acct", SALES)) == "IDN-010"


def test_taking_a_role_ends_the_sessions(s):
    token = s.login("p-clerk", mfa=False).access_token
    change(s, ROLE_REMOVE, s.claims("p-admin"), "p-clerk", SALES)
    assert code(lambda: s.idn.verify_customer_token(token, "t-a")) == "IDN-009"


def test_the_last_owner_who_can_sign_in_keeps_the_owner_role(s):
    s.repo._store_person(dataclasses.replace(s.repo.get_person("p-owner2"), mfa_enrolled=False))
    c = s.claims("p-owner")
    t = s.put_ticket(c, ROLE_REMOVE, "p-owner", role_change_digest(ROLE_REMOVE, "t-a", "p-owner", OWNER))
    assert code(lambda: change(s, ROLE_REMOVE, c, "p-owner", OWNER, t)) == "IDN-082"
    assert unspent(s, c, t, (ROLE_REMOVE, "p-owner", role_change_digest(ROLE_REMOVE, "t-a", "p-owner", OWNER)))
    s.resolver.roles[("t-a", "p-owner")] = (OWNER, SALES)
    change(s, ROLE_REMOVE, c, "p-owner", SALES)  # another role of the last owner may go


def test_the_store_asks_for_the_other_owner_inside_the_write(s):
    c, write = s.claims("p-owner"), s.repo._cas_membership_keeping_owner

    def late(*a):  # after every check of the service
        s.repo._store_person(dataclasses.replace(s.repo.get_person("p-owner2"), active=False))
        return write(*a)
    s.repo._cas_membership_keeping_owner = late
    assert code(lambda: change(s, ROLE_REMOVE, c, "p-owner", OWNER)) == "IDN-082"
    s.idn._live_member(c, "t-a")


def test_a_role_the_person_does_not_hold_as_defined_is_not_taken(s):
    """A definition without the owner function would hide that this is the owner role."""
    disguised = dataclasses.replace(OWNER, functions=frozenset())
    s.repo.bump_membership_session("p-owner2", "t-a", status=MembershipStatus.SUSPENDED)
    assert code(lambda: change(s, ROLE_REMOVE, s.claims("p-owner"), "p-owner", disguised)) == "IDN-012"


# --- writes an import would use -----------------------------------------------------------------------
def test_an_import_cannot_switch_off_or_replace_a_member(s):
    person, row = s.repo.get_person("p-owner"), s.repo.get_membership("p-owner", "t-a")
    for change_ in ({"active": False}, {"mfa_enrolled": False}):
        assert code(lambda: s.repo.put_person(dataclasses.replace(person, **change_))) == "IDN-071"
    for new in (row, dataclasses.replace(row, status=MembershipStatus.SUSPENDED),
                dataclasses.replace(row, session_version=9)):
        assert code(lambda: s.repo.put_membership(new)) == "IDN-071"
    assert (s.repo.get_person("p-owner"), s.repo.get_membership("p-owner", "t-a")) == (person, row)
    s.repo.put_person(dataclasses.replace(person, display_name="New name"))
    s.repo.put_person(Person("p-x", "X", active=False))
    s.repo.put_membership(Membership("p-x", "t-a"))
    assert not hasattr(s.repo, "delete_membership")


def test_an_import_cannot_bring_back_a_used_session_version(s):
    row = s.repo.get_membership("p-clerk", "t-a")
    s.repo.remove_membership_recording_version("p-clerk", "t-a")
    assert code(lambda: s.repo.put_membership(row)) == "IDN-071"
    s.repo.put_membership(dataclasses.replace(row, session_version=row.session_version + 1))


# --- the reason of a suspension -------------------------------------------------------------------------
def test_the_reason_is_in_the_request_and_in_the_platform_log_only(admins):
    long = "سبب مكتوب " * 49 + "0123456789"
    c = admins.staff_claims("s-admin")
    t = admins.put_ticket(c, TENANT_REQUEST, "t-a", tenant_request_digest("t-a", True, long))
    cid = admins.idn.request_tenant_suspension(c, "t-a", f"  {long}\n", t)
    assert len(long) == 500 and admins.repo.get_tenant_change(cid).reason == long
    approve(admins, cid)
    assert [(e.action, e.tenant) for e in admins.audit.events() if e.reason == long] == [
        ("tenant.suspend.request", None), ("tenant.suspend", None)]
    assert "سبب" not in repr(admins.audit.for_tenant("t-a"))
    assert not any("سبب" in e.detail for e in admins.audit.events())
    lift = ask(admins, False)
    assert admins.repo.get_tenant_change(lift).reason == ""


@pytest.mark.parametrize("bad", [None, 7, "", "too short", " " * 30, "x" * 501, "x" + "\u200c" * 12, "hidden \u202e text",
                                 "two\nlines here", "lone \ud800 surrogate"])
def test_a_suspension_without_a_proper_reason_is_refused_and_keeps_the_code(admins, bad):
    c = admins.staff_claims("s-admin")
    t = admins.put_ticket(c, TENANT_REQUEST, "t-a", tenant_request_digest("t-a", True, WHY))
    assert code(lambda: admins.idn.request_tenant_suspension(c, "t-a", bad, t)) == "IDN-089"
    assert not admins.repo._tenant_changes and admins.audit.events()[-1].reason == ""
    admins.idn.request_tenant_suspension(c, "t-a", WHY, t)


def test_a_person_without_the_right_learns_nothing_about_the_reason(admins):
    assert code(lambda: admins.idn.request_tenant_suspension(admins.staff_claims("s-2"), "t-a", "", None)) == "IDN-071"


def test_the_audit_refuses_a_reason_on_a_record_the_tenant_can_see():
    log, event = AuditLog(), dict(at=1, action="a", decision="allow", code="OK", realm="staff", subject=None)
    with pytest.raises(ValueError):
        log.record(**event, tenant="t-a", reason=WHY)
    assert not log.events() and log.record(**event, tenant=None, reason=WHY).reason == WHY


# --- what is left to do -----------------------------------------------------------------------------------
def test_the_list_shows_requests_to_approve_and_those_with_a_record_missing(admins):
    me = admins.staff_claims("s-admin3")
    first = ask(admins)
    admins.clock.advance(1)
    second = ask(admins, tenant="t-b")
    waiting = admins.idn.waiting_tenant_changes(me)
    assert [(c.change_id, c.reason, c.unlogged) for c in waiting] == [(first, WHY, ()), (second, WHY, ())]
    failing(admins, lambda kw: kw["action"] == "tenant.suspend" and kw["tenant"] is not None)
    assert code(lambda: approve(admins, first)) == "IDN-087"
    del admins.audit.record
    admins.clock.advance(TENANT_CHANGE_TTL)
    me = admins.staff_claims("s-admin3")
    assert [(c.change_id, c.unlogged) for c in admins.idn.waiting_tenant_changes(me)] == [(first, ("tenant",))]
    assert code(lambda: admins.idn.approve_tenant_change(me, first)) == "IDN-088"
    assert admins.idn.waiting_tenant_changes(me) == ()
    event = admins.audit.events()[-1]
    assert (event.action, event.decision, event.subject, event.tenant) == ("tenant.change.list", "allow", "s-admin3", None)


def test_only_a_platform_admin_sees_the_list_and_only_when_it_is_logged(admins):
    ask(admins)
    assert code(lambda: admins.idn.waiting_tenant_changes(admins.staff_claims("s-2"))) == "IDN-071"
    assert code(lambda: admins.idn.waiting_tenant_changes(admins.claims("p-owner"))) == "IDN-006"
    failing(admins, lambda kw: kw["action"] == "tenant.change.list")
    with pytest.raises(RuntimeError):
        admins.idn.waiting_tenant_changes(admins.staff_claims("s-admin"))


# --- a staff role taken away --------------------------------------------------------------------------------
def store(w, answer=None, works=True):
    def remove(staff_id, role):
        if works:
            w.idn.staff_roles.table[staff_id] = w.idn.staff_roles.table.get(staff_id, frozenset()) - {role}
        if answer:
            raise answer
    w.idn.staff_roles.remove_staff_role = remove


def take(w, sid="s-admin", role="platform_admin", who="s-admin3", t=...):
    c = w.staff_claims(who)
    t = w.put_ticket(c, STAFF_ROLE_REMOVE, sid, staff_role_digest(sid, role)) if t is ... else t
    w.idn.remove_staff_role(c, sid, role, t)


def test_taking_a_staff_role_ends_the_sessions_and_kills_what_they_asked_for(admins):
    store(admins)
    cid, theirs = ask(admins), admins.staff_claims("s-admin")
    take(admins)
    assert code(lambda: admins.idn._live_staff(theirs)) == "IDN-009"
    event = admins.audit.events()[-1]
    assert (event.action, event.decision, event.detail) == ("staff.role.remove", "allow", "staff=s-admin role=platform_admin")
    admins.idn.staff_roles.table["s-admin"] = frozenset({"platform_admin"})  # given back: the request stays dead
    assert code(lambda: approve(admins, cid)) == "IDN-085" and not suspended(admins)
    take(admins)
    take(admins)  # once more is safe


@pytest.mark.parametrize("works, want", [(True, None), (False, "IDN-071")])
def test_the_sessions_end_whatever_the_role_store_answers(admins, works, want):
    store(admins, RuntimeError("down"), works)
    theirs = admins.staff_claims("s-admin")
    if want:
        assert code(lambda: take(admins)) == want
    else:
        take(admins)
    assert code(lambda: admins.idn._live_staff(theirs)) == "IDN-009"


def test_who_may_take_a_staff_role_and_what_it_costs(admins):
    before = admins.repo.get_staff("s-admin").session_version
    assert code(lambda: take(admins)) == "IDN-071"  # no store of today can do it (Q-225 (b))
    store(admins)
    staff(admins, "s-9")
    for who, sid, role, t, want in (("s-2", "s-admin", "platform_admin", ..., "IDN-071"),
                                    ("s-admin3", "s-none", "platform_admin", ..., "IDN-010"),
                                    ("s-admin3", "s-admin", 7, ..., "IDN-071"),
                                    ("s-admin3", "s-admin", "platform_admin", None, "IDN-065")):
        assert code(lambda: take(admins, sid, role, who, t)) == want
    assert code(lambda: admins.idn.remove_staff_role(admins.claims("p-owner"), "s-admin", "platform_admin")) == "IDN-006"
    c = admins.staff_claims("s-admin3")
    wrong = admins.put_ticket(c, STAFF_ROLE_REMOVE, "s-admin", staff_role_digest("s-admin", "component_reviewer"))
    assert code(lambda: admins.idn.remove_staff_role(c, "s-admin", "platform_admin", wrong)) == "IDN-065"
    assert admins.repo.get_staff("s-admin").session_version == before
    assert "platform_admin" in admins.idn.staff_roles.table["s-admin"]
    assert "s-none" not in admins.idn.staff_roles.table  # the role store was never asked about an unknown account


def test_the_new_digests_are_pinned():
    assert role_change_digest(ROLE_GRANT, "t-a", "p-1", dataclasses.replace(SALES, functions=frozenset({"b", "a"}))) == (
        digest("member.role/v1", "role.grant", "t-a", "p-1", "sales", False, ["a", "b"]))
    assert staff_role_digest("s-1", "platform_admin") == digest("staff.role.remove/v1", "s-1", "platform_admin")
    assert (ROLE_GRANT, ROLE_REMOVE, STAFF_ROLE_REMOVE) == ("role.grant", "role.remove", "staff.role.remove")
