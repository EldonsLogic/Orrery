"""PLT-011 part 6 on PostgreSQL (migration 0010): the usage event a crash charge owes, kept with its hold at the mark.

Here: the event as the database stamps and owes it (valid, the time of the charge, nothing else changed); a mark
without an event; the kept event goes with the hold's row; a hold marked before 0010 owes its alert only; the
migration; both mixes of versions, a pooled connection of an older gateway included; the rights. The store-neutral
cases run on both stores from `test_plt_011_crash_event.py`. Without a server every test is skipped; with
REQUIRE_PG_TESTS=1 (CI) that is an error.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plt_011_pg as pg  # noqa: E402
import test_plt_011_postgres as base  # noqa: E402  (its classes are not imported here, so they do not run twice)
from test_plt_011_budget_store import _ctx, _regional, _regional_meter, _req, _transport  # noqa: E402
from test_plt_011_crash_event import _Checks  # noqa: E402
from gateway import BudgetRefusedError, BudgetStoreUnavailable  # noqa: E402

LAYERS = (pg.layer("platform", "platform", cost=10**6), pg.layer("tenant", "t_a", cost=10**6))


def setUpModule() -> None:
    base.setUpModule()


def tearDownModule() -> None:
    base.tearDownModule()


def db() -> pg.Database:
    return base.DB


def owed_events(name: str | None = None) -> list:
    return [r[0] for r in db().admin("SELECT event::text FROM gateway_budget.owed WHERE kind = 'event' ORDER BY 1",
                                     database=name)]


class CrashEventTests(base.PgCase, _Checks):
    def sent(self, store, cost: int = 10, tokens: int = 4):
        hold = store.reserve("t_a", LAYERS, cost_micro_usd=cost, tokens=tokens, attribution=base.WHO, ttl_s=600)
        kept = pg.estimate_event(hold)
        store.mark_sent(hold.hold_id, tenant_id="t_a", event=kept)
        return hold, kept

    def test_the_owed_event_is_the_kept_one_stamped_with_the_time_of_its_charge(self) -> None:
        import json

        store = self.open()
        hold, kept = self.sent(store)
        db().advance(700)
        (before,) = db().admin("SELECT clock_timestamp()")[0]
        self.assertEqual(store.sweep(), (hold.hold_id,))
        (after, ended) = db().admin("SELECT clock_timestamp(), (SELECT ended_at FROM gateway_budget.hold)")[0]
        (row,) = db().admin("SELECT owed_id, tenant_id, claim, event::text FROM gateway_budget.owed WHERE kind = 'event'")
        event = json.loads(row["event"])
        self.assertEqual((row["owed_id"], row["tenant_id"], row["claim"]), (kept["event_id"], "t_a", None))
        self.assertEqual({k: v for k, v in event.items() if k not in ("occurred_at", "recorded_at")},
                         {k: v for k, v in kept.items() if k not in ("occurred_at", "recorded_at")})
        self.valid(event)
        stamp = before.strftime("%Y-%m-%dT%H:%M:%S.") + f"{before.microsecond // 1000:03d}Z"
        self.assertEqual(event["recorded_at"], event["occurred_at"])
        self.assertGreaterEqual(event["occurred_at"], stamp)
        self.assertLessEqual(event["occurred_at"], after.strftime("%Y-%m-%dT%H:%M:%S.") +
                             f"{after.microsecond // 1000:03d}Z")
        self.assertLessEqual(abs((ended - before).total_seconds()), abs((after - before).total_seconds()))
        store.sweep()
        self.assertEqual(len(owed_events()), 1)  # charged once, owed once

    def test_a_mark_without_an_event_is_refused_and_the_hold_is_not_sent(self) -> None:
        store = self.open()
        hold = store.reserve("t_a", LAYERS, cost_micro_usd=10, tokens=4, attribution=base.WHO, ttl_s=600)
        with self.assertRaises(BudgetStoreUnavailable), self.assertLogs("gateway.budget_postgres") as logs:
            store.mark_sent(hold.hold_id, tenant_id="t_a")
        self.assertIn("/22004", "\n".join(logs.output))  # refused as missing, before anything else is read
        wrong = {**pg.estimate_event(hold), "tenant_id": "t_b"}
        with self.assertRaises(BudgetStoreUnavailable), self.assertLogs("gateway.budget_postgres"):
            store.mark_sent(hold.hold_id, tenant_id="t_a", event=wrong)
        self.assertEqual(tuple(db().admin("SELECT sent_at, estimate_event FROM gateway_budget.hold")[0]), (None, None))
        self.assertTrue(store.release(hold.hold_id, tenant_id="t_a"))  # never sent: it ends free

    def test_a_repeat_mark_keeps_the_first_event(self) -> None:
        store = self.open()
        hold, kept = self.sent(store)
        store.mark_sent(hold.hold_id, tenant_id="t_a", event=pg.estimate_event(hold))  # a repeat is harmless
        (row,) = db().admin("SELECT estimate_event->>'event_id' FROM gateway_budget.hold")
        self.assertEqual(row[0], kept["event_id"])

    def test_the_kept_event_goes_with_the_holds_row(self) -> None:
        store = self.open(retention_s=300)
        self.sent(store)
        db().advance(700)
        store.sweep()  # a crash charge
        committed, _ = self.sent(store)
        store.commit(committed.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=4)
        self.assertEqual(db().count("estimate_event IS NOT NULL"), 2)
        db().advance(400)
        store.sweep()  # both rows past their retention: pruned with what they kept
        self.assertEqual(db().count("true"), 0)
        self.assertEqual(len(owed_events()), 1)  # what the crash charge owes outlives the row


    def test_a_mark_waiting_on_a_kept_event_id_holds_no_layer_lock(self) -> None:
        # A mark whose event id another hold's row still has, while a sweep has that row deleted and not committed,
        # waits for that sweep. It waits before it takes any layer lock, so the sweep, which takes layer locks
        # after it deletes, is never stopped by it.
        import threading

        store = self.open()
        first, kept = self.sent(store)
        store.commit(first.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=4)
        second = store.reserve("t_a", LAYERS, cost_micro_usd=10, tokens=4, attribution=base.WHO, ttl_s=600)
        sweep = pg.LayerLock(db(), "", sql=f"DELETE FROM gateway_budget.hold WHERE hold_id = '{first.hold_id}'")
        errors: list = []

        def mark() -> None:
            try:
                store.mark_sent(second.hold_id, tenant_id="t_a",
                                event={**pg.estimate_event(second), "event_id": kept["event_id"]})
            except Exception as exc:  # noqa: BLE001 - reported below
                errors.append(exc)
        with sweep:
            waiter = threading.Thread(target=mark)
            waiter.start()
            db().wait_blocked()
            sweep._loop.run_until_complete(sweep._conn.execute(
                "SET LOCAL lock_timeout = '500ms'; SELECT FROM gateway_budget.layer FOR UPDATE; COMMIT"))
        waiter.join(20)
        self.assertEqual(errors, [])  # the first hold's row is gone, so the second keeps the event
        (row,) = db().admin("SELECT sent_at IS NOT NULL, estimate_event->>'event_id' FROM gateway_budget.hold")
        self.assertEqual(tuple(row), (True, kept["event_id"]))


    def test_a_mark_whose_ttl_ends_while_it_waits_keeps_no_event(self) -> None:
        import threading

        from gateway.budget_store import HoldNotFound

        store = self.open(attempt_timeout_s=6.0, deadline_s=8.0)  # one attempt waits through the whole TTL
        hold = store.reserve("t_a", LAYERS, cost_micro_usd=10, tokens=4, attribution=base.WHO, ttl_s=600)
        errors: list = []

        def mark() -> None:
            try:
                store.mark_sent(hold.hold_id, tenant_id="t_a", event=pg.estimate_event(hold))
            except Exception as exc:  # noqa: BLE001 - checked below
                errors.append(exc)
        with db().lock("tenant"):  # the mark checks the hold, then waits for its layers while the TTL ends
            db().admin("UPDATE gateway_budget.hold SET expires_at = clock_timestamp() + interval '2 seconds'")
            waiter = threading.Thread(target=mark)
            waiter.start()
            db().wait_blocked()
            import time
            time.sleep(2.2)
        waiter.join(20)
        self.assertEqual([type(e) for e in errors], [HoldNotFound])
        self.assertEqual(tuple(db().admin("SELECT sent_at, estimate_event FROM gateway_budget.hold")[0]), (None, None))


class VersionTests(base.PgCase):
    """Migration 0010 and a gateway of version 9 or 10 beside a database of the other version."""

    def database(self, migrations: int) -> tuple[str, dict]:
        name = f"plt011_m10_{migrations}_{os.getpid()}"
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

    def runtime_functions(self, name: str) -> list[str]:
        return [r[0] for r in db().admin(
            "SELECT p.oid::regprocedure::text FROM pg_proc p WHERE p.pronamespace = 'gateway_budget'::regnamespace "
            "AND has_function_privilege('gateway_budget_runtime', p.oid, 'EXECUTE') ORDER BY 1", database=name)]

    def test_migration_0010_runs_on_version_9_only_and_again_after_a_break(self) -> None:
        import asyncpg

        name = f"plt011_m10v_{os.getpid()}"
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        texts = [m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:10]]
        for text in texts[:8]:
            db().admin(text, database=name, script=True)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 9"):
            db().admin(texts[9], database=name, script=True)
        db().admin(texts[8], database=name, script=True)
        state = ("SELECT version, to_regprocedure('gateway_budget.mark_sent_owing(text, text, text, jsonb)') IS NOT NULL "
                 "FROM gateway_budget.schema_version")

        async def broken() -> None:  # the whole file but its COMMIT, then the connection is lost
            conn = await db().connect(name)
            try:
                await conn.execute(texts[9].replace("COMMIT;", ""))
            finally:
                conn.terminate()
        asyncio.run(broken())
        self.assertEqual(tuple(db().admin(state, database=name)[0]), (9, False))  # nothing of it stayed
        db().admin(texts[9], database=name, script=True)
        self.assertEqual(tuple(db().admin(state, database=name)[0]), (10, True))
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 9"):
            db().admin(texts[9], database=name, script=True)

    def test_the_gateways_login_marks_only_through_the_function_that_keeps_the_event(self) -> None:
        v9, v10 = self.runtime_functions(self.database(9)[0]), self.runtime_functions(self.database(10)[0])
        self.assertEqual(sorted(set(v9) - set(v10)), ["gateway_budget.mark_sent(text,text,text)"])
        self.assertEqual(sorted(set(v10) - set(v9)), ["gateway_budget.mark_sent_owing(text,text,text,jsonb)"])
        (f,) = db().admin("SELECT p.prosecdef, p.proconfig, p.proowner::regrole::text AS owner FROM pg_proc p "
                          "WHERE p.oid = 'gateway_budget.mark_sent_owing(text, text, text, jsonb)'::regprocedure")
        self.assertEqual((f["prosecdef"], f["proconfig"], f["owner"]),
                         (True, ["search_path=pg_catalog, gateway_budget, pg_temp"], "gateway_budget_owner"))

    def test_public_runs_none_of_the_marking_functions(self) -> None:
        name = self.database(10)[0]
        rows = db().admin(
            "SELECT p.proname, EXISTS (SELECT FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a "
            "WHERE a.grantee = 0) FROM pg_proc p WHERE p.pronamespace = 'gateway_budget'::regnamespace "
            "AND p.proname IN ('mark_sent', 'mark_sent_owing', 'owe_estimate_charged') ORDER BY 1", database=name)
        self.assertEqual([tuple(r) for r in rows],
                         [("mark_sent", False), ("mark_sent_owing", False), ("owe_estimate_charged", False)])

    def test_a_version_10_gateway_refuses_a_version_9_database(self) -> None:
        name, login = self.database(9)
        store = self.open(connect_args=lambda: login, attempt_timeout_s=0.4, deadline_s=0.8)
        with self.assertRaises(BudgetStoreUnavailable):  # its marks could keep no event
            store.headroom("t_a", base.TENANT)
        # Also when its login may no longer run the old mark (so the list of functions alone would not refuse it).
        db().admin("REVOKE ALL ON FUNCTION gateway_budget.mark_sent FROM gateway_budget_runtime", database=name)
        store = self.open(connect_args=lambda: login, attempt_timeout_s=0.4, deadline_s=0.8)
        with self.assertRaises(BudgetStoreUnavailable):
            store.headroom("t_a", base.TENANT)

    def test_a_version_9_gateway_refuses_a_version_10_database(self) -> None:
        _, login = self.database(10)
        with pg.version_9():
            store = self.open(connect_args=lambda: login, attempt_timeout_s=0.4, deadline_s=0.8)
            with self.assertRaises(BudgetStoreUnavailable):  # its login may run a function it does not know
                store.headroom("t_a", base.TENANT)

    def test_a_pooled_connection_of_a_version_9_gateway_never_sends_a_call_after_the_upgrade(self) -> None:
        name, login = self.database(9)
        calls: list = []
        with pg.version_9():
            store = self.open(connect_args=lambda: login)
            router = _regional(_regional_meter([]), store, _transport(1, 1, calls))
            self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")  # a pooled connection now
            db().admin(pg.MIGRATIONS[9].read_text(encoding="utf-8"), database=name, script=True)
            with self.assertRaises(BudgetRefusedError) as err, self.assertLogs("gateway"):
                router.execute(_ctx(), _req(5, 5))  # its mark is refused; its next connection is refused too
        self.assertEqual((err.exception.reason, calls), ("meter_unavailable", ["t_a"]))  # the second never left
        rows = db().admin("SELECT state, sent_at IS NULL FROM gateway_budget.hold ORDER BY sent_at NULLS LAST",
                          database=name)
        self.assertEqual([tuple(r) for r in rows], [("committed", False), ("open", True)])  # never marked sent
        db().admin("UPDATE gateway_budget.hold SET expires_at = expires_at - interval '700 seconds'", database=name)
        self.open(connect_args=lambda: login).sweep()  # a gateway of version 10: the unsent hold ends free
        rows = db().admin("SELECT state FROM gateway_budget.hold WHERE sent_at IS NULL", database=name)
        self.assertEqual(([r[0] for r in rows], db().admin("SELECT count(*) FROM gateway_budget.owed",
                                                             database=name)[0][0]), (["expired"], 0))  # ended unsent: free

    def test_a_hold_marked_before_0010_owes_its_alert_only(self) -> None:
        name, login = self.database(9)
        with pg.version_9():
            old = self.open(connect_args=lambda: login)
            hold = old.reserve("t_a", base.TENANT, cost_micro_usd=10, tokens=1, attribution=base.WHO, ttl_s=600)
            pg.mark(old, hold, "t_a")
            old.close()
        db().admin(pg.MIGRATIONS[9].read_text(encoding="utf-8"), database=name, script=True)
        db().admin("UPDATE gateway_budget.hold SET expires_at = expires_at - interval '700 seconds'", database=name)
        store = self.open(connect_args=lambda: login)
        self.assertEqual(store.sweep(), (hold.hold_id,))
        kinds = db().admin("SELECT owed_id, kind FROM gateway_budget.owed", database=name)
        self.assertEqual([tuple(k) for k in kinds], [(hold.hold_id, "estimate_charged")])  # no event is guessed


if __name__ == "__main__":
    unittest.main()
