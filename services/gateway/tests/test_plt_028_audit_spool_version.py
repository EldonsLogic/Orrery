"""PLT-028, the gap left in #1180 (README condition 20 (a), spec section 3): an outside commit whose frames reach the
`-wal` before a look of the spool records them, and whose commit then changes only the `-shm` (a restore by the backup
API while the writer works), passes every `stat`. `PRAGMA data_version` moves for every other connection's commit and
not for the writer's own, so the writer carries the one read under its last write's lock and compares it under the
next one's, at the WAL truncation and at `close()`.

Real files on disk. The state a slow restore leaves is made directly: an outside commit, then either the look records it
(as when its frames landed before that look) or the `-wal` keeps its size (a restarted log written over in place) and
its time is put back. Nothing sleeps.
"""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_lock_wait as lw  # noqa: E402

from gateway.spool import MainFileUnseen, SpoolCorrupt, SpoolError, SpoolFile  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn, _sqlite_error  # noqa: E402
from test_plt_028_audit_spool_slice2a import FULL  # noqa: E402

TS = lw.TS
IOERR = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_IOERR, "SQLITE_IOERR")


class VersionTests(lw.e.Case):
    outside, after_the_look, assert_found = (lw.LockWaitTests.outside, lw.LockWaitTests.after_the_look,
                                             lw.LockWaitTests.assert_found)

    def write(self, s: SpoolFile, n: int = 1) -> None:
        s.write_aggregate("", TS, TS, {"R": {"over_share": n}})

    def before_the_look(self, change, *, nth: int):
        """Runs `change` right before the `nth` look of `_check_main_file`, which then records what it finds."""
        real, calls = SpoolFile._check_main_file, []

        def check(spool, name):
            calls.append(name)
            if len(calls) == nth:
                change()
            real(spool, name)

        return mock.patch.object(SpoolFile, "_check_main_file", check)

    def unseen_commit(self, s: SpoolFile) -> None:
        """An outside commit that no `stat` sees: the writer's own checkpoint has emptied the log (recorded as its own),
        so the outside commit restarts it and writes over its first frames, the `-wal` keeps its size, and its time is
        put back to what the writer recorded."""
        s._conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()
        s._resee()  # as an own checkpoint is recorded
        wal = os.stat(self.db + "-wal")
        self.outside()  # deletes the last record
        after = os.stat(self.db + "-wal")
        self.assertEqual(after.st_size, wal.st_size)  # the log was restarted: nothing for a size to show
        os.utime(self.db + "-wal", ns=(after.st_atime_ns, wal.st_mtime_ns))
        self.assertIsNone(s._main_file_now())  # every `stat` passes

    def test_an_outside_commit_before_the_look_after_commit_is_found_at_the_next_write(self) -> None:
        """The reviewer's cause: the restore's frames are in the `-wal` before the look after `COMMIT`, which records
        them as the writer's own. Before: no look found it, and the writer served on."""
        s = self.start()
        with self.before_the_look(self.outside, nth=2):  # the look before `BEGIN`, then the one after `COMMIT`
            self.write(s)
        self.assertEqual(s.state, "serving")
        self.assertRaises(SpoolCorrupt, self.write, s, 2)
        self.assert_found(s)

    def test_an_outside_commit_that_no_stat_sees_is_found_under_the_lock(self) -> None:
        s = self.start()
        self.write(s)
        self.unseen_commit(s)
        self.assertRaises(SpoolCorrupt, self.write, s, 2)
        self.assert_found(s)

    def test_the_same_while_begin_waits(self) -> None:
        """The commit lands after the look before `BEGIN`, where a waiting `BEGIN` lets it in."""
        s = self.start()
        self.write(s)
        with self.after_the_look(s, lambda: self.unseen_commit(s)):
            self.assertRaises(SpoolCorrupt, self.write, s, 2)
        self.assert_found(s)

    def test_the_truncation_compares_with_the_last_write(self) -> None:
        """Before: the version was read before the truncation's look, after the commit, so it passed."""
        s = self.forwarding()
        self.write(s)
        self.unseen_commit(s)
        self.assertRaises(SpoolCorrupt, s.truncate_wal)
        self.assert_found(s)

    def test_close_compares_with_the_last_write_and_keeps_the_wal(self) -> None:
        s = self.start()
        self.write(s)
        self.unseen_commit(s)
        s.close()
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))
        self.assertIn(("main_file_lost", "tenant: wal rewritten; the -wal is left as it is"), s.pages)
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_a_version_that_cannot_be_read_under_the_lock_refuses_and_keeps_the_one_carried(self) -> None:
        """As a look under the lock that cannot `stat`: the write is refused, paged, the file still serving; the version
        carried stays, so the next write still finds a commit made before the failing one."""
        s = self.start()
        self.write(s)
        self.unseen_commit(s)
        real, reads = s._conn, []

        class NoMemory(_FailingConn):
            def execute(inner, sql, *args):
                if sql == "PRAGMA data_version" and real.in_transaction and not reads:
                    reads.append(1)
                    raise MemoryError
                return real.execute(sql, *args)

        s._conn = NoMemory(real, "", FULL)
        self.assertRaises(MainFileUnseen, self.write, s, 2)
        s._conn = real
        self.assertEqual((s.state, real.in_transaction, s.ready), ("serving", False, False))
        self.assertIn(("main_file_unseen", "tenant: tx4: the data version: MemoryError"), s.pages)
        self.assertRaises(SpoolCorrupt, self.write, s, 3)
        self.assert_found(s)

    def test_an_own_rollback_that_moves_the_version_is_no_alarm(self) -> None:
        """Probed on SQLite 3.45.1: a spill that meets a full disk moves `PRAGMA data_version` (SQLite resets its cache).
        Emulated here: after the failing statement the number reads 2 higher. The rollback takes it again."""
        s = self.start()
        self.write(s)
        real, moved = s._conn, [0]

        class FullSpill(_FailingConn):
            def execute(inner, sql, *args):
                if sql == "PRAGMA data_version":
                    return real.execute(f"SELECT data_version + {moved[0]} FROM pragma_data_version")
                if sql.startswith("INSERT") and not moved[0]:
                    moved[0] = 2
                    raise FULL
                return real.execute(sql, *args)

        s._conn = FullSpill(real, "", FULL)
        self.assertRaises(SpoolError, self.write, s, 2)
        self.assertEqual(s.state, "serving")
        self.write(s, 3)
        s.close()
        self.assertEqual((s.state, [p for p in s.pages if p[0] in ("corrupt", "main_file_lost")]), ("closed", []))
        self.assertEqual(self.start().state, "serving")

    def test_an_outside_commit_after_the_start_is_found_at_the_first_write(self) -> None:
        """TX0 carries its version: a commit recorded by TX0's look after `COMMIT` is found at the first write (here
        the test start's own first flush, TX9)."""
        real, tx0, spools = SpoolFile._check_main_file, [], []

        def check(spool, name):
            if name == "tx0":
                tx0.append(1)
                if len(tx0) == 2:  # the look after TX0's `COMMIT`
                    self.outside("UPDATE owner SET boot_id = 'planted'")
            spools.append(spool)
            real(spool, name)

        with mock.patch.object(SpoolFile, "_check_main_file", check):
            self.assertRaises(SpoolCorrupt, self.start)
        self.assertEqual(len(tx0), 2)
        self.assert_found(spools[-1])

    def test_a_failed_commit_takes_the_version_again_after_its_rollback(self) -> None:
        """Emulated: SQLite resets its cache in the ROLLBACK after a failed `COMMIT` (the number reads 2 higher from
        then on). The version is taken again after that rollback, so the next write is no alarm."""
        s = self.start()
        self.write(s)
        real, moved = s._conn, [0]

        class FullCommit(_FailingConn):
            def execute(inner, sql, *args):
                if sql == "PRAGMA data_version":
                    return real.execute(f"SELECT data_version + {moved[0]} FROM pragma_data_version")
                if sql == "COMMIT" and not moved[0]:
                    raise FULL
                if sql == "ROLLBACK":
                    moved[0] = 2
                return real.execute(sql, *args)

        s._conn = FullCommit(real, "", FULL)
        self.assertRaises(SpoolError, self.write, s, 2)
        self.assertEqual((s.state, moved[0]), ("serving", 2))
        self.write(s, 3)
        self.assertEqual(s.state, "serving")

    def test_a_failed_look_under_the_lock_and_a_failed_rollback_fail_closed(self) -> None:
        """Fix-check of #1180, Low: the look under the lock cannot `stat` and the ROLLBACK does not take. Before: the
        writer stayed serving with its transaction open."""
        s = self.start()
        self.write(s)
        real, looks = s._conn, []
        real_look = s._main_file_now

        def look():
            looks.append(1)
            if real.in_transaction:
                raise MainFileUnseen("the database file: EIO")
            return real_look()

        s._conn = _FailingConn(real, "ROLLBACK", IOERR)
        with mock.patch.object(s, "_main_file_now", look):
            self.assertRaises(SpoolError, self.write, s, 2)
        self.assertEqual((s.state, s.reason), ("failed_closed", "tx4_rollback_failed:MainFileUnseen"))
        self.assertTrue(os.path.exists(self.db + ".failed"))


if __name__ == "__main__":
    unittest.main()
