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
6. An undo (compensation after a failed step) still puts back what the engine already held before the step, even when a
   new plan may no longer add it (legacy sites built before these refusals): only the stored inverse's restore of exactly
   the definition the site held before that step, inside the adapter's own compensation. Nothing else can claim it.
7. `field.add` with a type the backend has no engine type for is refused at readiness and execute, not written as Data.
Offline, on the simulated engine. Synthetic data only.
"""
from __future__ import annotations

import contextlib
import copy
import unittest
from unittest import mock

from change_engine.adapter import ADAPTER_ID, ChangeEngineAdapter, FrappeBackendError, make_frappe_adapter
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


# ---------------------------------------------------------------- undo of what a legacy site already holds (review High 1)
TARGET = {"adapter": ADAPTER_ID, "versionSet": "set-example"}
APPROVALS = {"changeApproved": "01J00000000000000000000010", "gateApproved": "01J00000000000000000000011"}
WAREHOUSE = {"id": "wh_a", "kind": "warehouse", "labels": LABELS}
# How a site was built before BPL-033: the backend did not refuse these definitions (it half built them).
OLD_CODE = mock.patch("change_engine.adapter.frappe_backend.unbuilt_definition_reason", return_value=None)


def full_step(seq: int, kind: str, pointer: str, definition: dict, phase: int, *, impact: str = "config",
              ddl: str = "none", parent: str | None = None) -> dict:
    subject_kind, subject_id = kind.split(".")[0], pointer.rsplit("/", 1)[-1]
    return {"seq": seq, "phase": phase, "kind": kind, "pointer": pointer, "impact": impact, "ddlImpact": ddl,
            "reversible": True, "params": {"definition": definition}, "sourceOps": [pointer],
            "subject": {"kind": subject_kind, "id": subject_id,
                        "parents": [{"kind": "entity", "id": parent}] if parent else []}}


def revision(n: int) -> dict:
    return {"hash": "sha256:" + str(n) * 64, "revision": n}


UNDO_PHASE = {"entity.quarantine": 16, "relation.quarantine": 15, "report.disable": 11, "role.disable": 14,
              "location.disable": 17}


def undo_steps(steps: list) -> list:
    """The plain inverse of additive steps (quarantine or disable, in phase order), for an artifact with a base."""
    out = []
    for step in steps:
        kind = step["kind"].rsplit(".", 1)[0] + (".quarantine" if step["kind"].endswith(".add") else ".disable")
        out.append({**copy.deepcopy(step), "kind": kind, "phase": UNDO_PHASE[kind], "ddlImpact": "none",
                    "impact": "destructive"})
    out.sort(key=lambda st: st["phase"])
    return [{**st, "seq": i} for i, st in enumerate(out, 1)]


def artifact(steps: list, *, kind: str = "forward", base: dict | None = None, target: int = 1,
             inverse: dict | None = None) -> dict:
    if kind == "forward" and base is not None and inverse is None:
        inverse = artifact(undo_steps(steps), kind="inverse", base=revision(target), target=base["revision"])
    art = copy.deepcopy(bpl027.TestBpl027Offline._two_warehouse_artifact(TARGET))
    art.update(steps=steps, kind=kind, inverse=inverse)
    art["blueprint"] = {**art["blueprint"], "base": base, "target": revision(target)}
    return bpl027.seal(art)


LEGACY_REPORT = report(None)
LEGACY_WIDGET = with_relations(entity("widget", ("note", "string")), child_lines("item"), reference("customer"))
LEGACY_LINES = child_lines("item")
CUSTOMER = with_relations(entity("customer", ("vat_number", "string")))
CASES = {  # name: (legacy artifacts' steps, the removal in the forward artifact, its restore in the stored inverse)
    "report with no entity": (
        [[full_step(3, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)]],
        full_step(1, "report.disable", "/reports/stock_on_hand", LEGACY_REPORT, 11),
        full_step(2, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)),
    "unmapped entity with inline relations": (
        [[full_step(3, "entity.add", "/entities/widget", LEGACY_WIDGET, 4, impact="data_shape", ddl="additive")]],
        full_step(1, "entity.quarantine", "/entities/widget", LEGACY_WIDGET, 16, impact="destructive"),
        full_step(2, "entity.add", "/entities/widget", LEGACY_WIDGET, 4, impact="data_shape", ddl="additive")),
    "child-table relation": (
        [[full_step(3, "entity.add", "/entities/customer", CUSTOMER, 4, impact="data_shape", ddl="additive")],
         [full_step(1, "relation.add", "/entities/customer/relations/lines", LEGACY_LINES, 5, impact="data_shape",
                    ddl="additive", parent="customer")]],
        full_step(1, "relation.quarantine", "/entities/customer/relations/lines", LEGACY_LINES, 15,
                  impact="destructive", parent="customer"),
        full_step(2, "relation.add", "/entities/customer/relations/lines", LEGACY_LINES, 5, impact="data_shape",
                  ddl="additive", parent="customer")),
}


class UndoSite(unittest.TestCase):
    """A simulated site and the helpers to build a legacy site and a forward artifact that fails after a removal."""

    def setUp(self) -> None:
        self.adapter = make_frappe_adapter(simulated=True, test_hooks=True)
        self.backend = self.adapter.frappe_backend
        self.eng = self.backend._frappe_factory()
        res = self.adapter.call("provision_site", bpl027.ctx(), {
            "idempotencyKey": "idemp_bpl033_undo_prov", "engineTarget": TARGET, "blueprintId": "bp-offline",
            "siteClass": "sandbox", "countryPack": "sa"})
        self.assertTrue(res["ok"], res)

    def run_artifact(self, art: dict, key: str, operation: str = "apply") -> dict:
        if operation == "apply":
            plan = self.adapter.call("plan", bpl027.ctx(), {"artifact": art})
            self.assertTrue(plan["ok"], plan)
            inp = {"artifact": art, "planToken": plan["result"]["planToken"], "approvals": APPROVALS}
        else:
            inp = {"forwardArtifact": art, "reason": "owner_request",
                   "approvals": {"rollbackApproved": "01J00000000000000000000060"}}
        res = self.adapter.call(operation, bpl027.ctx(), {"idempotencyKey": key, **inp})
        self.assertTrue(res["ok"], res)
        return res["result"]

    def legacy_site(self, artifacts: list, old_code: bool = True) -> None:
        """Apply each list of steps as one artifact (revisions 1, 2, ...), the first after a warehouse and a role."""
        setup = [full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3),
                 full_step(2, "role.upsert", "/roles/viewer", role("viewer", "customer"), 7, impact="access")]
        self.revision = 0
        for steps in artifacts:
            art = artifact((setup if self.revision == 0 else []) + steps, target=self.revision + 1,
                           base=revision(self.revision) if self.revision else None)
            with OLD_CODE if old_code else contextlib.nullcontext():
                out = self.run_artifact(art, f"idemp_bpl033_undo_legacy_{self.revision}")
            self.assertEqual(out["status"], "applied", out)
            self.revision += 1

    def forward(self, removal: dict, restore: dict) -> dict:
        inverse = artifact([full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3), restore],
                           kind="inverse", base=revision(8), target=self.revision)
        return artifact([removal, full_step(2, "location.disable", "/locations/wh_a", WAREHOUSE, 17)],
                        base=revision(self.revision), target=8, inverse=inverse)

    def site_state(self) -> str:
        return self.adapter.call("site_status", bpl027.ctx(), {})["result"]["state"]

    def report_row(self) -> tuple:
        return tuple(self.eng.db.get_value("Report", "stock_on_hand", col) for col in ("ref_doctype", "disabled"))

class TestUndoPutsBackWhatTheEngineHeld(UndoSite):
    def test_a_failed_step_after_a_removal_compensates_and_puts_it_back(self) -> None:
        """The engine is read back where the removal wrote to it (the report, the relation's field). Quarantining an
        unmapped entity writes nothing on the engine, so that case checks the outcome only."""
        for name, (legacy, removal, restore) in CASES.items():
            with self.subTest(name):
                self.setUp()
                self.legacy_site(legacy)
                self.adapter.fault("execute", step_seq=2)
                out = self.run_artifact(self.forward(removal, restore), "idemp_bpl033_undo_forward")
                self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
                self.assertEqual([s["status"] for s in out["steps"]], ["compensated", "failed"], out)
                self.assertEqual(self.site_state(), "ready")
                if name == "child-table relation":
                    field = self.eng.get_meta("Customer").get_field("custom_lines")
                    self.assertIsNotNone(field, name)
                    self.assertFalse(field.hidden, "the restored relation is still hidden on the engine")

    def test_the_report_is_enabled_again_on_its_old_type(self) -> None:
        legacy, removal, restore = CASES["report with no entity"]
        self.legacy_site(legacy)
        self.assertEqual(self.report_row(), ("Sales Order", 0))
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.forward(removal, restore), "idemp_bpl033_undo_forward")
        self.assertEqual(out["status"], "compensated", out)
        self.assertEqual(self.report_row(), ("Sales Order", 0))

    def test_a_replaced_definition_is_put_back(self) -> None:
        """The forward step replaces the legacy report with a buildable one; its undo restores the old definition."""
        legacy, _removal, restore = CASES["report with no entity"]
        self.legacy_site(legacy)
        replace = full_step(1, "report.upsert", "/reports/stock_on_hand", report("customer"), 10)
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.forward(replace, restore), "idemp_bpl033_undo_forward")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(self.report_row(), ("Sales Order", 0), "the engine report is back on its old type")

    def test_a_stored_inverse_with_another_definition_is_refused(self) -> None:
        """The undo may restore only what the site held before the step: another definition fails closed."""
        legacy, removal, restore = CASES["report with no entity"]
        self.legacy_site(legacy)
        other = copy.deepcopy(restore)
        other["params"]["definition"]["labels"] = {"en": "other", "ar": "other"}
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.forward(removal, other), "idemp_bpl033_undo_forward")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)
        self.assertEqual(self.report_row(), ("Sales Order", 1), "the refused restore wrote nothing")

    def test_a_rollback_that_needs_the_restore_fails_clean(self) -> None:
        """Rollback is a new plan of the inverse: it may not add such a definition, so it is refused before any write."""
        legacy, removal, restore = CASES["report with no entity"]
        self.legacy_site(legacy)
        fwd = self.forward(removal, restore)
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_undo_forward")["status"], "applied")
        self.assertEqual(self.report_row(), ("Sales Order", 1))
        out = self.run_artifact(fwd, "idemp_bpl033_undo_rollback", operation="rollback")
        self.assertEqual((out["status"], out["error"]["details"].get("reasonCode")), ("rejected", "unsupported_value_type"), out)
        self.assertEqual(self.report_row(), ("Sales Order", 1))
        self.assertEqual(self.site_state(), "ready")

    def test_outside_the_adapter_undo_the_restore_is_refused(self) -> None:
        """The engine holding the same definition is not enough: a direct step, a copy of the granted step, or a plan
        that re-adds it is refused."""
        legacy, removal, restore = CASES["report with no entity"]
        self.legacy_site(legacy)
        with self.assertRaises(FrappeBackendError) as direct:
            self.backend.execute_step(bpl027.TENANT, restore)
        self.assertEqual(direct.exception.details.get("reasonCode"), "unsupported_value_type")
        with self.backend.restoring(restore):
            with self.assertRaises(FrappeBackendError) as copied:
                self.backend.execute_step(bpl027.TENANT, copy.deepcopy(restore))
            with self.assertRaises(FrappeBackendError) as ready:
                self.backend.check_ready(bpl027.TENANT, [restore])
        self.assertEqual(copied.exception.details.get("reasonCode"), "unsupported_value_type")
        self.assertEqual(ready.exception.details.get("reasonCode"), "unsupported_value_type")


class TestUndoGrantConditions(unittest.TestCase):
    """Each condition of the undo grant on its own (some cannot be reached through apply today: kept as a second line)."""

    def test_each_condition_is_needed(self) -> None:
        from change_engine.adapter.engine import _MISSING

        adapter = make_frappe_adapter(simulated=True, test_hooks=False)
        held = report(None)
        entry = {"executed": True, "held": held,
                 "step": {"kind": "report.disable", "pointer": "/reports/stock_on_hand"}}
        undo = {"kind": "report.upsert", "pointer": "/reports/stock_on_hand", "params": {"definition": copy.deepcopy(held)}}

        def granted(entry_, undo_, counterpart=object()) -> bool:
            return not isinstance(adapter._undo_restore(entry_, undo_, counterpart), contextlib.nullcontext)

        self.assertTrue(granted(entry, undo))
        self.assertTrue(granted({**entry, "step": {**entry["step"], "kind": "report.upsert"}}, undo))  # a replace
        refused = {
            "no stored inverse": (entry, undo, None),
            "step not run": ({**entry, "executed": False}, undo, object()),
            "nothing held before": ({**entry, "held": _MISSING}, undo, object()),
            "undo is a removal": (entry, {**undo, "kind": "report.disable"}, object()),
            "another kind of element": (entry, {**undo, "kind": "role.upsert"}, object()),
            "another pointer": (entry, {**undo, "pointer": "/reports/other"}, object()),
            "another definition": (entry, {**undo, "params": {"definition": report("customer")}}, object()),
            "no params": (entry, {**undo, "params": None}, object()),
        }
        for name, (entry_, undo_, counterpart) in refused.items():
            with self.subTest(name):
                self.assertFalse(granted(entry_, undo_, counterpart))


# ---------------------------------------------------------------- review Low 4 and Low 6
FIELD_ADD = [("attachment", {"id": "scan", "type": "attachment", "labels": LABELS}),
             ("unknown type", {"id": "blob", "type": "blob", "labels": LABELS}),
             ("list as type", {"id": "odd", "type": ["string"], "labels": LABELS})]
MORE_REFUSED = [
    ("unmapped entity with relations as a string",
     entity_step(1, {**entity("widget", ("note", "string")), "relations": "lines"})),
    ("unmapped entity with relations as an object",
     entity_step(1, {**entity("widget", ("note", "string")), "relations": {"id": "lines"}})),
    ("report with an empty entity", report_step({**report(None), "entity": ""})),
    ("report with entity 0", report_step({**report(None), "entity": 0})),
] + [(f"field.add {name}", {"seq": 1, "kind": "field.add", "pointer": f"/entities/customer/fields/{fld['id']}",
                             "subject": {"kind": "field", "id": fld["id"], "parents": [{"kind": "entity", "id": "customer"}]},
                             "params": {"definition": fld}}) for name, fld in FIELD_ADD]


class TestMoreShapesRefused(unittest.TestCase):
    def test_readiness_and_execute_refuse(self) -> None:
        for name, step in MORE_REFUSED:
            with self.subTest(name):
                eng = engine()
                backend = backend_for(eng)
                backend.execute_step(TENANT, role_step(role("viewer", "customer")))
                with no_writes(self, eng):
                    with self.assertRaises(FrappeBackendError) as ready:
                        backend.check_ready(TENANT, [step])
                before = written_state(eng)
                with self.assertRaises(FrappeBackendError) as ran:
                    backend.execute_step(TENANT, step)
                for err in (ready.exception, ran.exception):
                    self.assertEqual((err.code, err.details.get("reasonCode")), ("plan_rejected", "unsupported_value_type"))
                self.assertEqual(written_state(eng), before, name)


class TestPlanBlocksEachKind(UndoSite):
    def blocked(self, art: dict) -> list:
        plan = self.adapter.call("plan", bpl027.ctx(), {"artifact": art})
        self.assertTrue(plan["ok"], plan)
        return [(s["seq"], s.get("reasonCode")) for s in plan["result"]["steps"] if s["disposition"] == "blocked"]

    def test_relation_and_report_steps_are_blocked_at_plan(self) -> None:
        self.legacy_site([[full_step(3, "entity.add", "/entities/customer", CUSTOMER, 4, impact="data_shape",
                                     ddl="additive")]], old_code=False)
        steps = [full_step(1, "relation.add", "/entities/customer/relations/lines", child_lines("item"), 5,
                           impact="data_shape", ddl="additive", parent="customer"),
                 full_step(2, "report.upsert", "/reports/stock_on_hand", report(None), 10)]
        self.assertEqual(self.blocked(artifact(steps, base=revision(1), target=2)),
                         [(1, "unsupported_value_type"), (2, "unsupported_value_type")])

    def test_the_raw_trading_fixture_is_blocked_on_exactly_the_listed_elements(self) -> None:
        bp = bpl027.without_unenforceable_constraints(bpl027.without_attachments(bpl027.load_fixture()))
        art = bpl027.compile_for_adapter(bp)
        self.adapter = make_frappe_adapter(simulated=True, test_hooks=False)
        res = self.adapter.call("provision_site", bpl027.ctx(), {
            "idempotencyKey": "idemp_bpl033_plan_fixture", "engineTarget": art["engineTarget"],
            "blueprintId": art["blueprint"]["id"], "siteClass": "sandbox", "countryPack": "sa"})
        self.assertTrue(res["ok"], res)
        by_seq = {s["seq"]: s["pointer"] for s in art["steps"]}
        got = sorted((by_seq[seq], reason) for seq, reason in self.blocked(art))
        self.assertEqual(got, [("/entities/credit_note", "unsupported_value_type"),
                               ("/entities/sales_quote", "unsupported_value_type"),
                               ("/entities/stock_transfer", "unsupported_value_type"),
                               ("/reports/stock_on_hand", "unsupported_value_type")])

if __name__ == "__main__":
    unittest.main()
