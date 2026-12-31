"""PLT-038: a stop signal is never lost. Each test puts the signal into one gap on purpose and runs the host for real.
Made-up data; the stores are fakes."""
import signal
import threading
import time

import pytest

from test_scheduler import Alerts, Clock, sc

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


@pytest.mark.parametrize("where", ["collector", "ledger", "between two steps"])
def test_a_stop_that_does_not_wake_the_wait_still_ends_the_host_soon(where):
    go = threading.Event()

    def hangs(*_):
        unnoticed()
        go.wait(60)
        return []
    s, alerts, later = program(hangs, collector_limit_seconds=LONG, missed_check_limit_seconds=LONG)
    step = {"collector": s.tick, "ledger": s.check_missed,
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


@pytest.mark.parametrize("where", ["the wait for the answer", "the start of the thread"])
def test_a_stop_that_turns_into_another_error_is_still_a_stop(where, monkeypatch):
    go = threading.Event()
    s, alerts, later = program(lambda ctx: go.wait(60) and [])

    class Thread(threading.Thread):
        def start(self):
            super().start()
            started = threading.Condition(threading.Lock())  # what `start` itself waits on
            stopped_with_the_lock_given_back(started)
            with started:
                started.wait(0)
    if where == "the start of the thread":
        monkeypatch.setattr(sc.threading, "Thread", Thread)
    else:
        stopped_with_the_lock_given_back(s._turn)
    try:
        serve_once(s.tick, alerts)
    finally:
        go.set()
    assert later == [] and alerts == [] and s.lease._held == {}
    assert s.ledger.attempt_open(FIRST) and s.ledger.last_success(FIRST) is None, "cut off, neither failed nor done"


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
