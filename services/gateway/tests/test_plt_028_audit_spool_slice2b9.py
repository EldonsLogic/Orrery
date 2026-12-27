"""PLT-028 slice 2b-9: the open small findings of 2b-7 and 2b-8 (gateway-audit-spool.md 4.1, 4.2, 5.4, 7.2).

The stop deadline inside a round (Low 1 of the read of #1108), the words after a COMMIT that took or may have taken
(N1 of the fix-check of #1112), the words of `outcome_in_main_file` (its M1 residual), tests for the six breakages that
survived that fix-check (C2, C3, C5, C6, C15, C16), and the tests Lows 3 and 4 of the read of #1108 named.

Real files on disk. Clocks are patched; nothing sleeps.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b7 as s2b7  # noqa: E402
import test_plt_028_audit_spool_slice2b8 as s2b8  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn  # noqa: E402

from gateway.spool import AdmissionRefused, SpoolNotServing  # noqa: E402
from gateway.spool import buffer, late, ledger  # noqa: E402

FIELDS, OK, TS = s2b8.FIELDS, s2b8.OK, s2b8.TS
FULL, IOERR, BUSY = s2b8.FULL, s2b8.IOERR, s2b8.BUSY
MAYBE = "not confirmed written; {n} may be in the tenant file (their COMMIT took or may have taken)"


class _TookThenRaises(_FailingConn):
    """The real COMMIT runs and takes, then the call raises (an I/O error SQLite reports after the write)."""

    def execute(self, sql, *args):
        result = self._real.execute(sql, *args)
        if sql == "COMMIT":
            raise self._exc
        return result


class Case(s2b8.Case):
    plant_outcome = s2b8.ReviewRound1Tests.plant_outcome
    inject = s2b8.AlreadyWrittenTests.inject

    def foreign_late_file(self) -> None:
        """Another writer's late file, put there after the start: TX10 never writes into it (`late_file_refused`)."""
        Path(self.late_path()).write_bytes(b"")

    def page(self, s, event: str) -> str:
        found = [detail for name, detail in s.pages if name == event]
        self.assertEqual(len(found), 1, (event, s.pages))
        return found[0]

    def in_tenant_file(self, *audit_ids: str) -> list[str]:
        marks = ",".join("?" * len(audit_ids))
        return [r["audit_id"] for r in self.rows(f"SELECT audit_id FROM records WHERE audit_id IN ({marks}) "
                                                  "ORDER BY seq", audit_ids)]

    def fresh(self) -> None:
        import tempfile
        self.dir = tempfile.mkdtemp(dir=self._tmp.name)
        self.db = os.path.join(self.dir, "spool-tenant.db")


class StopDeadlineTests(Case):
    """Point 1 (Low 1 of the read of #1108): 7.2's 30 s is looked at before each outcome, not only between rounds."""

    def test_no_attempt_starts_after_the_deadline_and_the_rest_is_paged(self) -> None:
        s = self.start()
        for i in range(10):
            s.write_intent(f"w{i}", f"t{i}", FIELDS)
            with self.failing(s, FULL):
                self.assertIsNone(s.record_outcome(f"w{i}", OK))
        real, started = s._close_open_row, []

        def slow(*args, **kw):  # the clock moves DURING the attempt, not in a sleep: 4.9 s, then it commits
            started.append(self.now[0])
            self.now[0] += 4.9
            return real(*args, **kw)

        begin = self.now[0]
        with mock.patch.object(s, "_close_open_row", slow), mock.patch.object(buffer, "_sleep", lambda _: None):
            s.close()
        self.assertEqual(len(started), 7)  # at +0, +4.9, ... +29.4; none at +34.3
        self.assertTrue(all(t < begin + 30 for t in started))
        self.assertLessEqual(self.now[0] - begin, 30 + 4.9)  # past 30 s by one attempt at most
        self.assertEqual(len(self.outcomes()), 7)
        self.assertEqual(self.page(s, "outcomes_lost"), "tenant: 3 outcomes were never written; their rows stay open")
        self.assertEqual(len(self.open_ids()), 3)  # TX6 closes them at the next start (7.2)


class UnresolvedCommitWordsTests(Case):
    """Point 2 (N1 of the fix-check of #1112): never "never written" or "in memory only" about a row that may be in the
    tenant file."""

    def test_after_a_tx2_commit_that_took_and_raised(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        self.foreign_late_file()
        real = s._conn
        s._conn = _TookThenRaises(real, "", IOERR)
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual((s.state, self.in_tenant_file("w1")), ("failed_closed", ["w1", "w1"]))  # intent and outcome
        self.assertEqual(self.page(s, "outcomes_held"), "tenant: 1 outcomes in memory; the tx2 COMMIT that stopped "
                                                        "the file may have written one of them to the tenant file")
        self.assertEqual(self.page(s, "late_file_refused"), "tenant: a late file is there that this run did not "
                         "create; 1 rows in memory, " + MAYBE.format(n=1))
        s.close()
        self.assertEqual(self.page(s, "outcomes_lost"), "tenant: 1 outcomes were " + MAYBE.format(n=1) +
                         "; their rows stay open, except where that COMMIT took")
        self.assertFalse([p for p in s.pages if "never written" in p[1] or "in memory only" in p[1]], s.pages)

    def test_after_a_tx2_committed_into_a_file_then_replaced(self) -> None:
        """The outcome is in the file opened at start, which a copy then replaced (`fenced`, never written late)."""
        s, hook = self.hooked()
        s.write_intent("w1", "t1", FIELDS)
        hook["tx2.before_commit"] = lambda: (shutil.copy(self.db, self.db + ".copy"),
                                             os.replace(self.db + ".copy", self.db))
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual(s.state, "fenced")
        self.assertIn("may have written one of them to the tenant file", self.page(s, "outcomes_held"))
        s.close()
        self.assertEqual(self.page(s, "outcomes_lost"), "tenant: 1 outcomes were " + MAYBE.format(n=1) +
                         "; their rows stay open, except where that COMMIT took")

    def test_buffered_records_after_a_tx9_commit_that_took_and_raised(self) -> None:
        s = self.start()
        self.buffering(s, "b1", "b2")
        self.foreign_late_file()
        real = s._conn
        s._conn = _TookThenRaises(real, "", IOERR)
        with self.assertRaises(SpoolNotServing):
            s.flush_batch()
        self.assertEqual((s.state, self.in_tenant_file("b1", "b2")), ("failed_closed", ["b1", "b2"]))
        self.assertEqual(self.page(s, "buffered_records_held"), "tenant: 2 records in memory; the tx9 COMMIT that "
                         "stopped the file may have written up to one batch of them to the tenant file")
        s.close()
        self.assertEqual(self.page(s, "late_file_refused"), "tenant: a late file is there that this run did not "
                         "create; 2 rows in memory, " + MAYBE.format(n=2))
        self.assertEqual(self.page(s, "buffered_records_lost"), "tenant: 2 records were " + MAYBE.format(n=2))

    def test_records_written_late_after_a_tx9_commit_say_they_may_be_in_both(self) -> None:
        s = self.start()
        self.buffering(s, "b1", "b2")
        s._conn = _TookThenRaises(s._conn, "", IOERR)
        with self.assertRaises(SpoolNotServing):
            s.flush_batch()
        self.assertTrue(s.write_late())
        self.assertEqual(self.page(s, "late_rows_written"), "tenant: 0 outcomes, 2 records; 2 records after a TX9 "
                         "COMMIT that took or may have taken, so maybe also in the tenant file")
        self.assertEqual(s._buffer_unknown, 0)

    def test_c16_a_refusal_without_any_unresolved_commit_says_never_written(self) -> None:
        """C16: the words follow what may be written, not the refusal itself."""
        s = self.start()
        self.failed_mid_request(s, "w1", FULL)
        self.foreign_late_file()
        s.fail_closed("from_plt_032")
        self.assertFalse(s.write_late())
        self.assertEqual(self.page(s, "late_file_refused"), "tenant: a late file is there that this run did not "
                                                            "create; 1 rows in memory only")
        s.close()
        self.assertEqual(self.page(s, "outcomes_lost"), "tenant: 1 outcomes were never written; their rows stay open")

    def test_c15_a_late_commit_whose_rollback_fails_is_unresolved(self) -> None:
        """C15: TX10's COMMIT fails without an I/O error and the ROLLBACK does not end the transaction: whether it
        took is not known, so close() never says "never written"."""
        real_connect = late._connect

        class BusyNoRollback(_FailingConn):
            def execute(self, sql, *args):
                if sql == "COMMIT":
                    raise BUSY
                if sql == "ROLLBACK":
                    return None  # did not end it: `in_transaction` stays true
                return self._real.execute(sql, *args)

        s = self.start()
        self.failed_mid_request(s, "w1", FULL)
        with mock.patch.object(late, "_connect", lambda uri: BusyNoRollback(real_connect(uri), "", BUSY)):
            s.fail_closed("from_plt_032")
            self.assertFalse(s.write_late())
        self.assertTrue(s._late_unresolved)
        s.close()
        self.assertEqual(self.page(s, "outcomes_lost"), "tenant: 1 outcomes were not confirmed written; some may be "
                                                        "in spool-late.db; their rows stay open")


class MainFileLookTests(Case):
    """Point 3 and the breakages C2, C3, C5 and C6 of the look in the stopped file (late.py `_held_in_main_file`)."""

    def body(self, s, **changes) -> bytes:
        record = json.loads(s._outcome_body(dict(FIELDS), "w1", "t1", 999, "k1", s._tx2_fields(OK), TS))
        record.update(changes)
        return json.dumps(record, sort_keys=True, separators=(",", ":")).encode()

    def test_the_same_row_page_says_what_is_not_known(self) -> None:
        """M1 residual, closed in slice 3 (2b-9 question 2, answer (a)): an equal row whose chain does not verify (here
        planted, chain of zeros) no longer settles the held outcome; it is written late too, and paged."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.fail_closed("from_plt_032")
        self.plant_outcome(s, self.body(s))
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual(self.page(s, "outcome_unverified_in_main_file"), "tenant: w1: the same result is in the "
                         "tenant file, but its chain does not verify; the held one goes to the late file too")
        self.assertNotIn("outcome_in_main_file", self.events(s))
        self.assertEqual([r["audit_id"] for r in self.late()], ["w1"])

    def test_c2_c3_a_row_that_differs_only_in_ts_tenant_or_instance_is_not_the_same(self) -> None:
        for field, value in (("ts", "2026-12-27T00:00:00.001Z"), ("tenant_id", "t2"), ("instance_id", "gw-other")):
            with self.subTest(field=field):
                self.fresh()
                s = self.start()
                s.write_intent("w1", "t1", FIELDS)
                s.fail_closed("from_plt_032")
                self.plant_outcome(s, self.body(s, **{field: value}))
                self.assertIsNone(s.record_outcome("w1", OK))
                self.assertIn("outcome_differs_from_main_file", self.events(s))
                self.assertNotIn("outcome_in_main_file", self.events(s))
                self.assertEqual([(b["audit_id"], b[field]) for b in self.bodies()],
                                 [("w1", TS if field == "ts" else "t1" if field == "tenant_id" else s.instance_id)])

    def test_c5_a_wal_replaced_while_the_look_connects_leaves_the_outcome_unchecked(self) -> None:
        """The second look, after `connect`: a `-wal` replaced in between (same bytes, another inode) is not read."""
        s = self.start()
        self.inject(s, OK)  # the same row is in the file: settled if the look passes
        s.fail_closed("from_plt_032")
        real = sqlite3.connect
        wal = self.db + "-wal"

        def connect(database, *args, **kw):
            if isinstance(database, str) and database.endswith("?mode=ro"):
                shutil.copy(wal, wal + ".copy")
                os.replace(wal + ".copy", wal)
            return real(database, *args, **kw)

        self.assertTrue(os.path.exists(wal))
        with mock.patch.object(late.sqlite3, "connect", connect):
            done = s.write_late()
        self.assertTrue(done, s.pages)
        self.assertIn("late_outcomes_unchecked", self.events(s))
        self.assertNotIn("outcome_in_main_file", self.events(s))
        self.assertEqual([b["audit_id"] for b in self.bodies()], ["w1"])

    def test_c6_the_differs_page_comes_once_though_tx10_is_retried(self) -> None:
        s, hook = self.hooked()
        s.write_intent("w1", "t1", FIELDS)
        s.fail_closed("from_plt_032")
        self.plant_outcome(s, self.body(s, status=500))

        def no_room():
            raise OSError(28, "No space left on device")

        hook["late.before_create"] = no_room
        self.assertIsNone(s.record_outcome("w1", OK))
        self.assertIn("late_write_failing", self.events(s))
        self.assertEqual(self.late(), [])
        self.assertTrue(s.write_late())
        self.assertEqual(self.events(s).count("outcome_differs_from_main_file"), 1)
        self.assertEqual([(b["audit_id"], b["status"]) for b in self.bodies()], [("w1", 201)])


class LowThreeAndFourTests(Case):
    """Points 5 and 6 (Lows 3 and 4 of the read of #1108)."""

    def test_reads_in_flight_take_no_place_of_the_writes_cap(self) -> None:
        """(P) The 256 places bound the writes, whose outcomes 4.2 keeps in memory; a read in flight is not one."""
        s = self.start()
        with mock.patch.object(ledger, "WRITES_IN_FLIGHT_CAP", 2):
            for tenant in ("t1", "t2", "t3"):
                s.begin_read(s.issue_audit_id(), tenant)
            s.write_intent("w1", "t1", FIELDS)
            s.write_intent("w2", "t2", FIELDS)
            with self.assertRaises(AdmissionRefused) as refused:
                s.write_intent("w3", "t3", FIELDS)
        self.assertEqual(refused.exception.reason, "writes_in_flight_cap")

    def test_a_new_failure_keeps_the_backoff_of_the_outcomes_already_waiting(self) -> None:
        s = self.start()
        self.kept_after_failure(s, "w1", BUSY)
        with self.failing(s, BUSY):
            for step in (0.1, 0.2):  # two failed rounds: the delay is 0.4 s
                self.now[0] += step
                self.assertFalse(s.retry_outcomes())
            self.now[0] += 0.3
        s.write_intent("w2", "t1", FIELDS)
        with self.failing(s, BUSY):
            s.record_outcome("w2", OK)  # its first failure: neither resets nor postpones
            self.assertAlmostEqual(s._outcome_wait(), 0.1)
            self.now[0] += 0.1
            self.assertFalse(s.retry_outcomes())
        self.assertAlmostEqual(s._outcome_wait(), 0.8)  # doubled from 0.4, not from a reset 0.1

    def test_a_first_attempt_that_the_stop_drain_took_returns_none_and_pages_nothing(self) -> None:
        """Low 4 probe: the drain takes every kept outcome, also one whose first attempt has not run yet; that
        attempt then finds it written. The docstring said None meant kept and paged; it now names this case."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        real, drained = s._attempt, []

        def attempt(audit_id):
            if not drained:  # the stop drain wins the writer lock before this call's first attempt
                drained.append(None)
                drained[0] = s.retry_outcomes(due_only=False)
            return real(audit_id)

        pages = len(s.pages)
        with mock.patch.object(s, "_attempt", attempt):
            self.assertIsNone(s.record_outcome("w1", OK))
        self.assertEqual((drained, s.kept_outcomes(), len(self.outcomes()), self.open_ids()), ([True], 0, 1, []))
        self.assertEqual(s.pages[pages:], [])


if __name__ == "__main__":
    unittest.main()
