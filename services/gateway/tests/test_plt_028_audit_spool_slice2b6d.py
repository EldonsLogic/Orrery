"""PLT-028 slice 2b-6d: the file check before every write (Q-927 (5), the partner's answer of 2026-12-23, "Security log
file: A"; gateway-audit-spool.md 2.3 sections 3, 6.3 and 7.3), and README 20 points D5, D10, D16 and D17.

Real files on disk: a copy renamed over the file, an older copy written over it in place, a cut in place, a delete, and
the same for the `-wal`. Threads are ordered with hooks, never with sleeps.
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b5_tx11 as tx11  # noqa: E402
import test_plt_028_audit_spool_slice2b6c as slice2b6c  # noqa: E402

from gateway.spool import EpochFenced, SpoolCorrupt, SpoolError, SpoolFile, SpoolNotServing  # noqa: E402
from gateway.spool.reads import ReadCalls  # noqa: E402

FIELDS, TS, OK, CODE, ADMIN = slice2b6c.FIELDS, slice2b6c.TS, slice2b6c.OK, slice2b6c.CODE, tx11.ADMIN
SPOOL = Path(__file__).resolve().parents[1] / "spool"


def _moved(db: str) -> None:
    os.rename(db, db + ".away")


def _renamed_over(db: str) -> None:
    shutil.copy(db, db + ".copy")
    os.replace(db + ".copy", db)


def _older_copy_over(db: str) -> None:
    """The copy that `keep_old` made, written over the file in place: the inode stays, the size falls."""
    shutil.copyfile(db + ".old", db)


def _cut_to_one_page(db: str) -> None:
    os.truncate(db, 4096)


def _cut_under_one_page(db: str) -> None:
    os.truncate(db, 4095)


def _wal_moved(db: str) -> None:
    os.rename(db + "-wal", db + "-wal.away")


def _wal_renamed_over(db: str) -> None:
    shutil.copy(db + "-wal", db + "-wal.copy")
    os.replace(db + "-wal.copy", db + "-wal")


# how, change, state, reason, error; what `close()` names is `found` (below)
SWAPS = (
    ("gone", _moved, "corrupt", "main_file_gone", SpoolCorrupt),
    ("replaced", _renamed_over, "fenced", "main_file_replaced", EpochFenced),
    ("older copy over", _older_copy_over, "corrupt", "main_file_cut", SpoolCorrupt),
    ("cut to one page", _cut_to_one_page, "corrupt", "main_file_cut", SpoolCorrupt),
    ("cut under one page", _cut_under_one_page, "corrupt", "main_file_cut", SpoolCorrupt),
    ("wal gone", _wal_moved, "corrupt", "wal_gone", SpoolCorrupt),
    ("wal replaced", _wal_renamed_over, "corrupt", "wal_replaced", SpoolCorrupt),
)


def found(reason: str) -> str:
    """What `close()` names for a stop reason."""
    return reason.removeprefix("main_file_").replace("_", " ")


class Case(tx11.Tx11Case, slice2b6c.Case):
    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(ReadCalls, "_truncate_wait", lambda *_: self.fail("the truncation was retried"))
        patch.start()
        self.addCleanup(patch.stop)

    def keep_old(self) -> None:
        """A copy of the file as it is now, one page long, for `_older_copy_over`."""
        shutil.copy(self.db, self.db + ".old")
        self.assertEqual(os.path.getsize(self.db + ".old"), 4096)

    def grown(self, s: SpoolFile) -> None:
        """Rows in the main file itself, so that it is longer than one page, and a write that sees that size. Ordinary
        rows only: TX1 is refused in a file whose step 7 found intents missing."""
        for i in range(30):
            self.assertIs(s.buffer_record(f"g{i}", f"t{i % 2 + 1}", dict(FIELDS, route="G" * 300), OK), True)
        while s.flush_batch():
            pass
        with s._writer_lock:  # README 20 (a): a checkpoint outside the spool's calls is recorded as its own are
            s._conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()
            s._resee()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.assertGreater(os.path.getsize(self.db), 4096)

    def on_disk(self) -> dict[str, bytes]:
        """Every file of the spool by name, wherever a change moved it."""
        return {name: Path(self.dir, name).read_bytes() for name in sorted(os.listdir(self.dir))
                if name.startswith("spool-tenant.db") and not name.endswith(".corrupt")}

    def assert_stopped(self, s: SpoolFile, pages: int, state: str, reason: str, *more: tuple[str, str]) -> None:
        self.assertEqual((s.state, s.reason, s.ready, s.writes_ready), (state, reason, False, False))
        self.assertEqual(s.pages[pages:], [(state, reason), *more])  # once, naming what was found
        marker = Path(self.db + ".corrupt")
        marked = state == "corrupt" or reason == "main_file_replaced"  # card 2 (the last slice): a replaced one too
        self.assertEqual(marker.exists(), marked)
        if marked:
            self.assertEqual(set(json.loads(marker.read_text(encoding="utf-8"))), {"reason", "time"})
            self.assertEqual(json.loads(marker.read_text(encoding="utf-8"))["reason"], reason)  # no path, no tenant
        self.assertFalse(list(Path(self.dir).glob("*.failed")))


def write_paths(case: Case) -> dict:
    """Every write of a serving file: (file, setup, call). TX0, TX6, step 5 and the usage rewrite run at start, through
    the same check (`StartTests`, `EnforcementTests`)."""
    forwarding, lost = case.forwarding, case.lost
    return {
        "tx1": (forwarding, None, lambda s: s.write_intent("n1", "t1", FIELDS)),
        "tx2": (forwarding, lambda s: s.write_intent("w9", "t1", FIELDS), lambda s: s.write_outcome("w9", OK)),
        "tx3": (forwarding, None, lambda s: s.write_read_outcome("n3", "t1", FIELDS, OK)),
        "tx4": (forwarding, None, lambda s: s.write_aggregate("", TS, TS, {"R": {"over_share": 3}})),
        "tx5": (forwarding, None, lambda s: s.apply_ack("tenant", 3, 3, 1, [])),
        "tx7": (forwarding, None, lambda s: s.rotate_key("k2")),
        "tx9": (forwarding, lambda s: case.assertIs(s.buffer_record("b9", "t1", FIELDS, OK), True),
                lambda s: s.flush_batch()),
        "tx11": (lost, None, lambda s: case.call(s, "lost1")),
        "tx12": (forwarding, None, lambda s: s.write_security_refusal("n12", "t1", CODE, {"token_id": "tok"})),
        "truncate_wal": (forwarding, None, lambda s: s.truncate_wal()),
    }


class EveryWriteTests(Case):
    def test_every_write_path_against_every_change(self) -> None:
        """Before `BEGIN` of every write: refused with nothing written, the writer stopped at once, one page that names
        what was found, `.corrupt` left for a gone or cut file, and no later write."""
        for how, change, state, reason, error in SWAPS:
            for name, (make, setup, call) in write_paths(self).items():
                with self.subTest(how=how, path=name):
                    self.clear()
                    s = make()
                    self.keep_old()
                    self.grown(s)
                    if setup:
                        setup(s)
                    change(self.db)
                    before, pages = self.on_disk(), len(s.pages)
                    with self.assertRaises(error):
                        call(s)
                    self.assertTrue(self.on_disk() == before)  # no diff of the bytes
                    held = [("buffered_records_held", "tenant: 1 records in memory only")] if name == "tx9" else []
                    self.assert_stopped(s, pages, state, reason, *held)
                    for again in (lambda: s.write_aggregate("", TS, TS, {}), s.flush_batch, s.truncate_wal,
                                  lambda: s.write_intent("n2", "t1", FIELDS)):  # stays stopped, pages nothing more
                        self.assertRaises(SpoolNotServing, again)
                    self.assertEqual(len(s.pages), pages + 1 + len(held))
                    s.close()

    def test_an_ordinary_record_is_counted_never_silently_lost(self) -> None:
        """TX9 refused: `tenant` holds the buffer and pages it; `close()` writes it late (slice 2b-8) and pages again."""
        s = self.start()
        self.assertIs(s.buffer_record("b1", "t1", FIELDS, OK), True)
        _moved(self.db)
        self.assertRaises(SpoolCorrupt, s.flush_batch)
        self.assertEqual(s.pages[-2:], [("corrupt", "main_file_gone"),
                                        ("buffered_records_held", "tenant: 1 records in memory only")])
        s.close()
        self.assertEqual((s.audit_drop_count, s.pages[-1]),
                         (0, ("late_rows_written", "tenant: 0 outcomes, 1 records")))
        p = self.preauth()
        self.assertIs(self.put(p, "b2"), True)
        _moved(p.path)
        self.assertRaises(SpoolCorrupt, p.flush_batch)
        self.assertEqual(p.pages[-2:], [("corrupt", "main_file_gone"),
                                        ("preauth_unrecorded", "preauth: 1 buffered records kept as counts")])
        self.assertEqual(p.refusal_counts(), {("t1", "R", "preauth_unrecorded"): 1})

    def test_a_cut_that_keeps_one_page_is_found_only_by_the_size_seen(self) -> None:
        """The discriminating case: one whole page is left, so only "not below the largest size seen" finds it."""
        s = self.lost()
        self.grown(s)
        known = s._main_file_size
        self.assertGreater(known, 4096)
        os.truncate(self.db, known - 4096)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {"R": {"over_share": 1}})
        self.assertEqual((s.state, s.reason), ("corrupt", "main_file_cut"))

    def test_an_older_copy_written_over_in_place(self) -> None:
        """Same inode. Shorter than the size seen: `cut`. As long or longer: found by size and time (README 20 (a));
        on a clock coarser than the two writes the time is set one step on by hand (spec 3 names that gap)."""
        s = self.lost()
        shutil.copy(self.db, self.db + ".old")  # one page
        self.grown(s)
        shutil.copyfile(self.db + ".old", self.db)  # written in place: the inode stays
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {"R": {"over_share": 1}})
        self.assertEqual((s.state, s.reason), ("corrupt", "main_file_cut"))
        self.clear()
        s = self.lost()
        self.grown(s)
        shutil.copy(self.db, self.db + ".same")
        with s._writer_lock:
            for path, i, found in ((self.db, 1, "rewritten"), (self.db + "-wal", 3, "wal rewritten")):
                seen = s._seen[i]
                shutil.copy(path, path + ".same")
                shutil.copyfile(path + ".same", path)
                os.utime(path, ns=(seen, seen))  # as on a clock coarser than the two writes: the same time (forced)
                if os.stat(path).st_mtime_ns == seen:  # then one step on by hand, past the 1 microsecond allowance
                    os.utime(path, ns=(seen + 1_001, seen + 1_001))  # (#1180 fix-check, Low A: +1 ns now only pages)
                self.assertEqual(s._main_file_now(), found)
                s._resee()

    def test_a_file_that_cannot_be_looked_at_refuses_the_write_only(self) -> None:
        s = self.start()
        with mock.patch.object(os, "stat", side_effect=PermissionError):
            self.assertRaisesRegex(SpoolError, "PermissionError", s.write_aggregate, "", TS, TS, {})
        self.assertEqual(s.state, "serving")
        s.write_aggregate("", TS, TS, {})


class AfterCommitTests(Case):
    def test_a_swap_after_the_check_fails_the_call_and_stops(self) -> None:
        """Item 4: check, swap, `BEGIN`. The transaction commits in the file opened at start; the look after `COMMIT`
        finds the swap, so TX1 fails (the handler is not called) and nothing later is written."""
        for how, change, state, reason, error in SWAPS:
            with self.subTest(how=how):
                self.clear()
                hook = {}
                s = self.start(test_hook=lambda point: hook.get(point, lambda: None)(), environment="test")
                self.keep_old()
                self.grown(s)
                pages = len(s.pages)
                hook["tx1.before_commit"] = lambda: change(self.db)
                with self.assertRaises(error):
                    s.write_intent("n1", "t1", FIELDS)
                self.assertEqual((s.state, s.reason, s.pages[pages:]), (state, reason, [(state, reason)]))
                self.assertRaises(SpoolNotServing, s.write_aggregate, "", TS, TS, {})
                s.close()


class StartTests(Case):
    def test_a_change_before_tx0_stops_the_start(self) -> None:
        for how, change, state, reason, _ in SWAPS:
            with self.subTest(how=how):
                self.clear()
                s = self.start()
                self.keep_old()
                self.grown(s)
                s.close()
                s = self.start(test_hook=lambda point: change(self.db) if point == "tx0.before_begin" else None,
                               environment="test")
                self.assertEqual((s.state, s.reason), (state, reason))
                self.assertEqual(s.pages[-1], (state, reason))

    def test_a_marker_keeps_the_next_start_off_what_is_at_the_path(self) -> None:
        """Item 5 (coordinator's choice under the partner's overnight delegation, 2026-12-24, to confirm; Eldon's answer
        asked): a gone or cut file leaves `.corrupt`. A replaced one leaves none: the copy is served (open)."""
        for how, change, state, reason, error in SWAPS:
            with self.subTest(how=how):
                self.clear()
                s = self.start()
                self.keep_old()
                self.grown(s)
                change(self.db)
                self.assertRaises(error, s.write_aggregate, "", TS, TS, {})
                s.close()
                if how == "gone":
                    os.rename(self.db + ".away", self.db)  # even the right file put back is refused
                s = self.start()
                if state == "corrupt" or reason == "main_file_replaced":  # card 2: a replaced one too
                    self.assertEqual((s.state, s.reason), ("corrupt", "corrupt_marker_present"))
                else:
                    self.assertEqual(s.state, "serving")
                s.close()


class StartWithoutWalTests(Case):
    def test_no_wal_after_the_open_is_refused_without_a_marker(self) -> None:
        self.start().close()
        real = os.stat

        def stat(path, *a, **kw):
            if str(path).endswith("-wal"):
                raise FileNotFoundError(path)
            return real(path, *a, **kw)

        with mock.patch("gateway.spool.spool.os.stat", stat):
            s = self.start()
        self.assertEqual((s.state, s.reason, s.pages[-1]), ("corrupt", "wal_gone", ("corrupt", "wal_gone")))
        self.assertFalse(os.path.exists(self.db + ".corrupt"))
        s.close()
        self.assertEqual(self.start().state, "serving")  # the next start looks again


class CloseTests(Case):
    def test_close_finds_it_too(self) -> None:
        """D16 and D10: `close()` is a write. A file cut under one page there is not checkpointed, keeps its `-wal`, is
        marked, and the page names what was found."""
        for how, change, state, reason, _ in SWAPS:
            with self.subTest(how=how):
                self.clear()
                s = self.start()
                self.keep_old()
                self.grown(s)
                self.assertIs(s.buffer_record("b1", "t1", FIELDS, OK), True)
                s.flush_batch()  # a row only in the `-wal`
                change(self.db)
                before, pages = self.on_disk(), len(s.pages)
                s.close()
                # no diff of the bytes: no checkpoint; the read of `PRAGMA data_version` before the look (#1180 round
                # 2) moves SQLite's read marks in the -shm only
                self.assertTrue({k: v for k, v in self.on_disk().items() if not k.endswith("-shm")}
                                == {k: v for k, v in before.items() if not k.endswith("-shm")})
                left = "" if reason == "wal_gone" else "; the -wal is left as it is"  # none to leave (2b-6f, L4)
                lost = ("main_file_lost", f"tenant: {found(reason)}{left}")
                self.assertEqual(s.pages[pages:], [(state, reason), lost])
                marked = state == "corrupt" or reason == "main_file_replaced"  # card 2
                self.assertEqual(Path(self.db + ".corrupt").exists(), marked)

    def test_the_second_look_names_what_it_found(self) -> None:
        """D10: the look after the checkpoint at `close()` says gone, replaced or cut."""
        for how, change, state, reason, _ in SWAPS[:4]:
            with self.subTest(how=how):
                self.clear()
                s = self.start()
                self.keep_old()
                self.grown(s)
                real, calls = SpoolFile._main_file_now, []

                def look(self_):
                    calls.append(1)
                    if len(calls) == 2:
                        change(self.db)
                    return real(self_)

                with mock.patch.object(SpoolFile, "_main_file_now", look):
                    s.close()
                lost = ("main_file_lost",
                        f"tenant: {found(reason)} during the checkpoint, so the -wal may be in a file without a name")
                self.assertEqual(s.pages[-2:], [(state, reason), lost])

    def test_a_second_close_with_an_unwritten_marker(self) -> None:
        """D17: the first `close()` pages the marker it could not write; a second one does nothing more."""
        s = self.start()
        _moved(self.db)
        with mock.patch("gateway.spool.stops.os.open", side_effect=OSError("read-only")):
            self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
            s.close()
            pages = list(s.pages)
            s.close()
        self.assertIn(("marker_unwritten_at_close", "tenant: corrupt: main_file_gone"), pages)
        self.assertEqual(s.pages, pages)

    def test_a_read_after_close_finds_a_swap(self) -> None:
        """D5: after `close()` has ended, a read of a swapped file is refused and opens nothing."""
        s = self.start()
        self.filled(s)
        s.close()
        _renamed_over(self.db)
        with mock.patch("gateway.spool.reads.sqlite3.connect", side_effect=AssertionError("opened")):
            self.assertRaises(SpoolNotServing, s.units_per_tenant)
            self.assertRaises(SpoolNotServing, s.local_snapshot)


class SizeRuleTests(Case):
    def test_the_main_file_never_shrinks(self) -> None:
        """Why the size rule has no false alarm: `auto_vacuum` is off, and pruning, checkpoints and the truncation
        never make the file shorter."""
        s = self.forwarding()
        self.assertEqual(s._conn.execute("PRAGMA auto_vacuum").fetchone(), (0,))
        sizes, through = [], 0
        for round_ in range(12):
            for i in range(60):
                self.assertIs(s.buffer_record(f"r{round_}-{i}", "t1", dict(FIELDS, route="R" * 400), OK), True)
            while s.flush_batch():
                pass
            sizes.append(os.path.getsize(self.db))
            head = s.local_snapshot().head_seq
            through = s.apply_ack("tenant", head, head, 1, []) if round_ % 2 else through
            sizes.append(os.path.getsize(self.db))
            s.truncate_wal()
            sizes.append(os.path.getsize(self.db))
        self.assertEqual(sizes, sorted(sizes))
        self.assertGreater(sizes[-1], 4096)
        self.assertEqual(s.state, "serving")


class EnforcementTests(unittest.TestCase):
    """Fails when a new write path skips the check."""

    # Slice 2b-8: `_tx10` writes the late file, never the main file, so the main file's check is not its own.
    ALLOWED = {"_create": False, "_tx0": True, "_transaction": True, "_truncate_once": True, "close": True,
               "_tx10": False}

    def test_every_begin_and_checkpoint_sits_where_the_check_runs(self) -> None:
        found = {}
        for path in sorted(SPOOL.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for func in ast.walk(tree):
                if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for node in ast.walk(func):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str) and (
                            node.value.strip().upper().startswith("BEGIN") or "PRAGMA wal_checkpoint" in node.value):
                        if (path.name, func.name, node.value) == ("reads.py", "_read_connection", "BEGIN"):
                            continue  # the read-only connection
                        found.setdefault(func.name, set()).add(path.name)
                calls = {n.attr for n in ast.walk(func) if isinstance(n, ast.Attribute)}
                if func.name in self.ALLOWED and self.ALLOWED[func.name] and func.name in found:
                    self.assertTrue(calls & {"_check_main_file", "_truncate_check", "_main_file_now"}, func.name)
        self.assertEqual(set(found), set(self.ALLOWED))


class TraceTests(Case):
    def test_no_write_statement_runs_without_a_check_since_the_last_commit(self) -> None:
        """Every statement that writes on the writer's connection after start follows a check: fails when a new write
        path skips it."""
        case = self
        s = case.lost()
        checked, bad, in_tx, after = [False], [], [False], [False]
        real = SpoolFile._main_file_now

        def look(self_):
            if after[0]:  # review L5: the look after a COMMIT or checkpoint is no check for the next write
                after[0] = False
            else:
                checked[0] = True
            return real(self_)

        def trace(sql: str) -> None:
            head = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
            if head in ("COMMIT", "ROLLBACK"):
                checked[0] = in_tx[0] = False
                after[0] = head == "COMMIT"
            elif (head in ("BEGIN", "INSERT", "UPDATE", "DELETE", "REPLACE") or "wal_checkpoint" in sql) \
                    and not checked[0]:
                bad.append(sql[:40])
            if "wal_checkpoint" in sql:
                checked[0], after[0] = False, True
            if head == "BEGIN":
                in_tx[0] = True
            elif head in ("INSERT", "UPDATE", "DELETE", "REPLACE") and not in_tx[0]:  # autocommit: no BEGIN at all
                bad.append("outside a transaction: " + sql[:40])

        case.grown(s)
        with mock.patch.object(SpoolFile, "_main_file_now", look):
            s._conn.set_trace_callback(trace)
            for name, (_, setup, call) in write_paths(case).items():
                if name in ("tx1", "tx2", "tx3", "tx5"):
                    continue  # refused under the `intents_missing` stop of this file: run below on a forwarding one
                if setup:
                    setup(s)
                call(s)
            s.close()
            case.clear()
            s = case.forwarding()
            case.grown(s)
            s._conn.set_trace_callback(trace)
            for name, (_, setup, call) in write_paths(case).items():
                if name != "tx11":
                    if setup:
                        setup(s)
                    call(s)
            s.close()
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
