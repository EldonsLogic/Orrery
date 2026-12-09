"""SEC-021 round 8 (ADR-0099 D3): no guarded apply may set or change `options` on a virtual field.

The runtime evaluates a virtual field's `options` as code, with the full script globals, on every read of a record,
so a stored value could write data, send mail or call out. Round 7 closed only the background-job effects at the
sink. This module covers the guarded apply paths, offline, on the in-memory adapter and on the simulated engine:

1. create: a new field with any non-zero `is_virtual` is refused (the old `== 1` test let `2` through);
2. update through a property setter: `options` on a field made virtual by an `is_virtual` property setter is refused,
   and `is_virtual` itself cannot be set;
3. update of an existing virtual field (a custom field, or a standard field such as Sales Order
   `last_scanned_warehouse`, which is a virtual Link field);
4. control: `options` on a field that is not virtual still applies.

Also: a failed metadata read refuses (never read as "not virtual"), the Blueprint `field.set_property` path reaches
the same refusal, and no refusal echoes the submitted value or names the engine. Synthetic data only.

Round 10 (Eldon's round-9 lows): the metadata flag is read as the runtime reads it, by truthiness (test_7), and a
rollback restores a baseline `options` only through the same check (test_8).
"""
from __future__ import annotations

import unittest
import uuid

from change_engine.adapter import FrappeRuntimeBackend, FrappeSiteResolver
from change_engine.adapter.frappe_backend import FrappeBackendError
from change_engine.api.endpoints import (
    FrappeDeploymentAdapter,
    apply_configuration_change,
    apply_property_setter_change,
)
from change_engine.guarded_apply.property_setter_engine import execute_property_setter_deployment
from change_engine.guarded_apply.rollback_engine import execute_rollback
from change_engine.guarded_apply.safety_guardrails import (
    ZoneSafetyViolation,
    is_flag_set,
    validate_mutation_safety,
)
from change_engine.tests.ci_engine_fake import CaseInsensitiveEngine

TENANT = "t_sec021vf"
SITE = "ci.localhost"
ROLES = ["System Manager"]
# What a tenant admin would store: Python the runtime evaluates on every read.
CODE = "frappe.call('frappe.tests.test_background_jobs.remove_failed_jobs')"
ENGINE_NAMES = ("frappe", "erpnext")
VIRTUAL_VALUES = (1, True, "1", 2, "2", "1.0", " 1 ", -1, "yes")


def _adapters():
    """Each adapter mode, with a seed function that adds a field (virtual or not) to Customer."""
    FrappeDeploymentAdapter.reset_in_memory_state()
    in_memory = FrappeDeploymentAdapter()

    def seed_in_memory(fieldname, fieldtype="Data", is_virtual=0, options=None):
        in_memory.custom_fields[("Customer", fieldname)] = {
            "doctype": "Custom Field", "dt": "Customer", "fieldname": fieldname, "fieldtype": fieldtype,
            "is_virtual": is_virtual, "options": options,
        }

    yield "in_memory", in_memory, seed_in_memory

    engine = CaseInsensitiveEngine(SITE)
    simulated = FrappeDeploymentAdapter(frappe_module=engine, offline_ddl_simulator=True)

    def seed_simulated(fieldname, fieldtype="Data", is_virtual=0, options=None):
        # A standard field of the document type (a DocField), as the engine ships it.
        engine.current_site_db().doctype_meta["Customer"]["fields"].append(
            {"fieldname": fieldname, "fieldtype": fieldtype, "permlevel": 0, "is_virtual": is_virtual, "options": options})

    yield "simulated_engine", simulated, seed_simulated


def _set_options(dep, fieldname, value=CODE, doctype="Customer", via="api"):
    if via == "api":
        return apply_property_setter_change(
            doctype=doctype, fieldname=fieldname, property_name="options", value=value, property_type="Text",
            user_roles=ROLES, adapter=dep)
    return execute_property_setter_deployment(
        db=dep, deployment_id=f"dep_ps_vf_{uuid.uuid4().hex[:12]}", site_id=SITE, doctype=doctype, fieldname=fieldname,
        property_name="options", value=value, property_type="Text", user_roles=ROLES)


class FlagTests(unittest.TestCase):
    def test_any_non_zero_or_unreadable_flag_is_on(self) -> None:
        for value in VIRTUAL_VALUES + (float("nan"), float("inf"), "inf"):
            with self.subTest(value=value):
                self.assertTrue(is_flag_set(value))
        for value in (None, "", 0, "0", False, 0.0, "0.0", " 0 ", 0.5):
            with self.subTest(value=value):
                self.assertFalse(is_flag_set(value))


class VirtualFieldOptionsTests(unittest.TestCase):
    def assertRefused(self, res, why="Virtual Field Options Violation") -> None:
        self.assertFalse(res["success"], res)
        self.assertEqual(res["status"], "REJECTED", res)
        self.assertEqual(res["disposition"], "ZONE_SAFETY_VIOLATION", res)
        self.assertIn(why, res["reason"])
        self.assertNotIn(CODE, res["reason"], "a refusal must not echo the submitted value")
        for name in ENGINE_NAMES:
            self.assertNotIn(name, res["reason"].casefold(), "a refusal must not name the engine (ADR-0016)")

    def test_1_create_refuses_a_virtual_field_with_options_for_any_non_zero_flag(self) -> None:
        for value in VIRTUAL_VALUES:
            with self.subTest(via="validator", is_virtual=value):
                with self.assertRaises(ZoneSafetyViolation):
                    validate_mutation_safety({"intent": "add_custom_fields", "target_doctype": "Customer", "changes": [
                        {"fieldname": "custom_calc", "fieldtype": "Data", "is_virtual": value, "options": CODE}]})
        for mode, dep, _seed in _adapters():
            for idx, value in enumerate(VIRTUAL_VALUES):
                with self.subTest(mode=mode, via="apply", is_virtual=value):
                    res = apply_configuration_change(
                        doctype="Customer", deployment_id=f"dep_cf_vf_{mode}_{idx}", user_roles=ROLES, adapter=dep,
                        field_def={"fieldname": f"custom_calc_{idx}", "label": "Calc", "fieldtype": "Data",
                                   "is_virtual": value, "options": CODE})
                    self.assertFalse(res["success"], res)
                    self.assertEqual(res["disposition"], "ZONE_SAFETY_VIOLATION", res)
                    self.assertIn("is_virtual", res["reason"])
                    self.assertIsNone(dep.get_effective_field_property("Customer", f"custom_calc_{idx}", "fieldtype"))

    def test_2_update_through_a_property_setter_is_refused(self) -> None:
        for mode, dep, seed in _adapters():
            seed("custom_flagged")
            # The field became virtual through a property setter (written outside the guarded apply).
            if mode == "in_memory":
                dep.property_setters[("Customer", "custom_flagged", "is_virtual")] = {"value": "1"}
            else:
                dep._frappe.make_property_setter(
                    {"doctype": "Customer", "fieldname": "custom_flagged", "property": "is_virtual", "value": "1"})
            for via in ("api", "engine"):
                with self.subTest(mode=mode, via=via):
                    self.assertRefused(_set_options(dep, "custom_flagged", via=via))
                    self.assertIsNone(dep.get_property_setter("Customer", "custom_flagged", "options"))
            # And `is_virtual` itself cannot be set through the guarded apply.
            seed("custom_plain")
            for value in (1, "1", 0):
                with self.subTest(mode=mode, set_is_virtual=value):
                    res = apply_property_setter_change(
                        doctype="Customer", fieldname="custom_plain", property_name="is_virtual", value=value,
                        property_type="Check", user_roles=ROLES, adapter=dep)
                    self.assertRefused(res, why="is_virtual")
                    self.assertIsNone(dep.get_property_setter("Customer", "custom_plain", "is_virtual"))

    def test_3_update_of_an_existing_virtual_field_is_refused(self) -> None:
        for mode, dep, seed in _adapters():
            seed("custom_virtual_data", is_virtual=1)
            seed("custom_virtual_link", fieldtype="Link", is_virtual=1, options="Warehouse")
            for fieldname in ("custom_virtual_data", "custom_virtual_link"):
                for value in (CODE, "Warehouse", ""):  # by the field's kind, never by the value
                    for via in ("api", "engine"):
                        with self.subTest(mode=mode, field=fieldname, value=value, via=via):
                            self.assertRefused(_set_options(dep, fieldname, value=value, via=via))
                            self.assertIsNone(dep.get_property_setter("Customer", fieldname, "options"))

    def test_3b_standard_virtual_link_field_is_refused(self) -> None:
        """The round-7 route: Sales Order `last_scanned_warehouse` is a standard virtual Link field."""
        engine = CaseInsensitiveEngine(SITE)
        engine.current_site_db().doctype_meta["Sales Order"]["fields"].append(
            {"fieldname": "last_scanned_warehouse", "fieldtype": "Link", "permlevel": 0, "is_virtual": 1,
             "options": "Warehouse"})
        dep = FrappeDeploymentAdapter(frappe_module=engine, offline_ddl_simulator=True)
        for via in ("api", "engine"):
            with self.subTest(via=via):
                self.assertRefused(_set_options(dep, "last_scanned_warehouse", doctype="Sales Order", via=via))
                self.assertIsNone(dep.get_property_setter("Sales Order", "last_scanned_warehouse", "options"))

    def test_4_options_on_a_field_that_is_not_virtual_still_apply(self) -> None:
        for mode, dep, seed in _adapters():
            seed("custom_tier", fieldtype="Select", is_virtual=0, options="Gold\nSilver")
            seed("custom_ref", fieldtype="Link", is_virtual=0, options="Item")  # round 10: "0" is on in metadata
            for idx, (fieldname, value) in enumerate((("custom_tier", "Gold\nSilver\nBronze"), ("custom_ref", "Customer"))):
                with self.subTest(mode=mode, field=fieldname):
                    res = apply_property_setter_change(
                        doctype="Customer", deployment_id=f"dep_ps_ok_{mode}_{idx}", fieldname=fieldname,
                        property_name="options", value=value, property_type="Text", user_roles=ROLES, adapter=dep)
                    self.assertTrue(res["success"], res)
                    self.assertEqual(res["status"], "APPLIED", res)
                    self.assertEqual(dep.get_property_setter("Customer", fieldname, "options")["value"], value)

    def test_5_a_failed_metadata_read_refuses(self) -> None:
        engine = CaseInsensitiveEngine(SITE)
        dep = FrappeDeploymentAdapter(frappe_module=engine, offline_ddl_simulator=True)

        def broken_meta(doctype):
            raise RuntimeError("metadata unavailable")

        engine.get_meta = broken_meta
        res = _set_options(dep, "customer_type", value="A\nB", via="engine")
        self.assertRefused(res, why="could not confirm")
        self.assertIsNone(dep.get_property_setter("Customer", "customer_type", "options"))

    def test_6_blueprint_set_property_reaches_the_same_refusal(self) -> None:
        """`field.set_property` with `/options` writes through `_apply_property_setter`, which runs the guarded engine."""
        engine = CaseInsensitiveEngine(SITE)
        engine.current_site_db().doctype_meta["Customer"]["fields"].append(
            {"fieldname": "custom_calc", "fieldtype": "Data", "permlevel": 0, "is_virtual": 1})
        dep = FrappeDeploymentAdapter(frappe_module=engine, offline_ddl_simulator=True)
        backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={TENANT: SITE}))
        with self.assertRaises(FrappeBackendError):
            backend._apply_property_setter(dep, TENANT, "Customer", "custom_calc", "options", CODE, "Text")
        self.assertIsNone(dep.get_property_setter("Customer", "custom_calc", "options"))

    def test_7_the_metadata_flag_is_read_by_truthiness_as_the_runtime_reads_it(self) -> None:
        """Upstream evaluates `options` when `getattr(df, "is_virtual", False)` is truthy (model/document.py), and a
        Data property setter stores `is_virtual` as a string, so "0" is on in the metadata. The check reads the
        metadata the same way; positive control: a falsy flag still applies."""
        engine = CaseInsensitiveEngine(SITE)
        dep = FrappeDeploymentAdapter(frappe_module=engine, offline_ddl_simulator=True)
        fields = engine.current_site_db().doctype_meta["Customer"]["fields"]
        for idx, flag in enumerate(("0", "0.0", " 0 ", 0.5, "0.5", "no")):
            fields.append({"fieldname": f"custom_on_{idx}", "fieldtype": "Data", "permlevel": 0, "is_virtual": flag})
            with self.subTest(is_virtual=flag):
                self.assertRefused(_set_options(dep, f"custom_on_{idx}", via="engine"))
                self.assertIsNone(dep.get_property_setter("Customer", f"custom_on_{idx}", "options"))
        for idx, flag in enumerate((0, False, None, "")):
            fields.append({"fieldname": f"custom_off_{idx}", "fieldtype": "Data", "permlevel": 0, "is_virtual": flag})
            with self.subTest(is_virtual=flag):
                res = _set_options(dep, f"custom_off_{idx}", value="A\nB", via="engine")
                self.assertEqual(res["status"], "APPLIED", res)

    def test_8_rollback_restores_options_only_on_a_field_that_is_not_virtual(self) -> None:
        """A rollback restores the baseline `options` through the same check as the apply. If the field turned
        virtual after the deployment, the revert is held for a person and the baseline (code here) is not written.
        Positive control: the same rollback on a field that stayed plain restores the baseline. In-memory adapter
        only: the simulated engine keeps no baseline snapshot in its record, so its rollback removes the setter."""
        for mode, dep, seed in _adapters():
            if mode != "in_memory":
                continue
            for turns_virtual in (False, True):
                fieldname = f"custom_rb_{int(turns_virtual)}"
                seed(fieldname)
                dep.apply_property_setter(doctype="Customer", fieldname=fieldname, property_name="options",
                                          value=CODE, property_type="Text")  # a baseline written before round 8
                deployment_id = f"dep_ps_rb_{mode}_{int(turns_virtual)}_{uuid.uuid4().hex[:6]}"
                res = execute_property_setter_deployment(
                    db=dep, deployment_id=deployment_id, site_id=SITE, doctype="Customer", fieldname=fieldname,
                    property_name="options", value="A\nB", property_type="Text", user_roles=ROLES)
                self.assertEqual(res["status"], "APPLIED", res)
                if turns_virtual:  # outside the guarded apply, after the deployment
                    dep.property_setters[("Customer", fieldname, "is_virtual")] = {"value": "1"}
                with self.subTest(mode=mode, turns_virtual=turns_virtual):
                    out = execute_rollback(deployment_id=deployment_id, caller_roles=ROLES, db=dep)
                    restored = dep.get_property_setter("Customer", fieldname, "options")["value"]
                    if turns_virtual:
                        self.assertEqual((out["status"], out["disposition"]), ("RECOVERY_REQUIRED", "REVERT_HELD"), out)
                        self.assertNotIn(CODE, str(out), "a held revert must not echo the baseline value")
                        self.assertEqual(restored, "A\nB", "the baseline options were written onto a virtual field")
                    else:
                        self.assertEqual((out["status"], out["disposition"]),
                                         ("ROLLED_BACK", "PROPERTY_SETTER_RESTORED_BASELINE"), out)
                        self.assertEqual(restored, CODE)


if __name__ == "__main__":
    unittest.main()
