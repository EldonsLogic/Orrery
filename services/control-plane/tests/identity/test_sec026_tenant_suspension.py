"""ADR-0118 item 4 (SEC-026): suspending a tenant, and lifting that, takes two staff admins with a ticket each."""
import dataclasses
import hashlib
import threading

import pytest
from conftest import OWNER
from mfa_helpers import MfaWorld
from test_plt034 import Roles, code, staff

from identity import (Channel, GrantStatus, IdentityError, SupportGrantService, TenantChange,
                      TenantStatus)
from identity.bindings import TENANT_APPROVE, TENANT_REQUEST, tenant_change_digest, tenant_request_digest
from identity.errors import public_text
from identity.models import PrincipalKind, TenantState
from identity.repository import AUDITED, InMemoryRepository
from identity.revocation import TENANT_CHANGE_TTL
from identity.support import APPROVE_ACTION, MAX_PENDING, REVOKE_ACTION, support_grant_digest

ADMINS = ("s-admin", "s-admin2", "s-admin3")
SOON = 10
WHY = "Unpaid for 90 days, two reminders"


@pytest.fixture
def s(w):
    for sid in (*ADMINS, "s-2"):
        staff(w, sid)
    w.idn.staff_roles = Roles({sid: frozenset({"platform_admin"}) for sid in ADMINS})
    w.mfa = MfaWorld(w)
    w.idn.step_up_redeemer = w.mfa.svc.redeem_step_up
    return w


def ask(w, suspend=True, who="s-admin", tenant="t-a", ticket=...):
    c = w.staff_claims(who)
    if ticket is ...:
        ticket = w.put_ticket(c, TENANT_REQUEST, tenant, tenant_request_digest(tenant, suspend, WHY if suspend else ""))
    if suspend:
        return w.idn.request_tenant_suspension(c, tenant, WHY, ticket)
    return w.idn.request_tenant_lift(c, tenant, ticket)


def ticket(w, c, cid):
    return w.put_ticket(c, TENANT_APPROVE, cid, tenant_change_digest(w.repo.get_tenant_change(cid)))


def approve(w, cid, who="s-admin2", t=...):
    c = w.staff_claims(who)
    w.idn.approve_tenant_change(c, cid, ticket(w, c, cid) if t is ... else t)


def suspended(w, tenant="t-a"):
    return w.repo.get_tenant(tenant).status is TenantStatus.SUSPENDED


def row(w, sid, **kw):
    w.repo._staff[sid] = dataclasses.replace(w.repo.get_staff(sid), **kw)


def tenant(w, **kw):
    w.repo.put_tenant(dataclasses.replace(w.repo.get_tenant("t-a"), **kw))


# --- the two-person flow ------------------------------------------------------------------------
@pytest.mark.parametrize("was", [TenantStatus.ACTIVE, TenantStatus.TRIAL])
def test_two_admins_suspend_and_two_admins_lift_to_the_status_before(s, was):
    tenant(s, status=was, mfa_for_all=True)
    token = s.login("p-owner")
    cid = ask(s)
    assert not suspended(s)  # asking changes nothing
    s.idn.verify_customer_token(token.access_token, "t-a")
    approve(s, cid)
    assert suspended(s) and s.repo.get_tenant("t-a").suspended_from is was
    assert code(lambda: s.idn.verify_customer_token(token.access_token, "t-a")) == "IDN-011"
    assert code(lambda: s.login("p-owner")) == "IDN-011"
    lift = ask(s, False, "s-admin2")
    assert suspended(s)
    approve(s, lift, "s-admin")
    assert s.repo.get_tenant("t-a") == TenantState("t-a", was, True, None, 2)
    assert code(lambda: s.idn.verify_customer_token(token.access_token, "t-a")) == "IDN-009"  # stays dead
    s.login("p-owner")


def test_the_platform_log_names_both_and_the_tenants_log_only_the_role(s):
    cid = ask(s)
    approve(s, cid)
    platform = [(e.action, e.decision, e.subject) for e in s.audit.events()
                if e.tenant is None and e.action.startswith("tenant.")]
    assert platform == [("tenant.suspend.request", "allow", "s-admin"),
                        ("tenant.suspend.apply_intent", "allow", "s-admin2"), ("tenant.suspend", "allow", "s-admin2")]
    detail = [e for e in s.audit.events() if e.action == "tenant.suspend" and e.tenant is None][0].detail
    assert "tenant=t-a requested_by=s-admin approved_by=s-admin2" in detail and cid in detail
    seen = [e for e in s.audit.for_tenant("t-a") if e.realm == "staff"]
    assert [(e.action, e.subject, e.detail) for e in seen] == [("tenant.suspend", "platform_admin", "open_invites=ended")]
    assert "s-admin2" not in repr(seen)


# --- who ------------------------------------------------------------------------------------------
def test_a_customer_or_staff_without_the_role_cannot_ask_or_approve(s):
    cid = ask(s)
    row(s, "s-2", founder=True)  # a founder is not a staff admin here
    for c, want in ((s.claims("p-owner"), "IDN-006"), (s.staff_claims("s-2"), "IDN-071")):
        t = s.put_ticket(c, TENANT_REQUEST, "t-a", tenant_request_digest("t-a", True, WHY))
        assert code(lambda: s.idn.request_tenant_suspension(c, "t-a", WHY, t)) == want
        assert code(lambda: s.idn.approve_tenant_change(c, cid, ticket(s, c, cid))) == want
        s.mfa.svc.redeem_step_up(c, t, TENANT_REQUEST, "t-a", tenant_request_digest("t-a", True, WHY))  # not spent
    s.idn.staff_roles = None
    assert code(lambda: approve(s, cid)) == "IDN-071"
    assert not suspended(s)


def test_one_person_cannot_do_both_steps(s):
    cid = ask(s)
    assert code(lambda: approve(s, cid, "s-admin")) == "IDN-086"
    row(s, "s-admin2", linked_staff_ids=frozenset({"s-admin"}))
    assert code(lambda: approve(s, cid)) == "IDN-086"
    for sid in ("s-admin", "s-admin3"):
        row(s, sid, verified_channels=frozenset({Channel("email", "one@example.test")}))
    assert code(lambda: approve(s, cid, "s-admin3")) == "IDN-086"
    row(s, "s-admin2", linked_staff_ids=frozenset({"s-gone"}))
    assert code(lambda: approve(s, cid)) == "IDN-071"  # who it is cannot be told
    assert not suspended(s)


def test_the_person_who_asked_is_refused_by_their_id_before_any_link_is_looked_up(s):
    cid = ask(s)
    for links in (lambda *a: False, lambda *a: 1 / 0):  # no link found; links that cannot be read
        s.idn.same_human_as_any = links
        assert code(lambda: approve(s, cid, "s-admin")) == "IDN-086"
        assert "reason=approver_is_requester" in s.audit.events()[-1].detail
    assert not suspended(s)


GONE = [lambda w: w.idn.staff_roles.table.pop("s-admin"), lambda w: row(w, "s-admin", active=False),
        lambda w: w.repo.bump_staff_session("s-admin", None), lambda w: row(w, "s-admin", kind=PrincipalKind.SERVICE)]


@pytest.mark.parametrize("suspend", [True, False], ids=["suspend", "lift"])
@pytest.mark.parametrize("lost", GONE, ids=["role", "account", "sessions", "no person"])
def test_a_request_dies_with_the_right_of_the_person_who_asked(s, lost, suspend):
    if not suspend:
        approve(s, ask(s, who="s-admin3"))
    cid = ask(s, suspend)
    lost(s)
    assert code(lambda: approve(s, cid)) == "IDN-085" and suspended(s) is not suspend
    assert "requester_no_longer_counts" in s.audit.events()[-1].detail


@pytest.mark.parametrize("lost", GONE[1:], ids=["account", "sessions", "no person"])
def test_the_store_asks_for_the_requester_inside_the_write(s, lost):
    cid, write = ask(s), s.repo._cas_tenant_change

    def late(*a):  # after every check of the service, between the store's own read and its write
        s.repo._cas_tenant_change = write
        lost(s)
        return write(*a)
    s.repo._cas_tenant_change = late
    assert code(lambda: approve(s, cid)) == "IDN-085" and not suspended(s)


@pytest.mark.parametrize("suspend", [True, False], ids=["suspension", "lift"])
def test_the_store_applies_no_request_from_before_another_suspension_and_lift(s, suspend):
    if not suspend:
        approve(s, ask(s))
    cid, write = ask(s, suspend), s.repo.apply_tenant_change

    def late(*a):  # both land after the last check of the service and before its write
        s.repo.apply_tenant_change = write
        approve(s, ask(s, suspend))
        approve(s, ask(s, not suspend))
        return write(*a)
    s.repo.apply_tenant_change = late
    assert code(lambda: approve(s, cid)) == "IDN-085"
    assert suspended(s) is not suspend and s.repo.get_tenant("t-a").suspension_seq == (2 if suspend else 3)


# --- the ticket ---------------------------------------------------------------------------------------
def test_each_step_needs_its_own_ticket(s):
    c = s.staff_claims("s-admin")
    for t in (None, "", "0" * 64, s.put_ticket(c, TENANT_REQUEST, "t-a", tenant_request_digest("t-a", False)),
              s.put_ticket(c, TENANT_REQUEST, "t-a", tenant_request_digest("t-a", True, WHY + ".")),
              s.put_ticket(c, TENANT_REQUEST, "t-b", tenant_request_digest("t-b", True, WHY)),
              s.put_ticket(c, TENANT_APPROVE, "t-a", tenant_request_digest("t-a", True, WHY))):
        assert code(lambda: s.idn.request_tenant_suspension(c, "t-a", WHY, t)) == "IDN-065"
    assert not s.repo._tenant_changes
    first, second = ask(s), ask(s)
    c = s.staff_claims("s-admin2")
    for t in (None, "0" * 64, ticket(s, c, second), ticket(s, s.staff_claims("s-admin3"), first),
              s.put_ticket(c, TENANT_REQUEST, first, tenant_change_digest(s.repo.get_tenant_change(first)))):
        assert code(lambda: s.idn.approve_tenant_change(c, first, t)) == "IDN-065"
    assert not suspended(s)


@pytest.mark.parametrize("field, value", [("tenant_id", "t-b"), ("suspend", False), ("seq", 1), ("requested_by", "s-2"),
                                          ("requested_at", 5), ("expires_at", 5), ("change_id", "x"),
                                          ("requester_session", 9), ("reason", "Unpaid")])
def test_the_approver_signs_every_field_that_was_shown(s, field, value):
    cid = ask(s)
    c = s.staff_claims("s-admin2")
    shown = dataclasses.replace(s.repo.get_tenant_change(cid), **{field: value})
    t = s.put_ticket(c, TENANT_APPROVE, cid, tenant_change_digest(shown))
    assert code(lambda: s.idn.approve_tenant_change(c, cid, t)) == "IDN-065" and not suspended(s)


@pytest.mark.parametrize("change, want", [
    (lambda w, cid: w.idn.staff_roles.table.pop("s-admin2"), "IDN-071"),
    (lambda w, cid: w.repo.bump_staff_session("s-admin2", None), "IDN-009"),
    (lambda w, cid: row(w, "s-admin", active=False), "IDN-085"),
    (lambda w, cid: w.repo.bump_staff_session("s-admin", None), "IDN-085"),
    (lambda w, cid: tenant(w, status=TenantStatus.DELETED), "IDN-084"),
    (lambda w, cid: w.repo._tenant_changes.update({cid: dataclasses.replace(
        w.repo.get_tenant_change(cid), tenant_id="t-b")}), "IDN-085")],
    ids=["role", "sessions", "the first admin", "their sessions", "tenant closed", "another request under the same id"])
def test_what_changed_while_identity_answered_applies_nothing(s, change, want):
    cid = ask(s)
    redeem = s.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        change(s, cid)
    s.idn.step_up_redeemer = slow
    assert code(lambda: approve(s, cid)) == want
    assert not suspended(s) and not suspended(s, "t-b")


# --- which state ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("status", [TenantStatus.SUSPENDED, TenantStatus.DELETED, TenantStatus.EXPORTED])
def test_only_an_open_tenant_is_suspended(s, status):
    cid = ask(s)
    tenant(s, status=status)
    assert code(lambda: ask(s)) == "IDN-084" and code(lambda: approve(s, cid)) == "IDN-084"
    assert s.repo.get_tenant("t-a").status is status
    for missing in ("t-none", None, 7):
        assert code(lambda: s.idn.request_tenant_suspension(s.staff_claims("s-admin"), missing, WHY, None)) == "IDN-084"


def test_only_a_suspended_tenant_with_a_known_status_before_is_lifted(s):
    assert code(lambda: ask(s, False)) == "IDN-084"
    for before in (None, TenantStatus.SUSPENDED, TenantStatus.DELETED):
        tenant(s, status=TenantStatus.SUSPENDED, suspended_from=before)
        assert code(lambda: ask(s, False)) == "IDN-084"


@pytest.mark.parametrize("now", [TenantStatus.DELETED, TenantStatus.EXPORTED, TenantStatus.ACTIVE])
def test_a_tenant_closed_while_suspended_is_not_lifted(s, now):
    """Its row still names the status from before the suspension."""
    approve(s, ask(s))
    lift = ask(s, False)
    tenant(s, status=now)
    assert s.repo.get_tenant("t-a").suspended_from is TenantStatus.ACTIVE
    assert code(lambda: ask(s, False)) == "IDN-084" and code(lambda: approve(s, lift)) == "IDN-084"
    assert s.repo.get_tenant("t-a").status is now


def test_a_request_expires_and_works_once(s):
    cid = ask(s)
    s.clock.advance(TENANT_CHANGE_TTL)
    assert code(lambda: approve(s, cid)) == "IDN-085"
    cid = ask(s)
    approve(s, cid)
    assert code(lambda: approve(s, cid, "s-admin3")) == "IDN-088"
    s.clock.advance(TENANT_CHANGE_TTL)
    assert code(lambda: approve(s, cid, "s-admin3")) == "IDN-088"  # done stays done, also after its day
    assert s.repo.get_tenant("t-a").suspension_seq == 1
    for bad in ("nope", None, 7):
        assert code(lambda: s.idn.approve_tenant_change(s.staff_claims("s-admin3"), bad, "0" * 64)) == "IDN-085"


def test_a_request_from_before_a_lift_does_not_suspend_again(s):
    first, stale = ask(s), ask(s)
    approve(s, first)
    approve(s, ask(s, False))
    assert code(lambda: approve(s, stale)) == "IDN-085" and not suspended(s)


@pytest.mark.parametrize("second", ["s-admin3", "s-admin2"], ids=["two people", "one person in two windows"])
def test_two_approvals_at_once_apply_it_once(s, second):
    cid = ask(s)
    calls = []
    for who in ("s-admin2", second):
        c = s.staff_claims(who)
        calls.append((c, ticket(s, c, cid)))
    write, ready, out = s.repo._cas_tenant_change, threading.Barrier(2), []

    def together(*a):
        ready.wait(SOON)
        return write(*a)
    s.repo._cas_tenant_change = together

    def go(c, t):
        try:
            out.append(s.idn.approve_tenant_change(c, cid, t))
        except IdentityError as e:
            out.append(e.code)
    threads = [threading.Thread(target=go, args=a, daemon=True) for a in calls]
    [t.start() for t in threads]
    [t.join(SOON) for t in threads]
    assert sorted(out, key=str) == ["IDN-085", None] and s.repo.get_tenant("t-a").suspension_seq == 1


def test_a_concurrent_mfa_change_is_kept_and_a_close_wins(s):
    cid, change = ask(s), {"mfa_for_all": True}
    read = s.repo.get_tenant_change

    def meanwhile(cid):
        s.repo.get_tenant_change = read
        tenant(s, **change)  # between the store's read of the tenant row and its write
        return read(cid)

    def apply(c, *a):
        s.repo.get_tenant_change = meanwhile
        return InMemoryRepository.apply_tenant_change(s.repo, c, *a)
    s.repo.apply_tenant_change = apply
    approve(s, cid)
    assert suspended(s) and s.repo.get_tenant("t-a").mfa_for_all is True
    lift, change = ask(s, False), {"status": TenantStatus.DELETED}
    assert code(lambda: approve(s, lift)) == "IDN-085"
    assert s.repo.get_tenant("t-a").status is TenantStatus.DELETED


# --- support visits: a suspension ends them for good --------------------------------------------------
READ = "read:invoices"


@pytest.fixture
def v(s):
    s.support = SupportGrantService(s.idn, step_up=s.mfa.svc.redeem_step_up)
    return s


def visit(w, tenant="t-a"):
    return w.support.request(w.staff_claims(), tenant, "Customer ticket 12", frozenset({READ}), 4 * 3600)


def decide(w, gid, act="approve", who="p-owner", tenant="t-a"):
    c, action = w.claims(who, tenant), {"approve": APPROVE_ACTION, "revoke": REVOKE_ACTION}[act]
    b = action, gid, support_grant_digest(w.repo.get_grant(gid))
    t = w.put_ticket(c, *b)
    try:
        return getattr(w.support, act)(c, gid, t)
    except IdentityError:
        w.mfa.svc.redeem_step_up(c, t, *b)  # a refusal costs no code
        raise


def look(w, gid, tenant="t-a"):
    return w.support.check_access(w.staff_claims(), gid, tenant, READ)


def test_a_suspension_ends_an_open_visit_and_the_lift_does_not_bring_it_back(v):
    gid = visit(v)
    decide(v, gid)
    look(v, gid)
    approve(v, ask(v))
    assert code(lambda: look(v, gid)) == "IDN-011"
    approve(v, ask(v, False))
    assert v.repo.get_grant(gid).expires_at > v.clock()  # its four hours are not over
    assert code(lambda: look(v, gid)) == "IDN-042"
    decide(v, gid, "revoke")  # the owner can still close it
    assert v.repo.get_grant(gid).status is GrantStatus.REVOKED
    again = visit(v)
    decide(v, again)
    look(v, again)  # a new request and a new yes let support in


def test_a_request_from_before_a_suspension_is_not_approved_after_the_lift(v):
    gid = visit(v)
    approve(v, ask(v))
    approve(v, ask(v, False))
    assert code(lambda: decide(v, gid)) == "IDN-042"
    assert v.repo.get_grant(gid).status is GrantStatus.PENDING and code(lambda: look(v, gid)) == "IDN-042"


def test_a_suspension_and_a_lift_while_identity_answers_leave_no_open_visit(v):
    gid, redeem = visit(v), v.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        approve(v, ask(v))
        approve(v, ask(v, False))
    v.support, c = SupportGrantService(v.idn, step_up=slow), v.claims("p-owner")
    t = v.put_ticket(c, APPROVE_ACTION, gid, support_grant_digest(v.repo.get_grant(gid)))
    assert code(lambda: v.support.approve(c, gid, t)) == "IDN-009"  # the lift ended this session
    assert v.repo.get_grant(gid).status is GrantStatus.PENDING and code(lambda: look(v, gid)) == "IDN-042"


def test_the_time_of_a_visit_starts_after_the_ticket(v):
    gid, redeem = visit(v), v.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        v.clock.advance(SOON)
    v.support, asked = SupportGrantService(v.idn, step_up=slow), v.clock()
    c = v.claims("p-owner")
    grant = v.support.approve(c, gid, v.put_ticket(c, APPROVE_ACTION, gid, support_grant_digest(v.repo.get_grant(gid))))
    assert (grant.approved_at, grant.expires_at) == (asked + SOON, asked + SOON + grant.duration)


def test_requests_that_a_suspension_ended_leave_room_for_new_ones_after_the_lift(v):
    old = [visit(v) for _ in range(MAX_PENDING)]
    assert code(lambda: visit(v)) == "IDN-045"
    approve(v, ask(v))
    approve(v, ask(v, False))
    new = [visit(v) for _ in range(MAX_PENDING)]
    assert code(lambda: visit(v)) == "IDN-045"  # the new ones count as before
    decide(v, new[0])
    look(v, new[0])
    assert code(lambda: decide(v, old[0])) == "IDN-042"


def test_a_suspension_leaves_the_visits_of_other_companies_open(v):
    v.resolver.roles[("t-b", "p-acct")] = (OWNER,)
    gid = visit(v, "t-b")
    decide(v, gid, who="p-acct", tenant="t-b")
    approve(v, ask(v))
    look(v, gid, "t-b")


# --- records and sessions -----------------------------------------------------------------------------
def failing(w, wanted):
    real = w.audit.record

    def record(**kw):
        if wanted(kw):
            raise RuntimeError("audit down")
        return real(**kw)
    w.audit.record = record


def test_without_the_intent_record_nothing_is_suspended(s):
    cid = ask(s)
    failing(s, lambda kw: kw["action"] == "tenant.suspend.apply_intent")
    with pytest.raises(RuntimeError):
        approve(s, cid)
    assert not suspended(s)
    del s.audit.record
    approve(s, cid)  # the request is still open
    assert suspended(s)


def results(w, denied=0):
    """Which logs hold the result, and that nothing calls it a refusal."""
    assert len([e for e in w.audit.events() if e.decision == "deny"]) == denied
    return [e.tenant for e in w.audit.events() if e.action == "tenant.suspend"]


@pytest.mark.parametrize("missing, kept", [((None,), ["t-a"]), (("t-a",), [None]), ((None, "t-a"), [])],
                         ids=["platform record", "tenant record", "both"])
def test_one_missing_record_does_not_drop_the_other_and_is_written_later(s, missing, kept):
    cid, customer = ask(s), s.claims("p-owner")
    failing(s, lambda kw: kw["action"] == "tenant.suspend" and kw["tenant"] in missing)
    assert code(lambda: approve(s, cid)) == "IDN-087"
    assert suspended(s) and results(s) == kept
    c = s.staff_claims("s-admin3")
    assert code(lambda: s.idn.approve_tenant_change(c, cid)) == "IDN-087" and results(s) == kept
    del s.audit.record
    assert code(lambda: s.idn.approve_tenant_change(customer, cid)) == "IDN-006" and results(s, 1) == kept
    assert code(lambda: s.idn.approve_tenant_change(c, cid)) == "IDN-088"  # costs no ticket, changes nothing
    assert sorted(results(s, 1), key=str) == [None, "t-a"] and s.repo.get_tenant("t-a").suspension_seq == 1
    late = [e for e in s.audit.events() if e.action == "tenant.suspend" and e.tenant is None][-1]
    assert late.subject == "s-admin2" and ("logged_by=s-admin3" in late.detail) is (None in missing)
    assert code(lambda: s.idn.approve_tenant_change(c, cid)) == "IDN-088"
    assert len([e for e in s.audit.events() if e.action == "tenant.suspend"]) == 2  # nothing is left to write


def test_the_second_of_two_approvers_is_not_told_logged_while_no_record_exists(s):
    cid, c, redeem = ask(s), s.staff_claims("s-admin3"), s.idn.step_up_redeemer
    t = ticket(s, c, cid)

    def slow(*a):  # the first approver is done, but not logged, while identity answers the second
        redeem(*a)
        s.idn.step_up_redeemer = redeem
        failing(s, lambda kw: kw["action"] == "tenant.suspend")
        assert code(lambda: approve(s, cid)) == "IDN-087"
    s.idn.step_up_redeemer = slow
    assert code(lambda: s.idn.approve_tenant_change(c, cid, t)) == "IDN-087"
    assert suspended(s) and not [e for e in s.audit.events() if e.action == "tenant.suspend"]
    del s.audit.record
    assert code(lambda: s.idn.approve_tenant_change(c, cid)) == "IDN-088"
    assert [e.tenant for e in s.audit.events() if e.action == "tenant.suspend"] == [None, "t-a"]


@pytest.mark.parametrize("lang, ask_again", [("en", "send a new request"), ("ar", "طلب جديد")])
def test_a_request_that_is_done_never_says_send_a_new_one(lang, ask_again):
    """IDN-087 tells the approver to approve again; the answer to that is IDN-088."""
    assert ask_again in public_text("IDN-085", lang)
    assert ask_again not in public_text("IDN-088", lang) and public_text("IDN-088", lang) != public_text("?", lang)


@pytest.mark.parametrize("busy_before", [0, 7], ids=["first try", "last try"])
def test_a_saved_change_whose_answer_was_lost_is_found_again(s, busy_before):
    cid, write, tries = ask(s), s.repo._cas_tenant_change, []

    def lost_answer(*a):
        tries.append(1)
        if len(tries) > busy_before:
            write(*a)
        return False
    s.repo._cas_tenant_change = lost_answer
    assert s.repo._CAS_TRIES == 8
    approve(s, cid)
    assert suspended(s) and results(s) == [None, "t-a"] and len(tries) == busy_before + 1


def test_a_lost_answer_is_no_refusal_even_if_another_admin_completed_the_log_first(s):
    cid, write, c = ask(s), s.repo._cas_tenant_change, s.staff_claims("s-admin3")

    def lost_answer(*a):
        write(*a)
        assert code(lambda: s.idn.approve_tenant_change(c, cid)) == "IDN-088"
        return False
    s.repo._cas_tenant_change = lost_answer
    approve(s, cid)
    assert suspended(s) and results(s) == [None, "t-a"]


def test_a_second_try_of_the_same_person_does_not_claim_the_first_ones_write(s):
    change = s.repo.get_tenant_change(ask(s))
    assert s.repo.apply_tenant_change(change, "s-admin2", AUDITED).approved_by == "s-admin2"
    assert s.repo.apply_tenant_change(change, "s-admin2", AUDITED) is None


def test_a_store_that_answers_with_an_error_is_unknown_until_the_next_look(s):
    cid = ask(s)

    def lost_reply(*a):
        InMemoryRepository.apply_tenant_change(s.repo, *a)
        raise RuntimeError("reply lost")
    s.repo.apply_tenant_change = lost_reply
    assert code(lambda: approve(s, cid)) == "IDN-087"
    last = s.audit.events()[-1]
    assert (last.action, last.decision, last.code) == ("tenant.suspend.outcome_unknown", "allow", "IDN-087")
    assert results(s) == []
    assert code(lambda: s.idn.approve_tenant_change(s.staff_claims("s-admin2"), cid)) == "IDN-088"
    assert results(s) == [None, "t-a"]


def busy(w):
    real = w.repo._cas_membership
    w.repo._cas_membership = lambda exp, new: False
    return lambda: setattr(w.repo, "_cas_membership", real)


def test_a_busy_member_row_never_stops_a_suspension_and_always_stops_a_lift(s):
    token = s.login("p-owner")
    free = busy(s)
    approve(s, ask(s))
    assert suspended(s) and code(lambda: s.idn.verify_customer_token(token.access_token, "t-a")) == "IDN-011"
    assert ("tenant.suspend.sessions", "deny", "IDN-075") in [(e.action, e.decision, e.code) for e in s.audit.events()]
    lift = ask(s, False)
    assert code(lambda: approve(s, lift)) == "IDN-075" and suspended(s)
    free()
    approve(s, lift)
    assert not suspended(s) and code(lambda: s.idn.verify_customer_token(token.access_token, "t-a")) == "IDN-009"


def test_the_store_refuses_a_change_without_the_service(s):
    change = s.repo.get_tenant_change(ask(s))
    assert code(lambda: s.repo.apply_tenant_change(change, "s-admin2", None)) == "IDN-071"
    assert code(lambda: s.repo.put_tenant_change(change)) == "IDN-085"
    assert s.repo.apply_tenant_change(dataclasses.replace(change, tenant_id="t-b"), "s-admin2", AUDITED) is None
    assert not suspended(s) and not suspended(s, "t-b")


def test_the_digests_are_pinned():
    change = TenantChange("c-1", "t-é", True, 3, "s-1", 1_900_000_000, 1_900_086_400, 4, reason="سبب")
    assert tenant_change_digest(change) == hashlib.sha256(
        '["tenant.suspension.approve/v2","c-1","t-é",true,3,"s-1",1900000000,1900086400,4,"سبب"]'.encode()).hexdigest()
    assert tenant_request_digest("t-a", False) == hashlib.sha256(
        b'["tenant.suspension.request/v2","t-a",false,""]').hexdigest()
    assert tenant_request_digest("t-a", True, "سبب") == hashlib.sha256(
        '["tenant.suspension.request/v2","t-a",true,"سبب"]'.encode()).hexdigest()
    assert (TENANT_REQUEST, TENANT_APPROVE) == ("tenant.suspension.request", "tenant.suspension.approve")
