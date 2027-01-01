"""BPL-050: inside the engine, on a machine that is not a dev or test machine, a workflow changes only through the adapter.

The direct workflow endpoints (deploy, also through the general change endpoint, and the revert of a workflow
deployment) refuse there before any workflow is written; `CHANGE_ENGINE_ENV` unset or unknown counts as production, and a
check that cannot be read refuses. On a dev or test machine, and outside the engine (no HTTP surface), they run as
before. The engine is faked here: a Frappe runtime with a signed-in administrator and a site.
"""
from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest import mock

from change_engine.adapter import store_api
from change_engine.api import endpoints
from change_engine.api.endpoints import FrappeDeploymentAdapter
from change_engine.guarded_apply import rollback_engine
from change_engine.guarded_apply.rollback_engine import execute_rollback
from change_engine.guarded_apply.workflow_engine import execute_workflow_deployment
from change_engine.tests import test_phase3_workflow

ENV = "CHANGE_ENGINE_ENV"


def _engine():
    """A Frappe runtime with a site and a signed-in administrator (roles from the session, never from the caller)."""
    return SimpleNamespace(local=SimpleNamespace(site="site1.localhost"), session=SimpleNamespace(user="admin@example.test"),
                           get_roles=lambda user: ["System Manager"])


def _workflow(doctype="Sales Order"):
    return test_phase3_workflow.TestPhase3WorkflowEngine("test_11_api_endpoints_and_proposal")._build_valid_2_stage_workflow(doctype).model_dump()


class _Base(unittest.TestCase):
    def setUp(self):
        FrappeDeploymentAdapter.reset_in_memory_state()
        self.db = FrappeDeploymentAdapter()  # in memory: it records what a call wrote
        self.addCleanup(FrappeDeploymentAdapter.reset_in_memory_state)

    def env(self, value):
        """`value` None: the variable unset (production)."""
        values = {k: v for k, v in os.environ.items() if k != ENV}
        if value is not None:
            values[ENV] = value
        return mock.patch.dict(os.environ, values, clear=True)


class TestTheDirectWorkflowDeployment(_Base):
    def deploy(self, dep="dep_wf_bpl050_a"):
        return endpoints.apply_workflow_change(doctype="Sales Order", deployment_id=dep, workflow_def=_workflow(),
                                               adapter=self.db, user_roles=["System Manager"])

    def test_inside_the_engine_on_a_production_machine_it_refuses_before_any_workflow_write(self):
        for value in (None, "", "production", "staging", "prod"):
            with self.subTest(env=value), self.env(value), mock.patch.object(endpoints, "frappe", _engine()):
                out = self.deploy()
                self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                                 ("REJECTED", "DIRECT_WORKFLOW_CLOSED", "adapter_only"), out)
                self.assertFalse(self.db.workflows, "nothing written")
                self.assertIsNone(self.db.get_existing_deployment_by_idempotency("site1.localhost", "dep_wf_bpl050_a"))

    def test_the_general_change_endpoint_routes_a_workflow_into_the_same_refusal(self):
        """That route builds its own engine adapter (the caller's is dropped); the site check is passed here, so the
        refusal shown is this one."""
        with self.env(None), mock.patch.object(endpoints, "frappe", _engine()), \
                mock.patch.object(endpoints, "_unmapped_site_refusal", lambda *_a, **_k: None):
            out = endpoints.apply_configuration_change(doctype="Sales Order", deployment_id="dep_wf_bpl050_b",
                                                       field_def={"fieldname": "workflow"}, intent="create_workflow",
                                                       workflow_def=_workflow(), adapter=self.db)
        self.assertEqual(out["disposition"], "DIRECT_WORKFLOW_CLOSED", out)
        self.assertFalse(self.db.workflows)

    def test_a_check_that_cannot_be_read_refuses(self):
        def broken(*_a, **_k):
            raise RuntimeError("unreadable")

        with self.env("test"), mock.patch.object(endpoints, "frappe", _engine()), \
                mock.patch.object(store_api, "is_production", broken):
            out = self.deploy()
        self.assertEqual(out["disposition"], "DIRECT_WORKFLOW_CLOSED", out)
        self.assertFalse(self.db.workflows)

    def test_a_caller_without_a_deployment_role_is_still_refused_first(self):
        engine = _engine()
        engine.get_roles = lambda user: ["Sales User"]
        with self.env(None), mock.patch.object(endpoints, "frappe", engine):
            out = self.deploy()
        self.assertEqual(out["disposition"], "UNAUTHORIZED_ROLE", out)

    def test_on_a_dev_or_test_machine_and_outside_the_engine_it_runs_as_before(self):
        for value in ("dev", "test", "development", " Test "):
            with self.subTest(env=value):
                FrappeDeploymentAdapter.reset_in_memory_state()
                self.db = FrappeDeploymentAdapter()
                with self.env(value), mock.patch.object(endpoints, "frappe", _engine()):
                    out = self.deploy()
                self.assertEqual(out["status"], "APPLIED", out)
        FrappeDeploymentAdapter.reset_in_memory_state()
        self.db = FrappeDeploymentAdapter()
        with self.env(None), mock.patch.object(endpoints, "frappe", None):
            self.assertEqual(self.deploy()["status"], "APPLIED")


class TestTheDirectWorkflowRevert(_Base):
    def deployed(self, dep="dep_wf_bpl050_r"):
        out = execute_workflow_deployment(db=self.db, deployment_id=dep, site_id="site1.localhost", doctype="Sales Order",
                                          workflow_def=_workflow(), user_roles=["System Manager"])
        self.assertTrue(out["success"], out)
        return dep

    def revert(self, dep):
        return execute_rollback(deployment_id=dep, caller_roles=["System Manager"], db=self.db, site_id="site1.localhost")

    def test_inside_the_engine_on_a_production_machine_the_revert_refuses_before_any_hold(self):
        dep = self.deployed()
        before = self.db.get_existing_deployment_by_idempotency("site1.localhost", dep)
        for value in (None, "staging"):
            with self.subTest(env=value), self.env(value), mock.patch.object(rollback_engine, "frappe", _engine()):
                out = self.revert(dep)
            self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                             ("REJECTED", "DIRECT_WORKFLOW_CLOSED", "direct_workflow_revert_closed"), out)
            self.assertEqual(self.db.get_active_workflow("Sales Order")["is_active"], 1, "still on")
            self.assertEqual(self.db.get_existing_deployment_by_idempotency("site1.localhost", dep), before, "no hold")

    def test_the_revert_refuses_too_when_the_record_is_read_as_the_durable_audit_table_keeps_it(self):
        """The durable table has no `deployment_type` column: its row is the audit columns plus the stored outcome's keys
        (`get_deployment_record`). The workflow is then known by the outcome's `workflow_name` and `baseline_snapshot`."""
        import json
        dep = self.deployed("dep_wf_bpl050_d")
        kept = self.db.get_deployment_record(dep)
        row = {k: kept.get(k) for k in endpoints._AUDIT_ROW_COLUMNS if k in kept}
        row["outcome_json"] = json.dumps(kept["outcome"], default=str)
        for k, v in json.loads(row["outcome_json"]).items():
            if row.get(k) is None:
                row[k] = v
        self.assertNotIn("deployment_type", row)
        self.assertNotIn("outcome", row)
        self.assertEqual(row["workflow_name"], kept["outcome"]["workflow_name"])
        before = self.db.get_existing_deployment_by_idempotency("site1.localhost", dep)
        with mock.patch.object(self.db, "get_deployment_record", lambda _id: dict(row)):
            for value in (None, "staging"):
                with self.subTest(env=value), self.env(value), mock.patch.object(rollback_engine, "frappe", _engine()):
                    out = self.revert(dep)
                self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                                 ("REJECTED", "DIRECT_WORKFLOW_CLOSED", "direct_workflow_revert_closed"), out)
        self.assertEqual(self.db.get_active_workflow("Sales Order")["is_active"], 1, "still on")
        self.assertEqual(self.db.get_existing_deployment_by_idempotency("site1.localhost", dep), before, "no hold")

    def test_on_a_test_machine_and_outside_the_engine_the_revert_runs_as_before(self):
        dep = self.deployed()
        with self.env("test"), mock.patch.object(rollback_engine, "frappe", _engine()):
            out = self.revert(dep)
        self.assertEqual((out["status"], out["disposition"]), ("ROLLED_BACK", "WORKFLOW_DEACTIVATED"), out)
        dep = self.deployed("dep_wf_bpl050_s")
        with self.env(None), mock.patch.object(rollback_engine, "frappe", None):
            self.assertEqual(self.revert(dep)["status"], "ROLLED_BACK")


if __name__ == "__main__":
    unittest.main()
