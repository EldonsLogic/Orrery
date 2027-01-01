"""PLT-011 slice C1b on PostgreSQL (migration 0006): the alert of a crash charge, with real gateway processes.

A sent hold whose gateway stopped is charged its estimate by `sweep`; the same transaction owes one `estimate_charged`
alert. Here: a gateway killed after its mark, then a deliverer killed before its acknowledgement (sent again: at least
once); a failed alert write undoes the charge; two sweeps at once; a release that lands first owes nothing; the prune
keeps what the alert still needs; the alert writer's fixed search path; the migration and both mixes of versions.
The store-neutral cases run on both stores from `test_plt_011_owed.py`. Without a server every test is skipped; with
REQUIRE_PG_TESTS=1 (CI) that is an error.
"""
from __future__ import annotations

import json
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
from test_plt_011_postgres_release import due_row, fail_updates_of, hold_state  # noqa: E402
from gateway import BudgetStoreUnavailable  # noqa: E402
from gateway import budget_postgres  # noqa: E402
from gateway.budget_store import OverrunAlert, new_op_id  # noqa: E402

A = [("tenant", "t_a", 10_000)]
LAYERS = (pg.layer("tenant", "t_a", cost=10_000),)
NEW_CHECK = "\n        OR to_regprocedure('gateway_budget.owe_estimate_charged(text[])') IS NULL"


def setUpModule() -> None:
    base.setUpModule()


def tearDownModule() -> None:
    base.tearDownModule()


def db() -> pg.Database:
    return base.DB


def crash_alerts() -> list[tuple]:
    return [tuple(r) for r in db().admin(
        "SELECT owed_id, tenant_id, over_cost, over_tokens, late, claim IS NULL FROM gateway_budget.owed "
        "WHERE kind = 'estimate_charged' ORDER BY owed_id")]


def end_claims() -> None:
    db().admin("UPDATE gateway_budget.owed SET leased_until = leased_until - interval '3601 seconds'")


class CrashAlertTests(base.PgCase):
    start, go, kill = base.ProcessTests.start, base.ProcessTests.go, base.ProcessTests.kill

    def sent(self, store, cost: int = 10):
        hold = self.hold(store, layers=LAYERS, cost=cost)
        pg.mark(store, hold, "t_a")
        return hold

    def deliverer(self, ack: bool = True):
        (w,) = self.start([dict(job="deliver", layers=A, ack=ack)])
        self.go(w)
        self.assertEqual(w.stdout.readline().strip(), "claimed")
        self.go(w)
        return w, json.loads(w.stdout.readline())

    def test_a_gateway_killed_after_its_mark_owes_one_alert_sent_again_after_a_killed_deliverer(self) -> None:
        (w,) = self.start([dict(job="one_call", layers=A, steps=["mark"])])
        self.go(w)
        self.assertEqual(w.stdout.readline().strip(), "reserved")
        self.go(w)
        self.assertEqual(w.stdout.readline().strip(), "marked")
        self.kill(w)  # the call left; its gateway is gone
        (hold_id,) = db().admin("SELECT hold_id FROM gateway_budget.hold")[0]
        db().advance(700)
        self.assertEqual(self.open().sweep(), (hold_id,))
        self.assertEqual(crash_alerts(), [(hold_id, "t_a", 10, 1, True, True)])
        first, once = self.deliverer(ack=False)
        # And the usage event kept at the mark (migration 0010), under its own event id.
        (event_id,) = db().admin("SELECT owed_id FROM gateway_budget.owed WHERE kind = 'event'")[0]
        self.assertEqual(once, sorted([[event_id, "event", event_id], [hold_id, "estimate_charged", None]]))
        self.kill(first)  # sent, never acknowledged
        self.assertEqual(self.deliverer()[1], [])  # held by the dead deliverer until its claim ends
        end_claims()
        w, again = self.deliverer()
        self.assertEqual(again, once)  # at least once: the receiver drops the repeat by hold id and kind
        self.go(w)
        self.assertEqual((w.stdout.readline().strip(), crash_alerts()), ("2", []))
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [10, 1])  # charged once

    def test_an_alert_that_cannot_be_written_undoes_its_charge(self) -> None:
        store = self.open()
        hold = self.sent(store)
        db().advance(700)
        db().admin("CREATE FUNCTION public.c445_fail() RETURNS trigger LANGUAGE plpgsql AS "
                   "$$ BEGIN RAISE EXCEPTION 'broken on purpose'; END $$")
        self.addCleanup(db().admin, "DROP FUNCTION IF EXISTS public.c445_fail() CASCADE")
        db().admin("CREATE TRIGGER c445_fail BEFORE INSERT ON gateway_budget.owed FOR EACH ROW "
                   "WHEN (NEW.kind = 'estimate_charged') EXECUTE FUNCTION public.c445_fail()")
        with self.assertRaises(BudgetStoreUnavailable):
            store.sweep()
        self.assertEqual((hold_state(hold.hold_id)[0], db().totals("tenant", "t_a", "t_a")[0], crash_alerts()),
                         ("open", [0, 0], []))  # one transaction: no charge without its alert
        db().admin("DROP FUNCTION public.c445_fail() CASCADE")
        self.assertEqual(store.sweep(), (hold.hold_id,))
        self.assertEqual((hold_state(hold.hold_id)[0], db().totals("tenant", "t_a", "t_a")[0]), ("expired", [10, 1]))
        self.assertEqual(len(crash_alerts()), 1)

    def test_two_sweeps_at_once_owe_one_alert_per_charge(self) -> None:
        stores = (self.open(), self.open())
        holds = {self.sent(stores[0], cost=3).hold_id for _ in range(300)}
        db().advance(700)
        swept, errors = [], []

        def run(store):
            try:
                swept.extend(store.sweep())
            except BaseException as exc:  # noqa: BLE001 - reported below
                errors.append(exc)
        threads = [threading.Thread(target=run, args=(s,)) for s in stores]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual((sorted(swept), sorted(a[0] for a in crash_alerts())), (sorted(holds), sorted(holds)))
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [900, 300])

    def test_a_release_that_lands_in_the_sweep_or_stays_due_owes_nothing(self) -> None:
        store = self.open()
        lands, stuck = self.sent(store), self.sent(store)
        due_row(new_op_id(), "t_a", lands.hold_id)
        due_row(new_op_id(), "t_a", stuck.hold_id)
        db().advance(700)
        clean = fail_updates_of(stuck.hold_id)
        self.addCleanup(clean)
        self.assertEqual(store.sweep(), ())  # one released by the sweep's retry, one still due: neither charged
        self.assertEqual((hold_state(lands.hold_id)[0], hold_state(stuck.hold_id)[0]), ("released", "open"))
        clean()
        store.sweep()
        self.assertEqual((hold_state(stuck.hold_id)[0], crash_alerts(), db().totals("tenant", "t_a", "t_a")[0]),
                         ("released", [], [0, 0]))

    def test_the_prune_keeps_what_a_crash_alert_still_needs(self) -> None:
        store = self.open()
        hold = self.sent(store)
        db().advance(700)
        store.sweep()
        # The release that arrived too late, finished 100 days ago, and the hold record past its retention.
        db().admin("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
                   "est_tokens, late, charge_due, event_due, release_end) "
                   "VALUES ('op_late', 't_a', $1, 0, 0, 0, 0, false, false, false, 'too_late')", hold.hold_id)
        db().admin("BEGIN; SET LOCAL session_replication_role = replica; UPDATE gateway_budget.unsettled SET "
                   "finished_at = now() - interval '100 days'; COMMIT", script=True)
        db().advance(4000)
        store.sweep()
        self.assertEqual(db().admin("SELECT charge_id FROM gateway_budget.unsettled")[0][0], "op_late")  # kept
        self.assertEqual(db().count("true"), 0)  # the hold record is pruned; the alert carries what it needs
        # The alert and the usage event carry what they need (migration 0010 keeps the event under its own id).
        item, ev = sorted(store.claim_owed("t_a", claim="c_1"), key=lambda i: i.kind)
        self.assertEqual(item.alert, OverrunAlert("estimate_charged", "t_a", hold.hold_id, 10, 1, True))
        self.assertEqual((ev.event["data"]["hold_id"], ev.event["data"]["estimate"]), (hold.hold_id, True))
        self.assertEqual(store.ack_owed("t_a", "c_1", (item.key, ev.key)), 2)
        store.sweep()
        self.assertEqual(db().admin("SELECT count(*) FROM gateway_budget.unsettled")[0][0], 0)  # now it goes

    def test_the_alert_writer_has_a_fixed_search_path_and_only_the_sweep_runs_it(self) -> None:
        # Internal: it runs inside `sweep` with the sweep's rights; the gateway's login may not run it.
        (f,) = db().admin("SELECT p.prosecdef, p.proconfig, has_function_privilege('gateway_budget_runtime', p.oid, "
                          "'EXECUTE') AS run, has_function_privilege($1, p.oid, 'EXECUTE') AS login FROM pg_proc p "
                          "WHERE p.oid = 'gateway_budget.owe_estimate_charged(text[])'::regprocedure", db().user)
        self.assertEqual((f["prosecdef"], f["run"], f["login"]), (False, False, False))
        self.assertEqual(f["proconfig"], ["search_path=pg_catalog, gateway_budget, pg_temp"])


class VersionTests(base.PgCase):
    """Migration 0006 and a gateway of version 5 or 6 beside a database of the other version."""

    def database(self, migrations: int) -> tuple[str, dict]:
        name = f"plt011_m6_{migrations}_{os.getpid()}"
        user, password = f"{name}_gw", os.urandom(8).hex()
        self.addCleanup(db().admin, f"DROP ROLE IF EXISTS {user}", database="postgres")  # after the database
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        for migration in pg.MIGRATIONS[:migrations]:
            db().admin(migration.read_text(encoding="utf-8"), database=name, script=True)
        db().admin("INSERT INTO gateway_budget.store_region (region) VALUES ('r1')", database=name)
        db().admin(f"CREATE ROLE {user} LOGIN PASSWORD '{password}' IN ROLE gateway_budget_runtime", database=name)
        db().admin(f"GRANT CONNECT ON DATABASE {name} TO {user}", database=name)
        return name, {**db().login(), "database": name, "user": user, "password": password}

    def runtime_functions(self, name: str | None = None) -> list[str]:
        return [r[0] for r in db().admin(
            "SELECT p.oid::regprocedure::text FROM pg_proc p WHERE p.pronamespace = 'gateway_budget'::regnamespace "
            "AND has_function_privilege('gateway_budget_runtime', p.oid, 'EXECUTE') ORDER BY 1", database=name)]

    def test_migration_0006_runs_on_version_5_only_and_again_after_a_break(self) -> None:
        import asyncio
        import asyncpg

        name = f"plt011_m6v_{os.getpid()}"
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        texts = [m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:6]]
        for text in texts[:4]:
            db().admin(text, database=name, script=True)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 5"):
            db().admin(texts[5], database=name, script=True)
        db().admin(texts[4], database=name, script=True)
        version = "SELECT version FROM gateway_budget.schema_version"
        owing = "SELECT to_regprocedure('gateway_budget.owe_estimate_charged(text[])') IS NOT NULL"

        async def broken() -> None:  # the whole file but its COMMIT, then the connection is lost
            conn = await db().connect(name)
            try:
                await conn.execute(texts[5].replace("COMMIT;", ""))
            finally:
                conn.terminate()
        asyncio.run(broken())
        self.assertEqual((db().admin(version, database=name)[0][0], db().admin(owing, database=name)[0][0]),
                         (5, False))  # nothing of it stayed
        db().admin(texts[5], database=name, script=True)
        self.assertEqual((db().admin(version, database=name)[0][0], db().admin(owing, database=name)[0][0]),
                         (6, True))
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 5"):
            db().admin(texts[5], database=name, script=True)

    def test_a_version_6_gateway_refuses_a_version_5_database(self) -> None:
        name, login = self.database(5)
        store = self.open(connect_args=lambda: login, attempt_timeout_s=0.4, deadline_s=0.8)
        with self.assertRaises(BudgetStoreUnavailable):  # its sweep could charge without owing the alert
            store.headroom("t_a", base.TENANT)
        # 0006 gives the gateway's login no new function, so a version-5 gateway's own check still passes.
        self.assertEqual(self.runtime_functions(name), self.runtime_functions(self.database(6)[0]))

    def test_a_version_5_gateway_works_on_a_version_6_database_and_leaves_the_alert_to_a_version_6_one(self) -> None:
        with pg.version_9():  # as the gateway of that version (no event kept at the mark)
            # On a database of version 6 exactly (0007 would give the login a function neither of the two knows).
            name, login = self.database(6)
            v6_check = budget_postgres._ROLE_CHECK.replace(", 'backlog_age'", "")
            events, alerts = [], []
            with mock.patch.object(budget_postgres, "_ROLE_CHECK", v6_check.replace(NEW_CHECK, "")), \
                    mock.patch.object(budget_postgres, "_ALERT_KINDS", ("overrun", "platform_over_cap")):
                self.assertNotIn("owe_estimate_charged", budget_postgres._ROLE_CHECK)  # the check of version 5
                old = self.open(connect_args=lambda: login)
                hold = old.reserve("t_a", base.TENANT, cost_micro_usd=10, tokens=1, attribution=base.WHO, ttl_s=600)
                pg.mark(old, hold, "t_a")
                db().admin("UPDATE gateway_budget.hold SET expires_at = expires_at - interval '700 seconds'",
                           database=name)
                self.assertEqual(old.sweep(), (hold.hold_id,))  # the database owes the alert, whoever sweeps
                router = _regional(_regional_meter(events), old, _transport(1, 1), alerts=alerts)
                with self.assertLogs("gateway.budget_postgres", logging.ERROR):
                    self.assertEqual(router.deliver_owed(old), 0)  # a kind it does not know: logged, never sent
            owed = "SELECT count(*) FROM gateway_budget.owed WHERE kind = 'estimate_charged'"
            self.assertEqual((alerts, db().admin(owed, database=name)[0][0]), ([], 1))  # still owed
            db().admin("UPDATE gateway_budget.owed SET leased_until = leased_until - interval '3601 seconds'",
                       database=name)
            with mock.patch.object(budget_postgres, "_ROLE_CHECK", v6_check):
                store = self.open(connect_args=lambda: login)
                router = _regional(_regional_meter(events), store, _transport(1, 1), alerts=alerts)
                self.assertEqual(router.deliver_owed(store), 1)
            self.assertEqual(alerts, [OverrunAlert("estimate_charged", "t_a", hold.hold_id, 10, 1, True)])

if __name__ == "__main__":
    unittest.main()
