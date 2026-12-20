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

from gateway.spool import RecordRefused, SpoolError, SpoolFile, SpoolNotServing  # noqa: E402
from gateway.spool import reads, stops  # noqa: E402

FIELDS, TS, OK, WAIT = base.INTENT_FIELDS, base.TS, {"status": 200}, step7.WAIT
FakeKeys, FakeAuditStore, at = base.FakeKeys, step7.FakeAuditStore, step7.slice2b4.at
CALLS = {  # every read call, and the state besides `serving` in which it answers
    "local_snapshot": (lambda s: s.local_snapshot(), False), "read_batch": (lambda s: s.read_batch(0), False),
    "key_dependents": (lambda s: s.key_dependents("k1"), True),
    "oldest_unforwarded_ts": (lambda s: s.oldest_unforwarded_ts(), True)}


class Case(step7.Case):
    def fill_file(self, s: SpoolFile, count: int, **fields) -> None:
        for i in range(count):
            s.buffer_record(f"r{i}", f"t{i % 2 + 1}", dict(FIELDS, **fields), OK)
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
        self.assertEqual([before[0].head_seq, before[1], *before[2:]], [0, [], 1, None])
        self.assertEqual([after[0].head_seq, len(after[1]), *after[2:]], [1, 1, 2, TS])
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
                    s.close()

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
        """4.5: rows of `records` and `open_intents`, and 1 for the active key. Per file."""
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
        """A corrupt one stays corrupt and gets the marker. One that this writer no longer owns gets none: it would stop
        the next owner."""
        s = self.start()
        s._stop_writer("corrupt", "test")
        s.fail_closed("late")
        self.assertEqual((s.state, s.reason, Path(self.db + ".failed").exists()), ("corrupt", "test", True))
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


if __name__ == "__main__":
    unittest.main()
