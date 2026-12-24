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
from change_engine.guarded_apply.report_engine import execute_report_deployment
from change_engine.guarded_apply.rollback_engine import adapter_made

ADMIN = ["System Manager"]
NAME = "receivables_aging"
HEX32 = "0123456789abcdef0123456789abcdef"


def definition(roles=("Accounts User",), name=NAME) -> dict:
    return {"report_name": name, "ref_doctype": "Sales Invoice", "columns": [{"fieldname": "name"}], "roles": list(roles)}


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


if __name__ == "__main__":
    unittest.main()
