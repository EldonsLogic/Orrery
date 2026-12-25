"""PLT-028 slice 2b-6i: a passing read error never locks the log for good (the partner's answers of 2026-12-25 09:41Z).

During a start of an old file, an error that only says SQLite could not read now (BUSY, IOERR and its forms, now also
IOERR_CORRUPTFS, a full disk, a `MemoryError`) ends the start in steps 4 to 7, the usage rewrite, TX6, the read of the
source key and before TX0's COMMIT as `StartInterrupted`: one page `start_interrupted`, no marker, and the next start
checks the whole file again. Damage keeps what it did: CORRUPT and NOTADB `corrupt`; SHORT_READ, DATA, a failed check of
the rows, an I/O error on COMMIT and a ROLLBACK that did not take `.failed`. Step 5 of a file the start created keeps
`.failed` (F9).
The last test makes each statement of a start fail once and starts again.
"""
from __future__ import annotations

import os
from pathlib import Path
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

from gateway.spool import SpoolFile, StartInterrupted  # noqa: E402
from gateway.spool import reconcile, store as store_module  # noqa: E402
from gateway.spool.constants import CHAIN_ZERO  # noqa: E402

err, FIELDS, OK = h.err, h.FIELDS, {"status": 200}
SWEEP = ("SQLITE_BUSY", "SQLITE_IOERR_READ", "SQLITE_IOERR_CORRUPTFS")
DAMAGE = (("SQLITE_CORRUPT", "corrupt"), ("SQLITE_NOTADB", "corrupt"), ("SQLITE_IOERR_SHORT_READ", "failed_closed"),
          ("SQLITE_IOERR_DATA", "failed_closed"))


class Faults:
    """Counts every `execute` and `executemany` of every connection opened while it is patched in; the `at`-th raises."""

    def __init__(self, at: int = 0, code: str = "") -> None:
        self.at, self.code, self.seen, self.fired, self.active = at, code, [], None, True

    def hit(self, sql: str) -> None:
        if not self.active:
            return
        self.seen.append(sql)
        if len(self.seen) == self.at:
            self.fired = sql
            raise err(self.code)

    def patch(self):
        faults, real = self, sqlite3.connect

        class Conn(sqlite3.Connection):
            def execute(self, sql, *a):
                faults.hit(sql)
                return super().execute(sql, *a)

            def executemany(self, sql, *a):
                faults.hit(sql)
                return super().executemany(sql, *a)

        return mock.patch("sqlite3.connect", lambda *a, **kw: real(*a, factory=Conn, **kw))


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
            for name in SWEEP:
                with self.subTest(step=step, code=name):
                    self.clear()
                    self.old_file()
                    with target(err(name)):
                        self.interrupted(f"{step}:{name}", store=self.store())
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

    def test_step5_of_a_file_this_start_created_keeps_the_marker(self) -> None:
        """F9: step 5 of a fresh file refuses any store checkpoint (a 0/0 one too), and only this start knows the file is
        fresh."""
        with h.fail_sql("step5", "BEGIN IMMEDIATE", err("SQLITE_BUSY")):  # before the rule is applied
            found = self.outcome(store=b4.FakeAuditStore(b4.at(0, CHAIN_ZERO, 0, CHAIN_ZERO)))
        self.assertEqual(found, ("failed_closed", "step5:SpoolError", True))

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


class EveryStatementTests(Case):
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


if __name__ == "__main__":
    unittest.main()
