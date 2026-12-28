"""PLT-028 slice 2b-8, fix round 2: the read of c54b306c (#1112). M1: the look after the late COMMIT (section 3, "the
same look runs again after `COMMIT`"); L2: the folder sync is done again until it passes; L5: `late_rows()` never takes
the writer lock (5.4, "Reads off the lock"); and the guards these touch (L6).

Real files on disk. Clocks are patched; nothing sleeps but the joins with a timeout.
"""
from __future__ import annotations

import errno
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b8 as s2b8  # noqa: E402

from gateway.spool import late  # noqa: E402
from gateway.spool.errors import SpoolError  # noqa: E402

FIELDS, OK = s2b8.FIELDS, s2b8.OK


class Case(s2b8.Case):
    def fresh(self) -> None:
        self.dir = tempfile.mkdtemp(dir=self._tmp.name)
        self.db = os.path.join(self.dir, "spool-tenant.db")

    def assert_not_settled(self, s, kept: int = 1, buffered: int = 0) -> None:
        """Nothing counts as written: no `late_rows_written`, the rows still in memory, `late_rows()` cannot count, and
        the page says in plain words that they may or may not be there. The next try writes nothing anywhere."""
        self.assertNotIn("late_rows_written", self.events(s))
        refused = [detail for event, detail in s.pages if event == "late_file_refused"]
        self.assertEqual(len(refused), 1, s.pages)
        self.assertIn("after the late COMMIT", refused[0])
        self.assertIn("may or may not be at the path", refused[0])
        self.assert_unconfirmed(refused[0])
        self.assertEqual((s.kept_outcomes(), len(s._ledger.buffer)), (kept, buffered))
        with self.assertRaises(SpoolError):
            s.late_rows()
        names = sorted(os.listdir(self.dir)) if os.path.isdir(self.dir) else None
        self.assertFalse(s.write_late())
        self.assertEqual(sorted(os.listdir(self.dir)) if os.path.isdir(self.dir) else None, names)
        self.assertEqual(self.events(s).count("late_file_refused"), 1)

    def assert_unconfirmed(self, detail: str) -> None:
        """The words of a page about rows that may be in the late file (slice 2b-9 may add the tenant file between)."""
        self.assertIn("not confirmed written", detail)
        self.assertIn("some may be in spool-late.db", detail)

    def replace_folder(self, links: bool = False) -> None:
        old = self.dir + "-old"
        os.rename(self.dir, old)
        os.mkdir(self.dir)
        if links:  # a new folder holding second names of the very same files
            for name in os.listdir(old):
                os.link(os.path.join(old, name), os.path.join(self.dir, name))


class SecondLookTests(Case):
    """M1: a late file, `-wal`, lock or folder that is not this run's after the COMMIT settles nothing."""

    def test_the_late_file_removed_before_or_after_the_commit(self) -> None:
        for point in ("tx10.before_commit", "tx10.after_commit"):
            with self.subTest(point=point):
                self.fresh()
                s, hook = self.hooked()
                hook[point] = lambda: os.unlink(self.late_path())
                self.failed_mid_request(s)
                self.assert_not_settled(s)
                self.assertFalse(os.path.exists(self.late_path()))
                s.close()
                self.assert_unconfirmed(dict(s.pages)["outcomes_lost"])

    def test_the_folder_replaced_before_or_after_the_commit(self) -> None:
        for point in ("tx10.before_commit", "tx10.after_commit"):
            with self.subTest(point=point):
                self.fresh()
                s, hook = self.hooked()
                hook[point] = self.replace_folder
                self.failed_mid_request(s)
                self.assert_not_settled(s)
                self.assertEqual(os.listdir(self.dir), [])  # nothing was written into the new folder

    def test_a_new_folder_with_links_to_the_same_files_is_another_folder(self) -> None:
        s, hook = self.hooked()
        hook["tx10.after_commit"] = lambda: self.replace_folder(links=True)
        self.failed_mid_request(s)
        self.assert_not_settled(s)
        self.assertIn("the folder of the late file was replaced", dict(s.pages)["late_file_refused"])

    def test_the_late_wal_removed_or_replaced_before_the_first_commit(self) -> None:
        def replace():
            wal = self.late_path() + "-wal"
            shutil.copy(wal, wal + ".copy")
            os.replace(wal + ".copy", wal)

        for name, change in (("removed", lambda: os.unlink(self.late_path() + "-wal")), ("replaced", replace)):
            with self.subTest(change=name):
                self.fresh()
                s, hook = self.hooked()
                hook["tx10.before_commit"] = change
                self.failed_mid_request(s)
                self.assert_not_settled(s)
                self.assertIn(f"the late -wal {'is gone' if name == 'removed' else 'was replaced'}",
                              dict(s.pages)["late_file_refused"])

    def test_the_late_lock_replaced_after_the_commit(self) -> None:
        def replace():
            lock = self.late_path() + ".lock"
            os.unlink(lock)
            Path(lock).write_bytes(b"")

        s, hook = self.hooked()
        hook["tx10.after_commit"] = replace
        self.failed_mid_request(s)
        self.assert_not_settled(s)
        self.assertIn("the late lock file at the path is not the one this writer holds",
                      dict(s.pages)["late_file_refused"])

    def test_a_failing_look_keeps_the_rows_and_the_next_try_settles_them(self) -> None:
        """The look after COMMIT cannot be made (EACCES): kept as maybe written, retried in 5 s, which finds the same
        bytes, looks again and settles them once."""
        s, hook = self.hooked()

        def fail_once():
            def failing():
                del s._late_changed  # once
                raise PermissionError(errno.EACCES, "denied")
            s._late_changed = failing
            self.addCleanup(lambda: s.__dict__.pop("_late_changed", None))

        hook["tx10.after_commit"] = fail_once
        self.failed_mid_request(s)
        self.assertNotIn("late_rows_written", self.events(s))
        self.assertIn("1 rows were committed, but the late file could not be looked at after the COMMIT "
                      "(PermissionError: EACCES); kept in memory as maybe written",
                      dict(s.pages)["late_rows_unconfirmed"])
        self.assertEqual(dict(s.pages)["late_write_failing"], "tenant: PermissionError: EACCES")
        self.assertEqual(s.kept_outcomes(), 1)
        with self.assertRaises(SpoolError):
            s.late_rows()
        self.now[0] += 5
        s._retry_late()
        self.assertEqual((s.kept_outcomes(), s.late_rows(), len(self.bodies())), (0, 1, 1))
        self.assertEqual(self.events(s).count("late_rows_written"), 1)

    def test_a_look_that_never_passes_leaves_close_saying_not_confirmed(self) -> None:
        s, hook = self.hooked()

        def fail_always():
            s._late_changed = mock.Mock(side_effect=PermissionError(errno.EACCES, "denied"))
            self.addCleanup(lambda: s.__dict__.pop("_late_changed", None))

        hook["tx10.after_commit"] = fail_always
        self.failed_mid_request(s)
        s.close()
        self.assertEqual(s.kept_outcomes(), 1)
        self.assertNotIn("late_rows_written", self.events(s))
        self.assert_unconfirmed(dict(s.pages)["outcomes_lost"])

    def test_a_failure_in_the_second_batch_leaves_the_first_settled(self) -> None:
        s, hook = self.hooked()
        self.buffering(s, "b1", "b3")
        s.fail_closed("from_plt_032")
        commits = [0]

        def second():
            commits[0] += 1
            if commits[0] == 2:
                os.unlink(self.late_path())
            else:
                hook["tx10.after_commit"] = second

        hook["tx10.after_commit"] = second
        with mock.patch.object(late, "LATE_BATCH_ROWS", 1):
            self.assertFalse(s.write_late())
        self.assertEqual(self.events(s).count("late_rows_written"), 1)
        self.assertEqual([r.audit_id for r in s._ledger.buffer], ["b3"])
        self.assertIn("1 rows are kept in memory", dict(s.pages)["late_file_refused"])
        with self.assertRaises(SpoolError):
            s.late_rows()

    def test_an_unconfirmed_commit_stays_unconfirmed_when_a_later_batch_passes_first(self) -> None:
        """A look after COMMIT fails (b1 maybe written); then a held outcome comes first in the next try, its batch
        passes, and the batch with b1 fails (BUSY): b1 is still maybe written, so `late_rows()` cannot count."""
        s, hook = self.hooked()
        self.buffering(s, "b1", "b3")
        s.write_intent("w1", "t1", FIELDS)
        s.fail_closed("from_plt_032")

        def fail_once():
            def failing():
                del s._late_changed
                raise PermissionError(errno.EACCES, "denied")
            s._late_changed = failing
            self.addCleanup(lambda: s.__dict__.pop("_late_changed", None))

        begins = [0]

        def busy_on_second():
            begins[0] += 1
            if begins[0] == 2:
                raise s2b8.BUSY
            hook["tx10.before_commit"] = busy_on_second

        with mock.patch.object(late, "LATE_BATCH_ROWS", 1):
            hook["tx10.after_commit"] = fail_once
            self.assertFalse(s.write_late())
            hook["tx10.before_commit"] = busy_on_second
            self.assertIsNone(s.record_outcome("w1", OK))  # TX10 at once: w1 first, then b1
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["b1", "w1"])
        self.assertEqual([r.audit_id for r in s._ledger.buffer], ["b1", "b3"])
        with self.assertRaises(SpoolError):
            s.late_rows()
        self.assertEqual(self.events(s).count("late_rows_unconfirmed"), 1)

    def test_a_change_between_two_late_writes_is_found_before_the_second(self) -> None:
        """The look before each TX10: the late -wal or lock replaced after a write that settled. Refused before
        anything is written, and the page says the rows reported earlier may no longer be at the path."""
        def replace_wal():
            wal = self.late_path() + "-wal"
            shutil.copy(wal, wal + ".copy")
            os.replace(wal + ".copy", wal)

        def replace_lock():
            lock = self.late_path() + ".lock"
            os.unlink(lock)
            Path(lock).write_bytes(b"")

        for name, change in (("wal", replace_wal), ("lock", replace_lock)):
            with self.subTest(change=name):
                self.fresh()
                s = self.start()
                s.write_intent("w2", "t1", FIELDS)
                self.failed_mid_request(s)
                self.assertEqual(s.late_rows(), 1)
                change()
                self.assertIsNone(s.record_outcome("w2", OK))
                detail = dict(s.pages)["late_file_refused"]
                self.assertNotIn("after the late COMMIT", detail)
                self.assertIn("the 1 rows reported written earlier in this run may no longer be at the path", detail)
                self.assertEqual(s.kept_outcomes(), 1)

    def test_l3_a_link_put_at_the_late_file_before_the_connection_opens_is_refused(self) -> None:
        """L3, narrowed by M1: SQLite follows the link and puts its `-wal` beside the target, so the `-wal` pinned
        inside the first transaction is not at the late path; nothing is counted and our file stays empty."""
        elsewhere = tempfile.mkdtemp(dir=self._tmp.name)
        real_connect = late._connect

        def swapping(uri):
            ours = os.path.join(elsewhere, "ours.db")
            os.rename(self.late_path(), ours)
            Path(elsewhere, "target.db").write_bytes(b"")
            os.symlink(os.path.join(elsewhere, "target.db"), self.late_path())
            return real_connect(uri)

        s = self.start()
        with mock.patch.object(late, "_connect", swapping):
            self.failed_mid_request(s)
        self.assertNotIn("late_rows_written", self.events(s))
        self.assertIn("the late -wal is gone", dict(s.pages)["late_file_refused"])
        self.assertEqual(s.kept_outcomes(), 1)
        self.assertEqual(os.path.getsize(os.path.join(elsewhere, "ours.db")), 0)


class FolderSyncTests(Case):
    def test_l2_a_failed_folder_sync_is_done_again_before_any_row_counts(self) -> None:
        s = self.start()
        real, synced, failed = s._sync_directory, [], [False]

        def sync():
            if os.path.exists(self.late_path()):
                if not failed[0]:
                    failed[0] = True
                    raise OSError(errno.EIO, "sync failed")
                synced.append(True)
            real()

        with mock.patch.object(s, "_sync_directory", sync):
            self.failed_mid_request(s)
            self.assertEqual((s.kept_outcomes(), self.late()), (1, []))
            self.assertIn("late_write_failing", self.events(s))
            self.now[0] += 5
            s._retry_late()
        self.assertEqual(synced, [True])  # synced on the retry, before the row counted
        self.assertEqual((s.kept_outcomes(), s.late_rows(), len(self.bodies())), (0, 1, 1))


class ReadOffTheLockTests(Case):
    """L5: `late_rows()` takes no writer lock (5.4)."""

    def test_late_rows_answers_while_another_thread_holds_the_writer_lock(self) -> None:
        s = self.start()
        self.failed_mid_request(s)
        got: list[int] = []
        with s._writer_lock:
            reader = threading.Thread(target=lambda: got.append(s.late_rows()), daemon=True)
            reader.start()
            reader.join(5)
            self.assertEqual(got, [1])
        reader.join(5)

    def test_a_pager_that_reads_late_rows_while_tx10_pages(self) -> None:
        """The pager is called with the writer lock held (TX10's pages); it asks `late_rows()` on another thread."""
        answers: list = []

        def pager(event, detail):
            if event != "late_rows_written":
                return
            box: list = []
            reader = threading.Thread(target=lambda: box.append(spool[0].late_rows()), daemon=True)
            reader.start()
            reader.join(5)
            answers.append(box[0] if box else "waited")

        spool: list = []
        s = self.start(pager=pager)
        spool.append(s)
        self.failed_mid_request(s)
        self.assertEqual(answers, [1])  # the page comes after the count; never "waited"
        self.assertEqual(s.late_rows(), 1)


if __name__ == "__main__":
    unittest.main()
