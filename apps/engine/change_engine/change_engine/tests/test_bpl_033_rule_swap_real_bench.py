"""BPL-033, card 52, on the pinned bench: a workflow that replaces the one active on its type goes on in the same commit.

Through `FrappeRuntimeBackend.execute_step` on the real site, with a second database connection that reads the active
workflows of the type after every commit of the step's session:
- the replacement (`workflow.upsert` of another id): every commit leaves exactly one active workflow on the type;
- a control: with the adapter's one commit taken out, the same check notices;
- a `workflow.disable` of the active one with the other live workflow given back (`workflow_fallback`): that one goes on
  in the commit in which the disabled one goes off;
- a switch that does not read back is rolled back: the old one stays the active one and the step fails closed;
- the engine's own lookup of the type's workflow (through its cache) gives the new one after the swap;
- through the adapter, a workflow made by hand on the type that the record does not hold is refused at plan.

Same skip and fail-closed rules as the CE-SEC-005 live suites (RealBenchTestCase, `CE_SEC_005_REAL_BENCH=1`). Synthetic
roles and workflows; everything made here is removed after, by its exact name.
"""
from __future__ import annotations

import unittest
from unittest import mock

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench

if frappe is not None:
    from change_engine.adapter import FrappeBackendError, FrappeRuntimeBackend, FrappeSiteResolver
    from change_engine.adapter.frappe_backend import _FieldDeploymentAdapter
    from change_engine.adapter.mapping import engine_role_name
    from change_engine.api.endpoints import FrappeDeploymentAdapter

DOCTYPE = "Customer"


class TestBpl033RuleSwapOnBench(_sec005_bench.RealBenchTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tag = cls._run_tag
        cls.tenant = cls._site_tenant_id(f"t_bpl033swap_{tag}")
        cls.backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={cls.tenant: cls._site}),
                                           sites_path=cls._sites_path)
        cls.role = f"bpl033swap_{tag}"
        cls.ids = [f"bpl033swap_{k}_{tag}" for k in ("old", "new")]
        cls.had_field = bool(frappe.db.exists("Custom Field", f"{DOCTYPE}-workflow_state"))
        cls.active_before = frappe.get_all("Workflow", filters={"document_type": DOCTYPE, "is_active": 1}, pluck="name")
        for name in cls.active_before:  # off for the class (a workflow the record does not hold is refused); put back after
            frappe.db.set_value("Workflow", name, "is_active", 0)
        frappe.clear_cache(doctype=DOCTYPE)
        frappe.db.commit()
        cls.held: list[str] = []  # deployment rows a refused switch left held, removed by name
        cls.by_hand: list[str] = []  # workflows a test makes by hand, removed by name
        cls.backend.execute_step(cls.tenant, {
            "seq": 1, "kind": "role.upsert", "pointer": f"/roles/{cls.role}", "subject": {"kind": "role", "id": cls.role},
            "params": {"definition": {"id": cls.role, "labels": {"en": cls.role, "ar": cls.role},
                                      "scope": {"type": "company"}, "permissions": []}}})
        frappe.set_user("Administrator")

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None and getattr(cls, "ids", None):
                frappe.set_user("Administrator")
                for name in [*cls.ids, *cls.by_hand]:
                    if frappe.db.exists("Workflow", name):
                        frappe.delete_doc("Workflow", name, ignore_permissions=True, force=True)
                for name in cls.active_before:  # a workflow the site had on before this class
                    frappe.db.set_value("Workflow", name, "is_active", 1)
                table = "tabChange Engine Audit"  # the deployment adapter's default audit table
                for dep_id in cls.held:
                    frappe.db.sql(f"DELETE FROM `{table}` WHERE deployment_id = %s", (dep_id,))
                cls.backend.execute_step(cls.tenant, {"seq": 1, "kind": "role.disable", "pointer": f"/roles/{cls.role}",
                                                      "subject": {"kind": "role", "id": cls.role}, "params": {}})
                frappe.set_user("Administrator")
                if frappe.db.exists("Role", engine_role_name(cls.role)):
                    frappe.delete_doc("Role", engine_role_name(cls.role), ignore_permissions=True, force=True)
                if not cls.had_field and frappe.db.exists("Custom Field", f"{DOCTYPE}-workflow_state"):
                    frappe.delete_doc("Custom Field", f"{DOCTYPE}-workflow_state", ignore_permissions=True, force=True)
                frappe.clear_cache(doctype=DOCTYPE)
                frappe.db.commit()
                cls._drop_site_state(cls.tenant)
        finally:
            super().tearDownClass()

    def flow(self, wid: str) -> dict:
        return {"id": wid, "entity": "customer", "labels": {"en": wid, "ar": wid},
                "states": [{"id": "draft", "labels": {"en": "d", "ar": "d"}, "kind": "initial"},
                           {"id": "done", "labels": {"en": "x", "ar": "x"}, "kind": "final"}],
                "transitions": [{"id": "finish", "from": "draft", "to": "done", "actionLabels": {"en": "Finish", "ar": "F"},
                                 "allowedRoles": [self.role]}]}

    def step(self, kind: str, wid: str, **kw) -> None:
        params = {"definition": self.flow(wid)} if kind == "workflow.upsert" else {}
        self.backend.execute_step(self.tenant, {"seq": 1, "kind": kind, "pointer": f"/workflows/{wid}",
                                                "subject": {"kind": "workflow", "id": wid}, "params": params}, **kw)
        frappe.set_user("Administrator")

    def watching(self):
        """After every commit, the active workflows of the type as a second connection reads them."""
        import pymysql

        conf = frappe.conf
        other = pymysql.connect(host=conf.get("db_host") or "localhost", port=int(conf.get("db_port") or 3306),
                                user=conf.get("db_user") or conf.db_name, password=conf.db_password,
                                database=conf.db_name, autocommit=True)
        self.addCleanup(other.close)
        seen: list[list[str]] = []
        db_class = type(frappe.local.db)
        real = db_class.commit

        def observed(db, *a, **kw):
            out = real(db, *a, **kw)
            with other.cursor() as cur:
                cur.execute("SELECT name FROM `tabWorkflow` WHERE document_type = %s AND is_active = 1", (DOCTYPE,))
                seen.append(sorted(r[0] for r in cur.fetchall()))
            return out

        return seen, mock.patch.object(db_class, "commit", observed)

    def active(self) -> list[str]:
        return sorted(frappe.get_all("Workflow", filters={"document_type": DOCTYPE, "is_active": 1}, pluck="name"))

    def test_1_the_replacement_and_its_way_back(self) -> None:
        from frappe.model.workflow import get_workflow_name  # the engine's own lookup, through its cache
        old, new = self.ids
        self.step("workflow.upsert", old)
        self.assertEqual(self.active(), [old])
        self.assertEqual(get_workflow_name(DOCTYPE), old)  # read once, so the engine's cache holds it
        seen, watch = self.watching()
        with watch:
            self.step("workflow.upsert", new)
        self.assertEqual(self.active(), [new])
        self.assertEqual(get_workflow_name(DOCTYPE), new, "the engine's own lookup after the swap (L3)")
        self.assertTrue(seen)
        self.assertEqual([s for s in seen if len(s) != 1], [], f"a commit with no or two workflows: {seen}")

        seen, watch = self.watching()
        with watch:
            self.step("workflow.disable", new, workflow_fallback=self.flow(old))
        self.assertEqual(self.active(), [old], "the old one written back as the new one goes off")
        self.assertEqual([s for s in seen if len(s) != 1], [], f"a commit with no or two workflows: {seen}")
        self.assertEqual(get_workflow_name(DOCTYPE), old, "the engine's own lookup after the way back")

    def test_2_the_one_commit_is_what_holds_it(self) -> None:
        old, new = self.ids
        self.step("workflow.upsert", old)
        seen, watch = self.watching()
        with watch, mock.patch.object(_FieldDeploymentAdapter, "set_workflow_active",
                                      FrappeDeploymentAdapter.set_workflow_active), \
                mock.patch.object(_FieldDeploymentAdapter, "apply_workflow", FrappeDeploymentAdapter.apply_workflow):
            self.step("workflow.upsert", new)
        self.assertIn([], seen, f"the control must be noticed: {seen}")
        self.step("workflow.upsert", old)  # back to the old one for the next case

    def test_3_a_switch_that_does_not_read_back_keeps_the_old_one(self) -> None:
        old, new = self.ids
        self.step("workflow.upsert", old)
        self.assertEqual(self.active(), [old])
        real_get_values, real_next = type(frappe.local.db).get_values, FrappeRuntimeBackend._next_id

        def wrong_after_the_switch(db, doctype, filters=None, fieldname="name", *a, **kw):
            rows = real_get_values(db, doctype, filters, fieldname, *a, **kw)
            if doctype == "Workflow" and isinstance(filters, dict) and filters.get("is_active") == 1 and kw.get("for_update") \
                    and new in [str(r[0]) for r in rows or []]:
                return []  # the locking read after the switch
            return rows

        def kept(backend, prefix):
            dep_id = real_next(backend, prefix)
            self.held.append(dep_id)
            return dep_id

        with mock.patch.object(type(frappe.local.db), "get_values", wrong_after_the_switch), \
                mock.patch.object(FrappeRuntimeBackend, "_next_id", kept), self.assertRaises(FrappeBackendError):
            self.step("workflow.upsert", new)
        self.assertEqual(self.active(), [old], "rolled back: the old one is still the active one")



class _Death(BaseException):
    """The worker process dies here (not an error any code catches)."""


class TestBpl033RuleSwapAdapterOnBench(TestBpl033RuleSwapOnBench):
    """The whole adapter on the real site: apply, rollback, a second apply, a fault at the second step, a crash between
    the two steps with the replay after it. Every commit of each run is read from a second connection."""

    def test_1_the_replacement_and_its_way_back(self) -> None:  # run by the class above; not repeated here
        pass

    test_2_the_one_commit_is_what_holds_it = test_3_a_switch_that_does_not_read_back_keeps_the_old_one = \
        test_1_the_replacement_and_its_way_back

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        import tempfile

        from change_engine.adapter import ADAPTER_ID, ChangeEngineAdapter
        cls.db_dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.db_dir.cleanup)
        cls.adapter = ChangeEngineAdapter(environment="test", frappe_backend=cls.backend, test_hooks=True,
                                          db_path=f"{cls.db_dir.name}/adapter.sqlite")
        cls._drop_site_state(cls.tenant)
        prov = cls.adapter.call("provision_site", _sec005_bench._adapter_ctx(cls.tenant, "c433_prov"), {
            "idempotencyKey": f"prov_c433_{cls._run_tag}", "engineTarget": {"adapter": ADAPTER_ID, "versionSet": "set-example"},
            "blueprintId": "bp-offline", "siteClass": "sandbox", "countryPack": "sa"})
        assert prov["ok"], prov
        cls.revision = 0

    def call(self, op: str, inp: dict, suffix: str) -> dict:
        res = self.adapter.call(op, _sec005_bench._adapter_ctx(self.tenant, suffix), inp)
        self.assertTrue(res["ok"], res)
        return res["result"]

    def art(self, steps: list, back: list | None) -> dict:
        from change_engine.tests.test_bpl_033_nothing_ignored import artifact, revision
        inv = artifact(back, kind="inverse", base=revision(self.revision + 1), target=self.revision) if back else None
        return artifact(steps, base=revision(self.revision) if self.revision else None, target=self.revision + 1,
                        inverse=inv)

    def apply(self, art: dict, key: str) -> dict:
        plan = self.call("plan", {"artifact": art}, key + "_plan")
        return self.call("apply", {"idempotencyKey": key, "artifact": art, "planToken": plan["planToken"],
                                   "approvals": {"changeApproved": "01J00000000000000000000010",
                                                 "gateApproved": "01J00000000000000000000011"}}, key)

    def rollback(self, art: dict, key: str) -> dict:
        return self.call("rollback", {"idempotencyKey": key, "forwardArtifact": art, "reason": "owner_request",
                                      "approvals": {"rollbackApproved": "01J00000000000000000000060",
                                                    "gateApproved": "01J00000000000000000000061"}}, key)

    def wf(self, seq: int, kind: str, wid: str) -> dict:
        from change_engine.tests.test_bpl_033_nothing_ignored import full_step
        return full_step(seq, kind, f"/workflows/{wid}", self.flow(wid), 8 if kind == "workflow.upsert" else 13)

    def one_each(self, seen: list) -> None:
        self.assertTrue(seen)
        self.assertEqual([s for s in seen if len(s) != 1], [], f"a commit with no or two workflows: {seen}")

    def test_4_apply_rollback_second_apply_fault_and_crash(self) -> None:
        import time

        from change_engine.tests.test_bpl_033_nothing_ignored import full_step
        old, new = self.ids
        role_step = full_step(1, "role.upsert", f"/roles/{self.role}", {
            "id": self.role, "labels": {"en": self.role, "ar": self.role}, "scope": {"type": "company"},
            "permissions": [{"entity": "customer", "actions": ["read"]}]}, 7, impact="access")
        first = self.art([role_step, self.wf(2, "workflow.upsert", old)], None)
        self.assertEqual(self.apply(first, f"c433_first_{self._run_tag}")["status"], "applied")
        self.revision += 1
        self.assertEqual(self.active(), [old])
        swap = self.art([self.wf(1, "workflow.upsert", new), self.wf(2, "workflow.disable", old)],
                        [self.wf(1, "workflow.upsert", old), self.wf(2, "workflow.disable", new)])

        for n, (run, want, active) in enumerate([
                (lambda: self.apply(swap, f"c433_swap_{self._run_tag}"), "applied", [new]),
                (lambda: self.rollback(swap, f"c433_rb_{self._run_tag}"), "applied", [old]),
                (lambda: self.apply(swap, f"c433_again_{self._run_tag}"), "applied", [new]),
                (lambda: self.rollback(swap, f"c433_rb2_{self._run_tag}"), "applied", [old])]):
            seen, watch = self.watching()
            with watch:
                out = run()
            self.assertEqual(out["status"], want, (n, out))
            self.assertEqual(self.active(), active, n)
            self.one_each(seen)

        self.adapter.fault("execute", step_seq=2)
        seen, watch = self.watching()
        with watch:
            out = self.apply(swap, f"c433_fault_{self._run_tag}")
        self.assertEqual(out["status"], "compensated", out)
        self.assertEqual(self.active(), [old])
        self.one_each(seen)

        # M1 of the first read: a workflow made by hand on the type, which the record does not hold, is never switched
        # off by a change: the plan refuses it and the hand-made one stays on.
        hand = f"bpl033swap_hand_{self._run_tag}"
        self.by_hand.append(hand)
        frappe.set_user("Administrator")
        doc = frappe.copy_doc(frappe.get_doc("Workflow", old))
        doc.workflow_name, doc.is_active = hand, 1
        doc.insert(ignore_permissions=True)
        frappe.db.commit()
        self.assertEqual(self.active(), [hand])
        plan = self.call("plan", {"artifact": swap}, "c437_hand_plan")
        self.assertEqual(plan["verdict"], "rejected", plan)
        self.assertIn("protected_subject", [s.get("reasonCode") for s in plan["steps"]], plan)
        self.assertEqual(self.active(), [hand], "the hand-made one is still on")
        frappe.delete_doc("Workflow", hand, ignore_permissions=True, force=True)
        frappe.db.set_value("Workflow", old, "is_active", 1)
        frappe.clear_cache(doctype=DOCTYPE)
        frappe.db.commit()
        self.assertEqual(self.active(), [old])

        # M1 of the second read: the engine's workflow of the name a step writes, under another letter case and off,
        # is found as the database compares names, and its stored name is not the step's: the plan refuses it.
        third = f"bpl033swap_third_{self._run_tag}"
        spelled = "B" + third[1:]
        self.by_hand.append(spelled)
        doc = frappe.copy_doc(frappe.get_doc("Workflow", old))
        doc.workflow_name, doc.is_active = spelled, 0
        doc.insert(ignore_permissions=True)
        frappe.db.commit()
        self.assertEqual(frappe.db.get_value("Workflow", third, "name"), spelled, "the engine finds it in any letter case")
        other = self.art([self.wf(1, "workflow.upsert", third), self.wf(2, "workflow.disable", old)],
                         [self.wf(1, "workflow.upsert", old), self.wf(2, "workflow.disable", third)])
        plan = self.call("plan", {"artifact": other}, "c443_case_plan")
        self.assertEqual(plan["verdict"], "rejected", plan)
        self.assertIn("protected_subject", [s.get("reasonCode") for s in plan["steps"]], plan)
        frappe.delete_doc("Workflow", spelled, ignore_permissions=True, force=True)
        frappe.db.commit()
        self.assertEqual(self.active(), [old])

        real = FrappeRuntimeBackend.execute_step

        def dies_at_step_2(backend, tenant, step, **kw):
            if step.get("seq") == 2:
                raise _Death()
            return real(backend, tenant, step, **kw)

        plan = self.call("plan", {"artifact": swap}, "c433_crash_plan")
        inp = {"idempotencyKey": f"c433_crash_{self._run_tag}", "artifact": swap, "planToken": plan["planToken"],
               "approvals": {"changeApproved": "01J00000000000000000000010", "gateApproved": "01J00000000000000000000011"}}
        seen, watch = self.watching()
        with watch, mock.patch.object(FrappeRuntimeBackend, "execute_step", dies_at_step_2), self.assertRaises(_Death):
            self.adapter.call("apply", _sec005_bench._adapter_ctx(self.tenant, "c433_crash"), inp)
        frappe.set_user("Administrator")
        self.assertEqual(self.active(), [new], "after the crash the new one guards the type")
        self.one_each(seen)
        self.adapter.store.clock = lambda: time.time() + 10_000_000
        self.adapter.recover_interrupted()
        replay = self.adapter.call("apply", _sec005_bench._adapter_ctx(self.tenant, "c433_replay"), inp)["result"]
        self.assertEqual(replay["status"], "recovery_required", replay)
        self.assertEqual(self.active(), [new])


if __name__ == "__main__":
    unittest.main()
