"""ERP-029 external head anchor (design note section 7 item 6), against an in-memory fake store."""
from datetime import timedelta
import sqlite3

import pytest

from change_engine.tests.test_erp_029_action_outcome_reconciliation import (  # noqa: F401 (fixtures)
    ACTION, KEY, KEY_ID, NOW, Engine, _admit, _anchor, _applied, _chain_mac, _fresh_anchors, _insert_row,
    _journal, _reconciler, _request, _rows, _states, _unknown, recon,
)


def _two_runs(recon, path):
    """Two committed runs: one entry each. Returns the engine."""
    _admit(path, _request(1), _unknown)
    engine = Engine(recon)
    _reconciler(recon, path, engine).reconcile()
    _admit(path, _request(2), _applied)
    _reconciler(recon, path, engine).reconcile()
    assert len(_rows(path)) == 2
    return engine


def _head(path):
    sequence, *_, mac = _rows(path)[-1]
    return sequence, mac


def _refused(recon, path, engine, reason="journal_tampered"):
    """A fresh instance refuses, reads nothing back and writes nothing."""
    reconciler = _reconciler(recon, path, engine)
    before, calls = _journal(path), len(engine.calls)
    with pytest.raises(recon.ReconciliationRefused, match=reason):
        reconciler.reconcile()
    assert _journal(path) == before and len(engine.calls) == calls


def _drop_triggers(path):
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER action_outcome_reconciliation_no_update")
        db.execute("DROP TRIGGER action_outcome_reconciliation_no_delete")


def test_first_entry_anchors_the_head_and_a_rerun_does_not_advance(recon, tmp_path):
    path = tmp_path / "policy.sqlite3"
    engine = Engine(recon)
    anchor = _anchor(path)
    assert _reconciler(recon, path, engine).reconcile() == ()  # Empty journal, nothing anchored: fine.
    assert anchor.head is None and anchor.advances == 0
    _admit(path, _request(1), _unknown)
    _reconciler(recon, path, engine).reconcile()
    assert (anchor.head.sequence, anchor.head.mac) == _head(path) and _head(path)[0] == 1
    _reconciler(recon, path, engine).reconcile()  # Nothing new to journal.
    assert anchor.advances == 1


def test_anchor_follows_every_tenant_on_the_shared_journal(recon, tmp_path):
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1, "tenant-a"), _applied)
    _admit(path, _request(1, "tenant-b"), _applied)
    engine = Engine(recon)
    _reconciler(recon, path, engine, tenant="tenant-b").reconcile()
    _reconciler(recon, path, engine, tenant="tenant-a").reconcile()
    assert (_anchor(path).head.sequence, _anchor(path).head.mac) == _head(path) and _head(path)[0] == 2


def test_truncated_journal_is_refused(recon, tmp_path):
    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    _drop_triggers(path)
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM action_outcome_reconciliation WHERE sequence = 2")
    _refused(recon, path, engine)


def test_wiped_journal_with_an_anchor_is_refused(recon, tmp_path):
    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    _drop_triggers(path)
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM action_outcome_reconciliation")
    _refused(recon, path, engine)


def test_extended_journal_is_refused_even_with_a_valid_mac(recon, tmp_path):
    """A current-key holder appends past the anchor without moving it."""
    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    sequence, mac = _head(path)
    forged = ("tenant-a", "request-1", "failed", "readback", 0, NOW.isoformat(), KEY_ID)
    _insert_row(path, sequence + 1, forged, _chain_mac(mac, sequence + 1, forged), anchor=False)
    _refused(recon, path, engine)


def test_head_rewritten_at_the_same_sequence_is_refused(recon, tmp_path):
    """A current-key holder replaces the newest entry with another valid one."""
    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    prev = _rows(path)[0][8]
    _drop_triggers(path)
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM action_outcome_reconciliation WHERE sequence = 2")
    forged = ("tenant-a", "request-2", "failed", "readback", 0, NOW.isoformat(), KEY_ID)
    _insert_row(path, 2, forged, _chain_mac(prev, 2, forged, key=KEY), anchor=False)
    _refused(recon, path, engine)


def test_restored_older_snapshot_is_refused(recon, tmp_path):
    path = tmp_path / "policy.sqlite3"
    snapshot = tmp_path / "snapshot.sqlite3"
    _admit(path, _request(1), _unknown)
    engine = Engine(recon)
    reconciler = _reconciler(recon, path, engine)
    reconciler.reconcile()
    _admit(path, _request(2), _applied)
    with sqlite3.connect(path) as src, sqlite3.connect(snapshot) as dst:
        src.backup(dst)
    reconciler.reconcile()
    with sqlite3.connect(snapshot) as src, sqlite3.connect(path) as dst:
        src.backup(dst)  # Whole database rolled back to the older consistent copy.
    assert len(_rows(path)) == 1
    _refused(recon, path, engine)
    with pytest.raises(recon.ReconciliationRefused, match="journal_tampered"):
        reconciler.reconcile()


def test_rolled_back_run_does_not_advance_the_anchor(recon, tmp_path):
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1), _applied)
    _admit(path, _request(2), _applied)
    engine = Engine(recon)
    reconciler = _reconciler(recon, path, engine)
    reconciler.reconcile(("request-1",))
    anchor = _anchor(path)
    head, advances = anchor.head, anchor.advances
    real_insert = reconciler._insert

    def failing_insert(*args):
        real_insert(*args)
        raise sqlite3.OperationalError("simulated disk I/O error mid-run")

    reconciler._insert = failing_insert
    with pytest.raises(sqlite3.OperationalError, match="mid-run"):
        reconciler.reconcile()
    assert (anchor.head, anchor.advances) == (head, advances) and len(_rows(path)) == 1
    reconciler._insert = real_insert
    reconciler.reconcile()
    assert (anchor.head.sequence, anchor.head.mac) == _head(path) and _head(path)[0] == 2


def test_anchor_advanced_then_commit_lost_blocks_until_reset(recon, tmp_path):
    """A crash after the anchor write and before COMMIT: the anchor is ahead, every later run refuses."""
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1), _unknown)
    engine = Engine(recon)
    _reconciler(recon, path, engine).reconcile()
    _admit(path, _request(2), _applied)
    anchor = _anchor(path)
    real_advance = anchor.advance_head

    def advance_then_crash(expected, new):
        assert real_advance(expected, new) is True
        raise ConnectionError("lost before COMMIT")

    anchor.advance_head = advance_then_crash
    with pytest.raises(recon.ReconciliationRefused, match="anchor_unavailable"):
        _reconciler(recon, path, engine).reconcile()
    assert len(_rows(path)) == 1 and anchor.head.sequence == 2
    anchor.advance_head = real_advance
    _refused(recon, path, engine)
    _refused(recon, path, engine)  # Still blocked: no reset step exists yet (TODO, needs a plan row).


def test_missing_anchor_for_a_non_empty_journal_is_refused(recon, tmp_path):
    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    _anchor(path).head = None
    _refused(recon, path, engine)


@pytest.mark.parametrize("change", ["mac", "sequence_back", "sequence_ahead"])
def test_anchor_disagreeing_with_the_journal_is_refused(recon, tmp_path, change):
    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    sequence, mac = _head(path)
    anchor = _anchor(path)
    if change == "mac":
        anchor.set(sequence, ("0" if mac[0] != "0" else "1") + mac[1:])
    elif change == "sequence_back":
        anchor.set(sequence - 1, _rows(path)[0][8])
    else:
        anchor.set(sequence + 1, mac)
    _refused(recon, path, engine)


@pytest.mark.parametrize("bad", ["tuple", "short_mac", "upper_mac", "zero", "bool"])
def test_malformed_anchor_fails_closed(recon, tmp_path, bad):
    from change_engine.guarded_apply.journal_head_anchor import JournalHead

    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    sequence, mac = _head(path)
    _anchor(path).head = {
        "tuple": (sequence, mac), "short_mac": JournalHead(sequence, mac[:-1]),
        "upper_mac": JournalHead(sequence, mac.upper()), "zero": JournalHead(0, mac),
        "bool": JournalHead(True, mac),
    }[bad]
    _refused(recon, path, engine, "anchor_unavailable")


def test_unreadable_anchor_refuses_before_any_readback(recon, tmp_path):
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1), _unknown)
    engine = Engine(recon)
    _anchor(path).read_error = TimeoutError("audit store down")
    _refused(recon, path, engine, "anchor_unavailable")
    assert engine.calls == []


@pytest.mark.parametrize("failure", ["error", "conflict"])
def test_anchor_write_failure_writes_nothing(recon, tmp_path, failure):
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1), _applied)
    engine = Engine(recon)
    anchor = _anchor(path)
    reconciler = _reconciler(recon, path, engine)
    if failure == "error":
        anchor.advance_error = TimeoutError("audit store down")
    else:
        anchor.advance_head = lambda expected, new: False  # The anchor held something else.
    reason = "anchor_unavailable" if failure == "error" else "journal_tampered"
    with pytest.raises(recon.ReconciliationRefused, match=reason):
        reconciler.reconcile()
    assert _rows(path) == [] and anchor.head is None
    anchor.__dict__.pop("advance_head", None)
    anchor.advance_error = None
    assert _states(reconciler.reconcile()) == {"request-1": ("applied", "recorded", False)}  # Head restored.


def test_no_anchor_store_refuses_to_build(recon, tmp_path):
    from change_engine.guarded_apply.journal_head_anchor import JournalHeadAnchor

    class DuckAnchor:  # Not the port: has the methods, is not a JournalHeadAnchor.
        read_head = JournalHeadAnchor.read_head
        advance_head = JournalHeadAnchor.advance_head

    base = dict(tenant_id="tenant-a", read_engine_state=lambda *a: None, journal_key=KEY, journal_key_id=KEY_ID,
                clock=lambda: NOW, stuck_after={ACTION: timedelta(hours=1)}, handler_deadline=timedelta(minutes=10))
    for extra in ({}, {"head_anchor": None}, {"head_anchor": DuckAnchor()}):
        with pytest.raises(ValueError, match="head anchor"):
            recon.ActionOutcomeReconciler(tmp_path / "policy.sqlite3", **base, **extra)
