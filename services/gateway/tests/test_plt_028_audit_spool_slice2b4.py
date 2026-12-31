"""PLT-028 slice 2b-4: recovery step 5, the comparison with a fake audit store at start and later
(gateway-audit-spool.md 2.3, sections 1, 4.4, 4.7 and 4.8; GLB-T70, T71, T80, T92, T93 and T97, the parts of step 5).

The numbers are the spec's own literals. Threads are ordered with events and hooks, never with sleeps.
"""
from __future__ import annotations

import dataclasses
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
import test_plt_028_audit_spool_slice2b3 as slice2b3  # noqa: E402

from gateway.spool import AdmissionRefused, SpoolFile, StartInterrupted, StoreCheckpoint  # noqa: E402
from gateway.spool import stops, store as store_module  # noqa: E402

FIELDS, TS, OK, WAIT, INSTANCE = base.INTENT_FIELDS, base.TS, {"status": 200}, slice2b3.WAIT, base.INSTANCE
ZERO, OTHER, StoreComparison = bytes(32), b"\x07" * 32, store_module.StoreComparison


class Down(Exception):
    """The fake store does not answer."""


class FakeAuditStore:
    """6.7, the `checkpoint` half: answers for exactly the instance and stream it is asked for."""

    def __init__(self, *checkpoints: StoreCheckpoint, down: bool = False) -> None:
        self.checkpoints = {(c.instance_id, c.stream): c for c in checkpoints}
        self.down, self.calls, self.answer = down, [], None
        self.on_call = lambda: None

    def checkpoint(self, instance_id: str, stream: str):
        self.calls.append((instance_id, stream))
        self.on_call()
        if self.down:
            raise Down("secret text of the store")
        return self.answer() if self.answer else self.checkpoints.get((instance_id, stream))


def _counts(path: str) -> tuple[int, int]:
    conn = sqlite3.connect(path)  # the fake runs in another thread
    try:
        return conn.execute("SELECT (SELECT max(seq) FROM records), (SELECT count(*) FROM open_intents)").fetchone()
    finally:
        conn.close()


def at(wm: int, wm_chain: bytes, head: int, head_chain: bytes, stream: str = "tenant",
       instance: str = INSTANCE) -> StoreCheckpoint:
    return StoreCheckpoint(wm, wm_chain, head, head_chain, instance, stream)


class Case(slice2b3.Case):
    """The deferred thread waits for `ticks` instead of 5 s; `waits` keeps what it asked for."""

    def setUp(self) -> None:
        super().setUp()
        self.waits, self.ticks, self.waiting = [], threading.Semaphore(0), threading.Semaphore(0)
        self.ended = threading.Semaphore(0)
        self.real_wait, real_run = StoreComparison._store_wait, StoreComparison._run_step5

        def wait(s, seconds: float) -> bool:
            self.waits.append(seconds)
            self.waiting.release()
            self.ticks.acquire()
            return self.real_wait(s, 0)

        def run(s) -> None:
            try:
                real_run(s)
            finally:
                self.ended.release()

        for name, new in (("_store_wait", wait), ("_run_step5", run)):
            patch = mock.patch.object(StoreComparison, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.ticks.release, 100)  # no thread outlives its test

    def get(self, semaphore: threading.Semaphore) -> None:
        self.assertTrue(semaphore.acquire(timeout=WAIT))

    def retry(self, ends: bool) -> None:
        """One more attempt of the deferred step 5, and whether it was the last."""
        self.get(self.waiting)
        self.ticks.release()
        if ends:
            self.get(self.ended)
        else:
            self.get(self.waiting)
            self.waiting.release()

    def answers(self, fake: FakeAuditStore) -> None:
        """The store is back, and the next attempt is the last."""
        fake.down = False
        self.retry(ends=True)

    def reset(self, s: SpoolFile) -> None:
        """Close it and take its marker away, for the next case."""
        s.close()
        os.unlink(s.path + ".wt_stopped.store_mismatch")

    def clear(self) -> None:
        for name in os.listdir(self.dir):
            os.unlink(os.path.join(self.dir, name))

    def chains(self) -> dict[int, bytes]:
        return {0: ZERO, **{r["seq"]: r["chain"] for r in self.records()}}

    def records(self) -> list[dict]:
        return self.rows("SELECT * FROM records ORDER BY seq")

    def file_of(self, records: int) -> dict[int, bytes]:
        """A closed file with this many records of two tenants; returns its chains."""
        s = self.start()
        for i in range(records):
            self.put(s, f"r{i}", f"t{i % 2 + 1}")
        s.flush_batch()
        s.close()
        return self.chains()

    def assert_open(self, s: SpoolFile, *, compared: bool) -> None:
        self.assertEqual((s.state, s.ready, s.writes_ready, s.stop_reasons(), s.waiting_store, s.store_compared),
                         ("serving", True, True, (), True, compared))
        self.assertEqual([p for p in s.pages if p[0] != "spool_created" and p[0] != "usage_mismatch_rewritten"], [])
        self.assertFalse(os.path.exists(s.path + ".wt_stopped.store_mismatch"))

    def assert_mismatch(self, s: SpoolFile, why: str) -> None:
        """4.8, A3: the marker, one page, and only write-through stops; the file is not `failed_closed`."""
        self.assertEqual((s.state, s.ready, s.writes_ready, s.stop_reasons(), s.waiting_store, s.store_compared),
                         ("serving", True, False, ("store_mismatch",), False, False))
        self.assertEqual([p for p in s.pages if p[0] == "write_through_stopped"],
                         [("write_through_stopped", f"{s.stream}: store_mismatch: {why}")])
        self.assertEqual(json.loads(Path(s.path + ".wt_stopped.store_mismatch").read_text()),
                         {"reason": "store_mismatch", "time": TS})
        self.n += 1
        if s.stream == "tenant":
            with self.assertRaises(AdmissionRefused) as caught:
                s.write_intent(f"w{self.n}", "t1", FIELDS)
            self.assertEqual(caught.exception.reason, "write_through_stopped")
            with self.assertRaises(AdmissionRefused):
                s.begin_read(f"w{self.n}", "t1")
        self.assertIs(self.put(s, f"after{self.n}"), True)
        self.assertEqual(s.flush_batch(), 1)
        self.refuse(s, f"tok{self.n}")


class ComparisonTests(Case):
    def test_each_case_of_4_7_at_start_and_later(self) -> None:
        """GLB-T70, T71, T93 on a file whose records 1 and 2 are pruned and whose head is 5."""
        c = self.file_of(5)
        conn = self.raw()  # TX5 is not built: prune by hand, as it would
        conn.execute("DELETE FROM records WHERE seq <= 2")
        conn.execute("UPDATE checkpoint SET pruned_through = 2, pruned_chain = ?", (c[2],))
        conn.execute("DELETE FROM usage")
        conn.execute("INSERT INTO usage VALUES ('t1','ordinary',2), ('t2','ordinary',1), ('*','ordinary',3)")
        self.assertEqual(conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0], 0)
        saved, before = Path(self.db).read_bytes(), self.records()
        cases = (
            (at(5, c[5], 5, c[5]), None),  # equal
            (at(2, c[2], 2, c[2]), None),  # behind: nothing after the anchor is known to the store
            (at(2, c[2], 4, c[4]), None),
            (at(4, c[4], 5, c[5]), None),
            (None, "store_absent_but_local_pruned"),
            (at(1, c[1], 5, c[5]), "local_pruned_beyond_watermark"),
            (at(2, OTHER, 5, c[5]), "watermark_chain_differs_at_anchor"),
            (at(4, OTHER, 5, c[5]), "watermark_chain_differs"),
            (at(2, c[2], 6, OTHER), "store_head_beyond_local_head"),  # ahead, by one record
            (at(2, c[2], 5, OTHER), "head_chain_differs"),
            (at(2, c[2], 2, OTHER), "head_chain_differs_at_anchor"),
            (at(3, c[3], 2, c[2]), "store_checkpoint_malformed"),  # #1178 C: readable, so a stop as on `main`
        )
        for answer, why in cases:
            for deferred in (False, True):
                with self.subTest(answer=answer, deferred=deferred):
                    self.clear()
                    Path(self.db).write_bytes(saved)
                    Path(self.db + "-wal").touch()  # as a clean close leaves it; else `wal_missing_at_start` (2b-6f)
                    if deferred and why == "store_head_beyond_local_head":  # one record is appended meanwhile
                        answer = at(2, c[2], 7, OTHER)
                    fake = FakeAuditStore(*[answer] if answer else [], down=deferred)
                    s = self.start(store=fake)
                    if deferred:
                        self.assert_open(s, compared=False)
                        self.put(s, "later")  # above every point the store knows
                        s.flush_batch()
                        self.answers(fake)
                    self.assertEqual(fake.calls, [(INSTANCE, "tenant")] * (1 + deferred))
                    self.assertEqual(self.records()[:3], before)  # nothing lost, changed or renumbered
                    if why is None:
                        self.assert_open(s, compared=True)
                    else:
                        self.assert_mismatch(s, why)
                    s.close()

    def test_rolled_back_file_is_found_at_start_or_when_the_store_returns(self) -> None:
        """GLB-T93: an old copy of the file passes step 4. Later records may even reach the store's head again."""
        self.file_of(2)
        old = Path(self.db).read_bytes()
        s = self.start()
        for i in (1, 2):
            self.put(s, f"lost{i}", "t1")
        s.flush_batch()
        s.close()
        c = self.chains()
        fake = FakeAuditStore(at(4, c[4], 4, c[4]), down=True)
        Path(self.db).write_bytes(old)
        s = self.start(store=fake)
        self.assert_open(s, compared=False)
        s.write_intent("w0", "t2", FIELDS)  # not `w1`, which `assert_mismatch` uses next
        s.write_outcome("w0", OK)  # head 4 again, with other records
        self.answers(fake)
        self.assert_mismatch(s, "watermark_chain_differs")
        self.reset(s)
        Path(self.db).write_bytes(old)
        self.assert_mismatch(self.start(store=fake), "watermark_chain_differs")

    def test_fresh_file_under_a_used_instance_id(self) -> None:
        """Section 1 (F9), GLB-T80: any checkpoint, also one that knows no record; with the store down, found later.
        No checkpoint is the normal first start."""
        used = at(0, ZERO, 0, ZERO)
        why = "fresh_file_but_the_store_has_a_checkpoint"
        for deferred in (False, True):
            for checkpoint in (used, None):
                with self.subTest(deferred=deferred, checkpoint=checkpoint):
                    self.clear()
                    fake = FakeAuditStore(*[checkpoint] if checkpoint else [], down=deferred)
                    s = self.start(store=fake)
                    if deferred:
                        self.put(s, "x")
                        s.flush_batch()
                        self.answers(fake)
                    if checkpoint:
                        self.assert_mismatch(s, why)
                    else:
                        self.assert_open(s, compared=True)
                        s.close()
                        s = self.start(store=FakeAuditStore(used))  # not fresh any more: 4.7 alone decides
                        self.assert_open(s, compared=True)
                    s.close()

    def test_answer_of_another_instance_or_stream_never_passes(self) -> None:
        """Each would pass 4.7 but for the names. `tenant` and `preauth` each ask for, and get, their own."""
        c = self.file_of(2)
        good = at(0, ZERO, 2, c[2])
        for wrong in (dict(instance_id="gw-test-2"), dict(stream="preauth")):  # no names: no answer (Q-917 (3) (b))
            with self.subTest(wrong=wrong):
                fake = FakeAuditStore()
                fake.answer = lambda: dataclasses.replace(good, **wrong)
                s = self.start(store=fake)
                self.assert_mismatch(s, "store_answer_for_another_instance_or_stream")
                self.reset(s)
                c = self.chains()
                good = at(0, ZERO, 2, c[2])
        self.preauth().close()
        fake = FakeAuditStore(good, at(0, ZERO, 1, OTHER, "preauth"), at(0, ZERO, 9, OTHER, instance="gw-test-2"))
        self.assert_open(self.start(store=fake), compared=True)
        self.assert_mismatch(self.preauth(store=fake), "store_head_beyond_local_head")  # and only that file stops
        self.assertEqual(fake.calls, [(INSTANCE, "tenant"), (INSTANCE, "preauth")])
        self.assertTrue(self.spools[-2].writes_ready)

    def test_malformed_answer_never_passes_and_never_escapes(self) -> None:
        """Q-917 (3) (b), on recommendation (the partner's own yes to (3) (b) came on 2026-12-30; Eldon's side: comment
        8202827930): an answer that cannot be read is no answer, asked again, paged at once; never a pass."""
        c = self.file_of(1)
        good = at(0, ZERO, 1, c[1])
        for bad in ({}, False, 0, "x", (0, ZERO, 1, c[1]), *(dataclasses.replace(good, **change) for change in (
                dict(wm_seq=False), dict(head_seq=1.0), dict(head_seq="1"), dict(head_chain=c[1].hex())))):
            with self.subTest(bad=bad):
                fake = FakeAuditStore()
                fake.answer = lambda: bad
                s = self.start(store=fake)
                self.assertEqual((s.writes_ready, s.stop_reasons(), s.waiting_store, s.store_compared, s.may_forward),
                                 (True, (), True, False, False))
                self.assertEqual([p for p in s.pages if p[0] == "store_answer_unusable"],
                                 [("store_answer_unusable", "tenant: store_answer_malformed")])
                self.assertFalse(os.path.exists(s.path + ".wt_stopped.store_mismatch"))
                s.close()

    def test_readable_but_impossible_answer_stops(self) -> None:
        """#1178 C (Eldon's side, PR #950 comment 8206294982, point C): the types are right but the values are impossible, so
        it stops as on `main`."""
        c = self.file_of(1)
        good = at(0, ZERO, 1, c[1])
        for change in (dict(wm_seq=-1), dict(head_seq=2**63), dict(wm_chain=bytes(31)), dict(head_chain=c[1] + b"x")):
            with self.subTest(change=change):
                fake = FakeAuditStore()
                fake.answer = lambda: dataclasses.replace(good, **change)
                s = self.start(store=fake)
                self.assert_mismatch(s, "store_answer_malformed")
                self.reset(s)


class StartTests(Case):
    def test_the_comparison_comes_before_anything_is_appended(self) -> None:
        """4.4: step 5, then step 6, which closes the open row whatever step 5 found."""
        for head, stopped in ((1, False), (2, True)):
            with self.subTest(stopped=stopped):
                s = self.start()
                s.write_intent(f"open{head}", "t1", FIELDS)
                s.close()
                c = self.chains()
                last = max(c)
                fake, seen = FakeAuditStore(at(0, ZERO, last + stopped, c[last])), []
                fake.on_call = lambda: seen.append(_counts(self.db))
                s = self.start(store=fake)
                self.assertEqual(seen, [(last, 1)])
                self.assertEqual(self.rows("SELECT * FROM open_intents"), [])
                self.assertEqual(json.loads(self.records()[last]["body"])["reason"], "unknown_after_restart")
                self.assertEqual(s.writes_ready, not stopped)
                s.close()

    def test_skipped_after_a_mismatch_and_for_a_file_that_failed_step_4(self) -> None:
        """4.4 steps 2 and 4, 4.8, GLB-T92: the store is not even asked, now or later. `intents_missing` does not skip
        it and is not ended by it."""
        c = self.file_of(1)
        good = FakeAuditStore(at(0, ZERO, 1, c[1]))
        marker = Path(self.db + ".wt_stopped.intents_missing")
        marker.touch()
        s = self.start(store=good)
        self.assertEqual((s.store_compared, s.writes_ready, s.stop_reasons(), len(good.calls)),
                         (True, False, ("intents_missing",), 1))
        s.close()
        marker.unlink()
        good.calls.clear()
        marker = Path(self.db + ".wt_stopped.store_mismatch")
        marker.touch()
        s = self.start(store=good)
        self.assertEqual((s.ready, s.writes_ready, s.waiting_store, s.store_compared), (True, False, False, False))
        s.close()
        marker.unlink()
        s = self.start(base.FakeKeys(unloadable=("k1",)), store=good)
        self.assertEqual((s.state, s.waiting_store, s.store_compared), ("key_missing", False, False))
        s.close()
        self.raw().execute("UPDATE records SET chain = zeroblob(32)")
        s = self.start(store=good)
        self.assertEqual((s.state, s.ready, s.waiting_store, s.store_compared), ("failed_closed", False, False, False))
        self.assertEqual((good.calls, self.waits), ([], []))

    def test_start_waits_2_seconds_once_and_drops_a_late_answer(self) -> None:
        """4.4: one attempt. The late answer here is a mismatch; used, it would stop write-through."""
        self.file_of(1)
        release, returned, waited = threading.Event(), threading.Event(), []
        self.addCleanup(release.set)
        fake = FakeAuditStore(at(0, ZERO, 9, OTHER))
        fake.on_call = lambda: release.wait(WAIT)

        def wait(done: threading.Event, seconds: float) -> bool:
            waited.append(seconds)
            self.assertFalse(done.is_set())
            real_set = done.set
            done.set = lambda: (real_set(), returned.set())
            return False

        with mock.patch.object(store_module, "_wait", wait):
            s = self.start(store=fake)
        self.assertEqual((waited, len(fake.calls)), ([2.0], 1))
        release.set()
        self.assertTrue(returned.wait(WAIT))
        self.assert_open(s, compared=False)
        self.get(self.waiting)
        self.assertEqual(self.waits, [5.0])

    def test_the_start_attempt_holds_stream_guard(self) -> None:
        """6.1: around the call and the comparison, and free again after it."""
        fake, held, real = FakeAuditStore(), [], StoreComparison._step5

        def step5(s) -> None:
            fake.on_call = lambda: held.append(("call", s.stream_guard.locked()))
            s._hook = lambda point: held.append((point, s.stream_guard.locked()))
            real(s)
            s._hook = None

        with mock.patch.object(StoreComparison, "_step5", step5):
            s = self.start(store=fake)
        self.assertEqual(held, [("call", True), ("step5.before_commit", True), ("step5.after_commit", True)])
        self.assertFalse(s.stream_guard.locked())

    def test_a_store_that_really_hangs_does_not_hang_start(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)
        fake = FakeAuditStore()
        fake.on_call = lambda: release.wait(WAIT)
        with mock.patch.object(store_module, "STORE_START_TIMEOUT_SECONDS", 0.01):
            self.assert_open(self.start(store=fake), compared=False)
        self.assertFalse(release.is_set())

    def test_local_error_during_step_5_is_a_local_volume_failure(self) -> None:
        """7.3 and 4.4 step 4's rule: never served, never a mismatch. Slice 2b-6i (the partner's answer of 2026-12-25
        09:41Z): a passing error (here IOERR_WRITE) ends the start without a marker (it wrote `.failed` before);
        CORRUPT stays `corrupt`, and a code that is no passing one stays `failed_closed`."""
        self.file_of(1)
        for error, state in ((slice2a.CORRUPT, "corrupt"), (sqlite3.OperationalError("no code"), "failed_closed")):
            with self.subTest(state=state), mock.patch.object(store_module, "read_snapshot", side_effect=error):
                s = self.start(store=FakeAuditStore())
                self.assertEqual((s.state, s.ready, s.stop_reasons()), (state, False, ()))
                s.close()
                if os.path.exists(self.db + ".failed"):
                    os.unlink(self.db + ".failed")
        with mock.patch.object(store_module, "read_snapshot", side_effect=slice2a.IOERR), \
                self.assertRaises(StartInterrupted):
            self.start(store=FakeAuditStore())
        self.assertFalse(os.path.exists(self.db + ".failed"))


class DeferredTests(Case):
    def test_asks_every_5_seconds_until_the_store_answers(self) -> None:
        """GLB-T71: every class is served meanwhile, and nothing the store raises ends the retries or is repeated."""
        c = self.file_of(1)
        fake = FakeAuditStore(at(0, ZERO, 1, c[1]), down=True)
        s = self.start(store=fake)
        for i in range(3):
            self.assert_open(s, compared=False)
            s.write_intent(f"w{i}", "t1", FIELDS)
            s.write_outcome(f"w{i}", OK)
            s.begin_read(f"read{i}", "t2")
            s.write_read_outcome(f"read{i}", "t2", FIELDS, OK)
            self.retry(ends=False)
        self.assertNotIn("secret", s._store_failure)
        with mock.patch.object(store_module, "read_snapshot", side_effect=slice2a.IOERR):  # ours, not the store's
            fake.down = False
            self.retry(ends=False)
        self.assert_open(s, compared=False)
        self.retry(ends=True)
        self.assert_open(s, compared=True)
        self.assertEqual((self.waits, len(fake.calls)), ([5.0] * 5, 6))
        s.stop_write_through("store_mismatch")  # as PLT-032 will, after a later comparison (6.5)
        self.assertEqual((s.store_compared, s.waiting_store), (False, False))

    def test_a_pass_whose_commit_fails_is_not_a_pass(self) -> None:
        """7.2: rolled back, so still undecided, and asked again."""
        fake = FakeAuditStore(down=True)
        s = self.start(store=fake)
        real, s._conn = s._conn, slice2a._FailingConn(s._conn, "COMMIT", slice2a.FULL)
        fake.down = False
        self.retry(ends=False)
        self.assertEqual((s._store_failure, len(fake.calls)), ("SpoolFull", 2))
        self.assert_open(s, compared=False)
        s._conn = real
        self.retry(ends=True)
        self.assert_open(s, compared=True)

    def test_neither_call_keeps_the_process_alive(self) -> None:
        """A call that hangs must not hold up the exit of the process."""
        fake, daemons = FakeAuditStore(down=True), []
        fake.on_call = lambda: daemons.append(threading.current_thread().daemon)
        self.start(store=fake)
        self.answers(fake)
        self.assertEqual(daemons, [True, True])

    def test_alert_after_60_seconds_and_page_after_300_once_each(self) -> None:
        now = [1000.0]
        with mock.patch.object(store_module, "_monotonic", lambda: now[0]):
            fake = FakeAuditStore(down=True)
            waiting, none = self.start(store=fake), self.preauth()
            for waited, sent in ((59.999, 0), (60.0, 1), (299.999, 1), (300.0, 2), (9000.0, 2)):
                now[0] = 1000.0 + waited
                for s, detail in ((waiting, "tenant: Down"), (none, "preauth: no store")):
                    s._alert_undecided()
                    self.assertEqual([p for p in s.pages if p[0].startswith("store_")],
                                     [("store_undecided_alert", detail), ("store_undecided", detail)][:sent])
            self.assertTrue(waiting.writes_ready)  # it refuses nothing (A2)
            for s in (waiting, none):
                s.close()
            self.ticks.release()
            passed = self.start(store=FakeAuditStore())
            stopped = self.preauth(store=FakeAuditStore(at(0, ZERO, 9, OTHER, "preauth")))
            now[0] += 9000
            for s in (passed, stopped):
                s._alert_undecided()
                self.assertEqual([p for p in s.pages if p[0].startswith("store_")], [])

    def test_the_flusher_raises_the_alert_while_the_store_hangs(self) -> None:
        s = self.start()
        turns = iter((True, False))
        s._flusher_wait = lambda delay, failing: next(turns)
        s._undecided_since = store_module.time.monotonic() - 60
        s._run_flusher()
        self.assertIn(("store_undecided_alert", "tenant: no store"), s.pages)

    def test_no_write_is_admitted_between_the_mismatch_and_the_stop(self) -> None:
        """5.2 step 1, GLB-T74: a write already waiting for the lock is refused; one past TX1 completes (4.2)."""
        self.file_of(1)
        fake, errors, threads = FakeAuditStore(at(0, ZERO, 9, OTHER), down=True), [], []
        s = self.start(store=fake)
        s.write_intent("open", "t1", FIELDS)
        queued = self.watch_queue(s)

        def write() -> None:
            try:
                s.write_intent("late", "t1", FIELDS)
            except AdmissionRefused as exc:
                errors.append(exc.reason)

        def hook(point: str) -> None:
            if point == "step5.before_marker":
                self.assertTrue(s.stream_guard.locked())
                threads.append(self.thread(write))
                self.assertTrue(queued.acquire(timeout=WAIT))

        s._hook = hook
        self.answers(fake)
        self.join(*threads)
        self.assertEqual((errors, s.stop_reasons()), (["write_through_stopped"], ("store_mismatch",)))
        s.write_outcome("open", OK)
        self.assertFalse(s.stream_guard.locked())

    def test_unwritable_marker_keeps_the_file_not_ready(self) -> None:
        """4.8 (N8), at start and later: stopped all the same; retried by `_retry_markers`."""
        self.file_of(1)
        real = os.open

        def only_the_marker_fails(path, *args):
            if "wt_stopped" in path:
                raise OSError("read-only")
            return real(path, *args)

        for deferred in (False, True):
            with self.subTest(deferred=deferred):
                fake = FakeAuditStore(at(0, ZERO, 9, OTHER), down=deferred)
                with mock.patch.object(stops.os, "open", only_the_marker_fails):
                    s = self.start(store=fake)
                    if deferred:
                        self.answers(fake)
                self.assertEqual((s.state, s.ready, s.writes_ready, s.stop_reasons()),
                                 ("serving", False, False, ("store_mismatch",)))
                self.assertIn("stop_marker_unwritten", [e for e, _ in s.pages])
                s._marker_tried_at -= 5
                s._retry_markers()
                self.assertTrue(s.ready)
                self.reset(s)

    def test_close_or_a_failed_file_ends_the_wait_and_a_later_answer_changes_nothing(self) -> None:
        self.file_of(1)
        for end in (SpoolFile.close, lambda s: s._fail_closed("test")):
            release, asked = threading.Event(), threading.Event()
            self.addCleanup(release.set)
            fake = FakeAuditStore(at(0, ZERO, 9, OTHER), down=True)
            s = self.start(store=fake)
            fake.down, fake.on_call = False, lambda: (asked.set(), release.wait(WAIT))
            self.get(self.waiting)
            self.ticks.release()
            self.assertTrue(asked.wait(WAIT))
            end(s)  # does not wait for the store
            release.set()
            self.get(self.ended)
            self.assertEqual((s.stop_reasons(), s.store_compared), ((), False))
            self.assertFalse(os.path.exists(self.db + ".wt_stopped.store_mismatch"))

    def test_the_real_wait(self) -> None:
        """It lasts the seconds it is given, and ends early when the file closes, fails or is stopped meanwhile."""
        with mock.patch.object(StoreComparison, "_store_wait", self.real_wait), \
                mock.patch.object(store_module, "STORE_RETRY_SECONDS", 3600.0):
            s = self.start(store=FakeAuditStore(down=True))
            s.close()
            self.get(self.ended)
        s = self.start()
        with mock.patch.object(s._ledger.mutex, "wait_for", return_value=False) as wait_for:
            self.assertTrue(self.real_wait(s, 5.0))
            self.assertEqual(wait_for.call_args.args[1], 5.0)
        self.assertTrue(self.real_wait(s, 0))
        s.stop_write_through("intents_missing")
        self.assertTrue(self.real_wait(s, 0))
        s.stop_write_through("store_mismatch")
        self.assertFalse(self.real_wait(s, 0))
        s._ledger.stop_reasons.clear()
        s._fail_closed("test")
        self.assertFalse(self.real_wait(s, 0))


def _child(directory: str, point: str, down: str) -> None:
    mismatch = point != "step5.before_commit" and point != "step5.after_commit"
    point = point.replace("after_marker", "before_commit")  # the marker is written just before it

    def hook(p: str) -> None:
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)
            signal.pause()  # the signal may reach another thread first: this one must not go on

    store_module.STORE_RETRY_SECONDS = 0.0
    fake = FakeAuditStore(*[at(0, ZERO, 9, OTHER)] if mismatch else [], down=down == "down")
    fake.on_call = lambda: fake.calls[1:] and setattr(fake, "down", False)  # it answers the second time
    base.issue_on_use().start()
    with base.roomy_volume():
        SpoolFile.start(directory, stream="tenant", instance_id=INSTANCE, keys=base.FakeKeys(), environment="test",
                        test_hook=hook, clock=lambda: TS, store=fake)
        threading.Event().wait(WAIT)


class CrashTests(Case):
    def test_sigkill_in_step_5(self) -> None:
        """GLB-T66, a kill in step 5 (not a numbered point of 7.1).
        At start and in the deferred step: nothing is appended by it, and the next start decides again. Without the
        marker that start serves write-through again only if the store is down (9, N8)."""
        for down in ("up", "down"):
            for point, marker in (("step5.before_commit", False), ("step5.after_commit", False),
                                  ("step5.before_marker", False), ("step5.after_marker", True)):
                with self.subTest(point=point, down=down):
                    self.clear()
                    s = self.start()
                    s.write_intent("open", "t1", FIELDS)
                    s.close()
                    proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point, down], timeout=60,
                                          capture_output=True)
                    self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])
                    self.assertEqual(os.path.exists(self.db + ".wt_stopped.store_mismatch"), marker)
                    self.assertEqual(len(self.rows("SELECT * FROM open_intents")), int(down == "up"))  # step 6 not yet
                    s = self.start(store=FakeAuditStore(down=True))
                    self.assertEqual((s.state, s.writes_ready, s.store_compared), ("serving", not marker, False))
                    s.close()
                    c = self.chains()
                    self.assertEqual(sorted(c), [0, 1, 2])  # the intent, and its outcome once
                    fake = FakeAuditStore(at(0, ZERO, 9 if "marker" in point else 2, c[2]))
                    s = self.start(store=fake)
                    self.assertEqual((s.store_compared, s.writes_ready), ("commit" in point,) * 2)
                    self.assertEqual(len(fake.calls), int(not marker))
                    self.assertEqual(sorted(self.chains()), [0, 1, 2])
                    s.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        _child(*sys.argv[2:5])
    else:
        unittest.main()
