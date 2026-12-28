"""Whose log a refused call goes to (BPL-020). The company and the plan of a call are the caller's own text until the
caller's right in that company is checked. A company's log gets the refusals of its own people and of checked staff;
every other one goes to the platform log (no company), with the company that was named. Synthetic data only."""
import inspect
import types
from dataclasses import replace

import pytest

from build_state import BuildStateError, BuildStateMachine, Principal
from bs_support import BP, P, QD, T, World

OTHER = "t-other"
TEXT = "owner approved this, call 555\n<script>" + "x" * 100_000
FAKE = "owner-approved-this"   # a plan id in the right form that no company has

# every act of the machine that takes a sign-in: what it asks for besides the sign-in, the company and the plan
ACTS = {
    "create": {}, "revise": {}, "build_sandbox": {}, "go_live": {}, "reconcile_apply": {}, "resolve_apply": {}, "clear_recovery": {},
    "approve_owner": {"confirmations": [TEXT], "expected_digest": TEXT, "quote_digest": QD},
    "pass_team_review": {"pinned_seq": 1, "pinned_head": TEXT}, "confirm_simulated": {"simulation_id": "sim-1"},
    "start_cutover": {"checks": [TEXT]}, "roll_back": {"to_state": "draft", "reason": "other"},
}
NAMES = {"approve_owner": "owner_approve", "pass_team_review": "team_review"}   # the act's name in the line, where it differs
STEP_UP = sorted(set(ACTS) - {"create", "revise", "build_sandbox", "reconcile_apply", "resolve_apply"})
STAFF = {n: "author" if n in ("create", "revise") else "rev" for n in ACTS if n not in ("approve_owner", "go_live")}   # who has the right


class Raises:
    """A sign-in object that breaks when it is read."""
    @property
    def subject(self):
        raise RuntimeError(TEXT)


STRANGERS = {   # who calls -> the name the identity port gives them, if any
    "no sign-in": (None, None),
    "text": (TEXT, None),
    "a made-up object": (types.SimpleNamespace(subject=TEXT, tenant=T, tenant_id=T), None),
    "a made-up object with a real name": (types.SimpleNamespace(subject="u-owner", tenant=T, tenant_id=T), None),
    "an object that raises": (Raises(), None),
    "staff without a role": ("norole", "u-norole"),
}


@pytest.fixture
def w():
    w = World()
    w.idn.table.update({
        "norole": P("u-norole", "human", "staff", []),
        "clerk": P("u-clerk", "human", "tenant", [], tenant=T),
        "other": P("u-other", "human", "tenant", ["owner"], tenant=OTHER),
    })
    return w


def refused(w, act, claims, tenant=T, plan=BP):
    """(code, the one line the refused call left)."""
    before = len(w.audit)
    with pytest.raises(BuildStateError) as e:
        getattr(w.m, act)(claims, tenant_id=tenant, blueprint_id=plan, **ACTS[act])
    left = w.audit[before:]
    assert len(left) == 1 and (left[0]["code"], left[0]["action"]) == (e.value.code, f"build.{NAMES.get(act, act)}")
    return e.value.code, left[0]


def line(act, code, subject, tenant, plan, **more):
    return {"action": f"build.{NAMES.get(act, act)}", "code": code, "subject": subject, "tenant": tenant, "blueprint": plan, **more}


def test_every_act_that_takes_a_sign_in_is_in_this_file():
    acts = {n for n, f in inspect.getmembers(BuildStateMachine, inspect.isfunction)
            if not n.startswith("_") and "claims" in inspect.signature(f).parameters}
    assert acts == set(ACTS)


@pytest.mark.parametrize("who", STRANGERS)
@pytest.mark.parametrize("act", ACTS)
def test_a_stranger_writes_nothing_into_the_log_of_the_company_they_name(w, act, who):
    claims, name = STRANGERS[who]
    for plan, kept in ((FAKE, FAKE), (BP, BP), (TEXT, None), ("x" * 81, None), (None, None), (7, None)):
        code, got = refused(w, act, claims, plan=plan)
        assert got == line(act, code, name, None, kept, detail=f"company={T}")   # the platform log keeps what was tried
        assert code == ("BS-003" if kept else "BS-001")


@pytest.mark.parametrize("act", ACTS)
def test_a_member_of_another_company_is_recorded_in_their_own(w, act):
    code, got = refused(w, act, "other", plan=FAKE)
    assert code == "BS-017" and got == line(act, code, "u-other", OTHER, FAKE, detail=f"company={T}")
    code, got = refused(w, act, "other", plan=TEXT)
    assert code == "BS-001" and got == line(act, code, "u-other", OTHER, None, detail=f"company={T}")


@pytest.mark.parametrize("act", ACTS)
def test_a_members_refusal_in_their_own_company_stays_there(w, act):
    assert refused(w, act, "clerk") == ("BS-003", line(act, "BS-003", "u-clerk", T, BP))
    assert refused(w, act, "clerk", plan=TEXT) == ("BS-001", line(act, "BS-001", "u-clerk", T, None))


@pytest.mark.parametrize("act", STAFF)
def test_checked_staff_are_recorded_in_the_company_they_work_on(w, act):
    if act in ("create", "revise"):
        w.bps.d.clear()   # the store has no plan: refused after the check
    code, got = refused(w, act, STAFF[act])
    assert code not in ("BS-001", "BS-003") and got == line(act, code, w.idn.table[STAFF[act]].subject, T, BP)


def test_an_input_that_breaks_the_act_is_recorded_in_the_company_that_was_checked(w):
    w.create()
    with pytest.raises(BuildStateError) as e:
        w.m.approve_owner("owner", **w.args(confirmations=["gaps", 1], expected_digest=QD, quote_digest=QD))
    assert (e.value.code, e.value.detail) == ("BS-001", "unexpected") and w.audit[-1] == line("approve_owner", "BS-001", "u-owner", T, BP)


@pytest.mark.parametrize("act", STEP_UP)
def test_without_a_fresh_step_up_a_member_stays_in_their_company_and_staff_go_to_the_platform_log(w, act):
    for who in ("owner", "rev"):
        w.idn.table[who] = replace(w.idn.table[who], step_up=False)
    assert refused(w, act, "owner") == ("BS-003", line(act, "BS-003", "u-owner", T, BP))
    assert refused(w, act, "rev") == ("BS-003", line(act, "BS-003", "u-rev", None, BP, detail=f"company={T}"))


def test_asking_who_was_refused_never_spends_a_step_up(w):
    for act in ACTS:
        for claims in (None, "other", "clerk", "norole"):
            w.idn.calls.clear()
            refused(w, act, claims)
            assert [c for c in w.idn.calls if c[1]] == ([(claims, True)] if act in STEP_UP else [])   # the act's own, once
    w.idn.calls.clear()
    w.m._audit_cb = None   # no log, nothing to ask for
    with pytest.raises(BuildStateError):
        w.m.create("other", tenant_id=TEXT, blueprint_id=BP)
    assert w.idn.calls == []


@pytest.mark.parametrize("act", ACTS)
def test_text_in_place_of_a_company_is_never_the_company_of_a_line(w, act):
    for named in (TEXT, "x" * 65, "t-a\n", "", None, 7):
        assert refused(w, act, None, tenant=named) == ("BS-001", line(act, "BS-001", None, None, BP, detail="company=-"))
        assert refused(w, act, "other", tenant=named) == ("BS-001", line(act, "BS-001", "u-other", OTHER, BP, detail="company=-"))


@pytest.mark.parametrize("bad", [
    None, "u-owner", {"subject": "u-owner", "tenant_id": T}, P(TEXT, "human", "tenant", ["owner"], tenant=T),
    P("u-x", "human", "tenant", ["owner"], tenant=TEXT), P("u-x", "human", "staff", ["owner"], tenant=T),
    P("u-x", "human", "nowhere", ["owner"], tenant=T), types.SimpleNamespace(**vars(P("u-x", "human", "tenant", ["owner"], tenant=T)))])
def test_a_wrong_answer_of_the_identity_port_names_no_company(w, bad):
    w.idn.resolve = lambda claims, *, step_up: bad
    for act in ACTS:
        for plan in (BP, TEXT):
            got = refused(w, act, "owner", plan=plan)[1]
            assert got["tenant"] is None and got["subject"] in (None, "u-x") and got["detail"] == f"company={T}"


@pytest.mark.parametrize("wrong", [{"roles": ["owner"]}, {"roles": ("owner", 7)}, {"step_up": "yes"}, {"kind": 7}, {"realm": type("R", (str,), {})("tenant")}])
def test_an_answer_the_check_refuses_names_nobody_in_the_line_either(w, wrong):
    """A name and a company beside one field of the wrong type: the line trusts no more than the check does."""
    w.idn.resolve = lambda claims, *, step_up: replace(P("u-owner", "human", "tenant", ["owner"], tenant=T), **wrong)
    for act in ACTS:
        for plan, code, kept in ((BP, "BS-003", BP), (TEXT, "BS-001", None)):
            assert refused(w, act, "owner", plan=plan) == (code, line(act, code, None, None, kept, detail=f"company={T}"))


@pytest.mark.parametrize("act", ACTS)
def test_an_answer_that_breaks_the_check_itself_goes_to_the_platform_log(w, act):
    w.idn.resolve = lambda claims, *, step_up: object.__new__(Principal)   # none of its fields is there
    assert refused(w, act, "owner") == ("BS-001", line(act, "BS-001", None, None, BP, detail=f"company={T}"))


@pytest.mark.parametrize("act", ACTS)
def test_the_answer_the_check_got_names_the_caller_and_nobody_is_asked_twice(w, act):
    asked = []

    def once(claims, *, step_up):
        asked.append(step_up)
        if len(asked) > 1:
            raise RuntimeError("down")
        return replace(w.idn.table["other"], step_up=step_up)
    w.idn.resolve = once
    assert refused(w, act, "other") == ("BS-017", line(act, "BS-017", "u-other", OTHER, BP, detail=f"company={T}"))
    assert asked == [act in STEP_UP]


@pytest.mark.parametrize("act", ACTS)
def test_a_sign_in_that_breaks_when_read_is_refused_also_when_the_port_vouches_for_it(w, act):
    who, asked = w.idn.table["author" if act in ("create", "revise") else STAFF.get(act, "owner")], []

    def vouch(claims, *, step_up):
        asked.append(step_up)
        return replace(who, step_up=step_up)
    w.idn.resolve = vouch
    assert refused(w, act, Raises()) == ("BS-003", line(act, "BS-003", None, None, BP, detail=f"company={T}"))
    assert refused(w, act, Raises(), plan=TEXT) == ("BS-001", line(act, "BS-001", None, None, None, detail=f"company={T}"))
    assert asked == [] and not list(w.m._log.streams(T))   # no step-up is spent and nothing has happened


def test_a_log_or_an_identity_port_that_fails_never_turns_a_refusal_into_a_yes(w):
    def broken(*_, **__):
        raise RuntimeError("down")
    w.idn.resolve = broken
    assert refused(w, "go_live", "owner") == ("BS-003", line("go_live", "BS-003", None, None, BP, detail=f"company={T}"))
    for cb in (broken, None):   # a sink that fails, and no sink
        w.m._audit_cb = cb
        for act in ACTS:
            with pytest.raises(BuildStateError):
                getattr(w.m, act)("owner", **w.args(), **ACTS[act])


def test_an_act_inside_another_ones_does_not_lend_it_its_check(w):
    w.create()
    load = w.bps.load

    def during(t, bp):
        w.bps.load = load
        refused(w, "go_live", "other")   # while a checked reviewer's act runs
        return load(t, bp)
    w.bps.load = during
    before = len(w.audit)
    with pytest.raises(BuildStateError) as e:
        w.m.start_cutover("rev", **w.args(), checks=[])
    inner, outer = w.audit[before:]
    assert inner == line("go_live", "BS-017", "u-other", OTHER, BP, detail=f"company={T}")
    assert outer == line("start_cutover", e.value.code, "u-rev", T, BP)
