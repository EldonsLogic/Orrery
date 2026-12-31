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

from gateway.spool import EpochFenced, MainFileUnseen, SpoolCorrupt, SpoolFile, SpoolFull  # noqa: E402
from gateway.spool.constants import FILE_TIME_ROUNDING_NS  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn, _sqlite_error  # noqa: E402
from test_plt_028_audit_spool_slice2a import FULL  # noqa: E402
import test_plt_028_audit_spool_slice2b3 as b3  # noqa: E402
from gateway.spool import admission, constants  # noqa: E402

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

    def test_a_time_set_back_at_the_same_size_stops(self) -> None:
        """Eldon's answer D (comment 8235330844, "All four strict"): a tool that only puts both times back stops the
        writer too, the cost Eldon was told; one page names both files and by how much. Before: paged, not stopped."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        for path in (self.db, self.db + "-wal"):
            seen = os.stat(path).st_mtime_ns
            os.utime(path, ns=(seen - 10**9, seen - 10**9))
        pages = len(s.pages)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {"R": {"over_share": 2}})
        self.assert_stopped(s, pages, "corrupt", "main_file_rewritten", (
            "file_time_set_back", "tenant: same size, time went back: main file 1 s, -wal 1 s; stopped "
                                  "(main_file_rewritten)"))
        s.close()
        self.assertEqual(self.start().reason, "corrupt_marker_present")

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
        """Inside the allowance either way: one page naming both moves, the file serves on (P)."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.later(self.db, 400)
        self.later(self.db + "-wal", -FILE_TIME_ROUNDING_NS)
        s.write_aggregate("", TS, TS, {"R": {"over_share": 2}})
        self.assertEqual(s.state, "serving")
        words = ("tenant: same size, time moved inside the allowance, not stopped: main file 4e-07 s later, "
                 "-wal 1e-06 s back")
        self.assertEqual([p for p in s.pages if p[0] == "file_time_set_back"], [("file_time_set_back", words)])

    def test_one_file_back_past_the_allowance_stops_however_the_other_moved(self) -> None:
        """Eldon's D: one file back by 1 s and the other rounded later: before, paged as a time put back or rounded."""
        for suffix, reason in (("", "main_file_rewritten"), ("-wal", "wal_rewritten")):
            with self.subTest(suffix):
                s = self.start()
                s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
                self.later(self.db + ("-wal" if suffix == "" else ""), 400)
                self.later(self.db + suffix, -10**9)
                pages = len(s.pages)
                self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {"R": {"over_share": 2}})
                what = "-wal" if suffix else "main file"
                self.assert_stopped(s, pages, "corrupt", reason, (
                    "file_time_set_back", f"tenant: same size, time went back: {what} 1 s; stopped ({reason})"))
                s.close()
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))

    def test_the_first_file_that_fails_names_the_reason(self) -> None:
        """Review finding 5: the main file moved only inside the allowance, the `-wal` really changed: `wal_rewritten`
        (before Eldon's D the main file was set back 1 s here, which now stops on its own)."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.later(self.db, -FILE_TIME_ROUNDING_NS)
        with open(self.db + "-wal", "r+b") as wal:
            wal.seek(0, os.SEEK_END)
            wal.write(b"\0" * 512)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))
        self.assertEqual([p for p in s.pages if p[0] == "file_time_set_back"], [])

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


class OlderCopyTests(e.Case):
    """Eldon's answer D (comment 8235330844, "All four strict"): an older copy of the main file or the `-wal` put back
    in place (the inode stays) at the same size with its older time stops the writer before anything is written, leaves
    `.corrupt`, and the next start refuses. Before: paged `file_time_set_back`, the file served on."""

    def put_back(self, path: str, copy: str) -> None:
        """In place, so the inode stays, then the copy's own (older) time, as a restore that keeps times does. Keeps
        by how many seconds the time went back from what the writer recorded, as the page names it."""
        self.back = f"{(os.stat(path).st_mtime_ns - os.stat(copy).st_mtime_ns) / 1e9:g}"
        shutil.copyfile(copy, path)
        shutil.copystat(copy, path)
        os.unlink(copy)

    def older(self, path: str) -> str:
        """A copy of the file as it is now, its time one second before (as if made a second earlier)."""
        shutil.copy2(path, path + ".old")
        seen = os.stat(path).st_mtime_ns
        os.utime(path + ".old", ns=(seen - 10**9, seen - 10**9))
        return path + ".old"

    def checkpointed(self, s: SpoolFile) -> None:
        with s._writer_lock:  # everything in the main file, the -wal empty, recorded as the writer's own
            s._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            s._resee()

    def main_copy(self, s: SpoolFile) -> None:
        """An older main file of the same size: copied, then the writer's next write and checkpoint keep its size."""
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.checkpointed(s)
        copy = self.older(self.db)
        s.write_aggregate("", TS, TS, {"R": {"over_share": 2}})
        self.checkpointed(s)
        self.assertEqual(os.path.getsize(copy), os.path.getsize(self.db))
        self.put_back(self.db, copy)

    def wal_copy(self, s: SpoolFile) -> None:
        """An older `-wal` of the same size: copied, then the log restarts and the same write fills it to that size."""
        for i in range(2):  # the second write after a restart of the log has the shape of the third
            self.checkpointed(s)
            s.write_aggregate("", TS, TS, {"R": {"over_share": i + 1}})
        copy = self.older(self.db + "-wal")
        self.checkpointed(s)
        s.write_aggregate("", TS, TS, {"R": {"over_share": 3}})
        self.assertEqual(os.path.getsize(copy), os.path.getsize(self.db + "-wal"))
        self.put_back(self.db + "-wal", copy)

    def stops_before_anything_is_written(self, put, reason: str, what: str) -> None:
        s = self.start()
        put(s)
        before, pages = self.on_disk(), len(s.pages)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {"R": {"over_share": 3}})
        after = self.on_disk()  # the read of `owner.epoch` moves SQLite's read marks in the -shm only
        self.assertEqual({k: v for k, v in after.items() if not k.endswith("-shm")},
                         {k: v for k, v in before.items() if not k.endswith("-shm")})
        self.assert_stopped(s, pages, "corrupt", reason, (
            "file_time_set_back", f"tenant: same size, time went back: {what} {self.back} s; stopped ({reason})"))
        s.close()
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_an_older_main_file_put_back_stops_before_anything_is_written(self) -> None:
        self.stops_before_anything_is_written(self.main_copy, "main_file_rewritten", "main file")

    def test_an_older_wal_put_back_stops_before_anything_is_written(self) -> None:
        self.stops_before_anything_is_written(self.wal_copy, "wal_rewritten", "-wal")

    def test_an_older_copy_put_back_while_begin_waits(self) -> None:
        """Put back between the look before `BEGIN` and the one once `BEGIN` holds SQLite's lock (round 2 of #1180)."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        copy = self.older(self.db + "-wal")
        real, calls = SpoolFile._check_main_file, []

        def check(spool, name):
            real(spool, name)
            calls.append(name)
            if len(calls) == 1:
                self.put_back(self.db + "-wal", copy)

        pages = len(s.pages)
        with mock.patch.object(SpoolFile, "_check_main_file", check):
            self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {"R": {"over_share": 2}})
        self.assert_stopped(s, pages, "corrupt", "wal_rewritten", (
            "file_time_set_back", "tenant: same size, time went back: -wal 1 s; stopped (wal_rewritten)"))
        s.close()
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_an_older_copy_found_at_close_stops_without_the_checkpoint(self) -> None:
        """`close()` looks before its checkpoint: the older `-wal` stays as found, the file is marked."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.put_back(self.db + "-wal", self.older(self.db + "-wal"))
        wal = Path(self.db + "-wal").read_bytes()
        s.close()
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_rewritten"))
        self.assertIn(("file_time_set_back", "tenant: same size, time went back: -wal 1 s; stopped (wal_rewritten)"),
                      s.pages)
        self.assertEqual(Path(self.db + "-wal").read_bytes(), wal)  # not checkpointed into the main file
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_a_time_set_back_with_a_higher_epoch_fences_without_a_marker(self) -> None:
        """As every change found in place: a higher `owner.epoch` is taken for another writer's take over, even when
        the change found is only a time that went back."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.checkpointed(s)
        seen = s._seen
        conn = sqlite3.connect(self.db, isolation_level=None)
        conn.execute("UPDATE owner SET epoch = epoch + 1")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()
        self.assertEqual((os.path.getsize(self.db), os.path.getsize(self.db + "-wal")), (seen[0], seen[2]))
        for path, i in ((self.db, 1), (self.db + "-wal", 3)):
            os.utime(path, ns=(seen[i] - 10**9, seen[i] - 10**9))
        s._conn.execute("PRAGMA shrink_memory").fetchall()  # the epoch is read from the file, not the page cache
        self.assertRaises(EpochFenced, s.write_aggregate, "", TS, TS, {})
        self.assertEqual(s.state, "fenced")
        self.assertIn(("file_time_set_back", f"tenant: same size, time went back: main file 1 s, -wal 1 s; stopped "
                                             f"({s.reason})"), s.pages)
        s.close()
        self.assertFalse(os.path.exists(self.db + ".corrupt"))

class RefusedCountsPageTests(b3.Case):
    """#1191 M1 (Q-915, Eldon's condition "every loss is paged"): a count the store refuses stays in memory, is tried
    again each round, and pages `aggregates_failing` once a round (60 s) for every cause; `close()` pages what is left
    as `refusal_counts_lost`, as before."""

    flusher_ticks = b3.AggregateTests.flusher_ticks

    def failing(self, s: SpoolFile, start: int) -> list[str]:
        return [detail for event, detail in s.pages[start:] if event == "aggregates_failing"]

    def test_below_16_mib_both_streams_page_each_round_and_keep_the_counts(self) -> None:
        """Eldon's side's probe: 10 MiB free. `preauth` has a working platform stream, so no other page hides it."""
        told = []
        for s in (self.start(), self.preauth(platform_stream=lambda event, fields: told.append(event))):
            with self.subTest(stream=s.stream):
                s._ledger.refused[("t1", "R", "tenant_limit")] += 2
                s._ledger.refused[("t2", "R", "tenant_limit")] += 1  # two owners in `tenant`: still one page a round
                pages = len(s.pages)
                with mock.patch.object(admission, "_measure", return_value=(0, 10 * b3.MIB)):
                    self.flusher_ticks(s, 2, 60)
                self.assertEqual(self.failing(s, pages), [f"{s.stream}: SpoolFull"] * 2)
                self.assertEqual(s._ledger.refused - s._ledger.written, s._ledger.refused)  # all still to be written
                self.assertEqual(self.aggregates(s.stream), [])
                pages = len(s.pages)
                self.flusher_ticks(s, 1, 60)  # the disk has room again: written once, no further page
                self.assertEqual(self.failing(s, pages), [])
                self.assertEqual(+(s._ledger.refused - s._ledger.written), {})
                self.assertEqual(len(self.aggregates(s.stream)), 1 if s.stream == "preauth" else 2)
        self.assertIn("preauth_counts", told)

    def test_the_band_and_the_cap_page_with_a_healthy_disk(self) -> None:
        s = self.start()
        for i in range(constants.AGGREGATE_CAP["tenant"]):  # eight unforwarded aggregates of `t1`: the cap
            s.write_aggregate("t1", TS, TS, {"R": {"over_share": i + 1}})
        s._ledger.refused[("t1", "R", "tenant_limit")] += 1
        pages = len(s.pages)
        self.flusher_ticks(s, 1, 60)
        self.assertEqual(self.failing(s, pages), ["tenant: AdmissionRefused"])
        s._ledger.refused[("t2", "R", "tenant_limit")] += 1
        with mock.patch.dict(admission.AGGREGATE_BAND_UNITS, {"tenant": 0}):  # the band is full
            self.flusher_ticks(s, 1, 60)
        self.assertEqual(self.failing(s, pages), ["tenant: AdmissionRefused"] * 2)
        self.assertNotIn("guard_refusing", [e for e, _ in s.pages[pages:]])
        left = s._ledger.refused - s._ledger.written  # the refused TX4 is itself counted (G) and waits too
        self.assertEqual((left[("t1", "R", "tenant_limit")], left[("t2", "R", "tenant_limit")]), (1, 1))

    def test_no_page_when_every_count_is_written(self) -> None:
        s = self.start()
        s._ledger.refused[("t1", "R", "tenant_limit")] += 1
        pages = len(s.pages)
        self.flusher_ticks(s, 2, 60)
        self.assertEqual(self.failing(s, pages), [])
        self.assertEqual(len(self.aggregates()), 1)

    def test_close_pages_the_counts_left_as_before(self) -> None:
        """The drain's two count rounds send no `aggregates_failing`; what the cap still refuses is
        `refusal_counts_lost`."""
        s = self.start()
        for i in range(constants.AGGREGATE_CAP["tenant"]):
            s.write_aggregate("t1", TS, TS, {"R": {"over_share": i + 1}})
        s._ledger.refused[("t1", "R", "tenant_limit")] += 1
        pages = len(s.pages)
        s.close()
        events = [e for e, _ in s.pages[pages:]]
        self.assertNotIn("aggregates_failing", events)
        self.assertIn("refusal_counts_lost", events)


if __name__ == "__main__":
    unittest.main()
