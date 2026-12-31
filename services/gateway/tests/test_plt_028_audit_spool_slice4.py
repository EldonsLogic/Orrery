"""PLT-028 slice 4: the local half of leaving `failed_closed` (gateway-audit-spool.md 7.4 steps 1 and 2; 4.7, 6.8), and
the pin that the late `-wal` is walked without `older_frames_read` (the Low of the fix-check of #1116).

GLB-T87 (the delivery half), the drain half of GLB-T93 (rows above the watermark) and GLB-T99 (routing through the
drain). Real files on disk; a fake sender and a fake store; no network. A kill test SIGKILLs a child process.
"""
from __future__ import annotations

import dataclasses
import fcntl
import json
import os
import shutil
from pathlib import Path
import signal
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b9 as s2b9  # noqa: E402
import test_plt_028_audit_spool_slice3 as s3  # noqa: E402

from gateway.spool import PlatformOperator, SpoolFile, SpoolLocked, StoreCheckpoint  # noqa: E402
from gateway.spool import drain as drain_mod, file_guard, late_start  # noqa: E402
from gateway.spool.drain import DrainRefused, drain  # noqa: E402

FIELDS, OK, IOERR = s3.FIELDS, s3.OK, s3.IOERR
ADMIN = PlatformOperator("op-7", True, True)


class Sender:
    def __init__(self, fail_at: int | None = None, during=None) -> None:
        self.items, self.fail_at, self.during = [], fail_at, during

    def hand(self, item) -> None:
        if self.during is not None:
            self.during(item)
        if self.fail_at is not None and len(self.items) == self.fail_at:
            raise ConnectionError("store down")
        self.items.append(item)


class Store:
    def __init__(self, answer=None, raises: bool = False) -> None:
        self.answer, self.raises = answer, raises

    def checkpoint(self, instance_id: str, stream: str):
        if self.raises:
            raise TimeoutError("no answer")
        return self.answer

    def list_open_intents(self, instance_id: str, audit_class: str):
        return ()


class Case(s3.Case):
    def run_drain(self, *, cause="failed_closed", store=None, sender=None, operator=ADMIN, keys=None, told=None,
                  stream="tenant"):
        self.told = [] if told is None else told
        self.sender = sender or Sender()
        return drain(self.dir, stream=stream, instance_id=base.INSTANCE, cause=cause, keys=keys or base.FakeKeys(),
                     store=store or Store(), sender=self.sender, operator=operator,
                     platform_stream=lambda event, fields: self.told.append((event, dict(fields))))

    def every_file(self) -> dict[str, bytes]:
        """Every file in the folder but the two lock files, side files and markers too."""
        return {n: Path(self.dir, n).read_bytes() for n in sorted(os.listdir(self.dir)) if not n.endswith(".lock")}

    def failed_with_open_rows(self) -> None:
        """w0 closed; w2 open with no outcome; w1 failed closed mid-request and its real outcome written late."""
        s = self.start()
        s.write_intent("w0", "t1", FIELDS)
        s.write_outcome("w0", OK)
        s.write_intent("w2", "t2", FIELDS)
        self.failed_mid_request(s, "w1")
        s.close()

    def late_rows(self, *audit_ids: str) -> None:
        """A run that failed closed and wrote these outcomes late, one TX10 COMMIT each; its `.failed` marker gone."""
        s = self.start()
        for audit_id in audit_ids:
            s.write_intent(audit_id, "t1", FIELDS)
        s.fail_closed("from_plt_032")
        for audit_id in audit_ids:
            s.record_outcome(audit_id, OK)
        s.close()
        os.unlink(self.db + ".failed")

    def flip(self, path: str, offset: int) -> None:
        with open(path, "r+b") as f:
            f.seek(offset)
            byte = f.read(1)
            f.seek(offset)
            f.write(bytes([byte[0] ^ 0xFF]))

    def kinds(self, items) -> list[tuple]:
        return [(i.kind, i.audit_id, i.route) for i in items]

    def tamper(self, sql: str, args=()) -> None:
        conn = sqlite3.connect(self.db, isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        try:
            conn.execute(sql, args)
        finally:
            conn.close()

    def chain_at(self, seq: int) -> bytes:
        return self.rows("SELECT chain FROM records WHERE seq = ?", (seq,))[0]["chain"]


class EntryTests(Case):
    """Point 2: its own entry, both locks for the whole run, refusals by name, nothing opened before the guard."""

    def test_a_serving_instance_or_a_live_start_holds_the_lock(self) -> None:
        s = self.start()
        with self.assertRaises(DrainRefused) as cm:
            self.run_drain()
        self.assertEqual(cm.exception.reason, "drain_file_locked")
        self.assertEqual(self.told[-1][1]["outcome"], "refused")
        s.close()

    def test_a_held_late_lock_refuses_with_its_own_reason(self) -> None:
        self.failed_with_open_rows()
        fd = os.open(self.late_path() + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with self.assertRaises(DrainRefused) as cm:
            self.run_drain()
        self.assertEqual((cm.exception.reason, self.sender.items), ("drain_late_locked", []))

    def test_no_start_runs_beside_the_drain_and_no_byte_changes(self) -> None:
        self.failed_with_open_rows()
        before = self.every_file()
        self.assertIn("spool-tenant.db-shm", before)
        refused = []

        def start_meanwhile(item) -> None:
            if not refused:
                try:
                    SpoolFile.start(self.dir, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                                    clock=lambda: base.TS)
                except SpoolLocked:
                    refused.append(True)
                fd = os.open(self.late_path() + ".lock", os.O_RDWR)
                try:
                    with self.assertRaises(BlockingIOError):  # the late lock is held too, for the whole run
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                finally:
                    os.close(fd)

        self.run_drain(sender=Sender(during=start_meanwhile))
        self.assertEqual(refused, [True])
        self.assertEqual(self.every_file(), before)  # the -shm of both files too: `readonly_shm`

    def test_the_drain_reads_with_readonly_shm(self) -> None:
        self.failed_with_open_rows()
        with mock.patch.object(late_start, "ro_uri", wraps=file_guard.ro_uri) as uri:
            self.run_drain()
        self.assertTrue(uri.call_args_list)
        self.assertTrue(all(c.kwargs.get("shm_ro") is True for c in uri.call_args_list))

    def test_a_side_file_that_cannot_be_ours_is_never_opened(self) -> None:
        self.failed_with_open_rows()
        os.chmod(self.db + "-wal", 0o644)
        with mock.patch.object(sqlite3, "connect", side_effect=AssertionError("opened")):
            with self.assertRaises(DrainRefused) as cm:
                self.run_drain()
        self.assertEqual(cm.exception.reason, "drain_file_unread:side file not ours")

    def test_a_missing_shm_is_refused_by_name_and_none_is_made(self) -> None:
        self.failed_with_open_rows()
        os.unlink(self.db + "-shm")
        with self.assertRaises(DrainRefused) as cm:
            self.run_drain()
        self.assertEqual(cm.exception.reason, "drain_shm_missing")
        self.assertFalse(os.path.exists(self.db + "-shm"))

    def test_only_a_file_that_takes_the_exit(self) -> None:
        self.failed_with_open_rows()
        cases = (("failed_closed", ".failed", None, "drain_no_failed_marker"),
                 ("store_mismatch", None, None, "drain_no_store_mismatch_marker"),
                 ("failed_closed", None, ".corrupt", "drain_file_corrupt"),
                 ("key_missing", None, None, "drain_every_key_loads"))
        for cause, remove, add, reason in cases:
            with self.subTest(reason=reason):
                if remove:
                    os.rename(self.db + remove, self.db + remove + ".kept")
                if add:
                    Path(self.db + add).write_text("x")
                with self.assertRaises(DrainRefused) as cm:
                    self.run_drain(cause=cause)
                self.assertEqual((cm.exception.reason, self.sender.items), (reason, []))
                if remove:
                    os.rename(self.db + remove + ".kept", self.db + remove)
                if add:
                    os.unlink(self.db + add)

    def test_an_operator_without_rights_or_an_audit_that_fails_hands_nothing(self) -> None:
        self.failed_with_open_rows()
        for op, reason in ((PlatformOperator("op-7", False, True), "drain_operator_not_spool_admin_with_step_up"),
                           (PlatformOperator("op-7", True, False), "drain_operator_not_spool_admin_with_step_up"),
                           ("op-7", "drain_no_verified_operator")):
            with self.subTest(op=op), self.assertRaises(DrainRefused) as cm:
                self.run_drain(operator=op)
            self.assertEqual((cm.exception.reason, self.told[-1][1]["outcome"]), (reason, "refused"))

        def deaf(event, fields):
            raise OSError("platform stream down")

        sender = Sender()
        with self.assertRaises(DrainRefused) as cm:
            drain(self.dir, stream="tenant", instance_id=base.INSTANCE, cause="failed_closed", keys=base.FakeKeys(),
                  store=Store(), sender=sender, operator=ADMIN, platform_stream=deaf)
        self.assertEqual((cm.exception.reason, sender.items), ("drain_unaudited", []))

    def test_a_tenant_log_header_that_does_not_hold_is_refused_by_name(self) -> None:
        """`readonly_shm` gives SQLITE_PROTOCOL there, where a plain read would give the main file's rows alone and
        write the -shm (`file_guard.ro_uri`)."""
        self.failed_with_open_rows()
        self.flip(self.db + "-wal", 1)
        before = self.every_file()
        with self.assertRaises(DrainRefused) as cm:
            self.run_drain()
        self.assertEqual((cm.exception.reason, self.every_file()), ("drain_wal_header_unreadable", before))

    def test_a_late_log_tail_and_an_untold_end_are_said(self) -> None:
        self.failed_with_open_rows()
        with open(self.late_path() + "-wal", "ab") as f:
            f.write(os.urandom(100))
        told = []

        def stream(event, fields):
            if fields["outcome"] != "started":
                raise OSError("platform stream down")
            told.append(fields)

        sender = Sender()
        report = drain(self.dir, stream="tenant", instance_id=base.INSTANCE, cause="failed_closed",
                       keys=base.FakeKeys(), store=Store(), sender=sender, operator=ADMIN, platform_stream=stream)
        self.assertIn("the late -wal holds 100 bytes after its last readable commit: late rows there may be missing",
                      report.notes)
        self.assertFalse(report.finish_audited)
        self.assertIn("the end of the run was NOT told to the platform stream", report.summary())
        self.assertEqual(len(sender.items), 6)

    def test_a_store_that_does_not_answer_hands_nothing(self) -> None:
        self.failed_with_open_rows()
        with self.assertRaises(DrainRefused) as cm:
            self.run_drain(store=Store(raises=True))
        self.assertEqual((cm.exception.reason, self.sender.items), ("drain_store_unanswered", []))


class DeliveryTests(Case):
    """Point 3 and GLB-T87 (delivery half): verified records, believed late rows, unknowns, evidence apart."""

    def test_records_late_rows_and_unknowns_of_a_run_that_failed_mid_request(self) -> None:
        self.failed_with_open_rows()
        report = self.run_drain()
        self.assertEqual(self.kinds(self.sender.items), [
            ("record", "w0", "tenant"), ("record", "w0", "tenant"), ("record", "w2", "tenant"),
            ("record", "w1", "tenant"), ("late", "w1", "tenant"), ("unknown", "w2", "tenant")])
        unknown = self.sender.items[-1]
        self.assertEqual(json.loads(unknown.body)["reason"], "unknown_after_failed_closed")
        self.assertEqual(self.sender.items[4].flags, ("late",))
        self.assertEqual((report.verified_through, report.held_back["open_row_closed_by_late_row"], report.stopped),
                         (4, 1, ""))
        self.assertIn("handed on: 4 record, 1 late, 1 unknown, 0 evidence", report.summary())
        self.assertEqual([f["outcome"] for _, f in self.told], ["started", "finished"])
        self.assertEqual(self.told[-1][1]["handed_record"], 4)

    def test_a_record_in_both_files_is_handed_on_once(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s._conn = s2b9._TookThenRaises(s._conn, "", IOERR)
        self.assertIsNone(s.record_outcome("w1", OK))
        s.close()
        report = self.run_drain()
        self.assertEqual(self.kinds(self.sender.items), [("record", "w1", "tenant"), ("record", "w1", "tenant")])
        self.assertEqual(report.held_back["late_same_as_verified_record"], 1)

    def test_two_results_for_one_id_both_go_and_the_late_one_is_flagged(self) -> None:
        s = self.start()
        self.inject(s, {"status": 500, "latency_ms": 3})
        s.retry_outcomes(due_only=False)
        s.close()
        self.run_drain()
        late = [i for i in self.sender.items if i.kind == "late"]
        self.assertEqual([(i.audit_id, i.flags) for i in late], [("w1", ("late", "differs_from_verified_record"))])
        self.assertEqual(len([i for i in self.sender.items if i.kind == "record" and i.audit_id == "w1"]), 2)

    def test_a_twin_whose_chain_breaks_earlier_never_drops_the_late_row(self) -> None:
        """`check_late_file` checks one link only, so it calls this twin `same`; the drain walks from the anchor."""
        s = self.start()
        s.write_intent("w0", "t1", FIELDS)
        s.write_intent("w1", "t1", FIELDS)
        s._conn = s2b9._TookThenRaises(s._conn, "", IOERR)
        self.assertIsNone(s.record_outcome("w1", OK))
        s.close()
        self.tamper("UPDATE records SET chain = zeroblob(32) WHERE seq = 1")
        report = self.run_drain()
        self.assertEqual(report.verified_through, 0)
        self.assertEqual([(i.kind, i.audit_id, i.flags) for i in self.sender.items if i.kind != "evidence"],
                         [("late", "w1", ("late", "twin_not_verified")), ("unknown", "w0", ("intent_not_verified",))])
        evidence = [i for i in self.sender.items if i.kind == "evidence"]  # fix round 1, Low 1: w0's open row verifies
        self.assertEqual(([i.seq for i in evidence], {i.route for i in evidence}), ([1, 2, 3], {"platform"}))
        self.assertIn("chain at seq 1", report.limit)

    def test_rows_after_the_first_that_fails_are_evidence_only(self) -> None:
        self.failed_with_open_rows()
        self.tamper("UPDATE records SET body = CAST(CAST(body AS BLOB) || x'20' AS BLOB) WHERE seq = 3")  # w2's intent
        report = self.run_drain()
        self.assertEqual([i.seq for i in self.sender.items if i.kind == "record"], [1, 2])
        self.assertEqual([(i.seq, i.flags) for i in self.sender.items if i.kind == "evidence" and i.seq],
                         [(3, ("not_verified_from_the_anchor",)), (4, ("not_verified_from_the_anchor",))])
        opens = [i for i in self.sender.items if i.kind == "evidence" and i.flags[0].startswith("open_row:")]
        self.assertEqual(opens, [])  # fix round 1, Low 1 (7.4 step 2): an open row whose own MAC verifies is unknown
        self.assertEqual([(i.kind, i.route, i.flags) for i in self.sender.items if i.audit_id == "w2"],
                         [("unknown", "tenant", ("intent_not_verified",))])
        self.assertIn("w1", [i.audit_id for i in self.sender.items if i.kind == "late"])
        self.assertEqual(report.held_back["open_row_closed_by_late_row"], 1)
        self.assertEqual(report.verified_through, 2)

    def test_a_late_row_that_does_not_verify_is_evidence_and_its_open_row_unknown(self) -> None:
        self.failed_with_open_rows()
        conn = self.late_conn()
        conn.execute("UPDATE late SET row_mac = zeroblob(32)")
        conn.close()
        self.run_drain()
        self.assertEqual([i.kind for i in self.sender.items if i.kind in ("late", "unknown")], ["unknown", "unknown"])
        bad = [i for i in self.sender.items if i.kind == "evidence"]
        self.assertEqual([(i.flags, i.route) for i in bad], [(("late_row_not_believed:row_mac",), "platform")])

    def test_an_open_row_whose_mac_fails_is_evidence_not_an_unknown(self) -> None:
        self.failed_with_open_rows()
        self.tamper("UPDATE open_intents SET row_mac = zeroblob(32) WHERE audit_id = 'w2'")
        self.run_drain()
        self.assertNotIn("unknown", [i.kind for i in self.sender.items])
        self.assertIn(("open_row:row_mac",), [i.flags for i in self.sender.items if i.kind == "evidence"])

    def test_an_empty_late_file_is_the_way_out_of_late_file_empty(self) -> None:
        """A late `-wal` cut to 0 bytes (`late_file_empty` at every start): the tenant file still drains, and each open
        row is unknown, flagged that the late file was not read; the late file is kept, unchanged."""
        self.failed_with_open_rows()
        os.truncate(self.late_path() + "-wal", 0)
        before = self.every_file()
        report = self.run_drain()
        self.assertEqual((report.late, report.verified_through), ("late_file_empty", 4))
        self.assertEqual([(i.audit_id, i.flags) for i in self.sender.items if i.kind == "unknown"],
                         [(a, ("late_file_not_read:late_file_empty",)) for a in ("w2", "w1")])
        self.assertEqual(self.every_file(), before)

    def test_a_verified_intent_with_no_outcome_anywhere_is_listed(self) -> None:
        self.failed_with_open_rows()
        self.tamper("DELETE FROM open_intents WHERE audit_id = 'w2'")
        report = self.run_drain()
        self.assertEqual(report.missing, ["w2"])
        self.assertIn("verified write-through intents with no outcome, open row or late row: 'w2'", report.summary())


class WatermarkTests(Case):
    """Point 3, the drain half of GLB-T93: after a 4.7 mismatch "verifiable" ends at the store's watermark."""

    def test_rows_above_the_watermark_are_flagged_evidence(self) -> None:
        self.failed_with_open_rows()
        Path(self.db + ".wt_stopped.store_mismatch").write_text("")
        answer = StoreCheckpoint(2, self.chain_at(2), 2, self.chain_at(2), base.INSTANCE, "tenant")
        report = self.run_drain(store=Store(answer))
        self.assertEqual([i.seq for i in self.sender.items if i.kind == "record"], [1, 2])
        self.assertEqual([(i.seq, i.flags) for i in self.sender.items if i.kind == "evidence" and i.seq],
                         [(3, ("above_watermark",)), (4, ("above_watermark",))])
        flags = [i.flags[0] for i in self.sender.items if i.kind == "evidence"]
        self.assertIn("late_after_store_mismatch", flags)
        self.assertIn("open_row:intent_not_verified", flags)
        self.assertEqual([i.kind for i in self.sender.items if i.kind in ("late", "unknown")], [])
        self.assertIn("watermark 2", report.limit)

    def test_a_mismatch_found_now_ends_verification_too(self) -> None:
        self.failed_with_open_rows()
        answer = StoreCheckpoint(2, bytes(32), 2, bytes(32), base.INSTANCE, "tenant")
        report = self.run_drain(store=Store(answer))
        self.assertEqual((report.verified_through, [i.kind for i in self.sender.items if i.kind == "record"]), (0, []))
        self.assertIn("4.7 mismatch now", report.limit)

    def test_an_answer_for_another_instance_is_refused(self) -> None:
        self.failed_with_open_rows()
        answer = StoreCheckpoint(0, bytes(32), 0, bytes(32), "gw-other", "tenant")
        with self.assertRaises(DrainRefused) as cm:
            self.run_drain(store=Store(answer))
        self.assertEqual(cm.exception.reason, "drain_store_answer_malformed")


class AnchorAndMismatchTests(Case):
    """The second read before done: the anchor is not trusted alone, a mismatch found now counts as one, and the
    watermark flags only what lies above it."""

    def answer(self, wm: int, head: int, *, wm_chain: bytes | None = None, head_chain: bytes | None = None):
        def at(seq):
            return bytes(32) if seq == 0 else self.chain_at(seq)
        return StoreCheckpoint(wm, at(wm) if wm_chain is None else wm_chain, head,
                               at(head) if head_chain is None else head_chain, base.INSTANCE, "tenant")

    def test_rows_at_or_under_a_moved_anchor_are_never_records(self) -> None:
        self.failed_with_open_rows()
        self.tamper("UPDATE records SET body = CAST(CAST(body AS BLOB) || x'20' AS BLOB) WHERE seq = 1")
        self.tamper("UPDATE checkpoint SET pruned_through = 2, "
                    "pruned_chain = (SELECT chain FROM records WHERE seq = 2)")
        report = self.run_drain(store=Store(self.answer(2, 4)))
        self.assertEqual([i.seq for i in self.sender.items if i.kind == "record"], [3, 4])
        self.assertEqual([(i.seq, i.flags) for i in self.sender.items if i.kind == "evidence" and i.seq],
                         [(1, ("not_verified_from_the_anchor",)), (2, ("not_verified_from_the_anchor",))])
        self.assertEqual(report.verified_through, 4)

    def test_an_anchor_moved_to_the_head_verifies_nothing(self) -> None:
        self.failed_with_open_rows()
        self.tamper("UPDATE records SET body = CAST(CAST(body AS BLOB) || x'20' AS BLOB) WHERE seq = 2")
        self.tamper("UPDATE checkpoint SET pruned_through = 4, pruned_chain = head_chain")
        report = self.run_drain()
        self.assertEqual((report.verified_through, sorted({i.kind for i in self.sender.items})), (0, ["evidence"]))
        self.assertIn("4.7 mismatch now", report.limit)

    def test_a_row_keeps_its_row_and_gets_a_new_key_when_a_key_loads_again(self) -> None:
        """Fix round 1, M1: `row` stays, `key` carries the verdict, so a store that drops a key it holds keeps the
        record that was evidence before."""
        self.failed_with_open_rows()
        self.run_drain(keys=base.FakeKeys(unloadable=("k1",)))
        missing = self.sender.items
        self.assertEqual({i.kind for i in missing}, {"evidence"})
        report = self.run_drain()
        before, after = {i.row for i in missing}, {i.row for i in self.sender.items}
        self.assertTrue(after <= before)  # the same row on both runs, record now where it was evidence
        self.assertFalse({i.key for i in missing} & {i.key for i in self.sender.items})  # never under the old key
        # one row less: w1's open row, now closed by its late row
        self.assertEqual((len(before - after), report.held_back["open_row_closed_by_late_row"]), (1, 1))

    def test_a_mismatch_found_now_makes_late_rows_evidence(self) -> None:
        self.failed_with_open_rows()
        report = self.run_drain(store=Store(self.answer(2, 4, head_chain=bytes(32))))
        self.assertEqual([i.seq for i in self.sender.items if i.kind == "record"], [1, 2])
        self.assertNotIn("late", [i.kind for i in self.sender.items])
        self.assertIn("late_after_store_mismatch", [i.flags[0] for i in self.sender.items if i.kind == "evidence"])
        self.assertIn("4.7 mismatch now (head_chain_differs)", report.limit)

    def test_local_damage_under_the_store_head_is_no_mismatch(self) -> None:
        self.failed_with_open_rows()
        self.tamper("UPDATE records SET body = CAST(CAST(body AS BLOB) || x'20' AS BLOB) WHERE seq = 4")
        report = self.run_drain(store=Store(self.answer(1, 4)))
        self.assertEqual([i.seq for i in self.sender.items if i.kind == "record"], [1, 2, 3])
        self.assertEqual([(i.kind, i.audit_id) for i in self.sender.items if i.kind == "late"], [("late", "w1")])
        self.assertIn("the store checkpoint compared", report.limit)

    def test_a_chain_that_differs_at_the_watermark_and_the_flags_by_side(self) -> None:
        self.failed_with_open_rows()
        Path(self.db + ".wt_stopped.store_mismatch").write_text("")
        report = self.run_drain(store=Store(self.answer(2, 4, wm_chain=bytes(32))))
        self.assertEqual(report.verified_through, 0)
        self.assertEqual([(i.seq, i.flags[0]) for i in self.sender.items if i.kind == "evidence" and i.seq],
                         [(1, "not_verified_from_the_anchor"), (2, "not_verified_from_the_anchor"),
                          (3, "above_watermark"), (4, "above_watermark")])

    def test_a_watermark_row_that_the_walk_did_not_verify_verifies_nothing(self) -> None:
        self.failed_with_open_rows()
        self.tamper("UPDATE records SET body = CAST(CAST(body AS BLOB) || x'20' AS BLOB) WHERE seq = 4")
        Path(self.db + ".wt_stopped.store_mismatch").write_text("")
        report = self.run_drain(store=Store(self.answer(4, 4)))  # the chain column at 4 is the store's; its body is not
        self.assertEqual((report.verified_through, [i.kind for i in self.sender.items if i.kind == "record"]), (0, []))

    def test_an_open_row_whose_late_outcome_became_evidence_says_so(self) -> None:
        self.failed_with_open_rows()
        Path(self.db + ".wt_stopped.store_mismatch").write_text("")
        report = self.run_drain(store=Store(self.answer(4, 4)))
        self.assertEqual([(i.audit_id, i.flags) for i in self.sender.items if i.kind == "unknown"],
                         [("w2", ()), ("w1", ("late_outcome_in_evidence",))])
        self.assertEqual(report.missing, [])
        self.tamper("DELETE FROM open_intents WHERE audit_id = 'w1'")  # its late outcome is evidence, not missing
        self.assertEqual(self.run_drain(store=Store(self.answer(4, 4))).missing, [])

    def test_a_planted_key_id_never_reaches_the_secret_store(self) -> None:
        self.failed_with_open_rows()
        self.tamper("UPDATE checkpoint SET active_key_id = 'kX'")
        keys = base.FakeKeys(unloadable=("kX",))
        asked = []
        real = keys.load
        keys.load = lambda key_id: asked.append(key_id) or real(key_id)
        with self.assertRaises(DrainRefused) as cm:
            self.run_drain(cause="key_missing", keys=keys)
        self.assertEqual((cm.exception.reason, "kX" in asked), ("drain_every_key_loads", False))

    def test_a_lost_key_is_a_cause_the_drain_takes(self) -> None:
        self.failed_with_open_rows()
        report = self.run_drain(cause="key_missing", keys=base.FakeKeys(unloadable=("k1",)))
        self.assertEqual((report.verified_through, report.stopped), (0, ""))
        self.assertIn("key_missing at seq 1", report.limit)

    def test_a_preauth_file_drains_to_the_platform_stream_only(self) -> None:
        p = SpoolFile.start(self.dir, stream="preauth", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            clock=lambda: base.TS)
        self.assertEqual(p.write_security_refusal("x2", "t1", "region_policy_refused", {}), 1)
        p.fail_closed("from_plt_032")
        p.close()
        report = self.run_drain(stream="preauth")
        self.assertEqual([(i.kind, i.audit_id, i.route) for i in self.sender.items], [("record", "x2", "platform")])
        self.assertEqual(report.late, "")
        self.assertFalse(os.path.exists(self.late_path() + ".lock"))


class RoutingTests(Case):
    """GLB-T99 through the drain (6.8): security rows and rows with no tenant go to the platform stream only."""

    def test_security_and_platform_rows_never_go_to_a_tenant(self) -> None:
        s = self.start()
        self.assertTrue(s.write_security_refusal("x1", "t1", "caller_mismatch", {"token_id": "tok"}) >= 1)
        s.write_intent("w1", "t1", FIELDS)
        s.fail_closed("from_plt_032")
        s.close()
        self.run_drain()
        routes = {(i.kind, i.audit_id): i.route for i in self.sender.items}
        self.assertEqual((routes[("record", "x1")], routes[("record", "w1")], routes[("unknown", "w1")]),
                         ("platform", "tenant", "tenant"))


class RerunTests(Case):
    """Point 4: stopped at any item, or killed, and run again: nothing the store cannot recognise as the same."""

    def test_two_runs_hand_on_the_same_items_with_the_same_keys(self) -> None:
        self.failed_with_open_rows()
        self.run_drain()
        first = self.sender.items
        self.run_drain()
        self.assertEqual(self.sender.items, first)
        self.assertEqual(len({i.key for i in first}), len(first))

    def test_stopped_at_every_item_then_run_again(self) -> None:
        self.failed_with_open_rows()
        self.tamper("UPDATE records SET body = CAST(CAST(body AS BLOB) || x'20' AS BLOB) WHERE seq = 4")  # evidence too
        self.run_drain()
        clean = {i.key: i for i in self.sender.items}
        for stop in range(len(clean)):
            with self.subTest(stop=stop):
                report = self.run_drain(sender=Sender(fail_at=stop))
                partial = self.sender.items
                self.assertTrue(report.stopped.startswith(f"the sender did not take item {stop + 1} of"))
                self.assertEqual(sum(report.handed.values()), stop)
                self.assertEqual(self.told[-1][1]["outcome"], "stopped")
                self.run_drain()
                again = {i.key: i for i in self.sender.items}
                self.assertEqual(again, clean)
                self.assertTrue(all(again[i.key] == i for i in partial))

    def test_killed_mid_run_then_run_again(self) -> None:
        self.failed_with_open_rows()
        self.run_drain()
        clean = {i.key: i for i in self.sender.items}
        out = os.path.join(self.dir, "keys.out")
        script = r"""
import os, sys, time
sys.path.insert(0, sys.argv[2])
import test_plt_028_audit_spool as base
from gateway.spool import PlatformOperator
from gateway.spool.drain import drain
base.roomy_volume().start()
class Sender:
    n = 0
    def hand(self, item):
        if self.n == 2:
            with open(sys.argv[3], "a") as f:
                f.write("held\n")
            time.sleep(600)
        with open(sys.argv[3], "a") as f:
            f.write(item.key + "\n")
        self.n += 1
class Store:
    def checkpoint(self, i, s):
        return None
drain(sys.argv[1], stream="tenant", instance_id=base.INSTANCE, cause="failed_closed", keys=base.FakeKeys(),
      store=Store(), sender=Sender(), operator=PlatformOperator("op-7", True, True),
      platform_stream=lambda e, f: None)
"""
        child = subprocess.Popen([sys.executable, "-c", script, self.dir, str(Path(__file__).resolve().parent), out])
        try:
            for _ in range(600):  # 60 s at most; the child signals when it holds item 3
                if os.path.exists(out) and "held" in Path(out).read_text():
                    break
                time.sleep(0.1)
            else:
                self.fail("the child never reached item 3")
        finally:
            child.send_signal(signal.SIGKILL)
            child.wait(30)
        handed = [k for k in Path(out).read_text().split() if k != "held"]
        os.unlink(out)
        self.assertEqual(len(handed), 2)
        self.run_drain()  # the kill released both locks
        again = {i.key: i for i in self.sender.items}
        self.assertEqual(again, clean)
        self.assertTrue(set(handed) <= set(again))


class RuleStore:
    """The store rule of runbook "Leaving `failed_closed`" step 6 (fix round 1, M1), as small as it can be: (a) a key
    it holds is dropped; (b) a record fills its (instance, stream, seq) slot of ADR-0069 2.8, and one with the same
    bytes there is a duplicate; evidence never fills a slot; (c) for one `row` the best kind wins, whatever came first,
    and the same kind keeps one entry with both sets of flags, but (fix round 2, L1) a row judged under a 4.7 mismatch
    is never lifted: not when its held item has a mismatch flag, and not when `checkpoint` (the store's own, set by the
    test before a run; nothing here moves it) changed at any time since the row's first item; (d) an outcome (a
    verified outcome record or a late row) closes an `unknown` of the same tenant and audit id; (e) a verified outcome
    record wins over an equal late row. `row` falls back to `key` so the test runs against the code before the fix
    too (and is red there)."""
    RANK = {"record": 3, "late": 2, "unknown": 1, "evidence": 0}
    MISMATCH_FLAGS = frozenset({"above_watermark", "late_after_store_mismatch", "open_row:intent_not_verified"})

    def __init__(self) -> None:
        self.keys, self.best, self.slots, self.new, self.first = set(), {}, {}, 0, {}
        self._checkpoint, self.changes = None, 0

    @property
    def checkpoint(self):
        return self._checkpoint

    @checkpoint.setter
    def checkpoint(self, answer) -> None:
        self.changes += answer != self._checkpoint  # lost or changed: counted, whatever was handed meanwhile
        self._checkpoint = answer

    def hand(self, item) -> None:
        if item.key in self.keys:
            return
        self.keys.add(item.key)
        if item.kind == "record":
            if self.slots.get(item.seq) == item.body:
                return  # (b) the original receipt, nothing new
            self.slots.setdefault(item.seq, item.body)
        self.new += 1
        row = getattr(item, "row", item.key)
        held = self.best.get(row)
        if held is None:
            self.best[row], self.first[row] = item, self.changes
        elif item.kind == held.kind:
            self.best[row] = dataclasses.replace(held, flags=tuple(dict.fromkeys(held.flags + item.flags)))
        elif self.RANK[item.kind] > self.RANK[held.kind] and self.lifts(held, row):
            self.best[row] = item

    def lifts(self, held, row: str) -> bool:
        return not set(held.flags) & self.MISMATCH_FLAGS and self.first[row] == self.changes

    def tenant_view(self) -> set[tuple]:
        items = list(self.best.values())
        outcomes = [i for i in items if i.kind == "late" or
                    (i.kind == "record" and json.loads(i.body)["phase"] in ("outcome", "reconcile"))]
        closed = {(i.tenant_id, i.audit_id) for i in outcomes}
        view = set()
        for i in items:
            if i.route != "tenant" or (i.kind == "unknown" and (i.tenant_id, i.audit_id) in closed):
                continue
            if i.kind == "late" and any(o.kind == "record" and (o.tenant_id, o.audit_id) == (i.tenant_id, i.audit_id)
                                        and drain_mod._same_row(o.body, i.body) for o in outcomes):
                continue
            view.add((i.kind, i.audit_id, i.tenant_id, i.seq, i.body))
        return view


class FixRound1Tests(Case):
    """Fix round 1 of #1119: M1 (a better verdict is never lost), M2 (the run's audit names the instance), M3 (a cut
    tenant -wal is said, and its open rows' outcomes are named as possibly lost)."""

    def test_a_better_verdict_in_a_later_run_is_never_lost_and_a_plain_rerun_sends_nothing_twice(self) -> None:
        self.failed_with_open_rows()
        clean = RuleStore()
        self.run_drain(sender=clean)
        wal = self.late_path() + "-wal"
        late_wal = Path(wal).read_bytes()

        def late_unread() -> None:
            os.truncate(wal, 0)

        def late_back() -> None:
            Path(wal).write_bytes(late_wal)

        lost_key = {"keys": base.FakeKeys(unloadable=("k1",))}
        for name, first, second in (("key loads again", lost_key, {}), ("key lost later", {}, lost_key)):
            with self.subTest(name):
                store = RuleStore()
                self.run_drain(sender=store, **first)
                self.run_drain(sender=store, **second)
                self.assertEqual(store.tenant_view(), clean.tenant_view())
                sent = store.new
                self.run_drain(sender=store, **second)
                self.assertEqual(store.new, sent)  # a plain rerun: every key is held, nothing new
        for name, steps in (("late file read later", (late_unread, late_back)),
                            ("late file unread later", (late_back, late_unread))):
            with self.subTest(name):
                store = RuleStore()
                for step in steps:
                    step()
                    self.run_drain(sender=store)
                late_back()
                self.assertEqual(store.tenant_view(), clean.tenant_view())
        record = next(i for i in clean.best.values() if i.kind == "record")
        self.assertEqual((record.chain, record.row in record.key), (self.chain_at(record.seq), True))

    def test_every_audit_event_names_the_instance_the_stream_and_its_time(self) -> None:
        self.failed_with_open_rows()
        self.run_drain()  # the default clock
        self.assertEqual([(f["outcome"], f.get("instance_id"), f.get("stream"), bool(f.get("ts")))
                          for _, f in self.told],
                         [("started", base.INSTANCE, "tenant", True), ("finished", base.INSTANCE, "tenant", True)])
        with self.assertRaises(DrainRefused) as cm:
            self.run_drain(stream=["tenant"])  # unhashable: refused and told, never raised before the audit
        self.assertEqual((cm.exception.reason, self.told[-1][1]["stream"]),
                         ("drain_stream_unknown", drain_mod.MALFORMED_PLACEHOLDER))
        told, ticks = [], iter(range(100))

        def run(instance_id=base.INSTANCE, sender=None, operator=ADMIN, clock=None):
            return drain(self.dir, stream="tenant", instance_id=instance_id, cause="failed_closed",
                         keys=base.FakeKeys(), store=Store(), sender=sender or Sender(), operator=operator,
                         platform_stream=lambda event, fields: told.append(dict(fields)),
                         clock=clock or (lambda: f"t{next(ticks)}"))

        run()
        run(sender=Sender(fail_at=0))
        with self.assertRaises(DrainRefused):
            run(operator="op-7")
        with mock.patch.object(drain_mod, "_walk", side_effect=RuntimeError("no rule names this")), \
                self.assertRaises(RuntimeError):
            run()
        self.assertEqual([f["outcome"] for f in told],
                         ["started", "finished", "started", "stopped", "refused", "started", "failed"])
        self.assertEqual({(f["instance_id"], f["stream"]) for f in told}, {(base.INSTANCE, "tenant")})
        self.assertEqual([f["ts"] for f in told], [f"t{n}" for n in range(7)])  # the time of each event
        self.assertTrue(all(type(v) in (str, int, list) for f in told for v in f.values()))  # no body, no bytes
        with self.assertRaises(DrainRefused) as cm:
            run(instance_id="g" * 65)
        self.assertEqual((cm.exception.reason, told[-1]["instance_id"]),
                         ("drain_instance_id_required", drain_mod.MALFORMED_PLACEHOLDER))
        self.tamper("DELETE FROM open_intents WHERE audit_id = 'w2'")
        run()
        self.assertEqual((told[-1]["missing_intents"], told[-1]["missing_ids"], told[-1]["log_tail"]),
                         (1, ["w2"], "ends_at_commit"))

        def broken_clock():
            raise OSError("no clock")

        sender = Sender()
        with self.assertRaises(DrainRefused) as cm:
            run(sender=sender, clock=broken_clock)
        self.assertEqual((cm.exception.reason, sender.items), ("drain_unaudited", []))

    def cut_copy(self, cut) -> str:
        """w0 closed and checkpointed into the main file; then w2 open, w1 open and closed, in the -wal; failed
        closed. Copied to a fresh folder (no connection has seen it), its -wal cut by `cut(wal_path, commit_ends)`."""
        if not os.path.exists(self.db + ".failed"):
            s = self.start()
            s.write_intent("w0", "t1", FIELDS)
            s.write_outcome("w0", OK)
            s._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            s._resee()  # README 20 (a): a checkpoint outside the spool's calls is recorded as its own are
            s.write_intent("w2", "t2", FIELDS)
            s.write_intent("w1", "t1", FIELDS)
            s.write_outcome("w1", OK)
            s.fail_closed("from_plt_032")
            s.close()
        fresh = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, fresh, True)
        for name in os.listdir(self.dir):
            if not name.endswith(".lock"):
                shutil.copy2(os.path.join(self.dir, name), os.path.join(fresh, name))
        wal = os.path.join(fresh, os.path.basename(self.db) + "-wal")
        data = Path(wal).read_bytes()
        page = struct.unpack(">I", data[8:12])[0]
        ends = [off + 24 + page for off in range(32, len(data) - 24 - page + 1, 24 + page)
                if struct.unpack(">I", data[off + 4:off + 8])[0]]
        cut(wal, ends)
        return fresh

    def drain_at(self, folder: str):
        self.told, self.sender = [], Sender()
        return drain(folder, stream="tenant", instance_id=base.INSTANCE, cause="failed_closed", keys=base.FakeKeys(),
                     store=Store(), sender=self.sender, operator=ADMIN,
                     platform_stream=lambda event, fields: self.told.append(dict(fields)))

    def test_a_tenant_wal_cut_to_nothing_is_said_never_verified_to_the_head(self) -> None:
        report = self.drain_at(self.cut_copy(lambda wal, ends: os.truncate(wal, 0)))
        self.assertEqual((report.tail, self.told[-1]["log_tail"]), ("no_commit", "no_commit"))
        self.assertIn("the -wal holds no readable commit: records, open rows and outcomes written after the last "
                      "checkpoint may be missing", report.summary())
        self.assertIn("the head this file holds; the store has no checkpoint for this instance, so nothing outside "
                      "the file confirms the head", report.limit)
        self.assertEqual([i.seq for i in self.sender.items if i.kind == "record"], [1, 2])

    def test_a_tenant_wal_cut_inside_a_transaction_names_open_rows_as_possibly_closed(self) -> None:
        report = self.drain_at(self.cut_copy(lambda wal, ends: os.truncate(wal, ends[-1] - 100)))
        self.assertEqual(report.tail, "unread_bytes")
        self.assertRegex(report.summary(), r"the -wal holds \d+ bytes after its last readable commit: records, open "
                                           r"rows and outcomes written there may be missing")
        self.assertEqual(sorted((i.audit_id, i.flags) for i in self.sender.items if i.kind == "unknown"),
                         [("w1", ("log_tail:unread_bytes",)), ("w2", ("log_tail:unread_bytes",))])

    def test_a_tenant_wal_cut_at_a_commit_is_not_called_complete(self) -> None:
        """Locally it looks whole: the summary says so, and the report never says more than the file holds."""
        for name, cut in (("cut at a commit", lambda wal, ends: os.truncate(wal, ends[-2])),
                          ("whole", lambda wal, ends: None)):
            with self.subTest(name):
                report = self.drain_at(self.cut_copy(cut))
                self.assertEqual(report.tail, "ends_at_commit")
                self.assertIn("a log cut exactly at a commit would not show: only the store can", report.summary())
                self.assertIn("the head this file holds", report.limit)
                self.assertIn("every row read was handed on or is counted as held back, 0 as unverified evidence "
                              "only", report.summary())

    def test_the_mismatch_marker_holds_when_the_checkpoint_row_is_unreadable(self) -> None:
        """Advisor's read of fix round 1: with no checkpoint row nothing verifies, and after a 4.7 mismatch (its marker)
        late rows and open rows go as evidence only, never to a tenant (7.4 step 2)."""
        self.failed_with_open_rows()
        self.tamper("DELETE FROM checkpoint")
        Path(self.db + drain_mod.STOP_MARKER_INFIX + drain_mod.MISMATCH).write_bytes(b"")
        report = self.run_drain(cause=drain_mod.MISMATCH)
        self.assertEqual({i.kind for i in self.sender.items}, {"evidence"})
        self.assertEqual({i.route for i in self.sender.items}, {"platform"})
        self.assertIn("the store_mismatch marker", report.limit)

    def test_a_tenant_wal_too_large_to_walk_is_said(self) -> None:
        self.failed_with_open_rows()
        with mock.patch.object(file_guard, "WAL_WALK_MAX_BYTES", 64):
            report = self.run_drain()
        self.assertEqual(report.tail, "not_walked")
        self.assertIn("the -wal is too large to walk: records, open rows and outcomes after its last readable commit "
                      "may be missing", report.summary())
        self.assertEqual([i.flags for i in self.sender.items if i.kind == "unknown"],
                         [("log_tail:not_walked", "late_log_tail:not_walked")])  # the patch bounds both logs (slice 5)

    def test_an_open_row_whose_outcome_row_did_not_verify_says_so(self) -> None:
        s = self.start()
        s.write_intent("w0", "t1", FIELDS)
        saved = self.rows("SELECT * FROM open_intents WHERE audit_id = 'w0'")[0]
        s.write_outcome("w0", OK)
        s.fail_closed("from_plt_032")
        s.close()
        names = list(saved.keys())
        self.tamper(f"INSERT INTO open_intents ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
                    [saved[n] for n in names])
        self.tamper("UPDATE records SET body = CAST(CAST(body AS BLOB) || x'20' AS BLOB) WHERE seq = 2")
        report = self.run_drain()
        self.assertEqual(report.verified_through, 1)
        self.assertEqual([(i.audit_id, i.flags) for i in self.sender.items if i.kind == "unknown"],
                         [("w0", ("outcome_not_verified",))])

    def test_the_summary_says_what_went_as_evidence_and_an_unread_late_file(self) -> None:
        """Low 3: "every item handed on" with nothing verified, or with the late file not read, said too much."""
        self.failed_with_open_rows()
        os.truncate(self.late_path() + "-wal", 0)
        report = self.run_drain(keys=base.FakeKeys(unloadable=("k1",)))
        self.assertEqual(report.handed["record"], 0)
        self.assertIn(f"every row read was handed on or is counted as held back, {report.handed['evidence']} as "
                      "unverified evidence only", report.summary())
        self.assertIn("the late file was NOT read (late_file_empty): no late outcome is in this run", report.summary())
        self.assertNotIn("every item handed on", report.summary())


class LateWalkFlagTests(Case):
    """Point 5 (the Low of the fix-check of #1116, `late_start.py`): the late `-wal` is walked without
    `older_frames_read`. A late log that SQLite started again (sequence 1, salts moved on) with all of its frames an
    older log's would count 0 with the flag, and the late file would read as empty; without it, as unread bytes."""

    def test_a_late_log_started_again_over_older_frames_is_unread_not_empty(self) -> None:
        self.late_rows("w1")
        wal = self.late_path() + "-wal"
        data = bytearray(Path(wal).read_bytes())
        magic, version, page, seq, salt1, salt2, _, _ = struct.unpack(">8I", data[:32])
        head = struct.pack(">6I", magic, version, page, seq + 1, (salt1 + 1) % 2**32, (salt2 ^ 0x5A5A5A5A))
        order = ">" if magic & 1 else "<"
        s0 = s1 = 0
        for x0, x1 in struct.iter_unpack(order + "II", head):
            s0 = (s0 + x0 + s1) & 0xFFFFFFFF
            s1 = (s1 + x1 + s0) & 0xFFFFFFFF
        data[:32] = head + struct.pack(">2I", s0, s1)
        Path(wal).write_bytes(bytes(data))
        fd = os.open(wal, os.O_RDONLY)
        try:
            self.assertEqual(file_guard.wal_walk(fd, older_frames_read=True), (0, False))  # control: the flag hides it
            self.assertGreater(file_guard.wal_walk(fd)[0], 0)
        finally:
            os.close(fd)
        s = self.start()
        self.assertEqual((s.state, s.reason), ("failed_closed", "late_wal_unread"))
        s.close()


if __name__ == "__main__":
    unittest.main()
