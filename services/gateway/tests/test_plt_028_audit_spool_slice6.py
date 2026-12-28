"""PLT-028 slice 6: the sign-in window of the `preauth` file (gateway-audit-spool.md 2.3, sections 3, 4.6 and 6.5),
GLB-T91 and GLB-T35, GLB-T09, and the five Lows of the read of #1129.

Real files on disk, a fake store. Clocks are patched; nothing sleeps.
"""
from __future__ import annotations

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
import test_plt_028_audit_spool_slice2b2 as slice2b2  # noqa: E402
import test_plt_028_audit_spool_slice2b5 as step7  # noqa: E402
import test_plt_028_audit_spool_slice5 as s5  # noqa: E402

from gateway.spool import (  # noqa: E402
    RecordRefused, SigninMark, SpoolFile, SpoolFull, SpoolNotServing, SpoolStartRefused)
from gateway.spool import admission, aggregates, confirm, signin  # noqa: E402
from gateway.spool.constants import LATE_FILE_NAME  # noqa: E402
from gateway.spool.drain import DrainRefused  # noqa: E402

SIGNIN = SigninMark("/api/v1/auth/signin")
FORM = {"route": SIGNIN.route, "method": "POST", "param_count": 0}  # unverified: no identity fields (#825 item 9)
DENIED = {"status": 401, "reason": "credentials_invalid"}
FIELDS, OK = base.INTENT_FIELDS, {"status": 201, "latency_ms": 12}


class Case(slice2b2.Case):
    def setUp(self) -> None:
        super().setUp()
        self.now = [1000.0]
        for module in (confirm, signin):
            patch = mock.patch.object(module, "_monotonic", lambda: self.now[0])
            patch.start()
            self.addCleanup(patch.stop)
        limit = mock.patch.object(admission, "BUFFER_RECORDS", 2)  # path R's buffer bound, small (5.1)
        limit.start()
        self.addCleanup(limit.stop)
        self.ids = iter(range(10**6))

    def pair(self, **kw):
        """A `tenant` file and its `preauth` file whose stores answered (so not `waiting_store`), each with a report
        confirmed 1 s after the start: a run is born with its window open (Q-1025), and these reports close it."""
        tenant = self.start(store=step7.FakeAuditStore())
        p = self.preauth(tenant_file=tenant, **{"store": step7.FakeAuditStore(), **kw})
        self.assertTrue(tenant.may_forward and p.may_forward)
        self.report(tenant, p)
        self.assertFalse(p.signin_window_open)
        return tenant, p

    def report(self, *files, after: float = 1) -> None:
        """PLT-032 reports a confirmed checkpoint of each file, `after` seconds later."""
        self.now[0] += after
        for f in files:
            f.report_confirmed(f.stream, self.now[0])

    def signin(self, p, form=FORM) -> bool:
        return p.record_signin(f"s{next(self.ids)}", "t1", form, DENIED, SIGNIN)

    def ordinary(self, p, form=slice2a.ROUTE) -> bool:
        return p.buffer_record(f"o{next(self.ids)}", "t1", form, DENIED)

    def fill(self, p) -> None:
        while self.ordinary(p):
            pass

    def counts(self, p) -> dict:
        return {k[2]: n for k, n in p.refusal_counts().items()}


class SigninWindowTests(Case):
    def preauth_db(self, sql: str) -> list:
        conn = sqlite3.connect(os.path.join(self.dir, "spool-preauth.db"))
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    def test_signin_never_429_while_store_down_or_backlog_drains(self) -> None:
        """GLB-T91 (A2, N4): sign-in by the static marker only; with the store down and `preauth` at its limit it is
        served and counted per minute; after the store returns the exception holds until the store acknowledges the
        backlog and `preauth` is back within its limit; another unverified request gets 429; with `preauth` failed
        closed, sign-in gets 429. The backlog here is written rows that only an acknowledgement (TX5) frees."""
        tenant, p = self.pair()  # both files' stores answered and reported: the window the run was born with closed
        with mock.patch.object(admission, "BUFFER_RECORDS", 1024), \
                mock.patch.dict(admission.ORDINARY_FILE_UNITS, {"preauth": 3}):
            self.fill(p)
            p.flush_batch()  # written, but its units stay until the store acknowledges them
            self.assertIs(self.ordinary(p), False)
            self.assertEqual(self.counts(p)["file_limit"], 2)
            self.assertIs(self.signin(p), False)  # a report of each file under 30 s old: the window is closed
            self.now[0] += 30  # no report confirmed for 30 s: the store is down as far as the spool can tell
            self.assertIs(self.signin(p), True)
            self.assertIs(self.ordinary(p), False)  # another unverified request: 429
            self.assertIs(self.ordinary(p, FORM), False)  # a look-alike route and verb get no exception
            self.report(tenant)  # the `tenant` file's store is back, after the window opened; the `preauth` one is not
            self.assertIs(self.signin(p), True)  # Q-1025: a missing report of either file holds it open
            self.report(p)  # both are back
            self.assertIs(self.signin(p), True)  # the backlog is not acknowledged yet: the window stays open
            self.assertEqual(self.counts(p)["preauth_unrecorded"], 3)
            (head,), = self.preauth_db("SELECT max(seq) FROM records")
            self.assertEqual(p.apply_ack("preauth", head, head, 0, []), head)
            self.assertIs(self.signin(p), True)  # within the limit again: buffered one by one, not counted
            self.assertFalse(p.signin_window_open)
            self.assertEqual((self.counts(p)["preauth_unrecorded"], p.buffered_units()), (3, {"t1": 1}))
            p.write_aggregates()  # the minute's aggregate (TX4) holds the count
            bodies = [json.loads(b) for (b,) in self.preauth_db("SELECT body FROM records WHERE phase = 'aggregate'")]
            self.assertEqual(bodies[-1]["counts"]["R"]["preauth_unrecorded"], 3)
            self.assertEqual(bodies[-1]["counts"]["R"]["signin_window_closed"], 1)
            self.fill(p)
            self.assertIs(self.signin(p), False)  # window closed: over the limit, 429 as any other
            self.now[0] += 30
            self.assertIs(self.signin(p), True)
            p.fail_closed("from_plt_032")
            self.assertIs(self.signin(p), False)  # only a failed `preauth` file refuses sign-in

    def test_a_full_buffer_holds_it_until_flushed(self) -> None:
        """The buffer bound of path R (5.1) is a limit of the window too."""
        tenant, p = self.pair()
        self.fill(p)
        self.assertIs(self.signin(p), False)  # (P): 30 s not yet passed with no report, so the window is closed
        self.now[0] += 30  # no report confirmed for 30 s: the store is down as far as the spool can tell
        self.assertIs(self.signin(p), True)
        self.assertIs(self.ordinary(p), False)  # another unverified request: 429
        self.assertIs(self.ordinary(p, FORM), False)  # a look-alike route and verb get no exception
        self.assertEqual(self.counts(p)["preauth_unrecorded"], 1)
        self.report(tenant, p)  # both stores are back, after the window opened
        self.assertIs(self.signin(p), True)  # the backlog has not drained: the window stays open
        p.flush_batch()  # drained within its R limit
        self.assertIs(self.signin(p), True)  # buffered one by one, not counted
        self.assertFalse(p.signin_window_open)
        self.assertEqual(self.counts(p)["preauth_unrecorded"], 2)
        self.assertEqual((self.counts(p)["signin_window_opened"], self.counts(p)["signin_window_closed"]), (1, 1))
        self.assertEqual(p.buffered_units(), {"t1": 1})

    def test_the_mark_is_the_only_way_in(self) -> None:
        _, p = self.pair()
        for bad in (True, "signin", SIGNIN.route, type("Mark", (SigninMark,), {})(SIGNIN.route)):
            with self.subTest(mark=bad), self.assertRaises(RecordRefused):
                p.record_signin("x1", "t1", FORM, DENIED, bad)
        with self.assertRaises(RecordRefused):  # the record names another route than the marked one
            p.record_signin("x1", "t1", slice2a.ROUTE, DENIED, SIGNIN)
        for route, params in (("/api/v1/auth/{tenant}", 0), ("/api/v1/auth/signin", 1), ("api/v1", 0),
                              ("/api/v1/auth/signin", True), ("/api/v1/a b", 0), ("/api/v1/:id", 0)):
            with self.subTest(route=route, params=params), self.assertRaises(ValueError):
                SigninMark(route, params)
        self.assertEqual(self.counts(p), {"signin_refused": 5})  # each refusal is counted (5.2 step 3)
        with self.assertRaises(RecordRefused):  # only the `preauth` file takes sign-in records
            self.spools[0].record_signin("x1", "t1", FORM, DENIED, SIGNIN)
        self.assertEqual(self.counts(self.spools[0]), {"signin_refused": 1})

    def test_closing_needs_a_report_after_it_opened_not_the_run_start(self) -> None:
        """The store answers late: `waiting_store` ends with no report ever confirmed; the window stays open."""
        tenant, p = self.pair()
        self.now[0] += 5
        waiting = mock.patch.object(type(tenant), "waiting_store", new_callable=mock.PropertyMock, return_value=True)
        mocked = waiting.start()
        self.addCleanup(waiting.stop)
        self.assertTrue(p.signin_window_open)  # opened 5 s into the run
        mocked.return_value = False
        self.now[0] += 10
        self.assertTrue(p.signin_window_open)  # only 15 s since the run began, but no report since it opened
        p.report_confirmed("preauth", self.now[0])  # the `preauth` file reports after it opened
        self.assertTrue(p.signin_window_open)  # Q-1025: the `tenant` file has no report since it opened
        tenant.report_confirmed("tenant", self.now[0] - 12)  # a report from before the window opened
        self.assertTrue(p.signin_window_open)
        tenant.report_confirmed("tenant", self.now[0] - 10)  # at the very time it opened: not after it
        self.assertTrue(p.signin_window_open)
        tenant.report_confirmed("tenant", self.now[0])
        self.assertFalse(p.signin_window_open)

    def test_an_outage_with_no_signin_opens_it_on_the_flusher_round(self) -> None:
        tenant, p = self.pair()
        self.now[0] += 30
        p._signin_tick()
        self.assertEqual(self.counts(p), {"signin_window_opened": 1})
        self.report(tenant, p)
        p._signin_tick()
        self.assertEqual(self.counts(p)["signin_window_closed"], 1)

    def test_the_flusher_thread_moves_it(self) -> None:
        _, p = self.pair()
        rounds = []

        def wait(delay: float, failing: bool) -> bool:
            rounds.append(delay)
            self.now[0] += 15
            return len(rounds) < 3

        p._flusher_wait = wait
        p._run_flusher()
        self.assertEqual(self.counts(p).get("signin_window_opened"), 1)

    def test_a_missing_key_of_the_preauth_file_opens_it(self) -> None:
        """4.6, A3: under `key_missing` sign-in is served and counted (README condition 7)."""
        tenant, p = self.pair()
        tenant.report_confirmed("tenant", self.now[0])
        self.assertIs(self.signin(p), True)  # buffered
        p.close()
        p = self.preauth(base.FakeKeys(unloadable=("k1",)), tenant_file=tenant)
        self.assertEqual(p.state, "key_missing")
        self.assertIs(self.signin(p), True)
        self.assertIs(self.ordinary(p), False)
        self.assertEqual(self.counts(p)["preauth_unrecorded"], 1)
        p._signin_tick(tell=True)
        self.assertEqual(p.pages[-1], ("signin_window_open", "preauth: preauth file key_missing"))

    def test_a_missing_key_of_the_tenant_file_opens_it(self) -> None:
        tenant = self.start(store=step7.FakeAuditStore())
        tenant.close()
        tenant = self.start(base.FakeKeys(unloadable=("k1",)), store=step7.FakeAuditStore())
        self.assertEqual((tenant.state, tenant.ready), ("key_missing", True))
        p = self.preauth(tenant_file=tenant, store=step7.FakeAuditStore())
        self.report(p)  # the `preauth` file reports: only the `tenant` file's key holds it open
        self.fill(p)
        self.assertIs(self.signin(p), True)  # under 30 s, not waiting for the store: the key alone opens it
        self.assertEqual(self.counts(p)["preauth_unrecorded"], 1)
        p._signin_tick(tell=True)
        self.assertEqual(p.pages[-1], ("signin_window_open", "preauth: tenant file key_missing"))

    def test_without_a_tenant_file_there_is_no_window(self) -> None:
        """README condition 8: without its `tenant_file` the `preauth` file sees neither that file's store nor whether
        the instance is ready, so a sign-in record is refused, counted, and no window opens (Q-1025, #1133 M1)."""
        p = self.preauth()
        self.fill(p)
        self.now[0] += 3600
        with self.assertRaises(RecordRefused):
            self.signin(p)
        p.close()
        p = self.preauth(base.FakeKeys(unloadable=("k1",)))
        with self.assertRaises(RecordRefused):
            self.signin(p)
        self.assertFalse(p.signin_window_open)
        self.assertEqual(self.counts(p), {"signin_refused": 1})

    def test_a_closing_preauth_file_refuses_the_signin(self) -> None:
        """(P): `close()` has begun (`stopping`); sign-in gets 429 as with a failed file."""
        _, p = self.pair()
        self.now[0] += 30
        with p._ledger.mutex:
            p._stopping = True
        try:
            self.assertIs(self.signin(p), False)
        finally:
            with p._ledger.mutex:
                p._stopping = False
        self.assertEqual(self.counts(p)["stopping"], 1)

    def test_a_tenant_file_not_ready_refuses_the_signin(self) -> None:
        """(P): the instance refuses everything while the `tenant` file is not `ready` (README condition 7)."""
        tenant, p = self.pair()
        tenant.fail_closed("from_plt_032")
        with self.assertRaises(SpoolNotServing):
            self.signin(p)
        self.assertEqual(self.counts(p)["instance_not_ready"], 1)
        folder = os.path.join(self.dir, "other")
        os.makedirs(folder)
        other = SpoolFile.start(folder, stream="tenant", instance_id="gw-other", keys=base.FakeKeys(),
                                clock=lambda: base.TS)
        self.spools.append(other)
        folder = os.path.join(self.dir, "third")
        os.makedirs(folder)
        with self.assertRaisesRegex(SpoolStartRefused, "another instance"):  # its flags would move this window
            SpoolFile.start(folder, stream="preauth", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            clock=lambda: base.TS, tenant_file=other)

    def test_a_served_signin_uses_its_id(self) -> None:
        """Q-925 (a): counted, the id is used, so the issued ids cannot pile up and refuse sign-in at the cap."""
        tenant, p = self.pair()
        self.fill(p)
        self.now[0] += 30
        with mock.patch.object(SpoolFile, "_check_issued", lambda s, a: s._ledger.check_issued(a)):
            audit_id = p.issue_audit_id()
            issued = p.issued_unused()  # the refused fill's last id is still issued and unused
            self.assertIs(p.record_signin(audit_id, "t1", FORM, DENIED, SIGNIN), True)
            self.assertEqual(p.issued_unused(), issued - 1)
            with self.assertRaises(RecordRefused):
                p.record_signin(audit_id, "t1", FORM, DENIED, SIGNIN)


class CountsTests(Case):
    def test_refused_preauth_counts_go_to_the_platform_stream_and_stay(self) -> None:
        """4.6: TX4 refused, or the file failed closed: the counts go as a state event and stay to be written."""
        told = []
        tenant, p = self.pair(platform_stream=lambda event, fields: told.append((event, fields)))
        self.fill(p)
        with mock.patch.object(p, "_write_aggregate", side_effect=SpoolFull("tx4: file_limit")):
            p.write_aggregates()
        self.assertEqual(told[-1][0], "preauth_counts")
        self.assertEqual(told[-1][1]["counts"], {"R": {"buffer_full": 1}})
        p.fail_closed("from_plt_032")  # the buffer is folded into the counters (4.1)
        with self.assertRaises(SpoolNotServing):
            p.write_aggregates()
        self.assertEqual(told[-1][1]["counts"], {"R": {"buffer_full": 1, "preauth_unrecorded": 2}})
        quiet = self.preauth_elsewhere()
        quiet.buffer_record("q1", "t1", slice2a.ROUTE, DENIED)
        with mock.patch.object(quiet, "_write_aggregate", side_effect=SpoolFull("tx4")):
            quiet.write_aggregates()
        self.assertIn("preauth_counts_unsent", [e for e, _ in quiet.pages])

    def test_the_flusher_sends_the_counts_of_a_failed_preauth_file(self) -> None:
        told, rounds, clock = [], [], [0.0]
        _, p = self.pair(platform_stream=lambda event, fields: told.append((event, fields)))
        self.ordinary(p)
        p.fail_closed("from_plt_032")  # its buffered record is folded into the counters (4.1)
        patch = mock.patch.object(aggregates, "_monotonic", lambda: clock[0])
        patch.start()
        self.addCleanup(patch.stop)
        p._aggregated_at = 0.0

        def wait(delay: float, failing: bool) -> bool:
            rounds.append(delay)
            clock[0] += 61
            return len(rounds) < 3

        p._flusher_wait = wait
        p._run_flusher()
        self.assertEqual([event for event, _ in told], ["preauth_counts", "preauth_counts"])  # cumulative, each round
        self.assertEqual(told[-1][1]["counts"], {"R": {"preauth_unrecorded": 1}})
        self.assertEqual((told[-1][1]["instance_id"], told[-1][1]["stream"]), (base.INSTANCE, "preauth"))

    def preauth_elsewhere(self) -> SpoolFile:
        folder = os.path.join(self.dir, "quiet")
        os.makedirs(folder)
        s = SpoolFile.start(folder, stream="preauth", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            clock=lambda: base.TS)
        self.spools.append(s)
        s.flush_batch()
        self.fill(s)
        return s


class VerifiedTests(Case):
    def test_verified_requests_complete_during_sustained_preauth_saturation(self) -> None:
        """GLB-T35 (4.6): verified requests never call `preauth` admission. With `preauth` full, its window open, and
        its buffer mutex and writer lock held by another thread, every `tenant` path completes."""
        tenant, p = self.pair()
        self.fill(p)
        self.now[0] += 30
        self.assertIs(self.signin(p), True)
        before = p.refusal_counts()
        held, release = threading.Event(), threading.Event()

        def hold() -> None:
            with p._ledger.mutex, p._writer_lock:
                held.set()
                release.wait(30)

        holder = threading.Thread(target=hold, daemon=True)
        holder.start()
        self.assertTrue(held.wait(30))
        done, errors = threading.Event(), []

        def verified() -> None:
            try:
                tenant.write_intent("w1", "t1", FIELDS)
                tenant.record_outcome("w1", OK)
                tenant.buffer_record("b1", "t1", FIELDS, {"status": 200})
                tenant.begin_read("r1", "t1")
                tenant.write_read_outcome("r1", "t1", FIELDS, {"status": 200})
                tenant.flush_batch()
            except Exception as exc:  # noqa: BLE001 - reported below
                errors.append(exc)
            done.set()

        threading.Thread(target=verified, daemon=True).start()
        finished = done.wait(30)
        release.set()
        holder.join(30)
        self.assertTrue(finished, "a tenant path waited on the preauth file")
        self.assertEqual(errors, [])
        self.assertEqual(p.refusal_counts(), before)
        self.assertEqual(tenant.refusal_counts(), {})


class ClockTests(base.SpoolTestCase):
    def test_clock_backwards_keeps_seq_order(self) -> None:
        """GLB-T09 (4.1): `seq` follows arrival, whatever the clock says; a restart verifies the chain."""
        times = iter(f"2026-12-17T00:00:{59 - i:02d}.000Z" for i in range(60))
        s = SpoolFile.start(self.dir, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            clock=lambda: next(times))
        self.spools.append(s)
        for audit_id in ("w1", "w2", "w3"):
            s.write_intent(audit_id, "t1", FIELDS)
        found = self.rows("SELECT seq, audit_id FROM records WHERE audit_id IS NOT NULL ORDER BY seq")
        self.assertEqual([r["audit_id"] for r in found], ["w1", "w2", "w3"])
        self.assertEqual(self.restart(s).state, "serving")


class RecoveryCloseTests(base.SpoolTestCase):
    def test_a_recovery_close_failure_stops_at_its_row_and_fails_closed(self) -> None:
        """GLB-T83 (4.4 step 6): the second TX6 fails; the first row stays closed, the second and third stay open."""
        s = self.start()
        for audit_id in ("a1", "a2", "a3"):
            s.write_intent(audit_id, "t1", FIELDS)
        s.close()
        calls = []

        def hook(point: str) -> None:
            if point == "tx6.before_commit":
                calls.append(point)
                if len(calls) == 2:
                    raise sqlite3.OperationalError("simulated")

        self.assert_failed_closed(self.start(environment="test", test_hook=hook), "tx6_failed:a2")
        self.assertEqual([r["audit_id"] for r in self.rows("SELECT audit_id FROM open_intents ORDER BY seq")],
                         ["a2", "a3"])
        self.assertEqual(len(calls), 2)


class EarlierLowTests(s5.Case):
    """The five Lows of the read of #1129."""

    def damage_late_id(self, value: str) -> None:
        conn = self.late_conn()
        conn.execute(f"UPDATE late SET audit_id = {value} WHERE audit_id = 'w1'")
        conn.close()

    def test_a_late_row_with_a_damaged_id_marks_every_unknown(self) -> None:
        """Low 1: the id column changed or not UTF-8 links the row to no unknown, so every unknown is marked."""
        for value in ("'zz'", "CAST(X'ff' AS TEXT)"):
            with self.subTest(value=value):
                self.setUp_fresh()
                self.failed_with_open_rows()
                self.damage_late_id(value)
                self.run_drain()
                self.assertEqual(sorted(self.unknowns()), [("w1", ("late_row_not_believed_unlinked",)),
                                                           ("w2", ("late_row_not_believed_unlinked",))])

    def setUp_fresh(self) -> None:
        for s in self.spools:
            s.close()
        self.spools.clear()
        for name in os.listdir(self.dir):
            os.unlink(os.path.join(self.dir, name))

    def test_a_late_shm_alone_is_a_late_file_present(self) -> None:
        """Low 3: each side file alone counts (#1116 L1), the `-shm` too."""
        s = self.start()
        late = os.path.join(self.dir, LATE_FILE_NAME)
        self.assertFalse(s._late_file_present())
        for side in ("-shm", "-wal", "-journal", ""):
            with self.subTest(side=side):
                Path(late + side).write_bytes(b"")
                self.assertTrue(s._late_file_present())
                os.unlink(late + side)

    def test_a_late_lock_that_is_not_a_plain_file_refuses_the_drain(self) -> None:
        """Low 4: runbook step 7, `drain_late_lock_not_regular`; nothing is handed on and the run is told."""
        self.failed_with_open_rows()
        lock = self.late_path() + ".lock"
        os.unlink(lock)
        os.symlink(os.path.join(self.dir, "elsewhere"), lock)
        with self.assertRaises(DrainRefused) as cm:
            self.run_drain()
        self.assertEqual(cm.exception.reason, "drain_late_lock_not_regular")
        self.assertEqual(self.sender.items, [])
        self.assertEqual(self.told[-1][1]["outcome"], "refused")


if __name__ == "__main__":
    unittest.main()
