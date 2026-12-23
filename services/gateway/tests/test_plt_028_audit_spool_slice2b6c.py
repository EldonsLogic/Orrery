"""PLT-028 slice 2b-6c: TX5 (`apply_ack`, gateway-audit-spool.md 2.3 sections 3, 4.1, 4.2, 6.1, 6.3, 7.1 DP5), the ids
that the spool issues itself and the used key ids (Q-925, option (a), both founders 2026-12-20), and the own-file rule
of `stop_write_through` (6.5). GLB-T30, T51, T52 and T67.

Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b5 as step7  # noqa: E402

from gateway.spool import (  # noqa: E402
    AckReceipt, AdmissionRefused, RecordRefused, SpoolFile, SpoolNotServing, rows as spool_rows,
)
from gateway.spool.spool import SpoolFailedClosed  # noqa: E402

FIELDS, TS, OK, WAIT, INSTANCE = base.INTENT_FIELDS, base.TS, {"status": 200}, step7.WAIT, base.INSTANCE
FakeKeys, FakeAuditStore, at = base.FakeKeys, step7.FakeAuditStore, step7.slice2b4.at
CODE = "caller_mismatch"


def committed(*seqs: int) -> list[AckReceipt]:
    return [AckReceipt(seq, "committed") for seq in seqs]


class Case(step7.Case):
    def forwarding(self, **kw) -> SpoolFile:
        """A fresh file whose steps 5 and 7 passed, so that it may forward and prune."""
        s = self.start(store=FakeAuditStore(), **kw)
        self.assertTrue(s.may_forward)
        return s

    def filled(self, s: SpoolFile) -> dict[str, int]:
        """Rows of every class: 1 to 3 ordinary (t1, t2, t1), 4 and 5 an intent and its outcome (t1), 6 a read (TX3,
        t2), 7 a security refusal (t1), 8 an intent left open (t2). Returns their seq by name."""
        for audit_id, tenant in (("o1", "t1"), ("o2", "t2"), ("o3", "t1")):
            self.assertIs(s.buffer_record(audit_id, tenant, FIELDS, OK), True)
        s.flush_batch()
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", OK)
        s.write_read_outcome("r1", "t2", FIELDS, OK)
        s.write_security_refusal("s1", "t1", CODE, {"token_id": "tok"})
        s.write_intent("open", "t2", FIELDS)
        return {"o1": 1, "o2": 2, "o3": 3, "w1": 4, "w1_out": 5, "r1": 6, "s1": 7, "open": 8}

    def state(self) -> tuple:
        """Everything TX5 may change, to show that a refusal wrote nothing."""
        return (self.rows("SELECT * FROM checkpoint"), self.rows("SELECT seq FROM records ORDER BY seq"),
                self.usage(), self.rows("SELECT audit_id FROM open_intents"))

    def assert_refused(self, s: SpoolFile, error: type, *args, **kwargs) -> None:
        before, total = self.state(), s.receipt_rejected_total
        with self.assertRaises(error):
            s.apply_ack(*args, **kwargs)
        self.assertEqual((self.state(), s.receipt_rejected_total), (before, total))
        self.assertNotIn("receipt_rejected", [p[0] for p in s.pages])


class ApplyAckRefusalTests(Case):
    """6.3: each refusal writes nothing, and each fails when its check is taken out (the result lists the mutations)."""

    def test_through_seq_above_the_watermark(self) -> None:
        s = self.forwarding()
        self.filled(s)
        self.assert_refused(s, RecordRefused, "tenant", 4, 3, 1, committed(4))
        self.assertEqual(s.apply_ack("tenant", 3, 3, 1, []), 3)  # at the watermark it prunes

    def test_receipt_version_below_the_last_prune(self) -> None:
        s = self.forwarding()
        self.filled(s)
        self.assertEqual(s.apply_ack("tenant", 1, 1, 5, []), 1)
        self.assert_refused(s, RecordRefused, "tenant", 3, 3, 4, [])
        self.assertEqual(s.apply_ack("tenant", 3, 3, 5, []), 2)  # the same version is enough

    def test_every_seq_in_the_range_must_exist(self) -> None:
        s = self.forwarding()
        names = self.filled(s)
        self.assert_refused(s, RecordRefused, "tenant", 9, 9, 1, committed(4, 5, 6, 8))
        self.assertEqual(s.apply_ack("tenant", names["open"], 9, 1, committed(4, 5, 6, 8)), 8)

    def test_a_row_missing_inside_the_range_is_damage(self) -> None:
        s = self.forwarding()
        self.filled(s)
        self.raw().execute("DELETE FROM records WHERE seq = 2")
        with self.assertRaises(SpoolFailedClosed):
            s.apply_ack("tenant", 3, 3, 1, [])
        self.assertEqual((s.state, s.reason), ("failed_closed", "seq_not_contiguous_with_checkpoint"))
        self.assertEqual([r["seq"] for r in self.rows("SELECT seq FROM records")], [1, 3, 4, 5, 6, 7, 8])

    def test_each_write_through_row_needs_exactly_one_receipt(self) -> None:
        s = self.forwarding()
        self.filled(s)
        for receipts in (committed(4, 5), committed(4, 6), committed(5, 6), [],  # one missing
                         committed(4, 5, 6, 6), committed(4, 4, 5, 6)):  # one twice
            with self.subTest(receipts=[r.seq for r in receipts]):
                self.assert_refused(s, RecordRefused, "tenant", 7, 7, 1, receipts)
        self.assertEqual(s.apply_ack("tenant", 7, 7, 1, committed(4, 5, 6)), 7)  # 7 (security) needs none

    def test_refused_unless_it_may_forward(self) -> None:
        """4.4: nothing is pruned before steps 5 and 7 have passed in this run, nor after a store mismatch."""
        s = self.start()  # no store: steps 5 and 7 never run
        s.write_read_outcome("r1", "t1", FIELDS, OK)
        self.assertFalse(s.may_forward)
        self.assert_refused(s, SpoolNotServing, "tenant", 1, 1, 1, committed(1))
        s.close()
        self.clear()
        s = self.forwarding()
        s.write_read_outcome("r1", "t1", FIELDS, OK)
        s.stop_write_through("store_mismatch")
        self.assert_refused(s, SpoolNotServing, "tenant", 1, 1, 1, committed(1))
        s.close()
        os.unlink(self.db + ".wt_stopped.store_mismatch")

    def test_what_the_spec_leaves_open_is_refused(self) -> None:
        """The refusing side where 6.3 says nothing (questions in the result)."""
        s = self.forwarding()
        self.filled(s)
        self.assertEqual(s.apply_ack("tenant", 3, 3, 1, []), 3)
        for args in (("preauth", 4, 4, 1, committed(4)),  # another file
                     ("tenant", 4, 2, 1, committed(4)),  # the watermark below what is pruned (and below through)
                     ("tenant", 4, 5, 1, committed(4, 5)),  # a receipt above through_seq
                     ("tenant", 4, 4, 1, [AckReceipt(4, "lost")]),  # a status nobody knows
                     ("tenant", 4, 4, 1, {4: "committed"}),  # not a list
                     ("tenant", 4, 4, 1, [(4, "committed")]),  # not a receipt
                     ("tenant", 4, 4, 1, [AckReceipt(0, "committed")]),
                     ("tenant", True, 4, 1, committed(4)), ("tenant", 4, 4, -1, committed(4)),
                     ("tenant", 4.0, 4, 1, committed(4))):
            with self.subTest(args=args):
                self.assert_refused(s, RecordRefused, *args)

    def test_a_watermark_below_the_pruned_rows_is_refused_also_for_a_replay(self) -> None:
        s = self.forwarding()
        self.filled(s)
        self.assertEqual(s.apply_ack("tenant", 3, 3, 1, []), 3)
        self.assert_refused(s, RecordRefused, "tenant", 2, 2, 1, [])
        self.assertEqual(s.apply_ack("tenant", 2, 3, 1, []), 0)


class ApplyAckTests(Case):
    def test_apply_ack_contiguity_rejected_receipt_deletes_pages_and_replay_no_op(self) -> None:
        """GLB-T51 (6.3, R3-3): `rejected` and `conflict` rows are deleted like the others, counted and paged once;
        the anchor moves to the chain of `through_seq`; `usage` and the mirror drop per tenant and class; a replay after
        a lost reply is a no-op."""
        s = self.forwarding()
        self.filled(s)
        chains = self.chains()
        receipts = [AckReceipt(2, "rejected"), AckReceipt(4, "committed"), AckReceipt(5, "conflict"),
                    AckReceipt(6, "committed")]
        self.assertEqual(s.apply_ack("tenant", 7, 7, 3, receipts), 7)
        self.assertEqual(self.rows("SELECT pruned_through, pruned_chain, prune_receipt_version, head_seq "
                                   "FROM checkpoint"),
                         [{"pruned_through": 7, "pruned_chain": chains[7], "prune_receipt_version": 3, "head_seq": 8}])
        self.assertEqual([r["seq"] for r in self.rows("SELECT seq FROM records")], [8])
        self.assertEqual(self.usage(), {("t2", "write_through"): 3, ("*", "write_through"): 3})
        self.assert_mirror(s)
        self.assertEqual(s.receipt_rejected_total, 2)
        self.assertEqual([p for p in s.pages if p[0] == "receipt_rejected"],
                         [("receipt_rejected", "tenant: 2 rejected or in conflict, seq 2 to 5")])
        pages = len(s.pages)
        self.assertEqual(s.apply_ack("tenant", 7, 7, 3, receipts), 0)  # the reply was lost: the same ack again
        self.assertEqual(s.apply_ack("tenant", 5, 7, 3, receipts), 0)  # an older one
        self.assertEqual((s.receipt_rejected_total, len(s.pages)), (2, pages))
        self.assertEqual(self.rows("SELECT pruned_through, prune_receipt_version FROM checkpoint"),
                         [{"pruned_through": 7, "prune_receipt_version": 3}])

    def test_prune_never_exceeds_watermark_or_touches_open_intents(self) -> None:
        """GLB-T52 (6.3, 4.2): the open row of a pruned intent stays, still closes with TX2, and the file restarts from
        the new anchor (step 4)."""
        s = self.forwarding()
        names = self.filled(s)
        self.assertEqual(s.apply_ack("tenant", names["open"], 8, 1, committed(4, 5, 6, 8)), 8)
        self.assertEqual(self.rows("SELECT audit_id, seq FROM open_intents"), [{"audit_id": "open", "seq": 8}])
        self.assertEqual(self.usage(), {("t2", "write_through"): 2, ("*", "write_through"): 2})
        self.assertEqual(s.write_outcome("open", OK), 9)
        outcome = base.json.loads(self.rows("SELECT body FROM records WHERE seq = 9")[0]["body"])
        self.assertEqual((outcome["tenant_id"], outcome["memberRef"], outcome["status"]),
                         ("t2", FIELDS["memberRef"], 200))
        c = self.rows("SELECT pruned_chain FROM checkpoint")[0]["pruned_chain"]
        s.close()
        s = self.start(store=FakeAuditStore(at(8, c, 8, c)))
        self.assertTrue((s.ready, s.may_forward) == (True, True), s.reason)

    def test_pruned_intent_recovered_with_identity_fields_from_open_row(self) -> None:
        """GLB-T30 (DP5, 4.4 step 6): after a restart the open row of a pruned intent is closed from its own copy."""
        s = self.forwarding()
        self.filled(s)
        s.apply_ack("tenant", 8, 8, 1, committed(4, 5, 6, 8))
        c = self.rows("SELECT pruned_chain FROM checkpoint")[0]["pruned_chain"]
        s.close()
        s = self.start(store=FakeAuditStore(at(8, c, 8, c)))
        self.assertEqual((s.ready, self.rows("SELECT * FROM open_intents")), (True, []))
        outcome = base.json.loads(self.rows("SELECT body FROM records WHERE seq = 9")[0]["body"])
        self.assertEqual((outcome["audit_id"], outcome["tenant_id"], outcome["memberRef"], outcome["reason"]),
                         ("open", "t2", FIELDS["memberRef"], "unknown_after_restart"))

    def test_snapshot_and_ack_serialised_per_stream(self) -> None:
        """GLB-T67 (6.1, R3-2 local half): while PLT-032 holds `stream_guard`, TX5 waits for it, and then runs."""
        s = self.forwarding()
        self.filled(s)
        guard, trying = s.stream_guard, threading.Event()

        class Watched:
            def __enter__(self):
                trying.set()
                guard.acquire()

            def __exit__(self, *_):
                guard.release()

        reached = []
        s._hook = reached.append
        s.stream_guard = Watched()
        result: list = []
        with guard:
            snapshot = s.local_snapshot()
            worker = threading.Thread(target=lambda: result.append(s.apply_ack("tenant", 3, 3, 1, [])), daemon=True)
            worker.start()
            self.assertTrue(trying.wait(WAIT))
            self.assertNotIn("tx5.before_commit", reached)
            self.assertEqual(s.local_snapshot(), snapshot)
        worker.join(WAIT)
        self.assertEqual((result, reached[-2:]), ([3], ["tx5.before_commit", "tx5.after_commit"]))

    def test_a_rolled_back_ack_changes_nothing(self) -> None:
        """DP5 before COMMIT, in this process: rolled back, the mirror and the counter untouched, and it can be sent
        again."""
        s = self.forwarding()
        self.filled(s)
        before = self.state()

        def hook(point: str) -> None:
            if point == "tx5.before_commit":
                raise OSError("power")

        s._hook = hook
        with self.assertRaises(OSError):
            s.apply_ack("tenant", 7, 7, 1, [AckReceipt(2, "rejected"), *committed(4, 5, 6)])
        self.assertEqual((self.state(), s.receipt_rejected_total, s.state), (before, 0, "serving"))
        self.assert_mirror(s)
        s._hook = None
        self.assertEqual(s.apply_ack("tenant", 7, 7, 1, [AckReceipt(2, "rejected"), *committed(4, 5, 6)]), 7)
        self.assert_mirror(s)


def _child(directory: str, point: str) -> None:
    """Crash child: a file of every class, then TX5 through 7, killed at `point`."""
    def hook(p: str) -> None:
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)
            signal.pause()  # the signal may reach another thread first: this one must not go on

    base.issue_on_use().start()
    with base.roomy_volume():
        s = SpoolFile.start(directory, stream="tenant", instance_id=INSTANCE, keys=FakeKeys(), environment="test",
                            clock=lambda: TS, store=FakeAuditStore())
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", OK)
        s.write_read_outcome("r1", "t2", FIELDS, OK)
        s.write_intent("open", "t2", FIELDS)
        s._hook = hook
        s.apply_ack("tenant", 3, 3, 1, committed(1, 2, 3))
    sys.exit(3)  # the hook was not reached


class CrashTests(Case):
    def crash_at(self, point: str) -> None:
        proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60, capture_output=True)
        self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])

    def test_sigkill_at_dp5(self) -> None:
        """7.1 DP5: before COMMIT nothing is pruned and the same ack prunes after the restart; after COMMIT the rows are
        gone, the open row is untouched (GLB-T30), the file starts from the new anchor, and the ack again is a no-op."""
        self.crash_at("tx5.before_commit")
        c = self.chains()
        self.assertEqual((sorted(c), self.rows("SELECT pruned_through FROM checkpoint")),
                         ([0, 1, 2, 3, 4], [{"pruned_through": 0}]))
        s = self.start(store=FakeAuditStore(at(3, c[3], 3, c[3])))
        self.assertTrue(s.may_forward, s.reason)
        # step 6 closed the open row (5); the same ack prunes now
        self.assertEqual(s.apply_ack("tenant", 3, 3, 1, committed(1, 2, 3)), 3)
        s.close()
        self.clear()
        self.crash_at("tx5.after_commit")
        cp = self.rows("SELECT pruned_through, pruned_chain FROM checkpoint")[0]
        self.assertEqual((cp["pruned_through"], [r["seq"] for r in self.rows("SELECT seq FROM records")],
                          self.rows("SELECT audit_id FROM open_intents")), (3, [4], [{"audit_id": "open"}]))
        s = self.start(store=FakeAuditStore(at(3, cp["pruned_chain"], 3, cp["pruned_chain"])))
        self.assertTrue((s.ready, s.may_forward) == (True, True), s.reason)
        self.assertEqual(s.apply_ack("tenant", 3, 3, 1, committed(1, 2, 3)), 0)
        self.assertEqual(self.rows("SELECT audit_id, phase FROM records ORDER BY seq"),
                         [{"audit_id": "open", "phase": "intent"}, {"audit_id": "open", "phase": "outcome"}])


class IssuedIdTests(Case):
    """Q-925, option (a): only ids that this file issued in this run, each used once."""

    strict_ids = True

    def test_ids_are_new_and_counted(self) -> None:
        s = self.start()
        ids = {s.issue_audit_id() for _ in range(100)}
        self.assertEqual((len(ids), s.issued_unused()), (100, 100))
        self.assertTrue(all(len(a) == 32 and int(a, 16) >= 0 for a in ids))

    def test_an_id_the_file_did_not_issue_is_refused_on_every_path(self) -> None:
        s = self.start()
        made_up = "a" * 32
        other = self.start(stream="preauth").issue_audit_id()  # the other file's
        for audit_id in (made_up, other):
            for call in (lambda a: s.write_intent(a, "t1", FIELDS), lambda a: s.begin_read(a, "t1"),
                         lambda a: s.write_read_outcome(a, "t1", FIELDS, OK),
                         lambda a: s.write_security_refusal(a, "t1", CODE, {"token_id": "tok"}),
                         lambda a: s.buffer_record(a, "t1", FIELDS, OK)):
                with self.subTest(audit_id=audit_id), self.assertRaises(RecordRefused):
                    call(audit_id)
        s.flush_batch()
        self.assertEqual((self.rows("SELECT * FROM records"), dict(s._ledger.in_flight)), ([], {}))
        self.assertEqual(s.refusal_counts(), {("t1", "R", "record_refused"): 2})  # TX12 is counted by its caller

    def test_each_id_is_used_once_and_a_refused_call_leaves_it_unused(self) -> None:
        s = self.start()
        uses = (lambda a: s.write_intent(a, "t1", FIELDS), lambda a: s.write_read_outcome(a, "t1", FIELDS, OK),
                lambda a: s.write_security_refusal(a, "t1", CODE, {"token_id": "tok"}),
                lambda a: s.buffer_record(a, "t1", FIELDS, OK), lambda a: s.begin_read(a, "t1"))
        for first in uses:
            audit_id = s.issue_audit_id()
            first(audit_id)
            for again in uses:
                if first is uses[4] and again in (uses[1], uses[3]):
                    continue  # TX3 and a denial of the read that holds the place: the test below
                with self.subTest(first=uses.index(first), again=uses.index(again)), self.assertRaises(RecordRefused):
                    again(audit_id)
            s.end_read(audit_id, "t1")
        self.assertEqual(s.issued_unused(), 0)
        s.stop_write_through("intents_missing")  # W and T are refused now: nothing is written, the id stays unused
        audit_id = s.issue_audit_id()
        with self.assertRaises(AdmissionRefused):
            s.write_intent(audit_id, "t1", FIELDS)
        self.assertEqual(s.issued_unused(), 1)
        self.assertIs(s.buffer_record(audit_id, "t1", FIELDS, OK), True)
        self.assertEqual(s.issued_unused(), 0)

    def test_a_denial_after_begin_read_keeps_the_request_id(self) -> None:
        """Path R takes the id of a read that holds its place; TX3 then refuses it, as it is buffered."""
        s = self.start()
        audit_id = s.issue_audit_id()
        s.begin_read(audit_id, "t1")
        self.assertIs(s.buffer_record(audit_id, "t1", FIELDS, {"status": 403}), True)
        with self.assertRaises(RecordRefused):
            s.write_read_outcome(audit_id, "t1", FIELDS, OK)
        with self.assertRaises(RecordRefused):
            s.buffer_record(audit_id, "t1", FIELDS, {"status": 403})
        self.assertEqual(s.flush_batch(), 1)

    def test_a_pruned_id_stays_refused_in_the_same_run_and_after_a_restart(self) -> None:
        """Whatever used it first (TX3 alone, `begin_read` and TX3, TX1 and TX2, TX12, path R and TX9), only issuance
        stops it: once pruned, the file holds no row of it, so its own check would let it through."""
        def tx3(s, a): s.write_read_outcome(a, "t1", FIELDS, OK)
        def read(s, a): (s.begin_read(a, "t1"), s.write_read_outcome(a, "t1", FIELDS, OK))
        def write(s, a): (s.write_intent(a, "t1", FIELDS), s.write_outcome(a, OK))
        def tx12(s, a): s.write_security_refusal(a, "t1", CODE, {"token_id": "tok"})
        def path_r(s, a): (s.buffer_record(a, "t1", FIELDS, OK), s.flush_batch())

        reuses = (lambda s, a: s.write_read_outcome(a, "t1", FIELDS, OK), lambda s, a: s.write_intent(a, "t1", FIELDS),
                  lambda s, a: s.write_security_refusal(a, "t1", CODE, {"token_id": "tok"}),
                  lambda s, a: s.buffer_record(a, "t1", FIELDS, OK), lambda s, a: s.begin_read(a, "t1"))
        for first in (tx3, read, write, tx12, path_r):
            with self.subTest(first=first.__name__):
                self.clear()
                s = self.forwarding()
                used = s.issue_audit_id()
                first(s, used)
                head = self.rows("SELECT head_seq FROM checkpoint")[0]["head_seq"]
                receipts = [AckReceipt(r["seq"], "committed") for r in
                            self.rows("SELECT seq FROM records WHERE audit_class = 'write_through'")]
                self.assertEqual(s.apply_ack("tenant", head, head, 1, receipts), head)
                spool_rows.audit_id_unused(self.raw(), used)  # raises if a row still names it
                self.assertNotIn(used, s._ledger.reconciled)
                for again in reuses:
                    with self.assertRaises(RecordRefused):
                        again(s, used)
                c = self.rows("SELECT pruned_chain FROM checkpoint")[0]["pruned_chain"]
                s.close()
                s = self.start(store=FakeAuditStore(at(head, c, head, c)))
                self.assertTrue(s.may_forward)
                for again in reuses:
                    with self.assertRaises(RecordRefused):
                        again(s, used)
                s.flush_batch()
                self.assertEqual(self.rows("SELECT * FROM records WHERE audit_id = ?", (used,)), [])
                s.close()


class UsedKeyTests(Case):
    """Q-925, option (a): a key id that was active stays refused for TX7 after its rows are pruned."""

    def test_a_pruned_key_id_stays_refused_in_the_same_run_and_after_a_restart(self) -> None:
        keys = FakeKeys(current="k1")
        s = self.forwarding(keys=keys)
        s.write_read_outcome("r1", "t1", FIELDS, OK)
        s.rotate_key("k2")  # seq 2, under k1
        s.write_read_outcome("r2", "t1", FIELDS, OK)  # seq 3, under k2
        self.assertEqual(s.apply_ack("tenant", 2, 2, 1, committed(1)), 2)
        conn = self.raw()
        self.assertEqual(conn.execute("SELECT (SELECT count(*) FROM records WHERE key_id = 'k1') + "
                                      "(SELECT count(*) FROM open_intents WHERE key_id = 'k1')").fetchone(), (0,))
        self.assertEqual(sorted(r["key_id"] for r in self.rows("SELECT * FROM used_keys")), ["k1", "k2"])
        self.assertEqual(s.key_dependents("k1"), 0)  # the table is not a dependency (4.5)
        with self.assertRaises(RecordRefused):
            s.rotate_key("k1")
        self.assertTrue(s.key_id_used("k1"))
        c = self.rows("SELECT pruned_chain FROM checkpoint")[0]["pruned_chain"]
        s.close()
        s = self.start(FakeKeys(current="k2"), store=FakeAuditStore(at(2, c, 2, c)))
        self.assertTrue(s.ready, s.reason)
        with self.assertRaises(RecordRefused):
            s.rotate_key("k1")
        self.assertEqual(s.rotate_key("k3"), 4)

    def test_a_key_that_rows_name_must_be_in_the_table(self) -> None:
        """Step 4, key-free: a row, an open row, the checkpoint or a rotation record naming a key that `used_keys`
        lacks fails the file closed."""
        s = self.start(FakeKeys(current="k1"))
        s.write_read_outcome("r1", "t1", FIELDS, OK)
        s.rotate_key("k2")
        s.close()
        for key in ("k1", "k2"):
            with self.subTest(key=key):
                self.raw().execute("DELETE FROM used_keys WHERE key_id = ?", (key,))
                s = self.start(FakeKeys(current="k2"))
                self.assert_failed_closed(s, "key_not_in_used_keys")
                s.close()
                os.unlink(self.db + ".failed")
                self.raw().execute("INSERT INTO used_keys VALUES (?)", (key,))
                s = self.start(FakeKeys(current="k2"))
                self.assertTrue(s.ready, s.reason)
                s.close()


class StopWriteThroughTests(Case):
    """6.5 with the own-file rule of `fail_closed`."""

    def test_not_this_writers_file_gets_no_marker(self) -> None:
        marker = self.db + ".wt_stopped.store_mismatch"
        for end in (SpoolFile.close, lambda s: s._stop_writer("fenced", "test")):
            with self.subTest(end=end):
                self.clear()
                s = self.start()
                end(s)
                state = s.state
                with self.assertRaises(SpoolNotServing):
                    s.stop_write_through("store_mismatch")
                self.assertEqual((s.state, os.path.exists(marker), s._ledger.stop_reasons), (state, False, set()))
        self.clear()
        self.start().close()
        s = self.start(instance_id="gw-OTHER")
        self.assertEqual((s.state, s.reason), ("corrupt", "owner_instance_or_stream"))
        with self.assertRaises(SpoolNotServing):
            s.stop_write_through("store_mismatch")
        self.assertEqual((os.path.exists(marker), s._ledger.stop_reasons, s._ledger.unwritten_markers),
                         (False, set(), {}))
        self.assertIn(("stop_write_through_refused", "tenant: store_mismatch: the file is another writer's"), s.pages)
        s.close()
        self.assertEqual(self.start().state, "serving")

    def test_an_own_file_that_stopped_still_gets_the_marker(self) -> None:
        s = self.start()
        s.fail_closed("test")
        s.stop_write_through("store_mismatch")
        self.assertTrue(os.path.exists(self.db + ".wt_stopped.store_mismatch"))
        self.assertEqual(s.stop_reasons(), ("store_mismatch",))


class StaffSubjectTests(unittest.TestCase):
    def test_the_operator_pattern_is_the_contracts(self) -> None:
        """README condition 16: the same pattern as `staffSubject`, whose `(?![\\s\\S])` is the end of the text."""
        from gateway.spool.constants import STAFF_SUBJECT_PATTERN
        schema = base.json.loads((Path(__file__).resolve().parents[3] / "contracts"
                                  / "country-pack-common.schema.json").read_text(encoding="utf-8"))
        self.assertEqual("^" + STAFF_SUBJECT_PATTERN + r"(?![\s\S])", schema["$defs"]["staffSubject"]["pattern"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        _child(*sys.argv[2:4])
    else:
        unittest.main()
