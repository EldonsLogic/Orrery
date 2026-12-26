"""PLT-028 slice 2b-6f: a failing look at the disk during a start, and a planted pipe or link at the start (Eldon's
line-by-line of #947, items 9, 10, 11, 13, 15, 17, 18, 26 to 28 and 30; our review of #947, M1 and L2 to L4).

The rule: one failing look ends that start with exactly one page and no marker, and the next start tries again; a pipe
or a link planted at a path of the file never hangs the start and is never paged as a disk fault.

Real files on disk; a failing look is a patched `os` call that raises EIO once.
"""
from __future__ import annotations

import errno
import os
import socket
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b6d as d  # noqa: E402
import test_plt_028_audit_spool_slice2b6e as e  # noqa: E402

from gateway.spool import MainFileUnseen, SpoolFile  # noqa: E402

FIELDS, TS = d.FIELDS, d.TS
LOOKS = ("stat", "lstat", "open", "listdir", "fstat", "pread")  # #1034 L6: `pread` too


def unseen(pages: list) -> list:
    return [detail for event, detail in pages if event == "main_file_unseen"]


class Case(e.Case):
    def old_file(self) -> None:
        """An old file with one open row, so that the start runs every step: TX0, the rewrite-free step 4, step 5,
        TX6 and step 7."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        s.close()

    def fake_store(self):
        return d.slice2b6c.FakeAuditStore()

    @staticmethod
    def fds() -> int:
        return len(os.listdir("/proc/self/fd"))

    def looks(self, fail_at: int | None = None) -> tuple[list[tuple[str, str]], list]:
        """Patches the five looks; records each one at a path of the spool (the lock file left out: step 1), and makes
        the one numbered `fail_at` raise EIO. Returns the list it fills and the patches."""
        seen: list[tuple[str, str]] = []
        fds: dict[int, str] = {}
        real = {name: getattr(os, name) for name in LOOKS}

        def ours(path) -> bool:
            path = str(path)
            return path.startswith(self.dir) and not path.endswith(".lock")

        def look(name, path):
            seen.append((name, os.path.basename(str(path))))
            if len(seen) - 1 == fail_at:
                raise OSError(errno.EIO, "injected")

        def wrap(name):
            def call(target, *a, **kw):
                key = fds.get(target) if name in ("fstat", "pread") else (target if ours(target) else None)
                if key is not None:
                    look(name, key)
                result = real[name](target, *a, **kw)
                if name == "open" and key is not None:
                    fds[result] = str(target)
                return result
            return call

        return seen, [mock.patch.object(os, name, wrap(name)) for name in LOOKS]

    def run_start(self, fail_at: int | None, **kw) -> tuple[list, list, SpoolFile | None, BaseException | None]:
        pages: list = []
        seen, patches = self.looks(fail_at)
        s = raised = None
        for p in patches:
            p.start()
        try:
            # the root helper: the others flush once after the start, which is not part of it
            s = base.SpoolTestCase.start(self, pager=lambda event, detail: pages.append((event, detail)), **kw)
        except BaseException as exc:  # noqa: BLE001 - examined by the caller
            raised = exc
        finally:
            for p in patches:
                p.stop()
        return seen, pages, s, raised


class SweepTests(Case):
    """Items 10, 13, 15, 17 and 26: each look of a good start fails once, in turn."""

    def sweep(self, make, fresh: bool) -> int:
        make()
        seen, _, s, raised = self.run_start(None, store=self.fake_store())
        self.assertIsNone(raised)
        s.close()
        self.assertGreater(len(seen), 10)
        under_one_page = 0
        for i, (name, path) in enumerate(seen):
            with self.subTest(i=i, look=name, path=path):
                self.clear()
                make()
                before = self.fds()
                _, pages, s, raised = self.run_start(i, store=self.fake_store())
                if raised is not None:
                    self.assertIsInstance(raised, MainFileUnseen)
                else:  # the look after a COMMIT at start: the commit stands, and the start goes on (README 18)
                    self.assertEqual(s.state, "serving")  # `ready` is true again once a later look passed
                    s.close()
                self.assertEqual(len(unseen(pages)), 1, pages)
                self.assertTrue(unseen(pages)[0].endswith("EIO"), pages)
                self.assertEqual("the -wal file" in unseen(pages)[0], path.endswith("-wal"), pages)  # #1034 L9
                self.assertNotIn(self.dir, unseen(pages)[0])  # no path in a page
                self.assertEqual([p for p in pages if p[0] in ("corrupt", "failed_closed")], [])
                self.no_marker()
                self.assertEqual(self.fds(), before)  # item 28: nothing left open
                nxt = self.start(store=self.fake_store())
                if fresh and nxt.reason == "file_under_one_page":  # created, cut off before `_create` committed
                    under_one_page += 1  # (item 11, the runbook)
                else:
                    self.assertEqual(nxt.state, "serving")
                nxt.close()
        return under_one_page

    def test_an_old_file_with_an_open_row(self) -> None:
        self.assertEqual(self.sweep(self.old_file, fresh=False), 0)

    def test_a_fresh_file(self) -> None:
        self.assertLessEqual(self.sweep(lambda: None, fresh=True), 2)  # the create's own `fstat` and one more look


class NamedLookTests(Case):
    """Item 26 by name, so that each rule has a test that names it."""

    def start_ended(self, failing, **kw) -> list:
        """The start under `failing` ends with one page and no marker; the next one, without it, serves."""
        pages: list = []
        with failing, self.assertRaises(MainFileUnseen):
            self.start(pager=lambda event, detail: pages.append((event, detail)), **kw)
        self.assertEqual(len(unseen(pages)), 1)
        self.no_marker()
        self.assertEqual(self.start(**{k: v for k, v in kw.items() if k == "store"}).state, "serving")
        return unseen(pages)

    def fails_at(self, path: str, name: str = "stat"):
        real = getattr(os, name)

        def call(target, *a, **kw):
            if str(target) == path:
                raise OSError(errno.EIO, "injected")
            return real(target, *a, **kw)

        return mock.patch.object(os, name, call)

    def test_step7(self) -> None:
        """Items 10 and 17: the look of step 7 (`_find_main_file`) pages nothing by itself; the guard of `start` does."""
        self.old_file()
        real = SpoolFile._read_step7

        def read(s):
            with self.fails_at(self.db):
                return real(s)

        details = self.start_ended(mock.patch.object(SpoolFile, "_read_step7", read), store=self.fake_store())
        self.assertEqual(details, ["tenant: start: the database file: EIO"])

    def test_the_first_look_at_the_wal(self) -> None:
        self.start().close()
        self.assertEqual(self.start_ended(self.fails_at(self.db + "-wal")), ["tenant: start: the -wal file: EIO"])

    def test_the_late_file_writes_no_failed_marker(self) -> None:
        self.start().close()
        late = self.fails_at(os.path.join(self.dir, "spool-late.db"), "lstat")
        self.assertEqual(self.start_ended(late), ["tenant: start: the late file: EIO"])

    def test_the_main_file_journal_and_markers(self) -> None:
        for suffix, what in (("", "the database file"), ("-journal", "the -journal file"),
                             (".corrupt", "the .corrupt marker"), (".failed", "the .failed marker")):
            with self.subTest(what=what):
                self.clear()
                self.start().close()
                failing = self.fails_at(self.db + suffix, "lstat")
                self.assertEqual(self.start_ended(failing), [f"tenant: start: {what}: EIO"])

    def test_the_folder_of_the_stop_markers(self) -> None:
        self.start().close()
        self.assertEqual(self.start_ended(self.fails_at(self.dir, "listdir")), ["tenant: start: the folder: EIO"])

    def test_a_failing_read_of_the_page_size(self) -> None:
        """#1034 L6: a `pread` of the header that fails ends the start as a failing look; it is never judged small."""
        self.old_file()
        failing = mock.patch.object(os, "pread", side_effect=OSError(errno.EIO, "injected"))
        self.assertEqual(self.start_ended(failing, store=self.fake_store()), ["tenant: start: the database file: EIO"])

    def test_only_the_wal_stat_fails_in_a_write(self) -> None:
        """Item 27: the file serves, the write is refused, one page names the `-wal`."""
        s = self.start()
        with self.fails_at(self.db + "-wal"):
            self.assertRaises(MainFileUnseen, s.write_aggregate, "", TS, TS, {})
        self.assertEqual((s.state, s.ready, unseen(s.pages)), ("serving", False, ["tenant: tx4: the -wal file: EIO"]))
        s.write_aggregate("", TS, TS, {})
        self.assertTrue(s.ready)


class PlantedTests(Case):
    """Item 9 (our M1, L3) and item 11 (our L2): what is planted is `corrupt`, without a marker, and never a disk fault."""

    def refused(self, reason: str, **kw) -> None:
        before, box = self.fds(), {}

        def run() -> None:
            box["s"] = self.start(**kw)

        thread = threading.Thread(target=run, daemon=True)  # a hang fails the test instead of the run
        thread.start()
        thread.join(10)
        self.assertFalse(thread.is_alive(), "the start hangs")
        s = box["s"]
        self.assertEqual((s.state, s.reason), ("corrupt", reason))
        self.assertEqual(unseen(s.pages), [])
        s.close()
        self.no_marker()
        self.assertEqual(self.fds(), before)  # item 28

    def test_a_pipe_never_hangs_the_start(self) -> None:
        for suffix, reason in (("-wal", "wal_not_regular"), ("", "main_file_not_regular"),
                               ("-journal", "journal_not_regular")):
            with self.subTest(at=suffix or "main file"):
                self.clear()
                self.start().close()
                if os.path.exists(self.db + suffix):
                    os.unlink(self.db + suffix)
                os.mkfifo(self.db + suffix)
                self.refused(reason)

    def test_a_socket(self) -> None:
        for suffix, reason in (("-wal", "wal_not_regular"), ("", "main_file_not_regular")):
            with self.subTest(at=suffix or "main file"):
                self.clear()
                self.start().close()
                os.unlink(self.db + suffix)
                with socket.socket(socket.AF_UNIX) as sock:  # opening one fails with ENXIO
                    sock.bind(self.db + suffix)
                self.refused(reason)

    def test_a_symbolic_link_at_the_wal(self) -> None:
        self.start().close()
        os.rename(self.db + "-wal", self.db + "-wal.target")
        os.symlink(self.db + "-wal.target", self.db + "-wal")
        self.refused("wal_symlink")

    def test_journal_without_database(self) -> None:
        """#1034 L1: an orphan `-wal` or `-journal` on a fresh start (SQLite would delete or roll back from it): refused,
        no main file created, the orphan untouched."""
        for suffix in ("-wal", "-journal"):
            with self.subTest(orphan=suffix):
                self.clear()
                Path(self.db + suffix).write_bytes(b"o" * 4096)
                self.refused("journal_without_database")
                self.assertFalse(os.path.exists(self.db))
                self.assertEqual(Path(self.db + suffix).read_bytes(), b"o" * 4096)

    def test_hard_links_at_the_wal_and_shm_pass(self) -> None:
        """#1034 M1, held as it is today, an open choice for Eldon: a hard link planted at the `-wal` or `-shm` of an old
        file passes, and SQLite writes into the linked file. Refusing `st_nlink != 1` would also stop a healthy start
        after a hard-link backup. If he chooses refusal, this test turns into one that expects the new reason word."""
        for suffix in ("-wal", "-shm"):
            with self.subTest(at=suffix):
                self.clear()
                self.start().close()
                victim = os.path.join(self.dir, "victim")
                Path(victim).write_bytes(b"v" * 100)
                if os.path.exists(self.db + suffix):
                    os.unlink(self.db + suffix)
                os.link(victim, self.db + suffix)
                s = self.start()
                s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
                self.assertEqual((s.state, s.reason), ("serving", ""))
                s.close()  # only then is the victim read: opening it here would drop SQLite's locks on the -shm
                self.no_marker()
                self.assertNotEqual(Path(victim).read_bytes(), b"v" * 100)

    def test_the_pins_open_no_terminal(self) -> None:
        """#1034 L9: `O_NOCTTY` at both pins (a device needs root to plant, so only the flag is checked)."""
        self.start().close()
        real, flags = os.open, {}

        def record(path, flag, *a, **kw):
            flags.setdefault(os.path.basename(str(path)), flag)
            return real(path, flag, *a, **kw)

        with mock.patch.object(os, "open", record):
            self.start().close()
        for name in ("spool-tenant.db", "spool-tenant.db-wal"):
            self.assertTrue(flags[name] & os.O_NOCTTY, name)

    def test_a_file_planted_at_the_create(self) -> None:
        """B1: without `O_EXCL` the planted bytes reach SQLite instead."""
        from gateway.spool import spool
        real, planted = spool._present, []

        def present(path, what):
            if path == self.db and not planted:  # the look finds none; then one is planted before the create
                planted.append(1)
                Path(self.db).write_bytes(b"x" * 4096)
                return False
            return real(path, what)

        with mock.patch.object(spool, "_present", present):
            self.refused("main_file_planted")
        self.assertEqual(Path(self.db).read_bytes(), b"x" * 4096)

    def test_any_other_error_of_the_create(self) -> None:
        real = os.open

        def refused(path, flags, *a, **kw):
            if str(path) == self.db and flags & os.O_CREAT:
                raise OSError(errno.ENOSPC, "injected")
            return real(path, flags, *a, **kw)

        pages: list = []
        with mock.patch.object(os, "open", refused), self.assertRaises(MainFileUnseen):
            self.start(pager=lambda event, detail: pages.append((event, detail)))
        self.assertEqual(unseen(pages), ["tenant: start: the database file: ENOSPC"])
        self.assertEqual(self.start().state, "serving")


class WalMissingAtStartTests(Case):
    """Item 13 (Medium, older): an old file whose `-wal` is missing at start pages, and serves."""

    def test_paged_and_served(self) -> None:
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        s.close()
        os.unlink(self.db + "-wal")
        s = self.start()
        self.assertEqual((s.state, [e for e, _ in s.pages].count("wal_missing_at_start")), ("serving", 1))

    def test_not_for_a_file_that_never_held_records(self) -> None:
        """The first start cut off after the create: 0 bytes, no `-wal`. Refused, and not paged as lost records."""
        Path(self.db).touch()
        s = self.start()
        self.assertEqual((s.state, s.reason), ("corrupt", "file_under_one_page"))
        self.assertEqual(s.pages, [("corrupt", "file_under_one_page")])

    def test_not_for_a_fresh_file_nor_after_a_clean_close(self) -> None:
        s = self.start()
        first = [e for e, _ in s.pages]  # #1034 L5: the fresh start's own pages, before `s` is reused
        s.close()
        s = self.start()
        self.assertNotIn("wal_missing_at_start", first)
        self.assertNotIn("wal_missing_at_start", [e for e, _ in s.pages])


class PinGuardsTests(Case):
    def test_another_process_cannot_leave_wal_mode_after_a_start(self) -> None:
        """Item 28: the main file's pin is closed before SQLite's first statement, so the writer's locks stand. Another
        process (not this one: SQLite's own bookkeeping in one process would say locked anyway). An old file, so that
        SQLite opens the existing `-wal` and holds its lock on the main file when the pin is closed."""
        self.start().close()
        s = self.start()
        code = ("import sqlite3, sys\nc = sqlite3.connect(sys.argv[1], timeout=0)\n"
                "print(c.execute('PRAGMA journal_mode=DELETE').fetchall())")
        run = subprocess.run([sys.executable, "-I", "-c", code, self.db], capture_output=True, text=True, timeout=30)
        self.assertIn("database is locked", run.stderr)
        self.assertEqual(s.state, "serving")


class WalLeftTests(Case):
    """Items 18 and 30 (our L4): "the -wal is left as it is" only when one is there with something in it."""

    def test_own_empty_foreign_empty_and_gone(self) -> None:
        s = self.start()
        s._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        self.assertEqual(s._wal_left(), "")  # its own, emptied
        Path(self.db + "-wal.other").touch()
        os.replace(self.db + "-wal.other", self.db + "-wal")
        self.assertEqual(s._wal_left(), "; the -wal is left as it is")  # B7: empty, but not its own
        os.unlink(self.db + "-wal")
        self.assertEqual(s._wal_left(), "")


if __name__ == "__main__":
    unittest.main()
