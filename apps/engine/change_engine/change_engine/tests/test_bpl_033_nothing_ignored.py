"""BPL-033 slice 1: a step the real adapter cannot build in full is refused with a clear code, never half applied in silence.

1. `entity.add` of an entity with no contract mapping that carries inline relations: the adapter makes that type itself
   and creates no inline relation (engine-adapter.md 9.3 item 4), so the step is refused (`unsupported_value_type`) at
   plan, at the readiness check and on the execute path. On a mapped built-in type nothing changes yet (ADP-C-034 applies
   the contract sample's `sales_order.lines`); that case stays open in BPL-033.
2. `entity.add` of an entity with no contract mapping and a field type the adapter cannot build (for example
   `attachment`): refused, never created without that field.
3. `relation.add` that is not a single reference (`child_table`, `many_to_many`, or `cardinality: many`): refused, never
   written as a plain Link.
4. `report.upsert` with no `entity`: refused, never deployed on Sales Order.
5. `sync_members` with a lost idempotency key changes no engine User (the store's checks run before the engine call).
Offline, on the simulated engine. Synthetic data only.
"""
from __future__ import annotations

import unittest

from change_engine.adapter import ADAPTER_ID, ChangeEngineAdapter, FrappeBackendError
from change_engine.adapter.storage import SQLiteAdapterStore
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (
    TENANT,
    backend_for,
    doctype_names,
    engine,
    entity,
    role,
    role_step,
    setUpModule,  # noqa: F401  (starts the test environment patch)
    tearDownModule,  # noqa: F401
    written_state,
)
from change_engine.tests.test_bpl_041_check_ready_refusals import entity_step, no_writes, relation_step
from change_engine.tests.test_bpl_012_engine_adapter import _ctx
from change_engine.tests.test_erp_026_durable_adapter_state import PROVISION

LABELS = {"en": "x", "ar": "x"}


def with_relations(definition: dict, *relations: dict) -> dict:
    return {**definition, "relations": list(relations)}


def child_lines(target: str) -> dict:
    return {"id": "lines", "target": target, "cardinality": "many", "kind": "child_table", "labels": LABELS}


def reference(target: str) -> dict:
    return {"id": "owner", "target": target, "cardinality": "one", "kind": "reference", "labels": LABELS}


def report_step(definition: dict) -> dict:
    return {"seq": 2, "kind": "report.upsert", "pointer": f"/reports/{definition['id']}",
            "subject": {"kind": "report", "id": definition["id"]}, "params": {"definition": definition}}


def report(entity_id: str | None) -> dict:
    defn = {"id": "stock_on_hand", "kind": "report", "labels": LABELS, "visibleToRoles": ["viewer"],
            "metrics": [{"ref": "stock.on_hand_by_warehouse", "display": "table", "groupBy": ["warehouse"]}]}
    if entity_id is not None:
        defn["entity"] = entity_id
    return defn


# Each case: (name, the refused step, the reason code). Mapped entity: customer. Unmapped entity: widget (a new type).
REFUSED = [
    ("unmapped entity with an inline reference",
     entity_step(1, with_relations(entity("widget", ("note", "string")), reference("item"))), "unsupported_value_type"),
    ("unmapped entity with an inline child table",
     entity_step(1, with_relations(entity("widget", ("note", "string")), child_lines("item"))), "unsupported_value_type"),
    ("unmapped entity with an attachment field",
     entity_step(1, entity("widget", ("note", "string"), ("scan", "attachment"))), "unsupported_value_type"),
    ("relation.add as a child table",
     relation_step(1, "customer", child_lines("item")), "unsupported_value_type"),
    ("relation.add many to many",
     relation_step(1, "customer", {**reference("item"), "kind": "many_to_many"}), "unsupported_value_type"),
    ("relation.add reference with cardinality many",
     relation_step(1, "customer", {**reference("item"), "cardinality": "many"}), "unsupported_value_type"),
]


class TestRefusedNotIgnored(unittest.TestCase):
    def assert_refused(self, err: FrappeBackendError, reason: str, name: str) -> None:
        self.assertEqual((err.code, err.details.get("reasonCode")), ("plan_rejected", reason), name)
        self.assertTrue(err.side_effect_free, name)

    def test_readiness_refuses_before_any_write(self) -> None:
        for name, step, reason in REFUSED:
            with self.subTest(name):
                eng = engine()
                with no_writes(self, eng):
                    with self.assertRaises(FrappeBackendError) as err:
                        backend_for(eng).check_ready(TENANT, [step])
                self.assert_refused(err.exception, reason, name)

    def test_execute_refuses_and_writes_nothing(self) -> None:
        for name, step, reason in REFUSED:
            with self.subTest(name):
                eng = engine()
                before, types = written_state(eng), doctype_names(eng)
                with self.assertRaises(FrappeBackendError) as err:
                    backend_for(eng).execute_step(TENANT, step)
                self.assert_refused(err.exception, reason, name)
                self.assertEqual(written_state(eng), before, name)
                self.assertEqual(doctype_names(eng), types, f"{name}: no type may be created")

    def test_what_the_adapter_builds_still_applies(self) -> None:
        """Controls: an empty relations list, a mapped type's inline relation (unchanged, still open), a single reference
        relation and a supported unmapped entity all apply."""
        plan = [entity_step(1, with_relations(entity("customer", ("vat_number", "string")))),
                # records today's behaviour on a mapped type (still open in BPL-033, ADP-C-034); flip when it is decided
                entity_step(5, with_relations(entity("sales_order", ("memo", "string")), child_lines("sales_order_line"))),
                entity_step(2, with_relations(entity("widget", ("note", "string")))),
                relation_step(3, "customer", reference("item")),
                relation_step(4, "customer", {"id": "buyer", "target": "item", "labels": LABELS})]  # kind, cardinality left out
        eng = engine()
        backend = backend_for(eng)
        with no_writes(self, eng):
            backend.check_ready(TENANT, plan)
        for step in plan:
            backend.execute_step(TENANT, step)
        self.assertIn("Widget", doctype_names(eng))
        self.assertIsNotNone(eng.get_meta("Customer").get_field("custom_owner"))


class TestReportWithoutEntity(unittest.TestCase):
    def setUp(self) -> None:
        self.eng = engine()
        self.backend = backend_for(self.eng)
        self.backend.execute_step(TENANT, role_step(role("viewer", "customer")))  # the role the report is shown to

    def reports(self) -> list:
        return list(self.eng.rows("Report"))

    def test_a_report_with_no_entity_is_refused_not_put_on_sales_order(self) -> None:
        step = report_step(report(None))
        with no_writes(self, self.eng):
            with self.assertRaises(FrappeBackendError) as ready:
                self.backend.check_ready(TENANT, [step])
        self.assertEqual((ready.exception.code, ready.exception.details.get("reasonCode")),
                         ("plan_rejected", "unsupported_value_type"))
        before = self.reports()
        with self.assertRaises(FrappeBackendError) as ran:
            self.backend.execute_step(TENANT, step)
        self.assertEqual(ran.exception.details.get("reasonCode"), "unsupported_value_type")
        self.assertTrue(ran.exception.side_effect_free)
        self.assertEqual(self.reports(), before)

    def test_a_report_with_an_entity_still_deploys(self) -> None:
        self.backend.execute_step(TENANT, report_step(report("customer")))
        self.assertEqual([r.get("ref_doctype") for r in self.reports() if r.get("report_name") == "stock_on_hand"],
                         ["Customer"])


class TestPlanSaysBlocked(unittest.TestCase):
    """The plan verb tells the owner up front: an artifact with an inline relation is blocked, not auto approved."""

    def test_inline_relation_blocks_the_plan(self) -> None:
        eng = engine()
        adapter = ChangeEngineAdapter(test_hooks=False, frappe_backend=backend_for(eng))
        target = {"adapter": ADAPTER_ID, "versionSet": "set-example"}
        res = adapter.call("provision_site", bpl027.ctx(), {"idempotencyKey": "idemp_bpl033_prov", "engineTarget": target,
                           "blueprintId": "bp-offline", "siteClass": "sandbox", "countryPack": "sa"})
        self.assertTrue(res["ok"], res)
        defn = with_relations(entity("widget", ("note", "string")), reference("customer"))
        step = {**entity_step(1, defn), "phase": 4, "impact": "data_shape", "ddlImpact": "additive", "reversible": True,
                "subject": {"kind": "entity", "id": "widget", "parents": []}, "sourceOps": ["/entities/widget"]}
        art = bpl027.seal({**bpl027.TestBpl027Offline._two_warehouse_artifact(target), "steps": [step]})
        plan = adapter.call("plan", bpl027.ctx(), {"artifact": art})
        self.assertTrue(plan["ok"], plan)
        got = plan["result"]["steps"][0]
        self.assertEqual((got["disposition"], got.get("reasonCode"), plan["result"]["verdict"]),
                         ("blocked", "unsupported_value_type", "rejected"), plan)


class RecordingBackend:
    """Stand-in for the engine runtime that records every member sync it is asked to write."""

    def __init__(self) -> None:
        self.synced: list[list[str]] = []

    def provision_tenant_site(self, tenant, inp, snapshot):
        pass

    def sync_members(self, tenant, members, mode, all_members):
        self.synced.append(sorted(m["memberRef"] for m in members))

    def persist_site_state(self, tenant, snapshot):
        pass


class TestSyncMembersLostKeyWritesNoEngineUser(unittest.TestCase):
    def sync(self, adapter, key: str, version: int, refs: list[str]) -> dict:
        return adapter.call("sync_members", _ctx(who={"kind": "system", "id": "assignments"}), {
            "idempotencyKey": key, "mode": "delta", "syncVersion": version,
            "members": [{"memberRef": r, "status": "active", "roleIds": []} for r in refs]})

    def test_engine_users_are_not_written_when_the_key_was_lost(self) -> None:
        store = SQLiteAdapterStore(":memory:")
        backend = RecordingBackend()
        adapter = ChangeEngineAdapter(test_hooks=True, environment="test", store=store, frappe_backend=backend)
        self.assertTrue(adapter.call("provision_site", _ctx(), PROVISION)["ok"])
        self.assertTrue(self.sync(adapter, "sync_bpl033_key_0001", 1, ["m_aaaaaaaa"])["ok"])
        self.assertEqual(backend.synced, [["m_aaaaaaaa"]])
        real = store.idem_complete
        store.idem_complete = lambda *a, **k: False  # the reservation is gone (lease recovered by another worker)
        res = self.sync(adapter, "sync_bpl033_key_0002", 2, ["m_bbbbbbbb"])
        store.idem_complete = real
        self.assertEqual(res["error"]["code"], "concurrent_change", res)
        self.assertEqual(backend.synced, [["m_aaaaaaaa"]], "an engine User was written for a sync the store rolled back")
        retry = self.sync(adapter, "sync_bpl033_key_0002", 2, ["m_bbbbbbbb"])
        self.assertTrue(retry["ok"] and not retry["replayed"], retry)
        self.assertEqual(backend.synced, [["m_aaaaaaaa"], ["m_bbbbbbbb"]])

    def test_a_failed_engine_write_rolls_the_store_back(self) -> None:
        store = SQLiteAdapterStore(":memory:")
        backend = RecordingBackend()
        adapter = ChangeEngineAdapter(test_hooks=True, environment="test", store=store, frappe_backend=backend)
        self.assertTrue(adapter.call("provision_site", _ctx(), PROVISION)["ok"])

        def engine_down(*a, **k):
            raise FrappeBackendError("engine_unavailable", stage="execute")

        backend.sync_members = engine_down
        res = self.sync(adapter, "sync_bpl033_key_0003", 1, ["m_aaaaaaaa"])
        self.assertFalse(res["ok"], res)
        self.assertEqual(store.get_members("t_alpha"), {})
        self.assertEqual(store.get_site("t_alpha").sync_version, 0)
        self.assertIsNone(store.idem_status("t_alpha", "sync_members", "sync_bpl033_key_0003"))


if __name__ == "__main__":
    unittest.main()
