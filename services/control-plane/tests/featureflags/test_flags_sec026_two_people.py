"""SEC-026: it takes two people to lift a safety stop (a kill on a restricted flag, on a tenant or on the platform):
one asks, a different one confirms, each with the role and their own ticket. One person sets a stop, at once. Against
the real identity and MFA services; races are driven with events."""
import dataclasses
import threading

import pytest

from conftest import DEFS
from featureflags import FlagAdmin, FlagError, FlagDef, Registry, approve_binding, propose_binding, release_binding
from featureflags.admin import PROPOSAL_TTL
from featureflags.model import RESTRICTED_CATEGORIES
from featureflags.stepup import ticket_ref
from identity import Channel, StaffIdentity
from identity.tokens import PrincipalKind, decode, encode
from test_flags_sec026_review import LONG, SOON, Stall, meanwhile, refusal, staff_row, start, trace
from test_flags_sec026_stepup import K, spent

AGENT, MONEY, TAX = "agents.draft_inbox", "pay.run_batching", "tax.new_pack_path"
STOPS = [pytest.param("flag", {"key": AGENT}, "release_kill_flag", id="agent authority"),
         pytest.param("flag", {"key": TAX}, "release_kill_flag", id="compliance"),
         pytest.param("flag", {"key": MONEY}, "release_kill_flag", id="money"),
         pytest.param("tenant", {"tenant_id": "t-a"}, "release_kill_tenant", id="tenant"),
         pytest.param("platform", {}, "release_platform_kill", id="platform")]
every_stop = pytest.mark.parametrize("level, kw, kind", STOPS)
A_FLAG = dict(key=AGENT)


def stopped(w, level="flag", kw=A_FLAG):
    k = w.store.kill_state()
    return k.platform if level == "platform" else (
        kw["key"] in k.flags if level == "flag" else kw["tenant_id"] in k.tenants)


def stop(w, level="flag", kw=A_FLAG, who="s-3"):
    return w.admin.engage_kill(w.staff(who), level, "incident", **kw)


def ask(w, kind="release_kill_flag", kw=A_FLAG, who="s-1", **more):
    return w.admin.propose(w.fresh(who), kind, "cause found and fixed", **kw, **more)


def confirm(w, p, who="s-2"):
    return w.admin.approve(w.fresh(who), p.proposal_id)


def asked(w):
    stop(w)
    return ask(w)


# --- which stops, and what one person can do ---------------------------------------------------
@pytest.mark.parametrize("d", DEFS, ids=lambda d: d.key)
def test_the_restricted_categories_are_the_list_of_flags_that_need_two(w, d):
    w.admin.engage_kill(w.staff("s-3"), "flag", "incident", key=d.key)
    alone = lambda: w.admin.release_kill(w.fresh("s-1"), "flag", "all clear", key=d.key)  # noqa: E731
    if d.category in RESTRICTED_CATEGORIES:
        assert refusal(alone) == "FLG-014" and stopped(w, "flag", {"key": d.key})
    else:
        assert alone().approved_by is None and not stopped(w, "flag", {"key": d.key})


@every_stop
def test_one_person_sets_it_at_once_and_cannot_lift_it(w, level, kw, kind):
    assert stop(w, level, kw).new is True and stopped(w, level, kw)  # no role, no ticket
    for who in ("s-1", "s-3"):  # with and without the role
        assert refusal(lambda: w.admin.release_kill(w.fresh(who), level, "all clear", **kw)) == "FLG-014"
    assert stopped(w, level, kw)


@every_stop
def test_two_people_lift_it_and_the_log_holds_both_names_the_reason_and_the_times(w, level, kw, kind):
    stop(w, level, kw)
    c1 = w.fresh("s-1")
    t1 = w.ticket(c1, propose_binding(kind, "cause found and fixed", w.store.kill_state().epoch, **kw))
    p = w.admin.propose(c1, kind, "cause found and fixed", step_up_ticket=t1, **kw)
    asked_at = w.clock()
    assert stopped(w, level, kw)  # asking lifts nothing
    w.clock.advance(300)
    c2 = w.fresh("s-2")
    t2 = w.ticket(c2, approve_binding(p))
    w.admin.approve(c2, p.proposal_id, t2)
    assert not stopped(w, level, kw)
    got = [(r.action, r.staff_id, r.approved_by, r.reason, r.at, r.step_ups) for r in w.store.audit()[1:]]
    assert got == [("kill.release.proposed", "s-1", None, "cause found and fixed", asked_at, (ticket_ref(t1),)),
                   (f"kill.release.{level}", "s-1", "s-2", "cause found and fixed", w.clock(),
                    (ticket_ref(t1), ticket_ref(t2)))]


def test_with_one_person_left_the_stop_stays(w):
    p = asked(w)
    w.roles.held = {("s-1", "platform_admin")}  # nobody else holds the role
    for call, code in ((lambda: confirm(w, p, "s-1"), "FLG-015"), (lambda: confirm(w, p, "s-2"), "FLG-013"),
                       (lambda: w.admin.release_kill(w.fresh("s-1"), "flag", "all clear", key=AGENT), "FLG-014")):
        assert refusal(call) == code and stopped(w)
    w.clock.advance(PROPOSAL_TTL)
    assert refusal(lambda: confirm(w, p, "s-1")) == "FLG-015" and stopped(w)
    w.roles.held.add(("s-2", "platform_admin"))  # the way out: a second person gets the role
    assert confirm(w, ask(w)).approved_by == "s-2" and not stopped(w)


# --- the same person is never both ----------------------------------------------------------------
def linked(w):
    staff_row(w, "s-2", linked_staff_ids=frozenset({"s-1"}))


def same_address(w):
    for sid in ("s-1", "s-2"):
        staff_row(w, sid, verified_channels=frozenset({Channel("email", "one@example.test")}))


def renamed(w):
    """The account moved to a new id: the old one is closed, the new one holds the role."""
    staff_row(w, "s-1", active=False)


def row_gone(w):
    w.repo._staff.pop("s-1")


@every_stop
@pytest.mark.parametrize("who, change, code", [
    ("s-1", lambda w: None, "FLG-015"), ("s-2", linked, "FLG-012"), ("s-2", same_address, "FLG-012"),
    ("s-2", renamed, "FLG-015"), ("s-2", row_gone, "FLG-012")],
    ids=["a second session", "a linked account", "an account with the same address", "a renamed account",
         "an account whose old row is gone"])
def test_the_same_person_cannot_confirm(w, level, kw, kind, who, change, code):
    stop(w, level, kw)
    p = ask(w, kind, kw)
    change(w)
    c, b = w.fresh(who), approve_binding(p)
    t = w.ticket(c, b)
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == code
    assert stopped(w, level, kw) and p.proposal_id in w.store._proposals and not spent(w, c, t, b)


def test_a_store_that_forgets_who_asked_does_not_let_that_person_confirm(w):
    p, real = asked(w), w.store.take_proposal
    w.store.take_proposal = lambda pid, now, not_by=None, **kw: real(pid, now, **kw)
    assert refusal(lambda: confirm(w, p, "s-1")) == "FLG-012" and stopped(w)


def service_token(w, sid):
    tok, _ = encode(w.idn.staff, subject=sid, tenant=None, session_version=w.repo.get_staff(sid).session_version,
                    mfa_satisfied=True, auth_time=w.clock(), now=w.clock(), kind=PrincipalKind.SERVICE,
                    session_id="s")  # only its kind is wrong
    return decode(tok, w.idn.staff, now=w.clock(), tenant=None)


def test_a_service_account_is_neither_of_the_two(w):
    p = asked(w)
    for call in (lambda: w.admin.approve(service_token(w, "s-2"), p.proposal_id),
                 lambda: w.admin.propose(service_token(w, "s-2"), "release_kill_flag", "all clear", key=AGENT),
                 lambda: w.admin.withdraw_release(service_token(w, "s-1"), p.proposal_id)):
        assert refusal(call) == "FLG-010" and stopped(w)
    w.repo._store_staff(StaffIdentity("svc-9", "svc-9", mfa_enrolled=True))
    w.roles.held.add(("svc-9", "platform_admin"))
    assert refusal(lambda: w.admin.approve(w.fresh("svc-9"), p.proposal_id, None)) == "FLG-010" and stopped(w)


def broken_lookup(w):
    def down(*a):
        raise RuntimeError("staff store down")
    w.repo.staff_linking_to = down


@pytest.mark.parametrize("change, why", [(linked, "same_person"), (same_address, "same_person"),
                                         (broken_lookup, "link_lookup"), (row_gone, "link_lookup")])
def test_an_account_that_turns_out_to_be_the_same_person_while_identity_answered_lifts_nothing(w, change, why):
    p = asked(w)
    c = w.fresh("s-2")
    t = w.ticket(c, approve_binding(p))
    meanwhile(w, lambda: change(w))
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-012"
    trace(w, "FLG-012", t, why)
    assert stopped(w)


# --- two at once ----------------------------------------------------------------------------------
def test_two_people_confirming_each_other_at_once_lift_it_once(w):
    stop(w)
    p, q = ask(w, who="s-1"), ask(w, who="s-2")
    calls = [(c, r, w.ticket(c, approve_binding(r))) for c, r in ((w.fresh("s-2"), p), (w.fresh("s-1"), q))]
    redeem, both_paid = w.admin._step_up, threading.Barrier(2)

    def together(*a):
        redeem(*a)
        both_paid.wait(SOON)
    w.admin._step_up = together
    runs = [start(lambda c=c, r=r, t=t: w.admin.approve(c, r.proposal_id, t)) for c, r, t in calls]
    [t.join(LONG) for t, _ in runs]
    assert sorted("got" if "got" in out else out["err"].code for _, out in runs)[-1] == "got"
    assert len([1 for _, out in runs if "got" in out]) == 1 and not stopped(w)
    assert len([r for r in w.store.audit() if r.action == "kill.release.flag"]) == 1


def test_one_lift_ends_every_other_request(w):
    stop(w, "tenant", {"tenant_id": "t-b"})
    stop(w)
    p, q = ask(w), ask(w, "release_kill_tenant", {"tenant_id": "t-b"})
    confirm(w, p)
    assert refusal(lambda: confirm(w, q)) == "FLG-015" and stopped(w, "tenant", {"tenant_id": "t-b"})


# --- the request ends by itself, or is taken back ----------------------------------------------------
def test_a_request_ends_after_fifteen_minutes(w):
    p, asked_at = asked(w), w.clock()
    assert (PROPOSAL_TTL, p.expires_at) == (900, asked_at + 900)
    w.clock.t = asked_at + 860
    c, b = w.fresh("s-2"), approve_binding(p)
    t = w.ticket(c, b)
    w.clock.t = p.expires_at
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-015"
    assert stopped(w) and not spent(w, c, t, b)
    p = ask(w)
    w.clock.t = p.expires_at - 40
    c = w.fresh("s-2")
    t = w.ticket(c, approve_binding(p))
    w.clock.t = p.expires_at - 1  # the last second still counts
    assert w.admin.approve(c, p.proposal_id, t).new is False


@every_stop
def test_the_person_who_asked_takes_it_back(w, level, kw, kind):
    stop(w, level, kw)
    p = ask(w, kind, kw)
    w.roles.held.discard(("s-1", "platform_admin"))  # the stop stays, so this needs neither role nor ticket
    version = w.store.version()
    r = w.admin.withdraw_release(w.fresh("s-1"), p.proposal_id)
    assert (r.action, r.staff_id, r.approved_by, r.reason, r.flag_key, r.tenant_id, r.step_ups, r.at) == (
        "kill.release.withdrawn", "s-1", None, p.reason, kw.get("key"), kw.get("tenant_id"), (p.step_up,), w.clock())
    assert w.store.audit()[-1] == r and w.store.version() == version
    assert refusal(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id, None)) == "FLG-015" and stopped(w, level, kw)
    assert all(v.action.startswith("kill.engage.") for v in w.store.audit_for_tenant("t-a"))


def test_nobody_else_takes_it_back_and_nothing_else_is_taken_back(w):
    p = asked(w)
    enable = w.admin.propose(w.fresh("s-1"), "global", "go ahead", key=MONEY)
    for who, pid in (("s-2", p.proposal_id), ("s-3", p.proposal_id), ("s-1", enable.proposal_id), ("s-1", "nope"),
                     ("s-1", None), ("s-1", 7), ("s-1", [p.proposal_id])):
        records = len(w.store.audit())
        assert refusal(lambda: w.admin.withdraw_release(w.fresh(who), pid)) == "FLG-015"
        d = w.store.denials()[-1]
        assert (d["subject"], d["action"], d["code"]) == (who, "withdraw", "FLG-015")
        assert len(w.store.audit()) == records
    assert set(w.store._proposals) == {p.proposal_id, enable.proposal_id}
    assert refusal(lambda: w.admin.withdraw_release(w.customer(), p.proposal_id)) == "FLG-010"
    assert confirm(w, p).new is False
    assert refusal(lambda: w.admin.withdraw_release(w.fresh("s-1"), p.proposal_id)) == "FLG-015"  # used


def test_taken_back_while_the_second_person_pays_lifts_nothing(w):
    p, c = asked(w), w.fresh("s-2")
    t, mine = w.ticket(c, approve_binding(p)), w.fresh("s-1")
    meanwhile(w, lambda: w.admin.withdraw_release(mine, p.proposal_id))
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-015"
    trace(w, "FLG-015", t)
    assert stopped(w)


def test_a_request_taken_back_during_an_outage_is_gone(w):
    p = asked(w)
    w.store.fail = True
    assert refusal(lambda: w.admin.withdraw_release(w.fresh("s-1"), p.proposal_id)) == "FLG-050"
    assert (w.store.denials()[-1]["action"], w.store.denials()[-1]["code"]) == ("withdraw", "FLG-050")
    w.store.fail = False
    assert refusal(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id, None)) == "FLG-015" and stopped(w)


# --- the stop is set again, or something else moved -----------------------------------------------------
@every_stop
def test_setting_the_stop_again_ends_the_request_and_is_recorded(w, level, kw, kind):
    stop(w, level, kw)
    p = ask(w, kind, kw)
    r = stop(w, level, kw)  # the stop is still on; one person, no role, no ticket
    assert (r.action, r.staff_id, r.old, r.new) == (f"kill.engage.{level}", "s-3", True, True)
    assert refusal(lambda: confirm(w, p)) == "FLG-015" and stopped(w, level, kw)
    assert confirm(w, ask(w, kind, kw)).new is False  # a new request, for the stop as it is now


@pytest.mark.parametrize("moment", ["while the first person pays", "while the second person pays",
                                    "between the last check and the write"])
def test_the_stop_set_again_at_the_last_moment_wins(w, monkeypatch, moment):
    stop(w)
    killer = w.staff("s-3")
    again = lambda: w.admin.engage_kill(killer, "flag", "not over", key=AGENT)  # noqa: E731
    if moment == "while the first person pays":
        meanwhile(w, again)
        assert refusal(lambda: ask(w)) == "FLG-040" and not w.store._proposals
    elif moment == "while the second person pays":
        p, c = ask(w), w.fresh("s-2")
        t = w.ticket(c, approve_binding(p))
        meanwhile(w, again)
        assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-015"
        trace(w, "FLG-015", t)
    else:
        p, real = ask(w), w.store.commit

        def commit(*a, **k):
            monkeypatch.setattr(w.store, "commit", real)
            again()
            return real(*a, **k)
        monkeypatch.setattr(w.store, "commit", commit)
        assert refusal(lambda: confirm(w, p)) == "FLG-040"
    assert stopped(w) and w.store.audit()[-1].reason == "not over"


def test_a_stop_pressed_in_the_moment_of_the_lift_is_on_afterwards(w, monkeypatch):
    p, killer, real = asked(w), w.staff("s-3"), w.store.commit

    def commit(*a, **k):  # the press has read the state; the lift lands before its write
        monkeypatch.setattr(w.store, "commit", real)
        assert confirm(w, p).new is False
        return real(*a, **k)
    monkeypatch.setattr(w.store, "commit", commit)
    r = w.admin.engage_kill(killer, "flag", "not over", key=AGENT)
    assert (r.old, r.new) == (False, True) and stopped(w)


@pytest.mark.parametrize("code, tries", [("FLG-040", 5), ("FLG-050", 1)])
def test_a_stop_that_cannot_be_written_is_refused_and_noted_once(w, monkeypatch, code, tries):
    calls = []

    def down(*a, **k):
        calls.append(a)
        raise FlagError(code)
    monkeypatch.setattr(w.store, "commit", down)
    assert refusal(lambda: stop(w)) == code and len(calls) == tries
    assert [(d["action"], d["code"], d["level"], d["flag_key"], d["subject"]) for d in w.store.denials()] == [
        ("kill.engage", code, "flag", AGENT, "s-3")]


# --- a right that was lost in between ----------------------------------------------------------------
def role_store_down(w):
    held = w.roles.has_role

    def has_role(sid, role):
        if sid == "s-1":
            raise RuntimeError("role store down")
        return held(sid, role)
    w.roles.has_role = has_role


FIRST = [(lambda w: staff_row(w, "s-1", active=False), "proposer_inactive"),
         (lambda w: w.repo.bump_staff_session("s-1", None), "proposer_sessions"),
         (lambda w: w.roles.held.discard(("s-1", "platform_admin")), "proposer_role"),
         (role_store_down, "proposer_role")]


@pytest.mark.parametrize("change, why", FIRST, ids=["account", "sessions", "role", "role store down"])
@pytest.mark.parametrize("when", ["before", "while identity answered"])
def test_the_first_person_must_still_have_the_right(w, change, why, when):
    p, c = asked(w), w.fresh("s-2")
    t = w.ticket(c, approve_binding(p))
    change(w) if when == "before" else meanwhile(w, lambda: change(w))
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-015"
    trace(w, "FLG-015", t, why, paid=when != "before")
    assert stopped(w) and spent(w, c, t, approve_binding(p)) is (when != "before")


@pytest.mark.parametrize("change, code", [
    (lambda w: staff_row(w, "s-2", active=False), "FLG-010"), (lambda w: w.repo.bump_staff_session("s-2", None), "FLG-010"),
    (lambda w: w.roles.held.discard(("s-2", "platform_admin")), "FLG-013")], ids=["account", "sessions", "role"])
@pytest.mark.parametrize("when", ["before", "while identity answered"])
def test_the_second_person_must_still_have_the_right(w, change, code, when):
    p, c = asked(w), w.fresh("s-2")
    t = w.ticket(c, approve_binding(p))
    change(w) if when == "before" else meanwhile(w, lambda: change(w))
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == code and stopped(w)
    assert code != "FLG-013" or spent(w, c, t, approve_binding(p)) is (when != "before")


def test_a_flag_that_became_restricted_while_one_person_pays_stays_stopped(w):
    w.admin.engage_kill(w.staff("s-3"), "flag", "incident", key=K)
    c, b = w.fresh("s-1"), release_binding(K, "all clear", w.store.kill_state().epoch)
    t = w.ticket(c, b)
    meanwhile(w, lambda: FlagAdmin(w.idn, Registry([FlagDef(K, "compliance")]), w.store))  # another process starts
    assert refusal(lambda: w.admin.release_kill(c, "flag", "all clear", key=K, step_up_ticket=t)) == "FLG-014"
    trace(w, "FLG-014", t)
    assert stopped(w, "flag", {"key": K})


# --- a ticket works once, for one request, for one company ------------------------------------------------
def test_a_used_ticket_neither_asks_nor_confirms_again(w):
    stop(w)
    c1, c2 = w.fresh("s-1"), w.fresh("s-2")
    t1 = w.ticket(c1, propose_binding("release_kill_flag", "all clear", w.store.kill_state().epoch, key=AGENT))
    p = w.admin.propose(c1, "release_kill_flag", "all clear", key=AGENT, step_up_ticket=t1)
    assert refusal(lambda: w.admin.propose(c1, "release_kill_flag", "all clear", key=AGENT,
                                           step_up_ticket=t1)) == "FLG-011"
    t2 = w.ticket(c2, approve_binding(p))
    w.admin.approve(c2, p.proposal_id, t2)
    stop(w)
    q = ask(w)
    for t in (t1, t2, None):  # the first person's, the second person's own old one, none
        assert refusal(lambda: w.admin.approve(c2, q.proposal_id, t)) == "FLG-011"
    assert stopped(w) and q.proposal_id in w.store._proposals


def test_a_request_and_a_ticket_for_one_company_lift_nothing_for_another(w):
    a, b = {"tenant_id": "t-a"}, {"tenant_id": "t-b"}
    stop(w, "tenant", a)
    stop(w, "tenant", b)
    c, epoch = w.fresh("s-1"), w.store.kill_state().epoch
    t = w.ticket(c, propose_binding("release_kill_tenant", "all clear", epoch, **b))
    assert refusal(lambda: w.admin.propose(c, "release_kill_tenant", "all clear", step_up_ticket=t, **a)) == "FLG-011"
    p = ask(w, "release_kill_tenant", a)
    c = w.fresh("s-2")
    t = w.ticket(c, approve_binding(p))
    w.store._proposals[p.proposal_id] = dataclasses.replace(p, **b)  # the stored row points at another company
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-011"
    assert stopped(w, "tenant", a) and stopped(w, "tenant", b)
    w.store._proposals[p.proposal_id] = p
    for who in (w.customer("u-1", "t-a"), w.customer("u-b", "t-b")):
        assert refusal(lambda: w.admin.approve(who, p.proposal_id, None)) == "FLG-010"
    confirm(w, p)
    assert not stopped(w, "tenant", a) and stopped(w, "tenant", b)


# --- restart and broken store ---------------------------------------------------------------------------------
def restart(w):
    """A new process over the same store: nothing the old one held in memory is left."""
    admin = type(w.admin)(w.idn, w.registry, w.store, restricted_role="platform_admin", staff_roles=w.roles,
                          step_up=w.mfa.svc.redeem_step_up)
    admin.world = w
    w.admin = admin


def test_after_a_restart_the_same_rules_hold(w):
    p = asked(w)
    restart(w)
    assert refusal(lambda: confirm(w, p, "s-1")) == "FLG-015" and stopped(w)
    linked(w)
    assert refusal(lambda: confirm(w, p)) == "FLG-012" and stopped(w)
    staff_row(w, "s-2", linked_staff_ids=frozenset())
    assert confirm(w, p).approved_by == "s-2" and not stopped(w)
    stop(w)
    q = ask(w)
    stop(w)
    restart(w)
    assert refusal(lambda: confirm(w, q)) == "FLG-015" and stopped(w)


def test_a_store_that_lost_the_requests_leaves_the_stop_on(w):
    p = asked(w)
    w.store._proposals.clear()
    restart(w)
    c, b = w.fresh("s-2"), approve_binding(p)
    t = w.ticket(c, b)
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-015"
    assert stopped(w) and not spent(w, c, t, b)


@pytest.mark.parametrize("step, method", [("ask", "put_proposal"), ("ask", "record_event"), ("confirm", "take_proposal"),
                                          ("confirm", "commit"), ("confirm", "version"), ("confirm", "kill_state")])
@pytest.mark.parametrize("error", [FlagError("FLG-050"), RuntimeError("down")])
def test_a_broken_store_lifts_nothing(w, monkeypatch, step, method, error):
    stop(w)
    p = None if step == "ask" else ask(w)
    c = w.fresh("s-1" if step == "ask" else "s-2")
    b = approve_binding(p) if p else propose_binding("release_kill_flag", "all clear", w.store.kill_state().epoch,
                                                     key=AGENT)
    t = w.ticket(c, b)

    def down(*a, **k):
        raise error
    with monkeypatch.context() as m, pytest.raises((FlagError, RuntimeError)):
        m.setattr(w.store, method, down)
        (w.admin.approve(c, p.proposal_id, t) if p
         else w.admin.propose(c, "release_kill_flag", "all clear", key=AGENT, step_up_ticket=t))
    assert stopped(w) and w.store.denials()[-1]["code"] == "FLG-050"
    assert not [r for r in w.store.audit() if r.action == "kill.release.flag"]
    assert step == "confirm" or not w.store._proposals


def test_a_stop_lands_while_identity_has_not_answered_the_second_person(w):
    p, c, killer = asked(w), w.fresh("s-2"), w.staff("s-3")
    t = w.ticket(c, approve_binding(p))
    stall = w.admin._step_up = Stall(w.admin._step_up)
    acting, out = start(lambda: w.admin.approve(c, p.proposal_id, t))
    assert stall.entered.wait(LONG)
    pressing, pressed = start(lambda: w.admin.engage_kill(killer, "flag", "not over", key=AGENT))
    pressing.join(SOON)
    in_time = "got" in pressed
    stall.go.set()
    acting.join(LONG)
    assert in_time and out["err"].code == "FLG-015" and stopped(w)
