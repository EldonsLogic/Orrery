"""PLT-028 slice 2b-6e: the file at the path during the start, and the points of Eldon's two line-by-line reviews of
#934 that are for this slice: item 14 (the file is pinned before SQLite opens it), item 16 (a look that fails at start
leaves no marker), item 20 (no "the -wal is left" page after the checkpoint emptied it), the other three tests of item
40 (TX9, TX5, TX7: neither review names them, so these are the three writes next to TX2), D19 (a lock file that is only
missing holds no marker back; N1, the two doors), D14 (`main_file_unseen` at most once a minute, `ready` says no) and
the lock check for `wal_gone` and `wal_replaced`.

Real files on disk; threads are ordered with hooks, never with sleeps.
"""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_slice2b6d as d  # noqa: E402
import test_plt_028_audit_spool_slice2b6d_fix1 as fix1  # noqa: E402

from gateway.spool import MainFileUnseen, SpoolCorrupt, SpoolFile  # noqa: E402

FIELDS, TS, OK = d.FIELDS, d.TS, d.OK


class Case(fix1.Case):
    def no_marker(self) -> None:
        self.assertEqual([p.name for p in Path(self.dir).iterdir()
                          if p.name.endswith((".failed", ".corrupt")) or ".wt_stopped." in p.name], [])

    def replaced_marker(self) -> None:
        """Card 2 (the last slice of PLT-028): a running writer whose main file was replaced leaves `.corrupt` with
        `main_file_replaced`, and nothing else."""
        self.assertEqual([p.name for p in Path(self.dir).iterdir()
                          if p.name.endswith((".failed", ".corrupt")) or ".wt_stopped." in p.name],
                         [os.path.basename(self.db) + ".corrupt"])
        self.assertEqual(json.loads(Path(self.db + ".corrupt").read_text(encoding="utf-8"))["reason"],
                         "main_file_replaced")

    def other_lock(self) -> None:
        """Another writer's lock file at the path: the file there may be that writer's."""
        os.rename(self.db + ".lock", self.db + ".lock.away")
        Path(self.db + ".lock").touch()

    @contextlib.contextmanager
    def stat_fails(self, *, at: str | None = None, after_commit_of: str | None = None):
        """`stat` of the main file fails from the look named `at` on, or from the hook before COMMIT of a write."""
        real_stat, real_check, failing = os.stat, SpoolFile._check_main_file, [False]

        def stat(path, *a, **kw):
            if failing[0] and str(path) == self.db:
                raise PermissionError(path)
            return real_stat(path, *a, **kw)

        def check(s, name):
            failing[0] = failing[0] or name == at
            return real_check(s, name)

        with mock.patch.object(os, "stat", stat), mock.patch.object(SpoolFile, "_check_main_file", check):
            yield lambda: failing.__setitem__(0, True)


class PinnedAtStartTests(Case):
    """Item 14: the file is pinned before SQLite opens it, and the path is compared with the pin after the open."""

    def swapped_start(self, point: str, change) -> tuple[SpoolFile, bytes]:
        seen = {}

        def hook(at: str) -> None:
            if at == point:
                change(self.db)
                seen["bytes"] = Path(self.db).read_bytes() if os.path.exists(self.db) else b""

        return self.start(test_hook=hook, environment="test"), seen

    def test_a_copy_renamed_over_during_the_open_is_never_served(self) -> None:
        for point in ("open.before_connect", "open.after_connect"):
            with self.subTest(point=point):
                self.clear()
                self.start().close()
                s, seen = self.swapped_start(point, d._renamed_over)
                self.assertEqual((s.state, s.reason, s.epoch), ("fenced", "main_file_replaced", 0))
                self.assertEqual(Path(self.db).read_bytes(), seen["bytes"])  # not one byte of the copy changed
                self.no_marker()  # the next start looks again (a replaced file's marker is item 54)
                s.close()

    def test_a_file_gone_during_the_open(self) -> None:
        self.start().close()
        s, _ = self.swapped_start("open.after_connect", d._moved)
        self.assertEqual((s.state, s.reason), ("corrupt", "main_file_gone"))
        self.no_marker()
        s.close()
        os.rename(self.db + ".away", self.db)
        self.assertEqual(self.start().state, "serving")

    def test_a_fresh_file_is_pinned_by_its_exclusive_create(self) -> None:
        def planted(db: str) -> None:
            Path(db + ".other").write_bytes(b"x" * 4096)
            os.replace(db + ".other", db)

        s, seen = self.swapped_start("open.before_connect", planted)
        self.assertEqual((s.state, s.reason, seen["bytes"]), ("fenced", "main_file_replaced", b"x" * 4096))
        self.assertEqual(Path(self.db).read_bytes(), b"x" * 4096)
        self.no_marker()

    def test_an_empty_file_swapped_in_before_the_open_never_reaches_sqlite(self) -> None:
        """Only the compare after the open finds this one before SQLite runs a statement on the empty file, which
        would reset the `-wal` that still holds the records."""
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        s._conn.close()  # leaves the -wal as it is (no checkpoint on close)
        s._conn = None
        s.close()
        wal = Path(self.db + "-wal").read_bytes()
        self.assertGreater(len(wal), 0)

        def empty(db: str) -> None:
            Path(db + ".empty").touch()
            os.replace(db + ".empty", db)

        s, _ = self.swapped_start("open.before_connect", empty)
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        self.assertEqual(Path(self.db + "-wal").read_bytes(), wal)
        self.no_marker()

    def test_a_wal_swapped_during_the_open(self) -> None:
        self.start().close()
        s, _ = self.swapped_start("open.after_connect", d._wal_renamed_over)
        self.assertEqual((s.state, s.reason), ("corrupt", "wal_replaced"))
        self.no_marker()
        s.close()
        self.assertEqual(self.start().state, "serving")


class LookFailsAtStartTests(Case):
    """Item 16: a look that fails once at start (the usage rewrite, TX6, step 5) ends the start with a page and without
    a marker, so the next start tries again. A real failure of the same steps keeps its marker: test_plt_028_audit_spool
    `test_tx6_failure_fails_closed` and slice2a's usage rewrite test, unchanged."""

    def assert_ended_and_next_serves(self, look: str, **kw) -> SpoolFile:
        pages = []
        with self.stat_fails(at=look), self.assertRaises(MainFileUnseen):
            self.start(pager=lambda event, detail: pages.append(event), **kw)
        self.assertEqual(pages.count("main_file_unseen"), 1)
        self.assertNotIn("failed_closed", pages)
        self.no_marker()
        s = self.start(**kw)
        self.assertEqual(s.state, "serving")
        return s

    def test_a_file_that_cannot_be_opened_to_be_pinned(self) -> None:
        self.start().close()
        real = os.open

        def refused(path, *a, **kw):
            if str(path) == self.db:
                raise PermissionError(path)
            return real(path, *a, **kw)

        pages = []
        with mock.patch.object(os, "open", refused), self.assertRaises(MainFileUnseen):
            self.start(pager=lambda event, detail: pages.append(event))
        self.assertEqual(pages.count("main_file_unseen"), 1)
        self.no_marker()
        self.assertEqual(self.start().state, "serving")

    def test_the_usage_rewrite(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        s.write_outcome("a1", OK)
        s.close()
        self.raw().execute("UPDATE usage SET units = 99")
        s = self.assert_ended_and_next_serves("usage_rewrite")
        self.assertIn("usage_mismatch_rewritten", [e for e, _ in s.pages])

    def test_tx6(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        s.close()
        self.assert_ended_and_next_serves("tx6")
        self.assertEqual(self.rows("SELECT count(*) AS n FROM open_intents"), [{"n": 0}])

    def test_step5(self) -> None:
        self.start().close()
        s = self.assert_ended_and_next_serves("step5", store=d.slice2b6c.FakeAuditStore())
        self.assertTrue(s.store_compared)


class AfterCommitStatFailsTests(Case):
    """Item 40, the other three: only the `stat` after COMMIT fails. The call returns, the steps after COMMIT ran, one
    page, and the file serves; `ready` says no until a look passes again (D14)."""

    def assert_stood(self, s: SpoolFile) -> None:
        self.assertEqual((s.state, [e for e, _ in s.pages].count("main_file_unseen"), s.ready), ("serving", 1, False))
        s.write_aggregate("", TS, TS, {})
        self.assertTrue(s.ready)

    def test_tx9(self) -> None:
        s, hook = self.hooked()
        self.assertIs(s.buffer_record("b1", "t1", FIELDS, OK), True)
        with self.stat_fails() as fail:
            hook["tx9.before_commit"] = fail
            self.assertEqual(s.flush_batch(), 1)
        self.assertEqual((len(s._ledger.buffer), self.rows("SELECT audit_id FROM records WHERE seq = 1")),
                         (0, [{"audit_id": "b1"}]))
        self.assert_stood(s)

    def test_tx5(self) -> None:
        hook: dict = {}
        s = self.forwarding(test_hook=lambda point: hook.pop(point, lambda: None)(), environment="test")
        self.grown(s)
        with self.stat_fails() as fail:
            hook["tx5.before_commit"] = fail
            s.apply_ack("tenant", 3, 3, 1, [])
        self.assertEqual(self.rows("SELECT pruned_through FROM checkpoint"), [{"pruned_through": 3}])
        self.assert_stood(s)

    def test_tx7(self) -> None:
        s, hook = self.hooked()
        before = s._source_key
        with self.stat_fails() as fail:
            hook["tx7.before_commit"] = fail
            s.rotate_key("k2")
        self.assertEqual(self.rows("SELECT active_key_id FROM checkpoint"), [{"active_key_id": "k2"}])
        self.assertNotEqual(s._source_key, before)  # its step after COMMIT ran
        self.assert_stood(s)


class UnseenPageTests(Case):
    def test_d14_at_most_one_page_a_minute_and_ready_says_no(self) -> None:
        s = self.start()
        for _ in range(5):  # every second look fails
            with self.stat_fails(at="tx4"):
                self.assertRaises(MainFileUnseen, s.write_aggregate, "", TS, TS, {})
            self.assertEqual((s.state, s.ready, s.writes_ready), ("serving", False, False))
            s.write_aggregate("", TS, TS, {})
            self.assertTrue(s.ready)
        self.assertEqual([e for e, _ in s.pages].count("main_file_unseen"), 1)
        with self.stat_fails(at="tx4"):
            self.assertRaises(MainFileUnseen, s.write_aggregate, "", TS, TS, {})
        self.assertFalse(s.ready)
        self.assertEqual(s.flush_batch(), 0)  # the flusher's tick with nothing to flush looks again
        self.assertTrue(s.ready)
        s._unseen_paged_at -= 60 * 10**9  # a minute later
        with self.stat_fails(at="tx4"):
            self.assertRaises(MainFileUnseen, s.write_aggregate, "", TS, TS, {})
        self.assertEqual([e for e, _ in s.pages].count("main_file_unseen"), 2)


class CloseTests(Case):
    def test_item_20_no_wal_left_page_after_the_checkpoint_emptied_it(self) -> None:
        s = self.start()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        self.assertGreater(os.path.getsize(self.db + "-wal"), 0)
        real, calls = SpoolFile._main_file_now, []

        def look(self_):
            calls.append(1)
            if len(calls) == 2:  # the look after the checkpoint
                raise MainFileUnseen("the database file: PermissionError")
            return real(self_)

        with mock.patch.object(SpoolFile, "_main_file_now", look):
            s.close()
        self.assertEqual(s.pages[-1], ("main_file_lost", "tenant: the database file: PermissionError"))
        self.assertEqual(os.path.getsize(self.db + "-wal"), 0)

    def test_item_20_no_wal_left_page_after_the_truncation_emptied_it(self) -> None:
        s = self.forwarding()
        s.write_aggregate("", TS, TS, {"R": {"over_share": 1}})
        s.truncate_wal()
        d._moved(self.db)
        s.close()
        self.assertEqual(s.pages[-1], ("main_file_lost", "tenant: gone"))
        self.assertEqual(os.path.getsize(self.db + "-wal"), 0)

    def test_a_look_that_fails_before_the_checkpoint_still_says_the_wal_is_left(self) -> None:
        s = self.start()
        with mock.patch.object(SpoolFile, "_main_file_now", side_effect=MainFileUnseen("the database file: EIO")):
            s.close()
        self.assertEqual(s.pages[-1], ("main_file_lost", "tenant: the database file: EIO; the -wal is left as it is"))


class LockCheckTests(Case):
    """D19 and N1: the lock check before a marker of a file stopped for what was found at the path."""

    def test_the_lock_check_for_wal_gone_and_wal_replaced(self) -> None:
        for change, reason in ((d._wal_moved, "wal_gone"), (d._wal_renamed_over, "wal_replaced")):
            with self.subTest(reason=reason):
                self.clear()
                s = self.start()
                self.other_lock()
                change(self.db)
                self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
                self.assertEqual((s.state, s.reason, self.marker()), ("corrupt", reason, None))
                self.assertEqual([e for e, _ in s.pages].count("marker_withheld"), 1)
                s.close()

    def test_d19_a_symbolic_link_at_the_lock_path_holds_the_marker_back(self) -> None:
        s = self.start()
        os.rename(self.db + ".lock", self.db + ".lock.away")
        os.symlink(self.db + ".lock.away", self.db + ".lock")  # `os.open` would follow it, `lstat` does not
        d._moved(self.db)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        self.assertIsNone(self.marker())
        self.assertIn("marker_withheld", [e for e, _ in s.pages])

    def test_n1_fail_closed_on_a_gone_file_with_another_lock_file(self) -> None:
        s = self.start()
        self.other_lock()
        d._moved(self.db)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        s.fail_closed("plt032_code")
        self.assertIsNone(self.marker())
        self.assertEqual([e for e, _ in s.pages].count("marker_withheld"), 2)
        s.close()
        self.assertIsNone(self.marker())  # nor at `close()`

    def test_n1_stop_write_through_on_a_cut_file_with_another_lock_file(self) -> None:
        s = self.start()
        self.grown(s)
        self.other_lock()
        os.truncate(self.db, 4096)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        s.stop_write_through("store_mismatch")
        self.assertFalse(os.path.exists(self.db + ".wt_stopped.store_mismatch"))
        self.assertEqual([e for e, _ in s.pages].count("marker_withheld"), 2)

    def test_n1_with_its_own_lock_file_the_door_writes_its_marker(self) -> None:
        s = self.start()
        d._wal_moved(self.db)
        self.assertRaises(SpoolCorrupt, s.write_aggregate, "", TS, TS, {})
        s.stop_write_through("store_mismatch")
        self.assertTrue(os.path.exists(self.db + ".wt_stopped.store_mismatch"))
        self.assertEqual(self.marker()["reason"], "wal_gone")
        self.assertNotIn("marker_withheld", [e for e, _ in s.pages])


if __name__ == "__main__":
    unittest.main()
