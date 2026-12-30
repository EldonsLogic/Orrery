"""PLT-028 slice 2b-6g: Eldon's line-by-line of #1034, items 3, 7 and 15.

Item 3: a symbolic link put at the main file's path, the file itself moved to another folder, is never followed: not by
the compare after the open, not by the check of every write, not by a read.
Item 7: the lock file is taken inside the guarded part of the start: another writer stays `SpoolLocked`, with no page;
any other error is one `main_file_unseen` page, no marker, nothing served, and the next start serves.
Item 15: pages name an error by its short name, never by a path, and print only known marker reasons.
Round 1 of the review of #1044: L1 (a read looks again after its `connect`), L3 and L4 (one look after the open's
compare, which returns a fenced spool), L5 (short error names in the other pages), L6 (two writers at once).

Real files on disk; errors a test cannot make without root are a patched `os.open` or `fcntl.flock`.
"""
from __future__ import annotations

import errno
import fcntl
import os
from pathlib import Path
import sqlite3
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b6d as d  # noqa: E402
import test_plt_028_audit_spool_slice2b6e as e  # noqa: E402

from gateway.spool import EpochFenced, MainFileUnseen, SpoolFile, SpoolLocked  # noqa: E402
from gateway.spool.errors import SpoolFull  # noqa: E402

FIELDS = d.FIELDS


def fds() -> int:
    return len(os.listdir("/dev/fd"))


class Case(e.Case):
    def linked_away(self, db: str | None = None) -> str:
        """The main file moved to another folder, a symbolic link to it put in its place. Returns the other folder."""
        db = db or self.db
        other = os.path.join(self.dir, "other")
        os.makedirs(other, exist_ok=True)
        moved = os.path.join(other, os.path.basename(db))
        os.rename(db, moved)
        os.symlink(moved, db)
        return other

    def start_with_pager(self, **kw) -> tuple[list, SpoolFile | None, BaseException | None]:
        pages: list = []
        try:
            s = SpoolFile.start(self.dir, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                                clock=lambda: d.TS, pager=lambda event, detail: pages.append((event, detail)), **kw)
        except BaseException as exc:  # noqa: BLE001 - examined by the caller
            return pages, None, exc
        self.spools.append(s)
        return pages, s, None


class LinkTests(Case):
    """Item 3."""

    def test_a_link_put_in_place_during_the_open_is_never_served(self) -> None:
        self.start().close()
        seen = {}

        def hook(at: str) -> None:
            if at == "open.before_connect":
                seen["other"] = self.linked_away()

        s = self.start(test_hook=hook, environment="test")
        self.assertEqual((s.state, s.reason, s.ready), ("fenced", "main_file_replaced", False))
        self.assertFalse(os.path.exists(os.path.join(seen["other"], "spool-tenant.db-wal")))  # SQLite wrote nothing
        self.no_marker()

    def test_a_link_put_in_place_while_running_stops_the_next_write(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        self.linked_away()
        with self.assertRaises(EpochFenced):
            s.write_intent("a2", "t1", FIELDS)
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        self.replaced_marker()  # card 2

    def test_a_link_put_in_place_while_running_stops_a_read(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        self.linked_away()
        with self.assertRaises(EpochFenced):
            s.local_snapshot()
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        self.assertNotIn("main_file_lost", [event for event, _ in s.pages])  # a link is not a cut file
        self.replaced_marker()  # card 2


    def test_a_link_put_in_place_after_the_compare_of_the_open(self) -> None:
        """The size look of `_open` meets it (#1034 L4): a fenced spool is returned, as from the compare, one page,
        no marker, no hang; never a raise out of `start`."""
        self.start().close()
        real = SpoolFile._set_pragmas

        def swapped(conn):
            real(conn)
            self.linked_away()

        with mock.patch.object(SpoolFile, "_set_pragmas", staticmethod(swapped)):
            pages, s, raised = self.start_with_pager()
        self.assertIsNone(raised)
        self.assertEqual((s.state, s.reason, s.ready), ("fenced", "main_file_replaced", False))
        self.assertEqual([event for event, _ in pages], ["fenced"])
        self.no_marker()

    def test_a_link_to_a_short_file_after_the_compare_is_replaced_not_cut(self) -> None:
        """#1034 L3: the size look never follows the link, so a short target is not `file_under_one_page`."""
        self.start().close()
        real = SpoolFile._set_pragmas
        short = os.path.join(self.dir, "short")

        def swapped(conn):
            real(conn)
            Path(short).write_bytes(b"x" * 100)
            os.rename(self.db, self.db + ".away")
            os.symlink(short, self.db)

        with mock.patch.object(SpoolFile, "_set_pragmas", staticmethod(swapped)):
            pages, s, raised = self.start_with_pager()
        self.assertIsNone(raised)
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        self.assertEqual([event for event, _ in pages], ["fenced"])
        self.no_marker()

    def test_a_link_put_in_place_just_before_a_read_connects(self) -> None:
        """#1034 L1: a second look after the read's `connect`, before its first statement, so SQLite never makes a
        `-wal` beside the target."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        real, seen = sqlite3.connect, {}

        def connect(*a, **kw):
            if "mode=ro" in str(a[0]) and not seen:
                seen["other"] = self.linked_away()
            return real(*a, **kw)

        with mock.patch.object(sqlite3, "connect", connect):
            with self.assertRaises(EpochFenced):
                s.local_snapshot()
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        self.assertEqual([event for event, _ in s.pages].count("fenced"), 1)
        self.assertEqual(sorted(os.listdir(seen["other"])), ["spool-tenant.db"])  # no -wal or -shm made there
        self.replaced_marker()  # card 2


class TwoWritersTests(Case):
    """#1034 L6: two writers start at the same moment on one folder."""

    def test_exactly_one_serves(self) -> None:
        self.start().close()
        gate = threading.Barrier(2)
        out: list = [None, None]

        def run(i: int) -> None:
            gate.wait(5)
            out[i] = self.start_with_pager()

        threads = [threading.Thread(target=run, args=(i,)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
            self.assertFalse(t.is_alive())
        served = [o for o in out if o[1] is not None]
        locked = [o for o in out if o[1] is None]
        self.assertEqual(len(served), 1)
        self.assertEqual(served[0][1].state, "serving")
        self.assertEqual(len(locked), 1)
        self.assertIsInstance(locked[0][2], SpoolLocked)
        self.assertEqual((served[0][0], locked[0][0]), ([], []))  # no page on either side
        self.no_marker()
        served[0][1].close()
        self.assertEqual(self.start().state, "serving")  # the next start serves


class LockTests(Case):
    """Item 7."""

    def assert_one_page(self, pages, raised, name: str) -> None:
        self.assertIsInstance(raised, MainFileUnseen)
        self.assertEqual(pages, [("main_file_unseen", f"tenant: start: the lock file: {name}")])
        self.assertNotIn(self.dir, str(raised))
        self.no_marker()

    def test_another_writer_is_still_locked_and_pages_nothing(self) -> None:
        s = self.start()
        before = fds()
        pages, _, raised = self.start_with_pager()
        self.assertIsInstance(raised, SpoolLocked)
        self.assertEqual((pages, fds()), ([], before))
        self.assertEqual(s.state, "serving")  # the live writer is untouched
        s.write_intent("a1", "t1", FIELDS)

    def test_errors_of_the_lock_file(self) -> None:
        """Errors a test cannot make for real without root: a read-only disk, a full one, a quota, a disk gone bad,
        too many open files; on the `flock`: ENOLCK (a network disk without locks) and EIO."""
        real_open, real_flock = os.open, fcntl.flock
        for call, code in (("open", errno.EROFS), ("open", errno.ENOSPC), ("open", errno.EDQUOT), ("open", errno.EIO),
                           ("open", errno.EMFILE), ("flock", errno.ENOLCK), ("flock", errno.EIO)):
            with self.subTest(call=call, code=errno.errorcode[code]):
                self.clear()
                self.start().close()

                def failing_open(path, *a, **kw):
                    if call == "open" and str(path).endswith(".lock"):
                        raise OSError(code, os.strerror(code), path)
                    return real_open(path, *a, **kw)

                def failing_flock(fd, how):
                    if call == "flock":
                        raise OSError(code, os.strerror(code))
                    return real_flock(fd, how)

                before = fds()
                with mock.patch.object(os, "open", failing_open), mock.patch.object(fcntl, "flock", failing_flock):
                    pages, _, raised = self.start_with_pager()
                self.assert_one_page(pages, raised, errno.errorcode[code])
                self.assertEqual(fds(), before)
                self.assertEqual(self.start().state, "serving")  # the next start looks again

    def test_real_errors_of_the_lock_file(self) -> None:
        lock = self.db + ".lock"

        def folder_gone():
            self.dir_backup = self.dir + ".away"
            os.rename(self.dir, self.dir_backup)
            return lambda: os.rename(self.dir_backup, self.dir)

        def a_folder_there():
            os.remove(lock)
            os.mkdir(lock)
            return lambda: os.rmdir(lock)

        def a_link_loop():
            os.remove(lock)
            os.symlink(lock, lock)
            return lambda: os.remove(lock)

        def no_rights():
            os.chmod(lock, 0)
            return lambda: os.chmod(lock, 0o600)

        cases = [(folder_gone, "ENOENT"), (a_folder_there, "EISDIR"), (a_link_loop, "ELOOP")]
        if os.geteuid() != 0:
            cases.append((no_rights, "EACCES"))
        for make, name in cases:
            with self.subTest(name=name):
                self.clear()
                self.start().close()
                undo = make()
                before = fds()
                pages, _, raised = self.start_with_pager()
                undo()
                self.assert_one_page(pages, raised, name)
                self.assertEqual(fds(), before)
                self.assertEqual(self.start().state, "serving")


class PageTextTests(Case):
    """Item 15."""

    def test_a_marker_that_cannot_be_deleted_pages_no_path(self) -> None:
        s = self.start()
        path = self.db + ".wt_stopped.store_mismatch"
        with mock.patch.object(os, "unlink", side_effect=PermissionError(errno.EACCES, "denied", path)):
            self.assertEqual(s._release_stop("store_mismatch"),
                             ("stop_marker_undeleted", "tenant: store_mismatch: EACCES"))

    def test_a_marker_that_cannot_be_written_pages_no_path(self) -> None:
        s = self.start()
        s._marker_unwritten(".corrupt", "main_file_gone", PermissionError(errno.EACCES, "denied", self.db + ".corrupt"))
        self.assertEqual(s.pages[-1], ("corrupt_marker_unwritten", "main_file_gone: EACCES"))

    def test_a_planted_marker_name_is_never_paged(self) -> None:
        self.start().close()
        Path(self.db + ".wt_stopped.store_mismatch").touch()
        Path(self.db + ".wt_stopped.call me at once").touch()
        s = self.start()
        self.assertIn(("write_through_stopped", "tenant: marker store_mismatch, 1 unknown"), s.pages)
        self.assertNotIn("call me", str(s.pages))
        self.assertIn("call me at once", s.stop_reasons())  # the unknown reason still stops write-through
        self.assertFalse(s.writes_ready)

    def test_a_failing_flush_pages_a_short_name(self) -> None:
        """#1034 L5: `buffer_flush_failing` and `aggregates_failing` print the error's short name, never its text."""
        s = self.start()
        secret = OSError(errno.EIO, "injected", self.db)
        waits = []
        s._flusher_wait = lambda delay, failing: (waits.append(delay), len(waits) < 2)[1]
        with mock.patch.object(s, "flush_batch", side_effect=secret), \
                mock.patch.object(s, "_write_due_aggregates", side_effect=sqlite3.OperationalError(self.db)):
            s._run_flusher()
        texts = [detail for event, detail in s.pages if event in ("buffer_flush_failing", "aggregates_failing")]
        self.assertEqual(texts[:2], ["tenant: OSError: EIO", "tenant: OperationalError"])
        self.assertNotIn(self.dir, str(s.pages))

    def test_a_wrapped_error_pages_the_code_of_its_cause(self) -> None:
        """A full disk is `SpoolFull` raised from the error under it: the page keeps that code, not its text."""
        s = self.start()

        def full():
            raise SpoolFull("tx9: SQLITE_FULL") from OSError(errno.ENOSPC, "full", self.db)

        waits = []
        s._flusher_wait = lambda delay, failing: (waits.append(delay), len(waits) < 2)[1]
        with mock.patch.object(s, "flush_batch", side_effect=full):
            s._run_flusher()
        self.assertIn(("buffer_flush_failing", "tenant: SpoolFull: ENOSPC"), s.pages)
        self.assertNotIn(self.dir, str(s.pages))

    def test_a_failing_key_rotation_pages_a_short_name(self) -> None:
        from gateway.spool.writes import rotate_keys
        secret = RuntimeError(f"provider said {self.dir}")

        def hook(point: str) -> None:
            if point == "tx7.before_commit":
                raise secret

        t = self.start(environment="test", test_hook=hook)
        p = SpoolFile.start(self.dir, stream="preauth", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            clock=lambda: d.TS, pager=lambda *_: None)
        self.spools.append(p)
        with self.assertRaises(RuntimeError):
            rotate_keys(t, p, "k2")
        (detail,) = [detail for event, detail in t.pages if event == "key_rotation_failed"]
        self.assertTrue(detail.endswith(": RuntimeError"), detail)
        self.assertNotIn(self.dir, detail)


if __name__ == "__main__":
    unittest.main()
