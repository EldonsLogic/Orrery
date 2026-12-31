"""The program around the checks (record-ownership.md 4.5, PLT-038). One process runs one step over and over: `tick` of
the nightly scheduler, `tick` of the hourly R-OUTBOX scheduler below, or `check_missed` of either one. So a night that
takes long never holds up the hourly check, and a watch goes on while its scheduler is down.

Not built here: the real stores behind the ports (journal, approvals, lease, run ledger), the alert channel and the
place where the processes run, the watch for missed runs among them. Plan row GTM-006 (the first pilot) holds them."""
from __future__ import annotations

import signal
import threading
import time
from typing import Callable, Iterable, Mapping

from .outbox_check import MODULE, OutboxSource, SequenceSource, enrol
from .reconcile import Approvals, Journal, ReconcileError
from .scheduler import HOUR, Lease, RunLedger, ScheduleConfig, Scheduler, _key_ok
from .stop import SLICE_SECONDS, STOP

STEP_SECONDS = 300  # a job is due once per slot, and a job refused or cut off is tried again at the next step


def outbox_scheduler(tenants: Mapping[str, Iterable[OutboxSource]], events: SequenceSource, journal: Journal,
                     approvals: Approvals, lease: Lease, ledger: RunLedger, on_alert: Callable[[str, dict], None],
                     clock: Callable[[], int], on_alive: Callable[[str, int], None] = lambda what, at: None,
                     cadence_seconds: int = HOUR) -> Scheduler:
    """R-OUTBOX for the outboxes of each tenant: every hour before the first customer, `24 * HOUR` until then (section 8
    point 11 (b)). Its run ledger holds no other job, because `check_missed` holds every job of a ledger to one cadence.
    A tenant that comes later is added with `enrol` or at the next start."""
    if not all(_key_ok(key) and key[2] == MODULE for key in ledger.keys()):
        raise ReconcileError("R-OUTBOX needs a run ledger of its own")
    config = ScheduleConfig(cadence_seconds=cadence_seconds, lease_ttl_seconds=HOUR // 2)
    scheduler = Scheduler(config, journal, approvals, lease, ledger, on_alert, clock, on_alive)
    for tenant_id, sources in tenants.items():
        enrol(scheduler, tenant_id, sources, events)
    return scheduler


def serve(step: Callable[[], object], on_alert: Callable[[str, dict], None],
          wait_seconds: float = STEP_SECONDS) -> None:
    """Run `step` until SIGTERM or Ctrl-C, then return. Both stop it the same way: the run that goes on frees its lease
    and its job runs once more after the restart (`Scheduler`, "cut off"). It returns within about `SLICE_SECONDS`, or
    once the calls that a stop waits for have ended: up to three in a row, `close_attempt`, `release` and the alert of a
    failure (`stop.py`). It cannot cut them off, so the stores and the alert channel give up by themselves. A step that
    fails is an alert, and the next one still runs. Call it in the main thread: Python hands signals to no other."""
    if threading.current_thread() is not threading.main_thread():
        raise ValueError("serve runs in the main thread only")
    before = {signal.SIGTERM: signal.getsignal(signal.SIGTERM)}
    if signal.getsignal(signal.SIGINT) is not signal.SIG_IGN:  # a shell's background program: Ctrl-C is not for it
        before[signal.SIGINT] = signal.getsignal(signal.SIGINT)
    STOP.asked = STOP.held = False
    try:
        for name in before:
            signal.signal(name, STOP.handler)
        while True:
            try:
                step()
            except Exception as exc:
                STOP.held = True
                try:
                    if not STOP.caused(exc):
                        on_alert("host_step_failed", {"error": type(exc).__name__})
                except Exception:
                    pass  # the sign of life that stays away tells it (`check_missed`)
                finally:
                    STOP.held = False
            STOP.check()
            left = wait_seconds
            while left > 0:
                time.sleep(min(left, SLICE_SECONDS))
                STOP.check()
                left -= SLICE_SECONDS
    except KeyboardInterrupt:
        pass
    finally:
        STOP.held = True
        for name, handler in before.items():
            signal.signal(name, handler)
        STOP.asked = STOP.held = False
