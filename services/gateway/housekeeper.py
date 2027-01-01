"""The budget housekeeper (PLT-011 slice D, ADR-0138 decision 4): keeps each budget store clean on a schedule inside
the gateway process, and raises an alarm when something it owes or has due grows old.

Per store and pass, each step on its own, so one that fails never skips the next: `settle_all()` (writes down the
charges this process kept and replays the due charges of every tenant of the store, with their own operation ids, so
the due commit of a tenant whose replay went through in that pass lands before the sweep could charge its hold's
estimate), then `sweep()` (tries once to write down each
release this process kept and charges nothing in a pass that leaves one kept, unless each kept release failed in three
counted sweeps of its own, then retries written-down ones, prunes,
ends holds past their TTL and charges sent ones their estimate, each charge owing its alert), then `router.deliver_owed(store)` for every tenant of the store, then `backlog()` for the
alarm. It is off until it is configured and started: every value has to be given, and nothing runs before `start()`.
It never raises into the gateway, and no call waits for it or for an outage it meets (a call may wait only for the
sweep's short layer locks, as for any sweep): one daemon thread per store, so one region's outage or hanging alert sink
never delays another region. Each step backs off on its own: one that failed is tried again later, waiting twice as
long after each failure in a row up to `max_backoff_s`, while the other steps keep their interval. A watcher thread
raises the alarm when a step runs too long (a sink that hangs) or a store's thread has ended without `stop()`. Several gateway processes may run it at once: the
store's own locks and claims make every charge land once; owed items are sent at least once, as on every path (README,
"Budget housekeeper"). Logs carry ids, ages, counts and error class names only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
import math
import threading
import time
from typing import Callable, Mapping

from .budget_store import Backlog, BudgetStore, OldestItem

_log = logging.getLogger(__name__)
STEPS = ("settle", "sweep", "deliver", "backlog")
# Bounds of the two waits (seconds): a pass at most once a second and at least once an hour, a failed step's wait at
# most a day (a longer wait is no schedule, and a far too long one would end the threads).
_MIN_INTERVAL_S, _MAX_INTERVAL_S, _MAX_BACKOFF_S = 1.0, 3600.0, 86400.0


@dataclass(frozen=True)
class HousekeeperConfig:
    """Every value is required; none is chosen here. Seconds unless the name says otherwise.

    `interval_s`: between passes of one store. `owed_alarm_s`: an owed event or alert older than this raises the
    alarm. `release_alarm_s`: so does a written-down release still due. `charge_alarm_s`: so does an unsettled charge
    still due, the charge or its usage event (one that waits for an administrator too). `stale_alarm_s`: so does a
    step that has not succeeded for longer than this. `settle_limit`: tenants whose due charges are replayed per pass
    and store (1 to 1000). `delivery_limit`: owed items sent per pass and store. `delivery_deadline_s`: no new
    item is claimed after this many seconds of a pass (a send that hangs is bounded only by the sink's own timeout,
    which must stay well under the store's `owed_lease_s`). `max_backoff_s`: the longest wait of a step after it failed
    (each step backs off on its own). `interval_s` is 1 to 3600 and `max_backoff_s` from `interval_s` to 86400."""

    interval_s: float
    owed_alarm_s: float
    release_alarm_s: float
    stale_alarm_s: float
    delivery_limit: int
    delivery_deadline_s: float
    max_backoff_s: float
    charge_alarm_s: float
    settle_limit: int

    def __post_init__(self) -> None:
        for name in ("interval_s", "owed_alarm_s", "release_alarm_s", "stale_alarm_s", "delivery_deadline_s",
                     "max_backoff_s", "charge_alarm_s"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a positive number of seconds")
        if isinstance(self.delivery_limit, bool) or not isinstance(self.delivery_limit, int) or not (
                1 <= self.delivery_limit <= 10_000):
            raise ValueError("delivery_limit must be a whole number from 1 to 10000")
        if isinstance(self.settle_limit, bool) or not isinstance(self.settle_limit, int) or not (
                1 <= self.settle_limit <= 1000):
            raise ValueError("settle_limit must be a whole number from 1 to 1000")
        if not _MIN_INTERVAL_S <= self.interval_s <= _MAX_INTERVAL_S:
            raise ValueError(f"interval_s must be from {_MIN_INTERVAL_S:g} to {_MAX_INTERVAL_S:g} seconds")
        if not self.interval_s <= self.max_backoff_s <= _MAX_BACKOFF_S:
            raise ValueError(f"max_backoff_s must be from interval_s to {_MAX_BACKOFF_S:g} seconds")


@dataclass
class _State:
    last_ok: dict[str, float]
    failures: dict[str, int] = field(default_factory=lambda: dict.fromkeys(STEPS, 0))  # in a row, per step
    retry_at: dict[str, float] = field(default_factory=lambda: dict.fromkeys(STEPS, 0.0))  # a failed step's next try
    running: str | None = None  # the step now running and since when, for the watcher (a sink that hangs)
    running_since: float = 0.0


class BudgetHousekeeper:
    """Runs the housekeeping of every budget store of `router` (its regional stores, as configured there).

    `run_once(region)` is one pass of every step of one store and returns the steps that failed; `run_due(region)` is
    the scheduled pass (a step that failed waits its own backoff); `start()` runs `run_due` every `interval_s` until
    `stop()`. Close the stores only after `stop()` answered True."""

    def __init__(self, router: object, config: HousekeeperConfig, *,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if not isinstance(config, HousekeeperConfig):
            raise ValueError("the budget housekeeper needs a HousekeeperConfig")
        stores = getattr(router, "budget_stores", None)
        stores = getattr(stores, "stores", None)
        if not isinstance(stores, Mapping) or not stores or not all(
                isinstance(s, BudgetStore) for s in stores.values()):
            raise ValueError("the budget housekeeper needs a router with budget stores")
        self._router = router
        self._stores: dict[str, BudgetStore] = dict(stores)
        self._config = config
        self._clock = clock
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._regions: dict[str, threading.Thread] = {}  # each store's thread, for the watcher
        self._watcher: threading.Thread | None = None
        self._state = self._fresh_state()

    def _fresh_state(self) -> dict[str, _State]:
        now = self._clock()
        return {region: _State({step: now for step in STEPS}) for region in self._stores}

    def run_once(self, region: str) -> tuple[str, ...]:
        """One pass of every step of one store, backing off or not. Never raises; returns the steps that failed (each
        logged once, class name only). After `stop()` it runs no further step until `start()`."""
        return self._run(region, STEPS)

    def run_due(self, region: str) -> tuple[str, ...]:
        """The scheduled pass: every step that has not failed, and a failed one once its own wait is over (the other
        steps keep their interval). Never raises; returns the steps that failed."""
        state, now = self._state[region], self._clock()
        return self._run(region, tuple(s for s in STEPS if not state.failures[s] or now >= state.retry_at[s]))

    def _run(self, region: str, steps: tuple[str, ...]) -> tuple[str, ...]:
        store, state, cfg = self._stores[region], self._state[region], self._config
        failed: list[str] = []
        for step in steps:
            if self._stop.is_set():  # stop() ends a pass after its current step
                break
            state.running_since, state.running = self._clock(), step
            try:
                if step == "settle":
                    store.settle_all(cfg.settle_limit)
                elif step == "sweep":
                    store.sweep()
                elif step == "deliver":
                    self._router.deliver_owed(store, None, limit=cfg.delivery_limit,
                                              deadline_s=cfg.delivery_deadline_s)
                else:
                    self._alarm(region, store.backlog())
            except Exception as exc:
                failed.append(step)
                state.failures[step] += 1
                state.retry_at[step] = self._clock() + self.next_wait(region, step)  # from its failure
                _log.warning("budget housekeeping step failed: region=%s step=%s error=%s", region, step,
                             type(exc).__name__)
            else:
                state.last_ok[step] = self._clock()
                state.failures[step] = 0
            finally:
                state.running = None
        try:  # every pass, from memory: also while the database is out and a step waits out its backoff
            self._refused_alarm(region, *store.refused_charges())
        except Exception as exc:
            _log.warning("budget housekeeping refused-charge read failed: region=%s error=%s", region,
                         type(exc).__name__)
        now = self._clock()
        for step in STEPS:  # every pass while it fails, also a pass in which it waits out its backoff
            since = now - state.last_ok[step]
            if state.failures[step] and since > cfg.stale_alarm_s:
                _log.error("budget housekeeping alarm: step failing: region=%s step=%s since_s=%d", region, step,
                           since)
        return tuple(failed)

    def _alarm(self, region: str, backlog: Backlog) -> None:
        cfg = self._config
        owed, release, charge = backlog.oldest_owed, backlog.oldest_release, backlog.oldest_charge
        if owed is not None and owed.age_s > cfg.owed_alarm_s:
            _log.error("budget housekeeping alarm: owed item old: region=%s owed_id=%s kind=%s tenant=%s age_s=%d "
                       "owed=%d", region, owed.item_id, owed.kind, owed.tenant_id, owed.age_s, backlog.owed)
        if release is not None and release.age_s > cfg.release_alarm_s:
            _log.error("budget housekeeping alarm: release due old: region=%s op=%s hold=%s tenant=%s age_s=%d due=%d",
                       region, release.item_id, release.hold_id, release.tenant_id, release.age_s,
                       backlog.releases_due)
        if charge is not None and charge.age_s > cfg.charge_alarm_s:
            _log.error("budget housekeeping alarm: charge due old: region=%s charge=%s tenant=%s stage=%s age_s=%d "
                       "due=%d", region, charge.item_id, charge.tenant_id, charge.kind, charge.age_s,
                       backlog.charges_due)

    @staticmethod
    def _refused_alarm(region: str, count: int, first: OldestItem | None) -> None:
        if first is not None:  # at once: nothing retries it but its tenant's own calls, and a restart loses it
            _log.error("budget housekeeping alarm: charge refused by the store: region=%s charge=%s tenant=%s age_s=%d "
                       "refused=%d", region, first.item_id, first.tenant_id, first.age_s, count)

    def check_running(self) -> None:
        """The watcher's check: a step still running for longer than `stale_alarm_s` (a sink or a database call that
        hangs) raises the alarm, repeated each check while it runs, and so does a store's thread that has ended
        without `stop()`. A step that has ended is the pass's own check."""
        for region, thread in tuple(self._regions.items()):
            alive = thread.is_alive()  # read before the stop, so a thread ending after stop() is never an alarm
            if not alive and not self._stop.is_set():
                _log.error("budget housekeeping alarm: thread ended: region=%s", region)
        now = self._clock()
        for region, state in self._state.items():
            step, since = state.running, now - state.running_since
            if step is not None and since > self._config.stale_alarm_s:
                _log.error("budget housekeeping alarm: step running too long: region=%s step=%s since_s=%d", region,
                           step, since)

    def _watch(self) -> None:
        while not self._stop.wait(self._config.interval_s):
            try:
                self.check_running()
            except Exception:
                _log.error("budget housekeeping watch failed")

    def next_wait(self, region: str, step: str) -> float:
        """How long a step waits after it failed before it runs again (the interval while it works): the interval,
        doubled per failure of that step in a row, up to the maximum. Each step on its own, so a failing step never
        slows another."""
        cfg, failures = self._config, self._state[region].failures[step]
        return cfg.interval_s if failures == 0 else min(cfg.max_backoff_s, cfg.interval_s * 2.0 ** min(failures, 30))

    def _loop(self, region: str) -> None:
        while not self._stop.is_set():
            try:
                self.run_due(region)
            except Exception:  # run_due never raises; this keeps the thread alive if it ever does
                _log.error("budget housekeeping pass failed: region=%s", region)
            watcher = self._watcher
            alive = watcher is None or watcher.is_alive()
            if not alive and not self._stop.is_set():
                _log.error("budget housekeeping alarm: thread ended: region=%s thread=watch", region)
            self._stop.wait(self._config.interval_s)

    @staticmethod
    def _guarded(name: str, target: Callable[..., None], *args: object) -> None:
        """A thread's body. Anything it raises, also outside Exception (a sink that raises CancelledError), ends the
        thread with one line naming the thread and the error class, never its text, so Python's thread hook prints
        nothing; the watcher then raises the alarm."""
        try:
            target(*args)
        except BaseException as exc:
            _log.error("budget housekeeping thread ended: thread=%s error=%s", name, type(exc).__name__)

    def start(self) -> None:
        """One daemon thread per store, its first pass at once, and one watcher thread that raises the alarm when a step
        runs too long. Starting twice is an error."""
        if self._threads:
            raise RuntimeError("the budget housekeeper is already started")
        self._state = self._fresh_state()  # ages, failures and backoff count from start(), not from construction
        self._stop.clear()
        watcher = threading.Thread(target=self._guarded, args=("watch", self._watch), name="budget-housekeeper-watch",
                                   daemon=True)
        self._threads.append(watcher)
        watcher.start()
        self._watcher = watcher  # once started, so no store's thread takes it for ended
        for region in self._stores:
            thread = threading.Thread(target=self._guarded, args=(region, self._loop, region),
                                      name=f"budget-housekeeper-{region}", daemon=True)
            self._threads.append(thread)
            thread.start()
            self._regions[region] = thread  # once started, so the watcher never takes it for ended

    def stop(self, timeout_s: float = 30.0) -> bool:
        """Ends every thread after the step it is running: a thread looks at the stop between steps, and a wait ends at
        once. True when every thread has ended within `timeout_s`. False when a step still runs (a sink or a database
        call that hangs): it is left to end by itself (the threads are daemons), and the stores must stay open until a
        later `stop()` answers True."""
        self._stop.set()
        end = time.monotonic() + timeout_s
        for thread in self._threads:
            thread.join(max(0.0, end - time.monotonic()))
        done = not any(t.is_alive() for t in self._threads)
        if done:
            self._threads, self._regions, self._watcher = [], {}, None
        return done
