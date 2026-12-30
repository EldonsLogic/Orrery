"""PLT-028 slice 2b-6b: the read calls of section 6 and `fail_closed` (gateway-audit-spool.md 2.3, sections 1,
4.5, 5.4, 6.2 and 6.4 to 6.6; parts of GLB-T60 and T74).

The numbers are the spec's own literals. Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

from collections import deque
import json
from pathlib import Path
import sqlite3
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b5 as step7  # noqa: E402

from gateway.spool import PlatformOperator, RecordRefused, SpoolError, SpoolFile, SpoolNotServing  # noqa: E402
from gateway.spool import constants, reads, stops  # noqa: E402

FIELDS, TS, OK, WAIT = base.INTENT_FIELDS, base.TS, {"status": 200}, step7.WAIT
FakeKeys, FakeAuditStore, at = base.FakeKeys, step7.FakeAuditStore, step7.slice2b4.at
CALLS = {  # every read call, and the state besides `serving` in which it answers
    "local_snapshot": (lambda s: s.local_snapshot(), False), "read_batch": (lambda s: s.read_batch(0), False),
    "key_dependents": (lambda s: s.key_dependents("k1"), True),
    "oldest_unforwarded_ts": (lambda s: s.oldest_unforwarded_ts(), True),
    "units_per_tenant": (lambda s: s.units_per_tenant(), True)}


class Case(step7.Case):
    def fill_file(self, s: SpoolFile, count: int, **fields) -> None:
        for i in range(count):
            s.buffer_record(f"r{i}", f"t{i % 2 + 1}", dict(FIELDS, **fields), OK)
            if i % 256 == 255:  # Q-913 (a): one tenant holds at most 204 places of the buffer
                s.flush_batch()
        while s.flush_batch():
            pass

    def prune(self, through: int) -> None:
        """TX5 is not built: prune by hand, as it would, with `secure_delete` on (1)."""
        conn, chain = self.raw(), self.chains()[through]
        conn.execute("PRAGMA secure_delete=ON").fetchall()
        conn.execute("DELETE FROM records WHERE seq <= ?", (through,))
        conn.execute("UPDATE checkpoint SET pruned_through = ?, pruned_chain = ?", (through, chain))

    def in_thread(self, call):
        """The result of `call` in another thread, or a failure if it does not end: something it waits for is held."""
        results, done = [], threading.Event()

        def run() -> None:
            try:
                results.append(call())
            except Exception as exc:  # noqa: BLE001
                results.append(exc)
            done.set()

        threading.Thread(target=run, daemon=True).start()
        self.assertTrue(done.wait(WAIT), "the call waits for a lock")
        return results[0]

    def during(self, s: SpoolFile, event):
        """`event()` happens inside the next read transactions, after the rows were read."""
        real = s._read_connection

        @reads.contextmanager
        def connection():
            with real() as conn:
                yield conn
                event()

        return mock.patch.object(s, "_read_connection", connection)


class ReadBatchTests(Case):
    def test_rows_in_seq_order_up_to_500(self) -> None:
        """6.4: 501 rows are one batch of 500 and one of 1, as they are stored; a smaller batch can be asked for."""
        s = self.start(store=FakeAuditStore())
        self.fill_file(s, 501)
        stored = [tuple(r[n] for n in reads.SpoolRecord._fields) for r in self.records()]
        self.assertEqual([len(stored), stored[0][:6]], [501, (1, "outcome", "r0", "t1", "k1", "ordinary")])
        self.assertEqual(s.read_batch(0), stored[:500])
        self.assertEqual(s.read_batch(500), stored[500:])
        self.assertEqual(s.read_batch(501), [])
        self.assertEqual(s.read_batch(7, 1), stored[7:8])

    def test_up_to_1_mib_of_bodies(self) -> None:
        """The last body that fits exactly is in, with one byte less it is not."""
        s = self.start(store=FakeAuditStore())
        self.fill_file(s, 300, idempotency_key="i" * 200, route="r" * 3_300)
        sizes = [len(r["body"]) for r in self.records()]
        self.assertGreater(sum(sizes), 1_048_576)
        batch = s.read_batch(0)
        self.assertLessEqual(sum(sizes[:len(batch)]), 1_048_576)
        self.assertGreater(sum(sizes[:len(batch) + 1]), 1_048_576)
        three = sum(sizes[:3])
        self.assertEqual([len(s.read_batch(0, max_bytes=n)) for n in (three, three - 1, 4_096)], [3, 2, 1])

    def test_what_may_be_asked(self) -> None:
        """A cursor before the pruned rows or after the head would skip rows or wait for ever; no batch is larger."""
        s = self.start()
        self.fill_file(s, 5)
        s.close()
        chain = self.chains()
        self.prune(2)
        s = self.start(store=FakeAuditStore(at(2, chain[2], 2, chain[2])))
        self.assertEqual([r.seq for r in s.read_batch(2)], [3, 4, 5])
        self.assertEqual(s.read_batch(5), [])
        for args in ((1,), (6,), (-1,), (2**63,), (True,), ("2",), (None,), (2, 0), (2, 501), (2, True), (2, "5"),
                     (2, 500, 4_095), (2, 500, 1_048_577), (2, 500, 5_000.0)):
            with self.subTest(args=args), self.assertRaises(RecordRefused):
                s.read_batch(*args)
        self.assertEqual(s.state, "serving")

    def test_a_hole_is_damage(self) -> None:
        """Step 4 saw every row, and TX5 deletes only from the start, with `pruned_through`: a row that is missing after
        it was lost. In the middle, at the start, and at the end, where the batch would only be shorter."""
        for gone, args in ((3, (0,)), (1, (0,)), (5, (0,)), (5, (4,)), (3, (0, 3)), (3, (2, 1))):
            with self.subTest(gone=gone, args=args):
                self.clear()
                s = self.start(store=FakeAuditStore())
                self.fill_file(s, 5)
                self.raw().execute("DELETE FROM records WHERE seq = ?", (gone,))
                self.assertEqual(len(s.read_batch(0, 2)) if gone > 2 else 2, 2)  # not reached yet
                with self.assertRaises(SpoolNotServing):
                    s.read_batch(*args)
                self.assert_failed_closed(s, "read_batch:seq_not_contiguous_with_checkpoint")
                s.close()

    def test_columns_that_differ_from_the_body_are_damage(self) -> None:
        """1, 4.4 step 4, without a key: PLT-032 routes by the columns, so a changed one must never leave here. A row
        past the batch is checked when it is asked for."""
        for change, failed in (("tenant_id = 't9'", "record_binding:2:tenant_id"),
                               ("audit_class = 'security'", "record_binding:2:audit_class"),
                               ("body = CAST('not json' AS BLOB)", "record_body_not_canonical:2"),
                               ("body = CAST(replace(CAST(body AS TEXT), 'gw-', 'gx-') AS BLOB)",
                                "record_binding:2:instance_or_stream")):
            with self.subTest(change=change):
                self.clear()
                s = self.start(store=FakeAuditStore())
                self.fill_file(s, 3)
                self.raw().execute(f"UPDATE records SET {change} WHERE seq = 2")
                self.assertEqual(len(s.read_batch(0, 1)), 1)
                with self.assertRaises(SpoolNotServing):
                    s.read_batch(0)
                self.assert_failed_closed(s, f"read_batch:{failed}")
                s.close()

    def test_only_while_the_file_may_forward(self) -> None:
        """4.4, 4.8: not before steps 5 and 7, not after a mismatch, and not if one comes during the read."""
        s = self.start()
        self.put(s, "a")
        s.flush_batch()
        with self.assertRaises(SpoolNotServing):
            s.read_batch(0)
        s.close()
        s = self.start(store=FakeAuditStore(held=[step7.held("lost")]))
        self.assertEqual((s.stop_reasons(), len(s.read_batch(0))), (("intents_missing",), 1))
        with self.during(s, lambda: s.stop_write_through("store_mismatch")), self.assertRaises(SpoolNotServing):
            s.read_batch(0)
        with mock.patch.object(s, "_read_connection") as connection, self.assertRaises(SpoolNotServing):
            s.read_batch(0)
        connection.assert_not_called()
        self.assertEqual(s.local_snapshot().head_seq, 1)  # 4.7 may still be compared


class EveryReadTests(Case):
    def test_no_read_waits_for_a_write_or_takes_the_guard(self) -> None:
        """5.4, 6.1. And it sees only what is committed."""
        s, seen = self.start(store=FakeAuditStore()), []

        def hook(point: str) -> None:
            if point == "tx12.before_commit":
                seen.extend(self.in_thread(lambda c=call: c(s)) for call, _ in CALLS.values())

        s._hook = hook
        self.refuse(s, "one")
        before = seen[:]
        with s.stream_guard, s._writer_lock:
            after = [self.in_thread(lambda c=call: c(s)) for call, _ in CALLS.values()]
        self.assertEqual([before[0].head_seq, before[1], *before[2:]], [0, [], 1, None, {}])
        self.assertEqual([after[0].head_seq, len(after[1]), *after[2:]], [1, 1, 2, TS,
                         {("t1", "security"): 1, ("*", "security"): 1}])
        self.assertEqual(after[0].chain_at, {1: self.chains()[1]})

    def test_in_which_states(self) -> None:
        """A missing key stops nothing that only counts. A file that failed, also during the read, answers nothing."""
        for name, (call, counts) in CALLS.items():
            with self.subTest(call=name):
                self.clear()
                s = self.start(store=FakeAuditStore())
                self.put(s, "a")
                s.flush_batch()
                s.close()
                s = self.start(FakeKeys(unloadable=("k1",)), store=FakeAuditStore())
                self.assertEqual(s.state, "key_missing")
                if counts:
                    self.assertTrue(call(s))
                else:
                    self.assertRaises(SpoolNotServing, call, s)
                s.close()
                self.assertRaises(SpoolNotServing, call, s)
                s = self.start(store=FakeAuditStore())
                with self.during(s, lambda: s.fail_closed("test")):
                    self.assertRaises(SpoolNotServing, call, s)
                self.assertEqual((s.state, s.reason), ("failed_closed", "test"))
                self.assertRaises(SpoolNotServing, call, s)

    def test_a_damaged_file_stops_and_any_other_error_does_not(self) -> None:
        """7.3, 7.4: as in step 7. The call raises in every case."""
        def raises(error):
            def event() -> None:
                raise error
            return event

        for error, state in ((slice2a.IOERR, "serving"), (slice2a.CORRUPT, "corrupt"),
                             (reads._Fail("text_not_utf8"), "failed_closed")):
            for name, (call, _) in CALLS.items():
                with self.subTest(state=state, call=name):
                    self.clear()
                    s = self.start(store=FakeAuditStore())
                    with self.during(s, raises(error)), self.assertRaises(SpoolError):
                        call(s)
                    self.assertEqual(s.state, state)
                    if state == "failed_closed":
                        self.assertEqual(s.reason, f"{name}:text_not_utf8")
                    s.close()

    def test_text_that_is_not_utf8_stops_the_file(self) -> None:
        """A real damaged row, not a raised error: 7.4, and the marker names the check."""
        s = self.start(store=FakeAuditStore())
        self.fill_file(s, 1)
        self.raw().execute("UPDATE records SET tenant_id = CAST(x'ff' AS TEXT)")
        with self.assertRaises(SpoolNotServing):
            s.read_batch(0)
        self.assert_failed_closed(s, "read_batch:text_not_utf8")
        self.assertEqual(json.loads(Path(self.db + ".failed").read_text())["reason"], "read_batch:text_not_utf8")

    def test_the_file_of_another_writer_is_not_read(self) -> None:
        """A read opens by path: instance, stream and epoch are compared. No marker: it would stop that file's owner."""
        for change in ("instance_id = 'gw-OTHER'", "stream = 'preauth'", "epoch = epoch + 1"):
            for name, (call, _) in CALLS.items():
                with self.subTest(change=change, call=name):
                    self.clear()
                    s = self.start(store=FakeAuditStore())
                    self.fill_file(s, 2)
                    self.raw().execute(f"UPDATE owner SET {change}")
                    self.assertRaises(SpoolNotServing, call, s)
                    self.assertEqual((s.state, s.reason), ("fenced", "read_owner_differs"))
                    self.assertFalse(Path(self.db + ".failed").exists())
                    s.close()

    def test_a_missing_checkpoint_row_stops_the_file(self) -> None:
        """As in step 4: else `key_dependents` answers 0 for the active key, two calls raise `TypeError` and step 7
        passes. Every read call and step 7, also under `key_missing` where a call answers there."""
        steps = dict(CALLS, step7=(lambda s: self.assertIs(s._step7("serving"), True), False))
        for name, (call, counts) in steps.items():
            for keys in (None, FakeKeys(unloadable=("k1",))) if counts else (None,):
                with self.subTest(call=name, key_missing=keys is not None):
                    self.clear()
                    s = self.start(store=FakeAuditStore())
                    self.fill_file(s, 2)
                    if keys is not None:
                        s.close()
                        s = self.start(keys, store=FakeAuditStore())
                        self.assertEqual(s.state, "key_missing")
                    self.raw().execute("DELETE FROM checkpoint")
                    if name == "step7":
                        call(s)
                    else:
                        self.assertRaises(SpoolNotServing, call, s)
                    self.assert_failed_closed(s, f"{name}:checkpoint_missing")
                    s.close()

    def test_after_close_nothing_is_stopped(self) -> None:
        """`close()` during the read: a marker written now would stop the next owner. A closed `key_missing` file keeps
        that state, so the state alone does not tell."""
        def damaged(s: SpoolFile) -> None:
            s.close()
            raise reads._Fail("text_not_utf8")

        def swapped(s: SpoolFile) -> None:
            with mock.patch.object(s, "epoch", 99):
                s._check_owner(self.raw())

        self.start().close()
        for event, state in ((damaged, "key_missing"), (lambda s: (s.close(), swapped(s)), "key_missing")):
            s = self.start(FakeKeys(unloadable=("k1",)))
            pages = len(s.pages)
            with self.during(s, lambda: event(s)), self.assertRaises(SpoolNotServing):
                s.key_dependents("k1")
            self.assertEqual((s.state, len(s.pages), Path(self.db + ".failed").exists()), (state, pages, False))

    def test_one_transaction_with_every_pragma(self) -> None:
        """6.2, 6.4: a row that is committed between two statements of one read is not seen. Section 1: the pragmas."""
        s, seen = self.start(), []

        def read(conn: sqlite3.Connection) -> None:
            seen.extend(conn.execute(f"PRAGMA {name}").fetchone()[0] for name, _, _ in constants.PRAGMAS)
            seen.append(conn.execute("SELECT count(*) FROM records").fetchone()[0])
            self.refuse(s, "between")
            seen.append(conn.execute("SELECT count(*) FROM records").fetchone()[0])

        s._read("test", read)
        self.assertEqual(seen, [expected for _, _, expected in constants.PRAGMAS] + [0, 0])
        self.assertEqual(len(self.records()), 1)

    def test_one_read_only_connection_that_leaves_a_failed_file_alone(self) -> None:
        """1, 7.4: one at a time, closed at the end also on an error."""
        s, seen = self.start(store=FakeAuditStore()), []
        self.put(s, "a")
        s.flush_batch()

        def read(conn: sqlite3.Connection):
            self.assertTrue(s._read_lock.locked())
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM records")
            seen.append(conn)
            s.fail_closed("test")
            seen.append((Path(self.db).read_bytes(), Path(self.db + "-wal").read_bytes()))

        with mock.patch.object(reads, "read_snapshot", read), self.assertRaises(SpoolNotServing):
            s.local_snapshot()
        self.assertFalse(s._read_lock.locked())
        self.assertEqual((Path(self.db).read_bytes(), Path(self.db + "-wal").read_bytes()), seen[1])
        with self.assertRaises(sqlite3.ProgrammingError):  # closed
            seen[0].execute("SELECT 1")


class AccessorTests(Case):
    def test_key_dependents(self) -> None:
        """GLB-T75, the live half only (4.5): rows of `records` and `open_intents`, and 1 for the active key. Per
        file; with a late file beside it, it raises, never 0. The probe over every volume is not here."""
        s, preauth = self.start(), self.preauth()
        self.assertEqual((s.key_dependents("k1"), s.key_dependents("k2")), (1, 0))
        s.write_intent("a", "t1", FIELDS)
        self.assertEqual(s.key_dependents("k1"), 3)
        s.rotate_key("k2")  # its record is under the old key
        self.assertEqual((s.key_dependents("k1"), s.key_dependents("k2")), (3, 1))
        s.write_outcome("a", OK)
        self.assertEqual((s.key_dependents("k1"), s.key_dependents("k2")), (2, 2))
        self.assertEqual((preauth.key_dependents("k1"), preauth.key_dependents("k2")), (1, 0))
        for bad in ("", None, 7, "k" * 65, "\ud800"):
            with self.subTest(bad=bad), self.assertRaises(RecordRefused):
                s.key_dependents(bad)
        Path(self.dir, "spool-late.db").touch()  # its rows count too, and nothing here can count them
        with self.assertRaises(SpoolError):
            s.key_dependents("k2")
        self.assertEqual((s.state, preauth.key_dependents("k1")), ("serving", 1))

    def test_oldest_unforwarded_ts(self) -> None:
        """6.6: the smallest one, though a record that waited in the buffer has a later `seq`."""
        s, now = self.start(), [TS]
        s._clock = lambda: now[0]
        self.assertIsNone(s.oldest_unforwarded_ts())
        for minute, record in ((5, lambda: self.put(s, "a")), (9, lambda: self.refuse(s))):
            now[0] = f"2026-12-17T00:0{minute}:00.000Z"
            record()
        self.assertEqual([r["phase"] for r in self.records()], ["outcome"])  # only the second is in the file
        self.assertEqual(s.oldest_unforwarded_ts(), "2026-12-17T00:05:00.000Z")
        s.flush_batch()
        self.assertEqual([json.loads(r["body"])["ts"][14:16] for r in self.records()], ["09", "05"])
        self.assertEqual(s.oldest_unforwarded_ts(), "2026-12-17T00:05:00.000Z")
        now[0] = "2026-12-17T00:01:00.000Z"
        self.put(s, "b")
        real = s._read

        def read(*args, **kw):
            result = real(*args, **kw)
            s.flush_batch()  # after the file was read: only the buffer, if it was looked at before, has the record
            return result

        with mock.patch.object(s, "_read", read):
            self.assertEqual(s.oldest_unforwarded_ts(), now[0])
        self.assertEqual((len(self.records()), len(s._ledger.buffer)), (3, 0))

    def test_every_kind_of_record_has_a_ts(self) -> None:
        """Else the check below would stop a good file: TX1, TX2, TX3, TX4, TX6, TX7, TX9, TX11 and TX12."""
        s = self.start()
        s.write_intent("open", "t1", FIELDS)
        s.close()
        s = self.start(store=FakeAuditStore(held=[step7.held("lost")]), platform_stream=lambda *_: None)  # TX6
        s.reconcile_missing(["lost"], operator=PlatformOperator("op", True, True), reference="INC-1")
        self.get(self.ended7)
        self.assertEqual(s.stop_reasons(), ())
        s.write_intent("w", "t1", FIELDS)
        s.write_outcome("w", OK)
        s.write_read_outcome("read", "t1", FIELDS, OK)
        s.write_aggregate("t1", TS, TS, {"R": {"over_share": 3}})
        self.refuse(s)
        self.put(s, "a")
        s.flush_batch()
        s.rotate_key("k2")
        kinds = {(r["phase"], r["audit_class"]) for r in self.records()}
        self.assertEqual(kinds, {("intent", "write_through"), ("outcome", "write_through"), ("outcome", "security"),
                                 ("outcome", "ordinary"), ("reconcile", "write_through"), ("aggregate", "band"),
                                 ("key_rotation", "band")})
        self.assertEqual((s.oldest_unforwarded_ts(), s.state), (TS, "serving"))
        self.assertEqual(len(s.read_batch(0)), len(self.records()))

    def test_rows_without_a_ts_are_never_nothing_waiting(self) -> None:
        for sql in ("UPDATE records SET body = CAST('{}' AS BLOB)", "DELETE FROM records",
                    "UPDATE records SET body = CAST('{\"ts\":7}' AS BLOB) WHERE seq = 2",
                    "UPDATE records SET body = CAST('not json' AS BLOB) WHERE seq = 2"):
            with self.subTest(sql=sql):
                self.clear()
                s = self.start()
                self.fill_file(s, 2)
                self.raw().execute(sql)
                with self.assertRaises(SpoolNotServing):
                    s.oldest_unforwarded_ts()
                self.assert_failed_closed(s, "oldest_unforwarded_ts:rows_or_ts_missing")
                s.close()
        self.clear()
        s = self.start()
        self.fill_file(s, 3)
        self.prune(3)  # as TX5: nothing waits, and that is no hole
        self.assertIsNone(s.oldest_unforwarded_ts())


class FailClosedTests(Case):
    def test_the_marker_is_there_before_it_returns(self) -> None:
        """6.5, from `serving` and from `key_missing`: not ready, and the next start stays failed."""
        for keys in (FakeKeys(), FakeKeys(unloadable=("k1",))):
            self.clear()
            self.start().close()
            s = self.start(keys)
            s.fail_closed("receipt_chain")
            self.assert_failed_closed(s, "receipt_chain")
            self.assertEqual(json.loads(Path(self.db + ".failed").read_text()), {"reason": "receipt_chain", "time": TS})
            self.assertIn(("failed_closed", "receipt_chain"), s.pages)
            s.fail_closed("again")
            self.assertEqual((s.state, s.reason), ("failed_closed", "receipt_chain"))
            self.assertIn(("fail_closed_after_stop", "tenant: failed_closed: again"), s.pages)
            s.close()
            self.assertEqual(self.start().state, "failed_closed")

    def test_it_waits_for_the_write_in_progress_and_stops_the_next(self) -> None:
        """GLB-T74: the flag changes under the writer lock; a write that began before it is whole."""
        s, threads, queued = self.start(), [], threading.Event()

        class Waiters(deque):
            def append(self, turn) -> None:
                super().append(turn)
                queued.set()

        s._writer_lock._waiters = Waiters()

        def hook(point: str) -> None:
            if point == "tx1.before_commit":
                threads.append(threading.Thread(target=s.fail_closed, args=("test",)))
                threads[0].start()
                self.assertTrue(queued.wait(WAIT))
                self.assertEqual(s.state, "serving")

        s._hook = hook
        s.write_intent("a", "t1", FIELDS)
        threads[0].join(WAIT)
        self.assert_failed_closed(s, "test")
        self.assertEqual([r["audit_id"] for r in self.records()], ["a"])

    def test_no_reason_is_bad_enough_to_go_on(self) -> None:
        for reason, kept in (("r" * 254, True), ("r" * 255, False), ("", False), (None, False), (object(), False),
                             ("\ud800", False)):
            with self.subTest(reason=str(reason)[:9]):
                self.clear()
                s = self.start()
                s.fail_closed(reason)
                self.assert_failed_closed(s, reason if kept else "-malformed-")
                self.assertEqual(json.loads(Path(self.db + ".failed").read_text())["reason"], s.reason)
                s.close()

    def test_a_file_that_already_stopped(self) -> None:
        """7.3: a corrupt one stays corrupt, also at the next start, where `quick_check` finds nothing here; `.failed`
        would send it to the exit that destroys it (7.4). One that this writer no longer owns gets no marker: it would
        stop the next owner."""
        s = self.start()
        s._stop_writer("corrupt", "test")
        s.fail_closed("late")
        self.assertEqual((s.state, s.reason, Path(self.db + ".failed").exists()), ("corrupt", "test", False))
        self.assertEqual(json.loads(Path(self.db + ".corrupt").read_text()), {"reason": "late", "time": TS})
        self.assertIn(("fail_closed_after_stop", "tenant: corrupt: late"), s.pages)
        for _ in range(2):
            s.close()
            kept = Path(self.db).read_bytes()
            s = self.start()
            self.assertEqual((s.state, s.reason, s.ready), ("corrupt", "corrupt_marker_present", False))
            self.assertEqual(Path(self.db).read_bytes(), kept)
            s.fail_closed("again")
            self.assertFalse(Path(self.db + ".failed").exists())
        Path(self.db + ".failed").touch()  # with both, the one that keeps the file wins
        s.close()
        self.assertEqual(self.start().state, "corrupt")
        for end in (SpoolFile.close, lambda s: s._stop_writer("fenced", "test"),
                    lambda s: (s._stop_writer("corrupt", "test"), s.close())):
            s.close()
            self.clear()
            s = self.start()
            end(s)
            state = s.state
            with self.assertRaises(SpoolNotServing):
                s.fail_closed("late")
            self.assertEqual((s.state, Path(self.db + ".failed").exists()), (state, False))

    def test_the_file_of_another_instance_gets_no_marker(self) -> None:
        """It is refused now and at each start with this id, and serves its owner again."""
        self.start().close()
        s = self.start(instance_id="gw-OTHER")
        self.assertEqual((s.state, s.reason), ("corrupt", "owner_instance_or_stream"))
        with self.assertRaises(SpoolNotServing):
            s.fail_closed("late")
        self.assertEqual((s.state, s.ready, s._ledger.unwritten_markers), ("corrupt", False, {}))
        self.assertIn(("fail_closed_after_stop", "tenant: corrupt: late"), s.pages)
        s.close()
        self.assertEqual(self.start(instance_id="gw-OTHER").state, "corrupt")
        self.spools[-1].close()
        self.assertEqual(self.start().state, "serving")

    def test_a_marker_that_fails_once_is_retried_by_the_running_flusher(self) -> None:
        """6.5, review M1: also in a file that had stopped before, where the flusher has nothing left to flush. The real
        thread, and only the first open of the marker fails."""
        missing = FakeKeys(unloadable=("k1",))
        cases = (  # keys, what stopped the file before, the call, its marker, the state and reasons after a restart
            (missing, None, lambda s: s.fail_closed("test"), ".failed", "failed_closed", ()),
            (missing, None, lambda s: s.stop_write_through("store_mismatch"), ".wt_stopped.store_mismatch", "serving",
             ("store_mismatch",)),
            (None, "corrupt", lambda s: s.fail_closed("test"), ".corrupt", "corrupt", ()),
            (None, "failed_closed", lambda s: s.fail_closed("test"), ".failed", "failed_closed", ()))
        for keys, stopped, call, suffix, state, reasons in cases:
            with self.subTest(suffix=suffix, stopped=stopped):
                self.clear()
                self.start().close()
                s = self.start(keys)
                if stopped:
                    s._stop_writer(stopped, "test")
                idle, opened, real_wait, real_open = threading.Event(), [], s._flusher_wait, stops.os.open

                def wait(delay: float, failing: bool) -> bool:
                    if failing:  # it has found the file stopped
                        idle.set()
                    return real_wait(delay, failing)

                def open_(path, *args, **kw):
                    if str(path).endswith(suffix):
                        opened.append(stops.time.monotonic())
                        if len(opened) == 1:
                            raise OSError("read-only")
                    return real_open(path, *args, **kw)

                s._flusher_wait = wait
                with mock.patch.object(stops, "MARKER_RETRY_SECONDS", 0.5):
                    s.start_flusher()
                    self.assertTrue(idle.wait(WAIT))
                    written = threading.Event()
                    real_sync = s._sync_directory
                    s._sync_directory = lambda: (real_sync(), written.set())
                    with mock.patch.object(stops.os, "open", open_):
                        call(s)
                        self.assertEqual((s.ready, Path(self.db + suffix).exists()), (False, False))
                        self.assertTrue(written.wait(WAIT), "no retry")
                    s.close()
                self.assertFalse(s._flusher.is_alive())
                self.assertEqual((len(opened), s._ledger.unwritten_markers), (2, {}))
                self.assertGreaterEqual(opened[1] - opened[0], 0.5)
                s = self.start()
                self.assertEqual((s.state, s.stop_reasons()), (state, reasons))
                s.close()

    def test_the_retry_comes_5_seconds_after_the_failure(self) -> None:
        """Not at the next turn of a 5 s wait that had begun before it: that could be 10 s."""
        s = self.start()
        with mock.patch.object(stops, "_monotonic", lambda: 103.0):
            self.assertEqual(s._marker_wait(), 5.0)
            s._ledger.unwritten_markers[".failed"] = "test"
            for tried, expected in ((103.0, 5.0), (100.0, 2.0), (90.0, 0.0)):
                s._marker_tried_at = tried
                self.assertEqual(s._marker_wait(), expected)
        s._ledger.unwritten_markers.clear()

    def test_while_flushes_fail_the_retry_still_comes_5_seconds_after_the_last(self) -> None:
        """Eldon's change 2 on #892: the backoff of a failing flush (up to 5 s) must not add to the 5 s of a marker,
        which could make it about 10 s. The flusher's loop in this thread, on a clock that each wait moves on."""
        s, clock, tried, waits = self.start(store=FakeAuditStore()), [100.0], [], []
        suffix, real_open = ".wt_stopped.store_mismatch", stops.os.open

        def open_(path, *args, **kw):
            if str(path).endswith(suffix):
                tried.append(clock[0])
                raise OSError("read-only")
            return real_open(path, *args, **kw)

        def wait(delay: float, failing: bool) -> bool:
            waits.append(delay)
            clock[0] += delay + 1e-9
            return clock[0] < 117.0 and len(waits) < 1000

        def flush() -> int:
            raise SpoolError("tx9: disk I/O error")

        with mock.patch.object(stops, "_monotonic", lambda: clock[0]), mock.patch.object(stops.os, "open", open_):
            s.stop_write_through("store_mismatch")
            s._flusher_wait, s.flush_batch = wait, flush
            s._write_due_aggregates = s._alert_undecided = lambda: None
            s._run_flusher()
        self.assertEqual(s.state, "serving")
        self.assertEqual([p[0] for p in s.pages].count("buffer_flush_failing"), 1)
        self.assertEqual(len(tried), 4, tried)
        for before, after in zip(tried, tried[1:]):
            self.assertAlmostEqual(after - before, 5.0, places=6)
        self.assertLessEqual(max(waits), 5.0)
        s._ledger.unwritten_markers.clear()
        s.close()

    def test_a_marker_that_cannot_be_written(self) -> None:
        """6.5: it returns not ready, pages once, and the retry writes it."""
        s = self.start()
        with mock.patch.object(stops.os, "fsync", side_effect=OSError("read-only")):
            s.fail_closed("test")
            s._marker_tried_at -= 5
            s._retry_markers()
        self.assertEqual((s.ready, list(s._ledger.unwritten_markers)), (False, [".failed"]))
        self.assertEqual([p[0] for p in s.pages].count("failed_marker_unwritten"), 1)
        s._marker_tried_at -= 5
        s._retry_markers()
        self.assertEqual((s.ready, s._ledger.unwritten_markers), (False, {}))
        self.assert_failed_closed(s, "test")
        s.close()
        self.clear()
        s = self.start()
        s._stop_writer("corrupt", "test")
        with mock.patch.object(stops.os, "fsync", side_effect=OSError("read-only")):
            s.fail_closed("late")
        self.assertEqual([p[0] for p in s.pages][-2:], ["corrupt_marker_unwritten", "fail_closed_after_stop"])


if __name__ == "__main__":
    unittest.main()
