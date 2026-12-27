"""PLT-028 slice 3: the late file at start (gateway-audit-spool.md 4.4 step 2, 7.4, sections 1 and 2), the chain of a
record found in a stopped file (2b-9 question 2, answer (a), asked), and the two open Lows of #1114 (L1, L2).

Real files on disk. Clocks are patched; nothing sleeps.
"""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b9 as s2b9  # noqa: E402
import test_plt_028_audit_spool_slice2b9_fix2 as fix2  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn  # noqa: E402

from gateway.spool import StartInterrupted  # noqa: E402
from gateway.spool import buffer, late, late_start  # noqa: E402

FIELDS, OK, BUSY, IOERR, FULL = s2b9.FIELDS, s2b9.OK, s2b9.BUSY, s2b9.IOERR, s2b9.FULL


def _mac(audit_id: str, tenant_id: str, key_id: str, body: bytes) -> bytes:
    msg = (base._lp("late") + base._lp(base.INSTANCE) + base._lp(audit_id) + base._lp("outcome")
           + base._lp(tenant_id) + base._lp(key_id) + base._lp(body))
    return hmac.new(base._derive(key_id)[1], msg, hashlib.sha256).digest()


class Case(fix2.Case):
    def snapshot(self) -> dict[str, bytes]:
        found = {}
        for name in ("spool-tenant.db", "spool-tenant.db-wal", "spool-late.db", "spool-late.db-wal"):
            path = os.path.join(self.dir, name)
            if os.path.exists(path):
                found[name] = Path(path).read_bytes()
        return found

    def late_conn(self) -> sqlite3.Connection:
        """A fixture writer that never checkpoints: the late rows stay in the `-wal`, as TX10 leaves them."""
        conn = sqlite3.connect(self.late_path(), isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        return conn

    def failed_run(self, unmark: bool = True) -> None:
        """A run that failed closed mid-request and wrote w1 late; `unmark`: its `.failed` marker is not there."""
        s = self.start()
        self.failed_mid_request(s)
        s.close()
        if unmark:
            os.unlink(self.db + ".failed")

    def rewrite(self, audit_id: str, *, key_id: str = "k1", column_tenant: str | None = None, **changes) -> None:
        """A late row rewritten with a correct MAC under `key_id` (the attacker holds a key, or the rows differ)."""
        conn = self.late_conn()
        try:
            (body,) = conn.execute("SELECT body FROM late WHERE audit_id = ?", (audit_id,)).fetchone()
            record = json.loads(body)
            record.update(changes, key_id=key_id)
            new = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
            tenant = column_tenant or record["tenant_id"]
            conn.execute("UPDATE late SET body = ?, key_id = ?, tenant_id = ?, row_mac = ? WHERE audit_id = ?",
                         (new, key_id, tenant, _mac(audit_id, tenant, key_id, new), audit_id))
        finally:
            conn.close()

    def checked(self, s) -> str:
        return self.page(s, "late_file_checked")


class StartCheckTests(Case):
    """Point 2: under its own lock, before anything reads it; schema, owner and every MAC; refusals with reasons."""

    def test_rows_only_in_the_wal_are_found_and_no_file_changes(self) -> None:
        self.failed_run()
        self.assertGreater(os.path.getsize(self.late_path() + "-wal"), 0)  # TX10 never checkpoints
        before = self.snapshot()
        s = self.start()
        self.assertEqual((s.state, s.reason, s.ready), ("failed_closed", "late_file_present", False))
        self.assertEqual(self.checked(s), "tenant: 1 rows verified (0 also in the tenant file with the same result, 0 "
                         "with another result, 0 with a twin whose chain does not verify); rows not believed: none; the "
                         "file is kept for the 7.4 drain")
        self.assertEqual([r.audit_id for r in s.late_check.good], ["w1"])
        s.close()
        self.assertEqual(self.snapshot(), before)

    def test_with_the_failed_marker_the_late_file_is_reported_only(self) -> None:
        self.failed_run(unmark=False)
        s = self.start()
        self.assertEqual((s.state, s.reason), ("failed_closed", "failed_marker_present"))
        self.assertIn("1 rows verified", self.checked(s))

    def test_a_row_that_does_not_hold_is_counted_by_why_and_never_used(self) -> None:
        cases = {
            "row_mac": lambda: self.late_conn().execute("UPDATE late SET row_mac = zeroblob(32)"),
            "key_not_in_used_keys": lambda: self.rewrite("w1", key_id="k9"),  # k9 loads, but is no key of this file
            "binding": lambda: self.rewrite("w1", column_tenant="t2"),  # MAC good, column differs from the body
            "seq_not_null": lambda: self.rewrite("w1", seq=7),
            "instance": lambda: self.rewrite("w1", instance_id="gw-other"),
        }
        for name, tamper in cases.items():
            with self.subTest(name):
                self.fresh()
                self.failed_run()
                tamper()
                s = self.start()
                self.assertEqual((s.state, s.reason), ("failed_closed", "late_file_present"))
                why = {"row_mac": "row_mac", "key_not_in_used_keys": "key_not_in_used_keys"}.get(name, "binding")
                self.assertIn(f"0 rows verified", self.checked(s))
                self.assertIn(f"rows not believed: 1 {why};", self.checked(s))
                self.assertEqual(s.late_check.good, [])
                self.assertNotIn("w1", self.checked(s))  # never echoes a row that does not hold

    def test_a_late_lock_held_elsewhere_stops_the_start_without_a_marker(self) -> None:
        self.failed_run()
        fd = os.open(self.late_path() + ".lock", os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            with self.assertRaises(StartInterrupted):
                self.start()
        finally:
            os.close(fd)
        self.assertFalse(os.path.exists(self.db + ".failed"))
        self.assertEqual(self.start().reason, "late_file_present")  # the next start looks again

    def test_a_passing_read_error_stops_the_start_without_a_marker(self) -> None:
        self.failed_run()
        with mock.patch.object(late_start, "_connect_ro", side_effect=BUSY), self.assertRaises(StartInterrupted):
            self.start()
        self.assertFalse(os.path.exists(self.db + ".failed"))
        self.assertEqual(self.start().reason, "late_file_present")

    def test_what_cannot_be_ours_fails_closed_with_its_own_reason(self) -> None:
        def wrong_mode():
            os.chmod(self.late_path(), 0o640)

        def orphan_wal():
            os.rename(self.late_path(), self.late_path() + ".moved")

        def no_wal():
            os.rename(self.late_path() + "-wal", self.late_path() + ".wal-moved")

        def garbage():
            Path(self.late_path()).write_bytes(b"\x00" * 16 + b"\x10\x00" + b"\xff" * 8174)
            Path(self.late_path() + "-wal").write_bytes(b"\xff" * 4096)  # else SQLite reads page 1 from the log

        for tamper, reason in ((wrong_mode, "late_file_not_ours"), (orphan_wal, "late_side_files_without_file"),
                               (no_wal, "late_wal_missing"), (garbage, "late_file_corrupt")):
            with self.subTest(reason):
                self.fresh()
                self.failed_run()
                tamper()
                before = self.snapshot()
                s = self.start()
                self.assertEqual((s.state, s.reason, s.ready), ("failed_closed", reason, False))
                self.assertTrue(os.path.exists(self.db + ".failed"))
                self.assertEqual(self.snapshot(), before)

    def test_a_damaged_wal_or_an_empty_table_is_never_empty(self) -> None:
        """SQLite skips WAL frames after a bad header or checksum; the rows TX10 wrote must not read as "empty"."""
        def flip():
            with open(self.late_path() + "-wal", "r+b") as f:
                f.seek(10)
                byte = f.read(1)
                f.seek(10)
                f.write(bytes([byte[0] ^ 0xFF]))

        def no_rows():
            self.late_conn().execute("DELETE FROM late")

        def extra_table():
            self.late_conn().execute("CREATE TABLE other (x)")

        for tamper, reason in ((flip, "late_wal_unread"), (no_rows, "late_file_no_rows"),
                               (extra_table, "late_file_schema")):
            with self.subTest(reason):
                self.fresh()
                self.failed_run()
                tamper()
                s = self.start()
                self.assertEqual((s.state, s.reason, s.ready), ("failed_closed", reason, False))
                self.assertIsNone(s._late_pin)  # never adopted

    def test_a_row_whose_key_does_not_load_is_not_believed(self) -> None:
        self.failed_run()
        s = self.start(keys=base.FakeKeys(unloadable=("k1",)))
        self.assertEqual((s.state, s.reason), ("failed_closed", "late_file_present"))
        self.assertIn("rows not believed: 1 key_missing;", self.checked(s))

    def test_no_error_of_the_check_escapes_unnamed(self) -> None:
        self.failed_run(unmark=False)
        refused = late_start.SpoolStartRefused("pragma journal_mode reads back 'delete'")
        with mock.patch.object(late_start, "_connect_ro", side_effect=refused):
            s = self.start()
            self.assertEqual((s.state, s.reason), ("failed_closed", "failed_marker_present"))
            self.assertEqual(self.page(s, "late_file_unchecked"), "tenant: late_file_pragmas")
            s.close()
            os.unlink(self.db + ".failed")
            s = self.start()
            self.assertEqual((s.state, s.reason), ("failed_closed", "late_file_pragmas"))
            s.close()
        os.unlink(self.db + ".failed")
        with mock.patch.object(late_start, "_classify", side_effect=KeyError("x")), \
                self.assertRaises(StartInterrupted):
            self.start()
        self.assertFalse(os.path.exists(self.db + ".failed"))

    def test_an_empty_late_file_is_adopted_and_takes_a_later_late_outcome(self) -> None:
        """4.4 step 2 says "empty" passes (question 1): the run keeps its lock and pin, so TX10 can write there."""
        fd = os.open(self.late_path(), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)  # TX10's create, then a kill
        os.close(fd)
        s = self.start()
        self.assertEqual((s.state, s.ready), ("serving", True))
        self.assertIn("late_file_empty", self.events(s))
        self.failed_mid_request(s)
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["w1"])
        self.assertNotIn("late_file_refused", self.events(s))

    def test_an_adopted_file_still_gets_the_corrupt_marker_before_its_first_row(self) -> None:
        os.close(os.open(self.late_path(), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        s = self.start()
        with mock.patch.object(late.LateWrites, "_tx10", autospec=True,
                               side_effect=lambda self_, batch: order.append(os.path.exists(self.db + ".corrupt"))):
            order: list[bool] = []
            self.failed_mid_request(s, "w1", s2b9.s2b8.CORRUPT)
        self.assertEqual((s.state, order), ("corrupt", [True]))


class SameRecordTests(Case):
    """Point 3: an equal pair is one record; two results for one id are reported (TX2 and TX9, F3 probe J)."""

    def test_a_tx2_that_took_and_raised_is_one_record(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s._conn = s2b9._TookThenRaises(s._conn, "", IOERR)
        self.assertIsNone(s.record_outcome("w1", OK))
        s.close()
        self.assertEqual((self.in_tenant_file("w1"), [r["audit_id"] for r in self.late()]), (["w1", "w1"], ["w1"]))
        again = self.start()
        self.assertEqual((again.late_check.same, again.late_check.differs), (["w1"], []))
        self.assertIn("1 also in the tenant file with the same result", self.checked(again))

    def test_two_results_for_one_id_are_reported(self) -> None:
        s = self.start()
        self.inject(s, {"status": 500, "latency_ms": 3})
        s.retry_outcomes(due_only=False)
        s.close()
        again = self.start()
        self.assertEqual((again.late_check.same, again.late_check.differs), ([], ["w1"]))
        self.assertIn("w1", self.page(again, "late_row_differs_from_tenant_file"))

    def test_a_twin_whose_chain_does_not_verify_is_not_one_record(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.fail_closed("from_plt_032")
        self.plant_outcome(s, s2b9.MainFileLookTests.body(self, s))
        s.record_outcome("w1", OK)
        s.close()
        again = self.start()
        self.assertEqual((again.late_check.same, again.late_check.unverified), ([], ["w1"]))

    def test_a_tx9_batch_in_both_files_with_one_record_that_differs(self) -> None:
        s = self.start()
        self.buffering(s, "b1", "b2", "b3")
        s._conn = s2b9._TookThenRaises(s._conn, "", IOERR)
        with self.assertRaises(Exception):
            s.flush_batch()
        s.close()
        self.assertEqual(self.in_tenant_file("b1", "b2", "b3"), ["b1", "b2", "b3"])
        self.rewrite("b2", status=500)  # MAC-valid, another result than the tenant file's
        again = self.start()
        self.assertEqual((sorted(again.late_check.same), again.late_check.differs), (["b1", "b3"], ["b2"]))


class FoundRecordChainTests(Case):
    """Point 6 (2b-9 question 2, answer (a)): a found record settles a held outcome only if its chain verifies."""

    def test_a_real_twin_settles_and_says_so(self) -> None:
        s = self.start()
        self.inject(s, OK)
        s.retry_outcomes(due_only=False)
        self.assertEqual(self.page(s, "outcome_in_main_file"), "tenant: w1: the same row is in the stopped tenant "
                         "file and its chain verifies against the row before it, so it is not written late")

    def test_the_chain_helper_needs_the_row_before_or_the_anchor(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", OK)
        conn = self.raw()
        rows = conn.execute("SELECT seq, key_id, chain, body FROM records ORDER BY seq").fetchall()
        ring = s._ring
        self.assertEqual([late_start.record_chain_holds(conn, ring, *r) for r in rows], [True, True])
        seq, key_id, chain, body = rows[1]
        self.assertFalse(late_start.record_chain_holds(conn, ring, seq, key_id, bytes(32), body))
        self.assertFalse(late_start.record_chain_holds(conn, ring, seq, "k-gone", chain, body))
        first = rows[0]  # chained from the zero anchor: believed only at seq 1, where the anchor is its predecessor
        self.assertFalse(late_start.record_chain_holds(conn, ring, 5, *first[1:]))


    def test_a_planted_row_with_a_key_that_is_no_text_blocks_no_late_write(self) -> None:
        """The look reads the found row's key: invalid UTF-8 there never stops TX10 (it was `_Fail` on every try)."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        self.buffering(s, "b1")
        s.fail_closed("from_plt_032")
        conn = sqlite3.connect(self.db, isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        conn.execute("INSERT INTO records (seq, phase, audit_id, tenant_id, key_id, audit_class, chain, body) VALUES "
                     "(999, 'outcome', 'w1', 't1', CAST(x'ff' AS TEXT), 'write_through', zeroblob(32), x'7b7d')")
        conn.close()
        s.record_outcome("w1", OK)
        s.close()
        self.assertEqual([r["audit_id"] for r in self.late()], ["w1", "b1"])
        self.assertFalse({"outcomes_lost", "buffered_records_lost"} & set(self.events(s)))


    def test_a_twin_chained_under_a_key_of_no_file_does_not_settle(self) -> None:
        """k9 loads, and the planted row's chain is right under it, but k9 is not in `used_keys`: not believed."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.fail_closed("from_plt_032")
        body = s2b9.MainFileLookTests.body(self, s, seq=2, key_id="k9")
        conn = sqlite3.connect(self.db, isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        (prev,) = conn.execute("SELECT chain FROM records WHERE seq = 1").fetchone()
        conn.execute("INSERT INTO records (seq, phase, audit_id, tenant_id, key_id, audit_class, chain, body) VALUES "
                     "(2, 'outcome', 'w1', 't1', 'k9', 'write_through', ?, ?)", (base._chain("k9", prev, body), body))
        conn.close()
        s.record_outcome("w1", OK)
        self.assertIn("outcome_unverified_in_main_file", self.events(s))
        self.assertEqual([r["audit_id"] for r in self.late()], ["w1"])


class LowsOf1114Tests(Case):
    """Point 5: L1 (a second TX10 try at close) and L2 (the 25 s floor pinned)."""

    def test_l1_close_gives_a_transient_tx10_failure_its_second_try(self) -> None:
        s = self.start()
        self.buffering(s, "b1", "b2")
        with self.failing(s, IOERR):
            with self.assertRaises(Exception):
                s.flush_batch()  # the flush during which close() began stopped the file; the flusher tries no TX10
        real, tries = late.LateWrites._tx10, []

        def flaky(self_, batch):
            tries.append(len(batch))
            if len(tries) == 1:
                raise OSError("transient")
            return real(self_, batch)

        with mock.patch.object(late.LateWrites, "_tx10", flaky):
            s.close()
        self.assertEqual(len(tries), 2)
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["b1", "b2"])
        self.assertNotIn("buffered_records_lost", self.events(s))

    def slow_close(self, s, join_seconds: float) -> tuple[float, list[float]]:
        self.kept(s, *(f"w{i}" for i in range(100)))
        real, started = s._close_open_row, []

        def slow(*args, **kw):
            started.append(self.now[0])
            self.now[0] += 4.9
            return real(*args, **kw)

        begin = self.now[0]
        s._flusher = fix2._Join(lambda: self.now.__setitem__(0, self.now[0] + join_seconds))
        with mock.patch.object(s, "_close_open_row", slow), mock.patch.object(buffer, "_sleep", lambda _: None):
            s.close()
        return begin, started

    def test_l2_a_40_s_join_keeps_25_s_after_it(self) -> None:
        """K2 (floor 5 s) and K3 (floor 20 s): the last attempt starts at +64.5 s."""
        begin, started = self.slow_close(self.start(), 40)
        self.assertEqual(len(started), 6)
        self.assertAlmostEqual(started[-1] - begin, 64.5, places=6)

    def test_l2_a_join_of_0_s_keeps_the_30_s_from_close(self) -> None:
        """K1 (the floor alone, without `max`): 7 attempts, at +0 to +29.4 s; 6 with 25 s."""
        begin, started = self.slow_close(self.start(), 0)
        self.assertEqual(len(started), 7)
        self.assertAlmostEqual(started[-1] - begin, 29.4, places=6)


if __name__ == "__main__":
    unittest.main()
