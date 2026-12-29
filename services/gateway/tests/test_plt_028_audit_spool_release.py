"""PLT-028, Q-1028 option A: the founders' release of a file that cannot be proven whole (gateway-audit-spool.md 7.4
step 3a). For each dead end of Q-1028: without a release it still refuses; with the right one the file goes, its keys
retire and the platform stream has the record; each wrong release is refused by name with nothing unlinked; a stop at
each step ends when run again, or is refused, never half-done and silent.

Real files on disk, as slice 7; nothing sleeps.
"""
from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice7 as s7  # noqa: E402

from gateway.spool import destroy as destroy_mod  # noqa: E402
from gateway.spool.destroy import DestroyRefused, destroy, release_facts  # noqa: E402
from gateway.spool.file_guard import MARKER_MAX_BYTES, marker_whole, tombstone_at  # noqa: E402
from gateway.spool.release import FileRelease, FounderSignoff, note, release_id  # noqa: E402
from gateway.spool.retire import probe, retire_key  # noqa: E402

ADMIN, BOTH, GONE, FIELDS, OK = s7.ADMIN, s7.BOTH, s7.GONE, s7.FIELDS, s7.OK
NOW = "2026-12-30T12:00:00.000Z"
LATER = "2027-01-08T12:00:00.000Z"  # 9 days on: a first run's release is too old by then
COPY = "seal-0042"


def _checkpoint(path: str) -> None:
    """A TRUNCATE checkpoint from outside, as `close()` and `truncate_wal` make it: the `-wal` is 0 bytes after."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    finally:
        conn.close()


class Case(s7.Case):
    def setUp(self) -> None:
        super().setUp()
        self.clock = NOW

    def facts(self, stream: str = "tenant", drained=None):
        return release_facts(self.dir, stream=stream, instance_id=base.INSTANCE, drained=drained)

    def release(self, facts, *, kept: str | None = None, issued=("2026-12-30T10:00:00.000Z",
                                                                 "2026-12-30T11:00:00.000Z"), **changes) -> FileRelease:
        kept = kept or ("sealed_copy" if "not_drained" in facts.gaps else "note")
        common = dict(instance_id=base.INSTANCE, stream="tenant" if facts.file_name == "spool-tenant.db"
                      else "preauth", file_name=facts.file_name, sha256=facts.sha256, gaps=facts.gaps, kept=kept,
                      copy_reference=COPY if kept == "sealed_copy" else "",
                      copy_sha256=facts.sha256 if kept == "sealed_copy" else "")
        common.update(changes)
        return FileRelease((FounderSignoff("founder:eldon", "c-8101", issued[0], **common),
                            FounderSignoff("founder:partner", "c-8102", issued[1], **common)))

    def run_destroy(self, stream: str = "tenant", drained=None, release=None, *, approval=None, stream_fn=None):
        self.told = []
        record = stream_fn or (lambda event, fields: self.told.append((event, dict(fields))))
        return destroy(self.dir, stream=stream, instance_id=base.INSTANCE, drained=drained,
                       approval=approval or self.approval(stream), operator=ADMIN, platform_stream=record,
                       clock=lambda: self.clock, release=release)

    def refused(self, why: str, stream: str = "tenant", drained=None, release=None, **kw) -> None:
        before = self.names()
        with self.assertRaises(DestroyRefused) as caught:
            self.run_destroy(stream, drained, release, **kw)
        self.assertEqual(caught.exception.reason, why)
        self.assertEqual(self.told[-1][1]["outcome"], "refused")
        self.assertEqual(self.told[-1][1]["reason"], why)
        self.assertEqual(self.names(), before)

    def gone_and_retired(self, report) -> None:
        self.assertEqual((report.gone, report.left, report.stopped), (True, [], ""))
        self.assertTrue(report.released)
        outcomes = [f["outcome"] for _, f in self.told]
        self.assertEqual(outcomes, ["started", "released", "files_gone"])
        released = self.told[1][1]
        self.assertEqual((released["id"], len(released["founders"])), (report.released, 2))
        pre = self.drained("preauth")
        self.assertTrue(self.run_destroy("preauth", pre).gone)
        done = self.place(destroyed=BOTH)
        self.assertTrue(probe([done], tenant_id="t1").clear)
        retired = []
        self.assertTrue(retire_key([done], "k1", keys=base.FakeKeys(current="k3"), retire=retired.append).retired)
        self.assertEqual(retired, ["k1"])
        marker = json.loads(Path(self.db + GONE).read_text())
        self.assertEqual(marker["release"]["id"], report.released)
        self.assertTrue(tombstone_at(self.dir, "spool-tenant.db", GONE))


class DeadEndTests(Case):
    def test_a_corrupt_file_released_with_a_sealed_copy(self) -> None:
        """Dead end (a): a `.corrupt` file, never drained (the drain refuses it)."""
        self.failed_pair()
        Path(self.db + ".corrupt").write_bytes(b"quick_check")
        self.refused("destroy_file_corrupt")
        self.refused("destroy_file_corrupt", drained=None)
        facts = self.facts()
        self.assertEqual(facts.gaps, ("corrupt", "not_drained", "late_file_not_read:not_drained"))
        self.assertFalse(probe([self.place(destroyed=BOTH)], key_id="k1").clear)
        self.refused("release_needs_sealed_copy", release=self.release(facts, kept="note"))
        report = self.run_destroy("tenant", None, self.release(facts))
        self.assertFalse(os.path.exists(self.db + ".corrupt"))
        self.assertIn("spool-tenant.db.corrupt", report.removed)
        self.gone_and_retired(report)

    def test_a_corrupt_file_with_a_wrong_drain_report_stays_refused(self) -> None:
        self.failed_pair()
        tenant, preauth = self.drained(), self.drained("preauth")
        Path(self.db + ".corrupt").touch()
        facts = self.facts()
        rel = self.release(facts)
        self.refused("destroy_no_drain_of_this_file", drained=preauth, release=rel)
        self.refused("destroy_drain_not_finished", drained=dataclasses.replace(tenant, stopped="x"), release=rel)

    def test_no_drain_is_released_only_beside_a_corrupt_marker(self) -> None:
        """`not_drained` only with `.corrupt`: any other file without a drain report stays refused, released or not."""
        self.failed_pair()
        Path(self.db + ".corrupt").touch()
        facts = self.facts()
        os.unlink(self.db + ".corrupt")
        self.refused("destroy_no_drain_of_this_file")
        self.refused("destroy_no_drain_of_this_file", release=self.release(facts))
        self.refused("destroy_no_drain_of_this_file", release=self.release(facts, gaps=("not_drained",)))

    def test_a_corrupt_file_whose_wal_is_gone_names_it(self) -> None:
        """7.3: a `-wal` gone is one cause of `.corrupt`; the release must name it. A main file gone stays refused."""
        self.failed_pair()
        Path(self.db + ".corrupt").touch()
        os.unlink(self.db + "-wal")
        facts = self.facts()
        self.assertEqual(facts.gaps, ("corrupt", "not_drained", "wal_absent", "late_file_not_read:not_drained"))
        self.refused("release_gaps_differ", release=self.release(facts, gaps=(
            "corrupt", "not_drained", "late_file_not_read:not_drained")))
        os.rename(self.db, os.path.join(self.dir, "elsewhere"))
        self.refused("destroy_main_file_missing", release=self.release(facts))

    def test_an_undrained_corrupt_file_names_a_late_file_or_its_log_gone(self) -> None:
        """Nothing of the late file is unlinked unsaid: its `-wal` without the file, or the file without its `-wal`."""
        for gone, gap in (("spool-late.db", "late_main_absent"), ("spool-late.db-wal", "late_wal_absent")):
            with self.subTest(gone=gone):
                self.dir = os.path.join(tempfile.mkdtemp(dir=self.dir), "spool")
                os.makedirs(self.dir)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                self.failed_pair()
                Path(self.db + ".corrupt").touch()
                os.unlink(os.path.join(self.dir, gone))
                facts = self.facts()
                self.assertIn(gap, facts.gaps)
                self.refused("release_gaps_differ", release=self.release(
                    facts, gaps=tuple(g for g in facts.gaps if g != gap)))
                self.assertTrue(self.run_destroy("tenant", None, self.release(facts)).gone)

    def test_an_unread_late_file_and_an_unread_wal_tail(self) -> None:
        """Dead end (c): the late file not read (its `-shm` gone), and the main `-wal` with bytes after its commit."""
        self.failed_pair()
        os.unlink(os.path.join(self.dir, "spool-late.db-shm"))
        with open(self.db + "-wal", "ab") as f:
            f.write(b"\x00" * 100)
        drained = self.drained()
        self.assertEqual((drained.late, drained.tail), ("late_shm_missing", "unread_bytes"))
        self.refused("destroy_drain_left_wal_unread", drained=drained)
        facts = self.facts(drained=drained)
        self.assertEqual(facts.gaps, ("log_tail:unread_bytes", "late_file_not_read:late_shm_missing"))
        partial = self.release(facts, gaps=("late_file_not_read:late_shm_missing",))
        self.refused("release_gaps_differ", drained=drained, release=partial)  # covers only the gaps it names
        self.gone_and_retired(self.run_destroy("tenant", drained, self.release(facts)))

    def test_a_late_wal_without_a_commit(self) -> None:
        """Dead end (f): the probe refuses a late `-wal` with no commit; the destroy refuses it until released."""
        self.failed_pair()
        _checkpoint(os.path.join(self.dir, "spool-late.db"))
        self.assertIn((self.dir, "late_wal_without_commit"), probe([self.place()], key_id="k1").refused)
        drained = self.drained()
        self.assertEqual(drained.late_tail, "no_commit")
        self.refused("destroy_drain_left_late_file_unread", drained=drained)
        facts = self.facts(drained=drained)
        self.assertEqual(facts.gaps, ("late_log_tail:no_commit",))
        report = self.run_destroy("tenant", drained, self.release(facts))
        self.assertIn("spool-late.db", report.removed)
        self.gone_and_retired(report)

    def test_a_main_wal_without_a_commit_is_refused_as_the_late_one(self) -> None:
        """The last part of Q-1028: at 80a0df93 a main-file tail `no_commit` was destroyed with no release, while the
        late file in that state was refused. Now both are refused until released."""
        self.failed_pair()
        _checkpoint(self.db)
        drained = self.drained()
        self.assertEqual((drained.tail, os.path.getsize(self.db + "-wal")), ("no_commit", 0))
        self.refused("destroy_drain_left_wal_without_commit", drained=drained)
        facts = self.facts(drained=drained)
        self.assertEqual(facts.gaps, ("log_tail:no_commit",))
        self.gone_and_retired(self.run_destroy("tenant", drained, self.release(facts)))

    def test_a_store_mismatch_file_closed_cleanly_needs_a_release(self) -> None:
        """Measured, not read: `close()` of a file still `serving` (write-through stopped by `store_mismatch`)
        checkpoints with TRUNCATE, so its `-wal` is 0 bytes and the drain says `no_commit`; a `key_missing` file is not
        checkpointed at close and ends at a commit (as a failed file does, `failed_pair`)."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", OK)
        s.stop_write_through("store_mismatch")
        self.assertEqual(s.state, "serving")
        s.close()
        drained = self.drained(cause="store_mismatch")
        self.assertEqual((drained.tail, os.path.getsize(self.db + "-wal")), ("no_commit", 0))
        self.refused("destroy_drain_left_wal_without_commit", drained=drained)
        facts = self.facts(drained=drained)
        self.assertEqual(facts.gaps, ("log_tail:no_commit",))
        report = self.run_destroy("tenant", drained, self.release(facts))
        self.assertEqual((report.gone, report.left), (True, []))

    def test_a_key_missing_file_keeps_its_commit_at_close(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", OK)
        s.rotate_key("k2")
        s.close()
        keys = base.FakeKeys(current="k2", unloadable=("k1",))
        s = self.start(keys)
        self.assertEqual(s.state, "key_missing")
        s.close()
        drained = self.drained(cause="key_missing", keys=keys)
        self.assertEqual(drained.tail, "ends_at_commit")
        self.assertTrue(self.run_destroy("tenant", drained).gone)  # no release needed, none given

    def test_the_other_late_and_log_gaps(self) -> None:
        """The 7.4 bound reached and a `-wal` too large to walk, each released by name (reports as slice 7 makes
        them)."""
        for change, gaps in ((dict(late_limit="reached"), ("late_rows_limit:reached",)),
                             (dict(tail="not_walked"), ("log_tail:not_walked",))):
            with self.subTest(gaps=gaps):
                self.dir = os.path.join(tempfile.mkdtemp(dir=self.dir), "spool")
                os.makedirs(self.dir)
                self.db = os.path.join(self.dir, "spool-tenant.db")
                self.failed_pair()
                drained = dataclasses.replace(self.drained(), **change)
                self.assertEqual(self.facts(drained=drained).gaps, gaps)
                self.refused("release_gaps_differ", drained=drained, release=self.release(
                    self.facts(drained=drained), gaps=("log_tail:no_commit",)))
                self.assertTrue(self.run_destroy("tenant", drained, self.release(self.facts(drained=drained))).gone)

    def test_a_preauth_file_released(self) -> None:
        self.failed_pair()
        Path(self.dir, "spool-preauth.db.corrupt").touch()
        self.refused("destroy_file_corrupt", stream="preauth")
        facts = self.facts("preauth")
        self.assertEqual((facts.file_name, facts.gaps), ("spool-preauth.db", ("corrupt", "not_drained")))
        self.refused("release_for_another_file", stream="preauth", release=self.release(facts, stream="tenant"))
        report = self.run_destroy("preauth", None, self.release(facts))
        self.assertEqual((report.gone, report.left), (True, []))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "spool-preauth.db.corrupt")))

    def test_a_whole_file_needs_no_release_and_refuses_one(self) -> None:
        self.failed_pair()
        drained = self.drained()
        facts = self.facts(drained=drained)
        self.assertEqual(facts.gaps, ())
        rel = self.release(dataclasses.replace(facts, gaps=("log_tail:no_commit",)))
        self.refused("release_not_needed", drained=drained, release=rel)
        self.assertTrue(self.run_destroy("tenant", drained).gone)


class WrongReleaseTests(Case):
    def test_each_wrong_release_is_refused_by_name_and_unlinks_nothing(self) -> None:
        self.failed_pair()
        Path(self.db + ".corrupt").touch()
        facts = self.facts()
        good = self.release(facts)
        e, p = good.signoffs
        other = self.release(dataclasses.replace(facts, sha256="0" * 64))
        cases = {
            "release_malformed": FileRelease([e, p]),
            "release_malformed:sha": FileRelease((dataclasses.replace(e, sha256="xyz"), p)),
            "release_malformed:time": FileRelease((dataclasses.replace(e, issued="yesterday"), p)),
            "release_malformed:reference": FileRelease((dataclasses.replace(e, reference="Eldon S."), p)),
            "release_malformed:gaps": FileRelease((dataclasses.replace(e, gaps=()), p)),
            "release_malformed:gap_items": FileRelease((dataclasses.replace(e, gaps=([1],)), p)),
            "release_founder_unknown": FileRelease((dataclasses.replace(e, founder="founder:someone"), p)),
            "release_founder_twice": FileRelease((e, dataclasses.replace(e, reference="c-8103"))),
            "release_needs_both_founders": FileRelease((e,)),
            "release_same_reference": FileRelease((e, dataclasses.replace(p, reference=e.reference))),
            "release_signoffs_differ": FileRelease((e, dataclasses.replace(p, kept="note", copy_reference="",
                                                                            copy_sha256=""))),
            "release_for_another_file": self.release(facts, instance_id="gw-other"),
            "release_for_another_file:stream": self.release(facts, stream="preauth"),
            "release_for_another_file:name": self.release(facts, file_name="spool-tenant.db.bak"),
            "release_copy_differs": self.release(facts, copy_sha256="1" * 64),
            "release_copy_differs:no_reference": self.release(facts, copy_reference=""),
            "release_copy_differs:note": self.release(facts, kept="note", copy_reference=COPY),
            "release_needs_sealed_copy": self.release(facts, kept="note"),
            "release_files_changed": FileRelease(tuple(dataclasses.replace(s, copy_sha256="0" * 64)
                                                       for s in other.signoffs)),
            "release_gaps_differ": self.release(facts, gaps=("corrupt", "not_drained")),
            "release_from_the_future": self.release(facts, issued=("2026-12-30T10:00:00.000Z",
                                                                   "2026-12-30T12:00:00.001Z")),
            "release_too_old": self.release(facts, issued=("2026-12-23T11:59:59.999Z", "2026-12-30T11:00:00.000Z")),
        }
        for why, rel in cases.items():
            with self.subTest(why=why):
                self.refused(why.split(":")[0], release=rel)
        self.clock = "noon"  # a clock the age cannot be measured against
        self.refused("release_clock_unknown", release=good)
        self.clock = NOW
        self.refused("destroy_approval_for_another_file", release=good, approval=self.approval(stream="preauth"))
        self.refused("destroy_forensic_hold", release=good, approval=self.approval(forensic_hold=True))

    def test_a_release_that_cannot_be_told_unlinks_nothing(self) -> None:
        self.failed_pair()
        Path(self.db + ".corrupt").touch()
        rel, before, told = self.release(self.facts()), self.names(), []

        def stream(event, fields):
            told.append(fields["outcome"])
            if fields["outcome"] == "released":
                raise ConnectionError("down")

        with self.assertRaises(DestroyRefused) as caught:
            self.run_destroy("tenant", None, rel, stream_fn=stream)
        self.assertEqual((caught.exception.reason, told), ("destroy_release_unaudited", ["started", "released",
                                                                                         "refused"]))
        self.assertEqual(self.names(), before)

    def test_the_files_changed_after_the_release(self) -> None:
        self.failed_pair()
        Path(self.db + ".corrupt").touch()
        rel = self.release(self.facts())
        with open(self.db + "-wal", "ab") as f:
            f.write(b"\x00")
        self.refused("release_files_changed", release=rel)
        os.link(self.db, os.path.join(self.dir, "kept"))
        self.refused("destroy_file_not_ours", release=rel)  # a second name keeps the data: no release lets it go
        with self.assertRaises(DestroyRefused) as caught:
            self.facts()  # nothing to sign for while a second name is there
        self.assertEqual(caught.exception.reason, "destroy_file_not_ours")


class StopTests(Case):
    def test_a_released_destroy_stopped_at_any_step_ends_or_is_refused(self) -> None:
        """Every unlink (`.corrupt` included), every fsync of the folder and the last rename fail in turn. While the
        main file is there, a new valid release goes on; once it is gone, only the marker's release does (also after
        its age), and no release, or another, is refused."""
        step = 0
        while True:
            self.dir = os.path.join(tempfile.mkdtemp(dir=self.dir), "spool")
            os.makedirs(self.dir)
            self.db = os.path.join(self.dir, "spool-tenant.db")
            self.failed_pair()
            Path(self.db + ".corrupt").touch()
            self.clock = NOW
            facts = self.facts()
            rel, calls = self.release(facts), [0]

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
                    first = self.run_destroy("tenant", None, rel)
                except DestroyRefused as exc:
                    self.assertEqual(exc.reason, "destroy_marker_unwritten")
                    first = None
            if first is not None and first.gone:
                break
            left = [n for n in os.listdir(self.dir) if n.startswith(("spool-tenant.db", "spool-late.db"))
                    and not n.endswith((".lock", GONE))]
            with self.subTest(step=step, left=left):
                self.assertTrue(first is None or first.stopped)
                if first is not None:
                    self.assertEqual(self.told[-1][1]["outcome"], "stopped")  # never silent
                if not left:
                    self.assertEqual(first.stopped, "the last fsync of the folder: OSError")
                    self.refused("destroy_nothing_there", release=rel)
                    step += 1
                    continue
                self.assertFalse(probe([self.place(destroyed=BOTH)], key_id="k1").clear)
                self.clock = LATER
                if os.path.exists(self.db):  # nothing unlinked yet: the first checks again, a fresh release
                    self.refused("destroy_file_corrupt")
                    self.refused("release_too_old", release=rel)
                    again = self.run_destroy("tenant", None, self.release(
                        facts, issued=("2027-01-08T09:00:00.000Z", "2027-01-08T10:00:00.000Z")))
                else:  # the marker binds
                    fresh = self.release(facts, issued=("2027-01-08T09:00:00.000Z", "2027-01-08T10:00:00.000Z"))
                    self.refused("destroy_release_differs")
                    self.refused("destroy_release_differs", release=fresh)
                    again = self.run_destroy("tenant", None, rel)
                self.assertEqual((again.gone, again.left, again.resumed), (True, [], True))
                self.assertFalse(os.path.exists(self.db + ".corrupt"))
            step += 1
            self.assertLess(step, 40)
        self.assertGreaterEqual(step, 10)  # the marker, 7 data unlinks, `.corrupt`, the fsyncs, the rename

    def test_a_marker_without_a_release_never_lets_one_go_on_and_back(self) -> None:
        """A run under no release stopped after the main file went; a release then is refused, and a run after a
        released stop without the release too."""
        self.failed_pair()
        drained = self.drained()
        unlink = os.unlink

        def failing(n):
            if os.path.basename(n) == "spool-tenant.db-wal":
                raise OSError(5, "I/O error")
            unlink(n)

        with mock.patch.object(destroy_mod.os, "unlink", failing):
            self.assertFalse(self.run_destroy("tenant", drained).gone)
        facts_like = dataclasses.make_dataclass("F", ["file_name", "sha256", "gaps"])(
            "spool-tenant.db", drained.files, ("log_tail:no_commit",))
        self.refused("destroy_release_differs", release=self.release(facts_like))
        Path(self.db + ".corrupt").touch()
        self.refused("destroy_file_corrupt")  # a `.corrupt` the marker's release does not name
        os.unlink(self.db + ".corrupt")
        self.assertTrue(self.run_destroy("tenant", None).gone)


class MarkerTests(Case):
    def test_the_longest_released_marker_fits_and_a_bad_release_part_is_not_whole(self) -> None:
        long = tuple(f"late_file_not_read:{i}{'x' * 90}"[:96] for i in range(8))
        facts = dataclasses.make_dataclass("F", ["file_name", "sha256", "gaps"])("spool-tenant.db", "a" * 64, long)
        rel = self.release(facts, kept="sealed_copy", copy_reference="s" * 128, copy_sha256="a" * 64)
        parts = {n: "b" * 64 for n in ("spool-tenant.db", "spool-tenant.db-wal", "spool-late.db",
                                       "spool-late.db-wal")}
        content = {"instance_id": "i" * 128, "stream": "tenant", "approval": "deprovisioning:" + "r" * 128,
                   "parts": parts, "release": note(rel), "time": NOW}
        self.assertLess(len(json.dumps(content).encode()), MARKER_MAX_BYTES)
        self.assertTrue(marker_whole(content, "spool-tenant.db", "spool-late.db"))
        self.assertEqual(content["release"]["id"], release_id(rel))
        for bad in ({"id": "x"}, {**note(rel), "kept": "maybe"}, {**note(rel), "gaps": []},
                    {**note(rel), "gaps": [[1]]}, {**note(rel), "gaps": [{"a": 1}]},
                    {**note(rel), "extra": 1}, "a release"):
            with self.subTest(bad=bad):
                self.assertFalse(marker_whole({**content, "release": bad}, "spool-tenant.db", "spool-late.db"))
        self.assertTrue(marker_whole({**content, "release": None}, "spool-tenant.db", "spool-late.db"))
        no_key = dict(content)
        del no_key["release"]
        self.assertTrue(marker_whole(no_key, "spool-tenant.db", "spool-late.db"))  # #1145 markers stay whole

    def test_release_facts_change_nothing_and_match_the_destroy(self) -> None:
        self.failed_pair()
        Path(self.db + ".corrupt").touch()
        before = self.names()
        facts = self.facts()
        self.assertEqual(self.names(), before)
        self.assertEqual(sorted(facts.parts), ["spool-late.db", "spool-late.db-wal", "spool-tenant.db",
                                               "spool-tenant.db-wal"])
        with self.assertRaises(DestroyRefused) as caught:
            release_facts(self.dir, stream="other", instance_id=base.INSTANCE, drained=None)
        self.assertEqual(caught.exception.reason, "destroy_stream_unknown")
