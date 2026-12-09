"""BPL-044 (#310 re-review N2): the fields of a type the adapter made are DocField rows, not Custom Field rows, so the
before-step read of a later step that touches one must read both.

Offline, on the case-insensitive simulated engine. The shared simulator did not answer `tabDocField` reads when this
file was written (it does since BPL-048), so the first part answers them from the document type definitions the
simulator holds. Whether a real bench stores and returns the rows the same way is UNVERIFIED here. Synthetic data only.

The last part is BPL-048 (#379 review, Low 1): the snapshot of the RPC path (`apply_configuration_change`, through the
schema reconciler) reads the DocField rows too, on the shared simulator, which now answers `tabDocField` itself.
"""
from __future__ import annotations

import unittest

from change_engine.adapter import FrappeBackendError
from change_engine.adapter.simulated_frappe import SimulatedColumnDesc, SimulatedFrappeRuntime
from change_engine.api.endpoints import FrappeDeploymentAdapter, apply_configuration_change
from change_engine.tests.ci_engine_fake import CaseInsensitiveEngine
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (
    TENANT,
    backend_for,
    custom_fields,
    engine,
    entity,
    entity_add,
    field_add_step,
    setUpModule,  # noqa: F401  (starts the test environment patch)
    tearDownModule,  # noqa: F401
)

MADE = "Vendor Ref"  # the adapter-made type of the unmapped entity vendor_ref


def with_docfields(eng: CaseInsensitiveEngine) -> CaseInsensitiveEngine:
    """Answer `tabDocField` reads like the engine: one row per field a document type definition declares."""
    real_sql = eng.db.sql

    def sql(query, params=None, *args, **kwargs):
        if "`TABDOCFIELD`" in str(query).upper():
            parent, fieldname = params
            fields = eng.current_site_db().doctype_meta.get(parent, {}).get("fields", [])
            return [(f["fieldname"],) for f in fields if f["fieldname"].casefold() == fieldname.casefold()]
        return real_sql(query, params, *args, **kwargs)

    eng.db.sql = sql
    return eng


def fail_reads_of(eng: CaseInsensitiveEngine, table: str) -> None:
    real_sql = eng.db.sql

    def sql(query, *args, **kwargs):
        if f"`{table.upper()}`" in str(query).upper():
            raise RuntimeError("database unavailable")
        return real_sql(query, *args, **kwargs)

    eng.db.sql = sql


def made_engine(*fields: tuple[str, str]) -> CaseInsensitiveEngine:
    """A site on which an earlier entity.add made Vendor Ref, so its fields are DocFields."""
    eng = with_docfields(engine())
    entity_add(backend_for(eng), entity("vendor_ref", *(fields or (("code", "string"),))))
    return eng


def definition(field_id: str, **extra) -> dict:
    return {"id": field_id, "type": "string", "labels": {"en": field_id, "ar": field_id}, **extra}


def relation_add_step(entity_id: str, defn: dict) -> dict:
    return {"seq": 1, "kind": "relation.add", "pointer": f"/entities/{entity_id}/relations/{defn['id']}",
            "subject": {"kind": "relation", "id": defn["id"], "parents": [{"kind": "entity", "id": entity_id}]},
            "params": {"definition": defn}}


def touch_step(kind: str, entity_id: str, field_id: str, **params) -> dict:
    return {"seq": 1, "kind": kind, "pointer": f"/entities/{entity_id}/fields/{field_id}",
            "subject": {"kind": "field", "id": field_id, "parents": [{"kind": "entity", "id": entity_id}]},
            "params": params}


def written(eng: CaseInsensitiveEngine) -> tuple:
    """What a step may change: field metadata, property setters, deployment journal, type definitions and DDL."""
    site = eng.current_site_db()
    return (eng.rows("Custom Field"), eng.rows("Property Setter"), eng.rows("Change Engine Audit"),
            repr(site.doctype_meta), repr(site.table_columns), list(site.ddl_statements))


def setters(eng: CaseInsensitiveEngine, doctype: str, fieldname: str) -> dict:
    return {r["property"]: int(r["value"]) for r in eng.rows("Property Setter")
            if r["doc_type"] == doctype and r["field_name"] == fieldname}


class TestDocFieldOfAnAdapterMadeType(unittest.TestCase):
    def assert_restored_in_place(self, eng: CaseInsensitiveEngine, step: dict, fieldname: str, reqd: int = 0) -> None:
        ddl = list(eng.current_site_db().ddl_statements)
        backend_for(eng).execute_step(TENANT, step)
        self.assertEqual(setters(eng, MADE, fieldname), {"hidden": 0, "reqd": reqd, "read_only": 0})
        self.assertEqual(custom_fields(eng, MADE), set(), "a DocField must not get a Custom Field twin")
        self.assertEqual(eng.current_site_db().ddl_statements, ddl)

    def test_a_later_field_add_on_it_is_not_recovery_required(self) -> None:
        eng = made_engine()
        self.assert_restored_in_place(eng, field_add_step("vendor_ref", definition("code", required=True)),
                                      "custom_code", reqd=1)

    def test_a_later_relation_add_on_it_is_not_recovery_required(self) -> None:
        eng = made_engine(("owner", "link"))
        self.assert_restored_in_place(eng, relation_add_step("vendor_ref", {"id": "owner", "target": "customer"}),
                                      "custom_owner")

    def test_a_quarantined_one_is_restored_by_a_later_field_add(self) -> None:
        eng = made_engine()
        backend_for(eng).execute_step(TENANT, touch_step("field.quarantine", "vendor_ref", "code"))
        self.assertEqual(setters(eng, MADE, "custom_code")["hidden"], 1)
        self.assert_restored_in_place(eng, field_add_step("vendor_ref", definition("code")), "custom_code")

    def test_a_later_set_property_on_it_applies(self) -> None:
        eng = made_engine()
        backend_for(eng).execute_step(
            TENANT, touch_step("field.set_property", "vendor_ref", "code", property="/required", after=True))
        self.assertEqual(setters(eng, MADE, "custom_code"), {"reqd": 1})

    def test_a_unique_request_on_it_is_still_refused(self) -> None:
        eng = made_engine()
        before = written(eng)
        with self.assertRaises(FrappeBackendError) as err:
            backend_for(eng).execute_step(TENANT, field_add_step("vendor_ref", definition("code", unique=True)))
        self.assertEqual((err.exception.code, err.exception.details.get("reasonCode")), ("plan_rejected", "unique_or_index"))
        self.assertEqual(written(eng), before)


class TestCustomFieldAsBefore(unittest.TestCase):
    def test_a_custom_field_on_a_built_in_type_is_restored(self) -> None:
        eng = with_docfields(engine())
        step = field_add_step("customer", definition("vat_number"))
        backend_for(eng).execute_step(TENANT, step)
        backend_for(eng).execute_step(TENANT, step)
        self.assertEqual(custom_fields(eng, "Customer"), {"custom_vat_number"})
        self.assertEqual(setters(eng, "Customer", "custom_vat_number"), {"hidden": 0, "reqd": 0, "read_only": 0})

    def test_a_custom_field_on_an_adapter_made_type_is_added_then_restored(self) -> None:
        eng = made_engine()
        step = field_add_step("vendor_ref", definition("note"))
        backend_for(eng).execute_step(TENANT, step)
        self.assertEqual(custom_fields(eng, MADE), {"custom_note"})
        self.assertEqual(eng.rows("Property Setter"), [], "a new field is created, not restored")
        backend_for(eng).execute_step(TENANT, step)
        self.assertEqual(setters(eng, MADE, "custom_note"), {"hidden": 0, "reqd": 0, "read_only": 0})


class TestFailClosed(unittest.TestCase):
    def assert_stops(self, eng: CaseInsensitiveEngine, step: dict, code: str) -> None:
        before = written(eng)
        with self.assertRaises(FrappeBackendError) as err:
            backend_for(eng).execute_step(TENANT, step)
        self.assertEqual(err.exception.code, code)
        self.assertFalse(err.exception.side_effect_free)
        self.assertEqual(written(eng), before)

    def test_a_custom_field_and_a_docfield_of_one_name_are_refused_as_ambiguous(self) -> None:
        eng = made_engine()
        eng.get_doc({"doctype": "Custom Field", "dt": MADE, "fieldname": "custom_code", "fieldtype": "Data"}).insert(
            ignore_permissions=True)
        self.assert_stops(eng, field_add_step("vendor_ref", definition("code")), "recovery_required")

    def test_a_docfield_on_a_type_the_adapter_did_not_make_stays_recovery_required(self) -> None:
        eng = with_docfields(engine())
        eng.add_field("Customer", "custom_native")
        eng.get_doc({"doctype": "Custom Field", "dt": "Customer", "fieldname": "custom_other", "fieldtype": "Data"}).insert(
            ignore_permissions=True)  # gives the simulated table its columns
        columns = eng.current_site_db().table_columns["tabCustomer"]
        columns.append(type(columns[-1])("custom_native", "varchar(140)"))
        self.assert_stops(eng, field_add_step("customer", definition("native")), "recovery_required")

    def test_a_docfield_without_its_column_is_a_divergence(self) -> None:
        eng = made_engine()
        site = eng.current_site_db()
        site.table_columns[f"tab{MADE}"] = [c for c in site.table_columns[f"tab{MADE}"] if c.name != "custom_code"]
        self.assert_stops(eng, field_add_step("vendor_ref", definition("code")), "recovery_required")

    def test_a_failed_docfield_read_is_never_taken_as_absent(self) -> None:
        for field_id in ("code", "brand_new"):  # a field the type holds, and one it does not
            with self.subTest(field=field_id):
                eng = made_engine()
                fail_reads_of(eng, "tabDocField")
                self.assert_stops(eng, field_add_step("vendor_ref", definition(field_id)), "engine_unavailable")

    def test_a_failed_custom_field_read_stays_engine_unavailable(self) -> None:
        eng = made_engine()
        fail_reads_of(eng, "tabCustom Field")
        self.assert_stops(eng, field_add_step("vendor_ref", definition("code")), "engine_unavailable")


RPC_SITE = "bpl048.localhost"
RPC_ROLES = ["System Manager"]
RPC_FIELD = {"fieldname": "custom_code", "fieldtype": "Data", "label": "Code"}


def rpc_bench(*, docfield: bool = False, column: bool = True, custom_field: bool = False):
    """A simulated site; `custom_code` is held as a DocField of Customer, as a Custom Field, both, or neither."""
    rt = SimulatedFrappeRuntime()
    rt.ensure_site(RPC_SITE)
    rt.connect(RPC_SITE)
    rt.local.site = RPC_SITE
    site = rt.current_site_db()
    if docfield:
        site.doctype_meta["Customer"]["fields"].append({"fieldname": "custom_code", "fieldtype": "Data", "permlevel": 0})
    if column:
        site.table_columns["tabCustomer"].append(SimulatedColumnDesc("custom_code", "varchar(140)"))
    if custom_field:
        site.rows["tabCustom Field"]["Customer-custom_code"] = {
            "name": "Customer-custom_code", "dt": "Customer", "fieldname": "custom_code", "fieldtype": "Data"}
    adapter = FrappeDeploymentAdapter(frappe_module=rt, in_memory=False, offline_ddl_simulator=True, use_shared_state=False)
    return rt, adapter


def rpc_deploy(adapter: FrappeDeploymentAdapter) -> dict:
    return apply_configuration_change(doctype="Customer", field_def=dict(RPC_FIELD), adapter=adapter, user_roles=RPC_ROLES,
                                      deployment_id="dep_1", site_id=RPC_SITE)


def rpc_state(rt: SimulatedFrappeRuntime) -> tuple:
    """What a deployment may change: field metadata, the deployment journal and the table's columns."""
    site = rt.current_site_db()
    return (repr(site.rows["tabCustom Field"]), repr(site.rows["tabChange Engine Audit"]), repr(site.table_columns))


class TestSimulatorAnswersDocField(unittest.TestCase):
    def test_a_declared_field_is_returned_and_an_undeclared_one_is_not(self) -> None:
        rt, _ = rpc_bench(docfield=True)
        query = "SELECT name FROM `tabDocField` WHERE parent = %s AND fieldname = %s"
        self.assertEqual(rt.db.sql(query, ("Customer", "custom_code")), [("custom_code",)])
        self.assertEqual(rt.db.sql(query, ("Customer", "custom_other")), [])
        self.assertEqual(rt.db.sql(query, ("Item", "custom_code")), [])


class TestDocFieldOnTheRpcPath(unittest.TestCase):
    def test_a_field_held_only_as_a_docfield_is_rejected_not_recovery_required(self) -> None:
        rt, adapter = rpc_bench(docfield=True)
        before = rpc_state(rt)
        out = rpc_deploy(adapter)
        self.assertEqual((out["status"], out["stage"]), ("REJECTED", "INSPECT"), out)
        self.assertEqual(rpc_state(rt), before, "a refusal writes nothing")

    def test_the_snapshot_reports_the_docfield_as_metadata(self) -> None:
        _, adapter = rpc_bench(docfield=True)
        snap = adapter.take_snapshot("Customer", "custom_code", "dep_1")
        self.assertEqual((snap.has_meta, snap.has_col, snap.error_code), (True, True, None))

    def test_a_docfield_without_its_column_is_still_a_divergence(self) -> None:
        rt, adapter = rpc_bench(docfield=True, column=False)
        before = rpc_state(rt)
        out = rpc_deploy(adapter)
        self.assertEqual((out["status"], out["stage"]), ("RECOVERY_REQUIRED", "INSPECT"), out)
        self.assertEqual(rpc_state(rt), before)

    def test_a_custom_field_alone_is_rejected_as_before(self) -> None:
        _, adapter = rpc_bench(custom_field=True)
        self.assertEqual(rpc_deploy(adapter)["status"], "REJECTED")

    def test_a_field_held_nowhere_is_still_applied(self) -> None:
        rt, adapter = rpc_bench(column=False)
        out = rpc_deploy(adapter)
        self.assertEqual(out["status"], "APPLIED", out)
        self.assertEqual(len(rt.current_site_db().rows["tabCustom Field"]), 1)


class TestRpcFailClosed(unittest.TestCase):
    def test_a_custom_field_and_a_docfield_of_one_name_are_refused_as_ambiguous(self) -> None:
        rt, adapter = rpc_bench(docfield=True, custom_field=True)
        before = rpc_state(rt)
        out = rpc_deploy(adapter)
        self.assertEqual((out["status"], out["stage"], out["reason_code"]),
                         ("REJECTED", "INSPECT", "ambiguous_field_metadata"), out)
        self.assertEqual(rpc_state(rt), before)

    def test_the_ambiguous_snapshot_is_an_error_not_a_reading(self) -> None:
        _, adapter = rpc_bench(docfield=True, custom_field=True)
        snap = adapter.take_snapshot("Customer", "custom_code", "dep_1")
        self.assertEqual(snap.error_code, "ambiguous_field_metadata")
        self.assertTrue(snap.unapproved_side_effects)

    def test_a_failed_docfield_read_is_never_taken_as_absent(self) -> None:
        for held in (True, False):  # a field the type holds, and one it does not: either way the read decides
            with self.subTest(held=held):
                rt, adapter = rpc_bench(docfield=held, column=held)
                fail_reads_of(rt, "tabDocField")
                before = rpc_state(rt)
                out = rpc_deploy(adapter)
                self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "snapshot_unavailable"), out)
                self.assertEqual(rpc_state(rt), before)


if __name__ == "__main__":
    unittest.main()
