"""PLT-028 slice 7, fix round 3 of #1145: the Medium of the other founder's review and the Lows of round 3.

M: `quick_check` does not compare an index's entries with its table, and a count may be answered from an index, so a
damaged index page made the probe answer 0 and `retire_key` retire a key whose rows were still there. The probe and the
drain now run `integrity_check` (any damage refuses) and read the tables themselves (`NOT INDEXED`), and so do the live
counts. Low 1: a file moved onto a `.lock` name. Low 3: the write of `.destroying`. Nit: `O_NONBLOCK` of `tombstone_at`.
Fix round 4: the second guard is measured alone with a check that always says ok (the damage made here is not the same
to every SQLite: 3.45.1's `quick_check` passes an emptied index, 3.50.4's counts its entries and refuses it); N-1, the
drain's count of the late file reads its table; N-2, an older, longer `.destroying` leaves no tail.

Real files on disk; a fake sender and a fake store. Nothing sleeps; the two waits that could hang have a time limit.
"""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice7 as s7  # noqa: E402
import test_plt_028_audit_spool_slice7_fix2 as fix2  # noqa: E402

from gateway.spool import destroy as destroy_mod  # noqa: E402
from gateway.spool import drain as drain_mod  # noqa: E402
from gateway.spool import file_guard  # noqa: E402
from gateway.spool import late_start as late_mod  # noqa: E402
from gateway.spool import reads as reads_mod  # noqa: E402
from gateway.spool import retire as retire_mod  # noqa: E402
from gateway.spool.drain import DrainRefused  # noqa: E402
from gateway.spool.errors import SpoolError  # noqa: E402
from gateway.spool.retire import probe, retire_key  # noqa: E402

FIELDS, OK, BOTH, GONE = s7.FIELDS, s7.OK, s7.BOTH, s7.GONE
SAYS_OK = "SELECT 'ok'"  # in place of the check, so only the second guard (`NOT INDEXED`) is measured, on any SQLite


class Hung(BaseException):
    """Not an `OSError`, so no `except OSError` (nor `except Exception`) in the code under test can take it for a
    refusal."""


@contextlib.contextmanager
def deadline(seconds: int = 5):
    """A wait that hangs fails the test instead of the run."""
    def late(*_):
        raise Hung("a wait hung")

    old = signal.signal(signal.SIGALRM, late)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def page_of(path: str, name: str, *, checkpoint: bool = True) -> tuple[int, int]:
    """The offset and size of the root page of `name`, after its rows went into the main file."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    try:
        if checkpoint:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        ((page,),), ((root,),) = conn.execute("PRAGMA page_size"), conn.execute(
            "SELECT rootpage FROM sqlite_schema WHERE name = ?", (name,))
    finally:
        conn.close()
    return (root - 1) * page, page


def swap_in_index(path: str, name: str, old: bytes, new: bytes, **kw) -> None:
    """The index's entries name another value: the page stays well formed and the number of entries is right, so
    `quick_check` says ok (3.45.1 and 3.50.4 both); only `integrity_check` compares the entries with the table."""
    offset, size = page_of(path, name, **kw)
    with open(path, "r+b") as f:
        f.seek(offset)
        data = f.read(size)
        assert old in data, name
        f.seek(offset)
        f.write(data.replace(old, new))


def empty_index(path: str, name: str, **kw) -> None:
    """The index's root page made an empty leaf: well formed, so 3.45.1's `quick_check` says ok; 3.50.4's counts
    the entries and refuses it. `integrity_check` refuses it on both."""
    offset, size = page_of(path, name, **kw)
    with open(path, "r+b") as f:
        f.seek(offset)
        f.write(bytes([10, 0, 0, 0, 0]) + struct.pack(">H", size) + b"\x00")


def commit_in_wal(path: str) -> None:
    """A commit in its `-wal` again, as TX10 leaves it (`page_of` emptied it)."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    try:
        conn.execute("PRAGMA user_version = 1")
    finally:
        conn.close()


class SaysOk:
    """The late file's connection with its `quick_check` (the start's, kept there: 2.3) answered ok, so only what the
    drain reads after it is measured; every answered check is listed in `asked`."""

    def __init__(self, conn: sqlite3.Connection, asked: list[str]) -> None:
        self.conn, self.asked = conn, asked

    def execute(self, sql: str, *args):
        if sql == "PRAGMA quick_check":
            self.asked.append(sql)
            sql = SAYS_OK
        return self.conn.execute(sql, *args)

    def __getattr__(self, name: str):
        return getattr(self.conn, name)


class Keys:
    """The key administrator's current key: not the one asked about."""

    def current_key_id(self) -> str:
        return "k9"


class IndexDamageTests(s7.Case):
    """M: damage that hides rows is a refusal, never a count; and the counts read the tables themselves."""

    def preauth_only(self) -> retire_mod.SpoolPlace:
        """A place where the tenant file was destroyed: only the `preauth` file, two k1 rows of t5 (its record and the
        rotation's) and the active k2."""
        self.failed_pair(rotate=True)
        folder = self.copy()
        for name in os.listdir(folder):
            if name.startswith(("spool-tenant.db", "spool-late.db")) and not name.endswith(".lock"):
                os.unlink(os.path.join(folder, name))
        return self.place(folder, destroyed=frozenset({"tenant"}))

    def answers(self, place) -> list:
        answers = [probe([place], **q) for q in ({"key_id": "k1"}, {"tenant_id": "t5"})]
        return [(answer.found, answer.refused) for answer in answers]

    def test_a_damaged_index_of_the_main_file_refuses_both_probes_and_no_key_retires(self) -> None:
        """The run of the review: two rows signed with k1, only the index page damaged; the probe said 0 and the key
        retired."""
        place = self.preauth_only()
        path = os.path.join(place.directory, "spool-preauth.db")
        whole = [([(place.directory, "spool-preauth.db", 2)], []), ([(place.directory, "spool-preauth.db", 1)], [])]
        self.assertEqual(self.answers(place), whole)
        swap_in_index(path, "records_key", b"k1", b"k0")
        swap_in_index(path, "records_tenant", b"t5", b"t4", checkpoint=False)
        before = self.names(place.directory)
        refused = ([], [(place.directory, "integrity_check")])
        self.assertEqual(self.answers(place), [refused, refused])
        retired: list[str] = []
        answer = retire_key([place], "k1", keys=Keys(), retire=retired.append)
        self.assertEqual((answer.retired, retired, answer.clear), (False, [], False))
        self.assertEqual(self.names(place.directory), before)  # read only
        with mock.patch.object(retire_mod, "INTEGRITY_CHECK", SAYS_OK):  # the second guard alone: the table's rows
            self.assertEqual(self.answers(place), whole)

    def test_damaged_indexes_of_the_tenant_file_refuse_too(self) -> None:
        self.failed_pair()
        folder = self.copy()
        path = os.path.join(folder, "spool-tenant.db")
        swap_in_index(path, "records_key", b"k1", b"k0")
        swap_in_index(path, "open_intents_key", b"k1", b"k0", checkpoint=False)
        swap_in_index(path, "records_tenant", b"t1", b"t0", checkpoint=False)
        for question in ({"key_id": "k1"}, {"tenant_id": "t1"}):
            self.assertEqual(probe([self.place(folder)], **question).refused, [(folder, "integrity_check")])

    def test_a_damaged_index_of_the_late_file_refuses_both_probes(self) -> None:
        self.failed_pair()
        folder = self.copy()
        late = os.path.join(folder, "spool-late.db")
        empty_index(late, "sqlite_autoindex_late_1")
        commit_in_wal(late)
        with mock.patch.object(retire_mod, "INTEGRITY_CHECK", SAYS_OK):  # no index covers key_id: a table scan either
            # way, so the guard here is `integrity_check` (below)
            self.assertIn((folder, "spool-late.db", 1), probe([self.place(folder)], key_id="k1").found)
        for question in ({"key_id": "k1"}, {"tenant_id": "t1"}):
            self.assertEqual(probe([self.place(folder)], **question).refused, [(folder, "integrity_check")])

    def test_the_drain_never_finishes_over_a_damaged_index(self) -> None:
        """drain.py: the open rows were read through an index; an empty one handed none and the drain finished, so the
        destroy would have taken them."""
        self.failed_pair()
        path = os.path.join(self.dir, "spool-tenant.db")
        page_of(path, "open_intents")  # the same file state as below, undamaged
        whole = self.drained().handed
        self.assertGreater(whole["unknown"] + whole["evidence"], 0)
        empty_index(path, "sqlite_autoindex_open_intents_2")
        with mock.patch.object(drain_mod, "INTEGRITY_CHECK", SAYS_OK):  # the second guard alone: the table's rows
            self.assertEqual(self.drained().handed, whole)
        with self.assertRaises(DrainRefused) as caught:
            self.run_drain(stream="tenant")
        self.assertEqual(caught.exception.reason, "drain_file_corrupt")

    def test_the_drain_counts_the_late_file_from_its_table(self) -> None:
        """N-1 (late_start.py): the drain's count of the late file was answered from its index; an emptied one made the
        bound `not_reached` and the destroy said gone. At the bound (patched to the one late row), with the check
        answering ok, the count still reaches it and the destroy is refused."""
        self.failed_pair()
        late = os.path.join(self.dir, "spool-late.db")
        empty_index(late, "sqlite_autoindex_late_1")
        commit_in_wal(late)
        asked: list[str] = []
        connect = late_mod._connect_ro

        def says_ok(path, *a, **kw):
            conn = connect(path, *a, **kw)
            return SaysOk(conn, asked) if os.path.basename(path) == "spool-late.db" else conn

        with mock.patch.object(late_mod, "LATE_ROWS_CAP", 1), mock.patch.object(late_mod, "_connect_ro", says_ok):
            report = self.drained()
        self.assertEqual(asked, ["PRAGMA quick_check"])  # the check was there, and answered ok
        self.assertEqual((report.late, report.late_tail, report.late_limit), ("rows", "ends_at_commit", "reached"))
        before = self.names()
        with self.assertRaises(destroy_mod.DestroyRefused) as caught:
            self.destroy("tenant", report)
        self.assertEqual(caught.exception.reason, "destroy_drain_left_late_file_unread")
        self.assertEqual(self.names(), before)

    def test_the_counts_of_a_live_instance_read_the_tables(self) -> None:
        """reads.py: an index page damaged under a serving file made `key_dependents` 5 -> 1 and `tenant_dependents`
        2 -> 0 (`_ask` of the probe takes them as they come). Fix round 5: the live counts run `integrity_check` too,
        so this damage refuses; with the check answering ok, the counts still read the tables."""
        s = self.start()
        s.write_intent("w0", "t1", FIELDS)
        s.write_outcome("w0", OK)
        s.write_intent("w2", "t2", FIELDS)
        counts = (s.key_dependents("k1"), s.tenant_dependents("t1"))
        swap_in_index(self.db, "records_key", b"k1", b"k0")
        swap_in_index(self.db, "open_intents_key", b"k1", b"k0", checkpoint=False)
        swap_in_index(self.db, "records_tenant", b"t1", b"t0", checkpoint=False)
        with mock.patch.object(reads_mod, "INTEGRITY_CHECK", SAYS_OK):  # the second guard alone: the table's rows
            self.assertEqual((s.key_dependents("k1"), s.tenant_dependents("t1")), counts)
        self.assertEqual(counts, (5, 2))
        for ask in (lambda: s.key_dependents("k1"), lambda: s.tenant_dependents("t1")):
            with self.assertRaisesRegex(SpoolError, "integrity_check"):
                ask()
        self.assertEqual(s.state, "serving")  # an index alone: refused, not stopped (`quick_check` passes it)


class LockNameTests(fix2.Case):
    """Low 1: a file moved onto a `.lock` name after a stop is listed, never "gone", and the probe refuses it."""

    def moved_onto_the_lock(self, moved: str) -> None:
        """The run of the fix-check: a stop, the file moved onto the lock's name, a run without a drain."""
        self.failed_pair()
        self.stop_at(self.drained(), moved)
        data = Path(self.dir, moved).read_bytes()
        os.replace(os.path.join(self.dir, moved), self.db + ".lock")
        again = self.destroy("tenant", None)
        self.assertEqual((again.gone, again.left), (False, ["spool-tenant.db.destroying", "spool-tenant.db.lock"]))
        self.assertEqual(Path(self.db + ".lock").read_bytes(), data)

    def test_the_main_file_moved_onto_the_lock_name_after_a_stop_is_never_gone(self) -> None:
        self.moved_onto_the_lock("spool-tenant.db")

    def test_a_wal_moved_onto_the_lock_name_after_a_stop_is_never_gone(self) -> None:
        self.moved_onto_the_lock("spool-tenant.db-wal")

    def test_only_an_empty_plain_lock_is_the_lock(self) -> None:
        for lock in ("spool-tenant.db.lock", "spool-late.db.lock"):
            for what in ("data", "second name", "pipe", "folder", "link"):
                with self.subTest(lock=lock, what=what):
                    folder = self.folder()
                    Path(folder, "spool-tenant.db" + GONE).write_text(json.dumps(fix2.MARKER))
                    name = os.path.join(folder, lock)
                    with contextlib.suppress(FileNotFoundError):
                        os.unlink(name)
                    if what == "data":
                        Path(name).write_bytes(b"SQLite format 3\x00")
                    elif what == "second name":
                        Path(name).touch()
                        os.link(name, os.path.join(folder, "other"))
                    elif what == "pipe":
                        os.mkfifo(name, 0o600)
                    elif what == "folder":
                        os.mkdir(name)
                    else:
                        os.symlink("elsewhere", name)
                    late = os.path.join(folder, "spool-late.db") if lock.startswith("spool-late") else None
                    with deadline():
                        left = destroy_mod._left(os.path.join(folder, "spool-tenant.db"), late, marker_too=True)
                        answer = probe([self.place(folder, destroyed=BOTH)], key_id="k1")
                    self.assertEqual(left, [lock])
                    self.assertEqual(answer.refused, [(folder, "lock_not_plain")])
        folder = self.folder()
        Path(folder, "spool-tenant.db" + GONE).write_text(json.dumps(fix2.MARKER))
        self.assertTrue(self.taken(folder))  # the empty plain lock beside a real marker: still clear

    def test_a_lock_with_data_beside_its_main_file_refuses_the_probe(self) -> None:
        self.failed_pair()
        folder = self.copy()
        Path(folder, "spool-preauth.db.lock").write_bytes(b"x")
        self.assertEqual(probe([self.place(folder)], key_id="k1").refused, [(folder, "lock_not_plain")])


class MarkerWriteTests(fix2.Case):
    """Low 3: `.destroying` is written with no link followed, no wait on a pipe, and only into a regular file with
    one name."""

    def test_a_second_name_at_destroying_is_never_written_through(self) -> None:
        self.failed_pair()
        report = self.drained()
        outside = os.path.join(self.copy(), "a file elsewhere")
        Path(outside).write_bytes(b"kept as it is")
        os.link(outside, self.db + ".destroying")
        self.refused("destroy_marker_unwritten", drained=report)
        self.assertEqual(Path(outside).read_bytes(), b"kept as it is")

    def test_a_pipe_at_destroying_is_never_waited_on(self) -> None:
        self.failed_pair()
        report = self.drained()
        os.mkfifo(self.db + ".destroying", 0o600)
        with deadline():
            self.refused("destroy_marker_unwritten", drained=report)  # no reader: never waited on
        reader = os.open(self.db + ".destroying", os.O_RDONLY | os.O_NONBLOCK)
        try:
            with deadline():
                self.refused("destroy_marker_unwritten", drained=report)  # a reader: opened, never written
            self.assertEqual(os.read(reader, 100), b"")
        finally:
            os.close(reader)

    def test_an_older_longer_content_at_destroying_leaves_no_tail(self) -> None:
        """N-2: the marker is opened without `O_TRUNC`, so it is emptied (`ftruncate`) before the write: an older,
        longer content that is not a marker must leave no tail, or the marker it becomes is not one."""
        self.failed_pair()
        report = self.drained()
        Path(self.db + ".destroying").write_bytes(b"x" * 5000)  # not JSON, and longer than any marker
        answer = self.destroy("tenant", report)
        self.assertEqual((answer.gone, answer.left), (True, []))
        marker = json.loads(Path(self.db + GONE).read_bytes())  # one whole marker, nothing after it
        self.assertEqual((marker["instance_id"], marker["stream"]), (fix2.MARKER["instance_id"], "tenant"))

    def test_a_link_or_a_folder_at_destroying_is_refused(self) -> None:
        self.failed_pair()
        report = self.drained()
        outside = os.path.join(self.copy(), "a file elsewhere")
        Path(outside).write_bytes(b"kept as it is")
        os.symlink(outside, self.db + ".destroying")
        self.refused("destroy_marker_unwritten", drained=report)
        self.assertEqual(Path(outside).read_bytes(), b"kept as it is")
        os.unlink(self.db + ".destroying")
        os.mkdir(self.db + ".destroying")
        self.refused("destroy_marker_unwritten", drained=report)


class TombstoneOpenTests(fix2.Case):
    """Nit: `tombstone_at` opens without blocking, so a pipe swapped in after its look is never waited on."""

    def test_a_pipe_swapped_in_after_the_look_is_never_waited_on(self) -> None:
        folder = self.folder()
        name = os.path.join(folder, "spool-tenant.db" + GONE)
        Path(name).write_text(json.dumps(fix2.MARKER))
        regular = os.lstat(name)
        os.unlink(name)
        os.mkfifo(name, 0o600)
        lstat = os.lstat

        def looked_before_the_swap(path, *a, **kw):
            return regular if os.fspath(path) == name else lstat(path, *a, **kw)

        with mock.patch.object(file_guard.os, "lstat", looked_before_the_swap), deadline():
            self.assertFalse(file_guard.tombstone_at(folder, "spool-tenant.db", GONE))


if __name__ == "__main__":
    unittest.main()
