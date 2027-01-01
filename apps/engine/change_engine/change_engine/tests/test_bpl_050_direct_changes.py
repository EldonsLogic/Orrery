"""BPL-050: inside the engine, on a machine that is not a dev or test machine, the direct field and property endpoints
refuse, and so does the revert of a direct field or property deployment.

The direct field endpoint (`apply_configuration_change` with a field) and the direct property endpoint
(`apply_property_setter_change`, also reached through the general endpoint with a property) refuse there with
`DIRECT_CHANGE_CLOSED` before anything is written: no field, no property setter, no audit row. `CHANGE_ENGINE_ENV` unset or
unknown counts as production, and a check that cannot be read refuses. The role check (and, for a field, the zone
rules) still answer first. On a dev or test machine, and outside the engine (no HTTP surface), they run as before. The engine is faked here:
a Frappe runtime with a signed-in administrator and a site.

The revert endpoint refuses the undo of a direct field or property deployment there after the role and site checks and
before its hold (`DIRECT_CHANGE_CLOSED`, `direct_change_revert_closed`), with nothing written. A deployment the adapter
made and an unknown id answer as they did.
"""
from __future__ import annotations

import copy
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from change_engine.adapter import store_api
from change_engine.api import endpoints
from change_engine.api.endpoints import FrappeDeploymentAdapter
from change_engine.guarded_apply import rollback_engine
from change_engine.guarded_apply.report_engine import execute_report_deployment

ENV = "CHANGE_ENGINE_ENV"
PRODUCTION_NAMES = (None, "", "production", "staging", "prod")
TEST_NAMES = ("dev", "test", "development", " Test ")
FIELD = {"fieldname": "custom_bpl050_note", "fieldtype": "Data", "label": "Note"}


def _engine(roles=("System Manager",)):
    """A Frappe runtime with a site and a signed-in user (roles from the session, never from the caller)."""
    return SimpleNamespace(local=SimpleNamespace(site="site1.localhost"), session=SimpleNamespace(user="admin@example.test"),
                           get_roles=lambda user: list(roles))


class _Base(unittest.TestCase):
    def setUp(self):
        self.fresh()
        self.addCleanup(FrappeDeploymentAdapter.reset_in_memory_state)

    def fresh(self):
        FrappeDeploymentAdapter.reset_in_memory_state()
        self.db = FrappeDeploymentAdapter()  # in memory: it records what a call wrote

    def env(self, value):
        """`value` None: the variable unset (production)."""
        values = {k: v for k, v in os.environ.items() if k != ENV}
        if value is not None:
            values[ENV] = value
        return mock.patch.dict(os.environ, values, clear=True)

    def assert_closed(self, out):
        self.assertEqual((out["status"], out["success"], out["disposition"], out["reason_code"]),
                         ("REJECTED", False, "DIRECT_CHANGE_CLOSED", "adapter_only"), out)
        self.assertNotIn("frappe", str(out).lower())

    def assert_nothing_written(self):
        self.assertFalse(self.db.custom_fields, "no field written")
        self.assertFalse(self.db.property_setters, "no property setter written")
        self.assertFalse(self.db.audit_journal, "no audit row written")


class TestTheDirectFieldEndpoint(_Base):
    def add(self, dep="dep_bpl050_field", field=None, doctype="Customer", **kw):
        return endpoints.apply_configuration_change(doctype=doctype, deployment_id=dep, field_def=dict(field or FIELD),
                                                    adapter=self.db, user_roles=["System Manager"], **kw)

    def test_inside_the_engine_on_a_production_machine_it_refuses_before_any_write(self):
        for value in PRODUCTION_NAMES:
            with self.subTest(env=value), self.env(value), mock.patch.object(endpoints, "frappe", _engine()):
                self.assert_closed(self.add())
                self.assert_nothing_written()

    def test_a_proposal_with_the_field_refuses_the_same_way(self):
        proposal = {"intent": "add_custom_fields", "changes": [dict(FIELD)]}
        with self.env(None), mock.patch.object(endpoints, "frappe", _engine()):
            out = endpoints.apply_configuration_change(doctype="Customer", deployment_id="dep_bpl050_prop",
                                                       proposal=proposal, adapter=self.db)
        self.assert_closed(out)
        self.assert_nothing_written()

    def test_a_check_that_cannot_be_read_refuses(self):
        def broken(*_a, **_k):
            raise RuntimeError("unreadable")

        with self.env("test"), mock.patch.object(endpoints, "frappe", _engine()), \
                mock.patch.object(store_api, "is_production", broken):
            self.assert_closed(self.add())
        self.assert_nothing_written()

    def test_the_role_check_and_the_zone_rules_still_answer_first(self):
        with self.env(None), mock.patch.object(endpoints, "frappe", _engine(roles=("Sales User",))):
            self.assertEqual(self.add()["disposition"], "UNAUTHORIZED_ROLE")
        with self.env(None), mock.patch.object(endpoints, "frappe", _engine()):
            self.assertEqual(self.add(doctype="GL Entry")["disposition"], "ZONE_SAFETY_VIOLATION")
        self.assert_nothing_written()

    def test_on_a_dev_or_test_machine_and_outside_the_engine_it_runs_as_before(self):
        for value in TEST_NAMES:
            with self.subTest(env=value):
                self.fresh()
                with self.env(value), mock.patch.object(endpoints, "frappe", _engine()):
                    out = self.add()
                self.assertEqual(out["status"], "APPLIED", out)
        self.fresh()
        with self.env(None), mock.patch.object(endpoints, "frappe", None):
            self.assertEqual(self.add()["status"], "APPLIED")


class TestTheDirectPropertyEndpoint(_Base):
    def set(self, dep="dep_ps_bpl050", **kw):
        return endpoints.apply_property_setter_change(doctype="Sales Order", deployment_id=dep, fieldname="transaction_date",
                                                      property_name="label", value="Booking date", adapter=self.db,
                                                      user_roles=["System Manager"], **kw)

    def test_inside_the_engine_on_a_production_machine_it_refuses_before_any_write(self):
        for value in PRODUCTION_NAMES:
            with self.subTest(env=value), self.env(value), mock.patch.object(endpoints, "frappe", _engine()):
                self.assert_closed(self.set())
                self.assert_nothing_written()

    def test_the_general_endpoint_routes_a_property_change_into_the_same_refusal(self):
        for field_def, kw in (({"fieldname": "transaction_date", "property": "label", "value": "Booking date"}, {}),
                              ({"fieldname": "transaction_date"}, {"intent": "quarantine_custom_field"})):
            with self.subTest(intent=kw.get("intent", "set_property")), self.env(None), \
                    mock.patch.object(endpoints, "frappe", _engine()):
                out = endpoints.apply_configuration_change(doctype="Sales Order", deployment_id="dep_bpl050_route",
                                                           field_def=field_def, adapter=self.db, **kw)
                self.assert_closed(out)
                self.assert_nothing_written()

    def test_a_check_that_cannot_be_read_refuses(self):
        def broken(*_a, **_k):
            raise RuntimeError("unreadable")

        with self.env("dev"), mock.patch.object(endpoints, "frappe", _engine()), \
                mock.patch.object(store_api, "is_production", broken):
            self.assert_closed(self.set())
        self.assert_nothing_written()

    def test_a_caller_without_a_deployment_role_is_still_refused_first(self):
        with self.env(None), mock.patch.object(endpoints, "frappe", _engine(roles=("Sales User",))):
            self.assertEqual(self.set()["disposition"], "UNAUTHORIZED_ROLE")
        self.assert_nothing_written()

    def test_on_a_dev_or_test_machine_and_outside_the_engine_it_runs_as_before(self):
        for value in TEST_NAMES:
            with self.subTest(env=value):
                self.fresh()
                with self.env(value), mock.patch.object(endpoints, "frappe", _engine()):
                    out = self.set()
                self.assertEqual((out["status"], out["disposition"]), ("APPLIED", "PROPERTY_SETTER_APPLIED"), out)
        self.fresh()
        with self.env(None), mock.patch.object(endpoints, "frappe", None):
            self.assertEqual(self.set()["status"], "APPLIED")


class TestTheRevertOfADirectFieldOrPropertyDeployment(_Base):
    """The revert endpoint answers the same way for a direct field or property deployment: inside the engine, on a
    machine that is not a dev or test machine, it refuses after the role and site checks and before its hold
    (`DIRECT_CHANGE_CLOSED`, `direct_change_revert_closed`), with nothing written."""

    def deployed(self):
        """One direct field and one direct property deployment, made on a test machine."""
        with self.env("test"), mock.patch.object(endpoints, "frappe", _engine()):
            field = endpoints.apply_configuration_change(doctype="Customer", deployment_id="dep_bpl050_rf",
                                                         field_def=dict(FIELD), adapter=self.db,
                                                         user_roles=["System Manager"])
            prop = endpoints.apply_property_setter_change(doctype="Sales Order", deployment_id="dep_bpl050_rp",
                                                          fieldname="transaction_date", property_name="label",
                                                          value="Booking date", adapter=self.db,
                                                          user_roles=["System Manager"])
        self.assertEqual((field["status"], prop["status"]), ("APPLIED", "APPLIED"), (field, prop))
        return ("dep_bpl050_rf", "dep_bpl050_rp")

    def state(self):
        return copy.deepcopy((self.db.custom_fields, self.db.property_setters, self.db.audit_journal))

    def through_the_engine(self, dep, roles=("System Manager",)):
        return rollback_engine.execute_rollback(deployment_id=dep, caller_roles=list(roles), db=self.db,
                                                site_id="site1.localhost")

    def through_the_endpoint(self, dep, roles=("System Manager",)):
        with mock.patch.object(endpoints, "frappe", _engine(roles)):
            return endpoints.revert_configuration_change(deployment_id=dep, adapter=self.db)

    def assert_revert_closed(self, out):
        self.assertEqual((out["status"], out["success"], out["disposition"], out["reason_code"]),
                         ("REJECTED", False, "DIRECT_CHANGE_CLOSED", "direct_change_revert_closed"), out)
        self.assertNotIn("frappe", str(out).lower())

    def test_inside_the_engine_on_a_production_machine_the_revert_refuses_before_any_hold(self):
        deps = self.deployed()
        before = self.state()
        for revert in (self.through_the_engine, self.through_the_endpoint):
            for dep in deps:
                for value in PRODUCTION_NAMES:
                    with self.subTest(way=revert.__name__, dep=dep, env=value), self.env(value), \
                            mock.patch.object(rollback_engine, "frappe", _engine()):
                        self.assert_revert_closed(revert(dep))
                        self.assertEqual(self.state(), before, "nothing written, no hold")

    def test_a_check_that_cannot_be_read_refuses(self):
        def broken(*_a, **_k):
            raise RuntimeError("unreadable")

        deps = self.deployed()
        before = self.state()
        for dep in deps:
            with self.subTest(dep=dep), self.env("test"), mock.patch.object(rollback_engine, "frappe", _engine()), \
                    mock.patch.object(store_api, "is_production", broken):
                self.assert_revert_closed(self.through_the_engine(dep))
        self.assertEqual(self.state(), before)

    def test_a_caller_without_a_rollback_role_is_still_refused_first(self):
        deps = self.deployed()
        before = self.state()
        for dep in deps:
            with self.subTest(dep=dep), self.env(None), \
                    mock.patch.object(rollback_engine, "frappe", _engine(roles=("Sales User",))):
                self.assertEqual(self.through_the_engine(dep, roles=("Sales User",))["disposition"], "UNAUTHORIZED_ROLE")
        self.assertEqual(self.state(), before)

    def test_an_unknown_id_and_an_adapter_made_id_answer_as_before(self):
        self.deployed()
        for dep in ("dep_bpl050_none", "dep_cf_0123456789abcdef0123456789abcdef",
                    "dep_ps_0123456789abcdef0123456789abcdef"):
            with self.subTest(dep=dep), self.env(None), mock.patch.object(rollback_engine, "frappe", _engine()):
                self.assertEqual(self.through_the_engine(dep)["disposition"], "DEPLOYMENT_NOT_FOUND")
        for adapter_id in ("dep_cf_0123456789abcdef0123456789abcdef", "dep_ps_0123456789abcdef0123456789abcdef"):
            record = dict(self.db.audit_journal["dep_bpl050_rf" if "_cf_" in adapter_id else "dep_bpl050_rp"])
            self.db.audit_journal[adapter_id] = {**record, "deployment_id": adapter_id}
            before = self.state()
            with self.subTest(dep=adapter_id), self.env(None), mock.patch.object(rollback_engine, "frappe", _engine()):
                out = self.through_the_engine(adapter_id)
            self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "adapter_rollback_only"), out)
            self.assertEqual(self.state(), before)

    def test_on_a_test_machine_and_outside_the_engine_the_revert_runs_as_before(self):
        rf, rp = self.deployed()
        with self.env("test"), mock.patch.object(rollback_engine, "frappe", _engine()):
            self.assertEqual(self.through_the_engine(rf)["status"], "QUARANTINED")
            self.assertEqual(self.through_the_engine(rp)["status"], "ROLLED_BACK")
        self.fresh()
        rf, rp = self.deployed()
        with self.env(None), mock.patch.object(rollback_engine, "frappe", None):
            self.assertEqual(self.through_the_engine(rf)["status"], "QUARANTINED")
            self.assertEqual(self.through_the_engine(rp)["status"], "ROLLED_BACK")


class TestTheRevertOfAReportDeployment(_Base):
    def test_a_report_s_revert_answers_by_its_own_rules(self):
        """A direct report deployment goes back by the report revert's own checks."""
        definition = {"report_name": "bpl050_aging", "ref_doctype": "Sales Invoice", "columns": [{"fieldname": "name"}],
                      "roles": ["Accounts User"]}
        out = execute_report_deployment(self.db, "dep_bpl050_rep", "site1.localhost", "Sales Invoice", definition,
                                        user_roles=["System Manager"])
        self.assertEqual(out["status"], "APPLIED", out)
        with self.env(None), mock.patch.object(rollback_engine, "frappe", _engine()):
            rb = rollback_engine.execute_rollback(deployment_id="dep_bpl050_rep", caller_roles=["System Manager"],
                                                  db=self.db, site_id="site1.localhost")
        self.assertEqual(rb["status"], "ROLLED_BACK", rb)


if __name__ == "__main__":
    unittest.main()
