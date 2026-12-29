"""SEC-026, security review of #935: a proposal holds only the ids its kind uses, a kill never waits for identity, what
changed while identity answered applies nothing, a spent ticket always leaves a trace, and a disabled proposer no longer
counts. Races are driven with events; the timeouts are reached only when a rule is broken."""
import dataclasses
import threading

import pytest

from featureflags import FlagError, approve_binding, propose_binding
from featureflags.stepup import ticket_ref
from featureflags.store import MAX_PER_PROPOSER
from identity.mfa.stepup import ticket_hash
from test_flags_sec026_stepup import ACTS, K, MONEY, R, act, snap, spent

SOON, LONG = 5, 30  # seconds a broken rule may cost


def refusal(fn):
    with pytest.raises(FlagError) as e:
        fn()
    return e.value.code


def trace(w, code, ticket, reason=None, paid=True):
    """The newest denial names the ticket by its short reference and says whether it paid."""
    d = w.store.denials()[-1]
    assert (d["code"], d["reason"], d["step_up"], d["step_up_paid"]) == (code, reason, ticket_ref(ticket), paid)
    assert ticket not in repr(w.store.denials()) and ticket_hash(ticket) not in repr(w.store.denials())
    return d


def start(fn):
    out = {}

    def run():
        try:
            out["got"] = fn()
        except Exception as e:
            out["err"] = e
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, out


class Stall:
    """A slow identity call: the work is done, the answer comes only after `go`."""
    def __init__(self, real):
        self.real, self.entered, self.go = real, threading.Event(), threading.Event()

    def __call__(self, *a):
        answer = self.real(*a)
        self.entered.set()
        assert self.go.wait(LONG)
        return answer


# --- a proposal holds only the ids its kind uses -------------------------------------------
ODD = [("global", dict(tenant_id="t-a")), ("global", dict(user_id="u-1")),
       ("percent", dict(tenant_id="t-a", value=500)), ("percent", dict(user_id="u-1", value=500)),
       ("tenant", dict(tenant_id="t-a", user_id="u-1"))]


@pytest.mark.parametrize("kind, kw", ODD)
def test_an_id_the_kind_does_not_use_is_refused_before_the_ticket(w, kind, kw):
    c, b = w.fresh("s-1"), propose_binding(kind, "go ahead", 0, key=R, **kw)
    t, before = w.ticket(c, b), snap(w)
    assert refusal(lambda: w.admin.propose(c, kind, "go ahead", key=R, step_up_ticket=t, **kw)) == "FLG-003"
    assert snap(w) == before and not spent(w, c, t, b)


@pytest.mark.parametrize("kind, kw", ODD)
def test_a_stored_proposal_of_that_shape_never_applies_and_costs_no_ticket(w, kind, kw):
    p = w.admin.propose(w.fresh("s-1"), "percent", "ramp up", key=R, value=500)
    old = dataclasses.replace(p, **{"kind": kind, "value": True, **kw})
    w.store._proposals[p.proposal_id] = old
    c, b = w.fresh("s-2"), approve_binding(old)
    t, before = w.ticket(c, b), snap(w)
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-003"
    trace(w, "FLG-003", t, paid=False)
    assert snap(w) == before and not spent(w, c, t, b)


# --- a kill never waits for identity ----------------------------------------------------------
@pytest.mark.parametrize("name, slow", [("propose", "ticket"), ("release", "ticket"), ("approve", "ticket"),
                                        ("approve", "same person")])
def test_a_kill_lands_while_identity_has_not_answered(w, name, slow):
    c, b, call = act(w, name)
    t, killer = w.ticket(c, b), w.staff("s-3")
    if slow == "ticket":
        stall = w.admin._step_up = Stall(w.admin._step_up)
    else:
        stall = w.idn.same_human_as_any = Stall(w.idn.same_human_as_any)
    acting, out = start(lambda: call(c, t))
    assert stall.entered.wait(LONG)
    killing, killed = start(lambda: w.admin.engage_kill(killer, "platform", "incident"))
    killing.join(SOON)
    in_time = "got" in killed  # identity has still not answered
    stall.go.set()
    acting.join(LONG)
    killing.join(LONG)
    assert in_time and killed["got"].action == "kill.engage.platform"
    # the act was agreed to before the kill: it changes nothing. A ticket already paid is gone; when the
    # kill lands before the payment, the void request costs no code
    paid = slow == "ticket"
    assert w.store.get_flag(R).percent_bp == 0 and w.store.kill_state().platform
    want = "FLG-015" if name == "approve" else "FLG-040"
    assert out["err"].code == want
    trace(w, want, t, *(() if paid else ("void",)), paid=paid)
    assert (not w.store._proposals) is paid
    assert spent(w, c, t, b) is paid and (name != "release" or K in w.store.kill_state().flags)


# --- what changed while identity answered ------------------------------------------------------
@pytest.mark.parametrize("change", ["withdrawn", "rewritten", "expired"])
def test_a_proposal_that_changed_while_identity_answered_applies_nothing(w, change):
    _, b, call = act(w, "approve")
    w.clock.advance(400)
    c = w.fresh("s-2")  # a sign-in that outlives the proposal
    t, redeem, pid = w.ticket(c, b), w.admin._step_up, b[1]
    alter = {"withdrawn": lambda: w.store.discard_proposal(pid),
             "rewritten": lambda: w.store._proposals.update({pid: dataclasses.replace(w.store._proposals[pid], value=9999)}),
             "expired": lambda: w.clock.advance(501)}[change]

    def meanwhile(*a):
        redeem(*a)
        start(alter)[0].join(SOON)  # a thread, so that a store that holds its lock here fails and does not hang
    w.admin._step_up = meanwhile
    before, now = snap(w), w.clock()
    assert refusal(lambda: call(c, t)) == "FLG-015"
    trace(w, "FLG-015", t)
    w.clock.t = now  # back to where the ticket itself would still be good
    assert snap(w)[:4] == before[:4] and spent(w, c, t, b)


def meanwhile(w, change):
    """Identity takes the payment, then `change` happens, then its answer arrives."""
    redeem = w.admin._step_up

    def slow(*a):
        redeem(*a)
        change()
    w.admin._step_up = slow


def staff_row(w, sid, **kw):
    w.repo._store_staff(dataclasses.replace(w.repo.get_staff(sid), **kw))


LOST = {"role": (lambda w, sid: w.roles.held.discard((sid, "platform_admin")), "FLG-013", None),
        "account": (lambda w, sid: staff_row(w, sid, active=False), "FLG-010", None),
        "sessions": (lambda w, sid: w.repo.bump_staff_session(sid, None), "FLG-010", None),
        "token": (lambda w, sid: w.clock.advance(600), "FLG-010", "IDN-004")}


@pytest.mark.parametrize("lost, name", [(lost, name) for lost in LOST for name in ACTS
                                        if (lost, name) != ("role", "release")])  # a standard flag needs no role
def test_a_person_who_lost_the_right_while_identity_answered_changes_nothing(w, name, lost):
    c, b, call = act(w, name)
    t, (change, code, reason) = w.ticket(c, b), LOST[lost]
    before, n, now, row = snap(w), len(w.store.denials()), w.clock(), w.repo.get_staff(c.subject)
    meanwhile(w, lambda: change(w, c.subject))
    assert refusal(lambda: call(c, t)) == code
    trace(w, code, t, reason)
    assert len(w.store.denials()) == n + 1 and snap(w)[:4] == before[:4]
    assert name == "approve" or snap(w)[4] == before[4]
    w.clock.t = now
    w.repo._store_staff(row)
    assert spent(w, c, t, b)  # also with the right given back


@pytest.mark.parametrize("change, code, why", [
    (lambda w: staff_row(w, "s-1", active=False), "FLG-015", "proposer_inactive"),
    (lambda w: staff_row(w, "s-1", active="yes"), "FLG-015", "proposer_inactive"),
    (lambda w: w.repo._staff.pop("s-1"), "FLG-012", "link_lookup")])
def test_a_proposer_disabled_while_identity_answered_applies_nothing(w, change, code, why):
    c, b, call = act(w, "approve")
    t, before, n = w.ticket(c, b), snap(w), len(w.store.denials())
    meanwhile(w, lambda: change(w))
    assert refusal(lambda: call(c, t)) == code
    trace(w, code, t, why)
    assert len(w.store.denials()) == n + 1 and snap(w)[:4] == before[:4] and spent(w, c, t, b)


def test_a_proposal_that_expires_while_the_people_are_asked_again_applies_nothing(w):
    p, asked = w.admin.propose(w.fresh("s-1"), "percent", "ramp up", key=R, value=500), []
    w.clock.advance(600)
    c = w.fresh("s-2")  # signed in later, so this session outlives the proposal
    t, before, has_role = w.ticket(c, approve_binding(p)), snap(w), w.roles.has_role

    def call(c, t):
        return w.admin.approve(c, p.proposal_id, t)

    def late(sid, role):
        asked.append(sid)
        if asked.count("s-2") == 2:  # the last look at both people
            w.clock.advance(p.expires_at - w.clock())
        return has_role(sid, role)
    meanwhile(w, lambda: setattr(w.roles, "has_role", late))
    assert refusal(lambda: call(c, t)) == "FLG-015"
    trace(w, "FLG-015", t)
    assert snap(w)[:4] == before[:4]


@pytest.mark.parametrize("kind, kw, move", [
    ("percent", dict(key=R, value=500), lambda w: w.admin.set_tenant(w.staff("s-3"), R, "t-a", False, "roll back")),
    ("release_kill_tenant", dict(tenant_id="t-a"), lambda w: w.admin.engage_kill(w.staff("s-3"), "flag", "incident", key=R))])
def test_a_proposal_whose_state_moved_while_identity_answered_is_refused(w, kind, kw, move):
    w.enable(R, tenant_id="t-a")
    w.admin.engage_kill(w.staff("s-3"), "tenant", "incident", tenant_id="t-a")
    c, b = w.fresh("s-1"), propose_binding(kind, "go ahead", w.store.kill_state().epoch, **kw)
    t, records = w.ticket(c, b), len(w.store.audit())
    meanwhile(w, lambda: move(w))
    assert refusal(lambda: w.admin.propose(c, kind, "go ahead", step_up_ticket=t, **kw)) == "FLG-040"
    trace(w, "FLG-040", t)
    assert not w.store._proposals and len(w.store.audit()) == records + 1 and spent(w, c, t, b)  # only the move itself


def test_two_approvers_paying_at_once_apply_it_once(w):
    p = w.admin.propose(w.fresh("s-1"), "percent", "ramp up", key=R, value=500)
    w.roles.held.add(("s-3", "platform_admin"))
    calls = [(c, w.ticket(c, approve_binding(p))) for c in (w.fresh("s-2"), w.fresh("s-3"))]
    redeem, both_paid = w.admin._step_up, threading.Barrier(2)

    def together(*a):
        redeem(*a)
        both_paid.wait(SOON)
    w.admin._step_up = together
    before = snap(w)
    runs = [start(lambda c=c, t=t: w.admin.approve(c, p.proposal_id, t)) for c, t in calls]
    [t.join(LONG) for t, _ in runs]
    won = [i for i, (_, out) in enumerate(runs) if "got" in out]
    assert len(won) == 1 and runs[won[0]][1]["got"].new == 500
    lost = 1 - won[0]
    assert runs[lost][1]["err"].code == "FLG-015"
    trace(w, "FLG-015", calls[lost][1])
    assert snap(w)[:2] == (before[0] + 1, before[1] + 1) and not w.store._proposals


# --- a spent ticket always leaves a trace ----------------------------------------------------------
@pytest.mark.parametrize("name, method", [("propose", "put_proposal"), ("approve", "commit"), ("release", "commit")])
@pytest.mark.parametrize("error, code, reason", [
    (FlagError("FLG-050"), "FLG-050", None), (FlagError("FLG-040"), "FLG-040", None),
    (RuntimeError("down"), "FLG-050", "RuntimeError"), (KeyboardInterrupt(), "FLG-050", "KeyboardInterrupt")])
def test_a_write_that_fails_after_the_spend_is_noted_once(w, monkeypatch, name, method, error, code, reason):
    c, b, call = act(w, name)
    t, n = w.ticket(c, b), len(w.store.denials())

    def down(*a, **k):
        raise error
    monkeypatch.setattr(w.store, method, down)
    with pytest.raises(type(error)) as e:
        call(c, t)
    assert e.value is error and len(w.store.denials()) == n + 1  # goes out unchanged, noted once
    d = trace(w, code, t, reason)
    assert (d["subject"], d["action"]) == (c.subject, "kill.release" if name == "release" else name)


@pytest.mark.parametrize("name", ACTS)
def test_a_clock_that_breaks_after_the_payment_is_noted_with_the_ticket(w, name):
    c, b, call = act(w, name)
    t, redeem = w.ticket(c, b), w.admin._step_up

    def then_broken(*a):
        redeem(*a)
        w.idn.now = lambda: 0
    w.admin._step_up = then_broken
    before = snap(w)
    assert refusal(lambda: call(c, t)) == "FLG-030"
    assert snap(w)[:4] == before[:4] and trace(w, "FLG-030", t)["at"] is None


def test_a_full_quota_is_noted_with_the_ticket(w):
    for _ in range(MAX_PER_PROPOSER):
        w.admin.propose(w.fresh("s-1"), "percent", "ramp up", key=R, value=500)
    c, b, call = act(w, "propose")
    t = w.ticket(c, b)
    assert refusal(lambda: call(c, t)) == "FLG-003"
    trace(w, "FLG-003", t, "quota", paid=False)


@pytest.mark.parametrize("error", [RuntimeError("anchor down"), KeyboardInterrupt()])
def test_a_release_proposal_whose_record_fails_is_noted_with_the_ticket(w, monkeypatch, error):
    w.admin.engage_kill(w.staff("s-3"), "tenant", "incident", tenant_id="t-a")
    c = w.fresh("s-1")
    t = w.ticket(c, propose_binding("release_kill_tenant", "reviewed", w.store.kill_state().epoch, tenant_id="t-a"))
    n = len(w.store.denials())

    def down(*a, **k):
        raise error
    monkeypatch.setattr(w.store, "record_event", down)
    with pytest.raises((FlagError, KeyboardInterrupt)) as e:
        w.admin.propose(c, "release_kill_tenant", "reviewed", tenant_id="t-a", step_up_ticket=t)
    assert isinstance(e.value, KeyboardInterrupt) or e.value.code == "FLG-050"
    assert len(w.store.denials()) == n + 1 and not w.store._proposals
    trace(w, "FLG-050", t, type(error).__name__)


def test_an_outage_after_the_payment_is_noted_and_leaves_the_proposal_open(w):
    c, b, call = act(w, "approve")
    t, redeem = w.ticket(c, b), w.admin._step_up

    def then_down(*a):
        redeem(*a)
        w.store.fail = True
    w.admin._step_up = then_down
    before = snap(w)
    assert refusal(lambda: call(c, t)) == "FLG-050"
    trace(w, "FLG-050", t)
    w.admin._step_up, w.store.fail = redeem, False
    assert snap(w) == before
    assert call(c, w.ticket(c, b)).new == 500  # a new ticket still applies it


def test_an_approval_that_changes_nothing_is_noted_with_the_ticket(w):
    p = w.admin.propose(w.fresh("s-1"), "global", "go ahead", key=R)
    w.enable(R)  # the same change, through another proposal
    p = dataclasses.replace(p, bound=w.admin._state_of("global", R))
    w.store._proposals[p.proposal_id] = p
    c, before = w.fresh("s-2"), w.store.version()
    t = w.ticket(c, approve_binding(p))
    assert w.admin.approve(c, p.proposal_id, t) is None and w.store.version() == before
    trace(w, "FLG-015", t, "nothing_to_change")


def test_a_refusal_before_the_payment_says_the_ticket_did_not_pay(w):
    c, b, call = act(w, "approve")
    w.idn.same_human_as_any = lambda *a: True
    t = w.ticket(c, b)
    assert refusal(lambda: call(c, t)) == "FLG-012"
    trace(w, "FLG-012", t, "same_person", paid=False)
    assert not spent(w, c, t, b)


# --- a disabled proposer no longer counts ------------------------------------------------------------
@pytest.mark.parametrize("kind, kw", [("global", dict(key=R)), ("release_kill_flag", dict(key=MONEY)),
                                      ("release_platform_kill", {})])
@pytest.mark.parametrize("active", [False, None, "yes"])
def test_the_proposal_of_a_disabled_person_is_refused_before_the_ticket(w, kind, kw, active):
    w.admin.engage_kill(w.staff("s-3"), "flag", "incident", key=MONEY)
    w.admin.engage_kill(w.staff("s-3"), "platform", "incident")
    p = w.admin.propose(w.fresh("s-1"), kind, "reviewed", **kw)
    proposer = w.repo.get_staff("s-1")
    w.repo._store_staff(dataclasses.replace(proposer, active=active))
    c, b = w.fresh("s-2"), approve_binding(p)
    t, before = w.ticket(c, b), snap(w)
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-015"
    trace(w, "FLG-015", t, "proposer_inactive", paid=False)
    assert snap(w) == before
    w.repo._store_staff(proposer)
    assert w.admin.approve(c, p.proposal_id, t) is not None  # nothing else was wrong, and the ticket was still good
