"""BPL-033 slice F: an undo that wrote nothing gives its hold back, for every kind of undo; the lines of failed undos.

1. Lows 3 and 4 of #1127: "held" only when a hold is or may be there; the lines of failed undos last (bounded).
2a. M1 of the slice E read: a direct report call naming "All", "Guest", a name with blanks around it or a doubled
   name is refused before any write, a change too (an unknown role, "Desk User", "Administrator": the fix round's
   test file, test_bpl_033_undo_holds_fix1).
2b. M2 of the slice E read: an undo that puts back readers "All", "Guest" or none says so (`open_to_everyone`), and a
   repeat of the undo says the same.
2c. L1 and L2 of the slice E read: a replay after a held undo on the simulated engine names nobody; an evidence row
   never carries the door's user.
2. Low 1 of #1118: on an older site a role that reads a closed field outside its rule gets no create, update, delete or
   export on its type from a plan that leaves the field open to it.
3. #979 M1: a workflow, property or field undo whose first write failed with nothing written gives its record type
   back (the read-back of that write's target, under the same lock, equals the state before the hold); a write that
   returned, a target that reads otherwise or cannot be read, and the virtual-field refusal stay held. The outcome goes
   back exactly as it was read, so a replay of the apply shows no user.
4. The undo's own lock wait: a row lock not granted is a plain "send it again" with nothing held (report and other
   kinds); a hold whose write raised on a session then lost answers that it may be held.

Offline: the in-memory adapter and the simulated engine. Synthetic data.
"""
from __future__ import annotations

import json
import unittest
from unittest import mock

from change_engine.adapter.frappe_backend import read_widens
from change_engine.api.endpoints import (
    FrappeDeploymentAdapter, apply_property_setter_change, revert_configuration_change)
from change_engine.guarded_apply import rollback_engine
from change_engine.guarded_apply.report_engine import (
    ReportChangedSinceCheck, ReportWriteNotStarted, execute_report_deployment)
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    role, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_doors_say_who import MAKER, NAME, UNDOER, _Door, definition, hold_role, signed_in
from change_engine.tests.test_bpl_033_older_mediums import DIRECT_ID, _Direct
from change_engine.tests.test_bpl_033_unenforced_settings import SECRET, VIEWER_HIDES, _RoleSite, field_add, role_up

ADMIN = ["System Manager"]
LOCK_TIMEOUT = TimeoutError("(1205, 'Lock wait timeout exceeded')")


def _raise(exc: BaseException):
    raise exc


# ----------------------------------------------------------------------------------------------- item 1 (#1127 Lows)
class TestItem1Lows3And4OfTheFailedUndo(_Door):
    def test_a_hold_whose_row_cannot_be_read_back_says_it_may_be_held(self) -> None:
        self.assertEqual(self.call("dep_rep_l3", roles=["Accounts User"])["status"], "APPLIED")
        failed, real_read = [], rollback_engine._read_record

        def hold_fails(_dep, _record):
            failed.append(True)
            raise RuntimeError("hold write failed")

        def read(db, dep):
            if failed:
                raise RuntimeError("row unreadable")
            return real_read(db, dep)

        with mock.patch.object(self.adapter, "persist_guarded_outcome", hold_fails), \
                mock.patch.object(rollback_engine, "_read_record", read):
            rb = self.revert("dep_rep_l3")
        self.assertEqual((rb["status"], rb["reason_code"]), ("RECOVERY_REQUIRED", "revert_hold_unconfirmed"), rb)
        self.assertIn("may be held", rb["reason"])
        self.assertEqual(self.adapter.audit_journal["dep_rep_l3"]["status"], "APPLIED")
        with mock.patch.object(self.adapter, "persist_guarded_outcome", hold_fails), \
                mock.patch.object(rollback_engine, "_read_record",
                                  lambda db, dep: None if failed else real_read(db, dep)):
            failed.clear()
            rb = self.revert("dep_rep_l3")  # the row read back as gone: no hold can be shown either
        self.assertEqual(rb["reason_code"], "revert_hold_unconfirmed", rb)

    def test_every_failed_undo_stays_readable_bounded_and_after_a_good_undo(self) -> None:
        self.assertEqual(self.call("dep_rep_l4", roles=["Accounts User"])["status"], "APPLIED")

        def changed(name, *_a, **_k):
            raise ReportChangedSinceCheck(name)

        with mock.patch.object(self.adapter, "set_report_disabled", changed):
            for i in range(6):
                rb = self.revert("dep_rep_l4", user=f"u{i}@example.test")
                self.assertEqual((rb["status"], rb["reason_code"]), ("FAILED_CLEAN", "report_changed"), rb)
        kept = self.stored("dep_rep_l4")
        self.assertEqual(kept["failed_revert"]["by"], "u5@example.test")
        self.assertEqual([line["by"] for line in kept["earlier_failed_reverts"]],
                         [f"u{i}@example.test" for i in range(1, 5)], "bounded, the oldest dropped")
        replay = self.call("dep_rep_l4", roles=["Accounts User"])
        self.assertEqual(replay["status"], "APPLIED", replay)
        self.assertNotIn("example.test", json.dumps(replay, default=str), "a replay names no one, earlier lines too")
        rb = self.revert("dep_rep_l4")
        self.assertEqual(rb["status"], "ROLLED_BACK", rb)
        done = self.stored("dep_rep_l4")
        self.assertEqual((done["failed_revert"], done["earlier_failed_reverts"], done["requested_by"]),
                         (kept["failed_revert"], kept["earlier_failed_reverts"], MAKER), done)

    def test_a_live_record_keeps_the_failed_lines_in_the_hold(self) -> None:
        """The live record carries the stored outcome's keys at its top level: the hold keeps the lines too."""
        line = {"by": "u0@example.test", "at": "2026-12-28T00:00:00+00:00", "code": "report_changed"}
        record = {"status": "APPLIED", "outcome_json": "{}", "requested_by": MAKER, "failed_revert": line,
                  "earlier_failed_reverts": [line]}
        with signed_in(UNDOER):
            held = rollback_engine._revert_hold(record, "revert_failed", True)
        self.assertEqual((held["requested_by"], held["failed_revert"], held["earlier_failed_reverts"],
                          held["revert_started_by"]), (MAKER, line, [line], UNDOER), held)


# ------------------------------------------------------------------------------------ items 2a to 2c (slice E read)
class TestItem2aOnlyPlainNamedReaders(_Door):
    BAD = (["All"], ["all "], ["Guest"], [" Accounts User"], ["Accounts User", "accounts user"], ["Accounts User", ""])

    def test_everybody_guest_blanks_or_doubled_are_refused_before_any_write_a_change_too(self) -> None:
        for i, roles in enumerate(self.BAD):
            with self.subTest(roles=roles):
                out = self.call(f"dep_rep_r{i}", roles=roles)
                self.assertEqual((out["status"], out["stage"], out["reason_code"]),
                                 ("REJECTED", "VALIDATE", "invalid_report_definition"), out)
                self.assertEqual((self.adapter.audit_journal, self.adapter.reports), ({}, {}), "something was written")
        self.assertEqual(self.call("dep_rep_r8", roles=["Accounts User", "Auditor"])["status"], "APPLIED", "control")
        before = json.dumps(self.adapter.reports[NAME], sort_keys=True, default=str)
        for i, roles in enumerate(self.BAD):
            with self.subTest(change=roles):
                self.assertEqual(self.call(f"dep_rep_c{i}", roles=roles)["reason_code"], "invalid_report_definition")
        self.assertEqual(json.dumps(self.adapter.reports[NAME], sort_keys=True, default=str), before)


class TestItem2bAnUndoThatOpensTheReportSaysSo(_Door):
    def earlier(self, roles: list) -> None:
        """A version made before the door checked its readers (the report engine without the door flag)."""
        with signed_in(MAKER):
            out = execute_report_deployment(db=self.adapter, deployment_id="dep_rep_e1", site_id="site_a",
                                            doctype="Sales Invoice", report_def=definition(roles=roles),
                                            user_roles=ADMIN, idempotency_key="idemp-dep_rep_e1")
        self.assertEqual(out["status"], "APPLIED", out)

    def test_putting_back_everybody_guest_or_no_reader_says_so_and_a_repeat_says_it_again(self) -> None:
        for roles, opened in ((["All"], True), (["Guest"], True), ([], True), (["Auditor"], False)):
            with self.subTest(roles=roles):
                self.setUp()
                self.earlier(roles)
                self.assertEqual(self.call("dep_rep_e2", roles=["Accounts User"])["status"], "APPLIED")
                rb = self.revert("dep_rep_e2")
                self.assertEqual((rb["status"], rb["open_to_everyone"]), ("ROLLED_BACK", opened), rb)
                self.assertEqual(sorted(r["role"] for r in self.adapter.reports[NAME]["roles"]), sorted(roles),
                                 "exactly what was there is put back")
                again = self.revert("dep_rep_e2")
                self.assertEqual((again["disposition"], again["open_to_everyone"]), ("ALREADY_ROLLED_BACK", opened))
                self.assert_untold(rb)
                self.assert_untold(again)

    def test_a_switched_off_new_report_is_read_by_nobody(self) -> None:
        self.assertEqual(self.call("dep_rep_e3", roles=["Accounts User"])["status"], "APPLIED")
        rb = self.revert("dep_rep_e3")
        self.assertEqual((rb["disposition"], rb["open_to_everyone"]), ("REPORT_DISABLED", False), rb)


class TestItem2cTheTwoTestGapsOfTheSliceERead(_Direct):
    def door(self) -> dict:
        hold_role(self.eng)
        with signed_in(MAKER), self.backend._site_session(bpl027.TENANT) as (f, _):
            return execute_report_deployment(
                db=self.backend._deployment_adapter(f), deployment_id=DIRECT_ID, site_id=bpl027.TENANT,
                doctype="Customer", refuse_unowned_report=True, user_roles=ADMIN, idempotency_key=f"idemp-{DIRECT_ID}",
                report_def={"report_name": "stock_on_hand", "ref_doctype": "Customer",
                            "columns": [{"fieldname": "name"}], "roles": ["System Manager"]})

    def test_l1_a_replay_after_a_held_undo_names_nobody_on_the_simulated_engine(self) -> None:
        self.assertEqual(self.door()["status"], "APPLIED")
        row = self.eng.current_site_db().rows["tabChange Engine Audit"][DIRECT_ID]
        held = {**json.loads(row["outcome_json"]), "status": "RECOVERY_REQUIRED", "disposition": "REVERT_HELD",
                "reason_code": "revert_in_progress", "revert_started_by": UNDOER, "reverted_by": UNDOER}
        row.update(status="RECOVERY_REQUIRED", outcome_json=json.dumps(held))
        again = self.door()
        self.assertEqual(again["status"], "RECOVERY_REQUIRED", again)
        text = json.dumps(again, default=str)
        self.assertNotIn(UNDOER, text)
        self.assertNotIn(MAKER, text)

    def test_l2_an_evidence_row_never_carries_the_door_s_user(self) -> None:
        adapter, sent = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False), []
        adapter.intent_requested_by = MAKER
        row = dict(deployment_id="d", idempotency_key="k", payload_hash="h", site_id="s", doctype="Customer",
                   fieldname="", base_revision_hash="r", blob="{}", status="PREPARED",
                   sql=lambda query, params: sent.append((query, params)))
        adapter._insert_audit_row(name="dep_rep_x#baseline", **row)
        adapter._insert_audit_row(name="dep_rep_x", **row)
        evidence, main = sent
        self.assertNotIn("outcome_json", evidence[0])
        self.assertNotIn(MAKER, json.dumps(evidence[1]))
        self.assertIn(MAKER, json.dumps(main[1]), "control: the main row names the door's user")


# ---------------------------------------------------------------------------------------------- item 2 (#1118 Low 1)
WIDE = ["read", "create", "update", "delete", "export"]


def wide(role_id: str, *hidden: str, actions: list = WIDE) -> dict:
    out = role(role_id, "customer", *hidden)
    out["permissions"][0]["actions"] = list(actions)
    return out


class TestItem2AnOlderSiteRoleGetsNothingMoreOnAnOpenClosedField(_RoleSite):
    def test_create_update_delete_or_export_is_refused_unless_the_plan_hides_the_field(self) -> None:
        self.site([field_add(1)], old=True)  # `viewer` reads `customer.secret` (rule: owner only), from before slice C
        self.assertEqual(self.blocked([role_up(1, role("viewer", "customer"))]), [], "unchanged: as before")
        for action in ("create", "update", "delete", "export"):
            with self.subTest(action=action):
                self.assertEqual(self.blocked([role_up(1, wide("viewer", actions=["read", action]))]),
                                 [(1, "unsupported_value_type")])
        self.assertEqual(self.blocked([role_up(1, wide("viewer", "secret"))]), [], "the plan hides the field")

    def test_no_refusal_on_a_site_with_no_closed_field(self) -> None:
        self.site([], old=True)
        self.assertEqual(self.blocked([role_up(1, wide("viewer"))]), [])
        self.fresh([field_add(1), role_up(2, VIEWER_HIDES)], old=False)
        self.assertEqual(self.blocked([role_up(1, wide("viewer", "secret"))]), [], "a new site, the field hidden")

    def test_read_widens_judges_by_the_engine_type(self) -> None:
        cfg = {"entities": [{"id": "customer", "fields": [SECRET]}]}
        before = role("viewer", "customer")
        self.assertTrue(read_widens(before, wide("viewer"), cfg, {"customer"}))
        under_other_id = role("viewer", "customer_")
        under_other_id["permissions"][0]["actions"] = ["read", "update"]
        self.assertTrue(read_widens(before, under_other_id, cfg, {"customer"}))
        self.assertFalse(read_widens(before, role("viewer", "customer_"), cfg, {"customer"}), "nothing gained")


# ------------------------------------------------------------------------------------- item 3 (#979 M1, other kinds)
def _workflow_record(previous: bool) -> dict:
    baseline = {"deployed_workflow_name": "SO Approval", "had_active_workflow": previous,
                "previous_workflow_name": "SO Old" if previous else None}
    outcome = {"status": "APPLIED", "success": True, "disposition": "WORKFLOW_STATE_MACHINE_ACTIVATED",
               "workflow_name": "SO Approval"}
    return {"deployment_id": "dep_wf_k1", "idempotency_key": "key-wf", "payload_hash": "h-wf", "site_id": "site_a",
            "doctype": "Sales Order", "fieldname": "", "status": "APPLIED", "deployment_type": "workflow",
            "workflow_name": "SO Approval", "baseline_snapshot": baseline, "outcome": outcome}


def _field_record() -> dict:
    return {"deployment_id": "dep_cf_k1", "idempotency_key": "key-cf", "payload_hash": "h-cf", "site_id": "site_a",
            "doctype": "Item", "fieldname": "custom_note", "status": "APPLIED",
            "outcome": {"status": "APPLIED", "success": True, "disposition": "CUSTOM_FIELD_CREATED"}}


class _OtherKinds(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)

    def seed(self, record: dict) -> dict:
        self.adapter.audit_journal[record["deployment_id"]] = json.loads(json.dumps(record))
        self.adapter.idempotency_store[(record["site_id"], record["idempotency_key"])] = {
            "outcome": dict(record["outcome"]), "payload_hash": record["payload_hash"]}
        return record

    def workflows(self, previous: bool = True) -> None:
        self.adapter.workflows["SO Approval"] = {"document_type": "Sales Order", "is_active": 1}
        if previous:
            self.adapter.workflows["SO Old"] = {"document_type": "Sales Order", "is_active": 0}

    def revert(self, dep: str, user: str = UNDOER) -> dict:
        with signed_in(user):
            return revert_configuration_change(dep, adapter=self.adapter, caller_roles=ADMIN)

    def assert_given_back(self, rb: dict, record: dict) -> None:
        dep, doctype = record["deployment_id"], record["doctype"]
        self.assertEqual((rb["status"], rb["reason_code"], rb["disposition"]),
                         ("FAILED_CLEAN", "revert_failed_clean", "REVERT_FAILED_CLEAN"), rb)
        self.assertIn("can be sent again", rb["reason"])
        row = self.adapter.audit_journal[dep]
        self.assertEqual((row["status"], row["outcome"]), ("APPLIED", record["outcome"]),
                         "the outcome goes back exactly, with no line naming a user")
        stored = self.adapter.idempotency_store[(record["site_id"], record["idempotency_key"])]
        self.assertEqual((stored["outcome"], stored["payload_hash"]), (record["outcome"], record["payload_hash"]))
        self.assertNotIn(UNDOER, json.dumps(self.adapter.audit_journal, default=str))
        self.assertIs(self.adapter.is_target_in_recovery_required("site_a", doctype), False, "the type is held")

    def assert_held(self, rb: dict, dep: str, doctype: str, code: str = "revert_failed") -> None:
        self.assertEqual((rb["status"], rb["reason_code"]), ("RECOVERY_REQUIRED", code), rb)
        self.assertEqual(self.adapter.audit_journal[dep]["status"], "RECOVERY_REQUIRED")
        self.assertIs(self.adapter.is_target_in_recovery_required("site_a", doctype), True)


class TestItem3AWorkflowUndo(_OtherKinds):
    def test_a_first_write_that_wrote_nothing_gives_the_type_back(self) -> None:
        for previous in (True, False):
            with self.subTest(previous=previous):
                self.setUp()
                record = self.seed(_workflow_record(previous))
                self.workflows(previous)
                before = json.dumps(self.adapter.workflows, sort_keys=True)
                self.adapter.set_workflow_active = lambda *_a, **_k: _raise(LOCK_TIMEOUT)
                self.assert_given_back(self.revert("dep_wf_k1"), record)
                self.assertEqual(json.dumps(self.adapter.workflows, sort_keys=True), before)

    def test_a_second_write_that_fails_after_the_first_returned_stays_held(self) -> None:
        self.seed(_workflow_record(True))
        self.workflows()
        calls = []

        def second_fails(name, active):
            calls.append(name)
            if len(calls) == 2:
                raise RuntimeError("engine down")  # the first one wrote nothing here (a double): still held

        self.adapter.set_workflow_active = second_fails
        self.assert_held(self.revert("dep_wf_k1"), "dep_wf_k1", "Sales Order")

    def test_a_write_that_landed_and_then_raised_stays_held(self) -> None:
        self.seed(_workflow_record(False))
        self.workflows(False)
        real = self.adapter.set_workflow_active

        def lands_then_raises(name, active):
            real(name, active)
            raise RuntimeError("connection lost after the write")

        self.adapter.set_workflow_active = lands_then_raises
        self.assert_held(self.revert("dep_wf_k1"), "dep_wf_k1", "Sales Order")

    def test_a_target_that_cannot_be_read_back_stays_held(self) -> None:
        self.seed(_workflow_record(False))
        self.workflows(False)
        reads = []

        def read(*a):
            reads.append(a)
            if len(reads) > 1:
                raise RuntimeError("read failed")
            return FrappeDeploymentAdapter.read_apply_target(self.adapter, *a)

        self.adapter.read_apply_target = read
        self.adapter.set_workflow_active = lambda *_a, **_k: _raise(LOCK_TIMEOUT)
        self.assert_held(self.revert("dep_wf_k1"), "dep_wf_k1", "Sales Order")
        self.assertEqual(reads[0][:3], ("workflow", "Sales Order", "SO Approval"), "the target read under the lock")

    def test_a_give_back_that_cannot_be_written_stays_held(self) -> None:
        self.seed(_workflow_record(False))
        self.workflows(False)
        real, sent = self.adapter.persist_guarded_outcome, []

        def second_fails(dep, rec):
            sent.append(rec["outcome"]["status"])
            if len(sent) == 2:
                raise RuntimeError("audit write failed")
            return real(dep, rec)

        self.adapter.persist_guarded_outcome = second_fails
        self.adapter.set_workflow_active = lambda *_a, **_k: _raise(LOCK_TIMEOUT)
        rb = self.revert("dep_wf_k1")
        self.assertEqual(sent, ["RECOVERY_REQUIRED", "APPLIED", "RECOVERY_REQUIRED"], "hold, give back, held again")
        self.assert_held(rb, "dep_wf_k1", "Sales Order")


class TestItem3APropertyUndo(_OtherKinds):
    def apply(self, key: str = "key-ps-k1") -> dict:
        return apply_property_setter_change(
            doctype="Item", deployment_id="dep_ps_k1", fieldname="item_name", property_name="bold", value="1",
            property_type="Check", adapter=self.adapter, user_roles=ADMIN, site_id="site_a", idempotency_key=key)

    def test_restore_or_delete_that_wrote_nothing_gives_the_type_back_and_a_replay_names_nobody(self) -> None:
        for had_baseline in (False, True):
            with self.subTest(had_baseline=had_baseline):
                self.setUp()
                if had_baseline:
                    self.adapter.property_setters[("Item", "item_name", "bold")] = {"value": "0",
                                                                                     "property_type": "Check"}
                self.assertEqual(self.apply()["status"], "APPLIED")
                record = json.loads(json.dumps(self.adapter.audit_journal["dep_ps_k1"], default=str))
                before = dict(self.adapter.property_setters)
                for write in ("apply_property_setter", "delete_property_setter"):
                    setattr(self.adapter, write, lambda *_a, **_k: _raise(LOCK_TIMEOUT))
                self.assert_given_back(self.revert("dep_ps_k1"), {**record, "outcome": record["outcome"]})
                self.assertEqual(self.adapter.property_setters, before)
                replay = self.apply()
                self.assertEqual(replay["status"], "APPLIED", replay)
                self.assertNotIn(UNDOER, json.dumps(replay, default=str))
                self.assertNotIn("failed_revert", replay)

    def test_a_virtual_field_refusal_before_the_write_stays_held(self) -> None:
        """SEC-021 round 10 asks it (`test_sec_021_virtual_field_options` test 8): not a write failure."""
        self.adapter.property_setters[("Item", "item_name", "options")] = {"value": "A", "property_type": "Text"}
        out = apply_property_setter_change(
            doctype="Item", deployment_id="dep_ps_v1", fieldname="item_name", property_name="options", value="B",
            property_type="Text", adapter=self.adapter, user_roles=ADMIN, site_id="site_a")
        self.assertEqual(out["status"], "APPLIED", out)
        self.adapter.property_setters[("Item", "item_name", "is_virtual")] = {"value": "1"}
        self.assert_held(self.revert("dep_ps_v1"), "dep_ps_v1", "Item")


class TestItem3AFieldQuarantine(_OtherKinds):
    def test_a_first_write_that_wrote_nothing_gives_the_type_back(self) -> None:
        record = self.seed(_field_record())
        reads = []
        real_read = self.adapter.read_apply_target
        self.adapter.read_apply_target = lambda *a: reads.append(a) or real_read(*a)
        self.adapter.apply_property_setter = lambda *_a, **_k: _raise(LOCK_TIMEOUT)
        self.assert_given_back(self.revert("dep_cf_k1"), record)
        self.assertEqual({a[:5] for a in reads}, {("property_setter", "Item", None, "custom_note", "hidden")})

    def test_a_second_write_that_fails_stays_held(self) -> None:
        self.seed(_field_record())
        real, calls = self.adapter.apply_property_setter, []

        def second_fails(**kw):
            calls.append(kw["property_name"])
            if len(calls) == 2:
                raise LOCK_TIMEOUT
            return real(**kw)

        self.adapter.apply_property_setter = second_fails
        self.assert_held(self.revert("dep_cf_k1"), "dep_cf_k1", "Item")
        self.assertEqual(calls, ["hidden", "reqd"])


# ---------------------------------------------------------------------------------- item 4 (the undo's own lock wait)
class TestItem4TheUndosOwnLockWait(_Door, _OtherKinds):
    def setUp(self) -> None:
        _Door.setUp(self)

    def test_a_report_row_lock_not_granted_is_a_plain_retry_with_nothing_held(self) -> None:
        self.assertEqual(self.call("dep_rep_q1", roles=["Accounts User"])["status"], "APPLIED")
        with mock.patch.object(self.adapter, "set_report_disabled",
                               lambda name, *_a, **_k: _raise(ReportWriteNotStarted(name))):
            rb = self.revert("dep_rep_q1")
        self.assertEqual((rb["status"], rb["reason_code"]), ("FAILED_CLEAN", "report_reread_failed"), rb)
        self.assertIn("can be sent again", rb["reason"])
        self.assertEqual(self.adapter.audit_journal["dep_rep_q1"]["status"], "APPLIED")
        self.assertIs(self.adapter.is_target_in_recovery_required("site_a", "Sales Invoice"), False)

    def test_a_lock_wait_time_that_cannot_be_set_is_refused_before_the_hold(self) -> None:
        self.seed(_workflow_record(False))
        self.workflows(False)
        set_to = []
        real = self.adapter.set_lock_wait_timeout
        self.adapter.set_lock_wait_timeout = lambda seconds: set_to.append(seconds) or real(seconds)
        self.adapter.set_workflow_active = lambda *_a, **_k: self.fail("written")
        with mock.patch.object(self.adapter, "persist_guarded_outcome", lambda *_a: self.fail("a hold was written")):
            with mock.patch.object(self.adapter, "set_lock_wait_timeout", lambda _s: _raise(RuntimeError("no"))):
                rb = self.revert("dep_wf_k1")
        self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "lock_timeout_not_effective"), rb)
        self.assertEqual(self.adapter.audit_journal["dep_wf_k1"]["status"], "APPLIED")
        self.adapter.set_workflow_active = FrappeDeploymentAdapter.set_workflow_active.__get__(self.adapter)
        self.assertEqual(self.revert("dep_wf_k1")["status"], "ROLLED_BACK")
        self.assertEqual(set_to, [5], "the undo sets its own lock wait, the default 5 s")
        self.seed(_workflow_record(False))
        with signed_in(UNDOER):
            rb = revert_configuration_change("dep_wf_k1", adapter=self.adapter, caller_roles=ADMIN, lock_wait_seconds=0)
        self.assertEqual((rb["status"], set_to[-1]), ("ROLLED_BACK", 1), "a wait of 0 still works, set as 1 s")

    def test_a_hold_that_raised_on_a_session_then_lost_says_it_may_be_held(self) -> None:
        for kind, dep in (("report", "dep_rep_q2"), ("workflow", "dep_wf_k1")):
            with self.subTest(kind=kind):
                self.setUp()
                if kind == "report":
                    self.assertEqual(self.call(dep, roles=["Accounts User"])["status"], "APPLIED")
                else:
                    self.seed(_workflow_record(False))
                    self.workflows(False)
                real = self.adapter.persist_guarded_outcome

                def lands_then_session_lost(d, rec):
                    real(d, rec)
                    self.adapter.mark_session_unusable()
                    raise RuntimeError("connection lost after the commit")

                self.adapter.persist_guarded_outcome = lands_then_session_lost
                rb = self.revert(dep)
                self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "engine_unavailable"), rb)
                self.assertIn("may be held", rb["reason"])
                self.assertNotIn("could not be recorded", rb["reason"])
                self.assertEqual(self.adapter.audit_journal[dep]["status"], "RECOVERY_REQUIRED", "it did land")

    def test_a_landed_hold_on_a_usable_session_is_given_back_for_every_kind(self) -> None:
        cases = (("workflow", _workflow_record(False), self.workflows), ("field", _field_record(), lambda: None))
        for kind, rec, seed_engine in cases:
            with self.subTest(kind=kind):
                self.setUp()
                record = self.seed(rec)
                seed_engine()
                dep, real, sent = record["deployment_id"], self.adapter.persist_guarded_outcome, []

                def lands_then_raises(d, out, _real=real, _sent=sent):
                    _real(d, out)
                    _sent.append(out["outcome"]["status"])
                    if len(_sent) == 1:
                        raise RuntimeError("connection hiccup after the commit")

                self.adapter.persist_guarded_outcome = lands_then_raises
                rb = self.revert(dep)
                self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "engine_unavailable"), rb)
                self.assertEqual(sent, ["RECOVERY_REQUIRED", "APPLIED"], "the landed hold was given back")
                row = self.adapter.audit_journal[dep]
                self.assertEqual((row["status"], row["outcome"]), ("APPLIED", record["outcome"]))
                self.assertIs(self.adapter.is_target_in_recovery_required("site_a", record["doctype"]), False)

    def test_another_kind_s_hold_that_raised_on_an_unreadable_row_names_that_it_may_have_landed(self) -> None:
        self.seed(_workflow_record(False))
        self.workflows(False)
        failed, real_read = [], rollback_engine._read_record
        self.adapter.persist_guarded_outcome = lambda *_a, **_k: failed.append(1) or _raise(RuntimeError("hold"))
        with mock.patch.object(rollback_engine, "_read_record",
                               lambda db, dep: _raise(RuntimeError("unreadable")) if failed else real_read(db, dep)):
            rb = self.revert("dep_wf_k1")
        self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "engine_unavailable"), rb)
        self.assertIn("If its write went through after all", rb["reason"])
        self.assertEqual(self.adapter.audit_journal["dep_wf_k1"]["status"], "APPLIED")


if __name__ == "__main__":
    unittest.main()
