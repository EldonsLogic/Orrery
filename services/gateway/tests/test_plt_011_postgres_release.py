"""PLT-011 slice C2 on PostgreSQL (migration 0005): a release the gateway could not confirm is written down and retried
with its own operation id until its hold has ended, by any process, never refusing its tenant; finished unsettled rows
are pruned by `sweep`, never one with anything still due. Without a server every test is skipped; with
REQUIRE_PG_TESTS=1 (CI) that is an error. How to run: services/gateway/README.md.
"""
from __future__ import annotations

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
from gateway import BudgetStoreUnavailable  # noqa: E402
from gateway import budget_postgres  # noqa: E402
from gateway.budget_store import new_op_id  # noqa: E402

B_LAYERS = (pg.layer("tenant", "t_b", cost=100),)


def setUpModule() -> None:
    base.setUpModule()


def tearDownModule() -> None:
    base.tearDownModule()


def db() -> pg.Database:
    return base.DB


def rows(sql: str, *args) -> list[tuple]:
    return [tuple(r) for r in db().admin(sql, *args)]


def releases() -> list[tuple]:
    return rows("SELECT tenant_id, hold_id, release_due, release_end FROM gateway_budget.unsettled "
                "WHERE release_due OR release_end IS NOT NULL ORDER BY recorded_at, charge_id")


def hold_state(hold_id: str) -> tuple:
    return rows("SELECT state, op_id FROM gateway_budget.hold WHERE hold_id = $1", hold_id)[0]


def hold_lock(hold_id: str) -> pg.LayerLock:
    """Another transaction holding the hold's row, so release_hold waits for it and fails at its lock time limit."""
    return pg.LayerLock(db(), "", f"SELECT FROM gateway_budget.hold WHERE hold_id = '{hold_id}' FOR UPDATE")


class ReleaseRetryTests(base.PgCase):
    def fast(self, **kw):
        # A short deadline: a release that waits for a locked hold gives up quickly.
        return self.open(attempt_timeout_s=0.4, deadline_s=0.8, **kw)

    def sent_hold(self, store, tenant: str = "t_a", cost: int = 10):
        layers = base.TENANT if tenant == "t_a" else B_LAYERS
        hold = self.hold(store, layers=layers, cost=cost, tenant=tenant)
        store.mark_sent(hold.hold_id, tenant_id=tenant)
        return hold

    def failed_release(self, store, hold, tenant: str = "t_a") -> None:
        with hold_lock(hold.hold_id):
            with self.assertRaises(BudgetStoreUnavailable):
                store.release(hold.hold_id, tenant_id=tenant)

    def test_a_failed_release_is_written_down_and_lands_in_another_process(self) -> None:
        store = self.fast()
        hold = self.sent_hold(store)
        self.failed_release(store, hold)
        self.assertEqual(releases(), [("t_a", hold.hold_id, True, None)])  # written down, not in memory
        self.assertEqual(store._releases, {})
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([0, 0], [10, 1]))  # counts at its estimate meanwhile
        store.close()  # the process that failed is gone
        other = self.open()
        other.sweep()
        (op_id,) = rows("SELECT charge_id FROM gateway_budget.unsettled")[0]
        self.assertEqual(releases(), [("t_a", hold.hold_id, False, "released")])
        self.assertEqual(hold_state(hold.hold_id), ("released", op_id))  # with the operation id of the first try
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([0, 0], [0, 0]))

    def test_the_tenants_next_reservation_retries_it_and_is_never_refused_for_it(self) -> None:
        store = self.fast()
        hold = self.sent_hold(store)
        self.failed_release(store, hold)
        self.hold(store)  # the lock is gone: this reservation settles the release first, and is held
        self.assertEqual(releases(), [("t_a", hold.hold_id, False, "released")])
        self.assertEqual(hold_state(hold.hold_id)[0], "released")

    def test_a_release_still_waiting_never_refuses_its_tenant_or_another(self) -> None:
        store = self.fast()
        hold = self.sent_hold(store)
        with hold_lock(hold.hold_id):
            with self.assertRaises(BudgetStoreUnavailable):
                store.release(hold.hold_id, tenant_id="t_a")
            self.hold(store)  # the hold is still locked: the retry skips it, the reservation goes on
            self.hold(store, layers=B_LAYERS, tenant="t_b")
            self.assertEqual(releases(), [("t_a", hold.hold_id, True, None)])
        self.assertEqual(store.settle_unsettled("t_a"), ())  # a due release is not a charge: nothing for a person

    def test_a_release_kept_in_memory_while_the_database_is_out_lands_once_with_its_own_id(self) -> None:
        store = self.open()
        hold = self.sent_hold(store)
        real = store._db.call
        lost = {"release": 1, "record_release": 1}

        def flaky(op, sql, args, deadline_s):
            if lost.get(op):
                lost[op] -= 1
                if op == "release":
                    real(op, sql, args, deadline_s)  # it lands, and its answer is lost
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(op, sql, args, deadline_s)
        store._db.call = flaky
        with self.assertRaises(BudgetStoreUnavailable):
            store.release(hold.hold_id, tenant_id="t_a")
        ((op_id, kept),) = store._releases.items()
        self.assertEqual(kept, ("t_a", hold.hold_id))
        self.assertEqual(releases(), [])
        self.hold(store)  # the tenant's next reservation writes it down
        self.assertEqual(store._releases, {})
        self.assertEqual(releases(), [("t_a", hold.hold_id, False, "released")])  # the first try had landed
        self.assertEqual(rows("SELECT charge_id FROM gateway_budget.unsettled"), [(op_id,)])
        self.assertEqual(hold_state(hold.hold_id), ("released", op_id))

    def test_sweep_writes_down_what_this_process_kept(self) -> None:
        store = self.open()
        hold = self.sent_hold(store)
        real = store._db.call
        down = {"release": 1, "record_release": 1}

        def flaky(op, sql, args, deadline_s):
            if down.get(op):
                down[op] -= 1
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(op, sql, args, deadline_s)
        store._db.call = flaky
        with self.assertRaises(BudgetStoreUnavailable):
            store.release(hold.hold_id, tenant_id="t_a")
        self.assertEqual(len(store._releases), 1)
        db().advance(700)  # past the TTL: the kept release still comes first
        self.assertEqual(store.sweep(), ())
        self.assertEqual(store._releases, {})
        self.assertEqual(releases(), [("t_a", hold.hold_id, False, "released")])
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([0, 0], [0, 0]))

    def test_at_most_so_many_releases_are_kept_in_memory(self) -> None:
        store = self.open()
        first, second = self.sent_hold(store), self.sent_hold(store)
        store._db.call = lambda *a: (_ for _ in ()).throw(BudgetStoreUnavailable("budget store unavailable"))
        with mock.patch.object(budget_postgres, "_MAX_KEPT_RELEASES", 1):
            with self.assertRaises(BudgetStoreUnavailable):
                store.release(first.hold_id, tenant_id="t_a")
            with self.assertLogs("gateway.budget_postgres", logging.ERROR) as logs, \
                    self.assertRaises(BudgetStoreUnavailable):
                store.release(second.hold_id, tenant_id="t_a")
        self.assertEqual(list(store._releases.values()), [("t_a", first.hold_id)])
        self.assertIn(f"budget hold release dropped, too many kept in this process: tenant=t_a hold={second.hold_id}",
                      logs.output[0])

    def test_a_release_that_keeps_failing_never_holds_back_another(self) -> None:
        store = self.fast()
        bad, good = self.sent_hold(store), self.sent_hold(store)
        with pg.LayerLock(db(), "", "SELECT FROM gateway_budget.hold WHERE hold_id IN "
                          f"('{bad.hold_id}', '{good.hold_id}') FOR UPDATE"):
            for hold in (bad, good):
                with self.assertRaises(BudgetStoreUnavailable):
                    store.release(hold.hold_id, tenant_id="t_a")
        db().admin("CREATE FUNCTION public.c435_fail() RETURNS trigger LANGUAGE plpgsql AS "
                   "$$ BEGIN RAISE EXCEPTION 'broken on purpose'; END $$")
        self.addCleanup(db().admin, "DROP FUNCTION public.c435_fail() CASCADE")
        db().admin("CREATE TRIGGER c435_fail BEFORE UPDATE ON gateway_budget.hold FOR EACH ROW "
                   f"WHEN (OLD.hold_id = '{bad.hold_id}') EXECUTE FUNCTION public.c435_fail()")
        for _ in range(2):  # the failing one is tried first on the first sweep (never tried yet), then last
            store.sweep()
        self.assertEqual(sorted(releases(), key=lambda r: r[1] != bad.hold_id),
                         [("t_a", bad.hold_id, True, None), ("t_a", good.hold_id, False, "released")])
        self.assertEqual(hold_state(good.hold_id)[0], "released")

    def test_while_the_database_is_out_the_reservation_is_refused_and_a_lost_release_is_logged(self) -> None:
        proxy = pg.Proxy(db())
        self.addCleanup(proxy.close)
        store = self.open(port=proxy.port, attempt_timeout_s=0.4, deadline_s=0.8)
        hold = self.sent_hold(store)
        proxy.cut()
        with self.assertRaises(BudgetStoreUnavailable):
            store.release(hold.hold_id, tenant_id="t_a")
        self.assertEqual(len(store._releases), 1)
        with self.assertRaises(BudgetStoreUnavailable):  # fail closed: no reservation without the database
            self.hold(store)
        self.assertEqual(len(store._releases), 1)  # still kept
        with self.assertLogs("gateway.budget_postgres", logging.ERROR) as logs:
            store.close()
        self.assertIn(f"budget hold release lost at close, never written to the store: tenant=t_a "
                      f"hold={hold.hold_id}", logs.output[0])
        self.assertEqual(hold_state(hold.hold_id)[0], "open")  # charged its estimate at its TTL, as before C2

    def test_a_release_recorded_before_the_ttl_is_freed_by_sweep_not_charged(self) -> None:
        store = self.fast()
        hold = self.sent_hold(store)
        self.failed_release(store, hold)
        db().advance(700)  # past the TTL (600 s) while it waits
        self.assertEqual(releases(), [("t_a", hold.hold_id, True, None)])
        self.assertEqual(store.sweep(), ())  # nothing charged
        self.assertEqual(hold_state(hold.hold_id)[0], "released")
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([0, 0], [0, 0]))
        self.assertEqual(releases(), [("t_a", hold.hold_id, False, "released")])

    def test_a_release_after_the_estimate_was_charged_gives_nothing_back(self) -> None:
        store = self.fast()
        hold = self.sent_hold(store)
        db().advance(700)
        self.assertEqual(store.sweep(), (hold.hold_id,))  # charged its estimate
        store._write_release(new_op_id(), "t_a", hold.hold_id, 4.0)
        self.assertEqual(releases(), [("t_a", hold.hold_id, False, "too_late")])
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [10, 1])

    def test_a_tenant_cannot_write_down_the_release_of_another_tenants_hold(self) -> None:
        store = self.open()
        hold = self.sent_hold(store)
        with self.assertRaises(budget_postgres._Refused):
            store._write_release(new_op_id(), "t_b", hold.hold_id, 4.0)
        self.assertEqual(releases(), [])
        self.assertEqual(hold_state(hold.hold_id)[0], "open")
        op_id = new_op_id()
        self.assertFalse(store._write_release(op_id, "t_a", hold.hold_id, 4.0))
        with self.assertRaises(budget_postgres._Refused):  # the same id for another hold
            store._write_release(op_id, "t_a", "hold_other", 4.0)
        self.assertFalse(store._write_release(op_id, "t_a", hold.hold_id, 4.0))  # a repeat is harmless

    def test_a_hold_with_no_record_ends_the_release_at_once(self) -> None:
        store = self.open()
        self.assertFalse(store._write_release(new_op_id(), "t_a", "hold_gone", 4.0))
        self.assertEqual(releases(), [("t_a", "hold_gone", False, "missing")])

    def test_two_processes_settling_at_once_release_each_hold_once(self) -> None:
        first, second = self.fast(), self.fast()
        holds = [self.sent_hold(first) for _ in range(6)]
        ids = ", ".join(f"'{h.hold_id}'" for h in holds)
        with pg.LayerLock(db(), "", f"SELECT FROM gateway_budget.hold WHERE hold_id IN ({ids}) FOR UPDATE"):
            for hold in holds:  # all locked at once, so writing one down cannot settle the others
                with self.assertRaises(BudgetStoreUnavailable):
                    first.release(hold.hold_id, tenant_id="t_a")
        self.assertEqual(sum(due for _, _, due, _ in releases()), 6)
        errors: list[BaseException] = []

        def run(store) -> None:
            try:
                store.sweep()
            except BaseException as exc:  # noqa: BLE001 - reported below
                errors.append(exc)
        threads = [threading.Thread(target=run, args=(s,)) for s in (first, second)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual({end for _, _, _, end in releases()}, {"released"})
        op_ids = dict(rows("SELECT hold_id, charge_id FROM gateway_budget.unsettled"))
        for hold in holds:
            self.assertEqual(hold_state(hold.hold_id), ("released", op_ids[hold.hold_id]))

    def test_a_database_without_migration_0005_is_refused(self) -> None:
        name = f"plt011_m5_{os.getpid()}"
        user, password = f"{name}_gw", os.urandom(8).hex()
        self.addCleanup(db().admin, f"DROP ROLE IF EXISTS {user}", database="postgres")  # after the database
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        for migration in pg.MIGRATIONS[:4]:
            db().admin(migration.read_text(encoding="utf-8"), database=name, script=True)
        db().admin("INSERT INTO gateway_budget.store_region (region) VALUES ('r1')", database=name)
        db().admin(f"CREATE ROLE {user} LOGIN PASSWORD '{password}' IN ROLE gateway_budget_runtime", database=name)
        db().admin(f"GRANT CONNECT ON DATABASE {name} TO {user}", database=name)
        login = {**db().login(), "database": name, "user": user, "password": password}
        store = self.open(connect_args=lambda: login, attempt_timeout_s=0.4, deadline_s=0.8)
        with self.assertRaises(BudgetStoreUnavailable):
            store.headroom("t_a", base.TENANT)

    def test_migration_0005_runs_once_on_version_4_only(self) -> None:
        import asyncpg

        name = f"plt011_m5v_{os.getpid()}"
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        texts = [m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:5]]
        for text in texts[:3]:
            db().admin(text, database=name, script=True)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 4"):
            db().admin(texts[4], database=name, script=True)
        db().admin("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, cost, tokens, est_cost, est_tokens, "
                   "late, charge_due, event_due) VALUES ('op_done', 't_a', 1, 1, 1, 1, false, false, false), "
                   "('op_due', 't_a', 1, 1, 1, 1, false, true, false)", database=name)
        db().admin(texts[3], database=name, script=True)
        db().admin(texts[4], database=name, script=True)
        self.assertEqual(db().admin("SELECT version FROM gateway_budget.schema_version", database=name)[0][0], 5)
        self.assertEqual([tuple(r) for r in db().admin(
            "SELECT charge_id, finished_at IS NOT NULL FROM gateway_budget.unsettled ORDER BY charge_id",
            database=name)], [("op_done", True), ("op_due", False)])  # finished rows get a time to prune from
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 4"):
            db().admin(texts[4], database=name, script=True)


class PruneTests(base.PgCase):
    """Finished unsettled rows are pruned once they finished more than the kept time ago (at least 7 days)."""

    def row(self, charge_id: str, *, charge_due=False, event_due=False, written_off=False, days=30.0,
            release_due=False, hold_id: str | None = None) -> None:
        db().admin("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
                   "est_tokens, late, charge_due, event_due, event, written_off_at, written_off_by, "
                   "written_off_reason, release_due) VALUES ($1, 't_a', CASE WHEN $5 THEN coalesce($6, 'h_' || $1) END, "
                   "CASE WHEN $5 THEN 0 ELSE 1 END, CASE WHEN $5 THEN 0 ELSE 1 END, 1, 1, false, $2, $3, "
                   "CASE WHEN $3 THEN '{}'::jsonb END, CASE WHEN $4 THEN now() END, CASE WHEN $4 THEN 'ops' END, "
                   "CASE WHEN $4 THEN 'checked the bill' END, $5)",
                   charge_id, charge_due, event_due, written_off, release_due, hold_id)
        # Back-dated past the trigger, as time passing would do; also on a row still due, which the trigger never
        # stamps, so the prune's own "nothing due" check is what keeps it.
        db().admin("BEGIN; SET LOCAL session_replication_role = replica; UPDATE gateway_budget.unsettled SET "
                   f"recorded_at = now() - interval '{days} days', finished_at = now() - interval '{days} days' "
                   f"WHERE charge_id = '{charge_id}'; COMMIT", script=True)

    def left(self) -> list[str]:
        return [r[0] for r in db().admin("SELECT charge_id FROM gateway_budget.unsettled ORDER BY charge_id")]

    def test_only_finished_rows_older_than_the_kept_time_are_pruned(self) -> None:
        store = self.open(unsettled_retention_s=20 * 86400)
        hold = self.hold(store)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        self.row("op_old")
        self.row("op_recent", days=10)
        self.row("op_charge_due", charge_due=True)
        self.row("op_event_due", event_due=True)
        self.row("op_written_off", written_off=True)
        self.row("op_owed")
        self.row("op_release_due", release_due=True, hold_id=hold.hold_id)
        db().admin("INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, over_cost, over_tokens, late) "
                   "VALUES ('op_owed', 'overrun', 't_a', 1, 0, false)")
        with hold_lock(hold.hold_id):  # the release cannot be tried: it stays due through this sweep
            store.sweep()
        self.assertEqual(self.left(), ["op_charge_due", "op_event_due", "op_owed", "op_recent", "op_release_due",
                                       "op_written_off"])
        self.assertEqual(releases(), [("t_a", hold.hold_id, True, None)])

    def test_the_kept_time_is_at_least_seven_days(self) -> None:
        with self.assertRaises(ValueError):
            self.open(unsettled_retention_s=6 * 86400)
        self.row("op_3_days", days=3)
        self.row("op_8_days", days=8)
        db().admin("SELECT * FROM gateway_budget.sweep('r1', '1 hour', '1 day')")  # the database's own floor
        self.assertEqual(self.left(), ["op_3_days"])

    def test_finished_at_follows_what_is_due(self) -> None:
        store = self.open()
        hold = self.hold(store, cost=40)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        from gateway.budget_store import UnsettledCharge
        store.record_unsettled(UnsettledCharge("op_c", "t_a", hold.hold_id, 40, 1))
        finished = lambda: db().admin("SELECT finished_at FROM gateway_budget.unsettled")[0][0]  # noqa: E731
        self.assertIsNone(finished())
        self.assertEqual(store.settle_unsettled("t_a"), ())  # the replay lands
        first = finished()
        self.assertIsNotNone(first)
        store.settle_unsettled("t_a")
        db().admin("UPDATE gateway_budget.unsettled SET tried_at = now()")
        self.assertEqual(finished(), first)  # a later change keeps the time it finished


if __name__ == "__main__":
    unittest.main()
