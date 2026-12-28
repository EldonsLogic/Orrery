"""PLT-028 slice 2b-6d, the push that answers the round-1 review of #934 and Eldon's line-by-line review: M1 (the look
after COMMIT runs before the ledger settles), L1 (a symbolic link at the file's path), L3 (a path that cannot be looked
at pages once), T1 and T2 (mutations no test caught), Eldon's item 9 (= L2) and item 40 (= T3), and trap (i): the
marker of a gone or cut file only while the lock file at the path is this writer's. A replaced file stays `fenced`
without a marker: whether it gets one is open (Eldon's item 54).

Real files on disk; threads are ordered with hooks, never with sleeps.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b6d as d  # noqa: E402

from gateway.spool import (  # noqa: E402
    AckReceipt, EpochFenced, RecordRefused, SpoolCorrupt, SpoolError, SpoolFile, SpoolNotServing,
)

FIELDS, TS, OK = d.FIELDS, d.TS, d.OK


class Case(d.Case):
    def hooked(self, **kw) -> tuple[SpoolFile, dict]:
        hook: dict = {}
        s = self.start(test_hook=lambda point: hook.pop(point, lambda: None)(), environment="test", **kw)
        return s, hook

    def marker(self, path: str | None = None) -> dict | None:
        marker = Path((path or self.db) + ".corrupt")
        return json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else None


class AfterCommitLedgerTests(Case):
    """M1: a change between the check and `BEGIN`, found by the look after COMMIT. The batch, the counts and the ids
    are held, counted or refused, each once, never settled as if the call had passed."""

    def test_tx9_tenant_holds_its_batch_and_close_counts_it_once(self) -> None:
        s, hook = self.hooked()
        for i in range(3):
            self.assertIs(s.buffer_record(f"b{i}", "t1", FIELDS, OK), True)
        hook["tx9.before_commit"] = lambda: d._moved(self.db)
        with self.assertRaises(SpoolCorrupt):
            s.flush_batch()
        self.assertEqual(s.pages[-2:], [("corrupt", "main_file_gone"),
                                        ("buffered_records_held", "tenant: 3 records in memory; the tx9 COMMIT that "
                                         "stopped the file may have written up to one batch of them to the tenant "
                                         "file")])  # slice 2b-9 (N1): they are in the file that left the path
        self.assertEqual((len(s._ledger.buffer), s.audit_drop_count), (3, 0))
        s.close()  # slice 2b-8: TX10 writes them late (the lock file at the path is this writer's), none is dropped
        self.assertEqual((s.audit_drop_count, s.pages[-1]),
                         (0, ("late_rows_written", "tenant: 0 outcomes, 3 records; 3 records after a TX9 COMMIT that "
                                                   "took or may have taken, so maybe also in the tenant file")))
        pages = list(s.pages)
        s.close()  # a second close counts nothing more
        self.assertEqual((s.audit_drop_count, s.pages), (0, pages))
        os.rename(self.db + ".away", self.db)
        again = self.start()  # the next start refuses the file, so nothing in it is counted or sent again
        self.assertEqual((again.state, again.reason, again.audit_drop_count), ("corrupt", "corrupt_marker_present", 0))

    def test_tx9_preauth_counts_its_batch_once(self) -> None:
        hook: dict = {}
        p = self.preauth(test_hook=lambda point: hook.pop(point, lambda: None)(), environment="test")
        for i in range(3):
            self.assertIs(self.put(p, f"p{i}"), True)
        hook["tx9.before_commit"] = lambda: d._moved(p.path)
        with self.assertRaises(SpoolCorrupt):
            p.flush_batch()
        self.assertEqual(p.pages[-1], ("preauth_unrecorded", "preauth: 3 buffered records kept as counts"))
        self.assertEqual(p.refusal_counts(), {("t1", "R", "preauth_unrecorded"): 3})
        p.close()
        self.assertEqual(p.pages[-1], ("refusal_counts_lost", "preauth: 3 refusals are in no aggregate"))
        self.assertEqual([e for e, _ in p.pages].count("refusal_counts_lost"), 1)

    def test_tx4_keeps_its_counts_unwritten_and_close_pages_them(self) -> None:
        s, hook = self.hooked()
        with s._ledger.mutex:
            s._ledger.refused[("t1", "R", "over_share")] += 2
        hook["tx4.before_commit"] = lambda: d._renamed_over(self.db)
        with self.assertRaises(EpochFenced):
            s.write_aggregates()
        self.assertEqual(s._ledger.written, {})
        s.close()
        self.assertIn(("refusal_counts_lost", "tenant: 2 refusals are in no aggregate"), s.pages)

    def test_an_id_given_back_by_the_undo_is_never_used_after_the_stop(self) -> None:
        """`Ledger.__exit__` undoes the raises of a TX1 that did commit: its id is issued again. Harmless: every path
        that would use it is refused, and nothing reaches the disk."""
        s, hook = self.hooked()
        hook["tx1.before_commit"] = lambda: d._renamed_over(self.db)
        with self.assertRaises(EpochFenced):
            s.write_intent("n1", "t1", FIELDS)
        self.assertIn("n1", s._ledger.issued)  # given back by the undo; `issue_audit_id` never checks the state
        self.assertEqual(s._ledger.in_flight, {})
        before, pages = self.on_disk(), len(s.pages)
        self.assertRaises(SpoolNotServing, s.write_intent, "n1", "t1", FIELDS)
        self.assertRaises(SpoolNotServing, s.buffer_record, "n1", "t1", FIELDS, OK)
        self.assertRaises(SpoolNotServing, s.begin_read, "n1", "t1")
        self.assertRaises(SpoolNotServing, s.write_read_outcome, "n1", "t1", FIELDS, OK)
        self.assertEqual(len(s._ledger.buffer), 0)
        self.assertTrue(self.on_disk() == before)  # no diff of the bytes
        self.assertEqual(s.pages[pages:], [])


class StatFailsTests(Case):
    """L3 and T3: a path that cannot be looked at, with anything but "not found"."""

    def test_one_page_until_a_look_passes_again(self) -> None:
        s = self.start()
        with mock.patch.object(os, "stat", side_effect=PermissionError):
            for _ in range(3):
                self.assertRaises(SpoolError, s.write_aggregate, "", TS, TS, {})
        self.assertEqual([e for e, _ in s.pages].count("main_file_unseen"), 1)
        self.assertEqual(s.state, "serving")
        s.write_aggregate("", TS, TS, {})
        with mock.patch.object(os, "stat", side_effect=OSError(5, "EIO")):
            self.assertRaises(SpoolError, s.write_aggregate, "", TS, TS, {})
        # Eldon's D14 (slice 2b-6e): at most once a minute, also when a look that passes comes in between
        self.assertEqual([e for e, _ in s.pages].count("main_file_unseen"), 1)

    def test_at_tx0_it_ends_the_start_and_pages_without_a_marker(self) -> None:
        self.start().close()
        real, failing, pages = os.stat, [False], []

        def stat(path, *a, **kw):
            if failing[0] and str(path) == self.db:
                raise PermissionError(path)
            return real(path, *a, **kw)

        with mock.patch.object(os, "stat", stat), self.assertRaises(SpoolError):
            self.start(test_hook=lambda point: failing.__setitem__(0, point == "tx0.before_begin" or failing[0]),
                       environment="test", pager=lambda event, detail: pages.append(event))
        self.assertEqual(pages.count("main_file_unseen"), 1)
        self.assertEqual(list(Path(self.dir).glob("*.failed")) + list(Path(self.dir).glob("*.corrupt")), [])

    def test_item_40_only_the_stat_after_commit_of_tx2_fails(self) -> None:
        """Eldon's item 40 (and T3): `write_outcome` returns its `seq` and the file serves; the steps after COMMIT ran
        (the write's place is free), and it paged once."""
        s, hook = self.hooked(store=d.slice2b6c.FakeAuditStore())
        seq = s.write_intent("w1", "t1", FIELDS)
        real, failing = os.stat, [False]

        def stat(path, *a, **kw):
            if failing[0] and str(path) == self.db:
                raise PermissionError(path)
            return real(path, *a, **kw)

        hook["tx2.before_commit"] = lambda: failing.__setitem__(0, True)
        with mock.patch.object(os, "stat", stat):
            self.assertEqual(s.write_outcome("w1", OK), seq + 1)
        self.assertEqual((s.state, s.held_rows()), ("serving", 0))
        self.assertEqual([e for e, _ in s.pages].count("main_file_unseen"), 1)
        self.assertEqual(self.rows("SELECT count(*) AS n FROM open_intents"), [{"n": 0}])


class StartLookTests(Case):
    def test_t1_a_swap_during_tx0_stops_the_start(self) -> None:
        """T1: the look after COMMIT of TX0. Without it this start would serve the copy (no open rows, no store)."""
        self.start().close()
        s = self.start(test_hook=lambda point: d._renamed_over(self.db) if point == "tx0.before_commit" else None,
                       environment="test")
        self.assertEqual((s.state, s.reason, s.epoch), ("fenced", "main_file_replaced", 0))
        self.assertIsNone(self.marker())  # a replaced file has no marker (open, Eldon's item 54)

    def test_l1_a_symbolic_link_at_the_path_is_refused_with_its_own_reason(self) -> None:
        self.start().close()
        target = os.path.join(self.dir, "elsewhere.db")
        os.rename(self.db, target)
        for name in (target, os.path.join(self.dir, "nothing.db")):  # live, then dangling
            with self.subTest(target=name):
                os.symlink(name, self.db)
                s = self.start()
                self.assertEqual((s.state, s.reason, s.pages[-1]),
                                 ("corrupt", "main_file_symlink", ("corrupt", "main_file_symlink")))
                self.assertFalse(os.path.exists(self.db + ".corrupt"))  # no marker: the next start looks again
                self.assertFalse(os.path.exists(target + "-wal"))  # SQLite never opened the target
                s.close()
                os.unlink(self.db)
        os.rename(target, self.db)
        self.assertEqual(self.start().state, "serving")


class TruncateLookTests(Case):
    def test_t2_the_look_after_the_checkpoint_of_the_truncation(self) -> None:
        s = self.forwarding()
        self.grown(s)
        real, calls = SpoolFile._main_file_now, []

        def look(self_):
            calls.append(1)
            if len(calls) == 3:  # before, again under both locks, then after the checkpoint
                d._moved(self.db)
            return real(self_)

        with mock.patch.object(SpoolFile, "_main_file_now", look), self.assertRaises(SpoolCorrupt):
            s.truncate_wal()
        self.assertEqual((len(calls), s.state, s.reason), (3, "corrupt", "main_file_gone"))


class ReceiptBoundTests(Case):
    def test_item_9_receipt_version_2_70_is_refused_and_nothing_is_written(self) -> None:
        """Eldon's item 9 (= L2): `RecordRefused`, not a raw `OverflowError`; the file still serves."""
        s = self.forwarding()
        self.assertIs(s.buffer_record("b1", "t1", FIELDS, OK), True)
        s.flush_batch()
        for args in (("tenant", 1, 1, 2**70, []), ("tenant", 1, 1, 2**63, []), ("tenant", 1, 2**63, 1, []),
                     ("tenant", 2**63, 2**63, 1, []), ("tenant", 1, 1, 1, [AckReceipt(2**70, "committed")])):
            with self.subTest(args=args[1:4]):
                self.assert_refused(s, RecordRefused, *args)
        self.assertEqual(s.state, "serving")
        self.assertEqual(s.apply_ack("tenant", 1, 1, 2**63 - 1, []), 1)  # the largest passes, and is stored
        self.assertEqual(self.rows("SELECT prune_receipt_version FROM checkpoint"),
                         [{"prune_receipt_version": 2**63 - 1}])


class LockFileTests(Case):
    """Trap (i) of the round-1 review, for the marker of a gone or cut file."""

    def test_a_marker_when_the_lock_file_moved_away_with_the_database(self) -> None:
        """Turned round in slice 2b-6e (Eldon's D19 (a)): no other writer holds a lock file that is not there, and
        withholding the marker let the next start serve a new, empty file."""
        a = self.start()
        for suffix in ("", ".lock"):
            os.rename(self.db + suffix, self.db + suffix + ".away")
        self.assertRaises(SpoolCorrupt, a.write_aggregate, "", TS, TS, {})
        self.assertEqual((a.state, a.reason, self.marker()["reason"]), ("corrupt", "main_file_gone", "main_file_gone"))
        self.assertNotIn("marker_withheld", [e for e, _ in a.pages])
        a.close()
        self.assertEqual(self.start().reason, "corrupt_marker_present")

    def test_a_cut_with_another_lock_file_at_the_path(self) -> None:
        """Another writer's lock file in its place: the file at the path may be that writer's, so no marker."""
        a = self.start()
        self.grown(a)
        os.rename(self.db + ".lock", self.db + ".lock.away")
        Path(self.db + ".lock").touch()
        os.truncate(self.db, 4096)
        self.assertRaises(SpoolCorrupt, a.write_aggregate, "", TS, TS, {})
        self.assertEqual((a.state, a.reason, self.marker()), ("corrupt", "main_file_cut", None))
        self.assertIn("marker_withheld", [e for e, _ in a.pages])

    def test_a_lock_file_that_cannot_be_looked_at_is_retried_then_written(self) -> None:
        s = self.start()
        real = os.lstat

        def lstat(path, *a, **kw):
            if str(path).endswith(".lock"):
                raise PermissionError(path)
            return real(path, *a, **kw)

        with mock.patch.object(os, "lstat", lstat):
            d._moved(self.db)
            self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertIsNone(self.marker())
        self.assertIn("corrupt_marker_unwritten", [e for e, _ in s.pages])
        s._marker_tried_at = -1e9
        s._retry_markers()  # the flusher's retry looks at the lock file again
        self.assertEqual(self.marker()["reason"], "main_file_gone")


if __name__ == "__main__":
    unittest.main()
