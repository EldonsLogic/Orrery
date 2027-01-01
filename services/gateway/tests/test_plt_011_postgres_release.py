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


class HoldLock(pg.LayerLock):
    """Another transaction holding hold rows, so release_hold waits for them and fails at its lock time limit.

    It lets go only once no gateway statement runs (fix round 1 of #1224, M2): the store's last attempt of a release can
    be cut short by its own deadline while the server still waits for this lock; dropping the lock then would let that
    statement land after the test has looked (reproduced: 1 of 30 runs with these timings, 30 of 30 with a 0.9 s
    deadline). In production that late landing is harmless: it has the release's own operation id."""

    def __init__(self, *hold_ids: str) -> None:
        ids = ", ".join(f"'{h}'" for h in hold_ids)
        super().__init__(db(), "", f"SELECT FROM gateway_budget.hold WHERE hold_id IN ({ids}) FOR UPDATE")

    def __exit__(self, *exc) -> None:
        try:
            db().wait_quiet()
        finally:
            super().__exit__(*exc)


def hold_lock(hold_id: str) -> HoldLock:
    return HoldLock(hold_id)


class ReleaseRetryTests(base.PgCase):
    def fast(self, **kw):
        # A short deadline: a release that waits for a locked hold gives up quickly.
        return self.open(attempt_timeout_s=0.4, deadline_s=0.8, **kw)

    def sent_hold(self, store, tenant: str = "t_a", cost: int = 10):
        layers = base.TENANT if tenant == "t_a" else B_LAYERS
        hold = self.hold(store, layers=layers, cost=cost, tenant=tenant)
        pg.mark(store, hold, tenant)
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
        with HoldLock(bad.hold_id, good.hold_id):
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
        with HoldLock(*(h.hold_id for h in holds)):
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
        pg.mark(store, hold, "t_a")
        self.row("op_old")
        self.row("op_recent", days=10)
        self.row("op_charge_due", charge_due=True)
        self.row("op_event_due", event_due=True)
        self.row("op_written_off", written_off=True)
        self.row("op_owed")
        self.row("op_event_by_hand")
        db().admin("UPDATE gateway_budget.unsettled SET event_written_at = now() - interval '30 days', "
                   "event_written_id = 'e_by_hand' WHERE charge_id = 'op_event_by_hand'")
        self.row("op_release_due", release_due=True, hold_id=hold.hold_id)
        db().admin("INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, over_cost, over_tokens, late) "
                   "VALUES ('op_owed', 'overrun', 't_a', 1, 0, false)")
        with hold_lock(hold.hold_id):  # the release cannot be tried: it stays due through this sweep
            store.sweep()
        self.assertEqual(self.left(), ["op_charge_due", "op_event_by_hand", "op_event_due", "op_owed", "op_recent",
                                       "op_release_due", "op_written_off"])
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
        pg.mark(store, hold, "t_a")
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


def due_row(op_id: str, tenant: str, hold_id: str) -> None:
    """A release written down and due, as record_release leaves it when its hold is locked."""
    db().admin("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
               "est_tokens, late, charge_due, event_due, release_due) "
               "VALUES ($1, $2, $3, 0, 0, 0, 0, false, false, false, true)",
               op_id, tenant, hold_id)


def bare_hold(hold_id: str, tenant: str = "t_a", minutes: int = 10) -> None:
    """An open, sent hold row with no layer, for the order of the retry only."""
    db().admin("INSERT INTO gateway_budget.hold (hold_id, tenant_id, cost, tokens, expires_at, state, request, "
               "sent_at) VALUES ($1, $2, 1, 1, now() + make_interval(mins => $3), 'open', '[]', now())",
               hold_id, tenant, minutes)


def fail_updates_of(like: str):
    """A trigger that makes every release of the matching holds fail; returns the clean-up call."""
    db().admin("CREATE FUNCTION public.c439_fail() RETURNS trigger LANGUAGE plpgsql AS "
               "$$ BEGIN RAISE EXCEPTION 'broken on purpose'; END $$")
    db().admin("CREATE TRIGGER c439_fail BEFORE UPDATE ON gateway_budget.hold FOR EACH ROW "
               f"WHEN (OLD.hold_id LIKE '{like}') EXECUTE FUNCTION public.c439_fail()")
    return lambda: db().admin("DROP FUNCTION IF EXISTS public.c439_fail() CASCADE")


class FixRoundOneTests(base.PgCase):
    """Fix round 1 of #1224: M1 (no charge while a release is due), M3 (bounded writes of kept releases) and the guards
    the first read found untested (L2)."""

    fast, sent_hold = ReleaseRetryTests.fast, ReleaseRetryTests.sent_hold

    def test_a_hold_whose_release_is_due_is_never_charged_whatever_their_number(self) -> None:
        # M1 and S16: 150 due releases past their TTL, at most 50 retried per sweep; none of their holds is charged.
        store = self.open()
        wide = (pg.layer("tenant", "t_a", cost=10_000),)
        holds = [self.hold(store, layers=wide, cost=1) for _ in range(150)]
        crash = self.hold(store, layers=wide, cost=7)  # a crash charge with no release
        for hold in (*holds, crash):
            pg.mark(store, hold, "t_a")
        for hold in holds:  # after the reservations, which would retry them
            due_row(new_op_id(), "t_a", hold.hold_id)
        db().advance(700)
        self.assertEqual(store.sweep(), (crash.hold_id,))
        self.assertEqual(sum(due for _, _, due, _ in releases()), 100)  # exactly 50 retried
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([7, 1], [100, 100]))  # the rest still count
        for _ in range(2):
            self.assertEqual(store.sweep(), ())
        self.assertEqual({end for _, _, _, end in releases()}, {"released"})
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([7, 1], [0, 0]))

    def test_a_release_that_keeps_failing_keeps_its_hold_counted_until_it_lands(self) -> None:
        store = self.open()
        hold = self.sent_hold(store)
        due_row(new_op_id(), "t_a", hold.hold_id)
        db().advance(700)
        clean = fail_updates_of(hold.hold_id)
        self.addCleanup(clean)
        for _ in range(3):
            self.assertEqual(store.sweep(), ())  # neither charged nor freed
        self.assertEqual(hold_state(hold.hold_id)[0], "open")
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([0, 0], [10, 1]))
        clean()
        store.sweep()
        self.assertEqual(releases(), [("t_a", hold.hold_id, False, "released")])
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([0, 0], [0, 0]))

    def test_a_reservation_and_a_record_retry_their_own_tenants_releases_only(self) -> None:
        # S9: "its own tenant only" (README, ADR-0138), for the reservation and for record_release.
        store = self.open()
        mine, theirs = self.sent_hold(store), self.sent_hold(store, tenant="t_b")
        due_row("op_theirs", "t_b", theirs.hold_id)
        due_row("op_mine", "t_a", mine.hold_id)
        self.hold(store)
        self.assertEqual(rows("SELECT charge_id, release_due, tried_at IS NULL FROM gateway_budget.unsettled "
                              "ORDER BY charge_id"), [("op_mine", False, False), ("op_theirs", True, True)])
        other = self.sent_hold(store)
        self.assertFalse(store._write_release(new_op_id(), "t_a", other.hold_id, 4.0))
        self.assertEqual(rows("SELECT release_due, tried_at IS NULL FROM gateway_budget.unsettled "
                              "WHERE charge_id = 'op_theirs'"), [(True, True)])
        self.hold(store, layers=B_LAYERS, tenant="t_b")
        self.assertEqual(hold_state(theirs.hold_id), ("released", "op_theirs"))

    def test_a_reservation_writes_down_its_own_tenants_kept_releases_only(self) -> None:
        # P5.
        store = self.open()
        mine, theirs = self.sent_hold(store), self.sent_hold(store, tenant="t_b")
        store._releases.update({"op_mine": ("t_a", mine.hold_id), "op_theirs": ("t_b", theirs.hold_id)})
        self.hold(store)
        self.assertEqual(store._releases, {"op_theirs": ("t_b", theirs.hold_id)})
        self.assertEqual(releases(), [("t_a", mine.hold_id, False, "released")])

    def test_rows_that_keep_failing_go_last(self) -> None:
        # S7: a full batch of failing rows whose ids sort before a good one; the good one lands on the second sweep.
        store = self.open()
        for i in range(50):
            bare_hold(f"hold_bad_{i:02d}")
            due_row(f"op_a{i:02d}", "t_a", f"hold_bad_{i:02d}")
        bare_hold("hold_good")
        due_row("op_z", "t_a", "hold_good")
        self.addCleanup(fail_updates_of("hold_bad_%"))
        store.sweep()
        self.assertEqual(rows("SELECT release_due FROM gateway_budget.unsettled WHERE charge_id = 'op_z'"), [(True,)])
        store.sweep()
        self.assertEqual(rows("SELECT release_end FROM gateway_budget.unsettled WHERE charge_id = 'op_z'"),
                         [("released",)])

    def test_a_locked_release_row_never_holds_up_a_reservation(self) -> None:
        # S8: the row itself held by another transaction is skipped, not waited for.
        store = self.fast()
        hold = self.sent_hold(store)
        due_row("op_locked", "t_a", hold.hold_id)
        with pg.LayerLock(db(), "", "SELECT FROM gateway_budget.unsettled WHERE charge_id = 'op_locked' FOR UPDATE"):
            self.hold(store)
            db().wait_quiet()
        self.assertEqual(releases(), [("t_a", hold.hold_id, True, None)])

    def test_a_release_row_has_a_hold_and_nothing_else_due(self) -> None:
        # S12: the two CHECKs on release rows.
        import asyncpg

        bad = ["(charge_id, tenant_id, hold_id, cost, tokens, est_cost, est_tokens, late, charge_due, event_due, "
               "release_due) VALUES ('op_1', 't_a', 'h', 0, 0, 0, 0, false, true, false, true)",
               "(charge_id, tenant_id, hold_id, cost, tokens, est_cost, est_tokens, late, charge_due, event_due, "
               "release_due) VALUES ('op_2', 't_a', NULL, 0, 0, 0, 0, false, false, false, true)",
               "(charge_id, tenant_id, hold_id, cost, tokens, est_cost, est_tokens, late, charge_due, event_due, "
               "release_due) VALUES ('op_3', 't_a', 'h', 5, 0, 0, 0, false, false, false, true)",
               "(charge_id, tenant_id, hold_id, cost, tokens, est_cost, est_tokens, late, charge_due, event_due, "
               "release_end) VALUES ('op_4', 't_a', 'h', 0, 0, 0, 0, false, false, true, 'released')",
               "(charge_id, tenant_id, hold_id, cost, tokens, est_cost, est_tokens, late, charge_due, event_due, "
               "release_due, release_end) VALUES ('op_5', 't_a', 'h', 0, 0, 0, 0, false, false, false, true, 'ended')"]
        for values in bad:
            with self.subTest(values=values[-60:]), self.assertRaises(asyncpg.CheckViolationError):
                db().admin(f"INSERT INTO gateway_budget.unsettled {values}")

    def test_a_release_refused_for_its_content_is_neither_written_down_nor_kept(self) -> None:
        # P1.
        store = self.open()
        self.sent_hold(store)
        ops, real = [], store._db.call
        store._db.call = lambda op, *a: (ops.append(op), real(op, *a))[1]
        with self.assertRaises(budget_postgres._Refused):
            store.release("hold_\x00", tenant_id="t_a")
        self.assertEqual((ops, store._releases), (["release"], {}))

    def test_while_the_database_is_out_a_flush_tries_once_and_the_next_starts_at_the_other_release(self) -> None:
        # P6 and the rotation of M3.
        store = self.open()
        first, second = self.sent_hold(store), self.sent_hold(store)
        store._releases.update({"op_1": ("t_a", first.hold_id), "op_2": ("t_a", second.hold_id)})
        ops, tried, real = [], [], store._db.call

        def down(op, *a):
            ops.append(op)
            if op == "record_release":
                tried.append(a[1][1])
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(op, *a)
        store._db.call = down
        self.hold(store)
        self.assertEqual(ops.count("record_release"), 1)
        self.hold(store)  # the next reservation starts at the other one
        self.assertEqual(tried, ["op_1", "op_2"])
        self.assertEqual(sorted(store._releases), ["op_1", "op_2"])

    def test_a_reservation_writes_at_most_so_many_kept_releases_and_later_calls_write_the_rest(self) -> None:
        # M3: count limit, time limit, nothing lost.
        store = self.open()
        for i in range(30):
            store._releases[f"op_{i:02d}"] = ("t_a", f"hold_gone_{i:02d}")
        with mock.patch.object(budget_postgres, "_FLUSH_ON_CALL_S", 0.0):
            self.hold(store)
        self.assertEqual(len(store._releases), 30)  # no time left: nothing written
        self.hold(store)
        self.assertEqual(len(store._releases), 10)
        self.hold(store)
        self.assertEqual(store._releases, {})
        self.assertEqual(rows("SELECT count(*) FROM gateway_budget.unsettled WHERE release_end = 'missing'"), [(30,)])

    def test_a_release_row_never_touches_another_tenants_hold(self) -> None:
        # The hold is looked up within the row's tenant only (a row written by hand; record_release refuses this).
        store = self.open()
        hold = self.sent_hold(store)
        due_row("op_wrong", "t_b", hold.hold_id)
        store.sweep()
        self.assertEqual(releases(), [("t_b", hold.hold_id, False, "missing")])
        self.assertEqual(hold_state(hold.hold_id)[0], "open")

    def test_another_tenants_release_row_never_keeps_a_hold_from_its_charge(self) -> None:
        # The sweep's exclusion matches tenant and hold: a row of tenant B naming A's hold (written by hand, and held
        # by another transaction so it stays due through the sweep) does not stop A's crash charge.
        store = self.open()
        hold = self.sent_hold(store)
        due_row("op_other", "t_b", hold.hold_id)
        db().advance(700)
        with pg.LayerLock(db(), "", "SELECT FROM gateway_budget.unsettled WHERE charge_id = 'op_other' FOR UPDATE"):
            self.assertEqual(store.sweep(), (hold.hold_id,))
            db().wait_quiet()
        self.assertEqual(hold_state(hold.hold_id)[0], "expired")

    def test_a_reservation_retries_at_most_fifty_due_releases(self) -> None:
        for i in range(60):
            bare_hold(f"h_{i:02d}")
            due_row(f"op_{i:02d}", "t_a", f"h_{i:02d}")
        store = self.open()
        self.hold(store)
        self.assertEqual(sum(due for _, _, due, _ in releases()), 10)

    def test_a_release_written_by_another_thread_meanwhile_is_not_kept_again(self) -> None:
        # The rotation puts a failed release back only if it is still kept.
        store = self.open()
        hold = self.sent_hold(store)
        store._releases["op_1"] = ("t_a", hold.hold_id)
        real = store._db.call

        def written_then_down(op, *a):
            if op == "record_release":
                with store._pending_lock:
                    store._releases.pop("op_1", None)  # another thread wrote it down meanwhile
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(op, *a)
        store._db.call = written_then_down
        self.hold(store)
        self.assertEqual(store._releases, {})

    def test_each_write_of_a_kept_release_has_one_attempt_limit(self) -> None:
        # M3: the sweep writes until its deadline, but each write gets one attempt limit, not the whole deadline.
        store = self.open(attempt_timeout_s=0.3, deadline_s=1.2)
        store._releases["op_1"] = ("t_a", "hold_gone")
        seen, real = [], store._db.call

        def spy(op, sql, args, deadline_s):
            if op == "record_release":
                seen.append(deadline_s)
            return real(op, sql, args, deadline_s)
        store._db.call = spy
        store.sweep()
        self.assertEqual(seen, [0.3])



class KeptReleaseIdTests(base.PgCase):
    """Two behaviours of `release` that had no test (review of #1224, owed point 3)."""

    def sent(self, store):
        hold = self.hold(store)
        pg.mark(store, hold, "t_a")
        return hold

    def test_a_release_whose_answer_was_lost_is_written_down_at_once_with_its_own_operation_id(self) -> None:
        # The release lands and its answer is lost; the first write-down succeeds. With a new operation id the retry
        # would meet a hold already released by another operation and end 'ended'; with its own it ends 'released'.
        store = self.open()
        hold = self.sent(store)
        real, sent_ops = store._db.call, []

        def lost_answer(op, sql, args, deadline_s):
            if op == "release":
                sent_ops.append(args[3])
                real(op, sql, args, deadline_s)
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(op, sql, args, deadline_s)
        store._db.call = lost_answer
        with self.assertRaises(BudgetStoreUnavailable):
            store.release(hold.hold_id, tenant_id="t_a")
        self.assertEqual(store._releases, {})  # written down on the first try, nothing kept in memory
        self.assertEqual(releases(), [("t_a", hold.hold_id, False, "released")])
        self.assertEqual(rows("SELECT charge_id FROM gateway_budget.unsettled"), [(sent_ops[0],)])
        self.assertEqual(hold_state(hold.hold_id), ("released", sent_ops[0]))

    def test_an_odd_answer_to_a_release_is_written_down_and_lands(self) -> None:
        store = self.open()
        hold = self.sent(store)
        real, sent_ops = store._db.call, []

        def odd(op, sql, args, deadline_s):
            if op == "release":
                sent_ops.append(args[3])
                return [{"released": None}]  # not an answer the gateway can trust: the outcome is unknown
            return real(op, sql, args, deadline_s)
        store._db.call = odd
        with self.assertLogs("gateway.budget_postgres", logging.ERROR), self.assertRaises(BudgetStoreUnavailable):
            store.release(hold.hold_id, tenant_id="t_a")
        self.assertEqual(releases(), [("t_a", hold.hold_id, False, "released")])  # it landed by the written record
        self.assertEqual(hold_state(hold.hold_id), ("released", sent_ops[0]))


if __name__ == "__main__":
    unittest.main()
