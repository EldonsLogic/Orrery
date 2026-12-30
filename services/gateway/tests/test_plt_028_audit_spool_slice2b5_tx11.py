"""PLT-028 slice 2b-5: the marker of `intents_missing` at the exit of step 7, TX11 and path X, and SIGKILL around them
(gateway-audit-spool.md 2.3, sections 3, 4.4, 4.8, 5.1 X, 5.3, 6.8 and 7.1; GLB-T66 DP11 and T97).

The numbers are the spec's own literals. Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b5 as step7  # noqa: E402

from gateway.spool import (  # noqa: E402
    BodyTooLarge, PlatformOperator, RecordRefused, SpoolError, SpoolFailedClosed, SpoolFile, SpoolFull,
)
from gateway.spool import admission, stops  # noqa: E402
from gateway.spool.constants import STAFF_SUBJECT_PATTERN  # noqa: E402

FIELDS, TS, OK, WAIT, INSTANCE, MIB = base.INTENT_FIELDS, base.TS, {"status": 200}, step7.WAIT, base.INSTANCE, 1024**2
REASON, MARKER, FakeAuditStore, held = step7.REASON, step7.MARKER, step7.FakeAuditStore, step7.held
ADMIN = PlatformOperator("op-7", True, True)


class Tx11Case(step7.Case):
    def lost(self, *more, **kw) -> SpoolFile:
        """A serving file whose step 7 found `lost1` of t1 and `lost2` of t2 missing; `events` is its stream."""
        self.events = []
        self.fake = FakeAuditStore(held=[held("lost1"), held("lost2", "t2"), *more])
        kw.setdefault("platform_stream", lambda event, fields: self.events.append((event, fields)))
        return self.start(store=self.fake, **kw)

    def call(self, s: SpoolFile, *ids: str, operator=ADMIN, reference: str = "INC-1") -> list[int]:
        return s.reconcile_missing(list(ids), operator=operator, reference=reference)

    def results(self) -> list[tuple]:
        return [(f["result"], f["detail"]) for _, f in self.events]

    def nothing_written(self, s: SpoolFile, ids=("lost1",), error=RecordRefused, **kw) -> None:
        before, units = self.records(), dict(s._ledger.units)
        with self.assertRaises(error):
            s.reconcile_missing(ids, **{"operator": ADMIN, "reference": "INC-1", **kw})
        self.assertEqual((self.records(), dict(s._ledger.units)), (before, units))


class ReconcileMissingTests(Tx11Case):
    def test_the_record_then_the_exit(self) -> None:
        """GLB-T97, TX11: one record per id, of the tenant the store named; step 7 then passes by itself, and
        again after a restart, with the intent still open in the store (not forwarded yet) or closed by it."""
        s = self.lost()
        self.put(s, "r")
        s.flush_batch()
        self.assertEqual(self.call(s, "lost1"), [2])
        self.get(self.ended7)
        self.assertEqual((s.missing_intents(), s.writes_ready), ({"lost2": "t2"}, False))
        self.assertEqual(self.call(s, "lost2"), [3])
        self.get(self.ended7)
        self.assert_passed(s)
        record = self.records()[2]
        self.assertEqual({k: record[k] for k in ("phase", "audit_id", "tenant_id", "audit_class")}, {
            "phase": "reconcile", "audit_id": "lost2", "tenant_id": "t2", "audit_class": "write_through"})
        self.assertEqual(json.loads(record["body"]), {
            "instance_id": INSTANCE, "stream": "tenant", "seq": 3, "key_id": "k1", "phase": "reconcile",
            "audit_id": "lost2", "tenant_id": "t2", "audit_class": "write_through", "ts": TS,
            "reason": "missing_at_reconcile", "operator_reference": "INC-1"})
        self.assertEqual(self.usage(), {("t1", "ordinary"): 1, ("*", "ordinary"): 1, ("t1", "write_through"): 1,
                                        ("t2", "write_through"): 1, ("*", "write_through"): 2})
        self.assertEqual(dict(s._ledger.units), self.usage())
        for still_open in (True, False):
            s.close()
            self.fake.held = self.fake.held if still_open else []
            s = self.start(store=self.fake)
            self.assert_passed(s)

    def test_stays_clear_after_the_record_is_forwarded_and_pruned(self) -> None:
        """GLB-T97. TX5 is not built: prune by hand, as it would. The store closed the intent on delivery (6.7)."""
        s = self.lost()
        self.call(s, "lost1", "lost2")
        self.get(self.ended7)
        s.close()
        c, conn = self.chains(), self.raw()
        conn.execute("DELETE FROM records")
        conn.execute("UPDATE checkpoint SET pruned_through = 2, pruned_chain = ?", (c[2],))
        conn.execute("DELETE FROM usage")
        self.assert_passed(self.start(store=FakeAuditStore(step7.slice2b4.at(2, c[2], 2, c[2]))))

    def test_who_may_call(self) -> None:
        """A10: a verified operator with the permission and a step-up; the platform hears of each call."""
        s = self.lost()
        refused = ((None, "no verified platform operator"), ("op-7", "no verified platform operator"),
                   (PlatformOperator("", True, True), "no verified platform operator"),
                   (PlatformOperator(7, True, True), "no verified platform operator"),
                   (PlatformOperator("op 7", True, True), "no verified platform operator"),  # not a staff subject
                   *((dataclasses.replace(ADMIN, spool_admin=v),
                      "the operator does not have the spool-admin permission")
                     for v in (False, None, 1, "true")),
                   *((dataclasses.replace(ADMIN, step_up=v), "the operator has no step-up sign-in")
                     for v in (False, None, 1, "true")))
        for operator, why in refused:
            with self.subTest(operator=operator):
                self.events.clear()
                self.nothing_written(s, operator=operator)
                self.assertEqual(self.events, [("reconcile_missing", {
                    # README condition 16: only a staff subject of the contract is passed on ("" and 7 are not)
                    "operator": operator.operator_id if isinstance(getattr(operator, "operator_id", None), str)
                    and re.fullmatch(STAFF_SUBJECT_PATTERN, operator.operator_id) else "-malformed-",
                    "audit_ids": ("lost1",), "reference": "INC-1",
                    "result": "refused", "detail": why, "instance_id": INSTANCE, "stream": "tenant", "ts": TS})])
        self.events.clear()
        self.call(s, "lost1")
        self.assertEqual(self.results(), [("accepted", ""), ("done", "1 written")])
        self.assertEqual({f["operator"] for _, f in self.events}, {"op-7"})

    def test_nothing_is_written_that_the_platform_was_not_told(self) -> None:
        def broken(event: str, fields) -> None:
            raise OSError("secret text of the sink")

        for sink in (None, broken):
            with self.subTest(sink=sink):
                s = self.lost(platform_stream=sink)
                self.nothing_written(s, error=SpoolError)
                self.nothing_written(s, operator=None)
                events = [p for p in s.pages if p[0] == "platform_event_lost"]
                self.assertEqual(len(events), 2)
                self.assertNotIn("secret", str(events))
                s.close()

    def test_what_may_be_reconciled(self) -> None:
        """TX11: only ids on the list of the last step 7 run, each once, whole call or nothing."""
        s = self.lost()

        def refused(ids=("lost1",), **kw) -> None:
            """6.8: the platform hears of each call once, as refused, before it could be accepted."""
            self.events.clear()
            self.nothing_written(s, ids, **kw)
            self.assertEqual([r for r, _ in self.results()], ["refused"])

        for ids in ((), "lost1", {"lost1"}, None, (7,), ([],), ("lost1", "lost1"), ("lost1", "other"), ("after",)):
            with self.subTest(ids=ids):
                refused(ids)
        for reference in ("", None, 7, "\ud800"):
            with self.subTest(reference=reference):
                refused(reference=reference)
        refused(reference="x" * 4_096, error=BodyTooLarge)  # 1: refused, not cut
        with self.assertRaises(RecordRefused):  # a later step 7 took it off the list after the call was accepted
            s._transaction("tx11", lambda conn: s._tx11(conn, ["gone"], "x"))
        s.close()
        s = self.lost()
        self.fake.down = True
        s.close()
        s = self.start(store=self.fake, platform_stream=lambda *a: None)
        self.nothing_written(s)  # the marker holds, but this run has no list
        p = self.preauth(store=FakeAuditStore(held=[held("lost1")]), platform_stream=lambda *a: None)
        with self.assertRaises(RecordRefused):
            self.call(p, "lost1")

    def test_an_id_with_a_reconcile_record_is_used(self) -> None:
        """Else step 4 would fail the file at the next start (`open_row_has_outcome`), or it would count twice. The ids
        are known again after a restart; an id this file already knows cannot be reconciled."""
        s = self.lost()
        self.fake.on_list = lambda: None
        self.call(s, "lost1", "lost2")
        self.get(self.ended7)
        for _ in range(2):
            for write in (lambda: s.write_intent("lost1", "t1", FIELDS),
                          lambda: s.write_read_outcome("lost1", "t1", FIELDS, OK),
                          lambda: s.write_security_refusal("lost1", "t1", "caller_mismatch", {"token_id": "a"}),
                          lambda: s._transaction("tx11", lambda conn: s._tx11(conn, ["lost1"], "again"))):
                s._missing = {"lost1": "t1"}
                with self.assertRaises(RecordRefused):
                    write()
            self.put(s, "lost1")
            s.flush_batch()
            self.assertEqual([r["audit_id"] for r in self.records()], ["lost1", "lost2"])
            s.close()
            s = self.start(store=self.fake)
            self.assert_passed(s)
        s.write_intent("open", "t1", FIELDS)
        s._missing = {"open": "t1"}
        with self.assertRaises(RecordRefused):
            s._transaction("tx11", lambda conn: s._tx11(conn, ["open"], "x"))
        s.write_outcome("open", OK)

    def test_a_record_committed_while_step_7_runs_is_seen_by_one_more_run(self) -> None:
        s = self.lost()
        real, calls, threads = s._read_step7, [], []

        def read():
            out = real()
            if not calls:  # this run has read the file; the record comes before its result
                calls.append(self.call(s, "lost2"))
                threads.extend(t for t in threading.enumerate() if t.name == "spool-store-tenant")
            return out

        s._read_step7 = read
        self.call(s, "lost1")
        self.get(self.ended7)
        self.assert_passed(s)
        self.assertEqual((calls, len(self.fake.lists)), ([[2]], 3))
        self.assertEqual(len(threads), 1)  # one thread did both

    def test_a_store_that_fails_after_the_record_is_asked_again(self) -> None:
        s = self.lost()
        self.fake.list_down = True
        self.call(s, "lost1", "lost2")
        self.get(self.waiting7)
        self.assertEqual((s.writes_ready, s.may_forward, self.waits7), (False, True, [5.0]))
        self.waiting7.release()
        self.fake.list_down = False
        self.again(ends=True)
        self.assert_passed(s)


class PathXTests(Tx11Case):
    def test_limit_and_floor(self) -> None:
        """5.1 X: `ord + wt + 1 <= 63,857`, buffered records included, no tenant limit; 5.3: 16 MiB."""
        s = self.lost()
        self.put(s, "waits")  # one more `ord` unit
        for fill in ([("*", "ordinary", 63_856)], [("*", "write_through", 63_856)],
                     [("*", "ordinary", 40_000), ("*", "write_through", 23_856)]):
            self.fill(s, *fill)
            self.refused(s, "X", "file_limit", lambda: self.call(s, "lost1"))
        self.fill(s, ("*", "ordinary", 40_000), ("*", "write_through", 23_855))
        self.refused(s, "X", "file_limit", lambda: self.call(s, "lost1", "lost2"), "t2")  # neither
        self.assertEqual(self.records(), [])
        self.fill(s, ("*", "ordinary", 40_000), ("*", "write_through", 23_855), ("t1", "write_through", 23_855),
                  ("*", "security", 9_000), ("*", "band", 9_000))
        self.call(s, "lost1")
        self.get(self.ended7)
        self.fill(s)
        s._guard._read_at = None
        with mock.patch.object(admission, "_measure", return_value=(0, 16 * MIB - 1)):
            with self.assertRaises(SpoolFull) as caught:
                self.call(s, "lost2")
        self.assertTrue(caught.exception.counted)
        self.assertEqual(s.refusal_counts(), {("t1", "X", "file_limit"): 3, ("t2", "X", "file_limit"): 1,
                                              ("t2", "X", "volume_floor"): 1})
        s._guard._read_at = None
        with mock.patch.object(admission, "_measure", return_value=(0, 16 * MIB)):
            self.call(s, "lost2")
        self.get(self.ended7)
        self.assertEqual(s.missing_intents(), {})

    def test_rollback_and_a_failed_commit(self) -> None:
        """7.2 and F7: a full disk, also after the first record of the call, writes none of them and the file serves on;
        an I/O error on COMMIT fails the file closed."""
        s = self.lost()
        conn = s._conn
        s._conn = slice2a._FailingConn(conn, "COMMIT", slice2a.FULL)
        self.nothing_written(s, error=SpoolFull)
        s._conn = conn
        real = s._append
        with mock.patch.object(s, "_append", lambda c, p, a, *r: real(c, p, a, *r) if a == "lost1" else _full()):
            self.nothing_written(s, ("lost1", "lost2"), error=SpoolFull)
        self.assertEqual(self.results()[-1], ("failed", "SpoolFull"))
        self.assertEqual((s.missing_intents(), s._ledger.reconciled, s.stop_reasons(), len(self.fake.lists)),
                         ({"lost1": "t1", "lost2": "t2"}, set(), (REASON,), 1))
        s._conn = slice2a._FailingConn(conn, "COMMIT", slice2a.IOERR)
        with self.assertRaises(SpoolFailedClosed):
            self.call(s, "lost2")
        self.assertEqual((s.state, s.reason, s.may_forward), ("failed_closed", "tx11_commit_io_error", False))
        self.assertEqual(self.results()[-1], ("failed", "SpoolFailedClosed"))


def _full() -> None:
    raise slice2a.FULL


class MarkerTests(step7.Case):
    """4.8 (N8)."""

    def failing(self, name: str, unless=lambda path: False):
        real = getattr(os, name)

        def call(path, *args, **kw):
            if "wt_stopped" in str(path) and not unless(path):
                raise OSError("read-only")
            return real(path, *args, **kw)

        return mock.patch.object(stops.os, name, call)

    def test_unwritable_marker_keeps_the_file_not_ready(self) -> None:
        with self.failing("open"):
            s = self.start(store=FakeAuditStore(held=[held("lost")]))
        self.assertEqual((s.ready, s.writes_ready, s.may_forward, s.stop_reasons()), (False, False, False, (REASON,)))
        s._marker_tried_at -= 5
        s._retry_markers()
        self.assert_missing(s, {"lost": "t1"})

    def test_nothing_may_be_forwarded_before_the_stop_is_set(self) -> None:
        seen, fake = [], FakeAuditStore(held=[held("lost")], list_down=True)
        s = self.start(store=fake, environment="test",
                       test_hook=lambda p: seen.append((p, s.may_forward)) if "step7" in p else None)
        fake.list_down = False
        self.again(ends=True)
        self.assertEqual(seen, [("step7.before_marker", False), ("step7.after_marker", False)])
        self.assert_missing(s, {"lost": "t1"})

    def test_undeletable_marker_keeps_writes_stopped_and_is_retried_every_5_seconds(self) -> None:
        Path(self.db + MARKER).touch()
        now = [1000.0]
        with mock.patch.object(stops, "_monotonic", lambda: now[0]):
            with self.failing("unlink"):
                s = self.start(store=FakeAuditStore())
                for now[0] in (1004.999, 1005.0):
                    s._retry_markers()
                    self.assertEqual((s.ready, s.writes_ready, s.stop_reasons()), (True, False, (REASON,)))
                self.assertEqual([p[0] for p in s.pages if "undeleted" in p[0]], ["stop_marker_undeleted"])
                self.assertEqual(s._marker_tried_at, 1005.0)
            with mock.patch.object(stops.os, "fsync", side_effect=OSError("io")):  # deleted, perhaps not durably
                now[0] = 1010.0
                s._retry_markers()
                self.assertFalse(s.writes_ready)
            now[0] = 1014.999
            s._retry_markers()
            self.assertFalse(s.writes_ready)
            now[0] = 1015.0
            s._retry_markers()
        self.assert_passed(s)

    def test_a_retried_delete_never_removes_the_marker_of_a_new_stop(self) -> None:
        Path(self.db + MARKER).touch()
        fake = FakeAuditStore()
        with self.failing("unlink"):
            s = self.start(store=fake)
        fake.held = [held("lost")]
        s._want_step7()
        self.get(self.ended7)
        s._marker_tried_at -= 5
        s._retry_markers()
        self.assertEqual(s.stop_reasons(), (REASON,))
        self.assertTrue(os.path.exists(self.db + MARKER))

    def test_a_marker_not_yet_written_is_not_written_after_the_stop_ended(self) -> None:
        fake = FakeAuditStore(held=[held("lost")])
        with self.failing("open"):
            s = self.start(store=fake)
        fake.held = []
        s._want_step7()
        self.get(self.ended7)
        s._marker_tried_at -= 5
        s._retry_markers()
        self.assert_passed(s)


def _child(directory: str, point: str) -> None:
    def hook(p: str) -> None:
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)
            signal.pause()  # the signal may reach another thread first: this one must not go on

    base.issue_on_use().start()
    with base.roomy_volume():
        SpoolFile.start(directory, stream="tenant", instance_id=INSTANCE, keys=base.FakeKeys(), environment="test",
                        test_hook=hook, clock=lambda: TS,
                        store=FakeAuditStore(held=[] if "delete" in point else [held("lost"), held("lost2", "t2")]),
                        platform_stream=lambda event, fields: None).reconcile_missing(
                            ["lost", "lost2"], operator=ADMIN, reference="INC-1")


class CrashTests(step7.Case):
    def test_sigkill_around_the_marker(self) -> None:
        """GLB-T66, around the marker of step 7 (kills at the marker points, not a numbered point of 7.1).
        Each start decides again. Without its marker, write-through is served until step 7 runs (9, N8)."""
        for point, before, after in (("step7.before_marker", False, False), ("step7.after_marker", False, True),
                                     (f"{REASON}.before_delete", True, True), (f"{REASON}.after_delete", True, False)):
            with self.subTest(point=point):
                self.clear()
                s = self.start()
                s.write_intent("open", "t1", FIELDS)
                s.close()
                if before:
                    Path(self.db + MARKER).touch()
                proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60,
                                      capture_output=True)
                self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])
                self.assertEqual(os.path.exists(self.db + MARKER), after)
                s = self.start(store=FakeAuditStore(down=True))
                self.assertEqual((s.state, s.writes_ready, s.may_forward), ("serving", not after, False))
                s.close()
                self.assertEqual(sorted(self.chains()), [0, 1, 2])  # the intent, and its outcome once
                lost = "marker" in point
                s = self.start(store=FakeAuditStore(held=[held("open"), *[held("lost")] * lost]))
                self.assertEqual((s.missing_intents(), s.writes_ready, s.may_forward),
                                 ({"lost": "t1"} if lost else {}, not lost, True))
                s.close()

    def test_sigkill_around_tx11(self) -> None:
        """GLB-T66, DP11: before COMMIT both ids stay missing; after it both records are kept and the next step 7 counts them."""
        for point, kept in (("tx11.before_commit", 0), ("tx11.after_commit", 2)):
            with self.subTest(point=point):
                self.clear()
                proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60,
                                      capture_output=True)
                self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])
                self.assertEqual(len(self.records()), kept)
                s = self.start(store=FakeAuditStore(held=[held("lost"), held("lost2", "t2")]))
                self.assertEqual((s.missing_intents(), s.writes_ready),
                                 ({} if kept else {"lost": "t1", "lost2": "t2"}, bool(kept)))
                self.assertEqual(len(self.records()), kept)
                s.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        _child(*sys.argv[2:4])
    else:
        unittest.main()
