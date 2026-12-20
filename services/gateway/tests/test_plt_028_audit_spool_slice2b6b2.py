"""PLT-028 slice 2b-6b, second half: the WAL truncation and the last accessors of 6.6 (gateway-audit-spool.md 2.3,
sections 2, 3, 5.4 and 6.6; parts of GLB-T60 and T68), and what a read does when its file is gone.

The numbers are the spec's own literals. Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_checks as checks  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b6b as slice2b6b  # noqa: E402

from gateway.spool import SpoolError, SpoolFile, SpoolNotServing  # noqa: E402
from gateway.spool.errors import is_corrupt  # noqa: E402
from gateway.spool.reads import ReadCalls  # noqa: E402

FIELDS, TS, OK = slice2b6b.FIELDS, slice2b6b.TS, slice2b6b.OK
FakeKeys, FakeAuditStore, Case = slice2b6b.FakeKeys, slice2b6b.FakeAuditStore, slice2b6b.Case


class TruncateTests(Case):
    def setUp(self) -> None:
        super().setUp()
        self.slept, self.on_wait, self.real_truncate_wait = [], lambda: None, ReadCalls._truncate_wait

        def wait(s, seconds: float) -> None:
            self.slept.append(seconds)
            self.on_wait()

        patch = mock.patch.object(ReadCalls, "_truncate_wait", wait)
        patch.start()
        self.addCleanup(patch.stop)

    def reader(self) -> sqlite3.Connection:
        """Another process that still reads the WAL."""
        conn = self.raw()
        conn.execute("BEGIN")
        conn.execute("SELECT * FROM records").fetchall()
        return conn

    def files(self, *more: str) -> bytes:
        return b"".join(Path(self.db + suffix).read_bytes() for suffix in ("", "-wal", *more))

    def test_no_bytes_of_deleted_rows_are_left(self) -> None:
        """GLB-T68, M6, as far as it goes without TX5: the rows and the units are deleted by hand, as TX5 would."""
        s, traces = self.start(), (b"closedtenant", b"closedaudit", b"CLOSED-ROUTE")
        for i in range(40):  # more than one page
            s.buffer_record(f"closedaudit{i}", "closedtenant", dict(FIELDS, route="CLOSED-ROUTE" * 20), OK)
        self.put(s, "kept", "t2")
        s.flush_batch()
        self.prune(40)
        conn = self.raw()
        conn.execute("PRAGMA secure_delete=ON").fetchall()
        conn.execute("DELETE FROM usage WHERE tenant_id = 'closedtenant'")
        conn.execute("UPDATE usage SET units = 1 WHERE tenant_id = '*'")
        conn.close()
        self.assertEqual([trace in self.files("-shm") for trace in traces], [True] * 3)
        self.assertIsNone(s.truncate_wal())
        self.assertEqual([trace in self.files("-shm") for trace in traces], [False] * 3)
        self.assertEqual((Path(self.db + "-wal").stat().st_size, self.slept, s.state), (0, [], "serving"))
        self.assertFalse(s.stream_guard.locked() or s._read_lock.locked() or s._writer_lock.locked())
        self.assertEqual((s.units_per_tenant(), self.usage()), ({("t2", "ordinary"): 1, ("*", "ordinary"): 1},) * 2)
        self.assertEqual(self.restart(s).state, "serving")

    def test_ten_more_attempts_then_a_page(self) -> None:
        """3: 1 s apart, never waiting for the reader with the writer lock held (5.4): writes go on between them."""
        s, statements = self.start(), []
        self.put(s, "a")
        s.flush_batch()
        s._conn.set_trace_callback(statements.append)
        reader = self.reader()

        def between() -> None:
            self.assertTrue(s.stream_guard.locked())
            self.now += 10**9  # the bucket of TX12
            self.assertIsInstance(self.in_thread(lambda: self.refuse(s, f"tok{len(self.slept)}")), int)

        self.on_wait = between
        with self.assertRaises(SpoolError) as caught:
            s.truncate_wal()
        self.assertIn("busy = 1", str(caught.exception))
        self.assertEqual((self.slept, s.state, s.stream_guard.locked()), ([1.0] * 10, "serving", False))
        ((event, detail),) = [p for p in s.pages if p[0] == "wal_not_truncated"]
        self.assertTrue(detail.startswith("tenant: busy = 1"), detail)
        pragmas = [q for q in statements if q.startswith("PRAGMA")]
        self.assertEqual(pragmas, ["PRAGMA busy_timeout=0", "PRAGMA wal_checkpoint(TRUNCATE)",
                                   "PRAGMA busy_timeout=5000"] * 11)
        self.assertEqual(s._conn.execute("PRAGMA busy_timeout").fetchone(), (5000,))
        # the last attempt is the one that counts
        self.slept.clear()
        s.pages.clear()
        self.on_wait = lambda: len(self.slept) == 10 and reader.execute("ROLLBACK")
        s.truncate_wal()
        self.assertEqual((len(self.slept), s.pages, Path(self.db + "-wal").stat().st_size), (10, [], 0))

    def test_the_result_must_be_zero_and_zero(self) -> None:
        for row in ((0, 3, 3), (0, -1, -1), (1, 0, 0)):
            with self.subTest(row=row):
                s = self.start()
                real = s._conn
                s._conn = mock.Mock()
                s._conn.execute.return_value.fetchone.return_value = row
                with self.assertRaises(SpoolError):
                    s.truncate_wal()
                s._conn = real
                s.close()

    def test_an_error_is_retried_and_a_corrupt_file_stops(self) -> None:
        s = self.start()
        real = s._conn
        s._conn = checks._FailingConn(real, "PRAGMA wal_checkpoint", slice2a.IOERR)
        with self.assertRaises(SpoolError):
            s.truncate_wal()
        self.assertEqual((len(self.slept), s.state), (10, "serving"))
        self.assertIn(("wal_not_truncated", "tenant: SQLITE_IOERR_WRITE"), s.pages)
        s._conn = checks._FailingConn(real, "PRAGMA wal_checkpoint", slice2a.CORRUPT)
        with self.assertRaises(SpoolNotServing):
            s.truncate_wal()
        self.assertEqual((len(self.slept), s.state), (10, "corrupt"))

    def test_only_a_serving_file_is_touched(self) -> None:
        """7.3, 7.4: any other keeps its WAL; one that stops or closes meanwhile ends the call."""
        for name, end in (("failed", lambda s: s.fail_closed("test")), ("closed", SpoolFile.close),
                          ("key_missing", lambda s: s._set_state("key_missing", "test"))):
            for meanwhile in (False, True):
                with self.subTest(name=name, meanwhile=meanwhile):
                    self.clear()
                    self.slept.clear()
                    s, after = self.start(), []
                    self.put(s, "a")
                    s.flush_batch()
                    reader = self.reader()

                    def stop() -> None:
                        reader.execute("ROLLBACK")
                        end(s)
                        after.append(self.files())

                    self.on_wait = stop
                    if not meanwhile:
                        stop()
                    with self.assertRaises(SpoolNotServing):
                        s.truncate_wal()
                    self.assertEqual((len(self.slept), len(after)), (int(meanwhile), 1))
                    self.assertTrue(self.files() == after[0])  # no diff of the bytes
                    self.assertNotIn("wal_not_truncated", [p[0] for p in s.pages])
                    reader.close()
                    s.close()

    def test_the_lock_order(self) -> None:
        """A read in progress is waited for before the writer lock is taken, so it holds up no write."""
        s, seen, real = self.start(), [], threading.Lock()

        class ReadLock:
            def __enter__(self) -> None:
                seen.append((s.stream_guard.locked(), s._writer_lock.locked()))
                real.acquire()

            def __exit__(self, *_) -> None:
                real.release()

        s._read_lock = ReadLock()
        with mock.patch.object(s, "_conn", mock.Mock(wraps=s._conn)) as conn:
            conn.execute.side_effect = lambda sql: (seen.append((real.locked(), s._writer_lock.locked())),
                                                     mock.DEFAULT)[1]
            s.truncate_wal()
        self.assertEqual(seen, [(True, False)] * 2 + [(True, True)] * 3)  # the owner check, then the attempt with both

    def test_the_file_at_the_path_must_be_its_own(self) -> None:
        """Its own connection would not notice: the WAL it empties may belong to a file that is not there any more."""
        s = self.start()
        self.raw().execute("UPDATE owner SET epoch = epoch + 1")
        with self.assertRaises(SpoolNotServing):
            s.truncate_wal()
        self.assertEqual((s.state, s.reason, self.slept), ("fenced", "read_owner_differs", []))
        self.clear()
        s = self.start()
        os.rename(self.db, self.db + ".away")
        with self.assertRaises(SpoolError):
            s.truncate_wal()
        self.assertEqual((len(self.slept), s.state, s.pages[-1]),
                         (10, "serving", ("wal_not_truncated", "tenant: truncate_wal: SQLITE_CANTOPEN")))

    def test_a_file_that_stops_before_the_lock_is_taken(self) -> None:
        s = self.start()
        with mock.patch.object(s, "_read", lambda *_: s.fail_closed("test")), self.assertRaises(SpoolNotServing):
            s.truncate_wal()
        self.assertEqual((s.reason, self.slept), ("test", []))

    def test_not_while_the_file_closes(self) -> None:
        s = self.start()
        with mock.patch.object(s, "_stopping", True), self.assertRaisesRegex(SpoolNotServing, "closing"):
            s.truncate_wal()
        self.assertEqual((self.slept, s.state), ([], "serving"))

    def test_the_real_wait(self) -> None:
        s = self.start()
        with mock.patch.object(s._ledger.mutex, "wait_for") as wait_for:
            self.real_truncate_wait(s, 1.0)
        ended, seconds = wait_for.call_args.args
        self.assertEqual((seconds, ended()), (1.0, False))
        for name, value in (("_stopping", True), ("state", "failed_closed")):
            with mock.patch.object(s, name, value):
                self.assertTrue(ended())


class UnitsTests(Case):
    def test_each_class_of_each_tenant(self) -> None:
        """6.6 with the costs of 1: a record 1, an open row 2 more; `''` is the platform, `'*'` the file."""
        s, preauth = self.start(), self.preauth()
        self.assertEqual(s.units_per_tenant(), {})
        s.write_intent("open", "t1", FIELDS)
        s.write_intent("done", "t2", FIELDS)
        s.write_outcome("done", OK)
        self.refuse(s)
        self.put(s, "a", "t2")
        s.write_aggregate("", TS, TS, {"R": {"over_share": 3}})
        expected = {("t1", "write_through"): 3, ("t2", "write_through"): 2, ("*", "write_through"): 5,
                    ("t1", "security"): 1, ("*", "security"): 1, ("", "band"): 1, ("*", "band"): 1}
        self.assertEqual((s.units_per_tenant(), s.buffered_units()), (expected, {"t2": 1}))
        s.flush_batch()
        expected |= {("t2", "ordinary"): 1, ("*", "ordinary"): 1}
        self.assertEqual((s.units_per_tenant(), s.buffered_units()), (expected, {}))
        self.assertEqual((self.usage(), dict(s._ledger.units)), (expected, expected))
        self.assertEqual(preauth.units_per_tenant(), {})

    def test_a_missing_key_or_a_wrong_cache_is_never_fewer_units(self) -> None:
        """4.4 step 4: then the mirror is empty, and start has checked `usage` but not corrected it."""
        s = self.start()
        self.put(s, "a")
        s.write_intent("open", "t1", FIELDS)
        s.close()
        self.raw().execute("DELETE FROM usage")
        s = self.start(FakeKeys(unloadable=("k1",)))
        self.assertEqual((s.state, dict(s._ledger.units), self.usage()), ("key_missing", {}, {}))
        self.assertEqual(s.units_per_tenant(), {("t1", "ordinary"): 1, ("*", "ordinary"): 1,
                                                ("t1", "write_through"): 3, ("*", "write_through"): 3})

    def test_a_row_that_is_gone_is_damage(self) -> None:
        s = self.start()
        self.fill_file(s, 4)
        self.prune(1)  # as TX5: no damage
        self.assertEqual(s.units_per_tenant()[("*", "ordinary")], 3)
        self.raw().execute("DELETE FROM records WHERE seq = 3")
        with self.assertRaises(SpoolNotServing):
            s.units_per_tenant()
        self.assert_failed_closed(s, "units_per_tenant:seq_not_contiguous_with_checkpoint")


class LateRowsTests(Case):
    def test_none_only_where_there_is_no_late_file(self) -> None:
        """TX10 is not built: a late file cannot be counted, and asking must not create one."""
        s, preauth, late = self.start(), self.preauth(), Path(self.dir, "spool-late.db")
        self.assertEqual((s.late_rows(), late.exists()), (0, False))
        for make in (late.touch, lambda: late.symlink_to("nowhere")):
            make()
            with self.assertRaises(SpoolError):
                s.late_rows()
            self.assertEqual((s.state, preauth.late_rows()), ("serving", 0))  # it holds `tenant` rows only
            late.unlink()
        late.touch()
        s = self.restart(s)
        self.assertEqual(s.reason, "late_file_present")
        self.assertRaises(SpoolError, s.late_rows)

    def test_in_which_states(self) -> None:
        for stop, answers in ((lambda s: s.fail_closed("test"), True), (lambda s: s._stop_writer("corrupt", "t"), True),
                              (lambda s: s._stop_writer("fenced", "t"), False), (SpoolFile.close, False)):
            self.clear()
            s = self.start()
            stop(s)
            with self.subTest(state=s.state):
                if answers:
                    self.assertEqual(s.late_rows(), 0)
                else:
                    self.assertRaises(SpoolNotServing, s.late_rows)
            s.close()

    def test_a_volume_that_is_gone_is_not_none(self) -> None:
        s = self.start()
        s.path = os.path.join(self.dir, "gone", "spool-tenant.db")
        with mock.patch.object(s, "directory", os.path.join(self.dir, "gone")), self.assertRaises(SpoolError):
            s.late_rows()


class FileGoneTests(Case):
    def test_no_rows_come_out_of_a_file_that_is_gone_or_empty(self) -> None:
        """Round 2 of #892. The call fails, and the writer, which keeps the file it opened, goes on without a marker.
        The WAL may hold the only copy of a record: SQLite deletes it when it opens an empty file, also read-only."""
        def move() -> None:
            os.rename(self.db, self.db + ".away")

        calls = {**slice2b6b.CALLS, "truncate_wal": (lambda s: s.truncate_wal(), False)}
        patch = mock.patch.object(ReadCalls, "_truncate_wait", lambda *_: None)
        patch.start()
        self.addCleanup(patch.stop)
        for how, replace in (("gone", move), ("empty", lambda: (move(), Path(self.db).touch())),
                             ("cut", lambda: os.truncate(self.db, 0))):
            for name, (call, _) in calls.items():
                with self.subTest(how=how, call=name):
                    self.clear()
                    s = self.start(store=FakeAuditStore())
                    self.fill_file(s, 2)
                    wal = Path(self.db + "-wal").read_bytes()
                    self.assertIn(b'"audit_id":"r1"', wal)
                    replace()
                    with self.assertRaises(SpoolError) as caught:
                        call(s)
                    self.assertNotIsInstance(caught.exception, SpoolNotServing)
                    self.assertTrue(Path(self.db + "-wal").read_bytes() == wal)  # no diff of the bytes
                    self.assertEqual((s.state, list(Path(self.dir).glob("*.failed"))), ("serving", []))
                    s.close()


class CorruptFileTests(Case):
    def test_a_corrupt_file_can_pass_every_check_of_the_start(self) -> None:
        """Why `fail_closed` marks a corrupt file (README 18, Q-926 (6)): an index entry without its row. If a newer
        SQLite finds it at start, this fails, and the reason for the marker can be looked at again."""
        s = self.start()
        self.fill_file(s, 2)
        s.close()
        conn = self.raw()
        conn.execute("INSERT INTO records SELECT 99, phase, 'ghost', 'ghost', key_id, audit_class, chain, body "
                     "FROM records WHERE seq = 1")
        conn.execute("PRAGMA writable_schema=ON")
        index = conn.execute("SELECT * FROM sqlite_schema WHERE name = 'records_tenant'").fetchone()
        conn.execute("DELETE FROM sqlite_schema WHERE name = 'records_tenant'")
        conn.close()
        conn = self.raw()  # it does not know the index, so the entry stays
        conn.execute("DELETE FROM records WHERE seq = 99")
        conn.execute("PRAGMA writable_schema=ON")
        conn.execute("INSERT INTO sqlite_schema VALUES (?, ?, ?, ?, ?)", index)
        conn.close()
        conn = self.raw()
        self.assertEqual(conn.execute("PRAGMA quick_check").fetchall(), [("ok",)])
        self.assertEqual(self.start().state, "serving")
        with self.assertRaises(sqlite3.DatabaseError) as caught:
            conn.execute("SELECT body FROM records INDEXED BY records_tenant WHERE tenant_id = 'ghost'").fetchall()
        self.assertTrue(is_corrupt(caught.exception))

if __name__ == "__main__":
    unittest.main()
