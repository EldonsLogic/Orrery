"""PLT-028: fix round 1 of #1178 (the answers to Q-913 to Q-917), findings L1, L3, L4 and L5 of the first read.

L1: an ordinary record whose texts do not fit is still written, with the #825 M2 placeholder as TX12 does (route texts
first, then identity texts); it is counted and paged as Q-914 (b) says. L3: the flusher also wakes when one tenant holds 153 of its 204 places. L4: a name
of another gateway as text stops, whatever the other name is. L5: the two mutants that survived.

Real files on disk, fake stores; clocks are patched, nothing sleeps.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b4 as b4  # noqa: E402
import test_plt_028_audit_spool_slice6 as s6  # noqa: E402

from gateway.spool import RecordRefused, SpoolFile, SpoolNotServing  # noqa: E402
from gateway.spool import admission, buffer, constants  # noqa: E402
from gateway.spool.store import _shape_fault  # noqa: E402

ZERO, INSTANCE, at = b4.ZERO, base.INSTANCE, b4.at
FIELDS, OK, ROUTE = base.INTENT_FIELDS, {"status": 200}, slice2a.ROUTE
BAD, BIG = constants.MALFORMED_PLACEHOLDER, "x" * 5_000
WAIT = 30  # a bound for a broken build only: every wait below ends on an event


def told(stream: str) -> tuple[str, str]:
    return ("ordinary_record_too_large",
            f"{stream}: an ordinary record came out over 4,096 bytes: it was written with its longest texts as {BAD}, "
            "or only counted")


class FittedRecordTests(b4.Case):
    """L1: the longest route text becomes the placeholder until the body fits; the record is written."""

    def fields(self, s: SpoolFile) -> dict:
        return dict(FIELDS if s.stream == "tenant" else ROUTE)

    def pages(self, s: SpoolFile) -> list:
        return [p for p in s.pages if p[0] == "ordinary_record_too_large"]

    def test_each_route_text_is_written_as_the_placeholder(self) -> None:
        for s in (self.start(), self.preauth()):
            for i, name in enumerate(("method", "route", "path_normalisation")):
                with self.subTest(stream=s.stream, field=name):
                    self.assertIs(s.buffer_record(f"a{i}", "t1", {**self.fields(s), name: BIG}, OK), True)
            self.assertEqual(s.flush_batch(), 3)
            db = self.db.replace("tenant", s.stream)
            bodies = [self.body(i + 1, db) for i in range(3)]
            self.assertEqual([b[n] for b, n in zip(bodies, ("method", "route", "path_normalisation"))], [BAD] * 3)
            self.assertEqual(bodies[0]["route"], self.fields(s)["route"])  # only the text that was too long
            self.assertEqual(s.refusal_counts(), {("t1", "R", "body_too_large"): 3})  # counted as Q-914 (b) says
            self.assertEqual(self.pages(s), [told(s.stream)])  # once a minute; nothing of the caller's text

    def test_the_longest_text_goes_first_and_only_as_many_as_needed(self) -> None:
        s = self.start()
        self.assertIs(s.buffer_record("a1", "t1", {**FIELDS, "route": "r" * 3_000, "method": "m" * 2_000}, OK), True)
        s.flush_batch()
        body = self.body(1)
        self.assertEqual((body["route"], body["method"]), (BAD, "m" * 2_000))

    def test_route_texts_go_before_identity_texts(self) -> None:
        """The identity fields are the caller's, verified (`tenant` only): a requester's long route text always goes
        first, so it cannot push them out; then an identity text is replaced too, and the record written."""
        s = self.start()
        self.assertIs(s.buffer_record("a1", "t1", {**FIELDS, "route": "r" * 2_000, "memberRef": "m" * 3_000}, OK),
                      True)
        self.assertIs(s.buffer_record("a2", "t1", {**FIELDS, "memberRef": BIG, "realm": "q" * 3_000}, OK), True)
        s.flush_batch()
        self.assertEqual((self.body(1)["route"], self.body(1)["memberRef"]), (BAD, "m" * 3_000))
        # every route text longer than the placeholder goes first; then only the identity text that is needed
        self.assertEqual((self.body(2)["memberRef"], self.body(2)["realm"], self.body(2)["route"]),
                         (BAD, "q" * 3_000, BAD))
        self.assertEqual(s.refusal_counts(), {("t1", "R", "body_too_large"): 2})

    def test_no_page_before_the_state_the_id_and_the_stopping_check(self) -> None:
        s = self.start()
        self.assertIs(self.put(s, "used"), True)
        with self.assertRaises(RecordRefused):
            s.buffer_record("used", "t1", {**FIELDS, "route": BIG}, OK)
        s._stop_flusher_and_drain()
        self.assertIs(s.buffer_record("late", "t1", {**FIELDS, "route": BIG}, OK), False)
        self.assertEqual(s.refusal_counts()[("t1", "R", "stopping")], 1)
        s.close()
        s = self.start()
        s.fail_closed("from_plt_032")
        with self.assertRaises(SpoolNotServing):
            s.buffer_record("big", "t1", {**FIELDS, "route": BIG}, OK)
        self.assertEqual(self.pages(s), [])

    def test_a_fitted_record_meets_the_limits_as_any_record(self) -> None:
        """Over a limit it is counted once, under that limit, and still pages."""
        s = self.start()
        for i in range(constants.BUFFER_TENANT_RECORDS):
            self.assertIs(self.put(s, f"a{i}"), True)
        self.assertIs(s.buffer_record("big", "t1", {**FIELDS, "route": BIG}, OK), False)
        self.assertEqual(s.refusal_counts(), {("t1", "R", "buffer_full"): 1})
        self.assertEqual(self.pages(s), [told("tenant")])

    def test_a_lone_surrogate_is_still_refused(self) -> None:
        """Only a body over 4,096 bytes is fitted; text that is not UTF-8 raises as before (outside L1)."""
        s = self.start()
        with self.assertRaises(RecordRefused):
            s.buffer_record("a1", "t1", {**FIELDS, "method": "\ud800"}, OK)


class UnfittedRecordTests(b4.Case):
    """L1 and L5: what no placeholder can fix (`role_ids`, an identity text, a huge number) is counted and paged, judged
    before the limits."""

    def test_judged_before_the_limits_so_every_such_record_pages(self) -> None:
        s = self.start()
        for i in range(constants.BUFFER_TENANT_RECORDS):
            self.assertIs(self.put(s, f"a{i}"), True)
        self.assertIs(s.buffer_record("big", "t1", {**FIELDS, "role_ids": [BIG]}, OK), False)
        self.assertEqual(s.refusal_counts(), {("t1", "R", "body_too_large"): 1})
        self.assertEqual([p for p in s.pages if p[0] == "ordinary_record_too_large"], [told("tenant")])


class SigninTooLargeTests(s6.Case):
    def test_an_unfitted_sign_in_is_served_and_its_id_is_used(self) -> None:
        tenant, p = self.pair()
        form = {**s6.FORM, "request_bytes": 10**4_200}  # a number: no placeholder fits
        self.assertIs(p.record_signin("big", "t1", form, s6.DENIED, s6.SIGNIN), True)
        self.assertEqual(self.counts(p), {"body_too_large": 1})
        self.assertNotIn("big", p._ledger.issued)
        with self.assertRaises(RecordRefused):
            p.record_signin("big", "t1", form, s6.DENIED, s6.SIGNIN)

    def test_a_fitted_sign_in_is_buffered(self) -> None:
        tenant, p = self.pair()
        self.assertIs(self.signin(p, {**s6.FORM, "method": BIG}), True)
        self.assertEqual((self.counts(p), len(p._ledger.buffer)), ({"body_too_large": 1}, 1))

    def test_a_fitted_sign_in_over_a_limit_gets_429_as_a_normal_one(self) -> None:
        """#1178 A (Eldon's side, PR #950 comment 8206294982, point A): outside the window it gets the 429 a normal sign-in gets,
        counted under the limit, and still pages; inside the window it is served as a normal one."""
        tenant, p = self.pair()
        self.fill(p)
        self.assertIs(self.signin(p), False)  # the window is closed: an ordinary sign-in gets 429
        self.assertIs(p.record_signin("big", "t1", {**s6.FORM, "method": BIG}, s6.DENIED, s6.SIGNIN), False)
        self.assertEqual(self.counts(p), {"buffer_full": 3})
        self.assertIn("big", p._ledger.issued)
        self.assertEqual([p_ for p_ in p.pages if p_[0] == "ordinary_record_too_large"], [told("preauth")])
        self.now[0] += 30  # no report confirmed for 30 s: the window opens
        self.assertIs(self.signin(p, {**s6.FORM, "method": BIG}), True)
        self.assertEqual(self.counts(p)["preauth_unrecorded"], 1)


class EarlyFlushTests(b4.Case):
    """L3: one tenant can no longer reach 256 waiting records, so 153 of its 204 also end the wait (`tenant` only)."""

    def due(self, s: SpoolFile) -> bool:
        with s._ledger.mutex:
            return s._flush_due()

    def test_153_of_one_tenant_and_nothing_less(self) -> None:
        self.assertEqual(constants.FLUSH_TENANT_RECORDS, 153)
        s, p = self.start(), self.preauth()
        for i in range(152):
            self.put(s, f"a{i}")
            self.put(p, f"a{i}")
        self.put(s, "spread", "t2")
        self.assertEqual((self.due(s), self.due(p)), (False, False))  # 153 waiting, but not of one tenant
        self.put(p, "a152")
        self.assertIs(self.due(p), False)  # `preauth` keeps one shared buffer
        self.put(s, "a152")
        self.assertIs(self.due(s), True)

    def test_the_wait_ends_and_the_flusher_is_woken(self) -> None:
        s = self.start()
        for i in range(152):
            self.put(s, f"a{i}")
        with mock.patch.object(s._ledger.mutex, "wait_for") as wait_for:
            s._flusher_wait(0.4, True)
            s._flusher_wait(0.2, False)
        (backoff, _), (normal, _) = wait_for.call_args_list[0].args, wait_for.call_args_list[1].args
        self.assertEqual((backoff(), normal()), (False, False))
        with mock.patch.object(s._ledger.mutex, "notify_all") as notify:
            self.put(s, "a152")
        notify.assert_called_once_with()
        self.assertEqual((backoff(), normal()), (False, True))

    def test_a_woken_flusher_flushes(self) -> None:
        s = self.start()
        with mock.patch.object(buffer, "FLUSH_INTERVAL_SECONDS", 3_600), \
                mock.patch.object(s, "_marker_wait", lambda: 3_600.0), \
                mock.patch.object(s, "_outcome_wait", lambda: float("inf")):  # only the wake can end the wait
            waits, done = threading.Event(), threading.Event()
            real = s._flusher_wait
            s._flusher_wait = lambda *a: (waits.set(), real(*a))[1]
            s.start_flusher()
            self.assertTrue(waits.wait(WAIT))
            s._hook = lambda p: done.set() if p == "tx9.after_commit" else None
            for i in range(153):
                self.put(s, f"a{i}")
            self.assertTrue(done.wait(WAIT))
        s.close()
        self.assertEqual(len(self.ids()), 153)

    def test_a_kept_outcome_round_flushes_when_one_tenant_is_due(self) -> None:
        """The round that a kept outcome (4.2) ends early flushes too when the batch is due, else keeps TX9's time."""
        for n, flushes in ((152, 0), (153, 1)):
            with self.subTest(records=n):
                s = self.start()
                for i in range(n):
                    self.put(s, f"a{i}")
                rounds = iter([True, False])
                calls: list = []
                with mock.patch.object(s, "_outcome_wait", lambda: 0.0), \
                        mock.patch.object(s, "_flusher_wait", lambda *a: next(rounds)), \
                        mock.patch.object(s, "flush_batch", lambda: calls.append(1) or 0):
                    s._run_flusher()
                self.assertEqual(len(calls), flushes)
                s.close()


class AnotherGatewayTests(b4.Case):
    """L4: each name that is text is judged on its own, before the shape (6.7, still open in Q-917)."""

    def answer(self, instance, stream):
        return dataclasses.replace(at(0, ZERO, 1, bytes(32)), instance_id=instance, stream=stream)

    def started(self, instance, stream) -> SpoolFile:
        self.file_of(1)
        fake = b4.FakeAuditStore()
        fake.answer = lambda: self.answer(instance, stream)
        return self.start(store=fake)

    def test_the_shape_check(self) -> None:
        cases = {("gw-other", None): None, (None, "preauth"): None, ("gw-other", 7): None,  # a mismatch, judged later
                 (INSTANCE, None): "store_answer_malformed", (None, "tenant"): "store_answer_malformed",
                 (None, None): "store_answer_malformed", (INSTANCE, b"tenant"): "store_answer_malformed"}
        for (instance, stream), want in cases.items():
            with self.subTest(instance=instance, stream=stream):
                self.assertEqual(_shape_fault(self.answer(instance, stream), INSTANCE, "tenant"), want)

    def test_another_instance_and_no_stream_stops(self) -> None:
        self.assert_mismatch(self.started("gw-other", None), "store_answer_for_another_instance_or_stream")

    def test_no_instance_and_another_stream_stops(self) -> None:
        self.assert_mismatch(self.started(None, "preauth"), "store_answer_for_another_instance_or_stream")

    def test_another_instance_stops_in_the_retry_too(self) -> None:
        self.file_of(1)
        answers = iter(["x", self.answer("gw-other", None)])
        fake = b4.FakeAuditStore()
        fake.answer = lambda: next(answers)
        s = self.start(store=fake)
        self.assertEqual((s.waiting_store, s.store_compared, s.stop_reasons()), (True, False, ()))
        self.retry(ends=True)
        self.assert_mismatch(s, "store_answer_for_another_instance_or_stream")

    def assert_no_answer(self, s: SpoolFile) -> None:
        self.assertEqual((s.stop_reasons(), s.waiting_store, s.store_compared, s.may_forward), ((), True, False, False))
        self.assertIn(("store_answer_unusable", "tenant: store_answer_malformed"), s.pages)

    def test_own_instance_and_no_stream_is_no_answer(self) -> None:
        self.assert_no_answer(self.started(INSTANCE, None))

    def test_no_instance_and_own_stream_is_no_answer(self) -> None:
        self.assert_no_answer(self.started(None, "tenant"))

    def test_no_names_is_no_answer(self) -> None:
        self.assert_no_answer(self.started(None, None))


if __name__ == "__main__":
    unittest.main()
