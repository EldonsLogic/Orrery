"""SEC-026 (ADR-0047 F2): every restricted flag act (propose, approve, one-person kill release) spends a single-use
step-up ticket bound to the session, the act, its target and what the person was shown. A fresh MFA sign-in alone pays
for nothing, a refusal writes nothing and never says which part was wrong. Against the real MfaService."""
import dataclasses
import hashlib
import threading

import pytest

from featureflags import FlagError, approve_binding, propose_binding, release_binding
from featureflags.model import Proposal
from featureflags.stepup import APPROVE_ACTION, PROPOSE_ACTION, RELEASE_ACTION, ticket_ref
from identity import IdentityError
from identity.mfa.stepup import ticket_hash

R = "agents.draft_inbox"
MONEY = "pay.run_batching"
K = "ui.new_viewer"
ACTS = ("propose", "approve", "release")


def act(w, name):
    """(claims, binding, call(claims, ticket)) for one restricted act that is ready to run."""
    if name == "propose":
        return (w.fresh("s-1"), propose_binding("percent", "ramp up", w.store.kill_state().epoch, key=R, value=500),
                lambda c, t: w.admin.propose(c, "percent", "ramp up", key=R, value=500, step_up_ticket=t))
    if name == "approve":
        p = w.admin.propose(w.fresh("s-1"), "percent", "ramp up", key=R, value=500)
        return w.fresh("s-2"), approve_binding(p), lambda c, t: w.admin.approve(c, p.proposal_id, t)
    w.admin.engage_kill(w.staff(), "flag", "incident", key=K)
    return (w.fresh("s-1"), release_binding(K, "all clear", w.store.kill_state().epoch),
            lambda c, t: w.admin.release_kill(c, "flag", "all clear", key=K, step_up_ticket=t))


def snap(w):
    s = w.store
    return s._version, len(s._audit), dict(s._flags), s._kill, dict(s._proposals)


def refused(w, fn, why="IDN-065"):
    """FLG-011 with the same words every time, nothing written, the cause only in the denial log."""
    before = snap(w)
    with pytest.raises(FlagError) as e:
        fn()
    assert (e.value.code, str(e.value)) == (
        "FLG-011", "FLG-011: a single-use step-up ticket for exactly this act is required")
    assert snap(w) == before
    d = w.store.denials()[-1]
    assert (d["code"], d["reason"]) == ("FLG-011", why)
    return d


def spent(w, claims, ticket, binding):
    try:
        w.mfa.svc.redeem_step_up(claims, ticket, *binding)
    except IdentityError as e:
        assert e.code == "IDN-065"
        return True
    return False


# --- every act: the ticket is needed, once, from this person ----------------------------
@pytest.mark.parametrize("name", ACTS)
def test_a_bound_ticket_pays_and_is_spent(w, name):
    c, b, call = act(w, name)
    before, t = snap(w), w.ticket(c, b)
    assert call(c, t) is not None and snap(w) != before
    assert spent(w, c, t, b)


@pytest.mark.parametrize("name", ACTS)
def test_an_old_sign_in_with_a_new_ticket_pays(w, name):
    _, b, call = act(w, name)
    c = w.staff("s-2" if name == "approve" else "s-1", auth_time=w.clock() - 3000)  # the ticket is the step-up
    assert call(c, w.ticket(c, b)) is not None


@pytest.mark.parametrize("name", ACTS)
@pytest.mark.parametrize("bad", [None, "", 7, "not-a-ticket", "x" * 5000, "0" * 64])
def test_no_ticket_is_refused_even_after_a_fresh_sign_in(w, name, bad):
    c, _, call = act(w, name)
    refused(w, lambda: call(c, bad))


@pytest.mark.parametrize("name", ACTS)
def test_used_ticket_is_refused(w, name):
    c, b, call = act(w, name)
    t = w.ticket(c, b)
    w.mfa.svc.redeem_step_up(c, t, *b)
    refused(w, lambda: call(c, t))


def test_a_kill_on_an_ordinary_flag_is_released_without_the_role(w):
    w.admin.engage_kill(w.staff(), "flag", "incident", key=K)
    assert w.admin.release_kill(w.fresh("s-3"), "flag", "all clear", key=K).new is False


def test_one_ticket_makes_one_proposal(w):
    c, b, call = act(w, "propose")
    t = w.ticket(c, b)
    call(c, t)
    refused(w, lambda: call(c, t))  # word for word the same call


@pytest.mark.parametrize("name", ACTS)
def test_expired_ticket_is_refused(w, name):
    c, b, call = act(w, name)
    t = w.ticket(c, b)
    w.clock.advance(w.mfa.svc.cfg.step_up_grant_ttl)
    refused(w, lambda: call(c, t))


@pytest.mark.parametrize("name", ACTS)
def test_ticket_of_another_person_or_session_is_refused(w, name):
    c, b, call = act(w, name)
    other = w.fresh("s-1" if c.subject == "s-2" else "s-2")
    refused(w, lambda: call(c, w.ticket(other, b)))
    refused(w, lambda: call(c, w.ticket(w.fresh(c.subject), b)))


@pytest.mark.parametrize("name", ACTS)
def test_ticket_for_another_act_or_target_is_refused(w, name):
    c, b, call = act(w, name)
    for action in {PROPOSE_ACTION, APPROVE_ACTION, RELEASE_ACTION, "support.approve"} - {b[0]}:
        refused(w, lambda: call(c, w.ticket(c, (action, *b[1:]))))
    refused(w, lambda: call(c, w.ticket(c, (b[0], "flag:other", b[2]))))
    assert call(c, w.ticket(c, b)) is not None  # the act itself was fine all along


@pytest.mark.parametrize("name", ACTS)
def test_two_calls_at_once_with_one_ticket_one_wins(w, name):
    c, b, call = act(w, name)
    t, n, won, lost = w.ticket(c, b), 8, [], []
    gate = threading.Barrier(n)

    def run():
        gate.wait()
        try:
            won.append(call(c, t))
        except FlagError as e:
            lost.append(e.code)
    before = snap(w)
    threads = [threading.Thread(target=run, daemon=True) for _ in range(n)]
    [x.start() for x in threads]
    [x.join() for x in threads]
    applied = [r for r in won if r is not None]  # a late release finds nothing engaged: None, nothing written
    assert len(applied) == 1 and len(won) + len(lost) == n and set(lost) <= {"FLG-011", "FLG-015", "FLG-040"}
    after = snap(w)
    assert len(after[4]) - len(before[4]) == {"propose": 1, "approve": -1, "release": 0}[name]
    assert after[1] - before[1] == (0 if name == "propose" else 1)


# --- fail closed --------------------------------------------------------------------------
def _boom(*a):
    raise RuntimeError("identity down")


@pytest.mark.parametrize("name", ACTS)
@pytest.mark.parametrize("redeemer", [None, _boom, lambda *a: True, lambda *a: False, lambda *a: "ok"])
def test_no_redeemer_an_error_or_an_odd_answer_is_refused(w, name, redeemer):
    c, b, call = act(w, name)
    t = w.ticket(c, b)
    w.admin._step_up = redeemer
    refused(w, lambda: call(c, t), "stepup")


@pytest.mark.parametrize("name", ACTS)
def test_a_redeemer_that_passes_a_malformed_ticket_is_refused(w, name):
    c, _, call = act(w, name)
    w.admin._step_up = lambda *a: None
    refused(w, lambda: call(c, "correct horse"), "stepup")


@pytest.mark.parametrize("name", ACTS)
def test_identity_store_down_is_refused(w, name, monkeypatch):
    c, b, call = act(w, name)
    t = w.ticket(c, b)
    monkeypatch.setattr(w.mfa.factors, "take_step_up", _boom)
    refused(w, lambda: call(c, t), "IDN-064")


def test_flag_store_down_writes_nothing(w, monkeypatch):
    def down(*a, **k):
        raise FlagError("FLG-050")
    for name, method in (("propose", "put_proposal"), ("release", "commit"), ("approve", "commit")):
        c, b, call = act(w, name)
        t, before = w.ticket(c, b), snap(w)
        with monkeypatch.context() as m, pytest.raises(FlagError) as e:
            m.setattr(w.store, method, down)
            call(c, t)
        assert e.value.code == "FLG-050" and snap(w)[:4] == before[:4]
        assert spent(w, c, t, b)  # a failed write never hands the ticket back


# --- what each ticket is bound to -----------------------------------------------------------
BASE = dict(kind="user", reason="pilot user", key=R, tenant_id="t-a", user_id="u-1", value=True)


@pytest.mark.parametrize("sent", [
    dict(key=MONEY), dict(tenant_id="t-b"), dict(user_id="u-2"), dict(reason="other words"),
    dict(kind="tenant", user_id=None), dict(kind="global", tenant_id=None, user_id=None),
    dict(kind="percent", tenant_id=None, user_id=None, value=1),
])
def test_propose_ticket_is_bound_to_flag_scope_and_reason(w, sent):
    c = w.fresh("s-1")
    t = w.ticket(c, propose_binding(epoch=w.store.kill_state().epoch, **BASE))
    refused(w, lambda: w.admin.propose(c, step_up_ticket=t, **{**BASE, **sent}))


def test_propose_ticket_is_bound_to_the_new_value(w):
    c, b, _ = act(w, "propose")  # 500 basis points shown
    t = w.ticket(c, b)
    refused(w, lambda: w.admin.propose(c, "percent", "ramp up", key=R, value=5000, step_up_ticket=t))


def test_ticket_to_release_a_kill_cannot_switch_the_flag_on(w):
    w.admin.engage_kill(w.staff(), "flag", "incident", key=MONEY)
    c, epoch = w.fresh("s-1"), w.store.kill_state().epoch
    t = w.ticket(c, propose_binding("release_kill_flag", "all clear", epoch, key=MONEY))
    refused(w, lambda: w.admin.propose(c, "global", "all clear", key=MONEY, step_up_ticket=t))  # only the kind differs


@pytest.mark.parametrize("name", ["propose", "release"])
def test_ticket_is_bound_to_the_kill_epoch_shown(w, name):
    c, b, call = act(w, name)
    t = w.ticket(c, b)
    w.admin.engage_kill(w.staff("s-3"), "tenant", "another incident", tenant_id="t-b")
    refused(w, lambda: call(c, t))


def test_release_ticket_from_one_incident_cannot_end_the_next(w):
    c, b, call = act(w, "release")
    t = w.ticket(c, b)
    w.admin.release_kill(w.fresh("s-2"), "flag", "first one over", key=K)
    w.admin.engage_kill(w.staff("s-3"), "flag", "second incident", key=K)
    refused(w, lambda: call(c, t))
    assert K in w.store.kill_state().flags


@pytest.mark.parametrize("other", [dict(key="ui.user_beta"), dict(reason="other words")])
def test_release_ticket_is_bound_to_flag_and_reason(w, other):
    c, b, _ = act(w, "release")
    w.admin.engage_kill(w.staff(), "flag", "incident", key="ui.user_beta")
    shown = dict(key=K, reason="all clear")
    t = w.ticket(c, release_binding(epoch=w.store.kill_state().epoch, **shown))
    sent = {**shown, **other}
    refused(w, lambda: w.admin.release_kill(c, "flag", sent["reason"], key=sent["key"], step_up_ticket=t))


def test_approve_ticket_is_bound_to_one_proposal(w):
    p = w.admin.propose(w.fresh("s-1"), "percent", "ramp up", key=R, value=500)
    q = dataclasses.replace(p, proposal_id="same-content")  # same person, same second: only the id differs
    w.store._proposals[q.proposal_id] = q
    c = w.fresh("s-2")
    refused(w, lambda: w.admin.approve(c, q.proposal_id, w.ticket(c, approve_binding(p))))
    # both proposals outlive the refusal, and a right ticket still applies one
    assert w.admin.approve(c, q.proposal_id, w.ticket(c, approve_binding(q))).new == 500


PERCENT, PILOT = dict(kind="percent", key=R, value=500), dict(kind="user", key=R, tenant_id="t-a", user_id="u-1")


@pytest.mark.parametrize("shown, change", [  # each changed row is a valid proposal: only the ticket can refuse it
    (dict(kind="global", key=MONEY), dict(kind="release_kill_flag")), (PERCENT, dict(flag_key=MONEY)),
    (PILOT, dict(tenant_id="t-b")), (PILOT, dict(user_id="u-2")), (PERCENT, dict(value=9999)),
    (PERCENT, dict(reason="other words")), (PERCENT, dict(proposer="s-3")), (PERCENT, dict(expires_at=2_000_000_000)),
])
def test_approve_ticket_is_bound_to_what_the_approver_was_shown(w, shown, change):
    w.roles.held.add(("s-3", "platform_admin"))  # the other proposer is a valid one too
    p = w.admin.propose(w.fresh("s-1"), reason="ramp up", **shown)
    c = w.fresh("s-2")
    t = w.ticket(c, approve_binding(p))
    row = dataclasses.replace(p, **change)  # the stored row was changed
    w.store._proposals[p.proposal_id] = dataclasses.replace(row, bound=w.admin._state_of(row.kind, row.flag_key))
    refused(w, lambda: w.admin.approve(c, p.proposal_id, t))


def test_approve_needs_the_store_to_ask_for_payment_for_this_proposal(w):
    real = w.store.take_proposal
    fakes = (lambda pid, now, pay=None, **kw: real(pid, now, **kw),  # never asks
             lambda pid, now, pay=None, **kw: dataclasses.replace(real(pid, now, pay=pay, **kw), value=9999))
    for i, fake in enumerate(fakes):
        p = w.admin.propose(w.fresh("s-1"), "percent", "ramp up", key=R, value=500)
        w.store.take_proposal, before = fake, snap(w)
        with pytest.raises(FlagError) as e:
            w.admin.approve(w.fresh("s-2"), p.proposal_id)
        assert e.value.code == ("FLG-011", "FLG-012")[i]  # the swapped one was never asked about either
        assert snap(w)[:4] == before[:4]
        w.store.take_proposal = real


def test_a_swapped_proposal_that_was_asked_about_but_not_paid_for_is_refused(w):
    p = w.admin.propose(w.fresh("s-1"), "percent", "ramp up", key=R, value=500)
    evil, real = dataclasses.replace(p, value=9999), w.store.take_proposal

    def fake(pid, now, not_by=None, same_human=None, pay=None):
        same_human(evil)
        real(pid, now, not_by=not_by, same_human=same_human, pay=pay)
        return evil
    w.store.take_proposal, before = fake, snap(w)
    with pytest.raises(FlagError) as e:
        w.admin.approve(w.fresh("s-2"), p.proposal_id)
    assert (e.value.code, e.value.reason) == ("FLG-011", "not_paid") and snap(w)[:4] == before[:4]


def test_kill_engaged_while_the_ticket_is_spent_refuses_the_proposal(w):
    c, b, call = act(w, "propose")
    t, redeem = w.ticket(c, b), w.admin._step_up

    def racing(*a):
        redeem(*a)
        w.admin.engage_kill(w.staff("s-3"), "flag", "incident", key=R)
    w.admin._step_up = racing
    with pytest.raises(FlagError) as e:
        call(c, t)
    assert e.value.code == "FLG-040" and not w.store._proposals


# --- order: the ticket is the last thing asked for --------------------------------------------
def test_other_refusals_leave_the_ticket_unspent(w):
    b = propose_binding("global", "go ahead", 0, key=R)
    c = w.fresh("s-3")  # no role
    t = w.ticket(c, b)
    with pytest.raises(FlagError) as e:
        w.admin.propose(c, "global", "go ahead", key=R, step_up_ticket=t)
    assert e.value.code == w.store.denials()[-1]["code"] == "FLG-013" and not spent(w, c, t, b)
    p = w.admin.propose(w.fresh("s-1"), "global", "go ahead", key=R)
    own = w.fresh("s-1")
    t = w.ticket(own, approve_binding(p))
    with pytest.raises(FlagError) as e:
        w.admin.approve(own, p.proposal_id, t)
    assert e.value.code == "FLG-015" and not spent(w, own, t, approve_binding(p))
    b = release_binding(K, "all clear", 0)
    t = w.ticket(own, b)
    assert w.admin.release_kill(own, "flag", "all clear", key=K, step_up_ticket=t) is None  # nothing engaged
    assert not spent(w, own, t, b)


def test_a_same_person_approver_is_refused_before_the_ticket(w):
    p = w.admin.propose(w.fresh("s-1"), "global", "go ahead", key=R)
    w.idn.same_human_as_any = lambda *a: True
    c = w.fresh("s-2")
    t = w.ticket(c, approve_binding(p))
    with pytest.raises(FlagError) as e:
        w.admin.approve(c, p.proposal_id, t)
    assert e.value.code == "FLG-012" and not spent(w, c, t, approve_binding(p))


def test_acts_that_need_no_ticket_never_ask_for_one(w):
    w.enable(R)
    w.admin._step_up = _boom
    s = w.staff("s-3")
    assert w.admin.set_global(s, K, True, "roll out").new is True
    assert w.admin.set_percent(s, K, 100, "roll out").new == 100
    assert w.admin.set_global(s, R, False, "roll back").new is False
    for level, kw in (("flag", {"key": R}), ("tenant", {"tenant_id": "t-a"}), ("platform", {})):
        assert w.admin.engage_kill(s, level, "incident", **kw).new is True
    assert all(r.step_ups == () for r in w.store.audit()[1:])
    assert w.ev.is_enabled(w.ctx(), K) is False  # reads as before: the platform kill wins


# --- the record ---------------------------------------------------------------------------------
def test_sealed_records_name_the_tickets_spent_and_hold_no_secret(w):
    w.admin.engage_kill(w.staff("s-3"), "tenant", "incident", tenant_id="t-a")
    epoch = w.store.kill_state().epoch
    c1, c2 = w.fresh("s-1"), w.fresh("s-2")
    t1 = w.ticket(c1, propose_binding("release_kill_tenant", "reviewed", epoch, tenant_id="t-a"))
    p = w.admin.propose(c1, "release_kill_tenant", "reviewed", tenant_id="t-a", step_up_ticket=t1)
    t2 = w.ticket(c2, approve_binding(p))
    w.admin.approve(c2, p.proposal_id, t2)
    c, b, call = act(w, "release")
    t3 = w.ticket(c, b)
    call(c, t3)
    got = [(r.action, r.staff_id, r.approved_by, r.step_ups) for r in w.store.audit()]
    assert got == [("kill.engage.tenant", "s-3", None, ()),
                   ("kill.release.proposed", "s-1", None, (ticket_ref(t1),)),
                   ("kill.release.tenant", "s-1", "s-2", (ticket_ref(t1), ticket_ref(t2))),
                   ("kill.engage.flag", "s-1", None, ()),
                   ("kill.release.flag", "s-1", None, (ticket_ref(t3),))]
    d = refused(w, lambda: w.admin.propose(c1, "global", "go ahead", key=R, step_up_ticket=t1))
    assert (d["subject"], d["action"], d["step_up"]) == ("s-1", "propose", ticket_ref(t1))
    everything = repr(w.store.audit()) + repr(w.store.denials()) + repr(w.repo.__dict__) + repr(w.idn.audit.events())
    for t in (t1, t2, t3):
        assert len(ticket_ref(t)) == 16 and t not in everything and ticket_hash(t) not in everything
    assert not any(hasattr(v, "step_ups") for v in w.store.audit_for_tenant("t-a"))
    w.store._audit[2] = dataclasses.replace(w.store._audit[2], step_ups=(ticket_ref(t1),))  # sealed too
    assert not w.store.verify_chain()


def test_an_approval_refusal_names_the_ticket_and_the_person(w):
    c, b, call = act(w, "approve")
    t = w.ticket(c, (b[0], b[1], "0" * 64))
    d = refused(w, lambda: call(c, t))
    assert (d["subject"], d["action"], d["step_up"]) == ("s-2", "approve", ticket_ref(t))


def test_a_secret_in_the_ticket_field_reaches_no_log(w):
    c, _, call = act(w, "propose")
    d = refused(w, lambda: call(c, "correct horse"))
    assert d["step_up"] is None and "correct horse" not in repr(w.store.denials())


def test_digest_encoding_fixed_examples():
    """The encoding a client must reproduce, spelled out independently of `stepup._binding`."""
    def sha(text):
        return hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert propose_binding("user", "تجربة", 3, key=R, tenant_id="t-a", user_id="u-1") == (
        "flags.propose", f"flag:{R}",
        sha('["flags.propose/v1","user","agents.draft_inbox","t-a","u-1",true,"تجربة",3]'))
    assert propose_binding("release_kill_tenant", "all clear", 3, tenant_id="t-a")[1] == "tenant:t-a"
    assert propose_binding("release_platform_kill", "all clear", 3) == (
        "flags.propose", "platform", sha('["flags.propose/v1","release_platform_kill",null,null,null,true,"all clear",3]'))
    p = Proposal("p-1", "percent", R, None, None, 500, "ramp up", "s-1", 1_900_000_900)
    assert approve_binding(p) == ("flags.approve", "p-1", sha(
        '["flags.approve/v1","p-1","percent","agents.draft_inbox",null,null,500,"ramp up","s-1",1900000900]'))
    assert release_binding(R, "all clear", 3) == (
        "flags.kill.release", f"flag:{R}", sha('["flags.kill.release/v1","agents.draft_inbox","all clear",3]'))
    assert propose_binding("percent", "ramp up", 3, key=R, value=1) != propose_binding("percent", "ramp up", 3, key=R)


def test_the_sign_in_window_is_gone(w):
    assert not hasattr(w.store, "consume_step_up")
    w.idn.require_step_up = _boom  # nothing in the module asks it any more
    w.enable(R)
    assert w.ev.is_enabled(w.ctx(), R)
