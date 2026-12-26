"""OPR-021 (#1054 round 1): a company has one live plan, and whatever stops a plan while its tool set is made stops the apply."""
import threading

import pytest
from build_state import BuildStateError, label
from build_state.machine import APPLY_LEASE
from bs_support import BP, OTHER_BP, T, World


def refused(fn, *a, **kw):
    with pytest.raises(BuildStateError) as e:
        fn(*a, **kw)
    return e.value.code


def ready(kind="live", beside=None):
    """A plan one step before the sandbox build or the go-live, and that step."""
    w = World(beside=beside).to("team_reviewed" if kind == "sandbox" else "cutover")
    if kind == "live":
        w.sign()
    return w, w.live if kind == "live" else w.sandbox


def starts(w):
    return [r["body"]["data"]["kind"] for r in w.m._log.read(T, w.bp) if r["body"]["type"] == "apply_started"]


# ---- one live plan per company -------------------------------------------------------------------------------------------
def test_a_second_plan_cannot_go_live_beside_the_live_one():
    a = World().to("live")
    b, go = ready(beside=a)                                         # the sandbox build and the practice month stay possible
    asked = len(b.tools.calls)
    assert refused(go) == "BS-023"
    assert len(b.tools.calls) == asked and starts(b) == ["sandbox"] and b.state() == "simulated"   # refused before a set is signed
    assert [c[1] for c in b.engine.calls] == ["sandbox"]
    assert a.m.live_release(T)["blueprintHash"] == b.m.live_release(T)["blueprintHash"]


@pytest.mark.parametrize("how", ["crash", "unknown", "failed"])
def test_a_go_live_that_is_not_settled_blocks_the_other_plan_too(how):
    a, go_a = ready()
    b, go_b = ready(beside=a)
    a.engine.script = [{"crash": KeyboardInterrupt(), "unknown": RuntimeError("timeout"), "failed": "failed"}[how]]
    with pytest.raises((KeyboardInterrupt, BuildStateError)):
        go_a()
    assert refused(go_b) == "BS-023" and starts(b) == ["sandbox"]
    if how == "failed":                                             # a person clears it: then the other plan may go, and only that one
        a.engine.status_script = ["failed"]
        a.m.clear_recovery("rev", **a.args())
        assert go_b()["state"] == "live" and refused(go_a) == "BS-023"
        assert b.m.live_release(T)["revision"] == 3 and a.state() == "simulated"
        return
    if how == "crash":
        a.clock.t += APPLY_LEASE
        a.m.reconcile_apply("runner", **a.args())
    assert a.m.resolve_apply("runner", **a.args())["state"] == "live"   # the recovery itself is not blocked
    assert refused(go_b) == "BS-023" and a.m.live_release(T)


def test_of_two_go_lives_that_cross_the_one_that_starts_first_wins():
    a, go_a = ready()
    b, go_b = ready(beside=a)
    b.tools.during = go_a                                           # the first plan goes live while the second one's set is made
    assert refused(go_b) == "BS-023"
    assert (a.state(), b.state(), starts(b)) == ("live", "simulated", ["sandbox"]) and a.m.live_release(T)


def test_of_two_go_lives_at_the_same_moment_exactly_one_wins(monkeypatch):
    a, go_a = ready()
    b, go_b = ready(beside=a)
    both, out = threading.Barrier(2), {}
    append = a.m._log.append

    def slow(t, bp, body, check):
        """Both have passed every check before the write; inside the write each waits a moment for the other."""
        def meet(existing):
            check(existing)
            if body["type"] == "apply_started":
                try:
                    both.wait(timeout=1)
                except threading.BrokenBarrierError:
                    pass
        return append(t, bp, body, meet)
    monkeypatch.setattr(a.m._log, "append", slow)
    before = threading.Barrier(2)
    a.tools.during = b.tools.during = lambda: before.wait(timeout=10)

    def run(name, go):
        try:
            out[name] = go()["state"]
        except BuildStateError as e:
            out[name] = e.code
    threads = [threading.Thread(target=run, args=x) for x in (("a", go_a), ("b", go_b))]
    [t.start() for t in threads], [t.join(30) for t in threads]
    assert sorted(out.values()) == ["BS-023", "live"], out
    assert sorted(starts(a) + starts(b)) == ["live", "sandbox", "sandbox"] and a.m.live_release(T)


def test_an_unsettled_sandbox_build_of_another_plan_is_in_nobodys_way():
    a, build = ready("sandbox")
    a.engine.script = [RuntimeError("timeout")]
    assert refused(build) == "BS-010"
    _, go = ready(beside=a)
    assert go()["state"] == "live"


def test_a_slow_write_of_one_company_holds_up_no_other_company():
    log, inside, end, seen = World().m._log, threading.Event(), threading.Event(), []
    slow = threading.Thread(target=lambda: log.append("company-a", "plan", {"x": 1}, lambda _: (inside.set(), end.wait(10))))
    slow.start()
    assert inside.wait(10)
    other = threading.Thread(target=lambda: seen.append(log.read("company-b", "plan")))
    same = threading.Thread(target=lambda: seen.append(log.read("company-a", "plan")))
    other.start(), other.join(5), same.start(), same.join(0.2)
    assert seen == [()]                                             # the other company is served, the same one waits
    end.set()
    slow.join(10), same.join(10)
    assert len(seen) == 2 and len(seen[1]) == 1


def test_a_damaged_log_of_the_other_plan_stops_the_go_live():
    a = World().to("draft")
    b, go = ready(beside=a)
    a.m._log._logs[(T, BP)][0]["body"]["data"]["revision"] = 9
    assert refused(go) == "BS-011" and starts(b) == ["sandbox"]


def test_a_new_revision_of_the_same_plan_goes_live_after_a_roll_back():
    a = World().to("draft")                                         # another plan in draft is in nobody's way
    w, _ = ready(beside=a)
    w.m.roll_back("rev", **w.args(to_state="draft", reason="owner_reopened"))
    w.set_content(revision=4, x=1)
    w.m.revise("author", **w.args())
    w.approve(), w.review(), w.sandbox()
    report = w.new_report(4)
    w.sim_id = report["simulationId"]
    w.simulated(), w.cutover(), w.sign(report=report)
    assert w.live()["state"] == "live" and w.m.live_release(T)["revision"] == 4


def test_the_message_says_what_is_in_the_way_and_what_to_do():
    """A plan that is live cannot be changed yet (Q-501), so nobody is told to change it."""
    for lang, way_out, change in (("en", "Ask your team to look at both plans", "change"), ("ar", "اطلب من فريقك مراجعة الخطتين", "تغيير")):
        text = label("bs.error.BS-023", lang)
        assert way_out in text and "{" not in text and change not in text


# ---- what changes while the tool set is made ------------------------------------------------------------------------------
CHANGES = {
    "a hold by the team": (lambda w: setattr(w.rev, "hold", True), lambda w: setattr(w.rev, "hold", False), "BS-006"),
    "a hold or no by the owner": (lambda w: setattr(w.oa, "blocked", True), lambda w: setattr(w.oa, "blocked", False), "BS-006"),
    "another quote": (lambda w: setattr(w.oa, "quote_current", False), lambda w: setattr(w.oa, "quote_current", True), "BS-008"),
    "other content": (lambda w: w.set_content(x=1), lambda w: w.set_content(), "BS-008"),
}
LIVE_ONLY = {
    "an uncovered item": (lambda w: setattr(w.oa, "blocks_production", True), lambda w: setattr(w.oa, "blocks_production", False), "BS-018"),
    "another report": (lambda w: w.sims.put({**w.report, "status": "failed"}), lambda w: w.sims.put(w.report), "BS-006"),
}
CASES = [("sandbox", c) for c in CHANGES] + [("live", c) for c in (*CHANGES, *LIVE_ONLY)]


@pytest.mark.parametrize("when", ["during", "at the write"])
@pytest.mark.parametrize("kind,what", CASES)
def test_a_change_after_the_first_checks_stops_the_apply(monkeypatch, kind, what, when):
    w, go = ready(kind)
    change, undo, bs = {**CHANGES, **LIVE_ONLY}[what]
    state, before, calls = w.state(), starts(w), len(w.engine.calls)
    if when == "during":
        w.tools.during = lambda: change(w)
    else:                                                           # as late as it gets: the write has begun
        append = w.m._log.append

        def late(*a):
            change(w)
            return append(*a)
        monkeypatch.setattr(w.m._log, "append", late)
    assert refused(go) == bs
    assert (w.state(), starts(w), len(w.engine.calls)) == (state, before, calls)
    monkeypatch.undo()
    undo(w)
    assert go()["state"] == ("live" if kind == "live" else "built_in_sandbox")


@pytest.mark.parametrize("kind,what", CASES)
def test_a_change_during_the_check_of_an_apply_that_is_sent_again_stops_it(kind, what):
    w, go = ready(kind)
    change, undo, bs = {**CHANGES, **LIVE_ONLY}[what]
    w.engine.script = [RuntimeError("timeout")]
    assert refused(go) == "BS-010"
    calls = len(w.engine.calls)
    w.tools.during = lambda: change(w)
    assert refused(w.m.resolve_apply, "runner", **w.args()) == bs
    assert len(w.engine.calls) == calls and w.status()["pending"]["status"] == "unknown"
    undo(w)
    assert w.m.resolve_apply("runner", **w.args())["pending"] is None


def test_an_apply_that_was_settled_meanwhile_is_not_sent_again():
    w, go = ready()
    w.engine.script = [RuntimeError("timeout")]
    assert refused(go) == "BS-010"
    calls = len(w.engine.calls)

    def settle():
        w.engine.status_script = ["confirmed"]
        w.m.resolve_apply("owner", **w.args())
    w.tools.during = settle
    assert refused(w.m.resolve_apply, "runner", **w.args()) == "BS-005"
    assert len(w.engine.calls) == calls and w.state() == "live"


@pytest.mark.parametrize("kind", ["sandbox", "live"])
def test_the_time_to_make_the_set_is_not_taken_from_the_time_to_apply(kind):
    w, go = ready(kind)
    seen = []
    w.tools.during = lambda: setattr(w.clock, "t", w.clock.t + APPLY_LEASE)
    w.engine.apply = lambda *a: seen.append(refused(w.m.reconcile_apply, "runner", **w.args())) or "confirmed"
    assert go()["pending"] is None and seen == ["BS-010"]           # still running, so nobody may mark it unknown
