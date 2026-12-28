"""PLT-028 slice 4, fix round 2 of #1119 (the Lows of the fix-check of round 1): the key holds the flags (L2), the `row`
digest covers every column read and the missing ids in the finish event are bounded (L3), and the store rule of runbook
"Leaving `failed_closed`" step 6 keeps a row judged under a 4.7 mismatch as evidence (L1, rule (c) and its exception).

Real files on disk; a fake sender and a fake store; no network.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice4 as s4  # noqa: E402

from gateway.spool import StoreCheckpoint  # noqa: E402
from gateway.spool import drain as drain_mod, file_guard  # noqa: E402

TABLES = {"records": "records", "open": "open_intents", "late": "late"}


class KeyAndRowTests(s4.Case):
    def test_the_key_holds_the_flags_so_a_row_with_other_flags_comes_again(self) -> None:
        """L2: an `unknown` first with `log_tail:not_walked`, then without: one row, two keys, so a store that drops a
        key it holds (rule (a)) still takes the second and keeps both sets of flags (rule (c))."""
        self.failed_with_open_rows()
        with mock.patch.object(file_guard, "WAL_WALK_MAX_BYTES", 64):
            self.run_drain()
        first = [i for i in self.sender.items if i.kind == "unknown"]
        self.run_drain()
        second = [i for i in self.sender.items if i.kind == "unknown"]
        self.assertEqual([(i.audit_id, i.flags) for i in first],
                         [("w2", ("log_tail:not_walked", "late_log_tail:not_walked"))])  # both logs (slice 5)
        self.assertEqual([(i.audit_id, i.flags) for i in second], [("w2", ())])
        self.assertEqual(first[0].row, second[0].row)
        self.assertNotEqual(first[0].key, second[0].key)
        self.assertNotIn(second[0].key, {i.key for i in first})

    def test_the_row_digest_covers_every_column_read(self) -> None:
        """L3: every column of a `records`, `open_intents` and `late` row is read, and a change to any one of them gives
        another `row`, so a row that changed between runs never shares its `row` with what it was."""
        self.failed_with_open_rows()
        self.tamper("DELETE FROM checkpoint")
        Path(self.db + drain_mod.STOP_MARKER_INFIX + drain_mod.MISMATCH).write_bytes(b"")
        self.run_drain(cause=drain_mod.MISMATCH)  # every row as evidence, each with its columns as read
        prefix = f"{base.INSTANCE}:tenant:"
        by_source: dict[str, list] = {}
        for item in self.sender.items:
            self.assertTrue(item.row.startswith(prefix))
            by_source.setdefault(item.row[len(prefix):].split(":", 1)[0], []).append(item)
        self.assertEqual(sorted(by_source), sorted(TABLES))
        for source, items in by_source.items():
            db = self.late_path() if source == "late" else self.db
            conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            try:
                columns = len(conn.execute(f"PRAGMA table_info({TABLES[source]})").fetchall())
            finally:
                conn.close()
            for item in items:
                self.assertEqual(len(item.raw), columns, source)
                self.assertEqual(drain_mod._row(base.INSTANCE, "tenant", source, item.raw), item.row)
                for n, value in enumerate(item.raw):
                    with self.subTest(source=source, column=n):
                        other = value + b"x" if isinstance(value, bytes) else value + "x" if isinstance(value, str) \
                            else "x" if value is None else value + 1
                        changed = item.raw[:n] + (other,) + item.raw[n + 1:]
                        self.assertNotEqual(drain_mod._row(base.INSTANCE, "tenant", source, changed), item.row)

    def test_the_missing_ids_in_the_finish_event_are_bounded(self) -> None:
        """L3: 16 ids of at most 64 characters and the full count in the event; the report keeps every id."""
        self.failed_with_open_rows()
        ids = [f"{n:02d}" + "a" * 98 for n in range(40)]
        items = drain_mod._items

        def many_missing(*args, **kw):
            out = items(*args, **kw)
            args[-1].missing = list(ids)
            return out

        with mock.patch.object(drain_mod, "_items", side_effect=many_missing):
            report = self.run_drain()
        finish = self.told[-1][1]
        self.assertEqual(finish["outcome"], "finished")
        self.assertEqual((finish["missing_intents"], finish["missing_ids"]), (40, [a[:64] for a in ids[:16]]))
        self.assertEqual((len(finish["missing_ids"]), max(map(len, finish["missing_ids"]))), (16, 64))
        self.assertEqual(report.missing, ids)
        self.assertIn("and 24 more", report.summary())


class MismatchStaysEvidenceTests(s4.Case):
    """L1: runbook step 6, rule (c) and its exception, run against the small store of the slice 4 tests."""

    def differs(self, wm_chain: bytes | None = None) -> StoreCheckpoint:
        """A 4.7 mismatch found now (no marker): the store's head chain differs; at its watermark 2 the chain matches,
        or is `wm_chain`."""
        return StoreCheckpoint(2, self.chain_at(2) if wm_chain is None else wm_chain, 4, bytes(32), base.INSTANCE,
                               "tenant")

    def after_a_mismatch(self, answer: StoreCheckpoint | None = None) -> s4.RuleStore:
        self.failed_with_open_rows()
        store = s4.RuleStore()
        store.checkpoint = answer or self.differs()
        self.run_drain(store=s4.Store(store.checkpoint), sender=store)
        return store

    def test_a_later_answer_of_no_checkpoint_lifts_nothing(self) -> None:
        """The chain differs at the watermark too, so seq 1 and 2 go as evidence with no flag of their own
        (`not_verified_from_the_anchor`, as a row whose key did not load): only the store's checkpoint holds them."""
        store = self.after_a_mismatch(self.differs(wm_chain=bytes(32)))
        self.assertEqual(sorted(i.flags for i in store.best.values() if i.seq in (1, 2)),
                         [("not_verified_from_the_anchor",)] * 2)
        view = store.tenant_view()
        clean = s4.RuleStore()
        self.run_drain(sender=clean)  # the store answers "no checkpoint": the drain alone judges these rows better
        self.assertNotEqual(clean.tenant_view(), view)
        store.checkpoint = None  # the store has lost the checkpoint it answered before
        sent = store.new
        self.run_drain(sender=store)
        self.assertGreater(store.new, sent)  # better items came, under new keys, linked by `row`
        self.assertEqual(store.tenant_view(), view)  # and the evidence is still the one shown

    def test_a_mismatch_between_two_runs_with_no_checkpoint_still_lifts_nothing(self) -> None:
        """Advisor's read before done: a key lost and no checkpoint, then a mismatch (its unflagged evidence has the
        same key as before, so rule (a) drops it), then the key loads and no checkpoint again. The store's checkpoint is
        back to what it was at the row's first item, but it changed in between: nothing is lifted."""
        self.failed_with_open_rows()
        store = s4.RuleStore()
        self.run_drain(sender=store, keys=base.FakeKeys(unloadable=("k1",)))
        store.checkpoint = self.differs(wm_chain=bytes(32))
        self.run_drain(store=s4.Store(store.checkpoint), sender=store)
        view = store.tenant_view()
        store.checkpoint = None
        sent = store.new
        self.run_drain(sender=store)
        self.assertGreater(store.new, sent)
        self.assertEqual(store.tenant_view(), view)

    def test_a_row_with_a_mismatch_flag_is_not_lifted_under_the_same_checkpoint(self) -> None:
        """The local checkpoint row is gone in the later run, so nothing is compared and the late row goes as `late`;
        the store's checkpoint has not changed, so only the flag keeps the row as evidence."""
        store = self.after_a_mismatch()
        view = store.tenant_view()
        self.tamper("DELETE FROM checkpoint")
        self.run_drain(store=s4.Store(self.differs()), sender=store)
        self.assertEqual(store.tenant_view(), view)
        self.run_drain(store=s4.Store(self.differs()))
        self.assertEqual(sorted((i.kind, i.audit_id) for i in self.sender.items if i.kind in ("late", "unknown")),
                         [("late", "w1"), ("unknown", "w2")])  # what the drain alone now judges better


if __name__ == "__main__":
    unittest.main()
