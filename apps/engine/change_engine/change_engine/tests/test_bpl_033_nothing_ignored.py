"""BPL-033 slice 1: a step the real adapter cannot build in full is refused with a clear code, never half applied in silence.

1. `entity.add` of an entity with no contract mapping that carries inline relations: the adapter makes that type itself
   and creates no inline relation (engine-adapter.md 9.4 item 4), so the step is refused (`unsupported_value_type`) at
   plan, at the readiness check and on the execute path. On a mapped built-in type only the list the mapping names passes
   (Q-968 point 2; test_bpl_033_mapped_relations.py).
2. `entity.add` of an entity with no contract mapping and a field type the adapter cannot build (for example
   `attachment`): refused, never created without that field.
3. `relation.add` that is not a single reference (`child_table`, `many_to_many`, or `cardinality: many`): refused, never
   written as a plain Link. Nor can one reference be made into something else afterwards: `relation.set_property` of
   `/cardinality` or `/kind` is refused, and so is `relation.quarantine` of a relation that is not one reference
   (Eldon's change 2 on #917).
4. `report.upsert` with no `entity`: refused, never deployed on Sales Order.
5. `sync_members` with a lost idempotency key changes no engine User (the store's checks run before the engine call); an
   engine error on one User rolls back the ones before it (Eldon's change 4).
6. An undo or a rollback still puts back what the engine holds (Eldon's change 1): the plan skips the refusal for a
   restore of what the record retained, and the backend lets the step through only when the engine still holds the
   element, read on the engine: an own type the adapter made (nothing is written), or a no-entity report held disabled
   on its old type (it is only enabled). Anything else fails closed, and the engine is read back after every run.
7. `field.add` with a type the backend has no engine type for is refused at readiness and execute, not written as Data.
Offline, on the simulated engine. Synthetic data only.
"""
from __future__ import annotations

import contextlib
import copy
import json
import unittest
from datetime import datetime
from unittest import mock

from change_engine.adapter import ADAPTER_ID, ChangeEngineAdapter, FrappeBackendError, make_frappe_adapter
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend
from change_engine.adapter.simulated_frappe import SimulatedDocument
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
# BPL-033 slice 3 (Low 5 of the #917 review): fields that are not a list of objects were applied in part by execute.
NOT_OBJECTS = [
    entity_step(1, {**entity("widget", ("note", "string")), "fields": ["note", {"id": "x", "type": "string", "labels": LABELS}]}),
    entity_step(1, {**entity("widget", ("note", "string")), "fields": {"id": "x", "type": "string"}}),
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
                # the list the mapping names on a mapped type (Q-968 point 2): the engine already has it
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


# ---------------------------------------------------------------- undo and rollback of what the engine holds (Eldon change 1)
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
              "workflow.disable": 13, "location.disable": 17}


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
WIDGET = with_relations(entity("widget", ("note", "string")))  # buildable today: an own type with no inline relation
OWNER = {"id": "owner", "target": "customer", "cardinality": "one", "kind": "reference", "labels": LABELS}
WIDGET_HELD = with_relations(entity("widget", ("note", "string")), OWNER)  # the record after relation.add of OWNER
PURCHASE_ORDER = with_relations(entity("purchase_order", ("memo", "string")), child_lines("purchase_order_line"))


def entity_add(definition: dict, seq: int = 3) -> dict:
    return full_step(seq, "entity.add", f"/entities/{definition['id']}", definition, 4, impact="data_shape", ddl="additive")


def entity_quarantine(definition: dict) -> dict:
    return full_step(1, "entity.quarantine", f"/entities/{definition['id']}", definition, 16, impact="destructive")


def relation(kind: str, entity_id: str, definition: dict, seq: int = 1) -> dict:
    phase, impact, ddl = (5, "data_shape", "additive") if kind == "relation.add" else (15, "destructive", "none")
    return full_step(seq, kind, f"/entities/{entity_id}/relations/{definition['id']}", definition, phase, impact=impact,
                     ddl=ddl, parent=entity_id)


def engine_view(eng) -> dict:
    """What the engine holds, read on the engine (not the adapter's record): every type, every custom field as the type's
    meta shows it (type, hidden, mandatory), every property setter, and every report with its type and state."""
    site = eng.current_site_db()
    fields = []
    for row in site.rows.get("tabCustom Field", {}).values():
        meta_field = eng.get_meta(row["dt"]).get_field(row["fieldname"])
        fields.append((row["dt"], row["fieldname"], getattr(meta_field, "fieldtype", None),
                       int(getattr(meta_field, "hidden", 0) or 0), int(getattr(meta_field, "reqd", 0) or 0)))
    return {"types": sorted(set(site.doctype_meta) | set(site.rows.get("tabDocType", {}))),
            "fields": sorted(fields),
            "setters": sorted((r.get("doc_type"), r.get("field_name"), r.get("property"), str(r.get("value")))
                              for r in site.rows.get("tabProperty Setter", {}).values()),
            "reports": sorted((name, r.get("ref_doctype"), int(r.get("disabled") or 0))
                              for name, r in site.rows.get("tabReport", {}).items())}


def stored_outcomes(eng, key: str) -> list[dict]:
    """Fix round 2 (Eldon's change 1 on #953): what the audit book holds, read from the stored text of each deployment row:
    the outcomes whose baseline keeps an old engine row under `key` (`previous_report_data`, `previous_workflow_data`)."""
    rows = eng.current_site_db().rows.get("tabChange Engine Audit", {}).values()
    outcomes = [json.loads(r["outcome_json"]) for r in rows if r.get("outcome_json")]
    return [o for o in outcomes if (o.get("baseline_snapshot") or {}).get(key)]


class UndoSite(unittest.TestCase):
    """A simulated site, the helpers to build it (before these refusals with `old_code`, or today), and a forward artifact
    whose second step fails after the removal under test."""

    def setUp(self) -> None:
        self.adapter = make_frappe_adapter(simulated=True, test_hooks=True)
        self.backend = self.adapter.frappe_backend
        self.eng = self.backend._frappe_factory()
        res = self.adapter.call("provision_site", bpl027.ctx(), {
            "idempotencyKey": "idemp_bpl033_undo_prov", "engineTarget": TARGET, "blueprintId": "bp-offline",
            "siteClass": "sandbox", "countryPack": "sa"})
        self.assertTrue(res["ok"], res)

    def call(self, op: str, inp: dict) -> dict:
        res = self.adapter.call(op, bpl027.ctx(), inp)
        self.assertTrue(res["ok"], res)
        return res["result"]

    def run_artifact(self, art: dict, key: str, operation: str = "apply") -> dict:
        if operation == "apply":
            plan = self.call("plan", {"artifact": art})
            inp = {"artifact": art, "planToken": plan["planToken"], "approvals": APPROVALS}
        else:
            inp = {"forwardArtifact": art, "reason": "owner_request",
                   "approvals": {"rollbackApproved": "01J00000000000000000000060"}}
        return self.call(operation, {"idempotencyKey": key, **inp})

    def legacy_site(self, artifacts: list, old_code: bool = True) -> None:
        """Apply each list of steps as one artifact (revisions 1, 2, ...), the first after a warehouse and a role. Each
        artifact after the first carries the plain inverse, so it can be rolled back (`self.built`)."""
        setup = [full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3),
                 full_step(2, "role.upsert", "/roles/viewer", role("viewer", "customer"), 7, impact="access")]
        self.revision, self.built = 0, []
        for steps in artifacts:
            art = artifact((setup if self.revision == 0 else []) + steps, target=self.revision + 1,
                           base=revision(self.revision) if self.revision else None)
            with OLD_CODE if old_code else contextlib.nullcontext():
                out = self.run_artifact(art, f"idemp_bpl033_undo_legacy_{self.revision}")
            self.assertEqual(out["status"], "applied", out)
            self.built.append(art)
            self.revision += 1

    def forward(self, removal: dict, restore: dict) -> dict:
        inverse = artifact([full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3), restore],
                           kind="inverse", base=revision(8), target=self.revision)
        return artifact([removal, full_step(2, "location.disable", "/locations/wh_a", WAREHOUSE, 17)],
                        base=revision(self.revision), target=8, inverse=inverse)

    def site_state(self) -> str:
        return self.call("site_status", {})["state"]

    def report_row(self) -> tuple:
        return tuple(self.eng.db.get_value("Report", "stock_on_hand", col) for col in ("ref_doctype", "disabled"))

    def assert_compensated(self, fwd: dict, before: dict) -> None:
        """A later step fails: the result says compensated, and the engine holds exactly what it held before the apply."""
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(fwd, "idemp_bpl033_undo_forward")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual([s["status"] for s in out["steps"]], ["compensated", "failed"], out)
        self.assertEqual(engine_view(self.eng), before, "compensated, but the engine differs from before the apply")

    def assert_rolled_back(self, fwd: dict, before: dict) -> None:
        """The apply finishes; its rollback is applied, and the engine holds exactly what it held before the apply."""
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_undo_forward")["status"], "applied")
        out = self.run_artifact(fwd, "idemp_bpl033_undo_rollback", operation="rollback")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(engine_view(self.eng), before, "rolled back, but the engine differs from before the apply")

    def assert_refused_at_plan(self, art: dict, operation: str = "apply", code: str = "unsupported_value_type") -> None:
        """Refused before any write: nothing applied, the engine unchanged, the site still ready."""
        before = engine_view(self.eng)
        if operation == "apply":
            plan = self.call("plan", {"artifact": art})
            blocked = [(s["seq"], s.get("reasonCode")) for s in plan["steps"] if s["disposition"] == "blocked"]
            self.assertEqual((plan["verdict"], blocked), ("rejected", [(1, code)]), plan)
            self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(art, f"idemp_bpl033_refused_{operation}", operation=operation)
        self.assertEqual((out["status"], out["error"]["details"].get("reasonCode")), ("rejected", code), out)
        self.assertEqual(engine_view(self.eng), before)
        self.assertEqual(self.site_state(), "ready")


class TestEldonsUndoCases(UndoSite):
    """Eldon's change 1 on #917: each case through plan, apply and rollback, with a rollback and with a later step that
    fails. An undo passes only when it puts back what the engine still holds (read on the engine); the engine is read
    back after each run. Legacy sites were built before these refusals (`OLD_CODE`)."""

    # --- 1. a list removed: refused at plan (change 2), so nothing is written that the engine never held (our New 1)
    def test_list_removed_on_a_legacy_site(self) -> None:
        self.legacy_site([[entity_add(CUSTOMER)], [relation("relation.add", "customer", LEGACY_LINES)]])
        self.assert_refused_at_plan(self.forward(relation("relation.quarantine", "customer", LEGACY_LINES),
                                                 relation("relation.add", "customer", LEGACY_LINES, seq=2)))

    def test_list_removed_on_a_legacy_site_by_a_rollback(self) -> None:
        """Rolling back the old artifact that added the list removes it: refused before any write."""
        self.legacy_site([[entity_add(CUSTOMER)], [relation("relation.add", "customer", LEGACY_LINES)]])
        self.assert_refused_at_plan(self.built[1], operation="rollback")

    def test_purchase_order_lines_removed_on_a_new_site(self) -> None:
        """The trading template's `purchase_order.lines`: the mapped type is applied with its list (the one the mapping names),
        and the engine holds no field for it. Removing the list is refused; no `custom_lines` appears anywhere."""
        self.legacy_site([[], [entity_add(PURCHASE_ORDER)]], old_code=False)
        lines = child_lines("purchase_order_line")
        self.assert_refused_at_plan(self.forward(relation("relation.quarantine", "purchase_order", lines),
                                                 relation("relation.add", "purchase_order", lines, seq=2)))
        self.assertNotIn("custom_lines", [f[1] for f in engine_view(self.eng)["fields"]])

    def test_purchase_order_rolled_back_on_a_new_site(self) -> None:
        """Rolling back the artifact that added the mapped type with its list: applied, the list leaves nothing behind."""
        self.legacy_site([[]], old_code=False)
        fwd = artifact([entity_add(PURCHASE_ORDER, seq=1)], base=revision(1), target=2)
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_po_forward")["status"], "applied")
        out = self.run_artifact(fwd, "idemp_bpl033_po_rollback", operation="rollback")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        view = engine_view(self.eng)
        self.assertEqual([f for f in view["fields"] if f[0] == "Purchase Order"],
                         [("Purchase Order", "custom_memo", "Data", 1, 0)], "the added field is hidden, nothing else")
        self.assertNotIn("custom_lines", [f[1] for f in view["fields"]])

    # --- 2. an own type with a reference removed
    def test_own_type_with_a_reference_removed_on_a_legacy_site(self) -> None:
        self.legacy_site([[entity_add(LEGACY_WIDGET)]])
        fwd = self.forward(entity_quarantine(LEGACY_WIDGET), entity_add(LEGACY_WIDGET, seq=2))
        self.assert_compensated(fwd, engine_view(self.eng))

    def test_own_type_with_a_reference_rolled_back_on_a_legacy_site(self) -> None:
        self.legacy_site([[entity_add(LEGACY_WIDGET)]])
        fwd = self.forward(entity_quarantine(LEGACY_WIDGET), entity_add(LEGACY_WIDGET, seq=2))
        self.assert_rolled_back(fwd, engine_view(self.eng))

    def new_site_widget(self) -> dict:
        """Today's way to the same shape: the own type, then one reference (a Link field on the engine)."""
        self.legacy_site([[entity_add(WIDGET)], [relation("relation.add", "widget", OWNER)]], old_code=False)
        self.assertEqual(self.eng.get_meta("Widget").get_field("custom_owner").fieldtype, "Link")
        return self.forward(entity_quarantine(WIDGET_HELD), entity_add(WIDGET_HELD, seq=2))

    def test_own_type_with_a_reference_removed_on_a_new_site(self) -> None:
        fwd = self.new_site_widget()
        self.assert_compensated(fwd, engine_view(self.eng))

    def test_own_type_with_a_reference_rolled_back_on_a_new_site(self) -> None:
        fwd = self.new_site_widget()
        self.assert_rolled_back(fwd, engine_view(self.eng))

    # --- 3. the stock_on_hand report (no entity) removed
    def test_stock_on_hand_removed(self) -> None:
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)]])
        self.assertEqual(self.report_row(), ("Sales Order", 0))
        fwd = self.forward(full_step(1, "report.disable", "/reports/stock_on_hand", LEGACY_REPORT, 11),
                           full_step(2, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10))
        self.assert_compensated(fwd, engine_view(self.eng))
        self.assertEqual(self.report_row(), ("Sales Order", 0))

    def test_stock_on_hand_rolled_back(self) -> None:
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)]])
        fwd = self.forward(full_step(1, "report.disable", "/reports/stock_on_hand", LEGACY_REPORT, 11),
                           full_step(2, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10))
        self.assert_rolled_back(fwd, engine_view(self.eng))
        self.assertEqual(self.report_row(), ("Sales Order", 0))


class TestUndoNeverClaimsWhatTheEngineDoesNotHold(UndoSite):
    """The undo pass is read on the engine and never wider than the element it holds; anything else fails closed."""

    def legacy_report(self) -> dict:
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)]])
        return full_step(2, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)

    def test_a_replace_of_a_report_with_no_entity_is_refused_at_plan_unless_held_as_the_old_code_left_it(self) -> None:
        """Moving the legacy report to Customer is undone by putting it back on Sales Order (slice 3), which only holds
        when the engine has it there, enabled. Otherwise a later failure would lock the site: refused before any write."""
        replace = full_step(1, "report.upsert", "/reports/stock_on_hand", report("customer"), 10)
        for name, change in {
            "disabled by hand": lambda: self.eng.db.set_value("Report", "stock_on_hand", "disabled", 1),
            "moved to another type by hand": lambda: self.eng.db.set_value("Report", "stock_on_hand", "ref_doctype", "Customer"),
            "gone from the engine": lambda: self.eng.current_site_db().rows["tabReport"].pop("stock_on_hand"),
        }.items():
            with self.subTest(name):
                self.setUp()
                restore = self.legacy_report()
                change()
                self.assert_refused_at_plan(self.forward(replace, restore))

    def test_a_report_with_an_entity_can_still_be_replaced(self) -> None:
        """Control: a report with an entity is replaced and its undo puts the old one back on the engine."""
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", report("customer"), 10)]], old_code=False)
        before = engine_view(self.eng)
        fwd = self.forward(full_step(1, "report.upsert", "/reports/stock_on_hand", report("supplier"), 10),
                           full_step(2, "report.upsert", "/reports/stock_on_hand", report("customer"), 10))
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(fwd, "idemp_bpl033_undo_forward")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(self.report_row(), ("Customer", 0))
        self.assertEqual(engine_view(self.eng)["reports"], before["reports"])

    def test_a_stored_inverse_with_another_definition_puts_back_the_retained_one(self) -> None:
        """Eldon's D3 on #917: the undo runs with the definition the site put aside, never the stored inverse's (here on
        Customer): compensated, the report is enabled again on Sales Order, and nothing is deployed on Customer."""
        restore = self.legacy_report()
        other = copy.deepcopy(restore)
        other["params"]["definition"]["entity"] = "customer"
        before = engine_view(self.eng)
        removal = full_step(1, "report.disable", "/reports/stock_on_hand", LEGACY_REPORT, 11)
        self.assert_compensated(self.forward(removal, other), before)
        self.assertEqual(self.report_row(), ("Sales Order", 0), "nothing was deployed on Customer")

    def test_a_change_of_provenance_only_still_undoes_clean(self) -> None:
        """Eldon's D3 on #917: the owner changed only `provenance` (it never reaches the site), so the stored inverse and
        the retained definition differ. The removal is undone with the retained one; the site is not locked."""
        held = {**report("customer"), "provenance": {"source": "template", "humanEdited": False}}
        edited = {**held, "provenance": {"source": "template", "humanEdited": True}}
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", held, 10)]], old_code=False)
        fwd = self.forward(full_step(1, "report.disable", "/reports/stock_on_hand", held, 11),
                           full_step(2, "report.upsert", "/reports/stock_on_hand", edited, 10))
        with mock.patch.object(self.backend, "execute_step", wraps=self.backend.execute_step) as spy:
            self.assert_compensated(fwd, engine_view(self.eng))
        undo = [c.args[1] for c in spy.call_args_list if c.args[1]["kind"] == "report.upsert"]
        self.assertEqual([u["params"]["definition"] for u in undo], [held], "the engine ran the retained definition")
        self.assertEqual(self.report_row(), ("Customer", 0))
        self.assertEqual(self.site_state(), "ready")

    def test_a_report_with_no_entity_is_enabled_only_when_held_disabled_on_its_old_type(self) -> None:
        restore = self.legacy_report()
        refused = {
            "the report is enabled (a replace, not an undo)": lambda: None,
            "the report is on another type": lambda: self.eng.db.set_value("Report", "stock_on_hand", "ref_doctype", "Customer"),
            "the engine has no such report": lambda: self.eng.current_site_db().rows["tabReport"].pop("stock_on_hand"),
        }
        for name, change in refused.items():
            with self.subTest(name):
                self.setUp()
                self.legacy_report()
                if name != "the report is enabled (a replace, not an undo)":
                    self.eng.db.set_value("Report", "stock_on_hand", "disabled", 1)
                change()
                before = engine_view(self.eng)
                with self.assertRaises(FrappeBackendError) as ready:
                    self.backend.check_ready(bpl027.TENANT, [restore])
                with self.assertRaises(FrappeBackendError) as ran:
                    self.backend.execute_step(bpl027.TENANT, restore)
                for err in (ready.exception, ran.exception):
                    self.assertEqual(err.details.get("reasonCode"), "unsupported_value_type", name)
                self.assertEqual(engine_view(self.eng), before, f"{name}: nothing deployed")
        self.setUp()
        self.legacy_report()
        self.eng.db.set_value("Report", "stock_on_hand", "disabled", 1)
        view = engine_view(self.eng)
        with mock.patch.object(self.backend, "_deploy_report", side_effect=AssertionError("a restore never deploys")):
            self.backend.check_ready(bpl027.TENANT, [restore])
            self.backend.execute_step(bpl027.TENANT, restore)
        self.assertEqual(self.report_row(), ("Sales Order", 0), "held disabled on its old type: enabled, nothing else")
        view["reports"] = [(n, t, 0 if n == "stock_on_hand" else d) for n, t, d in view["reports"]]
        self.assertEqual(engine_view(self.eng), view)

    def test_an_own_type_restore_needs_the_type_on_the_engine_and_owned_by_the_adapter(self) -> None:
        step = entity_add(LEGACY_WIDGET, seq=1)
        for name, prepare in {
            "no such type": lambda eng: None,
            "a type the adapter did not make": lambda eng: eng.add_doctype("Widget", module="Selling", custom=0),
        }.items():
            with self.subTest(name):
                self.setUp()
                if name != "no such type":
                    site = self.eng.current_site_db()
                    site.rows.setdefault("tabDocType", {})["Widget"] = {"name": "Widget", "custom": 0, "module": "Selling"}
                    site.doctype_meta["Widget"] = {"issingle": 0, "fields": []}
                before = engine_view(self.eng)
                with self.assertRaises(FrappeBackendError) as ready:
                    self.backend.check_ready(bpl027.TENANT, [step])
                with self.assertRaises(FrappeBackendError) as ran:
                    self.backend.execute_step(bpl027.TENANT, step)
                for err in (ready.exception, ran.exception):
                    self.assertEqual(err.details.get("reasonCode"), "unsupported_value_type", name)
                self.assertEqual(engine_view(self.eng), before, name)

    def test_a_restore_made_earlier_in_the_same_plan_is_not_held(self) -> None:
        """Readiness: a type an earlier step of the plan would make is not on the engine yet, so it is not held."""
        self.legacy_site([[]], old_code=False)
        with self.assertRaises(FrappeBackendError) as ready:
            self.backend.check_ready(bpl027.TENANT, [entity_add(WIDGET, seq=1), entity_add(LEGACY_WIDGET, seq=2)])
        self.assertEqual(ready.exception.details.get("reasonCode"), "unsupported_value_type")

    def test_a_new_plan_never_adds_it(self) -> None:
        """The plan skips the check only for a restore of what the record retained; a new report with no entity stays
        blocked."""
        self.legacy_site([[entity_add(LEGACY_WIDGET)]])
        plan = self.call("plan", {"artifact": artifact([full_step(1, "report.upsert", "/reports/other",
                                                                   {**LEGACY_REPORT, "id": "other"}, 10)],
                                                       base=revision(1), target=2)})
        self.assertEqual([(s["seq"], s.get("reasonCode")) for s in plan["steps"] if s["disposition"] == "blocked"],
                         [(1, "unsupported_value_type")])


# ---------------------------------------------------------------- Eldon's change 2: the walk-around
def relation_property(entity_id: str, rel_id: str, prop: str, before, after, seq: int = 1) -> dict:
    step = full_step(seq, "relation.set_property", f"/entities/{entity_id}/relations/{rel_id}", {}, 6, parent=entity_id)
    step["params"] = {"property": prop, "before": before, "after": after}
    return step


class TestWalkAroundRefused(UndoSite):
    """Add one reference, then make it something else: refused at plan, at readiness and on execute, before any write."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add(CUSTOMER)], [relation("relation.add", "customer", reference("item"))]], old_code=False)

    def test_cardinality_and_kind_are_refused_everywhere(self) -> None:
        for prop, before, after in (("/cardinality", "one", "many"), ("/kind", "reference", "child_table"),
                                    ("/kind", "reference", "many_to_many"), ("/cardinality", "one", "one")):
            with self.subTest(f"{prop} {after}"):
                step = relation_property("customer", "owner", prop, before, after)
                self.assert_refused_at_plan(self.forward(step, relation_property("customer", "owner", prop, after, before, 2)))
                view = engine_view(self.eng)
                for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                              lambda: self.backend.execute_step(bpl027.TENANT, step)):
                    with self.assertRaises(FrappeBackendError) as err:
                        check()
                    self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")
                self.assertEqual(engine_view(self.eng), view)
                self.setUp()

    def test_other_relation_properties_still_plan(self) -> None:
        inverse = artifact([relation_property("customer", "owner", "/labels/en", "y", "x")], kind="inverse",
                           base=revision(self.revision + 1), target=self.revision)
        plan = self.call("plan", {"artifact": artifact([relation_property("customer", "owner", "/labels/en", "x", "y")],
                                                       base=revision(self.revision), target=self.revision + 1,
                                                       inverse=inverse)})
        self.assertEqual([s["disposition"] for s in plan["steps"]], ["ok"], plan)

    def test_quarantine_of_one_reference_still_applies(self) -> None:
        inverse = artifact([relation("relation.add", "customer", reference("item"))], kind="inverse",
                           base=revision(self.revision + 1), target=self.revision)
        fwd = artifact([relation("relation.quarantine", "customer", reference("item"))], base=revision(self.revision),
                       target=self.revision + 1, inverse=inverse)
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_quarantine_ref")["status"], "applied")
        self.assertEqual(self.eng.get_meta("Customer").get_field("custom_owner").hidden, 1)


def field_type_step(after, seq: int = 1, before="string") -> dict:
    step = full_step(seq, "field.set_property", "/entities/customer/fields/vat_number", {}, 6, parent="customer")
    step["params"] = {"property": "/type", "before": before}
    if after is not None:
        step["params"]["after"] = after
    return step


class TestFieldTypeWithNoEngineTypeRefused(UndoSite):
    """Eldon's D5 on #917: `field.set_property` of `/type` to a type with no engine type (for example `attachment`) is
    refused at plan, at readiness and on execute, before any write; a known type is not."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add(CUSTOMER)]], old_code=False)

    def test_refused_at_plan(self) -> None:
        self.assert_refused_at_plan(self.forward(field_type_step("attachment"),
                                                 field_type_step("string", seq=2, before="attachment")))

    def test_refused_at_readiness_and_execute(self) -> None:
        for name, step in (("attachment", field_type_step("attachment")), ("no after", field_type_step(None))):
            with self.subTest(name):
                view = engine_view(self.eng)
                for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                              lambda: self.backend.execute_step(bpl027.TENANT, step)):
                    with self.assertRaises(FrappeBackendError) as err:
                        check()
                    self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type", name)
                self.assertEqual(engine_view(self.eng), view, name)

    def test_a_known_type_is_refused_too(self) -> None:
        """BPL-033 slice 2 (Eldon's D21): the backend writes no type change at all (it would change the column), so a
        change to a known type is refused at plan as well, instead of answering applied with nothing written."""
        for after in ("text", "string", "decimal"):
            with self.subTest(after):
                self.assertEqual(self.backend.unbuilt_reason(field_type_step(after)), "unsupported_value_type")
        self.assert_refused_at_plan(self.forward(field_type_step("text"), field_type_step("string", 2, "text")))


class TestQuarantineJudgedOnTheHeldRelation(UndoSite):
    def test_a_step_that_calls_a_held_list_a_reference_is_blocked(self) -> None:
        """The plan judges the relation the record holds, not only what the step says it is."""
        self.legacy_site([[entity_add(CUSTOMER)], [relation("relation.add", "customer", LEGACY_LINES)]])
        disguised = relation("relation.quarantine", "customer", {**reference("item"), "id": "lines"})
        self.assert_refused_at_plan(self.forward(disguised, relation("relation.add", "customer", LEGACY_LINES, seq=2)))

    def test_readiness_and_execute_refuse_a_quarantine_that_is_not_one_reference(self) -> None:
        self.legacy_site([[entity_add(CUSTOMER)], [relation("relation.add", "customer", LEGACY_LINES)]])
        for name, defn in (("child table", LEGACY_LINES), ("no definition", None),
                           ("many references", {**reference("item"), "id": "lines", "cardinality": "many"})):
            with self.subTest(name):
                step = relation("relation.quarantine", "customer", LEGACY_LINES)
                step["params"] = {} if defn is None else {"definition": defn}
                view = engine_view(self.eng)
                for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                              lambda: self.backend.execute_step(bpl027.TENANT, step)):
                    with self.assertRaises(FrappeBackendError) as err:
                        check()
                    self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type", name)
                self.assertEqual(engine_view(self.eng), view, name)


class TestUnheldReferenceNotRemoved(UndoSite):
    """A mapped type built with an inline reference: the engine holds no field for it. Removing it would write property
    setters for that field, and its undo would add a Link field the engine never held (round 2 New 1, for a reference).
    Since Q-968 point 2 such an `entity.add` is refused, so only an older site holds one (`OLD_CODE`)."""

    CUSTOMER_WITH_OWNER = with_relations(entity("customer", ("vat_number", "string")), OWNER)

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[], [entity_add(self.CUSTOMER_WITH_OWNER)]])
        self.assertIsNone(self.eng.get_meta("Customer").get_field("custom_owner"))

    def assert_failed_clean(self, out: dict, before: dict) -> None:
        # BPL-033 slice 2: the plan reads the engine for a relation step too, so this is now refused before the readiness
        # check (`rejected`), not by it (`failed_clean`); either way nothing is written and the site stays ready.
        self.assertEqual((out["status"], out["error"]["details"].get("reasonCode")), ("rejected", "unsupported_value_type"), out)
        self.assertEqual(engine_view(self.eng), before)
        self.assertNotIn("custom_owner", [f[1] for f in engine_view(self.eng)["fields"]])
        self.assertEqual(self.site_state(), "ready")

    def test_removed_with_a_later_step_that_fails(self) -> None:
        before = engine_view(self.eng)
        fwd = self.forward(relation("relation.quarantine", "customer", OWNER),
                           relation("relation.add", "customer", OWNER, seq=2))
        self.adapter.fault("execute", step_seq=2)
        self.assert_failed_clean(self.run_artifact(fwd, "idemp_bpl033_unheld_forward"), before)

    def test_removed_by_a_rollback(self) -> None:
        before = engine_view(self.eng)
        wh_b = {**WAREHOUSE, "id": "wh_b"}
        inverse = artifact([full_step(1, "relation.quarantine", "/entities/customer/relations/owner", OWNER, 15,
                                      impact="destructive", parent="customer"),
                            full_step(2, "location.disable", "/locations/wh_b", wh_b, 17)],
                           kind="inverse", base=revision(self.revision + 1), target=self.revision)
        fwd = artifact([full_step(1, "location.upsert", "/locations/wh_b", wh_b, 3)], base=revision(self.revision),
                       target=self.revision + 1, inverse=inverse)
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_unheld_apply")["status"], "applied")
        before = engine_view(self.eng)
        self.assert_failed_clean(self.run_artifact(fwd, "idemp_bpl033_unheld_rollback", operation="rollback"), before)

    def test_readiness_and_execute_refuse(self) -> None:
        step = relation("relation.quarantine", "customer", OWNER)
        before = engine_view(self.eng)
        for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                      lambda: self.backend.execute_step(bpl027.TENANT, step)):
            with self.assertRaises(FrappeBackendError) as err:
                check()
            self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")
        self.assertEqual(engine_view(self.eng), before)


# ---------------------------------------------------------------- Eldon's change 4: sync_members rolls back
class TestSyncMembersRollsBackOnAnEngineError(unittest.TestCase):
    def test_the_second_user_fails_and_the_first_is_rolled_back(self) -> None:
        """The simulated engine has no real transaction, so the order of calls is checked: the first User is written, the
        second raises, then a rollback and no commit, and the error is raised again (as engine_unavailable, by the
        session)."""
        eng = engine()
        backend = backend_for(eng)
        backend.execute_step(TENANT, role_step(role("viewer", "customer")))
        listed = {ref: {"status": "active", "roleIds": ["viewer"]} for ref in ("m_aaaaaaaa", "m_bbbbbbbb")}
        calls: list[str] = []
        real_insert = SimulatedDocument.insert

        def insert(doc, *a, **k):
            if doc.doctype == "User":
                calls.append("insert " + str(doc.username))
                if len(calls) == 2:
                    raise RuntimeError("engine error on the second user")
            return real_insert(doc, *a, **k)

        with mock.patch.object(SimulatedDocument, "insert", insert), \
                mock.patch.object(eng.db, "rollback", lambda: calls.append("rollback")), \
                mock.patch.object(eng.db, "commit", lambda: calls.append("commit")):
            with self.assertRaises(FrappeBackendError) as err:
                backend.sync_members(TENANT, [{"memberRef": r} for r in listed], "delta", listed)
        self.assertEqual(err.exception.code, "engine_unavailable")
        self.assertIsInstance(err.exception.__cause__, RuntimeError, "the engine error is raised again, not swallowed")
        self.assertEqual(len(calls), 3, calls)
        self.assertEqual(calls[2], "rollback", calls)
        self.assertNotIn("commit", calls)


# ---------------------------------------------------------------- Eldon's change 3: the bench test's expectation
class TestRawFixtureRefusedInStepOrder(UndoSite):
    def test_the_raw_fixture_is_refused_on_exactly_these_in_this_order(self) -> None:
        """Offline twin of test_bpl_027_fixture_real_adapter test_01: the raw fixture (attachments kept), in plan order."""
        art = bpl027.compile_for_adapter(bpl027.load_fixture())
        self.adapter = make_frappe_adapter(simulated=True, test_hooks=False)
        res = self.adapter.call("provision_site", bpl027.ctx(), {
            "idempotencyKey": "idemp_bpl033_raw_fixture", "engineTarget": art["engineTarget"],
            "blueprintId": art["blueprint"]["id"], "siteClass": "sandbox", "countryPack": "sa"})
        self.assertTrue(res["ok"], res)
        raw = self.call("plan", {"artifact": art})
        self.assertEqual(raw["verdict"], "rejected")
        bad = [s for s in raw["steps"] if s["disposition"] != "ok" and s.get("reasonCode") == "unsupported_value_type"]
        seqs = {s["seq"]: s["pointer"] for s in art["steps"]}
        self.assertEqual([seqs[s["seq"]] for s in bad], bpl027.RAW_FIXTURE_REFUSED)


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
                               ("/entities/price_list", "unsupported_value_type"),  # Q-968 point 2
                               ("/entities/sales_quote", "unsupported_value_type"),
                               ("/entities/stock_transfer", "unsupported_value_type"),
                               ("/reports/stock_on_hand", "unsupported_value_type")])

if __name__ == "__main__":
    unittest.main()


class TestFieldsThatAreNotObjects(unittest.TestCase):
    def test_refused_at_readiness_and_execute_with_nothing_written(self) -> None:
        """Slice 3 (Low 5 of #917): readiness refused it before (its shape check), and so does the plan here; execute
        built the objects and dropped the rest."""
        for step in NOT_OBJECTS:
            with self.subTest(fields=step["params"]["definition"]["fields"]):
                eng = engine()
                before, types = written_state(eng), doctype_names(eng)
                with self.assertRaises(FrappeBackendError) as ready:
                    backend_for(eng).check_ready(TENANT, [step])
                with self.assertRaises(FrappeBackendError) as ran:
                    backend_for(eng).execute_step(TENANT, step)
                self.assertTrue(ready.exception.side_effect_free)
                self.assertEqual((ran.exception.code, ran.exception.details.get("reasonCode")),
                                 ("plan_rejected", "unsupported_value_type"))
                self.assertEqual((written_state(eng), doctype_names(eng)), (before, types))


class TestStockOnHandFixedInPlace(UndoSite):
    """BPL-033 slice 3: the trading template's `stock_on_hand` on a legacy site (the old code deployed it, with no entity,
    on Sales Order) is given its entity by a `report.upsert` in place, when the engine still holds it as the old code left
    it (read on the engine at plan and again right before the write). A later failure puts the old binding back: the
    record gets the definition it held (never the stored inverse's), the engine gets the report back on Sales Order with
    its columns and roles, enabled. The fix's rollback is refused at plan: it would deploy a report with no entity again.
    A site whose report already has an entity can never drop it."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)]])
        self.fix = full_step(1, "report.upsert", "/reports/stock_on_hand", report("customer"), 10)
        self.restore = full_step(2, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)

    def report_doc(self) -> dict:
        """The engine's whole report row: its type, state, columns (in `json`) and roles (who may read it)."""
        return copy.deepcopy(self.eng.current_site_db().rows["tabReport"]["stock_on_hand"])

    def test_the_fix_applies_on_the_engine(self) -> None:
        out = self.run_artifact(self.forward(self.fix, self.restore), "idemp_bpl033_s3_fix")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.report_row(), ("Customer", 0))

    def test_a_later_failure_puts_the_old_binding_back(self) -> None:
        before, view = self.report_doc(), engine_view(self.eng)
        self.assertEqual(before["ref_doctype"], "Sales Order")
        self.assert_compensated(self.forward(self.fix, self.restore), view)
        self.assertEqual(self.report_doc(), before, "type, columns and roles as they were")

    def test_compensation_uses_the_held_definition_not_the_stored_inverse(self) -> None:
        """A stored inverse that names Supplier is not followed: the report goes back on Sales Order as it was. (Since
        held point 2 such an inverse does not plan, since a rollback would change the report; switched off here to
        prove the compensation itself.)"""
        before, view = self.report_doc(), engine_view(self.eng)
        other = full_step(2, "report.upsert", "/reports/stock_on_hand", report("supplier"), 10)
        with mock.patch.object(ChangeEngineAdapter, "_refuse_loose_inverse", lambda *_a: None):
            self.assert_compensated(self.forward(self.fix, other), view)
        self.assertEqual(self.report_doc(), before)

    def test_a_stored_inverse_of_another_kind_still_puts_the_old_binding_back(self) -> None:
        """The undo is built from what the journal kept, not from the stored inverse (here a `report.disable`)."""
        before, view = self.report_doc(), engine_view(self.eng)
        other = full_step(2, "report.disable", "/reports/stock_on_hand", LEGACY_REPORT, 11)
        self.assert_compensated(self.forward(self.fix, other), view)
        self.assertEqual(self.report_doc(), before)

    def test_the_fix_is_recorded_with_the_old_reports_dates(self) -> None:
        """Fix round 2 (Eldon's change 1): the engine row holds `creation` and `modified` as datetimes; the fix applies and
        its audit row keeps the old report (on Sales Order) with those times as text. Before, the outcome could not be
        stored after the report was written: `recovery_required`, a held intent, no copy of the old report."""
        before = self.report_doc()
        self.assertEqual((type(before["creation"]), type(before["modified"])), (datetime, datetime))
        out = self.run_artifact(self.forward(self.fix, self.restore), "idemp_bpl033_s3_dates")
        self.assertEqual((out["status"], self.report_row()), ("applied", ("Customer", 0)), out)
        fix = [o for o in stored_outcomes(self.eng, "previous_report_data") if o["doctype"] == "Customer"]
        self.assertEqual([o["status"] for o in fix], ["APPLIED"])
        old = fix[0]["baseline_snapshot"]["previous_report_data"]
        self.assertEqual((old["ref_doctype"], old["roles"], old["json"]), ("Sales Order", before["roles"], before["json"]))
        self.assertEqual((old["creation"], old["modified"]), (str(before["creation"]), str(before["modified"])))

    def test_a_later_failure_is_recorded_with_the_dates_of_both_rows(self) -> None:
        """Fix round 2 (Eldon's change 1): a later failure ends `compensated`; the fix and its undo are both recorded as
        applied, each with the row it replaced (Sales Order, then Customer), times as text."""
        before, view = self.report_doc(), engine_view(self.eng)
        self.assert_compensated(self.forward(self.fix, self.restore), view)
        self.assertEqual(self.report_doc(), before)
        stored = stored_outcomes(self.eng, "previous_report_data")
        kept = sorted((o["status"], o["baseline_snapshot"]["previous_report_data"]["ref_doctype"]) for o in stored)
        self.assertEqual(kept, [("APPLIED", "Customer"), ("APPLIED", "Sales Order")])
        self.assertTrue(all(isinstance(o["baseline_snapshot"]["previous_report_data"]["modified"], str) for o in stored))

    def test_readers_a_person_changed_after_the_fix_hold_the_run(self) -> None:
        """Fix round 2 (Eldon's change 2): between the fix and a later failure a person replaces the report's readers.
        The way back compares the row with what the fix wrote, readers included, before it writes: the run is held
        (`recovery_required`), never `compensated`, and the report stays as the person left it."""
        real_take = self.adapter._take_fault
        seen: dict = {}

        def take(stage, step_seq=None, pc=None):
            if stage == "execute" and step_seq == 2:
                row = self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
                self.assertEqual(row["ref_doctype"], "Customer", "the fix ran")
                row["roles"] = [{"role": "System Manager"}]
                seen["row"] = copy.deepcopy(row)
                return {"stage": stage, "step_seq": step_seq, "pc": None, "comp": False}
            return real_take(stage, step_seq, pc)

        with mock.patch.object(self.adapter, "_take_fault", side_effect=take):
            out = self.run_artifact(self.forward(self.fix, self.restore), "idemp_bpl033_s3_readers")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)
        self.assertEqual(self.report_doc(), seen["row"], "left as the person left it")

    def test_its_rollback_is_refused_at_plan(self) -> None:
        fwd = self.forward(self.fix, self.restore)
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_s3_fix")["status"], "applied")
        self.assert_refused_at_plan(fwd, operation="rollback")
        self.assertEqual(self.report_row(), ("Customer", 0))

    def test_the_engine_row_is_compared_again_under_the_report_engines_locks(self) -> None:
        """Fix round 1 (M1): the plan, and the write's own first read, saw the report as the old code left it; a person
        changed its roles before the report engine read it under its locks (its Step 5 baseline, in the session that
        writes): refused there, before any intent or write, nothing deployed on Customer, the site ready."""
        held = copy.deepcopy(self.report_doc())
        self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]["roles"] = [{"role": "Accounts Manager"}]
        before, rows = self.report_doc(), self.deployment_rows()
        with mock.patch.object(FrappeRuntimeBackend, "_read_report", return_value=held):
            out = self.run_artifact(self.forward(self.fix, self.restore), "idemp_bpl033_s3_reread")
        self.assertNotEqual(out["status"], "applied", out)
        self.assertEqual(out["error"]["details"].get("reasonCode"), "protected_subject", out)
        self.assertEqual((self.report_doc(), self.deployment_rows(), self.site_state()), (before, rows, "ready"))

    def deployment_rows(self) -> dict:
        """Every deployment row the report engine keeps (its intent is written before the report)."""
        return copy.deepcopy(self.eng.current_site_db().rows.get("tabChange Engine Audit", {}))

    HAND_CHANGES = {
        "who may read it": lambda row: row.update(roles=[{"role": "Accounts Manager"}]),
        "a filter saved": lambda row: row.update(json=row["json"].replace('"filters": []',
                                                                         '"filters": [["Sales Order", "status", "=", "Draft", 0]]')),
        "the sort": lambda row: row.update(json=row["json"].replace('"DESC"', '"ASC"')),
        "a column taken away": lambda row: row.update(json=row["json"].replace('[["warehouse", "Sales Order"]]', "[]")),
        "the module": lambda row: row.update(module="Accounts"),
        "made standard": lambda row: row.update(is_standard="Yes"),
        "the report type": lambda row: row.update(report_type="Query Report"),
        "a total row": lambda row: row.update(add_total_row=1),
    }

    def test_a_report_a_person_changed_is_refused_and_left_alone(self) -> None:
        """Fix round 1 (M1): only a report that still is exactly what the old code wrote is moved in place; one a person
        changed is `protected_subject` at plan and at the write, and stays as the person left it."""
        for name, change in self.HAND_CHANGES.items():
            with self.subTest(name):
                self.setUp()
                change(self.eng.current_site_db().rows["tabReport"]["stock_on_hand"])
                before = self.report_doc()
                self.assert_refused_at_plan(self.forward(self.fix, self.restore), code="protected_subject")
                with self.assertRaises(FrappeBackendError) as err:
                    self.backend.execute_step(bpl027.TENANT, self.fix, legacy_report=LEGACY_REPORT)
                self.assertEqual((err.exception.details.get("reasonCode"), err.exception.side_effect_free),
                                 ("protected_subject", True))
                self.assertEqual(self.report_doc(), before)

    def test_a_changed_report_is_refused_before_the_new_type_is_made(self) -> None:
        """Fix round 1 (M1): the write compares the row before its first write too, so a fix naming a type the engine does
        not hold yet makes no type for a report a person changed: refused side-effect free, nothing made."""
        self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]["roles"] = [{"role": "Accounts Manager"}]
        before = engine_view(self.eng)
        self.assertNotIn("Widget", before["types"])
        widget_fix = full_step(1, "report.upsert", "/reports/stock_on_hand", report("widget"), 10)
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, widget_fix, legacy_report=LEGACY_REPORT)
        self.assertEqual((err.exception.details.get("reasonCode"), err.exception.side_effect_free), ("protected_subject", True))
        self.assertEqual(engine_view(self.eng), before)

    def test_a_type_made_before_the_locked_compare_refuses_is_reported(self) -> None:
        """The write's first read saw the old row, then the type of the fix was made, then the report engine's own read
        found a person's change: refused, and not side-effect free (a type was made), so the site is never called clean."""
        held = copy.deepcopy(self.report_doc())
        self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]["roles"] = [{"role": "Accounts Manager"}]
        widget_fix = full_step(1, "report.upsert", "/reports/stock_on_hand", report("widget"), 10)
        with mock.patch.object(FrappeRuntimeBackend, "_read_report", return_value=held), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, widget_fix, legacy_report=LEGACY_REPORT)
        self.assertEqual((err.exception.details.get("reasonCode"), err.exception.side_effect_free), ("protected_subject", False))
        self.assertIn("Widget", engine_view(self.eng)["types"])

    def test_the_old_codes_row_passes_the_compare(self) -> None:
        """Control: the row the old code deployed is what the compare expects (its columns, sort and roles)."""
        from change_engine.adapter.frappe_backend import legacy_report_refusal
        self.assertIsNone(legacy_report_refusal(self.report_doc(), LEGACY_REPORT))
        self.assertIsNone(self.backend.legacy_report_refusal(bpl027.TENANT, self.fix, LEGACY_REPORT))
        shuffled = {**self.report_doc(), "roles": list(reversed(self.report_doc()["roles"])) + self.report_doc()["roles"]}
        self.assertIsNone(legacy_report_refusal(shuffled, LEGACY_REPORT), "roles compare as a set")

    def test_a_failed_read_at_the_write_is_side_effect_free(self) -> None:
        """Fix round 1 (L1): the engine read at the write fails with nothing written: a side-effect-free
        `engine_unavailable`, so the site stays ready (never recovery_required) and the report is untouched."""
        before = self.report_doc()
        real_exists = self.eng.db.exists

        def exists(doctype, *args, **kwargs):
            if doctype == "Report":
                raise RuntimeError("the database went away")
            return real_exists(doctype, *args, **kwargs)

        with mock.patch.object(self.eng.db, "exists", side_effect=exists):
            with self.assertRaises(FrappeBackendError) as err:
                self.backend.execute_step(bpl027.TENANT, self.fix, legacy_report=LEGACY_REPORT)
            self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))
            with mock.patch.object(FrappeRuntimeBackend, "legacy_report_refusal", return_value=None):
                out = self.run_artifact(self.forward(self.fix, self.restore), "idemp_bpl033_s3_read_fails")
        # slice B: the readiness check now reads the report too (a person's change, before step 1), so the failed read
        # stops the apply there, before any step ran (it was `compensated` after step 1 before)
        self.assertEqual((out["status"], out["error"]["code"], self.site_state()), ("failed_clean", "engine_unavailable", "ready"))
        self.assertEqual(self.report_doc(), before)

    def test_a_read_that_fails_only_at_step_1_is_compensated(self) -> None:
        """#1115 L2: readiness reads fine; the read fails once step 1 runs: compensated, the site ready, nothing moved."""
        before, real_exists, real_step = self.report_doc(), self.eng.db.exists, self.backend.execute_step

        def exists(doctype, *args, **kwargs):
            if doctype == "Report":
                raise RuntimeError("the database went away")
            return real_exists(doctype, *args, **kwargs)

        def step(tenant, s, legacy_report=None):
            fix = s["seq"] == 1 and s["kind"] == "report.upsert" and legacy_report is not None  # the fix, not its undo
            with mock.patch.object(self.eng.db, "exists", side_effect=exists) if fix else contextlib.nullcontext():
                return real_step(tenant, s, legacy_report=legacy_report)

        with mock.patch.object(self.backend, "execute_step", side_effect=step):
            out = self.run_artifact(self.forward(self.fix, self.restore), "idemp_bpl033_s3_read_fails_at_1")
        self.assertEqual((out["status"], out["error"]["code"], self.site_state()), ("compensated", "engine_unavailable", "ready"))
        self.assertEqual(self.report_doc(), before)

    def test_a_report_with_an_entity_never_drops_it(self) -> None:
        """A new site: the report was deployed on Customer. A step that drops the entity is refused at plan, at the
        readiness check and on execute, and nothing moves to Sales Order."""
        UndoSite.setUp(self)  # a fresh site, built with today's code
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", report("customer"), 10)]], old_code=False)
        drop = full_step(1, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)
        restore = full_step(2, "report.upsert", "/reports/stock_on_hand", report("customer"), 10)
        self.assert_refused_at_plan(self.forward(drop, restore))
        before = engine_view(self.eng)
        for check in (self.backend.check_ready, lambda t, steps: self.backend.execute_step(t, steps[0])):
            with self.assertRaises(FrappeBackendError) as err:
                check(bpl027.TENANT, [drop])
            self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")
        self.assertEqual((engine_view(self.eng), self.report_row()), (before, ("Customer", 0)))


LEGACY_TWO = {**report(None), "visibleToRoles": ["viewer", "clerk"]}


class TestLegacyReportReadersCompared(UndoSite):
    """Fix round 2 (Eldon's change 3): the legacy report's readers compare in both directions. A legacy site whose report
    the old code showed to two roles: one taken away, or one added, by a person is `protected_subject`, left alone."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[full_step(3, "role.upsert", "/roles/clerk", role("clerk", "customer"), 7, impact="access"),
                           full_step(4, "report.upsert", "/reports/stock_on_hand", LEGACY_TWO, 10)]])
        self.fix = full_step(1, "report.upsert", "/reports/stock_on_hand",
                             {**report("customer"), "visibleToRoles": ["viewer", "clerk"]}, 10)
        self.restore = full_step(2, "report.upsert", "/reports/stock_on_hand", LEGACY_TWO, 10)

    def row(self) -> dict:
        return self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]

    def assert_left_alone(self) -> None:
        before = copy.deepcopy(self.row())
        self.assert_refused_at_plan(self.forward(self.fix, self.restore), code="protected_subject")
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, self.fix, legacy_report=LEGACY_TWO)
        self.assertEqual((err.exception.details.get("reasonCode"), err.exception.side_effect_free), ("protected_subject", True))
        self.assertEqual(self.row(), before)

    def test_the_old_codes_two_readers_pass(self) -> None:
        """Control: the row the old code wrote, two readers, passes."""
        from change_engine.adapter.frappe_backend import legacy_report_refusal
        self.assertEqual(len(self.row()["roles"]), 2)
        self.assertIsNone(legacy_report_refusal(copy.deepcopy(self.row()), LEGACY_TWO))

    def test_one_of_two_readers_taken_away_is_refused(self) -> None:
        self.row()["roles"] = self.row()["roles"][:1]
        self.assert_left_alone()

    def test_one_reader_added_is_refused(self) -> None:
        self.row()["roles"] = self.row()["roles"] + [{"role": "Accounts Manager"}]
        self.assert_left_alone()


FLOW = {"id": "customer_flow", "entity": "customer", "labels": LABELS,
        "states": [{"id": "draft", "labels": LABELS, "kind": "initial"}, {"id": "done", "labels": LABELS, "kind": "final"}],
        "transitions": [{"id": "finish", "from": "draft", "to": "done", "actionLabels": LABELS, "allowedRoles": ["viewer"]}]}
CUSTOMER_REPORT = {**report("customer"), "id": "customer_list"}


class TestUndoAfterALaterRefusal(UndoSite):
    """BPL-033 slice 3, the #402 cases: role, report and workflow steps applied, then a later step refused before it
    wrote anything. Each is undone on the engine, read back row by row (roles, reports with their roles and columns,
    workflows). An undo of something new disables it: the engine keeps the disabled row (by design, as for a field)."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add(CUSTOMER)]], old_code=False)

    def rows(self) -> dict:
        site = self.eng.current_site_db()
        return copy.deepcopy({t: site.rows.get(t, {}) for t in ("tabRole", "tabReport", "tabWorkflow")})

    def refused_after(self, step: dict, undo: dict) -> dict:
        """`step`, then a step refused before it wrote anything; the outcome."""
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.forward(step, undo), "idemp_bpl033_s3_402")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual([s["status"] for s in out["steps"]], ["compensated", "failed"], out)
        return out

    def held_first(self, step: dict) -> None:
        self.legacy_site_more([step])

    def legacy_site_more(self, steps: list) -> None:
        art = artifact(steps, target=self.revision + 1, base=revision(self.revision))
        self.assertEqual(self.run_artifact(art, f"idemp_bpl033_s3_402_held_{self.revision}")["status"], "applied")
        self.revision += 1

    def test_a_new_role_is_disabled_again(self) -> None:
        clerk = role("clerk", "customer")
        before = self.rows()
        self.refused_after(full_step(1, "role.upsert", "/roles/clerk", clerk, 7, impact="access"),
                           full_step(2, "role.disable", "/roles/clerk", clerk, 14, impact="access"))
        after = self.rows()
        self.assertEqual({k: v for k, v in after.items() if k != "tabRole"}, {k: v for k, v in before.items() if k != "tabRole"})
        new = set(after["tabRole"]) - set(before["tabRole"])
        self.assertTrue(new, "the role was made, then disabled")
        self.assertTrue(all(int(after["tabRole"][n].get("disabled") or 0) == 1 for n in new), after["tabRole"])
        self.assertEqual({n: r for n, r in after["tabRole"].items() if n not in new}, before["tabRole"])

    def test_a_new_report_is_disabled_again(self) -> None:
        before = self.rows()
        self.refused_after(full_step(1, "report.upsert", "/reports/customer_list", CUSTOMER_REPORT, 10),
                           full_step(2, "report.disable", "/reports/customer_list", CUSTOMER_REPORT, 11))
        after = self.rows()
        self.assertEqual(int(after["tabReport"]["customer_list"]["disabled"]), 1)
        self.assertEqual({**after, "tabReport": {n: r for n, r in after["tabReport"].items() if n != "customer_list"}}, before)

    def test_a_disabled_report_is_enabled_again_as_it_was(self) -> None:
        self.held_first(full_step(1, "report.upsert", "/reports/customer_list", CUSTOMER_REPORT, 10))
        before = self.rows()
        self.refused_after(full_step(1, "report.disable", "/reports/customer_list", CUSTOMER_REPORT, 11),
                           full_step(2, "report.upsert", "/reports/customer_list", CUSTOMER_REPORT, 10))
        self.assertEqual(self.rows(), before)

    def test_a_new_workflow_is_switched_off_again(self) -> None:
        before = self.rows()
        self.refused_after(full_step(1, "workflow.upsert", "/workflows/customer_flow", FLOW, 8),
                           full_step(2, "workflow.disable", "/workflows/customer_flow", FLOW, 13))
        after = self.rows()
        new = set(after["tabWorkflow"]) - set(before["tabWorkflow"])
        self.assertTrue(new, "the workflow was made, then switched off")
        self.assertTrue(all(int(after["tabWorkflow"][n].get("is_active") or 0) == 0 for n in new), after["tabWorkflow"])
        self.assertEqual({**after, "tabWorkflow": {n: r for n, r in after["tabWorkflow"].items() if n not in new}}, before)

    def test_a_switched_off_workflow_comes_back_as_it_was(self) -> None:
        self.held_first(full_step(1, "workflow.upsert", "/workflows/customer_flow", FLOW, 8))
        before = self.rows()
        self.refused_after(full_step(1, "workflow.disable", "/workflows/customer_flow", FLOW, 13),
                           full_step(2, "workflow.upsert", "/workflows/customer_flow", FLOW, 8))
        self.assertEqual(self.rows(), before)

    def test_a_changed_workflow_applies_and_is_recorded_with_the_old_ones_dates(self) -> None:
        """Fix round 2 (Eldon's change 1): a workflow step on a type that already has an active workflow keeps the old one
        in its audit row; with its times as datetimes that could not be stored after the write."""
        self.held_first(full_step(1, "workflow.upsert", "/workflows/customer_flow", FLOW, 8))
        held = self.rows()["tabWorkflow"]["customer_flow"]
        self.assertEqual((type(held["creation"]), type(held["modified"])), (datetime, datetime))
        changed = {**FLOW, "transitions": [{**FLOW["transitions"][0], "actionLabels": {"en": "Close", "ar": "Close"}}]}
        # held point 2: the plain inverse of this set-up takes the workflow away (a guard gone): switched off here
        with mock.patch.object(ChangeEngineAdapter, "_refuse_loose_inverse", lambda *_a: None):
            self.legacy_site_more([full_step(1, "workflow.upsert", "/workflows/customer_flow", changed, 8)])
        stored = [o for o in stored_outcomes(self.eng, "previous_workflow_data") if o["status"] == "APPLIED"]
        self.assertEqual(len(stored), 1, stored)
        old = stored[0]["baseline_snapshot"]["previous_workflow_data"]
        self.assertEqual((old["name"], old["modified"]), ("customer_flow", str(held["modified"])))

    def test_a_disabled_role_comes_back_as_it_was(self) -> None:
        clerk = role("clerk", "customer")
        self.held_first(full_step(1, "role.upsert", "/roles/clerk", clerk, 7, impact="access"))
        before = self.rows()
        self.refused_after(full_step(1, "role.disable", "/roles/clerk", clerk, 14, impact="access"),
                           full_step(2, "role.upsert", "/roles/clerk", clerk, 7, impact="access"))
        self.assertEqual(self.rows(), before)


OTHER_REP = {"doctype": "Report", "report_name": "other_rep", "ref_doctype": "Sales Order", "report_type": "Report Builder",
             "is_standard": "No", "module": "Accounts", "disabled": 0, "roles": [{"role": "Accounts Manager"}],
             "json": '{"columns": [["name", "Sales Order"]], "filters": []}'}


class TestOneReportPerStep(UndoSite):
    """Fix round 1 (H1 of the #953 review): the pointer's last part, `subject.id` and `definition.id` name one report (and
    one workflow, one role) at plan, at readiness and on execute (`definition_conflict`), so the engine proof, the write
    and the undo can never be about different reports. The probe: a hand-made `other_rep` next to the legacy report."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)]])
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            f.get_doc(copy.deepcopy(OTHER_REP)).insert(ignore_permissions=True)

    def mismatches(self, kind: str, definition: dict, root: str, own: str, phase: int) -> dict:
        def step(pointer_id: str, subject_id: str, defn_id: str) -> dict:
            out = full_step(1, kind, f"/{root}/{pointer_id}", {**definition, "id": defn_id}, phase)
            out["subject"]["id"] = subject_id
            return out
        return {"definition names another": step(own, own, "other_rep"),
                "subject names another": step(own, "other_rep", own),
                "pointer names another": step("other_rep", own, own)}

    def assert_conflict_everywhere(self, step: dict) -> None:
        site = self.eng.current_site_db()
        before = copy.deepcopy({t: site.rows.get(t, {}) for t in ("tabReport", "tabWorkflow", "tabRole", "tabHas Role")})
        plan = self.call("plan", {"artifact": artifact([step], base=revision(self.revision), target=self.revision + 1)})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]],
                         [("blocked", "definition_conflict")], plan)
        for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                      lambda: self.backend.execute_step(bpl027.TENANT, step)):
            with self.assertRaises(FrappeBackendError) as err:
                check()
            self.assertEqual((err.exception.details.get("reasonCode"), err.exception.side_effect_free),
                             ("definition_conflict", True))
        self.assertEqual(copy.deepcopy({t: site.rows.get(t, {}) for t in before}), before)

    def test_a_report_step_naming_two_reports_is_refused_everywhere(self) -> None:
        for kind, defn, phase in (("report.upsert", report("customer"), 10), ("report.disable", LEGACY_REPORT, 11)):
            for name, step in self.mismatches(kind, defn, "reports", "stock_on_hand", phase).items():
                with self.subTest(kind=kind, case=name):
                    self.assert_conflict_everywhere(step)

    def test_a_workflow_or_role_step_naming_two_is_refused_everywhere(self) -> None:
        """The same gap: `_deploy_workflow` wrote `definition.id`, the record and `workflow.disable` follow the pointer;
        `role.upsert` was checked on execute only, `role.disable` nowhere."""
        cases = [("workflow.upsert", FLOW, "workflows", "customer_flow", 8),
                 ("workflow.disable", FLOW, "workflows", "customer_flow", 13),
                 ("role.upsert", role("viewer", "customer"), "roles", "viewer", 7),
                 ("role.disable", role("viewer", "customer"), "roles", "viewer", 14)]
        for kind, defn, root, own, phase in cases:
            for name, step in self.mismatches(kind, defn, root, own, phase).items():
                with self.subTest(kind=kind, case=name):
                    self.assert_conflict_everywhere(step)

    def test_the_engine_read_follows_the_pointer(self) -> None:
        """The engine is read for the report the pointer names, never the definition's id (behind the check above)."""
        step = full_step(1, "report.upsert", "/reports/stock_on_hand", {**report("customer"), "id": "other_rep"}, 10)
        self.assertEqual(FrappeRuntimeBackend._step_report_id(step), "stock_on_hand")

    def test_an_entity_step_naming_two_entities_is_refused_at_plan(self) -> None:
        """The same gap on entity steps: the plan judged the pointer's entity; execute follows `subject.id`, and the record
        keeps an `entity.add` under its `definition.id`."""
        UndoSite.setUp(self)  # a fresh site whose record holds customer
        self.legacy_site([[entity_add(CUSTOMER)]], old_code=False)
        quarantine = full_step(1, "entity.quarantine", "/entities/customer", CUSTOMER, 16, impact="destructive")
        quarantine["subject"]["id"] = "supplier"
        add = full_step(1, "entity.add", "/entities/widget", {**WIDGET, "id": "gadget"}, 4, impact="data_shape",
                        ddl="additive")  # pointer and subject: widget
        for step, inverse_step in ((quarantine, entity_add(CUSTOMER, seq=1)), (add, entity_quarantine(WIDGET))):
            with self.subTest(step["kind"]):
                inverse = artifact([inverse_step], kind="inverse", base=revision(self.revision + 1), target=self.revision)
                plan = self.call("plan", {"artifact": artifact([step], base=revision(self.revision),
                                                               target=self.revision + 1, inverse=inverse)})
                self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]],
                                 [("blocked", "definition_conflict")], plan)

    def test_a_report_entity_that_is_a_list_is_refused_everywhere(self) -> None:
        """Fix round 1 (L3): the plan refused it; readiness and execute now give the same code, nothing written."""
        step = full_step(1, "report.upsert", "/reports/stock_on_hand", {**report("customer"), "entity": ["customer"]}, 10)
        before = engine_view(self.eng)
        plan = self.call("plan", {"artifact": artifact([step], base=revision(self.revision), target=self.revision + 1)})
        self.assertEqual([s.get("reasonCode") for s in plan["steps"]], ["unsupported_value_type"], plan)
        for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                      lambda: self.backend.execute_step(bpl027.TENANT, step)):
            with self.assertRaises(FrappeBackendError) as err:
                check()
            self.assertEqual((err.exception.details.get("reasonCode"), err.exception.side_effect_free),
                             ("unsupported_value_type", True))
        self.assertEqual(engine_view(self.eng), before)
