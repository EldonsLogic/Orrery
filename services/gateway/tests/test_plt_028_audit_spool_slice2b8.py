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

    def test_another_result_in_the_file_still_goes_late(self) -> None:
        """Review M1: the held outcome never vanishes; the store gets both results and flags the id (4.2 F4, 7.4)."""
        s = self.start()
        self.inject(s, {"status": 500, "latency_ms": 3})
        self.assertFalse(s.retry_outcomes(due_only=False))
        self.assertIn("outcome_differs_from_main_file", self.events(s))
        s.close()
        self.assertEqual([(b["audit_id"], b["status"], b["latency_ms"]) for b in self.bodies()], [("w1", 500, 3)])
        self.assertNotIn("outcomes_lost", self.events(s))

    def test_after_the_stop_tx10_looks_in_the_stopped_file_first(self) -> None:
        """Brief point 2 once the file has stopped: a fresh read-only look finds the outcome already there; the same
        result is not written late, another result is written late too (review M1); a file it cannot read is paged."""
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
                elif case == "differs":
                    self.assertIn("outcome_differs_from_main_file", events)
                    self.assertEqual([(b["audit_id"], b["status"]) for b in self.bodies()], [("w1", 500)])
                else:
                    self.assertIn("outcome_in_main_file", events)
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
        s.flush_batch()  # the guard's first reading, as in `buffering`
        for i in range(292):  # Q-913 (a): two tenants, as one holds at most 204 places
            self.assertTrue(s.buffer_record(f"b{i:03}", f"t{i % 2 + 1}", FIELDS, OK))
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
        empty, and the next start still refuses: an empty file cannot be told from one whose rows were lost (slice 3,
        fix round 1 of #1116, H1; its question 1)."""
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
                reason = "late_file_empty" if rows == 0 else "late_file_present"
                self.assertEqual((s.state, s.reason, s.ready), ("failed_closed", reason, False))
                s.close()


class ReviewRound1Tests(Case):
    """The read of 57992faf (round 1): M1, L2, L3 and the guards of L5."""

    def plant_outcome(self, s, body: bytes) -> None:
        """Probe P9: another local writer puts an outcome row for w1 into the stopped file (chain not valid)."""
        conn = sqlite3.connect(self.db, isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)  # the -wal stays as the look expects it
        try:
            conn.execute("INSERT INTO records (seq, phase, audit_id, tenant_id, key_id, audit_class, chain, body) "
                         "VALUES (999, 'outcome', 'w1', 't1', 'k1', 'write_through', zeroblob(32), ?)", (body,))
        finally:
            conn.close()
        self.outside_write_done()  # the look's own comparison is tested here; the plant itself, README 20 (a)

    def test_a_planted_row_in_the_stopped_file_never_makes_the_held_outcome_vanish(self) -> None:
        """M1 (probe P9): another result, the same result with another identity field, or bytes that are no body: the
        held outcome is written late with its MAC, and the page says two results exist for the id."""
        def body(s, **changes):
            record = json.loads(s._outcome_body(dict(FIELDS), "w1", "t1", 999, "k1", s._tx2_fields(OK), TS))
            record.update(changes)
            return json.dumps(record, sort_keys=True, separators=(",", ":")).encode()

        plants = {"other_status": lambda s: body(s, status=500), "other_member": lambda s: body(s, memberRef="m-99"),
                  "true_as_1": lambda s: body(s, mfa_satisfied=1), "status_as_float": lambda s: body(s, status=201.0),
                  "no_body": lambda s: b"[1]"}
        for name, plant in plants.items():
            with self.subTest(plant=name):
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                s = self.start()
                s.write_intent("w1", "t1", FIELDS)
                s.fail_closed("from_plt_032")
                self.plant_outcome(s, plant(s))
                self.assertIsNone(s.record_outcome("w1", OK))
                self.assertIn(("outcome_differs_from_main_file", "tenant: w1: another result is in the tenant file; "
                               "the held one goes to the late file too"), s.pages)
                self.assertEqual([(b["audit_id"], b["status"], b["memberRef"]) for b in self.bodies()],
                                 [("w1", 201, "m-17")])
                self.assertEqual((s.kept_outcomes(), s.late_rows()), (0, 1))
                s.close()
                self.assertNotIn("outcomes_lost", self.events(s))

    def test_the_look_in_the_stopped_file_takes_the_pragmas_of_every_read(self) -> None:
        """M1: `trusted_schema` off and `cell_size_check` on, as reads.py; a pragma that reads back wrong leaves the
        outcome unchecked, so it is written late, never held up."""
        real = SpoolFile._set_pragmas
        for case in ("checked", "reads_back_wrong"):
            with self.subTest(case=case):
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                seen: list[tuple] = []

                def spy(conn, case=case):
                    (_, _, path), *_ = conn.execute("PRAGMA database_list").fetchall()
                    if path == os.path.realpath(self.db) and case == "reads_back_wrong":
                        raise late.SpoolError("pragma trusted_schema reads back 1")
                    real(conn)
                    seen.append((path, conn.execute("PRAGMA trusted_schema").fetchone()[0],
                                 conn.execute("PRAGMA cell_size_check").fetchone()[0]))

                s = self.start()
                self.inject(s, OK)
                s.fail_closed("from_plt_032")
                with mock.patch.object(SpoolFile, "_set_pragmas", staticmethod(spy)):
                    self.assertTrue(s.write_late())
                if case == "checked":
                    self.assertIn((os.path.realpath(self.db), 0, 1), seen)
                    self.assertEqual(self.late(), [])
                else:
                    self.assertIn("late_outcomes_unchecked", self.events(s))
                    self.assertEqual([b["audit_id"] for b in self.bodies()], ["w1"])

    inject = AlreadyWrittenTests.inject

    def test_close_after_an_unresolved_late_commit_says_rows_may_be_in_the_late_file(self) -> None:
        """L2 (probe P7): the real COMMIT took, then an I/O error; close() never says "never written" then."""
        real = late._connect

        class TookThenIoerr(_FailingConn):
            def execute(self, sql, *args):
                result = self._real.execute(sql, *args)
                if sql == "COMMIT":
                    raise IOERR
                return result

        s = self.start()
        self.buffering(s, "b1")
        with mock.patch.object(late, "_connect", lambda uri: TookThenIoerr(real(uri), "", IOERR)):
            self.failed_mid_request(s, "w1", FULL)
            s.fail_closed("from_plt_032")
            self.assertFalse(s.write_late())
        self.assertEqual(len(self.late()), 2)  # they are there, but this run cannot know it
        s.close()
        how = "not confirmed written; some may be in spool-late.db"
        self.assertIn("2 rows in memory, " + how, dict(s.pages)["late_file_refused"])
        self.assertIn(("outcomes_lost", f"tenant: 1 outcomes were {how}; their rows stay open"), s.pages)
        self.assertIn(("buffered_records_lost", f"tenant: 1 records were {how}"), s.pages)

    def test_the_refusal_page_counts_only_what_earlier_batches_left(self) -> None:
        """L2: batch 1 (256 rows) committed, batch 2 (44 rows) took and then gave an I/O error on its COMMIT."""
        real = late._connect

        class SecondTookThenIoerr(_FailingConn):
            commits = 0

            def execute(self, sql, *args):
                result = self._real.execute(sql, *args)
                if sql == "COMMIT":
                    SecondTookThenIoerr.commits += 1
                    if SecondTookThenIoerr.commits == 2:
                        raise IOERR
                return result

        s = self.start()
        s.flush_batch()  # the guard's first reading, as in `buffering`
        for i in range(292):  # Q-913 (a): two tenants, as one holds at most 204 places
            self.assertTrue(s.buffer_record(f"b{i:03}", f"t{i % 2 + 1}", FIELDS, OK))
        for i in range(8):
            self.failed_mid_request(s, f"w{i}", FULL)
        s.fail_closed("from_plt_032")
        with mock.patch.object(late, "_connect", lambda uri: SecondTookThenIoerr(real(uri), "", IOERR)):
            self.assertFalse(s.write_late())
        self.assertEqual(len(self.late()), 300)
        self.assertTrue(dict(s.pages)["late_file_refused"].endswith(
            "; 44 rows in memory, not confirmed written; some may be in spool-late.db"))

    def test_another_writers_file_at_the_late_lock_is_refused_not_retried(self) -> None:
        """L3: a link (ELOOP), a folder (EISDIR), a file this writer may not open (EACCES), and a folder with a file in
        its place (ENOTDIR, at the look at the tenant lock) are refused for the run, never retried."""
        plants = {
            "link": lambda lock: os.symlink(lock + ".target", lock),
            "folder": os.mkdir,
            "no_rights": lambda lock: os.close(os.open(lock, os.O_CREAT | os.O_WRONLY, 0o000)),
        }
        for name, plant in [*plants.items(), ("not_a_folder", None)]:
            with self.subTest(plant=name):
                if name == "no_rights" and os.geteuid() == 0:
                    continue
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                s = self.start()
                s.write_intent("w1", "t1", FIELDS)
                s.fail_closed("from_plt_032")
                if plant is not None:
                    plant(self.late_path() + ".lock")
                else:
                    os.rename(self.dir, self.dir + ".away")
                    Path(self.dir).write_bytes(b"a file where the folder was")
                try:
                    self.assertIsNone(s.record_outcome("w1", OK))
                    self.now[0] += 5.0
                    s._retry_late()
                    self.assertIn("late_file_refused", self.events(s))
                    self.assertNotIn("late_write_failing", self.events(s))
                    self.assertEqual(s.kept_outcomes(), 1)
                    self.assertFalse(os.path.exists(self.late_path() + ".target"))
                finally:
                    if plant is None:
                        os.unlink(self.dir)
                        os.rename(self.dir + ".away", self.dir)
                s.close()
                self.assertFalse(os.path.exists(self.late_path()))

    def test_b1_outcomes_and_records_go_in_arrival_order_not_id_order(self) -> None:
        s = self.start()
        self.buffering(s, "bz", "ba")
        for audit_id in ("w3", "w1", "w2"):
            self.failed_mid_request(s, audit_id, FULL)
        s.fail_closed("from_plt_032")
        self.assertTrue(s.write_late())
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["w3", "w1", "w2", "bz", "ba"])

    def test_b2_a_buffered_record_keeps_the_ts_of_its_request(self) -> None:
        s = self.start()
        self.buffering(s, "b1")
        s._clock = lambda: "2027-01-01T00:00:00.000Z"  # TX10 runs later than the request
        s.fail_closed("from_plt_032")
        self.assertTrue(s.write_late())
        self.assertEqual([(b["audit_id"], b["ts"]) for b in self.bodies()], [("b1", TS)])

    def test_b7_a_corrupt_file_of_another_writer_never_writes_late(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        with s._writer_lock:
            s._stop_writer("corrupt", "owner_instance_or_stream")  # the tenant lock file stays this writer's
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertIn("late_file_refused", self.events(s))
        self.assertEqual(s.kept_outcomes(), 1)
        self.assertFalse(os.path.exists(self.late_path()))

    def test_b11_b12_a_late_file_changed_by_another_writer_is_refused(self) -> None:
        """This run created the late file; another writer then puts in a table of another shape (B11), or the right
        table with another body for the same id (B12)."""
        def other_table(conn):
            conn.execute("CREATE TABLE late (audit_id, phase, tenant_id, key_id, body, row_mac)")

        def other_bytes(conn):
            conn.execute(late.LATE_DDL)
            conn.execute("INSERT INTO late VALUES ('w1', 'outcome', 't1', 'k1', X'7b7d', zeroblob(32))")

        for name, change in (("schema", other_table), ("bytes", other_bytes)):
            with self.subTest(change=name):
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                s, hook = self.hooked()

                def plant(change=change):
                    conn = sqlite3.connect(self.late_path(), isolation_level=None)
                    try:
                        change(conn)
                    finally:
                        conn.close()

                hook["late.after_create"] = plant
                self.failed_mid_request(s)
                self.assertIn("late_file_refused", self.events(s))
                self.assertNotIn("late_write_failing", self.events(s))
                self.assertEqual(s.kept_outcomes(), 1)
                s.close()
                self.assertIn("outcomes_lost", self.events(s))

    def test_b18_a_failing_late_write_is_tried_again_after_5_s_not_before(self) -> None:
        tries: list[float] = []

        def refusing(uri):
            tries.append(self.now[0])
            raise BUSY

        s = self.start()
        with mock.patch.object(late, "_connect", refusing):
            self.failed_mid_request(s)
            self.assertEqual(len(tries), 1)
            self.now[0] += 4.9
            s._retry_late()
            self.assertEqual(len(tries), 1)
            self.now[0] += 0.1
            s._retry_late()
            self.assertEqual(len(tries), 2)
        self.assertEqual(self.events(s).count("late_write_failing"), 1)

    def test_b23_an_interrupt_before_commit_ran_leaves_the_outcome_kept(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        real = s._conn

        class Proxy:
            def __getattr__(self, name):
                return getattr(real, name)

            def execute(self, sql, *args):
                if sql == "COMMIT":
                    raise KeyboardInterrupt  # delivered before the real COMMIT ran
                return real.execute(sql, *args)

        s._conn = Proxy()
        with self.assertRaises(KeyboardInterrupt):
            s.record_outcome("w1", OK)
        s._conn = real
        if real.in_transaction:
            real.execute("ROLLBACK")
        self.assertEqual((s.kept_outcomes(), self.outcomes(), self.open_ids()), (1, [], ["w1"]))

    def test_b15_an_outcome_after_an_unresolved_commit_is_written_late_without_a_look(self) -> None:
        s = self.start()
        self.inject(s, OK)
        with s._ledger.mutex:
            s._kept_unknown.add("w1")
        s.fail_closed("from_plt_032")
        self.assertTrue(s.write_late())
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["w1"])
        self.assertIn("maybe also in the tenant file with the same result", dict(s.pages)["late_rows_written"])

    def test_b16_b17_no_look_in_a_cut_or_corrupt_file(self) -> None:
        """B16: a main file under one page is never opened (SQLite would empty its -wal); M1: nor one whose -wal was
        replaced (stricter than reads.py); B17: a `corrupt` file is not read. Each: the outcome is written late and the
        page says it was not looked for."""
        for case in ("cut", "wal_replaced", "corrupt"):
            with self.subTest(case=case):
                self.dir = tempfile.mkdtemp(dir=self._tmp.name)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                s = self.start()
                self.inject(s, OK)
                if case == "cut":
                    s.fail_closed("from_plt_032")
                    wal = Path(self.db + "-wal").read_bytes()
                    os.truncate(self.db, 0)
                elif case == "wal_replaced":
                    s.fail_closed("from_plt_032")
                    shutil.copy(self.db + "-wal", self.db + "-wal.copy")
                    os.replace(self.db + "-wal.copy", self.db + "-wal")
                else:
                    with s._writer_lock:
                        s._stop_writer("corrupt", "test")
                self.assertTrue(s.write_late())
                self.assertIn("late_outcomes_unchecked", self.events(s))
                self.assertEqual([b["audit_id"] for b in self.bodies()], ["w1"])
                if case == "cut":
                    self.assertEqual(Path(self.db + "-wal").read_bytes(), wal)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        _child(*sys.argv[2:5])
    else:
        unittest.main()
