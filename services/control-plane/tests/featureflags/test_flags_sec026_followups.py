"""SEC-026, the Lows of both reads of #935: a right lost during the very last answer of identity, a refused stop is always
noted, a flag without its pin, presses that meet, what costs a person no code, and what a denial names."""
import pytest

from featureflags import FlagError, approve_binding, propose_binding, release_binding
from featureflags import admin as admin_module
from featureflags.admin import ENGAGE_PAUSE, ENGAGE_TRIES
from featureflags.store import MAX_RELEASE_PER_PROPOSER
from test_flags_sec026_review import meanwhile, refusal, staff_row, trace
from test_flags_sec026_stepup import K, spent
from test_flags_sec026_two_people import AGENT, MONEY, TAX, ask, asked, confirm, stop, stopped


# --- a right lost while identity gives its last answer -----------------------------------------------
def during_the_last_question(w, change):
    """The same-person question is asked before the payment and after it; `change` happens during the second one."""
    real, asked_before = w.idn.same_human_as_any, []

    def slow(*a):
        answer = real(*a)
        if asked_before:
            change()
        asked_before.append(a)
        return answer
    w.idn.same_human_as_any = slow
    return asked_before


@pytest.mark.parametrize("who, code", [("s-1", "FLG-015"), ("s-2", None)], ids=["who asked", "who confirms"])
@pytest.mark.parametrize("lost, second", [("role", "FLG-013"), ("sessions", "FLG-010"), ("account", "FLG-010")])
def test_a_right_lost_during_the_last_answer_lifts_nothing(w, who, code, lost, second):
    p, c = asked(w), w.fresh("s-2")
    t = w.ticket(c, approve_binding(p))
    calls = during_the_last_question(w, lambda: {
        "role": lambda: w.roles.held.discard((who, "platform_admin")),
        "sessions": lambda: w.repo.bump_staff_session(who, None),
        "account": lambda: staff_row(w, who, active=False)}[lost]())
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == (code or second)
    assert len(calls) == 2 and stopped(w) and w.store.denials()[-1]["step_up_paid"] is True


def test_a_request_taken_back_after_the_confirmation_took_it_says_so_and_a_new_stop_still_wins(w):
    p, c, author = asked(w), w.fresh("s-2"), w.staff("s-1")
    t, late = w.ticket(c, approve_binding(p)), []
    during_the_last_question(w, lambda: late.append(refusal(lambda: w.admin.withdraw_release(author, p.proposal_id))))
    assert w.admin.approve(c, p.proposal_id, t).new is False and late == ["FLG-015"]
    assert stop(w).new is True and stopped(w)


# --- a refused stop is always noted -------------------------------------------------------------------
@pytest.mark.parametrize("level, kw, reason, named", [
    ("flag", {"key": AGENT}, "no", ("flag", AGENT, None)),
    ("flag", {"key": AGENT}, "x" * 201, ("flag", AGENT, None)),
    ("tenant", {"tenant_id": "t-a"}, "line\nbreak", ("tenant", None, "t-a")),
    ("flag", {"key": "ui.unknown"}, "incident", ("flag", "ui.unknown", None)),
    ("flag", {"key": "Not A Key"}, "incident", ("flag", None, None)),
    ("tenant", {"tenant_id": "a secret\n"}, "incident", ("tenant", None, None)),
    ("everything", {}, "incident", (None, None, None))])
def test_a_stop_refused_for_bad_input_is_noted(w, level, kw, reason, named):
    assert refusal(lambda: w.admin.engage_kill(w.staff("s-3"), level, reason, **kw)) == "FLG-003"
    d, = w.store.denials()
    assert (d["action"], d["code"], d["subject"]) == ("kill.engage", "FLG-003", "s-3")
    assert (d["level"], d["flag_key"], d["tenant_id"]) == named and reason not in repr(d)


def test_a_stop_the_store_breaks_on_is_noted_and_the_error_goes_out(w, monkeypatch):
    def down(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(w.store, "commit", down)
    with pytest.raises(RuntimeError):
        stop(w)
    assert [(d["code"], d["flag_key"]) for d in w.store.denials()] == [("FLG-050", AGENT)]


def test_a_stranger_learns_nothing_about_flags_from_a_stop(w):
    for key in (AGENT, "ui.unknown"):
        assert refusal(lambda: w.admin.engage_kill(w.customer(), "flag", "incident", key=key)) == "FLG-010"


# --- presses that meet -----------------------------------------------------------------------------------
def test_a_stop_that_met_another_write_waits_a_moment_before_it_reads_again(w, monkeypatch):
    waits, real = [], w.store.commit

    def busy(*a, **k):  # other people keep writing until this press has waited three times
        if len(waits) < 3:
            raise FlagError("FLG-040")
        return real(*a, **k)
    monkeypatch.setattr(w.store, "commit", busy)
    monkeypatch.setattr(admin_module.time, "sleep", waits.append)
    monkeypatch.setattr(admin_module.random, "uniform", lambda low, high: high)
    assert stop(w).new is True and stopped(w) and not w.store.denials()
    assert waits == [ENGAGE_PAUSE, 2 * ENGAGE_PAUSE, 4 * ENGAGE_PAUSE]
    assert sum(ENGAGE_PAUSE * 2 ** n for n in range(ENGAGE_TRIES - 1)) < 0.2  # a stop is never held up for long


def test_a_stop_refused_for_another_reason_does_not_wait(w, monkeypatch):
    waits = []
    monkeypatch.setattr(admin_module.time, "sleep", waits.append)
    w.store.fail = True
    assert refusal(lambda: stop(w)) == "FLG-050" and not waits


# --- a flag without its pin ---------------------------------------------------------------------------------
@pytest.mark.parametrize("key", [AGENT, MONEY, TAX])
def test_the_definition_alone_keeps_a_flag_restricted(w, key):
    """The pin is a second lock: with it gone the flag's own category still asks for two people."""
    w.store._pins.pop(key)
    stop(w, "flag", {"key": key})
    assert refusal(lambda: w.admin.release_kill(w.fresh("s-1"), "flag", "all clear", key=key)) == "FLG-014"
    assert refusal(lambda: w.admin.set_global(w.fresh("s-1"), key, True, "go ahead")) == "FLG-014"
    assert confirm(w, ask(w, "release_kill_flag", {"key": key})).approved_by == "s-2"


# --- what costs nobody a code -----------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["another stop", "the flag's rules"])
def test_a_request_that_can_never_apply_costs_no_code(w, name):
    if name == "another stop":
        p = asked(w)
        w.admin.engage_kill(w.staff("s-3"), "tenant", "incident", tenant_id="t-b")
    else:
        p = w.admin.propose(w.fresh("s-1"), "global", "go ahead", key=AGENT)
        w.enable(AGENT, tenant_id="t-a")
    c, b = w.fresh("s-2"), approve_binding(p)
    t = w.ticket(c, b)
    assert refusal(lambda: w.admin.approve(c, p.proposal_id, t)) == "FLG-015"
    trace(w, "FLG-015", t, "void", paid=False)
    assert not spent(w, c, t, b)


def test_a_full_quota_costs_no_code(w):
    stop(w)
    for _ in range(MAX_RELEASE_PER_PROPOSER):
        ask(w)
    c, b = w.fresh("s-1"), propose_binding("release_kill_flag", "all clear", w.store.kill_state().epoch, key=AGENT)
    t = w.ticket(c, b)
    assert refusal(lambda: w.admin.propose(c, "release_kill_flag", "all clear", key=AGENT, step_up_ticket=t)) == "FLG-003"
    trace(w, "FLG-003", t, "quota", paid=False)
    assert not spent(w, c, t, b)


def test_a_quota_that_fills_up_while_identity_answers_is_still_kept(w):
    stop(w)
    c, epoch = w.fresh("s-1"), w.store.kill_state().epoch
    t = w.ticket(c, propose_binding("release_kill_flag", "all clear", epoch, key=AGENT))
    redeem = w.admin._step_up
    meanwhile(w, lambda: (setattr(w.admin, "_step_up", redeem), [ask(w) for _ in range(MAX_RELEASE_PER_PROPOSER)]))
    assert refusal(lambda: w.admin.propose(c, "release_kill_flag", "all clear", key=AGENT, step_up_ticket=t)) == "FLG-003"
    trace(w, "FLG-003", t, "quota")
    assert len(w.store._proposals) == MAX_RELEASE_PER_PROPOSER


def test_a_change_to_another_flag_while_one_person_pays_does_not_cost_the_release(w):
    stop(w, "flag", {"key": K})
    c, b = w.fresh("s-1"), release_binding(K, "all clear", w.store.kill_state().epoch)
    t = w.ticket(c, b)
    meanwhile(w, lambda: w.admin.set_global(w.staff("s-3"), "ui.user_beta", True, "roll out"))
    assert w.admin.release_kill(c, "flag", "all clear", key=K, step_up_ticket=t).new is False


# --- what a denial names ------------------------------------------------------------------------------------------
def test_a_denial_names_the_flag_the_tenant_and_the_request(w):
    p = asked(w)
    w.admin.engage_kill(w.staff("s-3"), "tenant", "incident", tenant_id="t-b")
    calls = [(lambda: w.admin.approve(w.fresh("s-2"), p.proposal_id, None), (AGENT, None, p.proposal_id)),
             (lambda: w.admin.approve(w.fresh("s-3"), p.proposal_id, None), (None, None, p.proposal_id)),
             (lambda: w.admin.withdraw_release(w.fresh("s-2"), p.proposal_id), (None, None, p.proposal_id)),
             (lambda: w.admin.approve(w.fresh("s-2"), "typed\nby hand", None), (None, None, None)),
             (lambda: w.admin.propose(w.fresh("s-1"), "tenant", "go ahead", key=AGENT, tenant_id="t-a",
                                      step_up_ticket=None), (AGENT, "t-a", None)),
             (lambda: w.admin.propose(w.fresh("s-3"), "tenant", "go ahead", key=AGENT, tenant_id="t-a"),
              (AGENT, "t-a", None)),
             (lambda: w.admin.set_tenant(w.fresh("s-1"), AGENT, "t-a", True, "go ahead"), (AGENT, "t-a", None))]
    for call, named in calls:
        n = len(w.store.denials())
        refusal(call)
        d, = w.store.denials()[n:]
        assert (d["flag_key"], d["tenant_id"], d.get("proposal_id")) == named
    stop(w, "flag", {"key": K})
    assert refusal(lambda: w.admin.release_kill(w.fresh("s-1"), "flag", "all clear", key=K, step_up_ticket=None)) == "FLG-011"
    assert (w.store.denials()[-1]["level"], w.store.denials()[-1]["flag_key"]) == ("flag", K)
