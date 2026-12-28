"""BPL-033, the slice after #1042 (ADR-0161): who may change or undo a report through the direct endpoints.

A (#979 M2, #1042 review, item 4): a definition on another record type than the call's `doctype` is refused before any lock or
intent (`report_other_record_type`), also for a new report; the undo of a report a deployment wrote on another type, or
whose earlier version goes back to one, is refused before its hold.
B (#1042 review, question 2; #1064 round 1): the direct endpoint refuses a report, new name or existing, that a deployment with an
adapter id names (applied, or held with a stored outcome naming it: `report_plan_only`); the direct undo of an adapter's
change stays refused (`adapter_rollback_only`).
E (fix-check of #1042, New Low): the outcome status check and the Custom Role readers of `report_differs_from_last_write`.
D (slice D): Q-962 (no Sales Manager at either door), an unnamed held plan step refuses both doors, the undo counts a
held later deployment, a lost earlier copy, the order of the undo's refusals and the host-name row (Low 4), who and
which version a revert keeps (Low 15), the owner text of an unreadable record, and the audit table's status lists run
on SQLite.

Offline, in-memory adapter plus one fake of the audit table's SQL. Synthetic data.
"""
from __future__ import annotations

import json
import sqlite3
import types
import unittest
from unittest import mock

from change_engine.api.endpoints import FrappeDeploymentAdapter, apply_report_change, revert_configuration_change
from change_engine.guarded_apply import rollback_engine
from change_engine.guarded_apply.report_engine import execute_report_deployment, report_fingerprint

ADMIN = ["System Manager"]
NAME = "receivables_aging"
ADAPTER_ID = "dep_rep_0123456789abcdef0123456789abcdef"


def definition(roles=("Accounts User",), ref_doctype="Sales Invoice") -> dict:
    return {"report_name": NAME, "ref_doctype": ref_doctype, "columns": [{"fieldname": "name"}], "roles": list(roles)}


class _Memory(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)

    def direct(self, dep: str, doctype: str = "Sales Invoice", **kw) -> dict:
        return apply_report_change(doctype=doctype, deployment_id=dep, report_def=definition(**kw), adapter=self.adapter,
                                   user_roles=ADMIN, site_id="site_a")

    def unguarded(self, dep: str, doctype: str = "Sales Invoice", **kw) -> dict:
        """A write without the direct endpoint's checks: the adapter's path (with its id), or a direct call recorded
        before ADR-0161."""
        out = execute_report_deployment(self.adapter, dep, "site_a", doctype, definition(**kw), user_roles=ADMIN)
        self.assertEqual(out["status"], "APPLIED", out)
        return out

    def state(self) -> tuple:
        return json.dumps(self.adapter.reports, sort_keys=True), json.dumps(self.adapter.audit_journal, sort_keys=True,
                                                                             default=str)

    def assert_refused(self, out: dict, code: str, before: tuple) -> None:
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", code), out)
        self.assertNotIn("Sales Invoice", out["reason"], "the text names no stored value")
        self.assertEqual(self.state(), before, "something was written")


class TestANewReportOnAnotherRecordType(_Memory):
    def test_refused_before_the_locks_and_any_intent_also_under_a_hold(self) -> None:
        for held in (False, True):
            with self.subTest(held=held):
                self.setUp()
                if held:
                    self.adapter.audit_journal["dep_held"] = {"deployment_id": "dep_held", "site_id": "site_a",
                                                              "doctype": "Sales Invoice", "status": "RECOVERY_REQUIRED"}
                locks = []
                self.adapter.acquire_advisory_lock = lambda *a, **k: locks.append(a) or True
                before = self.state()
                out = self.direct("dep_rep_a1", doctype="Item")
                self.assert_refused(out, "report_other_record_type", before)
                self.assertEqual((out["disposition"], out["stage"]), ("REPORT_OTHER_RECORD_TYPE", "VALIDATE"))
                self.assertEqual(locks, [], "a lock was taken")
                self.assertNotIn(NAME, self.adapter.reports)

    def test_the_same_type_and_a_definition_without_a_type_still_apply(self) -> None:
        self.assertEqual(self.direct("dep_rep_a2", doctype="Sales Invoice")["status"], "APPLIED")
        self.setUp()
        out = apply_report_change(doctype="Item", deployment_id="dep_rep_a3", report_def={
            "report_name": NAME, "columns": [{"fieldname": "name"}], "roles": ["Accounts User"]}, adapter=self.adapter,
            user_roles=ADMIN, site_id="site_a")
        self.assertEqual((out["status"], self.adapter.reports[NAME]["ref_doctype"]), ("APPLIED", "Item"), out)


class TestAnUndoOnAnotherRecordType(_Memory):
    def assert_undo_refused(self, dep: str) -> None:
        before = self.state()
        rb = revert_configuration_change(dep, adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual((rb["status"], rb.get("reason_code")), ("REJECTED", "report_other_record_type"), rb)
        self.assertNotIn("Sales Invoice", rb["reason"])
        self.assertEqual(self.state(), before, "a hold or a write was left")

    def test_a_new_report_an_older_call_made_on_another_type_is_not_switched_off(self) -> None:
        self.unguarded("dep_rep_old1", doctype="Item")  # Item in the call, Sales Invoice in the definition
        self.assert_undo_refused("dep_rep_old1")
        # the runbook's way on: a direct change naming the report's own type for both is accepted
        self.assertEqual(self.direct("dep_rep_a0", roles=("Auditor",))["status"], "APPLIED")

    def test_a_change_that_moved_the_report_does_not_go_back_onto_the_old_type(self) -> None:
        # #979 M2: the earlier version is on Customer, the deployment (and its lock and hold check) on Sales Invoice
        self.unguarded("dep_rep_old2", doctype="Customer", ref_doctype="Customer")
        self.unguarded("dep_rep_old3", roles=("Auditor",))
        self.assert_undo_refused("dep_rep_old3")

    def test_an_undo_on_the_same_type_still_goes_back(self) -> None:
        self.assertEqual(self.direct("dep_rep_a4")["status"], "APPLIED")
        self.assertEqual(self.direct("dep_rep_a5", roles=("Auditor",))["status"], "APPLIED")
        rb = revert_configuration_change("dep_rep_a5", adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual(rb["disposition"], "PREVIOUS_REPORT_RESTORED", rb)


class TestBAReportTheAdapterMadeOrChanged(_Memory):
    def test_a_report_the_adapter_made_is_refused_before_any_intent(self) -> None:
        self.unguarded(ADAPTER_ID)
        before = self.state()
        out = self.direct("dep_rep_b1", roles=("Auditor",))
        self.assert_refused(out, "report_plan_only", before)
        self.assertEqual((out["disposition"], out["stage"]), ("REPORT_PLAN_ONLY", "INSPECT"))
        self.assertIn("plan", out["reason"])

    def test_a_report_the_adapter_changed_after_our_call_is_refused(self) -> None:
        self.assertEqual(self.direct("dep_rep_b2")["status"], "APPLIED")
        self.unguarded(ADAPTER_ID, roles=("Auditor",))
        self.assert_refused(self.direct("dep_rep_b3", roles=("Sales User",)), "report_plan_only", self.state())

    def test_an_eight_digit_adapter_id_counts_and_a_rolled_back_row_does_not(self) -> None:
        self.unguarded("dep_rep_00000042")
        self.assert_refused(self.direct("dep_rep_b4", roles=("Auditor",)), "report_plan_only", self.state())
        self.adapter.audit_journal["dep_rep_00000042"]["status"] = "ROLLED_BACK"
        self.adapter.audit_journal["dep_rep_00000042"]["outcome"]["disposition"] = "REPORT_DISABLED"
        self.adapter.reports[NAME]["disabled"] = 1
        self.assertNotEqual(self.direct("dep_rep_b5").get("reason_code"), "report_plan_only")

    def test_a_failed_missing_or_unclear_lookup_refuses(self) -> None:
        self.assertEqual(self.direct("dep_rep_b6")["status"], "APPLIED")

        def broken(*_a, **_k):
            raise ConnectionError("lost")

        for lookup, code in ((broken, "engine_unavailable"), (None, "engine_unavailable"),
                             (lambda *_a: None, "engine_unavailable"), (lambda *_a: 0, "engine_unavailable"),
                             (lambda *_a: 1, "engine_unavailable")):
            with self.subTest(code=code, lookup=lookup):
                self.adapter.report_named_by_adapter = lookup
                self.assert_refused(self.direct("dep_rep_b7", roles=("Auditor",)), code, self.state())

    def test_our_own_report_with_no_adapter_row_still_changes(self) -> None:
        self.assertEqual(self.direct("dep_rep_b8")["status"], "APPLIED")
        self.assertEqual(self.direct("dep_rep_b9", roles=("Auditor",))["status"], "APPLIED")


class TestBANameThePlanUsedIsNotMadeAgainDirectly(_Memory):
    """#1064 round 1, Medium 1: the adapter lookup runs for a new name too (deleted or renamed away by a person)."""

    def test_a_plan_report_deleted_or_renamed_away_is_not_made_again(self) -> None:
        for gone in ("deleted", "renamed"):
            with self.subTest(gone=gone):
                self.setUp()
                self.unguarded(ADAPTER_ID)
                row = self.adapter.reports.pop(NAME)
                if gone == "renamed":
                    self.adapter.reports["aging_old"] = {**row, "name": "aging_old"}
                before = self.state()
                self.assert_refused(self.direct("dep_rep_m1", roles=("Auditor",)), "report_plan_only", before)

    def test_an_honest_new_name_still_applies_and_a_failed_lookup_is_retryable(self) -> None:
        real = self.adapter.report_named_by_adapter

        def broken(*_a, **_k):
            raise ConnectionError("lost")

        self.adapter.report_named_by_adapter = broken
        self.assert_refused(self.direct("dep_rep_m2"), "engine_unavailable", self.state())
        self.adapter.report_named_by_adapter = real
        self.assertEqual(self.direct("dep_rep_m2")["status"], "APPLIED")

    def test_a_held_adapter_row_on_another_type_counts_when_its_outcome_names_the_report(self) -> None:
        """Low 2 (hand-set state): a failed adapter apply stores its outcome, name included, as RECOVERY_REQUIRED; the
        hold covers its own type only. Slice D (ADR-0161 must-close): an intent row (PREPARED, no outcome) or a held row
        with no name refuses every call of the site (`recovery_hold`) until it is recovered."""
        self.assertEqual(self.direct("dep_rep_h1")["status"], "APPLIED")
        journal = self.adapter.audit_journal
        for dep, status, outcome in (("dep_rep_00000077", "PREPARED", None), ("dep_rep_00000078", "RECOVERY_REQUIRED",
                                     {"status": "RECOVERY_REQUIRED", "reason": "finalize"})):
            journal[dep] = {"status": status, "site_id": "site_a", "doctype": "Item", "outcome": outcome}
            out = self.direct("dep_rep_h2", roles=("Auditor",))
            self.assert_refused(out, "recovery_hold", self.state())
            self.assertEqual(out["disposition"], "PLAN_REPORT_STEP_HELD")
            del journal[dep]
        self.assertEqual(self.direct("dep_rep_h2", roles=("Auditor",))["status"], "APPLIED")
        journal["dep_rep_00000079"] = {"status": "RECOVERY_REQUIRED", "site_id": "site_a", "doctype": "Item",
                                       "outcome": {"status": "RECOVERY_REQUIRED", "report_name": NAME}}
        self.assert_refused(self.direct("dep_rep_h3", roles=("Sales User",)), "report_plan_only", self.state())

    def test_the_lookup_is_asked_with_the_stored_name(self) -> None:
        self.assertEqual(self.direct("dep_rep_m3")["status"], "APPLIED")
        self.adapter.reports[NAME]["name"] = "Receivables_Aging"
        asked = []
        self.adapter.report_named_by_adapter = lambda _site, name: asked.append(name) or False
        self.direct("dep_rep_m4", roles=("Auditor",))
        self.assertEqual(asked, ["Receivables_Aging"])


class TestBTheDirectUndoOfAnAdapterChange(_Memory):
    def test_an_adapter_deployment_is_refused_by_the_revert_endpoint(self) -> None:
        self.unguarded(ADAPTER_ID)
        before = self.state()
        rb = revert_configuration_change(ADAPTER_ID, adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "adapter_rollback_only"), rb)
        self.assertEqual(self.state(), before)

    def test_our_older_change_is_not_undone_over_a_later_adapter_change(self) -> None:
        self.assertEqual(self.direct("dep_rep_c1")["status"], "APPLIED")
        self.assertEqual(self.direct("dep_rep_c2", roles=("Auditor",))["status"], "APPLIED")
        self.unguarded(ADAPTER_ID, roles=("Sales User",))
        before = self.state()
        rb = revert_configuration_change("dep_rep_c2", adapter=self.adapter, caller_roles=ADMIN)
        # slice D: the later deployment is named first (it also changed the report)
        self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "report_newer_deployment"), rb)
        self.assertEqual(self.state(), before)

    def test_undoing_an_older_direct_change_of_an_adapter_report_puts_the_approved_version_back(self) -> None:
        """Accepted (ADR-0161): the undo writes back what stood before that direct change, here what the adapter
        wrote (only so when nothing else changed the report in between)."""
        self.unguarded(ADAPTER_ID)
        approved = report_fingerprint(self.adapter.get_report_state(NAME))
        self.unguarded("dep_rep_old4", roles=("Auditor",))  # a direct change recorded before ADR-0161
        rb = revert_configuration_change("dep_rep_old4", adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual(rb["disposition"], "PREVIOUS_REPORT_RESTORED", rb)
        self.assertEqual(report_fingerprint(self.adapter.get_report_state(NAME)), approved)


class _Live(unittest.TestCase):
    def adapter(self, rows):
        sent = []

        def sql(query, params=None, **_k):
            if "CREATE TABLE" in query:
                return []
            sent.append((query, params))
            return rows

        module = types.SimpleNamespace(db=types.SimpleNamespace(sql=sql), local=types.SimpleNamespace(site=None))
        return FrappeDeploymentAdapter(frappe_module=module, in_memory=False, use_shared_state=False), sent


class TestBTheLiveLookup(_Live):
    def test_an_applied_adapter_row_naming_the_report_counts(self) -> None:
        named = json.dumps({"status": "APPLIED", "report_name": NAME})
        adapter, sent = self.adapter([("dep_rep_0123456789ab", "{not json", "APPLIED"), (ADAPTER_ID, named, "APPLIED")])
        self.assertIs(adapter.report_named_by_adapter("site_a", NAME), True)
        self.assertEqual(sent[-1][1], ("site_a", "dep_rep_%"))  # the status list: TestDStatusListsOnSqlite

    def test_a_direct_row_another_kind_another_name_or_a_held_row_naming_none_does_not(self) -> None:
        for rows in ([("dep_rep_0123456789ab", json.dumps({"status": "APPLIED", "report_name": NAME}), "APPLIED")],
                     [("dep_wf_0123456789abcdef0123456789abcdef", "{not json", "APPLIED")],
                     [(ADAPTER_ID, json.dumps({"status": "APPLIED", "report_name": "other"}), "APPLIED")],
                     [(ADAPTER_ID, None, "PREPARED"), (ADAPTER_ID, "{not json", "RECOVERY_REQUIRED")], []):
            with self.subTest(rows=rows):
                adapter, _ = self.adapter(rows)
                self.assertIs(adapter.report_named_by_adapter("site_a", NAME), False)

    def test_an_unreadable_adapter_row_or_a_row_of_another_shape_raises(self) -> None:
        for rows in ([(ADAPTER_ID, "{not json", "APPLIED")], [(ADAPTER_ID, None, "APPLIED")],
                     [(ADAPTER_ID,)], [None]):
            with self.subTest(rows=rows):
                adapter, _ = self.adapter(rows)
                with self.assertRaises(Exception):
                    adapter.report_named_by_adapter("site_a", NAME)


    def test_any_adapter_row_counts_a_held_one_and_another_spelling_too(self) -> None:
        """#1064 round 1: Low 4 (only the second of two adapter rows names it), Low 2 (a held row that names it), and
        letter case and outer spaces folded."""
        other = json.dumps({"status": "APPLIED", "report_name": "other"})
        for second in ((ADAPTER_ID, json.dumps({"status": "APPLIED", "report_name": NAME}), "APPLIED"),
                       (ADAPTER_ID, json.dumps({"status": "RECOVERY_REQUIRED", "report_name": NAME}),
                        "RECOVERY_REQUIRED"),
                       (ADAPTER_ID, json.dumps({"status": "APPLIED", "report_name": f" {NAME.upper()} "}), "APPLIED")):
            with self.subTest(second=second):
                adapter, _ = self.adapter([("dep_rep_00000042", other, "APPLIED"), second])
                self.assertIs(adapter.report_named_by_adapter("site_a", NAME), True)


class TestEOurLastWriteCompare(_Live):
    def test_an_applied_row_whose_outcome_is_not_applied_does_not_decide(self) -> None:
        row = {"name": NAME, "ref_doctype": "Sales Invoice", "roles": [{"role": "Accounts User"}]}
        same = report_fingerprint({**row, "custom_role_readers": []})

        def stored(status, fp):
            return ("APPLIED", json.dumps({"status": status, "report_name": NAME, "written_report": fp}))

        adapter, _ = self.adapter([stored("PREPARED", {**same, "disabled": 1}), stored("APPLIED", same)])
        adapter._custom_role_readers = lambda _name: []
        self.assertIs(adapter.report_differs_from_last_write("site_a", row), False)

    def test_a_custom_role_reader_change_after_our_write_is_refused(self) -> None:
        memory = _Memory()
        memory.setUp()
        self.assertEqual(memory.direct("dep_rep_e1")["status"], "APPLIED")
        memory.adapter.report_custom_roles[NAME] = ["Accounts Manager"]
        out = memory.direct("dep_rep_e2", roles=("Auditor",))
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", "report_changed"), out)
        memory.adapter.report_custom_roles[NAME] = []
        self.assertEqual(memory.direct("dep_rep_e3", roles=("Auditor",))["status"], "APPLIED")


HOST, TENANT = "t-alpha.localhost", "t_alpha"  # a tenant site's host name: the legacy spelling of its id


class _D(_Memory):
    def revert(self, dep: str, roles=ADMIN) -> dict:
        return revert_configuration_change(dep, adapter=self.adapter, caller_roles=list(roles))

    def hold(self, dep: str, status: str = "PREPARED", outcome=None, doctype: str = "Item") -> None:
        self.adapter.audit_journal[dep] = {"deployment_id": dep, "status": status, "site_id": "site_a",
                                           "doctype": doctype, "outcome": outcome}


class TestDQ962NoSalesManager(_D):
    def test_sales_manager_alone_may_neither_change_nor_undo_a_report(self) -> None:
        self.assertEqual(self.direct("dep_rep_q1")["status"], "APPLIED")
        before = self.state()
        out = apply_report_change(doctype="Sales Invoice", deployment_id="dep_rep_q2", report_def=definition(
            roles=("Auditor",)), adapter=self.adapter, user_roles=["Sales Manager"], site_id="site_a")
        rb = self.revert("dep_rep_q1", roles=["Sales Manager"])
        engine = execute_report_deployment(self.adapter, "dep_rep_q3", "site_a", "Sales Invoice", definition(),
                                           user_roles=["Sales Manager"])
        for answer in (out, rb, engine):
            self.assertEqual((answer["status"], answer["disposition"]), ("REJECTED", "UNAUTHORIZED_ROLE"), answer)
        self.assertIn("does not possess any authorized report deployment role", out["reason"], "the endpoint's own set")
        self.assertEqual(self.state(), before)
        for i, role in enumerate(("Finance Director", "Operations Director")):
            self.assertEqual(apply_report_change(doctype="Sales Invoice", deployment_id=f"dep_rep_q{4 + i}",
                                                 report_def=definition(roles=(role,)), adapter=self.adapter,
                                                 user_roles=[role], site_id="site_a")["status"], "APPLIED")
        self.assertEqual(self.revert("dep_rep_q5", roles=["Operations Director"])["status"], "ROLLED_BACK")


class TestDAnUnnamedHeldPlanStep(_D):
    def test_the_undo_refuses_while_one_exists_on_the_site(self) -> None:
        self.assertEqual(self.direct("dep_rep_u1")["status"], "APPLIED")
        self.hold("dep_rep_00000081")
        before = self.state()
        rb = self.revert("dep_rep_u1")
        self.assertEqual((rb["status"], rb["reason_code"], rb["disposition"]),
                         ("REJECTED", "recovery_hold", "PLAN_REPORT_STEP_HELD"), rb)
        self.assertEqual(self.state(), before)
        # a held direct row, or a plan step that names another report, does not count
        del self.adapter.audit_journal["dep_rep_00000081"]
        self.hold("dep_rep_00000082", outcome={"status": "RECOVERY_REQUIRED", "report_name": "other"})
        self.hold("dep_held_direct")
        self.assertEqual(self.revert("dep_rep_u1")["disposition"], "REPORT_DISABLED")


class TestDTheUndoCountsAHeldLaterDeployment(_D):
    def test_a_later_held_deployment_on_another_type_is_named(self) -> None:
        self.assertEqual(self.direct("dep_rep_l1")["status"], "APPLIED")
        for dep in ("dep_later_direct", "dep_rep_00000083"):
            with self.subTest(dep=dep):
                self.hold(dep, "RECOVERY_REQUIRED", {"status": "RECOVERY_REQUIRED", "report_name": NAME})
                before = self.state()
                rb = self.revert("dep_rep_l1")
                self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "report_newer_deployment"), rb)
                self.assertIn("held", rb["reason"])
                self.assertEqual(self.state(), before)
                del self.adapter.audit_journal[dep]
        self.assertEqual(self.revert("dep_rep_l1")["disposition"], "REPORT_DISABLED")


class TestDLaterDeploymentNamesFoldedAsTheDoorFolds(_D):
    def test_a_later_row_naming_the_report_in_another_case_or_with_spaces_counts(self) -> None:
        """#1120 Low 3: the undo compares names as the report door does (letter case and outer spaces folded)."""
        self.assertEqual(self.direct("dep_rep_f1")["status"], "APPLIED")
        for spelling in (NAME.upper(), f" {NAME} "):
            with self.subTest(spelling=spelling):
                self.hold("dep_rep_00000091", "RECOVERY_REQUIRED", {"status": "RECOVERY_REQUIRED", "report_name": spelling})
                self.assertEqual(self.adapter.later_report_deployments("site_a", NAME, "dep_rep_f1"), ["dep_rep_00000091"])
                before = self.state()
                rb = self.revert("dep_rep_f1")
                self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "report_newer_deployment"), rb)
                self.assertEqual(self.state(), before)
                del self.adapter.audit_journal["dep_rep_00000091"]
        self.hold("dep_rep_00000092", "RECOVERY_REQUIRED", {"status": "RECOVERY_REQUIRED", "report_name": 7})
        self.assertEqual(self.adapter.later_report_deployments("site_a", NAME, "dep_rep_f1"), [], "a name that is no text")


class TestDALostEarlierCopy(_D):
    def test_a_record_that_lost_its_report_copy_is_not_undone_as_a_new_report(self) -> None:
        self.assertEqual(self.direct("dep_rep_c3")["status"], "APPLIED")
        self.assertEqual(self.direct("dep_rep_c4", roles=("Auditor",))["status"], "APPLIED")
        rec = self.adapter.audit_journal["dep_rep_c4"]
        for lost in ({"had_existing_report": True, "previous_report_data": None}, {"previous_report_data": {}}):
            with self.subTest(lost=lost):
                rec["baseline_snapshot"] = {"deployed_report_name": NAME, **lost}
                before = self.state()
                rb = self.revert("dep_rep_c4")
                self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "report_unverifiable"), rb)
                self.assertEqual(self.state(), before)
                self.assertEqual(self.adapter.reports[NAME].get("disabled"), 0, "switched off as if new")


class TestDTheUndoOnALegacyHostRow(_D):
    def test_a_row_under_the_host_name_sees_a_later_deployment_under_the_tenant_id(self) -> None:
        """Low 4: the later deployment wrote the same content, so only the later-deployment check refuses."""
        self.adapter._frappe = types.SimpleNamespace(local=types.SimpleNamespace(site=HOST))
        for dep, site in (("dep_rep_h7", HOST), ("dep_rep_h8", TENANT)):
            self.assertEqual(execute_report_deployment(self.adapter, dep, site, "Sales Invoice", definition(),
                                                       user_roles=ADMIN)["status"], "APPLIED")
        rb = self.revert("dep_rep_h7")
        self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "report_newer_deployment"), rb)


class TestDANewNameInAnotherLetterCase(_D):
    def test_a_plan_report_s_name_in_another_case_is_plan_only_existing_or_deleted(self) -> None:
        self.unguarded(ADAPTER_ID)
        for deleted in (False, True):
            with self.subTest(deleted=deleted):
                if deleted:
                    self.adapter.reports.pop(NAME)
                before = self.state()
                out = apply_report_change(doctype="Sales Invoice", deployment_id="dep_rep_n1", report_def={
                    **definition(), "report_name": f" {NAME.upper()}"}, adapter=self.adapter, user_roles=ADMIN,
                    site_id="site_a")
                self.assert_refused(out, "report_plan_only", before)


class TestDWhoAndWhichVersion(_D):
    def test_a_finished_revert_keeps_the_user_and_the_version_and_a_retry_is_not_told_the_user(self) -> None:
        self.assertEqual(self.direct("dep_rep_w1")["status"], "APPLIED")
        written = self.adapter.audit_journal["dep_rep_w1"]["outcome"]["written_report"]
        session = types.SimpleNamespace(session=types.SimpleNamespace(user="owner@example.test"))
        with mock.patch.object(rollback_engine, "frappe", session):
            rb = self.revert("dep_rep_w1")
        stored = self.adapter.audit_journal["dep_rep_w1"]["outcome"]
        self.assertEqual((stored["reverted_by"], stored["taken_back_report"]), ("owner@example.test", written))
        self.assertNotIn("reverted_by", rb)
        # the live replay reads the row's own payload hash and its stored outcome (the memory store drops the hash)
        stored_hash = self.adapter.audit_journal["dep_rep_w1"]["payload_hash"]
        self.adapter.get_existing_deployment_by_idempotency = lambda *_a: {"payload_hash": stored_hash,
                                                                           "outcome": dict(stored)}
        replay = self.direct("dep_rep_w1")
        self.assertEqual(replay["status"], "ROLLED_BACK", replay)
        self.assertNotIn("reverted_by", replay)


class TestDAnUnreadableRecord(_D):
    def test_the_refusal_names_the_owner_and_says_a_retry_will_not_help(self) -> None:
        self.adapter.audit_journal[ADAPTER_ID] = {"deployment_id": ADAPTER_ID, "status": "APPLIED",
                                                  "site_id": "site_a", "doctype": "Item", "outcome": None}
        before = self.state()
        out = self.direct("dep_rep_r1")
        self.assert_refused(out, "engine_unavailable", before)
        self.assertIn("engine owner must repair", out["reason"])
        self.assertIn("will not help", out["reason"])
        self.assertNotIn("runbook", out["reason"], "an internal runbook is not named to the caller (#1120 Low 4)")


class TestDStatusListsOnSqlite(unittest.TestCase):
    """The audit table's queries run on SQLite (``%s`` as ``?``), so their status lists are tested by what they
    return, not by their text."""

    def adapter(self, rows):
        con = sqlite3.connect(":memory:")

        def sql(query, params=(), **_k):
            return [] if "CREATE TABLE" in query else con.execute(query.replace("%s", "?"), tuple(params)).fetchall()

        module = types.SimpleNamespace(db=types.SimpleNamespace(sql=sql), local=types.SimpleNamespace(site=None))
        adapter = FrappeDeploymentAdapter(frappe_module=module, in_memory=False, use_shared_state=False)
        con.execute(f"CREATE TABLE `{adapter.audit_table}` (deployment_id, site_id, doctype, fieldname, status, "
                    "outcome_json, created_at)")
        con.executemany(f"INSERT INTO `{adapter.audit_table}` VALUES (?, 'site_a', 'Item', ?, ?, ?, ?)", rows)
        return adapter

    def test_which_statuses_name_a_report_for_the_door(self) -> None:
        named = json.dumps({"status": "X", "report_name": NAME})
        for status, counts in (("APPLIED", True), ("PREPARED", True), ("RECOVERY_REQUIRED", True),
                               ("ROLLED_BACK", False), ("FAILED_CLEAN", False), ("EVIDENCE_BASELINE", False)):
            with self.subTest(status=status):
                adapter = self.adapter([(ADAPTER_ID, None, status, named, "1")])
                self.assertIs(adapter.report_named_by_adapter("site_a", NAME), counts)

    def test_which_held_plan_steps_name_no_report(self) -> None:
        reason = json.dumps({"status": "RECOVERY_REQUIRED", "reason": "x"})
        for row, held in (((ADAPTER_ID, None, "PREPARED", None, "1"), True),
                          ((ADAPTER_ID, None, "RECOVERY_REQUIRED", reason, "1"), True),
                          ((ADAPTER_ID, None, "RECOVERY_REQUIRED", json.dumps({"status": "X", "report_name": NAME}),
                           "1"), False),
                          (("dep_rep_0123456789ab", None, "PREPARED", None, "1"), False),
                          ((ADAPTER_ID, "posting_date", "PREPARED", None, "1"), False),
                          ((ADAPTER_ID, None, "APPLIED", None, "1"), False)):
            with self.subTest(row=row):
                self.assertIs(self.adapter([row]).adapter_report_held_unnamed("site_a"), held)

    def test_which_later_deployments_the_undo_counts(self) -> None:
        own = ("dep_own", None, "APPLIED", json.dumps({"status": "APPLIED", "report_name": NAME}), "2")
        named = json.dumps({"status": "X", "report_name": NAME})
        for row, later in ((("dep_x", None, "RECOVERY_REQUIRED", named, "3"), ["dep_x"]),
                           (("dep_x", None, "PREPARED", named, "3"), ["dep_x"]),
                           (("dep_x", None, "PREPARED", None, "3"), []),
                           (("dep_x", None, "FAILED_CLEAN", named, "3"), []),
                           (("dep_x", None, "APPLIED", named, "1"), []),
                           (("dep_x", None, "APPLIED", json.dumps({"status": "X", "report_name": NAME.upper()}), "3"),
                            ["dep_x"]),
                           (("dep_x", None, "PREPARED", json.dumps({"status": "X", "report_name": f" {NAME}"}), "3"),
                            ["dep_x"]),
                           (("dep_x", None, "APPLIED", json.dumps({"status": "X", "report_name": None}), "3"), [])):
            with self.subTest(row=row):
                self.assertEqual(self.adapter([own, row]).later_report_deployments("site_a", NAME, "dep_own"), later)
        with self.assertRaises(Exception):
            self.adapter([own, ("dep_x", None, "APPLIED", "{bad", "3")]).later_report_deployments("site_a", NAME,
                                                                                                    "dep_own")


if __name__ == "__main__":
    unittest.main()
