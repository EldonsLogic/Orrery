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
    """Q-915: TX9 stops at its own floor of 40 MiB free (the partner's "A" of 2026-12-30 to "ordinary entries stop
    earlier"); (P) our reading: the 16 MiB of `M_lo` stay for security refusals and the counts (a failed sign-in is
    ordinary and stops at 40 MiB too); path R keeps 64 MiB and its signal
    (README condition 10). (P) Once `close()` has begun, the `preauth` file flushes down to 16 MiB, as before."""

    FLOOR = constants.VOLUME_FLOOR_BYTES["TX9"]

    def reading(self, s: SpoolFile, free: int):
        s._guard._read_at = None
        return mock.patch.object(admission, "_measure", return_value=(0, free))

    def test_the_floors(self) -> None:
        floors = constants.VOLUME_FLOOR_BYTES
        self.assertEqual((floors["TX9"], floors["R"], floors["S"], floors["X"], floors["G"], floors["K"],
                          floors[constants.PREAUTH_CLOSE_FLOOR_KEY]), (40 * MIB, 64 * MIB) + (16 * MIB,) * 5)

    def test_the_flush_goes_on_between_40_and_64_mib_and_path_r_signals(self) -> None:
        s = self.start()
        self.assertIs(self.put(s, "a1"), True)
        with self.reading(s, 64 * MIB - 1):
            self.assertEqual(s.flush_batch(), 1)
            self.assertEqual(s.guard_refusal, "volume_floor")  # path R refuses, and says so
            self.assertIn(("guard_refusing", "tenant: volume_floor"), s.pages)
            self.counted(s, "volume_floor")
        self.assertEqual(self.ids(), ["a1"])

    def test_just_below_40_mib_the_batch_stays_and_at_40_it_goes(self) -> None:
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

    def close_below_the_floor(self, s: SpoolFile) -> list[float]:
        now, tries, flush = [5000.0], [], s.flush_batch

        def tried():
            tries.append(now[0])
            return flush()

        with self.reading(s, self.FLOOR - 1), mock.patch.object(buffer, "_monotonic", lambda: now[0]), \
                mock.patch.object(buffer, "_sleep", lambda seconds: now.__setitem__(0, now[0] + seconds)), \
                mock.patch.object(s, "flush_batch", tried):
            s.close()
        self.assertGreater(len(tries), 3)  # retried, the delay doubling up to 5 s
        self.assertEqual((tries[0], max(tries) < 5030.0, now[0] >= 5030.0), (5000.0, True, True))
        return tries

    def test_a_tenant_close_below_40_mib_retries_for_30_s_then_writes_the_records_late(self) -> None:
        """A close while the TX9 floor refuses every flush: TX9 is tried again until the 30 s of 7.2 end (the test's
        clock; nothing sleeps), then TX10 writes the records to the late file, which no floor guards; none is lost.
        The cost: the next start finds the late file and fails closed (`late_file_present`, 7.4)."""
        s = self.start()
        for audit_id in ("a1", "a2", "a3"):
            self.assertIs(self.put(s, audit_id), True)
        self.close_below_the_floor(s)
        self.assertEqual(self.ids(), [])  # none reached the tenant file
        late = sqlite3.connect(os.path.join(self.dir, constants.LATE_FILE_NAME))
        self.addCleanup(late.close)
        self.assertEqual(sorted(r[0] for r in late.execute("SELECT audit_id FROM late")), ["a1", "a2", "a3"])
        events = [event for event, _ in s.pages]
        self.assertIn("late_rows_written", events)
        self.assertNotIn("buffered_records_lost", events)

    def test_a_preauth_close_below_40_mib_flushes_down_to_16(self) -> None:
        """(P) TX10 never takes `preauth` records, so at `close()` that file keeps the old floor: nothing is lost."""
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

    def test_both_files_flushing_their_whole_buffers_on_one_reading_leave_16_mib(self) -> None:
        """The sum of 5.3, measured on real files: both files' whole buffers of the largest records (1,024 each, the
        `tenant` one over six tenants as the 204 share needs), flushed on one reading just at the floor, grow the main
        files and `-wal`s together by less than the 24 MiB between the floor and `M_lo`."""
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
        self.assertLess(grown, self.FLOOR - 16 * MIB, grown / MIB)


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
