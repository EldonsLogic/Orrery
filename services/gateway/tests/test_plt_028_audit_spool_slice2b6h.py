"""PLT-028 slice 2b-6h: the two answered questions of Eldon's line-by-line of #1034 (both founders, 2026-12-24).

Item 33: a plain `-wal` or `-shm` with a second name (a hard link) refuses the start as `corrupt` (`wal_hard_link`,
`shm_hard_link`), one page, no marker; with the other name gone the next start serves every record. A hard link at the
main file, or one made while the file serves, passes as before.
Item 19: a SQLite error in step 4 or 7 that is no proof of damage (and a full disk in the usage rewrite or TX6, #947)
stops the start without serving: `StartInterrupted`, one page `start_interrupted`, no marker; the next start serves. A
corruption code, an I/O error on COMMIT and a failed check of the rows keep what they did.
Also: the `-wal` looks never follow a symbolic link, so a link put there while serving stops the next write as
`wal_replaced`.

Real files on disk; SQLite errors a test cannot make on purpose are a patched `verify_file` or `read_local`.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b6d as d  # noqa: E402
import test_plt_028_audit_spool_slice2b6g as g  # noqa: E402
from test_plt_028_audit_spool_checks import _sqlite_error  # noqa: E402

from gateway.spool import EpochFenced, SpoolCorrupt, SpoolFile, StartInterrupted  # noqa: E402
from gateway.spool import reconcile  # noqa: E402
from gateway.spool import spool as spool_module  # noqa: E402

FIELDS, TS = d.FIELDS, d.TS
PREAUTH = "spool-preauth.db"


def err(name: str, cls=sqlite3.OperationalError) -> sqlite3.Error:
    code = getattr(sqlite3, name, None)
    return _sqlite_error(cls, code if code is not None else {"SQLITE_IOERR_DATA": 8202,
                                                             "SQLITE_IOERR_CORRUPTFS": 8458}[name], name)


# Each class of passing error (item 19): disk I/O, cannot open, another process's lock, rights, full disk, WAL race.
# Slice 2b-6i: CORRUPTFS too (the partner's answer of 2026-12-25 09:41Z; it was in the damage list below before).
PASSING = ("SQLITE_IOERR_READ", "SQLITE_IOERR_FSTAT", "SQLITE_IOERR_SHMMAP", "SQLITE_CANTOPEN", "SQLITE_BUSY",
           "SQLITE_LOCKED", "SQLITE_READONLY_RECOVERY", "SQLITE_PERM", "SQLITE_FULL", "SQLITE_PROTOCOL",
           "SQLITE_IOERR_CORRUPTFS")


def fail_sql(transaction: str, sql: str, error: sqlite3.Error):
    """Patches `_transaction` so that, in the write named `transaction` only, the statement `sql` raises `error`."""
    real_tx = SpoolFile._transaction

    def run(spool, name, fn, **kw):
        if name != transaction:
            return real_tx(spool, name, fn, **kw)
        real = spool._conn

        class Proxy:
            def __getattr__(self, attr):
                return getattr(real, attr)

            def execute(self, statement, *args):
                if statement == sql:
                    raise error
                return real.execute(statement, *args)

        spool._conn = Proxy()
        try:
            return real_tx(spool, name, fn, **kw)
        finally:
            if spool._conn is not None:
                spool._conn = real

    return mock.patch.object(SpoolFile, "_transaction", run)


class Case(g.Case):
    def old_file(self, stream: str = "tenant") -> None:
        """An old file with one open row, so that every step runs (TX0, step 4, TX6, and step 7 with a store);
        `preauth` has no open rows, so one ordinary record."""
        s = self.start(stream=stream)
        if stream == "tenant":
            s.write_intent("a1", "t1", FIELDS)
        s.close()

    def start_with_pager(self, stream: str = "tenant", **kw):
        pages: list = []
        try:
            s = SpoolFile.start(self.dir, stream=stream, instance_id=base.INSTANCE, keys=base.FakeKeys(),
                                clock=lambda: TS, pager=lambda event, detail: pages.append((event, detail)), **kw)
        except BaseException as exc:  # noqa: BLE001 - examined by the caller
            return pages, None, exc
        self.spools.append(s)
        return pages, s, None

    def fake_store(self):
        return d.slice2b6c.FakeAuditStore()

    def raw_write(self, sql: str) -> None:
        """Changes a closed file and keeps its `-wal` (no checkpoint at close), so no start pages a missing one."""
        conn = sqlite3.connect(self.db, isolation_level=None)
        try:
            conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
            conn.execute(sql)
        finally:
            conn.close()

    def records(self, db: str | None = None) -> int:
        """Read-only, after every spool is closed: closing a read-only connection keeps the `-wal`."""
        conn = sqlite3.connect("file:" + (db or self.db) + "?mode=ro", uri=True)
        try:
            return conn.execute("SELECT count(*) FROM records").fetchone()[0]
        finally:
            conn.close()

    def refused_once(self, reason: str, **kw) -> None:
        pages, s, exc = self.start_with_pager(**kw)
        self.assertIsNone(exc)
        self.assertEqual((s.state, s.reason, s.ready), ("corrupt", reason, False))
        self.assertEqual(pages, [("corrupt", reason)])
        s.close()
        self.no_marker()

    def interrupted_once(self, reason: str, stream: str = "tenant", **kw) -> None:
        pages, s, exc = self.start_with_pager(stream, **kw)
        self.assertIsNone(s)
        self.assertIsInstance(exc, StartInterrupted)
        self.assertEqual(pages, [("start_interrupted", f"{stream}: {reason}")])
        self.no_marker()

    def serves(self, **kw) -> SpoolFile:
        s = self.start(**kw)  # `stream` passes through
        self.assertEqual((s.state, s.reason), ("serving", ""), s.pages)
        return s


class HardLinkTests(Case):
    """Item 33."""

    def test_a_backup_link_at_the_wal_or_shm_refuses_until_it_is_gone(self) -> None:
        for suffix in ("-wal", "-shm"):
            with self.subTest(at=suffix):
                self.clear()
                self.old_file()
                Path(self.db + suffix).touch()
                other = os.path.join(self.dir, "backup" + suffix)
                os.link(self.db + suffix, other)
                self.refused_once(suffix[1:] + "_hard_link")
                os.unlink(other)
                self.serves().close()
                self.assertEqual(self.records(), 2)  # the intent, and its outcome by TX6 of the start that served

    def test_the_wal_of_preauth_linked_to_the_tenant_file(self) -> None:
        """The case of the review: `preauth` is refused before it opens anything, and the tenant file is untouched."""
        self.old_file()
        self.serves().close()
        p = SpoolFile.start(self.dir, stream="preauth", instance_id=base.INSTANCE, keys=base.FakeKeys(), clock=lambda: TS)
        p.close()
        preauth = os.path.join(self.dir, PREAUTH)
        if os.path.exists(preauth + "-wal"):
            os.unlink(preauth + "-wal")
        before = hashlib.sha256(Path(self.db).read_bytes()).hexdigest()
        os.link(self.db, preauth + "-wal")
        pages = []
        p = SpoolFile.start(self.dir, stream="preauth", instance_id=base.INSTANCE, keys=base.FakeKeys(), clock=lambda: TS,
                            pager=lambda *a: pages.append(a))
        self.assertEqual((p.state, p.reason, pages), ("corrupt", "wal_hard_link", [("corrupt", "wal_hard_link")]))
        p.close()
        self.assertEqual(hashlib.sha256(Path(self.db).read_bytes()).hexdigest(), before)
        self.assertFalse([n for n in os.listdir(self.dir) if n.endswith((".failed", ".corrupt"))])
        os.unlink(preauth + "-wal")
        self.serves().close()
        self.assertEqual(self.records(), 2)

    def test_a_link_put_in_between_two_looks(self) -> None:
        """After the first look (before and after `connect`), and in TX0 before BEGIN and before COMMIT."""
        for point in ("open.before_connect", "open.after_connect", "tx0.before_begin", "tx0.before_commit"):
            for suffix in ("-wal", "-shm"):
                with self.subTest(point=point, at=suffix):
                    self.clear()
                    self.old_file()
                    Path(self.db + suffix).touch()
                    other = os.path.join(self.dir, "backup" + suffix)

                    def hook(at, point=point, suffix=suffix, other=other):
                        if at == point and not os.path.exists(other):
                            os.link(self.db + suffix, other)

                    self.refused_once(suffix[1:] + "_hard_link", test_hook=hook, environment="test")
                    os.unlink(other)
                    self.serves().close()
                    self.assertEqual(self.records(), 2)

    def test_a_link_to_another_file_after_connect_leaves_that_file_alone(self) -> None:
        """The look before SQLite's first statement: the first connection cuts and rebuilds the `-shm`, and reads the
        `-wal`, so a later look would come after the other file was written."""
        for suffix in ("-wal", "-shm"):
            with self.subTest(at=suffix):
                self.clear()
                self.old_file()
                victim = os.path.join(self.dir, "victim")
                Path(victim).write_bytes(b"v" * 40000)

                def hook(at, suffix=suffix, victim=victim):
                    if at == "open.after_connect":
                        if os.path.exists(self.db + suffix):
                            os.unlink(self.db + suffix)
                        os.link(victim, self.db + suffix)

                self.refused_once(suffix[1:] + "_hard_link", test_hook=hook, environment="test")
                self.assertEqual(Path(victim).read_bytes(), b"v" * 40000)

    def test_a_fresh_start_with_a_linked_orphan_shm(self) -> None:
        victim = os.path.join(self.dir, "victim")
        Path(victim).write_bytes(b"v" * 100)
        os.link(victim, self.db + "-shm")
        self.refused_once("shm_hard_link")
        self.assertFalse(os.path.exists(self.db))
        self.assertEqual(Path(victim).read_bytes(), b"v" * 100)

    def test_a_hard_link_at_the_main_file_still_serves(self) -> None:
        self.old_file()
        os.link(self.db, os.path.join(self.dir, "backup.db"))
        self.serves().close()

    def test_a_link_made_while_serving_passes(self) -> None:
        """The rule is for the start: a hard-link backup of a running gateway does not stop its writes."""
        s = self.serves()
        os.link(self.db + "-wal", os.path.join(self.dir, "backup-wal"))
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.assertEqual(s.state, "serving")


class WalSymlinkTests(Case):
    def test_a_symbolic_link_at_the_wal_while_serving_stops_the_next_write(self) -> None:
        """Eldon's tried case on #1044: the `-wal` moved away and a link to it put in its place. Before, writes went on
        with no page (the look followed the link to the same file)."""
        s = self.serves()
        os.rename(self.db + "-wal", self.db + "-wal.away")
        os.symlink(self.db + "-wal.away", self.db + "-wal")
        with self.assertRaises(SpoolCorrupt):
            s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_replaced"))
        self.assertTrue(os.path.exists(self.db + ".corrupt"))


    def test_a_link_at_the_wal_put_in_during_the_open(self) -> None:
        """No `-wal` when the start pinned it. A symbolic link put there before SQLite's first statement is refused by
        SQLite itself (`sqlite:SQLITE_CANTOPEN`, SQLite 3.45.1). One put there after SQLite opened its `-wal` (here
        right after `quick_check`, the writer's own `-wal` moved away) is refused as `wal_symlink`; before, the look
        followed it and the start served."""
        for point in ("open.before_connect", "open.after_connect"):
            with self.subTest(point=point):
                self.clear()
                self.old_file()
                if os.path.exists(self.db + "-wal"):
                    os.unlink(self.db + "-wal")

                def hook(at, point=point):
                    if at == point:
                        os.symlink(os.path.join(self.dir, "elsewhere-wal"), self.db + "-wal")

                pages, s, exc = self.start_with_pager(test_hook=hook, environment="test")
                self.assertEqual((exc, s.state, s.reason), (None, "corrupt", "sqlite:SQLITE_CANTOPEN"))
                s.close()
                self.no_marker()
        self.clear()
        self.old_file()
        if os.path.exists(self.db + "-wal"):
            os.unlink(self.db + "-wal")
        real = SpoolFile._check_opened

        def then_link(spool):
            real(spool)
            os.rename(self.db + "-wal", self.db + "-wal.away")
            os.symlink(self.db + "-wal.away", self.db + "-wal")

        with mock.patch.object(SpoolFile, "_check_opened", then_link):
            pages, s, exc = self.start_with_pager()
        self.assertEqual((exc, s.state, s.reason), (None, "corrupt", "wal_symlink"))
        self.assertEqual(pages, [("wal_missing_at_start", "tenant"), ("corrupt", "wal_symlink")])  # the -wal removed above
        s.close()
        self.no_marker()


class PassingErrorTests(Case):
    """Item 19."""

    def test_step4_passing_errors_write_no_marker(self) -> None:
        for name in PASSING:
            with self.subTest(code=name):
                self.clear()
                self.old_file()
                with mock.patch("gateway.spool.spool.verify_file", side_effect=err(name)):
                    self.interrupted_once(f"step4:{name}")
                self.serves().close()

    def test_preauth_too(self) -> None:
        self.old_file("preauth")
        with mock.patch("gateway.spool.spool.verify_file", side_effect=err("SQLITE_IOERR_READ")):
            self.interrupted_once("step4:SQLITE_IOERR_READ", stream="preauth")
        self.assertFalse(os.path.exists(os.path.join(self.dir, PREAUTH + ".failed")))
        self.serves(stream="preauth").close()

    def test_step7_passing_errors_write_no_marker(self) -> None:
        for name in PASSING:
            with self.subTest(code=name):
                self.clear()
                self.old_file()
                with mock.patch.object(reconcile, "read_local", side_effect=err(name)):
                    self.interrupted_once(f"step7:{name}", store=self.fake_store())
                self.serves(store=self.fake_store()).close()

    def test_damage_keeps_what_it_did(self) -> None:
        """A corruption code stays `corrupt` (no marker, as before this slice); a short read, a checksum failure and
        any other error stay `failed_closed` with `.failed`."""
        for step in ("step4", "step7"):
            for name, state in (("SQLITE_CORRUPT", "corrupt"), ("SQLITE_NOTADB", "corrupt"),
                                ("SQLITE_IOERR_SHORT_READ", "failed_closed"), ("SQLITE_IOERR_DATA", "failed_closed"),
                                ("SQLITE_ERROR", "failed_closed"),
                                # #1063 L1: a hot journal, a file moved while open, a link at the path
                                ("SQLITE_READONLY_ROLLBACK", "failed_closed"), ("SQLITE_READONLY_DBMOVED", "failed_closed"),
                                ("SQLITE_CANTOPEN_SYMLINK", "failed_closed")):
                with self.subTest(step=step, code=name):
                    self.clear()
                    self.old_file()
                    target = (mock.patch("gateway.spool.spool.verify_file", side_effect=err(name)) if step == "step4"
                              else mock.patch.object(reconcile, "read_local", side_effect=err(name)))
                    with target:
                        s = self.start(store=self.fake_store())
                    self.assertEqual((s.state, s.reason), (state, f"{step}:{name}"))
                    self.assertEqual(os.path.exists(self.db + ".failed"), state == "failed_closed")
                    s.close()

    def test_commit_errors_and_failed_row_checks_keep_their_marker(self) -> None:
        self.old_file()
        self.raw_write("UPDATE records SET chain = zeroblob(32) WHERE seq = 1")
        s = self.start()
        self.assertEqual(s.state, "failed_closed")
        self.assertTrue(os.path.exists(self.db + ".failed"))
        s.close()
        self.clear()
        self.old_file()
        with fail_sql("tx6", "COMMIT", err("SQLITE_IOERR_FSYNC")):
            s = self.start()
        self.assertEqual((s.state, s.reason), ("failed_closed", "tx6_commit_io_error"))
        self.assertTrue(os.path.exists(self.db + ".failed"))

    def test_a_full_disk_in_the_usage_rewrite_or_tx6_writes_no_marker(self) -> None:
        """#947's question, answered with item 19."""
        full = err("SQLITE_FULL")
        self.old_file()
        with mock.patch.object(SpoolFile, "_close_open_row", side_effect=full):
            self.interrupted_once("tx6:SQLITE_FULL")
        self.serves().close()
        self.assertEqual(self.records(), 2)
        self.raw_write("UPDATE usage SET units = 99")
        with mock.patch.object(SpoolFile, "_rewrite_usage", side_effect=full):
            self.interrupted_once("step4_usage_rewrite:SQLITE_FULL")
        self.serves().close()

    def test_a_full_disk_on_the_commit_of_tx6(self) -> None:
        """Read as #947's full disk: SQLITE_FULL on COMMIT is rolled back, so nothing is half written."""
        self.old_file()
        with fail_sql("tx6", "COMMIT", err("SQLITE_FULL")):
            self.interrupted_once("tx6:SQLITE_FULL")
        self.serves().close()
        self.assertEqual(self.records(), 2)

    def test_the_usage_rewrite_before_and_on_commit(self) -> None:
        """Before COMMIT (its `BEGIN`, its reads) a passing error writes no marker; on COMMIT it keeps `.failed`."""
        for how, failing in (("BEGIN", fail_sql("usage_rewrite", "BEGIN IMMEDIATE", err("SQLITE_BUSY"))),
                             ("read", mock.patch.object(SpoolFile, "_rewrite_usage", side_effect=err("SQLITE_IOERR_READ")))):
            with self.subTest(at=how):
                self.clear()
                self.old_file()
                self.raw_write("UPDATE usage SET units = 99")
                with failing:
                    self.interrupted_once("step4_usage_rewrite:" + ("SQLITE_BUSY" if how == "BEGIN" else "SQLITE_IOERR_READ"))
                self.serves().close()
        self.clear()
        self.old_file()
        self.raw_write("UPDATE usage SET units = 99")
        with fail_sql("usage_rewrite", "COMMIT", err("SQLITE_BUSY")):
            s = self.start()
        self.assertEqual((s.state, s.reason), ("failed_closed", "step4_usage_rewrite:SpoolError"))
        self.assertTrue(os.path.exists(self.db + ".failed"))



class Fix1Tests(Case):
    """#1063 fix round 1: look 1's own reason (L6) and the read's second compare with a plain copy (#1044 L4/N5)."""

    def test_look_1_refuses_before_the_wal_is_opened(self) -> None:
        """Closing a descriptor of another log's file would drop this process's locks on it, so the linked `-wal` is
        never opened: look 1 refuses before the pin (look 2 alone would refuse too, after the pin)."""
        self.old_file()
        self.serves().close()
        other = os.path.join(self.dir, "backup-wal")
        os.link(self.db + "-wal", other)
        real_pin, pinned = spool_module._pin, []

        def pin(path):
            pinned.append(os.path.basename(path))
            return real_pin(path)

        with mock.patch.object(spool_module, "_pin", pin):
            self.refused_once("wal_hard_link")
        self.assertNotIn("spool-tenant.db-wal", pinned)
        os.unlink(other)
        self.serves().close()

    def test_a_copy_put_in_place_just_before_a_read_connects(self) -> None:
        """`reads.py`: the compare after the read's `connect` fences a plain copy (same owner row) swapped in between
        the first look and `connect`; without it the copy would be read."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        real, seen = sqlite3.connect, {}

        def connect(*a, **kw):
            if "mode=ro" in str(a[0]) and not seen:
                seen["copy"] = self.db + ".copy"
                Path(seen["copy"]).write_bytes(Path(self.db).read_bytes())
                os.rename(self.db, self.db + ".away")
                os.rename(seen["copy"], self.db)
            return real(*a, **kw)

        with mock.patch.object(sqlite3, "connect", connect):
            with self.assertRaises(EpochFenced):
                s.local_snapshot()
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        self.assertEqual([event for event, _ in s.pages].count("fenced"), 1)
        self.replaced_marker()  # card 2


if __name__ == "__main__":
    unittest.main()
