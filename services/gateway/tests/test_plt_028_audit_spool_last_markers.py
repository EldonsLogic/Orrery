"""PLT-028, the last slice, part B: the stop markers the partner said yes to on 2026-12-30 (gateway-audit-spool.md 3).

Card 2 (Q-927 (5), Eldon's item 54): a main file replaced under a running writer stays `fenced` and leaves `.corrupt`
(`main_file_replaced`), only while the lock file at the path is this writer's. Card 6 (Q-926 (6)): a running file that
SQLite finds damaged stops as `corrupt` and leaves `.corrupt`, behind the same check.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool_checks as checks  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b6b2 as slice2b6b2  # noqa: E402
import test_plt_028_audit_spool_slice2b6e as slice2b6e  # noqa: E402

from gateway.spool import EpochFenced, SpoolCorrupt, SpoolFile, SpoolNotServing, stops  # noqa: E402
from gateway.spool.reads import ReadCalls, _Corrupt  # noqa: E402

FIELDS, OK = slice2b6b2.FIELDS, slice2b6b2.OK


class Case(slice2b6b2.Case):
    no_marker = slice2b6e.Case.no_marker
    replaced_marker = slice2b6e.Case.replaced_marker
    other_lock = slice2b6e.Case.other_lock

    def marker(self) -> dict | None:
        path = Path(self.db + ".corrupt")
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def restarted_state(self) -> tuple[str, str]:
        s = self.start()
        try:
            return s.state, s.reason
        finally:
            s.close()


class ReplacedFileTests(Case):
    def test_a_replaced_file_leaves_the_marker_and_the_next_start_refuses_it(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        self.put_copy_in_place()
        with self.assertRaises(EpochFenced):
            s.write_intent("a2", "t1", FIELDS)
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        s.close()
        self.replaced_marker()
        for _ in range(2):  # every start refuses, the marker stays; never `.failed`, so 7.4 does not apply
            self.assertEqual(self.restarted_state(), ("corrupt", "corrupt_marker_present"))
        self.replaced_marker()

    def test_no_marker_when_the_lock_file_at_the_path_is_another_writers(self) -> None:
        """Trap (i) of #934: the file and its lock moved away together, so the file at the path may be another
        writer's; the marker is withheld and that writer is never stopped by it."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        self.put_copy_in_place()
        self.other_lock()
        with self.assertRaises(EpochFenced):
            s.write_intent("a2", "t1", FIELDS)
        self.assertIn("marker_withheld", [event for event, _ in s.pages])
        s.close()
        self.no_marker()

    def test_a_replaced_file_found_by_a_read_of_a_key_missing_file_is_marked(self) -> None:
        """Low 5 of the first read: `key_missing` is a running state too, so a read there (one that answers under
        `key_missing`) stops as `fenced` with the marker, as in a serving file."""
        self.start().close()
        s = self.start(slice2b6b2.FakeKeys(unloadable=("k1",)))
        self.assertEqual(s.state, "key_missing")
        self.put_copy_in_place()
        with self.assertRaises(EpochFenced):
            s.key_dependents("k1")
        self.assertEqual((s.state, s.reason), ("fenced", "main_file_replaced"))
        s.close()
        self.replaced_marker()
        self.assertEqual(self.restarted_state(), ("corrupt", "corrupt_marker_present"))

    def test_an_older_copy_found_by_a_read_is_marked_as_a_write_finds_it(self) -> None:
        """Low 1 of the first read: an older copy written over the file in place (same inode, a lower epoch) found by a
        read stops as the check of every write stops it: `corrupt`, `main_file_rewritten`, with the marker. A higher
        epoch found by a read stays `fenced` without one (a take over, `test_the_file_of_another_writer_is_not_read`)."""
        self.start().close()
        s = self.start()  # epoch 2
        s.write_intent("a1", "t1", FIELDS)
        conn = self.raw()
        conn.execute("UPDATE owner SET epoch = epoch - 1")
        conn.close()
        with self.assertRaises(SpoolCorrupt):
            s.local_snapshot()
        self.assertEqual((s.state, s.reason), ("corrupt", "main_file_rewritten"))
        s.close()
        self.assertEqual(self.marker()["reason"], "main_file_rewritten")
        self.assertEqual(self.restarted_state(), ("corrupt", "corrupt_marker_present"))

    def test_a_lower_epoch_of_another_writer_or_during_the_start_keeps_no_marker(self) -> None:
        """Low 1's two guards: only this file's own owner row (same instance and stream) and only a running file."""
        self.start().close()
        s = self.start()
        conn = self.raw()
        conn.execute("UPDATE owner SET instance_id = 'gw-OTHER', epoch = epoch - 1")
        conn.close()
        with self.assertRaises(EpochFenced):
            s.local_snapshot()
        self.assertEqual((s.state, s.reason), ("fenced", "read_owner_differs"))
        s.close()
        self.assertFalse(os.path.exists(self.db + ".corrupt"))
        self.clear()
        self.start().close()

        def lower() -> None:  # step 7 of the start reads the file after the store's list
            conn = sqlite3.connect(self.db, isolation_level=None)
            conn.execute("UPDATE owner SET epoch = epoch - 1")
            conn.close()

        fake = slice2b6b2.FakeAuditStore()
        fake.on_list = lower
        s = self.start(store=fake)
        self.assertEqual((s.state, s.reason), ("fenced", "read_owner_differs"))
        s.close()
        self.assertFalse(os.path.exists(self.db + ".corrupt"))

    def test_a_take_over_keeps_no_marker(self) -> None:
        """A higher epoch is another writer's take over (GLB-T08): `fenced`, and no marker."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        conn = self.raw()
        conn.execute("UPDATE owner SET epoch = epoch + 1")
        conn.close()
        with self.assertRaises(EpochFenced):
            s.write_intent("a2", "t1", FIELDS)
        self.assertEqual(s.state, "fenced")
        self.assertNotEqual(s.reason, "main_file_replaced")
        s.close()
        self.no_marker()

    def test_a_marker_that_could_not_be_written_is_retried_in_the_fenced_file(self) -> None:
        """Card 2: in a `fenced` file only this marker is still the writer's; it is retried and written at close."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        self.put_copy_in_place()
        real_open = os.open

        def no_marker(path, *args, **kwargs):
            if str(path).endswith(".corrupt"):
                raise PermissionError("denied")
            return real_open(path, *args, **kwargs)

        with mock.patch.object(stops.os, "open", no_marker):
            with self.assertRaises(EpochFenced):
                s.write_intent("a2", "t1", FIELDS)
            self.assertIn("corrupt_marker_unwritten", [event for event, _ in s.pages])
            self.assertEqual(s._retriable_markers(), {".corrupt": "main_file_replaced"})
        self.assertIsNone(self.marker())
        with s._ledger.mutex:  # another marker left unwritten is abandoned in a fenced file
            s._ledger.unwritten_markers[".wt_stopped.store_mismatch"] = "store_mismatch"
        self.assertEqual(s._retriable_markers(), {".corrupt": "main_file_replaced"})
        pages = len(s.pages)
        s.close()
        self.assertEqual(self.marker()["reason"], "main_file_replaced")
        self.assertFalse(os.path.exists(self.db + ".wt_stopped.store_mismatch"))
        self.assertNotIn("marker_unwritten_at_close", [event for event, _ in s.pages[pages:]])

    def test_a_marker_still_unwritten_at_close_is_paged(self) -> None:
        """The one marker a fenced file may write is paged at close if it still cannot be written; the others are
        abandoned without a page."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        self.put_copy_in_place()
        real_open = os.open

        def no_marker(path, *args, **kwargs):
            if str(path).endswith(".corrupt"):
                raise PermissionError("denied")
            return real_open(path, *args, **kwargs)

        with mock.patch.object(stops.os, "open", no_marker):
            with self.assertRaises(EpochFenced):
                s.write_intent("a2", "t1", FIELDS)
            with s._ledger.mutex:
                s._ledger.unwritten_markers[".wt_stopped.store_mismatch"] = "store_mismatch"
            pages = len(s.pages)
            s.close()
        self.assertEqual([page for page in s.pages[pages:] if page[0] == "marker_unwritten_at_close"],
                         [("marker_unwritten_at_close", "tenant: corrupt: main_file_replaced")])
        self.assertIsNone(self.marker())


class DamagedFileTests(Case):
    def damaged(self, s, call, error) -> None:
        with self.assertRaises(error):
            call()
        self.assertEqual(s.state, "corrupt")
        reason = s.reason
        s.close()
        self.assertEqual(self.marker()["reason"], reason)
        self.assertEqual(self.restarted_state(), ("corrupt", "corrupt_marker_present"))

    def test_a_write_that_finds_damage(self) -> None:
        s = self.start()
        s._conn = checks._FailingConn(s._conn, "INSERT INTO records", slice2a.CORRUPT)
        self.damaged(s, lambda: s.write_intent("a1", "t1", FIELDS), SpoolCorrupt)

    def test_a_commit_that_finds_damage(self) -> None:
        s = self.start()
        s._conn = checks._FailingConn(s._conn, "COMMIT", slice2a.CORRUPT)
        self.damaged(s, lambda: s.write_intent("a1", "t1", FIELDS), SpoolCorrupt)

    def test_a_truncation_that_finds_damage(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        s._conn = checks._FailingConn(s._conn, "PRAGMA wal_checkpoint(TRUNCATE)", slice2a.CORRUPT)
        self.damaged(s, s.truncate_wal, SpoolCorrupt)

    def test_a_read_that_finds_damage(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        with mock.patch.object(ReadCalls, "_check_whole", side_effect=_Corrupt("quick_check")):
            self.damaged(s, lambda: s.key_dependents("k1"), SpoolNotServing)

    def test_a_read_that_sqlite_reports_damaged(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        with mock.patch.object(ReadCalls, "_check_whole", side_effect=slice2a.CORRUPT):
            self.damaged(s, lambda: s.key_dependents("k1"), SpoolNotServing)

    def test_a_read_of_a_file_whose_key_is_missing(self) -> None:
        self.start().close()
        s = self.start(slice2b6b2.FakeKeys(unloadable=("k1",)))
        self.assertEqual(s.state, "key_missing")
        with mock.patch.object(ReadCalls, "_check_whole", side_effect=_Corrupt("quick_check")):
            self.damaged(s, lambda: s.key_dependents("k1"), SpoolNotServing)

    def test_step_7_of_a_serving_file_that_finds_damage(self) -> None:
        s = self.start(store=slice2b6b2.FakeAuditStore())
        with mock.patch.object(SpoolFile, "_read_step7", side_effect=slice2a.CORRUPT):
            self.assertIs(s._step7("serving"), True)
        self.assertEqual((s.state, s.reason), ("corrupt", "step7:SQLITE_CORRUPT"))
        s.close()
        self.assertEqual(self.marker()["reason"], "step7:SQLITE_CORRUPT")
        self.assertEqual(self.restarted_state(), ("corrupt", "corrupt_marker_present"))

    def test_no_damage_marker_when_the_lock_file_at_the_path_is_another_writers(self) -> None:
        s = self.start()
        self.other_lock()
        s._conn = checks._FailingConn(s._conn, "INSERT INTO records", slice2a.CORRUPT)
        with self.assertRaises(SpoolCorrupt):
            s.write_intent("a1", "t1", FIELDS)
        self.assertIn("marker_withheld", [event for event, _ in s.pages])
        s.close()
        self.no_marker()


if __name__ == "__main__":
    unittest.main()
