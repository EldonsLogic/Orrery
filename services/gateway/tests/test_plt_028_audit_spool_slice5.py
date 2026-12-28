"""PLT-028 slice 5, on #1119 (the Medium of the review for Eldon, 6523863726, and its Lows): an `unknown` whose late
outcome may be lost carries a mark, and the finish event says the state of the late file, its log, its bound and the
4.7 comparison. Also the store rule of runbook "Leaving `failed_closed`" step 6 in the test store: the two guards of
its exception (F4 of the fix-check 6523998357) and rule (e) in either order (Low 3 c).

Real files on disk; a fake sender and a fake store; no network.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice4 as s4  # noqa: E402

from gateway.spool import SpoolError, StoreCheckpoint  # noqa: E402
from gateway.spool import drain as drain_mod, late_start  # noqa: E402

FIELDS, OK = s4.FIELDS, s4.OK


class Case(s4.Case):
    def two_late(self) -> None:
        """w1 and w2 fail closed, both outcomes written late, one TX10 COMMIT each; `.failed` stays."""
        s = self.start()
        for audit_id in ("w1", "w2"):
            s.write_intent(audit_id, "t1", FIELDS)
        s.fail_closed("from_plt_032")
        for audit_id in ("w1", "w2"):
            s.record_outcome(audit_id, OK)
        s.close()

    def unknowns(self) -> list[tuple]:
        return [(i.audit_id, i.flags) for i in self.sender.items if i.kind == "unknown"]

    def finish(self) -> dict:
        self.assertEqual(self.told[-1][1]["outcome"], "finished")
        return self.told[-1][1]


class LateLossTests(Case):
    """Medium 1: the late `-wal` tail and the late-row bound can take an outcome with them; the unknown says so."""

    def test_a_late_wal_cut_short_marks_the_unknown_whose_outcome_was_there(self) -> None:
        """The reviewer's first case: the late -wal cut 100 bytes short loses w2's late outcome."""
        self.two_late()
        wal = self.late_path() + "-wal"
        os.truncate(wal, os.path.getsize(wal) - 100)
        report = self.run_drain()
        self.assertEqual(self.unknowns(), [("w2", ("late_log_tail:unread_bytes",))])
        self.assertTrue(report.finish_audited)
        self.assertEqual((self.finish()["late_file"], self.finish()["late_log_tail"]), ("rows", "unread_bytes"))

    def test_each_state_of_the_late_log_and_a_whole_one(self) -> None:
        self.failed_with_open_rows()  # w2 open with no outcome anywhere: its late outcome may be in a lost tail
        real = late_start.wal_walk

        def late_walk(result):
            return lambda fd, **kw: real(fd, **kw) if kw.get("older_frames_read") else result  # the tenant's is real

        for state, result in (("not_walked", (None, True)), ("unread_bytes", (100, True)),
                              ("no_commit", (0, False)), ("ends_at_commit", None)):
            with self.subTest(state), mock.patch.object(late_start, "wal_walk", late_walk(result) if result else real):
                report = self.run_drain()
                self.assertEqual((report.late_tail, self.finish()["late_log_tail"]), (state, state))
                self.assertEqual(self.unknowns(), [("w2", () if result is None else (f"late_log_tail:{state}",))])
        self.assertIn("the late -wal ends at a readable commit (a late log cut exactly at a commit would not show)",
                      report.summary())

    def bound(self, cap: int, over: int) -> None:
        with mock.patch.object(late_start, "LATE_ROWS_CAP", cap):
            report = self.run_drain()
        reached = cap == 1
        self.assertEqual(self.unknowns(), [("w2", ("late_rows_limit_reached",) if reached else ())])
        self.assertEqual(report.held_back["late_rows_over_the_7_4_bound"], over)
        self.assertEqual(self.finish()["late_rows_limit"], "reached" if reached else "not_reached")

    def test_the_late_row_bound_over_it(self) -> None:
        """The reviewer's second case: bound 1, two late rows; w2's outcome is past the bound."""
        self.two_late()
        self.bound(1, 1)

    def test_the_late_row_bound_at_it_and_under_it(self) -> None:
        """A file exactly at the bound: the writer adds no row at `count >= LATE_ROWS_CAP` (`late.py`), so w2's
        outcome may never have been written. One row under a bound of 2: no mark."""
        self.failed_with_open_rows()
        self.bound(1, 0)
        self.bound(2, 0)

    def test_a_late_row_read_and_verified_is_never_marked_lost(self) -> None:
        """After a mismatch w1's late row is evidence: it was read with its MAC verified, and (audit_id, phase) is the
        late table's key, so no other outcome of w1 can be in the lost tail; w2 is marked."""
        self.failed_with_open_rows()
        with open(self.late_path() + "-wal", "ab") as f:
            f.write(os.urandom(100))
        Path(self.db + ".wt_stopped.store_mismatch").write_text("")
        answer = StoreCheckpoint(4, self.chain_at(4), 4, self.chain_at(4), base.INSTANCE, "tenant")
        self.run_drain(store=s4.Store(answer))
        self.assertEqual(self.unknowns(), [("w2", ("late_log_tail:unread_bytes",)),
                                           ("w1", ("late_outcome_in_evidence",))])

    def test_a_late_row_read_but_not_believed_is_said_on_its_unknown(self) -> None:
        self.failed_with_open_rows()
        conn = self.late_conn()
        conn.execute("UPDATE late SET row_mac = zeroblob(32)")
        conn.close()
        self.run_drain()
        self.assertEqual(sorted(self.unknowns()), [("w1", ("late_outcome_not_believed",)), ("w2", ())])


class FinishEventTests(Case):
    """Low 1: the finish event says the late file, its log, its bound and the 4.7 comparison, in fixed words."""

    def test_a_late_file_not_read_is_said_in_the_event(self) -> None:
        self.failed_with_open_rows()
        os.chmod(self.late_path(), 0o644)
        self.run_drain()
        self.assertEqual({k: self.finish()[k] for k in ("late_file", "late_log_tail", "late_rows_limit")},
                         {"late_file": "late_file_not_ours", "late_log_tail": "not_read", "late_rows_limit": "not_read"})

    def test_no_late_file_is_said_as_absent_with_nothing_read(self) -> None:
        """Absent is not a whole log: nothing was read (a late file removed whole looks the same: runbook step 6)."""
        s = self.start()
        s.write_intent("w2", "t1", FIELDS)
        s.fail_closed("from_plt_032")
        s.close()
        self.run_drain()
        self.assertEqual({k: self.finish()[k] for k in ("late_file", "late_log_tail", "late_rows_limit")},
                         {"late_file": "absent", "late_log_tail": "not_read", "late_rows_limit": "not_read"})
        self.assertEqual(self.unknowns(), [("w2", ())])

    def test_every_answer_of_the_4_7_comparison_is_said(self) -> None:
        self.failed_with_open_rows()
        agrees = StoreCheckpoint(4, self.chain_at(4), 4, self.chain_at(4), base.INSTANCE, "tenant")
        differs = StoreCheckpoint(2, bytes(32), 2, bytes(32), base.INSTANCE, "tenant")
        marker = Path(self.db + drain_mod.STOP_MARKER_INFIX + drain_mod.MISMATCH)
        self.run_drain()
        self.assertEqual(self.finish()["store"], "no_store_checkpoint")
        self.run_drain(store=s4.Store(agrees))
        self.assertEqual(self.finish()["store"], "agrees")
        self.run_drain(store=s4.Store(differs))
        self.assertEqual(self.finish()["store"], "mismatch_now")
        marker.write_bytes(b"")
        self.run_drain(store=s4.Store(agrees))
        self.assertEqual(self.finish()["store"], "marker")
        marker.unlink()
        self.tamper("DELETE FROM checkpoint")
        self.run_drain(store=s4.Store(agrees))
        self.assertEqual(self.finish()["store"], "not_compared")  # never read as "no mismatch"

    def test_a_preauth_file_has_no_late_file_and_says_so(self) -> None:
        p = s4.SpoolFile.start(self.dir, stream="preauth", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                               clock=lambda: base.TS)
        p.fail_closed("from_plt_032")
        p.close()
        self.run_drain(stream="preauth")
        self.assertEqual((self.finish()["late_file"], self.finish()["late_log_tail"]),
                         ("not_for_this_stream", "not_read"))


class StoreRuleTests(Case):
    """F4: the two guards of the exception in the test store; Low 3 c: rule (e) holds in either order."""

    def answer(self, wm: int, head: int) -> StoreCheckpoint:
        return StoreCheckpoint(wm, self.chain_at(wm), head, self.chain_at(head), base.INSTANCE, "tenant")

    def test_a_row_above_the_watermark_is_not_lifted_when_the_marker_is_removed(self) -> None:
        """Under the same store checkpoint only the `above_watermark` flag holds seq 3 and 4 (F1, F4)."""
        self.failed_with_open_rows()
        store = s4.RuleStore()
        store.checkpoint = self.answer(2, 2)
        marker = Path(self.db + ".wt_stopped.store_mismatch")
        marker.write_text("")
        self.run_drain(store=s4.Store(store.checkpoint), sender=store)
        view = store.tenant_view()
        marker.unlink()
        self.run_drain(store=s4.Store(store.checkpoint))
        self.assertEqual([i.seq for i in self.sender.items if i.kind == "record"], [1, 2, 3, 4])  # the drain alone
        self.run_drain(store=s4.Store(store.checkpoint), sender=store)
        self.assertEqual(store.tenant_view(), view)

    def test_a_store_checkpoint_changed_to_another_answer_lifts_nothing(self) -> None:
        """F4: not only a lost checkpoint; any change the drain's records did not make."""
        self.failed_with_open_rows()
        store = s4.RuleStore()
        store.checkpoint = self.answer(2, 2)
        self.run_drain(store=s4.Store(store.checkpoint), sender=store, keys=base.FakeKeys(unloadable=("k1",)))
        view = store.tenant_view()
        store.checkpoint = self.answer(4, 4)
        sent = store.new
        self.run_drain(store=s4.Store(store.checkpoint), sender=store)
        self.assertGreater(store.new, sent)
        self.assertEqual(store.tenant_view(), view)

    def test_an_equal_late_row_sent_after_its_record_is_not_a_second_outcome(self) -> None:
        """Low 3 c: run 1 hands the record and holds the equal late row back; in run 2 the chain breaks, so the record
        goes as evidence and the late row as `late` flagged `twin_not_verified`. The tenant sees one outcome."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s._conn = s4.s2b9._TookThenRaises(s._conn, "", s4.IOERR)
        self.assertIsNone(s.record_outcome("w1", OK))
        s.close()
        store = s4.RuleStore()
        self.run_drain(sender=store)
        view = store.tenant_view()
        self.tamper("UPDATE records SET chain = zeroblob(32) WHERE seq = 1")
        self.run_drain(sender=store)
        self.assertIn(("late", "twin_not_verified"), [i.flags for i in store.best.values() if i.kind == "late"])
        self.assertEqual(store.tenant_view(), view)


class EarlierLowTests(Case):
    """#1116 L1 (Sonnet 5.6 read): a late `-wal` left without its main file may hold the rows; never counted as 0."""

    def test_a_late_side_file_alone_is_never_counted_as_no_late_row(self) -> None:
        self.start().close()  # a tenant file that served: without one the read fails for another reason
        for side in ("-wal", "-journal"):
            with self.subTest(side):
                path = self.late_path() + side
                Path(path).write_bytes(b"x" * 64)
                os.chmod(path, 0o600)
                s = self.start()
                with self.assertRaises(SpoolError):
                    s.late_rows()
                s.close()
                os.unlink(path)
                for marker in Path(self.dir).glob("*.failed"):
                    marker.unlink()


if __name__ == "__main__":
    unittest.main()
