"""BPL-033 slice B: a report a person changed by hand is never overwritten by a plan (Q-960, option 1: stop and say so).

The plan path compares the report on the engine with our last written deployment row (the direct door's compare,
`report_differs_from_last_write`) at plan, at readiness, before the step's write and again under the report engine's locks:
a person's change, switch-off or delete is refused before anything is written. `report.disable` now writes its own
deployment row, so the next compare reads our true last write. On the wire the refusal is `protected_subject` on the
report's pointer (the contract's reason codes are a closed list); the error keeps `report_changed` or
`report_unverifiable` as `report_reason`. Offline, on the simulated engine; synthetic data.
"""
from __future__ import annotations

import json
import unittest
from unittest import mock

from change_engine.adapter import FrappeBackendError
from change_engine.api.endpoints import FrappeDeploymentAdapter
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity,
    setUpModule,
    tearDownModule,
)
from change_engine.tests.test_bpl_033_nothing_ignored import APPROVALS, UndoSite, artifact, entity_add, full_step, report, revision
from change_engine.tests.test_bpl_033_slice4_clean_refusal import VAT, report_upsert

CHANGED = {**report("customer"), "labels": {"en": "y", "ar": "y"}}


def report_disable(seq: int, name: str = "stock_on_hand") -> dict:
    return full_step(seq, "report.disable", f"/reports/{name}", report("customer"), 11)


class _Site(UndoSite):
    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer"), "fields": [VAT]})]], old_code=False)

    def apply(self, steps: list, key: str) -> tuple[dict, dict]:
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1)
        out = self.run_artifact(art, key)
        if out["status"] == "applied":
            self.revision += 1
        return art, out

    def ours(self, key: str = "idemp_bpl033b_ours") -> dict:
        art, out = self.apply([report_upsert(1, report("customer"))], key)
        self.assertEqual(out["status"], "applied", out)
        return art

    def row(self, name: str = "stock_on_hand") -> dict | None:
        return self.eng.current_site_db().rows.get("tabReport", {}).get(name)

    def audit(self) -> list:
        rows = self.eng.current_site_db().rows.get("tabChange Engine Audit", {}).values()
        return [r for r in rows if str(r.get("deployment_id", "")).startswith("dep_rep_")]

    def plan_blocked(self, steps: list) -> list:
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1)
        return [(s["seq"], s.get("reasonCode")) for s in self.call("plan", {"artifact": art})["steps"]
                if s["disposition"] == "blocked"]

    def assert_refused(self, step: dict, reason: str) -> None:
        """Plan blocks the step; execute refuses it before any write, with the same reason; nothing on the engine moves."""
        held, rows = json.dumps(self.row(), sort_keys=True, default=str), len(self.audit())
        self.assertEqual(self.plan_blocked([step]), [(1, "protected_subject")])
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, step)
        self.assertEqual((err.exception.details, getattr(err.exception, "report_reason", None)),
                         ({"reasonCode": "protected_subject"}, reason))
        self.assertTrue(err.exception.side_effect_free)
        self.assertEqual(json.dumps(self.row(), sort_keys=True, default=str), held, "the person's version was written over")
        self.assertEqual(len(self.audit()), rows, "a refused step left a deployment row")


class TestAHandChangedReportStopsThePlan(_Site):
    """Points 1 and 2: a report a person changed is refused at plan and on execute, nothing written."""

    def test_a_content_change_or_a_reader_change_is_refused(self) -> None:
        self.ours()
        for case, change in (("columns", {"json": '{"columns": [["name", "Customer"]]}'}),
                             ("readers alone", {"roles": [{"role": "Hand Role"}]})):
            with self.subTest(case=case):
                saved = dict(self.row())
                self.row().update(change)
                self.assert_refused(report_upsert(1, CHANGED), "report_changed")
                self.assert_refused(report_disable(1), "report_changed")
                self.row().clear()
                self.row().update(saved)
        _, out = self.apply([report_upsert(1, CHANGED)], "idemp_bpl033b_unchanged")
        self.assertEqual(out["status"], "applied", "our own report, unchanged, still takes a new plan")

    def test_a_hand_change_after_the_plan_stops_before_step_1(self) -> None:
        self.ours()
        art = artifact([report_upsert(1, {**report("customer"), "id": "sales_by_day"}), report_upsert(2, CHANGED)],
                       base=revision(self.revision), target=self.revision + 1)
        plan = self.call("plan", {"artifact": art})
        self.assertEqual(plan["verdict"], "auto_approved", plan)
        self.row()["json"] = '{"columns": [["name", "Customer"]]}'  # a desk save between the plan and the apply
        out = self.call("apply", {"idempotencyKey": "idemp_bpl033b_after_plan", "artifact": art,
                                  "planToken": plan["planToken"], "approvals": APPROVALS})
        # the apply judges every step again before step 1 (inspect), and so does the readiness check (prepare)
        self.assertEqual((out["status"], out["error"]["stage"], out["error"]["details"]["reasonCode"]),
                         ("rejected", "inspect", "protected_subject"), out)
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.check_ready(bpl027.TENANT, art["steps"])
        self.assertEqual((err.exception.stage, getattr(err.exception, "report_reason", None)), ("execute", "report_changed"))
        self.assertIsNone(self.row("sales_by_day"), "step 1 wrote before the refusal")
        self.assertEqual(self.row()["json"], '{"columns": [["name", "Customer"]]}')


    def test_a_custom_role_reader_added_after_our_write_is_refused(self) -> None:
        self.ours()
        with mock.patch.object(FrappeDeploymentAdapter, "_custom_role_readers", lambda dep, name: ["Hand Role"]):
            self.assert_refused(report_upsert(1, CHANGED), "report_changed")

    def test_a_save_after_the_first_check_is_refused_under_the_locks(self) -> None:
        """The check again under the report engine's locks (`report_check` on its Step 5 read, and `_switch_report`'s own
        re-check): a person's save lands after the first check and before the locked read."""
        self.ours()
        for step in (report_upsert(1, CHANGED), report_disable(1)):
            with self.subTest(kind=step["kind"]):
                real = FrappeDeploymentAdapter.begin_fresh_read_view
                saved = dict(self.row())

                def save_then_view(dep):  # the locks are held; the save is committed just before the fresh read view
                    self.row()["json"] = '{"columns": [["hand", "Customer"]]}'
                    return real(dep)

                rows = len(self.audit())
                with mock.patch.object(FrappeDeploymentAdapter, "begin_fresh_read_view", save_then_view), \
                        self.assertRaises(FrappeBackendError) as err:
                    self.backend.execute_step(bpl027.TENANT, step)
                self.assertEqual((err.exception.details, getattr(err.exception, "report_reason", None)),
                                 ({"reasonCode": "protected_subject"}, "report_changed"))
                self.assertEqual(self.row()["json"], '{"columns": [["hand", "Customer"]]}', "the save was written over")
                self.assertEqual(int(self.row()["disabled"]), 0)
                audit = self.audit()
                self.assertEqual(len(audit), rows, "the refusal left a deployment row")
                self.row().clear()
                self.row().update(saved)


class TestDisableWritesItsRow(_Site):
    """Point 3: our disable leaves a deployment row; a switch-off, delete or missing stamp by anyone else is refused."""

    def test_our_disable_is_stamped_and_the_next_upsert_applies(self) -> None:
        self.ours()
        _, out = self.apply([report_disable(1)], "idemp_bpl033b_disable")
        self.assertEqual(out["status"], "applied", out)
        newest = max(self.audit(), key=lambda r: r["created_at"])
        stored = json.loads(newest["outcome_json"])
        self.assertEqual((newest["status"], stored["disposition"], stored["written_report"]["disabled"]),
                         ("APPLIED", "REPORT_DISABLED_BY_PLAN", 1))
        self.assertEqual(int(self.row()["disabled"]), 1)
        _, out = self.apply([report_upsert(1, report("customer"))], "idemp_bpl033b_enable_again")  # the retained one
        self.assertEqual(out["status"], "applied", out)  # our own disable is not read as a person's change
        self.assertEqual(int(self.row()["disabled"]), 0)

    def test_a_report_switched_off_by_hand_is_refused(self) -> None:
        """Also a report with an entity that a plan switched off before slice B (that disable wrote no row): it reads the
        same. The way out: switch it on again by hand, so it matches our last write; the plan then applies."""
        self.ours()
        self.row()["disabled"] = 1
        self.assert_refused(report_upsert(1, CHANGED), "report_changed")
        self.assert_refused(report_disable(1), "report_changed")
        self.row()["disabled"] = 0
        _, out = self.apply([report_upsert(1, CHANGED)], "idemp_bpl033b_on_by_hand")
        self.assertEqual(out["status"], "applied", out)

    def test_a_report_deleted_by_hand_is_not_made_again(self) -> None:
        self.ours()
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        self.assert_refused(report_upsert(1, CHANGED), "report_changed")
        self.assert_refused(report_disable(1), "report_changed")

    def test_our_report_with_no_stamp_is_refused(self) -> None:
        """Made before deployment rows stored what they wrote (slice 5 A): nothing to compare, so the stricter reading."""
        self.ours()
        for rec in self.audit():
            stored = json.loads(rec["outcome_json"])
            stored.pop("written_report", None)
            rec["outcome_json"] = json.dumps(stored)
        self.assert_refused(report_upsert(1, CHANGED), "report_unverifiable")
        self.assert_refused(report_disable(1), "report_unverifiable")


class TestGoingBack(_Site):
    """Point 4: the rollback of a plan that wrote the report still works, and never writes over a later hand change."""

    def test_rollback_works_and_then_refuses_after_a_hand_change(self) -> None:
        art = self.ours()
        out = self.run_artifact(art, "idemp_bpl033b_back", operation="rollback")
        self.assertEqual((out["status"], int(self.row()["disabled"])), ("applied", 1), out)
        self.revision -= 1
        art = self.ours("idemp_bpl033b_ours_again")  # applies again over our own switched-off report
        self.row()["roles"] = [{"role": "Hand Role"}]
        held = json.dumps(self.row(), sort_keys=True, default=str)
        out = self.run_artifact(art, "idemp_bpl033b_back_hand", operation="rollback")
        self.assertEqual((out["status"], out["error"]["details"].get("reasonCode")), ("rejected", "protected_subject"), out)
        self.assertEqual(self.site_state(), "ready")
        self.assertEqual(json.dumps(self.row(), sort_keys=True, default=str), held, "the rollback wrote over the hand change")


if __name__ == "__main__":
    unittest.main()
