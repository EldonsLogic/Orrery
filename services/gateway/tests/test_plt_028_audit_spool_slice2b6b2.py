"""PLT-028 slice 2b-6b, second half: the WAL truncation and the last accessors of 6.6 (gateway-audit-spool.md 2.3,
sections 2, 3, 5.4 and 6.6; parts of GLB-T60 and T68), and what a read does when its file is gone.

The numbers are the spec's own literals. Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_checks as checks  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b6b as slice2b6b  # noqa: E402

from gateway.spool import EpochFenced, SpoolCorrupt, SpoolError, SpoolFile, SpoolNotServing  # noqa: E402
from gateway.spool import reads, stops  # noqa: E402
from gateway.spool.reads import ReadCalls  # noqa: E402
from gateway.spool.spool import _under_one_page  # noqa: E402

FIELDS, TS, OK = slice2b6b.FIELDS, slice2b6b.TS, slice2b6b.OK
FakeKeys, FakeAuditStore = slice2b6b.FakeKeys, slice2b6b.FakeAuditStore


class Case(slice2b6b.Case):
    def put_copy_in_place(self) -> None:
        """A copy of the main file renamed over it: the same bytes and owner row, another inode."""
        shutil.copy(self.db, self.db + ".copy")
        os.replace(self.db + ".copy", self.db)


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
        self.assertEqual(pragmas, ["PRAGMA data_version", "PRAGMA busy_timeout=0", "PRAGMA wal_checkpoint(TRUNCATE)",
                                   "PRAGMA busy_timeout=5000", "PRAGMA data_version"] * 11)  # #1180 round 2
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
        self.assertEqual(real.execute("PRAGMA busy_timeout").fetchone(), (5000,))  # restored after an error too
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
        # the owner check, then the attempt with both (with the read of `PRAGMA data_version` after the checkpoint,
        # #1180 round 2; the one before it is carried from the last write since the gap fix)
        self.assertEqual(seen, [(True, False)] * 2 + [(True, True)] * 4)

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
        with self.assertRaises(SpoolCorrupt):  # slice 2b-6d, Q-927 (5): the truncation is a write, and stops at once
            s.truncate_wal()
        self.assertEqual((len(self.slept), s.state, s.pages[-1]), (0, "corrupt", ("corrupt", "main_file_gone")))

    def test_a_copy_in_place_of_the_file_is_not_truncated(self) -> None:
        """Its owner row is the same, but the writer keeps the file it opened: a row that is only in the log would never
        reach the copy. Eldon's change 1 on #893: it is never opened, and the writer stops as `fenced` at once."""
        s = self.start()
        self.fill_file(s, 2)
        self.put_copy_in_place()
        before = self.files()
        with self.assertRaises(EpochFenced):
            s.truncate_wal()
        self.assertTrue(self.files() == before)  # no diff of the bytes
        self.assertEqual((self.slept, s.state, s.reason, s.pages[-1]),
                         ([], "fenced", "main_file_replaced", ("fenced", "main_file_replaced")))
        self.assertNotIn("wal_not_truncated", [p[0] for p in s.pages])

    def test_what_changes_before_the_lock_is_taken(self) -> None:
        """Between the owner check and the checkpoint: a file that stops, one that misses its key, and a main file that
        is cut. The log stays as it is."""
        for change, error, attempts in ((lambda s: s.fail_closed("test"), SpoolNotServing, 0),
                                        (lambda s: s._set_state("key_missing", "test"), SpoolNotServing, 0),
                                        (lambda s: os.truncate(self.db, 1), SpoolCorrupt, 0),  # 2b-6d
                                        (lambda s: self.put_copy_in_place(), EpochFenced, 0)):
            self.clear()
            self.slept.clear()
            s = self.start()
            self.fill_file(s, 2)
            wal = Path(self.db + "-wal").read_bytes()
            with mock.patch.object(s, "_read", lambda *_: change(s)), self.assertRaises(error):
                s.truncate_wal()
            self.assertEqual(len(self.slept), attempts)
            self.assertTrue(Path(self.db + "-wal").read_bytes() == wal)  # no diff of the bytes
            if error is EpochFenced:
                self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
            if error is SpoolCorrupt:
                self.assertEqual((s.state, s.reason), ("corrupt", "main_file_cut"))
            s.close()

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
        self.clear()
        s = self.start()
        self.raw().execute("DELETE FROM checkpoint")
        with self.assertRaises(SpoolNotServing):
            s.units_per_tenant()
        self.assertEqual(s.state, "failed_closed")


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
        late.touch()  # 0644: not one TX10 made (slice 3)
        s = self.restart(s)
        self.assertEqual(s.reason, "late_file_not_ours")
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
        """Round 2 of #892. The call fails, and the writer, which keeps the file it opened, goes on without a marker
        after a read; the truncation is a write and stops it (Eldon's item 29 on #934). The WAL may hold the only copy
        of a record: SQLite deletes it when it opens a main file of 0 or 1 byte, also read-only. One byte under a page
        is refused too."""
        def move() -> None:
            os.rename(self.db, self.db + ".away")

        calls = {**slice2b6b.CALLS, "truncate_wal": (lambda s: s.truncate_wal(), False)}
        patch = mock.patch.object(ReadCalls, "_truncate_wait", lambda *_: None)
        patch.start()
        self.addCleanup(patch.stop)
        for how, replace in (("gone", move), ("empty", lambda: (move(), Path(self.db).touch())),
                             *((size, lambda n=size: os.truncate(self.db, n)) for size in (0, 1, 4095))):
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
                    self.assertTrue(Path(self.db + "-wal").read_bytes() == wal)  # no diff of the bytes
                    self.assertEqual(list(Path(self.dir).glob("*.failed")), [])
                    if name == "truncate_wal":  # slice 2b-6d, Q-927 (5): a write, so the writer stops at once
                        state, reason = {"gone": ("corrupt", "main_file_gone"),  # an empty file is a new inode
                                         "empty": ("fenced", "main_file_replaced")}.get(how,
                                                                                         ("corrupt", "main_file_cut"))
                        self.assertIsInstance(caught.exception, SpoolNotServing)
                        self.assertEqual((s.state, s.reason, Path(self.db + ".corrupt").exists()),
                                         (state, reason, True))  # card 2: a replaced one too
                        self.assertNotIn("main_file_lost", [p[0] for p in s.pages])
                    else:
                        self.assertNotIsInstance(caught.exception, SpoolNotServing)
                        self.assertEqual(s.state, "serving")
                        self.assertEqual([p[0] for p in s.pages].count("main_file_lost"), 1)
                    s.close()

    def test_it_pages_once_until_the_file_is_back(self) -> None:
        s = self.start()
        for _ in range(2):
            os.rename(self.db, self.db + ".away")
            for _ in range(3):
                self.assertRaises(SpoolError, s.units_per_tenant)
            os.rename(self.db + ".away", self.db)
            self.assertEqual(s.units_per_tenant(), {})
        self.assertEqual([p for p in s.pages if p[0] != "spool_created"], [("main_file_lost", "tenant: gone")] * 2)

    def test_a_file_that_cannot_be_looked_at(self) -> None:
        """Any other error of the one `stat` is a `SpoolError` too, so the truncation tries again and pages."""
        s = self.start()
        with mock.patch.object(reads.os, "stat", side_effect=PermissionError), \
                mock.patch.object(ReadCalls, "_truncate_wait", lambda *_: None):
            self.assertRaisesRegex(SpoolError, "PermissionError", s.units_per_tenant)
            self.assertRaisesRegex(SpoolError, "PermissionError", s.truncate_wal)
        self.assertEqual((s.state, s.pages[-1]),
                         ("serving", ("wal_not_truncated", "tenant: the database file: PermissionError")))

    def test_a_start_leaves_the_log_of_a_cut_file_alone(self) -> None:
        """7.3: the file is preserved. A fresh one is never that small: it has its first page before its first row."""
        s = self.start()
        self.assertEqual((os.path.getsize(self.db), s._page_bytes), (4096, 4096))
        s.close()
        for size in (0, 1, 4095):
            with self.subTest(size=size):
                self.clear()
                s = self.start()
                self.fill_file(s, 2)
                wal = Path(self.db + "-wal").read_bytes()
                s.close()
                Path(self.db + "-wal").write_bytes(wal)  # as after a crash
                os.truncate(self.db, size)
                s = self.start()
                self.assertEqual((s.state, s.reason), ("corrupt", "file_under_one_page"))
                s.close()
                self.assertTrue(Path(self.db + "-wal").read_bytes() == wal)  # no diff of the bytes
                self.assertEqual(os.path.getsize(self.db), size)

    def test_a_start_leaves_a_zeroed_header_and_its_log_alone(self) -> None:
        """#893 N1: a page field of 0 in the header leaves the floor of `_under_one_page` at 512, and SQLite opens the
        file from its `-wal`. The page size SQLite then reads stops it as `corrupt` too, and nothing is lost."""
        for size in (512, 600, 4095):
            with self.subTest(size=size):
                self.clear()
                s = self.start()
                self.fill_file(s, 2)
                wal = Path(self.db + "-wal").read_bytes()
                s.close()
                Path(self.db + "-wal").write_bytes(wal)  # as after a crash
                Path(self.db).write_bytes(b"\0" * size)
                self.assertFalse(_under_one_page(self.db))
                s = self.start()
                self.assertEqual((s.state, s.reason), ("corrupt", "file_under_one_page"))
                self.assertNotIn("main_file_lost", [p[0] for p in s.pages])
                s.close()
                self.assertTrue(Path(self.db + "-wal").read_bytes() == wal)  # no diff of the bytes
                self.assertTrue(Path(self.db).read_bytes() == b"\0" * size)

    def test_the_page_size_is_the_files_own(self) -> None:
        """A SQLite that is built with another default must not make a good file look cut."""
        for page in (512, 1024, 65_536):
            path = os.path.join(self.dir, f"{page}.db")
            conn = sqlite3.connect(path, isolation_level=None)
            conn.execute(f"PRAGMA page_size={page}")
            conn.execute("PRAGMA journal_mode=WAL").fetchall()
            self.assertEqual((os.path.getsize(path), _under_one_page(path)), (page, False))
            conn.close()
            os.truncate(path, page - 1)
            self.assertTrue(_under_one_page(path))


class ReplacedFileTests(Case):
    def test_a_copy_in_place_is_never_opened(self) -> None:
        """Eldon's change 1 on #893: SQLite would take the copy for another database on the same `-shm` and cut that
        `-shm` under the writer (SIGBUS, seen on macOS). Every call that opens the file stops the writer as `fenced`
        before the open: one page, the `-wal` as it was, also after `close()`. Card 2 (the last slice): with the
        `.corrupt` marker of a replaced file (reason `main_file_replaced`), never `.failed`."""
        calls = {**slice2b6b.CALLS, "units_per_tenant": (lambda s: s.units_per_tenant(), True),
                 "truncate_wal": (lambda s: s.truncate_wal(), False),
                 "step7": (lambda s: self.assertIs(s._step7("serving"), True), False)}
        for name, (call, _) in calls.items():
            with self.subTest(call=name):
                self.clear()
                s = self.start(store=FakeAuditStore())
                self.fill_file(s, 2)
                wal = Path(self.db + "-wal").read_bytes()
                self.put_copy_in_place()
                pages = len(s.pages)
                with mock.patch.object(reads.sqlite3, "connect", side_effect=AssertionError("the copy was opened")), \
                        mock.patch.object(ReadCalls, "_truncate_wait", lambda *_: self.fail("retried")):
                    for error in (EpochFenced, SpoolNotServing):  # and again: no second page
                        call(s) if name == "step7" else self.assertRaises(error, call, s)
                self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
                self.assertEqual(s.pages[pages:], [("fenced", "main_file_replaced")])
                s.close()
                self.assertEqual(s.pages[pages + 1:], [])  # the marker was written at the stop: no page at close
                self.assertEqual(list(Path(self.dir).glob("*.failed")), [])
                marker = json.loads(Path(self.db + ".corrupt").read_text(encoding="utf-8"))
                self.assertEqual(marker["reason"], "main_file_replaced")
                self.assertTrue(Path(self.db + "-wal").read_bytes() == wal)  # no diff of the bytes


class CloseTests(Case):
    def test_the_wal_stays_if_the_file_at_the_path_is_not_the_one_opened(self) -> None:
        """Eldon's change 2 (b) on #893: a checkpoint would empty the `-wal` into the file that has no name any more. In
        his probe 810 records became 10. With the `-wal` kept, every record stays on disk. Card 2 (the last slice): the
        next start refuses the copy too (`.corrupt`), so a person decides; once the marker is removed it serves."""
        for how in ("replaced", "gone"):
            with self.subTest(how=how):
                self.clear()
                s = self.start()
                self.fill_file(s, 3)
                records = self.rows("SELECT seq, body FROM records")
                wal = Path(self.db + "-wal").read_bytes()
                self.assertIn(b'"audit_id":"r2"', wal)  # only in the log
                self.put_copy_in_place() if how == "replaced" else os.rename(self.db, self.db + ".away")
                pages = len(s.pages)
                s.close()
                stop = ("fenced", "main_file_replaced") if how == "replaced" else ("corrupt", "main_file_gone")  # 2b-6d
                lost = ("main_file_lost", f"tenant: {how}; the -wal is left as it is")
                self.assertEqual(s.pages[pages:], [stop, lost])
                self.assertTrue(Path(self.db + "-wal").read_bytes() == wal)  # no diff of the bytes
                s = self.start()  # the `.corrupt` marker, before the `-wal` without its file is seen
                self.assertEqual((s.state, s.reason), ("corrupt", "corrupt_marker_present"))
                s.close()
                if how == "replaced":  # card 2: the records are all there for the person who removes the marker
                    os.unlink(self.db + ".corrupt")
                    s = self.start()
                    self.assertEqual((s.state, self.rows("SELECT seq, body FROM records")), ("serving", records))
                    s.close()

    def test_a_file_that_goes_during_the_checkpoint_is_paged(self) -> None:
        """It cannot be saved, but it is not silent."""
        s = self.start()
        self.fill_file(s, 1)
        real, answers = SpoolFile._main_file_now, []

        def check(self_):
            answers.append(real(self_))
            if len(answers) == 2:
                return "gone"
            return answers[-1]

        with mock.patch.object(SpoolFile, "_main_file_now", check):
            s.close()
        self.assertEqual(s.pages[-1], ("main_file_lost", "tenant: gone during the checkpoint, so the -wal may be in a "
                                                         "file without a name"))

    def test_a_marker_that_failed_is_tried_once_more_in_each_state(self) -> None:
        """Eldon's change 2 (a) on #893: once more by `close()`, with the file lock still held, without a running
        flusher; never in a fenced file, which may be another writer's. Only a serving file is checkpointed."""
        missing = FakeKeys(unloadable=("k1",))
        stop, failed, corrupt = ".wt_stopped.store_mismatch", ".failed", ".corrupt"
        cases = (  # state, keys, before, call, marker, restart state and reasons
            ("serving", None, None, lambda s: s.stop_write_through("store_mismatch"), stop, "serving",
             ("store_mismatch",)),
            ("key_missing", missing, None, lambda s: s.stop_write_through("store_mismatch"), stop, "serving",
             ("store_mismatch",)),
            ("failed_closed", None, None, lambda s: s.fail_closed("test"), failed, "failed_closed", ()),
            ("corrupt", None, "corrupt", lambda s: s.fail_closed("test"), corrupt, "corrupt", ()),
            ("fenced", None, None, lambda s: (s.stop_write_through("store_mismatch"), s._stop_writer("fenced", "test")),
             stop, "serving", ()))
        for state, keys, before, call, suffix, restart, reasons in cases:
            for still_failing in (False, True):
                with self.subTest(state=state, still_failing=still_failing):
                    self.clear()
                    self.start().close()
                    s = self.start(keys)
                    self.fill_file(s, 1) if keys is None else None
                    if before:
                        s._stop_writer(before, "test")
                    tried, real_open = [], stops.os.open

                    def open_(path, *args, failing=True, **kw):
                        if str(path).endswith(suffix):
                            tried.append(path)
                            if failing:
                                raise OSError("read-only")
                        return real_open(path, *args, **kw)

                    with mock.patch.object(stops.os, "open", open_):
                        call(s)
                    self.assertEqual((s.state, len(tried)), (state, 1))
                    wal, pages = Path(self.db + "-wal").read_bytes(), len(s.pages)
                    with mock.patch.object(stops.os, "open", lambda *a, **kw: open_(*a, failing=still_failing, **kw)):
                        s.close()
                    written = state != "fenced" and not still_failing
                    self.assertEqual((len(tried), Path(self.db + suffix).exists()), (1 + (state != "fenced"), written))
                    reason = s._ledger.unwritten_markers.get(suffix)
                    paged = [("marker_unwritten_at_close", f"tenant: {suffix[1:]}: {reason}")] \
                        if state != "fenced" and still_failing else []
                    self.assertEqual(s.pages[pages:], paged)
                    self.assertEqual(Path(self.db + "-wal").read_bytes() == b"", state == "serving")  # checkpointed
                    if state != "serving":
                        self.assertTrue(Path(self.db + "-wal").read_bytes() == wal)  # no diff of the bytes
                    if not still_failing:
                        s = self.start()
                        self.assertEqual((s.state, s.stop_reasons()), (restart, reasons))
                        s.close()


class CorruptFileTests(Case):
    def test_an_index_entry_without_its_row(self) -> None:
        """Why `fail_closed` marks a corrupt file (README 18, Q-926 (6)). Whether the start finds it depends on SQLite:
        the `quick_check` of 3.45.1 does not, that of 3.50.4 does. Either way it stops the file: at the start, or at the
        first read through the index."""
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
        found = self.raw().execute("PRAGMA quick_check").fetchall() != [("ok",)]
        s = self.start()
        if found:  # not a skip: this is then the safe result
            self.assertEqual((s.state, s.reason), ("corrupt", "quick_check"))
            return
        self.assertEqual(s.state, "serving")
        with self.assertRaises(SpoolNotServing):
            s._read("test", lambda conn: conn.execute(
                "SELECT body FROM records INDEXED BY records_tenant WHERE tenant_id = 'ghost'").fetchall())
        self.assertEqual(s.state, "corrupt")


if __name__ == "__main__":
    unittest.main()
