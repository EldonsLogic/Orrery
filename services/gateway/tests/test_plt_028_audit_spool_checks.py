"""PLT-028 slice 1, review round 1 (RULES 42, PR #789): failure-path, tamper and limit checks for the audit spool.

Each test names the finding it covers (M = Medium, L = Low). Helpers, fake keys and the independent section 1
formulas come from `test_plt_028_audit_spool`. Keys are derived from a fixed public seed; they are not secrets.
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
import test_plt_028_audit_spool as base  # noqa: E402

from gateway.spool import (  # noqa: E402
    BodyTooLarge, LocalSnapshot, RecordRefused, SpoolError, SpoolFailedClosed, SpoolFile, SpoolNotServing,
    SpoolStartRefused, compare_snapshot,
)

FakeKeys, INTENT_FIELDS, INSTANCE, TS, ZERO = base.FakeKeys, base.INTENT_FIELDS, base.INSTANCE, base.TS, base.ZERO


def _sqlite_error(cls, code: int, name: str) -> sqlite3.Error:
    exc = cls("simulated")
    exc.sqlite_errorcode, exc.sqlite_errorname = code, name
    return exc


class _FailingConn:
    """Wraps the writer connection and raises `exc` when a statement starts with `prefix`."""

    def __init__(self, real: sqlite3.Connection, prefix: str, exc: sqlite3.Error) -> None:
        self._real, self._prefix, self._exc = real, prefix, exc

    def __getattr__(self, name):
        return getattr(self._real, name)

    def execute(self, sql, *args):
        if sql.startswith(self._prefix):
            raise self._exc
        return self._real.execute(sql, *args)


class Case(base.SpoolTestCase):
    _rotate = base.CoverageTests._rotate
    _body = base.RecoveryTests._body

    def open_row(self) -> dict:
        (row,) = self.rows("SELECT * FROM open_intents")
        return row

    def replace_open_row(self, **changes) -> None:
        """Rewrite the single open row with `changes` in its columns and its intent body, MAC recomputed."""
        row = self.open_row()
        body = json.loads(row["intent_body"])
        body.update(changes)
        row.update({k: v for k, v in changes.items() if k in row})
        row["intent_body"] = base._canon(body)
        row["row_mac"] = base._row_mac(row)
        conn = self.raw()
        conn.execute("DELETE FROM open_intents")
        conn.execute("INSERT INTO open_intents (audit_id, seq, tenant_id, key_id, chain, intent_body, reserved_units, "
                      "row_mac) VALUES (:audit_id, :seq, :tenant_id, :key_id, :chain, :intent_body, :reserved_units, "
                      ":row_mac)", row)

    def raw_no_checkpoint(self) -> sqlite3.Connection:
        """A raw connection that, like the spool's, leaves the WAL in place when it closes."""
        conn = sqlite3.connect(self.db, isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        return conn


class StateTransitionTests(Case):
    """M1, M2, L3: every stop closes the connection, writes the marker where due, then pages; errors never leak."""

    def test_pager_error_on_commit_io_error_still_closes_and_writes_marker(self) -> None:
        def pager(event, detail):
            if event == "failed_closed":
                raise RuntimeError("pager down")

        s = self.start(pager=pager)
        real = s._conn
        s._conn = _FailingConn(real, "COMMIT", _sqlite_error(sqlite3.OperationalError, 1034, "SQLITE_IOERR_FSYNC"))
        with self.assertRaises(SpoolFailedClosed):
            s.write_intent("a1", "t1", INTENT_FIELDS)
        self.assertIsNone(s._conn)
        self.assert_failed_closed(s, "tx1_commit_io_error")
        self.assertIn(("failed_closed", "tx1_commit_io_error"), s.pages)
        self.assertEqual(self.restart(s).state, "failed_closed")

    def test_marker_write_failure_pages_unwritten_and_raises_failed_closed(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        self.raw().execute("UPDATE open_intents SET row_mac = zeroblob(32)")
        with mock.patch("gateway.spool.spool.os.fsync", side_effect=OSError(5, "EIO")):
            with self.assertRaises(SpoolFailedClosed):
                s.write_outcome("a1", {"status": 200})
        self.assertEqual(s.state, "failed_closed")
        self.assertIsNone(s._conn)
        self.assertIn("failed_marker_unwritten", [p[0] for p in s.pages])
        self.assertEqual(s.pages[-1], ("failed_closed", "open_row_mac:a1"))

    def test_corrupt_error_while_serving_stops_the_file(self) -> None:
        """Spec 7.3: SQLITE_CORRUPT or SQLITE_NOTADB at any statement makes the file corrupt, not retryable."""
        for prefix, code, name in (("INSERT INTO records", 11, "SQLITE_CORRUPT"),
                                   ("COMMIT", 11, "SQLITE_CORRUPT"),
                                   ("COMMIT", 26, "SQLITE_NOTADB"),
                                   ("INSERT INTO records", 779, "SQLITE_CORRUPT_INDEX")):
            with self.subTest(prefix=prefix, name=name):
                for old in self.spools:
                    old.close()
                for f in os.listdir(self.dir):
                    os.remove(os.path.join(self.dir, f))
                s = self.start()
                real = s._conn
                s._conn = _FailingConn(real, prefix, _sqlite_error(sqlite3.DatabaseError, code, name))
                with self.assertRaises(SpoolNotServing):
                    s.write_intent("a1", "t1", INTENT_FIELDS)
                self.assertEqual(s.state, "corrupt", s.reason)
                self.assertIsNone(s._conn)
                self.assertEqual(s.pages[-1][0], "corrupt")
                self.assertFalse(os.path.exists(self.db + ".failed"))
                with self.assertRaises(SpoolNotServing):
                    s.write_intent("a2", "t1", INTENT_FIELDS)
                real.close()

    def test_io_error_matched_by_primary_code_not_name(self) -> None:
        """L3: an extended I/O code Python cannot name is still an I/O error on COMMIT (F7)."""
        s = self.start()
        real = s._conn
        s._conn = _FailingConn(real, "COMMIT", _sqlite_error(sqlite3.OperationalError, 10 | (99 << 8), "unknown"))
        with self.assertRaises(SpoolFailedClosed):
            s.write_intent("a1", "t1", INTENT_FIELDS)
        self.assert_failed_closed(s, "tx1_commit_io_error")
        real.close()

    def test_tx6_failure_fails_closed(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()

        def hook(point):
            if point == "tx6.before_commit":
                raise sqlite3.OperationalError("simulated")

        self.assert_failed_closed(self.start(environment="test", test_hook=hook), "tx6_failed:a1")


class TamperTests(Case):
    """M3 and the M6 checks no test proved: each tamper fails closed with its own reason."""

    def test_open_row_relabelled_to_unloadable_key_fails_closed_at_tx2(self) -> None:
        """M3: column and body both name a key that does not load; the key-free comparison runs first."""
        s = self.start(FakeKeys(unloadable=("k9",)))
        s.write_intent("a1", "t1", INTENT_FIELDS)
        row = self.open_row()
        body = json.loads(row["intent_body"])
        body["key_id"] = "k9"
        self.raw().execute("UPDATE open_intents SET key_id = 'k9', intent_body = ?", (base._canon(body),))
        with self.assertRaises(SpoolFailedClosed):
            s.write_outcome("a1", {"status": 200})
        self.assert_failed_closed(s, "open_row_differs_from_intent:a1")

    def test_open_row_and_intent_both_relabelled_to_unloadable_key_fails_closed_at_tx2(self) -> None:
        """M3: with the retained intent edited too (or pruned), a key that does not load at TX2 is tampering."""
        s = self.start(FakeKeys(unloadable=("k9",)))
        s.write_intent("a1", "t1", INTENT_FIELDS)
        body = base._canon(dict(json.loads(self.open_row()["intent_body"]), key_id="k9"))
        conn = self.raw()
        conn.execute("UPDATE open_intents SET key_id = 'k9', intent_body = ?", (body,))
        conn.execute("UPDATE records SET key_id = 'k9', body = ? WHERE seq = 1", (body,))
        with self.assertRaises(SpoolFailedClosed):
            s.write_outcome("a1", {"status": 200})
        self.assert_failed_closed(s, "open_row_key_unavailable:a1")

    def test_undecodable_open_row_fails_closed_at_tx2_and_at_start(self) -> None:
        """M3: invalid UTF-8 in a TEXT column is tampering, never a retryable or raw error."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        self.raw().execute("UPDATE open_intents SET tenant_id = CAST(x'ff74' AS TEXT)")
        with self.assertRaises(SpoolFailedClosed):
            s.write_outcome("a1", {"status": 200})
        self.assert_failed_closed(s, "text_not_utf8")
        s.close()
        os.remove(self.db + ".failed")
        self.assert_failed_closed(self.start(), "text_not_utf8")

    def test_open_row_differs_from_retained_intent_at_tx2_even_with_valid_mac(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        self.replace_open_row(memberRef="m-other")
        with self.assertRaises(SpoolFailedClosed):
            s.write_outcome("a1", {"status": 200})
        self.assert_failed_closed(s, "open_row_differs_from_intent:a1")

    def test_open_row_with_outcome_already_present_at_tx2(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        row = self.open_row()
        s.write_outcome("a1", {"status": 200})
        self.raw().execute("INSERT INTO open_intents VALUES (?,?,?,?,?,?,?,?)", tuple(row.values()))
        with self.assertRaises(SpoolFailedClosed):
            s.write_outcome("a1", {"status": 200})
        self.assert_failed_closed(s, "open_row_has_outcome:a1")

    def _tampered_start(self, open_row: bool, statements, keys=None) -> SpoolFile:
        for old in self.spools:
            old.close()
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        if not open_row:
            s.write_outcome("a1", {"status": 200})
        s.close()
        statements()
        return self.start(keys)

    def test_start_checks_each_fail_with_their_reason(self) -> None:
        def sql(*pairs):
            def run():
                conn = self.raw()
                for statement, args in pairs:
                    conn.execute(statement, args() if callable(args) else args)
            return run

        failed = {  # name: (open row kept, tamper, reason)
            "head_chain": (False, sql(("UPDATE checkpoint SET head_chain = zeroblob(32)", ())), "head_chain_mismatch"),
            "active_key": (False, sql(("UPDATE checkpoint SET active_key_id = 'k2'", ())), "active_key_sequence"),
            "body_instance": (False, sql(("UPDATE records SET body = ? WHERE seq = 1",
                                          lambda: (self._body(1, instance_id="gw-x"),))),
                              "record_binding:1:instance_or_stream"),
            "body_stream": (False, sql(("UPDATE records SET body = ? WHERE seq = 2",
                                        lambda: (self._body(2, stream="preauth"),))),
                            "record_binding:2:instance_or_stream"),
            "open_row_differs": (True, lambda: self.replace_open_row(memberRef="m-other"),
                                 "open_row_differs_from_intent:a1"),
            "open_row_intent_missing": (True, lambda: self.replace_open_row(seq=99), "open_row_intent_missing:a1"),
        }
        for name, (open_row, tamper, reason) in failed.items():
            with self.subTest(name):
                self.assert_failed_closed(self._tampered_start(open_row, tamper), reason)
        corrupt = {
            "schema_version": ("UPDATE owner SET schema_version = 2", "schema_version"),
            "owner_stream": ("UPDATE owner SET stream = 'preauth'", "owner_instance_or_stream"),
        }
        for name, (statement, reason) in corrupt.items():
            with self.subTest(name):
                s = self._tampered_start(False, sql((statement, ())))
                self.assertEqual((s.state, s.reason), ("corrupt", reason))

    def test_open_row_mac_edit_under_loaded_key_while_old_key_missing(self) -> None:
        """GLB-T101, the row_mac half: an open k2 row with a bad MAC fails closed although k1 is missing."""
        self._rotate()
        s = self.start(FakeKeys(current="k2"))
        s.write_intent("a2", "t1", INTENT_FIELDS)
        s = self.restart(s, FakeKeys(current="k2", unloadable=("k1",)))
        self.assertEqual(s.state, "key_missing")
        s.close()
        self.raw().execute("UPDATE open_intents SET row_mac = zeroblob(32)")
        self.assert_failed_closed(self.start(FakeKeys(current="k2", unloadable=("k1",))), "open_row_mac:a2")

    def test_open_row_differs_from_intent_while_old_key_missing_fails_closed(self) -> None:
        """N7: the key-free comparison at start fails closed even when step 4 would otherwise say key_missing."""
        self._rotate()
        s = self.start(FakeKeys(current="k2"))
        s.write_intent("a2", "t1", INTENT_FIELDS)
        s.close()
        self.replace_open_row(memberRef="m-other")
        self.assert_failed_closed(self.start(FakeKeys(current="k2", unloadable=("k1",))),
                                  "open_row_differs_from_intent:a2")

    def test_damaged_index_page_found_by_quick_check(self) -> None:
        """Spec 7.3: real page damage that the start reads would not touch is found by quick_check."""
        s = self.start()
        for i in range(3):
            s.write_intent(f"a{i}", "t1", INTENT_FIELDS)
            s.write_outcome(f"a{i}", {"status": 200})
        s.close()
        conn = self.raw()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        (root,) = conn.execute("SELECT rootpage FROM sqlite_schema WHERE name = 'records_tenant'").fetchone()
        (page_size,) = conn.execute("PRAGMA page_size").fetchone()
        conn.close()
        with open(self.db, "r+b") as f:  # the leaf page's cell count, far past its real cells
            f.seek((root - 1) * page_size + 3)
            f.write((200).to_bytes(2, "big"))
        s = self.start()
        self.assertEqual((s.state, s.reason), ("corrupt", "quick_check"))

    def test_key_shorter_than_32_bytes_does_not_load(self) -> None:
        class ShortKeys(FakeKeys):
            def load(self, key_id):
                return super().load(key_id)[:31]

        with self.assertRaises(SpoolStartRefused):
            self.start(ShortKeys())
        self.assertFalse(os.path.exists(self.db))

    def test_schema_checks_refuse_bad_rows(self) -> None:
        self.start()
        bad = (
            "INSERT INTO records VALUES (1,'aggregate','a','t','k1','ordinary',zeroblob(32),x'7b7d')",
            "INSERT INTO records VALUES (1,'outcome','a','t','k1','band',zeroblob(32),x'7b7d')",
            "INSERT INTO records VALUES (1,'reconcile','a','t','k1','ordinary',zeroblob(32),x'7b7d')",
            "INSERT INTO records VALUES (1,'outcome','a','t','k1','write_through',zeroblob(32),x'7b')",
            "INSERT INTO records VALUES (1,'outcome','a','t','k1','write_through',zeroblob(32),zeroblob(4097))",
        )
        conn = self.raw()
        for statement in bad:
            with self.assertRaises(sqlite3.IntegrityError, msg=statement):
                conn.execute(statement)
        conn.execute("INSERT INTO records VALUES (1,'outcome','a','t','k1','write_through',zeroblob(32),x'7b7d')")
        with self.assertRaises(sqlite3.IntegrityError):  # records_audit_phase unique index
            conn.execute("INSERT INTO records VALUES (2,'outcome','a','t','k1','write_through',zeroblob(32),x'7b7d')")

    def test_store_absent_with_nonzero_anchor_chain_refused(self) -> None:
        one = b"\x01" * 32
        self.assertFalse(compare_snapshot(LocalSnapshot(0, one, 0, one, {}), None)[0])


class LimitTests(Case):
    """M5, M6 (allow list, Low 6) and L1: what TX1 accepts can always be closed with its real outcome."""

    def test_largest_accepted_intent_records_its_real_outcome(self) -> None:
        """M5: the review's case. A 504 with reason, error code and 128-character correlation id, and a 201."""
        s = self.start()
        for audit_id, outcome in (
            ("a1", {"status": 504, "reason": "upstream_timeout", "error_code": "gateway_timeout",
                    "upstream_correlation": "c" * 128, "latency_ms": 30000}),
            ("a2", {"status": 201, "upstream_correlation": "c" * 128, "latency_ms": 12}),
        ):
            longest = 4096
            while True:  # step down to the largest idempotency_key TX1 accepts
                try:
                    s.write_intent(audit_id, "t1", dict(INTENT_FIELDS, idempotency_key="x" * longest))
                    break
                except BodyTooLarge:
                    longest -= 16 if longest > 64 else 1
            with self.subTest(audit_id):
                s.write_outcome(audit_id, outcome)
                body = self.rows("SELECT body FROM records WHERE audit_id = ? AND phase = 'outcome'", (audit_id,))
                self.assertLessEqual(len(body[0]["body"]), 4096)
                self.assertEqual(json.loads(body[0]["body"])["status"], outcome["status"])
        self.assertTrue(s.ready)

    def test_outcome_at_every_cap_fits_after_largest_intent(self) -> None:
        """M5 and L1: the reservation covers each outcome field at its cap and a 64-byte key id."""
        s = self.start(FakeKeys(current="k" * 64))
        longest = 4096
        while True:
            try:
                s.write_intent("a1", "t1", dict(INTENT_FIELDS, route="r" * longest))
                break
            except BodyTooLarge:
                longest -= 16 if longest > 64 else 1
        s.write_outcome("a1", {"status": 599, "latency_ms": 2**31 - 1, "error_code": "e" * 62,
                               "upstream_correlation": "u" * 254, "reason": "r" * 254})
        self.assertTrue(s.ready)

    def test_outcome_fields_over_cap_or_wrong_type_refused(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        for bad in ({"status": True}, {"status": "200"}, {"status": 99}, {"status": 600}, {"status": 200.0},
                    {"status": 200, "latency_ms": -1}, {"status": 200, "latency_ms": 2**31},
                    {"status": 200, "latency_ms": False}, {"status": 200, "error_code": 7},
                    {"status": 200, "error_code": "e" * 63}, {"status": 200, "reason": "r" * 255},
                    {"status": 200, "upstream_correlation": "u" * 255},
                    {"status": 200, "upstream_correlation": "\u0001" * 60},  # 360 bytes once escaped
                    {"status": 200, "reason": {"nested": 1}}, {"status": 200, "reason": "\ud800"}):
            with self.assertRaises(RecordRefused, msg=bad):
                s.write_outcome("a1", bad)
        self.assertTrue(s.ready)
        s.write_outcome("a1", {"status": 200, "reason": None, "error_code": None, "latency_ms": None})

    def test_intent_takes_only_listed_scalar_fields(self) -> None:
        """L6 and M6: an allow list, as TX2 has; no nested value can carry a subject."""
        s = self.start()
        for bad in ({"userId": "u-1"}, {"email": "a@example.com"}, {"identity": {"sub": "u-1"}},
                    {"role_ids": [{"sub": "u-1"}]}, {"route": ["a"]}, {"status": 200}, {"user_id": "u"}):
            with self.assertRaises(RecordRefused, msg=bad):
                s.write_intent("a1", "t1", dict(INTENT_FIELDS, **bad))
        self.assertEqual(self.rows("SELECT * FROM records"), [])
        s.write_intent("a1", "t1", dict(INTENT_FIELDS, role_ids=["r1", "r2"], idempotency_key="k-1"))

    def test_active_key_id_longer_than_64_bytes_refused(self) -> None:
        """L1: TX1 reserves room for a 64-byte key id, so a longer active key id is refused."""
        with self.assertRaises(SpoolStartRefused):
            self.start(FakeKeys(current="k" * 65))
        self.assertFalse(os.path.exists(self.db))


class PreservationTests(Case):
    """M4 and L5: a file that must be preserved is left as it was; spool files are private to the owner."""

    def test_corrupt_file_with_live_wal_unchanged_after_close(self) -> None:
        self.start().close()
        conn = self.raw_no_checkpoint()
        conn.execute("UPDATE owner SET boot_id = 'x'")
        conn.close()
        self.assertTrue(os.path.exists(self.db + "-wal"))
        db, wal = Path(self.db).read_bytes(), Path(self.db + "-wal").read_bytes()
        s = self.start(instance_id="gw-other")
        self.assertEqual(s.state, "corrupt")
        s.close()
        self.assertEqual(Path(self.db).read_bytes(), db)
        self.assertEqual(Path(self.db + "-wal").read_bytes(), wal)

    def test_failed_closed_file_keeps_database_bytes_and_wal(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.write_outcome("a1", {"status": 200})
        s.close()
        conn = self.raw_no_checkpoint()
        conn.execute("UPDATE records SET chain = zeroblob(32) WHERE seq = 1")
        conn.close()
        db = Path(self.db).read_bytes()
        s = self.start()
        self.assert_failed_closed(s, "chain:1")
        s.close()
        self.assertEqual(Path(self.db).read_bytes(), db)
        self.assertTrue(os.path.exists(self.db + "-wal"))

    def test_spool_files_not_readable_by_others(self) -> None:
        old = os.umask(0o022)
        try:
            s = self.start()
            s.write_intent("a1", "t1", INTENT_FIELDS)
        finally:
            os.umask(old)
        for suffix in ("", "-wal", "-shm", ".lock"):
            self.assertEqual(os.stat(self.db + suffix).st_mode & 0o077, 0, suffix)


class LowTests(Case):
    def test_dangling_marker_symlink_keeps_file_failed_closed(self) -> None:
        """L2: a marker path that cannot be read is treated as present."""
        self.start().close()
        os.symlink(os.path.join(self.dir, "missing-target"), self.db + ".failed")
        self.assertEqual(self.start().state, "failed_closed")

    def test_local_snapshot_needs_a_serving_file_and_names_prune_receipt_version(self) -> None:
        """L4: 4.7 assumes step 4 passed; 6.2 lists prune_receipt_version."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        self.assertEqual(s.local_snapshot().prune_receipt_version, 0)
        s = self.restart(s, FakeKeys(unloadable=("k1",)))
        self.assertEqual(s.state, "key_missing")
        with self.assertRaises(SpoolNotServing):
            s.local_snapshot()

    def test_planted_schema_object_makes_file_corrupt(self) -> None:
        """L7: a trigger planted in the file is refused at open, before it can rewrite outcomes."""
        self.start().close()
        self.raw().execute("CREATE TRIGGER t AFTER INSERT ON records BEGIN SELECT 1; END")
        s = self.start()
        self.assertEqual((s.state, s.reason), ("corrupt", "schema_objects"))

    def test_directory_with_percent_escape_reopens(self) -> None:
        """L8: the URI path is fully escaped."""
        self.dir = os.path.join(self.dir, "a%41b?c#d")
        os.mkdir(self.dir)
        self.db = os.path.join(self.dir, "spool-tenant.db")
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s = self.restart(s)
        self.assertTrue(s.ready, s.reason)

    def test_sqlite_version_override_refused_in_production(self) -> None:
        """L9: the version override is a test hook."""
        with self.assertRaises(SpoolStartRefused):
            self.start(sqlite_version=(3, 45, 0))
        self.assertEqual(os.listdir(self.dir), [])


if __name__ == "__main__":
    unittest.main()
