"""PLT-038: a collector that hangs, answers late or cannot be started fails its own job and holds up no other."""
import threading

import pytest

from test_scheduler import CFG, DAY, NIGHT_0200, _findings, _setup, rc, sc

LIMIT = 60  # passes on the tests' own clock, see `night`
PATIENCE = 30  # real seconds until a broken rule fails its test
HUNG = ("t1", "a", "R-PAY")
AFTER = [("t1", "a", "R-POS"), ("t1", "b", "R-PAY"), ("t2", "a", "R-PAY")]  # another module, provider and tenant


class Hang:
    """While `on`, the collector keeps its answer until `go`. The answer would open a proposal."""

    def __init__(self, results=(rc.MISSING_IN_ENGINE,), error=None):
        self.entered, self.go, self.on, self.calls = threading.Event(), threading.Event(), True, 0
        self.results, self.error, self.turn = results, error, threading.Condition()
        self.held, self.ahead, self.takes = 0, 0, 0  # threads kept now, seconds the clock is ahead, seconds per call

    def keep(self):
        with self.turn:
            self.held += 1
            self.turn.notify_all()
        self.entered.set()
        self.go.wait(2 * PATIENCE)
        with self.turn:
            self.held -= 1

    def __call__(self, ctx):
        self.calls += 1
        self.daemon = threading.current_thread().daemon
        with self.turn:  # free only once the tick is waiting
            self.ahead += self.takes
        if self.on:
            self.keep()
        if self.error:
            raise self.error
        base = {"tenant_id": ctx.tenant_id, "account": ctx.account, "fact_type": "capture", "amount_minor": 500,
                "currency": "SAR"}
        return [{**base, "key": f"capture:{i}", "fact_id": str(i), "result": r,
                 "proposal_id": rc.proposal_id(ctx.tenant_id, ctx.account, "capture", str(i))}
                for i, r in enumerate(self.results)]


@pytest.fixture
def night(monkeypatch):
    """The limit is over once every running collector is kept, and not before: no test waits for it or depends on how
    fast a thread starts. `patient`: the tick goes on waiting."""
    made, real = [], sc.monotonic

    def start(hang=None, patient=False, **cfg):
        s, clock, alerts = _setup(collector_limit_seconds=LIMIT, **cfg)
        clock.t, hang = NIGHT_0200, hang or Hang()
        made.append(hang)
        hang.turn, wait = s._turn, s._turn.wait_for

        def wait_for(done, timeout):
            assert 0 < timeout <= LIMIT
            assert wait(lambda: done() or not patient and hang.held == len(s._running), PATIENCE)
            if not done():
                hang.ahead += timeout
        monkeypatch.setattr(s._turn, "wait_for", wait_for)
        monkeypatch.setattr(sc, "monotonic", lambda: real() + hang.ahead)
        s.enrol(*HUNG, hang)
        return s, clock, alerts, hang
    yield start
    [h.go.set() for h in made]


def tick(s):
    """A tick in a thread of its own: a wait without end fails the test and does not hold up the suite."""
    out = []
    t = threading.Thread(target=lambda: out.append(s.tick()), daemon=True)
    t.start()
    t.join(PATIENCE)
    assert out, "the tick is still waiting for a collector"
    return out[0]


def returned(s, hang):
    """Let the given-up collector answer, and wait until its thread is done."""
    hang.go.set()
    with s._turn:
        assert threading.Condition.wait_for(s._turn, lambda: not s._running, PATIENCE)


def failed(error, key=HUNG):
    return ("job_failed", {"tenant_id": key[0], "account": key[1], "module": key[2], "error": error})


def stored(s):
    return repr((s.journal.rows, s.approvals.proposals, s.ledger.rows, s.lease._held))


def test_the_limit_is_real_time():
    s, _, alerts = _setup(collector_limit_seconds=0.2)
    hang = Hang()
    s.enrol(*HUNG, hang)
    assert tick(s) == {HUNG: "failed"} and alerts == [failed("CollectorTimeout")]
    hang.go.set()


def test_a_job_over_its_limit_fails_with_an_alert_and_holds_up_no_other(night):
    s, _, alerts, hang = night()
    good, calls = _findings([rc.MATCHED])
    for key in AFTER:
        s.enrol(*key, good)
    assert tick(s) == {HUNG: "failed", **{k: "ok" for k in AFTER}} and len(calls) == 3
    assert alerts == [failed("CollectorTimeout")]
    assert s.ledger.last_success(HUNG) is None
    assert hang.daemon, "it does not hold up the end of the process"


def test_a_second_tick_runs_the_jobs_behind_a_hung_one(night):
    s, _, _, hang = night(patient=True)
    good, calls = _findings([rc.MATCHED])
    for key in AFTER:
        s.enrol(*key, good)
    first = threading.Thread(target=s.tick, daemon=True)
    first.start()
    assert hang.entered.wait(PATIENCE)
    assert tick(s) == {HUNG: "not_due", AFTER[0]: "overlap_refused", AFTER[1]: "ok", AFTER[2]: "ok"}
    hang.go.set()
    first.join(PATIENCE)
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


def test_a_collector_that_raises_keyboard_interrupt_fails_its_own_job_only(night):
    s, _, alerts, hang = night(Hang(error=KeyboardInterrupt()))
    hang.on = False
    s.enrol(*AFTER[2], _findings([])[0])
    assert tick(s) == {HUNG: "failed", AFTER[2]: "ok"} and alerts == [failed("ReconcileError")]


def test_a_collector_that_raises_the_schedulers_own_lost_alert_error_is_alerted(night):  # partner L2, #937
    s, _, alerts, hang = night(Hang(error=sc.AlertLost()))
    hang.on = False
    assert tick(s) == {HUNG: "failed"} and alerts == [failed("ReconcileError")]


@pytest.mark.parametrize("value", [(1, 2), {1: "a"}, float("nan")])
def test_an_answer_that_the_copy_would_change_is_refused(value, night):  # partner L3, #937
    s, _, alerts, _ = night()
    s._collectors[HUNG] = lambda ctx: [{"tenant_id": "t1", "account": "a", "key": "k", "result": rc.MATCHED,
                                        "more": value}]
    assert tick(s) == {HUNG: "failed"} and alerts == [failed("ReconcileError")]
    assert s.journal.verify("t1", "a") == 0


def test_a_collector_that_never_returns_keeps_one_thread(night):
    s, clock, alerts, hang = night()
    tick(s)
    clock.t += 300
    assert tick(s) == {} and len(alerts) == 1, "no more is said in the night it hung"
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
    s, clock, alerts, hang = night(max_running_collectors=2, max_running_collectors_per_tenant=1)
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


def test_a_tenant_at_its_own_limit_is_refused_and_another_still_runs(night):
    s, clock, alerts, hang = night()
    bad, good = [HUNG, *(("t1", f"b{n}", "R-PAY") for n in range(5))], AFTER[2]
    for key in bad[1:]:
        s.enrol(*key, hang)
    s.enrol(*good, _findings([rc.MATCHED])[0])
    full = [failed("TenantCollectorsFull", k) for k in bad[4:]]
    for first in ("CollectorTimeout", "CollectorStuck"):
        assert tick(s) == {**dict.fromkeys(bad, "failed"), good: "ok"}
        own = [failed(first, k) for k in bad[:4]]
        assert alerts == (own + full if first == "CollectorTimeout" else full + own), "what failed last night is last"
        assert hang.calls == len(s._running) == CFG.max_running_collectors_per_tenant == 4
        clock.t += DAY
        alerts.clear()
    returned(s, hang)
    hang.on = False
    assert set(tick(s).values()) == {"ok"}


@pytest.mark.parametrize("on, takes", [(True, 0), (False, LIMIT - 1)])  # never returns, or answers just in time
def test_one_tenant_holds_up_another_by_one_limit_at_most(on, takes, night):
    s, _, _, hang = night()
    hang.on, hang.takes, began, waited = on, takes, sc.monotonic(), []
    for n in range(5):
        s.enrol("t1", f"b{n}", "R-PAY", hang)
    for module in ("R-MAP", "R-PAY", "R-POS"):
        s.enrol("t2", "a", module, lambda ctx: waited.append(sc.monotonic() - began) or [])
    tick(s)
    assert len(waited) == 3 and LIMIT - 1 <= max(waited) < LIMIT + PATIENCE


def test_a_tenant_with_many_shorter_jobs_cannot_stay_first(monkeypatch):
    s, _, _ = _setup()
    at, order = [0], []
    monkeypatch.setattr(sc, "monotonic", lambda: at[0])

    def job(who, takes):
        def collect(ctx):
            order.append(who)
            at[0] += takes
            return []
        return collect
    for n in range(5):
        s.enrol("t1", f"b{n}", "R-PAY", job("t1", 59))
    for n in range(3):
        s.enrol("t2", f"b{n}", "R-PAY", job("t2", 60))
    tick(s)
    assert order == ["t1", "t2", "t1", "t2", "t1", "t2", "t1", "t1"]


@pytest.mark.parametrize("where", ["list", "finding"])
def test_an_answer_that_hangs_while_it_is_read_is_over_the_limit(where, night):
    s, _, alerts, hang = night()

    class Pages(list):
        def __iter__(self):
            return hang.keep() or iter(())

    class Lazy(dict):
        def items(self):
            return hang.keep() or ()
    s._collectors[HUNG] = lambda ctx: Pages([{}]) if where == "list" else [Lazy(key="k")]
    assert tick(s) == {HUNG: "failed"} and alerts == [failed("CollectorTimeout")]


def test_an_answer_changed_after_it_was_given_is_not_used(night, monkeypatch):
    s, _, _, _ = night()
    kept, verify = [{"tenant_id": "t1", "account": "a", "key": "k", "result": rc.MATCHED}], s.journal.verify

    def change(*chain):
        kept[0]["result"] = rc.MISMATCH
        return verify(*chain)
    s._collectors[HUNG] = lambda ctx: monkeypatch.setattr(s.journal, "verify", change) or kept
    assert tick(s) == {HUNG: "ok"} and [e["result"] for e in s.journal.entries("t1", "a")] == [rc.MATCHED]


def test_an_answer_past_the_limit_is_late_even_when_the_tick_sees_it_first(night):
    s, _, alerts, hang = night()
    hang.on, hang.takes = False, LIMIT + 1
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
    assert s.lease._held == {} and hang.entered.wait(PATIENCE)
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
    for name, more in [("max_running_collectors", 99.0), ("max_running_collectors_per_tenant", 1.5)]:
        for bad in [0, -1, True, more, None]:
            with pytest.raises(rc.ReconcileError):
                sc.ScheduleConfig(**{name: bad})


def test_one_tenant_can_never_use_all_the_threads():
    sc.ScheduleConfig(max_running_collectors=5, max_running_collectors_per_tenant=4)
    for each in (5, 6):
        with pytest.raises(rc.ReconcileError):
            sc.ScheduleConfig(max_running_collectors=5, max_running_collectors_per_tenant=each)
