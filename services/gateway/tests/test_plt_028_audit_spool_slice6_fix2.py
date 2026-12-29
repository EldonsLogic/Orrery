"""PLT-028 slice 6, fix round 2: Medium 1 of the read of #1133, the sign-in window of either file
(gateway-audit-spool.md 2.3, section 4.6; Q-1025, the partner's answer of 2026-12-28; Eldon's "Yes, let them in" of the
same day was to signing in during an outage, and he was not shown the point of either file).

A missing report of either file opens the window: the `tenant` file's or the `preauth` file's own store is down, waits,
is in mismatch, or has no report confirmed for 30 s. After a restart it stays open until each file has a report
confirmed and the old backlog has drained. Attempts over the limit are counted, never refused for the store.

Real files on disk, a fake store. Clocks are patched; nothing sleeps.
"""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b5 as step7  # noqa: E402
import test_plt_028_audit_spool_slice6 as slice6  # noqa: E402

from gateway.spool import SpoolNotServing, admission  # noqa: E402

FORM, DENIED, SIGNIN = slice6.FORM, slice6.DENIED, slice6.SIGNIN
STALE = "no report confirmed for 30 s"


class Case(slice6.Case):
    def setUp(self) -> None:
        super().setUp()
        for patch in (mock.patch.object(admission, "BUFFER_RECORDS", 1024),
                      mock.patch.dict(admission.ORDINARY_FILE_UNITS, {"preauth": 3})):
            patch.start()
            self.addCleanup(patch.stop)

    def backlog(self, p) -> None:
        """`preauth` at its R limit with written rows that only the store's acknowledgement (TX5) frees."""
        self.fill(p)
        p.flush_batch()
        self.assertIs(self.ordinary(p), False)

    def ack(self, p) -> None:
        conn = sqlite3.connect(os.path.join(self.dir, "spool-preauth.db"))
        try:
            (head,), = conn.execute("SELECT max(seq) FROM records").fetchall()
        finally:
            conn.close()
        self.assertEqual(p.apply_ack("preauth", head, head, 0, []), head)

    def window_pages(self, p) -> list:
        return [page for page in p.pages if page[0].startswith("signin_window")]


class EitherFileTests(Case):
    def test_the_preauth_store_in_mismatch_while_the_tenant_file_reports(self) -> None:
        """#1133 M1, the reviewer's run: the `preauth` file's own store in mismatch while the `tenant` file reports, its
        backlog full. Before the fix: 429 for 200 s (until the instance is replaced). Now the mismatch opens the window
        at once, and it stays open while the `tenant` file goes on reporting."""
        tenant, p = self.pair()
        self.backlog(p)
        self.assertIs(self.signin(p), False)  # both report, the window is closed: over the limit, 429
        p.stop_write_through("store_mismatch")
        served = []
        for _ in range(10):  # 200 s, the `tenant` file reporting every 20 s
            self.report(tenant, after=20)
            served.append(self.signin(p))
        self.assertEqual(served, [True] * 10)
        self.assertIs(self.ordinary(p), False)  # another unverified request still gets 429
        p._signin_tick(tell=True)
        self.assertEqual(self.window_pages(p), [("signin_window_open", "preauth: preauth file store_mismatch")])
        self.assertEqual((self.counts(p)["preauth_unrecorded"], self.counts(p)["signin_window_opened"]), (10, 1))
        with self.assertRaises(SpoolNotServing):  # a file in mismatch confirms nothing again in this run (6.5)
            p.report_confirmed("preauth", self.now[0])
        self.assertTrue(p.signin_window_open)

    def test_the_preauth_store_down_while_the_tenant_file_reports(self) -> None:
        """#1133 M1, the reviewer's other run: no report of the `preauth` file for 30 s opens it; 29 s does not."""
        tenant, p = self.pair()
        self.backlog(p)
        self.report(tenant, after=29)
        self.assertIs(self.signin(p), False)  # 29 s with no `preauth` report: closed
        self.report(tenant, after=1)
        self.assertIs(self.signin(p), True)  # 30 s: open, though the `tenant` file reported just now
        p._signin_tick(tell=True)
        self.assertEqual(self.window_pages(p), [("signin_window_open", f"preauth: preauth file {STALE}")])
        for _ in range(9):  # 180 s more of the `tenant` file reporting: still served
            self.report(tenant, after=20)
            self.assertIs(self.signin(p), True)
        self.report(p)  # the `preauth` store is back; its backlog is not acknowledged yet
        self.assertIs(self.signin(p), True)
        self.ack(p)
        p._signin_tick(tell=True)
        self.assertFalse(p.signin_window_open)
        self.assertEqual(self.window_pages(p)[-1][0], "signin_window_closed")

    def test_the_preauth_store_down_at_start(self) -> None:
        """`waiting_store` of the `preauth` file (its store did not answer at start) opens it at once; it is told."""
        tenant = self.start(store=step7.FakeAuditStore())
        p = self.preauth(tenant_file=tenant, store=step7.FakeAuditStore(down=True))
        self.assertTrue(p.waiting_store)
        self.report(tenant)
        self.fill(p)
        self.assertIs(self.signin(p), True)
        self.assertIs(self.ordinary(p), False)
        p._signin_tick(tell=True)
        self.assertEqual(self.window_pages(p), [("signin_window_open", "preauth: preauth file waiting_store")])

    def test_the_tenant_files_own_causes_while_the_preauth_file_reports(self) -> None:
        """The other file: the `tenant` file's report 30 s old, then its store in mismatch, open the window while the
        `preauth` file reports; the page names the `tenant` file."""
        tenant, p = self.pair()
        self.backlog(p)
        self.report(p, after=29)
        self.assertIs(self.signin(p), False)
        self.report(p)
        self.assertIs(self.signin(p), True)  # the `tenant` file's report is 30 s old
        p._signin_tick(tell=True)
        self.assertEqual(self.window_pages(p), [("signin_window_open", f"preauth: tenant file {STALE}")])
        self.report(tenant, p)
        self.ack(p)
        self.assertFalse(p.signin_window_open)
        p._signin_tick(tell=True)
        self.backlog(p)
        tenant.stop_write_through("store_mismatch")
        self.report(p)
        self.assertIs(self.signin(p), True)  # at once, not 30 s later
        p._signin_tick(tell=True)
        self.assertEqual(self.window_pages(p)[1:], [
            ("signin_window_closed", "preauth: each file has a report confirmed and its backlog within R"),
            ("signin_window_open", "preauth: tenant file store_mismatch")])

    def test_both_down_then_one_recovers(self) -> None:
        """Both stores down; the `tenant` one comes back first, then the `preauth` one: open until both report and
        the backlog drains, whichever comes back first."""
        tenant, p = self.pair()
        self.backlog(p)
        self.now[0] += 30
        self.assertIs(self.signin(p), True)
        p._signin_tick(tell=True)
        self.assertEqual(self.window_pages(p),
                         [("signin_window_open", f"preauth: tenant file {STALE}, preauth file {STALE}")])
        self.report(tenant)
        self.assertIs(self.signin(p), True)  # the `preauth` file still has no report
        self.now[0] += 30
        self.report(p)  # now the `tenant` file is stale again: the other way round
        self.assertIs(self.signin(p), True)
        self.report(tenant)
        self.assertIs(self.signin(p), True)  # both report; the backlog is still there
        self.ack(p)
        self.assertFalse(p.signin_window_open)
        self.assertEqual((self.counts(p)["signin_window_opened"], self.counts(p)["signin_window_closed"]), (1, 1))

    def test_the_tenant_backlog_holds_it_too(self) -> None:
        """(P) The old backlog of both files: with each file reporting, the window stays open while the `tenant` file's
        path R still refuses (here its guard), and closes once it admits again."""
        tenant, p = self.pair()
        self.now[0] += 30
        self.assertTrue(p.signin_window_open)
        with mock.patch.object(tenant._guard, "cached_refusal", return_value="volume_floor"):
            self.report(tenant, p)
            self.assertTrue(p.signin_window_open)
        self.assertFalse(p.signin_window_open)

    def test_intents_missing_alone_does_not_open_it(self) -> None:
        """Of the 4.8 reasons only `store_mismatch` is a cause: `intents_missing` leaves reports confirmable."""
        tenant, p = self.pair()
        self.backlog(p)
        with p._writer_lock:
            p._hold_stop("intents_missing")
        self.report(tenant, p, after=20)
        self.assertIs(self.signin(p), False)
        p.stop_write_through("store_mismatch")
        self.assertIs(self.signin(p), True)  # and the mismatch beside it does

    def test_a_failed_preauth_file_adds_no_cause_and_refuses(self) -> None:
        """(P) The `preauth` file's own silence opens the window while it serves; once it failed, it adds no cause (a
        failed `preauth` file refuses sign-in, 4.6), so nothing opens or pages for it."""
        tenant, p = self.pair()
        self.report(tenant, after=30)
        self.assertTrue(p.signin_window_open)  # its own report is 30 s old
        self.report(tenant, p)
        self.assertFalse(p.signin_window_open)
        p._signin_tick(tell=True)
        told = len(self.window_pages(p))
        p.fail_closed("from_plt_032")
        self.report(tenant, after=40)
        self.assertFalse(p.signin_window_open)
        self.assertIs(self.signin(p), False)
        self.assertEqual(self.counts(p)["not_serving"], 1)
        p._signin_tick(tell=True)
        self.assertEqual(len(self.window_pages(p)), told)


class RestartTests(Case):
    def restarted(self):
        """A first run leaves a full `preauth` backlog; the instance restarts with both stores answering."""
        tenant, p = self.pair()
        self.backlog(p)
        p.close()
        tenant.close()
        self.spools.clear()
        self.now[0] += 5
        tenant = self.start(store=step7.FakeAuditStore())
        p = self.preauth(tenant_file=tenant, store=step7.FakeAuditStore())
        self.assertTrue(tenant.may_forward and p.may_forward)
        return tenant, p

    def test_after_a_restart_open_until_a_report_and_the_drain(self) -> None:
        """Q-1025: a run is born with the window open; it stays open until each file has a report confirmed and the
        old backlog has drained, not only 30 s after the start. A first report without the drain does not close it."""
        tenant, p = self.restarted()
        self.assertTrue(p.signin_window_open)
        self.assertIs(self.signin(p), True)  # at once after the start: served over the old backlog
        self.assertIs(self.ordinary(p), False)
        self.report(tenant, p)
        self.assertIs(self.signin(p), True)  # reported, not drained
        self.ack(p)
        self.assertFalse(p.signin_window_open)
        self.assertIs(self.signin(p), True)  # buffered one by one again
        self.assertEqual(p.buffered_units(), {"t1": 1})
        p._signin_tick(tell=True)
        self.assertEqual(self.window_pages(p), [])  # only the restart held it: no cause, no page
        self.assertNotIn("signin_window_opened", self.counts(p))

    def test_after_a_restart_the_drain_alone_does_not_close_it(self) -> None:
        tenant, p = self.restarted()
        self.ack(p)  # the old backlog is acknowledged: drained, but no report confirmed in this run yet
        self.assertTrue(p.signin_window_open)
        self.report(tenant)
        self.assertTrue(p.signin_window_open)  # the `preauth` file has not reported
        self.report(p)
        self.assertFalse(p.signin_window_open)

    def test_a_healthy_start_neither_counts_nor_pages(self) -> None:
        """Born open, quietly: before the first reports a sign-in over the limit is served, yet a start with no cause
        neither counts an opening nor pages; the first reports close it, and a later cause is told."""
        tenant = self.start(store=step7.FakeAuditStore())
        p = self.preauth(tenant_file=tenant, store=step7.FakeAuditStore())
        self.assertTrue(p.signin_window_open)
        p._signin_tick(tell=True)
        self.report(tenant, p)
        p._signin_tick(tell=True)
        self.assertFalse(p.signin_window_open)
        self.assertEqual((self.window_pages(p), self.counts(p)), ([], {}))
        self.now[0] += 30
        p._signin_tick(tell=True)
        self.assertEqual(self.window_pages(p)[0][0], "signin_window_open")


class AttemptLimitTests(Case):
    """How a person who guesses passwords is held back while the window is open. The window decides only whether the
    audit refuses the request (429); it never answers a credential and never reads the limit on attempts per account
    and per address (ADR-0047 section 6, `MfaService` with its required `SourceThrottle`, in the control plane). The
    sign-in route applies that limit on its own, and `record_signin` then records the outcome it reached. The route
    below stands in for that order; the control plane's service is not imported by these tests, so this proves the
    composition only, not the control plane's limiter."""

    def route(self, p, limiter: dict, account: str, address: str, password_ok: bool) -> int:
        key = (account, address)
        if limiter.get(key, 0) >= 5:  # ADR-0047 6: 5 failures per window, then refused, right password or not
            outcome = {"status": 401, "reason": "locked"}
        elif not password_ok:
            limiter[key] = limiter.get(key, 0) + 1
            outcome = DENIED
        else:
            outcome = {"status": 200, "latency_ms": 3}
        served = p.record_signin(f"s{next(self.ids)}", "t1", FORM, outcome, SIGNIN)
        return outcome["status"] if served else 429

    def test_a_password_guesser_is_still_limited_and_counted_inside_the_window(self) -> None:
        tenant, p = self.pair()
        self.backlog(p)
        p.stop_write_through("store_mismatch")  # the `preauth` store: the window is open
        limiter: dict = {}
        answers = [self.route(p, limiter, "owner", "198.51.100.7", password_ok=False) for _ in range(50)]
        self.assertEqual(answers, [401] * 50)  # never 429 for the store, never let in
        self.assertEqual(limiter, {("owner", "198.51.100.7"): 5})  # the route's limit stopped counting at its cap
        self.assertEqual(self.route(p, limiter, "owner", "198.51.100.7", password_ok=True), 401)  # still locked
        self.assertEqual(self.counts(p)["preauth_unrecorded"], 51)  # every attempt over the limit is counted


if __name__ == "__main__":
    unittest.main()
