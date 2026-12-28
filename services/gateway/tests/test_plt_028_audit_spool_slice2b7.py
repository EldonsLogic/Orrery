"""PLT-028 slice 2b-7: the in-memory retry of a failed TX2 (gateway-audit-spool.md 2.3, sections 4.2, 5.4 and 7.2) and
`report_confirmed` with the 30 s alert (sections 5.2 step 2 and 6.5). GLB-T63 (its TX2 half) and GLB-T81.

Real files on disk. Clocks are patched; nothing sleeps. Threads are ordered with hooks and the writer queue.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import sqlite3
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b5 as step7  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn, _sqlite_error  # noqa: E402

from gateway.spool import AdmissionRefused, RecordRefused, SpoolFull, SpoolNotServing  # noqa: E402
from gateway.spool import buffer, confirm, ledger, outcomes  # noqa: E402

FIELDS, OK = base.INTENT_FIELDS, {"status": 201, "latency_ms": 12}
FULL = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_FULL, "SQLITE_FULL")
BUSY = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_BUSY, "SQLITE_BUSY")
IOERR = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_IOERR_WRITE, "SQLITE_IOERR_WRITE")


class Case(base.SpoolTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.now = [1000.0]
        for module in (outcomes, confirm, buffer):
            patch = mock.patch.object(module, "_monotonic", lambda: self.now[0])
            patch.start()
            self.addCleanup(patch.stop)

    @contextlib.contextmanager
    def failing(self, s, exc=FULL, prefix="COMMIT"):
        real = s._conn
        s._conn = _FailingConn(real, prefix, exc)
        try:
            yield
        finally:
            if s._conn is not None:
                s._conn = real

    def outcomes(self) -> list[dict]:
        found = self.rows("SELECT seq, audit_id, key_id, body FROM records WHERE phase = 'outcome' ORDER BY seq")
        return [r for r in found if b'"audit_class":"write_through"' in r["body"]]

    def open_ids(self) -> list[str]:
        return [r["audit_id"] for r in self.rows("SELECT audit_id FROM open_intents ORDER BY seq")]

    def events(self, s) -> list[str]:
        return [event for event, _ in s.pages]

    def kept_after_failure(self, s, audit_id="w1", exc=FULL):
        s.write_intent(audit_id, "t1", FIELDS)
        with self.failing(s, exc):
            self.assertIsNone(s.record_outcome(audit_id, OK))
        self.assertEqual(s.kept_outcomes(), 1)


class RetryTests(Case):
    def test_disk_full_refuses_intent_retries_outcome_and_keeps_buffer(self) -> None:
        """GLB-T63 and GLB-T53 (7.2, 4.2): with the disk full, TX1 is refused, the buffer is kept, and TX2's real
        outcome is kept in memory with its open row and reservation (`record_outcome` returns, so the caller returns
        the real result), then written by the retry once space is back."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        self.assertIs(s.buffer_record("b1", "t1", FIELDS, {"status": 200}), True)
        with self.failing(s, FULL):
            with self.assertRaises(SpoolFull):
                s.write_intent("w2", "t1", FIELDS)  # 503, no handler
            with self.assertRaises(SpoolFull):
                s.flush_batch()
            self.assertIsNone(s.record_outcome("w1", OK))
            self.assertTrue(s.retry_outcomes(due_only=True))  # not due yet: nothing tried
            self.assertFalse(s.retry_outcomes(due_only=False))  # still full
        self.assertEqual((s.state, s.kept_outcomes(), len(s._ledger.buffer)), ("serving", 1, 1))
        self.assertEqual(self.open_ids(), ["w1"])
        self.assertEqual((s.held_rows(), self.usage()[("t1", "write_through")]), (1, 3))  # row and reservation stay
        self.assertEqual(self.events(s).count("outcome_retrying"), 1)
        self.now[0] += 0.4
        self.assertTrue(s.retry_outcomes())
        s.flush_batch()
        self.assertEqual((s.kept_outcomes(), self.open_ids(), s.held_rows()), (0, [], 0))
        (out,) = self.outcomes()
        self.assertIn(b'"status":201', out["body"])
        self.assertEqual(self.usage()[("t1", "write_through")], 2)
        self.assertEqual(self.usage()[("t1", "ordinary")], 1)

    def test_busy_and_read_errors_are_retried_with_backoff(self) -> None:
        """4.2: 0.1 s, then doubling to 5 s; not due means not tried; a success resets the delay."""
        s = self.start()
        self.kept_after_failure(s, exc=BUSY)
        waits = [round(s._outcome_wait(), 3)]
        with self.failing(s, BUSY):
            for _ in range(8):
                self.now[0] += waits[-1]
                self.assertFalse(s.retry_outcomes())
                waits.append(round(s._outcome_wait(), 3))
            self.assertTrue(s.retry_outcomes())  # not due: no attempt, so the delay stays
            self.assertEqual(round(s._outcome_wait(), 3), 5.0)
        self.assertEqual(waits, [0.1, 0.2, 0.4, 0.8, 1.6, 3.2, 5.0, 5.0, 5.0])
        self.now[0] += 5
        self.assertTrue(s.retry_outcomes())
        self.assertEqual((s.kept_outcomes(), s._kept_delay, s._outcome_wait()), (0, 0.1, float("inf")))
        self.assertEqual(self.events(s).count("outcome_retrying"), 1)  # one page per outcome, not per attempt

    def test_kept_outcome_keeps_its_first_time_and_its_place_in_flight(self) -> None:
        """5.4: in flight until the outcome commits, so the tenant's cap counts it; the record keeps the time of the
        first attempt."""
        ts = ["2026-12-27T10:00:00.000Z"]
        s = base.SpoolFile.start(self.dir, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                                 clock=lambda: ts[0])
        self.spools.append(s)
        s.write_intent("w1", "t1", FIELDS)
        ts[0] = "2026-12-27T10:00:01.000Z"
        with self.failing(s):
            s.record_outcome("w1", OK)  # its time: 10:00:01
        ts[0] = "2026-12-27T10:09:00.000Z"
        for i in range(7):
            s.write_intent(f"x{i}", "t1", FIELDS)
        with self.assertRaises(AdmissionRefused) as refused:
            s.write_intent("x7", "t1", FIELDS)
        self.assertEqual(refused.exception.reason, "in_flight_cap")
        self.assertTrue(s.retry_outcomes(due_only=False))
        (out,) = self.outcomes()
        self.assertIn(b'"ts":"2026-12-27T10:00:01.000Z"', out["body"])
        s.write_intent("x7", "t1", FIELDS)  # its place is free again

    def test_one_failing_outcome_never_holds_up_the_others(self) -> None:
        """A failed attempt moves its outcome to the back and ends the round; the next round starts with the others."""
        s = self.start()
        self.kept_after_failure(s, "w1")
        s.write_intent("w2", "t1", FIELDS)
        with self.failing(s):
            s.record_outcome("w2", OK)
        real = s._close_open_row

        def close(conn, audit_id, *a, **kw):
            if audit_id == "w1":
                raise BUSY
            return real(conn, audit_id, *a, **kw)

        with mock.patch.object(s, "_close_open_row", close):
            self.assertFalse(s.retry_outcomes(due_only=False))  # w1 fails first, so the round ends
            self.assertFalse(s.retry_outcomes(due_only=False))  # w2 first now: written; then w1 fails again
        self.assertEqual(([r["audit_id"] for r in self.outcomes()], s.kept_outcomes()), (["w2"], 1))

    def test_a_new_failure_never_postpones_the_outcomes_already_waiting(self) -> None:
        s = self.start()
        self.kept_after_failure(s, "w1", BUSY)  # due at +0.1
        with self.failing(s, BUSY):
            for step in (0.1, 0.2):  # two failed rounds: due at +0.7, delay 0.4
                self.now[0] += step
                self.assertFalse(s.retry_outcomes())
            self.now[0] += 0.3
        s.write_intent("w2", "t1", FIELDS)
        with self.failing(s, BUSY):
            s.record_outcome("w2", OK)  # its first failure
        self.assertAlmostEqual(s._outcome_wait(), 0.1)  # w1 is still due at +0.7, not at +1.0

    def test_writer_lock_is_free_while_an_outcome_waits(self) -> None:
        """5.4: the writer lock is free between attempts (one attempt can hold it up to the 5 s `busy_timeout`, as TX9
        does); other writes run meanwhile."""
        s = self.start()
        self.kept_after_failure(s)
        self.assertFalse(s._writer_lock.locked())
        s.write_intent("w2", "t2", FIELDS)
        s.write_outcome("w2", OK)
        self.now[0] += 1
        self.assertTrue(s.retry_outcomes())
        self.assertEqual([r["audit_id"] for r in self.outcomes()], ["w2", "w1"])

    def test_writes_in_flight_cap_bounds_what_is_kept(self) -> None:
        """(P) at most 256 writes in flight per file (7.4 item 4), so at most 256 outcomes are kept; refused at TX1."""
        s = self.start()
        with mock.patch.object(ledger, "WRITES_IN_FLIGHT_CAP", 2):
            s.write_intent("w1", "t1", FIELDS)
            s.write_intent("w2", "t2", FIELDS)
            with self.assertRaises(AdmissionRefused) as refused:
                s.write_intent("w3", "t3", FIELDS)
            self.assertEqual(refused.exception.reason, "writes_in_flight_cap")
            self.assertEqual(s.refusal_counts()[("t3", "W", "writes_in_flight_cap")], 1)
            s.write_outcome("w1", OK)
            s.write_intent("w3", "t3", FIELDS)


class OnceTests(Case):
    def test_a_second_outcome_is_refused_and_the_first_is_written_once(self) -> None:
        s = self.start()
        self.kept_after_failure(s)
        with self.assertRaises(RecordRefused):
            s.record_outcome("w1", {"status": 500})
        with self.assertRaises(RecordRefused):
            s.write_outcome("w1", {"status": 500})  # the direct call too, checked under the writer lock
        self.assertEqual((s.state, s.kept_outcomes()), ("serving", 1))
        self.now[0] += 1
        self.assertTrue(s.retry_outcomes())
        self.assertIsNone(s._attempt("w1"))  # a late attempt finds nothing kept and writes nothing
        (out,) = self.outcomes()
        self.assertIn(b'"status":201', out["body"])
        self.assertEqual(s.state, "serving")

    def test_two_attempts_racing_for_one_outcome_write_it_once(self) -> None:
        """The retry thread queues on the writer lock behind an attempt that then commits: it finds nothing kept, so
        the file never meets an absent row (which would fail it closed, F4)."""
        hook: dict = {}
        s = self.start(test_hook=lambda point: hook.pop(point, lambda: None)(), environment="test")
        self.kept_after_failure(s)
        other = threading.Thread(target=s.retry_outcomes, kwargs={"due_only": False})

        def before_commit() -> None:
            other.start()
            for _ in range(5000):  # the other attempt is queued behind this one (at most about 5 s)
                if s._writer_lock._waiters:
                    return
                threading.Event().wait(0.001)
            self.fail("the other attempt never queued on the writer lock")

        hook["tx2.before_commit"] = before_commit
        self.assertTrue(s.retry_outcomes(due_only=False))
        other.join(5)
        self.assertEqual((s.state, len(self.outcomes()), s.kept_outcomes()), ("serving", 1, 0))

    def test_a_commit_whose_file_then_left_the_path_is_not_held(self) -> None:
        """The look after COMMIT finds the file gone: the outcome is in the file opened at start, which is no longer at
        the path. Slice 2b-8 (Low 2 of the read of #1108): it is held for the late file and written there once."""
        hook: dict = {}
        s = self.start(test_hook=lambda point: hook.pop(point, lambda: None)(), environment="test")
        s.write_intent("w1", "t1", FIELDS)
        hook["tx2.before_commit"] = lambda: os.rename(self.db, self.db + ".away")
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual((s.state, s.kept_outcomes(), s.late_rows()), ("corrupt", 0, 1))
        self.assertIn(("outcome_in_stopped_file", "tenant: w1: held for the late file"), s.pages)

    def test_an_id_not_in_flight_is_not_kept(self) -> None:
        """No outcome is kept for a row this run did not open: TX2 runs once, as before; an absent row is F4."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", OK)
        with self.assertRaises(SpoolNotServing):
            s.record_outcome("w1", OK)
        self.assertEqual((s.state, s.kept_outcomes()), ("failed_closed", 0))

    def test_fields_tx2_refuses_keep_nothing(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        for bad in ({"status": None}, {"status": 200, "reason": "unknown_after_restart"}, {"status": 200, "x": 1}):
            with self.subTest(bad=bad), self.assertRaises(RecordRefused):
                s.record_outcome("w1", bad)
        self.assertEqual((s.kept_outcomes(), self.open_ids(), s.state), (0, ["w1"], "serving"))

    def test_refused_fields_page_and_a_corrected_call_commits(self) -> None:
        """Fix round 1, L1: a refusal of the fields pages `outcome_refused` (the id and the error's name, never a field
        value); nothing is kept, the row stays open, and a corrected call then commits."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        with self.assertRaises(RecordRefused):
            s.record_outcome("w1", {"status": "secret-value"})
        self.assertEqual(s.pages[-1], ("outcome_refused", "tenant: w1: RecordRefused"))
        self.assertEqual((s.kept_outcomes(), self.open_ids()), (0, ["w1"]))
        self.assertIsInstance(s.record_outcome("w1", OK), int)
        self.assertEqual((self.open_ids(), len(self.outcomes())), ([], 1))

    def test_an_interrupt_in_the_first_attempt_is_kept_scheduled_and_raised(self) -> None:
        """Fix round 1, L2: a `BaseException` in the first attempt propagates, and the outcome is kept on the retry
        schedule with one page, then written once."""
        hook: dict = {}
        s = self.start(test_hook=lambda point: hook.pop(point, lambda: None)(), environment="test")
        s.write_intent("w1", "t1", FIELDS)

        def interrupt() -> None:
            raise KeyboardInterrupt

        hook["tx2.before_commit"] = interrupt
        with self.assertRaises(KeyboardInterrupt):
            s.record_outcome("w1", OK)
        self.assertEqual((s.kept_outcomes(), self.open_ids()), (1, ["w1"]))
        self.assertEqual(self.events(s).count("outcome_retrying"), 1)
        self.assertAlmostEqual(s._outcome_wait(), 0.1)
        self.now[0] += 0.1
        self.assertTrue(s.retry_outcomes())
        self.assertEqual((s.kept_outcomes(), self.open_ids(), len(self.outcomes())), (0, [], 1))


class KeyAndStopTests(Case):
    def test_rotation_between_attempts(self) -> None:
        """The retry chains under the key active when it commits; the open row verifies under its own key."""
        s = self.start()
        self.kept_after_failure(s)
        s.rotate_key("k2")
        self.assertTrue(s.retry_outcomes(due_only=False))
        (out,) = self.outcomes()
        self.assertEqual(out["key_id"], "k2")
        s = self.restart(s)
        self.assertEqual((s.state, s.ready), ("serving", True))

    def test_io_error_on_commit_holds_the_outcome(self) -> None:
        """GLB-T53 and F4: an I/O error on COMMIT fails the file closed, `record_outcome` returns and the open row
        stays; the outcome is held for the late file, never retried.
        Slice 2b-8: TX10 then writes it there, so it is neither kept nor lost."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        with self.failing(s, IOERR):
            self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual((s.state, s.kept_outcomes(), s.late_rows()), ("failed_closed", 0, 1))
        self.assertIn("outcome_held", self.events(s))
        self.assertTrue(s.retry_outcomes(due_only=False))
        self.assertEqual(self.open_ids(), ["w1"])
        s.close()
        self.assertNotIn("outcomes_lost", self.events(s))

    def test_failing_closed_holds_what_is_kept(self) -> None:
        s = self.start()
        self.kept_after_failure(s)
        s.fail_closed("from_plt_032")
        self.assertIn(("outcomes_held", "tenant: 1 outcomes in memory only"), s.pages)
        self.assertEqual(s._outcome_wait(), float("inf"))
        self.assertTrue(s.retry_outcomes(due_only=False))
        self.assertEqual((s.kept_outcomes(), self.open_ids()), (1, ["w1"]))

    def test_a_write_stop_does_not_stop_the_retry(self) -> None:
        """4.8: requests already past TX1 complete as in 4.2, whatever stops write-through."""
        s = self.start()
        self.kept_after_failure(s)
        s.stop_write_through("store_mismatch")
        self.assertTrue(s.retry_outcomes(due_only=False))
        self.assertEqual((len(self.outcomes()), self.open_ids()), (1, []))


class ShutdownTests(Case):
    def sleeping(self, after=None):
        slept = []

        def sleep(seconds: float) -> None:
            slept.append(seconds)
            self.now[0] += seconds
            if after is not None and len(slept) == after[0]:
                after[1]()

        return mock.patch.object(buffer, "_sleep", sleep), slept

    def test_graceful_stop_retries_for_30_s_then_leaves_the_row_to_recovery(self) -> None:
        """7.2: queued TX2s are retried for at most 30 s; the rest stay open rows, closed by TX6 at the next start."""
        s = self.start()
        self.kept_after_failure(s)
        patch, slept = self.sleeping()
        with patch, self.failing(s):
            s.close()
        self.assertAlmostEqual(sum(slept), 30.0)
        self.assertIn(("outcomes_lost", "tenant: 1 outcomes were never written; their rows stay open"), s.pages)
        s = self.start()
        self.assertEqual(self.open_ids(), [])
        (out,) = self.outcomes()
        self.assertIn(b"unknown_after_restart", out["body"])

    def test_graceful_stop_writes_an_outcome_once_the_fault_clears(self) -> None:
        s = self.start()
        self.kept_after_failure(s)
        real = s._conn
        patch, slept = self.sleeping(after=(3, lambda: setattr(s, "_conn", real)))
        with patch:
            s._conn = _FailingConn(real, "COMMIT", FULL)
            s.close()
        self.assertEqual(len(slept), 3)
        self.assertNotIn("outcomes_lost", self.events(s))
        (out,) = self.outcomes()
        self.assertIn(b'"status":201', out["body"])

    def test_a_first_attempt_in_progress_is_not_due(self) -> None:
        """An outcome kept for its first attempt is not a retry: the flusher keeps TX9's 200 ms meanwhile."""
        hook: dict = {}
        s = self.start(test_hook=lambda point: hook.pop(point, lambda: None)(), environment="test")
        s.write_intent("w1", "t1", FIELDS)
        seen = []
        hook["tx2.before_commit"] = lambda: seen.append(s._outcome_wait())
        self.assertIsInstance(s.record_outcome("w1", OK), int)
        self.assertEqual(seen, [float("inf")])
        with s._ledger.mutex:  # another thread's first attempt, still running
            s._kept["w2"] = outcomes.Kept("t1", OK, "x")
        waits, flushes = [], []
        s._flusher_wait = lambda delay, failing: (waits.append(round(delay, 3)), len(waits) < 4)[1]
        real_flush = s.flush_batch
        with mock.patch.object(s, "flush_batch", lambda: flushes.append(1) or real_flush()):
            s._run_flusher()
        self.assertEqual((waits, len(flushes)), ([0.2, 0.2, 0.2, 0.2], 3))

    def test_tx9_keeps_its_backoff_while_outcomes_retry(self) -> None:
        """Both failing: TX9's attempts stay 0.1, 0.2, 0.4, 0.8 s apart, whatever the outcome retries do."""
        s = self.start()
        self.kept_after_failure(s)
        attempts = []

        def flush():
            attempts.append(self.now[0])
            raise SpoolFull("tx9: SQLITE_FULL")

        def wait(delay: float, failing: bool) -> bool:
            self.now[0] += delay
            return len(attempts) < 6

        s._flusher_wait = wait
        with self.failing(s), mock.patch.object(s, "flush_batch", flush):
            s._run_flusher()
        gaps = [round(b - a, 3) for a, b in zip(attempts, attempts[1:])]
        self.assertEqual(gaps, [0.1, 0.2, 0.4, 0.8, 1.6])

    def test_the_flusher_retries_on_the_outcome_schedule(self) -> None:
        """The flusher wakes when an outcome is due, without flushing early or moving TX9's backoff."""
        s = self.start()
        self.kept_after_failure(s)
        waits, flushes = [], []
        real_flush = s.flush_batch

        def wait(delay: float, failing: bool) -> bool:
            waits.append(round(delay, 3))
            self.now[0] += delay
            return len(waits) < 4

        s._flusher_wait = wait
        with mock.patch.object(s, "flush_batch", lambda: flushes.append(1) or real_flush()):
            s._run_flusher()
        self.assertEqual(waits[:2], [0.1, 0.1])  # due at 0.1 s; then the rest of TX9's 200 ms
        self.assertEqual((s.kept_outcomes(), len(self.outcomes())), (0, 1))
        self.assertEqual(len(flushes), len(waits) - 2)  # three wakes (the last wait ends the loop); the early one
        # did not flush


class ConfirmationTests(Case):
    def forwarding(self):
        s = self.start(store=step7.FakeAuditStore())
        self.assertTrue(s.may_forward)
        return s

    def test_thirty_second_unconfirmed_rule_alerts_and_refuses_nothing(self) -> None:
        """GLB-T81 (F10, A2, A4): no report for 30 s raises the alert, 300 s pages; every class is still admitted."""
        s = self.forwarding()
        self.now[0] += 29.9
        s._alert_unconfirmed()
        self.assertNotIn("spool_unconfirmed", self.events(s))
        self.now[0] += 0.1
        s._alert_unconfirmed()
        s._alert_unconfirmed()
        self.assertEqual(self.events(s).count("spool_unconfirmed"), 1)
        s.write_intent("w1", "t1", FIELDS)  # write-through
        self.assertIs(s.buffer_record("b1", "t1", FIELDS, {"status": 200}), True)  # ordinary
        self.assertIsInstance(s.record_outcome("w1", OK), int)
        s.begin_read("r1", "t1")
        s.write_read_outcome("r1", "t1", FIELDS, {"status": 200})  # a read on a write-through route
        self.assertTrue(s.writes_ready and s.ready)
        self.now[0] += 270
        s._alert_unconfirmed()
        self.assertEqual(self.events(s).count("spool_unconfirmed_page"), 1)
        s.report_confirmed("tenant", self.now[0])
        self.assertEqual(self.events(s)[-1], "spool_confirmed")
        self.now[0] += 30
        s._alert_unconfirmed()  # armed again
        self.assertEqual(self.events(s).count("spool_unconfirmed"), 2)

    def test_the_flusher_raises_the_alert(self) -> None:
        s = self.forwarding()
        ticks = []

        def wait(delay: float, failing: bool) -> bool:
            ticks.append(delay)
            self.now[0] += 15
            return len(ticks) < 3

        s._flusher_wait = wait
        s._run_flusher()
        self.assertEqual(self.events(s).count("spool_unconfirmed"), 1)

    def tick(self, s) -> list[str]:
        """One flusher tick of the alert; returns every page of the confirmation so far."""
        s._alert_unconfirmed()
        return [e for e in self.events(s) if e.startswith(("spool_unconfirmed", "spool_confirmed"))]

    def test_an_equal_old_or_repeated_report_neither_re_alerts_nor_confirms(self) -> None:
        """Fix round 1, M1: one rule for the report and the flusher. An event raised stays raised while the report's
        own age still passes its threshold; `spool_confirmed` only when the last one clears."""
        s = self.forwarding()
        s.report_confirmed("tenant", self.now[0])
        at = self.now[0]
        self.now[0] += 31
        self.assertEqual(self.tick(s), ["spool_unconfirmed"])
        for _ in range(3):  # the same time again: a replay
            s.report_confirmed("tenant", at)
            self.assertEqual(self.tick(s), ["spool_unconfirmed"])
        for k in (1, 2, 3):  # newer times, each 50 s old when reported
            self.now[0] = at + 50 + 10 * k
            s.report_confirmed("tenant", at + 10 * k)
            self.assertEqual(self.tick(s), ["spool_unconfirmed"])
        s.report_confirmed("tenant", self.now[0])  # a fresh one clears it, paged once
        self.assertEqual(self.tick(s), ["spool_unconfirmed", "spool_confirmed"])
        self.now[0] += 30
        self.assertEqual(self.tick(s), ["spool_unconfirmed", "spool_confirmed", "spool_unconfirmed"])  # armed again

    def test_an_old_report_keeps_the_alert_and_re_arms_only_the_page(self) -> None:
        s = self.forwarding()
        self.now[0] += 299
        self.assertEqual(self.tick(s), ["spool_unconfirmed"])  # no 300 s page at 299 s
        self.now[0] += 1
        self.assertEqual(self.tick(s), ["spool_unconfirmed", "spool_unconfirmed_page"])
        s.report_confirmed("tenant", self.now[0] - 50)
        self.assertEqual(self.tick(s), ["spool_unconfirmed", "spool_unconfirmed_page"])  # nothing new
        self.assertEqual(s._unconfirmed_sent, {"spool_unconfirmed"})
        self.now[0] += 250
        self.assertEqual(self.tick(s), ["spool_unconfirmed", "spool_unconfirmed_page", "spool_unconfirmed_page"])

    def test_a_report_resets_the_count(self) -> None:
        s = self.forwarding()
        self.now[0] += 20
        s.report_confirmed("tenant", self.now[0])
        self.now[0] += 29
        s._alert_unconfirmed()
        self.assertNotIn("spool_unconfirmed", self.events(s))
        self.assertNotIn("spool_confirmed", self.events(s))  # nothing was raised

    def test_refused_reports_change_nothing(self) -> None:
        s = self.forwarding()
        began = self.now[0]
        self.now[0] += 10
        s.report_confirmed("tenant", began + 5)
        for stream, at in (("preauth", began + 6), ("tenant", True), ("tenant", float("nan")),
                           ("tenant", float("inf")), ("tenant", "1005"), ("tenant", began + 4),
                           ("tenant", began + 11)):
            with self.subTest(stream=stream, at=at), self.assertRaises(RecordRefused):
                s.report_confirmed(stream, at)
        self.assertEqual(s._confirmed_at, began + 5)
        s.report_confirmed("tenant", began + 5)  # a replay
        self.assertEqual(s._confirmed_at, began + 5)

    def test_before_this_run_or_without_forwarding_is_refused(self) -> None:
        s = self.forwarding()
        with self.assertRaises(RecordRefused):
            s.report_confirmed("tenant", self.now[0] - 1)  # before this run: nothing carries over a restart
        plain = self.restart(s)  # no store: steps 5 and 7 never ran, so it may not forward
        with self.assertRaises(SpoolNotServing):
            plain.report_confirmed("tenant", self.now[0])

    def test_confirmation_is_in_memory_only(self) -> None:
        s = self.forwarding()
        s.report_confirmed("tenant", self.now[0])
        s.close()
        self.now[0] += 100
        s = self.forwarding()
        self.now[0] += 30
        s._alert_unconfirmed()
        self.assertIn("spool_unconfirmed", self.events(s))

    def test_no_alert_for_a_file_that_is_not_serving(self) -> None:
        s = self.forwarding()
        s.fail_closed("x")
        self.now[0] += 400
        s._alert_unconfirmed()
        self.assertNotIn("spool_unconfirmed", self.events(s))


if __name__ == "__main__":
    unittest.main()
