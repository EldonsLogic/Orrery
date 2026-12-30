"""PLT-028, the last checks of the row (gateway-audit-spool.md 2.3, section 3, "The file at the path", and 7.3):
README condition 20 (a), the check of every write finds a main file or a `-wal` written over in place.

Real files on disk; nothing sleeps.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b6e as e  # noqa: E402

from gateway.spool import EpochFenced, MainFileUnseen, SpoolCorrupt, SpoolFull  # noqa: E402
from gateway.spool.constants import FILE_TIME_ROUNDING_NS  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn, _sqlite_error  # noqa: E402
from test_plt_028_audit_spool_slice2a import FULL  # noqa: E402

FIELDS, TS, OK = e.FIELDS, e.TS, e.OK
LATER = 1_001  # the smallest later time at the same size that stops (spec 3: one microsecond, measured)
BUSY = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_BUSY, "SQLITE_BUSY")


class OverwriteInPlaceTests(e.Case):
    """README 20 (a): size and `st_mtime_ns` of both files, against what this writer saw after its own last write."""

    def test_an_older_wal_copied_over_the_running_one(self) -> None:
        """Eldon's case on #934: before, the next start served fewer records without a page."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        shutil.copy(self.db + "-wal", self.db + "-wal.old")
        for i in range(3):
            s.write_aggregate("", TS, TS, {"R": {"over_share": i + 2}})
        shutil.copyfile(self.db + "-wal.old", self.db + "-wal")  # in place: the inode stays
        os.unlink(self.db + "-wal.old")
        before = self.on_disk()
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        after = self.on_disk()  # nothing written; the read of `owner.epoch` moves SQLite's read marks in the -shm only
        self.assertEqual({k: v for k, v in after.items() if not k.endswith("-shm")},
                         {k: v for k, v in before.items() if not k.endswith("-shm")})
        self.assert_stopped(s, -1, "corrupt", "wal_rewritten")
        s.close()
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_a_main_file_written_over_with_its_own_bytes(self) -> None:
        """The same inode, the same size, the same bytes even: only the file time tells."""
        s = self.start()
        self.grown(s)
        shutil.copy(self.db, self.db + ".same")
        seen = os.stat(self.db).st_mtime_ns
        shutil.copyfile(self.db + ".same", self.db)
        os.utime(self.db, ns=(seen + LATER, seen + LATER))  # later, past the rounding allowance (spec 3)
        os.unlink(self.db + ".same")
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assert_stopped(s, -1, "corrupt", "main_file_rewritten")

    def test_a_rollback_after_a_spill_is_recorded_and_raises_no_alarm(self) -> None:
        """Frames of a spilled cache reach the `-wal` before the ROLLBACK: the record cleared before `BEGIN` keeps them
        from being an alarm (red without it), and the files are recorded again after the ROLLBACK."""
        s, hook = self.hooked()
        s._conn.execute("PRAGMA cache_size=2").fetchall()
        for i in range(60):
            self.assertIs(s.buffer_record(f"b{i}", f"t{i % 2}", dict(FIELDS, route="G" * 3000), OK), True)
        wal = os.path.getsize(self.db + "-wal")

        def boom() -> None:
            raise OSError("simulated")

        hook["tx9.before_commit"] = boom
        self.assertRaises(OSError, s.flush_batch)
        self.assertGreater(os.path.getsize(self.db + "-wal"), wal)  # the spill reached the -wal
        while s.flush_batch():
            pass
        self.assertEqual((s.state, len(self.ids())), ("serving", 60))

    def test_no_alarm_in_normal_work(self) -> None:
        """Every kind of write, reads, the truncation, the automatic checkpoint and the checkpoint at `close()`."""
        s = self.forwarding()
        for i in range(120):
            self.assertIs(s.buffer_record(f"b{i}", f"t{i % 3}", dict(FIELDS, route="G" * 2000), OK), True)
            if i % 4 == 0:
                s.flush_batch()
                s.write_intent(f"w{i}", "t1", FIELDS)
                s.write_outcome(f"w{i}", OK)
                s.local_snapshot()
            if i % 40 == 39:
                self.assertIsNone(s.truncate_wal())
        while s.flush_batch():
            pass
        self.assertEqual((s.state, [p for p in s.pages if p[0] in ("corrupt", "main_file_unseen")]), ("serving", []))
        s.close()
        self.assertNotIn("main_file_lost", [p[0] for p in s.pages])
        self.assertEqual(self.start().state, "serving")

    def test_a_time_set_back_at_the_same_size_is_paged_not_stopped(self) -> None:
        """(P) A backup tool that puts the times back: recorded and paged, the file still serves; a later change of
        size is still found. Round 2, Low 1: a second time put back within the minute pages too (before, it did not)."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        for path in (self.db, self.db + "-wal"):
            seen = os.stat(path).st_mtime_ns
            os.utime(path, ns=(seen - 10**9, seen - 10**9))
        s.write_aggregate("", TS, TS, {"R": {"over_share": 2}})
        main = os.stat(self.db).st_mtime_ns
        os.utime(self.db, ns=(1, 1))
        s.write_aggregate("", TS, TS, {"R": {"over_share": 3}})
        self.assertEqual(s.state, "serving")
        self.assertEqual([p for p in s.pages if p[0] == "file_time_set_back"],
                         [("file_time_set_back", "tenant: same size, time went back: main file 1 s, -wal 1 s"),
                          ("file_time_set_back",
                           f"tenant: same size, time went back: main file {(main - 1) / 1e9:g} s")])
        with open(self.db + "-wal", "r+b") as wal:
            wal.seek(0, os.SEEK_END)
            wal.write(b"\0" * 512)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))

    def test_a_change_after_a_rollback_is_found(self) -> None:
        """The rollback records the files; what changes them after it is found by the next write."""
        s, hook = self.hooked()

        def boom() -> None:
            raise OSError("simulated")

        hook["tx4.before_commit"] = boom
        self.assertRaises(OSError, s.write_aggregate, "", TS, TS, {})
        hook.clear()
        seen = os.stat(self.db).st_mtime_ns
        os.utime(self.db, ns=(seen + LATER, seen + LATER))
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.reason), ("corrupt", "main_file_rewritten"))

    def test_an_older_wal_copied_over_after_the_truncation(self) -> None:
        """`truncate_wal` records the empty `-wal` it left; a copy put over it in place is found."""
        s = self.forwarding()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        shutil.copy(self.db + "-wal", self.db + "-wal.old")
        self.assertIsNone(s.truncate_wal())
        self.assertEqual(os.path.getsize(self.db + "-wal"), 0)
        shutil.copyfile(self.db + "-wal.old", self.db + "-wal")
        os.unlink(self.db + "-wal.old")
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))

    def test_another_writer_that_moved_the_epoch_still_fences(self) -> None:
        """GLB-T08 without the test helpers: the new owner's commit changes the `-wal`, so the look finds a change, but
        `owner.epoch` says another writer took over: `fenced` as before, no marker and no late file."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        conn = sqlite3.connect(self.db, isolation_level=None)
        conn.execute("UPDATE owner SET epoch = epoch + 1")
        conn.close()
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual((s.state, s.reason), ("fenced", f"owner.epoch is {s.epoch + 1}, this writer holds {s.epoch}"))
        s.close()
        self.assertEqual(sorted(n for n in os.listdir(self.dir) if n.endswith((".corrupt", ".failed", "late.db"))), [])

    def test_an_older_copy_with_a_lower_epoch_stays_corrupt(self) -> None:
        """Only a higher `owner.epoch` is a take over: a copy from before this start, put back in place, stops as
        `corrupt` with its marker, so the next start does not serve it."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        with s._writer_lock:  # everything in the main file, the -wal empty
            s._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            s._resee()
        old = os.path.join(self.dir, "old")
        os.mkdir(old)
        shutil.copy(self.db, os.path.join(old, "copy.db"))
        conn = sqlite3.connect(os.path.join(old, "copy.db"), isolation_level=None)
        conn.execute("UPDATE owner SET epoch = epoch - 1")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()
        seen = os.stat(self.db).st_mtime_ns
        shutil.copyfile(os.path.join(old, "copy.db"), self.db)
        os.utime(self.db, ns=(seen + LATER, seen + LATER))
        s._conn.execute("PRAGMA shrink_memory").fetchall()  # the epoch is read from the file, not the page cache
        self.assertRaises(SpoolCorrupt, s.write_outcome, "w1", OK)
        self.assertEqual((s.state, s.reason), ("corrupt", "main_file_rewritten"))
        s.close()
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_a_take_over_found_at_close_fences_without_a_marker(self) -> None:
        """`close()` runs the same look before its checkpoint: a higher epoch there is `fenced` too."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", OK)
        conn = sqlite3.connect(self.db, isolation_level=None)
        conn.execute("UPDATE owner SET epoch = epoch + 1")
        conn.close()
        s.close()
        self.assertEqual(s.state, "fenced")
        self.assertFalse(os.path.exists(self.db + ".corrupt"))

    def test_an_interrupt_before_the_look_after_commit_raises_no_alarm(self) -> None:
        """The record stays clear, so the next look only records: no false alarm (and, named in spec 3, no compare)."""
        s = self.start()
        real, calls = s._main_file_now, []

        def look():
            calls.append(1)
            if len(calls) == 3:  # before `BEGIN`, after it (round 2), after `COMMIT`
                raise KeyboardInterrupt
            return real()

        with mock.patch.object(s, "_main_file_now", look):
            self.assertRaises(KeyboardInterrupt, s.write_aggregate, "", TS, TS, {"R": {"over_share": 1}})
        s.write_aggregate("", TS, TS, {"R": {"over_share": 2}})
        self.assertEqual(s.state, "serving")

    def later(self, path: str, by: int) -> None:
        seen = os.stat(path).st_mtime_ns
        os.utime(path, ns=(seen + by, seen + by))

    def test_a_restore_rounded_to_a_microsecond_or_through_a_float_is_paged_not_stopped(self) -> None:
        """Review finding 1: a tool that puts the times back through a float or at microsecond precision moves them up
        to 1 microsecond later about half the time (measured: 119 ns through a float, up to 738 ns through a float to
        microseconds). At the same size that pages and serves, at both edges and for both files."""
        s = self.start()

        def write(i: int) -> None:
            self.assertIs(s.buffer_record(f"b{i}", "t1", FIELDS, OK), True)
            s.flush_batch()

        for i in range(40):  # through floats, as `os.utime` with seconds does
            write(i)
            for path in (self.db, self.db + "-wal"):
                st = os.stat(path)
                os.utime(path, (st.st_atime, st.st_mtime))
        for i, path in enumerate((self.db, self.db + "-wal")):  # the edge itself, each file alone
            write(100 + i)
            self.later(path, FILE_TIME_ROUNDING_NS)
        write(200)
        self.assertEqual((s.state, [p[0] for p in s.pages if p[0] in ("corrupt", "fenced")]), ("serving", []))
        self.assertEqual([p[0] for p in s.pages if p[0] == "file_time_set_back"], ["file_time_set_back"])  # a minute

    def test_a_later_time_past_the_allowance_stops_for_each_file(self) -> None:
        for suffix, reason in (("", "main_file_rewritten"), ("-wal", "wal_rewritten")):
            with self.subTest(suffix):
                s = self.start()
                s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
                self.later(self.db + suffix, LATER)
                self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
                self.assertEqual((s.state, s.reason), ("corrupt", reason))
                s.close()
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))

    def test_a_time_inside_the_allowance_with_another_size_stops(self) -> None:
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        seen = os.stat(self.db + "-wal").st_mtime_ns
        with open(self.db + "-wal", "r+b") as wal:
            wal.seek(0, os.SEEK_END)
            wal.write(b"\0" * 512)
        os.utime(self.db + "-wal", ns=(seen + FILE_TIME_ROUNDING_NS, seen + FILE_TIME_ROUNDING_NS))
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))

    def test_a_restore_that_rounds_one_file_later_and_the_other_back_pages_both(self) -> None:
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.later(self.db, 400)
        self.later(self.db + "-wal", -10**9)
        s.write_aggregate("", TS, TS, {"R": {"over_share": 2}})
        self.assertEqual(s.state, "serving")
        words = "tenant: same size, time put back or rounded: main file 4e-07 s later, -wal 1 s back"
        self.assertEqual([p for p in s.pages if p[0] == "file_time_set_back"], [("file_time_set_back", words)])

    def test_the_first_file_that_fails_names_the_reason(self) -> None:
        """Review finding 5: the main file only set back (allowed), the `-wal` really changed: `wal_rewritten`."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.later(self.db, -10**9)
        with open(self.db + "-wal", "r+b") as wal:
            wal.seek(0, os.SEEK_END)
            wal.write(b"\0" * 512)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))

    def test_when_both_files_fail_the_main_file_names_the_reason(self) -> None:
        """#1180 fix-check, nit B: both changed past the allowance: the main file is named first."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.later(self.db, LATER)
        self.later(self.db + "-wal", LATER)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.reason), ("corrupt", "main_file_rewritten"))

    def test_no_memory_for_the_epoch_read_stays_corrupt(self) -> None:
        """Review finding 4: SQLITE_NOMEM comes as a `MemoryError`; the epoch read that meets one leaves `corrupt` with
        its marker, in a write and in `close()`, and the lock is let go."""
        for at_close in (False, True):
            with self.subTest(at_close=at_close):
                s = self.start()
                s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
                real, armed = s._conn, []

                class NoMemory:
                    def __getattr__(self, name):
                        return getattr(real, name)

                    def execute(self, sql, *args):
                        if armed and sql == "SELECT epoch FROM owner WHERE one = 1":
                            raise MemoryError
                        return real.execute(sql, *args)

                s._conn = NoMemory()
                self.later(self.db, LATER)
                armed.append(1)
                if not at_close:
                    self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
                s.close()
                self.assertEqual((s.state, s.reason), ("corrupt", "main_file_rewritten"))
                self.assertTrue(os.path.exists(self.db + ".corrupt"))
                self.assertEqual(self.start().reason, "corrupt_marker_present")  # the lock was let go
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))

    def test_a_failed_commit_records_the_files(self) -> None:
        """Review finding 6: SQLITE_FULL on COMMIT (rolled back, still serving); a change after it is found."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        real = s._conn
        s._conn = _FailingConn(real, "COMMIT", FULL)
        self.assertRaises(SpoolFull, s.write_aggregate, "", TS, TS, {"R": {"over_share": 2}})
        s._conn = real
        self.assertEqual(s.state, "serving")
        self.later(self.db, LATER)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.reason), ("corrupt", "main_file_rewritten"))

    def test_a_failed_truncation_records_the_files(self) -> None:
        """Review finding 6: a busy checkpoint in one attempt of `truncate_wal` (returned, still serving); a change
        after it is found."""
        s = self.forwarding()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        real = s._conn
        s._conn = _FailingConn(real, "PRAGMA wal_checkpoint", BUSY)
        self.assertEqual(s._truncate_once(), "SQLITE_BUSY")
        s._conn = real
        self.assertEqual(s.state, "serving")
        self.later(self.db + "-wal", LATER)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))

    def test_a_look_that_fails_after_a_rollback_keeps_the_first_error(self) -> None:
        """Review finding 6: the record after a rollback never raises; the write's own error comes out."""
        s, hook = self.hooked()
        failing = []
        real_stat = os.stat

        def stat(path, *a, **kw):
            if failing and str(path) == self.db:
                raise PermissionError(path)
            return real_stat(path, *a, **kw)

        def boom() -> None:
            failing.append(1)
            raise OSError("simulated")

        hook["tx4.before_commit"] = boom
        with mock.patch.object(os, "stat", stat):
            with self.assertRaises(OSError) as caught:
                s.write_aggregate("", TS, TS, {})
        self.assertNotIsInstance(caught.exception, MainFileUnseen)
        self.assertEqual(s.state, "serving")

    def test_a_take_over_raises_epoch_fenced(self) -> None:
        """Review finding 6: a write that finds another writer's higher epoch raises `EpochFenced`, not
        `SpoolCorrupt`."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        conn = sqlite3.connect(self.db, isolation_level=None)
        conn.execute("UPDATE owner SET epoch = epoch + 1")
        conn.close()
        self.assertRaises(EpochFenced, s.write_aggregate, "", TS, TS, {})
        self.assertEqual(s.state, "fenced")


if __name__ == "__main__":
    unittest.main()
