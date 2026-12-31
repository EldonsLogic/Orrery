"""PLT-028 slice 2b-3: path S before the writer lock, the 60 s aggregates, `writes_ready` and the stop markers, the
`preauth` floor and the guard signal (gateway-audit-spool.md revision 2.3).

The numbers are the spec's own literals. Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

from collections import deque
import hashlib
import hmac
import json
import os
from pathlib import Path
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
import test_plt_028_audit_spool_slice2b2 as slice2b2  # noqa: E402

from gateway.spool import (  # noqa: E402
    AdmissionRefused, RecordRefused, SpoolFile, SpoolFull, SpoolNotServing, SpoolStartRefused, StartInterrupted,
    rotate_keys,
)
from gateway.spool import admission, aggregates, constants, security, stops  # noqa: E402

FIELDS, ROUTE, TS, MIB, OK, WAIT = base.INTENT_FIELDS, slice2a.ROUTE, base.TS, 1024**2, {"status": 200}, slice2b2.WAIT
SECOND, CODE = 10**9, "caller_mismatch"


class Case(slice2b2.Case):
    def setUp(self) -> None:
        super().setUp()
        self.now = 10**15
        clock = mock.patch.object(security, "_now_ns", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.n = 0

    def refuse(self, s: SpoolFile, source: str = "tok", tenant: str = "t1", **fields) -> int:
        """One TX12 from `source`: a token in `tenant`, a peer address in `preauth`."""
        self.n += 1
        if s.stream == "tenant":
            return s.write_security_refusal(f"s{self.n}", tenant, CODE, {"token_id": source, **fields})
        return s.write_security_refusal(f"s{self.n}", tenant, CODE, fields, peer=source)

    def over(self, s: SpoolFile, reason: str, source: str = "tok", tenant: str = "t1") -> None:
        key = (tenant, "S", reason)
        before = s.refusal_counts()
        with self.assertRaises(AdmissionRefused) as caught:
            self.refuse(s, source, tenant)
        self.assertEqual((caught.exception.reason, caught.exception.counted), (reason, True))
        self.assertEqual(s.refusal_counts(), {**before, key: before.get(key, 0) + 1})

    def aggregates(self, stream: str = "tenant") -> list[dict]:
        conn = sqlite3.connect(self.db.replace("tenant", stream))
        self.addCleanup(conn.close)
        return [json.loads(r[0]) for r in
                conn.execute("SELECT body FROM records WHERE phase = 'aggregate' ORDER BY seq")]

    def deny(self, s: SpoolFile, tenant: str = "t1") -> None:
        """One ordinary record that is only counted (`guard_unreadable`); the next transaction measures again."""
        s._guard._reading = None
        self.assertIs(self.put(s, "x", tenant), False)
        s._guard._read_at = None

    def watch_queue(self, s: SpoolFile) -> threading.Semaphore:
        queued = threading.Semaphore(0)

        class Waiters(deque):
            def append(self, item) -> None:
                super().append(item)
                queued.release()

        s._writer_lock._waiters = Waiters()
        return queued


class BucketTests(Case):
    def test_source_bucket(self) -> None:
        """3: 4 per 60 s, burst 4, for each `(tenant_id, token_id)` or peer."""
        for s, other in ((self.start(), "tok2"), (self.preauth(), "192.0.2.2")):
            with self.subTest(stream=s.stream):
                source = "tok" if s.stream == "tenant" else "192.0.2.1"
                for _ in range(4):
                    self.refuse(s, source)
                self.over(s, "source_rate", source)
                self.refuse(s, other)
                if s.stream == "tenant":
                    self.refuse(s, source, "t2")  # the same token id in another tenant is another source
                self.now += 15 * SECOND - 1
                self.over(s, "source_rate", source)
                self.now += 1
                self.refuse(s, source)
                self.over(s, "source_rate", source)
                self.now += 3_600 * SECOND  # never more than the burst
                for _ in range(4):
                    self.refuse(s, source)
                self.over(s, "source_rate", source)

    def test_file_bucket(self) -> None:
        """3: 8 per second, burst 8, whatever the number of sources; a request over it keeps its source's token."""
        for s in (self.start(), self.preauth()):
            with self.subTest(stream=s.stream):
                self.now += 3_600 * SECOND
                for i in range(8):
                    self.refuse(s, f"198.51.100.{i}")
                for _ in range(5):
                    self.over(s, "file_rate", "203.0.113.1")
                self.now += SECOND // 8 - 1
                self.over(s, "file_rate", "203.0.113.1")
                self.now += 1
                self.refuse(s, "203.0.113.1")
                self.over(s, "file_rate", "203.0.113.1")
                self.now += SECOND
                for _ in range(3):
                    self.refuse(s, "203.0.113.1")
                self.over(s, "source_rate", "203.0.113.1")

    def test_source_table_drops_the_least_recently_used_of_4096(self) -> None:
        buckets = security.SecurityBuckets()
        step = iter(range(0, 10**15, SECOND // 8))  # keeps the file bucket open
        with mock.patch.object(security, "SECURITY_SOURCE_INTERVAL_NS", 10**15):
            for source in ("a", "b") * 4:
                self.assertIsNone(buckets.refusal(source, next(step)))
            for i in range(4_094):
                self.assertIsNone(buckets.refusal(f"x{i}", next(step)))
            self.assertEqual(buckets.refusal("a", next(step)), "source_rate")  # 4,096 entries: both still known
            self.assertIsNone(buckets.refusal("new", next(step)))  # drops b, not a, which was just used
            self.assertEqual(buckets.refusal("a", next(step)), "source_rate")
            self.assertIsNone(buckets.refusal("b", next(step)))
            self.assertEqual(len(buckets._sources), 4_096)

    def test_peer_groups(self) -> None:
        """3: IPv6 by /64. A mapped IPv4 address is that address; an unreadable one is never a reason to refuse."""
        group = security.peer_group
        self.assertEqual(group("2001:db8:1:2::1"), group("2001:db8:1:2:ffff::9"))
        self.assertNotEqual(group("2001:db8:1:2::1"), group("2001:db8:1:3::1"))
        self.assertEqual(group("::ffff:192.0.2.1"), group("192.0.2.1"))
        self.assertNotEqual(group("::ffff:192.0.2.1"), group("::ffff:192.0.2.2"))
        self.assertEqual({group(p) for p in (None, "", "x", 7, b"\x01\x02\x03\x04", "1.2.3.4:80")}, {"unknown"})
        self.refuse(self.preauth(), None)

    def test_over_a_bucket_or_the_reserve_never_queues(self) -> None:
        """5.2 step 1, GLB-T100: called while this very thread holds the writer lock, so queueing would block."""
        s = self.start()
        for _ in range(4):
            self.refuse(s)
        seen = []

        def hook(point: str) -> None:
            if point == "tx1.before_commit":
                seen.append(point)
                self.over(s, "source_rate")
                s._ledger.units[("*", "security")] = 1_024
                self.over(s, "file_limit", "other")

        s._hook = hook
        s.write_intent("w1", "t1", FIELDS)
        self.assertEqual(seen, ["tx1.before_commit"])

    def test_waiting_refusals_count_against_the_reserve(self) -> None:
        """Three units left and the lock held: three queue, the fourth is refused before any of them commits."""
        for s, limit in ((self.start(), 1_024), (self.preauth(), 512)):
            with self.subTest(stream=s.stream):
                self.now += 60 * SECOND
                self.fill(s, ("*", "security", limit - 3))
                queued, threads = self.watch_queue(s), []

                def hook(point: str) -> None:
                    if point == "tx4.before_commit":
                        for i in range(3):
                            threads.append(self.thread(lambda i=i: self.refuse(s, f"192.0.2.{i}")))
                            self.assertTrue(queued.acquire(timeout=WAIT))
                        self.over(s, "file_limit", "192.0.2.9")

                s._hook = hook
                s.write_aggregate("", TS, TS, {})
                s._hook = None  # `close()` runs TX4 too
                self.join(*threads)
                self.assertEqual(s._ledger.units[("*", "security")], limit)

    def test_a_failed_write_gives_back_the_unit_but_not_the_token(self) -> None:
        s = self.start()
        real = s._conn
        for at, error in (("INSERT INTO records", slice2a.FULL), ("COMMIT", slice2a.FULL)):
            s._conn = slice2a._FailingConn(real, at, error)
            with self.assertRaises(SpoolFull) as caught:
                self.refuse(s)
            self.assertFalse(caught.exception.counted)
            s._conn = real
            self.assertEqual((s._ledger.units, s.refusal_counts()), ({}, {}))
        s.write_read_outcome("used", "t1", FIELDS, OK)
        with self.assertRaises(RecordRefused):
            s.write_security_refusal("used", "t1", CODE, {"token_id": "tok"})
        self.assert_mirror(s)
        self.refuse(s)
        self.refuse(s)  # Q-925 (a): the id above was refused before the buckets, so it took no token
        self.over(s, "source_rate")
        self.assert_mirror(s)
        with mock.patch.object(s, "_call_hook", side_effect=lambda p: 1 / 0 if p == "tx12.after_commit" else None):
            with self.assertRaises(ZeroDivisionError):
                self.refuse(s, "tok3")
        self.assert_mirror(s)  # an error after COMMIT: the row is there, so its unit stays

    def test_only_a_keyed_digest_of_the_source_is_kept(self) -> None:
        s = self.preauth()
        s.rotate_key("k2")
        for _ in range(5):
            s.record_security_refusal(f"x{_}", "t1", CODE, {}, lambda code: None, peer="203.0.113.77")
        s.write_aggregates()
        self.assertNotIn(b"203.0.113.77", (Path(self.dir) / "spool-preauth.db-wal").read_bytes())
        message = base._lp("source") + base._lp("peer") + base._lp("203.0.113.77")
        digest = hmac.new(base._derive("k2")[1], message, hashlib.sha256).hexdigest()  # the active key, after TX7
        self.assertEqual(self.aggregates("preauth")[0]["sources"], [{"tenant_id": "t1", "source": digest, "count": 1}])
        self.assertEqual(list(s._buckets._sources), [digest])


class CallerContractTests(Case):
    """Section 3: the refusal always goes out, once, with its own code; unrecorded ones are counted once and paged."""

    def check(self, s: SpoolFile, reason: str, fields=None, audit_id: str | None = None, code: str = CODE) -> None:
        self.now += 60 * SECOND
        self.n += 1
        sent: list = []
        before, pages = sum(s.refusal_counts().values()), len(s.pages)
        recorded = s.record_security_refusal(audit_id or f"c{self.n}", "t1", code, fields or {"token_id": f"k{self.n}"},
                                             lambda c: sent.append((c, s._writer_lock.locked())))
        self.assertEqual((recorded, sent), (False, [(code, False)]))
        self.assertEqual((sum(s.refusal_counts().values()), s.refusal_counts()[("t1", "S", reason)]),
                         (before + 1, 1))
        self.assertEqual(sum(s._ledger.sources.values()), before + 1)  # each with its source
        self.assertEqual([e for e, _ in s.pages[pages:]].count("security_refusal_unrecorded"), 1)

    def test_refusal_is_sent_and_counted_once_whatever_fails(self) -> None:
        s = self.start()
        real = s._conn
        self.fill(s, ("*", "security", 1_024))
        self.check(s, "file_limit")  # AdmissionRefused
        self.fill(s)
        with mock.patch.object(admission, "_measure", return_value=(0, 16 * MIB - 1)):
            s._guard._read_at = None
            self.check(s, "volume_floor")  # SpoolFull from the guard
        s._guard._read_at = None
        s._conn = slice2a._FailingConn(real, "COMMIT", slice2a.FULL)
        self.check(s, "disk_full")  # SpoolFull from SQLite
        busy = sqlite3.OperationalError("locked")
        s._conn = slice2a._FailingConn(real, "INSERT INTO records", busy)
        self.check(s, "write_error")
        s._conn = real
        s.write_intent("w1", "t1", FIELDS)
        self.check(s, "record_refused", audit_id="w1")  # Q-910: the id has an intent
        s._ledger.refused.clear()
        s._ledger.sources.clear()
        self.check(s, "record_refused", code="cross_tenant")  # not a code (Q-911 named cross_tenant_refused)
        s._conn = slice2a._FailingConn(real, "COMMIT", slice2a.IOERR)
        self.check(s, "not_serving")  # an I/O error on COMMIT fails the file closed
        self.assertEqual(s.state, "failed_closed")
        s._ledger.refused.clear()
        s._ledger.sources.clear()
        self.check(s, "not_serving")  # and later ones find it so
        sent: list = []
        with mock.patch.object(s, "write_security_refusal", side_effect=ValueError("a bug")):
            self.assertIs(s.record_security_refusal("z", "t1", CODE, {}, sent.append), False)
        self.assertEqual((sent, s.refusal_counts()[("t1", "S", "write_error")]), ([CODE], 1))

    def test_a_requester_who_hangs_up_cannot_suppress_the_count_or_the_page(self) -> None:
        s = self.start()
        s._fail_closed("test")
        send = mock.Mock(side_effect=BrokenPipeError)
        with self.assertRaises(BrokenPipeError):
            s.record_security_refusal("a", "t1", CODE, {}, send)
        send.assert_called_once_with(CODE)
        self.assertEqual(s.refusal_counts()[("t1", "S", "not_serving")], 1)
        self.assertEqual([e for e, _ in s.pages].count("security_refusal_unrecorded"), 1)

    def test_an_error_in_the_digest_or_the_count_cannot_stop_the_refusal(self) -> None:
        """#870 review L4: `str()` of a huge integer raises, and `send` was then never called."""
        s = self.start()
        self.check(s, "record_refused", {"token_id": 10**5_000})
        self.assertEqual(list(s._ledger.sources), [("t1", "unknown")])
        self.now += 60 * SECOND
        sent, pages = [], len(s.pages)
        with mock.patch.object(s._ledger, "count", side_effect=ValueError("a bug")), self.assertRaises(ValueError):
            s.record_security_refusal("z", "t1", "no_such_code", {}, sent.append)
        self.assertEqual((sent, [e for e, _ in s.pages[pages:]]), (["no_such_code"], ["security_refusal_unrecorded"]))

    def test_key_missing_counts_without_a_digest(self) -> None:
        self.start().close()
        s = self.start(base.FakeKeys(unloadable=("k1",)))
        self.check(s, "key_missing")
        self.assertEqual(list(s._ledger.sources), [("t1", "unknown")])

    def test_recorded_refusal_is_sent_after_the_commit(self) -> None:
        s, order = self.start(), []
        s._hook = order.append
        self.assertIs(s.record_security_refusal("a1", "t1", CODE, {}, order.append), True)
        self.assertEqual(order, ["tx12.before_commit", "tx12.after_commit", CODE])
        self.assertEqual((s.refusal_counts(), self.ids()), ({}, ["a1"]))

    def test_pages_at_most_once_a_minute_per_file(self) -> None:
        s = self.start()
        s._fail_closed("test")

        def pages() -> int:
            s.record_security_refusal("a", "t1", CODE, {}, lambda c: None)
            return [e for e, _ in s.pages].count("security_refusal_unrecorded")

        self.assertEqual([pages(), pages()], [1, 1])
        self.now += 60 * SECOND - 1
        self.assertEqual(pages(), 1)
        self.now += 1
        self.assertEqual([pages(), pages()], [2, 2])

    def test_text_the_requester_shapes_cannot_stop_the_record(self) -> None:
        """#864 review, "outside this diff": an oversized `method` raised and left neither a row nor a count."""
        bad = "-malformed-"
        cases = [({"method": "M" * 5_000}, {"method": bad}),
                 ({"method": "\ud800"}, {"method": bad}),
                 ({"method": "M" * 5_000, "path_normalisation": "p" * 5_000},
                  {"method": bad, "path_normalisation": bad}),
                 ({"method": "M" * 3_000}, {"method": "M" * 3_000})]
        for s in (self.start(), self.preauth()):
            for i, (fields, expected) in enumerate(cases):
                with self.subTest(stream=s.stream, case=i):
                    self.now += 60 * SECOND
                    shaped = {**ROUTE, **fields}
                    self.assertIs(s.record_security_refusal(f"a{i}", "t1", CODE, shaped, lambda c: 0), True)
                    body = self.body(i + 1, self.db.replace("tenant", s.stream))
                    self.assertEqual({k: body[k] for k in (*expected, "route")},
                                     {**expected, "route": ROUTE["route"]})
            self.assertEqual(s.refusal_counts(), {})
        s = self.spools[0]
        self.check(s, "record_refused", {"method": ["u"]})  # no placeholder fits: counted
        s._ledger.refused.clear()
        s._ledger.sources.clear()
        self.check(s, "record_refused", {"memberRef": "m" * 5_000})
        self.assertTrue(self.restart(s).ready)


class AggregateTests(Case):
    def ticking(self, s: SpoolFile) -> None:
        self.minute = 0
        s._clock = lambda: f"m{self.minute}"
        s._window_start = "m0"

    def test_one_aggregate_per_tenant_and_security_only_for_the_platform(self) -> None:
        s = self.start()
        self.ticking(s)
        for i in range(9):
            for tenant in ("t1", "t2")[:1 + (i == 8)]:
                try:
                    s.begin_read(f"{tenant}{i}", tenant)
                except AdmissionRefused:
                    pass
        for tenant in ("t1", "t2", "t2"):
            self.deny(s, tenant)
        for _ in range(6):
            s.record_security_refusal(f"s{_}", "t1", CODE, {"token_id": "a"}, lambda c: None)
        self.minute = 1
        s.write_aggregates()
        rows = {b["tenant_id"]: b for b in self.aggregates()}
        self.assertEqual({t: b["counts"] for t, b in rows.items()},
                         {"": {"S": {"source_rate": 2}},
                          "t1": {"T": {"in_flight_cap": 1}, "R": {"guard_unreadable": 1}},
                          "t2": {"R": {"guard_unreadable": 2}}})
        self.assertEqual({(b["window_start"], b["window_end"], b["audit_class"]) for b in rows.values()},
                         {("m0", "m1", "band")})
        self.assertEqual(([p["count"] for p in rows[""]["sources"]], rows[""]["sources_other"]), ([2], 0))
        self.assertNotIn("sources", rows["t1"])
        counts = s.refusal_counts()
        self.minute = 2
        s.write_aggregates()  # nothing new: nothing written, and the window moves on
        self.assertEqual(len(self.aggregates()), 3)
        self.assertEqual(s.refusal_counts(), counts)
        self.deny(s, "t2")
        self.minute = 3
        s.write_aggregates()
        last = self.aggregates()[-1]
        self.assertEqual((last["counts"], last["window_start"], last["window_end"]),
                         ({"R": {"guard_unreadable": 1}}, "m2", "m3"))
        self.assertTrue(self.restart(s).ready)

    def test_preauth_writes_one_aggregate_for_everything(self) -> None:
        """4.6: every reason's counts in one platform record."""
        s = self.preauth()
        self.deny(s, "t1")
        self.deny(s, "")
        with mock.patch.object(admission, "_measure", return_value=None), self.assertRaises(SpoolFull):
            self.refuse(s, "192.0.2.1")
        s._guard._read_at = None
        s.write_aggregates()
        body, = self.aggregates("preauth")
        self.assertEqual((body["tenant_id"], body["counts"]),
                         ("", {"R": {"guard_unreadable": 2}, "S": {"guard_unreadable": 1}}))

    def test_counts_that_path_r_adds_for_a_refused_record(self) -> None:
        """#864 fix round 1: path R counts `record_refused` and `stopping`, and a security refusal sent to it by
        mistake as path S, with no source. That one reaches the platform's aggregate only (5.2 step 5, 6.8)."""
        s = self.start()
        s._ledger.refused.update({("t1", "R", "record_refused"): 2, ("t1", "R", "stopping"): 3,
                                  ("t1", "S", "record_refused"): 4})
        s.write_aggregates()
        s.write_aggregates()  # each is written once
        rows = [(b["tenant_id"], b["counts"], b.get("sources"), b.get("sources_other")) for b in self.aggregates()]
        self.assertEqual(rows, [("", {"S": {"record_refused": 4}}, [], 4),
                                ("t1", {"R": {"record_refused": 2, "stopping": 3}}, None, None)])

    def test_a_tenant_id_that_fails_its_check_cannot_block_the_platform_aggregate(self) -> None:
        s = self.start()
        for bad in ("x" * 5_000, "\ud800", "*", 7, ["u"]):
            with self.subTest(tenant=str(bad)[:9].encode("utf-8", "replace")):
                sent: list = []
                self.assertIs(s.record_security_refusal("a", bad, CODE, {"token_id": "k"}, sent.append), False)
                self.assertEqual(sent, [CODE])
        with mock.patch.object(s, "write_security_refusal", side_effect=ValueError("a bug")):
            s.record_security_refusal("a", "t1", CODE, {"token_id": "k"}, lambda c: None)
        self.assertEqual(s.refusal_counts(), {("", "S", "record_refused"): 5, ("t1", "S", "write_error"): 1})
        s.write_aggregates()
        body, = self.aggregates()
        self.assertEqual((body["tenant_id"], body["counts"]), ("", {"S": {"record_refused": 5, "write_error": 1}}))
        self.assertEqual({p["tenant_id"] for p in body["sources"]}, {"", "t1"})

    def test_a_refused_or_failed_aggregate_loses_nothing(self) -> None:
        s = self.start()
        self.ticking(s)
        real = s._conn

        def count() -> None:
            self.deny(s)
            s.record_security_refusal("s", "t1", "no_such_code", {"token_id": "a"}, lambda c: None)

        count()
        self.minute = 1
        s._conn = slice2a._FailingConn(real, "COMMIT", slice2a.FULL)
        s.write_aggregates()
        s._conn = real
        count()
        self.fill(s, ("*", "band", 639))
        self.minute = 2
        s.write_aggregates()  # G is over its limit, itself one more count each
        self.assertEqual(self.aggregates(), [])
        self.fill(s)
        self.minute = 3
        s.write_aggregates()
        self.assertEqual([(b["tenant_id"], b["counts"], b["window_start"], b["window_end"]) for b in self.aggregates()],
                         [("", {"S": {"record_refused": 2}, "G": {"file_limit": 1}}, "m0", "m3"),
                          ("t1", {"R": {"guard_unreadable": 2}, "G": {"file_limit": 1}}, "m0", "m3")])
        self.assertEqual(self.aggregates()[0]["sources"][0]["count"], 2)
        self.deny(s)
        self.minute = 4
        s.write_aggregates()
        self.assertEqual(self.aggregates()[-1]["window_start"], "m3")  # the longer window ended with its record

    def test_counts_that_arrive_during_the_write_go_into_the_next(self) -> None:
        s = self.start()

        def hook(point: str) -> None:
            if point == "tx4.before_commit":
                s._hook = None
                self.deny(s)
                s.record_security_refusal("s", "t1", "no_such_code", {"token_id": "a"}, lambda c: None)

        for _ in range(2):
            s.record_security_refusal("s", "t1", "no_such_code", {"token_id": "a"}, lambda c: None)
        s._hook = hook
        s.write_aggregates()
        s.write_aggregates()
        self.assertEqual([(b["tenant_id"], b["counts"], [p["count"] for p in b.get("sources", [])])
                          for b in self.aggregates()],
                         [("", {"S": {"record_refused": 2}}, [2]), ("", {"S": {"record_refused": 1}}, [1]),
                          ("t1", {"R": {"guard_unreadable": 1}}, [])])

    def test_thousands_of_sources_stay_within_4096_bytes(self) -> None:
        """Section 3, GLB-T100: at most 16 pairs, the highest counts, and an `other` total."""
        s = self.start()
        tenants = [f"{i:064}" for i in range(50)]
        with s._ledger.mutex:
            for i in range(5_000):
                for _ in range(1 + (i < 20) * (i + 1)):
                    s._ledger.count(tenants[i % 50], "S", "source_rate", f"{i:064}")
            for reason in ("file_rate", "file_limit", "file_cap", "volume_floor", "guard_unreadable", "key_missing",
                           "not_serving", "disk_full", "write_error", "record_refused"):
                s._ledger.refused[("t1", "S", reason)] = 10**12
        self.assertEqual(len(s._ledger.sources), 4_096)
        s.write_aggregates()
        body, = self.aggregates()
        self.assertEqual([p["count"] for p in body["sources"]], list(range(21, 5, -1)))
        self.assertEqual(body["sources"][0], {"tenant_id": tenants[19], "source": f"{19:064}", "count": 21})
        self.assertEqual(body["sources_other"] + sum(range(6, 22)), 5_000 + 210 + 10 * 10**12)
        self.assertLessEqual(self.rows("SELECT length(body) AS n FROM records")[0]["n"], 4_096)
        self.assertEqual(s._ledger.sources, {})

    def test_close_writes_the_last_counts(self) -> None:
        for flusher in (False, True):
            with self.subTest(flusher=flusher):
                s = self.start()
                if flusher:
                    s.start_flusher()
                self.assertIs(s.record_security_refusal("a", "t1", CODE, {"method": ["u"]}, lambda c: None), False)
                s._ledger.refused[("t1", "R", "stopping")] += 2
                s.close()
                self.assertEqual([(b["tenant_id"], b["counts"]) for b in self.aggregates()[-2:]],
                                 [("", {"S": {"record_refused": 1}}), ("t1", {"R": {"stopping": 2}})])
                self.assertNotIn("refusal_counts_lost", [e for e, _ in s.pages])
        s.close()  # nothing is written or paged twice
        self.assertEqual(len(self.aggregates()), 4)

    def test_close_pages_the_counts_it_could_not_write(self) -> None:
        for error in (slice2a.FULL, slice2a.IOERR, None):
            with self.subTest(error=str(error)):
                s = self.start()
                s._ledger.refused[("t1", "R", "stopping")] += 3
                if error is None:
                    bug = mock.patch.object(s, "write_aggregates", side_effect=ValueError("a bug"))
                    bug.start()
                    self.addCleanup(bug.stop)
                else:
                    s._conn = slice2a._FailingConn(s._conn, "COMMIT", error)
                s.close()
                s.close()
                self.assertEqual([d for e, d in s.pages if e == "refusal_counts_lost"],
                                 ["tenant: 3 refusals are in no aggregate"])
                self.assertIsNone(s._lock_fd)
                for name in os.listdir(self.dir):  # a failed file leaves its marker
                    os.unlink(os.path.join(self.dir, name))

    def test_the_flusher_writes_them_every_60_seconds(self) -> None:
        s = self.start()
        now, written = [1_000.0], []
        s._aggregated_at = 1_000.0
        s.write_aggregates = lambda: written.append(now[0])
        steps = iter([59.999, 0.001, 59.999, 0.001, 0.0])

        def wait(*_) -> bool:
            step = next(steps, None)
            now[0] += step or 0
            return step is not None

        s._flusher_wait = wait
        with mock.patch.object(aggregates, "_monotonic", lambda: now[0]):
            s._run_flusher()
        self.assertEqual([round(at) for at in written], [1_060, 1_120])

    def flusher_ticks(self, s: SpoolFile, ticks: int, seconds: float) -> None:
        """Run the flusher loop on this thread for `ticks` ticks, each `seconds` after the last."""
        # Whole seconds: on a fraction, (start + 60) - start can round to just under 60.
        s._aggregated_at = float(round(s._aggregated_at))
        now = [s._aggregated_at]
        left = iter(range(ticks))

        def wait(*_) -> bool:
            now[0] += seconds
            s._guard._read_at = None
            return next(left, None) is not None

        s._flusher_wait = wait
        with mock.patch.object(aggregates, "_monotonic", lambda: now[0]):
            s._run_flusher()

    def test_they_are_written_while_the_flush_fails(self) -> None:
        """#870 review M1 (5.2 step 5): below 16 MiB neither TX9 nor TX4 writes; from 16 MiB TX4 does, and from TX9's
        own floor (about 59 MiB, Q-915, after the partner's answer of 2026-12-30) TX9 too, while path R keeps 64 MiB."""
        s = self.start()
        self.assertIs(self.put(s, "waiting"), True)
        s._ledger.refused[("t1", "R", "tenant_limit")] += 2
        s.record_security_refusal("x", "t1", "no_such_code", {"token_id": "a"}, lambda c: None)
        floor = constants.VOLUME_FLOOR_BYTES["TX9"]
        for free, written, left in ((16 * MIB - 1, 0, 1), (16 * MIB, 2, 1), (floor - 1, 2, 1), (floor, 2, 0),
                                    (64 * MIB - 1, 2, 0)):
            with self.subTest(free=free), mock.patch.object(admission, "_measure", return_value=(0, free)):
                self.flusher_ticks(s, 1, 60)
                self.assertEqual(len(self.aggregates()), written)
                self.assertEqual(len(s._ledger.buffer), left)
        self.assertEqual([(b["tenant_id"], b["counts"]) for b in self.aggregates()],
                         [("", {"S": {"record_refused": 1}, "G": {"volume_floor": 1}}),
                          ("t1", {"R": {"tenant_limit": 2}, "G": {"volume_floor": 1}})])
        self.assertEqual((s.ready, "waiting" in self.ids()), (True, True))

    def test_an_error_in_the_aggregates_leaves_the_flusher_running(self) -> None:
        """Their error is paged under its own name, and is not taken for a failing flush."""
        s = self.start()
        pages = len(s.pages)
        with mock.patch.object(s, "write_aggregates", side_effect=ValueError("a bug")) as write:
            self.flusher_ticks(s, 2, 60)
        self.assertEqual(write.call_count, 2)
        self.assertEqual([e for e, _ in s.pages[pages:]], ["aggregates_failing"] * 2)
        s._ledger.refused[("t1", "R", "stopping")] += 1
        broken = slice2a._FailingConn(s._conn, "COMMIT", slice2a.IOERR)
        s._hook = lambda point: setattr(s, "_conn", broken) if point == "tx9.after_commit" else None
        self.flusher_ticks(s, 5, 60)  # TX4 fails the file closed; the next flush finds that and ends the loop
        self.assertEqual((s.state, s.reason), ("failed_closed", "tx4_commit_io_error"))
        self.assertEqual([e for e, _ in s.pages[pages:]], ["aggregates_failing"] * 2 + ["failed_closed"])

    def test_two_calls_at_once_write_each_count_once(self) -> None:
        """#870 review L5: the second call starts while the first is inside its TX4."""
        s = self.start()
        s._ledger.refused[("t1", "R", "stopping")] += 3
        waiting, threads = self.watch_queue(s), []  # the second call queues for the writer lock, or for its own

        class Lock:
            lock = threading.Lock()

            def __enter__(self) -> None:
                if self.lock.locked():
                    waiting.release()
                self.lock.acquire()

            def __exit__(self, *_) -> None:
                self.lock.release()

        s._aggregates_lock = Lock()

        def hook(point: str) -> None:
            if point == "tx4.before_commit" and not threads:
                threads.append(self.thread(s.write_aggregates))
                self.assertTrue(waiting.acquire(timeout=WAIT))

        s._hook = hook
        s.write_aggregates()
        self.join(*threads)
        self.assertEqual([b["counts"] for b in self.aggregates()], [{"R": {"stopping": 3}}])
        s._ledger.refused[("t1", "R", "stopping")] += 1
        s.write_aggregates()
        self.assertEqual(self.aggregates()[-1]["counts"], {"R": {"stopping": 1}})

    def test_the_fullest_platform_aggregate_fits_with_the_longest_ids(self) -> None:
        """#870 review L8: every reason of every path, 16 sources, and 64-byte instance, key and tenant ids."""
        s = self.start(base.FakeKeys(current="k" * 64), stream="preauth", instance_id="i" * 64)
        guard = ("guard_unreadable", "file_cap", "volume_floor")
        reasons = {"S": (*guard, "source_rate", "file_rate", "file_limit", "key_missing", "not_serving", "guard",
                         "disk_full", "record_refused", "write_error"),
                   "R": (*guard, "buffer_full", "file_limit", "key_missing", "not_serving", "stopping",
                         "body_too_large", "record_refused", "preauth_unrecorded"),
                   "G": (*guard, "file_limit", "tenant_limit"), "K": (*guard, "file_limit")}
        for path, names in reasons.items():
            for name in names:
                s._ledger.refused[("t" * 64, path, name)] = 10**9
        for i in range(17):
            s._ledger.sources[("t" * 64, f"{i:064}")] = 10**9
        s.write_aggregates()
        body, = self.aggregates("preauth")
        self.assertEqual({p: set(r) for p, r in body["counts"].items()}, {p: set(r) for p, r in reasons.items()})
        self.assertEqual(len(body["sources"]), 16)


class StopTests(Case):
    """4.8, 6.5 and N8; GLB-T97 without the exits, which come with step 7."""

    def stopped(self, s: SpoolFile, reason: str) -> None:
        self.assertEqual((s.ready, s.writes_ready, s.stop_reasons()), (True, False, (reason,)))
        for path, call in (("W", lambda: s.write_intent("w", "t1", FIELDS)), ("T", lambda: s.begin_read("r", "t1")),
                           ("T", lambda: s.write_read_outcome("r", "t1", FIELDS, OK))):
            self.refused(s, path, "write_through_stopped", call)
        self.assertEqual(s._ledger.in_flight, {})
        self.n += 1
        self.assertIs(self.put(s, f"o{self.n}"), True)
        self.assertEqual(s.flush_batch(), 1)
        self.refuse(s, f"tok{self.n}")
        s.write_aggregate("", TS, TS, {})

    def test_each_reason_stops_write_through_only_and_survives_a_restart(self) -> None:
        for reason in ("store_mismatch", "intents_missing"):
            with self.subTest(reason=reason):
                s = self.start()
                self.assertTrue(s.writes_ready)
                s.write_intent(f"{reason}-open", "t1", FIELDS)
                s.begin_read(f"{reason}-read", "t1")
                with mock.patch.object(stops.os, "fsync", wraps=os.fsync) as fsync:
                    s.stop_write_through(reason)
                self.assertEqual(fsync.call_count, 2)  # section 1: the file and its directory
                s.write_outcome(f"{reason}-open", OK)  # past TX1: completes as in 4.2
                with self.assertRaises(AdmissionRefused):
                    s.write_read_outcome(f"{reason}-read", "t1", FIELDS, OK)
                self.stopped(s, reason)
                marker = Path(f"{self.db}.wt_stopped.{reason}")
                self.assertEqual(json.loads(marker.read_text()), {"reason": reason, "time": TS})
                s = self.restart(s)
                self.assertEqual(s.pages[-1][0], "write_through_stopped")
                self.stopped(s, reason)
                s.close()
                marker.unlink()
        self.assertTrue(self.start().writes_ready)

    def test_unknown_marker_stops_too_and_the_other_files_do_not(self) -> None:
        self.start().close()
        for name in ("spool-preauth.db.wt_stopped.store_mismatch", "spool-tenant.db.failed-not"):
            Path(self.dir, name).touch()
        s = self.start()
        self.assertTrue(s.writes_ready)
        s.close()
        Path(self.db + ".wt_stopped.later_reason").touch()
        self.stopped(self.start(), "later_reason")

    def test_reasons_without_a_marker(self) -> None:
        s = self.start()
        with self.assertRaises(ValueError):
            s.stop_write_through("key_missing")
        self.assertEqual(s.stop_reasons(), ())
        s.close()
        s = self.start(base.FakeKeys(unloadable=("k1",)))
        self.assertEqual((s.writes_ready, s.stop_reasons()), (False, ("key_missing",)))

    def test_key_missing_stops_write_through_only(self) -> None:
        """#870 review M2 (4.8, A3, GLB-T97): the instance stays ready on either file, so sign-in, reads and
        ordinary records are served and counted; a local-volume failure is what makes it not ready."""
        for start in (self.start, self.preauth):
            start().close()
            s = start(base.FakeKeys(unloadable=("k1",)))
            with self.subTest(stream=s.stream):
                self.assertEqual((s.state, s.ready, s.writes_ready), ("key_missing", True, False))
                self.counted(s, "key_missing")
                if s.stream == "tenant":
                    for call in (lambda: s.write_intent("w", "t1", FIELDS), lambda: s.begin_read("r", "t1"),
                                 lambda: s.write_read_outcome("r", "t1", FIELDS, OK)):
                        with self.assertRaises(SpoolNotServing):
                            call()
                s._fail_closed("test")
                self.assertEqual((s.ready, s.writes_ready), (False, False))

    def test_rotation_needs_serving_files_not_ready_ones(self) -> None:
        """#870 review L3 (4.5): an unwritten stop marker does not block TX7; a missing key does, before either file
        is written."""
        t, p = self.start(), self.preauth()
        with mock.patch.object(stops.os, "open", side_effect=OSError("read-only")):
            for s in (t, p):
                s.stop_write_through("store_mismatch")
        self.assertEqual((t.ready, p.ready), (False, False))
        with mock.patch.object(p, "rotate_key", side_effect=SpoolFull("disk")), self.assertRaises(SpoolFull):
            rotate_keys(t, p, "k2")
        self.assertIn("preauth kept its key; on k2: ['tenant']", p.pages[-1][1])
        rotate_keys(t, p, "k2")
        self.assertEqual((t.active_key_id(), p.active_key_id()), ("k2", "k2"))
        p.close()
        p = self.preauth(base.FakeKeys(unloadable=("k1", "k2")))
        self.assertEqual((p.state, p.ready), ("key_missing", True))
        with self.assertRaises(SpoolNotServing):
            rotate_keys(t, p, "k3")
        self.assertEqual((t.active_key_id(), p.active_key_id()), ("k2", "k2"))

    def test_marker_that_cannot_be_written_is_retried_every_5_seconds(self) -> None:
        """6.5: not ready and paged until it is durable, then ready but still stopped."""
        s = self.start()
        now = [100.0]
        with mock.patch.object(stops, "_monotonic", lambda: now[0]):
            for failing in ("open", "fsync"):
                with mock.patch.object(stops.os, failing, side_effect=OSError("read-only")):
                    s.stop_write_through("store_mismatch")
                    self.assertEqual((s.ready, s.writes_ready), (False, False))
                    now[0] += 5
                    s._retry_markers()
                self.assertFalse(s.ready)
            self.assertEqual([e for e, _ in s.pages].count("stop_marker_unwritten"), 1)
            now[0] += 4.999
            s._retry_markers()
            self.assertFalse(s.ready)
            now[0] += 0.001
            s._retry_markers()
        self.stopped(s, "store_mismatch")
        self.assertFalse(self.restart(s).writes_ready)

    def test_the_flusher_also_retries_the_marker_of_a_failed_file(self) -> None:
        s = self.start()
        with mock.patch.object(stops.os, "open", side_effect=OSError("read-only")):
            s._fail_closed("test")
        self.assertFalse(os.path.exists(self.db + ".failed"))
        s._marker_tried_at = 98.0  # on the fake clock below: soon after a boot the real one is under 95 s
        waits = []

        def wait(delay: float, failing: bool) -> bool:
            waits.append((delay, failing))
            s._marker_tried_at = -10.0 if len(waits) == 3 else 98.0  # 2 of the 5 s have passed
            return len(waits) < 5

        s._flusher_wait = wait
        with mock.patch.object(stops, "_monotonic", lambda: 100.0):
            s._run_flusher()  # goes on when the marker is there: another may fail later
        self.assertEqual(waits, [(0.2, False), (3.0, True), (3.0, True), (5.0, True), (5.0, True)])
        self.assertTrue(os.path.exists(self.db + ".failed"))

    def test_a_write_already_waiting_is_refused(self) -> None:
        """The flag changes under the writer lock, so it blocks the next admission (GLB-T74)."""
        s = self.start()
        queued, errors = self.watch_queue(s), []

        def write() -> None:
            try:
                s.write_intent("late", "t1", FIELDS)
            except AdmissionRefused as exc:
                errors.append(exc.reason)

        threads = []

        def hook(point: str) -> None:
            if point == "tx1.before_commit" and not threads:
                for call in (lambda: s.stop_write_through("store_mismatch"), write):
                    threads.append(self.thread(call))
                    self.assertTrue(queued.acquire(timeout=WAIT))

        s._hook = hook
        s.write_intent("first", "t1", FIELDS)
        self.join(*threads)
        self.assertEqual((errors, self.ids()), (["write_through_stopped"], ["first"]))


class StartTests(Case):
    def test_an_error_reading_the_source_key_never_escapes_start(self) -> None:
        """#870 review L7, the #789 L17 convention."""
        corrupt = sqlite3.DatabaseError("malformed")
        corrupt.sqlite_errorcode, corrupt.sqlite_errorname = sqlite3.SQLITE_CORRUPT, "SQLITE_CORRUPT"
        for error, state, reason in ((ValueError("a bug"), "failed_closed", "source_key:ValueError"),
                                     (corrupt, "corrupt", "source_key:SQLITE_CORRUPT")):
            with self.subTest(reason=reason):
                with mock.patch.object(SpoolFile, "_head", side_effect=error):
                    s = self.start()
                self.assertEqual((s.state, s.ready), (state, False))
                self.assertTrue(s.reason.startswith(reason), s.reason)
                self.assertEqual(os.path.exists(self.db + ".failed"), state == "failed_closed")
                s.close()
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))
        # Slice 2b-6i (the partner's answer of 2026-12-25 09:41Z): a passing error (IOERR) ends the start without a
        # marker, for a fresh file and an old one; it wrote `.failed` before. The next start serves.
        for _ in ("fresh", "old"):
            with mock.patch.object(SpoolFile, "_head", side_effect=slice2a.IOERR), self.assertRaises(StartInterrupted):
                self.start()
            self.assertFalse(os.path.exists(self.db + ".failed"))
        self.assertTrue(self.start().ready)

    def test_instance_id_is_bounded_before_any_file_exists(self) -> None:
        """#870 review L8: it is in every body, so a long one would keep the platform aggregate from being written."""
        for bad in ("i" * 65, "é" * 33, '"' * 33, "\ud800", "", None):
            with self.subTest(bad=ascii(bad)[:12]), self.assertRaises(SpoolStartRefused):
                self.start(instance_id=bad)
        self.assertEqual(os.listdir(self.dir), [])
        self.assertTrue(self.start(instance_id="i" * 64).ready)

    def test_tenant_file_is_refused_except_the_tenant_file_for_preauth(self) -> None:
        """#870 line-by-line item 28: the volume floor counts the open rows of the `tenant` file, never another."""
        for start, stream in ((self.start, "tenant"), (self.start, "preauth"), (self.preauth, "preauth")):
            with self.subTest(start=start.__name__, stream=stream), \
                    self.assertRaisesRegex(SpoolStartRefused, "^tenant_file"):
                start(tenant_file=mock.Mock(stream=stream))
        self.assertEqual(os.listdir(self.dir), [])


class FloorTests(Case):
    def test_preauth_floor_counts_the_open_rows_of_the_tenant_file(self) -> None:
        """5.3: the volume floor keeps every reservation free; the `preauth` file cap has none (`H_preauth = 0`)."""
        tenant = self.start()
        for i in range(3):
            tenant.write_intent(f"w{i}", "t1", FIELDS)
        tenant.begin_read("r", "t1")  # a read holds no row
        self.assertEqual(tenant.held_rows(), 3)
        s = self.preauth(tenant_file=tenant)
        for path, floor, call in (("S", 16 * MIB, lambda: self.refuse(s, "192.0.2.1")),
                                  ("G", 16 * MIB, lambda: s.write_aggregate("", TS, TS, {}))):
            with self.subTest(path=path):
                for short in (0, 1):
                    reading = (64 * MIB, floor + 3 * 8_192 - short)
                    with mock.patch.object(admission, "_measure", return_value=reading):
                        s._guard._read_at = None
                        if not short:
                            call()
                            continue
                        with self.assertRaises(SpoolFull):
                            call()
        s._guard._reading = (64 * MIB, 64 * MIB + 3 * 8_192)
        self.assertIs(self.put(s, "ok"), True)
        s._guard._reading = (64 * MIB, 64 * MIB + 3 * 8_192 - 1)
        self.counted(s, "volume_floor")
        tenant.write_outcome("w0", OK)
        self.assertIs(self.put(s, "ok2"), True)

    def test_rows_left_open_under_a_missing_key_still_count(self) -> None:
        tenant = self.start()
        tenant.write_intent("w1", "t1", FIELDS)
        tenant.close()
        tenant = self.start(base.FakeKeys(unloadable=("k1",)))
        self.assertEqual((tenant.state, tenant.held_rows()), ("key_missing", 1))
        tenant.close()
        self.assertEqual(self.start().held_rows(), 0)  # TX6 closed it

    def test_guard_signal_pages_on_each_change(self) -> None:
        """Condition 10: the file reports ready while the guard refuses, so a page and `guard_refusal` say it."""
        s = self.start()

        def at(reading) -> str | None:
            with mock.patch.object(admission, "_measure", return_value=reading):
                s._guard._read_at = None
                s.flush_batch()
                s.flush_batch()
            return s.guard_refusal

        start = len(s.pages)
        good = (0, 10**12)
        self.assertEqual([at(r) for r in (good, (0, 64 * MIB - 1), (513 * MIB, 10**12), None, good)],
                         [None, "volume_floor", "file_cap", "guard_unreadable", None])
        self.assertEqual([p[0] for p in s.pages[start:]], ["guard_refusing"] * 3 + ["guard_recovered"])
        self.put(s, "a1")
        with mock.patch.object(admission, "_measure", return_value=(0, 0)):
            s._guard._read_at = None
            with self.assertRaises(SpoolFull):
                s.flush_batch()
        self.assertEqual((s.pages[-1][0], s.ready), ("guard_refusing", True))


def _child(directory: str, point: str) -> None:
    def hook(p: str) -> None:
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)
            signal.pause()  # the signal may reach another thread first: this one must not go on

    base.issue_on_use().start()
    with base.roomy_volume():
        s = SpoolFile.start(directory, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            environment="test", test_hook=hook, clock=lambda: TS)
        s.record_security_refusal("a1", "t1", CODE, {}, lambda code: Path(directory, "sent").touch())
        s._guard._reading = None
        s.buffer_record("x", "t1", FIELDS, OK)
        s._guard._read_at = None
        s.write_aggregates()


class CrashTests(Case):
    def test_sigkill_around_tx12_and_tx4(self) -> None:
        """GLB-T66, DP12 and DP4: no refusal is sent before its record is committed; counts are lost or kept whole."""
        for point, rows, sent in (("tx12.before_commit", 0, False), ("tx12.after_commit", 1, False),
                                  ("tx4.before_commit", 1, True), ("tx4.after_commit", 2, True)):
            with self.subTest(point=point):
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))
                proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60,
                                      capture_output=True)
                self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])
                self.assertEqual(Path(self.dir, "sent").exists(), sent)
                s = self.start()
                self.assertTrue(s.ready, s.reason)
                self.assertEqual(len(self.ids()), rows)
                s.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        _child(*sys.argv[2:4])
    else:
        unittest.main()
