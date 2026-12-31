"""PLT-028: the answers to Q-913, Q-914, Q-915 and Q-917 (gateway-audit-spool.md 2.3, sections 1, 4.1, 5.1, 5.3, 6.7
and 7.2). On recommendation, on both founders' general words of 2026-12-29 and 12-30; Q-916 is a finding only, and
nothing of it is built here. Q-917 (3) (b) turns a stop into a retry: the partner's own yes to it came on 2026-12-30.

Real files on disk, fake stores; clocks are patched, nothing sleeps.
"""
from __future__ import annotations

import dataclasses
import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b4 as b4  # noqa: E402
import test_plt_028_audit_spool_slice6 as s6  # noqa: E402

from gateway.spool import (  # noqa: E402
    BodyTooLarge, RecordRefused, SpoolFile, SpoolFull, SpoolNotServing, StoreCheckpoint)
from gateway.spool import admission, buffer, constants  # noqa: E402
from gateway.spool.store import _shape_fault, _sound  # noqa: E402

MIB, ZERO, OTHER, INSTANCE, at = 1024**2, b4.ZERO, b4.OTHER, base.INSTANCE, b4.at
FIELDS, OK, ROUTE = base.INTENT_FIELDS, {"status": 200}, slice2a.ROUTE
TOO_LARGE = "x" * 5_000
UNFITTED = {"request_bytes": 10**4_200}  # #1178 L1: a number no placeholder can fix (a long route text is fitted)


class BufferShareTests(b4.Case):
    """Q-913 (a): one tenant holds at most 204 of the 1,024 places of the `tenant` buffer; `preauth` stays shared."""

    def test_one_tenant_stops_at_204_and_the_others_are_not_touched(self) -> None:
        self.assertEqual(constants.BUFFER_TENANT_RECORDS, 204)
        s = self.start()
        for i in range(204):
            self.assertIs(self.put(s, f"a{i}", "t1"), True)
        self.counted(s, "buffer_full", "t1")  # served and counted, as a full buffer today, for t1 only
        for i in range(204):
            self.assertIs(self.put(s, f"b{i}", "t2"), True)
        self.assertEqual(s.buffered_units(), {"t1": 204, "t2": 204})
        self.assertIsNone(admission.ordinary_refusal("tenant", "", s._guard, s._ledger))  # the sign-in backlog check
        s.flush_batch()  # 256 leave, in arrival order: t1's 204 first
        self.assertIs(self.put(s, "again", "t1"), True)

    def test_the_preauth_buffer_stays_shared(self) -> None:
        p = self.preauth()
        for i in range(1_024):
            self.assertIs(self.put(p, f"a{i}", "t1"), True)
        self.counted(p, "buffer_full", "t1")  # only at the whole buffer
        self.assertEqual(p.buffered_units(), {"t1": 1_024})


class RecordTooLargeTests(b4.Case):
    """Q-914 (b): an ordinary record over 4,096 bytes; the request is served, the record counted, a person paged."""

    def too_large(self, s: SpoolFile, audit_id: str = "big", tenant: str = "t1"):
        fields = FIELDS if s.stream == "tenant" else ROUTE
        return s.buffer_record(audit_id, tenant, {**fields, **UNFITTED}, OK)

    def test_served_counted_and_paged_once_a_minute(self) -> None:
        now = [100.0]
        for s in (self.start(), self.preauth()):
            with self.subTest(stream=s.stream), mock.patch.object(buffer, "_monotonic", lambda: now[0]):
                self.assertIs(self.too_large(s, "big1"), False)  # `tenant`: served; `preauth`: 429 as 4.1 says, (P)
                self.assertIs(self.too_large(s, "big2"), False)
                self.assertEqual(s.refusal_counts(), {("t1", "R", "body_too_large"): 2})
                told = (f"{s.stream}: an ordinary record came out over 4,096 bytes: it was written with its longest "
                        "texts as -malformed-, or only counted")
                self.assertEqual([p for p in s.pages if p[0] == "ordinary_record_too_large"],
                                 [("ordinary_record_too_large", told)])
                now[0] += constants.TOO_LARGE_PAGE_SECONDS
                self.assertIs(self.too_large(s, "big3"), False)
                self.assertEqual([p[0] for p in s.pages].count("ordinary_record_too_large"), 2)
                self.assertEqual(len(s._ledger.buffer), 0)

    def test_a_failed_file_and_an_id_in_use_still_raise(self) -> None:
        """Judged after the state and the id: an oversized record never makes a failed instance look ready."""
        s = self.start()
        self.assertIs(self.put(s, "used"), True)
        with self.assertRaises(RecordRefused):
            self.too_large(s, "used")
        s.fail_closed("from_plt_032")
        with self.assertRaises(SpoolNotServing):
            self.too_large(s, "big")
        self.assertEqual(s.refusal_counts()[("t1", "R", "not_serving")], 1)
        self.assertNotIn("ordinary_record_too_large", [p[0] for p in s.pages])

    def test_write_through_still_refuses_a_large_body(self) -> None:
        s = self.start()
        with self.assertRaises(BodyTooLarge):
            s.write_intent("w1", "t1", {**FIELDS, "route": TOO_LARGE})


class SigninTooLargeTests(s6.Case):
    def test_a_sign_in_is_served(self) -> None:
        """People can always sign in: an oversized sign-in record is counted and the sign-in served."""
        tenant, p = self.pair()
        self.assertIs(self.signin(p, {**s6.FORM, "method": TOO_LARGE}), True)
        self.assertEqual(self.counts(p), {"body_too_large": 1})
        self.assertEqual([e for e, _ in p.pages].count("ordinary_record_too_large"), 1)


class FlushFloorTests(b4.Case):
    """Q-915: the partner's "A" of 2026-12-30 is to "ordinary entries stop earlier". Ours, (P): path R stops accepting
    new records at 64 MiB free as before (a failed sign-in too) and keeps its signal (README condition 10); TX9 holds
    back the write of records already accepted below its own floor of about 59 MiB, so that both files' whole buffers,
    the whole security reserve and both bands still fit above 16 MiB, where S, X, G and K stop. At `close()` the
    counts are written first, then both files flush down to 16 MiB, then the counts that came up are tried again."""

    FLOOR = constants.VOLUME_FLOOR_BYTES["TX9"]
    LOW = constants.VOLUME_FLOOR_BYTES["G"]
    RESERVE = constants.LAST_RESERVE_UNITS * constants.UNIT_BYTES  # S, G and K of both files: 2,447 units

    def reading(self, s: SpoolFile, free: int):
        s._guard._read_at = None
        return mock.patch.object(admission, "_measure", return_value=(0, free))

    def test_the_floors(self) -> None:
        floors = constants.VOLUME_FLOOR_BYTES
        self.assertEqual((floors["R"], floors["S"], floors["X"], floors["G"], floors["K"],
                          floors[constants.CLOSE_FLUSH_FLOOR_KEY]), (64 * MIB,) + (16 * MIB,) * 5)
        self.assertEqual(constants.LAST_RESERVE_UNITS, 1_024 + 512 + 655 + 256)
        self.assertEqual(floors["TX9"], 16 * MIB + 19 * MIB + 2_447 * 8 * 1024 + 5 * MIB)  # 59.1 MiB
        self.assertLess(floors["TX9"], floors["R"])

    def test_the_flush_floor_leaves_the_whole_reserve_after_both_whole_buffers(self) -> None:
        """M1 of the read of #1191: what is still written once ordinary work stops fits above `M_lo`: both files'
        whole buffers (9.5 MiB each, measured below), the security reserve and both bands by the unit model, with
        5 MiB of margin. At 40 MiB only about 5 MiB of the 19.1 MiB were left."""
        left = self.FLOOR - self.LOW - 2 * constants.WHOLE_BUFFER_FLUSH_BYTES
        self.assertGreaterEqual(left - self.RESERVE, 5 * MIB)
        self.assertLess(40 * MIB - self.LOW - 2 * constants.WHOLE_BUFFER_FLUSH_BYTES, self.RESERVE)  # the old floor

    def test_after_both_buffers_flush_at_the_floor_every_security_refusal_of_the_reserve_is_written(self) -> None:
        """Behaviour, both files on one volume: both whole buffers flushed at a reading of the floor (19 MiB), then
        the whole security reserve of both files (1,536 refusals) taking 8 KiB of free space each: every one is
        written, and the bands' 911 units still fit above 16 MiB. At a floor of 40 MiB about the 640th was refused."""
        tenant, pre = self.start(), self.start(stream="preauth")
        level, clock, now = [self.FLOOR - 2 * constants.WHOLE_BUFFER_FLUSH_BYTES], [1000.0], [10**15]

        def tick() -> int:
            now[0] += 16 * 10**9  # past both buckets of 3
            return now[0]

        written = 0
        with mock.patch.object(admission, "_measure", lambda *a: (0, int(level[0]))), \
                mock.patch.object(admission, "_monotonic", lambda: clock[0]), \
                mock.patch("gateway.spool.security._now_ns", tick):
            for s, tenant_id in ((tenant, "t1"), (pre, "")):
                for i in range(constants.SECURITY_RESERVE_UNITS[s.stream]):
                    clock[0] += 1.1  # a fresh reading each time
                    written += s.record_security_refusal(
                        f"s{i:05}", tenant_id, "cross_tenant_refused", {"named_tenant_id": "t2"}, lambda c: None,
                        peer=f"10.0.{i // 250}.{i % 250}")
                    level[0] -= constants.UNIT_BYTES
        self.assertEqual(written, 1_024 + 512)
        self.assertGreaterEqual(level[0] - self.LOW, (655 + 256) * constants.UNIT_BYTES)

    def test_the_flush_goes_on_between_the_floor_and_64_mib_and_path_r_signals(self) -> None:
        s = self.start()
        self.assertIs(self.put(s, "a1"), True)
        with self.reading(s, 64 * MIB - 1):
            self.assertEqual(s.flush_batch(), 1)
            self.assertEqual(s.guard_refusal, "volume_floor")  # path R refuses, and says so
            self.assertIn(("guard_refusing", "tenant: volume_floor"), s.pages)
            self.counted(s, "volume_floor")
        self.assertEqual(self.ids(), ["a1"])

    def test_just_below_the_floor_the_batch_stays_and_at_it_it_goes(self) -> None:
        s = self.start()
        self.assertIs(self.put(s, "a1"), True)
        with self.reading(s, self.FLOOR - 1), self.assertRaises(SpoolFull) as caught:
            s.flush_batch()
        self.assertIn("volume_floor", str(caught.exception))  # the page names it (`buffer_flush_failing`)
        self.assertEqual((len(s._ledger.buffer), s.state, s.guard_refusal), (1, "serving", "volume_floor"))
        with self.reading(s, self.FLOOR):
            self.assertEqual(s.flush_batch(), 1)

    def test_below_the_flush_floor_a_security_refusal_and_the_counts_are_written(self) -> None:
        s = self.start()
        self.assertIs(self.put(s, "a1"), True)
        sent: list = []
        with self.reading(s, 16 * MIB):
            self.assertRaises(SpoolFull, s.flush_batch)
            self.assertIs(s.record_security_refusal("s1", "t1", "cross_tenant_refused", {"named_tenant_id": "t2"},
                                                    sent.append, peer="10.0.0.1"), True)
            s.write_aggregate("t1", base.TS, base.TS, {"R": {"volume_floor": 1}})
        self.assertEqual(sent, ["cross_tenant_refused"])
        rows = [r[0] for r in sqlite3.connect(self.db).execute("SELECT audit_class FROM records ORDER BY seq")]
        self.assertEqual(rows, ["security", "band"])  # the refusal and the count; the ordinary record waits
        self.assertEqual(len(s._ledger.buffer), 1)

    def test_a_running_flush_at_the_floor_less_1_is_refused_in_both_files(self) -> None:
        """Also once `close()` has begun but before its first counts are tried (the flusher's TX9 then running)."""
        for stream in ("tenant", "preauth"):
            s = self.start(stream=stream)
            self.assertIs(self.put(s, "a1", "t1" if stream == "tenant" else ""), True)
            for stopping in (False, True):
                s._stopping = stopping
                with self.reading(s, self.FLOOR - 1), self.assertRaises(SpoolFull):
                    s.flush_batch()
            s._stopping = False
            self.assertEqual(len(s._ledger.buffer), 1, stream)

    def test_a_tenant_close_at_the_floor_less_1_flushes_to_its_own_file_and_the_next_start_works(self) -> None:
        s = self.start()
        for audit_id in ("a1", "a2", "a3"):
            self.assertIs(self.put(s, audit_id), True)
        with self.reading(s, self.FLOOR - 1):
            s.close()
        self.assertEqual(self.ids(), ["a1", "a2", "a3"])
        self.assertFalse(os.path.exists(os.path.join(self.dir, constants.LATE_FILE_NAME)))
        self.assertNotIn("late_rows_written", [event for event, _ in s.pages])
        self.assertEqual(self.start().state, "serving")

    def close_below_the_floor(self, s: SpoolFile, free: int) -> list[float]:
        now, tries, flush = [5000.0], [], s.flush_batch

        def tried():
            tries.append(now[0])
            return flush()

        with self.reading(s, free), mock.patch.object(buffer, "_monotonic", lambda: now[0]), \
                mock.patch.object(buffer, "_sleep", lambda seconds: now.__setitem__(0, now[0] + seconds)), \
                mock.patch.object(s, "flush_batch", tried):
            s.close()
        self.assertGreater(len(tries), 3)  # retried, the delay doubling up to 5 s
        self.assertEqual((tries[0], max(tries) < 5030.0, now[0] >= 5030.0), (5000.0, True, True))
        return tries

    def test_a_tenant_close_below_16_mib_retries_for_30_s_then_writes_the_records_late(self) -> None:
        """A close while the close floor of 16 MiB refuses every flush: TX9 is tried again until the 30 s of 7.2 end
        (the test's clock; nothing sleeps), then TX10 writes the records to the late file, which no floor guards; none
        is lost. The next start then finds the late file and fails closed (`late_file_present`, 7.4), as before."""
        s = self.start()
        for audit_id in ("a1", "a2", "a3"):
            self.assertIs(self.put(s, audit_id), True)
        self.close_below_the_floor(s, self.LOW - 1)
        self.assertEqual(self.ids(), [])  # none reached the tenant file
        late = sqlite3.connect(os.path.join(self.dir, constants.LATE_FILE_NAME))
        self.addCleanup(late.close)
        self.assertEqual(sorted(r[0] for r in late.execute("SELECT audit_id FROM late")), ["a1", "a2", "a3"])
        events = [event for event, _ in s.pages]
        self.assertIn("late_rows_written", events)
        self.assertNotIn("buffered_records_lost", events)

    def test_a_preauth_close_below_the_floor_flushes_down_to_16(self) -> None:
        """TX10 never takes `preauth` records; at `close()` this file too flushes down to 16 MiB: nothing is lost."""
        p = self.start(stream="preauth")
        p.flush_batch()  # the guard's first reading
        for audit_id in ("p1", "p2"):
            self.assertIs(self.put(p, audit_id, ""), True)
        with self.reading(p, self.FLOOR - 1):
            self.assertRaises(SpoolFull, p.flush_batch)  # while serving, the new floor holds
            p.close()
        self.assertEqual(self.ids("preauth"), ["p1", "p2"])
        self.assertNotIn("buffered_records_lost", [event for event, _ in p.pages])
        self.assertFalse(os.path.exists(os.path.join(self.dir, constants.LATE_FILE_NAME)))

    def closing(self, s: SpoolFile, free: int, after=None, first=None):
        """`close()` with the guard reading `free`; after each flush `after(s)` may change the reading, and `first`
        wraps the drain's first `write_aggregates` call. The clocks are the test's: nothing sleeps."""
        level, clock, now = [free], [1000.0], [5000.0]
        flush, aggregates, calls = s.flush_batch, s.write_aggregates, []

        def flushed():
            n = flush()
            if after is not None:
                after(s, level, clock)
            return n

        def counted():
            calls.append(now[0])
            return first(aggregates, now) if first is not None and len(calls) == 1 else aggregates()

        s._guard._read_at = None
        with mock.patch.object(admission, "_measure", lambda *a: (0, level[0])), \
                mock.patch.object(admission, "_monotonic", lambda: clock[0]), \
                mock.patch.object(buffer, "_monotonic", lambda: now[0]), \
                mock.patch.object(buffer, "_sleep", lambda seconds: now.__setitem__(0, now[0] + seconds)), \
                mock.patch.object(s, "flush_batch", flushed), mock.patch.object(s, "write_aggregates", counted):
            s.close()
        return calls

    @staticmethod
    def used_the_room(s: SpoolFile, level: list, clock: list) -> None:
        level[0], clock[0] = 16 * MIB - 1, clock[0] + 1.1  # the flush took the room; the reading is measured again

    def test_the_counts_go_first_at_close_so_a_whole_buffer_leaves_them_room(self) -> None:
        """Both files: the flush is admitted just above 16 MiB on one reading and leaves less than 16 MiB; the counts
        were written before it, so none is lost (before Q-915's close rule they came after and were refused)."""
        for stream in ("tenant", "preauth"):
            tenant = "t1" if stream == "tenant" else ""
            s = self.start(stream=stream)
            for audit_id in ("a1", "a2"):
                self.assertIs(self.put(s, audit_id, tenant), True)
            s._ledger.count(tenant, "R", "buffer_full")
            self.closing(s, 16 * MIB + 1, after=self.used_the_room)
            self.assertEqual([b["counts"] for b in self.aggregates(stream)], [{"R": {"buffer_full": 1}}], stream)
            self.assertNotIn("refusal_counts_lost", [event for event, _ in s.pages], stream)
            self.assertEqual([i for i in self.ids(stream) if i], ["a1", "a2"], stream)

    def test_a_count_from_the_flush_is_written_by_the_second_round_and_none_twice(self) -> None:
        s = self.start()
        self.assertIs(self.put(s, "a1"), True)
        s._ledger.count("t1", "R", "buffer_full")

        def during(s: SpoolFile, level: list, clock: list) -> None:
            if not s._ledger.refused[("t1", "R", "stopping")]:
                self.assertIs(self.put(s, "late"), False)  # `close()` has begun: counted, never buffered

        self.closing(s, self.FLOOR, after=during)
        rows = [b["counts"] for b in self.aggregates()]
        self.assertEqual(rows, [{"R": {"buffer_full": 1}}, {"R": {"stopping": 1}}])
        self.assertEqual(sum(n for row in rows for reasons in row.values() for n in reasons.values()),
                         sum(s.refusal_counts().values()))
        self.assertNotIn("refusal_counts_lost", [event for event, _ in s.pages])

    def test_a_refused_first_count_round_still_flushes_and_the_counts_follow(self) -> None:
        s = self.start()
        self.assertIs(self.put(s, "a1"), True)
        s._ledger.count("t1", "R", "buffer_full")
        real, refused = s._write_aggregate, []

        def once(*a, **kw):
            if not refused:
                refused.append(True)
                raise SpoolFull("tx4: volume_floor")
            return real(*a, **kw)

        with mock.patch.object(s, "_write_aggregate", once):
            self.closing(s, self.FLOOR)
        self.assertEqual((refused, [b["counts"] for b in self.aggregates()]), ([True], [{"R": {"buffer_full": 1}}]))
        self.assertEqual([i for i in self.ids() if i], ["a1"])
        self.assertNotIn("refusal_counts_lost", [event for event, _ in s.pages])

    def test_an_error_in_the_first_count_round_still_flushes_counts_and_closes(self) -> None:
        s = self.start()
        self.assertIs(self.put(s, "a1"), True)
        s._ledger.count("t1", "R", "buffer_full")

        def broken(aggregates, now):
            raise RuntimeError("unexpected")

        self.closing(s, self.FLOOR, first=broken)
        self.assertEqual([b["counts"] for b in self.aggregates()], [{"R": {"buffer_full": 1}}])
        self.assertEqual([i for i in self.ids() if i], ["a1"])
        self.assertEqual(s.state, "closed")

    def test_slow_first_counts_still_leave_the_flush_25_s(self) -> None:
        s = self.start()
        self.assertIs(self.put(s, "a1"), True)
        tries, flush = [], s.flush_batch
        clock = []

        def slow(aggregates, now):
            now[0] += 20.0  # the first TX4 round took 20 s of the 30
            clock.append(now)
            return aggregates()

        def tried():
            tries.append(clock[0][0] if clock else 0.0)
            return flush()

        with mock.patch.object(s, "flush_batch", tried):
            self.closing(s, self.LOW - 1, first=slow)
        self.assertGreater(max(tries), 5000.0 + 35.0)  # 25 s after the counts, not 30 s after `close()` began

    def test_a_security_refusal_during_close_is_recorded_with_room_and_else_sent_counted_and_paged(self) -> None:
        """README condition 5 asks the wiring to stop the listener first; if one still comes, nothing is silent."""
        s = self.start()
        self.assertIs(self.put(s, "a1"), True)
        sent: list = []
        answers: list = []

        def during(s: SpoolFile, level: list, clock: list) -> None:
            if answers:
                return
            answers.append(s.record_security_refusal("s1", "t1", "cross_tenant_refused", {"named_tenant_id": "t2"},
                                                     sent.append, peer="10.0.0.1"))
            self.used_the_room(s, level, clock)
            answers.append(s.record_security_refusal("s2", "t1", "cross_tenant_refused", {"named_tenant_id": "t2"},
                                                     sent.append, peer="10.0.0.1"))

        self.closing(s, 20 * MIB, after=during)
        events = [event for event, _ in s.pages]
        self.assertEqual((answers, sent), ([True, False], ["cross_tenant_refused"] * 2))
        self.assertIn("security_refusal_unrecorded", events)
        self.assertIn("refusal_counts_lost", events)  # its count found no room either: paged, never silent
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        self.assertEqual([r[0] for r in conn.execute("SELECT audit_id FROM records WHERE audit_class = 'security'")],
                         ["s1"])

    def test_the_two_file_close_worst_case_of_readme_15(self) -> None:
        """L1 of the read of #1191, README 15's worst case on one volume: free space at 17 MiB, both files holding
        records, each flush taking 10 MiB. `preauth` closes first and flushes down to 16 MiB: nothing of it is lost.
        `tenant` then finds 7 MiB: both its count rounds are refused, so its counts, a security-refusal count among
        them, are paged `refusal_counts_lost`; its flush meets the close floor, its records go to the late file, and
        its next start fails closed (`late_file_present`)."""
        pre, tenant = self.start(stream="preauth"), self.start()
        for audit_id in ("p1", "p2"):
            self.assertIs(self.put(pre, audit_id, ""), True)
        for audit_id in ("a1", "a2", "a3"):
            self.assertIs(self.put(tenant, audit_id), True)
        tenant._ledger.count("t1", "R", "buffer_full")
        tenant._ledger.count("", "S", "file_rate")
        level, clock, now = [17 * MIB], [1000.0], [5000.0]
        pre._guard._read_at = tenant._guard._read_at = None

        def flushing(s: SpoolFile):
            flush = s.flush_batch

            def flushed():
                clock[0] += 1.1  # every attempt measures again
                n = flush()
                level[0] -= 10 * MIB if n else 0
                return n
            return mock.patch.object(s, "flush_batch", flushed)

        with mock.patch.object(admission, "_measure", lambda *a: (0, level[0])), \
                mock.patch.object(admission, "_monotonic", lambda: clock[0]), \
                mock.patch.object(buffer, "_monotonic", lambda: now[0]), \
                mock.patch.object(buffer, "_sleep", lambda seconds: now.__setitem__(0, now[0] + seconds)), \
                flushing(pre), flushing(tenant):
            pre.close()
            tenant.close()
        self.assertEqual([i for i in self.ids("preauth") if i], ["p1", "p2"])
        self.assertNotIn("buffered_records_lost", [event for event, _ in pre.pages])
        self.assertEqual([i for i in self.ids() if i], [])
        late = sqlite3.connect(os.path.join(self.dir, constants.LATE_FILE_NAME))
        self.addCleanup(late.close)
        self.assertEqual(sorted(r[0] for r in late.execute("SELECT audit_id FROM late")), ["a1", "a2", "a3"])
        lost = [text for event, text in tenant.pages if event == "refusal_counts_lost"]
        self.assertEqual(lost, ["tenant: 6 refusals are in no aggregate"])
        self.assertEqual(tenant.refusal_counts(), {  # the two refused rounds add their own `volume_floor` counts
            ("t1", "R", "buffer_full"): 1, ("", "S", "file_rate"): 1, ("", "G", "volume_floor"): 2,
            ("t1", "G", "volume_floor"): 2})
        self.assertEqual(self.aggregates(), [])
        again = self.start()
        self.assertEqual((again.state, again.reason), ("failed_closed", "late_file_present"))

    def close_with_unforwarded_rows(self, rows: int) -> tuple[int, list]:
        """`close()` of a file holding `rows` unforwarded count rows of `t1`, one count waiting and one more coming
        up during the flush; returns the rows of `t1` then and the pages."""
        s = self.start()
        for _ in range(rows):
            s.write_aggregate("t1", base.TS, base.TS, {"R": {"buffer_full": 1}})
        self.assertIs(self.put(s, "a1"), True)
        s._ledger.count("t1", "R", "buffer_full")

        def during(s: SpoolFile, level: list, clock: list) -> None:
            if not s._ledger.refused[("t1", "R", "stopping")]:
                self.assertIs(self.put(s, "late"), False)  # `close()` has begun: counted, never buffered

        self.closing(s, self.FLOOR, after=during)
        self.assertEqual([i for i in self.ids() if i], ["a1"])
        return len([b for b in self.aggregates() if b["tenant_id"] == "t1"]), [event for event, _ in s.pages]

    def test_with_aggregate_cap_one_short_the_second_round_row_is_refused_and_paged(self) -> None:
        """L1 of the read of #1191, README 15: with 7 unforwarded rows for a company (`AGGREGATE_CAP` 8), the first
        round at `close()` writes the 8th; the count that came up during the flush needs a 9th, which is refused, and
        it is paged as lost."""
        self.assertEqual(constants.AGGREGATE_CAP["tenant"], 8)
        rows, events = self.close_with_unforwarded_rows(7)
        self.assertEqual(rows, 8)
        self.assertIn("refusal_counts_lost", events)

    def test_with_two_rows_free_both_count_rounds_are_written(self) -> None:
        rows, events = self.close_with_unforwarded_rows(6)
        self.assertEqual(rows, 8)
        self.assertNotIn("refusal_counts_lost", events)

    def test_a_stopped_file_sends_its_counts_once_at_close(self) -> None:
        """The first counts are tried only in a serving file: a stopped `preauth` file sends one state event."""
        told: list = []
        p = self.start(stream="preauth", platform_stream=lambda event, fields: told.append(event))
        self.assertIs(self.put(p, "p1", ""), True)
        p.fail_closed("from_plt_032")  # its buffered record is folded into the counters (4.1)
        p.close()
        self.assertEqual(told, ["preauth_counts"])

    def test_both_files_flushing_their_whole_buffers_on_one_reading_leave_the_reserve_above_16_mib(self) -> None:
        """The sum of 5.3, measured on real files: both files' whole buffers of the largest records (1,024 each, the
        `tenant` one over six tenants as the 204 share needs), flushed on one reading just at the floor, grow the main
        files and `-wal`s together by about 18.7 MiB. Then the whole security reserve of both files (1,536 refusals of
        about 3,700 bytes, real TX12s) grows them by about 5.7 MiB more; with the bands by the unit model, all of it
        fits between the floor and `M_lo`. Red at a floor of 40 MiB."""
        tenant, pre = self.start(), self.start(stream="preauth")
        for s in (tenant, pre):
            s.flush_batch()
        pads = {"tenant": "p" * 3_580, "preauth": "p" * 3_735}  # the largest a buffered body can be
        files = [self.db + suffix for suffix in ("", "-wal")] + [self.db.replace("tenant", "preauth") + suffix
                                                                  for suffix in ("", "-wal")]
        size = lambda: sum(os.path.getsize(f) for f in files if os.path.exists(f))  # noqa: E731
        for i in range(constants.BUFFER_RECORDS):
            fields = {**FIELDS, "path_normalisation": pads["tenant"]}
            self.assertIs(tenant.buffer_record(f"a{i:05}", f"t{i % 6}", fields, OK), True)
            self.assertIs(pre.buffer_record(f"p{i:05}", "", {**ROUTE, "path_normalisation": pads["preauth"]}, OK), True)
        before = size()
        for s in (tenant, pre):
            with self.reading(s, self.FLOOR):
                while s._ledger.buffer:
                    self.assertGreater(s.flush_batch(), 0)
        grown = size() - before
        for path in (self.db, self.db.replace("tenant", "preauth")):
            conn = sqlite3.connect(path)
            self.addCleanup(conn.close)
            ((n, shortest, longest),) = conn.execute(
                "SELECT count(*), min(length(body)), max(length(body)) FROM records WHERE audit_class = 'ordinary'")
            self.assertEqual(n, constants.BUFFER_RECORDS)
            self.assertGreater(shortest, 4_000)  # the largest records (a buffered body keeps room for its seq)
            self.assertLessEqual(longest, constants.BODY_MAX_BYTES)
        self.assertEqual((tenant.refusal_counts(), pre.refusal_counts()), ({}, {}))
        self.assertLess(grown + self.RESERVE, self.FLOOR - self.LOW, grown / MIB)  # by the unit model
        before, now = size(), [10**15]

        def tick() -> int:
            now[0] += 16 * 10**9  # past both buckets of 3
            return now[0]

        with mock.patch("gateway.spool.security._now_ns", tick):
            for s, tenant_id in ((tenant, "t1"), (pre, "")):
                with self.reading(s, self.FLOOR - grown):
                    for i in range(constants.SECURITY_RESERVE_UNITS[s.stream]):
                        fields = {**ROUTE, "path_normalisation": "q" * 3_400}
                        fields.update({"token_id": f"k{i}"} if tenant_id else {})
                        self.assertIs(s.record_security_refusal(
                            f"s{i:05}", tenant_id, "cross_tenant_refused", fields, lambda c: None,
                            peer=f"10.0.{i // 250}.{i % 250}"), True)
        reserve = size() - before
        for path in (self.db, self.db.replace("tenant", "preauth")):
            conn = sqlite3.connect(path)
            self.addCleanup(conn.close)
            ((shortest,),) = conn.execute("SELECT min(length(body)) FROM records WHERE audit_class = 'security'")
            self.assertGreater(shortest, 3_600)
        bands = (constants.BAND_UNITS["tenant"] + constants.BAND_UNITS["preauth"]) * constants.UNIT_BYTES
        self.assertLess(grown + reserve + bands, self.FLOOR - self.LOW, (grown / MIB, reserve / MIB))


class CheckpointConformance:
    """Q-917 (1) and (2): what any `AuditStore.checkpoint` must do (6.7). A real adapter runs these by subclassing with
    its own `store()` and `report(store, instance_id, stream, wm, head, chains)`, as the fake below does."""

    def store(self):
        raise NotImplementedError

    def report(self, store, instance_id: str, stream: str, wm: int, head: int, chains: dict[int, bytes]) -> None:
        raise NotImplementedError

    def test_none_until_the_first_report(self) -> None:
        store = self.store()
        for stream in ("tenant", "preauth"):
            self.assertIsNone(store.checkpoint(INSTANCE, stream))

    def test_the_shape_of_6_7(self) -> None:
        store, chains = self.store(), {0: ZERO, 1: b"\x01" * 32, 2: b"\x02" * 32}
        self.report(store, INSTANCE, "tenant", 1, 2, chains)
        answer = store.checkpoint(INSTANCE, "tenant")
        self.assertIsInstance(answer, StoreCheckpoint)
        self.assertEqual((answer.instance_id, answer.stream), (INSTANCE, "tenant"))
        self.assertTrue(all(type(n) is int for n in (answer.wm_seq, answer.head_seq)))
        self.assertTrue(all(type(c) is bytes and len(c) == 32 for c in (answer.wm_chain, answer.head_chain)))
        self.assertLessEqual(answer.wm_seq, answer.head_seq)
        self.assertIsNone(_shape_fault(answer, INSTANCE, "tenant"))  # it can be read
        self.assertTrue(_sound(answer))  # and its values are possible (#1178 C: `_shape_fault` judges types only)
        self.assertIsNone(store.checkpoint(INSTANCE, "preauth"))  # never another stream's
        self.assertIsNone(store.checkpoint("gw-test-2", "tenant"))  # nor another instance's


class ReportingFake:
    """The checkpoint half of 6.7 with the first report modelled: none until then."""

    def __init__(self) -> None:
        self.reports: dict[tuple[str, str], StoreCheckpoint] = {}

    def checkpoint(self, instance_id: str, stream: str):
        return self.reports.get((instance_id, stream))


class FakeConformanceTests(CheckpointConformance, unittest.TestCase):
    def store(self):
        return ReportingFake()

    def report(self, store, instance_id, stream, wm, head, chains) -> None:
        store.reports[(instance_id, stream)] = StoreCheckpoint(wm, chains[wm], head, chains[head], instance_id, stream)


class GarbledAnswerTests(b4.Case):
    """Q-917 (3) (b): an answer that cannot be read counts as no answer; one naming another gateway, or one that can be
    read but holds impossible values (#1178 C), still stops."""

    def assert_waiting(self, s: SpoolFile) -> None:
        self.assertEqual((s.writes_ready, s.stop_reasons(), s.waiting_store, s.store_compared, s.may_forward),
                         (True, (), True, False, False))  # nothing is forwarded, acknowledged or pruned
        self.assertFalse(os.path.exists(s.path + ".wt_stopped.store_mismatch"))

    def test_asked_again_paged_once_then_a_good_answer_passes(self) -> None:
        c = self.file_of(2)
        good = at(0, ZERO, 2, c[2])
        answers = iter([dataclasses.replace(good, head_seq=1.0), dataclasses.replace(good, instance_id=None), good])
        fake = b4.FakeAuditStore()
        fake.answer = lambda: next(answers)
        s = self.start(store=fake)
        self.assert_waiting(s)
        self.retry(ends=False)  # names missing: no answer again, paged once only
        self.assert_waiting(s)
        self.assertEqual([p for p in s.pages if p[0] == "store_answer_unusable"],
                         [("store_answer_unusable", "tenant: store_answer_malformed")])
        self.assertEqual(s._store_failure, "store_answer_malformed")  # what the 60 s and 300 s pages name
        self.retry(ends=True)
        self.assertEqual((s.store_compared, s.writes_ready, s.stop_reasons()), (True, True, ()))

    def test_a_head_below_the_watermark_stops(self) -> None:
        """#1178 C: it can be read, so it is not a garbled answer: it stops write-through as on `main`."""
        c = self.file_of(3)
        fake = b4.FakeAuditStore()
        fake.answer = lambda: at(3, c[3], 2, c[2])
        self.assert_mismatch(self.start(store=fake), "store_checkpoint_malformed")

    def test_another_gateway_still_stops_whatever_else_it_holds(self) -> None:
        """Open in Q-917: a name of another instance or stream keeps stopping the file, as before."""
        self.file_of(1)
        fake = b4.FakeAuditStore()
        fake.answer = lambda: at(0, ZERO, 1, bytes(31), instance="gw-test-2")
        self.assert_mismatch(self.start(store=fake), "store_answer_for_another_instance_or_stream")

    def test_a_new_file_with_a_garbled_answer_gets_no_stop(self) -> None:
        """Section 1 (F9) stops a new file on any answer; a garbled one is none, so the next answer decides."""
        answers = iter(["x", None])
        fake = b4.FakeAuditStore()
        fake.answer = lambda: next(answers)
        s = self.start(store=fake)
        self.assert_waiting(s)
        self.retry(ends=True)
        self.assertEqual((s.store_compared, s.stop_reasons()), (True, ()))


if __name__ == "__main__":
    unittest.main()
