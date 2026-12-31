"""PLT-028 slice 3, fix round 1 of #1116: a read that stops half way or a `-wal` with an unread tail says so (M1, M2),
the walk of the `-wal`, the Lows (L1, L5), and pins for the breakages of round 1 that survived. Fix round 2: the walk
of the tenant `-wal` (N1), the tenant file under one page (N4), and pins for the five survivors of the fix-check.

Real files on disk.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b9 as s2b9  # noqa: E402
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


class TenantWalTests(Case):
    """N1 (fix round 2): the tenant `-wal` is walked; a twin in a commit SQLite cannot read is said to be maybe missing,
    and an older log's frames behind the last commit (the usual state of a file that checkpoints) are no alarm."""

    def twin(self, *, restart: bool = False) -> str:
        """w1's outcome in the tenant file (a COMMIT that took and raised) and in the late file; returns the tenant
        `-wal`. `restart`: the log started again after a checkpoint first, so older frames stand behind the twin."""
        s = self.start()
        if restart:
            for n in range(6):
                s.write_intent(f"r{n}", "t1", s2b9.FIELDS)
                s.record_outcome(f"r{n}", s2b9.OK)
            self.assertEqual(s._conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()[0], 0)
            s._resee()  # README 20 (a): a checkpoint outside the spool's calls is recorded as its own are
        s.write_intent("w1", "t1", s2b9.FIELDS)
        s._conn = s2b9._TookThenRaises(s._conn, "", s2b9.IOERR)
        self.assertIsNone(s.record_outcome("w1", s2b9.OK))
        s.close()
        return self.db + "-wal"

    def raw_tail(self, path: str) -> int | None:
        fd = os.open(path, os.O_RDONLY)
        try:
            return file_guard.wal_walk(fd)[0]
        finally:
            os.close(fd)

    def test_a_twin_in_a_damaged_last_tenant_commit_may_be_missing(self) -> None:
        """A byte flipped in the last commit, or its last frame cut; the flip also in a log that started again, whose
        older frames stand behind that commit."""
        for restart, how in ((False, "flip"), (False, "cut"), (True, "flip")):
            with self.subTest(restart=restart, how=how):
                self.fresh()
                wal = self.twin(restart=restart)
                end = os.path.getsize(wal) - self.raw_tail(wal)  # the end of the last commit
                self.assertEqual(end < os.path.getsize(wal), restart)
                if how == "flip":
                    self.flip(wal, end - 100)
                else:
                    os.truncate(wal, end - 50)
                s = self.start()
                check = s.late_check
                self.assertEqual((check.same, check.differs, check.unverified), ([], [], []))
                self.assertGreater(check.tenant_wal_unread, 0)
                self.assertIn(f"the tenant -wal holds {check.tenant_wal_unread} bytes after its last readable "
                              "commit: twins and used keys there may be missing", self.checked(s))

    def test_a_healthy_or_restarted_tenant_log_gives_no_caveat(self) -> None:
        for restart in (False, True):
            with self.subTest(restart=restart):
                self.fresh()
                wal = self.twin(restart=restart)
                if restart:  # else the test proves nothing: older frames stand behind the last commit
                    self.assertGreater(self.raw_tail(wal), 0)
                s = self.start()
                self.assertEqual((s.late_check.same, s.late_check.tenant_wal_unread), (["w1"], 0))
                self.assertNotIn("tenant -wal", self.checked(s))

    def test_only_a_tail_with_the_salts_of_an_older_log_counts_as_read(self) -> None:
        """The rule of `older_frames_read`: second salt not the log's, first salt 1 to `sequence` below it, the last frame
        long enough to hold its salts; anything else is unread."""
        path = os.path.join(self.dir, "walk.db")
        conn = sqlite3.connect(path, isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute("CREATE TABLE t (x)")
        for n in range(12):
            conn.execute("INSERT INTO t VALUES (?)", (os.urandom(3000),))
        conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
        conn.execute("INSERT INTO t VALUES (1)")  # the log starts again; older frames stay behind this commit
        conn.close()
        wal, data = path + "-wal", Path(path + "-wal").read_bytes()
        _, _, page, seq, salt1, salt2, _, _ = struct.unpack(">8I", data[:32])

        def walk(tail: bytes | None = None, salts: tuple[int, int] | None = None, cut: int = 0) -> int | None:
            raw = bytearray(data[:len(data) - cut])
            end = len(data) - self.raw_tail(wal)
            if salts is not None:
                raw[end + 8:end + 16] = struct.pack(">2I", *salts)
            Path(wal).write_bytes(bytes(raw) + (tail or b""))
            fd = os.open(wal, os.O_RDONLY)
            try:
                return file_guard.wal_walk(fd, older_frames_read=True)[0]
            finally:
                os.close(fd)
                Path(wal).write_bytes(data)
        self.assertGreater(self.raw_tail(wal), 0)
        self.assertEqual(walk(), 0)
        self.assertEqual(walk(cut=page // 2), 0)  # an older log cut inside a frame (`journal_size_limit`)
        for salts in (((salt1 - 1) % 2**32, salt2), (salt1, salt2 ^ 1), ((salt1 - seq - 1) % 2**32, salt2 ^ 1),
                      ((salt1 + 1) % 2**32, salt2 ^ 1)):
            with self.subTest(salts=salts):
                self.assertGreater(walk(salts=salts), 0)
        self.assertGreater(walk(tail=bytes(15)), 0)  # a last frame too short to hold its salts

    def test_a_tenant_wal_too_large_to_walk_or_with_no_commit_is_said(self) -> None:
        self.twin()
        with mock.patch.object(file_guard, "WAL_WALK_MAX_BYTES", 1):
            s = self.start()
        self.assertIsNone(s.late_check.tenant_wal_unread)
        self.assertIn("the tenant -wal is too large to walk: twins and used keys after its last readable commit may be "
                      "missing", self.checked(s))
        for keep in (0, 32):  # checkpointed into the main file, then the log emptied, or left with its header alone
            with self.subTest(keep=keep):
                self.fresh()
                wal = self.twin()
                head = Path(wal).read_bytes()[:keep]
                conn = sqlite3.connect(self.db, isolation_level=None)
                conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
                self.assertEqual(conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone(), (0, 0, 0))
                conn.close()
                Path(wal).write_bytes(head)
                s = self.start()
                self.assertEqual((s.late_check.same, s.late_check.tenant_wal_unread, s.late_check.tenant_wal_commit),
                                 (["w1"], 0, False))
                self.assertIn("the tenant -wal holds no commit, so twins were looked for in its main file only",
                              self.checked(s))

    def test_a_tenant_file_under_one_page_keeps_its_wal(self) -> None:
        """N4: SQLite empties the `-wal` of a file under one page, also read-only (reads.py); with and without
        `.failed`."""
        for marked in (True, False):
            with self.subTest(marked=marked):
                self.fresh()
                wal = self.twin()
                if not marked:
                    os.unlink(self.db + ".failed")
                os.truncate(self.db, 0)
                before = Path(wal).read_bytes()
                s = self.start()
                self.assertIn("the tenant file was not read (it is under one page)", self.checked(s))
                self.assertEqual(Path(wal).read_bytes(), before)


class FixCheckPinTests(Case):
    """The five breakages that survived the fix-check of round 1: each one red here."""

    def wal_file(self) -> str:
        path = os.path.join(self.dir, "walk.db")
        conn = sqlite3.connect(path, isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE t (x)")
        conn.execute("INSERT INTO t VALUES (1)")
        conn.close()
        return path + "-wal"

    def walk(self, path: str) -> tuple[int | None, bool]:
        fd = os.open(path, os.O_RDONLY)
        try:
            return file_guard.wal_walk(fd)
        finally:
            os.close(fd)

    def test_changed_compares_the_shm_too(self) -> None:
        path = os.path.join(self.dir, "x.db")
        for name in ("", "-wal", "-shm"):
            Path(path + name).write_bytes(b"x" * 4096)
            os.chmod(path + name, 0o600)
        main, sides = file_guard.look_all(path, "x")
        self.assertIsNone(file_guard.changed(path, "x", main, sides))
        self.copy_over(path + "-shm")
        self.assertEqual(file_guard.changed(path, "x", main, sides), "file_replaced")

    def test_a_frame_of_page_0_with_a_good_checksum_is_not_read(self) -> None:
        wal = self.wal_file()
        data = Path(wal).read_bytes()
        _, _, page, _, salt1, salt2, _, _ = struct.unpack(">8I", data[:32])
        order = ">" if struct.unpack(">I", data[:4])[0] & 1 else "<"
        total = struct.unpack(">2I", data[-page - 8:-page])  # the stored checksum of the last frame
        body = bytes(page)
        total = file_guard._checksum(body, *file_guard._checksum(struct.pack(">2I", 0, 1), *total, order), order)
        Path(wal).write_bytes(data + struct.pack(">6I", 0, 1, salt1, salt2, *total) + body)
        self.assertEqual(self.walk(wal), (24 + page, True))

    def test_a_wal_of_another_version_with_a_good_header_checksum_is_unread(self) -> None:
        wal = self.wal_file()
        data = bytearray(Path(wal).read_bytes())
        order = ">" if struct.unpack(">I", data[:4])[0] & 1 else "<"
        data[4:8] = struct.pack(">I", 3007001)
        data[24:32] = struct.pack(">2I", *file_guard._checksum(bytes(data[:24]), 0, 0, order))
        Path(wal).write_bytes(bytes(data))
        self.assertEqual(self.walk(wal), (len(data), False))

    def test_the_look_before_a_late_write_looks_at_the_main_file_again_after_connect(self) -> None:
        """late.py's second `_main_file_now` (a file cut under one page in place keeps its identity)."""
        s = self.start()
        s.write_intent("w1", "t1", s2b9.FIELDS)
        s.fail_closed("from_plt_032")
        with s._writer_lock:
            self.assertEqual(s._main_file_outcomes(["w1"]), {})
            with mock.patch.object(type(s), "_main_file_now", side_effect=[None, "file_under_one_page"]):
                self.assertIsNone(s._main_file_outcomes(["w1"]))
        s.close()

    def test_exactly_the_bound_of_rows_is_not_over_it(self) -> None:
        self.late_rows("w1", "w2")
        with mock.patch.object(late_start, "LATE_ROWS_CAP", 2):
            s = self.start()
        self.assertEqual((s.late_check.rows, s.late_check.bad, len(s.late_check.good)), (2, {}, 2))


if __name__ == "__main__":
    unittest.main()
