"""PLT-028 slice 2b-6g: Eldon's line-by-line of #1034, items 3, 7 and 15.

Item 3: a symbolic link put at the main file's path, the file itself moved to another folder, is never followed: not by
the compare after the open, not by the check of every write, not by a read.
Item 7: the lock file is taken inside the guarded part of the start: another writer stays `SpoolLocked`, with no page;
any other error is one `main_file_unseen` page, no marker, nothing served, and the next start serves.
Item 15: pages name an error by its short name, never by a path, and print only known marker reasons.

Real files on disk; errors a test cannot make without root are a patched `os.open` or `fcntl.flock`.
"""
from __future__ import annotations

import errno
import fcntl
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b6d as d  # noqa: E402
import test_plt_028_audit_spool_slice2b6e as e  # noqa: E402

from gateway.spool import EpochFenced, MainFileUnseen, SpoolFile, SpoolLocked  # noqa: E402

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
        self.no_marker()

    def test_a_link_put_in_place_while_running_stops_a_read(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        self.linked_away()
        with self.assertRaises(EpochFenced):
            s.local_snapshot()
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        self.assertNotIn("main_file_lost", [event for event, _ in s.pages])  # a link is not a cut file
        self.no_marker()


    def test_a_link_put_in_place_after_the_compare_of_the_open(self) -> None:
        """The size look of `_open` (`_find_main_file`) meets it: fenced at once, one page, no marker, no hang."""
        self.start().close()
        real = SpoolFile._set_pragmas

        def swapped(conn):
            real(conn)
            self.linked_away()

        pages, s, raised = None, None, None
        with mock.patch.object(SpoolFile, "_set_pragmas", staticmethod(swapped)):
            pages, s, raised = self.start_with_pager()
        self.assertIsInstance(raised, EpochFenced)
        self.assertEqual([event for event, _ in pages], ["fenced"])
        self.no_marker()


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


if __name__ == "__main__":
    unittest.main()
