"""PLT-038: a collector that hangs, answers late or cannot be started fails its own job and holds up no other."""
import dataclasses
import threading

import pytest

from test_scheduler import CFG, DAY, NIGHT_0200, _findings, _setup, rc, sc

LIMIT = 0.5
HUNG = ("t1", "a", "R-PAY")
AFTER = [("t1", "a", "R-POS"), ("t1", "b", "R-PAY"), ("t2", "a", "R-PAY")]  # another module, provider and tenant


class Hang:
    """While `on`, the collector keeps its answer until `go`. The answer would open a proposal."""

    def __init__(self, results=(rc.MISSING_IN_ENGINE,), error=None):
        self.entered, self.go, self.on, self.calls = threading.Event(), threading.Event(), True, 0
        self.results, self.error = results, error

    def __call__(self, ctx):
        self.calls += 1
        self.daemon = threading.current_thread().daemon
        if self.on:
            self.entered.set()
            self.go.wait(20)
        if self.error:
            raise self.error
        base = {"tenant_id": ctx.tenant_id, "account": ctx.account, "fact_type": "capture", "amount_minor": 500,
                "currency": "SAR"}
        return [{**base, "key": f"capture:{i}", "fact_id": str(i), "result": r,
                 "proposal_id": rc.proposal_id(ctx.tenant_id, ctx.account, "capture", str(i))}
                for i, r in enumerate(self.results)]


@pytest.fixture
def night():
    made = []

    def start(hang=None, **cfg):
        s, clock, alerts = _setup(collector_limit_seconds=LIMIT, **cfg)
        clock.t = NIGHT_0200
        made.append(hang or Hang())
        s.enrol(*HUNG, made[-1])
        return s, clock, alerts, made[-1]
    yield start
    [h.go.set() for h in made]


def tick(s):
    """A tick in a thread of its own: a wait without end fails the test and does not hold up the suite."""
    out = []
    t = threading.Thread(target=lambda: out.append(s.tick()), daemon=True)
    t.start()
    t.join(8)
    assert out, "the tick is still waiting for a collector"
    return out[0]


def returned(s, hang):
    """Let the given-up collector answer, and wait until its thread is done."""
    hang.go.set()
    with s._turn:
        assert s._turn.wait_for(lambda: not s._running, 8)


def failed(error, key=HUNG):
    return ("job_failed", {"tenant_id": key[0], "account": key[1], "module": key[2], "error": error})


def stored(s):
    return repr((s.journal.rows, s.approvals.proposals, s.ledger.rows, s.lease._held))


def test_a_job_over_its_limit_fails_with_an_alert_and_holds_up_no_other(night):
    s, _, alerts, hang = night()
    good, calls = _findings([rc.MATCHED])
    for key in AFTER:
        s.enrol(*key, good)
    assert tick(s) == {HUNG: "failed", **{k: "ok" for k in AFTER}} and len(calls) == 3
    assert alerts == [failed("CollectorTimeout")]
    assert s.ledger.last_success(HUNG) is None
    assert hang.daemon, "it does not hold up the end of the process"


def test_a_second_tick_runs_the_jobs_behind_a_hung_one_at_once(night):
    s, _, _, hang = night()
    s.config = dataclasses.replace(s.config, collector_limit_seconds=60)
    good, calls = _findings([rc.MATCHED])
    for key in AFTER:
        s.enrol(*key, good)
    first = threading.Thread(target=s.tick, daemon=True)
    first.start()
    assert hang.entered.wait(8)
    assert tick(s) == {AFTER[0]: "overlap_refused", AFTER[1]: "ok", AFTER[2]: "ok"}
    hang.go.set()
    first.join(8)
    assert len(calls) == 3 and all(s.ledger.last_success(k) == NIGHT_0200 for k in (HUNG, *AFTER))


def test_the_last_good_result_and_its_age_stay(night):
    s, clock, alerts, hang = night(Hang([rc.MISMATCH]))
    hang.on = False
    assert tick(s) == {HUNG: "ok"}
    rows = repr(s.journal.rows)
    clock.t, hang.on = NIGHT_0200 + DAY, True
    assert tick(s) == {HUNG: "failed"}
    assert repr(s.journal.rows) == rows and s.ledger.last_success(HUNG) == NIGHT_0200
    alerts.clear()
    assert s.check_missed() == [HUNG] and alerts[0][1]["since"] == NIGHT_0200
    returned(s, hang)
    clock.t, hang.on = NIGHT_0200 + 2 * DAY, False
    assert tick(s) == {HUNG: "ok"}
    assert [d["age"] for k, d in alerts if k == "aged_discrepancy"] == [2 * DAY]


@pytest.mark.parametrize("error", [None, SystemExit(1), KeyboardInterrupt()])
def test_a_late_answer_changes_nothing(error, night):
    s, clock, alerts, hang = night(Hang(error=error))
    tick(s)
    before, told = stored(s), list(alerts)
    returned(s, hang)
    assert stored(s) == before and alerts == told and s.approvals.proposals == {}
    assert tick(s) == {}, "tried again next night, as every failed run"
    clock.t, hang.on, hang.error = clock.t + DAY, False, None
    assert tick(s) == {HUNG: "ok"} and s.journal.verify("t1", "a") == 1 and len(s.approvals.proposals) == 1


def test_a_collector_that_never_returns_keeps_one_thread(night):
    s, clock, alerts, hang = night()
    tick(s)
    s.config = dataclasses.replace(s.config, collector_limit_seconds=60)  # from here on, any wait fails the test
    for n in (1, 2, 3):
        clock.t = NIGHT_0200 + n * DAY
        assert tick(s) == {HUNG: "failed"}
        assert alerts[-1] == failed("CollectorStuck")
    assert hang.calls == 1 and s._running == {HUNG}
    assert s.ledger.last_attempt(HUNG) == NIGHT_0200, "a refused start is not an attempt"
    returned(s, hang)
    clock.t, hang.on = clock.t + 300, False
    assert tick(s) == {HUNG: "ok"}, "the next tick of the same night runs it"


def test_threads_have_an_overall_limit_when_every_collector_hangs(night):
    s, clock, alerts, hang = night(max_running_collectors=2)
    rest = [("t2", "a", "R-PAY"), ("t3", "a", "R-PAY"), ("t4", "a", "R-PAY")]
    for key in rest:
        s.enrol(*key, hang)
    assert set(tick(s).values()) == {"failed"}
    assert hang.calls == 2 and len(s._running) == 2
    assert alerts[2:] == [failed("CollectorsFull", k) for k in rest[1:]]
    returned(s, hang)
    hang.on = False
    clock.t += 300
    assert tick(s) == {k: "ok" for k in rest[1:]}, "the refused jobs run in the same night"


def test_an_answer_past_the_limit_is_late_even_when_the_tick_sees_it_first(night, monkeypatch):
    s, _, alerts, hang = night()
    hang.on, real, ahead = False, sc.monotonic, [0]
    monkeypatch.setattr(sc, "monotonic", lambda: real() + ahead[0])

    def slow(ctx):
        with s._turn:  # free only once the tick is waiting
            ahead[0] = LIMIT + 1
        return hang(ctx)
    s._collectors[HUNG] = slow
    assert tick(s) == {HUNG: "failed"} and alerts == [failed("CollectorTimeout")]
    assert s.journal.verify("t1", "a") == 0 and s.approvals.proposals == {}


def test_no_thread_to_be_had_fails_the_job_and_the_next_night_runs_it(night, monkeypatch):
    s, clock, alerts, hang = night()
    hang.on = False

    class NoThread(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")
    with monkeypatch.context() as m:
        m.setattr(sc.threading, "Thread", NoThread)
        assert s.tick() == {HUNG: "failed"} and alerts == [failed("RuntimeError")]
    clock.t += DAY
    assert tick(s) == {HUNG: "ok"}


@pytest.mark.parametrize("where", ["start", "wait"])
def test_an_operator_stop_frees_the_chain_and_starts_no_second_thread(where, night, monkeypatch):
    s, clock, alerts, hang = night()

    class Stopped(threading.Thread):
        def start(self):
            super().start()
            raise KeyboardInterrupt

    def stop(*_):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(*((sc.threading, "Thread", Stopped) if where == "start" else (s._turn, "wait_for", stop)))
        with pytest.raises(KeyboardInterrupt):
            s.tick()
    assert s.lease._held == {} and hang.entered.wait(8)
    clock.t += DAY
    assert tick(s) == {HUNG: "failed"} and alerts == [failed("CollectorStuck")] and hang.calls == 1


@pytest.mark.parametrize("port, call, asked", [("ledger", "last_attempt", 0), ("ledger", "record_attempt", 0),
                                               ("journal", "verify", 0), ("lease", "release", 1)])
def test_a_store_that_fails_is_a_failure(port, call, asked, night, monkeypatch):
    s, _, alerts, hang = night()

    def broken(*_):
        raise OSError
    monkeypatch.setattr(getattr(s, port), call, broken)
    assert tick(s) == {HUNG: "failed"} and alerts == [failed("OSError")]
    assert hang.calls == asked and s.ledger.last_success(HUNG) is None


def test_a_lost_alert_is_reported_and_the_next_job_still_runs(night):
    s, _, _, _ = night()

    def lost(*_):
        raise OSError
    s._on_alert = lost
    s.enrol(*AFTER[0], _findings([])[0])
    assert tick(s) == {HUNG: "failed_alert_lost", AFTER[0]: "ok"}


def test_limits_must_be_positive_and_end_before_the_lease():
    assert 0 < CFG.collector_limit_seconds < min(CFG.missed_tolerance_seconds, CFG.lease_ttl_seconds)
    for bad in [0, -1, True, "5", None, float("nan"), float("inf"), CFG.lease_ttl_seconds]:
        with pytest.raises(rc.ReconcileError):
            sc.ScheduleConfig(collector_limit_seconds=bad)
    for bad in [0, -1, True, 1.5, None]:
        with pytest.raises(rc.ReconcileError):
            sc.ScheduleConfig(max_running_collectors=bad)
