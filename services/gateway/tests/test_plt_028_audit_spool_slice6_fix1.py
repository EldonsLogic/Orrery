"""PLT-028 slice 6, fix round 1: the four Lows of the read of #1133 and the tests of S-C (gateway-audit-spool.md 2.3,
sections 4.5, 4.6, 4.8, 5.1, 7.2): GLB-T03, GLB-T54, GLB-T61, GLB-T62 (the spool half) and the live half of GLB-T75.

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
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b2 as slice2b2  # noqa: E402
import test_plt_028_audit_spool_slice6 as slice6  # noqa: E402

from gateway.spool import (  # noqa: E402
    AdmissionRefused, RecordRefused, SpoolError, SpoolFull, SpoolNotServing)

FORM, DENIED, SIGNIN = slice6.FORM, slice6.DENIED, slice6.SIGNIN
FIELDS, OK = base.INTENT_FIELDS, {"status": 200, "latency_ms": 3}


class SigninLowTests(slice6.Case):
    def test_the_parameter_count_must_be_given_and_within_the_mark(self) -> None:
        """#1133 L1: `max_params` is compared; a record with route parameters, or without a count, is refused."""
        _, p = self.pair()
        for count in (1, 3, -1, True, "0", None, 0.0):
            with self.subTest(count=count), self.assertRaises(RecordRefused):
                p.record_signin(f"x{count!r}", "t1", dict(FORM, param_count=count), DENIED, SIGNIN)
        no_count = {k: v for k, v in FORM.items() if k != "param_count"}
        with self.assertRaises(RecordRefused):
            p.record_signin("x-none", "t1", no_count, DENIED, SIGNIN)
        self.assertEqual(self.counts(p), {"signin_refused": 8})
        self.assertIs(self.signin(p), True)  # `param_count` 0 under a mark of 0
        self.assertEqual(p.buffered_units(), {"t1": 1})

    def test_the_guard_reasons_are_served_inside_the_window(self) -> None:
        """#1133 L2: `volume_floor`, `file_cap` and `guard_unreadable` (5.3) are in the served-over list; another
        unverified request still gets 429 under the real reason, and outside the window a sign-in does too."""
        _, p = self.pair()
        for reason in ("volume_floor", "file_cap", "guard_unreadable"):
            with self.subTest(reason=reason), mock.patch.object(p._guard, "cached_refusal", return_value=reason):
                self.assertIs(self.signin(p), False)  # the window is closed
                self.now[0] += 30
                before = self.counts(p)
                self.assertIs(self.signin(p), True)
                self.assertIs(self.ordinary(p), False)
                self.assertEqual(self.counts(p)[reason], before[reason] + 1)
                self.assertEqual(self.counts(p)["preauth_unrecorded"], before.get("preauth_unrecorded", 0) + 1)
            self.now[0] += 1
            self.spools[0].report_confirmed("tenant", self.now[0])
            self.assertFalse(p.signin_window_open)  # the guard reads well again: closed
        self.assertEqual((p.buffered_units(), self.counts(p)["signin_window_closed"]), ({}, 3))

    def test_the_tenant_file_never_sends_preauth_counts(self) -> None:
        """#1133 L2 (4.6): only the `preauth` file sends its refused counts to the platform stream."""
        told = []
        s = self.start(platform_stream=lambda event, fields: told.append(event))
        s._ledger.refused[("t1", "R", "tenant_limit")] += 1
        with mock.patch.object(s, "_write_aggregate", side_effect=SpoolFull("tx4: file_limit")):
            s.write_aggregates()
        self.assertEqual(told, [])
        self.assertEqual(s.refusal_counts(), {("t1", "R", "tenant_limit"): 1})  # still to be written

    def test_no_unchecked_text_becomes_a_counter_key(self) -> None:
        """#1133 L2: the id check comes before every other refusal of `record_signin`, so a bad tenant id with a bad
        mark (or on the wrong file) is refused and counted by nobody, not under its own text."""
        tenant, p = self.pair()
        for s, mark in ((p, "signin"), (p, None), (tenant, SIGNIN)):
            for tenant_id in ("T 1", 7, "x" * 300):
                with self.subTest(stream=s.stream, tenant_id=tenant_id, mark=mark), self.assertRaises(RecordRefused):
                    s.record_signin("x1", tenant_id, FORM, DENIED, mark)
        for audit_id in (7, "", None):
            with self.subTest(audit_id=audit_id), self.assertRaises(RecordRefused):
                p.record_signin(audit_id, "t1", FORM, DENIED, "signin")
        self.assertEqual((p.refusal_counts(), tenant.refusal_counts()), ({}, {}))

    def test_a_start_under_a_missing_key_opens_the_window_at_once(self) -> None:
        """#1133 L2: the tick at the end of `start` opens it before any sign-in or flusher round."""
        tenant, p = self.pair()
        p.close()
        p = self.preauth(base.FakeKeys(unloadable=("k1",)), tenant_file=tenant)
        self.assertEqual(p.state, "key_missing")
        self.assertEqual(self.counts(p), {"signin_window_opened": 1})  # read without moving the window
        self.assertNotIn("signin_window_open", [e for e, _ in p.pages])  # `start` does not page it

    def test_each_change_of_the_window_pages_from_the_flusher_round(self) -> None:
        """#1133 L3: `signin_window_open` with why it opened, `signin_window_closed`; once per change, never with the
        buffer mutex held."""
        held, files = [], []
        tenant, p = self.pair(pager=lambda event, detail: held.append(files[-1]._ledger.mutex._is_owned()))
        files.append(p)
        del p.pages[:], held[:]
        p._signin_tick(tell=True)
        self.assertEqual(p.pages, [])
        self.now[0] += 30
        p._signin_tick(tell=True)
        p._signin_tick(tell=True)
        self.assertEqual(p.pages, [("signin_window_open", "preauth: no report confirmed for 30 s")])
        self.now[0] += 1
        tenant.report_confirmed("tenant", self.now[0])
        p._signin_tick(tell=True)
        p._signin_tick(tell=True)
        closed = ("signin_window_closed", "preauth: a report confirmed and the backlog within R")
        self.assertEqual(p.pages[1:], [closed])
        self.assertEqual(held, [False, False])
        with mock.patch.object(type(tenant), "waiting_store", new_callable=mock.PropertyMock, return_value=True):
            p._signin_tick()  # opened, but untold: only the flusher's round tells
            self.assertEqual(len(p.pages), 2)
            p._signin_tick(tell=True)
        self.assertEqual(p.pages[-1], ("signin_window_open", "preauth: waiting_store"))
        p.close()
        p = self.preauth(base.FakeKeys(unloadable=("k1",)), tenant_file=tenant)
        p._signin_tick(tell=True)
        self.assertEqual(p.pages[-1], ("signin_window_open", "preauth: key_missing"))

    def test_the_flusher_round_pages_it(self) -> None:
        _, p = self.pair()
        rounds = []

        def wait(delay: float, failing: bool) -> bool:
            rounds.append(delay)
            self.now[0] += 31
            return len(rounds) < 2

        p._flusher_wait = wait
        p._run_flusher()
        self.assertIn("signin_window_open", [e for e, _ in p.pages])


class ShareTests(slice2b2.Case):
    def test_ordinary_share_covers_buffered_reads_and_denials(self) -> None:
        """GLB-T54 (5.1, R3-5, A7): a buffered read, a denial and an admin denial all take the tenant's ordinary share,
        buffered ones included; over it the next is served and counted (`tenant_limit`), and another tenant is not."""
        s = self.start()
        self.fill(s, ("t1", "ordinary", 13_107 - 3), ("*", "ordinary", 13_107 - 3))
        admin = dict(FIELDS, route="/api/v1/admin/members", method="DELETE")
        records = [(FIELDS, OK), (FIELDS, {"status": 401, "reason": "credentials_invalid"}),
                   (admin, {"status": 403, "reason": "role_denied"})]
        for n, (fields, outcome) in enumerate(records):
            self.assertIs(s.buffer_record(f"r{n}", "t1", fields, outcome), True)
        self.assertEqual(s.buffered_units(), {"t1": 3})
        self.assertIs(s.buffer_record("over", "t1", admin, {"status": 403, "reason": "role_denied"}), False)
        self.assertEqual(s.refusal_counts(), {("t1", "R", "tenant_limit"): 1})
        self.assertIs(s.buffer_record("t2-r", "t2", admin, {"status": 403, "reason": "role_denied"}), True)


class WriteThroughTests(slice2b2.Case):
    def test_high_water_refuses_write_without_handler_call(self) -> None:
        """GLB-T03 (5.1 W): at the write-through limit TX1 raises before anything is written, so the handler, which
        runs only after TX1 returns, is never called; one unit below, it is. The boundaries of every W and T limit
        are in `test_write_intent_and_read_outcome_at_each_boundary` (slice 2b)."""
        s = self.start()
        handler = mock.Mock(return_value=OK)

        def request(audit_id: str) -> None:
            s.write_intent(audit_id, "t1", FIELDS)
            handler()

        self.seed(("*", "write_through", 63_857 - 3))
        request("w1")
        self.assertEqual(handler.call_count, 1)
        self.seed(("*", "write_through", 63_857 - 3 + 1))
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        before = list(conn.iterdump())
        with self.assertRaises(AdmissionRefused):
            request("w2")
        self.assertEqual((handler.call_count, list(conn.iterdump())), (1, before))
        self.assertEqual(s.refusal_counts()[("t1", "W", "file_limit")], 1)


class MissingKeyTests(slice2b2.Case):
    def tables(self, name: str = "spool-tenant.db") -> list:
        conn = sqlite3.connect(os.path.join(self.dir, name))
        try:
            return [conn.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
                    for t in ("records", "open_intents", "checkpoint", "usage")]
        finally:
            conn.close()

    def test_a_missing_key_appends_nothing_and_deletes_no_row(self) -> None:
        """GLB-T61 (4.5, 4.8, A3): under a key that does not load, write-through stops, every other path is served and
        counted, nothing is appended, no row is deleted (an open row is not closed, an acknowledgement is refused),
        and nothing is re-MACed; once the key loads again the same rows are there and recovery closes the open row.
        The state flags are GLB-T97's (`test_key_missing_stops_write_through_only`, slice 2b-3)."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        self.assertIs(s.buffer_record("b1", "t1", FIELDS, OK), True)
        s.flush_batch()
        s.close()
        before = self.tables()
        s = self.start(base.FakeKeys(unloadable=("k1",)))
        self.assertEqual((s.state, s.ready, s.writes_ready), ("key_missing", True, False))
        self.assertIs(s.buffer_record("b2", "t1", FIELDS, OK), False)
        for call in (lambda: s.write_intent("w2", "t1", FIELDS), lambda: s.write_read_outcome("r", "t1", FIELDS, OK),
                     lambda: s.write_aggregate("t1", base.TS, base.TS, {}), s.flush_batch, s.write_aggregates,
                     lambda: s.apply_ack("tenant", 3, 3, 0, [])):
            with self.subTest(call=call), self.assertRaises(SpoolError):
                call()
        self.assertEqual(s.refusal_counts()[("t1", "R", "key_missing")], 1)
        self.assertEqual(self.tables(), before)
        s.close()
        self.assertEqual(self.tables(), before)
        s = self.start()
        self.assertEqual((s.state, s.ready), ("serving", True))
        records = self.tables()[0]
        self.assertEqual(records[:len(before[0])], before[0])
        self.assertEqual(self.tables()[1], [])  # the open row is closed now, as unknown


class PreauthFullTests(slice2b2.Case):
    def test_preauth_full_returns_429_and_writes_aggregate_in_band(self) -> None:
        """GLB-T62, the spool half (4.6, 5.1): with `preauth` at its ordinary limit, path R returns False (the caller
        answers 429 `rate_limited`, wiring) and counts it; the minute's aggregate is still written, in the band."""
        p = self.preauth()
        self.fill(p, ("*", "ordinary", 7_424))
        self.assertIs(p.buffer_record("o1", "", slice2a.ROUTE, DENIED), False)
        self.assertEqual(p.refusal_counts(), {("", "R", "file_limit"): 1})
        p.write_aggregates()
        conn = sqlite3.connect(os.path.join(self.dir, "spool-preauth.db"))
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT phase, audit_class, tenant_id FROM records").fetchall(),
                         [("aggregate", "band", "")])
        self.assertEqual(self.usage_of(conn), {("*", "ordinary"): 7_424, ("*", "band"): 1, ("", "band"): 1})

    @staticmethod
    def usage_of(conn: sqlite3.Connection) -> dict:
        return {(t, c): n for t, c, n in conn.execute("SELECT tenant_id, audit_class, units FROM usage") if n}


class KeyDependentsTests(slice2b2.Case):
    def test_a_file_that_cannot_count_never_answers_zero(self) -> None:
        """GLB-T75, the live half only (4.5): `key_dependents` of one file raises where it cannot count (a failed or
        closed file, a late file beside it), never 0. The retirement probe over every volume is not here."""
        s, p = self.start(), self.preauth()
        self.assertEqual(s.key_dependents("k1"), 1)
        s.fail_closed("from_plt_032")
        with self.assertRaises(SpoolNotServing):
            s.key_dependents("k1")
        p.close()
        with self.assertRaises(SpoolError):
            p.key_dependents("k1")


if __name__ == "__main__":
    unittest.main()
