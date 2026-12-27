"""PLT-028 slice 2b-9, fix round 1 of #1114 (gateway-audit-spool.md 4.1, 4.2, 7.2, 7.3).

F1: the flusher's own round stops when `close()` begins, and the join counts towards the 30 s. F2: "may have written
up to one batch" only after a TX9 COMMIT. F3: a COMMIT error with no transaction left, or with a ROLLBACK that failed,
is unknown on the corrupt path too. F4: the marks are set where the file stops, before any page. F6: a direct
`write_outcome` never makes the kept outcomes "maybe written". F7: pins for B2 and B9 of the round-1 read.

Real files on disk. Clocks are patched; nothing sleeps.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b8 as s2b8  # noqa: E402
import test_plt_028_audit_spool_slice2b9 as s2b9  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn  # noqa: E402

from gateway.spool import SpoolCorrupt, SpoolNotServing  # noqa: E402
from gateway.spool import buffer  # noqa: E402

FIELDS, OK = s2b8.FIELDS, s2b8.OK
FULL, IOERR, CORRUPT = s2b8.FULL, s2b8.IOERR, s2b8.CORRUPT
_TookThenRaises = s2b9._TookThenRaises
HEDGED_TX2 = "the tx2 COMMIT that stopped the file may have written one of them to the tenant file"
HEDGED_TX9 = "the tx9 COMMIT that stopped the file may have written up to one batch of them to the tenant file"


class _NoRollback(_FailingConn):
    """COMMIT raises without running; the ROLLBACK does not end the transaction (`in_transaction` stays true)."""

    def execute(self, sql, *args):
        if sql == "COMMIT":
            raise self._exc
        if sql == "ROLLBACK":
            return None
        return self._real.execute(sql, *args)


class _SlowJoin:
    """Stands in for the flusher thread: its last round takes `seconds` of the fake clock after `close()` began."""

    def __init__(self, now: list[float], seconds: float) -> None:
        self.now, self.seconds = now, seconds

    def join(self) -> None:
        self.now[0] += self.seconds
        self.seconds = 0.0


class Case(s2b9.Case):
    def kept(self, s, *audit_ids: str) -> None:
        for audit_id in audit_ids:
            s.write_intent(audit_id, "t" + audit_id, FIELDS)  # one tenant each: at most 8 in flight per tenant
            with self.failing(s, FULL):
                self.assertIsNone(s.record_outcome(audit_id, OK))


class F1StopTests(Case):
    """F1 (Medium): after a short join, no flush or retry starts later than 30 s after `close()` begins."""

    def test_a_flusher_round_stops_at_the_attempt_during_which_close_begins(self) -> None:
        s = self.start()
        self.kept(s, "w0", "w1", "w2")
        self.now[0] += 100  # all three due
        real, started = s._close_open_row, []

        def attempt(*args, **kw):
            started.append(args[1])
            s._stopping = True  # close() begins during this attempt
            return real(*args, **kw)

        with mock.patch.object(s, "_close_open_row", attempt):
            self.assertFalse(s.retry_outcomes())
        self.assertEqual((started, s.kept_outcomes()), (["w0"], 2))  # the drain takes the other two
        s._stopping = False

    def test_the_flusher_starts_no_flush_and_no_counts_once_close_has_begun(self) -> None:
        s = self.start()
        self.kept(s, "w0")
        self.now[0] += 100
        calls: list[str] = []
        waits = iter([True, False])
        real = s.retry_outcomes

        def retry():
            s._stopping = True
            return real()

        with mock.patch.object(s, "_flusher_wait", lambda *a: next(waits)), \
                mock.patch.object(s, "_outcome_wait", lambda: float("inf")), \
                mock.patch.object(s, "retry_outcomes", retry), \
                mock.patch.object(s, "flush_batch", lambda: calls.append("tx9") or 0), \
                mock.patch.object(s, "_write_due_aggregates", lambda: calls.append("tx4")):
            s._run_flusher()
        self.assertEqual(calls, [])  # the drain flushes and writes the counts itself
        s._stopping = False

    def test_the_flusher_writes_no_counts_after_a_flush_during_which_close_began(self) -> None:
        s = self.start()
        calls: list[str] = []
        waits = iter([True, False])

        def flush():
            s._stopping = True  # close() begins during this TX9
            return 0

        with mock.patch.object(s, "_flusher_wait", lambda *a: next(waits)), \
                mock.patch.object(s, "_outcome_wait", lambda: float("inf")), \
                mock.patch.object(s, "flush_batch", flush), \
                mock.patch.object(s, "_write_due_aggregates", lambda: calls.append("tx4")):
            s._run_flusher()
        self.assertEqual(calls, [])  # the drain writes the counts itself
        s._stopping = False

    def test_the_last_flusher_round_counts_towards_the_30_s(self) -> None:
        s = self.start()
        self.kept(s, *(f"w{i}" for i in range(10)))
        real, started = s._close_open_row, []

        def slow(*args, **kw):
            started.append(self.now[0])
            self.now[0] += 4.9
            return real(*args, **kw)

        begin = self.now[0]
        s._flusher = _SlowJoin(self.now, 4.9)
        with mock.patch.object(s, "_close_open_row", slow), mock.patch.object(buffer, "_sleep", lambda _: None):
            s.close()
        self.assertTrue(started and all(t < begin + 30 for t in started), (begin, started))
        self.assertLessEqual(self.now[0] - begin, 30 + 4.9)
        self.assertEqual(len(started), 6)  # at +4.9 ... +29.4


class F2F6WordsTests(Case):
    """F2 (Medium) and F6: the words name only what the COMMIT that stopped the file can have written."""

    def test_a_tx1_commit_io_error_leaves_the_buffer_in_memory_only(self) -> None:
        s = self.start()
        self.buffering(s, "b1", "b2")
        with self.failing(s, IOERR), self.assertRaises(SpoolNotServing):
            s.write_intent("w1", "t1", FIELDS)
        self.assertEqual(s.state, "failed_closed")
        self.assertEqual(self.page(s, "buffered_records_held"), "tenant: 2 records in memory only")
        self.assertTrue(s.write_late())
        self.assertEqual(self.page(s, "late_rows_written"), "tenant: 0 outcomes, 2 records")  # the two pages agree

    def test_a_tx2_commit_that_took_leaves_the_buffer_in_memory_only(self) -> None:
        s = self.start()
        self.buffering(s, "b1", "b2")
        s.write_intent("w1", "t1", FIELDS)
        self.foreign_late_file()
        s._conn = _TookThenRaises(s._conn, "", IOERR)
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual(self.page(s, "buffered_records_held"), "tenant: 2 records in memory only")
        self.assertEqual(self.page(s, "outcomes_held"), "tenant: 1 outcomes in memory; " + HEDGED_TX2)

    def test_a_direct_write_outcome_never_makes_the_kept_ones_maybe_written(self) -> None:
        """F6: the outcome of a direct TX2 is not kept; the kept one never ran a COMMIT."""
        s = self.start()
        self.kept(s, "w1")
        s.write_intent("w2", "t1", FIELDS)
        s._conn = _TookThenRaises(s._conn, "", IOERR)
        with self.assertRaises(SpoolNotServing):
            s.write_outcome("w2", OK)
        self.assertEqual(self.page(s, "outcomes_held"), "tenant: 1 outcomes in memory only")
        self.assertEqual(s._kept_unknown, set())

    def test_b9_a_kept_outcome_and_a_tx1_commit_error_say_in_memory_only(self) -> None:
        s = self.start()
        self.kept(s, "w1")
        with self.failing(s, IOERR), self.assertRaises(SpoolNotServing):
            s.write_intent("w2", "t1", FIELDS)
        self.assertEqual(self.page(s, "outcomes_held"), "tenant: 1 outcomes in memory only")


class F3CorruptCommitTests(Case):
    """F3: on the corrupt path, "did not take" only where the ROLLBACK ended an open transaction."""

    def test_b2_a_corrupt_commit_rolled_back_says_in_memory_only(self) -> None:
        for name in ("tx2", "tx9"):
            with self.subTest(name):
                self.fresh()
                s = self.start()
                if name == "tx2":
                    s.write_intent("w1", "t1", FIELDS)
                    with self.failing(s, CORRUPT):
                        self.assertIsNone(s.record_outcome("w1", OK))
                    self.assertEqual(self.page(s, "outcomes_held"), "tenant: 1 outcomes in memory only")
                else:
                    self.buffering(s, "b1", "b2")
                    with self.failing(s, CORRUPT), self.assertRaises(SpoolCorrupt):
                        s.flush_batch()
                    self.assertEqual(self.page(s, "buffered_records_held"), "tenant: 2 records in memory only")
                self.assertEqual((s.state, s._kept_unknown, s._buffer_unknown), ("corrupt", set(), 0))

    def test_a_corrupt_commit_with_no_transaction_left_may_have_taken(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s._conn = _TookThenRaises(s._conn, "", CORRUPT)
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual((s.state, self.in_tenant_file("w1")), ("corrupt", ["w1", "w1"]))
        self.assertEqual(self.page(s, "outcomes_held"), "tenant: 1 outcomes in memory; " + HEDGED_TX2)
        self.assertNotIn("in memory only", str(s.pages))

    def test_a_corrupt_commit_whose_rollback_failed_may_have_taken(self) -> None:
        s = self.start()
        self.buffering(s, "b1", "b2")
        s._conn = _NoRollback(s._conn, "", CORRUPT)
        with self.assertRaises(SpoolCorrupt):
            s.flush_batch()
        self.assertEqual((s.state, s._buffer_unknown), ("corrupt", 2))
        self.assertEqual(self.page(s, "buffered_records_held"), "tenant: 2 records in memory; " + HEDGED_TX9)


class F4MarksTests(Case):
    """F4: the marks are set with the state, so no page and no other thread's TX10 runs before them."""

    def test_the_tx9_mark_is_set_before_the_stop_pages(self) -> None:
        seen: list[int] = []
        s = self.start(pager=lambda event, _: seen.append(s._buffer_unknown) if event == "failed_closed" else None)
        self.buffering(s, "b1", "b2")
        s._conn = _TookThenRaises(s._conn, "", IOERR)
        with self.assertRaises(SpoolNotServing):
            s.flush_batch()
        self.assertEqual(seen, [2])

    def test_the_tx2_mark_is_set_before_the_stop_pages(self) -> None:
        seen: list[set] = []
        s = self.start(pager=lambda event, _: seen.append(set(s._kept_unknown)) if event == "failed_closed" else None)
        s.write_intent("w1", "t1", FIELDS)
        self.foreign_late_file()
        s._conn = _TookThenRaises(s._conn, "", IOERR)
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual(seen, [{"w1"}])


if __name__ == "__main__":
    unittest.main()
