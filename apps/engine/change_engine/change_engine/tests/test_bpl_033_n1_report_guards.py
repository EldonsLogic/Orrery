"""BPL-033, the slice after #985: the direct report endpoint and the revert endpoint (Eldon's #979 M4, M3 and L18).

M4: `apply_report_change` refuses, before any intent or write, an existing report of the same name that no report
deployment of this site made, or that is not a Report Builder report (`report_not_ours`, one fixed text). "Ours" is read
from the deployment records (`report_owned_here`), never from the name alone or a field a person can set.
L18: the direct endpoint reads the report again under a row lock just before its write (`report_changed`), so a person's
save in between ends clean (`REPORT_CHANGED`), never written over and never held.
M3 (Eldon, 2026-12-24, option 1): the revert endpoint refuses every change the adapter made (`adapter_rollback_only`); it
goes back only by the adapter's own rollback, which asks for approval.

Offline, in-memory adapter plus one fake of the audit table's SQL. Synthetic data.
"""
from __future__ import annotations

import json
import types
import unittest

from change_engine.api.endpoints import FrappeDeploymentAdapter, apply_report_change, revert_configuration_change
from change_engine.guarded_apply.report_engine import execute_report_deployment, report_fingerprint
from change_engine.guarded_apply.rollback_engine import adapter_made

ADMIN = ["System Manager"]
NAME = "receivables_aging"
HEX32 = "0123456789abcdef0123456789abcdef"


def definition(roles=("Accounts User",), name=NAME, ref_doctype="Sales Invoice") -> dict:
    return {"report_name": name, "ref_doctype": ref_doctype, "columns": [{"fieldname": "name"}], "roles": list(roles)}


def hand_report(**over) -> dict:
    row = {"report_name": NAME, "ref_doctype": "Sales Invoice", "report_type": "Report Builder", "is_standard": "No",
           "module": "Change Engine", "disabled": 0, "json": '{"columns": [["secret", "x"]]}',
           "roles": [{"role": "Accounts Manager"}]}
    return {**row, **over}


def endpoint(adapter, dep_id, **kw) -> dict:
    return apply_report_change(doctype="Sales Invoice", deployment_id=dep_id, report_def=definition(**kw), adapter=adapter,
                               user_roles=ADMIN, site_id="site_a")


class _Memory(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)

    def assert_not_ours(self, out: dict) -> None:
        self.assertEqual((out["status"], out["reason_code"], out["disposition"]),
                         ("REJECTED", "report_not_ours", "REPORT_NOT_OURS"), out)
        self.assertNotIn("secret", json.dumps(out), "the refusal carries nothing of the report")


class TestDirectEndpointRefusesAReportItDidNotMake(_Memory):
    def test_a_hand_made_report_of_the_same_name_is_refused_before_any_intent(self) -> None:
        self.adapter.reports[NAME] = hand_report()
        kept = json.dumps(self.adapter.reports, sort_keys=True)
        self.assert_not_ours(endpoint(self.adapter, "dep_rep_hand"))
        self.assertEqual(json.dumps(self.adapter.reports, sort_keys=True), kept)
        self.assertEqual(self.adapter.audit_journal, {}, "nothing was prepared")

    def test_the_caller_cannot_switch_the_check_off(self) -> None:
        self.adapter.reports[NAME] = hand_report()
        out = apply_report_change(doctype="Sales Invoice", deployment_id="dep_rep_hand", report_def=definition(),
                                  adapter=self.adapter, user_roles=ADMIN, site_id="site_a", refuse_unowned_report=False)
        self.assert_not_ours(out)

    def test_a_report_ours_by_record_but_no_longer_report_builder_is_refused(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_rep_n1a")["status"], "APPLIED")
        self.adapter.reports[NAME]["report_type"] = "Script Report"
        self.assert_not_ours(endpoint(self.adapter, "dep_rep_n1b", roles=("Auditor",)))

    def test_a_record_on_another_site_does_not_make_it_ours(self) -> None:
        out = apply_report_change(doctype="Sales Invoice", deployment_id="dep_rep_other_site", report_def=definition(),
                                  adapter=self.adapter, user_roles=ADMIN, site_id="site_b")
        self.assertEqual(out["status"], "APPLIED", out)
        self.assert_not_ours(endpoint(self.adapter, "dep_rep_n1c"))

    def test_our_own_report_is_changed_again(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_rep_n1d")["status"], "APPLIED")
        out = endpoint(self.adapter, "dep_rep_n1e", roles=("Auditor",))
        self.assertEqual(out["status"], "APPLIED", out)
        self.assertEqual(self.adapter.reports[NAME]["roles"], [{"role": "Auditor"}])

    def test_a_report_we_made_and_disabled_by_revert_is_ours_only_while_disabled(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_rep_n1f")["status"], "APPLIED")
        rb = revert_configuration_change("dep_rep_n1f", adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual((rb["status"], rb["disposition"]), ("ROLLED_BACK", "REPORT_DISABLED"), rb)
        self.adapter.reports[NAME]["disabled"] = 0  # a person switched it on again
        self.assert_not_ours(endpoint(self.adapter, "dep_rep_n1g"))
        self.adapter.reports[NAME]["disabled"] = 1
        self.assertEqual(endpoint(self.adapter, "dep_rep_n1h")["status"], "APPLIED")

    def test_a_person_s_report_put_back_by_a_revert_is_not_ours(self) -> None:
        self.adapter.reports[NAME] = hand_report()
        # an older write over it (the path without the check, as before this slice), then its revert puts it back
        out = execute_report_deployment(self.adapter, "dep_rep_old", "site_a", "Sales Invoice", definition(), user_roles=ADMIN)
        self.assertEqual(out["status"], "APPLIED", out)
        rb = revert_configuration_change("dep_rep_old", adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual(rb["disposition"], "PREVIOUS_REPORT_RESTORED", rb)
        self.assert_not_ours(endpoint(self.adapter, "dep_rep_n1i"))

    def test_a_failed_or_missing_ownership_lookup_refuses_and_writes_nothing(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_rep_n1j")["status"], "APPLIED")
        kept = json.dumps(self.adapter.reports, sort_keys=True)

        def broken(*_a, **_k):
            raise ConnectionError("lost")

        for lookup in (broken, None):
            with self.subTest(lookup=bool(lookup)):
                self.adapter.report_owned_here = lookup
                out = endpoint(self.adapter, f"dep_rep_n1k{int(bool(lookup))}", roles=("Auditor",))
                self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
                self.assertEqual(json.dumps(self.adapter.reports, sort_keys=True), kept)

    def test_a_new_report_needs_no_record(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_rep_n1l")["status"], "APPLIED")

    def test_the_exact_name_counts_not_another_letter_case(self) -> None:
        """#1042 round 1 (Low 5): the engine finds a report under any letter case; the row it gives back must carry
        exactly the requested name, even when the ownership lookup would say "ours"."""
        self.assertEqual(endpoint(self.adapter, "dep_rep_n1m")["status"], "APPLIED")
        stored = dict(self.adapter.get_report(NAME))
        self.adapter.get_report = lambda name: dict(stored) if name.lower() == NAME else None
        self.adapter.report_owned_here = lambda *_a: True
        out = apply_report_change(doctype="Sales Invoice", deployment_id="dep_rep_n1n",
                                  report_def=definition(name=NAME.upper()), adapter=self.adapter, user_roles=ADMIN,
                                  site_id="site_a")
        self.assert_not_ours(out)

    def test_only_a_lookup_answering_exactly_true_counts_as_ours(self) -> None:
        """#1042 round 1 (Low 5): a truthy answer that is not `True` (or `None`) is not "ours"."""
        self.assertEqual(endpoint(self.adapter, "dep_rep_n1o")["status"], "APPLIED")
        for answer in (1, "yes", None):
            with self.subTest(answer=answer):
                self.adapter.report_owned_here = lambda *_a, _x=answer: _x
                self.assert_not_ours(endpoint(self.adapter, "dep_rep_n1p", roles=("Auditor",)))


class TestOurReportStaysOnItsRecordType(_Memory):
    """#1042 round 1 (Medium 1): the locks and the hold check cover the requested `doctype` only, so the direct endpoint
    refuses, under the locks and before any intent, our report whose stored record type is not both the requested
    `doctype` and the definition's `ref_doctype` (`report_other_record_type`; the report is ours, so not
    `report_not_ours`)."""

    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(endpoint(self.adapter, "dep_rep_m1a")["status"], "APPLIED")

    def assert_refused(self, doctype: str, ref_doctype: str) -> None:
        reports, journal = json.dumps(self.adapter.reports, sort_keys=True), sorted(self.adapter.audit_journal)
        out = apply_report_change(doctype=doctype, deployment_id="dep_rep_m1b", report_def=definition(
            roles=("Auditor",), ref_doctype=ref_doctype), adapter=self.adapter, user_roles=ADMIN, site_id="site_a")
        self.assertEqual((out["status"], out.get("reason_code"), out.get("disposition")),
                         ("REJECTED", "report_other_record_type", "REPORT_OTHER_RECORD_TYPE"), out)
        self.assertNotIn("Sales Invoice", out["reason"], "the text does not name the stored type")
        self.assertEqual(json.dumps(self.adapter.reports, sort_keys=True), reports, "the report moved")
        self.assertEqual(sorted(self.adapter.audit_journal), journal, "an intent was written")

    def test_a_held_type_is_not_bypassed_by_a_call_naming_another_type(self) -> None:
        # the reviewer's probe: a held deployment on Sales Invoice, then a direct call with Customer for both
        self.adapter.audit_journal["dep_held"] = {"deployment_id": "dep_held", "site_id": "site_a",
                                                  "doctype": "Sales Invoice", "status": "RECOVERY_REQUIRED"}
        self.assert_refused("Customer", "Customer")

    def test_only_the_doctype_differs(self) -> None:
        self.assert_refused("Customer", "Sales Invoice")

    def test_only_the_ref_doctype_differs(self) -> None:
        self.assert_refused("Sales Invoice", "Customer")

    def test_a_stored_row_without_a_record_type_is_refused(self) -> None:
        del self.adapter.reports[NAME]["ref_doctype"]
        self.assert_refused("Sales Invoice", "Sales Invoice")

    def test_the_record_type_is_compared_exactly(self) -> None:
        # #1042 fix-check Low A: other capitals or a space name another type here; refused, never read as the same
        for doctype in ("sales invoice", "SALES INVOICE", "Sales Invoice ", " Sales Invoice"):
            with self.subTest(doctype=doctype):
                self.assert_refused(doctype, doctype)

    def test_the_same_type_still_applies(self) -> None:
        out = endpoint(self.adapter, "dep_rep_m1c", roles=("Auditor",))
        self.assertEqual(out["status"], "APPLIED", out)


class TestDirectEndpointsRefuseTheAdapterIdShapes(unittest.TestCase):
    """#1042 round 1 (Low 3): an id of the adapter's shape (or any `dep_fo_` id) would be refused by the revert endpoint
    (`adapter_rollback_only`), so a direct change under it could never go back there; the four direct endpoints refuse it
    before any work. Their own default ids still pass."""

    def test_every_prefix_and_both_suffix_shapes_are_refused_before_any_write(self) -> None:
        from change_engine.api import endpoints

        calls = {
            "field": lambda dep, a: endpoints.apply_configuration_change(
                doctype="Item", deployment_id=dep, field_def={"fieldname": "custom_n1", "fieldtype": "Data",
                                                              "label": "N1"}, adapter=a, user_roles=ADMIN, site_id="site_a"),
            "property": lambda dep, a: endpoints.apply_property_setter_change(
                doctype="Item", deployment_id=dep, fieldname="item_name", property_name="bold", value="1",
                property_type="Check", adapter=a, user_roles=ADMIN, site_id="site_a"),
            "workflow": lambda dep, a: endpoints.apply_workflow_change(
                doctype="Sales Order", deployment_id=dep, workflow_def={"workflow_name": "n1"}, adapter=a,
                user_roles=ADMIN, site_id="site_a"),
            "report": lambda dep, a: endpoint(a, dep),
        }
        ids = [f"dep_{p}_{s}" for p in ("cf", "ps", "wf", "rep", "fo") for s in (HEX32, "20261224")]
        ids += ["dep_fo_abc", "DEP_FO_abc", f"DEP_REP_{HEX32.upper()}"]
        for kind, call in calls.items():
            for dep in ids:
                with self.subTest(kind=kind, dep=dep):
                    adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
                    out = call(dep, adapter)
                    self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", "invalid_deployment_id"), out)
                    self.assertEqual((adapter.audit_journal, adapter.reports), ({}, {}), "something was written")

    def test_the_endpoints_own_default_ids_still_pass(self) -> None:
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        out = apply_report_change(doctype="Sales Invoice", report_def=definition(), adapter=adapter, user_roles=ADMIN,
                                  site_id="site_a")
        self.assertEqual(out["status"], "APPLIED", out)
        self.assertRegex(out["deployment_id"], r"^dep_rep_[0-9a-f]{12}$")


class TestOwnershipReadOnTheAuditTable(unittest.TestCase):
    """`report_owned_here` on the live path: the SQL reads only APPLIED and ROLLED_BACK main rows of this site; an
    unreadable outcome raises (never "not ours" or "ours")."""

    def adapter(self, rows):
        sent = []

        def sql(query, params=None, **_k):
            sent.append((query, params))
            return [] if "CREATE TABLE" in query else rows

        module = types.SimpleNamespace(db=types.SimpleNamespace(sql=sql), local=types.SimpleNamespace(site=None))
        return FrappeDeploymentAdapter(frappe_module=module, in_memory=False, use_shared_state=False), sent

    def row(self, **over):
        return {"name": NAME, **hand_report(), **over}

    def test_an_applied_outcome_naming_exactly_the_stored_name_is_ours(self) -> None:
        adapter, sent = self.adapter([("APPLIED", json.dumps({"status": "APPLIED", "report_name": NAME}))])
        self.assertTrue(adapter.report_owned_here("site_a", self.row()))
        query, params = sent[-1]
        self.assertIn("status IN ('APPLIED', 'ROLLED_BACK')", query)
        self.assertIn("COALESCE(fieldname, '') = ''", query)  # a report row has no field name (#966 item 5)
        self.assertEqual(params, ("site_a",))

    def test_another_spelling_a_restored_revert_or_a_field_a_person_set_is_not(self) -> None:
        for rows, row in (
                ([("APPLIED", json.dumps({"status": "APPLIED", "report_name": NAME.upper()}))], self.row()),
                ([("ROLLED_BACK", json.dumps({"status": "ROLLED_BACK", "report_name": NAME,
                                              "disposition": "PREVIOUS_REPORT_RESTORED"}))], self.row(disabled=1)),
                ([("APPLIED", json.dumps({"status": "APPLIED", "report_name": NAME}))], self.row(is_standard="Yes")),
                ([("APPLIED", json.dumps({"status": "APPLIED", "report_name": NAME}))], self.row(module="Selling"))):
            with self.subTest(rows=rows, row=sorted(row.items())[:0]):
                adapter, _ = self.adapter(rows)
                self.assertFalse(adapter.report_owned_here("site_a", row))

    def test_an_unreadable_outcome_raises(self) -> None:
        adapter, _ = self.adapter([("APPLIED", "{not json")])
        with self.assertRaises(Exception):
            adapter.report_owned_here("site_a", self.row())

    def test_an_unreadable_row_is_passed_over_when_a_readable_one_proves_ownership(self) -> None:
        """#1042 round 1 (Low 4): one unreadable row no longer blocks every update; it still raises when no readable row
        proves ownership."""
        good = ("APPLIED", json.dumps({"status": "APPLIED", "report_name": NAME}))
        other = ("APPLIED", json.dumps({"status": "APPLIED", "report_name": "another_report"}))
        for bad in (("APPLIED", None), ("APPLIED", "{not json"), ("APPLIED", json.dumps({"report_name": NAME})),
                    ("APPLIED",)):
            with self.subTest(bad=bad):
                for rows in ([bad, good], [good, bad]):
                    adapter, _ = self.adapter(rows)
                    self.assertTrue(adapter.report_owned_here("site_a", self.row()))
                adapter, _ = self.adapter([bad, other])
                with self.assertRaises(Exception):
                    adapter.report_owned_here("site_a", self.row())


class _InterleavedAdapter(FrappeDeploymentAdapter):
    """A person's save lands after the report engine's Step 5 read, while its intent is written."""

    person = None

    def persist_prepare_and_audit_intent(self, record):
        super().persist_prepare_and_audit_intent(record)
        if self.person:
            self.person(self)


class TestDirectEndpointRereadsBeforeItsWrite(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = _InterleavedAdapter(in_memory=True, use_shared_state=False)

    def test_a_person_s_save_between_the_read_and_the_write_ends_clean_and_is_kept(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_rep_l18a")["status"], "APPLIED")
        self.adapter.person = lambda a: a.reports[NAME]["roles"].append({"role": "Sales User"})
        out = endpoint(self.adapter, "dep_rep_l18b", roles=("Auditor",))
        self.assertEqual((out["status"], out["disposition"]), ("FAILED_CLEAN", "REPORT_CHANGED"), out)
        self.assertEqual(self.adapter.reports[NAME]["roles"], [{"role": "Accounts User"}, {"role": "Sales User"}])
        self.assertFalse(self.adapter.is_target_in_recovery_required("site_a", "Sales Invoice"), "no hold")

    def test_a_report_a_person_made_after_the_read_is_never_written_over(self) -> None:
        self.adapter.person = lambda a: a.reports.__setitem__(NAME, hand_report())
        out = endpoint(self.adapter, "dep_rep_l18c")
        self.assertEqual((out["status"], out["disposition"]), ("FAILED_CLEAN", "REPORT_CHANGED"), out)
        self.assertEqual(self.adapter.reports[NAME], hand_report())


class TestLiveRereadIsALockingRead(unittest.TestCase):
    """`report_changed` on the live path, on slice 5 A's fake engine: a locking read first, then the row under it."""

    def setUp(self) -> None:
        from change_engine.tests.test_bpl_033_slice5a_report_revert import T0, FakeReportEngine, live_adapter

        self.engine, self.t0 = FakeReportEngine(), T0
        self.locks: list = []

        def get_value(doctype, name, field, for_update=False):
            self.locks.append((doctype, name, for_update))
            return name if doctype == "Report" and name in self.engine.rows else None

        self.engine.db.get_value = get_value
        self.adapter = live_adapter(self.engine)

    def base(self):
        return self.adapter.get_report(NAME)

    def test_unchanged_is_no_change_and_both_reads_lock(self) -> None:
        self.engine.put(NAME, ["Accounts User"], self.t0)
        base = self.base()
        self.assertFalse(self.adapter.report_changed(NAME, base))
        self.assertEqual((self.locks, self.engine.locked_reads), ([("Report", NAME, True)], [NAME]))

    def test_changed_appeared_and_gone_are_changes_and_none_on_both_sides_is_not(self) -> None:
        self.assertFalse(self.adapter.report_changed(NAME, None))
        self.engine.put(NAME, ["Accounts User"], self.t0)
        self.assertTrue(self.adapter.report_changed(NAME, None), "appeared")
        base = self.base()
        self.engine.put(NAME, ["Accounts User", "Sales User"], self.t0)
        self.assertTrue(self.adapter.report_changed(NAME, base), "changed")
        del self.engine.rows[NAME]
        self.assertTrue(self.adapter.report_changed(NAME, base), "gone")

    def test_a_failed_locking_read_raises(self) -> None:
        def broken(*_a, **_k):
            raise ConnectionError("lock wait timeout")

        self.engine.db.get_value = broken
        with self.assertRaises(ConnectionError):
            self.adapter.report_changed(NAME, None)


class TestRevertEndpointRefusesWhatTheAdapterMade(_Memory):
    def test_the_adapter_s_id_shapes_and_only_those(self) -> None:
        for dep in (f"dep_cf_{HEX32}", f"dep_ps_{HEX32}", f"dep_wf_{HEX32}", f"dep_rep_{HEX32}", f"dep_fo_{HEX32}",
                    "dep_rep_00000007", f"DEP_REP_{HEX32.upper()}"):
            self.assertTrue(adapter_made(dep), dep)
        self.assertTrue(adapter_made(f" dep_rep_{HEX32} "), "surrounding spaces are read past (#1042 round 1, Low 5)")
        for dep in ("dep_rep_0123456789ab", "dep_rep_012345678901", "dep_rep_v2", "dep_1", f"dep_xx_{HEX32}",
                    f"dep_rep_{HEX32}0", None):
            self.assertFalse(adapter_made(dep), dep)

    def test_a_report_change_the_adapter_made_is_refused_before_any_hold(self) -> None:
        for dep in (f"dep_rep_{HEX32}", "dep_rep_00000042"):
            with self.subTest(dep=dep):
                self.setUp()
                out = execute_report_deployment(self.adapter, dep, "site_a", "Sales Invoice", definition(), user_roles=ADMIN)
                self.assertEqual(out["status"], "APPLIED", out)
                kept = json.dumps(self.adapter.reports, sort_keys=True)
                rb = revert_configuration_change(dep, adapter=self.adapter, caller_roles=ADMIN)
                self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "adapter_rollback_only"), rb)
                self.assertEqual(self.adapter.audit_journal[dep]["status"], "APPLIED", "no hold was left")
                self.assertEqual(json.dumps(self.adapter.reports, sort_keys=True), kept)

    def test_the_stored_id_counts_when_the_lookup_finds_the_row_under_another_spelling(self) -> None:
        dep = f"dep_rep_{HEX32}"
        execute_report_deployment(self.adapter, dep, "site_a", "Sales Invoice", definition(), user_roles=ADMIN)
        journal = self.adapter.audit_journal
        self.adapter.get_deployment_record = lambda d: journal.get(dep) if d == "dep_rep_alias" else journal.get(d)
        rb = revert_configuration_change("dep_rep_alias", adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual((rb["status"], rb["reason_code"]), ("REJECTED", "adapter_rollback_only"), rb)

    def test_a_change_the_endpoint_made_with_its_own_id_still_goes_back(self) -> None:
        out = apply_report_change(doctype="Sales Invoice", report_def=definition(), adapter=self.adapter, user_roles=ADMIN,
                                  site_id="site_a")
        self.assertEqual(out["status"], "APPLIED", out)
        self.assertFalse(adapter_made(out["deployment_id"]))
        rb = revert_configuration_change(out["deployment_id"], adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual((rb["status"], rb["disposition"]), ("ROLLED_BACK", "REPORT_DISABLED"), rb)


class TestRoundTwoOurReportIsStillWhatWeLeft(_Memory):
    """#1042 round 2, Eldon's item 2 (Q-960 option 1): an old record outlives its report, so the direct endpoint also
    compares the report with what our newest deployment of it left (`report_differs_from_last_write`) and refuses a
    difference before any intent (`report_changed`), or a deciding record with nothing to compare (`report_unverifiable`).
    Our own second change, a change after a restore, a make after an undo, the engine's normalising and a retry pass."""

    def refused(self, dep: str, code: str, **kw) -> None:
        reports, journal = json.dumps(self.adapter.reports, sort_keys=True), sorted(self.adapter.audit_journal)
        out = endpoint(self.adapter, dep, **kw)
        self.assertEqual((out["status"], out.get("reason_code"), out.get("stage")), ("REJECTED", code, "INSPECT"), out)
        self.assertNotIn("secret", json.dumps(out))
        self.assertEqual(json.dumps(self.adapter.reports, sort_keys=True), reports, "the report was written")
        self.assertEqual(sorted(self.adapter.audit_journal), journal, "an intent was written")

    def test_a_person_s_change_of_our_report_is_refused(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_r2a")["status"], "APPLIED")
        self.adapter.reports[NAME]["json"] = '{"columns": [["secret", "x"]]}'
        self.refused("dep_r2b", "report_changed", roles=("Auditor",))

    def test_a_person_s_own_report_under_our_name_is_refused(self) -> None:
        # Eldon's run: our report deleted, a person's made under exactly that name in our module
        self.assertEqual(endpoint(self.adapter, "dep_r2c")["status"], "APPLIED")
        self.adapter.reports[NAME] = {"name": NAME, **hand_report()}
        self.refused("dep_r2d", "report_changed")

    def test_a_person_s_switched_off_report_after_our_undo_is_refused(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_r2e")["status"], "APPLIED")
        rb = revert_configuration_change("dep_r2e", adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual(rb["disposition"], "REPORT_DISABLED", rb)
        self.assertNotIn("written_report", rb, "the answer stays as it was")
        self.adapter.reports[NAME] = {"name": NAME, **hand_report(disabled=1)}
        self.refused("dep_r2f", "report_changed")

    def test_our_second_change_a_change_after_a_restore_and_a_make_after_an_undo_apply(self) -> None:
        for dep, roles in (("dep_r2g", ("Accounts User",)), ("dep_r2h", ("Auditor",)), ("dep_r2i", ("Sales User",))):
            self.assertEqual(endpoint(self.adapter, dep, roles=roles)["status"], "APPLIED", dep)
        rb = revert_configuration_change("dep_r2i", adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual(rb["disposition"], "PREVIOUS_REPORT_RESTORED", rb)
        self.assertEqual(endpoint(self.adapter, "dep_r2j", roles=("Accounts Manager",))["status"], "APPLIED")
        self.setUp()
        self.assertEqual(endpoint(self.adapter, "dep_r2k")["status"], "APPLIED")
        revert_configuration_change("dep_r2k", adapter=self.adapter, caller_roles=ADMIN)
        out = endpoint(self.adapter, "dep_r2l", roles=("Auditor",))
        self.assertEqual(out["status"], "APPLIED", out)

    def test_a_report_the_engine_normalised_at_save_is_ours(self) -> None:
        plain = self.adapter.apply_report

        def normalising(name, doc, expected=None):
            return plain(name, {**doc, "json": doc["json"].replace(" ", ""), "add_total_row": 0}, expected=expected)

        self.adapter.apply_report = normalising
        self.assertEqual(endpoint(self.adapter, "dep_r2m")["status"], "APPLIED")
        self.assertEqual(endpoint(self.adapter, "dep_r2n", roles=("Auditor",))["status"], "APPLIED")

    def test_a_retry_of_the_same_call_is_not_refused(self) -> None:
        first = endpoint(self.adapter, "dep_r2o")
        self.assertEqual(endpoint(self.adapter, "dep_r2o")["status"], first["status"])
        self.assertEqual(endpoint(self.adapter, "dep_r2p")["status"], "APPLIED", "the same content again")

    def test_a_deciding_record_with_nothing_to_compare_is_refused(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_r2q")["status"], "APPLIED")
        self.adapter.audit_journal["dep_r2q"]["outcome"]["written_report"] = None
        self.refused("dep_r2r", "report_unverifiable", roles=("Auditor",))

    def test_a_failed_or_missing_comparison_refuses(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_r2s")["status"], "APPLIED")

        def broken(*_a, **_k):
            raise ConnectionError("lost")

        for lookup in (broken, None):
            with self.subTest(lookup=bool(lookup)):
                self.adapter.report_differs_from_last_write = lookup
                self.refused(f"dep_r2t{int(bool(lookup))}", "engine_unavailable", roles=("Auditor",))

    def test_the_record_type_is_compared_exactly(self) -> None:
        """Low A of our fix-check: the stored type in other letters is another type (`report_other_record_type`)."""
        self.assertEqual(endpoint(self.adapter, "dep_r2u")["status"], "APPLIED")
        self.adapter.reports[NAME]["ref_doctype"] = "sales invoice"
        self.refused("dep_r2v", "report_other_record_type", roles=("Auditor",))


class TestRoundTwoUndoOfANewReport(_Memory):
    """#1042 round 2, Eldon's items 1 and 2: the undo of a new report (it disables it) asks for a later applied
    deployment first (`report_newer_deployment`), then compares the report with what it wrote (`report_changed`)."""

    def assert_refused(self, dep: str, code: str) -> None:
        reports = json.dumps(self.adapter.reports, sort_keys=True)
        rb = revert_configuration_change(dep, adapter=self.adapter, caller_roles=ADMIN)
        self.assertEqual((rb["status"], rb.get("reason_code")), ("REJECTED", code), rb)
        self.assertEqual(self.adapter.audit_journal[dep]["status"], "APPLIED", "no hold was left")
        self.assertEqual(json.dumps(self.adapter.reports, sort_keys=True), reports)

    def test_a_report_the_adapter_changed_after_the_direct_call_is_not_switched_off(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_r2w")["status"], "APPLIED")
        out = execute_report_deployment(self.adapter, f"dep_rep_{HEX32}", "site_a", "Sales Invoice",
                                        definition(roles=("Auditor",)), user_roles=ADMIN)
        self.assertEqual(out["status"], "APPLIED", out)
        self.assert_refused("dep_r2w", "report_newer_deployment")

    def test_a_person_s_change_after_our_new_report_is_kept(self) -> None:
        self.assertEqual(endpoint(self.adapter, "dep_r2x")["status"], "APPLIED")
        self.adapter.reports[NAME]["roles"] = [{"role": "Auditor"}]
        self.assert_refused("dep_r2x", "report_changed")


class TestRoundTwoSmallRules(_Memory):
    """#1042 round 2, Eldon's item 5: one assertion each for rules that could go with no red test."""

    def test_an_applied_row_whose_stored_outcome_is_not_applied_is_not_ours(self) -> None:
        live = TestOwnershipReadOnTheAuditTable()
        adapter, _ = live.adapter([("APPLIED", json.dumps({"status": "PREPARED", "report_name": NAME}))])
        self.assertFalse(adapter.report_owned_here("site_a", live.row()))

    def test_a_field_order_record_under_a_neutral_id_goes_back_only_by_the_adapter(self) -> None:
        from change_engine.guarded_apply.property_setter_engine import FIELD_ORDER_PROPERTY
        from change_engine.guarded_apply.rollback_engine import execute_rollback

        self.adapter.audit_journal["dep_0123456789ab"] = {
            "deployment_id": "dep_0123456789ab", "site_id": "site_a", "doctype": "Customer", "status": "APPLIED",
            "property_name": FIELD_ORDER_PROPERTY, "deployment_type": "property_setter"}
        rb = execute_rollback("dep_0123456789ab", caller_roles=ADMIN, db=self.adapter)
        self.assertEqual((rb["status"], rb.get("reason_code")), ("REJECTED", "adapter_rollback_only"), rb)

    def test_the_id_asked_for_alone_counts(self) -> None:
        """The stored row has no id of its own (an older shape), so only the id asked for shows the adapter made it."""
        from change_engine.guarded_apply.rollback_engine import execute_rollback

        dep = f"dep_ps_{HEX32}"
        self.adapter.audit_journal[dep] = {"site_id": "site_a", "doctype": "Customer", "status": "APPLIED",
                                           "property_name": "label", "deployment_type": "property_setter"}
        rb = execute_rollback(dep, caller_roles=ADMIN, db=self.adapter)
        self.assertEqual((rb["status"], rb.get("reason_code")), ("REJECTED", "adapter_rollback_only"), rb)


class TestRoundTwoNewestFirst(unittest.TestCase):
    """#1042 round 2, Eldon's item 4: the audit rows are read newest first, a page at a time, and reading stops at the
    first row that decides."""

    def adapter(self, rows):
        sent = []

        def sql(query, params=None, **_k):
            if "CREATE TABLE" in query:
                return []
            sent.append(query)
            offset = int(query.split("OFFSET")[1].split()[0])
            return rows[offset:offset + FrappeDeploymentAdapter._REPORT_ROWS_PAGE]

        module = types.SimpleNamespace(db=types.SimpleNamespace(sql=sql), local=types.SimpleNamespace(site=None))
        return FrappeDeploymentAdapter(frappe_module=module, in_memory=False, use_shared_state=False), sent

    def test_reading_stops_at_the_first_page_that_proves_it(self) -> None:
        page = FrappeDeploymentAdapter._REPORT_ROWS_PAGE
        other = ("APPLIED", json.dumps({"status": "APPLIED", "report_name": "another_report"}))
        good = ("APPLIED", json.dumps({"status": "APPLIED", "report_name": NAME}))
        row = {"name": NAME, **hand_report()}
        adapter, sent = self.adapter([good] + [other] * (3 * page))
        self.assertTrue(adapter.report_owned_here("site_a", row))
        self.assertEqual(len(sent), 1, "only the first page was read")
        self.assertIn("ORDER BY created_at DESC", sent[0])
        adapter, sent = self.adapter([other] * page + [good] + [other] * page)
        self.assertTrue(adapter.report_owned_here("site_a", row))
        self.assertEqual(len(sent), 2)
        adapter, sent = self.adapter([other] * (2 * page))
        self.assertFalse(adapter.report_owned_here("site_a", row))
        self.assertEqual(len(sent), 3, "a short page ends the read")

    def test_the_live_compare_passes_over_an_unreadable_row_only_when_a_readable_one_decides(self) -> None:
        """#1042 round 2: `report_differs_from_last_write` on the live path (the audit table's SQL)."""
        row = {"name": NAME, **hand_report()}
        same = report_fingerprint({**row, "custom_role_readers": []})

        def written(fp):
            return ("APPLIED", json.dumps({"status": "APPLIED", "report_name": NAME, "written_report": fp}))

        bad = ("APPLIED", "{not json")
        other = ("APPLIED", json.dumps({"status": "APPLIED", "report_name": "another_report", "written_report": same}))
        for rows, answer in (([bad, written(same)], False), ([bad, written({**same, "disabled": 1})], True)):
            adapter, _ = self.adapter(rows)
            adapter._custom_role_readers = lambda _name: []
            self.assertIs(adapter.report_differs_from_last_write("site_a", row), answer)
        adapter, _ = self.adapter([bad, other])
        adapter._custom_role_readers = lambda _name: []
        with self.assertRaises(Exception):
            adapter.report_differs_from_last_write("site_a", row)


if __name__ == "__main__":
    unittest.main()
