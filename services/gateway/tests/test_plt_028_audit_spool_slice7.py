"""PLT-028 slice 7: the retirement probe of 4.5, its per-tenant twin of ADR-0069 5.5 and steps 3 and 4 of leaving
`failed_closed` (gateway-audit-spool.md 2.3, 7.4): GLB-T75, the spool half of GLB-T44 and the second half of GLB-T87.

Real files on disk; a fake sender, a fake store and a fake key administrator. Nothing sleeps.
"""
from __future__ import annotations

import dataclasses
import fcntl
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice4 as s4  # noqa: E402

from gateway.spool import PlatformOperator, SpoolFile  # noqa: E402
from gateway.spool import destroy as destroy_mod  # noqa: E402
from gateway.spool.destroy import DestroyApproval, DestroyRefused, destroy  # noqa: E402
from gateway.spool.file_guard import file_digests, files_digest, tombstone_suffix  # noqa: E402
from gateway.spool import retire as retire_mod  # noqa: E402
from gateway.spool.retire import SpoolPlace, probe, retire_key  # noqa: E402

FIELDS, OK, ADMIN = s4.FIELDS, s4.OK, s4.ADMIN
BOTH = frozenset({"tenant", "preauth"})
GONE = tombstone_suffix(base.INSTANCE)  # #1145 L7: what `.destroying` becomes at the end
DATA = ("spool-tenant.db", "spool-tenant.db-wal", "spool-tenant.db-shm", "spool-late.db", "spool-late.db-wal",
        "spool-late.db-shm")


class Case(s4.Case):
    def place(self, folder: str | None = None, **kw) -> SpoolPlace:
        return SpoolPlace(folder or self.dir, base.INSTANCE, **kw)

    def names(self, folder: str | None = None) -> dict[str, bytes]:
        folder = folder or self.dir
        return {n: Path(folder, n).read_bytes() if Path(folder, n).is_file() and not Path(folder, n).is_symlink()
                else os.lstat(os.path.join(folder, n)).st_mode for n in sorted(os.listdir(folder))}

    def copy(self) -> str:
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        for name in os.listdir(self.dir):
            if os.path.isfile(os.path.join(self.dir, name)):
                shutil.copy2(os.path.join(self.dir, name), folder)
        return folder

    def copy_with(self, suffix: str) -> SpoolPlace:
        folder = self.copy()
        if suffix:
            Path(folder, "spool-tenant.db" + suffix).touch()
        return self.place(folder)

    def copy_without(self, name: str) -> SpoolPlace:
        folder = self.copy()
        os.unlink(os.path.join(folder, name))
        return self.place(folder)

    def copy_lock(self, make) -> SpoolPlace:
        folder = self.copy()
        lock = os.path.join(folder, "spool-tenant.db.lock")
        os.unlink(lock)
        make(lock)
        return self.place(folder)

    def copy_appended(self, name: str) -> SpoolPlace:
        folder = self.copy()
        with open(os.path.join(folder, name), "ab") as f:
            f.write(b"\x00" * 100)
        return self.place(folder)

    def copy_checkpointed(self, name: str) -> SpoolPlace:
        folder = self.copy()
        conn = sqlite3.connect(os.path.join(folder, name), isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
        return self.place(folder)

    def copy_chmod(self, mode: int) -> SpoolPlace:
        folder = self.copy()
        os.chmod(os.path.join(folder, "spool-preauth.db"), mode)
        return self.place(folder)

    def copy_sql(self, sql: str) -> SpoolPlace:
        folder = self.copy()
        conn = sqlite3.connect(os.path.join(folder, "spool-tenant.db"), isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        try:
            conn.execute(sql)
        finally:
            conn.close()
        return self.place(folder)

    def copy_damaged(self) -> SpoolPlace:
        """The root page of `records` with a broken header: the file opens, `quick_check` finds it."""
        folder = self.copy()
        path = os.path.join(folder, "spool-tenant.db")
        conn = sqlite3.connect(path, isolation_level=None)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            ((page,),), ((root,),) = conn.execute("PRAGMA page_size"), conn.execute(
                "SELECT rootpage FROM sqlite_schema WHERE name = 'records'")
        finally:
            conn.close()
        with open(path, "r+b") as f:
            f.seek((root - 1) * page + 5)  # where its cell content area starts
            f.write(b"\xff\xff")
        return self.place(folder)

    def failed_pair(self, *, rotate: bool = False) -> None:
        """A replaced instance: both files failed closed, rows under k1 (and k2 after a rotation), an open row of t2,
        a late outcome of t1."""
        self.failed_with_open_rows()
        t = self.start(base.FakeKeys())
        self.assertEqual(t.state, "failed_closed")
        t.close()
        p = self.start(stream="preauth")
        p.flush_batch()  # the guard's first reading, as `start_flusher` takes it
        p.buffer_record("p1", "t5", slice2a.ROUTE, {"status": 401, "reason": "credentials_invalid"})
        p.flush_batch()
        if rotate:
            p.rotate_key("k2")
        p.fail_closed("from_plt_032")
        p.close()

    def drained(self, stream: str = "tenant", **kw):
        report = self.run_drain(stream=stream, **kw)
        self.assertEqual((report.stopped, report.finish_audited), ("", True))
        return report

    def approval(self, stream: str = "tenant", **changes) -> DestroyApproval:
        return dataclasses.replace(DestroyApproval("deprovisioning", "dep-41", base.INSTANCE, stream, False), **changes)

    def destroy(self, stream: str = "tenant", drained=None, *, approval=None, operator=ADMIN, told=None):
        self.told = [] if told is None else told
        return destroy(self.dir, stream=stream, instance_id=base.INSTANCE, drained=drained,
                       approval=approval or self.approval(stream), operator=operator,
                       platform_stream=lambda event, fields: self.told.append((event, dict(fields))))


class ProbeTests(Case):
    def test_the_retirement_probe_fails_closed_on_an_unreachable_unreadable_or_corrupt_volume(self) -> None:
        """GLB-T75 (4.5): every place that cannot be counted refuses, each with its reason, never a 0."""
        self.failed_pair()
        good = self.place(destroyed=frozenset())
        answer = probe([good], key_id="k1")  # 4.5: records, open rows, the checkpoint, late rows; per file
        self.assertEqual((answer.refused, answer.found), ([], [(self.dir, "spool-tenant.db", 4 + 2 + 1),
                                                              (self.dir, "spool-preauth.db", 1 + 1),
                                                              (self.dir, "spool-late.db", 1)]))
        empty = tempfile.mkdtemp(dir=self.dir)  # an unmounted mount point looks like this
        cases = {
            "volume_unreachable:ENOENT": lambda: self.place(os.path.join(self.dir, "gone")),
            "file_absent:tenant": lambda: self.place(empty),
            "side_file_without_main": lambda: self.copy_without("spool-tenant.db"),
            "file_corrupt": lambda: self.copy_with(".corrupt"),
            "destroy_unfinished": lambda: self.copy_with(".destroying"),
            "unknown_spool_name": lambda: self.copy_with(".bak"),
            "integrity_check": lambda: self.copy_damaged(),  # #1145 round 3: stricter than quick_check
            "rows_missing": lambda: self.copy_sql("DELETE FROM records WHERE seq = 1"),
            "file_of_another_instance": lambda: SpoolPlace(self.copy_with("").directory, "gw-other"),
            "lock_missing": lambda: self.copy_without("spool-tenant.db.lock"),
            "wal_unread": lambda: self.copy_appended("spool-tenant.db-wal"),
            "late_wal_without_commit": lambda: self.copy_checkpointed("spool-late.db"),
            "schema": lambda: self.copy_sql("CREATE TABLE extra (a)"),
            "lock_unseen": lambda: self.copy_lock(lambda lock: os.symlink("elsewhere", lock)),
            "lock_not_regular": lambda: self.copy_lock(os.mkdir),
            "file_unread:file not ours": lambda: self.copy_chmod(0o640),
        }
        for why, make in cases.items():
            with self.subTest(why=why):
                place = make()
                before = self.names(place.directory) if os.path.isdir(place.directory) else None
                for question in ({"key_id": "k1"}, {"tenant_id": "t1"}):
                    answer = probe([good, place], **question)
                    self.assertEqual(answer.refused, [(place.directory, why)])
                    self.assertFalse(answer.clear)
                if before is not None:
                    self.assertEqual(self.names(place.directory), before)  # nothing created, nothing changed
        for question in ({"key_id": "k1"}, {"tenant_id": "t1"}):
            self.assertEqual(probe([], **question).refused, [("", "inventory_empty")])
            self.assertEqual(probe(["/a/folder"], **question).refused, [("", "place_malformed")])
            with mock.patch.object(retire_mod, "_count", side_effect=RuntimeError("no rule names it")):
                answer = probe([good], **question)
            self.assertEqual((answer.refused, answer.clear), ([(self.dir, "probe_failed:RuntimeError")], False))
        read_only = self.copy_with("")
        os.chmod(os.path.join(read_only.directory, "spool-tenant.db.lock"), 0o400)  # a volume mounted read-only
        self.assertEqual([found[1:] for found in probe([read_only], key_id="k1").found],
                         [found[1:] for found in probe([good], key_id="k1").found])
        held = os.open(os.path.join(self.dir, "spool-tenant.db.lock"), os.O_RDWR)
        self.addCleanup(os.close, held)
        fcntl.flock(held, fcntl.LOCK_EX)
        self.assertEqual(probe([good], key_id="k1").refused, [(self.dir, "file_locked")])

    def test_a_live_instance_is_asked_and_one_not_answering_refuses(self) -> None:
        t, p = self.start(), self.start(stream="preauth")
        t.write_intent("w1", "t1", FIELDS)
        t.flush_batch()  # the guard's first reading
        self.assertIs(t.buffer_record("b1", "t3", FIELDS, OK), True)  # buffered, not in the file yet
        live = self.place(live={"tenant": t, "preauth": p})
        self.assertEqual(probe([live], key_id="k1").count, 2 + 1 + 1)  # intent, open row, two checkpoints
        self.assertEqual(probe([live], tenant_id="t1").count, 2)
        self.assertEqual(probe([live], tenant_id="t3").count, 1)  # the buffer is counted too
        with mock.patch.object(p, "key_dependents", side_effect=TimeoutError("no answer")):
            self.assertEqual(probe([live], key_id="k1").refused, [(self.dir, "instance_not_answering:preauth")])
        self.assertEqual(probe([self.place(live={"tenant": t})], key_id="k1").refused,
                         [(self.dir, "instance_file_missing:preauth")])

    def test_the_probe_changes_no_name_and_no_byte_and_counts_a_truncated_wal(self) -> None:
        self.failed_pair()
        before = self.names()
        first = probe([self.place()], key_id="k1")
        self.assertEqual(self.names(), before)
        conn = sqlite3.connect(self.db)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()
        self.assertEqual(os.path.getsize(self.db + "-wal"), 0)
        self.assertEqual(probe([self.place()], key_id="k1").count, first.count)

    def test_deprovision_probe_covers_open_rows_late_file_and_preserved_volumes(self) -> None:
        """GLB-T44, the spool half (ADR-0069 5.5; 7.4): a tenant's rows are found in `records`, `open_intents`, the
        late file, the `preauth` file (host-tenant field), on a second preserved folder and on a live instance."""
        self.failed_pair()  # t1: w0, w1 intent and late outcome; t2: w2 open; t5: preauth
        expected = {"t1": 3 + 1 + 1, "t2": 1 + 1, "t5": 1}  # w0, w1 intents, w0 outcome; w1's open row; late w1
        for tenant, n in expected.items():
            with self.subTest(tenant=tenant):
                self.assertEqual(probe([self.place()], tenant_id=tenant).count, n)
        self.assertTrue(probe([self.place()], tenant_id="t9").clear)
        found = {name for _, name, n in probe([self.place()], tenant_id="t1").found if n}
        self.assertEqual(found, {"spool-tenant.db", "spool-late.db"})
        other = os.path.join(self.dir, "other")
        os.makedirs(other)
        s = SpoolFile.start(other, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            clock=lambda: base.TS)
        s.write_intent("x1", "t9", FIELDS)
        s.fail_closed("from_plt_032")
        s.close()
        live_folder = os.path.join(self.dir, "live")
        os.makedirs(live_folder)
        lt = SpoolFile.start(live_folder, stream="tenant", instance_id="gw-live", keys=base.FakeKeys(),
                             clock=lambda: base.TS)
        lp = SpoolFile.start(live_folder, stream="preauth", instance_id="gw-live", keys=base.FakeKeys(),
                             clock=lambda: base.TS)
        self.spools += [lt, lp]
        lt.write_intent("y1", "t9", FIELDS)
        places = [self.place(), self.place(other, destroyed=frozenset({"preauth"})),
                  SpoolPlace(live_folder, "gw-live", live={"tenant": lt, "preauth": lp})]
        answer = probe(places, tenant_id="t9")
        self.assertEqual((answer.refused, answer.count), ([], 2 + 2))


class DestroyTests(Case):
    def test_drain_destroy_then_the_keys_retire(self) -> None:
        """GLB-T87, the second half (7.4 steps 3 and 4; F5): the files count in deps(k) until they are destroyed; then
        the keys retire through the probe, and only then is the key administrator called."""
        self.failed_pair(rotate=True)
        retired = []
        reports = {stream: self.drained(stream) for stream in ("tenant", "preauth")}
        self.assertEqual(reports["tenant"].files, files_digest(self.db, os.path.join(self.dir, "spool-late.db")))
        for key in ("k1", "k2"):
            answer = retire_key([self.place()], key, keys=base.FakeKeys(current="k3"), retire=retired.append)
            self.assertGreater(answer.count, 0)
            self.assertFalse(answer.retired)
        self.assertEqual(retired, [])
        for stream in ("tenant", "preauth"):
            report = self.destroy(stream, reports[stream])
            self.assertEqual((report.gone, report.left, report.stopped), (True, [], ""))
            self.assertEqual([f["outcome"] for _, f in self.told], ["started", "files_gone"])
        self.assertEqual(sorted(os.listdir(self.dir)), ["spool-late.db.lock", "spool-preauth.db" + GONE,
                                                        "spool-preauth.db.lock", "spool-tenant.db" + GONE,
                                                        "spool-tenant.db.lock"])
        self.assertFalse(probe([self.place()], key_id="k1").clear)  # the inventory has not recorded the destroy
        done = self.place(destroyed=BOTH)
        self.assertTrue(probe([done], tenant_id="t1").clear)
        answer = retire_key([done], "k2", keys=base.FakeKeys(current="k2"), retire=retired.append)
        self.assertEqual((answer.refused, retired), ([("", "key_is_current")], []))
        for key in ("k1", "k2"):
            self.assertTrue(retire_key([done], key, keys=base.FakeKeys(current="k3"), retire=retired.append).retired)
        self.assertEqual(retired, ["k1", "k2"])
        with self.assertRaises(DestroyRefused) as caught:
            self.destroy("tenant", reports["tenant"])
        self.assertEqual(caught.exception.reason, "destroy_nothing_there")  # never "gone" twice

    def test_destroy_refuses_without_a_finished_drain_of_these_files_and_unlinks_nothing(self) -> None:
        self.failed_pair()
        tenant, preauth = self.drained(), self.drained("preauth")
        before = self.names()
        cases = {
            "destroy_no_drain_of_this_file": dict(drained=preauth),
            "destroy_drain_not_finished": dict(drained=dataclasses.replace(tenant, stopped="store down")),
            "destroy_drain_not_finished:told": dict(drained=dataclasses.replace(tenant, finish_audited=False)),
            "destroy_drain_left_wal_unread:not_walked": dict(drained=dataclasses.replace(tenant, tail="not_walked")),
            "destroy_drain_left_late_file_unread:tail": dict(drained=dataclasses.replace(tenant,
                                                                                         late_tail="unread_bytes")),
            "destroy_drain_left_late_file_unread:bound": dict(drained=dataclasses.replace(tenant,
                                                                                          late_limit="reached")),
            "destroy_no_drain_of_this_file:instance": dict(drained=dataclasses.replace(tenant, instance_id="gw-other")),
            "destroy_files_changed_since_drain:none": dict(drained=dataclasses.replace(tenant, files="")),
            "destroy_no_approval:kind": dict(drained=tenant, approval=self.approval(kind="archive")),
            "destroy_drain_left_wal_unread": dict(drained=dataclasses.replace(tenant, tail="unread_bytes")),
            "destroy_drain_left_late_file_unread": dict(drained=dataclasses.replace(tenant, late="late_shm_missing")),
            "destroy_files_changed_since_drain": dict(drained=dataclasses.replace(tenant, files="0" * 64)),
            "destroy_forensic_hold": dict(drained=tenant, approval=self.approval(forensic_hold=True)),
            "destroy_approval_for_another_file": dict(drained=tenant, approval=self.approval(stream="preauth")),
            "destroy_no_approval": dict(drained=tenant, approval=self.approval(reference="a person")),
            "destroy_operator_not_spool_admin_with_step_up": dict(drained=tenant,
                                                                 operator=PlatformOperator("op-7", True, False)),
        }
        for why, kw in cases.items():
            with self.subTest(why=why):
                with self.assertRaises(DestroyRefused) as caught:
                    self.destroy("tenant", **kw)
                self.assertEqual(caught.exception.reason, why.split(":")[0])
                self.assertEqual(self.told[-1][1]["outcome"], "refused")
                self.assertEqual(self.names(), before)
        lstat = os.lstat

        for suffix in (".corrupt", "-wal"):
            def failing_look(name, *a, **kw):
                if str(name).endswith(suffix):
                    raise OSError(5, "I/O error")
                return lstat(name, *a, **kw)

            with self.subTest(look=suffix), mock.patch("os.lstat", failing_look), \
                    self.assertRaises(DestroyRefused) as caught:
                self.destroy("tenant", tenant)
            self.assertEqual(caught.exception.reason, "destroy_file_unseen")  # a look that failed is not "not there"
            self.assertEqual(self.names(), before)
        Path(self.db + ".corrupt").touch()
        with self.assertRaises(DestroyRefused) as caught:
            self.destroy("tenant", tenant)
        self.assertEqual(caught.exception.reason, "destroy_file_corrupt")
        os.unlink(self.db + ".corrupt")
        os.link(self.db + "-wal", os.path.join(self.dir, "kept-wal"))
        with self.assertRaises(DestroyRefused) as caught:
            self.destroy("tenant", tenant)
        self.assertEqual(caught.exception.reason, "destroy_file_not_ours")
        os.unlink(os.path.join(self.dir, "kept-wal"))

        def deaf(event, fields):
            raise ConnectionError("down")

        with self.assertRaises(DestroyRefused) as caught:
            destroy(self.dir, stream="tenant", instance_id=base.INSTANCE, drained=tenant, approval=self.approval(),
                    operator=ADMIN, platform_stream=deaf)
        self.assertEqual(caught.exception.reason, "destroy_unaudited")
        self.assertEqual(self.names(), before)

    def test_the_order_of_the_unlinks(self) -> None:
        """Each main file before its side files, the folder fsynced after each; the markers after the files;
        `.destroying` written first and removed last. Unknown names of the file are never deleted, and never "gone"."""
        self.failed_pair()
        Path(self.db + ".wt_stopped.store_mismatch").touch()
        report, seen = self.drained(), []
        unlink, sync, rename, fsync = os.unlink, destroy_mod._sync, os.rename, os.fsync

        def file_fsync(fd):  # the marker's own data, before its folder (break B04 of the read)
            if stat.S_ISREG(os.fstat(fd).st_mode):
                seen.append("fsync:" + os.path.basename(os.readlink(f"/proc/self/fd/{fd}")))
            fsync(fd)

        with mock.patch.object(destroy_mod.os, "unlink", lambda n: (seen.append(os.path.basename(n)), unlink(n))), \
                mock.patch.object(destroy_mod.os, "rename", lambda a, b: (
                    seen.append(f"{os.path.basename(a)}>{os.path.basename(b)}"), rename(a, b))), \
                mock.patch.object(destroy_mod.os, "fsync", file_fsync), \
                mock.patch.object(destroy_mod, "_sync", lambda f: (seen.append("fsync"), sync(f))):
            self.assertTrue(self.destroy("tenant", report).gone)
        self.assertEqual(seen, ["fsync:spool-tenant.db.destroying", "fsync", "spool-tenant.db", "fsync",
                                "spool-tenant.db-wal", "spool-tenant.db-shm",
                                "spool-tenant.db-journal", "fsync", "spool-late.db", "fsync", "spool-late.db-wal",
                                "spool-late.db-shm", "spool-late.db-journal", "fsync",
                                "spool-tenant.db.failed", "spool-tenant.db.wt_stopped.store_mismatch", "fsync",
                                "spool-tenant.db.destroying>spool-tenant.db" + GONE, "fsync"])
        folder = os.path.join(self.dir, "again")
        os.makedirs(folder)
        self.dir, self.db = folder, os.path.join(folder, "spool-tenant.db")
        self.failed_pair()
        Path(self.db + ".bak").touch()
        report = self.drained()
        first = self.destroy("tenant", report)
        self.assertEqual((first.gone, first.left), (False, ["spool-tenant.db.bak", "spool-tenant.db.destroying"]))
        self.assertTrue(os.path.exists(self.db + ".bak"))

    def test_gone_only_when_the_last_listing_finds_nothing(self) -> None:
        """A rename that says it took but leaves the name (a remote or faulty file system): never "gone"."""
        self.failed_pair()
        report = self.drained()

        def sticky(old, new):
            shutil.copyfile(old, new)

        with mock.patch.object(destroy_mod.os, "rename", sticky):
            first = self.destroy("tenant", report)
        self.assertEqual((first.gone, first.left), (False, ["spool-tenant.db.destroying"]))
        self.assertEqual(self.told[-1][1]["outcome"], "stopped")

    def test_a_marker_of_another_file_or_a_main_file_gone_by_hand_is_refused(self) -> None:
        self.failed_pair()
        report = self.drained()
        Path(self.db + ".destroying").write_text('{"instance_id": "gw-other", "stream": "tenant"}')
        with self.assertRaises(DestroyRefused) as caught:
            self.destroy("tenant", report)
        self.assertEqual(caught.exception.reason, "destroy_marker_of_another_file")
        Path(self.db + ".destroying").write_text("")  # cut short before anything was unlinked: the first checks run
        with self.assertRaises(DestroyRefused) as caught:
            self.destroy("tenant", None)
        self.assertEqual(caught.exception.reason, "destroy_no_drain_of_this_file")
        self.assertTrue(self.destroy("tenant", report).gone)
        p_report = self.drained("preauth")
        os.unlink(os.path.join(self.dir, "spool-preauth.db"))
        with self.assertRaises(DestroyRefused) as caught:
            self.destroy("preauth", p_report)
        self.assertEqual(caught.exception.reason, "destroy_main_file_missing")
        answer = retire_key([self.place(destroyed=BOTH)], "k1", keys=mock.Mock(current_key_id=mock.Mock(
            side_effect=TimeoutError)), retire=self.fail)
        self.assertIn(("", "current_key_unknown"), answer.refused)

    def test_a_file_that_grew_after_a_key_missing_drain_is_not_destroyed(self) -> None:
        """After a `key_missing` drain the instance may start again once the key loads, and append."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", OK)
        s.rotate_key("k2")
        s.close()
        s = self.start(base.FakeKeys(current="k2", unloadable=("k1",)))
        self.assertEqual(s.state, "key_missing")
        s.close()
        report = self.drained(cause="key_missing", keys=base.FakeKeys(current="k2", unloadable=("k1",)))
        s = self.start(base.FakeKeys(current="k2"))
        s.write_intent("w2", "t1", FIELDS)
        s.close()
        with self.assertRaises(DestroyRefused) as caught:
            self.destroy("tenant", report)
        self.assertEqual(caught.exception.reason, "destroy_files_changed_since_drain")

    def test_a_destroy_stopped_at_any_step_is_safe_and_ends_when_run_again(self) -> None:
        """Each unlink, each fsync of the folder and the last rename fail in turn: never "gone". While a name of the
        file is there the probe refuses the folder and a start refuses; so does a run under another approval, a run
        after a second name was made to any file still there (#1145 M1), and a run with no drain while the main file
        is there; the next run ends it, with no drain once the main file is gone. At the last fsync nothing is left but
        the `.destroyed` marker (the end was told): `stopped` says so, a run then is refused as nothing there, and a
        start of that instance id refuses."""
        step = 0
        while True:
            self.dir = os.path.join(tempfile.mkdtemp(dir=self.dir), "spool")
            os.makedirs(self.dir)
            self.db = os.path.join(self.dir, "spool-tenant.db")
            self.failed_pair()
            report, calls = self.drained(), [0]

            def failing(real):
                def call(*a, **kw):
                    calls[0] += 1
                    if calls[0] == step + 1:
                        raise OSError(5, "I/O error")
                    return real(*a, **kw)
                return call

            with mock.patch.object(destroy_mod.os, "unlink", failing(os.unlink)), \
                    mock.patch.object(destroy_mod.os, "rename", failing(os.rename)), \
                    mock.patch.object(destroy_mod, "_sync", failing(destroy_mod._sync)):
                try:
                    first = self.destroy("tenant", report)
                except DestroyRefused as exc:
                    self.assertEqual(exc.reason, "destroy_marker_unwritten")
                    first = None
            if first is not None and first.gone:
                break
            left = [n for n in os.listdir(self.dir) if n.startswith(("spool-tenant.db", "spool-late.db"))
                    and not n.endswith((".lock", GONE))]
            with self.subTest(step=step, left=left):
                self.assertTrue(first is None or first.stopped)
                if not left:  # the last fsync of the folder: every name is gone, but that it lasts is not known
                    self.assertEqual(first.stopped, "the last fsync of the folder: OSError")
                    with self.assertRaises(DestroyRefused) as caught:
                        self.destroy("tenant", report)
                    self.assertEqual(caught.exception.reason, "destroy_nothing_there")
                    self.start_refused("instance_destroyed")
                    step += 1
                    continue
                self.assertFalse(probe([self.place(destroyed=BOTH)], key_id="k1").clear)
                self.start_refused()
                before, main_there = self.names(), os.path.exists(self.db)
                refusals = [("destroy_approval_differs", dict(drained=report, approval=self.approval(reference="d-9")))]
                if main_there:
                    refusals.append(("destroy_no_drain_of_this_file", dict(drained=None)))
                refusals += [("destroy_file_not_ours", dict(drained=report, link=n)) for n in DATA if n in left]
                for why, kw in refusals:
                    if "link" in kw:
                        os.link(os.path.join(self.dir, kw["link"]), os.path.join(self.dir, "kept"))
                    with self.assertRaises(DestroyRefused) as caught:
                        self.destroy("tenant", **{k: v for k, v in kw.items() if k != "link"})
                    self.assertEqual(caught.exception.reason, why)
                    if "link" in kw:
                        os.unlink(os.path.join(self.dir, "kept"))
                    self.assertEqual(self.names(), before)
                again = self.destroy("tenant", report if main_there else None)
                self.assertEqual((again.gone, again.left, again.resumed), (True, [], True))
                self.assertTrue(probe([self.place(destroyed=frozenset({"tenant"}))], key_id="k9").clear)
            step += 1
            self.assertLess(step, 40)
        self.assertGreaterEqual(step, 9)  # the marker's fsync, 7 unlinks, an fsync after each group, the rename

    def start_refused(self, reason: str | None = None) -> None:
        before = self.names()
        s = SpoolFile.start(self.dir, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            clock=lambda: base.TS)
        try:
            self.assertNotEqual(s.state, "serving")
            if reason is not None:
                self.assertEqual((s.state, s.reason), ("failed_closed", reason))
        finally:
            s.close()
        self.assertEqual(self.names(), before)

    def test_an_end_that_cannot_be_told_keeps_the_marker(self) -> None:
        self.failed_pair()
        report = self.drained()

        def stream(event, fields):
            if fields["outcome"] == "files_gone":
                raise ConnectionError("down")

        first = destroy(self.dir, stream="tenant", instance_id=base.INSTANCE, drained=report, approval=self.approval(),
                        operator=ADMIN, platform_stream=stream)
        self.assertEqual((first.gone, first.left), (False, ["spool-tenant.db.destroying"]))
        self.assertEqual(first.stopped, "the end could not be told to the platform stream")
        again = self.destroy("tenant", None)  # no new drain: the files are gone
        self.assertEqual((again.gone, again.resumed), (True, True))
        self.assertEqual([f["outcome"] for _, f in self.told], ["started", "files_gone"])


class FixRoundTests(Case):
    """#1145, fix round 1: the Medium, the Lows and the breaks the read found green."""

    def refused(self, why: str, stream: str = "tenant", drained=None, **kw) -> None:
        before = self.names()
        with self.assertRaises(DestroyRefused) as caught:
            self.destroy(stream, drained, **kw)
        self.assertEqual(caught.exception.reason, why)
        self.assertEqual(self.told[-1][1]["outcome"], "refused")
        self.assertEqual(self.names(), before)

    def stop_at(self, report, name: str) -> None:
        """A first run whose unlink of `name` fails: `.destroying` stays."""
        unlink = os.unlink

        def failing(n):
            if os.path.basename(n) == name:
                raise OSError(5, "I/O error")
            unlink(n)

        with mock.patch.object(destroy_mod.os, "unlink", failing):
            self.assertFalse(self.destroy("tenant", report).gone)
        self.assertTrue(os.path.exists(self.db + ".destroying"))

    def test_a_run_after_a_stop_checks_every_name_still_there(self) -> None:
        """M1 (runs R2, R14 of the read): a second name made after a stop keeps the data; the run after it refuses,
        with the drain or without it, before and after the main file is gone."""
        self.failed_pair()
        report = self.drained()
        self.stop_at(report, "spool-tenant.db")  # nothing unlinked
        os.link(self.db, os.path.join(self.dir, "kept"))
        self.refused("destroy_no_drain_of_this_file")
        self.refused("destroy_file_not_ours", drained=report)
        os.unlink(os.path.join(self.dir, "kept"))
        self.stop_at(report, "spool-tenant.db-wal")  # the main file is gone
        self.assertFalse(os.path.exists(self.db))
        for name in ("spool-tenant.db-wal", "spool-late.db", "spool-late.db-wal"):
            with self.subTest(name=name):
                os.link(os.path.join(self.dir, name), os.path.join(self.dir, "kept"))
                self.refused("destroy_file_not_ours")
                self.refused("destroy_file_not_ours", drained=report)
                os.unlink(os.path.join(self.dir, "kept"))
        wal = os.path.join(self.dir, "spool-late.db-wal")
        size = os.path.getsize(wal)
        with open(wal, "ab") as f:
            f.write(b"\x00")
        self.refused("destroy_files_changed_since_drain")  # a file still there that is not what the drain read
        os.truncate(wal, size)
        Path(self.db + ".corrupt").touch()
        self.refused("destroy_file_corrupt")
        os.unlink(self.db + ".corrupt")
        self.refused("destroy_approval_differs", approval=self.approval(kind="forensic"))  # L3 (run R4)
        self.refused("destroy_approval_differs", approval=self.approval(reference="dep-42"))
        done = self.destroy("tenant", None)
        self.assertEqual((done.gone, done.resumed), (True, True))

    def test_a_marker_written_by_hand_never_starts_a_destroy_without_a_drain(self) -> None:
        """M1 (run R3): a `.destroying` with the two ids, or a whole one with the right digests, and no drain."""
        self.failed_pair()
        report = self.drained()
        parts = file_digests(self.db, os.path.join(self.dir, "spool-late.db"))
        whole = {"instance_id": base.INSTANCE, "stream": "tenant", "approval": "deprovisioning:dep-41", "parts": parts}
        for content in ({"instance_id": base.INSTANCE, "stream": "tenant"}, whole):
            with self.subTest(content=sorted(content)):
                Path(self.db + ".destroying").write_text(destroy_mod.json.dumps(content))
                self.refused("destroy_no_drain_of_this_file")
        Path(self.db + ".destroying").write_text(destroy_mod.json.dumps({**whole, "parts": {**parts, "spool-late.db":
                                                                                            "0" * 64}}))
        self.refused("destroy_files_changed_since_drain", drained=report)  # a marker of other files: never mixed
        os.rename(self.db, os.path.join(self.dir, "moved"))  # the main file gone by hand: never guessed
        for content in ({"instance_id": base.INSTANCE, "stream": "tenant"},  # not whole: no digests, or not all
                        {**whole, "parts": dict(list(parts.items())[:2])}):
            with self.subTest(gone=sorted(content["parts"]) if "parts" in content else None):
                Path(self.db + ".destroying").write_text(destroy_mod.json.dumps(content))
                self.refused("destroy_main_file_missing", drained=report)
        os.rename(os.path.join(self.dir, "moved"), self.db)
        self.assertTrue(self.destroy("tenant", report).gone)

    def test_a_new_drain_beside_the_marker_matches_and_ends_it(self) -> None:
        """The drain's report lost after a stop with the main file there: a new drain reads the same files."""
        self.failed_pair()
        report = self.drained()
        self.stop_at(report, "spool-tenant.db")
        again = self.drained()
        self.assertEqual(again.files, report.files)
        write, written = destroy_mod._write_marker, []
        with mock.patch.object(destroy_mod, "_write_marker", lambda *a: (written.append(True), write(*a))):
            self.assertTrue(self.destroy("tenant", again).gone)
        self.assertEqual(written, [True])  # written and fsynced again: the first run's fsync may have failed

    def test_the_longest_marker_fits_and_a_short_write_is_refused(self) -> None:
        """A marker of the longest ids (64 bytes of the id, each a two-byte letter; a 128-character reference) and
        four digests is read back whole; one too long or written short is never left as if whole."""
        path = os.path.join(self.dir, "x.db")
        late = os.path.join(self.dir, "x-late.db")
        parts = {name: "f" * 64 for name in ("x.db", "x.db-wal", "x-late.db", "x-late.db-wal")}
        longest = {"instance_id": "\u00e9" * 32, "stream": "preauth", "approval": "deprovisioning:" + "a" * 128,
                   "parts": parts, "time": base.TS}
        destroy_mod._write_marker(path, longest)
        self.assertEqual(destroy_mod._read_marker(path, "\u00e9" * 32, "preauth", late), longest)
        for content, patch in (({**longest, "pad": "x" * 4096}, None), (longest, lambda fd, data: len(data) - 1)):
            with self.subTest(short=patch is not None), self.assertRaises(DestroyRefused) as caught, \
                    mock.patch.object(destroy_mod.os, "write", patch or os.write):
                destroy_mod._write_marker(path, content)
            self.assertEqual(caught.exception.reason, "destroy_marker_unwritten")

    def test_an_empty_or_missing_folder_gets_no_lock_file(self) -> None:
        """L5 (run R8): refused before any lock is taken."""
        empty = tempfile.mkdtemp(dir=self.dir)
        for folder, why in ((empty, "destroy_nothing_there"), (os.path.join(self.dir, "gone"), "destroy_file_unseen")):
            with self.subTest(why=why):
                with self.assertRaises(DestroyRefused) as caught:
                    destroy(folder, stream="tenant", instance_id=base.INSTANCE, drained=None,
                            approval=self.approval(), operator=ADMIN, platform_stream=lambda e, f: None)
                self.assertEqual(caught.exception.reason, why)
        self.assertEqual(os.listdir(empty), [])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "gone")))

    def test_after_gone_the_instance_id_cannot_start_again_unseen(self) -> None:
        """L7: `.destroying` becomes `.destroyed.<id>`. A start of that id refuses and writes nothing; another id
        starts; a name that only looks like the marker is never taken for one."""
        self.failed_pair()
        self.assertTrue(self.destroy("tenant", self.drained()).gone)
        self.assertTrue(os.path.exists(self.db + GONE))
        self.start_refused_as("instance_destroyed")
        other = SpoolFile.start(self.dir, stream="tenant", instance_id="gw-new", keys=base.FakeKeys(),
                                clock=lambda: base.TS)
        self.assertEqual(other.state, "serving")
        other.close()
        self.assertTrue(os.path.exists(self.db + GONE))
        folder = tempfile.mkdtemp(dir=self.dir)
        Path(folder, "spool-tenant.db.lock").touch()
        shutil.copyfile(self.db + GONE, os.path.join(folder, "spool-tenant.db" + GONE))  # #1145 N2: its content too
        self.assertTrue(probe([self.place(folder, destroyed=BOTH)], key_id="k1").clear)  # the marker alone
        for fake in (GONE + "x", GONE[:-1] + "X", ".destroyed.copy"):
            with self.subTest(name=fake):
                Path(folder, "spool-tenant.db" + fake).touch()
                self.assertEqual(destroy_mod._left(os.path.join(folder, "spool-tenant.db"), None, marker_too=True),
                                 ["spool-tenant.db" + fake])
                self.assertEqual(probe([self.place(folder, destroyed=BOTH)], key_id="k1").refused,
                                 [(folder, "unknown_spool_name")])
                os.unlink(os.path.join(folder, "spool-tenant.db" + fake))

    def start_refused_as(self, reason: str) -> None:
        before = self.names()
        s = SpoolFile.start(self.dir, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                            clock=lambda: base.TS)
        self.assertEqual((s.state, s.reason), ("failed_closed", reason))
        s.close()
        self.assertEqual(self.names(), before)

    def test_destroy_takes_both_locks_and_checks_the_late_file_too(self) -> None:
        """Breaks B03, B10, B11, B12 of the read: a second name of the late file; no platform stream; the late lock
        or the file's lock held by another process."""
        self.failed_pair()
        report = self.drained()
        os.link(os.path.join(self.dir, "spool-late.db"), os.path.join(self.dir, "kept"))
        self.refused("destroy_file_not_ours", drained=report)
        os.unlink(os.path.join(self.dir, "kept"))
        for lock, why in (("spool-late.db.lock", "destroy_late_locked"),
                          ("spool-tenant.db.lock", "destroy_file_locked")):
            with self.subTest(lock=lock):
                held = os.open(os.path.join(self.dir, lock), os.O_RDWR)
                try:
                    fcntl.flock(held, fcntl.LOCK_EX)
                    self.refused(why, drained=report)
                finally:
                    os.close(held)
        before = self.names()
        for stream_ in (None, "not callable"):
            with self.assertRaises(DestroyRefused) as caught:
                destroy(self.dir, stream="tenant", instance_id=base.INSTANCE, drained=report,
                        approval=self.approval(), operator=ADMIN, platform_stream=stream_)
            self.assertEqual(caught.exception.reason, "destroy_unaudited")
        self.assertEqual(self.names(), before)

    def test_a_link_at_the_marker_is_never_written_through(self) -> None:
        """Break B05 of the read: `.destroying` is a symbolic link to a whole marker elsewhere: refused, target kept;
        once the main file is gone too, where no marker is written again."""
        self.failed_pair()
        report = self.drained()
        target = os.path.join(tempfile.mkdtemp(dir=self.dir), "elsewhere")
        content = destroy_mod.json.dumps({"instance_id": base.INSTANCE, "stream": "tenant",
                                          "approval": "deprovisioning:dep-41",
                                          "parts": file_digests(self.db, os.path.join(self.dir, "spool-late.db"))})
        Path(target).write_text(content)
        os.symlink(target, self.db + ".destroying")
        self.refused("destroy_marker_unwritten", drained=report)
        self.assertEqual(Path(target).read_text(), content)
        os.unlink(self.db + ".destroying")
        self.stop_at(report, "spool-tenant.db-wal")  # the main file gone: only the read of the marker stands now
        os.rename(self.db + ".destroying", target)
        os.symlink(target, self.db + ".destroying")
        self.refused("destroy_main_file_missing")  # a link is never taken for a whole marker
        os.unlink(self.db + ".destroying")
        os.rename(target, self.db + ".destroying")
        self.assertTrue(self.destroy("tenant", None).gone)


class ProbeFixTests(Case):
    def test_a_late_file_that_comes_before_the_lock_is_seen(self) -> None:
        """L1 (run R15): the late file appears between the listing and the tenant lock: refused, never clear."""
        self.failed_pair()
        folder = self.copy()
        kept = tempfile.mkdtemp(dir=self.dir)
        for name in ("spool-late.db", "spool-late.db-wal", "spool-late.db-shm"):
            if os.path.exists(os.path.join(folder, name)):
                os.rename(os.path.join(folder, name), os.path.join(kept, name))
        lock = retire_mod._lock

        def back_first(path):
            if path.endswith("spool-tenant.db.lock"):
                for name in os.listdir(kept):
                    os.rename(os.path.join(kept, name), os.path.join(folder, name))
            return lock(path)

        with mock.patch.object(retire_mod, "_lock", back_first):
            answer = probe([self.place(folder)], tenant_id="t1")
        self.assertEqual((answer.refused, answer.clear), ([(folder, "folder_changed")], False))

    def test_the_late_file_is_read_under_the_tenant_lock(self) -> None:
        """Break B08 of the read: while the late file is counted, the tenant lock is still held."""
        self.failed_pair()
        count, held = retire_mod._count, []

        def checking(path, stream, *a):
            if stream is None:
                fd = os.open(self.db + ".lock", os.O_RDONLY)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    held.append(True)
                finally:
                    os.close(fd)
            return count(path, stream, *a)

        with mock.patch.object(retire_mod, "_count", checking):
            self.assertTrue(probe([self.place()], key_id="k1").found)
        self.assertEqual(held, [True])

    def test_a_live_place_checks_each_file_and_its_answer(self) -> None:
        """L2 (run R5) and breaks B06, B07, B09 of the read."""
        t, p = self.start(), self.start(stream="preauth")
        t.write_intent("w1", "t1", FIELDS)
        for live, why in (({"tenant": p, "preauth": p}, "instance_file_mismatch:tenant"),
                          ({"tenant": t, "preauth": t}, "instance_file_mismatch:preauth")):
            with self.subTest(why=why):
                self.assertEqual(probe([self.place(live=live)], tenant_id="t1").refused, [(self.dir, why)])
        self.assertEqual(probe([SpoolPlace(self.dir, "gw-other", live={"tenant": t, "preauth": p})],
                               key_id="k1").refused, [(self.dir, "instance_file_mismatch:tenant")])
        for bad in ("0", True, -1, None, 0.0):
            with self.subTest(answer=bad), mock.patch.object(t, "key_dependents", return_value=bad):
                self.assertEqual(probe([self.place(live={"tenant": t, "preauth": p})], key_id="k1").refused,
                                 [(self.dir, "instance_not_answering:tenant")])
        Path(self.dir, "spool-late.db").touch()  # its rows count too, and a live file cannot count them
        self.assertEqual(probe([self.place(live={"tenant": t, "preauth": p})], tenant_id="t1").refused,
                         [(self.dir, "instance_not_answering:tenant")])


if __name__ == "__main__":
    unittest.main()
