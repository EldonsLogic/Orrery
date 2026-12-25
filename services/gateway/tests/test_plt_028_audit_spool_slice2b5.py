"""PLT-028 slice 2b-5: recovery step 7, `may_forward` and the exit of `intents_missing` (gateway-audit-spool.md 2.3,
sections 4.4, 4.8 and 6.5; GLB-T46, T57, T71, T94 and T97, the parts of step 7). The markers, the crashes
and TX11 are in `..._slice2b5_tx11.py`.

The numbers are the spec's own literals. Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b4 as slice2b4  # noqa: E402

from gateway.spool import AdmissionRefused, SpoolFile, StoreOpenIntent  # noqa: E402
from gateway.spool import reconcile, store as store_module  # noqa: E402
from gateway.spool.reconcile import Reconcile, missing_intents  # noqa: E402

FIELDS, TS, OK, WAIT, INSTANCE, ZERO = (
    base.INTENT_FIELDS, base.TS, {"status": 200}, slice2b4.WAIT, base.INSTANCE, bytes(32))
REASON, MARKER = "intents_missing", ".wt_stopped.intents_missing"


def held(audit_id: str, tenant: str = "t1") -> StoreOpenIntent:
    return StoreOpenIntent(audit_id, tenant, INSTANCE, "write_through")


class FakeAuditStore(slice2b4.FakeAuditStore):
    """6.7, both halves. `held` is what it holds open."""

    def __init__(self, *checkpoints, held=(), down: bool = False, list_down: bool = False) -> None:
        super().__init__(*checkpoints, down=down)
        self.held, self.list_down, self.lists, self.on_list = list(held), list_down, [], lambda: None

    def list_open_intents(self, instance_id: str, audit_class: str):
        self.lists.append((instance_id, audit_class))
        self.on_list()
        if self.down or self.list_down:
            raise slice2b4.Down("secret text of the store")
        return self.held


class Case(slice2b4.Case):
    """Step 7's own thread waits for `ticks7`; `waits7` keeps the seconds it asked for."""

    def setUp(self) -> None:
        super().setUp()
        self.waits7, self.ticks7 = [], threading.Semaphore(0)
        self.waiting7, self.ended7 = threading.Semaphore(0), threading.Semaphore(0)
        self.real_wait7, real_run = Reconcile._step7_wait, Reconcile._run_step7

        def wait(s, seconds: float) -> bool:
            self.waits7.append(seconds)
            self.waiting7.release()
            self.ticks7.acquire()
            return self.real_wait7(s, 0)

        def run(s, failed: bool) -> None:
            try:
                real_run(s, failed)
            finally:
                self.ended7.release()

        for name, new in (("_step7_wait", wait), ("_run_step7", run)):
            patch = mock.patch.object(Reconcile, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.ticks7.release, 100)

    def again(self, ends: bool) -> None:
        """One more attempt of step 7, after it waited, and whether it was the last."""
        self.get(self.waiting7)
        self.ticks7.release()
        if ends:
            self.get(self.ended7)
        else:
            self.get(self.waiting7)
            self.waiting7.release()

    def write(self, s: SpoolFile, audit_id: str, tenant: str = "t1") -> None:
        s.write_intent(audit_id, tenant, FIELDS)
        s.write_outcome(audit_id, OK)

    def assert_passed(self, s: SpoolFile) -> None:
        self.assertEqual((s.state, s.ready, s.writes_ready, s.stop_reasons(), s.waiting_store, s.may_forward),
                         ("serving", True, True, (), False, True))
        self.assertEqual(s.missing_intents(), {})
        self.assertFalse(os.path.exists(s.path + MARKER))

    def assert_undecided(self, s: SpoolFile, writes: bool = True) -> None:
        self.assertEqual((s.state, s.store_compared, s.waiting_store, s.may_forward, s.writes_ready, s.ready),
                         ("serving", True, True, False, writes, True))

    def assert_missing(self, s: SpoolFile, missing: dict[str, str]) -> None:
        """4.8: the marker, one page with the list, only write-through stops, and the rest is forwarded (4.4)."""
        self.assertEqual((s.state, s.ready, s.writes_ready, s.stop_reasons(), s.waiting_store, s.may_forward),
                         ("serving", True, False, (REASON,), False, True))
        self.assertEqual(s.missing_intents(), missing)
        ids = ", ".join(map(repr, missing))
        self.assertIn(("write_through_stopped", f"tenant: {REASON}: {len(missing)}: {ids}"), s.pages)
        self.assertEqual(json.loads(Path(s.path + MARKER).read_text()), {"reason": REASON, "time": TS})
        self.n += 1
        with self.assertRaises(AdmissionRefused) as caught:
            s.write_intent(f"w{self.n}", "t1", FIELDS)
        self.assertEqual(caught.exception.reason, "write_through_stopped")
        with self.assertRaises(AdmissionRefused):
            s.begin_read(f"w{self.n}", "t1")
        self.assertIs(self.put(s, f"after{self.n}"), True)
        self.assertEqual(s.flush_batch(), 1)
        self.refuse(s, f"tok{self.n}")


class RequiredSetTests(Case):
    def test_each_part_of_the_rule(self) -> None:
        """4.4 step 7: Q = O and the local intents up to h0, without those above h0, each closed by its own outcome."""
        a, b, other = ("a", "t1"), ("b", "t2"), ("a", "t2")
        for listed, local, above, closed, missing in (
                ([], [], [], [], {}), ([a], [], [], [], {"a": "t1"}), ([], [a], [], [], {"a": "t1"}),
                ([a], [a], [], [a], {}), ([a, b], [], [], [a], {"b": "t2"}), ([a], [], [a], [], {}),
                ([a], [], [], [other], {"a": "t1"}), ([a], [], [other], [], {"a": "t1"}),  # another tenant's record
                ([], [a], [a], [], {"a": "t1"})):
            with self.subTest(listed=listed, local=local, above=above, closed=closed):
                self.assertEqual(missing_intents(listed, local, above, closed), missing)

    def test_local_rows_at_the_h0_boundary(self) -> None:
        """Seq 1 and 2 are intents and 3 closes the first. `h0` itself is required, `h0 + 1` is not."""
        s = self.start()
        s.write_intent("a", "t1", FIELDS)
        s.write_intent("b", "t2", FIELDS)
        s.write_outcome("a", OK)
        self.put(s, "r")
        s.flush_batch()
        a, b, conn = ("a", "t1"), ("b", "t2"), self.raw()
        self.assertEqual(reconcile.read_local(conn, 1), ({a}, {b}, {a}))
        self.assertEqual(reconcile.read_local(conn, 2), ({a, b}, set(), {a}))
        conn.execute("DELETE FROM records WHERE seq = 2")  # pruned: the open row still says it is in flight
        self.assertEqual(reconcile.read_local(conn, 1), ({a}, {b}, {a}))


class StartTests(Case):
    def test_local_outcomes_account_for_what_the_store_holds_open(self) -> None:
        """GLB-T57 (R3-1), T31: the original outcome and the one step 6 rebuilt. The file serves only after step 7."""
        s = self.start()
        self.write(s, "done")
        s.write_intent("open", "t2", FIELDS)
        s.close()
        fake, seen, real = FakeAuditStore(held=[held("done"), held("open", "t2")]), [], SpoolFile._step7

        def step7(s: SpoolFile, allow: str) -> bool:
            fake.on_list = lambda: seen.append((
                s.state, s.stream_guard.locked(), s._writer_lock.locked(), s.may_forward, slice2b4._counts(self.db)))
            return real(s, allow)

        with mock.patch.object(SpoolFile, "_step7", step7):
            s = self.start(store=fake)
        self.assertEqual(seen, [("starting", True, False, False, (4, 0))])
        self.assertEqual((fake.lists, self.waits7), ([(INSTANCE, "write_through")], []))
        self.assert_passed(s)
        self.assertFalse(s.stream_guard.locked())

    def test_missing_at_start_then_each_restart(self) -> None:
        """GLB-T97: survives a restart with the store up or down, and ends when a later step 7 passes."""
        s = self.start()
        self.write(s, "done")
        s.close()
        fake = FakeAuditStore(held=[held("lost2", "t2"), held("done"), held("lost1\nx")])
        self.assert_missing(self.start(store=fake), {"lost1\nx": "t1", "lost2": "t2"})
        self.spools[-1].close()
        fake.down = True
        s = self.start(store=fake)
        self.assertEqual(s.stop_reasons(), (REASON,))
        self.assertEqual((s.writes_ready, s.may_forward, s.waiting_store), (False, False, True))
        s.close()
        fake.down, fake.held = False, [held("lost2", "t2")]
        self.assert_missing(self.start(store=fake), {"lost2": "t2"})
        self.spools[-1].close()
        fake.held = []
        s = self.start(store=fake)
        self.assert_passed(s)
        self.assertIn(("write_through_stop_ended", f"tenant: {REASON}"), s.pages)
        self.write(s, "new")

    def test_open_row_deleted_after_its_intent_was_pruned(self) -> None:
        """GLB-T46: step 4 cannot see it, because nothing of it is left in the file."""
        s = self.start()
        s.write_intent("victim", "t1", FIELDS)
        s.close()
        c, conn = self.chains(), self.raw()  # TX5 is not built: prune by hand, as it would
        conn.execute("DELETE FROM records")
        conn.execute("UPDATE checkpoint SET pruned_through = 1, pruned_chain = ?", (c[1],))
        conn.execute("DELETE FROM open_intents")
        conn.execute("DELETE FROM usage")
        at = slice2b4.at(1, c[1], 1, c[1])
        self.assert_missing(self.start(store=FakeAuditStore(at, held=[held("victim")])), {"victim": "t1"})

    def test_only_a_write_through_outcome_of_that_tenant_counts(self) -> None:
        """And only one of a write: a read (TX3) has no intent, so it closes none."""
        s = self.start()
        self.put(s, "ordinary")
        s.flush_batch()
        s.write_security_refusal("security", "t1", "caller_mismatch", {"token_id": "x"})
        self.write(s, "tenant")
        s.write_read_outcome("read", "t1", FIELDS, OK)
        s.close()
        fake = FakeAuditStore(held=[held("ordinary"), held("security"), held("tenant", "t2"), held("read")])
        self.assert_missing(self.start(store=fake), {
            "ordinary": "t1", "read": "t1", "security": "t1", "tenant": "t2"})

    def test_preauth_has_no_intents_and_is_not_asked(self) -> None:
        """The list is of the whole instance; taken for `preauth`, all of it would be missing."""
        fake = FakeAuditStore(held=[held("a")])
        p = self.preauth(store=fake)
        self.assertEqual((p.may_forward, p.waiting_store, p.stop_reasons(), fake.lists), (True, False, (), []))

    def test_an_unusable_list_is_no_answer(self) -> None:
        """Nothing is decided on it: nothing is forwarded, and a marker stays. At start and later."""
        bad = [None, {}, "x", iter([held("a")]), [None], [("a", "t1")], *(
            [held("ok"), dataclasses.replace(held("a"), **c)] for c in (
            dict(audit_id=""), dict(audit_id=7), dict(audit_id="\ud800"), dict(tenant_id=""), dict(tenant_id="a b"),
            dict(tenant_id=None), dict(instance_id="gw-test-2"), dict(audit_class="ordinary"))),
            [held("a"), held("a", "t2")]]
        Path(self.db + MARKER).touch()
        fake = FakeAuditStore()
        fake.held = bad[0]
        s = self.start(store=fake)
        for answer in bad:
            with self.subTest(answer=answer):
                fake.held = answer
                self.again(ends=False)
                self.assert_undecided(s, writes=False)
                self.assertEqual((s._store_failure, s.missing_intents()), ("MalformedList", {}))
        fake.held = (held("a"), held("a"))  # a tuple, and the same entry twice, are fine
        self.again(ends=True)
        self.assertEqual(s.missing_intents(), {"a": "t1"})

    def test_start_waits_2_seconds_and_drops_a_late_list(self) -> None:
        fake, release, waited, real = FakeAuditStore(held=[held("lost")]), threading.Event(), [], store_module._wait
        self.addCleanup(release.set)
        fake.on_list = lambda: release.wait(WAIT)

        def wait(done: threading.Event, seconds: float) -> bool:
            waited.append(seconds)
            return real(done, seconds) if len(waited) == 1 else False

        with mock.patch.object(store_module, "_wait", wait):
            s = self.start(store=fake)
        self.assertEqual(waited, [2.0, 2.0])
        self.assert_undecided(s)
        release.set()
        self.get(self.waiting7)
        self.assertEqual((self.waits7, s.missing_intents()), ([5.0], {}))

    def test_local_error_at_start_is_a_local_volume_failure(self) -> None:
        """Changed on purpose in 2b-6h (#1034 item 19): an I/O error of the read is passing and is tested in
        `test_plt_028_audit_spool_slice2b6h`; SQLITE_ERROR keeps `failed_closed`."""
        other = slice2a._sqlite_error(sqlite3.OperationalError, sqlite3.SQLITE_ERROR, "SQLITE_ERROR")
        for error, state in ((slice2a.CORRUPT, "corrupt"), (other, "failed_closed")):
            with self.subTest(state=state), mock.patch.object(reconcile, "read_local", side_effect=error):
                s = self.start(store=FakeAuditStore())
                self.assertEqual((s.state, s.ready, s.may_forward, s.stop_reasons()), (state, False, False, ()))
                s.close()

    def test_skipped_after_a_mismatch_or_without_step_5(self) -> None:
        """4.8: no step 7 after a mismatch, so it cannot end `intents_missing` either; nor for a file that failed."""
        Path(self.db + MARKER).touch()
        mismatch = FakeAuditStore(slice2b4.at(0, ZERO, 9, slice2b4.OTHER))
        s = self.start(store=mismatch)
        self.assertEqual((s.stop_reasons(), s.may_forward), ((REASON, "store_mismatch"), False))
        s.close()
        s = self.start(store=mismatch)  # now by its marker
        self.assertEqual((s.stop_reasons(), s.may_forward), ((REASON, "store_mismatch"), False))
        s.close()
        os.unlink(self.db + ".wt_stopped.store_mismatch")
        s = self.start(base.FakeKeys(unloadable=("k1",)), store=mismatch)
        self.assertEqual((s.state, s.may_forward), ("key_missing", False))
        self.assertEqual(mismatch.lists, [])
        self.assertTrue(os.path.exists(self.db + MARKER))
        s.close()
        fake = FakeAuditStore(down=True)
        s = self.start(store=fake)
        for _ in range(2):  # step 5 is open, then failed later (6.5): not even asked
            self.assertIs(s._step7("serving"), True)
            self.assertEqual((fake.lists, s._reconciled), ([], False))
            s._compared = True
            s.stop_write_through("store_mismatch")


class DeferredTests(Case):
    def test_in_flight_intents_above_h0_are_not_missing(self) -> None:
        """GLB-T94, T71: with the store back, also in a later run, when the store knows them already."""
        s = self.start()
        s.write_intent("old", "t1", FIELDS)
        s.close()
        fake = FakeAuditStore(down=True)
        s = self.start(store=fake)
        self.assertEqual((s._h0, s.may_forward), (2, False))
        s.write_intent("flying", "t1", FIELDS)  # seq 3
        self.write(s, "landed")
        seen = []
        fake.on_list = lambda: seen.append((s.stream_guard.locked(), s._writer_lock.locked(), s.write_outcome(
            "flying", OK) if len(fake.lists) == 2 else None))  # a write completes during the store call
        fake.held = [held("old"), held("flying"), held("landed"), held("lost", "t2")]
        self.answers(fake)
        self.get(self.ended7)
        self.assert_missing(s, {"lost": "t2"})
        s._want_step7()
        self.get(self.ended7)
        self.assertEqual(s.missing_intents(), {"lost": "t2"})
        fake.held.pop()
        s._want_step7()
        self.get(self.ended7)
        self.assert_passed(s)
        self.assertEqual([x[:2] for x in seen], [(True, False)] * 3)
        self.assertEqual((self.waits7, s._h0), ([], 2))

    def test_asks_every_5_seconds_until_there_is_an_answer(self) -> None:
        """Every class is served meanwhile, and nothing is forwarded."""
        fake = FakeAuditStore(list_down=True)
        s = self.start(store=fake)
        for i in range(3):
            self.assert_undecided(s)
            self.write(s, f"w{i}")
            self.again(ends=False)
        self.assertNotIn("secret", s._store_failure)
        fake.list_down = False
        with mock.patch.object(reconcile, "read_local", side_effect=slice2a.IOERR):  # ours, not the store's
            self.again(ends=False)
        self.assert_undecided(s)
        self.again(ends=True)
        self.assert_passed(s)
        self.assertEqual((self.waits7, len(fake.lists), len(fake.calls)), ([5.0] * 5, 6, 1))

    def test_a_corrupt_or_tampered_file_stops_at_once(self) -> None:
        """7.3, 7.4: it is not retried."""
        for error, state in ((slice2a.CORRUPT, "corrupt"), (reconcile._Fail("text_not_utf8"), "failed_closed")):
            with self.subTest(state=state):
                self.clear()
                fake = FakeAuditStore(list_down=True)
                s = self.start(store=fake)
                fake.list_down = False
                with mock.patch.object(reconcile, "read_local", side_effect=error):
                    self.again(ends=True)
                self.assertEqual((s.state, s.may_forward, s.stream_guard.locked()), (state, False, False))
                self.assertEqual(s.reason, "step7:" + ("SQLITE_CORRUPT" if state == "corrupt" else "text_not_utf8"))

    def test_the_file_of_another_writer_decides_nothing(self) -> None:
        """Step 7 reads by path. A file there that is not this writer's could have the outcome of a lost write. At
        start and later; no marker, which would stop that file's owner."""
        def swap() -> None:
            conn = sqlite3.connect(self.db, isolation_level=None)  # in the thread that asks the store
            conn.execute("UPDATE owner SET epoch = epoch + 1")
            conn.close()

        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                self.clear()
                fake = FakeAuditStore(list_down=not at_start)
                if at_start:
                    fake.on_list = swap
                s = self.start(store=fake)
                if not at_start:
                    fake.list_down, fake.on_list = False, swap
                    self.again(ends=True)
                self.assertEqual((s.state, s.reason, s.may_forward), ("fenced", "read_owner_differs", False))
                self.assertFalse(Path(self.db + ".failed").exists())
                s.close()

    def test_an_end_during_the_store_call_wins(self) -> None:
        """Closed, failed, or a mismatch meanwhile: the answer changes nothing, a marker included."""
        for end in (SpoolFile.close, lambda s: s._fail_closed("test"),
                    lambda s: s.stop_write_through("store_mismatch")):
            for missing in (True, False):
                self.clear()
                Path(self.db + MARKER).touch()
                fake = FakeAuditStore(list_down=True)
                s = self.start(store=fake)
                fake.list_down, fake.on_list = False, lambda: end(s)
                fake.held = [held("lost")] if missing else []
                self.again(ends=True)
                self.assertEqual((s.missing_intents(), s.may_forward, s._reconciled), ({}, False, False))
                self.assertIn(REASON, s.stop_reasons())
                self.assertEqual(Path(self.db + MARKER).read_text(), "")
                s.close()

    def test_alert_after_60_seconds_and_page_after_300_once_each(self) -> None:
        now = [1000.0]
        with mock.patch.object(store_module, "_monotonic", lambda: now[0]):
            s, done = self.start(store=FakeAuditStore(list_down=True)), self.preauth(store=FakeAuditStore())
            for waited, sent in ((59.999, 0), (60.0, 1), (299.999, 1), (300.0, 2), (9000.0, 2)):
                now[0] = 1000.0 + waited
                s._alert_undecided()
                done._alert_undecided()
                self.assertEqual([p for p in s.pages if "undecided" in p[0]],
                                 [("reconcile_undecided_alert", "tenant: Down"),
                                  ("reconcile_undecided", "tenant: Down")][:sent])
            self.assertEqual([p for p in done.pages if "undecided" in p[0]], [])

    def test_the_read_connection_leaves_the_wal_alone(self) -> None:
        """7.4: a file that failed during the read keeps its bytes, though the reader is the last to close it. It reads
        only, with every pragma read back."""
        s = self.start(store=FakeAuditStore(list_down=True))
        self.write(s, "a")
        real, seen = reconcile.read_local, []

        def read(conn: sqlite3.Connection, h0: int):
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM records")
            seen.append(conn.execute("PRAGMA cell_size_check").fetchone())
            out = real(conn, h0)
            s._fail_closed("test")
            seen.append((Path(self.db).read_bytes(), Path(self.db + "-wal").read_bytes()))
            return out

        with mock.patch.object(reconcile, "read_local", read):
            s._read_step7()
        self.assertEqual(seen[0], (1,))  # SQLite's default is 0
        self.assertEqual((Path(self.db).read_bytes(), Path(self.db + "-wal").read_bytes()), seen[1])
        self.assertTrue(seen[1][1])

    def test_the_real_wait(self) -> None:
        s = self.start()
        with mock.patch.object(s._ledger.mutex, "wait_for", return_value=False) as wait_for:
            self.assertTrue(self.real_wait7(s, 5.0))
            self.assertEqual(wait_for.call_args.args[1], 5.0)
        self.assertTrue(self.real_wait7(s, 0))
        s.stop_write_through("store_mismatch")
        self.assertFalse(self.real_wait7(s, 0))


class MayForwardTests(Case):
    def test_every_condition_is_needed(self) -> None:
        """#874 L3: each is taken away alone from a file that may forward. A missing key or mismatch never forwards."""
        s = self.start(store=FakeAuditStore())
        conn, reasons, markers = s._conn, s._ledger.stop_reasons, s._ledger.unwritten_markers
        for name, value in (("state", "key_missing"), ("state", "failed_closed"), ("state", "starting"),
                            ("_conn", None), ("_stopping", True), ("_compared", False), ("_reconciled", False)):
            with self.subTest(name=name, value=value):
                self.assertTrue(s.may_forward)
                with mock.patch.object(s, name, value):
                    self.assertFalse(s.may_forward)
        for reason, allowed in ((REASON, True), ("store_mismatch", False), ("unknown", False)):
            with self.subTest(reason=reason):
                reasons.add(reason)
                self.assertIs(s.may_forward, allowed)
                reasons.clear()
        markers[MARKER] = REASON
        self.assertFalse(s.may_forward)
        markers.clear()
        self.assertIs(s._conn, conn)
        self.assertFalse(self.preauth().may_forward)  # no store: nothing was found wrong, and nothing was asked
        s.close()
        self.assertFalse(s.may_forward)


if __name__ == "__main__":
    unittest.main()
