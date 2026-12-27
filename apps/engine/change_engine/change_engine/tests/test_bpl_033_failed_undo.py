"""BPL-033 slice D2 (#979 M1, #1120 round 1 gaps A and G): a report undo whose write stopped before it wrote anything
never leaves the record type held, and the switch-off undo takes the report's row lock and compares it first.

Door route: the undo endpoint against a person's change. Plan-step route: the undo against a plan's report step (an
adapter id) that moves the report to another record type, in both orders. Must stay held: a write that landed, a failed
finalization, a discarded session, a clear that cannot be recorded. Live shape: the order of the locking read.

Offline, in-memory adapter plus fakes of the engine module. Synthetic data.
"""
from __future__ import annotations

import json
import types
import unittest

from change_engine.api.endpoints import FrappeDeploymentAdapter, apply_report_change, revert_configuration_change
from change_engine.guarded_apply.report_engine import (
    ReportChangedSinceCheck,
    ReportWriteNotStarted,
    execute_report_deployment,
    report_fingerprint,
)

ADMIN = ["System Manager"]
NAME = "receivables_aging"
PLAN_ID = "dep_rep_0123456789abcdef0123456789abcdef"


def definition(roles=("Accounts User",), ref_doctype="Sales Invoice") -> dict:
    return {"report_name": NAME, "ref_doctype": ref_doctype, "columns": [{"fieldname": "name"}], "roles": list(roles)}


class _Undo(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)

    def direct(self, dep: str, **kw) -> dict:
        return apply_report_change(doctype="Sales Invoice", deployment_id=dep, report_def=definition(**kw),
                                   adapter=self.adapter, user_roles=ADMIN, site_id="site_a")

    def revert(self, dep: str) -> dict:
        return revert_configuration_change(dep, adapter=self.adapter, caller_roles=ADMIN)

    def row(self, dep: str) -> str:
        return json.dumps(self.adapter.audit_journal[dep], sort_keys=True, default=str)

    def person_changes(self) -> None:
        self.adapter.reports[NAME]["roles"] = [{"role": "Sales User"}]

    def assert_cleared(self, rb: dict, code: str, dep: str, applied: str) -> None:
        self.assertEqual((rb["status"], rb["reason_code"], rb["disposition"]),
                         ("FAILED_CLEAN", code, "REVERT_FAILED_CLEAN"), rb)
        self.assertEqual(self.row(dep), applied, "the deployment is not back exactly as it was")
        self.assertIs(self.adapter.is_target_in_recovery_required("site_a", "Sales Invoice"), False, "the type is held")

    def assert_held(self, rb: dict, code: str, dep: str) -> None:
        self.assertEqual((rb["status"], rb["reason_code"]), ("RECOVERY_REQUIRED", code), rb)
        self.assertEqual(self.adapter.audit_journal[dep]["status"], "RECOVERY_REQUIRED")


class _NewReport(_Undo):
    """A report the door made: its undo switches it off."""

    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.direct("dep_rep_k1")["status"], "APPLIED")
        self.applied = self.row("dep_rep_k1")


class _ChangedReport(_Undo):
    """A report the door changed: its undo writes the earlier version back."""

    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.direct("dep_rep_m5")["status"], "APPLIED")
        self.assertEqual(self.direct("dep_rep_m6", roles=("Auditor",))["status"], "APPLIED")
        self.applied = self.row("dep_rep_m6")


class TestDoorRouteTheSwitchOffTakesTheRowLock(_NewReport):
    def test_a_person_s_change_before_the_row_lock_is_kept_and_the_hold_cleared(self) -> None:
        """Gap G: before slice D2 the switch-off wrote over this change and the row said ROLLED_BACK."""
        real = self.adapter.set_report_disabled

        def person_first(name, disabled=1, expected=None):
            self.person_changes()
            return real(name, disabled, expected=expected)

        self.adapter.set_report_disabled = person_first
        self.assert_cleared(self.revert("dep_rep_k1"), "report_changed", "dep_rep_k1", self.applied)
        self.assertEqual((self.adapter.reports[NAME]["roles"], self.adapter.reports[NAME]["disabled"]),
                         ([{"role": "Sales User"}], 0), "the person's report was switched off")

    def test_a_report_gone_before_the_row_lock_is_not_answered_as_switched_off(self) -> None:
        real = self.adapter.set_report_disabled

        def gone_first(name, disabled=1, expected=None):
            self.adapter.reports.pop(NAME)
            return real(name, disabled, expected=expected)

        self.adapter.set_report_disabled = gone_first
        self.assert_cleared(self.revert("dep_rep_k1"), "report_changed", "dep_rep_k1", self.applied)


class TestDoorRouteNothingWrittenClearsTheHold(_ChangedReport):
    def test_a_person_s_change_before_the_row_lock_of_the_restore_is_kept(self) -> None:
        real = self.adapter.apply_report

        def person_first(name, row, expected=None):
            self.person_changes()
            return real(name, row, expected=expected)

        self.adapter.apply_report = person_first
        self.assert_cleared(self.revert("dep_rep_m6"), "report_changed", "dep_rep_m6", self.applied)
        self.assertEqual(self.adapter.reports[NAME]["roles"], [{"role": "Sales User"}])

    def test_a_row_lock_that_timed_out_clears_even_though_the_person_s_save_then_landed(self) -> None:
        """Gap A, its most likely case: a person's open save holds the row, our locking read times out, their save
        commits. The report then differs from before the hold, so only the write's own "nothing written" proves it."""
        def timed_out(name, expected):
            self.person_changes()
            raise ReportWriteNotStarted(name)

        self.adapter._locked_report = timed_out
        self.assert_cleared(self.revert("dep_rep_m6"), "report_reread_failed", "dep_rep_m6", self.applied)
        self.assertEqual(self.adapter.reports[NAME]["roles"], [{"role": "Sales User"}])

    def test_a_write_that_failed_before_writing_clears_also_for_a_live_shaped_record(self) -> None:
        def lost(*_a, **_k):
            raise ConnectionError("lost")

        self.adapter.apply_report = lost
        real = self.adapter.get_deployment_record

        def live_shape(dep):  # the live read: no `outcome` key, the stored outcome in `outcome_json`, merged into the row
            rec = dict(real(dep))
            stored = rec.pop("outcome")
            return {**stored, **rec, "outcome_json": json.dumps(stored, default=str)}

        self.adapter.get_deployment_record = live_shape
        self.assert_cleared(self.revert("dep_rep_m6"), "revert_failed_clean", "dep_rep_m6", self.applied)

    def test_after_a_clear_the_key_replays_and_the_door_the_undo_and_a_plan_step_work(self) -> None:
        self.adapter.apply_report = lambda *_a, **_k: (_ for _ in ()).throw(ConnectionError("lost"))
        self.assertEqual(self.revert("dep_rep_m6")["reason_code"], "revert_failed_clean")
        del self.adapter.apply_report
        replay = self.direct("dep_rep_m6", roles=("Auditor",))
        self.assertEqual((replay["status"], replay["written_report"]),
                         ("APPLIED", self.adapter.audit_journal["dep_rep_m6"]["outcome"]["written_report"]), replay)
        self.assertEqual(self.direct("dep_rep_m7", roles=("Sales User",))["status"], "APPLIED")
        self.assertEqual(self.revert("dep_rep_m7")["disposition"], "PREVIOUS_REPORT_RESTORED")
        self.assertEqual(self.revert("dep_rep_m6")["disposition"], "PREVIOUS_REPORT_RESTORED")
        plan = execute_report_deployment(self.adapter, PLAN_ID, "site_a", "Sales Invoice", definition(), user_roles=ADMIN)
        self.assertEqual(plan["status"], "APPLIED", plan)

    def test_the_clear_goes_through_the_guarded_write_with_the_stored_outcome(self) -> None:
        stored = self.adapter.audit_journal["dep_rep_m6"]["outcome"]
        guarded, plain = [], []
        real_guarded, real_plain = self.adapter.persist_guarded_outcome, self.adapter.persist_final_outcome_and_audit
        self.adapter.persist_guarded_outcome = lambda dep, rec: guarded.append(rec["outcome"]) or real_guarded(dep, rec)
        self.adapter.persist_final_outcome_and_audit = lambda dep, rec: plain.append(rec) or real_plain(dep, rec)
        self.adapter.apply_report = lambda *_a, **_k: (_ for _ in ()).throw(ReportChangedSinceCheck(NAME))
        self.assertEqual(self.revert("dep_rep_m6")["reason_code"], "report_changed")
        self.assertEqual([o["reason_code"] for o in guarded[:1]], ["revert_in_progress"])
        self.assertEqual(guarded[1:], [stored], "the clear is not the stored outcome, or not the guarded write")
        self.assertEqual(plain, [])


class TestAHoldThatLandedAndThenRaised(_ChangedReport):
    """The hold's own commit went through but answered with an error: no report write was tried."""

    def hold_lands_then_raises(self, put_back_fails: bool = False) -> dict:
        real = self.adapter.persist_guarded_outcome

        def persist(dep, rec):
            if rec["outcome"].get("status") == "APPLIED" and put_back_fails:
                raise ConnectionError("lost again")
            real(dep, rec)
            if rec["outcome"].get("reason_code") == "revert_in_progress":
                raise ConnectionError("the commit answered late")

        self.adapter.persist_guarded_outcome = persist
        return self.revert("dep_rep_m6")

    def test_it_is_given_back_and_the_type_is_not_held(self) -> None:
        rb = self.hold_lands_then_raises()
        self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "engine_unavailable"), rb)
        self.assertEqual(self.row("dep_rep_m6"), self.applied, "the deployment is not back exactly as it was")
        self.assertIs(self.adapter.is_target_in_recovery_required("site_a", "Sales Invoice"), False)

    def test_when_it_cannot_be_given_back_the_answer_says_held(self) -> None:
        rb = self.hold_lands_then_raises(put_back_fails=True)
        self.assertEqual((rb["status"], rb["reason_code"], rb["disposition"]),
                         ("RECOVERY_REQUIRED", "revert_in_progress", "REVERT_HELD"), rb)
        self.assertEqual(self.adapter.audit_journal["dep_rep_m6"]["status"], "RECOVERY_REQUIRED")


class TestMustStayHeld(_ChangedReport):
    def test_a_write_that_landed_and_then_raised(self) -> None:
        real = self.adapter.apply_report

        def landed_then_raised(name, row, expected=None):
            real(name, row, expected=expected)
            raise ConnectionError("the commit answered late")

        self.adapter.apply_report = landed_then_raised
        self.assert_held(self.revert("dep_rep_m6"), "revert_failed", "dep_rep_m6")

    def test_a_write_that_returned_even_with_the_same_content_before_the_cache_clear_raised(self) -> None:
        """The write returned, so it ran: held, also when it wrote back what was already there (a read-back alone
        would see no change)."""
        self.assertEqual(self.direct("dep_rep_m8", roles=("Auditor",))["status"], "APPLIED")  # same as m6
        self.adapter.clear_doctype_cache = lambda *_a: (_ for _ in ()).throw(ConnectionError("lost"))
        self.assert_held(self.revert("dep_rep_m8"), "revert_failed", "dep_rep_m8")

    def test_a_failed_finalization(self) -> None:
        real = self.adapter.persist_guarded_outcome

        def final_fails(dep, rec):
            if rec["outcome"].get("status") == "ROLLED_BACK":
                raise ConnectionError("lost")
            return real(dep, rec)

        self.adapter.persist_guarded_outcome = final_fails
        self.assert_held(self.revert("dep_rep_m6"), "finalization_failed", "dep_rep_m6")

    def test_a_discarded_session_or_a_lost_lock(self) -> None:
        def discarded(*_a, **_k):
            self.adapter.mark_session_unusable()  # what a lost advisory lock does too (`_require_locks_held`)
            raise ReportChangedSinceCheck(NAME)

        self.adapter.apply_report = discarded
        rb = self.revert("dep_rep_m6")
        self.assertEqual((rb["status"], rb["reason_code"]), ("RECOVERY_REQUIRED", "session_discarded"), rb)
        self.assertEqual(self.adapter.audit_journal["dep_rep_m6"]["status"], "RECOVERY_REQUIRED")

    def test_a_stored_outcome_that_is_not_an_applied_one(self) -> None:
        """Defence in depth: the record read under the lock says APPLIED, its stored outcome does not."""
        real = self.adapter.get_deployment_record

        def odd(dep):
            rec = dict(real(dep))
            if rec.get("status") == "APPLIED":
                rec["outcome"] = {**rec["outcome"], "status": "FAILED_CLEAN"}
            return rec

        self.adapter.get_deployment_record = odd
        self.adapter.apply_report = lambda *_a, **_k: (_ for _ in ()).throw(ReportChangedSinceCheck(NAME))
        self.assert_held(self.revert("dep_rep_m6"), "revert_failed", "dep_rep_m6")

    def test_a_clear_that_cannot_be_recorded(self) -> None:
        self.adapter.apply_report = lambda *_a, **_k: (_ for _ in ()).throw(ReportChangedSinceCheck(NAME))
        real = self.adapter.persist_guarded_outcome
        self.adapter.persist_guarded_outcome = lambda dep, rec: (
            real(dep, rec) if rec["outcome"]["status"] != "APPLIED" else (_ for _ in ()).throw(ConnectionError()))
        self.assert_held(self.revert("dep_rep_m6"), "revert_failed", "dep_rep_m6")


class TestPlanStepRoute(_NewReport):
    def plan_moves_it(self) -> dict:
        return execute_report_deployment(self.adapter, PLAN_ID, "site_a", "Sales Order",
                                         definition(roles=("Sales User",), ref_doctype="Sales Order"), user_roles=ADMIN)

    def test_a_plan_step_moving_the_report_before_the_undo_s_row_lock_is_kept(self) -> None:
        """The undo's checks ran before the plan's intent (so neither saw the other); the plan writes first."""
        real, plan = self.adapter.set_report_disabled, []

        def plan_first(name, disabled=1, expected=None):
            plan.append(self.plan_moves_it())
            return real(name, disabled, expected=expected)

        self.adapter.set_report_disabled = plan_first
        self.assert_cleared(self.revert("dep_rep_k1"), "report_changed", "dep_rep_k1", self.applied)
        self.assertEqual(plan[0]["status"], "APPLIED", plan)
        self.assertEqual((self.adapter.reports[NAME]["ref_doctype"], self.adapter.reports[NAME]["disabled"]),
                         ("Sales Order", 0), "the plan's report was switched off")
        del self.adapter.set_report_disabled
        self.assertEqual(self.revert("dep_rep_k1")["reason_code"], "report_newer_deployment")

    def test_an_undo_that_switches_off_first_ends_the_plan_step_clean_with_no_hold(self) -> None:
        """The plan read the report (its Step 5) before the undo; the undo writes before the plan's intent."""
        real, undo = self.adapter.persist_prepare_and_audit_intent, []

        def undo_first(record):
            if record["deployment_id"] == PLAN_ID and not undo:
                undo.append(self.revert("dep_rep_k1"))
            return real(record)

        self.adapter.persist_prepare_and_audit_intent = undo_first
        out = self.plan_moves_it()
        self.assertEqual(undo[0]["status"], "ROLLED_BACK", undo)
        self.assertEqual((out["status"], out["reason_code"]), ("FAILED_CLEAN", "report_changed"), out)
        self.assertEqual(self.adapter.audit_journal[PLAN_ID]["status"], "FAILED_CLEAN")
        self.assertEqual((self.adapter.reports[NAME]["ref_doctype"], self.adapter.reports[NAME]["disabled"]),
                         ("Sales Invoice", 1))
        for doctype in ("Sales Invoice", "Sales Order"):
            self.assertIs(self.adapter.is_target_in_recovery_required("site_a", doctype), False, doctype)


class TestLiveRowLock(unittest.TestCase):
    ROW = {"name": NAME, "ref_doctype": "Sales Invoice", "disabled": 0}

    def adapter(self, lock_fails: bool = False):
        calls = []

        def get_value(*a, **k):
            calls.append(("get_value", k.get("for_update")))
            if lock_fails:
                raise RuntimeError("(1205, 'Lock wait timeout exceeded')")
            return NAME

        def exists(*_a, **_k):
            calls.append(("exists", None))
            return True

        doc = types.SimpleNamespace(as_dict=lambda: dict(self.ROW))
        module = types.SimpleNamespace(local=types.SimpleNamespace(site=None), db=types.SimpleNamespace(
            get_value=get_value, exists=exists, commit=lambda: None, sql=lambda *_a, **_k: [],
            set_value=lambda *a, **_k: calls.append(("set_value", a))),
            get_doc=lambda *a, **k: calls.append(("get_doc", k.get("for_update"))) or doc,
            get_all=lambda *_a, **_k: [])
        adapter = FrappeDeploymentAdapter(frappe_module=module, in_memory=False, use_shared_state=False)
        adapter._require_guarded_write = lambda: None
        return adapter, calls

    def test_the_switch_off_locks_the_row_first_and_compares_before_the_write(self) -> None:
        adapter, calls = self.adapter()
        expected = report_fingerprint({**self.ROW, "custom_role_readers": []})
        with self.assertRaises(ReportChangedSinceCheck):
            adapter.set_report_disabled(NAME, 1, expected={**expected, "disabled": 1})
        self.assertEqual(calls, [("get_value", True), ("get_doc", True)], "no lock first, or written anyway")
        del calls[:]
        adapter.set_report_disabled(NAME, 1, expected=expected)
        self.assertEqual(calls, [("get_value", True), ("get_doc", True), ("set_value", ("Report", NAME, "disabled", 1))])

    def test_a_locking_read_that_fails_is_nothing_written_for_both_writes(self) -> None:
        expected = report_fingerprint({**self.ROW, "custom_role_readers": []})
        for write in (lambda a: a.set_report_disabled(NAME, 1, expected=expected),
                      lambda a: a.apply_report(NAME, dict(self.ROW), expected=expected)):
            adapter, calls = self.adapter(lock_fails=True)
            with self.subTest(write=write), self.assertRaises(ReportWriteNotStarted) as err:
                write(adapter)
            self.assertNotIsInstance(err.exception, ReportChangedSinceCheck, "a timeout is not a person's change")
            self.assertEqual(calls, [("get_value", True)])

    def test_without_expected_the_plan_s_switch_is_as_before(self) -> None:
        adapter, calls = self.adapter()
        adapter.set_report_disabled(NAME, 1)
        self.assertEqual(calls, [("set_value", ("Report", NAME, "disabled", 1))])


if __name__ == "__main__":
    unittest.main()
