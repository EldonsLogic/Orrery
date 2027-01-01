"""PLT-011 part 7 on PostgreSQL (Q-1044 A): a release the database did not confirm is on disk before `release` raises,
a process that stops does not lose it, the next start takes it up into the list the sweep and the next reservation
write down, and its file goes only once the database confirmed it. Without a server every test is skipped; with
REQUIRE_PG_TESTS=1 (CI) that is an error. How to run: services/gateway/README.md.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plt_011_pg as pg  # noqa: E402
import test_plt_011_postgres as base  # noqa: E402
from test_plt_011_release_journal import Keys  # noqa: E402
from gateway import BudgetStoreUnavailable  # noqa: E402
from gateway import release_journal as rj  # noqa: E402
from gateway.release_journal import DiskRelease, ReleaseJournal  # noqa: E402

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
    return rows("SELECT charge_id, tenant_id, hold_id, release_due, release_end FROM gateway_budget.unsettled "
                "WHERE release_due OR release_end IS NOT NULL ORDER BY recorded_at, charge_id")


class JournalCase(base.PgCase):
    def setUp(self) -> None:
        super().setUp()
        self.dir = tempfile.mkdtemp()
        os.chmod(self.dir, 0o700)
        self.addCleanup(self._rm)

    def _rm(self) -> None:
        for name in os.listdir(self.dir):
            os.unlink(os.path.join(self.dir, name))
        os.rmdir(self.dir)

    def journal(self, **kw) -> ReleaseJournal:
        return ReleaseJournal(self.dir, region="r1", keys=Keys(), environment="test", **kw)

    def store(self, **kw):
        kw.setdefault("release_journal", self.journal())
        return self.open(**kw)

    def files(self, suffix: str = rj.RECORD_SUFFIX) -> list[str]:
        return sorted(n for n in os.listdir(self.dir) if n.endswith(suffix))

    def sent_hold(self, store, tenant: str = "t_a"):
        hold = self.hold(store, layers=base.TENANT if tenant == "t_a" else B_LAYERS, tenant=tenant)
        pg.mark(store, hold, tenant)
        return hold

    def out(self, store, *ops: str) -> dict:
        """The database is out for `ops` (every call of them) until the returned switch is cleared."""
        real, down = store._db.call, {op: True for op in ops}

        def flaky(op, sql, args, deadline_s):
            if down.get(op):
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(op, sql, args, deadline_s)
        store._db.call = flaky
        return down

    def fail_release(self, store, hold, tenant: str = "t_a") -> dict:
        down = self.out(store, "release", "record_release")
        with self.assertRaises(BudgetStoreUnavailable):
            store.release(hold.hold_id, tenant_id=tenant)
        return down

    def stop(self, store) -> None:
        """Its process stops: nothing it kept in memory survives, its locks go."""
        with self.assertLogs("gateway.budget_postgres", logging.WARNING):
            store.close()


class ReleaseOnDiskTests(JournalCase):
    def test_on_disk_before_release_raises_with_ids_and_the_gateways_time(self) -> None:
        store = self.store()
        hold = self.sent_hold(store)
        before = int(time.time() * 1000)
        self.fail_release(store, hold)
        after = int(time.time() * 1000)
        ((op_id, kept),) = store._releases.items()
        (name,) = self.files()
        self.assertTrue(name.endswith(f".{op_id}.rel"))
        body = Path(self.dir, name).read_text().split("\n")[0]
        for text in (op_id, "t_a", hold.hold_id):
            self.assertIn(text, body)
        at = int(body.split('"at_ms":')[1].split(",")[0])
        self.assertTrue(before <= at <= after)
        self.assertNotIn("cost", body)

    def test_a_stopped_process_loses_nothing_the_next_start_writes_it_down_and_the_file_goes(self) -> None:
        store = self.store()
        hold = self.sent_hold(store)
        self.fail_release(store, hold)
        (op_id,) = store._releases
        with self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
            store.close()
        self.assertIn(f"left on disk at close, taken up at the next start: tenant=t_a hold={hold.hold_id}",
                      logs.output[-1])
        other = self.store()
        self.assertEqual(other._releases, {op_id: ("t_a", hold.hold_id)})
        db().advance(700)  # past the TTL: the release taken up comes first, the hold is never charged
        self.assertEqual(other.sweep(), ())
        self.assertEqual(releases(), [(op_id, "t_a", hold.hold_id, False, "released")])  # its own operation id
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([0, 0], [0, 0]))
        other._journal.close()
        self.assertEqual(self.files(), [])

    def test_the_tenants_next_reservation_writes_it_down_too(self) -> None:
        store = self.store()
        hold = self.sent_hold(store)
        self.fail_release(store, hold)
        self.stop(store)
        other = self.store()
        self.hold(other)
        self.assertEqual([r[3:] for r in releases()], [(False, "released")])
        other._journal.close()
        self.assertEqual(self.files(), [])

    def test_while_a_release_taken_up_is_not_written_down_the_sweep_charges_nothing(self) -> None:
        store = self.store()
        hold = self.sent_hold(store)
        self.fail_release(store, hold)
        self.stop(store)
        other = self.store()
        down = self.out(other, "record_release")
        db().advance(700)
        with self.assertRaises(BudgetStoreUnavailable), self.assertLogs("gateway.budget_postgres", logging.WARNING):
            other.sweep()
        self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", hold.hold_id), [("open",)])
        self.assertEqual(len(self.files()), 1)  # not confirmed: still on disk
        down.clear()
        other.sweep()
        self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", hold.hold_id),
                         [("released",)])

    def test_the_same_record_taken_up_twice_lands_once(self) -> None:
        store = self.store()
        hold = self.sent_hold(store)
        self.fail_release(store, hold)
        (op_id,) = store._releases
        self.stop(store)
        other = self.store()
        other._journal._hook = lambda name: (_ for _ in ()).throw(OSError(5, "io")) if name == "remove.before" \
            else None  # confirmed, then killed before the file went
        other.sweep()
        self.assertEqual((len(self.files()), other._releases), (1, {}))
        other.close()
        third = self.store()
        self.assertEqual(list(third._releases), [op_id])
        third.sweep()
        self.assertEqual(releases(), [(op_id, "t_a", hold.hold_id, False, "released")])  # one row, one end
        third._journal.close()
        self.assertEqual(self.files(), [])

    def test_a_record_the_database_refuses_is_set_aside_and_never_taken_up_again(self) -> None:
        store = self.store()
        hold_b = self.sent_hold(store, "t_b")
        journal = self.journal()
        self.assertTrue(journal.submit(DiskRelease("op_forged", "t_a", hold_b.hold_id, 1)).wait(5))
        journal.close()  # a signed record naming another tenant's hold: the database refuses it
        other = self.store()
        with self.assertLogs("gateway.release_journal", logging.ERROR):
            other.sweep()
            other._journal.close()
        self.assertEqual(self.files(), [])
        self.assertEqual(len(self.files(rj.ASIDE_SUFFIX)), 1)
        self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", hold_b.hold_id),
                         [("open",)])
        self.assertEqual(self.store()._releases, {})

    def test_a_slow_disk_never_stops_a_reservation_and_a_confirm_waits_for_its_write(self) -> None:
        store = self.store()
        gate = threading.Event()
        self.addCleanup(gate.set)
        store._journal._hook = lambda name: gate.wait(20) if name == "write.written" else None
        hold = self.sent_hold(store)
        with self.assertLogs("gateway.budget_postgres", logging.ERROR) as logs:
            start = time.monotonic()
            down = self.fail_release(store, hold)
        self.assertLess(time.monotonic() - start, store._journal.wait_s + 0.5)
        self.assertIn(f"not on disk, kept in this process only: tenant=t_a hold={hold.hold_id} reason=timeout",
                      "\n".join(logs.output))
        down.clear()
        start = time.monotonic()
        self.hold(store)  # writes the release down while the disk still hangs
        self.assertLess(time.monotonic() - start, 1.0)
        self.assertEqual(store._releases, {})
        gate.set()  # the late write lands, then its removal (queued after it)
        self.assertTrue(store._journal.close())
        self.assertEqual(self.files(), [])

    def test_a_full_disk_keeps_it_in_memory_with_an_alarm(self) -> None:
        store = self.store()
        store._journal._hook = lambda name: (_ for _ in ()).throw(OSError(28, "full")) if name == "write.written" \
            else None
        hold = self.sent_hold(store)
        with self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
            self.fail_release(store, hold)
        self.assertIn("reason=ENOSPC", "\n".join(logs.output))
        self.assertEqual(len(store._releases), 1)  # as today: kept in memory, retried
        self.assertEqual(self.files(), [])

    def test_without_a_journal_it_behaves_as_before_and_says_so_once(self) -> None:
        with self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
            store = self.open()
        self.assertEqual(logs.output, ["WARNING:gateway.budget_postgres:budget hold releases that fail are kept in "
                                       "memory only, no release journal: region=r1"])
        hold = self.sent_hold(store)
        self.fail_release(store, hold)
        self.assertEqual(len(store._releases), 1)
        self.assertEqual(os.listdir(self.dir), [])

    def test_a_journal_of_another_region_is_refused(self) -> None:
        journal = ReleaseJournal(self.dir, region="r2", keys=Keys(), environment="test")
        self.addCleanup(journal.close)
        with self.assertRaises(ValueError):
            db().store(release_journal=journal)


if __name__ == "__main__":
    unittest.main()
