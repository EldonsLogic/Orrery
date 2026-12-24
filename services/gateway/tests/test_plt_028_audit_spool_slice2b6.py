"""PLT-028 slice 2b-6a: the review points of step 7 and TX11 (gateway-audit-spool.md 2.3, sections 4.4, 4.8 and 6.8;
PR #878): what a page and the platform stream may hold, the alerts of step 7, and which outcome closes a write.

Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b5 as step7  # noqa: E402
import test_plt_028_audit_spool_slice2b5_tx11 as tx11  # noqa: E402

from gateway.spool import BodyTooLarge, PlatformOperator, RecordRefused, SpoolFile, StoreOpenIntent  # noqa: E402
from gateway.spool import stops, store as store_module  # noqa: E402

FIELDS, TS, OK, INSTANCE = base.INTENT_FIELDS, base.TS, {"status": 200}, base.INSTANCE
REASON, MARKER, FakeAuditStore, held = step7.REASON, step7.MARKER, step7.FakeAuditStore, step7.held


def reconcile_bytes(audit_id: str, reference: str) -> int:
    """The TX11 record of t1 with the widest `seq` and key id, built from the spec's field list (1)."""
    return len(base._canon({
        "instance_id": INSTANCE, "stream": "tenant", "seq": 2**63 - 1, "key_id": "k" * 64, "phase": "reconcile",
        "audit_id": audit_id, "tenant_id": "t1", "audit_class": "write_through", "ts": TS,
        "reason": "missing_at_reconcile", "operator_reference": reference}))


class Case(tx11.Tx11Case):
    def named(self, s: SpoolFile, event: str) -> list[str]:
        return [detail for name, detail in s.pages if name == event]


class StoreListTests(Case):
    def test_the_page_of_the_missing_list_is_bounded(self) -> None:
        """M1: 16 ids of 64 characters and the number of the others; `missing_intents()` has them all."""
        ids = [f"id{i:02}" for i in range(16)]
        s = self.start(store=FakeAuditStore(held=[held(a) for a in ids]))
        shown = ", ".join(map(repr, ids))
        self.assertEqual(self.named(s, "write_through_stopped"), [f"tenant: {REASON}: 16: {shown}"])
        s.close()
        s = self.start(store=FakeAuditStore(held=[held(a) for a in (*ids, "j" * 65)]))
        self.assertEqual(self.named(s, "write_through_stopped")[1:], [f"tenant: {REASON}: 17: {shown} and 1 more"])
        self.assertEqual(len(s.missing_intents()), 17)
        s.close()
        s = self.start(store=FakeAuditStore(held=[held("a" * 64), held("b" * 65)]))
        self.assertEqual(self.named(s, "write_through_stopped")[1:],
                         [f"tenant: {REASON}: 2: '{'a' * 64}', '{'b' * 64}'..."])

    def test_an_id_that_could_never_be_reconciled_makes_the_list_unusable(self) -> None:
        """M1: else TX11 would refuse it for good, and every call that names it. The longest one can be reconciled."""
        longest = "a" * (4_096 - reconcile_bytes("", "x"))
        self.fake = FakeAuditStore(held=[held(longest + "a"), held("good")])
        s = self.start(store=self.fake, platform_stream=lambda *a: None)
        self.assertEqual(self.named(s, "reconcile_list_unusable"), ["tenant: audit_id_too_long"])
        self.assert_undecided(s)
        self.fake.held = [held(longest), held("good")]
        self.again(ends=True)
        self.assertEqual(set(s.missing_intents()), {longest, "good"})
        self.assertEqual(len(self.call(s, "good", longest, reference="x")), 2)
        self.get(self.ended7)
        self.assert_passed(s)

    def test_an_unusable_list_pages_at_once_and_names_the_check(self) -> None:
        """L1: once for each check that failed, without the store's text; and again after a later call."""
        s = self.lost()
        bad = {
            "not_a_list": "secret", "entry_type": ["secret"],
            "entry_of_another_instance_or_class": [StoreOpenIntent("secret", "t1", "secret", "write_through")],
            "audit_id_or_tenant_id": [held("secret", "secret tenant")],
            "audit_id_under_two_tenants": [held("secret"), held("secret", "t2")]}
        self.fake.held = "secret"
        for _ in range(2):
            s.pages.clear()
            s._want_step7()
            self.get(self.waiting7)
            self.waiting7.release()
            for answer in (*bad.values(), *bad.values()):
                self.fake.held = answer
                self.again(ends=False)
            self.assertEqual(sorted(self.named(s, "reconcile_list_unusable")), sorted(f"tenant: {w}" for w in bad))
            self.assertNotIn("secret", str(s.pages))
            self.assertEqual((s.stop_reasons(), s._store_failure), ((REASON,), "MalformedList"))
            self.fake.held = [held("lost1")]
            self.again(ends=True)
            self.fake.held = "secret"  # the first answer of the next round


class AlertTests(Case):
    def setUp(self) -> None:
        super().setUp()
        self.now = 1000.0
        patch = mock.patch.object(store_module, "_monotonic", lambda: self.now)
        patch.start()
        self.addCleanup(patch.stop)

    def assert_alerts(self, s: SpoolFile, since: float, step: str = "reconcile", why: str = "Down") -> None:
        """60 s and 300 s after `since`, each once."""
        s.pages.clear()
        for waited, sent in ((59.999, 0), (60.0, 1), (299.999, 1), (300.0, 2), (9000.0, 2)):
            self.now = since + waited
            s._alert_undecided()
            self.assertEqual(s.pages, [(f"{step}_undecided_alert", f"tenant: {why}"),
                                       (f"{step}_undecided", f"tenant: {why}")][:sent])

    def test_the_clock_of_step_7_starts_when_step_5_passes(self) -> None:
        """L2: after a step 5 that took 400 s, step 7 still has its own 60 s and 300 s."""
        fake = FakeAuditStore(down=True, list_down=True)
        s = self.start(store=fake)
        self.assert_alerts(s, 1000.0, "store")
        self.now = 1400.0
        self.answers(fake)
        self.get(self.waiting7)  # step 7 has had its first attempt
        self.waiting7.release()
        self.assert_alerts(s, 1400.0)

    def test_a_start_call_that_was_given_up_is_not_named_when_it_fails_later(self) -> None:
        """PR #890 L1: the start call of step 5 hangs; the deferred one passes, and step 7 has no answer. Then the old
        call raises: the alerts of step 7 name their own failure, not that one."""
        class LateStep5Error(Exception):
            pass

        fake, release, returned = FakeAuditStore(list_down=True), threading.Event(), threading.Event()
        entered = threading.Event()
        self.addCleanup(release.set)

        def hang() -> None:
            fake.on_call = lambda: None  # only the first call
            entered.set()
            release.wait(step7.WAIT)
            raise LateStep5Error

        def give_up(done: threading.Event, seconds: float) -> bool:
            real_set = done.set
            done.set = lambda: (real_set(), returned.set())
            return False

        fake.on_call = hang
        with mock.patch.object(store_module, "_wait", give_up):
            s = self.start(store=fake)
        self.assertTrue(entered.wait(step7.WAIT))
        self.retry(ends=True)
        self.get(self.waiting7)
        self.waiting7.release()
        self.assertFalse(returned.is_set())
        release.set()
        self.assertTrue(returned.wait(step7.WAIT))
        self.assert_undecided(s)
        self.assert_alerts(s, 1000.0)

    def test_a_rerun_after_tx11_without_an_answer_is_not_silent(self) -> None:
        """Eldon's Low 1: write-through stays stopped until the rerun has an answer, so each rerun has its alerts, also
        while the store hangs; and nothing is sent once there is an answer, or when nothing is left to decide."""
        s = self.lost()
        for start in (20_000.0, 40_000.0):  # nobody waits for an answer before, between and after
            s.pages.clear()
            self.now = start
            s._alert_undecided()
            self.assertEqual(s.pages, [])
            self.fake.list_down = True
            self.call(s, "lost1" if start == 20_000.0 else "lost2")
            self.get(self.waiting7)
            self.waiting7.release()
            self.assertEqual((s.waiting_store, s.writes_ready), (False, False))
            self.assert_alerts(s, start)
            self.fake.list_down = False
            self.again(ends=True)
        s.pages.clear()
        s._alert_undecided()
        self.assertEqual((s.pages, s.stop_reasons()), ([], ()))

    def test_the_alert_comes_while_the_rerun_hangs(self) -> None:
        """And a second call meanwhile does not start the clock again, nor is an older failure named."""
        s, asked, release = self.lost(), threading.Event(), threading.Event()
        s._store_failure = "Older"
        self.addCleanup(release.set)
        self.fake.on_list = lambda: (asked.set(), release.wait(step7.WAIT))
        self.call(s, "lost1")
        self.assertTrue(asked.wait(step7.WAIT))
        self.now = 1030.0
        self.call(s, "lost2")
        self.assert_alerts(s, 1000.0, why="no answer")
        s.stop_write_through("store_mismatch")  # 4.8: no step 7 any more
        self.now, s._undecided_sent = 99_000.0, set()
        s.pages.clear()
        s._alert_undecided()
        self.assertEqual(s.pages, [])
        release.set()
        self.get(self.ended7)

    def test_a_record_that_comes_during_a_rerun_keeps_the_question_open(self) -> None:
        """The run that read the file before it decides nothing about it; if the next one fails, that is not silent."""
        s = self.lost()
        real, calls = s._read_step7, []

        def read():
            out = real()
            if not calls:
                calls.append(self.call(s, "lost2"))
                self.fake.list_down = True
            return out

        s._read_step7 = read
        self.call(s, "lost1")
        self.get(self.waiting7)
        self.waiting7.release()
        self.assert_alerts(s, 1000.0)
        self.fake.list_down = False
        self.again(ends=True)
        self.assert_passed(s)


class ReadOutcomeTests(Case):
    def test_a_read_under_a_reused_id_closes_no_write(self) -> None:
        """4.4 step 7: the store holds the write `a` open and this file has lost it, or pruned it. A read with the same
        id has an outcome that looks the same, so it must say that it is a read."""
        s = self.start(store=FakeAuditStore())
        s.write_read_outcome("a", "t1", FIELDS, OK)
        self.write(s, "b")
        fake = FakeAuditStore(held=[held("a"), held("b")])
        s.close()
        self.assert_missing(self.start(store=fake), {"a": "t1"})

    def test_text_that_looks_like_the_mark_hides_no_write(self) -> None:
        """A write whose own text holds the bytes of the mark is closed by its outcome as any other."""
        s = self.start()
        mark = '"read_only":true'
        s.write_intent("a", "t1", dict(FIELDS, route=mark, idempotency_key=f"x{mark}"))
        s.write_outcome("a", {"status": 200, "reason": f'",{mark},"'})
        s.close()
        self.assert_passed(self.start(store=FakeAuditStore(held=[held("a")])))

    def test_the_caller_cannot_set_the_mark(self) -> None:
        s = self.start()
        for write in (lambda: s.write_intent("a", "t1", dict(FIELDS, read_only=True)),
                      lambda: s.write_read_outcome("a", "t1", dict(FIELDS, read_only=False), OK),
                      lambda: s.write_read_outcome("a", "t1", FIELDS, dict(OK, read_only=False))):
            with self.assertRaises(RecordRefused):
                write()


class PlatformStreamTests(Case):
    def test_only_known_ids_and_a_reference_that_fits_are_passed_on(self) -> None:
        """L4: also for a caller nobody verified, whose text can be of any size and kind."""
        s = self.lost()
        fits = "r" * (4_096 - 2)
        for operator, ids, reference, told, shown, detail in (
                (None, ["secret" * 9_999, 7, "lost1", "lost1"], "secret" * 9_999, ("lost1",), "-malformed-",
                 "no verified platform operator; 3 other ids"),
                (None, "secret", ["secret"], (), "-malformed-", "no verified platform operator"),
                (None, [["secret"]], None, (), "-malformed-", "no verified platform operator; 1 other ids"),
                (tx11.ADMIN, ("lost1", "secret"), fits, ("lost1",), fits,
                 "not every audit_id is on the missing list; 1 other ids"),
                (tx11.ADMIN, ("lost1",), fits + "r", ("lost1",), "-malformed-",
                 "the operator's reference does not fit in the record")):
            with self.subTest(ids=str(ids)[:40]):
                self.events.clear()
                self.nothing_written(s, ids, error=BodyTooLarge if "fit" in detail else RecordRefused,
                                     operator=operator, reference=reference)
                ((_, fields),) = self.events
                self.assertEqual((fields["audit_ids"], fields["reference"], fields["result"], fields["detail"]),
                                 (told, shown, "refused", detail))

    def test_only_an_operator_id_that_fits_is_passed_on(self) -> None:
        """Eldon's item 14, and README condition 16 (Eldon's line-by-line of #890): only a staff subject of the contract
        (`staffSubject`, at most 128 characters) is passed on, in every event, and the event is never lost for it."""
        s = self.lost()
        fits = "o" * 128
        for operator_id, shown in ((fits, fits), (fits + "o", "-malformed-"), ("secret" * 9_999, "-malformed-"),
                                   ("\ud800", "-malformed-"), (7, "-malformed-"), (["secret"], "-malformed-"),
                                   (None, "-malformed-"), ("jane doe", "-malformed-"), ("op-7\n", "-malformed-")):
            with self.subTest(operator_id=str(operator_id)[:40].encode("ascii", "replace")):
                self.events.clear()
                self.nothing_written(s, operator=PlatformOperator(operator_id, False, True))
                ((event, fields),) = self.events
                self.assertEqual((event, fields["operator"], fields["result"]),
                                 ("reconcile_missing", shown, "refused"))
        self.events.clear()
        self.call(s, "lost1", operator=PlatformOperator(fits, True, True))
        self.assertEqual([(f["operator"], f["result"]) for _, f in self.events], [(fits, "accepted"), (fits, "done")])
        self.get(self.ended7)

    def test_an_operator_id_that_does_not_fit_is_refused(self) -> None:
        """#890 fix-check M: with the permission and step-up, an id the platform cannot be told is refused before the
        call is accepted, so no write is attributed to nobody; one that fits still works. README condition 16: one that
        is not a staff subject of the contract does not fit, however short."""
        s = self.lost()
        fits = "o" * 128
        for operator_id in (fits + "o", "secret" * 9_999, "\ud800", 7, ["secret"], None, "", "jane doe",
                            "op-7\n", "-op", "op/7", "o" * (4_096 - 2)):
            with self.subTest(operator_id=str(operator_id)[:40].encode("ascii", "replace")):
                self.events.clear()
                self.nothing_written(s, operator=PlatformOperator(operator_id, True, True))
                self.assertEqual([(e, f["operator"], f["result"], f["detail"]) for e, f in self.events],
                                 [("reconcile_missing", "-malformed-", "refused", "no verified platform operator")])
        self.events.clear()
        self.assertEqual(self.call(s, "lost1", operator=PlatformOperator(fits, True, True)), [1])
        self.assertEqual([(f["operator"], f["result"]) for _, f in self.events], [(fits, "accepted"), (fits, "done")])
        self.get(self.ended7)

    def test_the_longest_reference(self) -> None:
        """1: the record is at most 4,096 bytes. One more is refused before the call is accepted."""
        s = self.lost()
        longest = "r" * (4_096 - reconcile_bytes("lost1", ""))
        self.nothing_written(s, error=BodyTooLarge, reference=longest + "r")
        self.assertEqual([r for r, _ in self.results()], ["refused"])
        self.assertEqual(self.call(s, "lost1", reference=longest), [1])


class PagerTests(Case):
    def test_the_end_of_a_stop_is_paged_without_the_writer_lock(self) -> None:
        """Eldon's note 3: both pages, at step 7 and in the retry. A slow pager must not hold up writes."""
        Path(self.db + MARKER).touch()
        seen, s = [], None
        real = os.unlink

        def unlink(path, *args, **kw):
            if MARKER in str(path):
                raise OSError("read-only")
            return real(path, *args, **kw)

        def pager(event: str, detail: str) -> None:
            if "stop_" in event:
                seen.append((event, s._writer_lock.locked()))

        fake = FakeAuditStore(list_down=True)
        s = self.start(store=fake, pager=pager)
        fake.list_down = False
        with mock.patch.object(stops.os, "unlink", unlink):
            self.again(ends=True)
        s._marker_tried_at -= 5
        s._retry_markers()
        self.assertEqual(seen, [("stop_marker_undeleted", False), ("write_through_stop_ended", False)])
        s.stop_write_through(REASON)
        s._want_step7()
        self.get(self.ended7)
        self.assertEqual(seen[2:], [("write_through_stop_ended", False)])
        self.assert_passed(s)


if __name__ == "__main__":
    unittest.main()
