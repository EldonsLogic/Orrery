"""ERP-029 external head anchor (design note section 7 item 6), against an in-memory fake store."""
from datetime import timedelta
import logging
import sqlite3
import threading
import time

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
    assert (anchor.head, anchor.pending, anchor.advances) == (head, None, advances) and len(_rows(path)) == 1
    reconciler._insert = real_insert
    reconciler.reconcile()
    assert (anchor.head.sequence, anchor.head.mac) == _head(path) and _head(path)[0] == 2


def _head_of(path):
    from change_engine.guarded_apply.journal_head_anchor import JournalHead

    return JournalHead(*_head(path))


def _settled(path):
    """The anchor's committed head equals the journal head and nothing is pending."""
    anchor = _anchor(path)
    return anchor.pending is None and anchor.head == _head_of(path)


def test_pending_write_stored_but_reply_lost_recovers_on_the_next_run(recon, tmp_path):
    """Eldon's High: the store saved the pending head, then the call timed out. The run refuses and
    writes nothing; the next run finds the journal at the committed head and clears the pending one."""
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1), _unknown)
    engine = Engine(recon)
    _reconciler(recon, path, engine).reconcile()
    committed = _head_of(path)
    _admit(path, _request(2), _applied)
    anchor = _anchor(path)
    real_cas = anchor.compare_and_set

    def store_then_time_out(expected, new):
        assert real_cas(expected, new) is True
        raise TimeoutError("reply lost after the store saved it")

    anchor.compare_and_set = store_then_time_out
    with pytest.raises(recon.ReconciliationRefused, match="anchor_unavailable"):
        _reconciler(recon, path, engine).reconcile()
    assert len(_rows(path)) == 1 and anchor.head == committed and anchor.pending.sequence == 2
    del anchor.compare_and_set
    assert _states(_reconciler(recon, path, engine).reconcile())["request-2"] == ("applied", "recorded", False)
    assert len(_rows(path)) == 2 and _settled(path)


class _ObservedConnection(sqlite3.Connection):
    """A real connection that records each failed COMMIT and runs a hook after it."""

    failures: list = []
    after_failure = None

    def execute(self, sql, *args):
        try:
            return super().execute(sql, *args)
        except sqlite3.OperationalError as error:
            if sql == "COMMIT":
                type(self).failures.append(error.sqlite_errorname)
                if type(self).after_failure is not None:
                    type(self).after_failure()
            raise


@pytest.fixture
def held_reader(recon, tmp_path, monkeypatch):
    """A real plain reader holding its shared lock on the journal database, so COMMIT gets SQLITE_BUSY."""
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1), _unknown)
    engine = Engine(recon)
    _reconciler(recon, path, engine).reconcile()
    _admit(path, _request(2), _applied)
    monkeypatch.setattr(recon, "DB_BUSY_TIMEOUT_SECONDS", 0.2)
    real_connect = sqlite3.connect
    _ObservedConnection.failures, _ObservedConnection.after_failure = [], None
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real_connect(*a, factory=_ObservedConnection, **k))
    reconciler = _reconciler(recon, path, engine)  # Built first: setup also needs the lock.
    reader = real_connect(path)
    reader.execute("BEGIN")
    reader.execute("SELECT * FROM action_policy_audit").fetchall()  # A slow report or a backup.
    yield path, engine, reader, reconciler
    reader.close()


def test_real_busy_commit_is_a_named_refusal_and_the_next_run_recovers(recon, held_reader, monkeypatch):
    """M1 with a real failed COMMIT: every attempt is refused by SQLite, nothing is written, the
    refusal is named, and once the reader closes a fresh run clears the pending head and proceeds."""
    path, engine, reader, reconciler = held_reader
    monkeypatch.setattr(recon, "_COMMIT_ATTEMPTS", 2)
    committed = _head_of(path)
    with pytest.raises(recon.ReconciliationRefused, match="journal_commit_failed"):
        reconciler.reconcile()
    assert _ObservedConnection.failures == ["SQLITE_BUSY", "SQLITE_BUSY"]
    anchor = _anchor(path)
    assert len(_rows(path)) == 1 and anchor.head == committed and anchor.pending.sequence == 2
    reader.rollback()
    assert _states(_reconciler(recon, path, engine).reconcile())["request-2"] == ("applied", "recorded", False)
    assert len(_rows(path)) == 2 and _settled(path)
    assert _states(reconciler.reconcile())["request-2"] == ("applied", "recorded", False)  # The first instance too.


def test_busy_commit_is_retried_and_commits_the_same_rows(recon, held_reader):
    path, engine, reader, reconciler = held_reader
    _ObservedConnection.after_failure = reader.rollback  # The report finishes during the wait.
    assert _states(reconciler.reconcile())["request-2"] == ("applied", "recorded", False)
    assert _ObservedConnection.failures == ["SQLITE_BUSY"]
    assert len(_rows(path)) == 2 and _settled(path)


@pytest.mark.parametrize("failure", ["error", "stored_then_lost"])
def test_promote_failure_after_commit_returns_results_and_the_next_run_rolls_forward(
    recon, tmp_path, failure, caplog
):
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1), _unknown)
    engine = Engine(recon)
    _reconciler(recon, path, engine).reconcile()
    committed = _head_of(path)
    _admit(path, _request(2), _applied)
    anchor = _anchor(path)
    real_cas = anchor.compare_and_set

    def failing_promote(expected, new):
        if expected.pending is None or new.pending is not None:
            return real_cas(expected, new)
        if failure == "stored_then_lost":
            assert real_cas(expected, new) is True
        # The store's error text holds both MACs, so the log must not carry it.
        raise ConnectionError(f"store went away after COMMIT {expected.committed!r} {expected.pending!r}")

    anchor.compare_and_set = failing_promote
    reconciler = _reconciler(recon, path, engine)
    with caplog.at_level(logging.WARNING, logger=recon.__name__):
        assert _states(reconciler.reconcile())["request-2"] == ("applied", "recorded", False)  # Rows are durable.
    assert len(_rows(path)) == 2
    _assert_one_promote_warning(recon, caplog, "anchor_unavailable", path)
    if failure == "error":
        assert anchor.head == committed and anchor.pending == _head_of(path)
    del anchor.compare_and_set
    _reconciler(recon, path, engine).reconcile()  # A fresh instance rolls forward.
    assert _settled(path)
    reconciler.reconcile()


def _assert_one_promote_warning(recon, caplog, reason, path):
    """One WARNING naming the reason and both sequences; no MAC, no traceback (store text could hold one)."""
    records = [r for r in caplog.records if r.name == recon.__name__]
    assert [r.levelno for r in records] == [logging.WARNING]
    message = records[0].getMessage()
    assert reason in message and "pending sequence 2" in message and "committed sequence 1" in message
    assert records[0].exc_info is None and records[0].exc_text is None
    for row in _rows(path):
        assert row[-1] not in caplog.text  # Neither the committed nor the new head's MAC.


def test_promote_lost_race_after_commit_is_logged_and_the_next_run_rolls_forward(recon, tmp_path, caplog):
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1), _unknown)
    engine = Engine(recon)
    _reconciler(recon, path, engine).reconcile()
    _admit(path, _request(2), _applied)
    anchor = _anchor(path)
    real_cas = anchor.compare_and_set

    def losing_promote(expected, new):
        if expected.pending is None or new.pending is not None:
            return real_cas(expected, new)
        return False  # Another writer moved the anchor first; nothing stored.

    anchor.compare_and_set = losing_promote
    reconciler = _reconciler(recon, path, engine)
    with caplog.at_level(logging.WARNING, logger=recon.__name__):
        assert _states(reconciler.reconcile())["request-2"] == ("applied", "recorded", False)
    _assert_one_promote_warning(recon, caplog, "anchor_conflict", path)
    del anchor.compare_and_set
    _reconciler(recon, path, engine).reconcile()
    assert _settled(path)


def test_successful_promote_logs_nothing(recon, tmp_path, caplog):
    path = tmp_path / "policy.sqlite3"
    with caplog.at_level(logging.DEBUG, logger=recon.__name__):
        _two_runs(recon, path)
    assert _settled(path)
    assert [r for r in caplog.records if r.name == recon.__name__] == []


@pytest.mark.parametrize("case", ["head_rewritten", "journal_behind_both", "journal_past_pending"])
def test_pending_matching_neither_journal_head_is_refused(recon, tmp_path, case):
    from change_engine.guarded_apply.journal_head_anchor import JournalHead

    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    first, second = _rows(path)[0], _rows(path)[1]
    anchor = _anchor(path)
    other = ("0" if second[8][0] != "0" else "1") + second[8][1:]
    if case == "head_rewritten":  # Journal at 2; anchor says 1 committed, a different 2 pending.
        anchor.head, anchor.pending = JournalHead(1, first[8]), JournalHead(2, other)
    elif case == "journal_behind_both":  # Journal cut to 1; anchor says 2 committed, 3 pending.
        anchor.head, anchor.pending = JournalHead(2, second[8]), JournalHead(3, other)
        _drop_triggers(path)
        with sqlite3.connect(path) as db:
            db.execute("DELETE FROM action_outcome_reconciliation WHERE sequence = 2")
    else:  # Journal at 2; anchor says 0 committed, 1 pending.
        anchor.head, anchor.pending = None, JournalHead(1, first[8])
    _refused(recon, path, engine)
    assert anchor.pending is not None  # Nothing resolved.


def test_residual_journal_cut_back_while_pending_is_accepted(recon, tmp_path):
    """Stated residual of the two-phase rule: with a promote outstanding, a journal cut back to the
    committed head looks exactly like a failed COMMIT, so one run's entries drop without detection."""
    from change_engine.guarded_apply.journal_head_anchor import JournalHead

    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    first, second = _rows(path)[0], _rows(path)[1]
    anchor = _anchor(path)
    anchor.head, anchor.pending = JournalHead(1, first[8]), JournalHead(2, second[8])  # Promote lost.
    _drop_triggers(path)
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM action_outcome_reconciliation WHERE sequence = 2")
    _reconciler(recon, path, engine).reconcile()
    assert anchor.pending is None


def test_precheck_lock_keeps_a_second_run_from_clearing_a_live_pending_head(recon, tmp_path):
    """L3: run 1 pauses between its pending write and its COMMIT. Run 2 must wait for the write lock;
    without it run 2 would clear run 1's pending head and both would end in a false journal_tampered."""
    path = tmp_path / "policy.sqlite3"
    _admit(path, _request(1), _applied)
    engine = Engine(recon)
    anchor = _anchor(path)
    real_cas = anchor.compare_and_set
    paused, release = threading.Event(), threading.Event()

    def pause_once(expected, new):
        stored = real_cas(expected, new)
        if new.pending is not None and not paused.is_set():
            paused.set()
            release.wait(5)
        return stored

    anchor.compare_and_set = pause_once
    errors = []
    reconcilers = [_reconciler(recon, path, engine) for _ in range(2)]  # Built first: setup also takes the lock.

    def run(reconciler):
        try:
            reconciler.reconcile()
        except Exception as error:
            errors.append(error)

    first = threading.Thread(target=run, args=(reconcilers[0],))
    first.start()
    assert paused.wait(5)
    second = threading.Thread(target=run, args=(reconcilers[1],))
    second.start()
    second.join(0.5)
    assert second.is_alive()  # Waiting on the write lock, not reading the anchor.
    release.set()
    first.join(10)
    second.join(10)
    assert errors == [] and len(_rows(path)) == 1 and _settled(path)
    _reconciler(recon, path, engine).reconcile()


def test_store_call_limit_is_shorter_than_the_database_wait(recon):
    from change_engine.guarded_apply.journal_head_anchor import MAX_STORE_CALL_SECONDS

    assert 0 < MAX_STORE_CALL_SECONDS < recon.DB_BUSY_TIMEOUT_SECONDS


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


@pytest.mark.parametrize("bad", ["tuple", "short_mac", "upper_mac", "zero", "bool", "none_record", "bare_head",
                                 "pending_not_ahead", "pending_malformed"])
def test_malformed_anchor_fails_closed(recon, tmp_path, bad):
    from change_engine.guarded_apply.journal_head_anchor import JournalHead

    path = tmp_path / "policy.sqlite3"
    engine = _two_runs(recon, path)
    sequence, mac = _head(path)
    anchor = _anchor(path)
    if bad == "none_record":  # "Never written" must be AnchorState(None, None), not None.
        anchor.read_anchor = lambda: None
    elif bad == "bare_head":
        anchor.read_anchor = lambda: JournalHead(sequence, mac)
    elif bad == "pending_not_ahead":
        anchor.pending = JournalHead(sequence, mac)
    elif bad == "pending_malformed":
        anchor.pending = JournalHead(sequence + 1, mac.upper())
    else:
        anchor.head = {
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
        anchor.write_error = TimeoutError("audit store down")
    else:
        anchor.compare_and_set = lambda expected, new: False  # The anchor held something else.
    reason = "anchor_unavailable" if failure == "error" else "journal_tampered"
    with pytest.raises(recon.ReconciliationRefused, match=reason):
        reconciler.reconcile()
    assert _rows(path) == [] and anchor.head is None and anchor.pending is None
    anchor.__dict__.pop("compare_and_set", None)
    anchor.write_error = None
    assert _states(reconciler.reconcile()) == {"request-1": ("applied", "recorded", False)}  # Head restored.


def test_no_anchor_store_refuses_to_build(recon, tmp_path):
    from change_engine.guarded_apply.journal_head_anchor import JournalHeadAnchor

    class DuckAnchor:  # Not the port: has the methods, is not a JournalHeadAnchor.
        read_anchor = JournalHeadAnchor.read_anchor
        compare_and_set = JournalHeadAnchor.compare_and_set

    base = dict(tenant_id="tenant-a", read_engine_state=lambda *a: None, journal_key=KEY, journal_key_id=KEY_ID,
                clock=lambda: NOW, stuck_after={ACTION: timedelta(hours=1)}, handler_deadline=timedelta(minutes=10))
    for extra in ({}, {"head_anchor": None}, {"head_anchor": DuckAnchor()}):
        with pytest.raises(ValueError, match="head anchor"):
            recon.ActionOutcomeReconciler(tmp_path / "policy.sqlite3", **base, **extra)
