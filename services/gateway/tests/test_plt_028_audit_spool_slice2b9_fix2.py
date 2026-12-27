"""PLT-028 slice 2b-9, fix round 2 of #1114 (gateway-audit-spool.md 4.1, 4.2, 5.2 step 5, 7.2).

N1 of the fix-check: the flusher's counts step (one TX4 per tenant) stops once `close()` has begun, and keeps the
window start of each tenant it skips for the drain's own counts; its late write after a flush does not start either.
The drain keeps at least 25 s after the join (`SHUTDOWN_FLUSH_FLOOR_SECONDS`), so one slow last operation of the
flusher alone cannot use up the drain's time. B6 and B7 of the fix-check are pinned.

Real files on disk. Clocks are patched; nothing sleeps.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b9 as s2b9  # noqa: E402
import test_plt_028_audit_spool_slice2b9_fix1 as fix1  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn  # noqa: E402

from gateway.spool import SpoolNotServing  # noqa: E402
from gateway.spool import aggregates, buffer  # noqa: E402

FIELDS, OK, FULL, BUSY, IOERR = s2b9.FIELDS, s2b9.OK, s2b9.FULL, s2b9.BUSY, s2b9.IOERR
TENANTS = [f"t{i}" for i in range(8)]


class _Join:
    """Stands in for the flusher thread: `close()` began while it ran `step`, which `join()` finishes."""

    def __init__(self, step) -> None:
        self.step = step

    def join(self) -> None:
        step, self.step = self.step, lambda: None
        step()


class Case(fix1.Case):
    def setUp(self) -> None:
        super().setUp()  # the 60 s step reads the fake clock too: a machine up for under 15 minutes had no step due
        patch = mock.patch.object(aggregates, "_monotonic", lambda: self.now[0])
        patch.start()
        self.addCleanup(patch.stop)

    def counting(self, s) -> None:
        """One refusal count for each of 8 tenants, due for the 60 s step; the wall clock moves with the fake one."""
        s._clock = lambda: f"w{self.now[0]:.1f}"
        s._window_start, s._aggregated_at = "w0", self.now[0] - 100
        with s._ledger.mutex:
            for tenant_id in TENANTS:
                s._ledger.refused[(tenant_id, "R", "guard_unreadable")] += 1

    def slow_counts(self, s, starts: list[float]):
        """Each TX4 takes 4.9 s of the fake clock; `close()` begins during the first (`_stopping` set then)."""
        real = s._write_aggregate

        def tx4(*args, **kw):
            starts.append(self.now[0])
            s._stopping = True
            self.now[0] += 4.9
            return real(*args, **kw)

        return tx4

    def aggregate_rows(self) -> list[tuple[str, str, str]]:
        import json
        return [(b["tenant_id"], b["window_start"], b["window_end"]) for b in
                (json.loads(r["body"]) for r in self.rows("SELECT body FROM records WHERE phase = 'aggregate' "
                                                          "ORDER BY seq"))]


class N1CountsStepTests(Case):
    """N1 (Medium): no TX4 of the flusher starts once `close()` has begun; the drain writes the rest."""

    def test_the_counts_step_starts_no_tx4_after_close_begins(self) -> None:
        s = self.start()
        self.counting(s)
        starts: list[float] = []
        waits = iter([True, False])
        with mock.patch.object(s, "_flusher_wait", lambda *a: next(waits)), \
                mock.patch.object(s, "_outcome_wait", lambda: float("inf")), \
                mock.patch.object(s, "flush_batch", lambda: 0), \
                mock.patch.object(s, "_write_aggregate", self.slow_counts(s, starts)):
            s._run_flusher()
        self.assertEqual(len(starts), 1)  # the one running when close() began; was 8 (39.2 s)
        self.assertEqual(self.aggregate_rows(), [("t0", "w0", "w1000.0")])
        self.assertEqual(s._windows, {t: "w0" for t in TENANTS[1:]})
        self.now[0] += 1
        s._stop_flusher_and_drain()  # the drain's counts: every one, from each skipped tenant's own start
        self.assertEqual(self.aggregate_rows()[1:], [(t, "w0", "w1005.9") for t in TENANTS[1:]])
        self.assertEqual(s._windows, {})
        self.assertEqual(s._ledger.refused - s._ledger.written, {})

    def test_eight_slow_tx4_at_close_lose_no_outcome_and_no_record(self) -> None:
        """The probe of N1: old order wrote all of it; #1114 before this round paged the outcome lost and sent the
        records to spool-late.db, so the next start failed closed."""
        s = self.start()
        self.kept(s, "w0")
        self.buffering(s, "b1", "b2")
        self.counting(s)
        starts: list[float] = []
        joined: list[float] = []
        begin = self.now[0]

        def last_round() -> None:  # `close()` began during the first TX4 of the flusher's counts step
            s._stopping = False
            s._write_due_aggregates()
            joined.append(self.now[0])

        s._flusher = _Join(last_round)
        with mock.patch.object(s, "_write_aggregate", self.slow_counts(s, starts)), \
                mock.patch.object(buffer, "_sleep", lambda _: None):
            s.close()
        self.assertEqual(len(starts), 8)  # 1 in the join, 7 by the drain once its flush and TX2 are done
        self.assertLess(joined[0] - begin, 5)  # the join was one TX4: was 39.2 s
        self.assertNotIn("outcomes_lost", self.events(s))
        self.assertNotIn("buffered_records_lost", self.events(s))
        self.assertEqual((len(self.outcomes()), self.in_tenant_file("b1", "b2"), self.late()), (1, ["b1", "b2"], []))
        self.assertEqual(len(self.aggregate_rows()), 8)
        self.assertTrue(self.start().ready)  # no late file: the next start serves

    def test_the_flusher_starts_no_late_write_after_close_begins(self) -> None:
        s = self.start()
        self.buffering(s, "b1", "b2")
        waits = iter([True, False])
        real, late = s.flush_batch, []

        def flush():  # close() begins during this TX9, which then stops the file
            s._stopping = True
            with self.failing(s, IOERR):
                return real()

        with mock.patch.object(s, "_flusher_wait", lambda *a: next(waits)), \
                mock.patch.object(s, "_outcome_wait", lambda: float("inf")), \
                mock.patch.object(s, "flush_batch", flush), \
                mock.patch.object(s, "write_late", lambda **kw: late.append(kw)):
            s._run_flusher()
        self.assertEqual((s.state, late), ("failed_closed", []))  # was one TX10 attempt
        s.close()  # its own TX10 writes them, once
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["b1", "b2"])
        self.assertNotIn("buffered_records_lost", self.events(s))


class DrainFloorTests(Case):
    """The second question of the brief: a join that used the whole 30 s in one operation still leaves the drain its
    tries (at least 25 s after the join)."""

    def test_a_40_s_join_still_writes_the_kept_outcome_and_the_buffer(self) -> None:
        s = self.start()
        self.kept(s, "w0")
        self.buffering(s, "b1", "b2")
        s._flusher = _Join(lambda: self.now.__setitem__(0, self.now[0] + 40))
        with mock.patch.object(buffer, "_sleep", lambda _: None):
            s.close()
        self.assertNotIn("outcomes_lost", self.events(s))
        self.assertEqual((len(self.outcomes()), self.in_tenant_file("b1", "b2"), self.late()), (1, ["b1", "b2"], []))
        self.assertTrue(self.start().ready)

    def test_a_29_s_join_still_retries_a_failed_attempt(self) -> None:
        """Not worse than 31 s: the floor counts from the end of the join, not only when 30 s have passed."""
        s = self.start()
        self.kept(s, "w0")
        s._flusher = _Join(lambda: self.now.__setitem__(0, self.now[0] + 29))
        real, tries = s._close_open_row, []

        def attempt(*args, **kw):  # 1 s each; the first in the drain is BUSY
            tries.append(self.now[0])
            self.now[0] += 1
            if len(tries) == 1:
                raise BUSY
            return real(*args, **kw)

        with mock.patch.object(s, "_close_open_row", attempt), \
                mock.patch.object(buffer, "_sleep", lambda d: self.now.__setitem__(0, self.now[0] + d)):
            s.close()
        self.assertEqual(len(tries), 2)
        self.assertNotIn("outcomes_lost", self.events(s))
        self.assertEqual(len(self.outcomes()), 1)

    def test_a_short_join_keeps_the_30_s_from_close(self) -> None:
        """The floor never lengthens the stop after a short join: the pin of fix round 1 holds."""
        s = self.start()
        self.kept(s, *(f"w{i}" for i in range(10)))
        real, started = s._close_open_row, []

        def slow(*args, **kw):
            started.append(self.now[0])
            self.now[0] += 4.9
            return real(*args, **kw)

        begin = self.now[0]
        s._flusher = _Join(lambda: self.now.__setitem__(0, self.now[0] + 4.9))
        with mock.patch.object(s, "_close_open_row", slow), mock.patch.object(buffer, "_sleep", lambda _: None):
            s.close()
        self.assertEqual(len(started), 6)
        self.assertTrue(all(t < begin + 30 for t in started), (begin, started))


class CarriesPinTests(Case):
    """B6 and B7 of the fix-check (simulated COMMITs): only what the stopping COMMIT carried is "maybe written"."""

    def test_b6_an_empty_tx9_commit_never_hedges_a_record_buffered_during_it(self) -> None:
        s = self.start()

        class _BuffersThenFails(_FailingConn):
            def execute(self, sql, *args):
                if sql == "COMMIT":
                    with s._ledger.mutex:
                        s._ledger.enqueue(buffer.Buffered("b1", "t1", s2b9.TS, dict(FIELDS)))
                    raise self._exc
                return self._real.execute(sql, *args)

        s._conn = _BuffersThenFails(s._conn, "", IOERR)
        with self.assertRaises(SpoolNotServing):
            s.flush_batch()
        self.assertEqual((s.state, s._buffer_unknown), ("failed_closed", 0))
        self.assertEqual(self.page(s, "buffered_records_held"), "tenant: 1 records in memory only")

    def test_b7_a_tx2_commit_for_an_outcome_no_longer_kept_marks_nothing(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        self.foreign_late_file()

        class _ForgetsThenFails(_FailingConn):
            def execute(self, sql, *args):
                if sql == "COMMIT":
                    with s._ledger.mutex:
                        s._forget("w1")
                    raise self._exc
                return self._real.execute(sql, *args)

        s._conn = _ForgetsThenFails(s._conn, "", IOERR)
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual((s.state, s._kept_unknown), ("failed_closed", set()))


if __name__ == "__main__":
    unittest.main()
