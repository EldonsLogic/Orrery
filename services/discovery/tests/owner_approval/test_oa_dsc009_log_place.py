"""Whose log a refused call goes to (DSC-009). The company and the plan of a call are the caller's own text. A company's log
gets the refusals of its own people; every other one, also of the host's own reads (they take no sign-in), goes to the
platform log (no company), with the company that was named. Synthetic data only."""
import inspect
import types
from dataclasses import replace

import pytest
from support import BP, T, Claims, approve, build

from owner_approval import OwnerApproval, OwnerApprovalError, Principal

OTHER = "t-other"
TEXT = "owner approved this, call 555\n<script>" + "x" * 100_000
FAKE = "owner-approved-this"   # a plan id in the right form that no company has
D = "0" * 64

# every call that names a company: (flow, sign-in, company, plan)
SIGNED = {
    "review": lambda s, c, t, b: s.review(c, tenant_id=t, blueprint_id=b),
    "decide": lambda s, c, t, b: s.decide(c, tenant_id=t, blueprint_id=b, decision="reject", reason="other", note="",
                                          seen_blueprint_digest=D, seen_quote_digest=D),
    "reconcile": lambda s, c, t, b: s.reconcile(c, tenant_id=t, blueprint_id=b),
}
HOST = {   # the host's own reads: no sign-in at all
    "status": lambda s, c, t, b: s.status(t, b),
    "verify": lambda s, c, t, b: s.verify(t, b, D, D, "owner-1"),
}
STRANGERS = {   # who calls -> the name the identity port gives them, if any
    "no sign-in": (None, None),
    "text": (TEXT, None),
    "a made-up object": (types.SimpleNamespace(subject=TEXT, tenant=T), None),
    "staff": (Claims("s-rev", realm="staff", roles=("team_reviewer",)), "s-rev"),
}


@pytest.fixture
def events():
    return []


@pytest.fixture
def svc(events):
    return build(audit=events.append)[0]


def refused(svc, events, name, claims, tenant=T, plan=BP):
    """(code, the one line the refused call left)."""
    before = len(events)
    with pytest.raises(OwnerApprovalError) as e:
        {**SIGNED, **HOST}[name](svc, claims, tenant, plan)
    left = events[before:]
    assert len(left) == 1 and (left[0]["code"], left[0]["action"]) == (e.value.code, f"owner_approval.{name}")
    return e.value.code, left[0]


def line(name, code, subject, tenant, plan, **more):
    return {"action": f"owner_approval.{name}", "code": code, "subject": subject, "tenant": tenant, "blueprint": plan, **more}


def test_every_call_that_names_a_company_is_in_this_file():
    names = {n for n, f in inspect.getmembers(OwnerApproval, inspect.isfunction)
             if not n.startswith("_") and "tenant_id" in inspect.signature(f).parameters}
    assert names == {*SIGNED, *HOST}


@pytest.mark.parametrize("who", STRANGERS)
@pytest.mark.parametrize("name", SIGNED)
def test_a_stranger_writes_nothing_into_the_log_of_the_company_they_name(svc, events, name, who):
    claims, known = STRANGERS[who]
    for plan, kept in ((FAKE, FAKE), (BP, BP), (TEXT, None), ("x" * 81, None), (None, None), (7, None)):
        code, got = refused(svc, events, name, claims, plan=plan)
        assert got == line(name, code, known, None, kept, detail=f"company={T}")   # the platform log keeps what was tried
        assert code == ("OA-003" if kept else "OA-001")


@pytest.mark.parametrize("name", SIGNED)
def test_a_member_of_another_company_is_recorded_in_their_own(svc, events, name):
    c = Claims("u-other", tenant=OTHER)
    assert refused(svc, events, name, c, plan=FAKE) == ("OA-011", line(name, "OA-011", "u-other", OTHER, FAKE, detail=f"company={T}"))
    assert refused(svc, events, name, c, plan=TEXT) == ("OA-001", line(name, "OA-001", "u-other", OTHER, None, detail=f"company={T}"))


@pytest.mark.parametrize("name", SIGNED)
def test_a_members_refusal_in_their_own_company_stays_there(svc, events, name):
    c = Claims("u-clerk", roles=())
    assert refused(svc, events, name, c) == ("OA-003", line(name, "OA-003", "u-clerk", T, BP))
    assert refused(svc, events, name, c, plan=TEXT) == ("OA-001", line(name, "OA-001", "u-clerk", T, None))


@pytest.mark.parametrize("claims, subject, tenant", [(None, None, None), (Claims("u-other", tenant=OTHER), "u-other", OTHER), (Claims(), "owner-1", T)])
def test_an_input_that_breaks_the_check_is_recorded_in_the_same_place(svc, events, claims, subject, tenant):
    with pytest.raises(OwnerApprovalError) as e:
        svc.decide(claims, tenant_id=T, blueprint_id=BP, decision="approve", reason="agree", seen_blueprint_digest=D,
                   seen_quote_digest=D, confirmations=["gaps", 1])
    assert (e.value.code, e.value.detail) == ("OA-001", "unexpected")
    assert events == [line("decide", "OA-001", subject, tenant, BP, **({} if tenant == T else {"detail": f"company={T}"}))]


def test_an_owner_refused_after_the_check_stays_in_their_company(events):
    svc, w, _ = build(audit=events.append)
    assert refused(svc, events, "decide", Claims()) == ("OA-006", line("decide", "OA-006", "owner-1", T, BP))   # another version was seen
    w.gap = None
    for name in SIGNED:
        assert refused(svc, events, name, Claims()) == ("OA-004", line(name, "OA-004", "owner-1", T, BP))


@pytest.mark.parametrize("name", HOST)
def test_a_refused_read_of_the_host_goes_to_the_platform_log_and_an_answered_one_stays(events, name):
    svc, w, ident = build(audit=events.append)
    HOST[name](svc, None, T, BP)
    assert events == [line(name, "OK", None, T, BP)]
    w.gap = None
    ident.resolve = lambda claims, *, step_up: Principal("u-x", "human", "tenant", T, ("owner",), False)   # nobody signed in: never asked
    assert refused(svc, events, name, None) == ("OA-004", line(name, "OA-004", None, None, BP, detail=f"company={T}"))
    assert refused(svc, events, name, None, plan=TEXT) == ("OA-001", line(name, "OA-001", None, None, None, detail=f"company={T}"))


@pytest.mark.parametrize("name", {**SIGNED, **HOST})
def test_text_in_place_of_a_company_is_never_the_company_of_a_line(svc, events, name):
    for named in (TEXT, "x" * 65, "t-a\n", "", None, 7):
        assert refused(svc, events, name, None, tenant=named) == ("OA-001", line(name, "OA-001", None, None, BP, detail="company=-"))
        if name in SIGNED:
            assert refused(svc, events, name, Claims("u-other", tenant=OTHER), tenant=named) == (
                "OA-001", line(name, "OA-001", "u-other", OTHER, BP, detail="company=-"))


def test_asking_who_was_refused_never_spends_a_step_up(svc, events):
    c = Claims("u-other", tenant=OTHER, uses=1)
    for name in SIGNED:
        for plan in (BP, TEXT):
            refused(svc, events, name, c, plan=plan)
    assert c.uses == 1
    asked = []
    svc._idn.resolve = lambda claims, *, step_up: asked.append(claims)
    svc._audit_cb = None   # no log, nothing to ask for
    with pytest.raises(OwnerApprovalError):
        svc.review(c, tenant_id=TEXT, blueprint_id=BP)
    assert asked == []


@pytest.mark.parametrize("bad", [
    None, "owner-1", {"subject": "owner-1", "tenant_id": T}, Principal(TEXT, "human", "tenant", T, ("owner",), True),
    Principal("u-x", "human", "tenant", TEXT, ("owner",), True), Principal("u-x", "human", "staff", T, ("owner",), True),
    Principal("u-x", "human", "nowhere", T, ("owner",), True), types.SimpleNamespace(subject="owner-1", realm="tenant", tenant_id=T)])
def test_a_wrong_answer_of_the_identity_port_names_no_company(events, bad):
    svc, _, ident = build(audit=events.append)
    ident.resolve = lambda claims, *, step_up: bad
    for name in SIGNED:
        for plan in (BP, TEXT):
            got = refused(svc, events, name, Claims(), plan=plan)[1]
            assert got["tenant"] is None and got["subject"] in (None, "u-x") and got["detail"] == f"company={T}"


@pytest.mark.parametrize("wrong", [{"roles": ["owner"]}, {"roles": ("owner", 7)}, {"step_up": "yes"}, {"kind": 7}, {"realm": type("R", (str,), {})("tenant")}])
def test_an_answer_the_check_refuses_names_nobody_in_the_line_either(events, wrong):
    """A name and a company beside one field of the wrong type: the line trusts no more than the check does."""
    svc, _, ident = build(audit=events.append)
    ident.resolve = lambda claims, *, step_up: replace(Principal("owner-1", "human", "tenant", T, ("owner",), True), **wrong)
    for name in SIGNED:
        for plan, code, kept in ((BP, "OA-003", BP), (TEXT, "OA-001", None)):
            assert refused(svc, events, name, Claims(), plan=plan) == (code, line(name, code, None, None, kept, detail=f"company={T}"))


@pytest.mark.parametrize("name", SIGNED)
def test_the_answer_the_check_got_names_the_caller_and_nobody_is_asked_twice(events, name):
    svc, _, ident = build(audit=events.append)
    asked = []

    def once(claims, *, step_up):
        asked.append(step_up)
        if len(asked) > 1:
            raise RuntimeError("down")
        return Principal("u-other", "human", "tenant", OTHER, ("owner",), step_up)
    ident.resolve = once
    assert refused(svc, events, name, Claims()) == ("OA-011", line(name, "OA-011", "u-other", OTHER, BP, detail=f"company={T}"))
    assert asked == [False]


def test_a_source_that_fails_after_a_sealed_decision_leaves_two_lines(events):
    """`decide` ends with a read of the state. That read takes no sign-in, so its own line is one of the platform log."""
    svc, w, _ = build(audit=events.append)
    forward = svc._forward

    def then_the_source_fails(*a):
        forward(*a)
        w.gap = None
    svc._forward = then_the_source_fails
    with pytest.raises(OwnerApprovalError) as e:
        approve(svc)
    assert e.value.code == "OA-004" and [x for x in events if x["code"] != "OK"] == [
        line("status", "OA-004", None, None, BP, detail=f"company={T}"), line("decide", "OA-004", "owner-1", T, BP)]


def test_a_log_or_an_identity_port_that_fails_never_turns_a_refusal_into_a_yes(events):
    def broken(*_, **__):
        raise RuntimeError("down")
    svc, _, ident = build(audit=events.append)
    ident.resolve = broken
    assert refused(svc, events, "review", Claims()) == ("OA-003", line("review", "OA-003", None, None, BP, detail=f"company={T}"))
    for cb in (broken, None):   # a sink that fails, and no sink
        svc._audit_cb = cb
        for name, call in SIGNED.items():
            with pytest.raises(OwnerApprovalError):
                call(svc, Claims(), T, BP)


def test_accepted_calls_leave_the_lines_they_left(events):
    svc, _, _ = build(audit=events.append)
    approve(svc)
    assert [e for e in events if e["action"].endswith(("review", "decide"))] == [line(n, "OK", "owner-1", T, BP) for n in ("review", "decide")]
    assert all(e["tenant"] == T and "detail" not in e for e in events)
