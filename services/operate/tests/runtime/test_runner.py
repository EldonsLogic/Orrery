"""OPR-013 (ADR-0173, Proposed): the process that calls the tick, with real signals in a process of its own."""
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from runtime import runner as R
from runtime.schedule import Principal
from runtime.schedule_store import ScheduleStore
from schedule_state import in_flight, rows
from schedule_worker import scheduler
from test_schedule import OWNER, SPEC

HERE = Path(__file__).resolve().parent
OTHER = Principal("t_beta", "u_9", ("sales",))
WAIT = 20


@pytest.fixture
def store(tmp_path):
    """Company A's agent comes first, company B's second; both are due now."""
    path = tmp_path / "s.db"
    ScheduleStore.create(path)
    s = scheduler(ScheduleStore(path), time.time, [])
    for who in (OWNER, OTHER):
        s.create(who, **SPEC | {"start_at": int(time.time())})
    return path


class Process:
    def __init__(self, *args):
        env = os.environ | {"PYTHONPATH": os.pathsep.join([str(HERE), str(HERE.parents[1])])}
        self.p = subprocess.Popen([sys.executable, str(HERE / "runner_process.py"), *map(str, args)], text=True, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.lines, self.seen = queue.Queue(), []
        threading.Thread(target=lambda: [self.lines.put(json.loads(x)) for x in self.p.stdout], daemon=True).start()

    def until(self, *start):
        """Reads on until a line that begins like this; it fails when none comes in time."""
        end = time.monotonic() + WAIT
        while self.seen[-1:] == [] or self.seen[-1][:len(start)] != list(start):
            self.seen.append(self.lines.get(timeout=max(0.1, end - time.monotonic())))
        return self.seen[-1]

    def end(self):
        code = self.p.wait(WAIT)
        time.sleep(0.2)
        while not self.lines.empty():
            self.seen.append(self.lines.get())
        return code

    def told(self, what):
        return [x[1:] for x in self.seen if x[0] == what]


@pytest.fixture
def start(store):
    began = []

    def go(*args):
        began.append(Process(store, *args))
        return began[-1]
    yield go
    for one in began:
        one.p.kill()
        one.p.wait()


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_it_runs_what_is_due_and_stops_when_it_is_told_to(start, signum):
    p = start("works")
    p.until("tick")
    p.until("tick")
    p.p.send_signal(signum)
    assert p.end() == 0
    assert p.told("run") == [["t_acme", "completed", "", 1], ["t_beta", "completed", "", 1]] and p.told("alert") == []


def test_at_a_stop_the_open_run_may_finish_and_no_other_starts(start, store):
    p = start("takes a moment")
    p.until("agent", "t_acme")
    p.p.send_signal(signal.SIGTERM)
    assert p.end() == 0 and p.told("agent") == [["t_acme"]] and p.told("run") == [["t_acme", "completed", "", 1]]
    p = start("works")                                                # the one that was not started is still due
    p.until("tick")
    assert p.told("run") == [["t_beta", "completed", "", 1]]


def test_at_a_stop_a_run_that_takes_too_long_is_cut_off_and_settled(start, store):
    p = start("sleeps", 0.3)
    p.until("agent", "t_acme")
    p.p.send_signal(signal.SIGTERM)
    assert p.end() == 0 and p.told("event")[-1] == ["agent.run_failed", "t_acme", "interrupted"]
    s = scheduler(ScheduleStore(store), time.time, [])
    assert in_flight(s) == set() and rows(s, "SELECT max(fails) FROM schedule") == [(0,)], "not held against the agent"


@pytest.mark.parametrize("what,first", [("works", ("keeps", "t_acme")), ("hangs after another one", ("agent", "t_beta"))])
def test_finished_drafts_that_a_stop_leaves_behind_are_in_the_audit(start, what, first):
    """Keeping them takes too long for the time a stop has: when it comes meanwhile, and when it cuts off a run first."""
    p = start(what, 0.3, 660, "works", 60)
    p.until(*first)
    p.p.send_signal(signal.SIGTERM)
    assert p.end() == 0 and p.told("run") == [], "it ends in order, and nobody has to end it"
    cut = [tenant for kind, tenant, detail in p.told("event") if (kind, detail) == ("agent.run_failed", "interrupted")]
    assert sorted(cut) == ["t_acme", "t_beta"]


@pytest.mark.parametrize("what", ["hangs", "sleeps"])
def test_an_agent_that_hangs_ends_the_process_and_the_next_one_runs_the_others(start, store, what):
    p = start(what, 6, 2)
    p.until("agent", "t_acme")
    assert p.end() == R.HUNG
    [[name, company, schedule]] = p.told("alert")
    assert (name, company) == ("scheduler_hung", "t_acme") and schedule.startswith("sch_") and p.told("run") == []
    p = start(what, 6, 5)
    p.until("tick")
    assert p.told("run") == [["t_beta", "completed", "", 1]], "company B goes on, and the slot that hung is over"


def test_what_another_company_had_finished_before_the_hang_is_handed_over(start):
    p = start("hangs after another one", 6, 2)
    assert p.until("agent", "t_beta") and p.end() == R.HUNG
    assert p.told("run") == [["t_acme", "completed", "", 1]] and [a[1] for a in p.told("alert")] == ["t_beta"]


def test_a_run_that_goes_on_after_its_time_is_a_hang_although_it_asks_for_the_time(start):
    p = start("goes on after its time", 6, 2)
    p.until("agent", "t_acme")
    assert p.end() == R.HUNG and [a[1] for a in p.told("alert")] == ["t_acme"]


def test_alerting_that_hangs_does_not_keep_a_hung_program_alive(start):
    p = start("hangs", 6, 2, "hangs")
    p.until("agent", "t_acme")
    assert p.end() == R.HUNG and [a[1] for a in p.told("alert")] == ["t_acme"]


def test_an_agent_that_takes_every_signal_for_itself_is_ended_with_its_process(start, store):
    p = start("swallows every signal", 6, 2)
    p.until("agent", "t_acme")
    assert p.end() == R.HUNG and p.told("ends") == []
    s = scheduler(ScheduleStore(store), time.time, [])
    assert len(in_flight(s)) == 1, "nobody settled it: it is told as lost and costs its whole hold"
    p = start("works")
    p.until("tick")
    assert p.told("run") == [["t_beta", "completed", "", 1]]


def test_an_agent_that_never_lets_another_thread_run_is_ended_with_its_process(start):
    p = start("never lets another thread run", 6, 2)
    p.until("agent", "t_acme")
    assert p.end() == 1, "not even the watchdog had a turn"
    p = start("works")
    p.until("tick")
    assert p.told("run") == [["t_beta", "completed", "", 1]]


# -- without a process of its own --------------------------------------------------------------------------------------
class Host:
    def __init__(self, steps):
        self.steps, self.ticks, self.trouble, self.stopped = steps, 0, None, False

    def tick(self):
        self.ticks += 1
        step = self.steps(self.ticks)
        if isinstance(step, Exception):
            raise step
        self.trouble = step

    def announce_stop(self):
        self.stopped = True

    def open_runs(self):
        return ()


def run(steps, wall=time.time, ticks=20, on_alert=None):
    """The runner in this process, until the host was asked `ticks` times or the machine's clock was."""
    asked, alerts = [], []

    def machine():
        asked.append(1)
        if len(asked) == ticks:
            os.kill(os.getpid(), signal.SIGTERM)
        return wall()
    host = Host(steps)
    before = signal.getsignal(signal.SIGTERM)
    code = R.Runner(host, R.SteadyClock(machine), on_alert or (lambda *a: alerts.append(a)), every_s=0.01).run()
    assert code == 0 and host.stopped and signal.getsignal(signal.SIGTERM) is before
    return host, alerts


def test_a_program_that_works_for_long_is_no_hang_and_one_that_waits_for_something_outside_a_run_is():
    alerts = []

    def runs(tick):
        host, asked = Host(tick), []

        def machine():
            asked.append(1)
            if len(asked) == 70:
                os.kill(os.getpid(), signal.SIGTERM)
            return time.time()
        return R.Runner(host, R.SteadyClock(machine), lambda *a: alerts.append(a), every_s=0.05, hung_after_s=2.0,
                        cut_s=0.4, hung_cut_s=WAIT).run()
    assert runs(lambda n: None) == 0 and alerts == [], "at least 3.5 seconds, well over the limit"
    assert runs(lambda n: time.sleep(WAIT)) == R.HUNG and alerts == [("scheduler_hung", None, None)]


def test_a_tick_that_fails_does_not_end_the_program_and_is_told_ever_less_often():
    host, alerts = run(lambda n: OSError("x") if n < 18 else None)
    assert host.ticks == 20 and alerts == [("scheduler_stands_still_tick_failed", None, None)] * 3, "after 4, 8 and 16"


def test_a_scheduler_that_cannot_start_a_tick_is_told():
    host, alerts = run(lambda n: "platform_unavailable" if n % 5 else None)
    assert alerts == [("scheduler_stands_still_platform_unavailable", None, None)] * 4, "each time anew after a good tick"


@pytest.mark.parametrize("lasting", [False, None, "no answer"])
def test_a_host_without_a_lasting_store_is_refused_at_the_start(lasting):
    """It would run none of the saved schedules, spend every budget anew after each start, and say nothing. A program that
    takes it all the same ends at its first tick, so that this test ends too."""
    host, alerts = Host(lambda n: os.kill(os.getpid(), signal.SIGTERM)), []
    if lasting != "no answer":
        host.lasting = lasting
    assert R.main(lambda clock, on_alert: host, lambda *a: alerts.append(a)) == R.NO_STORE
    assert host.ticks == 0 and alerts == [("store_does_not_last", None, None)]


def test_nothing_runs_while_the_machines_clock_was_set():
    times = iter([1000, 9000, 1000, 9000, 1000, 9000, 1000, 9000, 1000, 1000, 1000])
    host, alerts = run(lambda n: None, wall=lambda: next(times), ticks=11)
    assert host.ticks == 7 and alerts == [("clock_was_set", None, None)] * 4, "every wrong reading costs one tick"
    host, alerts = run(lambda n: None, wall=lambda: float("nan"), ticks=9)
    stands = ("scheduler_stands_still_clock_differs", None, None)
    assert host.ticks == 0 and alerts == [("clock_was_set", None, None), stands, stands]


def test_a_time_that_moves_away_little_by_little_is_told_and_holds_nothing_back():
    looks, start = iter(range(1000)), time.time()
    host, alerts = run(lambda n: None, wall=lambda: time.time() + 1.5 * next(looks), ticks=45)
    assert time.time() - start < 30 and host.ticks == 45 and alerts == [("clock_drifts", None, None)]


def test_a_tick_that_is_refused_because_the_program_stops_is_no_trouble():
    """The signal comes after the third tick in trouble, between the look at the clock and the fourth tick."""
    host, alerts = run(lambda n: "platform_unavailable", ticks=R.TROUBLE_AFTER)
    assert host.ticks == R.TROUBLE_AFTER and alerts == []


def test_an_alert_hook_that_fails_stops_nothing():
    host, _ = run(lambda n: OSError("x"), on_alert=lambda *a: 1 / 0)
    assert host.ticks == 20


def test_the_times_fit_what_a_supervisor_gives():
    assert R.STOP_S < 10, "a container is killed 10 seconds after it was told to stop"
    assert R.HUNG_AFTER_S > R.MAX_RUN_S, "a run may take its whole time"
    assert R.HUNG_AFTER_S + R.HUNG_CUT_S < R.MAX_RUN_S + R.LOST_AFTER_S, "it is over before others take it for lost"
