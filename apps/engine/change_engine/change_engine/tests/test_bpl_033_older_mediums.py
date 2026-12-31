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
from datetime import timedelta
from unittest import mock

from change_engine.adapter import FrappeBackendError
from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend, visibility_gaps
from change_engine.api.endpoints import DurableEvidenceError, FrappeDeploymentAdapter, revert_configuration_change
from change_engine.guarded_apply.report_engine import execute_report_deployment, report_fingerprint, report_name_fold
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    TENANT as TENANT_031, backend_for, can_read, engine, entity, entity_add, role, role_step, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    FLOW, WAREHOUSE, UndoSite, artifact, full_step, report, revision)
from change_engine.tests.test_bpl_033_plan_hand_changed_report import (
    CHANGED, PUT_BACK, SWITCH_OFF, _OldSwitchedOff, _Site as _ReportSite, report_disable)
from change_engine.tests.test_bpl_033_slice4_clean_refusal import report_upsert
from change_engine.tests.test_bpl_033_unenforced_settings import (
    SECRET, VIEWER_HIDES, _RoleSite, ent_add, field_add, perm_rows, reads, role_up)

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


ACCENTED = "stock_on_h\u00e1nd"
RUB = "stock_on_hand\u06de"  # the store passes this sign over (measured on the pinned database); the fold keeps it


def door(case: unittest.TestCase, name: str, dep_id: str, roles: list) -> dict:
    """The direct report endpoint's write of ``name`` on the simulated site (`refuse_unowned_report`)."""
    with case.backend._site_session(bpl027.TENANT) as (f, _):
        return execute_report_deployment(
            db=case.backend._deployment_adapter(f), deployment_id=dep_id, site_id=bpl027.TENANT, doctype="Customer",
            report_def={"report_name": name, "ref_doctype": "Customer", "columns": [{"fieldname": "name"}],
                        "filters": [], "roles": roles},
            user_roles=["System Manager"], idempotency_key=f"idemp-{dep_id}", refuse_unowned_report=True)


def store_passing_over_rub(db):
    """The simulated store ``db``'s name compare, passing over U+06DE as the real store does (#1167 L2)."""
    real = db.sql

    def sql(query, params=None, *args, **kwargs):
        if " ".join(query.split()).upper().startswith("SELECT CONVERT(%S USING"):
            fold = lambda n: report_name_fold(n.replace("\u06de", ""))  # noqa: E731
            return [tuple(int(fold(a) == fold(b)) for a, b in zip(params[::2], params[1::2]))]
        return real(query, params, *args, **kwargs)
    return mock.patch.object(db, "sql", sql)


class _Door(_Direct):
    """The simulated site holding the reader roles the door reads back."""

    def setUp(self) -> None:
        super().setUp()
        for name in ("System Manager", "Accounts Manager", "Accounts User"):  # the door reads each reader role back
            self.eng.current_site_db().rows.setdefault("tabRole", {})[name] = {
                "doctype": "Role", "name": name, "role_name": name, "disabled": 0}

    def reports(self) -> dict:
        return self.eng.current_site_db().rows["tabReport"]


class TestFix1L1TheDoorAndANewerDeploymentOfAnotherSpelling(_Door):
    """#1167 L1 (the review's sequence): the door writes `stock_on_hand` v1, a person deletes it, the door writes v2
    under another spelling, a person deletes that and makes `stock_on_hand` again exactly as v1 was; the door's v3 is
    refused (`report_changed`) and writes nothing. A company with one spelling keeps its answers."""

    def story(self, second: str) -> dict:
        self.assertEqual(door(self, "stock_on_hand", "dep_rep_0123456789a1", ["System Manager"])["status"], "APPLIED")
        v1 = copy.deepcopy(self.reports()["stock_on_hand"])
        del self.reports()["stock_on_hand"]
        out = door(self, second, "dep_rep_0123456789a2", ["System Manager", "Accounts Manager"])
        self.assertEqual(out["status"], "APPLIED", out)
        self.reports().clear()
        self.reports()["stock_on_hand"] = v1  # a person makes it again, exactly as v1 was
        before = json.dumps(self.reports(), sort_keys=True, default=str), len(self.audit())
        out = door(self, "stock_on_hand", "dep_rep_0123456789a3", ["System Manager", "Accounts User"])
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", "report_changed"), out)
        self.assertEqual((json.dumps(self.reports(), sort_keys=True, default=str), len(self.audit())), before)
        return out

    def test_two_spellings_are_refused_as_one_spelling_is(self) -> None:
        self.story(ACCENTED)

    def test_two_spellings_and_a_store_that_cannot_compare_names_refuse_as_unavailable(self) -> None:
        """#1167 L1, "or it cannot be asked": the story's v3 is refused (`engine_unavailable`), nothing written."""
        real = self.eng.db.sql

        def sql(query, params=None, *args, **kwargs):
            if " ".join(query.split()).upper().startswith("SELECT CONVERT(%S USING"):
                raise ConnectionError("lost")
            return real(query, params, *args, **kwargs)

        self.assertEqual(door(self, "stock_on_hand", "dep_rep_0123456789c1", ["System Manager"])["status"], "APPLIED")
        v1 = copy.deepcopy(self.reports()["stock_on_hand"])
        del self.reports()["stock_on_hand"]
        self.assertEqual(door(self, ACCENTED, "dep_rep_0123456789c2", ["System Manager", "Accounts Manager"])["status"],
                         "APPLIED")
        self.reports().clear()
        self.reports()["stock_on_hand"] = v1
        before = json.dumps(self.reports(), sort_keys=True, default=str), len(self.audit())
        with mock.patch.object(self.eng.db, "sql", sql), self.assertLogs(level="ERROR"):
            out = door(self, "stock_on_hand", "dep_rep_0123456789c3", ["System Manager", "Accounts User"])
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", "engine_unavailable"), out)
        self.assertEqual((json.dumps(self.reports(), sort_keys=True, default=str), len(self.audit())), before)

    def test_control_one_spelling(self) -> None:
        self.story("stock_on_hand")

    def test_one_spelling_with_other_reports_written_since_is_no_new_refusal(self) -> None:
        self.assertEqual(door(self, "stock_on_hand", "dep_rep_0123456789b1", ["System Manager"])["status"], "APPLIED")
        self.assertEqual(door(self, "other_report", "dep_rep_0123456789b2", ["System Manager"])["status"], "APPLIED")
        out = door(self, "stock_on_hand", "dep_rep_0123456789b3", ["System Manager", "Accounts User"])
        self.assertEqual(out["status"], "APPLIED", out)


class TestFix1L5AnUndoRunsOnTheSimulatedStore(_Door):
    """#1167 L5: the simulated store reads the undo's own time and its later rows (`deployment_id <> %s`), so a door
    undo runs there end to end; a later deployment of another spelling refuses it and nothing is written."""

    def undo(self, dep_id: str) -> dict:
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            return revert_configuration_change(dep_id, adapter=self.backend._deployment_adapter(f),
                                               caller_roles=["System Manager"], site_id=bpl027.TENANT)

    def test_an_undo_of_a_new_report_switches_it_off(self) -> None:
        self.assertEqual(door(self, "stock_on_hand", "dep_rep_0123456789e1", ["System Manager"])["status"], "APPLIED")
        out = self.undo("dep_rep_0123456789e1")
        self.assertEqual((out["status"], out.get("disposition")), ("ROLLED_BACK", "REPORT_DISABLED"), out)
        self.assertEqual(int(self.reports()["stock_on_hand"]["disabled"]), 1)

    def test_a_later_deployment_of_another_spelling_refuses_the_undo(self) -> None:
        self.assertEqual(door(self, "stock_on_hand", "dep_rep_0123456789e2", ["System Manager"])["status"], "APPLIED")
        del self.reports()["stock_on_hand"]
        self.assertEqual(door(self, ACCENTED, "dep_rep_0123456789e3", ["System Manager"])["status"], "APPLIED")
        before = json.dumps(self.reports(), sort_keys=True, default=str), len(self.audit())
        out = self.undo("dep_rep_0123456789e2")
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", "report_newer_deployment"), out)
        self.assertEqual((json.dumps(self.reports(), sort_keys=True, default=str), len(self.audit())), before)


class TestFix1L4TheUndoSaysWhenNamesCouldNotBeCompared(_Door):
    """#1167 L4 (the coordinator's answer 1): the store cannot compare names: the undo is refused with the same code
    (`report_newer_deployment`), says so and writes nothing; a later call of the same adapter whose names were compared
    says the usual text (the mark is reset)."""

    def test_the_text_is_true_and_the_mark_does_not_stay(self) -> None:
        real = self.eng.db.sql

        def lost(query, params=None, *args, **kwargs):
            if " ".join(query.split()).upper().startswith("SELECT CONVERT(%S USING"):
                raise ConnectionError("lost")
            return real(query, params, *args, **kwargs)

        self.assertEqual(door(self, "stock_on_hand", "dep_rep_0123456789d1", ["System Manager"])["status"], "APPLIED")
        self.assertEqual(door(self, "other_report", "dep_rep_0123456789d2", ["System Manager"])["status"], "APPLIED")
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            dep = self.backend._deployment_adapter(f)
        undo = lambda: revert_configuration_change(  # noqa: E731  (one adapter for both calls)
            "dep_rep_0123456789d1", adapter=dep, caller_roles=["System Manager"], site_id=bpl027.TENANT)
        before = json.dumps(self.reports(), sort_keys=True, default=str), len(self.audit())
        with mock.patch.object(self.eng.db, "sql", lost), self.assertLogs(level="ERROR"):
            out = undo()
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", "report_newer_deployment"), out)
        self.assertIn("could not be compared", out["reason"])
        self.assertEqual((json.dumps(self.reports(), sort_keys=True, default=str), len(self.audit())), before)
        self.assertEqual(door(self, "stock_on_hand", "dep_rep_0123456789d3", ["System Manager", "Accounts User"])[
            "status"], "APPLIED")  # a real later deployment of the report
        out = undo()
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", "report_newer_deployment"), out)
        self.assertIn("still applied or held", out["reason"])
        self.assertNotIn("could not be compared", out["reason"])


class TestFix1L1ThePlanTwinBehindAnUnstampedSwitch(_OldSwitchedOff):
    """#1167 L1, the plan twin (`_switch_record_refusal`): reached only through rows written before this pull request,
    when the door folded letter case and outer spaces only and could write another spelling of a plan report a person
    had deleted. A newer such row over our older unstamped switch refuses the switch-off (`report_changed`)."""

    def test_a_newer_row_of_another_spelling_refuses_the_switch_off(self) -> None:
        self.backend.execute_step(bpl027.TENANT, PUT_BACK)
        self.assertIsNone(self.backend.inspect_report_plan(bpl027.TENANT, SWITCH_OFF), "control: passes")
        table = self.eng.current_site_db().rows["tabChange Engine Audit"]
        newest = max(self.rep_rows(), key=lambda r: r["created_at"])
        table["dep_rep_0123456789cd"] = {
            **copy.deepcopy(newest), "name": "dep_rep_0123456789cd", "deployment_id": "dep_rep_0123456789cd",
            "status": "APPLIED", "created_at": newest["created_at"] + timedelta(seconds=1),
            "outcome_json": json.dumps({"status": "APPLIED", "report_name": ACCENTED, "written_report": {"x": 1}})}
        self.assert_refused(SWITCH_OFF, "report_changed")


class TestFix1L2ThePlanAsksTheStore(_Direct):
    def test_a_door_report_a_person_deleted_named_by_a_sign_only_the_store_passes_over(self) -> None:
        """#1167 L2: the plan's "the door made this and a person deleted it" check is handed the store: the door's row
        names `stock_on_hand` with U+06DE, which the store passes over and the fold keeps; the plan refuses."""
        self.direct()
        for rec in self.audit():
            stored = json.loads(rec["outcome_json"])
            stored["report_name"] = RUB
            rec["outcome_json"] = json.dumps(stored)
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        self.assertNotEqual(report_name_fold(RUB), report_name_fold("stock_on_hand"))
        with store_passing_over_rub(self.eng.db):
            self.assert_refused(report_upsert(1, report("customer")), "report_changed")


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
        # held point 2: this test's inverse leaves the new role `owner` in place (wider than before), so the forward no
        # longer plans; switched off here, the test is about the role the engine is given
        with mock.patch.object(ChangeEngineAdapter, "_refuse_loose_inverse", lambda *_a: None):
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


SECRET2 = {"id": "secret2", "type": "string", "labels": {"en": "secret2"}, "visibleToRoles": ["owner"]}
WH_BACK = full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3)


class TestM1AFailedPlanThatAddsARuledField(_RoleSite):
    """Fix round 1, M1: a plan adds a ruled field (a restore of one put aside, or a new one), writes a role, and a later
    step fails. The compensation writes the role back before it puts the field aside again: the role the engine gets
    back still hides the field, so no role outside its list reads the column the engine keeps."""

    def setUp(self) -> None:
        super().setUp()
        self.site(BUILT, old=False)
        self.assertFalse(reads(self.eng, "bp-mgr"))

    def compensated(self, steps: list, inverse: list, key: str) -> None:
        """`steps` fail at the last one; the stored inverse is `inverse`."""
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision))
        self.adapter.fault("execute", step_seq=len(steps))
        out = self.run_artifact(art, key)
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)

    def test_a_restore_of_a_put_aside_field(self) -> None:
        """`secret` put aside earlier and `mgr` kept from it by the engine only; the plan restores it and writes `mgr`
        with the hide. Before the fix the compensation wrote `mgr` back without the hide: it read the old values."""
        inverse = artifact([field_add(1), role_up(2, MGR)], kind="inverse", base=revision(self.revision + 1),
                           target=self.revision)
        art = artifact([role_up(1, MGR_PLAIN), QUARANTINE], base=revision(self.revision), target=self.revision + 1,
                       inverse=inverse)
        self.assertEqual(self.run_artifact(art, "idemp_c350_m1_put_aside")["status"], "applied")
        self.revision += 1
        self.assertFalse(reads(self.eng, "bp-mgr"))
        self.compensated([field_add(1), role_up(2, MGR), full_step(3, "location.disable", "/locations/wh_a", WAREHOUSE, 17)],
                         [WH_BACK, role_up(2, MGR_PLAIN), {**QUARANTINE, "seq": 3}], "idemp_c350_m1_restore")
        self.assertIn("/entities/customer/fields/secret", self.adapter.store.get_site(bpl027.TENANT).retained)
        self.assertFalse(reads(self.eng, "bp-mgr"))

    def test_a_first_time_add_of_a_ruled_field(self) -> None:
        """`secret2` (owner only) is new; `viewer` and `mgr` hide it in the same plan. Before the fix the compensation
        wrote both back without its hide: they read the (empty) column the engine keeps."""
        quarantine2 = full_step(4, "field.quarantine", "/entities/customer/fields/secret2", SECRET2, 15,
                                impact="destructive", parent="customer")
        self.compensated([field_add(1, SECRET2), role_up(2, role("viewer", "customer", "secret", "secret2")),
                          role_up(3, role("mgr", "customer", "secret", "secret2", scope="company")),
                          full_step(4, "location.disable", "/locations/wh_a", WAREHOUSE, 17)],
                         [WH_BACK, role_up(2, MGR), role_up(3, VIEWER_HIDES), quarantine2], "idemp_c350_m1_first_add")
        self.assertIn("/entities/customer/fields/secret2", self.adapter.store.get_site(bpl027.TENANT).retained)
        self.assertIsNotNone(self.eng.get_meta("Customer").get_field("custom_secret2"), "the column stays on the engine")
        self.assertFalse(reads(self.eng, "bp-mgr", fieldname="custom_secret2"))
        self.assertFalse(reads(self.eng, "bp-viewer", fieldname="custom_secret2"))

    def test_a_first_time_add_that_fails_before_its_role_steps(self) -> None:
        """The run fails right after `secret2` is added: no role is written back, and `viewer` and `mgr` were written
        before the field existed. The compensation writes them again on the engine alone, with its hide; the record
        keeps them as they were."""
        held = copy.deepcopy(self.adapter.store.get_site(bpl027.TENANT).config["roles"])
        quarantine2 = full_step(1, "field.quarantine", "/entities/customer/fields/secret2", SECRET2, 15,
                                impact="destructive", parent="customer")
        self.compensated([field_add(1, SECRET2), role_up(2, role("viewer", "customer", "secret", "secret2")),
                          role_up(3, role("mgr", "customer", "secret", "secret2", scope="company"))],
                         [quarantine2, role_up(2, VIEWER_HIDES), role_up(3, MGR)], "idemp_c350_m1_first_add_early")
        self.assertFalse(reads(self.eng, "bp-mgr", fieldname="custom_secret2"))
        self.assertFalse(reads(self.eng, "bp-viewer", fieldname="custom_secret2"))
        self.assertTrue(reads(self.eng, "bp-mgr", fieldname="custom_note"), "the grant itself is kept")
        self.assertEqual(self.adapter.store.get_site(bpl027.TENANT).config["roles"], held)

    def test_a_failed_rollback_that_restores_the_field(self) -> None:
        """The third window of the same cause: a rollback restores `secret` and writes `mgr` with the hide, then fails;
        its compensation writes `mgr` back as the plan left it, and still with the hide."""
        fwd = artifact([full_step(1, "location.disable", "/locations/wh_a", WAREHOUSE, 17), role_up(2, MGR_PLAIN),
                        {**QUARANTINE, "seq": 3}], base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact([field_add(1), role_up(2, MGR), {**WH_BACK, "seq": 3}], kind="inverse",
                                        base=revision(self.revision + 1), target=self.revision))
        self.assertEqual(self.run_artifact(fwd, "idemp_c350_m1_rollback_fwd")["status"], "applied")
        self.assertFalse(reads(self.eng, "bp-mgr"))
        self.adapter.fault("execute", step_seq=3)
        out = self.rollback(fwd, "idemp_c350_m1_rollback_back")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertIn("/entities/customer/fields/secret", self.adapter.store.get_site(bpl027.TENANT).retained)
        self.assertFalse(reads(self.eng, "bp-mgr"))

    def test_a_restore_of_a_put_aside_entity(self) -> None:
        """`widget` (with `secret`) put aside earlier and `mgr` kept on it as the plan left it (no hide); the plan restores
        `widget` and writes `mgr` with the hide, a later step fails. Before the fix `mgr` read `secret` after it."""
        grant = {"entity": "widget", "actions": ["read"], "hiddenFields": []}
        plain = {**role("mgr", "widget", scope="company"), "permissions": [grant]}
        hid = {**plain, "permissions": [{**grant, "hiddenFields": ["secret"]}]}
        put_aside = full_step(2, "entity.quarantine", "/entities/widget", WIDGET, 16, impact="destructive")
        rebuild(self, [ent_add(1, WIDGET), role_up(2, role("viewer", "widget", "secret")), role_up(3, hid)], old=False)
        TestN1TwoIdsForOneEngineType.applies(self, [role_up(1, plain), put_aside], "idemp_c350_m1_entity_aside",
                                             inverse=[ent_add(1, WIDGET), role_up(2, hid)])
        self.compensated([ent_add(1, WIDGET), role_up(2, hid), full_step(3, "location.disable", "/locations/wh_a", WAREHOUSE, 17)],
                         [{**put_aside, "seq": 1}, role_up(2, plain), WH_BACK], "idemp_c350_m1_entity_restore")
        self.assertIn("/entities/widget", self.adapter.store.get_site(bpl027.TENANT).retained)
        self.assertFalse(reads(self.eng, "bp-mgr", doctype="Widget"))

    def test_a_field_the_failed_plan_put_aside_is_not_hidden_when_put_back(self) -> None:
        """Never narrower than the record: on a site from before slice C `mgr` reads the live `secret`. A plan puts it
        aside and fails; the compensation puts it back and writes `mgr` back with the rules it had (no added hide, so no
        masked grant), since a field the plan put aside is not one the plan added."""
        rebuild(self, [field_add(1), role_up(2, VIEWER_HIDES), role_up(3, MGR_PLAIN)], old=True)
        self.assertTrue(reads(self.eng, "bp-mgr"))
        before = perm_rows(self.eng)
        self.compensated([role_up(1, MGR_PLAIN), QUARANTINE, full_step(3, "location.disable", "/locations/wh_a", WAREHOUSE, 17)],
                         [WH_BACK, field_add(2), role_up(3, MGR_PLAIN)], "idemp_c350_m1_older_site")
        self.assertEqual(perm_rows(self.eng), before)


class TestL3EachGuardTurnsATestRed(_RoleSite):
    """Fix round 1, L3: three guards the read found green when broken."""

    applies = TestN1TwoIdsForOneEngineType.applies

    def test_a_child_of_a_type_read_under_its_other_id_is_a_gap(self) -> None:
        """`visibility_gaps`, child branch: `line` is held by `widget`; a role that reads `widget_` (one engine type with
        `widget`) reads `line.secret` through it, so it is a gap, matched by the engine's type."""
        holder = {**entity("widget", ("note", "string")), "relations": [
            {"id": "lines", "kind": "child_table", "target": "line", "cardinality": "many", "labels": {"en": "l"}}]}
        line = {**entity("line", ("qty", "string")), "kind": "child", "fields": [SECRET]}
        cfg = {"entities": [holder, line], "roles": [role("mgr", "widget_", "secret", scope="company")]}
        self.assertIn(("mgr", "line", "secret"), visibility_gaps(cfg))
        cfg["roles"] = [role("mgr", "gadget", scope="company")]  # control: a type that holds nothing of it
        self.assertNotIn(("mgr", "line", "secret"), visibility_gaps(cfg))

    def test_a_soft_hide_of_a_contract_native_field_is_kept(self) -> None:
        """`_quarantinedHides` drop: `cost_price` of `item` lives on the native `valuation_rate` (no custom field of that
        name), so the type still holds it and the hide is kept. Here `valuation_rate` sits on level 0 (no tenant mask),
        where it cannot be kept from the role: the grant is withheld (fail closed). Dropping the hide would read it."""
        eng = engine()
        backend = backend_for(eng)
        entity_add(backend, entity("item", ("note", "string")))
        grant = {"entity": "item", "actions": ["read"], "hiddenFields": ["cost_price"], "_quarantinedHides": ["cost_price"]}
        backend.execute_step(TENANT_031, role_step({**role("sales_rep", "item"), "permissions": [grant]}))
        self.assertFalse(can_read(eng, "bp-sales_rep", "Item", "valuation_rate"))
        backend.execute_step(TENANT_031, role_step({**role("sales_rep", "item"), "permissions": [
            {"entity": "item", "actions": ["read"], "hiddenFields": [], "_quarantinedHides": []}]}))
        self.assertTrue(can_read(eng, "bp-sales_rep", "Item", "valuation_rate"), "control: with no hide the role reads it")

    def test_an_entity_restored_under_its_other_id_gives_the_hidden_field_its_place(self) -> None:
        """`_refuse_unenforced`, `added` of an `entity.add` keyed by the engine's type: on a site from before N1 that holds
        `widget` and, put aside, `widget_` (field `later`), a plan restores `widget_` and writes `mgr` (on `widget`,
        hiding `later` only). The engine is asked about `mgr` with `later` taken as placed (its hide left out), so the
        first read of `widget.secret` is seen and the role step is refused."""
        mgr = role("mgr", "widget", "later", scope="company")  # `later` has no place: the engine withholds the grant
        rebuild(self, [ent_add(1, WIDGET), role_up(2, role("viewer", "widget", "secret")), role_up(3, mgr)], old=True)
        self.assertFalse(reads(self.eng, "bp-mgr", doctype="Widget"))
        quarantine = full_step(1, "entity.quarantine", "/entities/widget_", ALIAS, 16, impact="destructive")
        with mock.patch.object(ChangeEngineAdapter, "_refuse_aliases", lambda *_a: None):
            self.applies([ent_add(1, ALIAS)], "idemp_c350_l3_old_alias")
        self.applies([quarantine], "idemp_c350_l3_put_aside", inverse=[ent_add(1, ALIAS)])
        fields = self.eng.current_site_db().rows["tabCustom Field"]  # its column gone by hand: `later` has no place now
        for key in [k for k, row in fields.items() if row.get("fieldname") == "custom_later"]:
            del fields[key]
        self.eng.clear_cache(doctype="Widget")
        asked = []
        real = FrappeRuntimeBackend.role_gives_first_read

        def spy(backend, tenant, role_id, defn, fields):
            asked.append(copy.deepcopy(defn))
            return real(backend, tenant, role_id, defn, fields)

        with mock.patch.object(FrappeRuntimeBackend, "role_gives_first_read", spy):
            self.assertEqual(self.blocked([ent_add(1, ALIAS), role_up(2, mgr)]), [(2, "unsupported_value_type")])
        self.assertEqual([p["hiddenFields"] for d in asked for p in d["permissions"]], [[]])


class TestL4ARuledFieldOnANativeLevel0Field(_RoleSite):
    """Fix round 1, L4: a ruled field whose id is a native field of the type on level 0 can only be kept from a role by
    withholding the role's whole grant, so a first-time `field.add` of it is refused at plan."""

    assert_refused_in_one_plan = TestN1TwoIdsForOneEngineType.assert_refused_in_one_plan

    def setUp(self) -> None:
        super().setUp()
        self.site([], old=False)

    def test_refused_at_plan_and_nothing_written(self) -> None:
        name = {"id": "customer_name", "type": "string", "labels": {"en": "name"}, "visibleToRoles": ["owner"]}
        self.assertEqual(int(self.eng.get_meta("Customer").get_field("customer_name").permlevel or 0), 0)
        hides = role_up(2, role("viewer", "customer", "customer_name"))  # the site's `viewer`: no gap of its own
        self.assertEqual(self.blocked([field_add(1, name), hides]), [(1, "unsupported_value_type")])
        self.assert_refused_in_one_plan([field_add(1, name), hides], [(1, "unsupported_value_type")])
        self.assertIsNone(self.eng.get_meta("Customer").get_field("custom_customer_name"))
        self.assertEqual(self.blocked([field_add(1, {**name, "visibleToRoles": []})]), [], "no rule: as before")
        self.assertEqual(self.blocked([field_add(1, {**name, "id": "secret"}), role_up(2, VIEWER_HIDES)]), [],
                         "not a native name: as before")


if __name__ == "__main__":
    unittest.main()
