"""PLT-028 slice 2b-8: TX10, the late file (gateway-audit-spool.md 2.3, sections 1, 2, 4.1, 4.2, 6.6, 7.1 and 7.4).
GLB-T86 (its first half), GLB-T66 (DP10, both sides of COMMIT), and the late part of GLB-T85 (the graceful stop).

Real files on disk. Clocks are patched; nothing sleeps but the flusher test. Crash tests SIGKILL a child process.
"""
from __future__ import annotations

import fcntl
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
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b7 as s2b7  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn, _sqlite_error  # noqa: E402

from gateway.spool import SpoolFile  # noqa: E402
from gateway.spool import late, outcomes  # noqa: E402

FIELDS, OK, TS = base.INTENT_FIELDS, s2b7.OK, base.TS
FULL, IOERR, BUSY = s2b7.FULL, s2b7.IOERR, s2b7.BUSY
CORRUPT = _sqlite_error(sqlite3.DatabaseError, sqlite3.SQLITE_CORRUPT, "SQLITE_CORRUPT")
LATE = "spool-late.db"


def _late_mac(row: dict) -> bytes:
    """Section 1, computed here from the formula, not by the spool's code."""
    msg = (base._lp("late") + base._lp(base.INSTANCE) + base._lp(row["audit_id"]) + base._lp(row["phase"])
           + base._lp(row["tenant_id"]) + base._lp(row["key_id"]) + base._lp(row["body"]))
    return hmac.new(base._derive(row["key_id"])[1], msg, hashlib.sha256).digest()


class Case(s2b7.Case):
    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(late, "_monotonic", lambda: self.now[0])
        patch.start()
        self.addCleanup(patch.stop)

    def late_path(self) -> str:
        return os.path.join(self.dir, LATE)

    def late(self) -> list[dict]:
        if not os.path.exists(self.late_path()):
            return []
        conn = sqlite3.connect(self.late_path())
        self.addCleanup(conn.close)
        if not conn.execute("SELECT 1 FROM sqlite_schema WHERE name = 'late'").fetchone():
            return []
        cur = conn.execute("SELECT * FROM late ORDER BY rowid")
        names = [c[0] for c in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def bodies(self) -> list[dict]:
        found = self.late()
        for row in found:
            self.assertEqual(row["row_mac"], _late_mac(row), row["audit_id"])
        return [json.loads(row["body"]) for row in found]

    def buffering(self, s, *audit_ids):
        s.flush_batch()  # the guard's first reading; until then path R counts every record (README 10)
        for audit_id in audit_ids:
            self.assertTrue(s.buffer_record(audit_id, "t1" if audit_id != "b2" else "t2", FIELDS, OK))

    def failed_mid_request(self, s, audit_id="w1", exc=IOERR):
        s.write_intent(audit_id, "t1", FIELDS)
        with self.failing(s, exc):
            self.assertIsNone(s.record_outcome(audit_id, OK))  # the caller still returns the real result

    def hooked(self, **kw):
        hook: dict = {}
        s = self.start(test_hook=lambda point: hook.pop(point, lambda: None)(), environment="test", **kw)
        return s, hook


class LateOutcomeTests(Case):
    def test_failed_closed_mid_request_returns_real_result_and_writes_late_outcome(self) -> None:
        """GLB-T86 (F4, TX10): an I/O error on COMMIT fails the file closed; the real outcome goes to the late file once,
        `seq` null, identity and route fields from the intent, under the active key, owner only; never served on."""
        s = self.start()
        self.failed_mid_request(s)
        self.assertEqual((s.state, s.ready, s.kept_outcomes(), s.held_rows(), s.late_rows()),
                         ("failed_closed", False, 0, 0, 1))
        (row,) = self.late()
        self.assertEqual((row["audit_id"], row["phase"], row["tenant_id"], row["key_id"]),
                         ("w1", "outcome", "t1", "k1"))
        (body,) = self.bodies()
        self.assertEqual({k: body[k] for k in ("seq", "status", "latency_ms", "memberRef", "route", "audit_class",
                                                "instance_id", "stream", "ts")},
                         {"seq": None, "status": 201, "latency_ms": 12, "memberRef": "m-17",
                          "route": "/api/v1/invoices", "audit_class": "write_through", "instance_id": base.INSTANCE,
                          "stream": "tenant", "ts": TS})
        self.assertEqual(os.stat(self.late_path()).st_mode & 0o777, 0o600)
        self.assertIn("late_rows_written", self.events(s))
        self.assertTrue(s.write_late())  # once: nothing more to write
        self.assertEqual(len(self.late()), 1)
        self.assertEqual(self.open_ids(), ["w1"])  # the stopped file is left as found (7.4 preserve)

    def test_absent_or_tampered_open_row_still_gives_the_intents_identity(self) -> None:
        """F4: the row is gone, or its bytes changed (MAC fails): the late outcome takes identity from memory."""
        for how in ("deleted", "tampered"):
            with self.subTest(how=how):
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                s = self.start()
                s.write_intent("w1", "t1", FIELDS)
                if how == "deleted":
                    self.raw().execute("DELETE FROM open_intents")
                else:
                    self.raw().execute("UPDATE open_intents SET intent_body = "
                                       "CAST(replace(CAST(intent_body AS TEXT), 'm-17', 'm-99') AS BLOB)")
                self.assertIsNone(s.record_outcome("w1", OK))
                self.assertEqual(s.state, "failed_closed")
                (body,) = self.bodies()
                self.assertEqual((body["audit_id"], body["memberRef"], body["status"]), ("w1", "m-17", 201))

    def test_held_outcomes_move_once_each_in_arrival_order_then_the_buffer(self) -> None:
        """4.2 and 4.1: outcomes first, oldest first (a failed retry moves one to the back of the retry order, never of
        the late file), then the buffer in arrival order; each once."""
        s = self.start()
        self.buffering(s, "b1", "b2")
        for audit_id in ("w1", "w2", "w3"):
            self.failed_mid_request(s, audit_id, FULL)
        with self.failing(s, FULL):
            self.assertFalse(s.retry_outcomes(due_only=False))  # w1 fails and goes to the back
        self.assertEqual(list(s._kept), ["w2", "w3", "w1"])
        s.fail_closed("from_plt_032")
        self.assertTrue(s.write_late())
        self.assertEqual([(b["audit_id"], b["audit_class"]) for b in self.bodies()],
                         [("w1", "write_through"), ("w2", "write_through"), ("w3", "write_through"),
                          ("b1", "ordinary"), ("b2", "ordinary")])
        self.assertEqual((s.kept_outcomes(), s.buffered_units(), s.late_rows()), (0, {}, 5))
        self.assertTrue(s.write_late())
        s.close()
        self.assertEqual((len(self.late()), s.audit_drop_count), (5, 0))
        self.assertFalse({"outcomes_lost", "buffered_records_lost"} & set(self.events(s)))

    def test_mac_follows_a_key_rotation(self) -> None:
        s = self.start()
        s.rotate_key("k2")
        self.failed_mid_request(s)
        (row,) = self.late()
        self.assertEqual(row["key_id"], "k2")
        self.assertEqual(row["row_mac"], _late_mac(row))

    def test_rows_over_the_7_4_bound_stay_in_memory_and_page(self) -> None:
        s = self.start()
        for audit_id in ("w1", "w2"):
            self.failed_mid_request(s, audit_id, FULL)
        s.fail_closed("from_plt_032")
        with mock.patch.object(late, "LATE_ROWS_CAP", 1):
            self.assertFalse(s.write_late())
        self.assertEqual((len(self.late()), s.kept_outcomes()), (1, 1))
        self.assertIn("late_rows_cap", self.events(s))


class AlreadyWrittenTests(Case):
    """Open Low L6 of 2b-7: an outcome already in the tenant file is neither written a second time nor called lost."""

    def test_an_interrupt_right_after_commit_settles_the_outcome(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        real = s._conn

        class Proxy:
            def __getattr__(self, name):
                return getattr(real, name)

            def execute(self, sql, *args):
                result = real.execute(sql, *args)
                if sql == "COMMIT":
                    raise KeyboardInterrupt  # delivered right after the real COMMIT returned
                return result

        s._conn = Proxy()
        with self.assertRaises(KeyboardInterrupt):
            s.record_outcome("w1", OK)
        s._conn = real
        self.assertEqual((s.kept_outcomes(), len(self.outcomes()), self.open_ids(), s.held_rows()), (0, 1, [], 0))
        s.fail_closed("from_plt_032")
        self.assertTrue(s.write_late())
        s.close()
        self.assertEqual(self.late(), [])
        self.assertNotIn("outcomes_lost", self.events(s))

    def inject(self, s, outcome) -> None:
        """A kept outcome for a write whose outcome the file already holds (the state L6 left before this slice)."""
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", OK)
        with s._ledger.mutex:
            s._kept["w1"] = outcomes.Kept("t1", s._tx2_fields(outcome), TS, 1)
            s._intents["w1"] = {k: FIELDS[k] for k in FIELDS}
            s._ledger.in_flight["w1"] = ("t1", "W")

    def test_the_same_outcome_in_the_file_is_not_written_late(self) -> None:
        s = self.start()
        self.inject(s, OK)
        self.assertFalse(s.retry_outcomes(due_only=False))
        self.assert_failed_closed(s, "open_row_absent:w1")  # F4 still: the row is absent
        self.assertEqual((s.kept_outcomes(), s.held_rows()), (0, 0))
        self.assertIn("outcome_in_main_file", self.events(s))
        s.close()
        self.assertEqual((self.late(), len(self.outcomes())), ([], 1))
        self.assertNotIn("outcomes_lost", self.events(s))

    def test_another_result_in_the_file_is_never_written_beside_it(self) -> None:
        s = self.start()
        self.inject(s, {"status": 500, "latency_ms": 3})
        self.assertFalse(s.retry_outcomes(due_only=False))
        self.assertIn("outcome_differs_from_main_file", self.events(s))
        s.close()
        self.assertEqual(self.late(), [])

    def test_after_the_stop_tx10_looks_in_the_stopped_file_first(self) -> None:
        """Brief point 2 once the file has stopped: a fresh read-only look finds the outcome already there; the same
        result is not written late, another result is never written beside it; a file it cannot read is paged."""
        for case, outcome, moved in (("same", OK, False), ("differs", {"status": 500}, False), ("unread", OK, True)):
            with self.subTest(case=case):
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                s = self.start()
                self.inject(s, outcome)
                s.fail_closed("from_plt_032")
                if moved:
                    os.rename(self.db, self.db + ".away")
                self.assertTrue(s.write_late())
                self.assertEqual(s.kept_outcomes(), 0)
                events = self.events(s)
                if case == "unread":
                    self.assertIn("late_outcomes_unchecked", events)
                    self.assertEqual([b["audit_id"] for b in self.bodies()], ["w1"])
                else:
                    self.assertIn("outcome_in_main_file" if case == "same" else "outcome_differs_from_main_file",
                                  events)
                    self.assertEqual(self.late(), [])

    def test_an_outcome_committed_into_a_file_that_left_the_path_stays_for_the_late_file(self) -> None:
        """Low 2 of the read of #1108: the commit took in the file opened at start, which then left the path. Gone: the
        outcome is written late once (the old file is no longer at the path). Replaced: `fenced`, never written late,
        paged as lost at close."""
        for how in ("gone", "replaced"):
            with self.subTest(how=how):
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                s, hook = self.hooked()
                s.write_intent("w1", "t1", FIELDS)
                if how == "gone":
                    hook["tx2.before_commit"] = lambda: os.rename(self.db, self.db + ".away")
                else:
                    hook["tx2.before_commit"] = lambda: (shutil.copy(self.db, self.db + ".copy"),
                                                         os.replace(self.db + ".copy", self.db))
                self.assertIsNone(s.record_outcome("w1", OK))
                self.assertIn("outcome_in_stopped_file", self.events(s))
                if how == "gone":
                    self.assertEqual((s.state, s.kept_outcomes(), [b["audit_id"] for b in self.bodies()]),
                                     ("corrupt", 0, ["w1"]))
                else:
                    self.assertEqual((s.state, s.kept_outcomes()), ("fenced", 1))
                    s.close()
                    self.assertEqual((self.late(), "outcomes_lost" in self.events(s)), ([], True))


class WhereTests(Case):
    def test_a_fenced_file_never_writes_late(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        self.raw().execute("UPDATE owner SET epoch = epoch + 1")
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual((s.state, s.kept_outcomes()), ("fenced", 1))
        self.assertIn("late_file_refused", self.events(s))
        s.close()
        self.assertFalse(os.path.exists(self.late_path()))
        self.assertIn("outcomes_lost", self.events(s))

    def test_a_corrupt_file_writes_late_while_its_lock_file_is_this_writers(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        os.rename(self.db, self.db + ".away")
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual((s.state, s.reason), ("corrupt", "main_file_gone"))
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["w1"])

    def test_without_this_writers_lock_file_nothing_is_written(self) -> None:
        for how in ("moved", "replaced"):
            with self.subTest(how=how):
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                s = self.start()
                s.write_intent("w1", "t1", FIELDS)
                os.rename(self.db, self.db + ".away")
                os.rename(self.db + ".lock", self.db + ".lock.away")
                if how == "replaced":
                    Path(self.db + ".lock").touch()
                self.assertIsNone(s.record_outcome("w1", OK))
                self.assertEqual((s.state, s.kept_outcomes()), ("corrupt", 1))
                self.assertIn("late_file_refused", self.events(s))
                self.assertFalse(os.path.exists(self.late_path()))

    def test_a_late_file_this_run_did_not_create_is_never_written(self) -> None:
        plants = {
            "file": lambda p: Path(p).write_bytes(b"planted"),
            "wal": lambda p: Path(p + "-wal").write_bytes(b"planted"),
            "link": lambda p: os.symlink(p + ".target", p),
        }
        for name, plant in plants.items():
            with self.subTest(plant=name):
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                s = self.start()
                plant(self.late_path())  # after the start, which would have failed closed on it
                before = {n: (os.lstat(os.path.join(self.dir, n)).st_ino, os.lstat(os.path.join(self.dir, n)).st_size)
                          for n in os.listdir(self.dir) if n.startswith(LATE)}
                self.failed_mid_request(s)
                after = {n: (os.lstat(os.path.join(self.dir, n)).st_ino, os.lstat(os.path.join(self.dir, n)).st_size)
                         for n in os.listdir(self.dir) if n.startswith(LATE) and not n.endswith(".lock")}
                self.assertEqual(after, {n: v for n, v in before.items()})
                self.assertFalse(os.path.exists(self.late_path() + ".target"))
                self.assertEqual(s.kept_outcomes(), 1)
                self.assertIn("late_file_refused", self.events(s))
                if name != "wal":  # a late file is at the path: this run cannot count it
                    with self.assertRaises(Exception):
                        s.late_rows()
                s.close()
                self.assertIn("outcomes_lost", self.events(s))

    def test_a_late_lock_held_by_another_refuses(self) -> None:
        s = self.start()
        fd = os.open(self.late_path() + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.failed_mid_request(s)
        self.assertEqual(s.kept_outcomes(), 1)
        self.assertFalse(os.path.exists(self.late_path()))
        self.assertIn("late_file_refused", self.events(s))

    def test_the_late_file_replaced_after_its_first_row_is_refused(self) -> None:
        s = self.start()
        self.failed_mid_request(s, "w1")
        os.rename(self.late_path(), self.late_path() + ".away")
        Path(self.late_path()).write_bytes(b"")
        with s._ledger.mutex:  # one more waiting outcome
            s._kept["w9"] = outcomes.Kept("t1", s._tx2_fields(OK), TS, 9)
            s._intents["w9"] = dict(FIELDS)
        self.assertFalse(s.write_late())
        self.assertEqual(os.path.getsize(self.late_path()), 0)
        self.assertIn("late_file_refused", self.events(s))


class LateFileTests(Case):
    def test_the_late_file_takes_the_pragmas_of_section_1(self) -> None:
        s = self.start()
        self.failed_mid_request(s)
        conn = s._late_conn
        self.assertEqual([conn.execute(f"PRAGMA {name}").fetchone()[0] for name in ("journal_mode", "synchronous")],
                         ["wal", 2])

    def test_a_replaced_late_wal_is_refused_and_left_as_found(self) -> None:
        s = self.start()
        self.failed_mid_request(s, "w1")
        wal = self.late_path() + "-wal"
        os.rename(wal, wal + ".away")
        Path(wal).write_bytes(b"planted")
        with s._ledger.mutex:
            s._kept["w9"] = outcomes.Kept("t1", s._tx2_fields(OK), TS, 9)
            s._intents["w9"] = dict(FIELDS)
        self.assertFalse(s.write_late())
        self.assertIn("late_file_refused", self.events(s))
        s.close()
        self.assertEqual(Path(wal).read_bytes(), b"planted")

    def test_a_late_commit_that_took_and_raised_is_settled_by_its_same_bytes(self) -> None:
        real = late._connect

        class TookThenBusy(_FailingConn):
            armed = True

            def execute(self, sql, *args):
                result = self._real.execute(sql, *args)
                if sql == "COMMIT" and TookThenBusy.armed:
                    TookThenBusy.armed = False
                    raise BUSY
                return result

        s = self.start()
        with mock.patch.object(late, "_connect", lambda uri: TookThenBusy(real(uri), "", BUSY)):
            self.failed_mid_request(s)
            self.assertEqual((s.kept_outcomes(), len(self.late())), (1, 1))
            self.now[0] += 5.0
            s._retry_late()
        self.assertEqual((s.kept_outcomes(), len(self.late()), s.late_rows()), (0, 1, 1))

    def test_more_than_one_batch_keeps_the_order_and_empties_the_buffer(self) -> None:
        s = self.start()
        self.buffering(s, *[f"b{i:03}" for i in range(292)])
        for i in range(8):  # the per-tenant cap of 5.4
            self.failed_mid_request(s, f"w{i}", FULL)
        s.fail_closed("from_plt_032")
        self.assertTrue(s.write_late())
        self.assertEqual([b["audit_id"] for b in self.bodies()],
                         [f"w{i}" for i in range(8)] + [f"b{i:03}" for i in range(292)])
        self.assertEqual((s.buffered_units(), s.kept_outcomes(), s.late_rows()), ({}, 0, 300))

    def test_a_corrupt_file_gets_its_marker_before_its_late_rows(self) -> None:
        """(P) SQLITE_CORRUPT stops the file without a marker (7.3); before the late file exists it gets `.corrupt`, so
        the next start stays `corrupt` and never reads the late file as `failed_closed`."""
        s = self.start()
        self.failed_mid_request(s, "w1", CORRUPT)
        self.assertEqual(s.state, "corrupt")
        self.assertTrue(os.path.exists(self.db + ".corrupt"))
        self.assertEqual(len(self.late()), 1)
        s.close()
        self.assertEqual((self.start().state, self.spools[-1].reason), ("corrupt", "corrupt_marker_present"))


class FailureTests(Case):
    def test_no_rights_pages_keeps_in_memory_and_retries_every_5_s(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root ignores the folder's rights")
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        os.chmod(self.dir, 0o500)
        try:
            with self.failing(s, IOERR):
                self.assertIsNone(s.record_outcome("w1", OK))
            self.assertEqual((s.kept_outcomes(), s.ready), (1, False))
            self.assertEqual(self.events(s).count("late_write_failing"), 1)
            s._retry_late()  # not due yet
            self.now[0] += 5.0
            s._retry_late()  # due, fails again, pages nothing more
            self.assertEqual((s.kept_outcomes(), self.events(s).count("late_write_failing")), (1, 1))
        finally:
            os.chmod(self.dir, 0o700)
        self.now[0] += 5.0
        s._retry_late()
        self.assertEqual((s.kept_outcomes(), s.ready, len(self.late())), (0, False, 1))

    def test_a_full_late_file_keeps_in_memory_until_room(self) -> None:
        """7.2 simulated with `max_page_count`, as section 8 says."""
        real = late._connect

        def small(uri):
            conn = real(uri)
            conn.execute("PRAGMA max_page_count = 1")
            return conn

        s = self.start()
        with mock.patch.object(late, "_connect", small):
            self.failed_mid_request(s)
        self.assertEqual((s.kept_outcomes(), self.late()), (1, []))
        self.assertIn("late_write_failing", self.events(s))
        s._late_conn.execute("PRAGMA max_page_count = 100000")
        self.now[0] += 5.0
        s._retry_late()
        self.assertEqual((s.kept_outcomes(), len(self.late())), (0, 1))

    def test_an_io_error_on_the_late_commit_stops_using_the_late_file(self) -> None:
        """Section 3 F7 read strictly for the late file: whether it took is not known, so nothing more goes into it."""
        real = late._connect
        s = self.start()
        with mock.patch.object(late, "_connect", lambda uri: _FailingConn(real(uri), "COMMIT", IOERR)):
            self.failed_mid_request(s)
        self.assertEqual(s.kept_outcomes(), 1)
        self.assertIn("late_file_refused", self.events(s))
        with self.assertRaises(Exception):  # whether the row is there is not known
            s.late_rows()
        self.now[0] += 5.0
        s._retry_late()
        self.assertFalse(s.write_late())
        s.close()
        self.assertIn("outcomes_lost", self.events(s))


class TriggerTests(Case):
    def test_close_writes_late_and_pages_only_what_is_left(self) -> None:
        s = self.start()
        self.buffering(s, "b1")
        self.failed_mid_request(s, "w1", FULL)
        s.fail_closed("from_plt_032")
        s.close()
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["w1", "b1"])
        self.assertEqual(s.audit_drop_count, 0)
        self.assertFalse({"outcomes_lost", "buffered_records_lost"} & set(self.events(s)))
        again = self.start()
        self.assertEqual((again.state, again.reason, again.ready), ("failed_closed", "failed_marker_present", False))

    def test_the_flusher_writes_the_buffer_of_a_failed_file_late(self) -> None:
        s = self.start()
        s.start_flusher()
        self.buffering(s, "b1")
        s._conn = _FailingConn(s._conn, "COMMIT", IOERR)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and s.late_rows() == 0:
            time.sleep(0.05)
        self.assertEqual((s.state, s.late_rows(), s.buffered_units()), ("failed_closed", 1, {}))

    def test_a_marker_that_cannot_be_written_still_leaves_a_refused_start(self) -> None:
        """6.5: the `.failed` marker is not written, but the late row is: the next start fails closed on the late file
        (4.4 step 2), never serves."""
        def unwritten(self_, suffix, reason):
            self_._marker_unwritten(suffix, reason, PermissionError(13, "denied"))

        s = self.start()
        with mock.patch.object(SpoolFile, "_write_marker", unwritten):
            self.failed_mid_request(s)
            self.assertEqual(len(self.late()), 1)
            s.close()
        self.assertFalse(os.path.exists(self.db + ".failed"))
        again = self.start()
        self.assertEqual((again.state, again.reason, again.ready), ("failed_closed", "late_file_present", False))

    def test_graceful_stop_with_records_left_writes_them_late(self) -> None:
        """4.1: flush for at most 30 s, then TX10 for the rest; the kept outcomes go with them, since the next start
        fails closed on the late file (4.4 step 2) and never runs TX6. Outcomes alone stay with recovery (2b-7)."""
        s = self.start()
        self.buffering(s, "b1")
        self.failed_mid_request(s, "w1", FULL)
        s._conn = _FailingConn(s._conn, "COMMIT", FULL)
        with mock.patch.object(s2b7.buffer, "_sleep", lambda seconds: self.now.__setitem__(0, self.now[0] + seconds)):
            s.close()
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["w1", "b1"])
        self.assertEqual(self.start().reason, "late_file_present")


def _child(directory: str, point: str, mode: str = "failed") -> None:
    def hook(p: str) -> None:
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)
            signal.pause()

    base.roomy_volume().start()
    base.issue_on_use().start()
    s = SpoolFile.start(directory, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                        environment="test", test_hook=hook, clock=lambda: TS)
    if mode == "graceful":  # a serving file whose last flush cannot commit: TX10 at close, and no marker
        s.flush_batch()
        s.buffer_record("b1", "t1", FIELDS, OK)
        s._conn = _FailingConn(s._conn, "COMMIT", FULL)
        clock = [0.0]
        mock.patch.object(s2b7.buffer, "_monotonic", lambda: clock[0]).start()
        mock.patch.object(s2b7.buffer, "_sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds)).start()
        s.close()
        sys.exit(3)
    s.write_intent("c1", "t1", FIELDS)
    s.fail_closed("crash_test")  # the marker is durable before TX10 runs
    s.record_outcome("c1", {"status": 200})
    sys.exit(3)  # the hook was not reached


class CrashTests(Case):
    def test_sigkill_around_tx10(self) -> None:
        """GLB-T66, DP10, and the steps before it. Each leaves a refused start (the marker), never a silent one; the
        open row stays for the 7.4 drain, which reports it as unknown unless a late row verifies."""
        expect = {"late.before_create": None, "late.after_create": 0, "tx10.before_commit": 0,
                  "tx10.after_commit": 1}
        for point, rows in expect.items():
            with self.subTest(point=point):
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))
                proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60,
                                      capture_output=True)
                self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])
                self.assertTrue(os.path.exists(self.db + ".failed"))
                self.assertEqual(os.path.exists(self.late_path()), rows is not None)
                if rows is not None:
                    self.assertEqual(len(self.bodies()), rows)
                self.assertEqual(self.open_ids(), ["c1"])
                s = self.start()
                self.assertEqual((s.state, s.reason, s.ready), ("failed_closed", "failed_marker_present", False))
                s.close()

    def test_sigkill_in_the_tx10_of_a_graceful_stop(self) -> None:
        """No `.failed` marker on this path: the late file alone refuses the next start. Killed before the COMMIT, it is
        empty, and the next start still refuses (4.4 step 2 says "empty"; slice 3 decides, question 2)."""
        for point, rows in (("tx10.before_commit", 0), ("tx10.after_commit", 1)):
            with self.subTest(point=point):
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))
                proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point, "graceful"], timeout=60,
                                      capture_output=True)
                self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])
                self.assertFalse(os.path.exists(self.db + ".failed"))
                self.assertEqual(len(self.bodies()), rows)
                s = self.start()
                self.assertEqual((s.state, s.reason, s.ready), ("failed_closed", "late_file_present", False))
                s.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        _child(*sys.argv[2:5])
    else:
        unittest.main()
