"""PLT-028 slice 2a: Eldon's #789 Lows 17 and 22, TX7 rotation, TX4 aggregate, TX3 read outcome, TX12 security refusal.

Spec: docs/specs/gateway-audit-spool.md revision 2.3. No 5.1 admission yet (slice 2b), as for TX1 in slice 1.
Helpers, fake keys and the independent section 1 formulas come from `test_plt_028_audit_spool`.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
from test_plt_028_audit_spool_checks import _FailingConn, _sqlite_error  # noqa: E402

from gateway.spool import (  # noqa: E402
    BodyTooLarge, RecordRefused, SpoolError, SpoolFailedClosed, SpoolFile, SpoolFull, SpoolNotServing, StartInterrupted,
    rotate_keys,
)
from gateway.metering import TENANT_ID_RE  # noqa: E402
from gateway.spool import rows  # noqa: E402
from gateway.spool.constants import TENANT_ID_PATTERN  # noqa: E402
from gateway.spool.crypto import KeyUnavailable  # noqa: E402
from gateway.spool.recovery import _Fail  # noqa: E402

FakeKeys, INTENT_FIELDS, INSTANCE, TS = base.FakeKeys, base.INTENT_FIELDS, base.INSTANCE, base.TS
FULL = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_FULL, "SQLITE_FULL")
IOERR = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_IOERR_WRITE, "SQLITE_IOERR_WRITE")
CORRUPT = _sqlite_error(sqlite3.DatabaseError, sqlite3.SQLITE_CORRUPT, "SQLITE_CORRUPT")
ROUTE = {"route": "/api/v1/invoices", "method": "GET", "param_count": 1}


class Case(base.SpoolTestCase):
    def preauth(self, keys=None, **kw) -> SpoolFile:
        s = SpoolFile.start(self.dir, stream="preauth", instance_id=INSTANCE, keys=keys or FakeKeys(), clock=lambda: TS,
                            **kw)
        self.spools.append(s)
        return s

    def body(self, seq: int, db: str | None = None) -> dict:
        conn = sqlite3.connect(db or self.db)
        self.addCleanup(conn.close)
        return json.loads(conn.execute("SELECT body FROM records WHERE seq = ?", (seq,)).fetchone()[0])

    def assert_chain(self, seq: int, key_id: str) -> None:
        row, = self.rows("SELECT * FROM records WHERE seq = ?", (seq,))
        prev = self.rows("SELECT chain FROM records WHERE seq = ?", (seq - 1,))
        self.assertEqual((row["key_id"], row["chain"]),
                         (key_id, base._chain(key_id, prev[0]["chain"] if prev else base.ZERO, row["body"])))


class EldonLowTests(Case):
    """#789 Lows carried to this slice (merge record 7813300731)."""

    def test_item17_non_corrupt_error_in_step4_fails_closed_not_raised(self) -> None:
        """4.4 step 4: a failure other than SQLITE_CORRUPT/NOTADB is a local-volume failure; start() returns.
        Changed on purpose in 2b-6h (#1034 item 19): a passing read error (here SQLITE_IOERR_READ) now ends the start
        with `StartInterrupted` and no marker; one that is no SQLite read error still fails closed."""
        self.start().close()
        io = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_IOERR_READ, "SQLITE_IOERR_READ")
        with mock.patch("gateway.spool.spool.verify_file", side_effect=io), self.assertRaises(StartInterrupted):
            self.start()
        self.assertFalse(os.path.exists(self.db + ".failed"))
        with mock.patch("gateway.spool.spool.verify_file", side_effect=_sqlite_error(
                sqlite3.OperationalError, sqlite3.SQLITE_ERROR, "SQLITE_ERROR")):
            s = self.start()
        self.assert_failed_closed(s, "step4:SQLITE_ERROR")

    def test_item17_usage_rewrite_failure_fails_closed_not_raised(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()
        self.raw().execute("UPDATE usage SET units = 99")

        def boom(conn, usage):
            raise FULL

        with mock.patch.object(SpoolFile, "_rewrite_usage", staticmethod(boom)), self.assertRaises(StartInterrupted):
            self.start()  # changed on purpose in 2b-6h: a full disk here writes no marker (#947, #1034 item 19)
        self.assertFalse(os.path.exists(self.db + ".failed"))

        def bad(conn, usage):
            raise ValueError("x")

        with mock.patch.object(SpoolFile, "_rewrite_usage", staticmethod(bad)):
            s = self.start()
        self.assert_failed_closed(s, "step4_usage_rewrite:")

    def test_item17_open_row_seq_outside_be64_fails_closed_not_raised(self) -> None:
        """`open_intents.seq` has no CHECK; a negative seq must not crash the MAC check at start."""
        self.start().close()
        body = base._canon({"audit_id": "z", "tenant_id": "t1", "seq": -1, "key_id": "k1", "phase": "intent",
                            "audit_class": "write_through", "instance_id": INSTANCE, "stream": "tenant"})
        self.raw().execute("INSERT INTO open_intents VALUES ('z', -1, 't1', 'k1', zeroblob(32), ?, 1, zeroblob(32))",
                           (body,))
        self.assert_failed_closed(self.start(), "open_row_seq:z")

    def test_item17_any_other_step4_error_fails_closed(self) -> None:
        self.start().close()
        with mock.patch("gateway.spool.spool.verify_file", side_effect=ValueError("x")):
            self.assert_failed_closed(self.start(), "step4:ValueError")

    def test_rollback_failure_before_commit_fails_closed(self) -> None:
        """A writer left inside a transaction would 503 every later write while reporting ready."""
        s = self.start()
        s._conn = _FailingConn(s._conn, ("INSERT", "ROLLBACK"), FULL)
        with self.assertRaises(SpoolFailedClosed):
            s.write_intent("a1", "t1", INTENT_FIELDS)
        self.assert_failed_closed(s, "tx1_rollback_failed")
        self.assertEqual(s.reason, "tx1_rollback_failed:SQLITE_FULL")  # #814 Info I1: what failed first is kept

    def test_item22_full_before_commit_rolls_back_and_keeps_serving(self) -> None:
        """7.2: a full disk refuses this write (503) and the file keeps serving; 7.4 lists no FULL trigger."""
        s = self.start()
        (pages,) = s._conn.execute("PRAGMA page_count").fetchone()
        s._conn.execute(f"PRAGMA max_page_count = {pages}").fetchall()
        with self.assertRaises(SpoolFull):
            for i in range(500):  # until the page cap bites; 8 open writes per tenant (5.4)
                s.write_intent(f"a{i}", f"t{i // 8}", INTENT_FIELDS)
        kept = len(self.rows("SELECT * FROM records"))
        self.assertEqual((s.state, s._conn.in_transaction, kept), ("serving", False, i))
        s._conn.execute("PRAGMA max_page_count = 1073741823").fetchall()
        s.write_intent(f"a{i}", f"t{i // 8}", INTENT_FIELDS)
        self.assertTrue(self.restart(s).ready)

    def test_item22_full_on_commit_rolls_back_and_keeps_serving(self) -> None:
        s = self.start()
        real = s._conn
        s._conn = _FailingConn(real, "COMMIT", FULL)
        with self.assertRaises(SpoolFull):
            s.write_intent("a1", "t1", INTENT_FIELDS)
        s._conn = real
        self.assertEqual((s.state, real.in_transaction, self.rows("SELECT * FROM open_intents")), ("serving", False, []))
        s.write_intent("a1", "t1", INTENT_FIELDS)
        self.assertEqual(s.write_outcome("a1", {"status": 201}), 2)
        self.assertTrue(self.restart(s).ready)

    def test_item22_commit_error_with_failed_rollback_fails_closed(self) -> None:
        """A COMMIT error that leaves the transaction open is an unknown commit state: fail closed."""
        s = self.start()
        s._conn = _FailingConn(s._conn, ("COMMIT", "ROLLBACK"), FULL)
        with self.assertRaises(SpoolFailedClosed):
            s.write_intent("a1", "t1", INTENT_FIELDS)
        self.assert_failed_closed(s, "tx1_commit_unresolved")


class RotationTests(Case):
    """TX7 and 4.5 (GLB-T59, T84; DP7)."""

    def test_rotation_record_under_old_key_then_new_key(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        self.assertEqual(s.rotate_key("k2"), 2)
        body = self.body(2)
        self.assertEqual((body["phase"], body["audit_class"], body["tenant_id"], body["audit_id"], body["key_id"],
                          body["new_key_id"]), ("key_rotation", "band", "", None, "k1", "k2"))
        self.assert_chain(2, "k1")
        self.assertEqual(self.rows("SELECT active_key_id FROM checkpoint")[0]["active_key_id"], "k2")
        self.assertEqual(s.write_outcome("a1", {"status": 200}), 3)  # open row under k1 closes after rotation
        self.assert_chain(3, "k2")
        self.assertEqual(self.usage()[("", "band")], 1)
        self.assertEqual(self.usage()[("*", "band")], 1)
        s = self.restart(s, FakeKeys(current="k2"))
        self.assertTrue(s.ready, s.reason)
        self.restart(s, FakeKeys(current="k2", unloadable=("k1",)))
        self.assertEqual(self.spools[-1].state, "key_missing")

    def test_rotation_refused_without_writing(self) -> None:
        s = self.start(FakeKeys(unloadable=("k9",)))
        for bad, exc in (("k1", RecordRefused), ("", RecordRefused), (7, RecordRefused), ("k" * 65, RecordRefused),
                         ("k9", SpoolError)):
            with self.assertRaises(exc, msg=repr(bad)):
                s.rotate_key(bad)
        self.assertEqual((s.state, self.rows("SELECT * FROM records")), ("serving", []))

    def test_rotation_needs_a_serving_file(self) -> None:
        s = self.start(FakeKeys(unloadable=()))
        s.close()
        with self.assertRaises(SpoolNotServing):
            s.rotate_key("k2")

    def test_partial_rotation_each_file_chains_under_its_own_key(self) -> None:
        """GLB-T84: TX7 on tenant, then preauth; a preauth failure leaves each file on its own key; retry finishes."""
        def hook(point: str) -> None:
            if point == "tx7.before_commit" and fail["on"]:
                raise RuntimeError("injected")

        fail = {"on": True}
        t = self.start()
        p = self.preauth(environment="test", test_hook=hook)
        with self.assertRaises(RuntimeError):
            rotate_keys(t, p, "k2")
        self.assertEqual((t.active_key_id(), p.active_key_id()), ("k2", "k1"))
        self.assertIn("key_rotation_failed", [e for e, _ in p.pages])
        self.assertTrue(p.ready)
        t.write_intent("a1", "t1", INTENT_FIELDS)
        self.assert_chain(2, "k2")  # tenant chains under k2 while preauth keeps k1
        pre = os.path.join(self.dir, "spool-preauth.db")
        conn = sqlite3.connect(pre)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT count(*) FROM records").fetchone()[0], 0)
        fail["on"] = False
        rotate_keys(t, p, "k2")  # retry: tenant is skipped, preauth rotates under its own old key
        self.assertEqual((t.active_key_id(), p.active_key_id()), ("k2", "k2"))
        body = self.body(1, pre)
        self.assertEqual((body["phase"], body["key_id"], body["new_key_id"]), ("key_rotation", "k1", "k2"))
        self.assertEqual(len(self.rows("SELECT * FROM records WHERE phase = 'key_rotation'")), 1)
        p.close()
        self.assertTrue(self.preauth().ready)

    def test_tenant_rotation_failure_pages_and_leaves_both_files(self) -> None:
        def hook(point: str) -> None:
            if point == "tx7.before_commit":
                raise RuntimeError("injected")

        t = self.start(environment="test", test_hook=hook)
        p = self.preauth()
        with self.assertRaises(RuntimeError):
            rotate_keys(t, p, "k2")
        self.assertEqual((t.active_key_id(), p.active_key_id(), t.ready), ("k1", "k1", True))
        self.assertIn("key_rotation_failed", [e for e, _ in t.pages])

    def test_rotate_keys_refuses_before_any_write_if_a_file_cannot_rotate(self) -> None:
        t = self.start()
        p = self.preauth(FakeKeys(unloadable=("k2",)))
        with self.assertRaises(SpoolError):
            rotate_keys(t, p, "k2")
        self.assertEqual((t.active_key_id(), p.active_key_id()), ("k1", "k1"))


class FixRoundOneTests(Case):
    """#814 fix round 1: Eldon's line-by-line Option B items 1, 2, 4, 6 and 9."""

    def _overflow(self, *args, **kw):
        raise OverflowError("injected")

    # Item 1 (review N1, L4): start() never raises.
    def test_item1_unexpected_error_in_usage_rewrite_fails_closed(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()
        self.raw().execute("UPDATE usage SET units = 99")
        with mock.patch.object(SpoolFile, "_rewrite_usage", staticmethod(self._overflow)):
            s = self.start()
        self.assert_failed_closed(s, "step4_usage_rewrite:OverflowError")

    def test_item1_unexpected_error_in_tx6_fails_closed(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()
        with mock.patch.object(SpoolFile, "_insert_record", staticmethod(self._overflow)):
            s = self.start()
        self.assert_failed_closed(s, "tx6_failed:a1:OverflowError")

    # Item 2 (review L1): a stuck transaction fails closed before the key-unavailable branch.
    def test_item2_key_failure_with_failed_rollback_fails_closed(self) -> None:
        keys = FakeKeys()
        s = self.start(keys)
        s._ring._derived.pop("k1")
        keys.unloadable.add("k1")  # TX7 chains the rotation record under k1: KeyUnavailable inside the transaction
        s._conn = _FailingConn(s._conn, "ROLLBACK", FULL)
        with self.assertRaises(SpoolFailedClosed):
            s.rotate_key("k2")
        self.assert_failed_closed(s, "tx7_rollback_failed")
        self.assertEqual(s.reason, "tx7_rollback_failed:KeyUnavailable")

    # Item 4 (review L5, L6): no return to a key the file used; fresh load before the writer lock.
    def test_item4_rotation_back_to_a_used_key_refused(self) -> None:
        s = self.start()
        s.rotate_key("k2")
        with self.assertRaises(RecordRefused):
            s.rotate_key("k1")
        self.assertEqual((s.state, s.active_key_id(), len(self.rows("SELECT * FROM records"))), ("serving", "k2", 1))

    def test_item4_rotate_keys_refuses_a_used_key_before_any_write(self) -> None:
        t, p = self.start(), self.preauth()
        p.rotate_key("k2")
        p.rotate_key("k3")
        with self.assertRaises(RecordRefused):  # tenant never used k2, preauth did: refused before tenant is written
            rotate_keys(t, p, "k2")
        self.assertEqual((t.active_key_id(), p.active_key_id()), ("k1", "k3"))
        self.assertEqual(self.rows("SELECT * FROM records"), [])

    def test_item4_new_key_loaded_fresh_not_from_the_ring_cache(self) -> None:
        keys = FakeKeys()
        s = self.start(keys)
        s._ring.derived("k3")  # cached
        keys.unloadable.add("k3")  # the secret store no longer has it
        with self.assertRaises(SpoolError):
            s.rotate_key("k3")
        self.assertEqual((s.state, s.active_key_id(), self.rows("SELECT * FROM records")), ("serving", "k1", []))

    def test_item4_rotate_keys_pre_check_loads_fresh(self) -> None:
        """A key cached in preauth's ring but gone from its store is refused before tenant is written."""
        pkeys = FakeKeys()
        t, p = self.start(), self.preauth(pkeys)
        p._ring.derived("k2")
        pkeys.unloadable.add("k2")
        with self.assertRaises(SpoolError):
            rotate_keys(t, p, "k2")
        self.assertEqual((t.active_key_id(), p.active_key_id(), self.rows("SELECT * FROM records")), ("k1", "k1", []))

    def test_item4_new_key_loaded_before_the_writer_lock(self) -> None:
        held = []

        class Keys(FakeKeys):
            def load(self, key_id):
                if key_id == "k2":
                    held.append(s._writer_lock.locked())
                return super().load(key_id)

        s = self.start(Keys())
        s.rotate_key("k2")
        self.assertEqual(held, [False])

    # Item 6 (review L2): the rotate_keys failure page is always sent and says what is known.
    def test_item6_commit_io_error_pages_key_state_unknown(self) -> None:
        t, p = self.start(), self.preauth()
        p._conn = _FailingConn(p._conn, "COMMIT", IOERR)
        with self.assertRaises(SpoolFailedClosed):
            rotate_keys(t, p, "k2")
        (detail,) = [d for e, d in p.pages if e == "key_rotation_failed"]
        self.assertIn("preauth key state unknown", detail)
        self.assertIn("['tenant']", detail)

    def test_item6_file_stopped_mid_rotation_still_pages(self) -> None:
        def hook(point: str) -> None:
            if point == "tx7.after_commit":
                p.close()  # preauth stops after tenant committed: its active_key_id() now raises

        t = self.start(environment="test", test_hook=hook)
        p = self.preauth()
        with self.assertRaises(SpoolNotServing):
            rotate_keys(t, p, "k2")
        (detail,) = [d for e, d in p.pages if e == "key_rotation_failed"]
        self.assertIn("preauth key state unknown", detail)
        self.assertIn("['tenant']", detail)

    def test_item6_rotated_list_cannot_raise(self) -> None:
        def hook(point: str) -> None:
            if point == "tx7.before_commit":
                raise RuntimeError("injected")

        t = self.start(environment="test", test_hook=hook)
        p = self.preauth()
        real = p.active_key_id  # first call: the pre-check; second: building the rotated list after tenant fails
        with mock.patch.object(p, "active_key_id", side_effect=[real(), SpoolNotServing("x")]):
            with self.assertRaises(RuntimeError):
                rotate_keys(t, p, "k2")
        (detail,) = [d for e, d in t.pages if e == "key_rotation_failed"]
        self.assertIn("tenant kept its key", detail)

    # Item 9 (review L3): the open-row seq range is a key-free check.
    def test_item9_negative_seq_under_unloadable_key_fails_closed(self) -> None:
        self.start().close()
        body = base._canon({"audit_id": "z", "tenant_id": "t1", "seq": -1, "key_id": "k9", "phase": "intent",
                            "audit_class": "write_through", "instance_id": INSTANCE, "stream": "tenant"})
        self.raw().execute("INSERT INTO open_intents VALUES ('z', -1, 't1', 'k9', zeroblob(32), ?, 1, zeroblob(32))",
                           (body,))
        self.assert_failed_closed(self.start(FakeKeys(unloadable=("k9",))), "open_row_seq:z")


class AggregateTests(Case):
    """TX4 (5.2 step 5, 4.6)."""

    def test_aggregate_record_band_class_and_usage(self) -> None:
        s = self.start()
        self.assertEqual(s.write_aggregate("t1", TS, TS, {"R": {"over_share": 3}, "W": {"over_limit": 1}}), 1)
        self.assertEqual(s.write_aggregate("", TS, TS, {"S": {"caller_mismatch": 2}}), 2)
        body = self.body(1)
        self.assertEqual((body["phase"], body["audit_class"], body["audit_id"], body["tenant_id"], body["counts"]),
                         ("aggregate", "band", None, "t1", {"R": {"over_share": 3}, "W": {"over_limit": 1}}))
        self.assertEqual(self.usage(), {("t1", "band"): 1, ("", "band"): 1, ("*", "band"): 2})
        self.assertTrue(self.restart(s).ready)

    def test_aggregate_bad_counts_refused(self) -> None:
        s = self.start()
        for counts in ({"Q": {"x": 1}}, {"R": {"x": -1}}, {"R": {"x": True}}, {"R": {"x": 1.0}}, {"R": {1: 1}},
                       {"R": []}, [], {"S": {"caller_mismatch": 1}}):
            with self.assertRaises(RecordRefused, msg=repr(counts)):
                s.write_aggregate("t1", TS, TS, counts)
        for tenant in ("*", None):
            with self.assertRaises(RecordRefused):
                s.write_aggregate(tenant, TS, TS, {})
        with self.assertRaises(BodyTooLarge):
            s.write_aggregate("t1", TS, TS, {"R": {f"r{i:04}": i for i in range(400)}})
        self.assertEqual(self.rows("SELECT * FROM records"), [])


class ReadOutcomeTests(Case):
    """TX3 (3, N6): a read bound to a read-only client; tenant file only."""

    def test_read_outcome_record_and_usage(self) -> None:
        s = self.start()
        fields = dict(INTENT_FIELDS, **ROUTE)
        self.assertEqual(s.write_read_outcome("r1", "t1", fields, {"status": 200, "latency_ms": 5}), 1)
        body = self.body(1)
        self.assertEqual((body["phase"], body["audit_class"], body["memberRef"], body["status"]),
                         ("outcome", "write_through", "m-17", 200))
        self.assertIs(body["read_only"], True)  # step 7 (4.4): it closes no write
        self.assertEqual(self.usage(), {("t1", "write_through"): 1, ("*", "write_through"): 1})
        self.assertTrue(self.restart(s).ready)

    def test_read_outcome_refusals(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        refused = (
            ("a1", "t1", ROUTE, {"status": 200}),  # an open intent with this id: start would fail closed
            ("r1", "t1", ROUTE, {"status": None}),
            ("r1", "t1", ROUTE, {"status": 200, "reason": "unknown_after_restart"}),
            ("r1", "t1", {"user_id": "u"}, {"status": 200}),
            ("r1", "", ROUTE, {"status": 200}),
            ("", "t1", ROUTE, {"status": 200}),
        )
        for args in refused:
            with self.assertRaises(RecordRefused, msg=repr(args)):
                s.write_read_outcome(*args)
        self.assertEqual(len(self.rows("SELECT * FROM records")), 1)
        with self.assertRaises(RecordRefused):
            self.preauth().write_read_outcome("r2", "t1", ROUTE, {"status": 200})

    def test_an_id_already_in_records_is_refused_for_tx3_and_tx12(self) -> None:
        """Only the `records` half of the check is reachable: TX1 also writes the intent record and nothing is pruned
        yet, so an id in `open_intents` is always in `records` too (the other half guards pruning, a later slice)."""
        s = self.start()
        s.write_read_outcome("r1", "t1", ROUTE, {"status": 200})
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.write_outcome("a1", {"status": 201})
        for audit_id in ("r1", "a1"):
            s._ledger.issued.add(audit_id)  # as if issued again (two equal random ids, Q-925 (a)): the file refuses
            with self.assertRaises(RecordRefused, msg=audit_id):
                s.write_read_outcome(audit_id, "t1", ROUTE, {"status": 200})
            with self.assertRaises(RecordRefused, msg=audit_id):
                s.write_security_refusal(audit_id, "t1", "caller_mismatch", {})
        self.assertEqual((s.ready, len(self.rows("SELECT * FROM records"))), (True, 3))
        self.assertTrue(self.restart(s).ready)


class SecurityRefusalTests(Case):
    """TX12 (3, N5, A11); its limit and floor (5.1 S) are tested in slice 2b."""

    def test_security_refusal_in_tenant_file_other_tenant_in_body_only(self) -> None:
        s = self.start()
        seq = s.write_security_refusal("x1", "t1", "tenant_in_payload", dict(INTENT_FIELDS, named_tenant_id="t2"))
        row, = self.rows("SELECT * FROM records WHERE seq = ?", (seq,))
        body = self.body(seq)
        self.assertEqual((row["phase"], row["audit_class"], row["tenant_id"]), ("outcome", "security", "t1"))
        self.assertEqual((body["error_code"], body["named_tenant_id"]), ("tenant_in_payload", "t2"))
        self.assertEqual(self.usage(), {("t1", "security"): 1, ("*", "security"): 1})
        self.assertTrue(self.restart(s).ready)

    def test_security_refusal_in_preauth_file(self) -> None:
        p = self.preauth()
        self.assertEqual(p.write_security_refusal("x1", "", "caller_mismatch", ROUTE), 1)
        self.assertEqual(p.write_security_refusal("x2", "t1", "region_policy_refused", {}), 2)
        with self.assertRaises(RecordRefused):  # identity is unverified in preauth
            p.write_security_refusal("x3", "", "caller_mismatch", {"memberRef": "m-1"})
        p.close()
        self.assertTrue(self.preauth().ready)

    def test_security_refusal_refusals(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        for args in (("x1", "t1", "not_a_security_code", {}), ("x1", "", "caller_mismatch", {}),
                     ("x1", "*", "caller_mismatch", {}), ("a1", "t1", "caller_mismatch", {}),
                     ("x1", "t1", "caller_mismatch", {"status": 200}), ("x1", "t1", "caller_mismatch", {"sub": "u"})):
            with self.assertRaises(RecordRefused, msg=repr(args)):
                s.write_security_refusal(*args)
        self.assertEqual(len(self.rows("SELECT * FROM records")), 1)

    def test_preauth_write_through_row_fails_closed_at_start(self) -> None:
        """Section 2 and 5.1: `preauth` holds classes ordinary, security and band only."""
        self.db = os.path.join(self.dir, "spool-preauth.db")
        p = self.preauth()
        p.write_security_refusal("x1", "", "caller_mismatch", {})
        p.close()
        body = self.body(1)
        body.update(audit_class="write_through", phase="outcome")
        raw = base._canon(body)
        self.raw().execute("UPDATE records SET audit_class = 'write_through', body = ?, chain = ?",
                           (raw, base._chain("k1", base.ZERO, raw)))
        self.raw().execute("UPDATE checkpoint SET head_chain = (SELECT chain FROM records WHERE seq = 1)")
        p = self.preauth()
        self.assertEqual((p.state, p.reason), ("failed_closed", "preauth_has_write_through:1"))


class ReviewInfoTests(Case):
    """#814 Info I1 (a failed ROLLBACK keeps what failed first) and I2 (no pair cached for an uncommitted key)."""

    def _rollback_fails(self, s: SpoolFile, exc: sqlite3.Error = FULL, prefix=("INSERT", "ROLLBACK")) -> None:
        s._conn = _FailingConn(s._conn, prefix, exc)

    def test_i1_corrupt_error_name_kept(self) -> None:
        s = self.start()
        self._rollback_fails(s, CORRUPT)
        with self.assertRaises(SpoolFailedClosed):
            s.write_intent("a1", "t1", INTENT_FIELDS)
        self.assertEqual(s.reason, "tx1_rollback_failed:SQLITE_CORRUPT")

    def test_i1_tamper_reason_kept(self) -> None:
        s = self.start()
        self._rollback_fails(s, prefix="ROLLBACK")

        def tamper(conn: sqlite3.Connection) -> None:
            raise _Fail("open_row_absent:a1")

        with self.assertRaises(SpoolFailedClosed):
            s._transaction("tx2", tamper)
        self.assertEqual(s.reason, "tx2_rollback_failed:open_row_absent:a1")

    def test_i1_other_errors_keep_their_type_only(self) -> None:
        """A refusal message can name ids; the marker and the page get the type name only."""
        s = self.start()
        s.write_read_outcome("secret-id", "t1", ROUTE, {"status": 200})
        self._rollback_fails(s, prefix="ROLLBACK")
        s._ledger.issued.add("secret-id")  # as if issued again, so that the file's own check refuses it (Q-925 (a))
        with self.assertRaises(SpoolFailedClosed):
            s.write_read_outcome("secret-id", "t1", ROUTE, {"status": 200})
        self.assertEqual(s.reason, "tx3_rollback_failed:RecordRefused")
        with open(self.db + ".failed", encoding="utf-8") as marker:
            self.assertNotIn("secret-id", marker.read())

    def test_i2_full_on_commit_leaves_no_pair_for_the_new_key(self) -> None:
        s = self.start()
        real = s._conn
        s._conn = _FailingConn(real, "COMMIT", FULL)
        with self.assertRaises(SpoolFull):
            s.rotate_key("k2")
        s._conn = real
        self.assertEqual((s.state, s.active_key_id()), ("serving", "k1"))
        self.assertNotIn("k2", s._ring._derived)
        with self.assertRaises(RecordRefused):  # refused before the install: the active key stays cached
            s.rotate_key("k1")
        self.assertIn("k1", s._ring._derived)
        s.rotate_key("k2")
        self.assertEqual(s.active_key_id(), "k2")
        self.assertTrue(self.restart(s).ready)

    def test_i2_refused_reuse_keeps_the_used_key(self) -> None:
        """A key refused as used before still has rows under it: its pair stays cached."""
        s = self.start()
        s.rotate_key("k2")
        s.write_intent("a1", "t1", INTENT_FIELDS)  # an open row under k2
        s.rotate_key("k3")
        with self.assertRaises(RecordRefused):
            s.rotate_key("k2")
        self.assertIn("k2", s._ring._derived)

    def test_i2_error_after_commit_keeps_the_new_key(self) -> None:
        def hook(point: str) -> None:
            if point == "tx7.after_commit":
                raise RuntimeError("after commit")

        s = self.start(environment="test", test_hook=hook)
        with self.assertRaises(RuntimeError):
            s.rotate_key("k2")
        self.assertEqual((s.state, s.active_key_id()), ("serving", "k2"))
        self.assertIn("k2", s._ring._derived)


class Review825Tests(Case):
    """#825 round 1: M1, M2, L1, L2 and L4."""

    def test_m1_tx1_refuses_an_id_tx3_or_tx12_already_wrote(self) -> None:
        s = self.start()
        s.write_security_refusal("x1", "t1", "caller_mismatch", {})
        s.write_read_outcome("r1", "t1", ROUTE, {"status": 200})
        for audit_id in ("x1", "r1"):
            s._ledger.issued.add(audit_id)  # as if issued again (two equal random ids, Q-925 (a)): the file refuses
            with self.assertRaises(RecordRefused, msg=audit_id):
                s.write_intent(audit_id, "t1", INTENT_FIELDS)
        self.assertEqual((s.ready, len(self.rows("SELECT * FROM records")), self.rows("SELECT * FROM open_intents")),
                         (True, 2, []))
        self.assertTrue(self.restart(s).ready)

    def test_m2_requester_fields_become_a_placeholder_and_the_record_is_written(self) -> None:
        placeholder = "-malformed-"
        self.assertEqual(TENANT_ID_RE.pattern, f"^{TENANT_ID_PATTERN}$")  # spool keeps its own copy of metering's
        self.assertIsNone(TENANT_ID_RE.fullmatch(placeholder))
        files = {"tenant": (self.start(), dict(INTENT_FIELDS, **ROUTE)), "preauth": (self.preauth(), ROUTE)}
        for stream, (spool, base_fields) in files.items():
            bad_named = ("x" * 5000, "t-2", "", "t\ud800", "t" * 65, {"sub": "u"}, ["u"], 7)
            bad_key = ("k" * 5000, "k" * 255, "k\ud800", {"sub": "u"}, ["u"], 7, "k", "k")
            for i, (named, key) in enumerate(zip(bad_named, bad_key)):
                fields = dict(base_fields, named_tenant_id=named, idempotency_key=key)
                seq = spool.write_security_refusal(f"x{i}", "t1", "tenant_in_payload", fields)
                body = self.body(seq, self.db if stream == "tenant" else os.path.join(self.dir, "spool-preauth.db"))
                expected = (placeholder, placeholder if key != "k" else "k")
                self.assertEqual((body["named_tenant_id"], body["idempotency_key"]), expected, f"{stream} {i}")
                self.assertNotIn("sub", json.dumps(body))
            seq = spool.write_security_refusal("ok", "t1", "tenant_in_payload",
                                               dict(base_fields, named_tenant_id="t_2", idempotency_key="idem-1"))
            body = self.body(seq, self.db if stream == "tenant" else os.path.join(self.dir, "spool-preauth.db"))
            self.assertEqual((body["named_tenant_id"], body["idempotency_key"]), ("t_2", "idem-1"))
            for reason in ("r" * 255, {"sub": "u"}, 5):  # the gateway's own text: refused over its cap, as TX2
                with self.assertRaises(RecordRefused, msg=f"{stream} {reason!r}"):
                    spool.write_security_refusal("y1", "t1", "caller_mismatch", {"reason": reason})
            spool.write_security_refusal("y1", "t1", "caller_mismatch", {"reason": "r" * 254})

    def test_l1_a_late_discard_keeps_a_key_another_rotation_used(self) -> None:
        """Forced interleaving: rotation A to k2 fails on COMMIT; before A's discard runs, B rotates to k2, an intent
        is written under k2 and C rotates to k3. A's discard must keep k2."""
        keys = FakeKeys()
        s = self.start(keys)
        real, drop = s._conn, s._drop_uncommitted_key

        def interleaved(key_id: str) -> None:
            s._conn = real
            s.rotate_key("k2")
            s.write_intent("a1", "t1", INTENT_FIELDS)
            s.rotate_key("k3")
            drop(key_id)

        s._conn = _FailingConn(real, "COMMIT", FULL)
        with mock.patch.object(s, "_drop_uncommitted_key", interleaved), self.assertRaises(SpoolFull):
            s.rotate_key("k2")
        self.assertIn("k2", s._ring._derived)
        keys.unloadable.add("k2")  # the secret store can no longer load k2: the cached pair closes the open row
        s.write_outcome("a1", {"status": 201})
        self.assertEqual((s.state, s.active_key_id()), ("serving", "k3"))

    def test_l2_nested_values_and_bad_windows_refused(self) -> None:
        s, p = self.start(), self.preauth()
        for spool in (s, p):
            for fields in ({"route": {"sub": "u"}}, {"reason": {"sub": "u"}},
                           {"idempotency_key": "k", "method": ["u"]}):
                with self.assertRaises(RecordRefused, msg=repr(fields)):
                    spool.write_security_refusal("x1", "t1", "caller_mismatch", fields)
        with self.assertRaises(RecordRefused):
            s.write_security_refusal("x1", "t1", "caller_mismatch", {"memberRef": {"sub": "u"}})
        for window in (("", TS), (TS, ""), (TS, 5), (None, TS)):
            with self.assertRaises(RecordRefused, msg=repr(window)):
                s.write_aggregate("t1", *window, {})
        self.assertEqual(self.rows("SELECT * FROM records"), [])

    def test_l4_bad_code_and_ids_are_spool_refusals(self) -> None:
        s, p = self.start(), self.preauth()
        for code in (["caller_mismatch"], {}, None):
            with self.assertRaises(RecordRefused, msg=repr(code)):
                s.write_security_refusal("x1", "t1", code, {})
        for audit_id, tenant in (("x\ud800", "t1"), ("x1", "t\ud800")):
            calls = ((s.write_security_refusal, "caller_mismatch", {}),
                     (p.write_security_refusal, "caller_mismatch", {}), (s.write_read_outcome, ROUTE, {"status": 200}),
                     (s.write_intent, INTENT_FIELDS))
            for write, *rest in calls:
                with self.assertRaises(RecordRefused, msg=f"{write.__name__} {audit_id!r} {tenant!r}"):
                    write(audit_id, tenant, *rest)
        with self.assertRaises(RecordRefused):
            s.write_outcome("x\ud800", {"status": 200})
        self.assertEqual((s.ready, p.ready, self.rows("SELECT * FROM records")), (True, True, []))


def _child_main(directory: str, point: str) -> None:
    def hook(p: str) -> None:
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)
            signal.pause()  # the signal may reach another thread first: this one must not go on

    base.roomy_volume().start()  # the parent's patch does not reach this process
    base.issue_on_use().start()
    s = SpoolFile.start(directory, stream="tenant", instance_id=INSTANCE, keys=FakeKeys(), environment="test",
                        test_hook=hook, clock=lambda: TS)
    s.rotate_key("k2")
    sys.exit(3)


class RotationCrashTests(Case):
    def test_sigkill_at_dp7(self) -> None:
        """GLB-T66, 7.1 DP7: before COMMIT the old key stays active; after COMMIT the new key is active and verifies."""
        for point, active in (("tx7.before_commit", "k1"), ("tx7.after_commit", "k2")):
            proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60,
                                  capture_output=True)
            self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])
            s = self.start()
            self.assertEqual((s.ready, s.active_key_id()), (True, active), s.reason)
            s.close()


class EldonLineByLineRound2Tests(Case):
    """#825 Eldon's line-by-line change items 6, 9, 16 and 20, and model review N3."""

    PREAUTH_DB = "spool-preauth.db"

    def preauth_count(self) -> int:
        conn = sqlite3.connect(os.path.join(self.dir, self.PREAUTH_DB))
        self.addCleanup(conn.close)
        return conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]

    def test_item6_audit_id_lookup_searches_the_index(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        plan = [row[-1] for row in s._conn.execute("EXPLAIN QUERY PLAN " + rows.AUDIT_ID_USED_SQL, ("a1", "a1"))]
        self.assertTrue(any("records_audit_phase" in detail for detail in plan), plan)
        self.assertFalse(any(re.search(r"\bSCAN( TABLE)? records\b", detail) for detail in plan), plan)

    def test_item9_preauth_refuses_role_fields(self) -> None:
        p = self.preauth()
        for fields in ({"role_ids": ["r1"]}, {"role_store_version": 3}, dict(ROUTE, role_ids=[])):
            with self.assertRaises(RecordRefused, msg=repr(fields)):
                p.write_security_refusal("x1", "", "caller_mismatch", fields)
        self.assertEqual(self.preauth_count(), 0)
        s = self.start()  # verified: the tenant file still takes them
        s.write_security_refusal("x1", "t1", "caller_mismatch", {"role_ids": ["r1"], "role_store_version": 3})
        self.assertEqual((self.body(1)["role_ids"], self.body(1)["role_store_version"]), (["r1"], 3))

    BAD_TENANTS = ("t-1", "t1\n", "t" * 65, "\u00e9", "*", " t1", "t\ud800", None, 7)

    def test_item16_aggregate_tenant_id_full_match_or_empty(self) -> None:
        s = self.start()
        for tenant in self.BAD_TENANTS:
            with self.assertRaises(RecordRefused, msg=repr(tenant)):
                s.write_aggregate(tenant, TS, TS, {})
        self.assertEqual(self.rows("SELECT * FROM records"), [])
        self.assertEqual(s.write_aggregate("t" * 64, TS, TS, {}), 1)
        self.assertEqual(s.write_aggregate("", TS, TS, {}), 2)

    def test_item20_check_ids_tenant_id_full_match_empty_only_in_preauth(self) -> None:
        s, p = self.start(), self.preauth()
        for tenant in self.BAD_TENANTS + ("",):
            for write, *rest in ((s.write_intent, INTENT_FIELDS), (s.write_read_outcome, ROUTE, {"status": 200}),
                                 (s.write_security_refusal, "caller_mismatch", {})):
                with self.assertRaises(RecordRefused, msg=f"{write.__name__} {tenant!r}"):
                    write("x1", tenant, *rest)
        for tenant in self.BAD_TENANTS:
            with self.assertRaises(RecordRefused, msg=f"preauth {tenant!r}"):
                p.write_security_refusal("x1", tenant, "caller_mismatch", {})
        self.assertEqual((self.rows("SELECT * FROM records"), self.preauth_count()), ([], 0))
        self.assertEqual(s.write_security_refusal("x1", "t" * 64, "caller_mismatch", {}), 1)
        self.assertEqual(p.write_security_refusal("x1", "", "caller_mismatch", {}), 1)
        self.assertEqual(p.write_security_refusal("x2", "t" * 64, "caller_mismatch", {}), 2)

    def test_n3_null_reason_is_written(self) -> None:
        s = self.start()
        self.assertEqual(s.write_security_refusal("x1", "t1", "caller_mismatch", {"reason": None}), 1)
        self.assertIsNone(self.body(1)["reason"])


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        _child_main(sys.argv[2], sys.argv[3])
    else:
        unittest.main()
