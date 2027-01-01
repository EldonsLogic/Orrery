"""PLT-011 slice D on PostgreSQL (migration 0007): the budget housekeeper and the read behind its alarm.

Two housekeepers at once charge each hold once and send each alert once; a due release that is retried on every pass still grows old and
raises the alarm; a database that is out is survived and tried again; one tenant's failing alert holds up nobody;
migration 0007 and a gateway beside a database of the other version. Without a server every test is skipped; with
REQUIRE_PG_TESTS=1 (CI) that is an error.
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plt_011_pg as pg  # noqa: E402
import test_plt_011_postgres as base  # noqa: E402  (its classes are not imported here, so they do not run twice)
from test_plt_011_budget_store import _regional, _regional_meter, _transport  # noqa: E402
from test_plt_011_postgres_release import bare_hold, due_row, hold_lock  # noqa: E402
from gateway import BudgetStoreUnavailable  # noqa: E402
from gateway import budget_postgres  # noqa: E402
from gateway.budget_store import Backlog, OldestItem  # noqa: E402
from gateway.housekeeper import BudgetHousekeeper, HousekeeperConfig  # noqa: E402

CONFIG = dict(interval_s=10.0, owed_alarm_s=300.0, release_alarm_s=300.0, stale_alarm_s=600.0, delivery_limit=1000,
              delivery_deadline_s=30.0, max_backoff_s=80.0, charge_alarm_s=300.0, settle_limit=100)
B_LAYERS = (pg.layer("tenant", "t_b", cost=10_000),)
LAYERS = (pg.layer("tenant", "t_a", cost=10_000),)


def setUpModule() -> None:
    base.setUpModule()


def tearDownModule() -> None:
    base.tearDownModule()


def db() -> pg.Database:
    return base.DB


class HousekeeperTests(base.PgCase):
    def keeper(self, store, alerts: list | None = None, sink=None, **kw) -> BudgetHousekeeper:
        router = _regional(_regional_meter([]), store, _transport(1, 1), alerts=alerts)
        if sink is not None:
            router._alert_sink = sink
        keeper = BudgetHousekeeper(router, HousekeeperConfig(**{**CONFIG, **kw}))
        self.addCleanup(keeper.stop, 5)
        return keeper

    def crash(self, store, tenant: str = "t_a") -> str:
        hold = self.hold(store, layers=LAYERS if tenant == "t_a" else B_LAYERS, tenant=tenant)
        pg.mark(store, hold, tenant)
        return hold.hold_id

    def test_the_backlog_read_gives_ids_ages_and_counts(self) -> None:
        store = self.open()
        self.assertEqual(store.backlog(), Backlog(0, 0, None, None))
        hold_id = self.crash(store)
        db().advance(700)
        store.sweep()  # owes the crash alert
        bare_hold("hold_due")
        due_row("op_due", "t_a", "hold_due")
        db().admin("UPDATE gateway_budget.owed SET owed_at = now() - interval '120 seconds'")
        db().admin("UPDATE gateway_budget.unsettled SET recorded_at = now() - interval '200 seconds'")
        got = store.backlog()
        # The crash charge owes its alert and its usage event (migration 0010); at the same age, the lower id is first.
        (event_id,) = db().admin("SELECT owed_id FROM gateway_budget.owed WHERE kind = 'event'")[0]
        self.assertEqual((got.owed, got.releases_due, min(event_id, hold_id)), (2, 1, event_id))
        self.assertEqual(got.oldest_owed, OldestItem(event_id, "event", "t_a", got.oldest_owed.age_s))
        self.assertEqual(got.oldest_release, OldestItem("op_due", "release", "t_a", got.oldest_release.age_s,
                                                        "hold_due"))
        self.assertAlmostEqual(got.oldest_owed.age_s, 120, delta=5)
        self.assertAlmostEqual(got.oldest_release.age_s, 200, delta=5)

    def test_the_backlog_read_counts_due_releases_only_and_never_gives_a_negative_age(self) -> None:
        store = self.open()
        hold_id = self.crash(store)
        db().advance(700)
        store.sweep()
        for op, hold in (("op_due", "hold_due"), ("op_done", "hold_done")):
            bare_hold(hold)
            due_row(op, "t_a", hold)
        db().admin("UPDATE gateway_budget.unsettled SET release_due = false, release_end = 'released' "
                   "WHERE charge_id = 'op_done'")  # a release that landed is not due
        # A database clock stepped back: the rows look owed or written down in the future.
        db().admin("UPDATE gateway_budget.owed SET owed_at = now() + interval '1 hour'")  # one time for every row
        db().admin("UPDATE gateway_budget.unsettled SET recorded_at = clock_timestamp() + interval '1 hour'")
        (event_id,) = db().admin("SELECT owed_id FROM gateway_budget.owed WHERE kind = 'event'")[0]
        self.assertLess(event_id, hold_id)  # the same age: the lower id is the oldest
        self.assertEqual(store.backlog(), Backlog(2, 1, OldestItem(event_id, "event", "t_a", 0.0),
                                                  OldestItem("op_due", "release", "t_a", 0.0, "hold_due")))

    def test_the_backlog_read_is_one_snapshot(self) -> None:
        # STABLE (ADR-0138 decision 3): its counts and its oldest items come from one snapshot, so they agree.
        self.assertEqual(db().admin("SELECT provolatile::text FROM pg_proc WHERE oid = "
                                    "'gateway_budget.backlog_age(text)'::regprocedure")[0][0], "s")

    def test_two_housekeepers_at_once_charge_each_hold_once_and_send_each_alert_once(self) -> None:
        seed = self.open()
        holds = {self.crash(seed) for _ in range(300)}
        db().advance(700)
        sent, lock = [], threading.Lock()

        def sink(alert):
            with lock:
                sent.append(alert.hold_id)
        keepers = [self.keeper(self.open(), sink=sink) for _ in range(2)]
        for _ in range(2):
            threads = [threading.Thread(target=k.run_once, args=("r1",)) for k in keepers]
            for t in threads:
                t.start()
            for t in threads:
                t.join(120)
        self.assertEqual(sorted(sent), sorted(holds))  # each once, none lost
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([3000, 300], [0, 0]))  # each charged once
        self.assertEqual(seed.backlog(), Backlog(0, 0, None, None))

    def test_a_due_release_retried_on_every_pass_still_grows_old_and_raises_the_alarm(self) -> None:
        store = self.open(attempt_timeout_s=0.4, deadline_s=0.8)
        bare_hold("hold_stuck")
        due_row("op_stuck", "t_a", "hold_stuck")
        db().admin("UPDATE gateway_budget.unsettled SET recorded_at = now() - interval '400 seconds'")
        keeper = self.keeper(store)
        with hold_lock("hold_stuck"), self.assertLogs("gateway.housekeeper", logging.ERROR) as logs:
            self.assertEqual(keeper.run_once("r1"), ())
        tried = db().admin("SELECT tried_at > now() - interval '60 seconds', release_due FROM gateway_budget.unsettled")
        self.assertEqual(tuple(tried[0]), (True, True))  # tried just now, and still due
        self.assertIn("release due old: region=r1 op=op_stuck hold=hold_stuck tenant=t_a age_s=4", logs.output[0])

    def test_a_database_that_is_out_is_survived_and_tried_again(self) -> None:
        store = self.open()
        hold_id = self.crash(store)
        db().advance(700)
        alerts = []
        keeper = self.keeper(store, alerts)
        real = store._db.call
        with mock.patch.object(store._db, "call", side_effect=BudgetStoreUnavailable("budget store unavailable")):
            self.assertEqual(keeper.run_once("r1"), ("settle", "sweep", "deliver", "backlog"))
            self.assertEqual(keeper.run_once("r1"), ("settle", "sweep", "deliver", "backlog"))
        self.assertEqual([keeper.next_wait("r1", s) for s in ("settle", "sweep", "deliver", "backlog")], [40.0] * 4)
        self.assertIs(store._db.call.__func__, real.__func__)
        self.assertEqual(keeper.run_once("r1"), ())
        self.assertEqual([keeper.next_wait("r1", s) for s in ("settle", "sweep", "deliver", "backlog")], [10.0] * 4)
        self.assertEqual([a.hold_id for a in alerts], [hold_id])

    def test_one_tenants_failing_alert_never_holds_up_another(self) -> None:
        store = self.open()
        self.crash(store, "t_a")
        b = self.crash(store, "t_b")
        db().advance(700)
        sent = []

        def sink(alert):
            if alert.tenant_id == "t_a":
                raise ConnectionError("down for t_a")
            sent.append(alert.hold_id)
        self.keeper(store, sink=sink).run_once("r1")
        self.assertEqual(sent, [b])
        self.assertEqual([i.tenant_id for i in store.owed("t_a")], ["t_a"])

    def test_an_odd_backlog_answer_fails_closed(self) -> None:
        store = self.open()
        row = {"owed": 1, "owed_age_s": 5.0, "owed_id": None, "owed_kind": None, "owed_tenant": None,
               "releases_due": 0, "release_age_s": None, "release_op": None, "release_hold": None,
               "release_tenant": None}
        for odd in (row, {**row, "owed": 0, "releases_due": -1}, {**row, "owed_id": "h", "owed_kind": "overrun",
                                                                   "owed_tenant": "t_a", "owed_age_s": "5"}):
            with self.subTest(odd=odd), mock.patch.object(store._db, "call", return_value=[odd]), \
                    self.assertLogs("gateway.budget_postgres", logging.ERROR), \
                    self.assertRaises(BudgetStoreUnavailable):
                store.backlog()


class VersionTests(base.PgCase):
    """Migration 0007, and a gateway of version 6 or 7 beside a database of the other version."""

    def database(self, migrations: int) -> tuple[str, dict]:
        name = f"plt011_m7_{migrations}_{os.getpid()}"
        user, password = f"{name}_gw", os.urandom(8).hex()
        self.addCleanup(db().admin, f"DROP ROLE IF EXISTS {user}", database="postgres")
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        for migration in pg.MIGRATIONS[:migrations]:
            db().admin(migration.read_text(encoding="utf-8"), database=name, script=True)
        db().admin("INSERT INTO gateway_budget.store_region (region) VALUES ('r1')", database=name)
        db().admin(f"CREATE ROLE {user} LOGIN PASSWORD '{password}' IN ROLE gateway_budget_runtime", database=name)
        db().admin(f"GRANT CONNECT ON DATABASE {name} TO {user}", database=name)
        return name, {**db().login(), "database": name, "user": user, "password": password}

    def test_migration_0007_runs_on_version_6_only_and_again_after_a_break(self) -> None:
        import asyncpg

        name = f"plt011_m7v_{os.getpid()}"
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        texts = [m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:7]]
        for text in texts[:5]:
            db().admin(text, database=name, script=True)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 6"):
            db().admin(texts[6], database=name, script=True)
        db().admin(texts[5], database=name, script=True)
        version = "SELECT version FROM gateway_budget.schema_version"
        read = "SELECT to_regprocedure('gateway_budget.backlog_age(text)') IS NOT NULL"

        async def broken() -> None:  # the whole file but its COMMIT, then the connection is lost
            conn = await db().connect(name)
            try:
                await conn.execute(texts[6].replace("COMMIT;", ""))
            finally:
                conn.terminate()
        asyncio.run(broken())
        self.assertEqual((db().admin(version, database=name)[0][0], db().admin(read, database=name)[0][0]),
                         (6, False))
        db().admin(texts[6], database=name, script=True)
        self.assertEqual((db().admin(version, database=name)[0][0], db().admin(read, database=name)[0][0]),
                         (7, True))
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 6"):
            db().admin(texts[6], database=name, script=True)

    def test_only_the_gateway_role_may_run_the_read_and_it_checks_the_region(self) -> None:
        grants = db().admin(
            "SELECT has_function_privilege('gateway_budget_runtime', 'gateway_budget.backlog_age(text)', 'EXECUTE'), "
            "EXISTS (SELECT FROM pg_proc p, aclexplode(p.proacl) a WHERE p.oid = "
            "'gateway_budget.backlog_age(text)'::regprocedure AND a.grantee = 0)")
        self.assertEqual(tuple(grants[0]), (True, False))
        store = self.open()
        store.region = "r2"
        with self.assertRaises(BudgetStoreUnavailable):
            store.backlog()

    def test_a_version_7_gateway_on_a_version_6_database_serves_calls_and_only_its_alarm_fails(self) -> None:
        with pg.version_9():  # as the gateway of that version (no event kept at the mark)
            name, login = self.database(6)
            store = self.open(connect_args=lambda: login)
            hold = self.hold(store, layers=LAYERS)
            pg.mark(store, hold, "t_a")
            router = _regional(_regional_meter([]), store, _transport(1, 1), alerts=(alerts := []))
            now = [1000.0]
            keeper = BudgetHousekeeper(router, HousekeeperConfig(**CONFIG), clock=lambda: now[0])
            db().admin("UPDATE gateway_budget.hold SET expires_at = expires_at - interval '700 seconds'", database=name)
            with self.assertLogs("gateway.housekeeper", logging.WARNING):
                self.assertEqual(keeper.run_due("r1"), ("settle", "backlog"))  # both need 0007 or 0008
            self.assertEqual([a.hold_id for a in alerts], [hold.hold_id])
            # The read and the settle step fail on every try, and only they back off: sweep and delivery keep their
            # interval.
            ran = []
            with mock.patch.object(store, "sweep", side_effect=lambda: ran.append("sweep") or ()), \
                    mock.patch.object(router, "deliver_owed", side_effect=lambda *a, **k: ran.append("deliver") or 0), \
                    self.assertLogs("gateway.housekeeper", logging.WARNING):
                for _ in range(6):
                    now[0] += CONFIG["interval_s"]
                    keeper.run_due("r1")  # the read runs again at the second pass, then at the sixth
            self.assertEqual(ran, ["sweep", "deliver"] * 6)
            self.assertEqual([keeper.next_wait("r1", s) for s in ("settle", "sweep", "deliver", "backlog")],
                             [80.0, 10.0, 10.0, 80.0])

    def test_a_version_6_gateway_refuses_a_version_7_database(self) -> None:
        # Its login may run a function a version-6 gateway does not know (the role check of every version).
        with mock.patch.object(budget_postgres, "_ROLE_CHECK",
                               budget_postgres._ROLE_CHECK.replace(", 'backlog_age'", "")):
            store = self.open(attempt_timeout_s=0.4, deadline_s=0.8)
            with self.assertRaises(BudgetStoreUnavailable):
                store.headroom("t_a", base.TENANT)


if __name__ == "__main__":
    unittest.main()
