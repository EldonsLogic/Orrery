"""PLT-011 slice B on PostgreSQL: what only a shared, durable store shows about unsettled charges and the tenant latch.

Real gateway processes, some killed with SIGKILL. Crash points (README, "Unsettled charges"): killed after a failed
commit and before its record (the sent hold counts at its estimate and is charged once: `SentHoldProcessTests`), after
the record, while settling, after settling with its answer lost, and while the database was out. Without a server
every test is skipped; with REQUIRE_PG_TESTS=1 (CI) that is an error. How to run: services/gateway/README.md.
"""
from __future__ import annotations

import dataclasses
import os
from pathlib import Path
import sys
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plt_011_pg as pg  # noqa: E402
import test_plt_011_budget_store as port_tests  # noqa: E402
import test_plt_011_postgres as base  # noqa: E402  (its classes are not imported here, so they do not run twice)
from test_plt_011_postgres import TENANT, WHO  # noqa: E402
from gateway import (  # noqa: E402
    BudgetRefusedError,
    BudgetStoreUnavailable,
    PostgresBudgetStore,
    Spend,
)
from gateway.budget_store import TenantLatched, UnsettledCharge, new_op_id  # noqa: E402

A = [("tenant", "t_a", 100)]
B = [("tenant", "t_b", 100)]


def setUpModule() -> None:
    base.setUpModule()


def tearDownModule() -> None:
    base.tearDownModule()


def db() -> pg.Database:
    return base.DB


class LatchProcessTests(base.PgCase):
    start, go, kill = base.ProcessTests.start, base.ProcessTests.go, base.ProcessTests.kill

    def answer(self, job: str, tenant: str = "t_a", **kw) -> str:
        (w,) = self.start([dict(job=job, tenant=tenant, layers=A if tenant == "t_a" else B, **kw)])
        self.go(w)
        return w.stdout.readline().strip()

    def owed_commit(self, store, cost: int = 50, charge_id: str | None = None) -> tuple:
        hold = self.hold(store, cost=40)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        return hold, UnsettledCharge(charge_id or new_op_id(), "t_a", hold.hold_id, cost, 1, Spend(40, 1),
                                     attribution=WHO)

    def test_a_record_by_a_killed_process_refuses_its_tenant_in_every_other_process(self) -> None:
        (w,) = self.start([dict(job="record", charge_id="op_p1", layers=A)])
        self.go(w)
        self.assertEqual(w.stdout.readline().strip(), "recorded")
        self.kill(w)
        self.assertEqual(self.answer("reserve_once"), "latched")  # a new process: it survived the kill
        self.assertEqual(self.answer("reserve_once", "t_b"), "held")  # another tenant is not stopped
        store = self.open()
        (c,) = store.settle_unsettled("t_a")
        self.assertEqual((c.charge_id, c.stage), ("op_p1", "meter"))
        self.assertTrue(store.mark_event_written("t_a", "op_p1", "e_hand"))  # the documented operator step
        self.assertEqual(self.answer("reserve_once"), "held")

    def test_two_processes_settling_at_once_charge_once(self) -> None:
        store = self.open()
        store.record_unsettled(self.owed_commit(store)[1])
        with db().lock("tenant"):
            workers = self.start([dict(job="settle", layers=A)] * 2)
            for w in workers:
                self.go(w)
            db().wait_blocked(2)  # one waits for the layer, the other for the record
        self.assertEqual([w.stdout.readline().strip() for w in workers], ["0", "0"])
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([50, 1], [0, 0]))
        self.assertEqual(store.attribution("t_a").committed_by_agent, {"ag": Spend(50, 1)})

    def test_a_settling_process_killed_midway_is_settled_once_by_another(self) -> None:
        store = self.open()
        store.record_unsettled(self.owed_commit(store)[1])
        with db().lock("tenant"):
            (w,) = self.start([dict(job="settle", layers=A)])
            self.go(w)
            db().wait_blocked()
            self.kill(w)
        db().wait_quiet()
        self.assertIn(db().totals("tenant", "t_a", "t_a")[0], ([0, 0], [50, 1]))
        self.assertEqual(self.answer("settle"), "0")
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([50, 1], [0, 0]))

    def test_a_commit_that_landed_before_its_answer_was_lost_is_settled_once(self) -> None:
        store = self.open()
        hold, charge = self.owed_commit(store)
        store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=1, op_id=charge.charge_id)
        store.record_unsettled(charge)  # the caller never learned it landed
        self.assertEqual(store.settle_unsettled("t_a"), ())
        store.record_unsettled(charge)  # a late repeat of the same record neither latches nor charges again
        self.hold(store, cost=1)
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([50, 1], [1, 1]))

    def test_a_due_charge_keeps_its_hold_record_past_the_retention_and_corrects_the_sweep(self) -> None:
        store = self.open()
        hold, charge = self.owed_commit(store)
        store.record_unsettled(charge)
        db().advance(601)
        store.sweep()  # the estimate is charged
        db().advance(10**5)
        store.sweep()  # past the retention: an ended record would be pruned, but this one is still owed
        self.assertEqual(db().count("true"), 1)
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [40, 1])
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [50, 1])  # corrected, never added
        db().advance(10**5)
        store.sweep()
        self.assertEqual(db().count("true"), 0)
        store.record_unsettled(charge)  # after the prune the finished record still answers the repeat
        self.assertEqual((db().unsettled(), db().totals("tenant", "t_a", "t_a")[0]), (0, [50, 1]))

    def test_while_the_database_is_out_the_tenant_is_refused_and_its_charge_written_first_when_back(self) -> None:
        proxy = pg.Proxy(db())
        self.addCleanup(proxy.close)
        port = [proxy.port]
        store = PostgresBudgetStore(region="r1", connect_args=lambda: db().login(port[0]),
                                    tenant_region=pg.region_of, default_ttl_s=600, attempt_timeout_s=0.3,
                                    deadline_s=0.6, settle_deadline_s=0.6)
        self.addCleanup(store.close)
        self.hold(store, cost=1, tenant="t_b", layers=(pg.layer("tenant", "t_b", cost=100),))
        hold, charge = self.owed_commit(store)
        proxy.close()
        store._db._loop.call_soon_threadsafe(store._db._drop_idle)
        with self.assertRaises(BudgetStoreUnavailable):
            store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=1, op_id=charge.charge_id)
        with self.assertLogs("gateway.budget_postgres", "ERROR") as logs:
            store.record_unsettled(charge)  # kept in this process: the database cannot take it
        self.assertIn(f"charge={charge.charge_id} reason=kept_in_process", logs.output[0])
        with self.assertRaises(TenantLatched):
            self.hold(store, cost=1)
        # L4: an operator still sees it while the database is out.
        self.assertEqual([c.charge_id for c in store.settle_unsettled("t_a")], [charge.charge_id])
        self.assertEqual((db().unsettled(), db().totals("tenant", "t_a", "t_a")), (0, ([0, 0], [40, 1])))
        port[0] = db().port  # the database is back
        self.hold(store, cost=1, tenant="t_b", layers=(pg.layer("tenant", "t_b", cost=100),))
        self.assertEqual(db().unsettled("charge_due"), 1)  # written down before that call was allowed
        self.hold(store, cost=1)  # settled first, then held
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([50, 1], [1, 1]))
        self.assertEqual(db().unsettled(), 0)

    def test_a_settling_process_killed_after_its_commit_lost_the_answer_and_nothing_changes_later(self) -> None:
        store = self.open()
        store.record_unsettled(self.owed_commit(store)[1])
        proxy = pg.Proxy(db())
        self.addCleanup(proxy.close)
        (w,) = self.start([dict(job="settle", layers=A, port=proxy.port, wait=2)])
        proxy.close()  # no new connection: a retry cannot fetch the answer
        proxy.fault = "after"  # the settle commits; its answer never reaches the process
        self.go(w)
        db().wait_for("the settle committed", "SELECT count(*) = 0 FROM gateway_budget.unsettled WHERE charge_due "
                      "AND $1::text IS NOT NULL")
        proxy.cut()
        self.kill(w)
        self.assertEqual((proxy.fired, w.stdout.read()), (1, ""))  # it never learned the outcome
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([50, 1], [0, 0]))
        self.assertEqual(self.answer("settle"), "0")
        self.assertEqual(self.answer("reserve_once"), "held")
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([50, 1], [1, 1]))

    def test_a_process_killed_during_an_outage_loses_only_what_the_readme_says(self) -> None:
        # README, "While the database is out": for a call with a hold the part above the estimate (and its event),
        # for a charge without a hold all of it. Nothing more, and nothing twice.
        proxy = pg.Proxy(db())
        self.addCleanup(proxy.close)
        (w,) = self.start([dict(job="outage", layers=A, port=proxy.port, wait=0.6)])
        self.go(w)
        self.assertEqual(w.stdout.readline().strip(), "marked")
        proxy.cut()
        self.go(w)
        self.assertEqual(w.stdout.readline().strip(), "2")  # both kept in that process only
        self.kill(w)
        self.assertEqual(db().unsettled("true"), 0)
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([0, 0], [40, 1]))  # the sent hold still counts
        self.assertEqual(self.answer("reserve_once"), "held")  # no other process knew of the charges
        db().advance(601)
        store = self.open()
        store.sweep()
        store.sweep()
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([40, 1], [0, 0]))  # the estimate, once; 10 and 7 lost

    def test_a_charge_without_a_hold_recorded_after_its_record_was_pruned_is_never_charged_twice(self) -> None:
        store = self.open()
        op = new_op_id()
        store.charge_unreserved("t_a", TENANT, cost_micro_usd=7, tokens=1, attribution=WHO, op_id=op)  # it landed
        db().advance(10**5)
        store.sweep()  # its ended record is pruned
        self.assertEqual(db().count("true"), 0)
        late = UnsettledCharge(op, "t_a", None, 7, 1, layers=TENANT, attribution=WHO, started=time.monotonic() - 300)
        store.record_unsettled(late)  # old enough that a missing record may mean it was pruned
        self.assertEqual([c.stage for c in store.settle_unsettled("t_a")], ["stuck"])
        with self.assertRaises(TenantLatched):
            self.hold(store)
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [7, 1])

    def test_settling_many_charges_while_other_processes_reserve_never_deadlocks(self) -> None:
        kinds = (pg.layer("platform", "platform", 10**9), pg.layer("tenant", "t_a", 10**9), pg.layer("run", "r", 10**9))
        store = self.open()
        holds = [store.reserve("t_a", kinds[i % 3:] + kinds[:i % 3], cost_micro_usd=10, tokens=1, attribution=WHO,
                               ttl_s=600) for i in range(10)]
        for i, h in enumerate(holds):
            store.mark_sent(h.hold_id, tenant_id="t_a")
            store.record_unsettled(UnsettledCharge(new_op_id(), "t_a", h.hold_id, 12, 1, Spend(10, 1),
                                                   attribution=WHO))
            store.record_unsettled(UnsettledCharge(new_op_id(), "t_a", None, 3, 1, attribution=WHO,
                                                   layers=(kinds[::-1][i % 3:] + kinds[::-1][:i % 3])))
        before = base.ProcessTests.deadlocks(self)
        errors: list = []

        def settle():
            try:
                self.open().settle_unsettled("t_a")
            except Exception as exc:  # noqa: BLE001  (reported below)
                errors.append(exc)

        def spend(order):
            try:
                s = self.open()
                for _ in range(20):
                    h = s.reserve("t_a", order, cost_micro_usd=5, tokens=1, attribution=WHO, ttl_s=600)
                    s.commit(h.hold_id, tenant_id="t_a", cost_micro_usd=5, tokens=1)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=settle), threading.Thread(target=settle),
                   threading.Thread(target=spend, args=(kinds,)), threading.Thread(target=spend, args=(kinds[::-1],))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(base.ProcessTests.deadlocks(self), before)
        self.assertEqual(store.settle_unsettled("t_a"), ())
        for key in (("platform", "", "platform"), ("tenant", "t_a", "t_a"), ("run", "t_a", "r")):
            self.assertEqual(db().totals(*key), ([10 * 12 + 10 * 3 + 2 * 20 * 5, 60], [0, 0]))

    def test_a_settle_and_a_commit_of_the_same_tenant_take_their_layers_in_one_order(self) -> None:
        # The settle replays charge op_1 (platform layer) before op_2 (tenant layer). Taking each charge's layers as
        # it replays would hold the platform row and wait for the tenant row while the commit, which takes the tenant
        # row first, waits for the platform row: a deadlock. The settle takes them all first, in the usual order.
        plat, ten = (pg.layer("platform", "platform", 10**6),), (pg.layer("tenant", "t_a", 10**6),)
        store = self.open()
        hold = store.reserve("t_a", ten + plat, cost_micro_usd=10, tokens=1, attribution=WHO, ttl_s=600)
        store.record_unsettled(UnsettledCharge("op_1", "t_a", None, 3, 1, layers=plat, attribution=WHO))
        store.record_unsettled(UnsettledCharge("op_2", "t_a", None, 4, 1, layers=ten, attribution=WHO))
        before = base.ProcessTests.deadlocks(self)
        answers: list = []
        settler = threading.Thread(target=lambda: answers.append(self.open().settle_unsettled("t_a")))
        committer = threading.Thread(target=lambda: answers.append(
            self.open().commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=1).late))
        with db().lock("platform"):
            settler.start()
            db().wait_blocked(1)
            committer.start()
            db().wait_blocked(2)
        settler.join()
        committer.join()
        self.assertEqual(base.ProcessTests.deadlocks(self), before)
        self.assertEqual(sorted(answers, key=str), [(), False])
        self.assertEqual((db().totals("platform")[0], db().totals("tenant", "t_a", "t_a")[0]), ([13, 2], [14, 2]))

    def test_a_settle_takes_the_hold_before_the_layers_as_a_commit_does(self) -> None:
        # A second commit of the same hold (another operation) takes the hold row, then the layer. A settle that took
        # the layer first and the hold row while replaying would deadlock with it.
        store = self.open()
        hold, charge = self.owed_commit(store)
        store.record_unsettled(charge)
        outcome: list = []

        def second_commit():
            try:
                outcome.append(self.open().commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=45, tokens=1))
            except Exception as exc:  # noqa: BLE001  (the hold may already be settled: that is fine here)
                outcome.append(type(exc).__name__)
        before = base.ProcessTests.deadlocks(self)
        settler = threading.Thread(target=self.open().settle_unsettled, args=("t_a",))
        committer = threading.Thread(target=second_commit)
        with db().lock("tenant"):
            settler.start()
            db().wait_blocked(1)
            committer.start()
            db().wait_blocked(2)
        settler.join()
        committer.join()
        self.assertEqual(base.ProcessTests.deadlocks(self), before)
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [50, 1])  # the recorded charge, once
        self.assertEqual(db().unsettled(), 0)

    def test_settling_while_sweeps_charge_the_same_expired_holds_never_deadlocks_or_doubles(self) -> None:
        kinds = (pg.layer("platform", "platform", 10**9), pg.layer("tenant", "t_a", 10**9), pg.layer("run", "r", 10**9))
        store = self.open()
        holds = [store.reserve("t_a", kinds, cost_micro_usd=10, tokens=1, attribution=WHO, ttl_s=600)
                 for _ in range(40)]
        for i, h in enumerate(holds):
            store.mark_sent(h.hold_id, tenant_id="t_a")
            if i % 2:
                store.record_unsettled(UnsettledCharge(new_op_id(), "t_a", h.hold_id, 12, 1, Spend(10, 1),
                                                       attribution=WHO))
        db().advance(601)
        before = base.ProcessTests.deadlocks(self)
        threads = [threading.Thread(target=self.open().settle_unsettled, args=("t_a",)) for _ in range(2)]
        threads += [threading.Thread(target=self.open().sweep) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        store.sweep()
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.assertEqual(base.ProcessTests.deadlocks(self), before)
        for key in (("platform", "", "platform"), ("tenant", "t_a", "t_a"), ("run", "t_a", "r")):
            self.assertEqual(db().totals(*key), ([20 * 12 + 20 * 10, 40], [0, 0]))

    def test_a_router_commit_that_landed_and_lost_its_answer_is_settled_once_above_the_estimate(self) -> None:
        # The router's own operation id goes into the record, so the replay finds the commit that landed even when
        # the cost is above the estimate (where a missing match would stay due for an administrator).
        store = self.open()
        real = store.commit
        lost = [True]

        def commit(hold_id, **kw):
            outcome = real(hold_id, **kw)
            if lost[0]:
                lost[0] = False
                raise BudgetStoreUnavailable("budget store unavailable")
            return outcome
        store.commit = commit
        events: list = []
        router = port_tests._regional(port_tests._regional_meter(events), store, port_tests._transport(6, 6))
        with self.assertRaises(BudgetRefusedError):
            router.execute(port_tests._ctx(), port_tests._req(5, 5))
        self.assertEqual(router.execute(port_tests._ctx(), port_tests._req(5, 5)).output, "ok:t_a")
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [24, 24])  # 12 each, the first counted once
        self.assertEqual((len(events), db().unsettled()), (2, 0))


class LatchSqlTests(base.PgCase):
    def test_only_an_administrator_can_write_off_a_charge(self) -> None:
        import asyncio
        import asyncpg

        store = self.open()
        stuck = UnsettledCharge(new_op_id(), "t_a", "hold_gone", 41, 1, Spend(40, 1), event_due=True,
                                event={"event_id": "e_1"})
        store.record_unsettled(stuck)
        self.assertEqual([c.stage for c in store.settle_unsettled("t_a")], ["stuck"])

        async def as_gateway():
            conn = await asyncpg.connect(**db().login(), ssl=False)
            try:
                return await conn.fetchval("SELECT gateway_budget.write_off($1, 'ops', 'billed')", stuck.charge_id)
            finally:
                await conn.close()
        with self.assertRaises(asyncpg.InsufficientPrivilegeError):
            asyncio.run(as_gateway())
        for who, why in (("", "billed"), ("ops", " "), (None, "billed")):  # L7: who decided and why are required
            with self.assertRaisesRegex(asyncpg.RaiseError, "who decided and why"):
                db().admin("SELECT gateway_budget.write_off($1, $2, $3)", stuck.charge_id, who, why)
        # Eldon's Medium 1 of #971: the event still due is never written off with the charge, and writing it leaves
        # the time and the event id (migration 0004).
        with self.assertRaisesRegex(asyncpg.RaiseError, "usage event of this charge is still due"):
            db().admin("SELECT gateway_budget.write_off($1, 'ops_1', 'billed by hand')", stuck.charge_id)
        with self.assertRaises(ValueError):
            store.mark_event_written("t_a", stuck.charge_id, "")
        self.assertTrue(store.mark_event_written("t_a", stuck.charge_id, "e_hand"))
        self.assertEqual(db().admin("SELECT gateway_budget.write_off($1, 'ops_1', 'billed by hand')",
                                    stuck.charge_id)[0][0], True)
        self.assertEqual(list(db().admin("SELECT written_off_by, written_off_reason, event, event_written_id, "
                                         "event_written_at IS NOT NULL FROM gateway_budget.unsettled")[0]),
                         ["ops_1", "billed by hand", None, "e_hand", True])
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.hold(store)
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [0, 0])  # a write-off charges nothing

    def test_a_record_with_the_same_id_and_other_content_is_refused(self) -> None:
        store = self.open()
        charge = UnsettledCharge(new_op_id(), "t_a", None, 5, 1, layers=TENANT, charge_due=False, event_due=True)
        store.record_unsettled(charge)
        with self.assertLogs("gateway.budget_postgres", "ERROR"):
            store.record_unsettled(UnsettledCharge(charge.charge_id, "t_a", None, 6, 1, layers=TENANT,
                                                   charge_due=False, event_due=True))
        self.assertEqual([r[0] for r in db().admin("SELECT cost FROM gateway_budget.unsettled")], [5])
        with self.assertRaises(TenantLatched):  # the refused one is kept in this process: still refused here
            self.hold(store)
        writes, real = [], store._write
        store._write = lambda c, d: (writes.append(c.tenant_id), real(c, d))[1]
        self.hold(store, (base.layer("tenant", "t_b", cost=100),), tenant="t_b")
        self.assertEqual(writes, [])  # refused for its content: other tenants never try it again

    def test_a_record_naming_another_tenants_hold_is_refused_by_the_database(self) -> None:
        store = self.open()
        hold = self.hold(store, cost=40)
        with self.assertLogs("gateway.budget_postgres", "ERROR") as logs:  # kept in the recording process only
            store.record_unsettled(UnsettledCharge(new_op_id(), "t_b", hold.hold_id, 50, 1, Spend(40, 1)))
        self.assertIn("reason=refused_by_store", logs.output[-1])  # its content, not an outage
        self.assertEqual(db().unsettled("true"), 0)

    def test_a_replay_that_fails_stays_due(self) -> None:
        store = self.open()
        hold = self.hold(store, cost=40)
        store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=1, op_id="op_used")
        # The same operation id with another amount: the replay raises inside the database and must not count as done.
        store.record_unsettled(UnsettledCharge("op_used", "t_a", hold.hold_id, 60, 1, Spend(40, 1)))
        self.assertEqual([c.stage for c in store.settle_unsettled("t_a")], ["commit"])
        with self.assertRaises(TenantLatched):
            self.hold(store)
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [50, 1])

    def test_reading_and_lifting_ask_the_registry_and_recording_does_not(self) -> None:
        store = self.open(tenant_region=lambda tenant_id: "r2")  # the registry places the tenant elsewhere
        charge = UnsettledCharge(new_op_id(), "t_a", None, 5, 1, layers=TENANT, charge_due=False, event_due=True)
        store.record_unsettled(charge)  # money already spent: written whatever the registry says
        self.assertEqual(db().unsettled(), 1)
        for read_or_lift in (lambda: store.settle_unsettled("t_a"),
                             lambda: store.mark_event_written("t_a", charge.charge_id, "e_hand")):
            with self.assertRaises(BudgetStoreUnavailable):
                read_or_lift()
        self.assertEqual(db().unsettled(), 1)

    def test_migration_0003_runs_once_on_version_2_only(self) -> None:
        import asyncpg

        name = f"plt011_m3_{os.getpid()}"
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        first, second, third = (m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:3])
        db().admin(first, database=name, script=True)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 2"):
            db().admin(third, database=name, script=True)
        db().admin(second, database=name, script=True)
        db().admin(third, database=name, script=True)
        self.assertEqual(db().admin("SELECT version FROM gateway_budget.schema_version", database=name)[0][0], 3)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 2"):
            db().admin(third, database=name, script=True)


    # Fix round 1 of #971 (review c248).
    def test_a_record_refused_for_its_content_refuses_its_tenant_only_and_costs_others_nothing(self) -> None:
        # M2 second half: a NUL the first check did not see (built past it here) is refused by the database.
        store = self.open()
        bad = UnsettledCharge(new_op_id(), "t_a", None, 5, 1, layers=TENANT, charge_due=False, event_due=True,
                              event={"x": "a\x00b"})
        with self.assertLogs("gateway.budget_postgres", "ERROR") as logs:
            store.record_unsettled(bad)
        self.assertIn(f"charge={bad.charge_id} reason=refused_by_store", logs.output[-1])
        with self.assertLogs("gateway.budget_postgres", "ERROR") as logs:  # a value the driver cannot send
            store.record_unsettled(dataclasses.replace(bad, charge_id=new_op_id(), cost_micro_usd=1.5, event=None))
        self.assertIn("reason=refused_by_store", logs.output[-1])
        # A charge of another tenant kept while the database was out goes in after the refused ones are passed by.
        later = UnsettledCharge(new_op_id(), "t_c", None, 5, 1, layers=TENANT, charge_due=False, event_due=True)
        real = store._write
        store._write = lambda c, d: (_ for _ in ()).throw(BudgetStoreUnavailable("out"))
        with self.assertLogs("gateway.budget_postgres", "ERROR"):
            store.record_unsettled(later)
        store._write = real
        with self.assertRaises(TenantLatched):
            self.hold(store)
        self.assertEqual(db().unsettled("tenant_id = 't_c'"), 1)
        writes = []
        store._write = lambda c, d: (writes.append(c.tenant_id), real(c, d))[1]
        for _ in range(3):
            self.hold(store, (base.layer("tenant", "t_b", cost=100),), tenant="t_b")
        self.assertEqual(writes, [])  # never tried for another tenant
        with self.assertRaises(TenantLatched):
            self.hold(store)
        self.assertEqual(writes, ["t_a", "t_a"])  # its own tenant's calls try its two refused charges again
        self.assertIn(bad.charge_id, [c.charge_id for c in store.settle_unsettled("t_a")])  # L4: listed
        self.assertEqual(db().unsettled("tenant_id = 't_a'"), 0)
        with self.assertLogs("gateway.budget_postgres", "ERROR") as logs:
            store.close()
        self.assertIn(f"charge={bad.charge_id} reason=lost_at_close", "".join(logs.output))

    def test_a_settled_row_of_another_tenant_is_an_odd_answer(self) -> None:
        from gateway import budget_postgres
        row = {"tenant_id": "t_b", "late": False, "charge_due": True, "event_due": False, "hold_missing": False}
        with self.assertRaises(BudgetStoreUnavailable):
            budget_postgres._unsettled(row, "t_a")

    def test_an_owed_event_is_emptied_in_the_database_when_written(self) -> None:
        store = self.open()
        c = UnsettledCharge(new_op_id(), "t_a", None, 5, 1, layers=TENANT, charge_due=False, event_due=True,
                            event={"event_id": "e_1"})
        store.record_unsettled(c)
        store.record_unsettled(dataclasses.replace(c, charge_id=new_op_id(), charge_due=True, event_due=False))
        self.assertEqual(db().unsettled("event IS NOT NULL"), 1)
        self.assertTrue(store.mark_event_written("t_a", c.charge_id, "e_hand"))
        self.assertEqual(db().unsettled("event IS NOT NULL"), 0)
        import asyncpg
        with self.assertRaises(asyncpg.CheckViolationError):  # the table itself never keeps an event not owed
            db().admin("UPDATE gateway_budget.unsettled SET event = '{}' WHERE NOT event_due")

    def test_a_record_locks_its_hold_record_so_a_sweep_running_meanwhile_keeps_it(self) -> None:
        # L2: without FOR KEY SHARE in record_unsettled the sweep cannot see the uncommitted row and prunes the record.
        import asyncio

        store = self.open()
        hold = self.hold(store, cost=40)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=40, tokens=1, op_id="op_landed")
        db().advance(7200)

        async def run() -> None:
            first, second = await db().connect(), await db().connect()
            try:
                async with first.transaction():
                    await first.fetch("SELECT gateway_budget.record_unsettled('r1', 'op_landed', 't_a', $1, 40, 1, 40, "
                                      "1, NULL, NULL, NULL, NULL, NULL, NULL, false, NULL, true, false, NULL, "
                                      "'0'::interval)", hold.hold_id)
                    await second.fetch("SET lock_timeout = '2s'")
                    await second.fetch("SELECT gateway_budget.sweep('r1', '5 minutes', '90 days')")
            finally:
                await first.close()
                await second.close()
        asyncio.run(run())
        self.assertEqual(db().count(f"hold_id = '{hold.hold_id}'"), 1)
        self.assertEqual(store.settle_unsettled("t_a"), ())  # replays to the stored answer: nothing more is owed

    def test_rows_that_keep_failing_never_starve_the_rest(self) -> None:
        # L7: 100 rows whose replay always raises (their id already names another request, put in by hand) sort first
        # by id; the good one is still replayed on the next settle, because rows tried longest ago go first.
        db().admin("INSERT INTO gateway_budget.hold (hold_id, tenant_id, cost, tokens, expires_at, state, ended_at, "
                   "request) SELECT 'op_0' || lpad(n::text, 3, '0'), 't_a', 0, 0, 'infinity', 'released', now(), '[]' "
                   "FROM generate_series(1, 100) n")
        db().admin("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, cost, tokens, est_cost, est_tokens, "
                   "kinds, ids, max_cost, max_tokens, late, charge_due, event_due) SELECT 'op_0' || lpad(n::text, 3, "
                   "'0'), 't_a', 1, 1, 0, 0, '{tenant}', '{t_a}', '{100}', '{NULL}', false, true, false "
                   "FROM generate_series(1, 100) n")
        store = self.open()
        good = UnsettledCharge("op_zz", "t_a", None, 7, 1, layers=TENANT)
        store.record_unsettled(good)
        self.assertEqual(len(store.settle_unsettled("t_a")), 101)  # the first 100 tried, all failed
        self.assertEqual(len(store.settle_unsettled("t_a")), 100)  # then the good one, which lands
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [7, 1])

    def test_records_kept_for_due_charges_never_stop_the_prune(self) -> None:
        # L7: 1000 old records the trigger keeps no longer fill the prune's 1000 rows, so a newer one is still pruned.
        db().admin("INSERT INTO gateway_budget.hold (hold_id, tenant_id, cost, tokens, expires_at, state, ended_at, "
                   "sent_at, request) SELECT 'h_' || n, 't_a', 0, 0, now() - interval '3 hours', 'released', "
                   "now() - interval '3 hours' + make_interval(secs => n), NULL, '[]' FROM generate_series(0, 1000) n")
        db().admin("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
                   "est_tokens, late, charge_due, event_due) SELECT 'op_' || n, 't_a', 'h_' || n, 1, 1, 1, 1, false, "
                   "true, false FROM generate_series(0, 999) n")
        self.open().sweep()
        self.assertEqual((db().count("hold_id = 'h_1000'"), db().count("true")), (0, 1000))


if __name__ == "__main__":
    unittest.main()
