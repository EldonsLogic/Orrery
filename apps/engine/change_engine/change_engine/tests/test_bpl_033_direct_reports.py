"""BPL-033, the slice after #1042 (ADR-0161): who may change or undo a report through the direct endpoints.

A (#979 M2, #1042 review, item 4): a definition on another record type than the call's `doctype` is refused before any lock or
intent (`report_other_record_type`), also for a new report; the undo of a report a deployment wrote on another type, or
whose earlier version goes back to one, is refused before its hold.
B (#1042 review, question 2; #1064 round 1): the direct endpoint refuses a report, new name or existing, that a deployment with an
adapter id names (applied, or held with a stored outcome naming it: `report_plan_only`); the direct undo of an adapter's
change stays refused (`adapter_rollback_only`).
E (fix-check of #1042, New Low): the outcome status check and the Custom Role readers of `report_differs_from_last_write`.

Offline, in-memory adapter plus one fake of the audit table's SQL. Synthetic data.
"""
from __future__ import annotations

import json
import types
import unittest

from change_engine.api.endpoints import FrappeDeploymentAdapter, apply_report_change, revert_configuration_change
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
        hold covers its own type only. An intent row (PREPARED, no outcome) or a held row with no name is passed over."""
        self.assertEqual(self.direct("dep_rep_h1")["status"], "APPLIED")
        journal = self.adapter.audit_journal
        journal["dep_rep_00000077"] = {"status": "PREPARED", "site_id": "site_a", "doctype": "Item", "outcome": None}
        journal["dep_rep_00000078"] = {"status": "RECOVERY_REQUIRED", "site_id": "site_a", "doctype": "Item",
                                       "outcome": {"status": "RECOVERY_REQUIRED", "reason": "finalize"}}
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
        self.assertEqual(rb["status"], "REJECTED", rb)
        self.assertIn(rb["reason_code"], ("report_changed", "report_newer_deployment"), rb)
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
        query, params = sent[-1]
        self.assertIn("status IN ('APPLIED', 'PREPARED', 'RECOVERY_REQUIRED')", query)
        self.assertIn("COALESCE(fieldname, '') = ''", query)
        self.assertEqual(params, ("site_a", "dep_rep_%"))

    def test_a_direct_row_another_kind_another_name_or_another_spelling_does_not(self) -> None:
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


if __name__ == "__main__":
    unittest.main()
