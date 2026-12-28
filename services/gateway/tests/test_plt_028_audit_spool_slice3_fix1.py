"""PLT-028 slice 3, fix round 1 of #1116: an empty late file is not served (H1); every file and side file is checked
before anything opens it, also in the read of the tenant file and after a `.failed` marker (H2, H3); a read that stops
half way or a `-wal` with an unread tail says so (M1, M2); the Lows; and pins for the breakages that survived.

Real files on disk. A start that could hang runs in a child process with a timeout.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice3 as s3  # noqa: E402

from gateway.spool import StartInterrupted, file_guard, late_start  # noqa: E402

FIELDS, OK = s3.FIELDS, s3.OK
_CHILD = r"""
import json, sys
sys.path.insert(0, sys.argv[2])
import test_plt_028_audit_spool as base
from gateway.spool import SpoolFile
base.roomy_volume().start()
s = SpoolFile.start(sys.argv[1], stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                    clock=lambda: base.TS)
print(json.dumps([s.state, s.reason, s.pages]))
s.close()
"""
_CHILD_LOOK = r"""
import json, os, sys
sys.path.insert(0, sys.argv[2])
import test_plt_028_audit_spool as base
import test_plt_028_audit_spool_slice2b9 as s2b9
from gateway.spool import SpoolFile
base.roomy_volume().start()
base.issue_on_use().start()
s = SpoolFile.start(sys.argv[1], stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                    clock=lambda: base.TS)
s.write_intent("w1", "t1", s2b9.FIELDS)
s.fail_closed("from_plt_032")
os.mkfifo(os.path.join(sys.argv[1], "spool-tenant.db-journal"), 0o600)
s.record_outcome("w1", s2b9.OK)
print(json.dumps([e for e, _ in s.pages]))
s.close()
"""


def _mac(audit_id: str, tenant_id: str, key_id: str, body: bytes, phase: str) -> bytes:
    msg = (base._lp("late") + base._lp(base.INSTANCE) + base._lp(audit_id) + base._lp(phase) + base._lp(tenant_id)
           + base._lp(key_id) + base._lp(body))
    return hmac.new(base._derive(key_id)[1], msg, hashlib.sha256).digest()


class Case(s3.Case):
    def late_rows(self, *audit_ids: str) -> None:
        """A run that failed closed and wrote these outcomes late, one TX10 COMMIT each; its `.failed` marker gone."""
        s = self.start()
        for audit_id in audit_ids:
            s.write_intent(audit_id, "t1", FIELDS)
        s.fail_closed("from_plt_032")
        for audit_id in audit_ids:
            s.record_outcome(audit_id, OK)
        s.close()
        os.unlink(self.db + ".failed")

    def other_log(self) -> tuple[str, bytes]:
        """Another log's file (as `spool-preauth.db`), owner-only, whose bytes must never change."""
        path, data = os.path.join(self.dir, "spool-preauth.db"), os.urandom(8192)
        Path(path).write_bytes(data)
        os.chmod(path, 0o600)
        return path, data

    def in_child(self, script: str = _CHILD):
        """The run in a child process: a start or a look that hangs fails the test after 60 s instead of hanging it."""
        out = subprocess.run([sys.executable, "-c", script, self.dir, str(Path(__file__).resolve().parent)],
                             capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(out.returncode, 0, out.stderr[-3000:])
        return tuple(json.loads(out.stdout.strip().splitlines()[-1])) if script == _CHILD else \
            json.loads(out.stdout.strip().splitlines()[-1])

    def copy_over(self, path: str) -> None:
        """Another inode at the path with the same bytes, owner-only and one name: only its identity differs."""
        shutil.copyfile(path, path + ".copy")
        os.chmod(path + ".copy", 0o600)
        os.replace(path + ".copy", path)

    def flip(self, path: str, offset: int) -> None:
        with open(path, "r+b") as f:
            f.seek(offset)
            byte = f.read(1)
            f.seek(offset)
            f.write(bytes([byte[0] ^ 0xFF]))

    def both_ways(self, tamper, reason: str) -> None:
        """Without and with a `.failed` marker: refused with `reason`, or paged as unchecked, and nothing changed."""
        for marked in (False, True):
            with self.subTest(marked=marked):
                self.fresh()
                self.late_rows("w1")
                if marked:
                    Path(self.db + ".failed").write_text("from_plt_032")
                other = tamper()
                s = self.start()
                if marked:
                    self.assertEqual((s.state, s.reason), ("failed_closed", "failed_marker_present"))
                    self.assertEqual(self.page(s, "late_file_unchecked"), f"tenant: {reason}")
                else:
                    self.assertEqual((s.state, s.reason, s.ready), ("failed_closed", reason, False))
                if other is not None:
                    self.assertEqual(Path(other[0]).read_bytes(), other[1])
                s.close()


class EmptyLateFileTests(Case):
    """H1: a state that cannot be told from lost rows never serves (question 1, recommended answer: refuse)."""

    def test_a_wal_cut_to_0_bytes_after_the_rows_is_never_served(self) -> None:
        def cut():
            os.truncate(self.late_path() + "-wal", 0)
        self.both_ways(cut, "late_file_empty")

    def test_both_files_cut_to_0_or_a_main_file_of_0_bytes_alone(self) -> None:
        def both():
            os.truncate(self.late_path(), 0)
            os.unlink(self.late_path() + "-wal")

        def main_only():
            os.truncate(self.late_path(), 0)
            for side in ("-wal", "-shm"):
                os.unlink(self.late_path() + side)
        for tamper in (both, main_only):
            with self.subTest(tamper.__name__):
                self.both_ways(tamper, "late_file_under_one_page")


class GuardTests(Case):
    """H2, H3: kind, link count, owner and mode of every file and side file, before any open; no open that blocks."""

    def test_a_late_side_file_that_is_another_log_is_refused_and_left_alone(self) -> None:
        def shm_link():
            other = self.other_log()
            os.unlink(self.late_path() + "-shm")
            os.link(other[0], self.late_path() + "-shm")
            return other

        def wal_link():
            os.link(self.late_path() + "-wal", os.path.join(self.dir, "second-name"))
        for tamper in (shm_link, wal_link):
            with self.subTest(tamper.__name__):
                self.both_ways(tamper, "late_side_file_not_ours")

    def test_side_file_mode_journal_and_main_link_count(self) -> None:
        def wal_mode():
            os.chmod(self.late_path() + "-wal", 0o640)

        def journal():
            Path(self.late_path() + "-journal").write_bytes(b"")
            os.chmod(self.late_path() + "-journal", 0o600)

        def main_link():
            os.link(self.late_path(), os.path.join(self.dir, "second-name"))

        def main_symlink():
            os.rename(self.late_path(), self.late_path() + ".real")
            os.symlink(self.late_path() + ".real", self.late_path())
        for tamper, reason in ((wal_mode, "late_side_file_not_ours"), (journal, "late_side_file_not_ours"),
                               (main_link, "late_file_not_ours"), (main_symlink, "late_file_not_regular")):
            with self.subTest(tamper.__name__):
                self.both_ways(tamper, reason)

    def test_a_late_file_of_another_user_is_refused(self) -> None:
        self.late_rows("w1")
        uid = os.geteuid()
        with mock.patch.object(file_guard.os, "geteuid", return_value=uid + 1):
            s = self.start()
        self.assertEqual((s.state, s.reason), ("failed_closed", "late_file_not_ours"))

    def test_a_pipe_at_a_late_side_file_or_the_lock_never_hangs(self) -> None:
        for name, reason in (("-shm", "late_side_file_not_ours"), (".lock", "late_lock_not_regular")):
            with self.subTest(name):
                self.fresh()
                self.late_rows("w1")
                os.unlink(self.late_path() + name)
                os.mkfifo(self.late_path() + name, 0o600)
                self.assertEqual(self.in_child()[:2], ("failed_closed", reason))

    def test_a_link_at_the_late_lock_is_not_followed(self) -> None:
        self.late_rows("w1")
        os.unlink(self.late_path() + ".lock")
        target = os.path.join(self.dir, "elsewhere")
        Path(target).write_bytes(b"")
        os.symlink(target, self.late_path() + ".lock")
        self.assertEqual(self.start().reason, "late_lock_not_regular")

    def test_the_late_files_are_looked_at_again_under_the_lock_and_before_the_first_statement(self) -> None:
        def plant() -> None:
            Path(self.late_path() + "-journal").write_bytes(b"")
            os.chmod(self.late_path() + "-journal", 0o600)

        real_lock, real_connect = late_start._take_late_lock, sqlite3.connect

        def lock_then_plant(path):
            fd = real_lock(path)
            plant()
            return fd

        def connect_then_plant(database, *args, **kw):
            conn = real_connect(database, *args, **kw)
            if "spool-late.db" in database:
                plant()
            return conn
        for name, patch in (("under the lock", mock.patch.object(late_start, "_take_late_lock", lock_then_plant)),
                            ("before the first statement", mock.patch.object(sqlite3, "connect", connect_then_plant))):
            with self.subTest(name):
                self.fresh()
                self.late_rows("w1")
                with patch:
                    s = self.start()
                self.assertEqual((s.state, s.reason), ("failed_closed", "late_side_file_not_ours"))

    def test_nothing_opens_a_file_that_fails_the_checks(self) -> None:
        """H2, H3: the look by `lstat` comes before the pin and before `sqlite3.connect` (which opens the main file)."""
        real_open, real_connect = os.open, sqlite3.connect
        for name in ("spool-late.db", "spool-tenant.db"):
            with self.subTest(name):
                self.fresh()
                self.late_rows("w1")
                path = os.path.join(self.dir, name)
                os.link(path, os.path.join(self.dir, "second-name"))
                opened: list[str] = []

                def record_open(file, *args, **kw):
                    opened.append(os.fspath(file))
                    return real_open(file, *args, **kw)

                def record_connect(database, *args, **kw):
                    opened.append(database)
                    return real_connect(database, *args, **kw)
                with mock.patch.object(late_start.os, "open", record_open), \
                        mock.patch.object(sqlite3, "connect", record_connect):
                    s = self.start()
                self.assertEqual(s.state, "failed_closed")
                self.assertFalse([p for p in opened if p.endswith(name) or name + "?" in p], opened)
                s.close()

    def test_what_a_writer_finished_before_the_lock_is_judged_as_found_under_it(self) -> None:
        """The look under the lock (review point 8): a `-wal` that came between the first look and the lock is no
        `late_wal_missing` marker."""
        self.late_rows("w1")
        aside = os.path.join(self.dir, "wal-aside")
        os.rename(self.late_path() + "-wal", aside)
        real = late_start._take_late_lock

        def lock_after_the_writer(path):
            fd = real(path)
            os.rename(aside, self.late_path() + "-wal")
            return fd
        with mock.patch.object(late_start, "_take_late_lock", lock_after_the_writer):
            s = self.start()
        self.assertEqual((s.state, s.reason), ("failed_closed", "late_file_present"))

    def test_the_tenant_file_is_read_only_after_the_same_checks(self) -> None:
        """H3: else no row is believed (they fail closed anyway), and the page says why the tenant file was not read."""
        def shm_link():
            other = self.other_log()
            os.unlink(self.db + "-shm")
            os.link(other[0], self.db + "-shm")
            return other

        def main_link():
            os.link(self.db, os.path.join(self.dir, "second-name"))

        def no_wal():
            os.rename(self.db + "-wal", os.path.join(self.dir, "wal-moved"))

        def journal_after_connect():
            real = sqlite3.connect

            def connect(database, *args, **kw):
                conn = real(database, *args, **kw)
                if "spool-tenant.db" in database:
                    Path(self.db + "-journal").write_bytes(b"")
                    os.chmod(self.db + "-journal", 0o600)
                return conn
            return mock.patch.object(sqlite3, "connect", connect)
        for tamper, why in ((shm_link, "side file not ours"), (main_link, "file not ours"),
                            (no_wal, "its -wal is not there"), (journal_after_connect, "side file not ours")):
            with self.subTest(why=why, tamper=tamper.__name__):
                self.fresh()
                self.late_rows("w1")
                other = tamper()
                if isinstance(other, mock._patch):
                    with other:
                        s = self.start()
                    other = None
                else:
                    s = self.start()
                self.assertEqual((s.state, s.reason), ("failed_closed", "late_file_present"))
                self.assertIn(f"rows not believed: 1 used_keys_unread; the tenant file was not read ({why}), so no "
                              "row could be believed", self.checked(s))
                if other is not None:
                    self.assertEqual(Path(other[0]).read_bytes(), other[1])
                s.close()

    def test_a_pipe_at_the_tenant_journal_never_hangs_the_start(self) -> None:
        for marked in (False, True):
            with self.subTest(marked=marked):
                self.fresh()
                self.late_rows("w1")
                if marked:
                    Path(self.db + ".failed").write_text("from_plt_032")
                os.mkfifo(self.db + "-journal", 0o600)
                state, reason, pages = self.in_child()
                self.assertEqual((state, reason), ("failed_closed",
                                                   "failed_marker_present" if marked else "late_file_present"))
                checked = [detail for name, detail in pages if name == "late_file_checked"]
                self.assertIn("the tenant file was not read (side file not ours)", checked[0])


    def test_a_file_swapped_in_after_the_look_is_never_read(self) -> None:
        """The identity half of the look before the first statement (it replaced `_same_inode` and the tenant inode
        compare): a copy with the same bytes, owner-only, one name, put in after `connect`."""
        for name in ("spool-late.db", "spool-tenant.db"):
            with self.subTest(name):
                self.fresh()
                self.late_rows("w1")
                real, path = sqlite3.connect, os.path.join(self.dir, name)

                def connect(database, *args, **kw):
                    conn = real(database, *args, **kw)
                    if name + "?" in database:
                        self.copy_over(path)
                    return conn
                with mock.patch.object(sqlite3, "connect", connect):
                    if name == "spool-late.db":
                        with self.assertRaises(StartInterrupted):
                            self.start()
                        self.assertFalse(os.path.exists(self.db + ".failed"))
                        continue
                    s = self.start()
                self.assertIn("the tenant file was not read (file replaced)", self.checked(s))

    def test_a_pipe_swapped_in_after_the_look_never_hangs_the_pin(self) -> None:
        self.late_rows("w1")
        real, swapped = late_start.why_not_ours, []

        def check_then_swap(main, sides):
            why = real(main, sides)
            if not swapped:
                swapped.append(True)
                os.rename(self.late_path(), self.late_path() + ".aside")
                os.mkfifo(self.late_path(), 0o600)
            return why

        def hung(*_):
            raise TimeoutError("the pin hung on a pipe")
        old = signal.signal(signal.SIGALRM, hung)
        signal.alarm(20)
        try:
            with mock.patch.object(late_start, "why_not_ours", check_then_swap), self.assertRaises(StartInterrupted):
                self.start()
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)
        self.assertFalse(os.path.exists(self.db + ".failed"))

    def test_the_walk_reads_the_wal_that_sqlite_read(self) -> None:
        self.late_rows("w1")
        real = os.open

        def swap_wal(path, *args, **kw):
            if os.fspath(path).endswith("spool-late.db-wal"):
                self.copy_over(os.fspath(path))
            return real(path, *args, **kw)
        with mock.patch.object(late_start.os, "open", swap_wal), self.assertRaises(StartInterrupted):
            self.start()

    def test_the_look_before_a_late_write_checks_the_tenant_files_first(self) -> None:
        """`late.py` `_main_file_outcomes`, with the writer lock held: a pipe at the `-journal` hung it, and a `-shm`
        with a second name was rewritten. Now neither is opened; the outcome is written late."""
        self.assertIn("late_outcomes_unchecked", self.in_child(_CHILD_LOOK))
        self.fresh()
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.fail_closed("from_plt_032")
        other = self.other_log()
        os.unlink(self.db + "-shm")
        os.link(other[0], self.db + "-shm")
        s.record_outcome("w1", OK)
        self.assertEqual(Path(other[0]).read_bytes(), other[1])
        self.assertIn("late_outcomes_unchecked", self.events(s))
        self.assertEqual([r["audit_id"] for r in self.late()], ["w1"])

    def test_the_look_before_a_late_write_looks_again_before_its_first_statement(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.fail_closed("from_plt_032")
        other, real = self.other_log(), sqlite3.connect

        def link_after_connect(database, *args, **kw):
            conn = real(database, *args, **kw)
            if "spool-tenant.db?" in database:
                os.unlink(self.db + "-shm")
                os.link(other[0], self.db + "-shm")
            return conn
        with mock.patch.object(sqlite3, "connect", link_after_connect):
            s.record_outcome("w1", OK)
        self.assertEqual(Path(other[0]).read_bytes(), other[1])
        self.assertIn("late_outcomes_unchecked", self.events(s))

    def test_the_look_before_a_late_write_opens_no_file_that_fails_the_checks(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.fail_closed("from_plt_032")
        os.link(self.db, os.path.join(self.dir, "second-name"))
        real, opened = sqlite3.connect, []

        def record(database, *args, **kw):
            opened.append(database)
            return real(database, *args, **kw)
        with mock.patch.object(sqlite3, "connect", record):
            s.record_outcome("w1", OK)
        self.assertFalse([d for d in opened if "spool-tenant.db?" in d], opened)
        self.assertIn("late_outcomes_unchecked", self.events(s))


if __name__ == "__main__":
    unittest.main()
