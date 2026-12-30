"""PLT-028, round 2 of #1180 (README condition 20 (a), spec section 3): an outside change that lands while a write of
the spool waits for SQLite's lock (a restore by the backup API, as `sqlite3 .restore` does, or an outside `DELETE`) is
found, at each write, at the WAL truncation and at `close()`; the honest cases stay as they were.

Real files on disk. The outside change is made at the point where a waiting `BEGIN` or checkpoint would let it in, so
nothing sleeps (one test lets a real `BEGIN` wait on a real lock held by another connection).
"""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b6e as e  # noqa: E402

from gateway.spool import EpochFenced, MainFileUnseen, SpoolCorrupt, SpoolError, SpoolFile  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn, _sqlite_error  # noqa: E402
from test_plt_028_audit_spool_slice2a import FULL  # noqa: E402

FIELDS, TS, OK = e.FIELDS, e.TS, e.OK
BUSY = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_BUSY, "SQLITE_BUSY")


class LockWaitTests(e.Case):
    def outside(self, sql: str = "DELETE FROM records WHERE seq = (SELECT max(seq) FROM records)") -> None:
        """Another connection commits (not through the spool's test helpers, so the spool does not record it)."""
        conn = sqlite3.connect(self.db, isolation_level=None)
        try:
            conn.execute(sql)
        finally:
            conn.close()

    def older_copy(self) -> str:
        """A copy from an earlier start (so a lower `owner.epoch`), taken with the backup API."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        s.close()
        copy = os.path.join(self.dir, "older.db")
        src, dst = sqlite3.connect(self.db), sqlite3.connect(copy)
        src.backup(dst)
        src.close()
        dst.close()
        return copy

    def restore(self, copy: str) -> None:
        src, dst = sqlite3.connect(copy), sqlite3.connect(self.db, timeout=5)
        src.backup(dst)
        src.close()
        dst.close()

    def after_the_look(self, s: SpoolFile, change, *, nth: int = 1):
        """Runs `change` right after the `nth` look before `BEGIN` passes: what a `BEGIN` that waits lets in."""
        real, calls = SpoolFile._check_main_file, []

        def check(spool, name):
            real(spool, name)
            calls.append(name)
            if len(calls) == nth:
                change()

        return mock.patch.object(SpoolFile, "_check_main_file", check)

    def assert_found(self, s: SpoolFile, reason: str = "wal_rewritten") -> None:
        self.assertEqual((s.state, s.reason), ("corrupt", reason))
        s.close()
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_a_delete_while_begin_waits_stops_the_write(self) -> None:
        """Eldon's run: an outside DELETE committed while the write's `BEGIN` waits. Before: taken as own, served on."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        with self.after_the_look(s, self.outside):
            self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {"R": {"over_share": 2}})
        self.assert_found(s)

    def test_a_restore_while_begin_waits_stops_the_write_as_corrupt(self) -> None:
        """The Medium: an older copy restored by the backup API while the write waits. Its `owner.epoch` is lower, so
        the look under the lock has to come before the epoch read: else it is `fenced` without a marker and the next
        start serves the older copy."""
        copy = self.older_copy()
        s = self.start()
        for i in range(3):
            s.write_aggregate("", TS, TS, {"R": {"over_share": i + 2}})
        s._conn.execute("PRAGMA shrink_memory").fetchall()  # the epoch is read from the file, not the page cache
        with self.after_the_look(s, lambda: self.restore(copy)):
            self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assert_found(s)

    def test_a_real_begin_that_waits_for_another_lock(self) -> None:
        """The same with a real wait: another connection holds the write lock, the spool's `BEGIN` waits for it, and
        the DELETE is committed only then."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        other = sqlite3.connect(self.db, isolation_level=None, timeout=5)
        other.execute("BEGIN IMMEDIATE")
        looked, raised = threading.Event(), []

        def write() -> None:
            try:
                s.write_aggregate("", TS, TS, {"R": {"over_share": 2}})
            except SpoolError as exc:
                raised.append(type(exc))

        with self.after_the_look(s, looked.set):
            t = threading.Thread(target=write)
            t.start()
            looked.wait(5)
            other.execute("DELETE FROM records WHERE seq = (SELECT max(seq) FROM records)")
            other.execute("COMMIT")
            other.close()
            t.join(10)
        self.assertEqual(raised, [SpoolCorrupt])
        self.assert_found(s)

    def test_a_begin_that_times_out_keeps_the_record(self) -> None:
        """`BEGIN` gives up (SQLITE_BUSY after the wait) and the outside tool commits: nothing of this writer's was
        written, so the record stays and the next write finds the change. Before, the look after the rollback took it
        as own."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        real = s._conn

        class Busy(_FailingConn):
            def execute(inner, sql, *args):
                if sql.startswith("BEGIN"):
                    self.outside()
                    raise BUSY
                return real.execute(sql, *args)

        s._conn = Busy(real, "BEGIN", BUSY)
        self.assertRaises(SpoolError, s.write_aggregate, "", TS, TS, {"R": {"over_share": 2}})
        s._conn = real
        self.assertEqual(s.state, "serving")
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assert_found(s)

    def test_a_lock_taken_and_given_back_without_a_write_raises_no_alarm(self) -> None:
        """Another connection that only takes the lock (or only reads) changes neither file: the write goes on."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})

        def lock_only() -> None:
            conn = sqlite3.connect(self.db, isolation_level=None)
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("SELECT count(*) FROM records").fetchall()
            conn.execute("ROLLBACK")
            conn.close()

        with self.after_the_look(s, lock_only):
            s.write_aggregate("", TS, TS, {"R": {"over_share": 2}})
        s.write_aggregate("", TS, TS, {"R": {"over_share": 3}})
        self.assertEqual((s.state, [p[0] for p in s.pages if p[0] in ("corrupt", "fenced", "file_time_set_back")]),
                         ("serving", []))

    def test_a_look_under_the_lock_that_fails_refuses_and_keeps_the_record(self) -> None:
        """The look after `BEGIN` cannot `stat` the file: rolled back, still serving but not ready, one
        `main_file_unseen` page, nothing written; the record stays, so an outside change after it is found."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        rows = len(self.records())
        real, calls = s._main_file_now, []

        def look():
            calls.append(1)
            if len(calls) == 2:  # the look under the lock
                raise MainFileUnseen.of("the database file", PermissionError(self.db))
            return real()

        with mock.patch.object(s, "_main_file_now", look):
            self.assertRaises(MainFileUnseen, s.write_aggregate, "", TS, TS, {"R": {"over_share": 2}})
        self.assertEqual((s.state, s.ready, [p[0] for p in s.pages].count("main_file_unseen"), len(self.records())),
                         ("serving", False, 1, rows))
        self.outside("UPDATE owner SET boot_id = 'outside'")  # after the refusal: the record of the last write stays
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assert_found(s)

    def test_no_memory_for_the_version_read_at_close_lets_the_lock_go(self) -> None:
        """SQLITE_NOMEM comes as a `MemoryError` (review finding 4 of round 1): the read before or after the checkpoint
        that meets one is paged and not compared, and `close()` returns and lets the lock go, so the next start serves.
        The gap left in #1180: the version compared is the one carried from the last write, so `close()` reads twice."""
        for failing in (1, 2):
            with self.subTest(failing=failing):
                self.clear()
                s = self.start()
                s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
                real, reads = s._conn, []

                class NoMemory(_FailingConn):
                    def execute(inner, sql, *args):
                        if sql == "PRAGMA data_version":
                            reads.append(1)
                            if len(reads) == failing:
                                raise MemoryError
                        return real.execute(sql, *args)

                s._conn = NoMemory(real, "", BUSY)
                s.close()
                self.assertEqual((s.state, len(reads)), ("closed", 2))
                self.assertIn(("main_file_unseen", "tenant: close: the data version: MemoryError"), s.pages)
                self.assertEqual(self.start().state, "serving")

    def test_a_take_over_while_begin_waits_still_fences(self) -> None:
        """A higher `owner.epoch` found by the look under the lock is still `fenced`, without a marker (GLB-T08)."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        with self.after_the_look(s, lambda: self.outside("UPDATE owner SET epoch = epoch + 1")):
            self.assertRaises(EpochFenced, s.write_aggregate, "", TS, TS, {})
        self.assertEqual(s.state, "fenced")
        s.close()
        self.assertFalse(os.path.exists(self.db + ".corrupt"))

    def at_the_checkpoint(self, s: SpoolFile, change, *, nth: int):
        """Runs `change` right after the `nth` look of `_main_file_now`: after the look before a checkpoint, where the
        checkpoint would wait for an outside writer."""
        real, calls = s._main_file_now, []

        def look():
            found = real()
            calls.append(1)
            if len(calls) == nth:
                change()
            return found

        return mock.patch.object(s, "_main_file_now", look)

    def test_a_commit_while_the_checkpoint_at_close_waits(self) -> None:
        """`close()`: the outside commit lands once the checkpoint runs, which takes it in. Before: a clean close, the
        next start served it."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        real = s._conn

        class AtTheCheckpoint(_FailingConn):
            def execute(inner, sql, *args):
                if sql.startswith("PRAGMA wal_checkpoint"):
                    self.outside()
                return real.execute(sql, *args)

        s._conn = AtTheCheckpoint(real, "", BUSY)
        s.close()
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))
        self.assertIn(("main_file_lost", "tenant: wal rewritten: another connection committed while the checkpoint "
                                         "waited"), s.pages)
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_a_commit_after_the_look_before_close_keeps_the_wal(self) -> None:
        """The gap left in #1180: an outside commit after the look at `close()` (and so since the last write) is found
        before the checkpoint, so that checkpoint does not run and the -wal stays as found."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        with self.at_the_checkpoint(s, self.outside, nth=1):
            s.close()
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))
        self.assertIn(("main_file_lost", "tenant: wal rewritten; the -wal is left as it is"), s.pages)
        self.assertGreater(os.path.getsize(self.db + "-wal"), 0)
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_a_commit_while_the_truncation_waits(self) -> None:
        s = self.forwarding()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        with self.at_the_checkpoint(s, self.outside, nth=2):  # the first look, then the one before the checkpoint
            self.assertRaises(SpoolCorrupt, s.truncate_wal)
        self.assert_found(s)

    def test_honest_checkpoints_raise_no_alarm(self) -> None:
        """Own truncation with a reader open (busy), then without; a clean close; a checkpoint at close that fails
        with SQLITE_FULL is not compared. Each next start serves."""
        s = self.forwarding()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        reader = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True, isolation_level=None)
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM records").fetchall()
        self.assertIsNotNone(s._truncate_once())  # busy: retried, still serving
        reader.execute("ROLLBACK")
        reader.close()
        self.assertIsNone(s._truncate_once())
        s.write_aggregate("", TS, TS, {"R": {"over_share": 2}})
        s.close()
        self.assertEqual(s.state, "closed")
        s = self.start()
        self.assertEqual(s.state, "serving")
        s.write_aggregate("", TS, TS, {"R": {"over_share": 3}})
        real = s._conn
        s._conn = _FailingConn(real, "PRAGMA wal_checkpoint", FULL)
        s.close()
        real.close()
        self.assertEqual(s.state, "closed")
        self.assertEqual(self.start().state, "serving")


if __name__ == "__main__":
    unittest.main()
