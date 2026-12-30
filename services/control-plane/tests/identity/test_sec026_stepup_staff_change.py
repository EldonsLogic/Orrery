"""SEC-026 (ADR-0047 F2): asking for a restricted staff change and approving one each spend a single-use step-up ticket
bound to the session, the step and exactly what the person was shown. A fresh sign-in alone pays for nothing, a refused
ticket changes nothing, and what changed while identity answered applies nothing. Tickets come from the real MfaService."""
import dataclasses
import hashlib
import json
import threading

import pytest
from mfa_helpers import MfaWorld
from test_plt034 import Roles, code, staff
from test_plt048 import status

from identity import Channel, IdentityError, Realm, StaffChange, StaffChangeStatus
from identity.service import (STAFF_APPROVE_ACTION, STAFF_CHANGE_TTL, STAFF_REQUEST_ACTION, staff_change_digest,
                              staff_request_digest)
from identity.tokens import PrincipalKind, decode, encode

ADMINS = ("s-admin", "s-admin2", "s-admin3")
SOON, LONG = 5, 30  # seconds a broken rule may cost
STEPS = ("request", "approve")
LINK = ("link", "s-2", "s-3", False)
WANT = (STAFF_REQUEST_ACTION, "s-2", staff_request_digest(*LINK))


@pytest.fixture
def s(w):
    for sid in (*ADMINS, "s-2", "s-3"):
        staff(w, sid)
    w.idn.staff_roles = Roles({sid: frozenset({"platform_admin"}) for sid in ADMINS})
    w.mfa, w.factor = MfaWorld(w), {}
    w.idn.step_up_redeemer = w.mfa.svc.redeem_step_up
    for sid in ADMINS:
        start = w.mfa.svc.begin_staff_bootstrap(sid, w.mfa.bootstrap.issue(sid), source="gw-1")
        w.mfa.svc.confirm_totp_enrolment(Realm.STAFF, sid, start.factor_id, w.mfa.code(start.factor_id))
        w.factor[sid] = start.factor_id
    return w


def mint(w, claims, action, target, digest):
    """As the person's own screen does it: a new code, for exactly this step."""
    w.clock.advance(30)
    return w.mfa.svc.step_up_for(claims, w.mfa.code(w.factor[claims.subject]), action, target, digest)


def approval(w, cid):
    return STAFF_APPROVE_ACTION, cid, staff_change_digest(w.repo.get_change(cid))


def asked(w):
    c = w.staff_claims("s-admin")
    return w.idn.request_staff_link(c, "s-2", "s-3", mint(w, c, *WANT))


def step(w, name):
    """(claims, binding, call(claims, ticket)) for one step that is ready to run."""
    if name == "request":
        return w.staff_claims("s-admin"), WANT, lambda c, t: w.idn.request_staff_link(c, "s-2", "s-3", t)
    cid = asked(w)
    return w.staff_claims("s-admin2"), approval(w, cid), lambda c, t: w.idn.approve_staff_change(c, cid, t)


def snap(w):
    return dict(w.repo._changes), dict(w.repo._staff)


def spent(w, claims, ticket, binding):
    try:
        w.mfa.svc.redeem_step_up(claims, ticket, *binding)
    except IdentityError as e:
        assert e.code == "IDN-065"
        return True
    return False


def refused(w, call, want="IDN-065"):
    before = snap(w)
    assert code(call) == want
    assert snap(w) == before


def linked(w):
    return "s-3" in w.repo.get_staff("s-2").linked_staff_ids


# --- each step needs its own ticket, once ------------------------------------------------------------
def test_two_people_with_a_ticket_each_make_the_change(s):
    cid = asked(s)
    assert not linked(s) and status(s, cid) is StaffChangeStatus.PENDING
    c, b = s.staff_claims("s-admin2"), approval(s, cid)
    t = mint(s, c, *b)
    s.idn.approve_staff_change(c, cid, t)
    assert linked(s) and s.repo.get_change(cid).approved_by == "s-admin2" and spent(s, c, t, b)


@pytest.mark.parametrize("name", STEPS)
def test_a_fresh_sign_in_pays_for_nothing_and_an_old_one_with_a_ticket_is_enough(s, name):
    c, b, call = step(s, name)
    for bad in (None, "", 7, "not-a-ticket", "x" * 5000, "0" * 64):
        refused(s, lambda: call(c, bad))
    pair = s.idn.issue_staff_token(c.subject, mfa_satisfied=True, auth_time=s.clock() - 3000)
    old = s.idn.verify_staff_human_token(pair.access_token)
    call(old, mint(s, old, *b))
    assert name == "request" or linked(s)


@pytest.mark.parametrize("name", STEPS)
def test_a_used_or_expired_ticket_is_refused(s, name):
    c, b, call = step(s, name)
    t = mint(s, c, *b)
    s.mfa.svc.redeem_step_up(c, t, *b)
    refused(s, lambda: call(c, t))
    t = mint(s, c, *b)
    s.clock.advance(120)
    refused(s, lambda: call(c, t))


@pytest.mark.parametrize("name", STEPS)
def test_the_ticket_of_another_person_or_session_is_refused(s, name):
    c, b, call = step(s, name)
    for other in (s.staff_claims("s-admin3"), s.staff_claims(c.subject)):
        t = mint(s, other, *b)
        refused(s, lambda: call(c, t))


def test_a_ticket_for_another_step_or_change_is_refused(s):
    c, b, call = step(s, "request")
    for other in (("support.approve", *b[1:]), (STAFF_APPROVE_ACTION, *b[1:]), (b[0], "s-3", b[2]),
                  *((b[0], b[1], staff_request_digest(*what)) for what in (
                      ("unlink", "s-2", "s-3", False), ("founder", "s-2", "", True), ("link", "s-2", "s-1", False),
                      ("link", "s-3", "s-2", False), ("link", "s-2", "s-3", True)))):
        t = mint(s, c, *other)
        refused(s, lambda: call(c, t))


def test_a_ticket_to_make_a_founder_cannot_remove_one(s):
    c = s.staff_claims("s-admin")
    t = mint(s, c, STAFF_REQUEST_ACTION, "s-2", staff_request_digest("founder", "s-2", "", True))
    refused(s, lambda: s.idn.request_founder_change(c, "s-2", False, t))
    t = mint(s, c, STAFF_REQUEST_ACTION, "s-2", staff_request_digest("founder", "s-2", "", True))
    assert s.repo.get_change(s.idn.request_founder_change(c, "s-2", True, t)).flag is True
    t = mint(s, c, STAFF_REQUEST_ACTION, "s-2", staff_request_digest("unlink", "s-2", "s-3", False))
    assert s.repo.get_change(s.idn.request_staff_unlink(c, "s-2", "s-3", t)).action == "unlink"


def test_a_ticket_approves_one_request_only(s):
    first, second = asked(s), asked(s)
    c = s.staff_claims("s-admin2")
    t = mint(s, c, *approval(s, first))
    refused(s, lambda: s.idn.approve_staff_change(c, second, t))
    t = mint(s, c, STAFF_REQUEST_ACTION, second, approval(s, second)[2])  # the right request, another step
    refused(s, lambda: s.idn.approve_staff_change(c, second, t))


@pytest.mark.parametrize("field, value", [("action", "unlink"), ("staff_a", "s-3"), ("staff_b", "s-1"), ("flag", True),
                                          ("requested_by", "s-admin3"), ("requested_at", 5), ("expires_at", 5),
                                          ("requester_session", 9)])
def test_the_approver_signs_every_field_that_was_shown(s, field, value):
    cid = asked(s)
    shown = s.repo.get_change(cid)
    c = s.staff_claims("s-admin2")
    t = mint(s, c, STAFF_APPROVE_ACTION, cid, staff_change_digest(dataclasses.replace(shown, **{field: value})))
    refused(s, lambda: s.idn.approve_staff_change(c, cid, t))


@pytest.mark.parametrize("name", STEPS)
def test_no_redeemer_an_error_or_an_odd_answer_is_refused(s, name):
    c, _, call = step(s, name)

    def down(*a):
        raise RuntimeError("store down")
    for redeemer in (None, down, lambda *a: True, lambda *a: False, lambda *a: "ok"):
        s.idn.step_up_redeemer = redeemer
        refused(s, lambda: call(c, "0" * 64), "IDN-064")


def test_claims_without_mfa_are_refused_before_the_ticket(s):
    c, b, _ = step(s, "request")
    t = mint(s, c, *b)
    token, _ = encode(s.staff_cfg, subject="s-admin", tenant=None, session_version=c.session_version,
                      mfa_satisfied=False, auth_time=s.clock(), now=s.clock(), kind=PrincipalKind.HUMAN,
                      session_id=c.session_id)
    weak = decode(token, s.staff_cfg, now=s.clock(), tenant=None)
    refused(s, lambda: s.idn.request_staff_link(weak, "s-2", "s-3", t), "IDN-013")
    assert not spent(s, c, t, b)


# --- the ticket comes last -------------------------------------------------------------------------------
def test_a_refused_approver_or_request_costs_no_code(s):
    cid = asked(s)
    b = approval(s, cid)
    s.repo._staff["s-admin3"] = dataclasses.replace(s.repo.get_staff("s-admin3"),
                                                    linked_staff_ids=frozenset({"s-admin"}))
    c = s.staff_claims("s-admin2")
    t, t3 = mint(s, c, *b), mint(s, s.staff_claims("s-admin3"), *b)
    refused(s, lambda: s.idn.approve_staff_change(c, "nope", t), "IDN-073")
    refused(s, lambda: s.idn.approve_staff_change(s.staff_claims("s-admin3"), cid, t3), "IDN-071")  # linked
    refused(s, lambda: s.idn.request_staff_link(c, "s-2", "s-9", t), "IDN-010")
    s.idn.staff_roles.table.pop("s-admin2")
    refused(s, lambda: s.idn.approve_staff_change(c, cid, t), "IDN-071")
    assert not spent(s, c, t, b)


# --- what changed while identity answered ------------------------------------------------------------------
def meanwhile(w, change):
    """Identity takes the payment, then `change` happens, then its answer arrives."""
    redeem = w.idn.step_up_redeemer

    def slow(*a):
        redeem(*a)
        w.idn.step_up_redeemer = redeem
        change()
    w.idn.step_up_redeemer = slow


def row(w, sid, **kw):
    w.repo._staff[sid] = dataclasses.replace(w.repo.get_staff(sid), **kw)


@pytest.mark.parametrize("lost, want", [
    (lambda w, sid: w.idn.staff_roles.table.pop(sid), "IDN-071"), (lambda w, sid: row(w, sid, active=False), "IDN-009"),
    (lambda w, sid: w.repo.bump_staff_session(sid, None), "IDN-009"), (lambda w, sid: w.clock.advance(4000), "IDN-004")],
    ids=["role", "account", "sessions", "token"])
@pytest.mark.parametrize("name", STEPS)
def test_a_right_lost_while_identity_answered_changes_nothing(s, name, lost, want):
    c, b, call = step(s, name)
    t, changes = mint(s, c, *b), dict(s.repo._changes)
    meanwhile(s, lambda: lost(s, c.subject))
    assert code(lambda: call(c, t)) == want
    assert s.repo._changes == changes and not linked(s)
    deny = s.audit.events()[-1]
    assert (deny.decision, deny.code, deny.subject) == ("deny", want, c.subject)


def test_a_target_that_went_away_while_the_request_was_paid_is_not_asked_for(s):
    c, b, call = step(s, "request")
    t = mint(s, c, *b)
    meanwhile(s, lambda: s.repo._staff.pop("s-3"))
    assert code(lambda: call(c, t)) == "IDN-010" and not s.repo._changes


@pytest.mark.parametrize("change, want", [
    (lambda w, cid: w.repo._changes.pop(cid), "IDN-073"),
    (lambda w, cid: w.repo._changes.update({cid: dataclasses.replace(w.repo.get_change(cid), staff_b="s-1")}), "IDN-073"),
    (lambda w, cid: [row(w, sid, verified_channels=frozenset({Channel("email", "one@example.test")}))
                     for sid in ("s-admin", "s-admin2")], "IDN-071")],
    ids=["gone", "another change under the same id", "the two turn out to be one person"])
def test_a_request_that_changed_while_identity_answered_is_not_applied(s, change, want):
    c, b, call = step(s, "approve")
    t = mint(s, c, *b)
    meanwhile(s, lambda: change(s, b[1]))
    assert code(lambda: call(c, t)) == want
    assert not linked(s) and spent(s, c, t, b)


def test_a_request_that_ran_out_while_identity_answered_is_not_applied(s):
    cid = asked(s)
    s.clock.advance(STAFF_CHANGE_TTL - 60)
    c = s.staff_claims("s-admin2")
    t = mint(s, c, *approval(s, cid))
    meanwhile(s, lambda: s.clock.advance(30))
    assert code(lambda: s.idn.approve_staff_change(c, cid, t)) == "IDN-073"
    assert status(s, cid) is StaffChangeStatus.PENDING and not linked(s)


# --- the person who asked must still count (review of #1002, M1) ----------------------------------------------
GONE = [lambda w: w.idn.staff_roles.table.pop("s-admin"), lambda w: row(w, "s-admin", active=False),
        lambda w: w.repo.bump_staff_session("s-admin", None), lambda w: row(w, "s-admin", kind=PrincipalKind.SERVICE)]


@pytest.mark.parametrize("what", ["link", "founder"])
@pytest.mark.parametrize("when", ["before", "while identity answered"])
@pytest.mark.parametrize("gone", GONE, ids=["role", "account", "sessions", "no person"])
def test_a_request_dies_with_the_right_of_the_person_who_asked(s, gone, when, what):
    c = s.staff_claims("s-admin")
    if what == "link":
        cid = asked(s)
    else:
        cid = s.idn.request_founder_change(c, "s-2", True, mint(
            s, c, STAFF_REQUEST_ACTION, "s-2", staff_request_digest("founder", "s-2", "", True)))
    c = s.staff_claims("s-admin2")
    b = approval(s, cid)
    t = mint(s, c, *b)
    gone(s) if when == "before" else meanwhile(s, lambda: gone(s))
    assert code(lambda: s.idn.approve_staff_change(c, cid, t)) == "IDN-073"
    assert "requester_no_longer_counts" in s.audit.events()[-1].detail
    assert not linked(s) and not s.repo.get_staff("s-2").founder and status(s, cid) is StaffChangeStatus.PENDING
    assert spent(s, c, t, b) is (when != "before")


@pytest.mark.parametrize("gone", GONE[1:], ids=["account", "sessions", "no person"])
def test_the_store_asks_for_the_requester_inside_the_write(s, gone):
    """After every check of the service, between the store's own read and its write."""
    cid = asked(s)
    write = s.repo._cas_apply

    def late(*a):
        s.repo._cas_apply = write
        gone(s)
        return write(*a)
    s.repo._cas_apply = late
    c = s.staff_claims("s-admin2")
    t = mint(s, c, *approval(s, cid))
    assert code(lambda: s.idn.approve_staff_change(c, cid, t)) == "IDN-073"
    assert not linked(s) and status(s, cid) is StaffChangeStatus.PENDING


def test_another_change_to_the_requesters_row_does_not_stop_the_apply(s):
    cid = asked(s)
    write = s.repo._cas_apply

    def late(*a):
        s.repo._cas_apply = write
        row(s, "s-admin", display_name="New Name")
        return write(*a)
    s.repo._cas_apply = late
    c = s.staff_claims("s-admin2")
    s.idn.approve_staff_change(c, cid, mint(s, c, *approval(s, cid)))
    assert linked(s) and s.repo.get_staff("s-admin").display_name == "New Name"


def test_a_requester_who_is_a_party_keeps_the_link(s):
    c = s.staff_claims("s-admin")
    cid = s.idn.request_staff_link(c, "s-admin", "s-3", mint(
        s, c, STAFF_REQUEST_ACTION, "s-admin", staff_request_digest("link", "s-admin", "s-3", False)))
    c = s.staff_claims("s-admin2")
    s.idn.approve_staff_change(c, cid, mint(s, c, *approval(s, cid)))
    assert s.repo.get_staff("s-admin").linked_staff_ids == frozenset({"s-3"})


def test_an_applied_change_is_still_announced_after_the_requester_left(s):
    cid = asked(s)
    c = s.staff_claims("s-admin2")

    def down(notice):
        raise RuntimeError("mail down")
    s.idn.notifier = down
    assert code(lambda: s.idn.approve_staff_change(c, cid, mint(s, c, *approval(s, cid)))) == "IDN-074"
    GONE[0](s)
    s.idn.notifier = None
    assert code(lambda: s.idn.approve_staff_change(c, cid, mint(s, c, *approval(s, cid)))) == "IDN-076"
    assert s.repo.get_change(cid).notice_pending is False


def test_two_approvers_paying_at_once_make_the_change_once(s):
    cid = asked(s)
    b = approval(s, cid)
    calls = [(c, mint(s, c, *b)) for c in (s.staff_claims("s-admin2"), s.staff_claims("s-admin3"))]
    redeem, both_paid, out = s.idn.step_up_redeemer, threading.Barrier(2), {}

    def together(*a):
        redeem(*a)
        both_paid.wait(SOON)
    s.idn.step_up_redeemer = together

    def run(c, t):
        try:
            out[c.subject] = s.idn.approve_staff_change(c, cid, t)
        except IdentityError as e:
            out[c.subject] = e.code
    threads = [threading.Thread(target=run, args=call, daemon=True) for call in calls]
    [t.start() for t in threads]
    [t.join(LONG) for t in threads]
    assert sorted(out.values(), key=str) == ["IDN-076", None]
    assert linked(s) and len([e for e in s.audit.events() if e.action == "staff.change.apply_intent"]) == 1


def test_a_slow_identity_answer_holds_nobody_else_up(s):
    first, second = asked(s), asked(s)
    c, d = s.staff_claims("s-admin2"), s.staff_claims("s-admin3")
    t, u = mint(s, c, *approval(s, first)), mint(s, d, *approval(s, second))
    redeem, entered, go = s.idn.step_up_redeemer, threading.Event(), threading.Event()

    def slow(claims, *a):
        redeem(claims, *a)
        if claims.subject == "s-admin2":
            entered.set()
            go.wait(LONG)
    s.idn.step_up_redeemer = slow
    waiting = threading.Thread(target=lambda: s.idn.approve_staff_change(c, first, t), daemon=True)
    waiting.start()
    assert entered.wait(LONG)
    other = threading.Thread(target=lambda: s.idn.approve_staff_change(d, second, u), daemon=True)
    other.start()
    other.join(SOON)
    in_time = status(s, second) is StaffChangeStatus.APPLIED and status(s, first) is StaffChangeStatus.PENDING
    go.set()
    waiting.join(LONG)
    assert in_time and status(s, first) is StaffChangeStatus.APPLIED


def test_finishing_the_notice_of_an_applied_change_costs_a_ticket_too(s):
    cid = asked(s)
    c = s.staff_claims("s-admin2")

    def down(notice):
        raise RuntimeError("mail down")
    s.idn.notifier = down
    t = mint(s, c, *approval(s, cid))
    assert code(lambda: s.idn.approve_staff_change(c, cid, t)) == "IDN-074" and linked(s)
    sent = []
    s.idn.notifier = sent.append
    refused(s, lambda: s.idn.approve_staff_change(c, cid, t))  # the used one
    assert not sent
    assert code(lambda: s.idn.approve_staff_change(c, cid, mint(s, c, *approval(s, cid)))) == "IDN-076"
    assert [n["event"] for n in sent] == ["applied"]


# --- the exact encoding, for the clients that compute it ------------------------------------------------------
def test_the_digests_are_pinned():
    change = StaffChange("chg-1", "founder", "s-2", "", True, "s-admin", 1_900_000_000, 1_900_086_400,
                         requester_session=4)
    for got, shown in (
            (staff_request_digest("link", "s-2", "s-é", False), ["staff.change.request/v1", "link", "s-2", "s-é", False]),
            (staff_change_digest(change), ["staff.change.approve/v1", "chg-1", "founder", "s-2", "", True, "s-admin",
                                           1_900_000_000, 1_900_086_400, 4])):
        raw = json.dumps(shown, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        assert got == hashlib.sha256(raw).hexdigest()
    assert (STAFF_REQUEST_ACTION, STAFF_APPROVE_ACTION) == ("staff.change.request", "staff.change.approve")
