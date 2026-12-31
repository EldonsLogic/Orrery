"""PLT-028 slice 7, fix round 5 of #1145: the counts of a running instance never read as "no rows" over a damaged file.

The Medium of the review: both pages of `records` left empty but well formed, the indexes and the checkpoint untouched,
made `key_dependents` and `tenant_dependents` of a serving file 0, and `retire_key` retired the key. The live counts
now check the file as step 4 does (with the keys the instance has loaded), then `integrity_check`, then count; the
active key is taken from the file or from memory. The probe without an instance runs step 4's key-free checks and
refuses an empty late file. One test per guard: each is red with that guard taken out alone.

Real files on disk; the damage is made with SQLite itself or by rewriting one page.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b5 as step7  # noqa: E402
import test_plt_028_audit_spool_slice7 as s7  # noqa: E402
import test_plt_028_audit_spool_slice7_fix3 as fix3  # noqa: E402

from gateway.spool import AckReceipt  # noqa: E402
from gateway.spool import reads as reads_mod  # noqa: E402
from gateway.spool.crypto import canonical_body  # noqa: E402
from gateway.spool.errors import SpoolError  # noqa: E402
from gateway.spool.retire import probe, retire_key  # noqa: E402

FIELDS, OK = s7.FIELDS, s7.OK
RECORDS_INDEXES = ("records_audit_phase", "records_tenant", "records_key", "records_agg")
OPEN_INDEXES = ("sqlite_autoindex_open_intents_1", "sqlite_autoindex_open_intents_2", "open_intents_key")


def empty_table(path: str, name: str, **kw) -> None:
    """The root page of a table made an empty leaf: well formed, so its rows are simply not there."""
    offset, size = fix3.page_of(path, name, **kw)
    with open(path, "r+b") as f:
        f.seek(offset)
        f.write(bytes([13, 0, 0, 0, 0]) + struct.pack(">H", size) + b"\x00")


def break_page(path: str, name: str, **kw) -> None:
    """The root page of `name` says 200 fragmented free bytes (at most 60 are allowed): `quick_check` and
    `integrity_check` both report it as a row, on 3.45.1 and 3.50.4 alike, and nothing raises."""
    offset, _ = fix3.page_of(path, name, **kw)
    with open(path, "r+b") as f:
        f.seek(offset + 7)
        f.write(bytes([200]))


def tamper(path: str, *statements: tuple[str, tuple]) -> None:
    """Rows changed through SQLite itself, so every index follows them (`integrity_check` stays ok)."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    try:
        conn.execute("BEGIN IMMEDIATE")
        for sql, args in statements:
            conn.execute(sql, args)
        conn.execute("COMMIT")
    finally:
        conn.close()


def rebound(path: str, seq: int, **changes: str) -> tuple[str, tuple]:
    """A row's columns and its body changed together, the body still canonical: only its chain tells."""
    conn = sqlite3.connect(path)
    try:
        (body,) = conn.execute("SELECT body FROM records WHERE seq = ?", (seq,)).fetchone()
    finally:
        conn.close()
    fields = json.loads(body) | changes
    columns = ", ".join(f"{name} = ?" for name in changes)
    return f"UPDATE records SET {columns}, body = ? WHERE seq = ?", (*changes.values(), canonical_body(fields), seq)


class LiveTests(s7.Case):
    """reads.py: a serving instance asked by the probe (`_ask`)."""

    def live(self, **kw):
        """t1: an intent and its outcome (w0); t2: an intent left open (w2); both files serving."""
        t, p = self.start(**kw), self.start(stream="preauth")
        t.write_intent("w0", "t1", FIELDS)
        t.write_outcome("w0", OK)
        t.write_intent("w2", "t2", FIELDS)
        self.assertEqual((t.key_dependents("k1"), t.tenant_dependents("t1"), t.tenant_dependents("t2")), (5, 2, 2))
        return t, self.place(live={"tenant": t, "preauth": p})

    def refused(self, place, **question) -> list:
        return probe([place], **question).refused

    def review_case(self):
        """The run of the review: rows of t1 under k1, both files rotated to k2, then the table page of `records` in
        both files left empty, the indexes and the checkpoints untouched."""
        t, p = self.start(), self.start(stream="preauth")
        t.write_intent("w0", "t1", FIELDS)
        t.write_outcome("w0", OK)
        t.rotate_key("k2")
        p.rotate_key("k2")
        place = self.place(live={"tenant": t, "preauth": p})
        whole = (probe([place], key_id="k1"), probe([place], tenant_id="t1"))
        self.assertEqual([(a.count, a.refused) for a in whole], [(4, []), (2, [])])  # w0 twice, both rotation rows
        for name in ("spool-tenant.db", "spool-preauth.db"):
            empty_table(os.path.join(self.dir, name), "records")
        return t, place

    def test_the_review_case_retires_no_key(self) -> None:
        """k1 retired over this damage: its four rows read as none."""
        t, place = self.review_case()
        retired: list[str] = []
        answer = retire_key([place], "k1", keys=fix3.Keys(), retire=retired.append)
        self.assertEqual((answer.retired, retired, answer.refused),
                         (False, [], [(self.dir, "instance_not_answering:tenant")]))
        self.assertEqual((t.state, t.reason), ("failed_closed", "key_dependents:seq_not_contiguous_with_checkpoint"))

    def test_the_review_case_finds_the_tenant(self) -> None:
        """The same damage made t1's count 0: the deprovisioning probe found the tenant in no file."""
        t, place = self.review_case()
        answer = probe([place], tenant_id="t1")
        self.assertEqual((answer.clear, answer.refused), (False, [(self.dir, "instance_not_answering:tenant")]))
        self.assertEqual((t.state, t.reason), ("failed_closed", "tenant_dependents:seq_not_contiguous_with_checkpoint"))

    def test_records_emptied_with_every_index_fail_the_file_closed(self) -> None:
        """Table and indexes emptied alike: `integrity_check` says ok; the rows are fewer than the checkpoint says, a
        local-volume failure (4.4 step 4, 6.3)."""
        t, place = self.live()
        empty_table(self.db, "records")
        for index in RECORDS_INDEXES:
            fix3.empty_index(self.db, index, checkpoint=False)
        self.assertEqual(self.refused(place, key_id="k1"), [(self.dir, "instance_not_answering:tenant")])
        self.assertEqual((t.state, t.reason), ("failed_closed", "key_dependents:seq_not_contiguous_with_checkpoint"))

    def test_open_rows_emptied_with_every_index_fail_the_file_closed(self) -> None:
        """The checkpoint does not count open rows: their retained intent does (k1 5 -> 4, t2 2 -> 1 before)."""
        t, place = self.live()
        empty_table(self.db, "open_intents")
        for index in OPEN_INDEXES:
            fix3.empty_index(self.db, index, checkpoint=False)
        self.assertEqual(self.refused(place, tenant_id="t2"), [(self.dir, "instance_not_answering:tenant")])
        self.assertEqual((t.state, t.reason), ("failed_closed", "tenant_dependents:open_row_missing:w2"))

    def test_a_changed_key_id_of_a_row_fails_the_file_closed(self) -> None:
        """The column alone, its index following it: the body still names k1."""
        t, place = self.live()
        tamper(self.db, ("UPDATE records SET key_id = 'k0' WHERE seq = 1", ()))
        self.assertEqual(self.refused(place, key_id="k1"), [(self.dir, "instance_not_answering:tenant")])
        self.assertEqual((t.state, t.reason), ("failed_closed", "key_dependents:record_binding:1:key_id"))

    def test_a_changed_tenant_with_its_body_and_usage_fails_the_chain(self) -> None:
        """Column, body, index and `usage` changed together: only the chain under the loaded key tells."""
        t, place = self.live()
        tamper(self.db, rebound(self.db, 1, tenant_id="t0"),
               ("UPDATE usage SET units = units - 1 WHERE tenant_id = 't1' AND audit_class = 'write_through'", ()),
               ("INSERT INTO usage VALUES ('t0', 'write_through', 1)", ()))
        self.assertEqual(self.refused(place, tenant_id="t1"), [(self.dir, "instance_not_answering:tenant")])
        self.assertEqual((t.state, t.reason), ("failed_closed", "tenant_dependents:chain:1"))

    def test_a_row_under_a_key_not_loaded_refuses(self) -> None:
        """Every row, the checkpoint and `used_keys` moved to a key this instance never loaded (k1 2 -> 1): its rows
        cannot be checked, so the count is refused; nothing stops (7.4: a key that cannot load is no trigger)."""
        t = self.start()
        self.start(stream="preauth")
        t.flush_batch()  # the guard's first reading
        t.buffer_record("b1", "t1", FIELDS, OK)
        t.flush_batch()
        self.assertEqual(t.key_dependents("k1"), 2)
        tamper(self.db, rebound(self.db, 1, key_id="kx"), ("UPDATE checkpoint SET active_key_id = 'kx'", ()),
               ("INSERT INTO used_keys VALUES ('kx')", ()))
        with self.assertRaisesRegex(SpoolError, "not loaded"):
            t.key_dependents("k1")
        self.assertEqual(t.state, "serving")

    def test_usage_counts_an_open_row_whose_intent_is_pruned(self) -> None:
        """The intent acknowledged and pruned, then its open row deleted with its indexes: no row and no checkpoint
        says it was there, only `usage` (k1 2 -> 1, t2 1 -> 0 before). Refused; nothing stops (4.4 step 4)."""
        t = self.start(store=step7.FakeAuditStore())
        self.start(stream="preauth")
        self.assertTrue(t.may_forward)
        t.write_intent("w2", "t2", FIELDS)
        (seq,) = self.raw().execute("SELECT seq FROM open_intents").fetchone()
        t.apply_ack("tenant", seq, seq, 1, [AckReceipt(seq, "committed")])
        self.assertEqual((t.key_dependents("k1"), t.tenant_dependents("t2")), (2, 1))
        tamper(self.db, ("DELETE FROM open_intents", ()))
        for ask in (lambda: t.key_dependents("k1"), lambda: t.tenant_dependents("t2")):
            with self.assertRaisesRegex(SpoolError, "usage differs"):
                ask()
        self.assertEqual(t.state, "serving")

    def test_a_broken_index_page_makes_the_file_corrupt(self) -> None:
        """`integrity_check` fails and so does `quick_check`: `corrupt`, as at start (7.3)."""
        t, place = self.live()
        break_page(self.db, "records_key")
        self.assertEqual(self.refused(place, key_id="k1"), [(self.dir, "instance_not_answering:tenant")])
        self.assertEqual((t.state, t.reason), ("corrupt", "key_dependents:quick_check"))

    def test_the_active_key_counts_from_memory_too(self) -> None:
        """Every row pruned after a rotation to k2, then the checkpoint set back to k1, a loaded key in `used_keys`:
        the file says k2 has no dependent, the instance still chains under it."""
        t = self.start(store=step7.FakeAuditStore())
        p = self.start(stream="preauth")
        t.rotate_key("k2")
        p.rotate_key("k2")
        (head,) = self.raw().execute("SELECT head_seq FROM checkpoint").fetchone()
        t.apply_ack("tenant", head, head, 1, [])
        self.assertEqual(t.key_dependents("k2"), 1)
        tamper(self.db, ("UPDATE checkpoint SET active_key_id = 'k1'", ()))
        self.assertEqual((t.key_dependents("k2"), t.key_dependents("k1")), (1, 1))

    def test_a_cut_removed_or_replaced_wal_refuses(self) -> None:
        """No guard of this round: SQLite in the writer's process keeps the frames it knows in the shared `-shm`, so a
        `-wal` that lost them is a short read (`SQLITE_IOERR_SHORT_READ`), never fewer rows; nothing stops here, the
        next write's own check does (7.3)."""
        for how in ("cut", "removed", "replaced", "both side files removed"):
            with self.subTest(how=how):
                t, place = self.live()
                fix3.page_of(self.db, "records")  # w0 in the main file; w2 written again into the -wal below
                self.outside_write_done()  # that checkpoint ran on a second connection (README 20 (a))
                t.write_intent("w3", "t2", FIELDS)
                if how == "cut":
                    os.truncate(self.db + "-wal", 0)
                else:
                    os.unlink(self.db + "-wal")
                    if how == "replaced":
                        Path(self.db + "-wal").touch()
                    elif how != "removed":
                        os.unlink(self.db + "-shm")
                self.assertEqual(self.refused(place, key_id="k1"), [(self.dir, "instance_not_answering:tenant")])
                with self.assertRaisesRegex(SpoolError, "SHORT_READ"):
                    t.tenant_dependents("t2")
                for s in self.spools:
                    s.close()
                self.spools.clear()
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))

    def test_whole_files_still_count(self) -> None:
        """Every check passes on a serving file of intents, outcomes, an open row, a buffered record and a read."""
        t, place = self.live()
        t.flush_batch()  # the guard's first reading
        t.buffer_record("b1", "t1", FIELDS, OK)
        t.flush_batch()
        t.write_read_outcome("r1", "t2", FIELDS, OK)
        (rows,), (t2,) = (self.raw().execute(sql).fetchone() for sql in (
            "SELECT (SELECT count(*) FROM records) + (SELECT count(*) FROM open_intents)",
            "SELECT (SELECT count(*) FROM records WHERE tenant_id = 't2') + (SELECT count(*) FROM open_intents)"))
        self.assertEqual((rows, t2), (6, 3))  # w0 (2), w2 and its open row, b1, r1; t2: w2, its open row, r1
        self.assertEqual(probe([place], key_id="k1").count, rows + 2)  # and both checkpoints
        self.assertEqual(probe([place], tenant_id="t2").count, t2)
        with mock.patch.object(reads_mod, "INTEGRITY_CHECK", fix3.SAYS_OK):
            self.assertEqual(t.key_dependents("k1"), rows + 1)


    def test_under_key_missing_both_counts_still_answer(self) -> None:
        """The other state that answers: a key the start could not load is missing at start too, so it is no refusal
        here (`missing_keys`); only a key missing since then is."""
        t = self.start()
        t.write_intent("w0", "t1", FIELDS)
        t.write_outcome("w0", OK)
        t.rotate_key("k2")
        t.close()
        t = self.start(step7.base.FakeKeys(current="k2", unloadable=("k1",)))
        self.assertEqual((t.state, t.missing_keys), ("key_missing", ("k1",)))
        (k1,) = self.raw().execute("SELECT count(*) FROM records WHERE key_id = 'k1'").fetchone()
        self.assertEqual((k1, t.key_dependents("k1"), t.key_dependents("k2"), t.tenant_dependents("t1")), (3, 3, 1, 2))

    def test_the_open_rows_table_emptied_alone_makes_the_file_corrupt(self) -> None:
        """Its indexes untouched: step 4 reads the open rows by `seq` through an index that names rows the table no
        longer has, and SQLite reports `SQLITE_CORRUPT` (7.3)."""
        t, place = self.live()
        empty_table(self.db, "open_intents")
        self.assertEqual(self.refused(place, tenant_id="t2"), [(self.dir, "instance_not_answering:tenant")])
        self.assertEqual((t.state, t.reason), ("corrupt", "tenant_dependents:SQLITE_CORRUPT"))

    def test_the_seq_index_of_open_rows_emptied_alone_fails_the_file_closed(self) -> None:
        """An index alone, but the one step 4 reads the open rows through: it sees none, and the intent w2 has no open
        row, so the file fails closed before `integrity_check` is asked (both SQLite versions alike)."""
        t, place = self.live()
        fix3.page_of(self.db, "open_intents")
        fix3.empty_index(self.db, "sqlite_autoindex_open_intents_2", checkpoint=False)
        self.assertEqual(self.refused(place, key_id="k1"), [(self.dir, "instance_not_answering:tenant")])
        self.assertEqual((t.state, t.reason), ("failed_closed", "key_dependents:open_row_missing:w2"))

    def test_the_newest_row_cut_with_head_seq_but_not_head_chain_fails_the_file_closed(self) -> None:
        """The checkpoint changed with the rows: one row fewer and `head_seq` one lower, `head_chain` left."""
        t, place = self.live()
        tamper(self.db, ("DELETE FROM records WHERE seq = (SELECT max(seq) FROM records)", ()),
               ("UPDATE checkpoint SET head_seq = head_seq - 1", ()))
        self.assertEqual(self.refused(place, key_id="k1"), [(self.dir, "instance_not_answering:tenant")])
        self.assertEqual((t.state, t.reason), ("failed_closed", "key_dependents:head_chain_mismatch"))


class OfflineTests(s7.Case):
    """retire.py: a folder with no instance, read without a key."""

    def test_open_rows_deleted_with_their_indexes_refuse(self) -> None:
        self.failed_pair()
        folder = self.copy()
        tamper(os.path.join(folder, "spool-tenant.db"), ("DELETE FROM open_intents", ()))
        for question in ({"key_id": "k1"}, {"tenant_id": "t2"}):
            self.assertEqual(probe([self.place(folder)], **question).refused, [(folder, "step4:open_row_missing")])

    def test_the_newest_row_cut_with_head_seq_but_not_head_chain_refuses(self) -> None:
        self.failed_pair()
        folder = self.copy()
        tamper(os.path.join(folder, "spool-tenant.db"),
               ("DELETE FROM records WHERE seq = (SELECT max(seq) FROM records)", ()),
               ("UPDATE checkpoint SET head_seq = head_seq - 1", ()))
        self.assertEqual(probe([self.place(folder)], key_id="k1").refused, [(folder, "step4:head_chain_mismatch")])

    def test_a_changed_key_id_of_a_row_refuses(self) -> None:
        self.failed_pair()
        folder = self.copy()
        tamper(os.path.join(folder, "spool-tenant.db"), ("UPDATE records SET key_id = 'k0' WHERE seq = 1", ()))
        self.assertEqual(probe([self.place(folder)], key_id="k1").refused, [(folder, "step4:record_binding")])

    def test_usage_counts_an_open_row_whose_intent_is_pruned(self) -> None:
        t = self.start(store=step7.FakeAuditStore())
        t.write_intent("w2", "t2", FIELDS)
        (seq,) = self.raw().execute("SELECT seq FROM open_intents").fetchone()
        t.apply_ack("tenant", seq, seq, 1, [AckReceipt(seq, "committed")])
        t.fail_closed("from_plt_032")
        t.close()
        p = self.start(stream="preauth")
        p.fail_closed("from_plt_032")
        p.close()
        folder = self.copy()
        self.assertEqual(probe([self.place(folder)], tenant_id="t2").count, 1)
        tamper(os.path.join(folder, "spool-tenant.db"), ("DELETE FROM open_intents", ()))
        self.assertEqual(probe([self.place(folder)], tenant_id="t2").refused, [(folder, "usage_differs")])

    def test_an_emptied_late_file_refuses(self) -> None:
        """Its rows deleted with their index: TX10 makes the table with its first rows, so none left is damage."""
        self.failed_pair()
        folder = self.copy()
        tamper(os.path.join(folder, "spool-late.db"), ("DELETE FROM late", ()))
        for question in ({"key_id": "k1"}, {"tenant_id": "t1"}):
            self.assertEqual(probe([self.place(folder)], **question).refused, [(folder, "late_file_empty")])


if __name__ == "__main__":
    unittest.main()
