"""CE-SEC-016: change engine revert and the remaining non-DDL writes (found in the #338 review).

  (A) ``delete_property_setter``, ``set_report_disabled`` and ``set_document`` verify the advisory locks before they
      write and before they commit, and a failed delete is never swallowed;
  (B) only an APPLIED deployment can be reverted: a FAILED_CLEAN (or any other) one is refused before any write,
      so its revert can no longer delete the live property setter;
  (C) the revert answers with a stable reason code, never raw exception text, also when a lost lock raises
      ``SessionDiscardedError`` mid-revert;
  (D) the revert commits a hold before its first write: a partial or failed revert stays held, and a later revert
      is refused with ``recovery_hold``.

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
from change_engine.guarded_apply.schema_reconciler import SessionDiscardedError  # noqa: E402
from change_engine.tests.test_ce_sec_008_deploy_path_durability import _Bench, _DbDown  # noqa: E402
from change_engine.tests.test_ce_sec_008_review_fixes import ADMIN, SECRET  # noqa: E402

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
        save=lambda **kw: record(("save", args)), update=lambda *a, **k: None)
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
        self.assertEqual((out["status"], out["reason_code"]), ("RECOVERY_REQUIRED", "revert_failed"), out)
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


if __name__ == "__main__":
    unittest.main()
