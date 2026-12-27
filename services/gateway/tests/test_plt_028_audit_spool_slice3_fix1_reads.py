"""PLT-028 slice 3, fix round 1 of #1116: a read that stops half way or a `-wal` with an unread tail says so (M1, M2),
the walk of the `-wal`, the Lows (L1, L5), and pins for the breakages of round 1 that survived.

Real files on disk.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_plt_028_audit_spool_slice3_fix1 import Case, _mac  # noqa: E402

from gateway.spool import file_guard, late_start  # noqa: E402


class HalfReadTests(Case):
    """M1, M2: what was read, and that the rest is not known."""

    def test_a_read_of_the_tenant_file_that_fails_half_way_counts_every_row(self) -> None:
        self.late_rows("w1", "w2", "w3")
        real, calls = late_start._pair, []

        def fails_second(conn, ring, row, check):
            calls.append(row.audit_id)
            if len(calls) == 2:
                raise sqlite3.OperationalError("disk I/O error")
            return real(conn, ring, row, check)
        with mock.patch.object(late_start, "_pair", fails_second):
            s = self.start()
        check = s.late_check
        self.assertEqual((check.unverified, check.not_compared, len(check.good)), (["w2", "w3"], 2, 3))
        self.assertIn("3 rows in the file, 3 verified (0 also in the tenant file with the same result, 0 with another "
                      "result, "
                      "2 with a twin not ruled out", self.checked(s))
        self.assertIn("the read of the tenant file failed half way: 2 verified rows were not compared", self.checked(s))

    def test_a_damaged_last_commit_says_rows_may_be_missing(self) -> None:
        self.late_rows("w1", "w2")
        size = os.path.getsize(self.late_path() + "-wal")
        with open(self.late_path() + "-wal", "r+b") as f:  # a byte in the page of the second COMMIT's last frame
            f.seek(size - 100)
            byte = f.read(1)
            f.seek(size - 100)
            f.write(bytes([byte[0] ^ 0xFF]))
        s = self.start()
        self.assertEqual(([r.audit_id for r in s.late_check.good], s.reason), (["w1"], "late_file_present"))
        self.assertGreater(s.late_check.wal_unread, 0)
        self.assertIn(f"the -wal holds {s.late_check.wal_unread} bytes after its last readable commit: rows there may "
                      "be missing", self.checked(s))

    def test_a_wal_with_no_readable_commit_beside_rows_says_rows_may_be_missing(self) -> None:
        """M2: rows checkpointed into the main file, then the `-wal` cut to 0 bytes, or to its header alone."""
        for keep in (0, 32):
            with self.subTest(keep=keep):
                self.fresh()
                self.late_rows("w1")
                head = Path(self.late_path() + "-wal").read_bytes()[:keep]
                conn = self.late_conn()
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                conn.close()
                Path(self.late_path() + "-wal").write_bytes(head)
                s = self.start()
                self.assertEqual(([r.audit_id for r in s.late_check.good], s.late_check.wal_commit), (["w1"], False))
                self.assertIn("the -wal holds no readable commit: rows written after the last checkpoint may be "
                              "missing",
                              self.checked(s))
                s.close()

    def test_a_salt_changed_in_the_last_commit_is_its_unread_tail(self) -> None:
        """The frame checksum does not cover the salts: SQLite drops that commit, and so must the walk."""
        self.late_rows("w1", "w2")
        wal = self.late_path() + "-wal"
        frame = 24 + int.from_bytes(Path(wal).read_bytes()[8:12], "big")
        self.flip(wal, os.path.getsize(wal) - frame + 8)
        s = self.start()
        self.assertEqual([r.audit_id for r in s.late_check.good], ["w1"])
        self.assertGreaterEqual(s.late_check.wal_unread, frame)

    def test_a_wal_whose_header_checksum_does_not_hold_is_unread_as_a_whole(self) -> None:
        """SQLite then reads no frame of it; the walk must not say the log ends at a readable commit."""
        self.late_rows("w1")
        with open(self.late_path() + "-wal", "r+b") as f:  # byte 28: the stored checksum of the header
            f.seek(28)
            byte = f.read(1)
            f.seek(28)
            f.write(bytes([byte[0] ^ 0xFF]))
        s = self.start()
        self.assertEqual((s.state, s.reason), ("failed_closed", "late_wal_unread"))

    def test_a_healthy_wal_of_two_commits_has_no_tail_and_a_large_one_is_not_walked(self) -> None:
        self.late_rows("w1", "w2")
        s = self.start()
        self.assertEqual(([r.audit_id for r in s.late_check.good], s.late_check.wal_unread), (["w1", "w2"], 0))
        s.close()
        os.unlink(self.db + ".failed")
        with mock.patch.object(file_guard, "WAL_WALK_MAX_BYTES", 1):
            s = self.start()
        self.assertIsNone(s.late_check.wal_unread)
        self.assertIn("the -wal is too large to walk: rows after its last readable commit may be missing",
                      self.checked(s))


    def test_the_walk_counts_the_frames_after_the_last_commit(self) -> None:
        """The walk of the `-wal` (M2): a transaction cut before its commit frame is its unread tail, never 0."""
        path = os.path.join(self.dir, "walk.db")
        conn = sqlite3.connect(path, isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute("CREATE TABLE t (x)")
        before = os.path.getsize(path + "-wal")
        conn.execute("BEGIN")
        for _ in range(4):
            conn.execute("INSERT INTO t VALUES (?)", (os.urandom(3000),))
        conn.execute("COMMIT")
        conn.close()

        def walk() -> int | None:
            fd = os.open(path + "-wal", os.O_RDONLY)
            try:
                return file_guard.wal_walk(fd)[0]
            finally:
                os.close(fd)
        size, frame = os.path.getsize(path + "-wal"), 24 + 4096
        self.assertEqual(walk(), 0)
        os.truncate(path + "-wal", size - frame)  # the last frame, which carries the commit, is gone
        self.assertEqual(walk(), size - frame - before)
        self.assertGreater(size - frame - before, 0)

    def test_keys_of_the_tenant_file_that_cannot_be_read_are_said(self) -> None:
        """L5: every row is then `used_keys_unread` (fail closed, counted); the page says why."""
        self.late_rows("w1")
        with mock.patch.object(late_start, "_used_keys", return_value=None):
            s = self.start()
        self.assertIn("rows not believed: 1 used_keys_unread; the tenant file was not read (its used_keys could not be "
                      "read)", self.checked(s))


class LowsAndPinsTests(Case):
    """L1, and the breakages of round 1 that survived: each one red here."""

    def test_rows_past_the_bound_are_counted_and_not_read(self) -> None:
        self.late_rows("w1", "w2", "w3")
        with mock.patch.object(late_start, "LATE_ROWS_CAP", 1):
            s = self.start()
        self.assertEqual((s.late_check.rows, s.late_check.bad, len(s.late_check.good)),
                         (3, {"over_the_7_4_bound": 2}, 1))

    def test_the_class_and_stream_in_the_body_are_bound(self) -> None:
        for name, changes in (("audit_class", {"audit_class": "preauth_denial"}), ("stream", {"stream": "preauth"})):
            with self.subTest(name):
                self.fresh()
                self.late_rows("w1")
                self.rewrite("w1", **changes)
                self.assertIn("rows not believed: 1 binding;", self.checked(self.start()))

    def test_a_row_of_another_phase_is_not_believed_even_with_its_own_mac(self) -> None:
        self.late_rows("w1")
        conn = self.late_conn()
        try:
            (body,) = conn.execute("SELECT body FROM late WHERE audit_id = 'w1'").fetchone()
            record = dict(json.loads(body), phase="intent")
            new = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
            conn.execute("UPDATE late SET phase = 'intent', body = ?, row_mac = ? WHERE audit_id = 'w1'",
                         (new, _mac("w1", "t1", "k1", new, "intent")))
        finally:
            conn.close()
        self.assertIn("rows not believed: 1 columns;", self.checked(self.start()))


if __name__ == "__main__":
    unittest.main()
