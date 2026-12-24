"""BPL-033 slice 4: a clean "no" from the engine at the write puts the steps back; an unreadable one still ends in recovery.

Eldon's next-slice list on #938 (the family of item 18): the engine refuses a write the plan could not foresee, for example
every property setter of a type that holds a field someone made by hand with a default the engine refuses. The guarded
writer reads the target back as it was, so the step is side-effect free: compensation undoes the earlier steps, the site
stays usable, and the same change applies once the hand field is fixed. A write that went through before the refusal, in
the same step or in the writer, stays fail closed (recovery_required). Offline, on the simulated engine; synthetic data.
"""
from __future__ import annotations

import contextlib
import copy
import unittest
from unittest import mock

from change_engine.adapter import FrappeBackendError
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity,
    setUpModule,
    tearDownModule,
)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    WAREHOUSE,
    UndoSite,
    artifact,
    engine_view,
    entity_add,
    full_step,
    report,
    revision,
)
from change_engine.tests.test_bpl_033_slice2_phantom_steps import choices, option_step, prop_step

VAT = {"id": "vat_number", "type": "string", "labels": {"en": "vat_number", "ar": "vat_number"}, "required": False}
HAND_FIELD = "Customer-custom_stage"


@contextlib.contextmanager
def setter_raises(eng, prop: str, *, after_write: bool = False):
    """The engine raises on a property setter save of `prop` on Customer, before or after the row is stored."""
    real = eng.make_property_setter

    def make_property_setter(args=None, **kwargs):
        ps = dict(args or kwargs)
        if ps.get("doctype") == "Customer" and ps.get("property") == prop:
            if after_write:
                real(args, **kwargs)
            raise RuntimeError("simulated engine validation error")
        return real(args, **kwargs)

    eng.make_property_setter = make_property_setter
    try:
        yield
    finally:
        eng.__dict__.pop("make_property_setter", None)


class _CustomerSite(UndoSite):
    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer"), "fields": [VAT]})]], old_code=False)

    def plant_hand_field(self) -> None:
        """A field made by hand (or by a migration that skips the check) whose choice default is not a choice: the engine
        now refuses every property setter save on Customer, which the plan cannot see (it reads the fields a step touches)."""
        rows = self.eng.current_site_db().rows["tabCustom Field"]
        rows[HAND_FIELD] = {**copy.deepcopy(rows["Customer-custom_vat_number"]), "name": HAND_FIELD,
                            "fieldname": "custom_stage", "label": "stage", "fieldtype": "Select",
                            "options": "open\nwon", "default": "lead"}

    def forward(self, key_rev: int | None = None) -> dict:
        """Step 1 disables the warehouse (a raw write that commits), step 2 makes vat_number mandatory (a property setter)."""
        rev = self.revision if key_rev is None else key_rev
        inverse = artifact([full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3),
                            prop_step(2, "/required", True, False)], kind="inverse", base=revision(rev + 1), target=rev)
        return artifact([full_step(1, "location.disable", "/locations/wh_a", WAREHOUSE, 17),
                         prop_step(2, "/required", False, True)], base=revision(rev), target=rev + 1, inverse=inverse)

    def warehouse_disabled(self) -> int:
        name = self.eng.db.get_value("Warehouse", {"warehouse_name": "wh_a"}, "name")
        return int(self.eng.db.get_value("Warehouse", name, "disabled") or 0)

    def mandatory(self) -> int:
        return int(self.eng.get_meta("Customer").get_field("custom_vat_number").reqd or 0)


class TestACleanEngineRefusalPutsTheStepsBack(_CustomerSite):
    def test_the_refused_step_compensates_the_site_stays_usable_and_the_change_applies_after_the_fix(self) -> None:
        self.plant_hand_field()
        before = engine_view(self.eng)
        fwd = self.forward()
        out = self.run_artifact(fwd, "idemp_bpl033_s4_clean")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual([s["status"] for s in out["steps"]], ["compensated", "failed"], out)
        self.assertEqual(out["error"]["code"], "engine_unavailable")
        self.assertEqual(engine_view(self.eng), before, "compensated, but the engine differs from before the apply")
        self.assertEqual((self.warehouse_disabled(), self.mandatory()), (0, 0))
        # the owner fixes the hand field; the same change applies (no deployment hold was left) and rolls back
        del self.eng.current_site_db().rows["tabCustom Field"][HAND_FIELD]
        out = self.run_artifact(fwd, "idemp_bpl033_s4_clean_again")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual((self.warehouse_disabled(), self.mandatory()), (1, 1))
        out = self.call("rollback", {"idempotencyKey": "idemp_bpl033_s4_clean_back", "forwardArtifact": fwd,
                                     "reason": "owner_request", "approvals": {
                                         "rollbackApproved": "01J00000000000000000000060",
                                         "gateApproved": "01J00000000000000000000061"}})
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual((self.warehouse_disabled(), self.mandatory()), (0, 0))

    def test_a_setter_the_engine_stored_before_it_raised_ends_in_recovery(self) -> None:
        with setter_raises(self.eng, "reqd", after_write=True):
            out = self.run_artifact(self.forward(), "idemp_bpl033_s4_half")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)


class TestARefusedNewTypeIsCleanOnlyWhenNothingStayed(_CustomerSite):
    """A new type (`entity.add` of an unmapped entity) the engine refuses: clean only when, after a rollback, neither
    its DocType row nor its table exists."""

    def apply_with_widget(self, key: str, *, after_write: bool, table_only: bool = False) -> dict:
        real = self.eng.get_doc

        def get_doc(payload, *a, **kw):
            doc = real(payload, *a, **kw)
            if isinstance(payload, dict) and payload.get("doctype") == "DocType" and payload.get("name") == "Widget":
                insert = doc.insert

                def refuse(*ia, **ikw):
                    if after_write:
                        insert(*ia, **ikw)
                    if table_only:  # the schema change committed, the row did not
                        self.eng.current_site_db().table_columns["tabWidget"] = []
                    raise RuntimeError("simulated engine validation error")

                object.__setattr__(doc, "insert", refuse)
            return doc

        rev, widget = self.revision, entity("widget", ("note", "string"))
        inverse = artifact([full_step(1, "entity.quarantine", "/entities/widget", widget, 16, impact="destructive"),
                            full_step(2, "location.upsert", "/locations/wh_a", WAREHOUSE, 3)],
                           kind="inverse", base=revision(rev + 1), target=rev)
        fwd = artifact([full_step(1, "location.disable", "/locations/wh_a", WAREHOUSE, 17), entity_add(widget, seq=2)],
                       base=revision(rev), target=rev + 1, inverse=inverse)
        self.eng.get_doc = get_doc
        try:
            return self.run_artifact(fwd, key)
        finally:
            self.eng.__dict__.pop("get_doc", None)

    def test_refused_before_it_was_stored_compensates(self) -> None:
        before = engine_view(self.eng)
        out = self.apply_with_widget("idemp_bpl033_s4_type_clean", after_write=False)
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual((engine_view(self.eng), self.warehouse_disabled()), (before, 0))

    def test_stored_then_raised_ends_in_recovery(self) -> None:
        for key, how in (("idemp_bpl033_s4_type_half", {"after_write": True}),
                         ("idemp_bpl033_s4_type_table", {"after_write": False, "table_only": True})):
            with self.subTest(**how):
                self.setUp()
                out = self.apply_with_widget(key, **how)
                self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)


class TestARefusalAfterAWriteOfTheSameStepIsNotClean(_CustomerSite):
    """The writer's clean refusal is side-effect free for the step only while the step wrote nothing before it."""

    def run_step(self, step: dict, prop: str) -> FrappeBackendError:
        with setter_raises(self.eng, prop), self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, step)
        return err.exception

    def test_a_single_refused_setter_is_clean(self) -> None:
        got = self.run_step(prop_step(1, "/required", False, True), "reqd")
        self.assertEqual(got.code, "engine_unavailable")
        self.assertTrue(got.side_effect_free)

    def test_a_quarantine_refused_at_its_second_setter_is_not_clean(self) -> None:
        quarantine = full_step(1, "field.quarantine", "/entities/customer/fields/vat_number", VAT, 15, parent="customer")
        got = self.run_step(quarantine, "hidden")  # reqd 0 was written first
        self.assertFalse(got.side_effect_free)

    def test_a_restore_refused_after_its_first_setter_is_not_clean(self) -> None:
        quarantine = full_step(1, "field.quarantine", "/entities/customer/fields/vat_number", VAT, 15, parent="customer")
        self.backend.execute_step(bpl027.TENANT, quarantine)
        restore = full_step(1, "field.add", "/entities/customer/fields/vat_number", VAT, 4, parent="customer")
        got = self.run_step(restore, "reqd")  # hidden 0 was written first
        self.assertFalse(got.side_effect_free)

    def test_a_refused_report_is_clean_unless_the_step_made_its_type(self) -> None:
        from change_engine.api.endpoints import FrappeDeploymentAdapter

        def refuse(dep, name, doc):
            raise RuntimeError("simulated engine validation error")

        for entity_id, clean in (("customer", True), ("widget", False)):  # widget: the step makes the type first
            with self.subTest(entity=entity_id), mock.patch.object(FrappeDeploymentAdapter, "apply_report", refuse), \
                    self.assertRaises(FrappeBackendError) as err:
                self.backend.execute_step(bpl027.TENANT, report_upsert(1, {**report(entity_id), "id": f"rep_{entity_id}"}))
            self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", clean))

    def test_a_refusal_that_read_nothing_back_stays_fail_closed(self) -> None:
        from change_engine.adapter.frappe_backend import FrappeRuntimeBackend
        for disposition in ("AUDIT_PREPARE_FAILED", "LOCK_CONTENTION_OR_TIMEOUT", None):
            got = FrappeRuntimeBackend._clean_refusal({"status": "FAILED_CLEAN", "disposition": disposition},
                                                       "PROPERTY_SETTER_APPLY_FAILED")
            self.assertFalse(got.side_effect_free, disposition)



def report_upsert(seq: int, defn: dict) -> dict:
    return full_step(seq, "report.upsert", f"/reports/{defn['id']}", defn, 10)


def hand_report(eng, name: str, module: str) -> dict:
    row = {"doctype": "Report", "name": name, "report_name": name, "ref_doctype": "Customer", "module": module,
           "is_standard": "No", "report_type": "Report Builder", "disabled": 0, "json": "{}", "roles": []}
    eng.current_site_db().rows.setdefault("tabReport", {})[name] = row
    return copy.deepcopy(row)


class TestAReportMadeByHandIsNeverOverwritten(UndoSite):
    """#953 fix round 1, residual 3: a new report id the engine already holds as a report we did not make is refused."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer"), "fields": [VAT]})]], old_code=False)

    def test_a_hand_report_under_the_new_id_is_refused_and_left_alone(self) -> None:
        for module in ("Selling", "Change Engine"):  # the second: in our module, but no deployment of ours made it
            with self.subTest(module=module):
                held = hand_report(self.eng, "stock_on_hand", module)
                with self.assertRaises(FrappeBackendError) as err:
                    self.backend.execute_step(bpl027.TENANT, report_upsert(1, report("customer")))
                self.assertEqual(err.exception.details, {"reasonCode": "protected_subject"})
                self.assertTrue(err.exception.side_effect_free)
                self.assertEqual(self.eng.current_site_db().rows["tabReport"]["stock_on_hand"], held)

    def test_our_deployment_proves_only_the_report_it_named_in_our_module(self) -> None:
        first = artifact([report_upsert(1, report("customer"))], base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.run_artifact(first, "idemp_bpl033_s4_rep_ours")["status"], "applied")
        rows = self.eng.current_site_db().rows["tabReport"]
        cases = {"another name in our module": ("sales_by_day", "Change Engine"),
                 "our name, made again by hand in another module": ("stock_on_hand", "Selling")}
        for case, (name, module) in cases.items():
            with self.subTest(case=case):
                held = hand_report(self.eng, name, module)
                with self.assertRaises(FrappeBackendError) as err:
                    self.backend.execute_step(bpl027.TENANT, report_upsert(1, {**report("customer"), "id": name}))
                self.assertEqual(err.exception.details, {"reasonCode": "protected_subject"})
                self.assertEqual(rows[name], held)

    def test_our_report_left_disabled_by_a_compensation_applies_again(self) -> None:
        fwd = artifact([report_upsert(1, report("customer")), full_step(2, "location.disable", "/locations/wh_a",
                                                                         WAREHOUSE, 17)],
                       base=revision(self.revision), target=self.revision + 1)
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(fwd, "idemp_bpl033_s4_rep_comp")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(self.report_row(), ("Customer", 1), "the undo left our report disabled on the engine")
        out = self.run_artifact(fwd, "idemp_bpl033_s4_rep_again")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(self.report_row(), ("Customer", 0))

    def test_a_report_changed_after_the_locked_read_is_refused_and_not_overwritten(self) -> None:
        self.assertEqual(self.run_artifact(artifact([report_upsert(1, report("customer"))], base=revision(self.revision),
                                                    target=self.revision + 1), "idemp_bpl033_s4_rep_first")["status"],
                         "applied")
        from change_engine.adapter.frappe_backend import _FieldDeploymentAdapter
        real = _FieldDeploymentAdapter.get_report
        row = self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]

        def get_report(dep, name):  # a desk save lands right after the report engine's Step 5 read
            got = real(dep, name)
            row.update(modified="2026-12-24 10:00:00.000001", roles=[{"role": "Hand Role"}])
            return got

        changed = {**report("customer"), "labels": {"en": "y", "ar": "y"}}
        reads = mock.MagicMock(wraps=self.eng.db.get_value)
        with mock.patch.object(_FieldDeploymentAdapter, "get_report", get_report), \
                mock.patch.object(type(self.eng.db), "get_value", lambda db, *a, **kw: reads(*a, **kw)), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_upsert(1, changed))
        self.assertIn(mock.call("Report", "stock_on_hand", ["name", "modified"], for_update=True), reads.call_args_list,
                      "the re-read before the write is not a locking read")
        self.assertEqual(err.exception.details, {"reasonCode": "protected_subject"})
        self.assertTrue(err.exception.side_effect_free)
        self.assertEqual(row["roles"], [{"role": "Hand Role"}], "the hand change was overwritten")
        audit = self.eng.current_site_db().rows["tabChange Engine Audit"].values()
        self.assertNotIn("PREPARED", {r["status"] for r in audit}, "the refused write left its intent as a hold")


class TestOneIdForEveryNamedStep(UndoSite):
    """#953 fix check, items 1 to 4: report, workflow, role and location ids are Blueprint ids; a location or entity step
    names one subject; the stored inverse is held to the same rule; a total-row flag that is not a number is refused."""

    def plan_codes(self, art: dict) -> list:
        return [(s["disposition"], s.get("reasonCode")) for s in self.call("plan", {"artifact": art})["steps"]]

    def test_an_id_the_engine_would_fold_is_refused_everywhere(self) -> None:
        for rid in ("Stock_on_hand", "stock_on_hand ", "stock_on_hand\n", "stock\u200bon_hand"):
            with self.subTest(rid=rid):
                step = {**report_upsert(1, {**report("customer"), "id": rid}), "pointer": f"/reports/{rid}"}
                step["subject"] = {**step["subject"], "id": rid}
                self.assertEqual(self.plan_codes(artifact([step])), [("blocked", "definition_conflict")])
                for run in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                            lambda: self.backend.execute_step(bpl027.TENANT, step)):
                    with self.assertRaises(FrappeBackendError) as err:
                        run()
                    self.assertEqual(err.exception.details, {"reasonCode": "definition_conflict"})

    def test_a_location_step_naming_two_locations_is_refused(self) -> None:
        step = full_step(1, "location.upsert", "/locations/wh_new", {**WAREHOUSE, "id": "hand_made"}, 3)
        self.assertEqual(self.plan_codes(artifact([step])), [("blocked", "definition_conflict")])
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, step)
        self.assertEqual(err.exception.details, {"reasonCode": "definition_conflict"})

    def test_a_stored_inverse_naming_another_subject_blocks_the_plan(self) -> None:
        widget = full_step(1, "entity.quarantine", "/entities/widget", entity("widget"), 16, impact="destructive")
        widget["subject"]["id"] = "customer"
        location = full_step(1, "location.disable", "/locations/wh_a", {**WAREHOUSE, "id": "hand_made"}, 17)
        self.legacy_site([[entity_add({**entity("customer"), "fields": [VAT]})]], old_code=False)
        rev = self.revision
        for bad in (widget, location):
            with self.subTest(kind=bad["kind"]):
                inverse = artifact([bad], kind="inverse", base=revision(rev + 1), target=rev)
                fwd = artifact([full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3)], base=revision(rev),
                               target=rev + 1, inverse=inverse)
                self.assertEqual(self.plan_codes(fwd), [("blocked", "definition_conflict")])

    def test_a_stored_inverse_naming_another_field_blocks_the_plan_and_never_hides_it(self) -> None:
        self.legacy_site([[entity_add({**entity("customer"), "fields": [VAT]})]], old_code=False)
        rev, memo = self.revision, {"id": "memo", "type": "string", "labels": {"en": "memo", "ar": "memo"}}
        add = full_step(1, "field.add", "/entities/customer/fields/memo", memo, 5, parent="customer", impact="data_shape",
                        ddl="additive")
        for case, field_id, parent in (("another field", "vat_number", "customer"), ("another type", "memo", "supplier")):
            with self.subTest(case=case):
                undo = full_step(1, "field.quarantine", "/entities/customer/fields/memo", memo, 15, parent=parent,
                                 impact="destructive")
                undo["subject"]["id"] = field_id
                inverse = artifact([undo], kind="inverse", base=revision(rev + 1), target=rev)
                fwd = artifact([add], base=revision(rev), target=rev + 1, inverse=inverse)
                self.assertEqual(self.plan_codes(fwd), [("blocked", "definition_conflict")])
                with self.assertRaises(FrappeBackendError) as err:
                    self.backend.execute_step(bpl027.TENANT, undo)
                self.assertEqual(err.exception.details, {"reasonCode": "definition_conflict"})
        hidden = [r for r in self.eng.current_site_db().rows["tabProperty Setter"].values() if r.get("property") == "hidden"]
        self.assertEqual(hidden, [])

    def test_a_reference_that_would_cascade_or_clear_is_refused(self) -> None:
        from change_engine.adapter.frappe_backend import unbuilt_definition_reason
        ref = {"id": "owner", "target": "item", "cardinality": "one", "kind": "reference",
               "labels": {"en": "o", "ar": "o"}}
        step = full_step(1, "relation.add", "/entities/customer/relations/owner", ref, 5, parent="customer")
        self.assertIsNone(unbuilt_definition_reason(step))
        for on_delete, reason in (("restrict", None), ("cascade", "unsupported_value_type"), ("set_null", "unsupported_value_type")):
            step["params"]["definition"] = {**ref, "onDelete": on_delete}
            self.assertEqual(unbuilt_definition_reason(step), reason, on_delete)

    def test_a_total_row_flag_that_is_not_a_number_is_a_refusal(self) -> None:
        import json

        from change_engine.adapter.frappe_backend import engine_role_name, legacy_report_refusal, report_columns
        legacy = report(None)
        held = json.dumps({"columns": [[c["fieldname"], "Sales Order"] for c in report_columns(legacy)], "filters": [],
                           "sort_by": "Sales Order.modified", "sort_order": "DESC", "add_total_row": 0, "chart_args": None})
        row = {"disabled": 0, "ref_doctype": "Sales Order", "module": "Change Engine", "is_standard": "No",
               "report_type": "Report Builder", "roles": [{"role": engine_role_name("viewer")}], "json": held}
        self.assertIsNone(legacy_report_refusal({**row, "add_total_row": 0}, legacy), "the old code's row passes")
        for flag in ("x", "1", 1, [1]):
            self.assertEqual(legacy_report_refusal({**row, "add_total_row": flag}, legacy), "protected_subject", flag)



class TestEntityQuarantineHidesOnlyFieldsWePlaced(UndoSite):
    """Eldon's list on #938: `entity.quarantine` asks `_adapter_placed` for every journaled field before it hides any."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add(entity("customer", ("vat_number", "string"), ("cr_number", "string")))]],
                         old_code=False)

    def hidden(self) -> set:
        return {r["field_name"] for r in self.eng.current_site_db().rows["tabProperty Setter"].values()
                if r.get("property") == "hidden" and str(r.get("value")) == "1"}

    def test_a_journaled_field_made_again_by_hand_stops_the_whole_step(self) -> None:
        cr = self.eng.current_site_db().rows["tabCustom Field"]["Customer-custom_cr_number"]
        cr["creation"] = "2030-01-01 00:00:00.000001"  # deleted and made again by hand: a new creation, not ours
        step = full_step(1, "entity.quarantine", "/entities/customer", entity("customer"), 16, impact="destructive")
        for run in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                    lambda: self.backend.execute_step(bpl027.TENANT, step)):
            with self.assertRaises(FrappeBackendError) as err:
                run()
            self.assertEqual(err.exception.details, {"reasonCode": "protected_subject"})
            self.assertEqual(self.hidden(), set(), "a field was hidden before the refusal")

    def test_fields_we_placed_are_hidden(self) -> None:
        step = full_step(1, "entity.quarantine", "/entities/customer", entity("customer"), 16, impact="destructive")
        self.backend.execute_step(bpl027.TENANT, step)
        self.assertEqual(self.hidden(), {"custom_vat_number", "custom_cr_number"})



class TestOptionStepsTouchOnlyOurSelectFields(UndoSite):
    """Eldon's list on #938, before the option steps run on a real site: "only ours", and never the default choice."""

    def setUp(self) -> None:
        super().setUp()
        self.adapter._production = self.backend._production = False  # option steps run in dev and test only
        tier = {"id": "tier", "type": "select", "labels": {"en": "tier", "ar": "tier"}, "default": "gold",
                "options": choices("gold", "silver")}
        self.legacy_site([[entity_add({**entity("customer"), "fields": [tier]})]], old_code=False)

    def options(self) -> str:
        return self.eng.get_meta("Customer").get_field("custom_tier").options

    def refused(self, step: dict) -> str:
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, step)
        return err.exception.details.get("reasonCode")

    def test_a_select_field_made_by_hand_is_refused(self) -> None:
        self.eng.current_site_db().rows["tabCustom Field"]["Customer-custom_tier"]["creation"] = "2030-01-01 00:00:00.000001"
        self.assertEqual(self.refused(option_step(1, "option.add", "bronze")), "protected_subject")
        self.assertEqual(self.options(), "gold\nsilver")

    def test_the_default_choice_is_never_removed_and_another_is(self) -> None:
        self.assertEqual(self.refused(option_step(1, "option.quarantine", "gold")), "unsupported_value_type")
        self.backend.execute_step(bpl027.TENANT, option_step(1, "option.quarantine", "silver"))
        self.assertEqual(self.options(), "gold")


if __name__ == "__main__":
    unittest.main()
