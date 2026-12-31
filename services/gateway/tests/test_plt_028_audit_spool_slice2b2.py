"""PLT-028 slice 2b-2: path R, the buffer and TX9, the usage mirror, the 5.4 in-flight cap and the FIFO writer lock
(gateway-audit-spool.md revision 2.3).

The numbers are the spec's own literals. Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

from collections import deque
from pathlib import Path
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b as slice2b  # noqa: E402

from gateway.spool import (  # noqa: E402
    AdmissionRefused, RecordRefused, SpoolFailedClosed, SpoolFile, SpoolFull, SpoolNotServing,
)
from gateway.spool import admission, buffer  # noqa: E402
from gateway.spool.ledger import FifoLock  # noqa: E402

FIELDS, TS, MIB, OK = base.INTENT_FIELDS, base.TS, 1024**2, {"status": 200}
DENIED = {"status": 403, "reason": "permission_denied"}
ROUTE = slice2a.ROUTE
WAIT = 30  # a bound for a broken build only: every wait below ends on an event


class Case(slice2b.Case):
    def start(self, *a, **kw) -> SpoolFile:
        s = super().start(*a, **kw)
        if s.state == "serving":
            s.flush_batch()  # the guard's first reading, as `start_flusher` takes it
        return s

    def preauth(self, *a, **kw) -> SpoolFile:
        s = super().preauth(*a, **kw)
        if s.state == "serving":
            s.flush_batch()
        return s

    def fill(self, s: SpoolFile, *rows) -> None:
        """Set `usage` and its mirror to exactly these (tenant, class, units) rows."""
        self.seed(*rows, stream=s.stream)
        s._ledger.units.clear()
        s._ledger.units.update({(t, c): n for t, c, n in rows})

    def put(self, s: SpoolFile, audit_id: str, tenant: str = "t1") -> bool:
        return s.buffer_record(audit_id, tenant, FIELDS if s.stream == "tenant" else ROUTE, OK)

    def counted(self, s: SpoolFile, reason: str, tenant: str = "t1") -> None:
        """Over a limit: served and counted, never raised, nothing buffered (4.1, 5.2 step 3)."""
        key, waiting = (tenant, "R", reason), len(s._ledger.buffer)
        before = s.refusal_counts()
        self.assertIs(self.put(s, "over", tenant), False)
        self.assertEqual(s.refusal_counts(), {**before, key: before.get(key, 0) + 1})
        self.assertEqual(len(s._ledger.buffer), waiting)

    def ids(self, stream: str = "tenant") -> list[str]:
        conn = sqlite3.connect(self.db.replace("tenant", stream))
        self.addCleanup(conn.close)
        return [r[0] for r in conn.execute("SELECT audit_id FROM records ORDER BY seq")]

    def assert_mirror(self, s: SpoolFile) -> None:
        self.assertEqual({k: v for k, v in s._ledger.units.items() if v}, self.usage())

    def thread(self, target) -> threading.Thread:
        t = threading.Thread(target=target, daemon=True)
        t.start()
        return t

    def join(self, *threads) -> None:
        for t in threads:
            t.join(WAIT)
            self.assertFalse(t.is_alive())


class InFlightTests(Case):
    """5.4 (A8): at most 8 write-through requests in flight per tenant, W and T together."""

    def test_ninth_request_is_refused_for_that_tenant_only(self) -> None:
        s = self.start()
        for i in range(5):
            s.write_intent(f"w{i}", "t1", FIELDS)
        for i in range(3):
            s.begin_read(f"r{i}", "t1")
        self.refused(s, "W", "in_flight_cap", lambda: s.write_intent("x", "t1", FIELDS))
        self.refused(s, "T", "in_flight_cap", lambda: s.begin_read("x", "t1"))
        self.refused(s, "T", "in_flight_cap", lambda: s.write_read_outcome("x", "t1", FIELDS, OK))
        s.write_intent("other", "t2", FIELDS)
        s.begin_read("other-r", "t2")
        s.write_read_outcome("r0", "t1", FIELDS, OK)  # an outcome is never refused by the cap, and frees its place
        s.write_intent("x", "t1", FIELDS)
        self.refused(s, "T", "in_flight_cap", lambda: s.begin_read("y", "t1"))
        s.write_outcome("w0", OK)
        s.begin_read("y", "t1")
        self.refused(s, "W", "in_flight_cap", lambda: s.write_intent("z", "t1", FIELDS))

    def test_places_after_rollback_failed_outcome_and_restart(self) -> None:
        s = self.start()
        real = s._conn
        for i in range(9):  # a TX1 that did not commit has no place
            s._conn = slice2a._FailingConn(real, "COMMIT", slice2a.FULL)
            with self.assertRaises(SpoolFull):
                s.write_intent("w0", "t1", FIELDS)
        s._conn = real
        for i in range(8):
            s.write_intent(f"w{i}", "t1", FIELDS)
        s._conn = slice2a._FailingConn(real, "COMMIT", slice2a.FULL)
        with self.assertRaises(SpoolFull):
            s.write_outcome("w0", OK)  # 4.2: still open, so still in flight
        s._conn = real
        self.refused(s, "W", "in_flight_cap", lambda: s.write_intent("w8", "t1", FIELDS))
        s = self.restart(s)  # TX6 closed the eight rows
        for i in range(8):
            s.write_intent(f"n{i}", "t1", FIELDS)
        self.refused(s, "W", "in_flight_cap", lambda: s.write_intent("n8", "t1", FIELDS))

    def test_a_read_that_ends_without_a_record_frees_only_its_own_place(self) -> None:
        s = self.start()
        real = s._conn
        for i in range(9):  # 503 with no data: the request is over
            s.begin_read(f"r{i}", "t1")
            s._conn = slice2a._FailingConn(real, "COMMIT", slice2a.FULL)
            with self.assertRaises(SpoolFull):
                s.write_read_outcome(f"r{i}", "t1", FIELDS, OK)
            s._conn = real
            s.begin_read(f"b{i}", "t1")
            with self.assertRaises(RecordRefused):
                s.write_read_outcome(f"b{i}", "t1", FIELDS, {"status": None})
        self.assertEqual(s._ledger.in_flight, {})
        s.write_intent("w", "t1", FIELDS)
        s.begin_read("r", "t1")
        for audit_id, tenant in (("w", "t1"), ("r", "t2"), ("absent", "t1")):
            s.end_read(audit_id, tenant)
        self.assertEqual(set(s._ledger.in_flight), {"w", "r"})
        for call in (lambda: s.begin_read("r", "t1"), lambda: s.begin_read("w", "t1"),
                     lambda: s.write_intent("r", "t1", FIELDS), lambda: s.write_read_outcome("r", "t2", FIELDS, OK)):
            with self.assertRaises(RecordRefused):
                call()
        self.assertEqual(set(s._ledger.in_flight), {"w", "r"})
        s.end_read("r", "t1")
        s.end_read("r", "t1")
        self.assertEqual(set(s._ledger.in_flight), {"w"})

    def test_concurrent_starts_never_pass_the_cap(self) -> None:
        s = self.start()
        barrier, done = threading.Barrier(16), []

        def run(i: int) -> None:
            barrier.wait(WAIT)
            try:
                s.begin_read(f"r{i}", "t1") if i % 2 else s.write_intent(f"w{i}", "t1", FIELDS)
                done.append("in")
            except AdmissionRefused as exc:
                done.append(exc.reason)

        self.join(*[self.thread(lambda i=i: run(i)) for i in range(16)])
        self.assertEqual((done.count("in"), done.count("in_flight_cap")), (8, 8))

    def test_reads_only_on_a_serving_tenant_file(self) -> None:
        with self.assertRaises(RecordRefused):
            self.preauth().begin_read("r", "t1")
        s = self.start()
        s.close()
        with self.assertRaises(SpoolNotServing):
            s.begin_read("r", "t1")


class PathRTests(Case):
    def test_limits_at_each_boundary(self) -> None:
        """5.1 R: 47,473 ordinary units, 63,857 with write-through, 13,107 per tenant; `preauth` 7,424, no tenant share.
        Two of the units are buffered records, not yet in `usage`."""
        tenant, preauth = self.start(), self.preauth()
        cases = [
            (tenant, "file_limit", [("*", "ordinary", 47_473 - 3)]),
            (tenant, "file_limit", [("*", "ordinary", 40_000), ("*", "write_through", 23_857 - 3)]),
            (tenant, "tenant_limit", [("t1", "ordinary", 13_107 - 3), ("*", "ordinary", 13_107 - 3)]),
            (preauth, "file_limit", [("t1", "ordinary", 7_424 - 3), ("*", "ordinary", 7_424 - 3)]),
        ]
        for n, (s, reason, rows) in enumerate(cases):
            with self.subTest(stream=s.stream, reason=reason, rows=rows):
                s.flush_batch()
                # `security` and `band` units, and t1's write-through units, have their own limits
                self.fill(s, *rows, ("*", "security", 60_000), ("*", "band", 60_000), ("t1", "write_through", 13_107))
                for i in range(3):
                    self.assertIs(self.put(s, f"{n}-{i}"), True)
                self.counted(s, reason)
                if reason == "tenant_limit":  # GLB-T45: the other tenant is not blocked
                    self.assertIs(self.put(s, f"{n}-t2", "t2"), True)

    def test_buffer_holds_1024_records_of_all_tenants(self) -> None:
        for s in (self.start(), self.preauth()):
            for i in range(1_024):  # Q-913 (a): six tenants, so none passes its 204 places in `tenant`
                self.assertIs(self.put(s, f"a{i}", f"t{i % 6}"), True)
            self.assertEqual(s.buffered_units(), {"t0": 171, "t1": 171, "t2": 171, "t3": 171, "t4": 170, "t5": 170})
            self.counted(s, "buffer_full", "t9")
            self.assertEqual(s.flush_batch(), 256)
            self.assertIs(self.put(s, "again"), True)

    def test_write_paths_count_the_buffered_records(self) -> None:
        """5.1: `ord` includes the buffer, for W (63,857) and T (59,761) too."""
        s = self.start()
        for i in range(2):
            self.put(s, f"b{i}")
        self.fill(s, ("*", "ordinary", 63_857 - 3 - 2))
        s.write_intent("w1", "t1", FIELDS)
        self.fill(s, ("*", "ordinary", 63_857 - 3 - 1))
        self.refused(s, "W", "file_limit", lambda: s.write_intent("w2", "t1", FIELDS))
        self.fill(s, ("*", "ordinary", 59_761 - 1 - 2))
        s.write_read_outcome("r1", "t1", FIELDS, OK)
        self.fill(s, ("*", "ordinary", 59_761 - 1 - 1))
        self.refused(s, "T", "file_limit", lambda: s.write_read_outcome("r2", "t1", FIELDS, OK))

    def test_a_write_not_yet_committed_already_counts(self) -> None:
        """5.2 step 1: the raise comes with the check, before `COMMIT`. Enqueueing from inside the open transaction also
        shows that path R waits for neither the writer lock nor the commit."""
        seen = []

        def hook(point: str) -> None:
            if point == "tx1.before_commit":
                seen.extend(self.put(s, f"r{len(seen) + i}") for i in range(2))

        s = self.start(environment="test", test_hook=hook)
        self.fill(s, ("*", "ordinary", 40_000), ("*", "write_through", 23_857 - 3 - 1))
        real, s._conn = s._conn, slice2a._FailingConn(s._conn, "COMMIT", slice2a.FULL)
        with self.assertRaises(SpoolFull):
            s.write_intent("w1", "t1", FIELDS)
        s._conn = real
        self.assertEqual(seen, [True, False])
        self.assertEqual(s._ledger.units[("*", "write_through")], 23_857 - 4)  # undone with the ROLLBACK
        self.assertIs(self.put(s, "r8"), True)

    def test_mirror_equals_usage_after_every_transaction(self) -> None:
        s = self.start()
        real = s._conn
        steps = [
            lambda: s.write_intent("w1", "t1", FIELDS), lambda: s.write_intent("w2", "t2", FIELDS),
            lambda: s.write_outcome("w1", OK), lambda: s.write_read_outcome("r1", "t1", FIELDS, OK),
            lambda: s.write_security_refusal("s1", "t1", "caller_mismatch", {}),
            lambda: s.write_aggregate("", TS, TS, {}), lambda: s.rotate_key("k2"), lambda: s.flush_batch(),
        ]
        self.put(s, "b1")
        for i, step in enumerate(steps):
            with self.subTest(step=i):
                before = dict(s._ledger.units)
                s._conn = slice2a._FailingConn(real, "COMMIT", slice2a.FULL)
                with self.assertRaises(SpoolFull):
                    step()
                s._conn = real
                self.assertEqual(+s._ledger.units, {k: v for k, v in before.items() if v})
                step()
                self.assert_mirror(s)
        s = self.restart(s)
        self.assert_mirror(s)
        self.assertEqual(self.usage()[("*", "write_through")], 5)  # w2 was closed by TX6

    def test_guard_uses_the_last_reading_and_the_held_rows(self) -> None:
        """5.3 for R: 64 MiB free, the 512 MiB cap, 8 KiB per open row; path R itself never measures."""
        s = self.start()
        s.write_intent("held", "t1", FIELDS)
        cap, low = 512 * MIB - 8192, 64 * MIB + 8192
        for reading, reason in (((cap, low), None), ((cap + 1, low), "file_cap"), ((cap, low - 1), "volume_floor"),
                                (None, "guard_unreadable")):
            with self.subTest(reading=reading), mock.patch.object(admission, "_measure", return_value=reading) as m:
                s._guard._reading = reading
                if reason is None:
                    self.assertIs(self.put(s, "ok"), True)
                else:
                    self.counted(s, reason)
                m.assert_not_called()
        with mock.patch.object(admission, "_measure", return_value=(0, 10**12)):
            s._guard._read_at = None
            s._ledger.dequeue(1)
            s.flush_batch()  # nothing to write: refreshes the reading, so R recovers without other traffic
        self.assertIs(self.put(s, "ok2"), True)

    def test_records_that_tx9_could_not_write_are_refused_at_once(self) -> None:
        """#864 M1: each refusal after the id checks leaves exactly one count, because the record has no row."""
        s, p = self.start(), self.preauth()
        self.put(s, "used")
        s.write_intent("open", "t1", FIELDS)
        refused, security = ("t1", "R", "record_refused"), ("t1", "S", "record_refused")
        cases = [(s, "a1", FIELDS, outcome, key) for outcome, key in (
            ({"status": 403, "reason": "caller_mismatch"}, security),  # 5.2 step 5: never in a tenant's aggregate
            ({"status": 403, "error_code": "tenant_in_payload"}, security),
            ({"status": 403, "reason": "region_policy_refused"}, security),  # GLB-T99: never buffered
            ({"status": 403, "reason": "x" * 255, "error_code": "caller_mismatch"}, security),
            ({"status": 500, "reason": "unknown_after_restart"}, refused), ({"status": None}, refused),
            ({"status": 403, "reason": "x" * 255}, refused), ({"status": 403, "reason": ["x"]}, refused),
            ({"status": 403, "error_code": "x" * 63}, refused),
            ({"status": 403, "upstream_correlation": "x" * 255}, refused), (None, refused))]
        cases += [(s, "a1", {**FIELDS, **bad}, DENIED, refused) for bad in (
            {"route": ["/v1/x"]}, {"route": "\ud800"}, {"method": "\ud800"}, {"request_bytes": float("nan")},
            {"not_listed": 1})]
        cases += [(s, audit_id, FIELDS, OK, refused) for audit_id in ("used", "open")]
        cases += [(p, "a1", fields, OK, refused) for fields in (  # nothing is verified there
            {"memberRef": "m"}, {"role_ids": ["r"]}, {"named_tenant_id": "t2"})]
        for sp, audit_id, fields, outcome, key in cases:
            with self.subTest(stream=sp.stream, audit_id=audit_id, fields=fields, outcome=outcome):
                before, waiting = sp.refusal_counts(), sp.buffered_units()
                with self.assertRaises(RecordRefused):
                    sp.buffer_record(audit_id, "t1", fields, outcome)
                self.assertEqual(sp.refusal_counts(), {**before, key: before.get(key, 0) + 1})
                self.assertEqual(sp.buffered_units(), waiting)
        before = s.refusal_counts()
        for audit_id, tenant in (("a1", ""), ("a1", "no such tenant"), ("", "t1")):  # unchecked text is never a key
            with self.subTest(audit_id=audit_id, tenant=tenant), self.assertRaises(RecordRefused):
                s.buffer_record(audit_id, tenant, FIELDS, OK)
        self.assertEqual(s.refusal_counts(), before)

    def test_an_unexpected_error_is_counted_too(self) -> None:
        s = self.start()
        with mock.patch.object(s, "_clock", side_effect=OSError), self.assertRaises(OSError):
            self.put(s, "a1")
        self.assertEqual((s.refusal_counts(), s.buffered_units()), ({("t1", "R", "record_refused"): 1}, {}))

    def test_the_buffered_record_is_a_copy(self) -> None:
        """#864 L3: what the caller changes later is not in the record, and cannot make TX9 fail on its size."""
        s = self.start()
        roles, outcome = ["r1", "r2"], {"status": 200}
        fields = {**FIELDS, "role_ids": roles}
        self.assertIs(s.buffer_record("a1", "t1", fields, outcome), True)
        roles[:] = ["admin" * 100] * 10
        fields["route"], outcome["status"] = "other", 500
        self.assertEqual(s.flush_batch(), 1)
        body = self.body(1)
        self.assertEqual((body["role_ids"], body["route"], body["status"]), (["r1", "r2"], FIELDS["route"], 200))

    def test_requester_text_becomes_the_placeholder_and_the_denial_is_written(self) -> None:
        """#825 M2 for path R: a bad `idempotency_key` becomes the placeholder; so does the longest route text of a body
        over 4,096 bytes (#1178 L1), and the denial is still written."""
        keys = ["k" * 254, "k" * 255, "k" * 5_000, "\ud800", ["k"], 7]
        for s, fields in ((self.start(), FIELDS), (self.preauth(), ROUTE)):
            with self.subTest(stream=s.stream):
                for i, key in enumerate(keys):
                    self.assertIs(s.buffer_record(f"a{i}", "t1", {**fields, "idempotency_key": key}, DENIED), True)
                # Q-914 (b): served, counted and paged, never raised; #1178 L1: written with the placeholder
                self.assertIs(s.buffer_record("big", "t1", {**fields, "route": "x" * 5_000}, DENIED), True)
                self.assertEqual(s.refusal_counts(), {("t1", "R", "body_too_large"): 1})
                s.flush_batch()
                db = self.db.replace("tenant", s.stream)
                self.assertEqual([self.body(i + 1, db)["idempotency_key"] for i in range(len(keys))],
                                 keys[:1] + ["-malformed-"] * 5)
                self.assertEqual(self.body(len(keys) + 1, db)["route"], "-malformed-")

    def test_size_is_checked_for_the_widest_seq_and_key(self) -> None:
        """Section 1: a body over 4,096 bytes is never buffered; every accepted one fits whatever `seq` it gets."""
        s = self.start()

        def put(n: int) -> bool:  # #1178 L1: a route over the bound is written as the placeholder, and counted
            written = s.buffer_record(f"a{n:04}", "t1", {"route": "x" * n}, OK)
            counted = s.refusal_counts() == {("t1", "R", "body_too_large"): 1}
            s._ledger.refused.clear()
            return written and not counted

        low, high = 1, 4_096
        while high - low > 1:
            mid = (low + high) // 2
            if put(mid):  # Q-914 (b): a record too large is counted, never raised
                low = mid
            else:
                high = mid
        s.flush_batch()
        longest = max(self.rows("SELECT body, seq FROM records"), key=lambda r: len(r["body"]))
        digits = len(str(longest["seq"]))  # #1178 L1: the fitted records are written too, so `seq` may have two digits
        self.assertEqual(len(longest["body"]), 4_096 - (19 - digits) - (64 - 2))  # room for a 19-digit `seq`, a key id

    def test_an_id_in_the_buffer_or_open_is_not_taken_twice(self) -> None:
        """An intent committed under a buffered id would meet its outcome at the next start and fail the file closed."""
        s = self.start()
        self.put(s, "b1")
        s.write_intent("w1", "t1", FIELDS)
        s.begin_read("r1", "t1")
        before = dict(s._ledger.units), dict(s._ledger.in_flight)
        for audit_id, call in (("b1", lambda: self.put(s, "b1")), ("w1", lambda: self.put(s, "w1")),
                               ("b1", lambda: s.begin_read("b1", "t1")),
                               ("b1", lambda: s.write_intent("b1", "t1", FIELDS)),
                               ("b1", lambda: s.write_read_outcome("b1", "t1", FIELDS, OK)),
                               ("b1", lambda: s.write_security_refusal("b1", "t1", "caller_mismatch", {}))):
            s._ledger.issued.add(audit_id)  # as if issued again (two equal random ids, Q-925 (a)): these checks refuse
            with self.assertRaises(RecordRefused):
                call()
        self.assertEqual((dict(s._ledger.units), dict(s._ledger.in_flight)), before)
        self.assertIs(s.buffer_record("r1", "t1", FIELDS, DENIED), True)  # a denial after request start
        self.assertTrue(self.restart(s).ready)

    def test_files_that_cannot_append(self) -> None:
        """4.1, 4.6, 4.8: `key_missing` serves and counts; a failed `tenant` file refuses; `preauth` only counts."""
        for make in (self.start, self.preauth):
            s = make()
            s.flush_batch()
            s.close()
            s = make(base.FakeKeys(unloadable=("k1",)))
            self.assertEqual(s.state, "key_missing")
            self.counted(s, "key_missing")
            s.start_flusher()
            s.close()
            self.assertFalse(s._flusher.is_alive())  # it lived until then: a marker may still need its retry (6.5)
            s = make()
            s._fail_closed("test")
            if s.stream == "tenant":
                with self.assertRaises(SpoolNotServing):
                    self.put(s, "a1")
                self.assertEqual(s.refusal_counts(), {("t1", "R", "not_serving"): 1})
            else:
                self.counted(s, "not_serving")


class FlushTests(Case):
    def test_batches_of_256_in_arrival_order(self) -> None:
        s = self.start()
        clock = iter(range(10_000))
        s._clock = lambda: f"t{next(clock)}"
        for i in range(257):
            s.buffer_record(f"a{i}", f"t{i % 2}", FIELDS, DENIED if i % 2 else OK)
        self.assertEqual([s.flush_batch() for _ in range(3)], [256, 1, 0])
        self.assertEqual(self.ids(), [f"a{i}" for i in range(257)])
        body = self.body(2)
        self.assertEqual({k: body[k] for k in ("phase", "audit_class", "tenant_id", "status", "reason", "ts", "seq",
                                               "memberRef")},
                         {"phase": "outcome", "audit_class": "ordinary", "tenant_id": "t1", "status": 403,
                          "reason": "permission_denied", "ts": "t1", "seq": 2, "memberRef": "m-17"})
        self.assert_chain(257, "k1")
        self.assertEqual(self.usage(), {("t0", "ordinary"): 129, ("t1", "ordinary"): 128, ("*", "ordinary"): 257})
        self.assert_mirror(s)
        self.assertEqual((s.buffered_units(), s._ledger.buffer_ids), ({}, set()))
        self.assertTrue(self.restart(s).ready)

    def test_records_enqueued_during_a_commit_stay_for_the_next_batch(self) -> None:
        """5.4 L2: the buffer mutex is free while TX9 writes; the batch still counts until `COMMIT` returns."""
        def hook(point: str) -> None:
            if point == "tx9.before_commit" and s._ledger.buffer:
                self.put(s, f"late{len(s._ledger.buffer)}")
                waiting.append(dict(s._ledger.buffered))

        waiting: list[dict] = []
        s = self.start(environment="dev")
        s._hook = hook
        self.put(s, "a1")
        self.assertEqual(s.flush_batch(), 1)
        self.assertEqual((waiting, s.buffered_units()), ([{"t1": 2}], {"t1": 1}))
        s._hook = None
        s.flush_batch()
        self.assertEqual(self.ids(), ["a1", "late1"])
        self.assert_mirror(s)

    def test_failed_flush_keeps_the_batch_in_order(self) -> None:
        """GLB-T85, T63: a full disk, before or on `COMMIT`, or the 5.3 guard; nothing is dropped or counted."""
        s = self.start()
        self.put(s, "a1")
        real = s._conn
        for n, at in enumerate(("INSERT INTO records", "COMMIT")):
            s._conn = slice2a._FailingConn(real, at, slice2a.FULL)
            with self.assertRaises(SpoolFull):
                s.flush_batch()
            s._conn = real
            self.put(s, f"b{n}")
        s._guard._read_at = None
        with mock.patch.object(admission, "_measure", return_value=(0, 16 * MIB - 1)):  # Q-915 (b): TX9's own floor
            with self.assertRaises(SpoolFull):
                s.flush_batch()
        s._guard._read_at = None
        self.assertEqual((s.state, self.usage(), s.refusal_counts(), s.buffered_units()),
                         ("serving", {}, {}, {"t1": 3}))
        self.assertEqual(s.flush_batch(), 3)
        self.assertEqual((self.ids(), s.audit_drop_count), (["a1", "b0", "b1"], 0))

    def test_an_id_already_in_the_file_does_not_hold_back_the_others(self) -> None:
        """Q-925 (a): in the same run path R refuses the used id; after a restart (or a clash of two issued ids) TX9
        still drops it and writes the others."""
        s = self.start()
        s.write_read_outcome("dup", "t1", FIELDS, OK)
        with self.assertRaises(RecordRefused):
            self.put(s, "dup")
        s = self.restart(s)
        for audit_id in ("a1", "dup", "a2"):
            self.assertIs(self.put(s, audit_id), True)
        self.assertEqual(s.flush_batch(), 3)
        # None: the aggregate that the first run's `close()` wrote, with the count of the refused `dup`
        self.assertEqual((self.ids(), s.audit_drop_count, s.buffered_units()), (["dup", None, "a1", "a2"], 1, {}))
        self.assertEqual(s.pages[-1][0], "buffered_record_dropped")
        self.assertIn("'dup'", s.pages[-1][1])
        self.assert_mirror(s)

    def test_io_error_on_commit_keeps_or_counts_the_buffer(self) -> None:
        """4.1: `tenant` keeps the records for TX10 and pages; `preauth` folds them into its counters. Slice 2b-8: the
        `tenant` records reach the late file at `close()`, so none is dropped."""
        for s in (self.start(), self.preauth()):
            with self.subTest(stream=s.stream):
                for i, tenant in enumerate(("t1", "t1", "t2")):
                    self.put(s, f"a{i}", tenant)
                s._conn = slice2a._FailingConn(s._conn, "COMMIT", slice2a.IOERR)
                with self.assertRaises(SpoolFailedClosed):
                    s.flush_batch()
                self.assertEqual(s.state, "failed_closed")
                held = s.stream == "tenant"
                self.assertEqual(s.buffered_units(), {"t1": 2, "t2": 1} if held else {})
                self.assertEqual(s.refusal_counts(), {} if held else {("t1", "R", "preauth_unrecorded"): 2,
                                                                      ("t2", "R", "preauth_unrecorded"): 1})
                self.assertEqual(s.pages[-1][0], "buffered_records_held" if held else "preauth_unrecorded")
                s.close()
                s.close()
                self.assertEqual(s.audit_drop_count, 0)
                self.assertEqual([e for e, _ in s.pages].count("buffered_records_lost"), 0)
                self.assertEqual([e for e, _ in s.pages].count("late_rows_written"), int(held))
                self.assertEqual([r.audit_id for r in s._ledger.buffer], [])


class FlusherTests(Case):
    def test_thread_flushes_and_close_stops_it(self) -> None:
        with mock.patch.object(admission, "_measure", return_value=(0, 10**12)):
            s = base.SpoolTestCase.start(self)
            self.counted(s, "guard_unreadable")  # no reading yet
            s.start_flusher()
            self.put(s, "a1")
            written = threading.Event()
            s._hook = lambda p: written.set() if p == "tx9.after_commit" and not s._ledger.buffer else None
            self.assertTrue(written.wait(WAIT))
            with self.assertRaises(RuntimeError):
                s.start_flusher()
            self.put(s, "a2")
            s.close()
        self.assertFalse(s._flusher.is_alive())
        self.assertEqual((self.ids(), s.audit_drop_count, s.state), (["a1", None, "a2"], 0, "closed"))  # None: the aggregate of the count above, written before the last flush (Q-915)

    def test_256_waiting_records_end_the_wait(self) -> None:
        s = self.start()
        with mock.patch.object(buffer, "FLUSH_INTERVAL_SECONDS", 3_600):
            waits, done = threading.Event(), threading.Event()
            real = s._flusher_wait
            s._flusher_wait = lambda *a: (waits.set(), real(*a))[1]
            s.start_flusher()
            self.assertTrue(waits.wait(WAIT))
            s._hook = lambda p: done.set() if p == "tx9.after_commit" else None
            for i in range(255):
                self.put(s, f"a{i}", f"t{i % 2}")  # Q-913 (a): at most 204 places per tenant
            self.put(s, "a255")  # only this wakes the thread; 255 are too few (`test_what_ends_the_wait`)
            self.assertTrue(done.wait(WAIT))
        s.close()
        self.assertEqual(len(self.ids()), 256)

    def test_retry_delays(self) -> None:
        """4.1: every 200 ms; after a failure 0.1 s up to 5 s, woken early by nothing; then 200 ms again."""
        s = self.start()
        for i in range(256):
            self.put(s, f"a{i}", f"t{i % 2}")  # Q-913 (a): at most 204 places per tenant
        waits = []

        def wait(delay: float, failing: bool) -> bool:
            waits.append((round(delay, 3), failing))
            if len(waits) == 9:
                s._conn = real
            return len(waits) < 11

        real, s._conn = s._conn, slice2a._FailingConn(s._conn, "COMMIT", slice2a.FULL)
        s._flusher_wait = wait
        s._run_flusher()
        self.assertEqual(waits, [(0.2, False), (0.1, True), (0.2, True), (0.4, True), (0.8, True), (1.6, True),
                                 (3.2, True), (5.0, True), (5.0, True), (0.2, False), (0.2, False)])
        self.assertEqual([e for e, _ in s.pages].count("buffer_flush_failing"), 1)
        self.assertEqual(len(self.ids()), 256)

    def test_what_ends_the_wait(self) -> None:
        """256 waiting records, not 255, and never during the backoff."""
        s = self.start()
        for i in range(255):
            self.put(s, f"a{i}", f"t{i % 2}")  # Q-913 (a): at most 204 places per tenant
        with mock.patch.object(s._ledger.mutex, "wait_for") as wait_for:
            s._flusher_wait(0.4, True)
            s._flusher_wait(0.2, False)
        (backoff, delay), (normal, _) = wait_for.call_args_list[0].args, wait_for.call_args_list[1].args
        self.assertEqual((backoff(), normal(), delay), (False, False, 0.4))
        self.put(s, "a255")
        self.assertEqual((backoff(), normal()), (False, True))
        s._stopping = True
        self.assertEqual((backoff(), normal()), (True, True))

    def test_a_stopping_file_counts_new_records(self) -> None:
        """#864 L2: after the last flush nothing would write them, and `audit_drop_count` must stay 0 (5.2)."""
        for s in (self.start(), self.preauth()):
            with self.subTest(stream=s.stream):
                self.put(s, "a1")
                s._stop_flusher_and_drain()
                self.assertEqual(s.state, "serving")
                self.counted(s, "stopping")
                s.close()
                self.assertEqual((self.ids(s.stream), s.audit_drop_count), (["a1", None], 0))
                self.assertNotIn("buffered_records_lost", [e for e, _ in s.pages])

    def test_close_retries_for_30_seconds_then_reports_the_rest(self) -> None:
        s = self.start()
        for i in range(3):
            self.put(s, f"a{i}")
        now, slept = [0.0], []

        def sleep(seconds: float) -> None:
            slept.append(seconds)
            now[0] += seconds

        s._conn = slice2a._FailingConn(s._conn, "INSERT INTO records", slice2a.FULL)
        with mock.patch.object(buffer, "_monotonic", lambda: now[0]), mock.patch.object(buffer, "_sleep", sleep):
            s.close()
        self.assertAlmostEqual(now[0], 30.0)
        self.assertEqual((slept[0], max(slept)), (0.1, 5.0))
        # Slice 2b-8, 4.1: the records left after 30 s go to the late file, so the next start fails closed (4.4 step 2).
        self.assertEqual((s.pages[-1][0], s.audit_drop_count, s.state), ("late_rows_written", 0, "closed"))
        self.assertEqual(self.start().reason, "late_file_present")


class WriterQueueTests(Case):
    """5.4 (P): one FIFO queue, so a commit waits at most one TX9 batch (GLB-T88)."""

    def test_waiting_commits_go_first_come_first_served_between_batches(self) -> None:
        s = self.start()
        queued = threading.Semaphore(0)

        class Waiters(deque):
            def append(self, item) -> None:
                super().append(item)
                queued.release()

        s._writer_lock._waiters = Waiters()
        order, threads = [], []

        def hook(point: str) -> None:
            name, _, at = point.partition(".")
            if at != "before_commit":
                return
            order.append(name)
            if order == ["tx9"]:  # inside the first batch: three commits line up, in this order
                for call in (lambda: s.write_intent("w1", "t1", FIELDS),
                             lambda: s.write_read_outcome("r1", "t2", FIELDS, OK),
                             lambda: s.write_aggregate("", TS, TS, {})):
                    threads.append(self.thread(call))
                    self.assertTrue(queued.acquire(timeout=WAIT))

        for i in range(512):
            self.put(s, f"a{i}", f"t{i % 4}")
        s._hook = hook
        s.flush_batch()
        s.flush_batch()  # asks for the lock at once, and still goes last
        self.join(*threads)
        self.assertEqual(order, ["tx9", "tx1", "tx3", "tx4", "tx9"])
        self.assertFalse(s._writer_lock.locked())
        self.assert_mirror(s)

    def test_an_interrupted_waiter_leaves_the_queue(self) -> None:
        lock = FifoLock()
        turn = mock.Mock()
        turn.acquire.side_effect = [True, KeyboardInterrupt]
        with lock:
            with mock.patch("gateway.spool.ledger.threading.Lock", return_value=turn):
                with self.assertRaises(KeyboardInterrupt):
                    lock.__enter__()
            self.assertTrue(lock.locked())
        self.assertFalse(lock.locked())


def _child(directory: str, point: str) -> None:
    def hook(p: str) -> None:
        if p == point and armed:
            os.kill(os.getpid(), signal.SIGKILL)
            signal.pause()  # the signal may reach another thread first: this one must not go on

    armed: list[int] = []
    base.issue_on_use().start()
    with base.roomy_volume():
        s = SpoolFile.start(directory, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            environment="test", test_hook=hook, clock=lambda: TS)
        s.flush_batch()
        s.buffer_record("a1", "t1", FIELDS, OK)
        s.flush_batch()
        armed.append(1)
        for i in range(300):
            s.buffer_record(f"b{i}", f"t{i % 2}", FIELDS, OK)  # Q-913 (a): at most 204 places per tenant
        hook("enqueued")
        s.flush_batch()


class CrashTests(Case):
    def test_sigkill_around_the_flush(self) -> None:
        """GLB-T66, DP9: before `COMMIT` the whole buffer is lost; after it the batch is kept and the rest is lost."""
        kept = 1
        for point, added in (("enqueued", 0), ("tx9.before_commit", 0), ("tx9.after_commit", 256)):
            with self.subTest(point=point):
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))
                proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60,
                                      capture_output=True)
                self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])
                s = self.start()
                self.assertTrue(s.ready, s.reason)
                self.assertEqual(len(self.ids()), kept + added)
                self.assert_mirror(s)
                s.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        _child(*sys.argv[2:4])
    else:
        unittest.main()
