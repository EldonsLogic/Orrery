"""PLT-028 slice 2a: Eldon's #789 Lows 17 and 22, and TX7 key rotation (4.5; GLB-T59, T84; DP7).

Spec: docs/specs/gateway-audit-spool.md revision 2.3. No 5.1 admission yet (K is slice 2b), as for TX1 in slice 1.
Helpers, fake keys and the independent section 1 formulas come from `test_plt_028_audit_spool`.
"""
from __future__ import annotations

import json
import os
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
    RecordRefused, SpoolError, SpoolFailedClosed, SpoolFile, SpoolFull, SpoolNotServing, rotate_keys,
)
from gateway.spool.crypto import KeyUnavailable  # noqa: E402

FakeKeys, INTENT_FIELDS, INSTANCE, TS = base.FakeKeys, base.INTENT_FIELDS, base.INSTANCE, base.TS
FULL = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_FULL, "SQLITE_FULL")
IOERR = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_IOERR_WRITE, "SQLITE_IOERR_WRITE")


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
        """4.4 step 4: any failure other than SQLITE_CORRUPT/NOTADB is a local-volume failure; start() returns."""
        self.start().close()
        io = _sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_IOERR_READ, "SQLITE_IOERR_READ")
        with mock.patch("gateway.spool.spool.verify_file", side_effect=io):
            s = self.start()
        self.assert_failed_closed(s, "step4:SQLITE_IOERR_READ")

    def test_item17_usage_rewrite_failure_fails_closed_not_raised(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()
        self.raw().execute("UPDATE usage SET units = 99")

        def boom(conn, usage):
            raise FULL

        with mock.patch.object(SpoolFile, "_rewrite_usage", staticmethod(boom)):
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

    def test_item22_full_before_commit_rolls_back_and_keeps_serving(self) -> None:
        """7.2: a full disk refuses this write (503) and the file keeps serving; 7.4 lists no FULL trigger."""
        s = self.start()
        (pages,) = s._conn.execute("PRAGMA page_count").fetchone()
        s._conn.execute(f"PRAGMA max_page_count = {pages}").fetchall()
        with self.assertRaises(SpoolFull):
            for i in range(500):  # until the page cap bites
                s.write_intent(f"a{i}", "t1", INTENT_FIELDS)
        kept = len(self.rows("SELECT * FROM records"))
        self.assertEqual((s.state, s._conn.in_transaction, kept), ("serving", False, i))
        s._conn.execute("PRAGMA max_page_count = 1073741823").fetchall()
        s.write_intent(f"a{i}", "t1", INTENT_FIELDS)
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


def _child_main(directory: str, point: str) -> None:
    def hook(p: str) -> None:
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)

    s = SpoolFile.start(directory, stream="tenant", instance_id=INSTANCE, keys=FakeKeys(), environment="test",
                        test_hook=hook, clock=lambda: TS)
    s.rotate_key("k2")
    sys.exit(3)


class RotationCrashTests(Case):
    def test_sigkill_at_dp7(self) -> None:
        """7.1 DP7: before COMMIT the old key stays active; after COMMIT the new key is active and verifies."""
        for point, active in (("tx7.before_commit", "k1"), ("tx7.after_commit", "k2")):
            proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60,
                                  capture_output=True)
            self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])
            s = self.start()
            self.assertEqual((s.ready, s.active_key_id()), (True, active), s.reason)
            s.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        _child_main(sys.argv[2], sys.argv[3])
    else:
        unittest.main()
