"""PLT-011: the PostgreSQL budget store (ADR-0138).

`Shared*` runs the port and router tests of the two older PLT-011 modules against PostgreSQL. The rest covers what only
a durable, shared store can get wrong. Without a server every test is skipped with a message; with REQUIRE_PG_TESTS=1
(CI) a missing server or driver is an error instead. How to run: services/gateway/README.md.
"""
from __future__ import annotations

import asyncio
import inspect
import os
import random
import signal
import ssl
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading
import time
import traceback
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plt_011_pg as pg  # noqa: E402
import test_plt_011_budget_store as port_tests  # noqa: E402
import test_plt_011_crash_event as crash_event_tests  # noqa: E402
import test_plt_011_owed as owed_tests  # noqa: E402
import test_plt_011_sent_holds as sent_tests  # noqa: E402
import test_plt_011_shared_latch as latch_tests  # noqa: E402
import test_plt_011_slice2 as router_tests  # noqa: E402
from gateway import (  # noqa: E402
    Attribution,
    BudgetRefusedError,
    BudgetStoreUnavailable,
    HoldNotFound,
    LocalBudgetStore,
    ModelCallRefused,
    ModelCallRequest,
    PostgresBudgetStore,
    Spend,
)
from plt_011_pg import layer  # noqa: E402

WHO = Attribution("ag", "gr")
TENANT = (layer("tenant", "t_a", cost=100),)
DB: pg.Database


def setUpModule() -> None:
    global DB
    reason = pg.missing()
    if reason and os.environ.get("REQUIRE_PG_TESTS") == "1":
        raise RuntimeError(f"REQUIRE_PG_TESTS=1, but {reason}")
    if reason:
        raise unittest.SkipTest(f"PLT-011 PostgreSQL tests skipped: {reason}")
    DB = pg.Database()


def tearDownModule() -> None:
    if pg.missing() is None:
        DB.drop()


class PgCase(unittest.TestCase):
    def setUp(self) -> None:
        DB.reset()

    def open(self, **kw) -> PostgresBudgetStore:
        store = DB.store(**kw)
        self.addCleanup(store.close)
        return store

    def hold(self, store, layers=TENANT, cost: int = 10, tenant: str = "t_a", ttl_s: float | None = 600):
        return store.reserve(tenant, layers, cost_micro_usd=cost, tokens=1, attribution=WHO, ttl_s=ttl_s)


# --- the shared suite ---

class _ClockedStore(PostgresBudgetStore):
    """Follows a test's fake clock by ageing the stored holds, and collects alerts as the local store does."""

    def __init__(self, clock=None, released_retention_s: float = 3600) -> None:
        super().__init__(region="r1", connect_args=DB.login, tenant_region=pg.region_of, default_ttl_s=600,
                         retention_s=released_retention_s)
        self.alerts: list = []
        self.reserved: list = []
        seen = [clock() if clock else 0]
        call = self._db.call

        def aged(*args):
            if clock and clock() != seen[0]:
                DB.advance(clock() - seen[0])
                seen[0] = clock()
            return call(*args)
        self._db.call = aged

    def reserve(self, *args, **kw):
        hold = super().reserve(*args, **kw)
        self.reserved.append((kw["cost_micro_usd"], kw["tokens"]))
        return hold

    def commit(self, *args, **kw):
        outcome = super().commit(*args, **kw)
        self.alerts.extend(outcome.alerts)
        return outcome

    def held_tokens(self, tenant_id: str = "t_a") -> int:
        return sum(s.tokens for s in self.attribution(tenant_id).held_by_agent.values())


class _PgHooks:
    def setUp(self) -> None:
        super().setUp()
        DB.reset()
        patch = mock.patch.object(router_tests, "RecordingStore", self.store)
        patch.start()
        self.addCleanup(patch.stop)

    def store(self, **kw):
        DB.reset()  # a new in-process store is empty
        store = _ClockedStore(**kw)
        self.addCleanup(store.close)
        return store

    def totals(self, store, layer_key):
        return DB.totals(*layer_key)

    def open_holds(self, store) -> int:
        return DB.count("state = 'open'")


# They read the in-process store's own lists, or prune by its memory bound. `test_ended_records_*` covers pruning here.
LOCAL_ONLY = {"test_finished_holds_are_dropped_and_swept_holds_kept_for_a_late_commit",
              "test_swept_holds_are_pruned_by_count_and_by_age",
              "test_heap_entries_of_holds_ended_before_their_ttl_are_pruned"}
SHARED: list[str] = []
for _module, _marker in ((port_tests, "self.store("), (router_tests, "RecordingStore("), (sent_tests, "self.store("),
                         (latch_tests, "self.store("), (owed_tests, "self.store("),
                         (crash_event_tests, "self.store(")):
    for _name, _cls in inspect.getmembers(_module, inspect.isclass):
        if not issubclass(_cls, unittest.TestCase):
            continue
        _run = [t for t in unittest.defaultTestLoader.getTestCaseNames(_cls)
                if _marker in inspect.getsource(getattr(_cls, t)) and t not in LOCAL_ONLY]
        if _run:
            SHARED += _run
            _rest = {t: None for t in unittest.defaultTestLoader.getTestCaseNames(_cls) if t not in _run}
            globals()[f"Shared{_name}{_module.__name__[-6:]}"] = type(f"Shared{_name}", (_PgHooks, _cls), _rest)
del _cls


class SharedSuiteTests(PgCase):
    def test_the_shared_suite_did_not_shrink(self) -> None:
        self.assertGreaterEqual(len(SHARED), 128, SHARED)

    def test_random_histories_end_the_same_on_both_stores(self) -> None:
        rng = random.Random(11)
        clock = port_tests.FakeClock()
        # PostgreSQL ages holds by the fake steps plus real elapsed time, the local store by the fake steps only. Steps
        # are whole thousands of seconds and the TTL and retention sit 500 s off that grid, so real time under 500 s
        # cannot move a hold across either boundary on one store only.
        ttl_s, retention_s = 29_500, 3_600_500
        local = LocalBudgetStore(clock=clock, released_retention_s=retention_s)
        other = _ClockedStore(clock=clock, released_retention_s=retention_s)
        self.addCleanup(other.close)
        stores = (local, other)
        holds: list[tuple[str, tuple[str, str]]] = []
        seen: dict[str, int] = {}

        def both(call):
            results = []
            for i, store in enumerate(stores):
                try:
                    results.append(call(i, store))
                except BudgetRefusedError as e:
                    results.append((e.scope, e.limit_kind, e.limit_value, e.current_value, e.projected_value))
                except HoldNotFound:
                    results.append("not found")
            return results

        def plain(o):
            return (o.late, o.overrun_cost_micro_usd, o.overrun_tokens, [a.kind for a in o.alerts])

        for step in range(500):
            tenant = rng.choice(("t_a", "t_b", "t_c"))
            layers = (layer("platform", "platform", cost=900, tokens=rng.choice((None, 900))),
                      layer("tenant", tenant, cost=500), layer("session", rng.choice(("s1", "s2")), tokens=250),
                      layer("grant", "g1", cost=rng.choice((0, 300))))[:rng.choice((1, 2, 3, 3, 4))]
            cost, tokens = rng.choice((0, 0, 5, 20, 60)), rng.choice((0, 5, 30))
            who = Attribution(rng.choice((None, "a1", "a2")), rng.choice((None, "g1")))
            op = rng.choice(("reserve",) * 4 + ("commit",) * 3 + ("charge", "release", "headroom", "time", "sweep")
                            + ("mark",) * 2)
            seen[op] = seen.get(op, 0) + 1
            if op == "reserve":
                a, b = both(lambda i, s: s.reserve(tenant, layers, cost_micro_usd=cost, tokens=tokens,
                                                   attribution=who, ttl_s=ttl_s))
                if hasattr(a, "hold_id") and hasattr(b, "hold_id"):
                    holds.append((tenant, (a, b)))
                    a = b = "held"
            elif op == "commit" and holds:
                owner, ids = rng.choice(holds)
                asker = rng.choice((owner, owner, owner, "t_b"))
                a, b = both(lambda i, s: plain(s.commit(ids[i].hold_id, tenant_id=asker, cost_micro_usd=cost,
                                                        tokens=tokens)))
            elif op == "charge":
                a, b = both(lambda i, s: plain(s.charge_unreserved(tenant, layers, cost_micro_usd=cost,
                                                                   tokens=tokens, attribution=who)))
            elif op == "mark" and holds:
                owner, ids = rng.choice(holds)
                asker = rng.choice((owner, owner, owner, "t_b"))
                a, b = both(lambda i, s: s.mark_sent(ids[i].hold_id, tenant_id=asker,
                                                     event=pg.estimate_event(ids[i])))
            elif op == "release" and holds:
                owner, ids = rng.choice(holds)
                a, b = both(lambda i, s: (len(s.sweep()), s.release(ids[i].hold_id, tenant_id=owner)))
                a, b = a[1], b[1]  # the local store also sweeps inside other calls, so only the answer is compared
            elif op == "headroom":
                a, b = both(lambda i, s: s.headroom(tenant, layers))
            elif op == "time":
                clock.now += rng.choice((3_000, 10_000, 31_000))
                continue
            else:
                continue
            self.assertEqual(a, b, (step, op))
            a, b = both(lambda i, s: s.attribution(tenant))
            self.assertEqual((a.committed_by_agent, a.committed_by_grant), (b.committed_by_agent, b.committed_by_grant))
        self.assertGreater(min(seen.values()), 20, seen)
        # The same holds owe a crash charge alert on both stores (migration 0006); only that kind is compared, as the
        # in-process store owes a commit's items only when the commit names a claim.
        owing = [sorted(n for n, (owner, ids) in enumerate(holds)
                        if (ids[i].hold_id, "estimate_charged") in {item.key for item in store.owed(owner)})
                 for i, store in enumerate(stores)]
        self.assertEqual(owing[0], owing[1])
        self.assertGreater(len(owing[0]), 0)
        # And the same holds owe the usage event kept at their mark (migration 0010), one each, under its own id.
        events = [sorted(n for n, (owner, ids) in enumerate(holds) for item in store.owed(owner)
                         if item.kind == "event" and item.event["data"]["hold_id"] == ids[i].hold_id
                         and item.owed_id == item.event["event_id"] and item.event["data"]["estimate"] is True)
                  for i, store in enumerate(stores)]
        self.assertEqual(events, owing)


# --- concurrency and dead processes ---

class ProcessTests(PgCase):
    def start(self, jobs: list[dict]) -> list:
        workers = [DB.worker(**job) for job in jobs]
        for w in workers:
            self.addCleanup(w.stdout.close)
            self.addCleanup(w.stdin.close)
            self.addCleanup(w.wait)
            self.addCleanup(w.kill)
        for w in workers:
            self.assertEqual(w.stdout.readline().strip(), "ready")
        return workers

    def go(self, worker) -> None:
        worker.stdin.write("\n")
        worker.stdin.flush()

    def results(self, jobs: list[dict]) -> list[int]:
        workers = self.start(jobs)
        for w in workers:
            self.go(w)
        answers = [w.stdout.readline().strip() for w in workers]
        self.assertTrue(all(answers), "a worker failed")
        return [int(a) for a in answers]

    def test_processes_cannot_jointly_cross_a_tenant_cap(self) -> None:
        won = self.results([dict(job="reserve_many", n=40, layers=[("tenant", "t_a", 1000)])] * 6)
        self.assertEqual(sum(won), 100)
        self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([0, 0], [1000, 100]))

    def test_processes_of_different_tenants_cannot_jointly_cross_the_platform_cap(self) -> None:
        won = self.results([dict(job="reserve_many", n=40, tenant=f"t_{i}", layers=[
            ("platform", "platform", 1000), ("tenant", f"t_{i}", 10**6)]) for i in range(6)])
        self.assertEqual(sum(won), 100)

    def test_mixed_work_in_any_layer_order_loses_nothing_and_never_deadlocks(self) -> None:
        kinds = [("platform", "platform", 10**9), ("tenant", "t_a", 10**9), ("session", "s", 10**9),
                 ("grant", "g", 10**9), ("run", "r", 10**9)]
        before = self.deadlocks()
        spent = self.results([dict(job="spend_many", n=60, layers=kinds[i:] + kinds[:i]) for i in range(5)])
        self.assertEqual(self.deadlocks(), before)
        for kind, owner, layer_id in (("platform", "", "platform"), ("tenant", "t_a", "t_a"), ("run", "t_a", "r")):
            self.assertEqual(DB.totals(kind, owner, layer_id), ([sum(spent), 5 * 45], [0, 0]))
        self.assertEqual(self.open().attribution("t_a").committed_by_grant, {"gr": Spend(sum(spent), 5 * 45)})

    def deadlocks(self) -> int:
        return DB.admin("SELECT deadlocks FROM pg_stat_database WHERE datname = $1", DB.name)[0][0]

    def test_a_killed_gateway_never_doubles_a_charge_and_its_hold_ends_at_the_ttl(self) -> None:
        # A gateway killed before it marked its hold sent leaves a hold and no spend: at the TTL it ends free. With
        # the mark, see SentHoldProcessTests (Q-923).
        # (step, how the call ends, allowed (spent, held) right after the kill)
        held, spent, free = (0, 10), (10, 0), (0, 0)
        cases = [("in_reserve", "commit", {free, held}), ("after_reserve", "commit", {held}),
                 ("in_end", "commit", {held, spent}), ("after_end", "commit", {spent}),
                 ("in_end", "release", {held, free}), ("after_end", "release", {free})]
        for step, end, allowed in cases:
            with self.subTest(step=step, end=end):
                DB.reset()
                store = self.open()
                store.release(self.hold(store).hold_id, tenant_id="t_a")  # the layer row exists and can be locked
                (w,) = self.start([dict(job="one_call", end=end, layers=[("tenant", "t_a", 100)])])
                if step == "in_reserve":
                    with DB.lock("tenant"):
                        self.go(w)
                        DB.wait_blocked()
                        self.kill(w)
                else:
                    self.go(w)
                    self.assertEqual(w.stdout.readline().strip(), "reserved")
                    if step == "in_end" and end == "commit":
                        with DB.lock("tenant"):
                            self.go(w)
                            DB.wait_blocked()
                            self.kill(w)
                    elif step == "in_end":
                        self.go(w)  # a release takes no layer lock: kill it wherever it is
                        self.kill(w)
                    elif step == "after_end":
                        self.go(w)
                        self.assertEqual(w.stdout.readline().strip(), "ended")
                    self.kill(w)
                DB.wait_quiet()
                (spent_now, _), (held_now, _) = DB.totals("tenant", "t_a", "t_a")
                self.assertIn((spent_now, held_now), allowed)
                with self.assertRaises(BudgetRefusedError):  # still counted by every other gateway
                    self.hold(store, cost=101 - spent_now - held_now)
                DB.advance(600)  # the dead gateway's hold ends at its TTL, with no sweeper
                self.hold(store, cost=100 - spent_now)

    def kill(self, worker) -> None:
        worker.send_signal(signal.SIGKILL)
        worker.wait()


class SentHoldProcessTests(PgCase):
    """Q-923 with real gateway processes killed at each step: a sent call is always counted, never twice."""

    start, go, kill, deadlocks = ProcessTests.start, ProcessTests.go, ProcessTests.kill, ProcessTests.deadlocks

    def test_a_gateway_killed_after_the_mark_is_charged_the_estimate_and_never_twice(self) -> None:
        # (where it is killed, (spent, held) allowed right after the kill, spent allowed after the TTL and a sweep).
        # The estimate is 10, the actual cost 7.
        held, est, actual, free = (0, 10), 10, 7, (0, 0)
        cases = [("in_mark", {free, held}, {0, est}), ("after_mark", {held}, {est}),
                 ("in_commit", {held, (actual, 0)}, {est, actual}), ("after_commit", {(actual, 0)}, {actual}),
                 ("commit_reply_lost", {(actual, 0)}, {actual})]
        for step, allowed, allowed_after in cases:
            with self.subTest(step=step):
                DB.reset()
                store = self.open()
                store.release(self.hold(store).hold_id, tenant_id="t_a")  # the layer row exists and can be locked
                proxy = pg.Proxy(DB)
                self.addCleanup(proxy.close)
                (w,) = self.start([dict(job="one_call", steps=["mark", "commit"], cost=actual,
                                        layers=[("tenant", "t_a", 100)], login=DB.login(proxy.port))])
                self.go(w)
                self.assertEqual(w.stdout.readline().strip(), "reserved")
                if step == "in_mark":
                    with self.hold_rows():
                        self.go(w)
                        DB.wait_blocked()
                        self.kill(w)
                else:
                    self.go(w)
                    self.assertEqual(w.stdout.readline().strip(), "marked")
                    if step == "in_commit":
                        with DB.lock("tenant"):
                            self.go(w)
                            DB.wait_blocked()
                            self.kill(w)
                    elif step == "commit_reply_lost":
                        proxy.fault = "after"  # the commit lands, its answer never arrives
                        self.go(w)
                        DB.wait_for("the commit landed", "SELECT count(*) = 1 FROM gateway_budget.hold "
                                    "WHERE state = 'committed' AND $1 <> ''")
                    elif step == "after_commit":
                        self.go(w)
                        self.assertEqual(w.stdout.readline().strip(), "ended")
                    self.kill(w)
                DB.wait_quiet()
                (spent_now, _), (held_now, _) = DB.totals("tenant", "t_a", "t_a")
                self.assertIn((spent_now, held_now), allowed)
                # Past the TTL, before any sweep: a sent hold still counts at its estimate, an unsent one is free.
                due = spent_now + est * DB.count("state = 'open' AND sent_at IS NOT NULL")
                DB.advance(600)
                self.assertEqual(sum(DB.totals("tenant", "t_a", "t_a")[i][0] for i in (0, 1)), due)
                for _ in range(2):  # a second sweep charges nothing more
                    store.sweep()
                    (spent_after, _), (held_after, _) = DB.totals("tenant", "t_a", "t_a")
                    self.assertIn(spent_after, allowed_after)
                    self.assertEqual((spent_after, held_after), (due, 0))

    def hold_rows(self) -> pg.LayerLock:
        """Another transaction holding every open hold row, to stop `mark_sent` in the middle."""
        return pg.LayerLock(DB, "", "SELECT FROM gateway_budget.hold WHERE state = 'open' FOR UPDATE")

    def test_a_sweep_locks_the_layers_in_the_fixed_order(self) -> None:
        store = self.open()
        layers = (layer("platform", "platform", cost=1000), layer("tenant", "t_a", cost=1000), layer("run", "r"))
        hold = store.reserve("t_a", layers, cost_micro_usd=10, tokens=1, attribution=WHO, ttl_s=600)
        pg.mark(store, hold, "t_a")
        DB.advance(601)
        with DB.lock("run"):  # the first layer in the order: a sweep waiting here holds no other layer
            sweep = threading.Thread(target=store.sweep)
            sweep.start()
            DB.wait_blocked()
            for kind in ("tenant", "platform"):
                DB.admin(f"SELECT FROM gateway_budget.layer WHERE kind = '{kind}' FOR UPDATE NOWAIT")
        sweep.join()
        self.assertEqual(DB.totals("platform")[0], [10, 1])

    def test_sweeps_racing_commits_and_reservations_charge_once_without_deadlock(self) -> None:
        store = self.open()
        layers = (layer("platform", "platform", cost=10**6), layer("tenant", "t_a", cost=10**6),
                  layer("run", "r", cost=10**6))
        holds = []
        for _ in range(60):
            h = store.reserve("t_a", layers, cost_micro_usd=10, tokens=1, attribution=WHO, ttl_s=600)
            pg.mark(store, h, "t_a")
            holds.append(h)
        DB.advance(601)
        before = self.deadlocks()
        late = []

        def commits():
            for h in holds[::2]:
                late.append(store.commit(h.hold_id, tenant_id="t_a", cost_micro_usd=7, tokens=1))

        def more():
            for _ in range(30):
                store.reserve("t_a", layers, cost_micro_usd=1, tokens=0, attribution=WHO, ttl_s=600)
        threads = [threading.Thread(target=f) for f in (commits, more, store.sweep, store.sweep)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        store.sweep()
        self.assertEqual(self.deadlocks(), before)
        self.assertTrue(all(o.late for o in late))
        # 30 corrected to 7, 30 charged their estimate of 10, each once, on every layer.
        for key in (("platform", "", "platform"), ("tenant", "t_a", "t_a"), ("run", "t_a", "r")):
            self.assertEqual(DB.totals(*key)[0], [30 * 7 + 30 * 10, 60])


# --- lost connections and a server that does not answer ---

class ConnectionTests(PgCase):
    def setUp(self) -> None:
        super().setUp()
        self.proxy = pg.Proxy(DB)
        self.addCleanup(self.proxy.close)

    def test_a_retry_after_a_lost_connection_counts_once(self) -> None:
        for fault in ("before", "after"):
            with self.subTest(fault=fault):
                DB.reset()
                store = self.open(port=self.proxy.port)
                store.headroom("t_a", TENANT)
                fired = self.proxy.fired
                self.proxy.fault = fault
                hold = self.hold(store, cost=100)  # the whole cap: a doubled hold, or a retry judged anew, is refused
                self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([0, 0], [100, 1]))
                self.proxy.fault = fault
                outcome = store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=70, tokens=1)
                self.assertEqual((outcome.late, outcome.alerts), (False, ()))
                self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([70, 1], [0, 0]))
                with self.assertRaises(HoldNotFound):  # a second commit is not a retry
                    store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=70, tokens=1)
                self.proxy.fault = fault
                outcome = store.charge_unreserved("t_a", TENANT, cost_micro_usd=5, tokens=0, attribution=WHO)
                self.assertEqual((outcome.overrun_cost_micro_usd, [a.kind for a in outcome.alerts]), (5, ["overrun"]))
                self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([75, 1], [0, 0]))
                hold = self.hold(store)
                self.proxy.fault = fault
                self.assertTrue(store.release(hold.hold_id, tenant_id="t_a"))
                self.assertFalse(store.release(hold.hold_id, tenant_id="t_a"))
                self.assertEqual(self.proxy.fired - fired, 4)
                self.assertEqual(store.attribution("t_a").committed_by_agent, {"ag": Spend(75, 1)})

    def test_the_router_charges_once_and_does_not_latch_when_a_commit_reply_is_lost(self) -> None:
        for tier, estimate in (("mid", 5), ("code", 0)):  # commit of a hold; charge with no hold
            with self.subTest(tier=tier):
                DB.reset()
                store = self.open(port=self.proxy.port)
                events: list = []

                def transport(route, req, ctx):
                    self.proxy.fault = "after"
                    return port_tests.ProviderResponse(output="ok", input_tokens=5, output_tokens=5)
                router = port_tests._regional(port_tests._regional_meter(events), store, transport)
                request = ModelCallRequest(tier=tier, purpose="agent", payload="", estimated_input_tokens=estimate,
                                           estimated_output_tokens=estimate)
                self.assertEqual(router.execute(port_tests._ctx(), request).output, "ok")
                self.assertIsNone(self.proxy.fault)
                self.assertEqual(DB.totals("tenant", "t_a", "t_a")[0][1], 10)
                self.assertEqual((len(events), DB.unsettled()), (1, 0))

    def test_a_commit_that_meets_a_demoted_primary_is_retried(self) -> None:
        store = self.open()
        hold = self.hold(store)
        once, seen = store._db._once, []
        back = f"ALTER DATABASE {DB.name} RESET default_transaction_read_only"

        async def counted(*args):
            try:
                return await once(*args)
            except Exception as exc:
                seen.append(exc.sqlstate)
                await asyncio.to_thread(DB.admin, back, database="postgres")
                raise
        store._db._idle[0].terminate()  # the next connection meets the server in its new role
        store._db._idle.clear()
        self.addCleanup(DB.admin, back, database="postgres")
        DB.admin(f"ALTER DATABASE {DB.name} SET default_transaction_read_only = on", database="postgres")
        with mock.patch.object(store._db, "_once", counted):
            self.assertFalse(store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=1).late)
        self.assertEqual(seen, ["25006"])
        self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([10, 1], [0, 0]))

    def test_a_charge_that_fails_for_good_logs_its_id(self) -> None:
        store = self.open(settle_deadline_s=0.3)
        self.hold(store)
        self.proxy.close()
        with mock.patch("gateway.budget_postgres.new_op_id", lambda: "op_7"), \
                mock.patch.object(store._db, "_connect_args", lambda: DB.login(self.proxy.port)), \
                self.assertLogs("gateway.budget_postgres", "ERROR") as logs:
            store._db._loop.call_soon_threadsafe(store._db._drop_idle)
            with self.assertRaises(BudgetStoreUnavailable):
                store.charge_unreserved("t_a", TENANT, cost_micro_usd=1, tokens=0, attribution=WHO)
        self.assertIn("id=op_7", logs.output[0])

    def test_a_silent_server_refuses_in_time(self) -> None:
        store = self.open(port=self.proxy.port, attempt_timeout_s=0.3, deadline_s=0.6, settle_deadline_s=0.6)
        hold = self.hold(store)
        for call in (lambda: self.hold(store),
                     lambda: store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=1, tokens=0)):
            with mock.patch.object(store._db, "_attempt_s", 5.0):  # one attempt that never returns
                self.proxy.fault = "stall"
                started = time.monotonic()
                with self.assertRaises(BudgetStoreUnavailable):
                    call()
                self.assertLess(time.monotonic() - started, 4)
        self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([0, 0], [10, 1]))

    def test_a_stuck_client_thread_refuses_in_time(self) -> None:
        store = self.open(deadline_s=0.2)
        self.hold(store)
        store._db._loop.call_soon_threadsafe(time.sleep, 5)  # the loop cannot keep its own limit
        started = time.monotonic()
        with self.assertRaises(BudgetStoreUnavailable):
            self.hold(store)
        self.assertLess(time.monotonic() - started, 4)

    def test_a_blocked_layer_refuses_and_leaves_no_hold_behind(self) -> None:
        store = self.open(attempt_timeout_s=0.3, deadline_s=0.5)
        store.release(self.hold(store).hold_id, tenant_id="t_a")
        with DB.lock("tenant"):
            with self.assertRaises(BudgetStoreUnavailable):
                self.hold(store)
            DB.wait_quiet()  # the server stopped the statement itself
        self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([0, 0], [0, 0]))

    def test_the_server_is_told_to_stop_when_the_client_does_and_to_write_to_disk(self) -> None:
        async def settings(store) -> dict:
            conn = await store._db._connect()
            try:
                return {n: await conn.fetchval("SELECT current_setting($1)", n) for n in (
                    "statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout",
                    "client_connection_check_interval", "synchronous_commit", "default_transaction_isolation")}
            finally:
                await conn.close()
        self.assertEqual(asyncio.run(settings(self.open(attempt_timeout_s=2.0))), {
            "statement_timeout": "1500ms", "lock_timeout": "1500ms", "idle_in_transaction_session_timeout": "1500ms",
            "client_connection_check_interval": "1s", "synchronous_commit": "on",
            "default_transaction_isolation": "read committed"})

    def test_a_commit_that_waited_past_the_ttl_is_late(self) -> None:
        store = self.open(attempt_timeout_s=10, settle_deadline_s=20)
        hold = self.hold(store, ttl_s=1.5)
        outcome: list = []
        commit = threading.Thread(target=lambda: outcome.append(
            store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=1)))
        with DB.lock("tenant"):
            commit.start()
            DB.wait_blocked()
            DB.wait_for("the hold expired", "SELECT bool_and(expires_at <= clock_timestamp()) FROM "
                        "gateway_budget.hold WHERE $1 <> ''")
        commit.join()
        self.assertTrue(outcome[0].late)  # the clock is read once the locks are held, as a reservation judges it

    def test_a_first_mark_reads_the_clock_only_once_the_layers_are_locked(self) -> None:
        # #915 L1: a reservation that judged the hold expired holds the layers until it commits, so a mark that waited
        # for them must refuse; it may not raise the hold's room after another reservation used it.
        store = self.open(attempt_timeout_s=10, deadline_s=20)
        hold = self.hold(store, ttl_s=1.5)
        errors: list = []

        def mark() -> None:
            try:
                pg.mark(store, hold, "t_a")
            except HoldNotFound as exc:
                errors.append(exc)
        marking = threading.Thread(target=mark)
        with DB.lock("tenant"):
            marking.start()
            DB.wait_blocked()
            DB.wait_for("the hold expired", "SELECT bool_and(expires_at <= clock_timestamp()) FROM "
                        "gateway_budget.hold WHERE $1 <> ''")
        marking.join()
        self.assertEqual(len(errors), 1)
        self.assertEqual(DB.count("sent_at IS NOT NULL"), 0)
        store.sweep()
        self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([0, 0], [0, 0]))  # never sent: it ends free

    def test_an_unreachable_store_refuses_before_dispatch(self) -> None:
        port = self.proxy.port
        self.proxy.close()
        calls: list = []
        router = port_tests._regional(port_tests._regional_meter(), self.open(port=port, deadline_s=0.3),
                                      port_tests._transport(1, 1, calls))
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(port_tests._ctx(), port_tests._req(1, 1))
        self.assertEqual((err.exception.reason, err.exception.reservation_released), ("meter_unavailable", True))
        self.assertEqual(calls, [])

    def test_errors_and_logs_carry_no_connection_details(self) -> None:
        secret = "wrong-" + os.urandom(8).hex()
        wrong = {**DB.login(), "password": secret}
        closed = pg.Proxy(DB)
        closed.close()
        for login in (wrong, {**wrong, "port": closed.port}, {**wrong, "database": "no_such_db"}):
            store = self.open(connect_args=lambda: login, deadline_s=0.3)
            with self.assertLogs("gateway.budget_postgres", "WARNING") as logs:
                with self.assertRaises(BudgetStoreUnavailable) as err:
                    self.hold(store)
            self.assertIsNone(err.exception.__context__)
            text = "".join(traceback.format_exception(err.exception)) + repr(err.exception) + repr(logs.output)
            for private in (secret, DB.user, DB.name, "no_such_db", str(login["port"]), DB.host):
                self.assertNotIn(private, text)


# --- regions, tenants, rights, answers ---

class SliceATests(PgCase):
    """Eldon's #888 review: L1 (which errors drop the idle pool) and L3 (the version table of migration 0002)."""

    def test_only_a_dead_server_drops_the_idle_connections(self) -> None:
        class Fake:
            def __init__(self, name, error):
                self.name, self.error = name, error

            async def fetch(self, *args):
                events.append(("fetch", self.name))
                raise self.error

            def terminate(self):
                events.append(("terminate", self.name))

        def failure(state):
            exc = OSError("no state") if state is None else Exception("x")
            if state is not None:
                exc.sqlstate = state
            return exc
        stop = failure("P0001")  # not retried: ends the call
        for state, drops in ((None, True), ("08006", True), ("57P01", True), ("57P02", True), ("57P03", True),
                             ("57014", False), ("40001", False), ("P0001", False), ("42501", False)):
            with self.subTest(state=state):
                events: list = []
                store = self.open()
                store._db._idle[:] = [Fake("other", stop), Fake("failing", failure(state))]
                try:
                    store.headroom("t_a", TENANT)
                except BudgetStoreUnavailable:
                    pass
                self.assertEqual(events[:2], [("fetch", "failing"), ("terminate", "failing")])
                other = [e for e in events if e[1] == "other"]
                self.assertEqual(other[:1], [("terminate", "other")] if drops else
                                 ([("fetch", "other")] if state in ("57014", "40001") else []))

    def test_a_hold_is_not_marked_sent_for_a_tenant_the_registry_places_elsewhere_or_cannot_place(self) -> None:
        for answer in ("r2", None, "down"):
            with self.subTest(answer=answer):
                DB.reset()
                place = ["r1"]

                def region(tenant_id):
                    if place[0] == "down":
                        raise LookupError("registry down")
                    return place[0]
                store = self.open(tenant_region=region)
                hold = self.hold(store)
                place[0] = answer
                with self.assertRaises(BudgetStoreUnavailable):
                    pg.mark(store, hold, "t_a")
                self.assertEqual(DB.count("sent_at IS NOT NULL"), 0)

    def test_a_hold_with_no_layers_is_marked_sent(self) -> None:
        # #915 L5: with no layer the lock loop runs zero times, which sets FOUND to false; `mark_sent` keeps its own.
        store = self.open()
        hold = self.hold(store, layers=())
        pg.mark(store, hold, "t_a")  # a refusal raises HoldNotFound
        self.assertEqual(DB.count("sent_at IS NOT NULL"), 1)

    def test_migration_0002_runs_once_on_version_1_only(self) -> None:
        import asyncpg

        name = f"plt011_m_{os.getpid()}"
        DB.admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(DB.admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        first, second = (m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:2])
        with self.assertRaisesRegex(asyncpg.RaiseError, "0001_budget_store.sql first"):
            DB.admin(second, database=name, script=True)
        DB.admin(first, database=name, script=True)
        DB.admin(second, database=name, script=True)
        self.assertEqual([r[0] for r in DB.admin("SELECT version FROM gateway_budget.schema_version",
                                                 database=name)], [2])
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 1"):
            DB.admin(second, database=name, script=True)
        with self.assertRaises(asyncpg.UniqueViolationError):  # one row only
            DB.admin("INSERT INTO gateway_budget.schema_version (version) VALUES (3)", database=name)


class IsolationTests(PgCase):
    def calls(self, store):
        return {"reserve": lambda: self.hold(store), "headroom": lambda: store.headroom("t_a", TENANT),
                "attribution": lambda: store.attribution("t_a")}

    def charge(self, store, late: bool = False):
        return store.charge_unreserved("t_a", TENANT, cost_micro_usd=1, tokens=0, attribution=WHO, late=late)

    def assert_refused(self, calls: dict) -> None:
        for name, call in calls.items():
            with self.subTest(call=name), self.assertRaises(BudgetStoreUnavailable):
                call()
        self.assertEqual(DB.count("true"), 0)

    def test_a_tenant_of_another_region_is_refused(self) -> None:
        def down(tenant_id):
            raise LookupError("registry down")
        for lookup in (lambda t: "r2", lambda t: None, down):
            self.assert_refused(self.calls(self.open(tenant_region=lookup)))

    def test_a_database_of_another_region_is_refused_on_every_call(self) -> None:
        store = self.open(region="r2", tenant_region=lambda t: "r2")
        every = {**self.calls(store), "sweep": store.sweep, "charge": lambda: self.charge(store),
                 "commit": lambda: store.commit("hold_x", tenant_id="t_a", cost_micro_usd=1, tokens=0),
                 "release": lambda: store.release("hold_x", tenant_id="t_a"),
                 # Eldon's Low 8 on #988: the owed functions check the region in the database too
                 "claim_owed": lambda: store.claim_owed("t_a", claim="c"),
                 "claim_owed all": lambda: store.claim_owed(None, claim="c"),
                 "ack_owed": lambda: store.ack_owed("t_a", "c", (("hold_x", "event"),)),
                 "release_owed": lambda: store.release_owed("t_a", "c", (("hold_x", "event"),)),
                 "owed": lambda: store.owed("t_a")}
        self.assert_refused(every)
        DB.admin("DELETE FROM gateway_budget.store_region")  # never stamped
        self.addCleanup(DB.admin, "INSERT INTO gateway_budget.store_region (region) VALUES ('r1')")
        self.assert_refused(self.calls(self.open()))

    def test_paid_spend_is_committed_while_the_tenant_registry_is_down(self) -> None:
        answers = ["r1"]
        store = self.open(tenant_region=lambda t: answers.pop())
        hold = self.hold(store)
        self.assertFalse(store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=1).late)
        for late in (False, True):
            self.assertEqual(self.charge(store, late).overrun_cost_micro_usd, 1)
        self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([12, 1], [0, 0]))

    def test_the_router_records_the_cost_when_the_registry_goes_down_during_the_call(self) -> None:
        for case, tier, estimate in (("no hold", "code", 0), ("late, hold pruned", "mid", 5)):
            with self.subTest(case=case):
                DB.reset()
                up = [True]

                def region(tenant_id):
                    if not up[0]:
                        raise LookupError("registry down")
                    return "r1"
                store = self.open(tenant_region=region)

                def transport(route, req, ctx, late=case != "no hold"):
                    up[0] = False
                    if late:  # charged its estimate at its TTL (Q-923), then pruned after the retention
                        for seconds in (61, 3601):
                            DB.advance(seconds)
                            store.sweep()
                        self.assertEqual(DB.count("true"), 0)
                    return port_tests.ProviderResponse(output="ok", input_tokens=5, output_tokens=5)
                events: list = []
                router = port_tests._regional(port_tests._regional_meter(events), store, transport)
                request = ModelCallRequest(tier=tier, purpose="agent", payload="", estimated_input_tokens=estimate,
                                           estimated_output_tokens=estimate)
                try:
                    router.execute(port_tests._ctx(), request)
                except ModelCallRefused:  # a late reply is withheld; its cost still counts
                    self.assertEqual(case, "late, hold pruned")
                self.assertEqual(DB.totals("tenant", "t_a", "t_a")[0][1], 10)
                self.assertEqual((len(events), DB.unsettled()), (1, 0))

    def test_one_tenant_cannot_use_or_see_another_tenants_budget(self) -> None:
        store = self.open()
        same = tuple(layer(kind, "same", cost=100) for kind in ("tenant", "session", "grant", "run"))
        hold = self.hold(store, same, cost=100)
        self.assertEqual(store.headroom("t_b", same), Spend(100, -1))
        with self.assertRaises(HoldNotFound):
            store.commit(hold.hold_id, tenant_id="t_b", cost_micro_usd=0, tokens=0)
        self.assertFalse(store.release(hold.hold_id, tenant_id="t_b"))
        self.hold(store, same, cost=100, tenant="t_b")
        self.assertEqual(store.attribution("t_b").held_by_agent, {"ag": Spend(100, 1)})
        self.assertEqual(store.attribution("t_c").held_by_agent, {})
        self.assertEqual(DB.count("state = 'open'"), 2)

    def test_the_gateway_role_can_only_run_the_port_functions(self) -> None:
        import asyncpg

        async def attempt(sql: str) -> None:
            conn = await asyncpg.connect(**DB.login(), ssl=False)
            try:
                await conn.execute(sql)
            finally:
                await conn.close()

        denied = [f"{verb} gateway_budget.{table}" for table in (*pg.TABLES, "store_region")
                  for verb in ("SELECT FROM", "DELETE FROM", "TRUNCATE")]
        denied += ["UPDATE gateway_budget.layer SET spent_cost = 0", "CREATE TABLE gateway_budget.x ()",
                   "SELECT gateway_budget.lock_layer('tenant', 't_a', 't_a')", "SET ROLE gateway_budget_owner",
                   "SELECT gateway_budget.current_use('tenant', 't_a', 't_a', 't_a', now())",
                   "SELECT gateway_budget.later()"]
        DB.admin("BEGIN; SET LOCAL ROLE gateway_budget_owner; CREATE FUNCTION gateway_budget.later() RETURNS int "
                 "LANGUAGE sql AS 'SELECT 1'; COMMIT", script=True)  # as a later migration would
        self.addCleanup(DB.admin, "DROP FUNCTION gateway_budget.later()")
        for sql in denied:
            with self.subTest(sql=sql), self.assertRaises(asyncpg.InsufficientPrivilegeError):
                asyncio.run(attempt(sql))
        functions = DB.admin("SELECT p.proname, p.prosecdef, p.proconfig, has_function_privilege($1, p.oid, 'EXECUTE') "
                             "AS run FROM pg_proc p WHERE pronamespace = 'gateway_budget'::regnamespace", DB.user)
        port = {"reserve_unless_latched", "commit_owing", "charge_owing", "release_hold", "headroom", "sweep",
                "attribution_of", "mark_sent_owing", "record_unsettled", "settle_due", "event_written", "claim_owed",
                "ack_owed", "release_owed", "owed_of", "record_release", "backlog_age", "due_tenants"}
        self.assertEqual({f["proname"] for f in functions if f["run"]}, port)
        for f in functions:
            if f["run"]:
                self.assertTrue(f["prosecdef"])
                self.assertEqual(f["proconfig"], ["search_path=pg_catalog, gateway_budget, pg_temp"])

    def test_a_role_with_more_rights_is_refused(self) -> None:
        admin = {**DB.login(), "user": "postgres", "password": os.environ["BUDGET_PG_PASSWORD"]}
        self.assert_refused(self.calls(self.open(connect_args=lambda: admin)))
        me, other = DB.user, f"{DB.name}_x"
        DB.admin("CREATE SEQUENCE gateway_budget.seq")
        self.addCleanup(DB.admin, "DROP SEQUENCE gateway_budget.seq")
        DB.admin(f"CREATE ROLE {other} NOLOGIN")
        self.addCleanup(DB.admin, f"DROP ROLE {other}")
        rights = [(f"{right} ON gateway_budget.{table}", me) for table in (*pg.TABLES, "store_region")
                  for right in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")]
        rights += [("MAINTAIN ON gateway_budget.layer", me), ("TRUNCATE ON gateway_budget.layer", "PUBLIC"),
                   ("UPDATE ON gateway_budget.layer", "gateway_budget_runtime"),
                   ("SELECT (region) ON gateway_budget.store_region", me),
                   ("UPDATE (spent_cost) ON gateway_budget.layer", "PUBLIC"),
                   ("USAGE ON SEQUENCE gateway_budget.seq", me), ("CREATE ON SCHEMA gateway_budget", me),
                   ("EXECUTE ON FUNCTION gateway_budget.lock_layer", me), ("pg_read_all_data", me)]
        # Ownership first: a later grant would list the owner too, and hide that ownership itself is checked.
        cases = [(f"ALTER SEQUENCE gateway_budget.seq OWNER TO {me}",
                  "ALTER SEQUENCE gateway_budget.seq OWNER TO postgres")]
        cases += [(f"GRANT {what} TO {who}", f"REVOKE {what} FROM {who}") for what, who in rights]
        # The owner role, and any other, also when its rights only come with SET ROLE.
        cases += [(f"GRANT {role} TO {me} WITH INHERIT {inherit}", f"REVOKE {role} FROM {me}")
                  for role in ("gateway_budget_owner", other) for inherit in ("TRUE", "FALSE")]
        cases += [(f"ALTER ROLE {role} {right}", f"ALTER ROLE {role} NO{right}") for role, right in (
            (me, "SUPERUSER"), (me, "BYPASSRLS"), (me, "CREATEROLE"), (me, "CREATEDB"), (me, "REPLICATION"),
            ("gateway_budget_runtime", "CREATEROLE"))]
        for give, take in cases:
            with self.subTest(give):
                DB.admin(give)
                try:
                    with self.assertRaisesRegex(BudgetStoreUnavailable, "more rights"):
                        asyncio.run(self.open()._db._connect())
                finally:
                    DB.admin(take)
        DB.admin(f"GRANT SELECT ON gateway_budget.hold TO {me}")
        self.addCleanup(DB.admin, f"REVOKE SELECT ON gateway_budget.hold FROM {me}")
        self.assert_refused(self.calls(self.open()))

    def test_a_login_cannot_enter_another_regions_database_in_the_same_cluster(self) -> None:
        other = pg.Database()
        self.addCleanup(other.drop)
        store = self.open(connect_args=lambda: {**DB.login(), "database": other.name})
        with self.assertLogs("gateway.budget_postgres", "WARNING") as logs:
            self.assert_refused(self.calls(store))
        self.assertIn("42501", logs.output[0])  # refused by the server: no right to connect

    def test_a_remote_server_needs_verified_tls_and_explicit_settings(self) -> None:
        no_check = ssl.create_default_context()
        no_check.check_hostname = False
        no_check.verify_mode = ssl.CERT_NONE
        remote = {**DB.login(), "host": "db.invalid"}
        for login in (remote, {**remote, "ssl": no_check}, {**remote, "ssl": "require"}, {**remote, "ssl": True},
                      {**DB.login(), "user": ""}, {**DB.login(), "passfile": "/x"}):
            with self.subTest(login=sorted(login)), self.assertRaises(ValueError):
                asyncio.run(self.open(connect_args=lambda: login)._db._connect())

    def test_an_odd_answer_is_never_taken_as_a_yes(self) -> None:
        store = self.open()
        now = datetime.now(timezone.utc)
        held = {"status": "held", "hold_id": "hold_1", "expires_at": now, "scope": None, "limit_kind": None,
                "limit_value": None, "current_value": None}
        refused = {**held, "status": "exceeded", "scope": "tenant", "limit_kind": "total_tokens", "limit_value": 1,
                   "current_value": 1}
        done = {"status": "ok", "hold_id": "hold_1", "late": False, "over_cost": 0, "over_tokens": 0,
                "platform_over_cap": False, "backlog": False}
        late_charge = {**done, "late": True, "over_cost": 5, "over_tokens": 1}
        charge = lambda: store.charge_unreserved("t_a", TENANT, cost_micro_usd=5, tokens=1,  # noqa: E731
                                                 attribution=WHO, late=True)
        commit = lambda: store.commit("hold_1", tenant_id="t_a", cost_micro_usd=5, tokens=1)  # noqa: E731
        cases = [(lambda: self.hold(store), held, [{"status": None}, {"status": "HELD"}, {"hold_id": "hold_2"},
                                                   {"expires_at": None}]),
                 (lambda: self.hold(store), refused, [{"scope": "other"}, {"limit_kind": "x"}, {"limit_value": 1.0},
                                                      {"current_value": -1}]),
                 (commit, done, [{"status": "okay"}, {"hold_id": "x"}, {"late": None}, {"late": 1}, {"over_cost": 6},
                                 {"over_cost": 1.0}, {"over_tokens": True},
                                 {"platform_over_cap": True}, {"status": "not_found", "hold_id": None},
                                 {"backlog": None}]),
                 (charge, late_charge, [{"over_cost": 0, "over_tokens": 0}, {"over_cost": 4}]),
                 (lambda: store.mark_sent("hold_1", tenant_id="t_a"), {"marked": True}, [{"marked": None},
                                                                                         {"marked": 1}]),
                 (lambda: store.release("hold_1", tenant_id="t_a"), {"released": True}, [{"released": None},
                                                                                        {"released": "t"}]),
                 (lambda: store.headroom("t_a", TENANT), {"cost": 1, "tokens": None}, [{"cost": None}, {"cost": 2.5},
                                                                                      {"cost": -1}])]
        with mock.patch("gateway.budget_postgres._new_hold_id", lambda: "hold_1"), \
                mock.patch("gateway.budget_postgres.new_op_id", lambda: "hold_1"):
            for call, good, changes in cases:
                for rows in [[], [good, good]] + [[{**good, **change}] for change in changes]:
                    with self.subTest(rows=rows), mock.patch.object(store._db, "call", lambda *a: rows):
                        with self.assertRaises(BudgetStoreUnavailable):
                            call()
            with mock.patch.object(store._db, "call", lambda *a: [late_charge]):
                self.assertEqual(charge().overrun_cost_micro_usd, 5)  # the base answer itself is a yes


class SqlGuardTests(PgCase):
    """What the functions refuse by themselves, called directly as the gateway's login: the client never asks this."""

    RESERVE = dict(region="r1", id="h1", tenant="t_a", kinds=["tenant", "session"], ids=["t_a", "s1"],
                   max_cost=[100, None], max_tokens=[None, 50], cost=10, tokens=1, agent="ag", grant="gr",
                   last=timedelta(seconds=600))
    CHARGE = {**RESERVE, "last": False}

    def call(self, name: str, *args, isolation: str = "read committed"):
        import asyncpg

        name = {"reserve": "reserve_unless_latched"}.get(name, name)  # since 0003 the gateway reserves through it
        if name in ("commit_hold", "charge_unreserved"):  # since 0004 it commits and charges through these
            name, args = name.replace("_hold", "_owing").replace("_unreserved", "_owing"), (*args, None, None,
                                                                                            timedelta(seconds=60))

        async def run():
            conn = await asyncpg.connect(**DB.login(), ssl=False)
            try:
                async with conn.transaction(isolation=isolation.replace(" ", "_")):
                    marks = ", ".join(f"${i + 1}" for i in range(len(args)))
                    return await conn.fetchrow(f"SELECT * FROM gateway_budget.{name}({marks})", *args)
            finally:
                await conn.close()
        return asyncio.run(run())

    def refused(self, text: str, name: str, *args, **kw) -> None:
        import asyncpg

        with self.assertRaisesRegex(asyncpg.RaiseError, text):
            self.call(name, *args, **kw)

    def state(self) -> list:
        return [DB.admin(f"SELECT * FROM gateway_budget.{t} ORDER BY 1, 2, 3") for t in pg.TABLES]

    def test_a_reservation_needs_read_committed(self) -> None:
        for isolation in ("repeatable read", "serializable"):
            with self.subTest(isolation):
                self.refused("read committed", "reserve", *self.RESERVE.values(), isolation=isolation)
        self.assertEqual(self.call("reserve", *self.RESERVE.values())["status"], "held")

    def test_the_same_id_with_another_request_is_refused_and_changes_nothing(self) -> None:
        changes = [{"tenant": "t_b"}, {"kinds": ["tenant", "grant"]}, {"ids": ["t_a", "s2"]},
                   {"max_cost": [100, 100]}, {"max_tokens": [None, None]}, {"cost": 11}, {"tokens": 2},
                   {"agent": None}, {"grant": "g2"}]
        for name, good, last in (("reserve", self.RESERVE, timedelta(seconds=601)),
                                 ("charge_unreserved", self.CHARGE, True)):
            DB.reset()
            first = self.call(name, *good.values())
            self.assertEqual(self.call(name, *good.values()), first)  # a true retry gets the first answer
            before = self.state()
            for change in [*changes, {"last": last}]:
                with self.subTest(name, change=change):
                    self.refused("id already used", name, *{**good, **change}.values())
                    self.assertEqual(self.state(), before)
        self.refused("id already used", "reserve", *self.RESERVE.values())  # the id of a charge

    def test_a_commit_retry_with_another_amount_is_refused_and_changes_nothing(self) -> None:
        self.call("reserve", *self.RESERVE.values())
        first = self.call("commit_hold", "r1", "h1", "t_a", "op", 9, 1)
        self.assertEqual(self.call("commit_hold", "r1", "h1", "t_a", "op", 9, 1), first)
        before = self.state()
        for cost, tokens in ((8, 1), (90, 1), (9, 0)):
            with self.subTest(cost=cost, tokens=tokens):
                self.refused("id already used", "commit_hold", "r1", "h1", "t_a", "op", cost, tokens)
        self.assertEqual(self.state(), before)

    def test_a_reserve_retry_does_not_get_an_expired_hold_back(self) -> None:
        self.call("reserve", *self.RESERVE.values())
        DB.advance(601)
        self.call("reserve", *{**self.RESERVE, "id": "h2", "cost": 100}.values())  # its room is taken
        self.refused("has ended", "reserve", *self.RESERVE.values())
        DB.admin("UPDATE gateway_budget.hold SET state = 'expired', ended_at = now(), expires_at = 'infinity'")
        self.refused("has ended", "reserve", *self.RESERVE.values())

    def test_layer_lists_of_unequal_length_or_with_gaps_are_refused(self) -> None:
        lists = ("kinds", "ids", "max_cost", "max_tokens")
        bad = [{key: self.RESERVE[key][:1]} for key in lists] + [{key: None} for key in lists]
        bad += [{"kinds": ["tenant", None]}, {"ids": ["t_a", None]}]
        for change in bad:
            args = {**self.RESERVE, **change}
            for name, values in (("reserve", args.values()), ("charge_unreserved", {**args, "last": False}.values()),
                                 ("headroom", ["r1", "t_a", *(args[key] for key in lists)])):
                with self.subTest(name, change=change):
                    self.refused("bad budget layers", name, *values)
        self.assertEqual(DB.count("true"), 0)


class LifetimeTests(PgCase):
    def test_an_old_python_is_refused_with_a_reason(self) -> None:
        with mock.patch("gateway.budget_postgres.sys.version_info", (3, 10, 14)):
            with self.assertRaisesRegex(RuntimeError, "Python 3.11"):
                self.open()

    def test_holds_and_spend_survive_a_gateway_restart(self) -> None:
        first = self.open()
        hold, spent = self.hold(first, cost=60), self.hold(first, cost=30)
        first.commit(spent.hold_id, tenant_id="t_a", cost_micro_usd=30, tokens=1)
        first.close()
        with self.assertRaises(BudgetStoreUnavailable):
            self.hold(first)
        second = self.open()
        self.assertEqual(second.headroom("t_a", TENANT), Spend(10, -1))
        second.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=60, tokens=1)
        self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([90, 2], [0, 0]))

    def test_a_store_opened_before_a_fork_is_refused_in_the_child(self) -> None:
        store = self.open()
        self.hold(store)
        with mock.patch("gateway.budget_postgres.os.getpid", lambda: -1), self.assertRaises(BudgetStoreUnavailable):
            self.hold(store)

    def test_every_hold_has_a_ttl_by_the_database_clock(self) -> None:
        store = self.open(default_ttl_s=45)
        now = DB.admin("SELECT extract(epoch FROM clock_timestamp())::float8")[0][0]
        with mock.patch("time.time", lambda: 0.0):
            self.assertAlmostEqual(self.hold(store, ttl_s=None).expires_at, now + 45, delta=20)
        for bad in (0, -1, float("inf"), float("nan"), True):
            with self.subTest(ttl_s=bad), self.assertRaises(ValueError):
                self.hold(store, ttl_s=bad)

    def test_ended_records_are_pruned_after_their_retention_and_open_holds_are_not(self) -> None:
        store = self.open(retention_s=300)
        done, cut, left = (self.hold(store, ttl_s=10_000) for _ in range(3))
        store.commit(done.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=1)
        store.release(cut.hold_id, tenant_id="t_a")
        DB.advance(299)
        self.assertEqual((store.sweep(), DB.count("true")), ((), 3))
        DB.advance(2)
        self.assertEqual((store.sweep(), DB.count("true")), ((), 1))
        self.assertTrue(store.release(left.hold_id, tenant_id="t_a"))
        self.assertEqual(DB.totals("tenant", "t_a", "t_a"), ([10, 1], [0, 0]))
        for kw in ({"retention_s": 299}, {"settle_deadline_s": 61}):  # a retry must find the record of its operation
            with self.assertRaises(ValueError):
                self.open(**kw)

    def test_headroom_skips_a_dimension_no_layer_caps(self) -> None:
        store = self.open()
        mixed = (layer("tenant", "t_a", cost=100), layer("session", "s", tokens=50))
        self.assertEqual(store.headroom("t_a", mixed), Spend(100, 50))
        self.assertEqual(store.headroom("t_a", TENANT), Spend(100, -1))
        self.assertIsNone(store.headroom("t_a", (layer("run", "r"),)))

    def test_a_kind_may_appear_once(self) -> None:
        for layers in (TENANT * 2, (layer("planet", "x", cost=1),)):
            with self.assertRaises(ValueError):
                self.hold(self.open(), layers)


if __name__ == "__main__":
    unittest.main()
