"""PLT-038: a stop signal is never lost. Each test puts the signal into one gap on purpose and runs the host for real.
Made-up data; the stores are fakes."""
import signal
import threading
import time

import pytest

from test_scheduler import DAY, Alerts, Clock, _findings, sc

from reconciliation import host  # noqa: E402
from reconciliation.fakes import FakeApprovals, FakeJournal, FakeLease, FakeRunLedger  # noqa: E402

FIRST, SECOND = ("t1", "a", "R-PAY"), ("t2", "a", "R-PAY")
LONG = 12  # seconds of the wait in which the stop comes: a host that leaves only after it is red
SIGNALS = [signal.SIGTERM, signal.SIGINT]


@pytest.fixture(autouse=True)
def interrupt_as_in_a_foreground_program():
    """A shell starts background programs with SIGINT ignored, and the test run may be one of them."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, before)


def stop():
    signal.raise_signal(signal.SIGTERM)


def program(first=lambda ctx: [], **config):
    """Two jobs; the second one tells whether the host went on after the stop."""
    alerts, later = Alerts(), []
    s = sc.Scheduler(sc.ScheduleConfig(**config), FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger(), alerts,
                     Clock(1_000_000))
    s.enrol(*FIRST, first)
    s.enrol(*SECOND, lambda ctx: later.append(1) or [])
    return s, alerts, later


def serve_once(step, alerts, wait_seconds=0):
    """`serve`, which has to end in its first step or in the wait after it."""
    steps = []

    def only():
        steps.append(1)
        if len(steps) > 1:
            pytest.fail("the host went on after the stop")
        step()
    host.serve(only, alerts, wait_seconds)


# --- the signal comes while the main thread waits, and does not wake it -----------------------------------------
def unnoticed():
    """A stop that the main thread's wait does not notice. Python runs a handler in the main thread only, once its wait
    is over; a signal that another thread receives, or that lands just before the wait begins, does not end the wait."""
    time.sleep(0.3)  # the main thread waits by now
    signal.pthread_kill(threading.get_ident(), signal.SIGTERM)


@pytest.mark.parametrize("where", ["collector", "ledger", "an earlier ledger read", "between two steps"])
def test_a_stop_that_does_not_wake_the_wait_still_ends_the_host_soon(where):
    go = threading.Event()

    def hangs(*_):
        unnoticed()
        go.wait(60)
        return []
    s, alerts, later = program(hangs, collector_limit_seconds=LONG, missed_check_limit_seconds=LONG)
    s._watch = threading.Thread(target=hangs, daemon=True) if where == "an earlier ledger read" else None
    step = {"collector": s.tick, "ledger": s.check_missed,
            "an earlier ledger read": lambda: (s._watch.start(), s.check_missed()),
            "between two steps": threading.Thread(target=unnoticed, daemon=True).start}[where]
    if where == "ledger":
        s.ledger.keys = hangs
    began = time.monotonic()
    try:
        serve_once(step, alerts, LONG)
    finally:
        go.set()
    assert time.monotonic() - began < LONG / 2
    assert s.lease._held == {} and later == [] and alerts == []
    assert s.ledger.attempt_open(FIRST) is (where == "collector"), "cut off, neither failed nor done"


# --- the exception of the stop gets lost on its way ---------------------------------------------------------------
def stopped_with_the_lock_given_back(condition):
    """The gap inside `Condition.wait`: the lock is given back and the `try` that takes it again has not begun. Leaving
    the `with` block then raises RuntimeError in place of the stop."""
    real = condition._release_save

    def release_save():
        real()
        stop()
    condition._release_save = release_save


class StoppedInStart(threading.Thread):
    def start(self):
        super().start()
        started = threading.Condition(threading.Lock())  # what `start` itself waits on
        stopped_with_the_lock_given_back(started)
        with started:
            started.wait(0)


@pytest.mark.parametrize("where", ["the wait for the answer", "the start of the thread"])
def test_a_stop_that_turns_into_another_error_is_still_a_stop(where, monkeypatch):
    go = threading.Event()
    s, alerts, later = program(lambda ctx: go.wait(60) and [])
    if where == "the start of the thread":
        monkeypatch.setattr(sc.threading, "Thread", StoppedInStart)
    else:
        stopped_with_the_lock_given_back(s._turn)
    try:
        serve_once(s.tick, alerts)
    finally:
        go.set()
    assert later == [] and alerts == [] and s.lease._held == {}
    assert s.ledger.attempt_open(FIRST) and s.ledger.last_success(FIRST) is None, "cut off, neither failed nor done"


def test_a_stop_in_the_start_of_the_ledger_reader_is_no_failed_step(monkeypatch):
    s, alerts, _ = program()
    monkeypatch.setattr(sc.threading, "Thread", StoppedInStart)
    serve_once(s.check_missed, alerts)
    assert alerts == []


def turned(real=lambda *_: None):
    """A store or channel that turns the stop into an error of its own."""
    def call(*args):
        try:
            stop()
        except BaseException:
            raise OSError from None
        return real(*args)
    return call


@pytest.mark.parametrize("call", ["last_attempt", "record_attempt", "close_attempt"])
def test_a_ledger_error_that_the_stop_caused_is_no_failed_job(call, monkeypatch):
    s, alerts, later = program()
    if call == "close_attempt":
        s.ledger.record_attempt(FIRST, 1_000_000)  # a run that was cut off before: its second run closes it first
    real = getattr(s.ledger, call)
    with monkeypatch.context() as m:
        m.setattr(s.ledger, call, lambda *a: (turned(real) if s.lease._held else real)(*a))  # under the lease
        serve_once(s.tick, alerts)
    before = call == "close_attempt"  # a job that was cut off before runs last in its tick
    assert alerts == [] and later == [1] * before and s.lease._held == {}
    assert s.tick() == {FIRST: "ok", **({} if before else {SECOND: "ok"})}, "after the restart"


def test_a_stop_swallowed_by_the_alert_channel_starts_no_further_job():
    def broken(*_):
        raise OSError
    s, _, later = program(broken)
    sent = []

    def channel(kind, detail):
        try:
            sent.append((kind, detail["error"]))
            s.lease.acquire = broken  # a further job would be one more alert
            stop()
        except BaseException:
            raise OSError
    s._on_alert = channel
    serve_once(s.tick, channel)
    assert sent == [("job_failed", "OSError")] and later == [] and s.lease._held == {}
    assert not s.ledger.attempt_open(FIRST), "it had failed before the stop came"


# --- alerts ------------------------------------------------------------------------------------------------------
def stopping_channel(sent, turns):
    """An alert channel that swallows the stop, or turns it into an error of its own."""
    def channel(kind, detail):
        sent.append(kind)
        if turns:
            turned()()
        try:
            stop()
        except BaseException:
            pass
    return channel


@pytest.mark.parametrize("turns", [False, True])
def test_after_a_stop_no_further_missed_job_is_alerted_and_the_next_start_alerts_them_all(turns):
    s, alerts, _ = program()
    s._clock.t += 2 * DAY
    sent, alive = [], []
    s._on_alert, s._on_alive = stopping_channel(sent, turns), lambda *a: alive.append(a)
    serve_once(s.check_missed, Alerts())
    assert sent == ["run_missed"] and alive == []
    s._on_alert = alerts
    assert s.check_missed() == [FIRST, SECOND] and alerts.kinds() == ["run_missed"] * 2 and len(alive) == 1


@pytest.mark.parametrize("turns", [False, True])
def test_after_a_stop_a_job_alerts_no_further_and_the_next_start_alerts_on_all_it_finds(turns):
    results = ["mismatch"] * 3
    s, alerts, later = program(_findings(results)[0])
    sent = []
    s._on_alert = stopping_channel(sent, turns)
    serve_once(s.tick, alerts)
    assert sent == ["mismatch"] and alerts == [] and later == [] and s.lease._held == {}
    assert s.ledger.attempt_open(FIRST) and s.ledger.last_success(FIRST) is None
    s._on_alert = alerts
    assert s.tick() == {FIRST: "ok", SECOND: "ok"} and alerts.kinds("t1") == results


@pytest.mark.parametrize("turns", [False, True])
def test_a_stop_in_the_last_alert_of_a_check_gives_no_sign_of_life(turns):
    s, _, _ = program()
    s._clock.t += DAY
    s.ledger.record_success(SECOND, s._clock.t)
    alive, sent = [], []
    s._on_alert, s._on_alive = stopping_channel(sent, turns), lambda *a: alive.append(a)
    serve_once(s.check_missed, Alerts())
    assert sent == ["run_missed"] and alive == []


def test_an_alert_that_the_stop_broke_off_comes_again_also_when_it_was_the_last():
    s, alerts, _ = program(_findings(["mismatch"])[0])
    s._on_alert = stopping_channel([], True)
    serve_once(s.tick, alerts)
    s._on_alert = alerts
    assert s.tick()[FIRST] == "ok" and alerts.kinds("t1") == ["mismatch"]


def test_a_stop_swallowed_by_the_journal_writes_no_further_finding():
    s, alerts, _ = program(_findings(["matched"] * 3)[0])
    real, written = s.journal.append, []

    def append(*args):
        try:
            stop()
        except KeyboardInterrupt:
            pass
        written.append(1)
        return real(*args)
    s.journal.append = append
    serve_once(s.tick, alerts)
    assert written == [1] and alerts == [] and s.ledger.attempt_open(FIRST) and s.lease._held == {}


def test_a_job_cut_off_twice_is_reported_as_missed_and_alerts_on_its_findings_the_next_night():
    s, alerts, _ = program(_findings(["mismatch"] * 3)[0])
    s._clock.t += DAY  # enrolled the day before
    s._on_alert = stopping_channel([], False)
    serve_once(s.tick, alerts)
    serve_once(s.tick, alerts)
    s._on_alert = alerts
    assert s.tick() == {} and alerts == [], "no third run in one night"
    assert s.check_missed() == [FIRST] and alerts.kinds("t1") == ["run_missed"]
    s._clock.t += DAY
    assert s.tick()[FIRST] == "ok" and alerts.kinds("t1") == ["run_missed"] + ["mismatch"] * 3


# --- a real failure beside the stop --------------------------------------------------------------------------------
@pytest.mark.parametrize("where", ["close_attempt", "release", "the alert"])
def test_a_job_that_failed_before_the_stop_is_still_reported(where):
    def broken(_):
        raise OSError
    s, alerts, later = program(broken)

    def stopped(real):
        return lambda *a: (stop(), real(*a))[1]
    owner, name = {"close_attempt": (s.ledger, where), "release": (s.lease, where)}.get(where, (s, "_on_alert"))
    setattr(owner, name, stopped(getattr(owner, name)))
    serve_once(s.tick, alerts)
    assert [(k, d["error"]) for k, d in alerts] == [("job_failed", "OSError")] and later == []
    assert not s.ledger.attempt_open(FIRST) and s.lease._held == {}


@pytest.mark.parametrize("first", ["the job fails", "a stop in the journal", "a stop in the wait for the answer",
                                   "a stop that the ledger turns into its own error"])
def test_a_lease_that_cannot_be_given_back_is_reported_also_after_a_stop(first):
    """The stop waits while the lease is given back, so an error there is never its own."""
    go = threading.Event()

    def collect(_):
        if first == "the job fails":
            raise OSError
        if first == "a stop in the wait for the answer":
            unnoticed()
            go.wait(60)
        return []
    s, alerts, later = program(collect)
    if first == "a stop in the journal":
        s.journal.verify = lambda *_: stop()
    elif first == "a stop that the ledger turns into its own error":
        s.ledger.record_attempt = turned()

    def release(*_):
        if first == "the job fails":
            stop()
        try:
            raise TimeoutError
        except TimeoutError:
            raise ConnectionError
    s.lease.release = release
    try:
        serve_once(s.tick, alerts)
    finally:
        go.set()
    assert [(k, d["tenant_id"], d["error"]) for k, d in alerts] == [("job_failed", "t1", "ConnectionError")]
    assert later == [] and s.ledger.last_success(FIRST) is None


def test_a_step_that_failed_before_the_stop_is_still_reported():
    alerts = Alerts()

    def step():
        raise OSError

    def channel(kind, detail):
        stop()
        alerts(kind, detail)
    serve_once(step, channel)
    assert alerts == [("host_step_failed", {"error": "OSError"})]


def test_a_failure_after_a_stop_that_a_store_swallowed_is_still_reported():
    """The error does not come from the stop, so it is a failure of its own."""
    s, alerts, later = program()

    def verify(*_):
        try:
            stop()
        except KeyboardInterrupt:
            pass
        raise OSError
    s.journal.verify = verify
    serve_once(s.tick, alerts)
    assert [(k, d["error"]) for k, d in alerts] == [("job_failed", "OSError")] and later == []


# --- a call under way ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("where", ["journal", "alert channel"])
def test_a_stop_interrupts_the_call_under_way(where):
    def slow(*_):
        stop()
        time.sleep(LONG)
    s, alerts, later = program(_findings(["mismatch"])[0])
    if where == "journal":
        s.journal.verify = slow
    else:
        s._on_alert = slow
    began = time.monotonic()
    serve_once(s.tick, alerts)
    assert time.monotonic() - began < LONG / 2
    assert alerts == [] and later == [] and s.lease._held == {} and s.ledger.attempt_open(FIRST)


# --- the lease ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", SIGNALS)
@pytest.mark.parametrize("call", ["acquire", "release"])
def test_a_stop_while_the_lease_is_taken_or_given_back_leaves_it_free(call, name):
    s, alerts, later = program()
    real = getattr(s.lease, call)

    def stopped(*args):
        if call == "release":
            signal.raise_signal(name)  # before the store has done it
        token = real(*args)
        signal.raise_signal(name)  # after the store has done it, before the caller has the token
        return token
    setattr(s.lease, call, stopped)
    serve_once(s.tick, alerts)
    assert s.lease._held == {} and later == [] and alerts == []
    assert (s.ledger.last_attempt(FIRST) is None) == (call == "acquire"), "stopped before it began: no attempt"
    assert (s.ledger.last_success(FIRST) is not None) == (call == "release"), "done before the stop: done"


# --- more than one signal, and after the stop ----------------------------------------------------------------------
@pytest.mark.parametrize("second", SIGNALS)
@pytest.mark.parametrize("first", SIGNALS)
def test_a_second_signal_of_either_kind_does_not_cut_off_the_cleaning_up(first, second):
    cleaned, before = [], [signal.getsignal(s) for s in SIGNALS]

    def step():
        try:
            signal.raise_signal(first)
        finally:
            signal.raise_signal(second)
            cleaned.append(1)
    serve_once(step, Alerts())
    assert cleaned == [1] and [signal.getsignal(s) for s in SIGNALS] == before


def test_after_a_stop_the_same_process_can_run_the_checks_again():
    s, alerts, later = program()
    serve_once(stop, alerts)
    assert s.tick() == {FIRST: "ok", SECOND: "ok"} and later == [1]
    serve_once(stop, alerts)


def test_an_interrupt_that_the_shell_ignores_stays_ignored():
    """A shell starts a background program with SIGINT ignored, so that Ctrl-C does not reach it."""
    before, seen = signal.signal(signal.SIGINT, signal.SIG_IGN), []

    def step():
        signal.raise_signal(signal.SIGINT)
        seen.append(1)
        stop()
    try:
        serve_once(step, Alerts())
        assert seen == [1] and signal.getsignal(signal.SIGINT) is signal.SIG_IGN
    finally:
        signal.signal(signal.SIGINT, before)


def test_outside_the_main_thread_it_refuses_and_changes_nothing():
    got = []

    def other():
        try:
            host.serve(lambda: got.append("step"), Alerts())
        except ValueError:
            got.append((host.STOP.asked, host.STOP.held))
    host.STOP.asked = host.STOP.held = True  # as if the main thread were in a lease call with a stop waiting
    try:
        t = threading.Thread(target=other)
        t.start()
        t.join(30)
    finally:
        host.STOP.asked = host.STOP.held = False
    assert got == [(True, True)]
