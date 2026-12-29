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
from datetime import timedelta
from unittest import mock

from change_engine.adapter import FrappeBackendError
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend
from change_engine.api.endpoints import FrappeDeploymentAdapter
from change_engine.guarded_apply.report_engine import execute_report_deployment
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity,
    setUpModule,
    tearDownModule,
)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    APPROVALS, LEGACY_REPORT, OLD_CODE, WAREHOUSE, UndoSite, artifact, entity_add, full_step, report, revision, role)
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
        """Its removal from the Blueprint writes nothing and applies (#1115 M2 b, `TestFix1AReportThatIsGone`)."""
        self.ours()
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        self.assert_refused(report_upsert(1, CHANGED), "report_changed")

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


def unstamp(rows: list) -> None:
    """Our deployment rows as code older than slice 5 A left them: nothing to compare with."""
    for rec in rows:
        stored = json.loads(rec["outcome_json"])
        stored.pop("written_report", None)
        rec["outcome_json"] = json.dumps(stored)


FAILS_AT_STEP_2 = full_step(2, "location.disable", "/locations/wh_a", WAREHOUSE, 17)
BACKEND = "change_engine.adapter.frappe_backend"


class TestFix1OurOwnFailedWrite(_Site):
    """#1115 M1, M3: a failure of our own switch leaves the truth in the audit rows, never a stranded report."""

    def newest(self) -> tuple[str, dict]:
        rec = max(self.audit(), key=lambda r: r["created_at"])
        return rec["status"], json.loads(rec.get("outcome_json") or "{}")

    def test_m1_an_update_that_raised_and_left_the_row_as_it_was_is_failed_clean_with_no_hold(self) -> None:
        self.ours()
        clerk = full_step(1, "role.upsert", "/roles/clerk", role("clerk", "customer"), 7, impact="access")
        with mock.patch.object(FrappeDeploymentAdapter, "set_report_disabled", side_effect=RuntimeError("lock wait")):
            _, out = self.apply([clerk, report_disable(2)], "idemp_bpl033b_m1_clean")
        self.assertEqual((out["status"], self.site_state(), int(self.row()["disabled"])), ("compensated", "ready", 0), out)
        self.assertEqual([s["status"] for s in out["steps"]], ["compensated", "failed"], out)
        self.assertEqual((self.newest()[0], self.newest()[1]["written_report"]), ("FAILED_CLEAN", None))
        self.assertNotIn("PREPARED", [r["status"] for r in self.audit()], "a hold was left although nothing was written")
        _, out = self.apply([report_disable(1)], "idemp_bpl033b_m1_again")
        self.assertEqual((out["status"], int(self.row()["disabled"])), ("applied", 1), out)

    def test_m1_an_update_that_raised_after_it_landed_is_held_with_what_we_wrote(self) -> None:
        self.ours()
        real = FrappeDeploymentAdapter.set_report_disabled

        def landed_then_raised(dep, name, disabled=1):
            real(dep, name, disabled)
            raise RuntimeError("the commit answered late")

        with mock.patch.object(FrappeDeploymentAdapter, "set_report_disabled", landed_then_raised), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_disable(1))
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("recovery_required", False))
        status, stored = self.newest()
        self.assertEqual((status, stored["written_report"]["disabled"]), ("RECOVERY_REQUIRED", 1))

    def test_m3_a_failed_final_row_is_held_with_what_we_wrote_and_the_way_out_works(self) -> None:
        self.ours()
        real, calls = FrappeDeploymentAdapter.persist_final_outcome_and_audit, []

        def first_fails(dep, dep_id, record):
            calls.append(record["outcome"]["status"])
            if len(calls) == 1:
                raise RuntimeError("the final row could not be written")
            return real(dep, dep_id, record)

        with mock.patch.object(FrappeDeploymentAdapter, "persist_final_outcome_and_audit", first_fails), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_disable(1))
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("recovery_required", False))
        status, stored = self.newest()
        self.assertEqual((status, stored["written_report"]["disabled"], stored["prior_disposition"]),
                         ("RECOVERY_REQUIRED", 1, "REPORT_DISABLED_BY_PLAN"))
        for case, reason in (("our unfinished switch", "report_unfinished"), ("then a person's edit", "report_changed")):
            if reason == "report_changed":
                self.row()["json"] = '{"columns": [["hand", "Customer"]]}'
            with self.subTest(case), self.assertRaises(FrappeBackendError) as err:
                self.backend.execute_step(bpl027.TENANT, report_upsert(1, CHANGED))
            self.assertEqual((err.exception.details, getattr(err.exception, "report_reason", None)),
                             ({"reasonCode": "protected_subject"}, reason))
        self.row()["json"] = stored["written_report"]["json"]
        # the way out (runbook): once the engine owner has resolved the hold, switching the report on by hand matches our
        # last APPLIED row again, and the same removal applies
        max(self.audit(), key=lambda r: r["created_at"])["status"] = "FAILED_CLEAN"
        self.row()["disabled"] = 0
        _, out = self.apply([report_disable(1)], "idemp_bpl033b_m3_way_out")
        self.assertEqual((out["status"], int(self.row()["disabled"])), ("applied", 1), out)


class TestFix1AReportThatIsGone(_Site):
    """#1115 M2: taking a report that is gone out of the Blueprint writes nothing over anybody; it is never made again."""

    def test_m2b_disable_of_a_deleted_report_applies_writes_nothing_and_the_id_stays_refused(self) -> None:
        self.ours()
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        rows = len(self.audit())
        _, out = self.apply([report_disable(1)], "idemp_bpl033b_m2b_gone")
        self.assertEqual((out["status"], self.row(), len(self.audit())), ("applied", None, rows), out)
        self.assert_refused(report_upsert(1, report("customer")), "report_changed")  # never made again

    def test_m2b_a_later_failure_undoes_that_removal_on_the_record_alone(self) -> None:
        self.ours()
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.forward(report_disable(1), report_upsert(2, report("customer"))), "idemp_bpl033b_m2b_undo")
        self.assertEqual((out["status"], self.site_state(), self.row()), ("compensated", "ready", None), out)

    def test_m2b_a_later_report_back_before_the_undo_fails_closed(self) -> None:
        """The undo is record-only only while the report is still gone: one a person made again meanwhile is never
        claimed as compensated."""
        self.ours()
        saved = self.eng.current_site_db().rows["tabReport"].pop("stock_on_hand")
        real = self.backend.execute_step

        def step(tenant, s, legacy_report=None):
            if s["kind"] == "location.disable":  # a person makes the report again, their way, then step 2 fails
                self.eng.current_site_db().rows["tabReport"]["stock_on_hand"] = {**saved, "json": '{"columns": []}'}
                raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)
            return real(tenant, s, legacy_report=legacy_report)

        with mock.patch.object(self.backend, "execute_step", side_effect=step):
            out = self.run_artifact(self.forward(report_disable(1), report_upsert(2, report("customer"))),
                                    "idemp_bpl033b_m2b_back")
        self.assertEqual((out["status"], self.row()["json"]), ("recovery_required", '{"columns": []}'), out)

    def test_m2a_the_way_out_for_a_report_with_no_stamp(self) -> None:
        """README and runbook: delete it by hand with the second person, take it out of the Blueprint, make it under a
        new id."""
        self.ours()
        unstamp(self.audit())
        self.assert_refused(report_upsert(1, CHANGED), "report_unverifiable")
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        new = {**report("customer"), "id": "stock_on_hand_v2"}
        back = artifact([report_upsert(1, report("customer")), full_step(2, "report.disable", "/reports/stock_on_hand_v2", new, 11)],
                        kind="inverse", base=revision(self.revision + 1), target=self.revision)
        art = artifact([report_upsert(1, new), report_disable(2)], base=revision(self.revision), target=self.revision + 1,
                       inverse=back)
        out = self.run_artifact(art, "idemp_bpl033b_m2a_one_plan")  # one plan: out of the Blueprint, made under a new id
        self.assertEqual((out["status"], int(self.row("stock_on_hand_v2")["disabled"])), ("applied", 0), out)
        out = self.run_artifact(art, "idemp_bpl033b_m2a_back", operation="rollback")  # would make the old one again
        self.assertEqual((out["status"], out["error"]["details"].get("reasonCode"), self.site_state()),
                         ("rejected", "protected_subject", "ready"), out)
        self.assertIsNone(self.row())


class _Legacy(UndoSite):
    """A report with no entity the old code made (its `dep_rep_` row names it), with no stamp unless `stamped`."""
    stamped = False

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)]])
        if not self.stamped:
            unstamp(self.rep_rows())
        self.restore = full_step(1, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)
        self.fix = full_step(1, "report.upsert", "/reports/stock_on_hand", report("customer"), 10)

    def rep_rows(self) -> list:
        return [r for r in self.eng.current_site_db().rows["tabChange Engine Audit"].values()
                if str(r.get("deployment_id", "")).startswith("dep_rep_")]

    def row(self) -> dict:
        return self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]

    def refused(self, step: dict, legacy: dict | None = None) -> None:
        held = json.dumps(self.row(), sort_keys=True, default=str)
        if legacy is None:  # the enable: the plan and the readiness check refuse it too
            self.assertEqual(self.backend.inspect_report_plan(bpl027.TENANT, step), ("blocked", "protected_subject"))
            with self.assertRaises(FrappeBackendError) as ready:
                self.backend.check_ready(bpl027.TENANT, [step])
            self.assertEqual(getattr(ready.exception, "report_reason", None), "report_changed")
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, step, legacy_report=legacy)
        self.assertEqual((err.exception.details.get("reasonCode"), err.exception.side_effect_free), ("protected_subject", True))
        self.assertEqual(json.dumps(self.row(), sort_keys=True, default=str), held, "the person's version was written over")


class TestFix1LegacyReportsAskTheSameCheck(_Legacy):
    """#1115 M4, M5: the legacy enable and the legacy fix in place compare the row with what the old code wrote, Custom
    Role readers included; a report with no stamp is never stamped by the enable."""

    def test_m4_an_unstamped_report_a_person_edited_while_off_is_not_switched_on(self) -> None:
        self.row()["disabled"] = 1
        self.row()["json"] = '{"columns": [["hand", "Sales Order"]]}'
        self.refused(self.restore)

    def test_m4_an_unstamped_report_with_a_custom_role_reader_is_not_switched_on(self) -> None:
        self.row()["disabled"] = 1
        with mock.patch.object(FrappeDeploymentAdapter, "_custom_role_readers", lambda dep, name: ["Hand Role"]):
            self.refused(self.restore)

    def test_m4_m6_an_unstamped_report_as_the_old_code_left_it_is_switched_on_and_never_stamped(self) -> None:
        self.row()["disabled"] = 1
        self.backend.execute_step(bpl027.TENANT, self.restore)
        self.assertEqual(int(self.row()["disabled"]), 0)
        stored = json.loads(max(self.rep_rows(), key=lambda r: r["created_at"])["outcome_json"])
        self.assertEqual((stored["disposition"], stored["written_report"]), ("REPORT_ENABLED_BY_PLAN", None))

    def test_m5_the_fix_in_place_refuses_a_custom_role_reader(self) -> None:
        with mock.patch.object(FrappeDeploymentAdapter, "_custom_role_readers", lambda dep, name: ["Hand Role"]):
            self.assertEqual(self.backend.legacy_report_refusal(bpl027.TENANT, self.fix, LEGACY_REPORT), "protected_subject")
            self.refused(self.fix, LEGACY_REPORT)


class TestFix2ALegacyReportMustBeOurs(_Legacy):
    """#1115 N1: a report exactly as the old code would write it, but named by no `dep_rep_` row of this site, is not
    ours: the enable and the fix in place refuse it (`protected_subject`), at every place the check can be reached."""

    def setUp(self) -> None:
        super().setUp()
        self.row()["disabled"] = 1  # the enable's report: held disabled on its old type
        self.held, self.count = json.dumps(self.row(), sort_keys=True, default=str), len(self.rep_rows())

    def forget(self) -> None:
        """No row of ours names the report any more (the audit table stays)."""
        table = self.eng.current_site_db().rows["tabChange Engine Audit"]
        for key in [k for k, r in table.items() if str(r.get("deployment_id", "")).startswith("dep_rep_")]:
            table.pop(key)
        self.count = 0

    def assert_untouched(self, err: FrappeBackendError) -> None:
        self.assertEqual((err.details.get("reasonCode"), err.side_effect_free), ("protected_subject", True))
        self.assertEqual(json.dumps(self.row(), sort_keys=True, default=str), self.held, "a report not ours was written")
        self.assertEqual(len(self.rep_rows()), self.count, "a report not ours got a deployment row")

    def test_n1_the_enable_is_blocked_at_plan(self) -> None:
        self.forget()
        self.assertEqual(self.backend.inspect_report_plan(bpl027.TENANT, self.restore), ("blocked", "protected_subject"))

    def test_n1_the_enable_is_refused_at_readiness(self) -> None:
        self.forget()
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.check_ready(bpl027.TENANT, [self.restore])
        self.assertEqual(getattr(err.exception, "report_reason", None), "report_changed")
        self.assert_untouched(err.exception)

    def test_n1_the_enable_is_refused_at_its_step(self) -> None:
        self.forget()
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, self.restore)
        self.assert_untouched(err.exception)

    def test_n1_the_enable_is_refused_under_the_locks(self) -> None:
        real = self.backend._switch_report

        def switch(*args, **kwargs):
            self.forget()  # after the step's first check, before the locked one
            return real(*args, **kwargs)

        with mock.patch.object(self.backend, "_switch_report", side_effect=switch), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, self.restore)
        self.assert_untouched(err.exception)

    def enabled(self) -> None:
        """The fix in place's report: enabled, as the old code left it."""
        self.row()["disabled"] = 0
        self.held = json.dumps(self.row(), sort_keys=True, default=str)

    def test_n1_the_fix_in_place_is_blocked_at_plan(self) -> None:
        self.enabled()
        self.forget()
        self.assertEqual(self.backend.legacy_report_refusal(bpl027.TENANT, self.fix, LEGACY_REPORT), "protected_subject")

    def test_n1_the_fix_in_place_is_refused_at_its_step(self) -> None:
        self.enabled()
        self.forget()
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, self.fix, legacy_report=LEGACY_REPORT)
        self.assert_untouched(err.exception)

    def test_n1_the_fix_in_place_is_refused_under_the_locks(self) -> None:
        self.enabled()
        real = execute_report_deployment

        def deploy(*args, **kwargs):
            self.forget()  # after `_deploy_report`'s first check, before the report engine's locked one
            return real(*args, **kwargs)

        with mock.patch(f"{BACKEND}.execute_report_deployment", side_effect=deploy), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, self.fix, legacy_report=LEGACY_REPORT)
        self.assert_untouched(err.exception)

    def test_n1_control_the_same_report_named_by_our_row_is_enabled(self) -> None:
        self.backend.execute_step(bpl027.TENANT, self.restore)
        self.assertEqual(int(self.row()["disabled"]), 0)


class TestFix2LegacyGuardsHaveTests(_Legacy):
    """#1115 N2: the stamp leg and the failed-read leg of `_legacy_refusal`, on a report a deployment of ours stamped."""
    stamped = True

    def test_n2_a_stamped_report_edited_where_the_content_compare_does_not_look_is_refused(self) -> None:
        self.row()["description"] = "hand note"  # `legacy_report_refusal` never reads it; the stamp does
        self.assertEqual(self.backend.legacy_report_refusal(bpl027.TENANT, self.fix, LEGACY_REPORT), "protected_subject")
        self.row()["disabled"] = 1
        self.refused(self.restore)

    def test_n2_control_the_same_stamped_report_unedited_is_enabled(self) -> None:
        self.row()["disabled"] = 1
        self.backend.execute_step(bpl027.TENANT, self.restore)
        self.assertEqual(int(self.row()["disabled"]), 0)

    def test_n2_a_failed_read_refuses_never_passes(self) -> None:
        # slice C (#1115 fix-check N3): the ownership read itself failing is refused too, never taken as ours
        for owner, name in ((FrappeDeploymentAdapter, "report_differs_from_last_write"),
                            (FrappeDeploymentAdapter, "_custom_role_readers"), (FrappeRuntimeBackend, "_report_ours")):
            with self.subTest(read=name), mock.patch.object(owner, name, side_effect=RuntimeError("x")):
                self.row()["disabled"] = 0
                with self.assertRaises(FrappeBackendError) as fix:
                    self.backend.legacy_report_refusal(bpl027.TENANT, self.fix, LEGACY_REPORT)
                self.row()["disabled"] = 1
                with self.assertRaises(FrappeBackendError) as plan:
                    self.backend.inspect_report_plan(bpl027.TENANT, self.restore)
                for err in (fix.exception, plan.exception):
                    self.assertEqual((err.code, err.side_effect_free), ("engine_unavailable", True))


class TestFix1EveryGuardHasATest(_Site):
    """#1115 M6: each fail-closed guard the review's mutations left green."""

    def test_a_failed_compare_is_engine_unavailable_never_a_pass(self) -> None:
        self.ours()
        held = dict(self.row())
        with mock.patch.object(FrappeDeploymentAdapter, "report_differs_from_last_write", side_effect=RuntimeError("x")):
            for step in (report_upsert(1, CHANGED), report_disable(1)):
                with self.subTest(kind=step["kind"]), self.assertRaises(FrappeBackendError) as err:
                    self.backend.execute_step(bpl027.TENANT, step)
                self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))
        self.assertEqual(self.row(), held)

    def test_a_held_type_refuses_the_switch_before_any_row(self) -> None:
        self.ours()
        rows = len(self.audit())
        with mock.patch.object(FrappeDeploymentAdapter, "is_target_in_recovery_required", return_value=True), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_disable(1))
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("recovery_required", True))
        self.assertEqual((len(self.audit()), int(self.row()["disabled"])), (rows, 0))

    def test_a_lock_wait_that_cannot_be_set_refuses_the_switch_before_any_row(self) -> None:
        self.ours()
        rows = len(self.audit())
        with mock.patch(f"{BACKEND}.set_lock_wait_timeout_checked", return_value=False), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_disable(1))
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))
        self.assertEqual((len(self.audit()), int(self.row()["disabled"])), (rows, 0))

    def test_the_switch_stamps_the_custom_role_readers(self) -> None:
        with mock.patch.object(FrappeDeploymentAdapter, "_custom_role_readers", lambda dep, name: ["Hand Role"]):
            self.ours()
            for key, step in (("idemp_bpl033b_m6_off", report_disable(1)),
                             ("idemp_bpl033b_m6_on", report_upsert(1, report("customer")))):
                _, out = self.apply([step], key)
                self.assertEqual(out["status"], "applied", (step["kind"], out))


class TestFix1CompensationKeepsTheHandChange(_Site):
    """#1115 L2: a person's change between our step and its undo is kept; the run ends recovery_required."""

    def test_a_hand_change_before_the_undo_is_kept(self) -> None:
        self.ours()
        real = self.backend.execute_step

        def step(tenant, s, legacy_report=None):
            if s["kind"] == "location.disable":
                self.row()["json"] = '{"columns": [["hand", "Customer"]]}'  # a desk save after step 1
                raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)
            return real(tenant, s, legacy_report=legacy_report)

        with mock.patch.object(self.backend, "execute_step", side_effect=step):
            _, out = self.apply([report_upsert(1, CHANGED), FAILS_AT_STEP_2], "idemp_bpl033b_l2_undo")
        self.assertEqual((out["status"], self.site_state()), ("recovery_required", "recovery_required"), out)
        self.assertEqual(self.row()["json"], '{"columns": [["hand", "Customer"]]}', "the undo wrote over the hand change")


# ---------------------------------------------------------------- #1115 review of Eldon's side, M1
# An old report with no entity, switched off by a plan before slice B (no deployment row, no stamp), is put back by a
# `report.upsert` (the legacy enable). The put-back stores what it found and wrote (`switched_report`), never a stamp, so
# a later failing step of the same plan undoes it, a later plan may switch it off and be rolled back, a hand edit made
# after the put-back is still refused, and every other write (a plan's upsert, the direct door) still reads the report as
# unverifiable.
PUT_BACK = full_step(1, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)
SWITCH_OFF = full_step(2, "report.disable", "/reports/stock_on_hand", LEGACY_REPORT, 11)


class _OldSwitchedOff(UndoSite):
    """The old code made the report (its `dep_rep_` row names it, with nothing to compare) and switched it off with no row."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)],
                          [full_step(1, "report.disable", "/reports/stock_on_hand", LEGACY_REPORT, 11)]])
        table = self.eng.current_site_db().rows["tabChange Engine Audit"]
        for key in [k for k, r in table.items() if "_DISABLED_BY_PLAN" in str(r.get("outcome_json"))]:
            table.pop(key)  # code before slice B switched it off with no row
        unstamp(self.rep_rows())
        self.assertEqual(int(self.row()["disabled"]), 1)

    def rep_rows(self) -> list:
        return [r for r in self.eng.current_site_db().rows["tabChange Engine Audit"].values()
                if str(r.get("deployment_id", "")).startswith("dep_rep_")]

    def newest(self) -> dict:
        return json.loads(max(self.rep_rows(), key=lambda r: r["created_at"])["outcome_json"])

    def row(self) -> dict:
        return self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]

    def held(self) -> str:
        return json.dumps(self.row(), sort_keys=True, default=str)

    def put_back_plan(self) -> dict:
        """[put the report back, switch the warehouse off]; its inverse switches the report off again."""
        return self.forward(PUT_BACK, SWITCH_OFF)

    def switch_off_plan(self) -> dict:
        """A later plan that takes the report out of the Blueprint; its inverse puts it back."""
        off = full_step(1, "report.disable", "/reports/stock_on_hand", LEGACY_REPORT, 11)
        back = artifact([full_step(1, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)], kind="inverse",
                        base=revision(9), target=8)
        return artifact([off], base=revision(8), target=9, inverse=back)

    def assert_refused(self, step: dict, reason: str) -> None:
        held, rows = self.held(), len(self.rep_rows())
        self.assertEqual(self.backend.inspect_report_plan(bpl027.TENANT, step), ("blocked", "protected_subject"))
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, step)
        self.assertEqual((err.exception.details.get("reasonCode"), getattr(err.exception, "report_reason", None),
                          err.exception.side_effect_free), ("protected_subject", reason, True))
        self.assertEqual((self.held(), len(self.rep_rows())), (held, rows), "a refused step wrote")


class TestEldonM1APutBackCanBeUndone(_OldSwitchedOff):
    """The review's two runs: both fail at cf81ddd02 (`recovery_required`; `protected_subject`)."""

    def test_a_later_failure_switches_the_put_back_report_off_again(self) -> None:
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.put_back_plan(), "idemp_bpl033_m1_undo")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(int(self.row()["disabled"]), 1)

    def test_after_success_the_put_back_plan_rolls_back(self) -> None:
        fwd = self.put_back_plan()
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_m1_on")["status"], "applied")
        self.assertEqual(int(self.row()["disabled"]), 0)
        out = self.run_artifact(fwd, "idemp_bpl033_m1_on_back", operation="rollback")
        self.assertEqual((out["status"], out["site"]["state"], int(self.row()["disabled"])), ("applied", "ready", 1), out)

    def test_after_success_a_later_plan_switches_it_off_and_that_plan_rolls_back(self) -> None:
        self.assertEqual(self.run_artifact(self.put_back_plan(), "idemp_bpl033_m1_on")["status"], "applied")
        off = self.switch_off_plan()
        out = self.run_artifact(off, "idemp_bpl033_m1_off")
        self.assertEqual((out["status"], int(self.row()["disabled"])), ("applied", 1), out)
        out = self.run_artifact(off, "idemp_bpl033_m1_off_back", operation="rollback")
        self.assertEqual((out["status"], out["site"]["state"], int(self.row()["disabled"])), ("applied", "ready", 0), out)


class TestEldonM1NeverAStamp(_OldSwitchedOff):
    """The record proves what we switched, never that we wrote the content: no stamp, the direct door's compare unchanged."""

    def test_the_put_back_and_the_switch_off_store_what_they_switched_and_never_a_stamp(self) -> None:
        dep = self.backend._deployment_adapter(self.eng)
        for step, disabled in ((PUT_BACK, 0), (SWITCH_OFF, 1)):
            self.backend.execute_step(bpl027.TENANT, step)
            stored = self.newest()
            self.assertEqual((stored["written_report"], stored["switched_report"]["disabled"]), (None, disabled))
            self.assertIsNone(dep.report_differs_from_last_write(bpl027.TENANT, self.row()))

    def test_an_upsert_with_an_entity_is_still_refused_as_unverifiable_after_the_put_back(self) -> None:
        self.backend.execute_step(bpl027.TENANT, PUT_BACK)
        self.assert_refused(full_step(1, "report.upsert", "/reports/stock_on_hand", report("customer"), 10),
                            "report_unverifiable")


class TestEldonM1AHandChangeAfterThePutBackIsRefused(_OldSwitchedOff):

    def test_a_hand_edit_where_the_old_compare_does_not_look_is_refused(self) -> None:
        self.backend.execute_step(bpl027.TENANT, PUT_BACK)
        self.row()["description"] = "hand note"  # the old code's compare never reads it; the stored switch does
        self.assert_refused(SWITCH_OFF, "report_changed")

    def test_a_hand_switch_off_is_refused(self) -> None:
        self.backend.execute_step(bpl027.TENANT, PUT_BACK)
        self.row()["disabled"] = 1
        self.assert_refused(SWITCH_OFF, "report_changed")

    def test_a_custom_role_reader_added_after_the_put_back_is_refused(self) -> None:
        self.backend.execute_step(bpl027.TENANT, PUT_BACK)
        with mock.patch.object(FrappeDeploymentAdapter, "_custom_role_readers", lambda dep, name: ["Hand Role"]):
            self.assert_refused(SWITCH_OFF, "report_changed")

    def test_a_hand_edit_between_the_put_back_and_the_undo_is_held_not_written_over(self) -> None:
        self.adapter.fault("execute", step_seq=2)
        real, refusals = self.backend.execute_step, []

        def step(tenant, s, legacy_report=None):
            try:
                out = real(tenant, s, legacy_report=legacy_report)
            except FrappeBackendError as exc:
                refusals.append((s["kind"], getattr(exc, "report_reason", None)))
                raise
            if s["kind"] == "report.upsert":
                self.row()["description"] = "hand note"  # a person edits it between the put-back and the undo
            return out

        with mock.patch.object(self.backend, "execute_step", side_effect=step):
            out = self.run_artifact(self.put_back_plan(), "idemp_bpl033_m1_hand")
        self.assertEqual(out["status"], "recovery_required", out)
        self.assertIn(("report.disable", "report_changed"), refusals)
        self.assertEqual((self.row()["description"], int(self.row()["disabled"])), ("hand note", 0))


class TestEldonM1TheRecordIsReadOnTheNewestRowOnly(_OldSwitchedOff):
    """`_switch_record_refusal` decides on the row `report_differs_from_last_write` decides on, never an older one, and a
    failed read in it is refused, never passed."""

    def test_a_newer_row_of_ours_with_no_record_is_unverifiable(self) -> None:
        self.backend.execute_step(bpl027.TENANT, PUT_BACK)
        table = self.eng.current_site_db().rows["tabChange Engine Audit"]
        newest = max(self.rep_rows(), key=lambda r: r["created_at"])
        stored = {k: v for k, v in json.loads(newest["outcome_json"]).items() if k != "switched_report"}
        later = {**newest, "deployment_id": "dep_rep_" + "f" * 32, "outcome_json": json.dumps(stored),
                 "created_at": newest["created_at"] + timedelta(seconds=1)}
        table[later["deployment_id"]] = later
        self.assert_refused(SWITCH_OFF, "report_unverifiable")

    def test_a_failed_read_in_the_record_check_is_refused_and_writes_nothing(self) -> None:
        self.backend.execute_step(bpl027.TENANT, PUT_BACK)
        held, rows = self.held(), len(self.rep_rows())
        with mock.patch.object(FrappeDeploymentAdapter, "_custom_role_readers", side_effect=RuntimeError("x")), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, SWITCH_OFF)
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))
        self.assertEqual((self.held(), len(self.rep_rows())), (held, rows), "a refused step wrote")



class TestAccentsACompanyHoldingBothSpellings(_Site):
    """BPL-033 (accents): a site that already holds, from before this change, our plan report deleted by a person and
    the direct door's report under another spelling the store counts as the same (`stock_on_h\u00e1nd`). The store holds
    only the door's row. Nothing is renamed or deleted; the plan that touches the report stops (`protected_subject`, the
    stored row is not one we made under that name), a plan that does not touch it still applies."""

    def setUp(self) -> None:
        super().setUp()
        self.ours()
        site = self.eng.current_site_db()
        del site.rows["tabReport"]["stock_on_hand"]  # a person deletes the plan's report
        ours = next(r for r in self.audit() if r.get("status") == "APPLIED")
        twin = "stock_on_h\u00e1nd"
        site.rows["tabReport"][twin] = {**self.door_row(twin), "ref_doctype": "Customer"}
        site.rows["tabChange Engine Audit"]["dep_rep_0a1b2c3d4e5f"] = {
            **ours, "name": "dep_rep_0a1b2c3d4e5f", "deployment_id": "dep_rep_0a1b2c3d4e5f",
            "outcome_json": json.dumps({"status": "APPLIED", "report_name": twin})}
        self.twin = twin

    @staticmethod
    def door_row(name: str) -> dict:
        return {"name": name, "report_name": name, "report_type": "Report Builder", "is_standard": "No",
                "module": "Change Engine", "disabled": 0, "roles": [{"role": "Accounts User"}]}

    def test_the_plan_of_that_report_stops_and_another_plan_applies(self) -> None:
        held = json.dumps(self.row(self.twin), sort_keys=True, default=str)
        self.assertEqual(self.plan_blocked([report_upsert(1, CHANGED)]), [(1, "protected_subject")])
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_upsert(1, CHANGED))
        self.assertEqual(getattr(err.exception, "report_reason", None), "protected_subject")
        self.assertEqual(json.dumps(self.row(self.twin), sort_keys=True, default=str), held)
        self.assertIsNone(self.row("stock_on_hand"))
        _, out = self.apply([report_upsert(1, {**report("customer"), "id": "sales_by_day"})], "idemp_bpl033_acc_other")
        self.assertEqual(out["status"], "applied", "a plan that does not touch the report still applies")
        self.assertEqual(json.dumps(self.row(self.twin), sort_keys=True, default=str), held)


if __name__ == "__main__":
    unittest.main()
