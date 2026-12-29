"""The process that calls the tick (OPR-013, ADR-0173 Proposed).

`main(build)` is the whole program of a deployment: `build(clock, on_alert)` connects the real stores and gives the host,
`Runner` calls its `tick` until the program is told to stop. The supervisor of the machine starts it again whenever it
ends, and gives it at least STOP_S seconds between SIGTERM and killing it.

A stop: no further run starts, and the open one may finish within GRACE_S; then it is cut off, which is not held against
its agent. The runs of that tick that had finished are handed over before the program ends. What is not handed over
LAST_S before CUT_S is over is lost: it is audited as `agent.run_failed` with the detail `interrupted`, and its owner is
told that the run did not finish. Nothing is written for a company whose audit gives no answer.

A hang: one run is open for HUNG_AFTER_S, or nobody has asked for the time for as long, so the program is stuck in an
agent or in something it asked. The watchdog says so and ends it in the same way, with HUNG_CUT_S for what had finished,
and the agents of every other company go on in the next process. The slot that hung does not run again (ADR-0167 item 5).
A program that does not end when it is told to is ended here, and then nothing more is written."""
from __future__ import annotations

import faulthandler
import logging
import os
import signal
import sys
import threading
import time

from .schedule import LOST_AFTER_S, MAX_RUN_S
from .steady_clock import SteadyClock

log = logging.getLogger("schedule")
EVERY_S = 15.0                          # between two ticks; the shortest cadence is 300 s
GRACE_S, CUT_S = 6.0, 2.0               # for the open run after a stop; then for what is left to do once it is cut off
LAST_S = 0.5                            # of these: to audit what could not be handed over
STOP_S = GRACE_S + CUT_S + 1.0          # inside the 10 s that a container gets by default
HUNG_AFTER_S = MAX_RUN_S + LOST_AFTER_S / 5      # a run may take its whole time and be settled
HUNG_CUT_S = 30.0                       # as CUT_S, after a hang: no supervisor is waiting then
TROUBLE_AFTER = 4                       # ticks in a row that could not start: a minute
HUNG = 75                               # exit code: temporary, start me again
NO_STORE = 78                           # exit code: set up wrongly, starting again does not help


class Runner:
    """`host` has `tick()`, `announce_stop()`, `open_runs()`, which gives (company, schedule) of the runs open here, and
    `trouble`, the code of why the last tick could not start or None. `on_alert(name, company, schedule)` is for our own
    alerting and must not block. For the main thread: Python hands signals to no other."""

    def __init__(self, host, clock: SteadyClock, on_alert=None, *, every_s=EVERY_S, hung_after_s=HUNG_AFTER_S,
                 grace_s=GRACE_S, cut_s=CUT_S, hung_cut_s=HUNG_CUT_S):
        self._host, self._clock, self._on_alert, self._every = host, clock, on_alert, every_s
        self._hung_after, self._grace, self._cut_s, self._hung_cut_s = hung_after_s, grace_s, cut_s, hung_cut_s
        self._stop_at = None                # when the stop was asked for
        self._cut = False                   # the next signal ends what is running
        self._code, self._failed = 0, 0

    def run(self) -> int:
        """Until a stop. The exit code."""
        old = {s: signal.signal(s, self._on_signal) for s in (signal.SIGTERM, signal.SIGINT)}
        over = threading.Event()
        threading.Thread(target=self._watch, args=(threading.get_ident(), over), name="watchdog", daemon=True).start()
        try:
            while self._stop_at is None:
                self._once()
                self._wait()
        except SystemExit:                  # cut off
            pass
        finally:
            over.set()
            for s, handler in old.items():
                signal.signal(s, handler)
        return self._code

    def _once(self) -> None:
        if not self._clock.agree():
            if not self._failed:
                self._alert("clock_was_set")
            return self._trouble("clock_differs")
        if self._clock.drifted:
            self._alert("clock_drifts")
        try:
            self._host.tick()
            self._trouble(self._host.trouble)
        except Exception as exc:            # a defect of ours: the next tick tries again, and somebody is told
            log.error("a tick failed: %s", type(exc).__name__)
            self._trouble("tick_failed")

    def _trouble(self, code) -> None:
        if self._stop_at is not None:       # the tick was refused, or cut off, because the program is stopping
            return
        self._failed = self._failed + 1 if code else 0
        if self._failed and self._failed % TROUBLE_AFTER == 0 and (self._failed // TROUBLE_AFTER).bit_count() == 1:
            self._alert(f"scheduler_stands_still_{code}")         # after 1, 2, 4, 8 ... minutes

    def _wait(self) -> None:
        until = self._clock.steady() + self._every
        while self._stop_at is None and (left := until - self._clock.steady()) > 0:
            time.sleep(min(left, 0.2))      # a signal does not end a sleep, and an Event may not be set by a handler
        self._clock()                       # waiting is no hang

    def _on_signal(self, signum, frame) -> None:
        """In the main thread, between two steps of whatever runs. It takes no lock."""
        self._host.announce_stop()
        if self._stop_at is None:
            self._stop_at = self._clock.steady()
        if self._cut:
            raise SystemExit(self._code)

    def _watch(self, main: int, over: threading.Event) -> None:
        """Until the program is over, stuck, or stopped for longer than its grace; then it is cut off, and if even that
        does not end it in time, it ends here. Nothing in this thread waits for anything without a limit."""
        runs, since = (), 0.0
        while True:
            # A timer that needs no interpreter, for code that never lets this thread run: it ends the program with 1.
            faulthandler.dump_traceback_later(self._hung_after + self._hung_cut_s, exit=True, file=sys.__stderr__)
            if over.wait(min(0.5, self._cut_s / 4)):
                return faulthandler.cancel_dump_traceback_later()
            now, open_ = self._clock.steady(), self._host.open_runs()
            if open_ != runs:
                runs, since = open_, now
            if now - self._clock.last_read > self._hung_after or runs and now - since > self._hung_after:
                self._code = HUNG
                break
            if self._stop_at is not None and now - self._stop_at > self._grace:
                break
        self._cut, cut_s = True, self._hung_cut_s if self._code == HUNG else self._cut_s
        if self._code == HUNG:
            telling = threading.Thread(target=self._tell_hung, args=(runs,), daemon=True)
            telling.start()
            telling.join(self._cut_s)       # alerting may hang as well
        last = min(LAST_S, cut_s / 2)
        for left in (cut_s - last, last):   # the first signal ends the open run, the second what is still handed over
            if not over.is_set():           # afterwards the old handlers are back
                signal.pthread_kill(main, signal.SIGTERM)
            if over.wait(left):
                return
        log.error("the program did not end when it was told to; it ends here")
        os._exit(HUNG)

    def _tell_hung(self, runs: tuple) -> None:
        for company, schedule in runs or ((None, None),):
            self._alert("scheduler_hung", company, schedule)

    def _alert(self, name: str, company=None, schedule=None) -> None:
        log.error("scheduler alert name=%s tenant=%s schedule=%s", name, company, schedule)
        if self._on_alert is not None:
            try:
                self._on_alert(name, company, schedule)
            except Exception as exc:
                log.error("scheduler alert hook failed: %s", type(exc).__name__)


def main(build, on_alert=None, **times) -> int:
    clock = SteadyClock()
    host = build(clock=clock, on_alert=on_alert)
    runner = Runner(host, clock, on_alert, **times)
    if getattr(host, "lasting", None) is not True:                # it would forget every schedule and all that was spent
        runner._alert("store_does_not_last")
        return NO_STORE
    return runner.run()
