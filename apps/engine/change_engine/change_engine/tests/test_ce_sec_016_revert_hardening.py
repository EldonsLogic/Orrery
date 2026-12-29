"""CE-SEC-016: change engine revert and the remaining non-DDL writes (found in the #338 review).

  (A) ``delete_property_setter``, ``set_report_disabled`` and ``set_document`` verify the advisory locks before they
      write and before they commit, and a failed delete is never swallowed;
  (B) only an APPLIED deployment can be reverted: a FAILED_CLEAN (or any other) one is refused before any write,
      so its revert can no longer delete the live property setter;
  (C) the revert answers with a stable reason code, never raw exception text, also when a lost lock raises
      ``SessionDiscardedError`` mid-revert;
  (D) the revert commits a hold before its first write: a partial or failed revert stays held, and a later revert
      is refused with ``recovery_hold``.

CE-SEC-021 slice 1 (class L): the deploy path's final outcome is read back before its commit too, so a result that was
not saved is never reported as applied.

Reuses the CE-SEC-008 transactional database double. Synthetic data only.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from types import SimpleNamespace

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from change_engine.api import endpoints  # noqa: E402
from change_engine.api.endpoints import FrappeDeploymentAdapter  # noqa: E402
from change_engine.guarded_apply.rollback_engine import execute_rollback  # noqa: E402
from change_engine.guarded_apply.schema_reconciler import (  # noqa: E402
    SessionDiscardedError,
    hold_failed_finalization,
    make_bounded_lock_key,
)
from change_engine.tests.test_ce_sec_008_deploy_path_durability import _Bench, _DbDown  # noqa: E402
from change_engine.tests.test_ce_sec_008_review_fixes import ADMIN, SECRET, XYZ, XYZ_STMT, _entry_points  # noqa: E402

DELETE_PS = "DELETE FROM `TABPROPERTY SETTER`"


def _sink_writes(bench, on_write=None):
    """Every write the three adapter methods send to Frappe, in order; ``on_write`` runs after each one."""
    writes = []

    def record(item):
        writes.append(item)
        if on_write:
            on_write(item)

    real_sql = bench.db.sql

    def sql(query, values=None, as_dict=False):
        if " ".join(query.upper().split()).startswith(DELETE_PS):
            bench.db._maybe_fail(" ".join(query.upper().split()))
            record(("delete", values))
            return ()
        return real_sql(query, values, as_dict)

    bench.db.sql = sql
    bench.db.set_value = lambda *a, **k: record(("set_value", a))
    bench.db.exists = lambda *a, **k: False
    bench.module.get_doc = lambda args, *rest: SimpleNamespace(
        insert=lambda **kw: record(("insert", args.get("doctype") if isinstance(args, dict) else args)),
        save=lambda **kw: record(("save", args)), update=lambda *a, **k: None, as_dict=dict)  # slice 5 A: read back
    return writes


CALLS = {
    "delete_property_setter": lambda a: a.delete_property_setter("Item", "note", "label"),
    "set_report_disabled": lambda a: a.set_report_disabled("rp", 1),
    "set_document": lambda a: a.set_document("Note", "n-1", {"title": "t"}),
}


# ===========================================================================================
class TestAThreeWritesNeedTheLocks(unittest.TestCase):
    def test_a_write_after_the_lock_is_gone_is_refused_before_it_is_sent(self):
        for name, call in CALLS.items():
            with self.subTest(method=name):
                bench = _Bench()
                writes = _sink_writes(bench)
                adapter = bench.new_adapter()
                adapter._held_locks.add("ce:lost")  # taken once; the server no longer has it for this session
                commits = bench.db.commits
                with self.assertRaises(SessionDiscardedError):
                    call(adapter)
                self.assertEqual(writes, [], "nothing reached Frappe")
                self.assertEqual(bench.db.commits, commits)

    def test_a_lock_lost_during_the_write_is_never_committed(self):
        for name, call in CALLS.items():
            with self.subTest(method=name):
                bench = _Bench()
                writes = _sink_writes(bench, on_write=lambda _i, bench=bench: bench.db.locks.clear())
                adapter = bench.new_adapter()
                bench.db.locks.add("ce:held")
                adapter._held_locks.add("ce:held")
                commits = bench.db.commits
                with self.assertRaises(SessionDiscardedError):
                    call(adapter)
                self.assertTrue(writes, "the write was sent")
                self.assertEqual(bench.db.commits, commits, "but never committed")
                self.assertTrue(bench.db.closed, "and the session was discarded")

    def test_a_write_on_a_discarded_session_is_refused(self):
        for name, call in CALLS.items():
            with self.subTest(method=name):
                bench = _Bench()
                writes = _sink_writes(bench)
                adapter = bench.new_adapter()
                adapter.mark_session_unusable()
                with self.assertRaises(SessionDiscardedError):
                    call(adapter)
                self.assertEqual(writes, [])

    def test_a_write_while_the_locks_are_held_goes_through(self):
        for name, call in CALLS.items():
            with self.subTest(method=name):
                bench = _Bench()
                writes = _sink_writes(bench)
                adapter = bench.new_adapter()
                bench.db.locks.add("ce:held")
                adapter._held_locks.add("ce:held")
                commits = bench.db.commits
                call(adapter)
                self.assertTrue(writes)
                self.assertEqual(bench.db.commits, commits + 1)
                self.assertFalse(bench.db.closed)

    def test_a_failed_delete_is_raised_never_swallowed(self):
        bench = _Bench()
        _sink_writes(bench)
        adapter = bench.new_adapter()
        bench.db.fail(DELETE_PS, _DbDown(SECRET))
        commits = bench.db.commits
        with self.assertRaises(_DbDown):
            adapter.delete_property_setter("Item", "note", "label")
        self.assertEqual(bench.db.commits, commits, "a delete that failed is not reported as done")


# ===========================================================================================
def _memory_record(status, **over):
    rec = {"deployment_id": "dep_ps", "idempotency_key": "key-ps", "payload_hash": "h", "site_id": "site-a",
           "doctype": "Item", "fieldname": "note", "status": status, "deployment_type": "property_setter",
           "property_name": "label", "outcome": {"status": status, "property_name": "label"}}
    rec.update(over)
    return rec


class TestBOnlyAnAppliedDeploymentIsReverted(unittest.TestCase):
    def _adapter_with(self, status):
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        adapter.audit_journal["dep_ps"] = _memory_record(status)
        # the live property setter some earlier, unrelated change made: a revert must never delete it
        adapter.property_setters[("Item", "note", "label")] = {"value": "Customer note", "property_type": "Data"}
        return adapter

    def test_a_failed_clean_deployment_is_not_reverted_and_the_live_setter_stays(self):
        for status in ("FAILED_CLEAN", "REJECTED", "REVISION_CONFLICT", "COMPLETED", ""):
            with self.subTest(status=status):
                adapter = self._adapter_with(status)
                out = execute_rollback("dep_ps", caller_roles=ADMIN, db=adapter)
                self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "not_revertible"), out)
                self.assertFalse(out["success"])
                self.assertIn(("Item", "note", "label"), adapter.property_setters, "the live setter is untouched")
                self.assertEqual(adapter.audit_journal["dep_ps"]["status"], status, "the record is unchanged")

    def test_an_applied_deployment_is_still_reverted(self):
        adapter = self._adapter_with("APPLIED")
        out = execute_rollback("dep_ps", caller_roles=ADMIN, db=adapter)
        self.assertEqual(out["status"], "ROLLED_BACK", out)
        self.assertEqual(adapter.audit_journal["dep_ps"]["status"], "ROLLED_BACK")

    def test_a_failed_clean_record_on_the_live_path_sends_no_write(self):
        bench, adapter = _applied()
        bench.db.committed["dep_1"]["status"] = "FAILED_CLEAN"
        before = len(bench.db.sql_log)
        calls = []
        bench.module.make_property_setter = lambda *a, **k: calls.append(a or k)
        out = _revert(adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "not_revertible"), out)
        self.assertEqual(calls, [])
        self.assertEqual(_writes(bench, before), [])
        self.assertEqual(bench.db.committed["dep_1"]["status"], "FAILED_CLEAN")
        self.assertEqual(bench.db.locks, set())


# ===========================================================================================
def _applied():
    """A custom field deployed on the live double; its revert is the two-write soft quarantine."""
    bench = _Bench()
    adapter = bench.new_adapter()
    bench.module.make_property_setter = lambda *a, **k: None
    out = bench.deploy(adapter)
    assert out["status"] == "APPLIED", out
    return bench, adapter


def _revert(adapter):
    return endpoints.revert_configuration_change(deployment_id="dep_1", adapter=adapter, user_roles=ADMIN)


def _writes(bench, since):
    return [q for q in bench.db.sql_log[since:] if q.strip().upper().startswith(("UPDATE", "DELETE", "INSERT"))]


def _stored(bench):
    row = bench.db.committed["dep_1"]
    return row["status"], json.loads(row["outcome_json"] or "{}")


def _nth_setter(bench, n, action):
    """``make_property_setter`` that runs ``action`` on its ``n``-th call (1-based) instead of writing."""
    calls = []

    def make(*a, **k):
        calls.append(a or k)
        if len(calls) == n:
            action()

    bench.module.make_property_setter = make
    return calls


def _raise(exc):
    raise exc


class TestCStableReasonCodes(unittest.TestCase):
    def test_a_lock_lost_mid_revert_answers_with_a_code_not_the_exception(self):
        bench, adapter = _applied()
        _nth_setter(bench, 1, bench.db.locks.clear)  # the connection is replaced while the first write runs
        out = _revert(adapter)
        self.assertIsInstance(out, dict)
        self.assertEqual((out["status"], out["reason_code"]), ("RECOVERY_REQUIRED", "session_discarded"), out)
        self.assertFalse(out["success"])
        self.assertNotIn("advisory lock", json.dumps(out))

    def test_an_unexpected_error_mid_revert_never_reaches_the_response(self):
        bench, adapter = _applied()
        _nth_setter(bench, 1, lambda: _raise(_DbDown(SECRET)))
        out = _revert(adapter)
        # BPL-033 slice F (#979 M1): the first write wrote nothing (its target reads back as before), so the hold is
        # given back; the error still never reaches the answer or the row.
        self.assertEqual((out["status"], out["reason_code"]), ("FAILED_CLEAN", "revert_failed_clean"), out)
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertNotIn("SECRET", bench.db.committed["dep_1"]["outcome_json"])

    def test_an_unexpected_error_before_any_write_is_a_stable_refusal(self):
        bench, adapter = _applied()
        adapter.acquire_advisory_lock = lambda *a, **k: (_ for _ in ()).throw(_DbDown(SECRET))
        out = _revert(adapter)
        self.assertEqual(out["status"], "REJECTED", out)
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")

    def test_a_record_read_that_raises_under_the_lock_is_a_stable_refusal(self):
        bench, adapter = _applied()
        real = adapter.get_deployment_record
        reads = []

        def second_read_raises(dep):
            reads.append(dep)
            if len(reads) == 2:
                raise RuntimeError(SECRET)
            return real(dep)

        adapter.get_deployment_record = second_read_raises
        out = _revert(adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertEqual(bench.db.locks, set(), "the lock is released")


    def test_a_permission_refusal_asked_to_be_raised_is_still_raised(self):
        bench, adapter = _applied()
        with self.assertRaises(PermissionError):
            endpoints.revert_configuration_change(deployment_id="dep_1", adapter=adapter, user_roles=["Guest"],
                                                  raise_on_unauthorized=True)
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")


# ===========================================================================================
class TestDAPartialRevertIsHeld(unittest.TestCase):
    def test_a_hold_is_committed_before_the_first_revert_write(self):
        bench, adapter = _applied()
        seen = []
        _nth_setter(bench, 1, lambda: seen.append(_stored(bench)[0]))
        out = _revert(adapter)
        self.assertEqual(out["status"], "QUARANTINED", out)
        self.assertEqual(seen, ["RECOVERY_REQUIRED"], "the hold is durable before anything is reverted")
        self.assertEqual(_stored(bench)[0], "QUARANTINED", "and a finished revert replaces it")

    def test_a_lock_lost_between_the_two_writes_leaves_the_deployment_held(self):
        bench, adapter = _applied()
        calls = _nth_setter(bench, 2, bench.db.locks.clear)  # the first write commits, the second loses the lock
        out = _revert(adapter)
        self.assertEqual(out["status"], "RECOVERY_REQUIRED", out)
        self.assertEqual(len(calls), 2)
        status, outcome = _stored(bench)
        self.assertEqual(status, "RECOVERY_REQUIRED", "the hold written before the first write stays")
        self.assertEqual(outcome.get("reason_code"), "revert_in_progress")

        again = _revert(bench.new_adapter())  # a later revert, in a new process
        self.assertEqual((again["status"], again["reason_code"]), ("REJECTED", "recovery_hold"), again)
        self.assertEqual(_stored(bench)[0], "RECOVERY_REQUIRED")

    def test_a_failed_second_write_on_a_usable_session_is_held_with_its_code(self):
        bench, adapter = _applied()
        _nth_setter(bench, 2, lambda: _raise(_DbDown(SECRET)))
        out = _revert(adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("RECOVERY_REQUIRED", "revert_failed"), out)
        status, outcome = _stored(bench)
        self.assertEqual((status, outcome.get("reason_code")), ("RECOVERY_REQUIRED", "revert_failed"))
        self.assertEqual(outcome.get("held_from_status"), "APPLIED")
        again = _revert(bench.new_adapter())
        self.assertEqual(again["reason_code"], "recovery_hold", again)

    def test_a_final_outcome_that_cannot_be_recorded_leaves_the_deployment_held(self):
        bench, adapter = _applied()
        real = adapter.persist_guarded_outcome
        persisted = []

        def second_fails(dep, record):
            persisted.append(record["outcome"]["status"])
            if len(persisted) == 2:
                raise _DbDown(SECRET)
            return real(dep, record)

        adapter.persist_guarded_outcome = second_fails
        out = _revert(adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("RECOVERY_REQUIRED", "finalization_failed"), out)
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertEqual(_stored(bench)[0], "RECOVERY_REQUIRED")

    def test_a_hold_that_cannot_be_recorded_reverts_nothing(self):
        bench, adapter = _applied()
        calls = _nth_setter(bench, 99, lambda: None)
        adapter.persist_guarded_outcome = lambda *a, **k: _raise(_DbDown(SECRET))
        out = _revert(adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertEqual(calls, [], "no revert write was sent")
        self.assertEqual(_stored(bench)[0], "APPLIED")

    def test_a_hold_after_the_lock_is_gone_is_never_written(self):
        bench, adapter = _applied()
        calls = _nth_setter(bench, 99, lambda: None)
        real = adapter.begin_fresh_read_view
        views = []

        def lose_lock_after_locked_view():
            real()
            views.append(1)
            if len(views) == 2:  # the view taken under the lock: the lock is lost right after it
                bench.db.locks.clear()

        adapter.begin_fresh_read_view = lose_lock_after_locked_view
        out = _revert(adapter)
        self.assertEqual(out["status"], "REJECTED", out)
        self.assertEqual(calls, [])
        self.assertEqual(_stored(bench)[0], "APPLIED", "no hold was written without the lock")

    def test_the_stored_hold_never_says_success(self):
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        adapter.audit_journal["dep_ps"] = _memory_record("APPLIED", outcome={"status": "APPLIED", "success": True,
                                                                             "property_name": "label"})
        adapter.delete_property_setter = lambda *a, **k: _raise(_DbDown(SECRET))
        # BPL-033 slice F (#979 M1): the target cannot be read back, so nothing proves the write wrote nothing: held.
        adapter.read_apply_target = lambda *a, **k: _raise(_DbDown(SECRET))
        out = execute_rollback("dep_ps", caller_roles=ADMIN, db=adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("RECOVERY_REQUIRED", "revert_failed"), out)
        stored = adapter.audit_journal["dep_ps"]
        self.assertEqual(stored["status"], "RECOVERY_REQUIRED")
        self.assertIs(stored["outcome"]["success"], False)
        self.assertEqual(stored["outcome"]["property_name"], "label", "the held row still says what it was")

    def test_an_adapter_without_a_guarded_outcome_write_is_refused(self):
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        adapter.audit_journal["dep_ps"] = _memory_record("APPLIED")
        adapter.persist_guarded_outcome = None
        out = execute_rollback("dep_ps", caller_roles=ADMIN, db=adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
        self.assertEqual(adapter.audit_journal["dep_ps"]["status"], "APPLIED")


# ===========================================================================================
# Review round 1 (Codex review of f41ab076): the four findings, each with a test that failed first.
def _hold_another_deployment_on_the_target(bench):
    """A second deployment of the same site and DocType whose revert stopped part way: the target is held."""
    row = dict(bench.db.committed["dep_1"])
    row.update(name="dep_2", deployment_id="dep_2", idempotency_key="key-2", status="RECOVERY_REQUIRED")
    bench.db.committed["dep_2"] = row


class TestEHeldTargetBlocksEveryRevert(unittest.TestCase):
    def test_a_held_deployment_on_the_same_target_blocks_the_revert_of_another(self):
        bench, adapter = _applied()
        _hold_another_deployment_on_the_target(bench)
        calls = _nth_setter(bench, 99, lambda: None)
        before = len(bench.db.sql_log)
        out = _revert(adapter)
        self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                         ("REJECTED", "TARGET_IN_RECOVERY_REQUIRED", "recovery_hold"), out)
        self.assertEqual(calls, [], "no revert write reached the held target")
        self.assertEqual(_writes(bench, before), [], "and no hold was written")
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")
        self.assertEqual(bench.db.locks, set())

    def test_a_recovery_lookup_that_fails_blocks_the_revert(self):
        bench, adapter = _applied()
        calls = _nth_setter(bench, 99, lambda: None)
        bench.db.fail("SELECT COUNT(*)", _DbDown(SECRET))
        out = _revert(adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertEqual(calls, [])
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")

    def test_an_adapter_without_the_recovery_lookup_is_refused(self):
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        adapter.audit_journal["dep_ps"] = _memory_record("APPLIED")
        adapter.is_target_in_recovery_required = None
        out = execute_rollback("dep_ps", caller_roles=ADMIN, db=adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
        self.assertEqual(adapter.audit_journal["dep_ps"]["status"], "APPLIED")


class TestFAFailedHoldUpdateIsSettled(unittest.TestCase):
    def _revert_with_failing_hold_update(self, on_commit_failure=None):
        """The second revert write fails; the UPDATE of the hold that follows is sent but its commit fails."""
        bench, adapter = _applied()

        def commit_fails():
            if on_commit_failure:
                on_commit_failure(bench)
            raise _DbDown(SECRET)

        def second_write_fails():
            bench.db.commit = commit_fails
            raise _DbDown(SECRET)

        _nth_setter(bench, 2, second_write_fails)
        pending_at_release = []
        real_release = adapter.release_advisory_lock

        def release(key):
            pending_at_release.append(bench.db.transaction_writes)
            return real_release(key)

        adapter.release_advisory_lock = release
        return bench, _revert(adapter), pending_at_release

    def test_a_hold_update_whose_commit_fails_is_rolled_back_before_the_lock_is_released(self):
        bench, out, pending_at_release = self._revert_with_failing_hold_update()
        self.assertEqual(out["status"], "RECOVERY_REQUIRED", out)
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertTrue(pending_at_release)
        self.assertEqual(set(pending_at_release), {0}, "no write is left pending when the lock is released")
        status, outcome = _stored(bench)
        self.assertEqual((status, outcome.get("reason_code")), ("RECOVERY_REQUIRED", "revert_in_progress"))

    def test_a_hold_update_that_cannot_be_rolled_back_discards_the_session(self):
        bench, out, _ = self._revert_with_failing_hold_update(
            on_commit_failure=lambda b: setattr(b.db, "rollback_error", _DbDown(SECRET)))
        self.assertEqual((out["status"], out["reason_code"]), ("RECOVERY_REQUIRED", "session_discarded"), out)
        self.assertTrue(bench.db.closed, "a session whose rollback failed is discarded")
        self.assertEqual(bench.db.transaction_writes, 0)
        self.assertEqual(_stored(bench)[0], "RECOVERY_REQUIRED")


class TestGInspectionFailuresAreStableCodes(unittest.TestCase):
    def _assert_stable_refusal(self, out):
        self.assertIsInstance(out, dict)
        self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                         ("REJECTED", "ENGINE_UNAVAILABLE", "engine_unavailable"), out)
        self.assertNotIn("SECRET", json.dumps(out))

    def test_a_first_record_read_that_raises_is_a_stable_refusal_from_the_engine(self):
        bench, adapter = _applied()
        adapter.get_deployment_record = lambda dep: _raise(RuntimeError(SECRET))
        self._assert_stable_refusal(execute_rollback("dep_1", caller_roles=ADMIN, db=adapter))
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")

    def test_a_locked_record_read_that_raises_is_a_stable_refusal_from_the_engine(self):
        bench, adapter = _applied()
        real = adapter.get_deployment_record
        reads = []

        def second_read_raises(dep):
            reads.append(dep)
            return _raise(RuntimeError(SECRET)) if len(reads) == 2 else real(dep)

        adapter.get_deployment_record = second_read_raises
        self._assert_stable_refusal(execute_rollback("dep_1", caller_roles=ADMIN, db=adapter))
        self.assertEqual(bench.db.locks, set(), "the lock is released")

    def test_a_record_that_is_not_a_mapping_is_a_stable_refusal_from_the_engine(self):
        bench, adapter = _applied()
        adapter.get_deployment_record = lambda dep: ("SECRET",)
        self._assert_stable_refusal(execute_rollback("dep_1", caller_roles=ADMIN, db=adapter))
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")

    def test_an_unusable_lock_wait_is_a_stable_refusal_from_the_engine(self):
        bench, adapter = _applied()
        self._assert_stable_refusal(execute_rollback("dep_1", caller_roles=ADMIN, db=adapter,
                                                     lock_wait_seconds="SECRET"))
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")

    def test_an_operational_permission_error_is_answered_not_raised(self):
        for ask_to_raise in (False, True):
            with self.subTest(raise_on_unauthorized=ask_to_raise):
                bench, adapter = _applied()
                adapter.get_deployment_record = lambda dep: _raise(PermissionError(SECRET))
                out = endpoints.revert_configuration_change(deployment_id="dep_1", adapter=adapter, user_roles=ADMIN,
                                                            raise_on_unauthorized=ask_to_raise)
                self._assert_stable_refusal(out)


class TestHOnlyTheAdaptersGuardedWritesRevert(unittest.TestCase):
    RECORDS = {
        "property_setter": ({}, ("delete_property_setter", "apply_property_setter")),
        "report": ({"deployment_type": "report", "property_name": None, "report_name": "rp",
                    "outcome": {"status": "APPLIED"}}, ("set_report_disabled", "apply_report")),
        "workflow": ({"deployment_type": "workflow", "property_name": None, "workflow_name": "wf",
                      "outcome": {"status": "APPLIED"}}, ("set_workflow_active",)),
        "custom_field": ({"deployment_type": None, "property_name": None, "outcome": {"status": "APPLIED"}},
                         ("apply_property_setter",)),
    }

    def setUp(self):
        from change_engine.guarded_apply import rollback_engine
        self.engine = rollback_engine
        self.real_frappe = rollback_engine.frappe

    def tearDown(self):
        self.engine.frappe = self.real_frappe

    def test_an_adapter_without_the_guarded_mutator_is_refused_before_any_write(self):
        for kind, (over, mutators) in self.RECORDS.items():
            for missing in mutators:
                with self.subTest(kind=kind, missing=missing):
                    adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
                    adapter.audit_journal["dep_ps"] = _memory_record("APPLIED", **over)
                    adapter.property_setters[("Item", "note", "label")] = {"value": "x", "property_type": "Data"}
                    setattr(adapter, missing, None)
                    out = execute_rollback("dep_ps", caller_roles=ADMIN, db=adapter)
                    self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
                    self.assertEqual(adapter.audit_journal["dep_ps"]["status"], "APPLIED", "no hold, no outcome")
                    self.assertIn(("Item", "note", "label"), adapter.property_setters)

    def test_no_direct_frappe_write_replaces_a_missing_mutator(self):
        sent = []
        self.engine.frappe = SimpleNamespace(
            db=SimpleNamespace(sql=lambda *a, **k: sent.append(("sql", a)),
                               set_value=lambda *a, **k: sent.append(("set_value", a)),
                               commit=lambda: sent.append(("commit",))),
            make_property_setter=lambda *a, **k: sent.append(("make_property_setter", a or k)),
            get_doc=lambda *a, **k: sent.append(("get_doc", a)),
            clear_cache=lambda **k: None,
        )
        for kind, (over, mutators) in self.RECORDS.items():
            with self.subTest(kind=kind):
                adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
                adapter.audit_journal["dep_ps"] = _memory_record("APPLIED", **over)
                for name in mutators:
                    setattr(adapter, name, None)
                out = execute_rollback("dep_ps", caller_roles=ADMIN, db=adapter)
                self.assertEqual(out["status"], "REJECTED", out)
                self.assertEqual(sent, [], "nothing went around the adapter")



# ===========================================================================================
HOST = "t-alpha.localhost"  # the tenant site's host name: the legacy (pre single-identity) spelling of t_alpha
TENANT = "t_alpha"


def _on_tenant_site(record_site, hold_site=None):
    """dep_1 APPLIED on the tenant site, its row under ``record_site``; with ``hold_site`` a second deployment of
    the same DocType is held under that spelling. Returns the bench, the adapter and the lock keys it asks for."""
    bench, adapter = _applied()
    bench.module.local = SimpleNamespace(site=HOST)
    bench.db.committed["dep_1"]["site_id"] = record_site
    if hold_site is not None:
        _hold_another_deployment_on_the_target(bench)
        bench.db.committed["dep_2"]["site_id"] = hold_site
    keys = []
    real_acquire = adapter.acquire_advisory_lock

    def acquire(key, **kw):
        keys.append(key)
        return real_acquire(key, **kw)

    adapter.acquire_advisory_lock = acquire
    return bench, adapter, keys


class TestILegacySiteSpellingUsesTheCanonicalScope(unittest.TestCase):
    """CE-SEC-016 review round 2: a row recorded under the host name is reverted under the tenant id's lock and
    hold scope, the one every current operation uses; the locked reread still checks the recorded spelling."""

    def test_a_hold_under_either_spelling_blocks_a_revert_recorded_under_either_spelling(self):
        for record_site in (HOST, TENANT):
            for hold_site in (HOST, TENANT):
                with self.subTest(record=record_site, hold=hold_site):
                    bench, adapter, keys = _on_tenant_site(record_site, hold_site)
                    calls = _nth_setter(bench, 99, lambda: None)
                    before = len(bench.db.sql_log)
                    out = _revert(adapter)
                    self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                                     ("REJECTED", "TARGET_IN_RECOVERY_REQUIRED", "recovery_hold"), out)
                    self.assertEqual(calls, [], "no revert write reached the held target")
                    self.assertEqual(_writes(bench, before), [], "and no hold was written")
                    self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")
                    self.assertEqual(keys, [make_bounded_lock_key(TENANT, "Item")])
                    self.assertEqual(bench.db.locks, set())

    def test_an_unheld_revert_recorded_under_either_spelling_takes_the_canonical_lock(self):
        for record_site in (HOST, TENANT):
            with self.subTest(record=record_site):
                bench, adapter, keys = _on_tenant_site(record_site)
                out = _revert(adapter)
                self.assertEqual(out["status"], "QUARANTINED", out)
                self.assertEqual(keys, [make_bounded_lock_key(TENANT, "Item")])
                self.assertEqual(bench.db.committed["dep_1"]["site_id"], record_site, "the row keeps its spelling")
                self.assertEqual(bench.db.locks, set())

    def test_a_locked_reread_under_the_other_spelling_is_refused(self):
        bench, adapter, _keys = _on_tenant_site(HOST)
        real = adapter.get_deployment_record
        reads = []

        def second_read_changed(dep):
            reads.append(dep)
            rec = real(dep)
            return dict(rec, site_id=TENANT) if len(reads) == 2 else rec

        adapter.get_deployment_record = second_read_changed
        calls = _nth_setter(bench, 99, lambda: None)
        out = _revert(adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
        self.assertEqual(calls, [])
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")

    def test_a_site_resolver_that_raises_is_a_stable_refusal_before_any_lock(self):
        bench, adapter, keys = _on_tenant_site(HOST)
        adapter.site_resolver = SimpleNamespace(tenant_of=lambda site: _raise(RuntimeError(SECRET)))
        out = execute_rollback("dep_1", caller_roles=ADMIN, db=adapter)
        self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                         ("REJECTED", "ENGINE_UNAVAILABLE", "engine_unavailable"), out)
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertEqual(keys, [])
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")


class TestJAMalformedRecordIsNeverNotFound(unittest.TestCase):
    def test_an_empty_or_falsey_malformed_record_is_a_stable_refusal(self):
        for bad in ([], (), "", 0, False, {}):
            with self.subTest(record=repr(bad)):
                bench, adapter = _applied()
                adapter.get_deployment_record = lambda dep, bad=bad: bad
                out = execute_rollback("dep_1", caller_roles=ADMIN, db=adapter)
                self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                                 ("REJECTED", "ENGINE_UNAVAILABLE", "engine_unavailable"), out)
                self.assertEqual(bench.db.locks, set())
                self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED")

    def test_a_missing_record_is_still_not_found(self):
        bench, adapter = _applied()
        adapter.get_deployment_record = lambda dep: None
        out = execute_rollback("dep_1", caller_roles=ADMIN, db=adapter)
        self.assertEqual((out["status"], out["disposition"]), ("REJECTED", "DEPLOYMENT_NOT_FOUND"), out)


# ===========================================================================================
# Eldon's review, item 9: the guarded outcome write is read back on the same connection, under the lock, before it
# is committed. An UPDATE that matched no row, or a row that does not say what was written, is never taken as a hold.
def _is_hold_update(q, values):
    return q.startswith("UPDATE") and values and values[0] == "RECOVERY_REQUIRED"


def _is_row_read(q):
    return q.startswith("SELECT") and "WHERE DEPLOYMENT_ID = %S" in q


def _tamper_after_hold_update(bench, *, swallow_update=False, read_back=None, is_update=_is_hold_update):
    """Wraps the double's SQL: ``swallow_update`` models a hold UPDATE that matched no row (nothing is queued);
    ``read_back(rows)`` replaces what the row read right after the hold UPDATE returns. Returns the log of
    ``("update" | "read" | "commit")`` events after the hold UPDATE (the first one ``is_update`` matches) was sent."""
    real_sql, real_commit = bench.db.sql, bench.db.commit
    events = []

    def sql(query, values=None, as_dict=False):
        q = " ".join(query.upper().split())
        if is_update(q, values):
            events.append("update")
            if swallow_update:
                bench.db.sql_log.append(query)
                return ()
        rows = real_sql(query, values, as_dict)
        if events and _is_row_read(q):
            events.append("read")
            if read_back is not None:
                rows = read_back(rows)
        return rows

    def commit():
        if events:
            events.append("commit")
        return real_commit()

    bench.db.sql = sql
    bench.db.commit = commit
    return events


_STATUS = 9  # ``status`` in ``_AUDIT_ROW_COLUMNS``; ``outcome_json`` is the next column


def _with(rows, **changes):
    out = []
    for row in rows:
        row = list(row)
        if "status" in changes:
            row[_STATUS] = changes["status"]
        if "outcome_json" in changes:
            row[_STATUS + 1] = changes["outcome_json"]
        out.append(tuple(row))
    return tuple(out)


class TestKGuardedOutcomeIsReadBack(unittest.TestCase):
    def _assert_hold_not_recorded(self, bench, out, calls, pending_at_release):
        self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                         ("REJECTED", "ENGINE_UNAVAILABLE", "engine_unavailable"), out)
        self.assertIn("hold could not be recorded", out["reason"])
        self.assertEqual(calls, [], "no revert write was sent")
        self.assertEqual(bench.db.committed["dep_1"]["status"], "APPLIED", "no hold was committed")
        self.assertEqual(set(pending_at_release), {0}, "the unverified UPDATE is rolled back before the release")
        self.assertEqual(bench.db.locks, set())

    def _revert_tampered(self, **tamper):
        bench, adapter = _applied()
        calls = _nth_setter(bench, 99, lambda: None)
        events = _tamper_after_hold_update(bench, **tamper)
        pending_at_release = []
        real_release = adapter.release_advisory_lock

        def release(key):
            pending_at_release.append(bench.db.transaction_writes)
            return real_release(key)

        adapter.release_advisory_lock = release
        return bench, _revert(adapter), calls, pending_at_release, events

    def test_a_hold_update_that_matched_no_row_reverts_nothing(self):
        bench, out, calls, pending, events = self._revert_tampered(swallow_update=True)
        self.assertEqual(events[:2], ["update", "read"])
        self._assert_hold_not_recorded(bench, out, calls, pending)

    def test_a_read_back_that_does_not_show_the_hold_reverts_nothing(self):
        stale = json.dumps({"status": "APPLIED", "success": True})
        cases = {
            "status still APPLIED": lambda rows: _with(rows, status="APPLIED"),
            "another outcome under the hold status": lambda rows: _with(rows, outcome_json=stale),
            "no row": lambda rows: (),
            "two rows": lambda rows: rows + rows,
        }
        for name, read_back in cases.items():
            with self.subTest(case=name):
                bench, out, calls, pending, _ = self._revert_tampered(read_back=read_back)
                self._assert_hold_not_recorded(bench, out, calls, pending)

    def test_a_read_back_that_raises_reverts_nothing(self):
        bench, out, calls, pending, _ = self._revert_tampered(read_back=lambda rows: _raise(_DbDown(SECRET)))
        self.assertNotIn("SECRET", json.dumps(out))
        self._assert_hold_not_recorded(bench, out, calls, pending)

    def test_the_hold_is_read_back_before_it_is_committed_and_still_recorded(self):
        bench, adapter = _applied()
        seen = []
        _nth_setter(bench, 1, lambda: seen.append(_stored(bench)))
        events = _tamper_after_hold_update(bench)
        out = _revert(adapter)
        self.assertEqual(out["status"], "QUARANTINED", out)
        self.assertEqual(events[:3], ["update", "read", "commit"], "read back on the open transaction, then commit")
        self.assertEqual(seen[0][0], "RECOVERY_REQUIRED", "the hold is durable before the first revert write")
        self.assertEqual(seen[0][1].get("reason_code"), "revert_in_progress")
        self.assertEqual(_stored(bench)[0], "QUARANTINED", "the final outcome is read back and recorded too")

    def test_an_unknown_deployment_is_refused_on_the_live_path(self):
        bench, adapter = _applied()
        events = _tamper_after_hold_update(bench)
        with self.assertRaises(endpoints.DurableEvidenceError):
            adapter.persist_guarded_outcome("dep_ghost", {"outcome": {"status": "RECOVERY_REQUIRED"}})
        self.assertEqual(events, ["update", "read"], "refused on the read-back, before any commit")
        self.assertIsNone(bench.db.row("dep_ghost"))

    def test_an_unknown_deployment_is_never_inserted_in_memory(self):
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        with self.assertRaises(endpoints.DurableEvidenceError):
            adapter.persist_guarded_outcome("dep_ghost", {"outcome": {"status": "RECOVERY_REQUIRED"}})
        self.assertNotIn("dep_ghost", adapter.audit_journal)

    def test_a_record_gone_before_the_hold_in_memory_reverts_nothing(self):
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        adapter.audit_journal["dep_ps"] = _memory_record("APPLIED")
        real_lookup = adapter.is_target_in_recovery_required
        deletes = []
        adapter.delete_property_setter = lambda *a, **k: deletes.append(a)

        def lookup_then_lose_the_record(site, doctype):
            held = real_lookup(site, doctype)
            del adapter.audit_journal["dep_ps"]
            return held

        adapter.is_target_in_recovery_required = lookup_then_lose_the_record
        out = execute_rollback("dep_ps", caller_roles=ADMIN, db=adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
        self.assertIn("hold could not be recorded", out["reason"])
        self.assertEqual(deletes, [])
        self.assertNotIn("dep_ps", adapter.audit_journal, "no row is invented for it")

    def test_a_known_deployment_in_memory_still_records_the_hold(self):
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        adapter.audit_journal["dep_ps"] = _memory_record("APPLIED")
        adapter.persist_guarded_outcome("dep_ps", {"outcome": {"status": "RECOVERY_REQUIRED", "success": False}})
        self.assertEqual(adapter.audit_journal["dep_ps"]["status"], "RECOVERY_REQUIRED")


# ===========================================================================================
# CE-SEC-021 slice 1 (Eldon's approval of #541): the same read-back for the deploy path's final outcome.
DEPLOYS = {"property_setter": "dep_ps", "workflow": "dep_wf", "report": "dep_rp", "field": "dep_1"}
TARGETS = {"property_setter": "Item", "workflow": "Sales Order", "report": "Sales Order", "field": "Item"}
STALE = json.dumps({"status": "FAILED_CLEAN", "success": False})
READ_BACKS = {
    "no row": lambda rows: (),
    "two rows": lambda rows: rows + rows,
    "another status": lambda rows: _with(rows, status="PREPARED"),
    "another outcome": lambda rows: _with(rows, outcome_json=STALE),
    "read error": lambda rows: _raise(_DbDown(SECRET)),
}


def _is_final_update(q, values):
    """The finalizer's UPDATE (status, outcome, id); ``mark_recovery_required`` sends two values, not three."""
    return q.startswith("UPDATE") and values is not None and len(values) == 3


def _deploy_bench(name):
    bench = _Bench(statements=[XYZ_STMT])
    calls, adapter = _entry_points(bench)
    if name == "property_setter":  # the setter reads back as applied, so the engine reports APPLIED
        adapter.get_property_setter = lambda *a, **k: {"name": "ps", "value": "X", "property_type": "Data"}
    run = calls[name] if name != "field" else (lambda: endpoints.apply_configuration_change(
        doctype="Item", deployment_id="dep_1", field_def=dict(XYZ), adapter=adapter, user_roles=ADMIN))
    return bench, adapter, run


def _fail_final_commit(bench, *, applied, times=1, lose_connection=False):
    """The first ``times`` commits after the finalizer's UPDATE raise: ``applied`` says whether the server made the
    commit durable before the error. Returns the main-row statuses that were durable after each commit from then on."""
    sent = _tamper_after_hold_update(bench, is_update=_is_final_update)
    real_commit, left, durable = bench.db.commit, [times], []

    def commit():
        failing = bool(sent) and left[0] > 0
        if failing:
            left[0] -= 1
        if applied or not failing:
            real_commit()
        if sent:
            durable.extend(r["status"] for r in bench.db.committed.values() if not r["status"].startswith("EVIDENCE_"))
        if failing:
            if lose_connection:
                bench.db.rollback_error = _DbDown(SECRET)
            raise _DbDown(SECRET)

    bench.db.commit = commit
    return durable


class TestLDeployOutcomeIsReadBack(unittest.TestCase):
    def _assert_finalization_failed(self, out):
        self.assertEqual((out["status"], out["success"], out["disposition"], out["reason_code"]),
                         ("RECOVERY_REQUIRED", False, "FINALIZATION_FAILED", "finalization_failed"), out)
        self.assertIn("could not be confirmed", out["reason"])
        self.assertNotIn("held", out["reason"], "a lost connection can leave no hold, so none is promised")
        answer = json.dumps(out, default=str)
        self.assertNotIn("SECRET", answer)
        for engine_name in ("frappe", "erpnext"):
            self.assertNotIn(engine_name, out["reason"].lower())

    def _assert_held(self, name, **tamper):
        bench, adapter, run = _deploy_bench(name)
        events = _tamper_after_hold_update(bench, is_update=_is_final_update, **tamper)
        pending_at_release = []
        real_release = adapter.release_advisory_lock

        def release(key):
            pending_at_release.append(bench.db.transaction_writes)
            return real_release(key)

        adapter.release_advisory_lock = release
        out = run()
        self.assertEqual((out["status"], out["success"], out["finalization_error"], out["disposition"]),
                         ("RECOVERY_REQUIRED", False, "finalization_failed", "FINALIZATION_FAILED"), out)
        self._assert_finalization_failed(out)
        self.assertEqual(events[:2], ["update", "read"], "read back on the open transaction, before any commit")
        self.assertTrue(pending_at_release)
        self.assertEqual(set(pending_at_release), {0}, "the unverified UPDATE is rolled back before the release")
        bench.db.commit()  # what the framework does when the request ends
        row = bench.db.committed[DEPLOYS[name]]
        self.assertEqual(row["status"], "RECOVERY_REQUIRED" if name == "field" else "PREPARED", "the hold on record")
        self.assertNotIn("APPLIED", row["outcome_json"] or "")
        self.assertTrue(adapter.is_target_in_recovery_required(row["site_id"], TARGETS[name]), "the target is held")
        self.assertEqual(bench.db.locks, set())

    def test_an_outcome_that_does_not_read_back_is_held_never_applied(self):
        for name in DEPLOYS:
            for case, read_back in READ_BACKS.items():
                with self.subTest(engine=name, case=case):
                    self._assert_held(name, read_back=read_back)

    def test_an_outcome_update_that_matched_no_row_is_held_never_applied(self):
        for name in DEPLOYS:
            with self.subTest(engine=name):
                self._assert_held(name, swallow_update=True)

    def test_a_recorded_outcome_is_read_back_then_committed_and_reported_as_applied(self):
        for name, dep in DEPLOYS.items():
            with self.subTest(engine=name):
                bench, _adapter, run = _deploy_bench(name)
                events = _tamper_after_hold_update(bench, is_update=_is_final_update)
                out = run()
                self.assertEqual((out["status"], out["success"]), ("APPLIED", True), out)
                self.assertEqual(events[:3], ["update", "read", "commit"])
                row = bench.db.committed[dep]
                self.assertEqual((row["status"], json.loads(row["outcome_json"])["status"]), ("APPLIED", "APPLIED"))

    def test_a_status_update_that_does_not_read_back_raises_and_changes_nothing(self):
        for case, read_back in READ_BACKS.items():
            with self.subTest(case=case):
                bench, adapter = _applied()
                before = dict(bench.db.committed["dep_1"])
                events = _tamper_after_hold_update(bench, is_update=_is_final_update, read_back=read_back)
                with self.assertRaises((endpoints.DurableEvidenceError, _DbDown)):
                    adapter.update_deployment_status("dep_1", "ROLLED_BACK")
                self.assertEqual(events, ["update", "read"])
                self.assertEqual(bench.db.transaction_writes, 0, "rolled back, nothing left for a later commit")
                bench.db.commit()
                self.assertEqual(bench.db.committed["dep_1"], before)

    def test_a_failed_rollback_discards_the_session(self):
        for name in DEPLOYS:
            with self.subTest(engine=name):
                bench, _adapter, run = _deploy_bench(name)

                def read_back(rows, bench=bench):
                    bench.db.rollback_error = _DbDown(SECRET)
                    return ()

                _tamper_after_hold_update(bench, is_update=_is_final_update, read_back=read_back)
                out = run()
                self.assertEqual((out["status"], out["success"]), ("RECOVERY_REQUIRED", False), out)
                self.assertTrue(bench.db.closed, "the connection that still holds the UPDATE is dropped")
                self.assertEqual(bench.db.commits, bench.db.commits_at_close, "nothing was committed on it")
                self.assertEqual(bench.db.committed[DEPLOYS[name]]["status"], "PREPARED")

    def test_a_commit_that_applied_but_raised_leaves_the_target_held(self):
        for name, dep in DEPLOYS.items():
            with self.subTest(engine=name):
                bench, adapter, run = _deploy_bench(name)
                durable = _fail_final_commit(bench, applied=True)
                out = run()
                self._assert_finalization_failed(out)
                self.assertEqual(durable[0], "APPLIED", "the commit did apply on the server")
                row = bench.db.committed[dep]
                self.assertEqual(row["status"], "RECOVERY_REQUIRED", "the caller's answer is what is on record")
                self.assertEqual(json.loads(row["outcome_json"])["status"], "RECOVERY_REQUIRED")
                self.assertTrue(adapter.is_target_in_recovery_required(row["site_id"], TARGETS[name]))
                self.assertEqual(bench.db.transaction_writes, 0)
                self.assertEqual(bench.db.locks, set())
                again = run()  # the same request again: never told it was applied
                self.assertEqual(again["status"], "RECOVERY_REQUIRED", again)

    def test_the_hold_keeps_the_baseline_a_recovery_needs(self):
        """The outcome is the only durable copy of a non-DDL baseline, so the hold must not drop it."""
        for name, key in (("property_setter", "baseline_value"), ("workflow", "baseline_snapshot"),
                          ("report", "baseline_snapshot")):
            with self.subTest(engine=name):
                clean, _adapter, run = _deploy_bench(name)
                run()
                expected = json.loads(clean.db.committed[DEPLOYS[name]]["outcome_json"])
                bench, _adapter, run = _deploy_bench(name)
                _fail_final_commit(bench, applied=True)
                run()
                stored = json.loads(bench.db.committed[DEPLOYS[name]]["outcome_json"])
                self.assertEqual(stored["status"], "RECOVERY_REQUIRED")
                self.assertIn(key, stored)
                self.assertEqual(stored[key], expected[key])

    def _assert_prior(self, held, disposition, reason_code):
        self.assertEqual((held["disposition"], held["reason_code"]), ("FINALIZATION_FAILED", "finalization_failed"))
        self.assertEqual((held["prior_disposition"], held["prior_reason_code"]), (disposition, reason_code))

    def test_the_hold_keeps_what_the_apply_did_also_when_held_again(self):
        """Eldon's line-by-line review of #853, item 3: the recovery step sees the codes the hold replaces."""
        applied = {"property_setter": "PROPERTY_SETTER_APPLIED", "workflow": "WORKFLOW_STATE_MACHINE_ACTIVATED",
                   "report": "REPORT_BUILDER_DEPLOYED"}
        failed = {"property_setter": "PROPERTY_SETTER_APPLY_FAILED", "workflow": "WORKFLOW_APPLY_FAILED",
                  "report": "REPORT_APPLY_FAILED"}
        writers = {"property_setter": "apply_property_setter", "workflow": "apply_workflow", "report": "apply_report"}
        for name, writer in writers.items():
            for expected, code in ((applied[name], None), (failed[name], "apply_failed")):
                with self.subTest(engine=name, prior=expected):
                    bench, adapter, run = _deploy_bench(name)
                    if code:
                        self.assertTrue(callable(getattr(adapter, writer)))
                        setattr(adapter, writer, lambda *a, **k: _raise(_DbDown(SECRET)))
                    _fail_final_commit(bench, applied=True)
                    answer = run()
                    self._assert_prior(answer, expected, code)
                    self.assertNotIn("SECRET", json.dumps(answer, default=str))
                    row = bench.db.committed[DEPLOYS[name]]
                    first = json.loads(row["outcome_json"])
                    self._assert_prior(first, expected, code)
                    again = hold_failed_finalization(adapter, DEPLOYS[name], row["payload_hash"], first)
                    self._assert_prior(again, expected, code)
                    self._assert_prior(json.loads(bench.db.committed[DEPLOYS[name]]["outcome_json"]), expected, code)

    def test_a_commit_that_did_not_apply_is_held_and_never_published_as_applied(self):
        for name, dep in DEPLOYS.items():
            for times in (1, 1_000_000):  # 1_000_000: the hold's own commit fails too
                with self.subTest(engine=name, failing_commits=times):
                    bench, adapter, run = _deploy_bench(name)
                    durable = _fail_final_commit(bench, applied=False, times=times)
                    self._assert_finalization_failed(run())
                    self.assertNotIn("APPLIED", durable)
                    row = bench.db.committed[dep]
                    self.assertEqual(row["status"], "RECOVERY_REQUIRED" if times == 1 else "PREPARED")
                    self.assertTrue(adapter.is_target_in_recovery_required(row["site_id"], TARGETS[name]))

    def test_a_failed_commit_rolls_the_outcome_back(self):
        """Adapter level, so that no later hold write can hide an UPDATE left pending (#853 review, Low 2)."""
        outcome = {"outcome": {"status": "ROLLED_BACK"}}
        for name, call in (("deploy", lambda a: a.persist_final_outcome_and_audit("dep_1", outcome)),
                           ("revert", lambda a: a.persist_guarded_outcome("dep_1", outcome)),
                           ("status", lambda a: a.update_deployment_status("dep_1", "ROLLED_BACK"))):
            with self.subTest(call=name):
                bench, adapter = _applied()
                before = dict(bench.db.committed["dep_1"])
                _fail_final_commit(bench, applied=False)
                with self.assertRaises(_DbDown):
                    call(adapter)
                self.assertEqual(bench.db.transaction_writes, 0, "nothing is left for a later commit to publish")
                bench.db.commit()  # what the framework does when the request ends
                self.assertEqual(bench.db.committed["dep_1"], before)

    def test_a_commit_that_raises_with_the_connection_lost_is_never_reported_as_applied(self):
        """Known limit: the hold cannot be written here, so only the answer and the dropped session are checked."""
        for name in DEPLOYS:
            with self.subTest(engine=name):
                bench, _adapter, run = _deploy_bench(name)
                _fail_final_commit(bench, applied=True, lose_connection=True)
                self._assert_finalization_failed(run())
                self.assertTrue(bench.db.closed)
                self.assertEqual(bench.db.commits, bench.db.commits_at_close, "nothing more is committed on it")

    def test_an_unknown_deployment_is_refused_not_inserted_in_memory(self):
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        for call in (lambda: adapter.persist_final_outcome_and_audit("dep_ghost", {"outcome": {"status": "APPLIED"}}),
                     lambda: adapter.update_deployment_status("dep_ghost", "APPLIED")):
            with self.assertRaises(endpoints.DurableEvidenceError):
                call()
            self.assertNotIn("dep_ghost", adapter.audit_journal)

    def test_a_known_deployment_in_memory_still_records_the_outcome(self):
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        adapter.audit_journal["dep_ps"] = _memory_record("PREPARED")
        adapter.persist_final_outcome_and_audit("dep_ps", {"payload_hash": "h", "outcome": {"status": "APPLIED"}})
        self.assertEqual(adapter.audit_journal["dep_ps"]["status"], "APPLIED")


if __name__ == "__main__":
    unittest.main()
