"""PLT-028 slice 7, fix round 2 of #1145: the Lows N1 to N3 and the nits N4, N5 of the fix-check of round 1.

N2: a `<name>.destroyed.<64 hex>` name counts as the marker only when it is a small regular file with one name holding
the marker's own content; N4: the last rename never replaces anything else planted at that name; N5: the three guards
that had no test; N1 and N3: the limits README condition 21 now names, pinned so the words stay true.

Real files on disk; a fake sender and a fake store. Nothing sleeps.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice7 as s7  # noqa: E402

from gateway.spool import destroy as destroy_mod  # noqa: E402
from gateway.spool import file_guard  # noqa: E402
from gateway.spool.file_guard import joined_digest, tombstone_at  # noqa: E402
from gateway.spool.retire import probe  # noqa: E402

BOTH, GONE = s7.BOTH, s7.GONE
TENANT_PARTS = ("spool-tenant.db", "spool-tenant.db-wal", "spool-late.db", "spool-late.db-wal")
MARKER = {"instance_id": base.INSTANCE, "stream": "tenant", "approval": "deprovisioning:dep-41",
          "parts": {n: "a" * 64 for n in TENANT_PARTS}, "time": base.TS}


class Case(s7.Case):
    refused = s7.FixRoundTests.refused
    stop_at = s7.FixRoundTests.stop_at

    def folder(self) -> str:
        """A destroyed place: the tenant lock alone, and whatever the test puts at the tenant marker's name."""
        folder = tempfile.mkdtemp(dir=self.dir)
        Path(folder, "spool-tenant.db.lock").touch()
        return folder

    def taken(self, folder: str) -> bool:
        """Whether the destroy and the probe take the name for the marker; they must agree."""
        left = destroy_mod._left(os.path.join(folder, "spool-tenant.db"), None, marker_too=True)
        answer = probe([self.place(folder, destroyed=BOTH)], key_id="k1")
        if left:
            self.assertEqual(left, ["spool-tenant.db" + GONE])
            self.assertEqual(answer.refused, [(folder, "unknown_spool_name")])
        else:
            self.assertTrue(answer.clear)
        return not left

    def checkpointed_copy(self) -> bytes:
        """The tenant file's bytes with its rows in the main file (a checkpoint of a copy)."""
        folder = self.copy()
        conn = sqlite3.connect(os.path.join(folder, "spool-tenant.db"), isolation_level=None)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.assertGreater(conn.execute("SELECT count(*) FROM records").fetchone()[0], 0)
        finally:
            conn.close()
        return Path(folder, "spool-tenant.db").read_bytes()


class TombstoneContentTests(Case):
    """N2: the name alone is never the marker."""

    def test_only_the_markers_own_content_is_taken_for_it(self) -> None:
        good = json.dumps(MARKER).encode()
        cases = {
            "the marker": (good, True),
            "empty": (b"", False),
            "junk": (b"x", False),
            "nested too deep": (b"[" * 4000, False),
            "a list": (json.dumps([MARKER]).encode(), False),
            "another instance": (json.dumps({**MARKER, "instance_id": "gw-other"}).encode(), False),
            "an id not text": (json.dumps({**MARKER, "instance_id": 5}).encode(), False),
            "another stream": (json.dumps({**MARKER, "stream": "preauth"}).encode(), False),
            "no approval": (json.dumps({**MARKER, "approval": 1}).encode(), False),
            "parts cut": (json.dumps({**MARKER, "parts": dict(list(MARKER["parts"].items())[:2])}).encode(), False),
            "a part not hex": (json.dumps({**MARKER, "parts": {**MARKER["parts"], "spool-late.db": "z" * 64}}).encode(),
                               False),
            "too large": (good + b" " * 5000, False),
        }
        for what, (data, expected) in cases.items():
            with self.subTest(what=what):
                folder = self.folder()
                Path(folder, "spool-tenant.db" + GONE).write_bytes(data)
                self.assertIs(self.taken(folder), expected)
                self.assertEqual(Path(folder, "spool-tenant.db" + GONE).read_bytes(), data)  # read, never changed

    def test_a_database_file_under_the_markers_name_is_seen(self) -> None:
        """The run of the read: a checkpointed copy of the tenant file at the exact name was invisible."""
        self.failed_pair()
        folder = self.folder()
        Path(folder, "spool-tenant.db" + GONE).write_bytes(self.checkpointed_copy())
        self.assertFalse(self.taken(folder))

    def test_a_link_a_folder_or_a_pipe_is_not_the_marker(self) -> None:
        real = os.path.join(self.folder(), "spool-tenant.db" + GONE)
        Path(real).write_text(json.dumps(MARKER))
        folder = self.folder()
        name = os.path.join(folder, "spool-tenant.db" + GONE)
        os.symlink(real, name)
        self.assertFalse(self.taken(folder))
        os.unlink(name)
        os.link(real, name)  # a second name: never opened, so a link of a live file keeps its locks
        self.assertFalse(self.taken(folder))
        os.unlink(name)
        self.assertTrue(self.taken(os.path.dirname(real)))  # the same file with one name again
        os.mkdir(name)
        self.assertFalse(self.taken(folder))
        os.rmdir(name)
        os.mkfifo(name, 0o600)
        self.assertFalse(self.taken(folder))  # an empty pipe: never waited on
        reader = os.open(name, os.O_RDONLY | os.O_NONBLOCK)
        writer = os.open(name, os.O_WRONLY | os.O_NONBLOCK)
        try:
            os.write(writer, json.dumps(MARKER).encode())  # a pipe that holds the marker's bytes
            self.assertFalse(tombstone_at(folder, "spool-tenant.db", GONE))
        finally:
            os.close(writer)
            os.close(reader)

    def test_a_decoder_that_runs_out_of_depth_is_not_a_marker(self) -> None:
        """On Python 3.12 no file under 4,097 bytes nests deep enough; another version's decoder may give up sooner."""
        folder = self.folder()
        Path(folder, "spool-tenant.db" + GONE).write_text(json.dumps(MARKER))
        with mock.patch.object(file_guard.json, "loads", side_effect=RecursionError):
            self.assertFalse(self.taken(folder))

    def test_a_file_swapped_between_the_look_and_the_open_is_not_the_marker(self) -> None:
        folder = self.folder()
        Path(folder, "spool-tenant.db" + GONE).write_text(json.dumps(MARKER))
        self.assertTrue(tombstone_at(folder, "spool-tenant.db", GONE))
        real = os.lstat(os.path.join(folder, "spool-tenant.db" + GONE))  # the look saw another inode than the open
        fake = os.stat_result((0o100600, real.st_ino + 1, real.st_dev, 1, 0, 0, real.st_size, 0, 0, 0))
        with mock.patch.object(file_guard.os, "lstat", lambda name: fake):
            self.assertFalse(tombstone_at(folder, "spool-tenant.db", GONE))

    def test_only_a_spool_file_name_and_the_exact_form_are_looked_at(self) -> None:
        """Any other name (`spool-tenant.db.bak`, the late file's) is refused by the probe without being opened."""
        folder = self.folder()
        for base_name, suffix in (("spool-late.db", GONE), ("spool-tenant.db", GONE.upper()),
                                  ("spool-tenant.db", ".bak"), ("spool-tenant.db", GONE + "x")):
            with self.subTest(name=base_name + suffix):
                Path(folder, base_name + suffix).write_text(json.dumps(MARKER))
                with mock.patch.object(file_guard.os, "lstat", side_effect=AssertionError("looked at")):
                    self.assertFalse(tombstone_at(folder, base_name, suffix))
                os.unlink(os.path.join(folder, base_name + suffix))


class DestroyLeavesPlantedTests(Case):
    """N2 and N4 end to end: a destroy never says "gone" over, and never renames onto, a file at its marker's name."""

    def test_a_planted_file_at_the_markers_name_is_left_and_never_replaced(self) -> None:
        self.failed_pair()
        report = self.drained()
        planted = self.checkpointed_copy()
        Path(self.db + GONE).write_bytes(planted)
        os.chmod(self.db + GONE, 0o600)
        first = self.destroy("tenant", report)
        self.assertEqual((first.gone, first.stopped, first.left),
                         (False, "names left that are not the spool's own",
                          ["spool-tenant.db" + GONE, "spool-tenant.db.destroying"]))
        self.assertEqual(Path(self.db + GONE).read_bytes(), planted)  # N4: the rename did not replace it
        self.assertTrue(os.path.exists(self.db + ".destroying"))
        self.assertFalse(probe([self.place(destroyed=BOTH)], key_id="k1").clear)
        os.unlink(self.db + GONE)  # looked at, then removed by hand under the same approval (the run book)
        done = self.destroy("tenant", None)
        self.assertEqual((done.gone, done.resumed), (True, True))
        marker = json.loads(Path(self.db + GONE).read_text())
        self.assertEqual((marker["instance_id"], marker["stream"]), (base.INSTANCE, "tenant"))
        Path(self.db + GONE).write_bytes(planted)  # the read's case: after "gone", a database at the name
        self.assertEqual(destroy_mod._left(self.db, os.path.join(self.dir, "spool-late.db"), marker_too=True),
                         ["spool-tenant.db" + GONE])
        self.assertIn((self.dir, "unknown_spool_name"), probe([self.place(destroyed=BOTH)], key_id="k1").refused)


class LinkedMarkerTests(Case):
    """A side effect of N2, failing closed: a second name of `.destroying` (a backup tool that links files) makes the
    marker it becomes not one, so the run is not "gone" until that name is removed."""

    def test_a_linked_marker_is_left_until_its_second_name_is_removed(self) -> None:
        self.failed_pair()
        self.stop_at(self.drained(), "spool-tenant.db-wal")
        os.link(self.db + ".destroying", os.path.join(self.dir, "kept"))
        again = self.destroy("tenant", None)
        self.assertEqual((again.gone, again.stopped, again.left), (False, "", ["spool-tenant.db" + GONE]))
        self.refused("destroy_main_file_missing")
        self.assertIn((self.dir, "unknown_spool_name"), probe([self.place(destroyed=BOTH)], key_id="k1").refused)
        os.unlink(os.path.join(self.dir, "kept"))  # the run book: find the second name, remove it, record the destroy
        self.assertTrue(tombstone_at(self.dir, "spool-tenant.db", GONE))
        self.assertEqual(destroy_mod._left(self.db, os.path.join(self.dir, "spool-late.db"), marker_too=True), [])


class GuardTests(Case):
    """N5: the three guards the read found without a test, each with the main file gone so the reasons differ."""

    def stopped_with_main_gone(self):
        self.failed_pair()
        report = self.drained()
        self.stop_at(report, "spool-tenant.db-wal")
        self.assertFalse(os.path.exists(self.db))
        return report, json.loads(Path(self.db + ".destroying").read_text())

    def test_a_marker_whose_approval_is_not_text_is_not_whole(self) -> None:
        _, marker = self.stopped_with_main_gone()
        Path(self.db + ".destroying").write_text(json.dumps({**marker, "approval": [marker["approval"]]}))
        self.refused("destroy_main_file_missing")  # not `destroy_approval_differs`: never read as a marker

    def test_a_marker_digest_that_is_not_hex_is_not_whole(self) -> None:
        """For a file already removed: without the check the run would take it as removed and go on."""
        _, marker = self.stopped_with_main_gone()
        parts = {**marker["parts"], "spool-tenant.db": "z" * 64}
        Path(self.db + ".destroying").write_text(json.dumps({**marker, "parts": parts}))
        self.refused("destroy_main_file_missing")

    def test_the_joined_digest_binds_each_digest_to_its_file(self) -> None:
        one, two = "1" * 64, "2" * 64
        self.assertNotEqual(joined_digest({"spool-tenant.db": one, "spool-tenant.db-wal": two}),
                            joined_digest({"spool-tenant.db-wal": one, "spool-tenant.db": two}))
        self.assertNotEqual(joined_digest({"a": one}), joined_digest({"b": one}))


class NamedLimitTests(Case):
    """N1 and N3: what README condition 21 now says, pinned. Each needs a writer in the folder after a stop."""

    def test_a_file_moved_out_of_the_spools_names_after_a_stop_counts_as_removed(self) -> None:
        """N1, the named limit: the run says "gone" and the moved copy lives on."""
        self.failed_pair()
        self.stop_at(self.drained(), "spool-tenant.db-wal")
        wal = Path(self.dir, "spool-tenant.db-wal").read_bytes()
        os.rename(os.path.join(self.dir, "spool-tenant.db-wal"), os.path.join(self.dir, "moved"))
        self.assertTrue(self.destroy("tenant", None).gone)
        self.assertEqual(Path(self.dir, "moved").read_bytes(), wal)

    def test_the_main_file_moved_away_before_the_first_unlink_counts_as_removed_too(self) -> None:
        """N1, the worst case: a stop before anything was unlinked, the main file moved away, and the run goes on
        without a drain and says "gone"."""
        self.failed_pair()
        self.stop_at(self.drained(), "spool-tenant.db")
        main = Path(self.db).read_bytes()
        os.rename(self.db, os.path.join(self.dir, "moved"))
        self.assertTrue(self.destroy("tenant", None).gone)
        self.assertEqual(Path(self.dir, "moved").read_bytes(), main)

    def test_a_move_to_a_name_that_starts_with_the_files_name_is_never_gone(self) -> None:
        self.failed_pair()
        self.stop_at(self.drained(), "spool-tenant.db-wal")
        os.rename(os.path.join(self.dir, "spool-tenant.db-wal"), os.path.join(self.dir, "spool-tenant.db-wal.bak"))
        again = self.destroy("tenant", None)
        self.assertEqual((again.gone, again.left), (False, ["spool-tenant.db-wal.bak", "spool-tenant.db.destroying"]))

    def test_shm_bytes_are_not_digested(self) -> None:
        """N3: the `-shm` holds no row; changed bytes do not stop the run (a second name of it does)."""
        self.failed_pair()
        self.stop_at(self.drained(), "spool-tenant.db-wal")
        shm = os.path.join(self.dir, "spool-tenant.db-shm")
        self.assertTrue(os.path.exists(shm))
        os.link(shm, os.path.join(self.dir, "kept"))
        self.refused("destroy_file_not_ours")
        os.unlink(os.path.join(self.dir, "kept"))
        with open(shm, "r+b") as f:
            f.write(b"\xff" * 16)
        self.assertTrue(self.destroy("tenant", None).gone)


if __name__ == "__main__":
    unittest.main()
