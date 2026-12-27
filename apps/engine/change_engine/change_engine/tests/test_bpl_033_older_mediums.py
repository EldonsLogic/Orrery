"""BPL-033, the three older Mediums under the stack and the test gaps of #1115.

- M2 of #1115: a plan never takes a report the direct report endpoint made (its id is not of the adapter's shape), and
  never makes one again after a person deleted it. A report a plan made keeps what it does today.
- N1 of #1118: two Blueprint ids that the engine names alike (`widget`, `widget_`) are refused at plan, and a role grant
  is matched to a ruled field by the engine's type name.
- N4 of #1118: a quarantined field with a `visibleToRoles` rule stays hidden from every role outside its list: the engine
  is given each role with the hide of such a field (the record keeps the role as written).
- FC1 and FC5 of #1115: the guards of the switch-off of a put-back report each turn a test red.

Offline, on the simulated engine; synthetic data.
"""
from __future__ import annotations

import copy
import json
import unittest
from unittest import mock

from change_engine.adapter import FrappeBackendError
from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend, visibility_gaps
from change_engine.api.endpoints import DurableEvidenceError, FrappeDeploymentAdapter
from change_engine.guarded_apply.report_engine import execute_report_deployment, report_fingerprint
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity, role, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    FLOW, WAREHOUSE, UndoSite, artifact, full_step, report, revision)
from change_engine.tests.test_bpl_033_plan_hand_changed_report import (
    CHANGED, PUT_BACK, SWITCH_OFF, _OldSwitchedOff, _Site as _ReportSite, report_disable)
from change_engine.tests.test_bpl_033_slice4_clean_refusal import report_upsert
from change_engine.tests.test_bpl_033_unenforced_settings import (
    SECRET, VIEWER_HIDES, _RoleSite, ent_add, field_add, reads, role_up)

DIRECT_ID = "dep_rep_0123456789ab"  # the direct endpoint's own default shape (12 hex), never the adapter's


def rebuild(case: unittest.TestCase, built: list, old: bool = False) -> None:
    """A new site built from `built` (`_RoleSite.fresh` calls the subclass's own setUp, which builds one already)."""
    UndoSite.setUp(case)
    case.site(built, old=old)


class _Direct(_ReportSite):
    """A report the direct report endpoint made on this site, under the name a plan's report step uses."""

    def direct(self, dep_id: str = DIRECT_ID) -> dict:
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            dep = self.backend._deployment_adapter(f)
            out = execute_report_deployment(
                db=dep, deployment_id=dep_id, site_id=bpl027.TENANT, doctype="Customer",
                report_def={"report_name": "stock_on_hand", "ref_doctype": "Customer", "columns": [{"fieldname": "name"}],
                            "filters": [], "roles": ["System Manager"]},
                user_roles=["System Manager"], idempotency_key=f"idemp-{dep_id}")
        self.assertEqual(out["status"], "APPLIED", out)
        return out


class TestM2APlanNeverTakesADirectReport(_Direct):
    def test_an_upsert_or_a_disable_of_a_direct_report_is_refused_before_any_write(self) -> None:
        self.direct()
        self.assert_refused(report_upsert(1, report("customer")), "protected_subject")
        # not in the Blueprint, so no plan can name it (`subject_missing`); the backend's own step refuses it as well
        held = json.dumps(self.row(), sort_keys=True, default=str)
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_disable(1))
        self.assertEqual((err.exception.details, getattr(err.exception, "report_reason", None)),
                         ({"reasonCode": "protected_subject"}, "protected_subject"))
        self.assertEqual(json.dumps(self.row(), sort_keys=True, default=str), held)

    def test_after_a_person_deleted_it_a_plan_does_not_make_it_again(self) -> None:
        self.direct()
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        self.assert_refused(report_upsert(1, report("customer")), "report_changed")

    def test_also_when_the_direct_deployment_was_undone_before_the_delete(self) -> None:
        self.direct()
        for rec in self.audit():
            rec["status"] = "ROLLED_BACK"  # the revert endpoint's state; the report stays (switched off)
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        self.assert_refused(report_upsert(1, report("customer")), "report_changed")

    def test_the_name_is_compared_without_letter_case_or_outer_spaces(self) -> None:
        self.direct()
        for rec in self.audit():
            stored = json.loads(rec["outcome_json"])
            stored["report_name"] = " Stock_On_Hand "
            rec["outcome_json"] = json.dumps(stored)
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        self.assert_refused(report_upsert(1, report("customer")), "report_changed")

    def test_a_report_a_plan_made_keeps_its_behaviour_with_a_direct_row_beside_it(self) -> None:
        """A site from before this fix, where a plan took a direct report: an adapter row names it, so it stays the
        plan's (ADR-0161: such a name is plan-only), changed and switched off by a plan as today."""
        self.ours()
        rows = self.eng.current_site_db().rows["tabChange Engine Audit"]
        plan_row = next(r for r in self.audit() if r["status"] == "APPLIED")
        rows[DIRECT_ID] = {**copy.deepcopy(plan_row), "name": DIRECT_ID, "deployment_id": DIRECT_ID}
        _art, out = self.apply([report_upsert(1, CHANGED)], "idemp_c347_m2_mixed")
        self.assertEqual(out["status"], "applied", out)
        _art, out = self.apply([report_disable(1)], "idemp_c347_m2_mixed_off")
        self.assertEqual((out["status"], int(self.row()["disabled"])), ("applied", 1), out)

    def test_a_held_direct_row_never_passes_for_our_own_unfinished_switch(self) -> None:
        """`_unfinished_switch` reads only the adapter's own held rows: a direct row that names our report with exactly
        what is there now leaves the reason a person's change (`report_changed`, never `report_unfinished`)."""
        self.ours()
        self.row()["json"] = '{"columns": [["hand", "Customer"]]}'
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            readers = self.backend._deployment_adapter(f)._custom_role_readers("stock_on_hand")
        now = report_fingerprint({**self.row(), "custom_role_readers": readers})
        plan_row = next(r for r in self.audit() if r["status"] == "APPLIED")
        self.eng.current_site_db().rows["tabChange Engine Audit"][DIRECT_ID] = {
            **copy.deepcopy(plan_row), "name": DIRECT_ID, "deployment_id": DIRECT_ID, "status": "PREPARED",
            "outcome_json": json.dumps({"report_name": "stock_on_hand", "written_report": now})}
        self.assert_refused(report_upsert(1, CHANGED), "report_changed")

    def test_an_unreadable_direct_row_refuses_a_new_report_never_passes(self) -> None:
        """No readable row names the new report and one direct row cannot be read: `engine_unavailable`, clean (the
        same class as L4 of #1115 for the adapter's own rows)."""
        self.direct()
        for rec in self.audit():
            rec["outcome_json"] = "{not json"
        other = {**report("customer"), "id": "other_report"}
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_upsert(1, other))
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))
        self.assertNotIn("other_report", self.eng.current_site_db().rows["tabReport"])

    def test_a_name_nobody_made_is_a_new_report(self) -> None:
        self.direct("dep_rep_abcdefabcdef")  # names stock_on_hand; a plan of another name is new
        other = {**report("customer"), "id": "other_report"}
        self.assertEqual(self.plan_blocked([report_upsert(1, other)]), [])


class TestFC1TheSwitchOffIsCheckedAgainUnderTheLocks(_OldSwitchedOff):
    """FC1 of #1115: a Custom Role reader added after the first check and before the locked read refuses the switch-off of
    a put-back report (the locked `_disable_refusal`); nothing is switched, no row is left."""

    def test_a_reader_added_between_the_checks_is_refused(self) -> None:
        self.backend.execute_step(bpl027.TENANT, PUT_BACK)
        real_view, readers = FrappeDeploymentAdapter.begin_fresh_read_view, []

        def reader_then_view(dep):  # the locks are held; the reader is committed just before the fresh read view
            readers.append("Hand Role")
            return real_view(dep)

        with mock.patch.object(FrappeDeploymentAdapter, "begin_fresh_read_view", reader_then_view), \
                mock.patch.object(FrappeDeploymentAdapter, "_custom_role_readers", lambda dep, name: list(readers)):
            self.assertEqual(self.backend.inspect_report_plan(bpl027.TENANT, SWITCH_OFF), None)  # first check: passes
            held, rows = self.held(), len(self.rep_rows())
            with self.assertRaises(FrappeBackendError) as err:
                self.backend.execute_step(bpl027.TENANT, SWITCH_OFF)
        self.assertEqual((err.exception.details.get("reasonCode"), getattr(err.exception, "report_reason", None),
                          err.exception.side_effect_free), ("protected_subject", "report_changed", True))
        self.assertEqual((self.held(), len(self.rep_rows())), (held, rows), "a refused switch wrote")


class _Dep:
    """A stand-in for the deployment records `_switch_record_refusal` reads (FC5 of #1115)."""

    def __init__(self, rows: list) -> None:
        self.rows = rows

    def _report_rows_newest_first(self, _site: str):
        yield from self.rows

    def _custom_role_readers(self, _name: str) -> list:
        return []


class TestFC5EachGuardOfTheSwitchRecordCheck(unittest.TestCase):
    ROW = {"name": "stock_on_hand", "ref_doctype": "Sales Order", "report_type": "Report Builder", "disabled": 0,
           "json": "{}", "module": "Change Engine", "is_standard": "No"}

    def judge(self, rows: list):
        return FrappeRuntimeBackend._switch_record_refusal(object.__new__(FrappeRuntimeBackend), None, _Dep(rows),
                                                           bpl027.TENANT, dict(self.ROW))

    def switched(self) -> dict:
        return report_fingerprint({**self.ROW, "custom_role_readers": []})

    def test_a_switch_off_undone_by_the_revert_decides_as_unverifiable(self) -> None:
        mine = {"status": "APPLIED", "report_name": "stock_on_hand", "written_report": None, "switched_report": self.switched()}
        self.assertEqual(self.judge([("ROLLED_BACK", {"report_name": "stock_on_hand", "disposition": "REPORT_DISABLED"}),
                                     ("APPLIED", mine)]), "report_unverifiable")

    def test_a_row_of_another_report_is_passed_over(self) -> None:
        other = {"status": "APPLIED", "report_name": "another", "written_report": {"x": 1}}
        mine = {"status": "APPLIED", "report_name": "stock_on_hand", "written_report": None, "switched_report": self.switched()}
        self.assertIsNone(self.judge([("APPLIED", other), ("APPLIED", mine)]))

    def test_a_stamped_row_is_never_judged_by_its_switch(self) -> None:
        stamped = {"status": "APPLIED", "report_name": "stock_on_hand", "written_report": {"x": 1},
                   "switched_report": self.switched()}
        self.assertEqual(self.judge([("APPLIED", stamped)]), "report_unverifiable")

    def test_an_unreadable_row_with_no_readable_one_is_engine_unavailable(self) -> None:
        with self.assertRaises(FrappeBackendError) as err:
            self.judge([(None, DurableEvidenceError("unreadable"))])
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))

    def test_control_our_unstamped_switch_as_left_passes(self) -> None:
        mine = {"status": "APPLIED", "report_name": "stock_on_hand", "written_report": None, "switched_report": self.switched()}
        self.assertIsNone(self.judge([("APPLIED", mine)]))


WIDGET = {**entity("widget", ("note", "string")), "fields": [SECRET], "relations": []}
ALIAS = entity("widget_", ("later", "string"))
NOTE_W = {"id": "remark", "type": "string", "labels": {"en": "remark"}}


class TestN1TwoIdsForOneEngineType(_RoleSite):
    """The reviewer's run: `widget.secret` is ruled for `owner`; a company role reads `widget_` and hides nothing."""

    def setUp(self) -> None:
        super().setUp()
        self.site([ent_add(1, WIDGET), role_up(2, role("viewer", "widget", "secret"))], old=False)

    def test_each_step_that_brings_the_second_id_is_refused_at_plan(self) -> None:
        alias = ALIAS
        mgr = role("mgr", "widget_", scope="company")
        rep = {**report("widget_"), "id": "widget_report"}
        for name, steps, blocked in (
                ("entity", [ent_add(1, alias)], [(1, "definition_conflict")]),
                ("entity and a role grant", [ent_add(1, alias), role_up(2, mgr)],
                 [(1, "definition_conflict"), (2, "definition_conflict")]),
                ("a relation to it", [full_step(1, "relation.add", "/entities/widget/relations/to_alias", {
                    "id": "to_alias", "target": "widget_", "cardinality": "one", "kind": "reference",
                    "labels": {"en": "t"}}, 5, impact="data_shape", ddl="additive", parent="widget")],
                 [(1, "definition_conflict")]),
                ("entity and a report", [ent_add(1, alias), report_upsert(2, rep)],
                 [(1, "definition_conflict"), (2, "definition_conflict")]),
                ("entity and a workflow", [ent_add(1, alias), full_step(2, "workflow.upsert", "/workflows/alias_flow", {
                    **FLOW, "id": "alias_flow", "entity": "widget_"}, 8)],
                 [(1, "definition_conflict"), (2, "definition_conflict")]),
                # a field step on the alias cannot plan before its entity exists (`subject_missing`); refused either way
                ("entity and a field", [ent_add(1, alias), field_add(2, NOTE_W, parent="widget_")],
                 [(1, "definition_conflict"), (2, "subject_missing")])):
            with self.subTest(carrier=name):
                self.assert_refused_in_one_plan(steps, blocked)
        self.assertFalse(reads(self.eng, "bp-mgr", doctype="Widget"))

    def test_both_ids_new_in_one_plan_are_refused(self) -> None:
        rebuild(self, [], old=False)
        gadget, gadget_ = entity("gadget", ("a", "string")), entity("gadget_", ("b", "string"))
        self.assertEqual(self.blocked([ent_add(1, gadget), ent_add(2, gadget_)]),
                         [(1, "definition_conflict"), (2, "definition_conflict")])

    def test_one_id_quarantined_and_the_other_added_is_refused(self) -> None:
        self.applies([full_step(1, "entity.quarantine", "/entities/widget", WIDGET, 16, impact="destructive")],
                     "idemp_c347_n1_quarantine", inverse=[ent_add(1, WIDGET)])
        self.assertEqual(self.blocked([ent_add(1, entity("widget_", ("later", "string")))]), [(1, "definition_conflict")])

    def test_the_same_id_again_is_no_conflict(self) -> None:
        self.assertEqual(self.blocked([field_add(1, NOTE_W, parent="widget"),
                                       role_up(2, role("viewer", "widget", "secret"))]), [])

    def test_on_a_site_that_holds_both_a_grant_on_the_alias_is_judged_by_the_type(self) -> None:
        """A site from before this fix (the check switched off while it was built): the role step on `widget_` that hides
        nothing is refused as a gap of `widget.secret` (`visibility_gaps` matches by the engine's type name)."""
        rebuild(self, [], old=False)
        with mock.patch.object(ChangeEngineAdapter, "_refuse_aliases", lambda *_a: None):
            self.applies([ent_add(1, WIDGET), ent_add(2, entity("widget_", ("later", "string"))),
                          role_up(3, role("viewer", "widget", "secret"))], "idemp_c347_n1_old")
        self.assert_refused_in_one_plan([role_up(1, role("mgr", "widget_", scope="company"))],
                                        [(1, "unsupported_value_type")])
        self.assertFalse(reads(self.eng, "bp-mgr", doctype="Widget"))
        quarantine = full_step(1, "entity.quarantine", "/entities/widget_", ALIAS, 16, impact="destructive")
        inverse = artifact([ent_add(1, ALIAS)], kind="inverse", base=revision(self.revision + 1), target=self.revision)
        self.assertEqual([s for s in self.plan([quarantine], inverse=inverse)["steps"] if s["disposition"] == "blocked"],
                         [])

    def test_visibility_gaps_matches_a_grant_by_the_engine_type(self) -> None:
        cfg = {"entities": [WIDGET, entity("widget_", ("later", "string"))],
               "roles": [role("mgr", "widget_", scope="company")]}
        self.assertIn(("mgr", "widget", "secret"), visibility_gaps(cfg))
        cfg["roles"] = [role("mgr", "widget_", "secret", scope="company")]
        self.assertNotIn(("mgr", "widget", "secret"), visibility_gaps(cfg))

    def assert_refused_in_one_plan(self, steps: list, blocked: list) -> None:
        self.assertEqual(self.blocked(steps), blocked)
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1)
        self.runs = getattr(self, "runs", 0) + 1
        out = self.run_artifact(art, f"idemp_c347_refused_{self.runs}")
        self.assertEqual(out["status"], "rejected", out)

    def applies(self, steps: list, key: str, inverse: list | None = None) -> None:
        inv = artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision) if inverse else None
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1, inverse=inv)
        out = self.run_artifact(art, key)
        self.assertEqual(out["status"], "applied", out)
        self.revision += 1


QUARANTINE = full_step(2, "field.quarantine", "/entities/customer/fields/secret", SECRET, 15, impact="destructive",
                       parent="customer")
NOTE = {"id": "note", "type": "string", "labels": {"en": "note"}}
MGR = role("mgr", "customer", "secret", scope="company")
MGR_PLAIN = role("mgr", "customer", scope="company")
MGR_BARE = {**MGR_PLAIN, "permissions": [{"entity": "customer", "actions": ["read"]}]}  # no `hiddenFields` key
BUILT = [field_add(1), field_add(2, NOTE), role_up(3, VIEWER_HIDES), role_up(4, MGR)]


class TestN4AQuarantinedEntity(_RoleSite):
    """A whole entity put aside with its ruled field: its fields stay on the engine type."""

    def test_the_entity_quarantined_with_the_hide_dropped_or_later(self) -> None:
        """In one plan the engine gets `mgr` with the hide; a later grant on the type put aside is refused at plan."""
        mgr = role("mgr", "widget", "secret", scope="company")
        plain = role("mgr", "widget", scope="company")
        built = [ent_add(1, WIDGET), role_up(2, role("viewer", "widget", "secret")), role_up(3, mgr)]
        quarantine = full_step(2, "entity.quarantine", "/entities/widget", WIDGET, 16, impact="destructive")
        for name, steps in (("one plan", [role_up(1, plain), quarantine]),
                            ("the role later", [{**quarantine, "seq": 1}])):
            with self.subTest(name):
                rebuild(self, built)
                self.assertFalse(reads(self.eng, "bp-mgr", doctype="Widget"))
                inverse = artifact([ent_add(1, WIDGET), role_up(2, mgr)], kind="inverse",
                                   base=revision(self.revision + 1), target=self.revision)
                art = artifact(steps, base=revision(self.revision), target=self.revision + 1, inverse=inverse)
                self.assertEqual(self.run_artifact(art, f"idemp_c347_n4_entity_{len(steps)}")["status"], "applied")
                self.revision += 1
                if len(steps) == 1:  # a grant on a type put aside is refused at plan: nothing is written
                    later = artifact([role_up(1, plain)], base=revision(self.revision), target=self.revision + 1)
                    self.assertEqual(self.run_artifact(later, "idemp_c347_n4_entity_later")["status"], "rejected")
                self.assertFalse(reads(self.eng, "bp-mgr", doctype="Widget"))


class TestN4AQuarantinedRuledFieldStaysHidden(_RoleSite):
    """A ruled field (`secret`, for `owner` only) that the company role `mgr` hides."""

    def setUp(self) -> None:
        super().setUp()
        self.site(BUILT, old=False)
        self.assertFalse(reads(self.eng, "bp-mgr"))

    def plan_art(self, steps: list) -> dict:
        inverse = artifact([field_add(1), role_up(2, MGR)], kind="inverse", base=revision(self.revision + 1),
                           target=self.revision)
        return artifact(steps, base=revision(self.revision), target=self.revision + 1, inverse=inverse)

    def test_the_hide_dropped_and_the_field_quarantined_in_one_plan(self) -> None:
        """How an owner deletes a ruled field (the Blueprint drops the hide with it): it applies, and `mgr` does not read
        the column the engine keeps."""
        art = self.plan_art([role_up(1, MGR_PLAIN), QUARANTINE])
        self.assertEqual(self.run_artifact(art, "idemp_c347_n4_one_plan")["status"], "applied")
        self.assertFalse(reads(self.eng, "bp-mgr"))
        held = next(r for r in self.adapter.store.get_site(bpl027.TENANT).config["roles"] if r["id"] == "mgr")
        self.assertEqual(held["permissions"][0]["hiddenFields"], [], "the record keeps the role as written")

    def test_a_grant_with_no_hidden_fields_key(self) -> None:
        art = self.plan_art([role_up(1, MGR_BARE), QUARANTINE])
        self.assertEqual(self.run_artifact(art, "idemp_c347_n4_bare_one_plan")["status"], "applied")
        self.revision += 1
        self.assertFalse(reads(self.eng, "bp-mgr"))
        clerk = {**role("clerk", "customer", scope="company"), "permissions": [{"entity": "customer", "actions": ["read"]}]}
        art = artifact([role_up(1, clerk)], base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.run_artifact(art, "idemp_c347_n4_bare_new_role")["status"], "applied")
        self.assertFalse(reads(self.eng, "bp-clerk"))
        self.assertTrue(reads(self.eng, "bp-clerk", fieldname="custom_note"))

    def test_a_quarantined_field_the_type_no_longer_holds_never_withholds_the_grant(self) -> None:
        """Its Custom Field gone by hand: nothing to read, so the added hide is dropped and `mgr` keeps reading `note`."""
        self.assertEqual(self.run_artifact(self.plan_art([{**QUARANTINE, "seq": 1}]), "idemp_c347_n4_gone_q")["status"],
                         "applied")
        self.revision += 1
        fields = self.eng.current_site_db().rows["tabCustom Field"]
        for key in [k for k, row in fields.items() if row.get("fieldname") == "custom_secret"]:
            del fields[key]
        self.eng.clear_cache(doctype="Customer")
        art = artifact([role_up(1, MGR_PLAIN)], base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.run_artifact(art, "idemp_c347_n4_gone_rewrite")["status"], "applied")
        self.assertTrue(reads(self.eng, "bp-mgr", fieldname="custom_note"), "the whole grant was withheld")

    def test_the_other_order_in_one_plan(self) -> None:
        art = self.plan_art([{**QUARANTINE, "seq": 1}, {**role_up(2, MGR_PLAIN)}])
        self.assertEqual(self.run_artifact(art, "idemp_c347_n4_other_order")["status"], "applied")
        self.assertFalse(reads(self.eng, "bp-mgr"))

    def test_quarantined_first_then_the_hide_dropped_or_a_new_role_in_later_plans(self) -> None:
        self.assertEqual(self.run_artifact(self.plan_art([{**QUARANTINE, "seq": 1}]), "idemp_c347_n4_quarantine_first")["status"],
                         "applied")
        self.revision += 1
        for name, step in (("the hide dropped", role_up(1, MGR_PLAIN)),
                           ("a new role", role_up(1, role("clerk", "customer", scope="company")))):
            with self.subTest(name):
                art = artifact([step], base=revision(self.revision), target=self.revision + 1)
                self.assertEqual(self.run_artifact(art, f"idemp_c347_n4_later_{step['pointer'][7:]}")["status"], "applied")
                self.revision += 1
        self.assertFalse(reads(self.eng, "bp-mgr"))
        self.assertFalse(reads(self.eng, "bp-clerk"))
        self.assertTrue(reads(self.eng, "bp-clerk", fieldname="custom_note"))  # its grant is not withheld

    def test_rollback_and_compensation(self) -> None:
        art = self.plan_art([role_up(1, MGR_PLAIN), QUARANTINE])
        self.assertEqual(self.run_artifact(art, "idemp_c347_n4_fwd")["status"], "applied")
        out = self.rollback(art, "idemp_c347_n4_back")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertFalse(reads(self.eng, "bp-mgr"))
        rebuild(self, BUILT, old=False)
        art = artifact([role_up(1, MGR_PLAIN), QUARANTINE, full_step(3, "location.disable", "/locations/wh_a",
                                                                     WAREHOUSE, 17)],
                       base=revision(self.revision), target=self.revision + 1, inverse=artifact(
                           [full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3),
                            field_add(2), role_up(3, MGR)], kind="inverse", base=revision(self.revision + 1),
                           target=self.revision))
        self.adapter.fault("execute", step_seq=3)
        out = self.run_artifact(art, "idemp_c347_n4_comp")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertFalse(reads(self.eng, "bp-mgr"))

    def spy_roles(self, art: dict, key: str) -> tuple[list, list]:
        """(role definitions the engine's steps got, role definitions its readiness check got), applying `art`."""
        sent, ready = [], []
        real_step, real_ready = FrappeRuntimeBackend.execute_step, FrappeRuntimeBackend.check_ready

        def spy(backend, tenant, step, **kw):
            sent.append(step)
            return real_step(backend, tenant, step, **kw)

        def spy_ready(backend, tenant, steps):
            ready.extend(steps)
            return real_ready(backend, tenant, steps)

        with mock.patch.object(FrappeRuntimeBackend, "execute_step", spy), \
                mock.patch.object(FrappeRuntimeBackend, "check_ready", spy_ready):
            self.assertEqual(self.run_artifact(art, key)["status"], "applied")
        return ([s["params"]["definition"] for s in sent if s["kind"] == "role.upsert"],
                [s["params"]["definition"] for s in ready if s["kind"] == "role.upsert"])

    def test_readiness_is_asked_with_the_role_the_engine_gets(self) -> None:
        sent, ready = self.spy_roles(self.plan_art([role_up(1, MGR_PLAIN), QUARANTINE]), "idemp_c347_n4_ready")
        given = {**MGR, "permissions": [{**MGR["permissions"][0], "_quarantinedHides": ["secret"]}]}
        self.assertEqual(sent, [given])
        self.assertEqual(ready, [given])

    def test_a_role_the_rule_lists_is_given_as_written(self) -> None:
        owner = role("owner", "customer", scope="company")
        art = self.plan_art([role_up(1, owner), QUARANTINE])
        self.assertEqual(self.spy_roles(art, "idemp_c347_n4_listed")[0], [owner])

    def test_a_compensation_gives_the_engine_the_role_with_the_hide(self) -> None:
        """The record held `mgr` without the hide (the field quarantined by an earlier plan); a later plan that fails
        writes that role back on the engine: still with the hide."""
        self.assertEqual(self.run_artifact(self.plan_art([{**QUARANTINE, "seq": 1}, role_up(2, MGR_PLAIN)]),
                                           "idemp_c347_n4_comp_first")["status"], "applied")
        self.revision += 1
        self.assertFalse(reads(self.eng, "bp-mgr"))
        art = artifact([role_up(1, role("mgr", "customer", "note", scope="company")),
                        full_step(2, "location.disable", "/locations/wh_a", WAREHOUSE, 17)],
                       base=revision(self.revision), target=self.revision + 1, inverse=artifact(
                           [full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3), role_up(2, MGR_PLAIN)],
                           kind="inverse", base=revision(self.revision + 1), target=self.revision))
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(art, "idemp_c347_n4_comp_second")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertFalse(reads(self.eng, "bp-mgr"))

    def test_a_field_without_a_rule_is_as_before(self) -> None:
        """`note` has no rule: its quarantine with `mgr` unchanged leaves `mgr`'s rules as they are written."""
        quarantine = full_step(1, "field.quarantine", "/entities/customer/fields/note", NOTE, 15, impact="destructive",
                               parent="customer")
        art = artifact([quarantine, role_up(2, MGR)], base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact([field_add(1, NOTE), role_up(2, MGR)], kind="inverse",
                                        base=revision(self.revision + 1), target=self.revision))
        sent = []
        real = FrappeRuntimeBackend.execute_step

        def spy(backend, tenant, step, **kw):
            sent.append(step)
            return real(backend, tenant, step, **kw)

        with mock.patch.object(FrappeRuntimeBackend, "execute_step", spy):
            self.assertEqual(self.run_artifact(art, "idemp_c347_n4_norule")["status"], "applied")
        self.assertEqual([s["params"]["definition"] for s in sent if s["kind"] == "role.upsert"], [MGR])

    def test_the_way_out_for_a_site_already_open(self) -> None:
        """Built before this fix (the engine given the role as written): `mgr` reads the quarantined column. A plan that
        writes the role again closes it."""
        with mock.patch.object(ChangeEngineAdapter, "_engine_role_step", lambda _s, _site, step, _r: step):
            art = self.plan_art([role_up(1, MGR_PLAIN), QUARANTINE])
            self.assertEqual(self.run_artifact(art, "idemp_c347_n4_old")["status"], "applied")
        self.revision += 1
        self.assertTrue(reads(self.eng, "bp-mgr"))
        art = artifact([role_up(1, MGR_PLAIN)], base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.run_artifact(art, "idemp_c347_n4_way_out")["status"], "applied")
        self.assertFalse(reads(self.eng, "bp-mgr"))


if __name__ == "__main__":
    unittest.main()
