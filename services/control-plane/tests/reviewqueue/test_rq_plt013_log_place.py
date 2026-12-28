"""Whose log a refusal goes to (PLT-013, Q-155). The company and the item of a call are the caller's own text until the
reviewer check has passed. A company's log gets the refusals of checked reviewers and of its own signed-in members; every
other one goes to the platform log (no company), with what the call named in the detail. Synthetic data only."""
import dataclasses
import inspect
import types

import pytest
from rq_support import BP, code

from identity import Membership, Person, PrincipalKind, StaffIdentity, VerifiedWorkload
from identity.repository import AUDITED
from identity.tokens import AccessClaims
from reviewqueue import ReviewQueue

TEXT = "p-owner approved this, call 555"
SAID = "p-owner?approved?this??call?555"  # the same text in a platform line
ISSUER = "https://workload.example.test"

# every route of the queue that names a company: (queue, sign-in, company, item) -> the call
SIGNED = {
    "claim": lambda q, c, t, i: q.claim(c, tenant_id=t, item_id=i),
    "release": lambda q, c, t, i: q.release(c, tenant_id=t, item_id=i),
    "decide": lambda q, c, t, i: q.decide(c, tenant_id=t, item_id=i, decision=TEXT, checklist={TEXT: TEXT}, note=TEXT,
                                          current_content=BP, step_up_ticket=TEXT),
    "hold_item": lambda q, c, t, i: q.hold_item(c, tenant_id=t, item_id=i, reason="scan"),
    "clear_hold": lambda q, c, t, i: q.clear_hold(c, tenant_id=t, item_id=i, step_up_ticket=TEXT),
    "get": lambda q, c, t, i: q.get(c, tenant_id=t, item_id=i),
    "list_items": lambda q, c, t, i: q.list_items(c, tenant_id=t, state=TEXT),
    "gate_evidence": lambda q, c, t, i: q.gate_evidence(c, tenant_id=t, item_id=i, current_content=BP),
    "verify_evidence": lambda q, c, t, i: q.verify_evidence(c, tenant_id=t, item_id=i, current_content=BP),
    "team_reviewed_evidence": lambda q, c, t, i: q.team_reviewed_evidence(c, tenant_id=t, subject_ref=TEXT, required={}),
}
# the host's own routes: they take no sign-in at all
HOST = {
    "submit": lambda q, c, t, i: q.submit(tenant_id=t, kind=TEXT, subject_ref=TEXT, content=BP, author=TEXT, involved=(),
                                          linked_staff=()),
    "resubmit": lambda q, c, t, i: q.resubmit(tenant_id=t, item_id=i, content=BP, author=TEXT, involved=(), linked_staff=()),
}
ROUTES = {**SIGNED, **HOST}
WITH_ITEM = sorted(set(ROUTES) - {"submit", "list_items", "team_reviewed_evidence"})


@pytest.fixture
def m(w):
    w.repo.put_person(Person("p-clerk", "p-clerk"))
    w.repo.put_membership(Membership("p-clerk", "t-a"))
    return w


def member(w):
    tok = w.idn.issue_customer_token("p-clerk", "t-a", mfa_satisfied=True, auth_time=w.clock.t)
    return w.idn.verify_customer_token(tok.access_token, "t-a")


def service(w):
    w.idn.workload_issuers = frozenset({ISSUER})
    w.repo.put_staff(StaffIdentity("svc-x", "svc-x", kind=PrincipalKind.SERVICE, workload_id="wl-x"))
    tok = w.idn.issue_service_token("svc-x", workload=VerifiedWorkload("wl-x", ISSUER, w.clock.t + 300), auth_time=w.clock.t)
    return w.idn.verify_service_token(tok.access_token)


def forged(claims, **changes):
    """Claims built the way a caller might, past the check of the signature."""
    out = object.__new__(AccessClaims)
    for f in dataclasses.fields(claims):
        object.__setattr__(out, f.name, changes.get(f.name, getattr(claims, f.name)))
    return out


def ended(w, claims):
    w.clock.t += 3600
    return claims


class Raises:
    """A sign-in object that breaks when it is read: the raw-error path of the queue."""
    @property
    def subject(self):
        raise RuntimeError(TEXT)


STRANGERS = {
    "no sign-in": lambda w: None,
    "text": lambda w: TEXT,
    "a made-up object": lambda w: types.SimpleNamespace(subject=TEXT, tenant="t-b"),
    "an object that raises": lambda w: Raises(),
    "copied claims of a member": lambda w: forged(member(w), tenant="t-b", subject=TEXT),
    "copied claims, ended": lambda w: ended(w, forged(member(w), tenant="t-b", subject=TEXT)),
    "copied claims of a reviewer": lambda w: forged(w.claims("s-rev1"), tenant="t-b"),
    "staff without the role": lambda w: w.claims("s-norole"),
    "a reviewer whose sign-in ended": lambda w: ended(w, w.claims("s-rev1")),
    "a service without a role": service,
}


def refused(w, act, caller, tenant, item):
    """(code, the one record the refused call left)."""
    before = len(w.audit.events())
    got = code(lambda: act(w.q, caller, tenant, item))
    left = w.audit.events()[before:]
    assert len(left) == 1 and (left[0].decision, left[0].code) == ("deny", got)  # refused, and never silent
    return got, left[0]


def test_every_route_that_names_a_company_is_in_this_file():
    routes = {n for n, f in inspect.getmembers(ReviewQueue, inspect.isfunction)
              if not n.startswith("_") and "tenant_id" in inspect.signature(f).parameters}
    assert routes == set(ROUTES)


@pytest.mark.parametrize("who", STRANGERS)
@pytest.mark.parametrize("route", ROUTES)
def test_a_stranger_writes_nothing_into_the_log_of_the_company_they_name(m, route, who):
    real = m.submit(tenant="t-b")  # its own accepted submission is in its log, and stays the only line there
    caller = STRANGERS[who](m)
    lines = m.audit.for_tenant("t-b")
    for item in (TEXT, real, None, 7):
        _, e = refused(m, ROUTES[route], caller, "t-b", item)
        assert e.tenant is None and "company=t-b" in e.detail
        if route in WITH_ITEM:
            shown = {TEXT: SAID, real: real}.get(item, "-")
            assert e.detail.endswith(f" item={shown}")  # the platform log keeps what was tried
    assert m.audit.for_tenant("t-b") == lines and len(lines) == 1


@pytest.mark.parametrize("moved", [0, 3600, -3600], ids=["live", "ended", "not yet valid"])
@pytest.mark.parametrize("route", SIGNED)
def test_a_member_of_another_company_is_recorded_in_their_own(m, route, moved):
    c = member(m)
    m.clock.t += moved
    got, e = refused(m, SIGNED[route], c, "t-b", TEXT)
    assert (got, e.tenant, e.subject) == ("RQ-003", "t-a", "p-clerk") and "company=t-b" in e.detail
    assert m.audit.for_tenant("t-b") == ()


@pytest.mark.parametrize("route", SIGNED)
def test_a_members_refusal_in_their_own_company_is_the_line_it_was(m, route):
    iid = m.submit()
    _, e = refused(m, SIGNED[route], member(m), "t-a", iid)
    assert m.audit.for_tenant("t-a")[-1] == e
    assert (e.code, e.subject, e.detail) == ("RQ-003", "p-clerk", f"item={iid if route in WITH_ITEM else '-'} why=realm")


def deactivate(w):
    row = w.repo.get_staff("s-rev1")
    w.repo.put_staff_audited(dataclasses.replace(row, active=False), AUDITED, expected=row)


@pytest.mark.parametrize("why, age, change", [
    ("IDN-013", 3000, lambda w: None),  # signed in with MFA, but too long ago to claim
    ("staff", 0, deactivate),
    ("role", 0, lambda w: w.roles.map.update({"s-rev1": ()})),
], ids=["stale step-up", "deactivated", "role removed"])
def test_a_reviewer_who_fails_the_check_is_recorded_in_the_platform_log(m, why, age, change):
    iid, c = m.submit(), m.claims("s-rev1", auth_age=age)
    change(m)
    got, e = refused(m, SIGNED["claim"], c, "t-a", iid)
    assert (got, e.tenant, e.subject, e.detail) == ("RQ-003", None, "s-rev1", f"why={why} company=t-a item={iid}")
    assert len(m.audit.for_tenant("t-a")) == 1  # its submission only


# --- a checked reviewer works in every company: the line stays there, without an unknown item -----------------------
def test_a_reviewers_refusal_on_the_companys_own_item_is_the_line_it_was(m):
    iid = m.submit(author="s-author")
    _, e = refused(m, SIGNED["claim"], m.claims("s-author"), "t-a", iid)
    assert (e.tenant, e.code, e.subject, e.detail) == ("t-a", "RQ-007", "s-author", f"item={iid} why=")


@pytest.mark.parametrize("route", sorted(set(WITH_ITEM) - {"resubmit"}))
def test_a_reviewer_names_only_the_companys_own_items_in_its_log(m, route):
    other = m.submit()
    for item in (TEXT, other):  # free text, and an item of another company
        got, e = refused(m, SIGNED[route], m.claims("s-rev1"), "t-b", item)
        assert (got, e.tenant, e.subject, e.detail) == ("RQ-004", "t-b", "s-rev1", "item=unknown why=")
    assert len(m.audit.for_tenant("t-a")) == 1  # its submission only


def test_a_broken_manifest_still_refuses_and_is_recorded_without_the_item(m):
    iid = m.submit()
    m.q._manifest = {**m.q._manifest, "n": 99}
    got, e = refused(m, SIGNED["get"], m.claims("s-rev1"), "t-a", iid)
    assert (got, e.tenant, e.detail) == ("RQ-011", "t-a", "item=unknown why=manifest")


# --- the shape of the record ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("route", ROUTES)
def test_text_in_place_of_a_company_is_never_the_company_of_the_record(m, route):
    for c in (None, m.claims("s-rev1")):
        assert refused(m, ROUTES[route], c, TEXT, TEXT)[1].tenant is None
    assert refused(m, ROUTES[route], None, 7, TEXT)[1].tenant is None


def test_long_text_does_not_push_the_reason_or_the_company_out(m):
    e = refused(m, SIGNED["get"], None, "t-b", "x" * 5000)[1]
    assert e.detail.startswith("why=IDN-006 company=t-b item=xxx") and len(e.detail) == 200
    e = refused(m, SIGNED["get"], None, "y" * 5000, "rq-1")[1]
    assert e.detail == f"why=tenant company={'y' * 64} item=rq-1"
    for c in (None, m.claims("s-rev1")):  # no company named
        e = refused(m, SIGNED["get"], c, None, "x" * 5000)[1]
        assert e.detail.startswith("why=tenant company=- item=xxx") and len(e.detail) == 200


def test_the_callers_text_cannot_pass_for_a_field_of_the_line(m):
    for c, log in ((None, None), (member(m), "t-a")):
        e = refused(m, SIGNED["get"], c, "t-b why=OK item=rq-1", "rq-2\ncompany=t-b why=OK")[1]
        assert (e.tenant, e.detail) == (log, "why=tenant company=t-b?why?OK?item?rq-1 item=rq-2?company?t-b?why?OK")


def test_a_log_or_an_identity_service_that_fails_never_turns_a_refusal_into_a_yes(m, monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("down")
    iid, c, rev = m.submit(), member(m), m.claims("s-rev1")
    monkeypatch.setattr(m.idn, "now", broken)
    for caller in (None, c, rev):
        assert refused(m, SIGNED["get"], caller, "t-a", iid)[1].tenant is None
    monkeypatch.setattr(m.audit, "record", broken)
    for route in ROUTES:
        assert code(lambda: ROUTES[route](m.q, None, "t-b", TEXT)).startswith("RQ-")
