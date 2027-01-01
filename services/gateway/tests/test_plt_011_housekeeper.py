"""PLT-011 slice D: the budget housekeeper on the in-process store (no database). Off until configured and started;
each step on its own, with its own backoff; the alarm on an old owed item; one thread per store; a stop between steps. The PostgreSQL side
(two housekeepers at once, a due release, migration 0007) is in `test_plt_011_postgres_housekeeper.py`.
"""
from __future__ import annotations

import logging
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
GATEWAY_PARENT = Path(__file__).resolve().parents[2]
if str(GATEWAY_PARENT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_PARENT))

from test_plt_011_budget_store import _regional, _regional_meter, _transport  # noqa: E402
from gateway import Attribution, BudgetLayer, BudgetPolicy, LocalBudgetStore  # noqa: E402
from gateway.budget_store import RegionalBudgetStores, Spend, UnsettledCharge, new_op_id  # noqa: E402
from gateway import housekeeper  # noqa: E402
from gateway.housekeeper import BudgetHousekeeper, HousekeeperConfig  # noqa: E402

WHO = Attribution("ag", "gr")
CONFIG = dict(interval_s=10.0, owed_alarm_s=300.0, release_alarm_s=300.0, stale_alarm_s=600.0, delivery_limit=100,
              delivery_deadline_s=5.0, max_backoff_s=80.0, charge_alarm_s=300.0, settle_limit=100)


def layers(tenant: str) -> tuple[BudgetLayer, ...]:
    return (BudgetLayer("tenant", tenant, BudgetPolicy(max_cost_micro_usd=1_000_000)),)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def crash_charge(store: LocalBudgetStore, clock: Clock, tenant: str = "t_a", cost: int = 12_345) -> str:
    hold = store.reserve(tenant, layers(tenant), cost_micro_usd=cost, tokens=7, attribution=WHO, ttl_s=60)
    store.mark_sent(hold.hold_id, tenant_id=tenant)
    clock.now += 61
    return hold.hold_id


class Setup(unittest.TestCase):
    def router(self, store, alerts: list | None = None, sink=None, region_of=lambda t: "r1"):
        router = _regional(_regional_meter([]), store, _transport(1, 1), alerts=alerts, region_of=region_of)
        if sink is not None:
            router._alert_sink = sink
        return router

    def keeper(self, router, clock=None, **kw) -> BudgetHousekeeper:
        keeper = BudgetHousekeeper(router, HousekeeperConfig(**{**CONFIG, **kw}), clock=clock or time.monotonic)
        self.addCleanup(keeper.stop, 5)
        return keeper


class ConfigTests(Setup):
    def test_every_value_is_required_and_checked(self) -> None:
        with self.assertRaises(TypeError):
            HousekeeperConfig(interval_s=10)  # nothing is chosen for the deployment
        for name, bad in (("interval_s", 0), ("owed_alarm_s", -1), ("release_alarm_s", float("nan")),
                          ("stale_alarm_s", float("inf")), ("delivery_deadline_s", True), ("max_backoff_s", "5"),
                          ("delivery_limit", 0), ("delivery_limit", 10_001), ("delivery_limit", 2.0),
                          ("max_backoff_s", 5.0), ("charge_alarm_s", 0), ("settle_limit", 0),
                          ("settle_limit", 1001), ("settle_limit", True)):
            with self.subTest(name=name, bad=bad), self.assertRaises(ValueError):
                HousekeeperConfig(**{**CONFIG, name: bad})

    def test_the_interval_and_the_longest_wait_have_bounds(self) -> None:
        for kw in (dict(interval_s=0.5), dict(interval_s=3601, max_backoff_s=3601), dict(interval_s=1e10),
                   dict(max_backoff_s=86_401), dict(max_backoff_s=1e10)):
            with self.subTest(**kw), self.assertRaises(ValueError):
                HousekeeperConfig(**{**CONFIG, **kw})
        for kw in (dict(interval_s=1, max_backoff_s=1), dict(interval_s=3600, max_backoff_s=86_400)):
            with self.subTest(**kw):
                HousekeeperConfig(**{**CONFIG, **kw})

    def test_it_is_off_until_configured_and_started(self) -> None:
        store = LocalBudgetStore()
        router = self.router(store)
        with self.assertRaises(ValueError):
            BudgetHousekeeper(router, dict(CONFIG))  # a plain mapping is not a configuration
        with self.assertRaises(ValueError):
            BudgetHousekeeper(object(), HousekeeperConfig(**CONFIG))  # no budget stores
        swept = threading.Event()

        def sweep():
            swept.set()
            return ()
        with mock.patch.object(store, "sweep", side_effect=sweep) as sweep_mock:
            keeper = self.keeper(router)
            time.sleep(0.05)
            self.assertEqual(sweep_mock.call_count, 0)  # built, not started: nothing runs
            self.assertFalse([t for t in threading.enumerate() if t.name.startswith("budget-housekeeper-")])
            keeper.start()
            with self.assertRaises(RuntimeError):
                keeper.start()
            self.assertTrue(swept.wait(5))
            self.assertTrue(keeper.stop(5))
            self.assertEqual(sweep_mock.call_count, 1)

    def test_it_runs_the_stores_the_router_uses(self) -> None:
        a, b = LocalBudgetStore(), LocalBudgetStore()
        router = _regional(_regional_meter([]), a, _transport(1, 1))
        router._stores = RegionalBudgetStores({"r1": a, "r2": b}, lambda t: "r1")
        self.assertEqual(self.keeper(router)._stores, {"r1": a, "r2": b})


class PassTests(Setup):
    def test_a_pass_charges_and_delivers_an_idle_tenants_crash_alert(self) -> None:
        clock, alerts = Clock(), []
        store = LocalBudgetStore(clock=clock)
        hold_id = crash_charge(store, clock)
        keeper = self.keeper(self.router(store, alerts))
        self.assertEqual(keeper.run_once("r1"), ())
        self.assertEqual([(a.kind, a.hold_id, a.overrun_cost_micro_usd) for a in alerts],
                         [("estimate_charged", hold_id, 12_345)])
        self.assertEqual(store.backlog().owed, 0)
        keeper.run_once("r1")
        self.assertEqual(len(alerts), 1)  # charged once, sent once

    def test_one_tenants_failing_alert_never_holds_up_another(self) -> None:
        clock, alerts = Clock(), []
        store = LocalBudgetStore(clock=clock)
        crash_charge(store, clock, "t_a")
        b = crash_charge(store, clock, "t_b")

        def sink(alert):
            if alert.tenant_id == "t_a":
                raise ConnectionError("down for t_a")
            alerts.append(alert)
        keeper = self.keeper(self.router(store, sink=sink))
        keeper.run_once("r1")
        self.assertEqual([a.hold_id for a in alerts], [b])
        self.assertEqual([i.tenant_id for i in store.owed("t_a")], ["t_a"])

    def test_the_alarm_names_an_old_owed_item_by_ids_only(self) -> None:
        clock = Clock()
        store = LocalBudgetStore(clock=clock)
        hold_id = crash_charge(store, clock, cost=987_654)
        keeper = self.keeper(self.router(store, sink=lambda alert: 1 / 0))  # the sink is why it grows old
        with self.assertNoLogs("gateway.housekeeper", logging.ERROR):
            keeper.run_once("r1")  # owed, but young
        clock.now += 301
        with self.assertLogs("gateway.housekeeper", logging.ERROR) as logs:
            self.assertEqual(keeper.run_once("r1"), ())
        (line,) = logs.output
        self.assertIn(f"owed item old: region=r1 owed_id={hold_id} kind=estimate_charged tenant=t_a age_s=301 owed=1",
                      line)
        self.assertNotIn("987654", line)
        with self.assertLogs("gateway.housekeeper", logging.ERROR):
            keeper.run_once("r1")  # repeated on every pass while it stays old

    def test_a_pass_settles_due_charges_of_every_tenant_before_the_sweep(self) -> None:
        clock, alerts = Clock(), []
        store = LocalBudgetStore(clock=clock)
        hold = store.reserve("t_a", layers("t_a"), cost_micro_usd=40, tokens=4, attribution=WHO, ttl_s=60)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        store.record_unsettled(UnsettledCharge(new_op_id(), "t_a", hold.hold_id, 50, 5, Spend(40, 4), attribution=WHO))
        store.record_unsettled(UnsettledCharge(new_op_id(), "t_b", None, 7, 1, layers=layers("t_b"), attribution=WHO))
        clock.now += 61  # past the hold's TTL: settled first, so the sweep never charges its estimate
        keeper = self.keeper(self.router(store, alerts))
        self.assertEqual(keeper.run_once("r1"), ())
        self.assertEqual((store._layers[("tenant", "t_a", "t_a")].spent, store._layers[("tenant", "t_b", "t_b")].spent),
                         ([50, 5], [7, 1]))
        # The late commit's own alert and the charge without a hold's; no estimate charge.
        self.assertEqual(sorted((a.kind, a.tenant_id) for a in alerts), [("overrun", "t_a"), ("overrun", "t_b")])
        self.assertEqual((store._due("t_a"), store._due("t_b"), store.backlog().charges_due), (False, False, 0))

    def test_the_alarm_names_an_old_due_charge_by_ids_only(self) -> None:
        clock = Clock()
        store = LocalBudgetStore(clock=clock)
        stuck = UnsettledCharge(new_op_id(), "t_a", "hold_gone", 987_654, 5, Spend(40, 4), attribution=WHO)
        store.record_unsettled(stuck)
        keeper = self.keeper(self.router(store))
        with self.assertNoLogs("gateway.housekeeper", logging.ERROR):
            keeper.run_once("r1")  # due (stuck: a person decides), but young
        clock.now += 301
        with self.assertLogs("gateway.housekeeper", logging.ERROR) as logs:
            self.assertEqual(keeper.run_once("r1"), ())
        (line,) = logs.output
        self.assertIn(f"charge due old: region=r1 charge={stuck.charge_id} tenant=t_a stage=stuck age_s=301 due=1",
                      line)
        self.assertNotIn("987654", line)

    def test_the_local_store_forgets_when_a_charge_was_written_down_once_it_is_settled(self) -> None:
        store = LocalBudgetStore(clock=Clock())
        landed = UnsettledCharge(new_op_id(), "t_b", None, 7, 1, layers=layers("t_b"), attribution=WHO)
        event = UnsettledCharge(new_op_id(), "t_b", None, 0, 0, layers=layers("t_b"), attribution=WHO,
                                charge_due=False, event_due=True)
        store.record_unsettled(landed)
        store.record_unsettled(event)
        self.assertEqual(set(store._recorded_at), {landed.charge_id, event.charge_id})
        store.settle_all(10)
        self.assertEqual(set(store._recorded_at), {event.charge_id})
        self.assertTrue(store.mark_event_written("t_b", event.charge_id, "ev_1"))
        self.assertEqual(store._recorded_at, {})

    def test_a_failing_step_never_skips_the_next_and_logs_its_class_only(self) -> None:
        clock, alerts = Clock(), []
        store = LocalBudgetStore(clock=clock)
        crash_charge(store, clock)
        store.sweep()  # charged; its alert is owed

        class Broken(Exception):
            pass
        keeper = self.keeper(self.router(store, alerts))
        with mock.patch.object(store, "sweep", side_effect=Broken("tenant t_secret cost 55")), \
                self.assertLogs("gateway.housekeeper", logging.WARNING) as logs:
            self.assertEqual(keeper.run_once("r1"), ("sweep",))
        self.assertEqual(len(alerts), 1)  # delivery ran after the failed sweep
        self.assertEqual(logs.output, ["WARNING:gateway.housekeeper:budget housekeeping step failed: region=r1 "
                                       "step=sweep error=Broken"])
        with mock.patch.object(store, "backlog", side_effect=Broken()):
            self.assertEqual(keeper.run_once("r1"), ("backlog",))

    def test_a_step_that_keeps_failing_raises_the_alarm_after_its_age(self) -> None:
        clock = Clock()
        store = LocalBudgetStore()
        keeper = self.keeper(self.router(store), clock=clock)
        with mock.patch.object(store, "sweep", side_effect=OSError):
            with self.assertNoLogs("gateway.housekeeper", logging.ERROR):
                keeper.run_once("r1")
            clock.now += 601
            with self.assertLogs("gateway.housekeeper", logging.ERROR) as logs:
                keeper.run_once("r1")
        self.assertIn("step failing: region=r1 step=sweep since_s=601", logs.output[0])
        keeper.run_once("r1")  # it works again: the age starts over
        clock.now += 601
        with mock.patch.object(store, "sweep", side_effect=OSError), \
                self.assertLogs("gateway.housekeeper", logging.ERROR):
            keeper.run_once("r1")

    def test_it_waits_longer_after_each_failure_and_starts_over_after_a_success(self) -> None:
        store = LocalBudgetStore()
        keeper = self.keeper(self.router(store))
        self.assertEqual(keeper.next_wait("r1", "sweep"), 10.0)
        with mock.patch.object(store, "sweep", side_effect=OSError):
            waits = []
            for _ in range(5):
                keeper.run_once("r1")
                waits.append(keeper.next_wait("r1", "sweep"))
        self.assertEqual(waits, [20.0, 40.0, 80.0, 80.0, 80.0])
        self.assertEqual((keeper.next_wait("r1", "deliver"), keeper.next_wait("r1", "backlog")), (10.0, 10.0))
        keeper.run_once("r1")
        self.assertEqual(keeper.next_wait("r1", "sweep"), 10.0)

    def scheduled(self, failing: str, passes: int = 16) -> tuple[dict[str, list[int]], BudgetHousekeeper, Clock]:
        """Runs the scheduled pass every `interval_s` on a test clock with one step failing on every try; returns at
        which pass each step ran."""
        clock, ran = Clock(), {"sweep": [], "deliver": [], "backlog": []}
        store = LocalBudgetStore()
        router = self.router(store)
        keeper = self.keeper(router, clock=clock)
        n = [0]

        def step(name, real):
            def run(*args, **kwargs):
                ran[name].append(n[0])
                if name == failing:
                    raise OSError("down")
                return real(*args, **kwargs)
            return run
        with mock.patch.object(store, "sweep", step("sweep", store.sweep)), \
                mock.patch.object(router, "deliver_owed", step("deliver", router.deliver_owed)), \
                mock.patch.object(store, "backlog", step("backlog", store.backlog)), \
                self.assertLogs("gateway.housekeeper", logging.WARNING):
            for n[0] in range(passes):
                keeper.run_due("r1")
                clock.now += 10.0
        return ran, keeper, clock

    def test_a_failing_alarm_read_never_slows_sweep_or_delivery(self) -> None:
        # A version-7 gateway on a version-6 database: the backlog read fails on every pass (review, Medium 1).
        ran, keeper, _ = self.scheduled("backlog")
        self.assertEqual(ran["sweep"], list(range(16)))
        self.assertEqual(ran["deliver"], list(range(16)))
        self.assertEqual(ran["backlog"], [0, 2, 6, 14])  # waits 20, 40, then 80 s (the cap)
        self.assertEqual([keeper.next_wait("r1", s) for s in ("sweep", "deliver", "backlog")], [10.0, 10.0, 80.0])

    def test_a_failing_sweep_never_slows_delivery_or_the_alarm_read(self) -> None:
        ran, _, _ = self.scheduled("sweep")
        self.assertEqual(ran["deliver"], list(range(16)))
        self.assertEqual(ran["backlog"], list(range(16)))
        self.assertEqual(ran["sweep"], [0, 2, 6, 14])

    def test_the_step_failing_alarm_repeats_while_the_step_waits_out_its_backoff(self) -> None:
        clock = Clock()
        store = LocalBudgetStore()
        keeper = self.keeper(self.router(store), clock=clock)
        with mock.patch.object(store, "sweep", side_effect=OSError) as sweep:
            for _ in range(3):
                keeper.run_due("r1")  # tried at once, then 20 s later
                clock.now += 10.0
            clock.now += 601
            with self.assertLogs("gateway.housekeeper", logging.ERROR) as logs:
                keeper.run_due("r1")  # tried: fails again
                clock.now += 10.0
                keeper.run_due("r1")  # waits out its backoff: still raised
        self.assertEqual(sweep.call_count, 3)
        self.assertEqual(len(logs.output), 2)
        self.assertTrue(all("step failing: region=r1 step=sweep" in line for line in logs.output))

    def test_a_slow_failure_still_waits_its_whole_backoff_after_it_failed(self) -> None:
        clock = Clock()
        store = LocalBudgetStore()
        keeper = self.keeper(self.router(store), clock=clock)
        ran = []

        def slow_failure():  # a database call that times out after 30 s
            ran.append(n)
            clock.now += 30.0
            raise OSError("timed out")
        with mock.patch.object(store, "sweep", side_effect=slow_failure), \
                self.assertLogs("gateway.housekeeper", logging.WARNING):
            for n in range(4):
                keeper.run_due("r1")
                clock.now += 10.0
        self.assertEqual(ran, [0, 2])  # 20 s after it failed, not 20 s after its pass began

    def test_it_passes_its_delivery_limit_and_deadline(self) -> None:
        clock, alerts = Clock(), []
        store = LocalBudgetStore(clock=clock)
        crash_charge(store, clock, "t_a")
        crash_charge(store, clock, "t_b")
        router = self.router(store, alerts)
        keeper = self.keeper(router, delivery_limit=1, delivery_deadline_s=7.5)
        with mock.patch.object(router, "deliver_owed", wraps=router.deliver_owed) as deliver:
            self.assertEqual(keeper.run_once("r1"), ())
        deliver.assert_called_once_with(store, None, limit=1, deadline_s=7.5)
        self.assertEqual(len(alerts), 1)  # one item per pass, as configured


class ThreadTests(Setup):
    def setUp(self) -> None:
        patch = mock.patch.object(housekeeper, "_MIN_INTERVAL_S", 0.001)  # fast passes for these tests only
        patch.start()
        self.addCleanup(patch.stop)

    def test_one_store_that_hangs_never_holds_up_another(self) -> None:
        a, b = LocalBudgetStore(), LocalBudgetStore()
        router = self.router(a)
        router._stores = RegionalBudgetStores({"r1": a, "r2": b}, lambda t: "r1")
        gate, passes = threading.Event(), []
        keeper = self.keeper(router, interval_s=0.01, max_backoff_s=0.01)
        real_b = b.sweep

        def b_sweep():
            passes.append(1)
            return real_b()
        with mock.patch.object(a, "sweep", side_effect=lambda: gate.wait(10)), mock.patch.object(b, "sweep", b_sweep):
            keeper.start()
            deadline = time.monotonic() + 5
            while len(passes) < 5 and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertGreaterEqual(len(passes), 5)  # r2 keeps its schedule while r1 hangs
            self.assertFalse(keeper.stop(0.2))  # r1's step is still running
            gate.set()
            self.assertTrue(keeper.stop(5))

    def test_a_sink_that_hangs_raises_the_alarm_while_it_hangs(self) -> None:
        clock = Clock()
        store = LocalBudgetStore(clock=clock)
        crash_charge(store, clock)
        gate, entered = threading.Event(), threading.Event()

        def hanging(alert):
            entered.set()
            gate.wait(10)
        keeper = self.keeper(self.router(store, sink=hanging), interval_s=0.01, max_backoff_s=0.01,
                             stale_alarm_s=0.1)
        seen: list[str] = []
        handler = logging.Handler(logging.ERROR)
        handler.emit = lambda record: seen.append(record.getMessage())
        logging.getLogger("gateway.housekeeper").addHandler(handler)
        self.addCleanup(logging.getLogger("gateway.housekeeper").removeHandler, handler)
        try:
            keeper.start()
            self.assertTrue(entered.wait(5))
            deadline = time.monotonic() + 5
            while not seen and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(seen and seen[0].startswith(
                "budget housekeeping alarm: step running too long: region=r1 step=deliver since_s="), seen)
            self.assertFalse(gate.is_set())  # raised while the sink still hangs
        finally:
            gate.set()
        self.assertTrue(keeper.stop(5))

    def test_stop_ends_a_pass_after_its_current_step(self) -> None:
        store = LocalBudgetStore()
        router = self.router(store)
        gate, entered = threading.Event(), threading.Event()

        def sweep():
            entered.set()
            gate.wait(10)
            return ()
        keeper = self.keeper(router)
        with mock.patch.object(store, "sweep", side_effect=sweep), \
                mock.patch.object(router, "deliver_owed") as deliver, mock.patch.object(store, "backlog") as backlog:
            keeper.start()
            self.assertTrue(entered.wait(5))
            self.assertFalse(keeper.stop(0.05))  # the sweep still runs: the stores must stay open
            gate.set()
            self.assertTrue(keeper.stop(5))
        self.assertEqual((deliver.call_count, backlog.call_count), (0, 0))  # no step after the stop

    def test_ages_count_from_start_not_from_construction(self) -> None:
        clock = Clock()
        store = LocalBudgetStore()
        keeper = self.keeper(self.router(store), clock=clock, interval_s=3600, max_backoff_s=3600)
        clock.now += 10_000  # built long before it is started
        done = threading.Event()

        def backlog():
            done.set()
            return store.__class__.backlog(store)
        with mock.patch.object(store, "sweep", side_effect=OSError), mock.patch.object(store, "backlog", backlog), \
                self.assertLogs("gateway.housekeeper", logging.WARNING) as logs:
            keeper.start()
            self.assertTrue(done.wait(5))
            self.assertTrue(keeper.stop(5))
        # Its first failure is not "failing for 10000 s": only the step's own warning, no alarm.
        self.assertEqual([r.getMessage() for r in logs.records if r.levelno >= logging.ERROR], [])
        self.assertEqual(len(logs.records), 1)

    def test_stop_during_a_wait_returns_at_once_and_an_odd_failure_never_ends_the_thread(self) -> None:
        store = LocalBudgetStore()
        keeper = self.keeper(self.router(store), interval_s=0.01, max_backoff_s=0.01)
        calls = []
        real = keeper.run_due

        def flaky(region):
            calls.append(region)
            if len(calls) == 1:
                raise RuntimeError("never expected")
            return real(region)
        keeper.run_due = flaky
        with self.assertLogs("gateway.housekeeper", logging.ERROR):
            keeper.start()
            deadline = time.monotonic() + 5
            while len(calls) < 3 and time.monotonic() < deadline:
                time.sleep(0.01)
        self.assertGreaterEqual(len(calls), 3)
        self.assertTrue(keeper.stop(5))
        slow = self.keeper(self.router(LocalBudgetStore()), interval_s=3600, max_backoff_s=3600)
        slow.start()
        time.sleep(0.05)  # its first pass is done; it waits an hour
        t0 = time.monotonic()
        self.assertTrue(slow.stop(5))
        self.assertLess(time.monotonic() - t0, 1.0)


class EndedThreadTests(Setup):
    """A store's thread or the watcher that ends without stop() raises the alarm, and nothing prints an error's text."""

    def setUp(self) -> None:
        patch = mock.patch.object(housekeeper, "_MIN_INTERVAL_S", 0.001)
        patch.start()
        self.addCleanup(patch.stop)
        self.seen: list[str] = []
        handler = logging.Handler(logging.ERROR)
        handler.emit = lambda record: self.seen.append(record.getMessage())
        logging.getLogger("gateway.housekeeper").addHandler(handler)
        self.addCleanup(logging.getLogger("gateway.housekeeper").removeHandler, handler)
        hook = mock.patch.object(threading, "excepthook")
        self.hook = hook.start()
        self.addCleanup(hook.stop)

    def wait_for(self, text: str) -> None:
        deadline = time.monotonic() + 5
        while not any(text in line for line in self.seen) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(any(text in line for line in self.seen), self.seen)

    def test_a_sink_that_raises_outside_exception_ends_the_thread_and_the_watcher_raises_the_alarm(self) -> None:
        import asyncio

        clock = Clock()
        store = LocalBudgetStore(clock=clock)
        crash_charge(store, clock)

        def sink(alert):
            raise asyncio.CancelledError("text that must not be printed")
        keeper = self.keeper(self.router(store, sink=sink), interval_s=0.01, max_backoff_s=0.01)
        keeper.start()
        self.wait_for("budget housekeeping alarm: thread ended: region=r1")
        self.assertIn("budget housekeeping thread ended: thread=r1 error=CancelledError", self.seen)
        self.assertFalse(any("must not" in line for line in self.seen))
        self.hook.assert_not_called()  # Python's thread hook never ran, so it printed nothing
        self.assertTrue(keeper.stop(5))
        self.seen.clear()
        keeper.check_running()
        self.assertEqual(self.seen, [])  # stopped: no alarm

    def test_a_watcher_that_ends_is_named_by_every_store_thread(self) -> None:
        import asyncio

        keeper = self.keeper(self.router(LocalBudgetStore()), interval_s=0.01, max_backoff_s=0.01)
        with mock.patch.object(keeper, "check_running", side_effect=asyncio.CancelledError("hidden")):
            keeper.start()
            self.wait_for("budget housekeeping alarm: thread ended: region=r1 thread=watch")
        self.assertIn("budget housekeeping thread ended: thread=watch error=CancelledError", self.seen)
        self.hook.assert_not_called()
        self.assertTrue(keeper.stop(5))

    def test_a_thread_that_ends_after_a_stop_that_timed_out_is_no_alarm(self) -> None:
        store = LocalBudgetStore()
        gate, entered = threading.Event(), threading.Event()

        def sweep():
            entered.set()
            gate.wait(10)
            return ()
        keeper = self.keeper(self.router(store), interval_s=0.01, max_backoff_s=0.01)
        with mock.patch.object(store, "sweep", side_effect=sweep):
            keeper.start()
            self.assertTrue(entered.wait(5))
            self.assertFalse(keeper.stop(0.05))  # the sweep still runs
            gate.set()
            deadline = time.monotonic() + 5
            while any(t.is_alive() for t in keeper._regions.values()) and time.monotonic() < deadline:
                time.sleep(0.01)
        keeper.check_running()  # the thread has ended after the stop: not an alarm
        self.assertEqual([line for line in self.seen if "alarm" in line], [])
        self.assertTrue(keeper.stop(5))

    def test_a_stop_is_never_taken_for_an_ended_thread(self) -> None:
        keeper = self.keeper(self.router(LocalBudgetStore()), interval_s=0.01, max_backoff_s=0.01)
        keeper.start()
        time.sleep(0.05)
        self.assertTrue(keeper.stop(5))
        keeper.check_running()
        self.assertEqual([line for line in self.seen if "alarm" in line], [])


class RefusedChargeAlarmTests(Setup):
    def test_a_charge_the_store_refused_raises_the_alarm_at_once_by_ids_also_while_the_store_is_out(self) -> None:
        from gateway.budget_store import OldestItem

        store = LocalBudgetStore()
        keeper = self.keeper(self.router(store))
        self.assertEqual(store.refused_charges(), (0, None))  # the in-process store never refuses one
        first = OldestItem("op_c1", "refused", "t_a", 4.0)
        with mock.patch.object(store, "refused_charges", return_value=(2, first)), \
                mock.patch.object(store, "backlog", side_effect=OSError("the store is out")), \
                self.assertLogs("gateway.housekeeper", logging.WARNING) as logs:
            self.assertEqual(keeper.run_once("r1"), ("backlog",))
        self.assertIn("budget housekeeping alarm: charge refused by the store: region=r1 charge=op_c1 tenant=t_a "
                      "age_s=4 refused=2", [r.getMessage() for r in logs.records])
        with self.assertNoLogs("gateway.housekeeper", logging.ERROR):
            keeper.run_once("r1")  # nothing refused: no line

    def test_it_is_named_on_every_scheduled_pass_also_while_the_backlog_read_waits_out_its_backoff(self) -> None:
        from gateway.budget_store import OldestItem

        store, clock = LocalBudgetStore(), Clock()
        keeper = self.keeper(self.router(store), clock=clock)
        first = OldestItem("op_c1", "refused", "t_a", 4.0)
        with mock.patch.object(store, "refused_charges", return_value=(1, first)), \
                mock.patch.object(store, "backlog", side_effect=OSError("the store is out")) as backlog, \
                self.assertLogs("gateway.housekeeper", logging.WARNING) as logs:
            self.assertEqual(keeper.run_due("r1"), ("backlog",))
            self.assertEqual(keeper.run_due("r1"), ())  # the read waits out its backoff
        self.assertEqual(backlog.call_count, 1)
        self.assertEqual(sum("charge refused by the store" in r.getMessage() for r in logs.records), 2)


    def test_a_failing_refused_charge_read_is_logged_by_its_class_and_stops_no_step(self) -> None:
        store = LocalBudgetStore()
        keeper = self.keeper(self.router(store))
        with mock.patch.object(store, "refused_charges", side_effect=OSError("secret text")), \
                mock.patch.object(store, "sweep", wraps=store.sweep) as sweep, \
                self.assertLogs("gateway.housekeeper", logging.WARNING) as logs:
            self.assertEqual(keeper.run_once("r1"), ())
            self.assertEqual(keeper.run_once("r1"), ())
        self.assertEqual(sweep.call_count, 2)
        self.assertEqual([r.getMessage() for r in logs.records],
                         ["budget housekeeping refused-charge read failed: region=r1 error=OSError"] * 2)


class ProxyCloseTests(unittest.TestCase):
    def test_the_test_proxy_closes_where_shutting_a_listening_socket_down_raises(self) -> None:
        # macOS raises on shutdown() of a listening socket (review of #1224, owed point 4); simulated here on Linux.
        import types
        import plt_011_pg as pg

        proxy = pg.Proxy(types.SimpleNamespace(host="127.0.0.1", port=1))
        real = proxy._server
        fake = mock.Mock(wraps=real)
        fake.shutdown.side_effect = OSError(57, "Socket is not connected")
        proxy._server = fake
        proxy.close()
        fake.close.assert_called_once_with()
        self.assertEqual(real.fileno(), -1)


if __name__ == "__main__":
    unittest.main()
