"""BPL-033 slice D2 (#979 M1, #1120 round 1 gaps A and G): a report undo whose write stopped before it wrote anything
never leaves the record type held, and the switch-off undo takes the report's row lock and compares it first.

Door route: the undo endpoint against a person's change. Plan-step route: the undo against a plan's report step (an
adapter id) that moves the report to another record type, in both orders. Must stay held: a write that landed, a failed
finalization, a discarded session, a clear that cannot be recorded. Live shape: the order of the locking read.

Offline, in-memory adapter plus fakes of the engine module. Synthetic data.
"""
from __future__ import annotations

import json
import time
import types
import unittest
from datetime import datetime
from unittest import mock

from change_engine.api.endpoints import (
    FrappeDeploymentAdapter,
    apply_property_setter_change,
    apply_report_change,
    revert_configuration_change,
)
from change_engine.guarded_apply import rollback_engine
from change_engine.guarded_apply.rollback_engine import _clear_report_hold
from change_engine.guarded_apply.report_engine import (
    ReportChangedSinceCheck,
    ReportWriteNotStarted,
    execute_report_deployment,
    report_fingerprint,
)
from change_engine.guarded_apply.schema_reconciler import read_apply_target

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

    def given_back(self, dep: str, code: str) -> str:
        """#1127 Low 3: the row as given back, without its one durable line of the failed revert, which must name the
        answer's code and when (who: the session user, none offline)."""
        row = json.loads(self.row(dep))
        line = row["outcome"].pop("failed_revert")
        self.assertEqual((sorted(line), line["code"], line["by"]), (["at", "by", "code"], code, None), line)
        datetime.fromisoformat(line["at"])
        return json.dumps(row, sort_keys=True, default=str)

    def person_changes(self) -> None:
        self.adapter.reports[NAME]["roles"] = [{"role": "Sales User"}]

    def assert_cleared(self, rb: dict, code: str, dep: str, applied: str) -> None:
        self.assertEqual((rb["status"], rb["reason_code"], rb["disposition"]),
                         ("FAILED_CLEAN", code, "REVERT_FAILED_CLEAN"), rb)
        self.assertEqual(self.given_back(dep, code), applied, "the deployment is not back exactly as it was")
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
        self.assertEqual(guarded[1]["failed_revert"]["code"], "report_changed")
        self.assertEqual([{k: v for k, v in o.items() if k != "failed_revert"} for o in guarded[1:]], [stored],
                         "the clear is not the stored outcome, or not the guarded write")
        self.assertEqual(plain, [])


class TestAHoldThatLandedAndThenRaised(_ChangedReport):
    """The hold's own commit went through but answered with an error: no report write was tried."""

    def hold_lands_then_raises(self, put_back_fails: bool = False, **landed_as) -> dict:
        """``landed_as``: what the row holds instead of this revert's hold (another run's hold, #1127 Low 4)."""
        real, self.sent = self.adapter.persist_guarded_outcome, []

        def persist(dep, rec):
            self.sent.append(rec["outcome"].get("status"))
            if rec["outcome"].get("status") == "APPLIED" and put_back_fails:
                raise ConnectionError("lost again")
            ours = rec["outcome"].get("reason_code") == "revert_in_progress"
            real(dep, {**rec, "outcome": {**rec["outcome"], **landed_as}} if ours else rec)
            if ours:
                raise ConnectionError("the commit answered late")

        self.adapter.persist_guarded_outcome = persist
        return self.revert("dep_rep_m6")

    def test_it_is_given_back_and_the_type_is_not_held(self) -> None:
        rb = self.hold_lands_then_raises()
        self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "engine_unavailable"), rb)
        self.assertEqual(self.given_back("dep_rep_m6", "engine_unavailable"), self.applied,
                         "the deployment is not back exactly as it was")
        self.assertIs(self.adapter.is_target_in_recovery_required("site_a", "Sales Invoice"), False)

    def test_it_is_given_back_also_for_a_live_shaped_record(self) -> None:
        real = self.adapter.get_deployment_record

        def live_shape(dep):  # no `outcome` key: reason_code and held_from_status come from `outcome_json`
            rec = dict(real(dep))
            stored = rec.pop("outcome")
            return {**stored, **rec, "outcome_json": json.dumps(stored, default=str)}

        self.adapter.get_deployment_record = live_shape
        rb = self.hold_lands_then_raises()
        self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "engine_unavailable"), rb)
        self.assertEqual(self.given_back("dep_rep_m6", "engine_unavailable"), self.applied)

    def test_a_hold_of_another_reason_or_from_another_status_is_never_given_back(self) -> None:
        """#1127 Low 4 (C4): only this revert's own hold (`revert_in_progress`, held from APPLIED) is given back."""
        for landed_as in ({"reason_code": "finalization_failed"}, {"reason_code": "revert_failed"},
                          {"held_from_status": "RECOVERY_REQUIRED"}, {"held_from_status": None}):
            self.setUp()
            with self.subTest(landed_as=landed_as):
                rb = self.hold_lands_then_raises(**landed_as)
                self.assertEqual((rb["status"], rb["reason_code"], rb["disposition"]),
                                 ("RECOVERY_REQUIRED", "revert_in_progress", "REVERT_HELD"), rb)
                kept = self.adapter.audit_journal["dep_rep_m6"]
                self.assertEqual(kept["status"], "RECOVERY_REQUIRED")
                self.assertEqual({k: kept["outcome"].get(k) for k in landed_as}, landed_as, "the row was changed")
                self.assertNotIn("APPLIED", self.sent, "a hold that is not ours was given back")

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


class TestAWriteThatLandedWithTheSameModified(_ChangedReport):
    """#1127 Low 1 (P4): live, the read-back is the report's name, `disabled` and `modified`; a write that landed in
    the same second as the report's last save leaves all three the same. Its content proves it landed: held."""

    STAMP = "2026-12-27 10:00:00"

    def setUp(self) -> None:
        super().setUp()
        # The live read-back's shape (endpoints `read_apply_target`, kind report), with a `modified` that never moves.
        self.adapter.read_apply_target = lambda kind, doctype, name, *_a: tuple(
            (name, str(r.get("disabled")), self.STAMP) for r in [self.adapter.reports.get(name)] if r)

    def test_a_write_that_landed_and_then_raised_is_held(self) -> None:
        real = self.adapter.apply_report

        def landed_then_raised(name, row, expected=None):
            real(name, row, expected=expected)
            raise ConnectionError("the commit answered late")

        self.adapter.apply_report = landed_then_raised
        self.assert_held(self.revert("dep_rep_m6"), "revert_failed", "dep_rep_m6")
        self.assertIs(self.adapter.is_target_in_recovery_required("site_a", "Sales Invoice"), True)

    def test_a_write_that_failed_before_writing_is_still_given_back(self) -> None:
        self.adapter.apply_report = lambda *_a, **_k: (_ for _ in ()).throw(ConnectionError("lost"))
        self.assert_cleared(self.revert("dep_rep_m6"), "revert_failed_clean", "dep_rep_m6", self.applied)

    def test_a_content_read_back_that_fails_is_held(self) -> None:
        real, failed = self.adapter.get_report_state, []

        def lost(*_a, **_k):
            failed.append(True)
            raise ConnectionError("lost")

        self.adapter.apply_report = lost
        self.adapter.get_report_state = lambda name: (_ for _ in ()).throw(ConnectionError()) if failed else real(name)
        self.assert_held(self.revert("dep_rep_m6"), "revert_failed", "dep_rep_m6")


class TestOtherKindsOfUndoStayHeld(_Undo):
    """#1127 Low 4, changed by BPL-033 slice F (#979 M1): a property undo whose write fails before it writes gives its
    hold back too, whatever the failure; it stays held only when its target cannot be shown unchanged."""

    def test_a_property_undo_that_fails_before_any_write(self) -> None:
        for failure in (ConnectionError("lost"), ReportWriteNotStarted("bold")):
            for readable in (True, False):
                self.setUp()
                with self.subTest(failure=type(failure).__name__, readable=readable):
                    out = apply_property_setter_change(
                        doctype="Item", deployment_id="dep_ps_k1", fieldname="item_name", property_name="bold",
                        value="1", property_type="Check", adapter=self.adapter, user_roles=ADMIN, site_id="site_a")
                    self.assertEqual(out["status"], "APPLIED", out)
                    before = dict(self.adapter.property_setters)
                    for write in ("apply_property_setter", "delete_property_setter"):
                        setattr(self.adapter, write, lambda *_a, _f=failure, **_k: (_ for _ in ()).throw(_f))
                    if not readable:
                        self.adapter.read_apply_target = lambda *_a: (_ for _ in ()).throw(ConnectionError("read"))
                    rb = self.revert("dep_ps_k1")
                    if readable:
                        self.assertEqual((rb["status"], rb["reason_code"]), ("FAILED_CLEAN", "revert_failed_clean"), rb)
                        self.assertEqual(self.adapter.audit_journal["dep_ps_k1"]["status"], "APPLIED")
                    else:
                        self.assert_held(rb, "revert_failed", "dep_ps_k1")
                    self.assertEqual(self.adapter.property_setters, before, "something was written")
                    self.assertIs(self.adapter.is_target_in_recovery_required("site_a", "Item"), not readable)


class TestLiveReadBack(unittest.TestCase):
    """#1127 Low 4: the give-back's proof on the live SQL path (a fake engine module): the report row's `modified`
    (the query names it) and its content (`get_report_state`) both read as before the hold, else held."""

    ROW = {"name": NAME, "ref_doctype": "Sales Invoice", "disabled": 0, "columns": [{"fieldname": "name"}],
           "modified": "2026-12-27 10:00:00.000000"}

    def setUp(self) -> None:
        self.state = json.loads(json.dumps(self.ROW))

        def sql(query, params=None, **_k):
            if "FROM `tabReport`" not in query:
                return []
            columns = [c.strip() for c in query.split("SELECT", 1)[1].split("FROM", 1)[0].split(",")]
            return [tuple(self.state[c] for c in columns)] if params == (NAME,) else []

        module = types.SimpleNamespace(local=types.SimpleNamespace(site=None), db=types.SimpleNamespace(
            sql=sql, exists=lambda *_a, **_k: True, commit=lambda: None),
            get_doc=lambda *_a, **_k: types.SimpleNamespace(as_dict=lambda: json.loads(json.dumps(self.state))),
            get_all=lambda *_a, **_k: [])
        self.adapter = FrappeDeploymentAdapter(frappe_module=module, in_memory=False, use_shared_state=False)
        written = report_fingerprint({**self.ROW, "custom_role_readers": []})
        stored = {"status": "APPLIED", "written_report": written, "report_name": NAME}
        self.record = {"status": "APPLIED", "report_name": NAME, "outcome_json": json.dumps(stored), **stored}
        self.before = read_apply_target(self.adapter, "report", "Sales Invoice", NAME)
        self.assertEqual(self.before, ((NAME, "0", self.ROW["modified"]),))

    def clear(self):
        sent = []
        out = _clear_report_hold(self.adapter, lambda dep, rec: sent.append(rec["outcome"]), self.record, "dep_rep_l1",
                                 ConnectionError("lost"), self.before, "Sales Invoice", time.perf_counter())
        return out, sent

    def test_a_moved_modified_is_held(self) -> None:
        self.state["modified"] = "2026-12-27 10:00:00.000001"
        self.assertEqual(self.clear(), (None, []))

    def test_the_same_modified_with_other_content_is_held(self) -> None:
        self.state["columns"] = [{"fieldname": "customer"}]
        self.assertEqual(self.clear(), (None, []))

    def test_both_as_before_is_given_back(self) -> None:
        out, sent = self.clear()
        self.assertEqual((out["status"], out["reason_code"]), ("FAILED_CLEAN", "revert_failed_clean"), out)
        self.assertEqual([(o["status"], o["failed_revert"]["code"]) for o in sent], [("APPLIED", "revert_failed_clean")])


class TestTheFailedRevertLineAndAReplay(_ChangedReport):
    """#1127 round 2 N1 and T1: the line names the session user and when; a replay of the apply key tells neither."""

    def test_the_line_carries_the_session_user_and_a_replay_drops_it(self) -> None:
        self.adapter.apply_report = lambda *_a, **_k: (_ for _ in ()).throw(ReportChangedSinceCheck(NAME))
        session = types.SimpleNamespace(session=types.SimpleNamespace(user="owner@example.test"))
        with mock.patch.object(rollback_engine, "frappe", session):
            rb = self.revert("dep_rep_m6")
        del self.adapter.apply_report
        self.assertEqual(rb["reason_code"], "report_changed", rb)
        self.assertNotIn("failed_revert", rb)
        stored = self.adapter.audit_journal["dep_rep_m6"]["outcome"]
        self.assertEqual((stored["failed_revert"]["by"], stored["failed_revert"]["code"]),
                         ("owner@example.test", "report_changed"), stored)
        replay = self.direct("dep_rep_m6", roles=("Auditor",))  # the in-memory store
        self.assertEqual(replay["status"], "APPLIED", replay)
        self.assertNotIn("failed_revert", replay)
        # the live replay reads the row's own payload hash and its stored outcome (as the direct_reports test does)
        stored_hash = self.adapter.audit_journal["dep_rep_m6"]["payload_hash"]
        self.adapter.get_existing_deployment_by_idempotency = lambda *_a: {"payload_hash": stored_hash,
                                                                           "outcome": dict(stored)}
        replay = self.direct("dep_rep_m6", roles=("Auditor",))
        self.assertEqual(replay["status"], "APPLIED", replay)
        self.assertNotIn("failed_revert", replay)
        self.assertNotIn("owner@example.test", json.dumps(replay, default=str))


if __name__ == "__main__":
    unittest.main()
