"""PLT-028 slice 2b-6i: a passing read error never locks the log for good (the partner's answers of 2026-12-25 09:41Z).

During a start of an old file, an error that only says SQLite could not read now (BUSY, IOERR and its forms, now also
IOERR_CORRUPTFS, a full disk, a `MemoryError`) ends the start in steps 4 to 7, the usage rewrite, TX6, the read of the
source key and before TX0's COMMIT as `StartInterrupted`: one page `start_interrupted`, no marker, and the next start
checks the whole file again. Damage keeps what it did: CORRUPT and NOTADB `corrupt`; SHORT_READ, DATA, a failed check of
the rows, an I/O error on COMMIT and a ROLLBACK that did not take `.failed`. Step 5 of a file the start created ends
the same way, on COMMIT too, once its rule (F9) is kept on disk (#1063, the partner's answer of 2026-12-26 14:11Z).
The last test makes each statement of a start fail once and starts again.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import tempfile
import sqlite3
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b4 as b4  # noqa: E402
import test_plt_028_audit_spool_slice2b5 as b5  # noqa: E402
import test_plt_028_audit_spool_slice2b6h as h  # noqa: E402

from gateway.spool import MainFileUnseen, SpoolFailedClosed, SpoolFile, StartInterrupted  # noqa: E402
from gateway.spool import reconcile, stops, store as store_module  # noqa: E402
from gateway.spool.constants import CHAIN_ZERO  # noqa: E402

err, FIELDS, OK = h.err, h.FIELDS, {"status": 200}
SWEEP = ("SQLITE_BUSY", "SQLITE_IOERR_READ", "SQLITE_IOERR_CORRUPTFS")
DAMAGE = (("SQLITE_CORRUPT", "corrupt"), ("SQLITE_NOTADB", "corrupt"), ("SQLITE_IOERR_SHORT_READ", "failed_closed"),
          ("SQLITE_IOERR_DATA", "failed_closed"))


ROTATE = SWEEP + ("SQLITE_FULL", "MemoryError")  # the five codes of the deeper sweeps


def make(code: str) -> BaseException:
    return MemoryError() if code == "MemoryError" else err(code)


def answering(answer):
    """A store that gives `answer` (None: no checkpoint) to every question."""
    fake = b5.FakeAuditStore()
    fake.answer = lambda: answer
    return fake


ZERO = b4.at(0, CHAIN_ZERO, 0, CHAIN_ZERO)


class Faults:
    """Counts every `execute` and `executemany` (kind "execute") or the first fetch of each cursor (kind "fetch") of every
    connection opened while it is patched in; the `at`-th raises. `phases` names the start's method each one ran in."""

    def __init__(self, at: int = 0, code: str = "", kind: str = "execute") -> None:
        self.at, self.code, self.kind, self.seen, self.fired, self.active = at, code, kind, [], None, True
        self.phase, self.phases = "", []

    def hit(self, sql: str, kind: str = "execute") -> None:
        if not self.active or kind != self.kind:
            return
        self.seen.append(sql)
        self.phases.append(self.phase)
        if len(self.seen) == self.at:
            self.fired = sql
            raise make(self.code)

    def patch(self):
        faults, real = self, sqlite3.connect

        class First:
            """A cursor whose first fetch counts as one fault point (2b-6i review L5)."""

            def __init__(self, cur, sql):
                self._cur, self._sql, self._done = cur, sql, False

            def _first(self):
                if not self._done:
                    self._done = True
                    faults.hit(self._sql, "fetch")

            def fetchone(self):
                self._first()
                return self._cur.fetchone()

            def fetchall(self):
                self._first()
                return self._cur.fetchall()

            def fetchmany(self, *a):
                self._first()
                return self._cur.fetchmany(*a)

            def __iter__(self):
                return self

            def __next__(self):
                self._first()
                return next(self._cur)

            def __getattr__(self, attr):
                return getattr(self._cur, attr)

        class Conn(sqlite3.Connection):
            def execute(self, sql, *a):
                faults.hit(sql)
                cur = super().execute(sql, *a)
                return First(cur, sql) if faults.kind == "fetch" and faults.active else cur

            def executemany(self, sql, *a):
                faults.hit(sql)
                return super().executemany(sql, *a)

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch("sqlite3.connect", lambda *a, **kw: real(*a, factory=Conn, **kw)))
        for name in ("_create", "_tx0", "_step4", "_step5", "_step6", "_step7"):
            stack.enter_context(mock.patch.object(SpoolFile, name, self._labelled(name, getattr(SpoolFile, name))))
        return stack

    def _labelled(self, name, method):
        faults = self

        def run(spool, *a, **kw):
            before, faults.phase = faults.phase, name
            try:
                return method(spool, *a, **kw)
            finally:
                faults.phase = before

        return run


class Case(h.Case):
    def old_file(self, stream: str = "tenant") -> None:
        """Two open rows (so TX6 runs twice), one closed row and a wrong `usage` (so the usage rewrite runs)."""
        s = self.start()
        for audit_id in ("a1", "a2", "a3"):
            s.write_intent(audit_id, "t1", FIELDS)
        s.write_outcome("a3", OK)
        s.close()
        self.raw_write("UPDATE usage SET units = 99")

    def store(self):
        return b5.FakeAuditStore()

    def interrupted(self, reason: str, **kw) -> None:
        pages, s, exc = self.start_with_pager(**kw)
        self.assertIsNone(s)
        self.assertIsInstance(exc, StartInterrupted)
        pages = [p for p in pages if p[0] not in ("usage_mismatch_rewritten", "spool_created")]  # normal pages before
        self.assertEqual(pages, [("start_interrupted", f"tenant: {reason}")])
        self.no_marker()

    def outcome(self, **kw) -> tuple[str, str, bool]:
        s = self.start(**kw)
        found = (s.state, s.reason, os.path.exists(self.db + ".failed"))
        s.close()
        return found

    def served_once_each(self) -> None:
        """The next start serves; afterwards one row per (audit_id, phase) and no open row left."""
        s = self.start(store=self.store())
        self.assertEqual((s.state, s.reason), ("serving", ""), s.pages)
        s.close()
        self.assertEqual(self.counts(), (6, 0, 0))

    def counts(self) -> tuple[int, int, int]:
        conn = sqlite3.connect("file:" + self.db + "?mode=ro", uri=True)
        try:
            return conn.execute(
                "SELECT (SELECT count(*) FROM records WHERE phase IN ('intent','outcome')), (SELECT count(*) FROM "
                "(SELECT 1 FROM records WHERE phase IN ('intent','outcome') GROUP BY audit_id, phase HAVING count(*) > 1)),"
                " (SELECT count(*) FROM open_intents)").fetchone()
        finally:
            conn.close()


def source_key(error: BaseException):
    """`_head` fails only in the read of the source key, the one call outside a transaction (TX6 calls it inside)."""
    real = SpoolFile._head

    def head(conn):
        if not conn.in_transaction:
            raise error
        return real(conn)

    return mock.patch.object(SpoolFile, "_head", staticmethod(head))


class StepTests(Case):
    """Points 1 and 2: step 5, TX6 and the source key as steps 4 and 7; CORRUPTFS passing everywhere."""

    def test_step5_tx6_and_source_key_end_the_start_without_a_marker(self) -> None:
        targets = {"step5": lambda e: mock.patch.object(store_module, "read_snapshot", side_effect=e),
                   "tx6": lambda e: mock.patch.object(SpoolFile, "_close_open_row", side_effect=e),
                   "source_key": source_key,
                   "step4_usage_rewrite": lambda e: mock.patch.object(SpoolFile, "_rewrite_usage", side_effect=e)}
        for step, target in targets.items():
            for name in SWEEP + ("SQLITE_FULL",):  # FULL: 2b-6i review L3 (step 5 of an old file too)
                with self.subTest(step=step, code=name):
                    self.clear()
                    self.old_file()
                    with target(err(name)):
                        self.interrupted(f"{step}:{name}", store=self.store())
                    self.served_once_each()

    def test_a_full_disk_on_the_commit_of_step_5_of_an_old_file_writes_no_marker(self) -> None:
        """2b-6i review L3: rolled back (the ROLLBACK took), so `SpoolFull`, passing as in the usage rewrite and TX6."""
        self.old_file()
        with h.fail_sql("step5", "COMMIT", err("SQLITE_FULL")):
            self.interrupted("step5:SQLITE_FULL", store=self.store())
        self.served_once_each()

    def test_damage_in_the_same_steps_keeps_what_it_did(self) -> None:
        """Point 7's counterpart. In TX6 an error goes through `_transaction`: CORRUPT stops it there (`tx6:`), any other
        error is `tx6_failed:<id>:SpoolError`; step 5 likewise (`step5:SpoolError`)."""
        for name, state in DAMAGE:
            for step, target, reason in (
                    ("step5", mock.patch.object(store_module, "read_snapshot", side_effect=err(name)),
                     f"step5:{name}" if state == "corrupt" else "step5:SpoolError"),  # in `_transaction`, as TX6
                    ("source_key", source_key(err(name)), f"source_key:{name}"),
                    ("tx6", mock.patch.object(SpoolFile, "_close_open_row", side_effect=err(name)),
                     f"tx6:{name}" if state == "corrupt" else "tx6_failed:a1:SpoolError")):
                with self.subTest(step=step, code=name):
                    self.clear()
                    self.old_file()
                    with target:
                        found = self.outcome(store=self.store())
                    self.assertEqual(found, (state, reason, state == "failed_closed"))

    def test_a_failed_row_check_commit_errors_and_a_rollback_that_did_not_take_keep_the_marker(self) -> None:
        self.old_file()
        self.raw_write("UPDATE records SET chain = zeroblob(32) WHERE seq = 1")
        with mock.patch("gateway.spool.spool.verify_file", side_effect=err("SQLITE_BUSY")):
            self.interrupted("step4:SQLITE_BUSY")  # a passing error first: no marker, and nothing served
        self.assertEqual(self.outcome()[0::2], ("failed_closed", True))  # then the tampered row: `.failed`
        for step in ("tx6", "usage_rewrite", "step5"):
            for code in ("SQLITE_IOERR_READ", "SQLITE_BUSY", "SQLITE_IOERR_CORRUPTFS"):
                with self.subTest(step=step, commit=code):
                    self.clear()
                    self.old_file()
                    with h.fail_sql(step, "COMMIT", err(code)):
                        found = self.outcome(store=self.store())
                    self.assertEqual((found[0], found[2]), ("failed_closed", True), found)
        self.clear()
        self.old_file()
        real_tx = SpoolFile._transaction

        def run(spool, name, fn, **kw):  # a passing error in TX6, and its ROLLBACK fails too
            if name != "tx6":
                return real_tx(spool, name, fn, **kw)
            real = spool._conn

            class Proxy:
                def __getattr__(self, attr):
                    return getattr(real, attr)

                def execute(self, statement, *args):
                    if statement in ("SELECT epoch FROM owner WHERE one = 1", "ROLLBACK"):
                        raise err("SQLITE_BUSY")
                    return real.execute(statement, *args)

            spool._conn = Proxy()
            return real_tx(spool, name, fn, **kw)

        with mock.patch.object(SpoolFile, "_transaction", run):
            self.assertEqual(self.outcome(), ("failed_closed", "tx6_rollback_failed:SQLITE_BUSY", True))

    def test_a_partial_tx6_counts_nothing_twice(self) -> None:
        """TX6 closed `a1`, then a passing error at `a2`: the next start closes only `a2`."""
        self.old_file()
        real, calls = SpoolFile._close_open_row, []

        def close_row(spool, conn, audit_id, *a, **kw):
            calls.append(audit_id)
            if audit_id == "a2":
                raise err("SQLITE_IOERR_READ")
            return real(spool, conn, audit_id, *a, **kw)

        with mock.patch.object(SpoolFile, "_close_open_row", close_row):
            self.interrupted("tx6:SQLITE_IOERR_READ")
        self.assertEqual((calls, self.counts()), (["a1", "a2"], (5, 0, 1)))
        s = self.start(store=self.store())  # the usage rewrite committed in the first start: not redone
        self.assertNotIn("usage_mismatch_rewritten", [p[0] for p in s.pages])
        s.close()
        self.served_once_each()

    def test_step5_of_a_new_file_writes_no_failed_marker_and_any_answer_stops_first(self) -> None:
        """#1063: a passing error in step 5 of a file this start created, on COMMIT too, leaves no `.failed`; with any
        store answer the stop marker is on disk before the first statement, pages once and holds at the next start."""
        answers = {"none": None, "0/0": ZERO, "above 0": b4.at(0, CHAIN_ZERO, 9, b"\x01" * 32), "malformed": "x",
                   "another stream": b4.at(0, CHAIN_ZERO, 0, CHAIN_ZERO, stream="preauth")}
        for label, answer in answers.items():
            for sql in ("BEGIN IMMEDIATE", "COMMIT"):
                for code in ("SQLITE_BUSY", "SQLITE_FULL", "MemoryError"):
                    with self.subTest(answer=label, sql=sql, code=code):
                        self.clear()
                        with h.fail_sql("step5", sql, make(code)):
                            pages, s, exc = self.start_with_pager(store=answering(answer))
                        self.assertIsInstance(exc, StartInterrupted)
                        self.assertIn(("start_interrupted", f"tenant: step5:{code}"), pages)
                        self.assertFalse(os.path.exists(self.db + ".failed"))
                        stopped = answer is not None
                        self.assertEqual(os.path.exists(self.db + ".wt_stopped.store_mismatch"), stopped)
                        self.assertEqual([p[0] for p in pages].count("write_through_stopped"), int(stopped))
                        s = self.start(store=answering(answer))
                        self.assertEqual((s.state, s.stop_reasons()), ("serving", ("store_mismatch",) * stopped))
                        s.close()

    def test_a_new_file_keeps_the_failed_marker_when_its_stop_marker_is_not_written(self) -> None:
        real = os.open

        def only_the_stop_marker_fails(path, *a):
            if "wt_stopped" in path:
                raise OSError(28, "No space left on device")
            return real(path, *a)

        with mock.patch.object(stops.os, "open", only_the_stop_marker_fails), \
                h.fail_sql("step5", "BEGIN IMMEDIATE", err("SQLITE_BUSY")):
            found = self.outcome(store=answering(ZERO))
        self.assertEqual(found, ("failed_closed", "step5:SpoolError", True))

    def in_step5(self, look):
        """Patches the look at the main file to `look(spool)` from step 5 on."""
        real5, real_now = SpoolFile._step5, SpoolFile._main_file_now

        def step5(spool):
            spool.in5 = True
            return real5(spool)

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(SpoolFile, "_step5", step5))
        now = lambda spool: look(spool) if getattr(spool, "in5", False) else real_now(spool)  # noqa: E731
        stack.enter_context(mock.patch.object(SpoolFile, "_main_file_now", now))
        return stack

    def test_a_new_file_swapped_before_step_5_gets_no_stop_marker(self) -> None:
        with self.in_step5(lambda spool: "replaced"):
            s = self.start(store=answering(ZERO))
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        self.assertFalse(os.path.exists(self.db + ".wt_stopped.store_mismatch"))

    def test_a_failing_look_in_step_5_of_a_new_file_still_writes_the_stop_marker_first(self) -> None:
        def look(spool):
            raise MainFileUnseen.of("the database file", OSError(5, "Input/output error"))

        with self.in_step5(look):
            pages, s, exc = self.start_with_pager(store=answering(ZERO))
        self.assertIsInstance(exc, MainFileUnseen)
        kinds = ("write_through_stopped", "main_file_unseen", "failed_closed")
        self.assertEqual([p[0] for p in pages if p[0] in kinds], ["main_file_unseen", "write_through_stopped"])
        found = [os.path.exists(self.db + m) for m in (".wt_stopped.store_mismatch", ".failed")]
        self.assertEqual(found, [True, False])
        s = self.start(store=answering(ZERO))
        self.assertEqual((s.state, s.stop_reasons()), ("serving", ("store_mismatch",)))

    def test_damage_in_step_5_of_a_new_file_keeps_what_it_did(self) -> None:
        epoch = "SELECT epoch FROM owner WHERE one = 1"
        for answer in (None, ZERO):
            for name, state in DAMAGE + (("SQLITE_READONLY_DBMOVED", "failed_closed"), ("rollback", "failed_closed")):
                with self.subTest(answer=answer, code=name):
                    self.clear()
                    rollback = mock.patch.object(SpoolFile, "_rollback", staticmethod(lambda conn: None))
                    with h.fail_sql("step5", epoch, err("SQLITE_BUSY" if name == "rollback" else name)), \
                            rollback if name == "rollback" else contextlib.nullcontext():
                        found = self.outcome(store=answering(answer))
                    reason = {"corrupt": f"step5:{name}", "failed_closed": "step5:SpoolError"}[state]
                    if name == "rollback":
                        reason = "step5_rollback_failed:SQLITE_BUSY"
                    self.assertEqual(found, (state, reason, state == "failed_closed"))

    def test_a_late_answer_for_a_new_file_stops_and_pages_though_the_read_fails(self) -> None:
        fake = answering(ZERO)
        fake.down = True
        s = self.start(store=fake)
        with h.fail_sql("step5", "BEGIN IMMEDIATE", err("SQLITE_BUSY")):
            fake.down = False
            self.ticks.release(2)  # the failed compare, then the wait that finds the stop
            self.get(self.ended)
        self.assertEqual((s.state, s.stop_reasons()), ("serving", ("store_mismatch",)))
        self.assertTrue(os.path.exists(self.db + ".wt_stopped.store_mismatch"))
        self.assertEqual([p for p in s.pages if p[0] == "write_through_stopped"],
                         [("write_through_stopped",
                           "tenant: store_mismatch: fresh_file_but_the_store_has_a_checkpoint")])
        s.close()

    def test_a_fresh_file_in_the_other_steps_writes_no_marker(self) -> None:
        """#1063's rule for steps 4 and 7 held for a fresh file; so does the new one for the source key."""
        for step, target in (("step4", mock.patch("gateway.spool.spool.verify_file", side_effect=err("SQLITE_BUSY"))),
                             ("source_key", source_key(err("SQLITE_BUSY"))),
                             ("step7", mock.patch.object(reconcile, "read_local", side_effect=err("SQLITE_BUSY")))):
            with self.subTest(step=step):
                self.clear()
                with target:
                    self.interrupted(f"{step}:SQLITE_BUSY", store=self.store())
                s = self.start(store=self.store())
                self.assertEqual((s.state, s.reason), ("serving", ""))
                s.close()

    def test_each_new_way_out_cleans_up_so_a_second_start_in_this_process_works(self) -> None:
        self.old_file()
        for target in (mock.patch.object(store_module, "read_snapshot", side_effect=err("SQLITE_BUSY")),
                       mock.patch.object(SpoolFile, "_close_open_row", side_effect=MemoryError()),
                       source_key(err("SQLITE_IOERR_CORRUPTFS"))):
            with self.subTest(target=target.attribute), target:
                with self.assertRaises(StartInterrupted):
                    self.start(store=self.store())
        deadline = time.monotonic() + 5
        while any(t.name.startswith("spool-") for t in threading.enumerate()) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual([t.name for t in threading.enumerate() if t.name.startswith("spool-")], [])
        self.served_once_each()

    def test_a_serving_file_never_raises_start_interrupted(self) -> None:
        """A deferred step 7 with a passing error or a `MemoryError` stays undecided, the file serving and unmarked."""
        self.old_file()
        s = self.start(store=self.store())
        for error in (err("SQLITE_IOERR_CORRUPTFS"), MemoryError()):
            with self.subTest(error=type(error).__name__), mock.patch.object(reconcile, "read_local", side_effect=error):
                self.assertFalse(s._step7("serving"))
                self.assertEqual((s.state, s.reason), ("serving", ""))
        # No caller passes a passing error to `_start_failed` while serving today; the state gate keeps it so.
        self.assertIsNone(s._interrupt_if_passing("read_batch", err("SQLITE_BUSY")))
        s.close()
        self.no_marker()


class MemoryAndTx0Tests(Case):
    """Points 3 and 4."""

    def test_memory_error_in_steps_4_to_7(self) -> None:
        for step, target in (("step4", mock.patch("gateway.spool.spool.verify_file", side_effect=MemoryError())),
                             ("step5", mock.patch.object(store_module, "read_snapshot", side_effect=MemoryError())),
                             ("tx6", mock.patch.object(SpoolFile, "_close_open_row", side_effect=MemoryError())),
                             ("source_key", source_key(MemoryError())),
                             ("step7", mock.patch.object(reconcile, "read_local", side_effect=MemoryError()))):
            with self.subTest(step=step):
                self.clear()
                self.old_file()
                with target:
                    self.interrupted(f"{step}:MemoryError", store=self.store())
                self.served_once_each()

    def test_memory_error_on_commit_keeps_the_marker(self) -> None:
        """SQLITE_NOMEM on COMMIT: rolled back and `at_commit`, as any other error there."""
        self.old_file()
        with h.fail_sql("tx6", "COMMIT", MemoryError()):
            self.assertEqual(self.outcome(), ("failed_closed", "tx6_failed:a1:SpoolError", True))

    def test_memory_error_in_the_open_or_tx0_pages(self) -> None:
        for point in ("open.after_connect", "tx0.before_commit"):
            with self.subTest(point=point):
                self.clear()
                self.old_file()

                def hook(at, point=point):
                    if at == point:
                        raise MemoryError()

                pages, s, exc = self.start_with_pager(test_hook=hook, environment="test")
                self.assertIsInstance(exc, MemoryError)
                self.assertEqual(pages, [("start_interrupted", "tenant: start:MemoryError")])
                self.no_marker()
                self.served_once_each()

    def test_tx0_pages_a_passing_error_before_commit_as_interrupted(self) -> None:
        for sql, code, want in (("BEGIN IMMEDIATE", "SQLITE_BUSY", "interrupted"),
                                ("BEGIN IMMEDIATE", "SQLITE_CORRUPT", "corrupt"),
                                ("COMMIT", "SQLITE_BUSY", "corrupt")):  # whether COMMIT took is not known: as before
            with self.subTest(sql=sql, code=code):
                self.clear()
                self.old_file()
                faults = Faults()
                faults.code = code
                with faults.patch():
                    def hook(at):  # the next statement on the start's connection is TX0's `sql`
                        if at == "tx0.before_begin" and sql == "BEGIN IMMEDIATE":
                            faults.at = len(faults.seen) + 1
                        elif at == "tx0.before_commit" and sql == "COMMIT":
                            faults.at = len(faults.seen) + 1
                    pages, s, exc = self.start_with_pager(test_hook=hook, environment="test")
                self.assertEqual(faults.fired, sql)
                if want == "interrupted":
                    self.assertIsInstance(exc, StartInterrupted)
                    self.assertEqual(pages, [("start_interrupted", f"tenant: tx0:{code}")])
                else:
                    self.assertEqual((s.state, s.reason), ("corrupt", f"tx0:{code}"))
                    s.close()
                self.no_marker()
                self.served_once_each()


class RollbackTests(Case):
    """2b-6i review M1 and L1: a ROLLBACK that fails, also with a `MemoryError` (SQLITE_NOMEM), did not take."""

    def test_memory_error_on_rollback_at_start_keeps_the_marker(self) -> None:
        for reason, first in (
                ("tx6_commit_unresolved", h.fail_sql("tx6", "COMMIT", MemoryError())),
                ("usage_rewrite_rollback_failed:SQLITE_BUSY",
                 mock.patch.object(SpoolFile, "_rewrite_usage", side_effect=err("SQLITE_BUSY")))):
            name = reason.split("_commit")[0].split("_rollback")[0]
            with self.subTest(reason=reason):
                self.clear()
                self.old_file()
                with first, h.fail_sql(name, "ROLLBACK", MemoryError()):
                    found = self.outcome(store=self.store())
                self.assertEqual(found, ("failed_closed", reason, True))
                self.assertEqual(self.outcome()[:2], ("failed_closed", "failed_marker_present"))

    def test_memory_error_on_rollback_while_serving_fails_closed(self) -> None:
        """Before the fix a raw `MemoryError` left `_transaction` with the transaction open and the file serving; now the
        rule of a ROLLBACK that did not take holds (#814 item 2): `failed_closed` with `.failed`."""
        for reason, first in (
                ("tx1_rollback_failed:SQLITE_BUSY", h.fail_sql("tx1", "SELECT epoch FROM owner WHERE one = 1",
                                                                err("SQLITE_BUSY"))),
                ("tx1_commit_unresolved", h.fail_sql("tx1", "COMMIT", MemoryError()))):
            with self.subTest(reason=reason):
                self.clear()
                s = self.start(store=self.store())
                with first, h.fail_sql("tx1", "ROLLBACK", MemoryError()), self.assertRaises(SpoolFailedClosed):
                    s.write_intent("a1", "t1", FIELDS)
                self.assertEqual((s.state, s.reason, os.path.exists(self.db + ".failed")),
                                 ("failed_closed", reason, True))
                s.close()
                self.assertEqual(self.outcome()[:2], ("failed_closed", "failed_marker_present"))

    def test_tx0_rollback_that_fails_pages_corrupt(self) -> None:
        """L1: TX0's UPDATE is BUSY, then its ROLLBACK fails (BUSY, or a `MemoryError`): the transaction may still be open,
        so not `start_interrupted` but `corrupt` `tx0:SQLITE_BUSY`, no marker; the next start serves."""
        for rollback in (err("SQLITE_BUSY"), MemoryError()):
            with self.subTest(rollback=type(rollback).__name__):
                self.clear()
                self.old_file()
                rules, real = {}, sqlite3.connect

                class Conn(sqlite3.Connection):
                    def execute(self, sql, *a):
                        for prefix, error in rules.items():
                            if sql.startswith(prefix):
                                raise error
                        return super().execute(sql, *a)

                def hook(at):
                    if at == "tx0.before_begin":
                        rules.update({"UPDATE owner": err("SQLITE_BUSY"), "ROLLBACK": rollback})

                with mock.patch("sqlite3.connect", lambda *a, **kw: real(*a, factory=Conn, **kw)):
                    pages, s, exc = self.start_with_pager(test_hook=hook, environment="test")
                rules.clear()
                self.assertIsNone(exc)
                self.assertEqual((s.state, s.reason), ("corrupt", "tx0:SQLITE_BUSY"))
                self.assertNotIn("start_interrupted", [p[0] for p in pages])
                s.close()
                self.no_marker()
                self.served_once_each()


class OnTmpfs(Case):
    """The sweeps make their faults in Python, so the disk adds nothing but time: on tmpfs where there is one."""

    def setUp(self) -> None:
        super().setUp()
        if os.path.isdir("/dev/shm"):
            self._tmp.cleanup()
            self._tmp = tempfile.TemporaryDirectory(dir="/dev/shm")
            self.dir = self._tmp.name
            self.db = os.path.join(self.dir, "spool-tenant.db")


class EveryStatementTests(OnTmpfs):
    """Point 8: each statement of a start (both connections, the open to step 7) fails once with each code; the next
    start, without the fault, serves every record once. On purpose kept: `.failed` after a fault on the COMMIT of step 5,
    the usage rewrite or TX6 (an I/O error on COMMIT fails closed, any other error there is `at_commit`)."""

    def test_every_statement_once(self) -> None:
        self.old_file()
        saved = {n: Path(self.dir, n).read_bytes() for n in os.listdir(self.dir) if n.startswith("spool-tenant.db")
                 and not n.endswith((".lock", "-shm"))}
        clean = Faults()
        with clean.patch():
            _, s, _ = self.start_with_pager(store=self.store())  # not `start`, which flushes afterwards
        clean.active = False
        self.assertEqual(s.state, "serving")
        s.close()
        self.assertEqual(self.counts(), (6, 0, 0))
        commits = [i for i, sql in enumerate(clean.seen, 1) if sql == "COMMIT"]
        tx0_commit, kept = commits[0], set(commits[1:])  # old file: no `_create`, so the first COMMIT is TX0's
        self.assertGreaterEqual(len(clean.seen), 60, clean.seen)
        self.assertEqual(len(kept), 4, [clean.seen[i - 2] for i in sorted(kept)])  # usage rewrite, step 5, TX6 twice
        for code in SWEEP:
            for at in range(1, len(clean.seen) + 1):
                with self.subTest(code=code, at=at, sql=clean.seen[at - 1]):
                    self.clear()
                    for n, data in saved.items():
                        Path(self.dir, n).write_bytes(data)
                    faults = Faults(at, code)
                    with faults.patch():
                        pages, s, exc = self.start_with_pager(store=self.store())
                    faults.active = False
                    self.assertEqual(faults.fired, clean.seen[at - 1])
                    if s is not None:
                        self.assertNotEqual(s.state, "serving", s.pages)
                        s.close()
                    marked = os.path.exists(self.db + ".failed")
                    self.assertEqual(marked, at in kept, (exc, s and s.reason))
                    self.assertFalse(os.path.exists(self.db + ".corrupt"))
                    if marked:
                        self.assertEqual(self.outcome()[:2], ("failed_closed", "failed_marker_present"))
                    else:
                        self.served_once_each()
        self.assertNotIn(tx0_commit, kept)


class DeeperSweepTests(OnTmpfs):
    """2b-6i review L5: FULL and `MemoryError` at every statement; each of the five codes of `ROTATE` at the first fetch
    of every cursor, at every statement of a fresh file and at every statement of an old file with a wrong store answer."""

    def sweep(self, store, cases, kind="execute"):
        """Runs `cases(clean)` = [(at, code)] once each from the saved files; yields (at, code, clean, faulted start, its
        marker, the next start). The next start runs without faults and with a fresh `store()`."""
        saved = {n: Path(self.dir, n).read_bytes() for n in os.listdir(self.dir) if n.startswith("spool-tenant.db")
                 and not n.endswith((".lock", "-shm"))}
        for _ in range(2):  # the first start of a process also builds the reference schema (schema.py): not counted
            self.clear()
            for n, data in saved.items():
                Path(self.dir, n).write_bytes(data)
            clean = Faults(kind=kind)
            with clean.patch():
                _, s, _ = self.start_with_pager(store=store())
            clean.active = False
            s.close()
        for at, code in cases(clean):
            self.clear()
            for n, data in saved.items():
                Path(self.dir, n).write_bytes(data)
            faults = Faults(at, code, kind)
            with faults.patch():
                pages, s, exc = self.start_with_pager(store=store())
            faults.active = False
            del exc  # its traceback would keep the faulted start's cursors alive
            self.assertEqual(faults.fired, clean.seen[at - 1], (at, code))
            first = s and (s.state, s.reason)
            if s is not None:
                s.close()
            marked = os.path.exists(self.db + ".failed")
            pages, nxt, exc2 = self.start_with_pager(store=store())
            yield at, code, clean, first, marked, nxt, exc2
            if nxt is not None:
                nxt.close()

    @staticmethod
    def kept(clean, code):
        """`.failed` on purpose: a fault on the COMMIT of the usage rewrite, step 5 or TX6, but a full disk (rolled back)."""
        commits = [i for i, sql in enumerate(clean.seen, 1) if sql == "COMMIT" and clean.phases[i - 1] != "_tx0"]
        return set() if code == "SQLITE_FULL" else set(commits)

    def test_full_and_memory_error_at_every_statement(self) -> None:
        self.old_file()
        runs = 0
        for at, code, clean, first, marked, nxt, exc in self.sweep(
                self.store, lambda c: [(at, code) for at in range(1, len(c.seen) + 1)
                                       for code in ("SQLITE_FULL", "MemoryError")]):
            runs += 1
            with self.subTest(at=at, code=code, sql=clean.seen[at - 1]):
                self.assertNotEqual(first and first[0], "serving")
                self.assertEqual(marked, at in self.kept(clean, code), first)
                self.assertFalse(os.path.exists(self.db + ".corrupt"))
                if marked:
                    self.assertEqual((nxt.state, nxt.reason), ("failed_closed", "failed_marker_present"))
                else:
                    self.assertEqual((nxt.state, nxt.reason), ("serving", ""), (first, exc))
                    nxt.close()
                    self.assertEqual(self.counts(), (6, 0, 0))
        self.assertGreaterEqual(runs, 120)

    def test_first_fetch_of_every_cursor(self) -> None:
        self.old_file()
        runs = 0
        for at, code, clean, first, marked, nxt, exc in self.sweep(
                self.store, lambda c: [(at, code) for at in range(1, len(c.seen) + 1) for code in ROTATE], "fetch"):
            runs += 1
            with self.subTest(at=at, code=code, sql=clean.seen[at - 1]):
                self.assertNotEqual(first and first[0], "serving")
                self.assertFalse(marked, first)  # a fetch is never a COMMIT
                self.assertEqual((nxt.state, nxt.reason), ("serving", ""), (first, exc))
                nxt.close()
                self.assertEqual(self.counts(), (6, 0, 0))
        self.assertGreaterEqual(runs, 150)

    def test_a_fresh_file(self) -> None:
        """A fault up to the COMMIT of `_create` leaves the cut-off first start (runbook, Known gaps: refused at every start,
        no records); an I/O error on step 5's COMMIT keeps `.failed`; every other one serves (#1063)."""
        runs = 0
        for at, code, clean, first, marked, nxt, exc in self.sweep(
                self.store, lambda c: [(at, code) for at in range(1, len(c.seen) + 1) for code in ROTATE]):
            runs += 1
            phase = clean.phases[at - 1]
            schema = clean.phases.index("_create") + clean.seen[clean.phases.index("_create"):].index("COMMIT") + 1
            with self.subTest(at=at, code=code, sql=clean.seen[at - 1], phase=phase):
                self.assertNotEqual(first and first[0], "serving")
                commit5 = phase == "_step5" and clean.seen[at - 1] == "COMMIT"
                self.assertEqual(marked, commit5 and "IOERR" in code, first)
                if at <= schema:
                    self.assertEqual((nxt.state, nxt.reason in ("file_under_one_page", "schema_objects")),
                                     ("corrupt", True), (first, exc))
                elif not marked:
                    self.assertEqual((nxt.state, nxt.reason), ("serving", ""), (first, exc))
        self.assertGreaterEqual(runs, 400)

    def test_a_fresh_file_with_a_store_answer(self) -> None:
        """#1063: a fault from step 5 on keeps `store_mismatch` at every later start (`.failed` only for an I/O error on
        its COMMIT); one before step 5 leaves a file the next start takes as old, which passes a 0/0 answer."""
        runs = 0
        for at, code, clean, first, marked, nxt, exc in self.sweep(
                lambda: answering(ZERO), lambda c: [(at, code) for at in range(1, len(c.seen) + 1) for code in ROTATE]):
            runs += 1
            step5 = clean.phases.index("_step5") + 1
            schema = clean.phases.index("_create") + clean.seen[clean.phases.index("_create"):].index("COMMIT") + 1
            with self.subTest(at=at, code=code, sql=clean.seen[at - 1], phase=clean.phases[at - 1]):
                self.assertNotEqual(first and first[0], "serving")
                commit5 = clean.phases[at - 1] == "_step5" and clean.seen[at - 1] == "COMMIT"
                self.assertEqual(marked, commit5 and "IOERR" in code, first)
                if at > schema and not marked:
                    self.assertEqual((nxt.state, nxt.stop_reasons()), ("serving", ("store_mismatch",) * (at >= step5)))
        self.assertGreaterEqual(runs, 250)

    def test_a_wrong_store_answer(self) -> None:
        """The store holds more than the file: a start that serves has always stopped `write_through` for it."""
        self.old_file()
        wrong = lambda: b5.FakeAuditStore(b4.at(0, CHAIN_ZERO, 99, b"\x01" * 32))  # noqa: E731
        runs = 0
        for at, code, clean, first, marked, nxt, exc in self.sweep(
                wrong, lambda c: [(at, code) for at in range(1, len(c.seen) + 1) for code in ROTATE]):
            runs += 1
            with self.subTest(at=at, code=code, sql=clean.seen[at - 1]):
                self.assertNotEqual(first and first[0], "serving")
                self.assertEqual(marked, at in self.kept(clean, code), first)
                if not marked:
                    self.assertEqual((nxt.state, nxt.stop_reasons()), ("serving", ("store_mismatch",)), (first, exc))
        self.assertGreaterEqual(runs, 350)


if __name__ == "__main__":
    unittest.main()
