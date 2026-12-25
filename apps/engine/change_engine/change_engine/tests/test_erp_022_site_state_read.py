"""ERP-022: a tenant's saved site state that cannot be read is never taken for a new site.

`load_site_state` returns None only when the site does not exist (the engine's "this site does not exist" at init; on
the real engine only when the site's folder is not there either, test_erp_022_site_session.py) or holds no row; a missing table is made before the read. Any other failure (table check, read) is a retryable refusal, a
copy that cannot be parsed a refusal that is not retryable, and `provision_site` then writes nothing: no defaults, no
state copy, no operation-store row. Offline only (the simulated engine runtime, which cannot show a process staying on
the wrong site: test_erp_022_site_session.py does, with a fake that follows the engine). Synthetic data only.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from change_engine.adapter import ADAPTER_ID, make_frappe_adapter
from change_engine.adapter.frappe_backend import FrappeBackendError
from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})


def setUpModule():
    _ENV_PATCH.start()  # ERP-027: the offline DDL simulator is refused unless CHANGE_ENGINE_ENV is dev or test


def tearDownModule():
    _ENV_PATCH.stop()


TENANT = bpl027.TENANT
TARGET = {"adapter": ADAPTER_ID, "versionSet": "set-example"}
PROVISION = {"idempotencyKey": "idemp_erp022_prov", "engineTarget": TARGET, "blueprintId": "bp-offline",
             "siteClass": "sandbox", "countryPack": "sa"}


def _adapter(sim: SimulatedFrappeRuntime):
    return make_frappe_adapter(frappe_factory=lambda: sim, auto_create_sites=True, offline_ddl_simulator=True)


class TestSiteStateRead(unittest.TestCase):
    def setUp(self) -> None:
        # One engine runtime, two adapters: the second has an empty operation store, as after a store loss or on a
        # second control-plane host, so it must read the site's own state copy.
        self.sim = SimulatedFrappeRuntime()
        first = _adapter(self.sim)
        self.assertTrue(first.call("provision_site", bpl027.ctx(), PROVISION)["ok"])
        self.first, self.reader = first, first.frappe_backend
        self.copy = self.reader.load_site_state(TENANT)
        self.assertEqual(self.copy["blueprint_id"], "bp-offline")
        self.second = _adapter(self.sim)

    def _failing_sql(self, needle: str, bad_row: bool = False):
        real = self.sim.db.sql

        def sql(query, params=None, as_dict=False):
            if needle in query:
                if bad_row:
                    return [{**{k: v for k, v in zip(
                        ("tenant_id", "state", "site_class", "blueprint_id", "country_pack", "sync_version"),
                        (TENANT, "ready", "sandbox", "bp-offline", "sa", 0))},
                        "engine_target_json": "{not json", "applied_json": None, "applied_ids_json": "[]",
                        "history_json": "[]", "config_json": "{}", "retained_json": "{}", "write_token": None}]
                raise RuntimeError("Lost connection to the database server")
            return real(query, params, as_dict=as_dict) if as_dict else real(query, params)
        return mock.patch.object(self.sim.db, "sql", side_effect=sql)

    def _failures(self):
        # A failed connect is in test_erp_022_site_session.py (trace 3): on the simulator it leaves the runtime bound.
        yield "table check", self._failing_sql("CREATE TABLE IF NOT EXISTS"), ("engine_unavailable", True)
        yield "read", self._failing_sql("FROM `tabChange Engine Blueprint State`"), ("engine_unavailable", True)
        # a retry reads the same bytes: blocked until a person repairs the copy (#1047 review L2)
        yield "unreadable copy", self._failing_sql("FROM `tabChange Engine Blueprint State`", bad_row=True), \
            ("recovery_required", False)

    def test_a_failed_read_refuses_provision_and_writes_nothing(self) -> None:
        for name, failure, (code, retryable) in self._failures():
            with self.subTest(name):
                provisioned = mock.Mock(side_effect=AssertionError("defaults written over an existing site"))
                with failure, mock.patch.object(self.second.frappe_backend, "provision_tenant_site", provisioned):
                    with self.assertRaises(FrappeBackendError) as raised:
                        self.second.frappe_backend.load_site_state(TENANT)
                    self.assertEqual((raised.exception.code, raised.exception.side_effect_free), (code, True))
                    res = self.second.call("provision_site", bpl027.ctx(), PROVISION)
                provisioned.assert_not_called()
                self.assertFalse(res["ok"], res)
                self.assertEqual((res["error"]["code"], res["error"]["retryable"]), (code, retryable))
                self.assertNotIn("details", res["error"], "no engine detail in the response")
                self.assertIsNone(self.second.store.get_site(TENANT), "no operation-store row")
                self.assertEqual(self.reader.load_site_state(TENANT), self.copy, "state copy and its token unchanged")

    def test_after_the_read_heals_the_existing_site_is_found_not_made_again(self) -> None:
        with self._failing_sql("FROM `tabChange Engine Blueprint State`"):
            self.assertFalse(self.second.call("provision_site", bpl027.ctx(), PROVISION)["ok"])
        other = {**PROVISION, "idempotencyKey": "idemp_erp022_other", "blueprintId": "bp-other"}
        with mock.patch.object(self.second.frappe_backend, "provision_tenant_site") as provisioned:
            res = self.second.call("provision_site", bpl027.ctx(), other)
            self.assertEqual(res["error"]["code"], "site_exists_different_target", res)
            res = self.second.call("provision_site", bpl027.ctx(), {**PROVISION, "idempotencyKey": "idemp_erp022_again"})
        self.assertTrue(res["ok"], res)
        provisioned.assert_not_called()
        self.assertEqual(self.reader.load_site_state(TENANT), self.copy)

    def test_other_callers_refuse_too(self) -> None:
        with self._failing_sql("FROM `tabChange Engine Blueprint State`"):
            res = self.second.call("site_status", bpl027.ctx(), {})
            self.assertEqual((res["error"]["code"], res["error"]["retryable"]), ("engine_unavailable", True), res)
            # The recovery sweep's repair skips the write when the copy cannot be read (it used to write blind).
            with mock.patch.object(self.reader, "persist_site_state") as persisted:
                self.first._repair_state_copy(TENANT, rotate=True)
            persisted.assert_not_called()

    def test_a_site_that_does_not_exist_is_a_new_site_on_every_read(self) -> None:
        sim = SimulatedFrappeRuntime()
        adapter = _adapter(sim)
        self.assertIsNone(adapter.frappe_backend.load_site_state(TENANT))
        # The simulator stays on the missing site and meets it again at the first query; the engine is unbound after a
        # failed init and runs init again (test_erp_022_site_session.py, trace 1). Either way: still "does not exist".
        self.assertIsNone(adapter.frappe_backend.load_site_state(TENANT))
        self.assertEqual(adapter.call("site_status", bpl027.ctx(), {})["error"]["code"], "tenant_not_found")
        res = adapter.call("provision_site", bpl027.ctx(), PROVISION)
        self.assertTrue(res["ok"], res)
        self.assertEqual(adapter.frappe_backend.load_site_state(TENANT)["blueprint_id"], "bp-offline")

    def test_provision_never_writes_over_an_existing_copy(self) -> None:
        # The read said "new" although the copy exists (a site folder unreadable at that moment, #1047 review L1).
        with mock.patch.object(self.second.frappe_backend, "load_site_state", return_value=None), \
                mock.patch.object(self.sim.db, "set_value") as set_value:
            res = self.second.call("provision_site", bpl027.ctx(), {**PROVISION, "blueprintId": "bp-other"})
        set_value.assert_not_called()
        self.assertEqual((res["error"]["code"], res["error"]["retryable"]), ("engine_unavailable", True), res)
        self.assertIsNone(self.second.store.get_site(TENANT), "no operation-store row")
        self.assertEqual(self.reader.load_site_state(TENANT), self.copy, "state copy and its token unchanged")
        # A re-run whose state says the same as the copy (a fresh site, ERP-030's second run) goes on and keeps the copy.
        # Only the ERP-030 rule is applied again: no settings default is written over the site.
        same = {k: v for k, v in self.copy.items() if k not in ("tenant_id", "write_token")}
        with mock.patch.object(self.sim.db, "set_value") as set_value:
            self.second.frappe_backend.provision_tenant_site(TENANT, PROVISION, same)
        set_value.assert_not_called()
        self.assertEqual(self.reader.load_site_state(TENANT), self.copy)


    def test_a_provisioning_that_holds_the_site_lock_makes_the_second_wait_and_refuse(self) -> None:
        # #1052 L-e: two provisions of one tenant at once; the second finds the lock held and writes nothing.
        import hashlib
        sim = SimulatedFrappeRuntime()
        adapter = _adapter(sim)
        site = adapter.frappe_backend.site_resolver.resolve(TENANT)
        key = f"ce:provision:{hashlib.sha256(site.encode()).hexdigest()[:24]}"
        sim.ensure_site(site).locks.add(key)  # the first run holds it
        res = adapter.call("provision_site", bpl027.ctx(), PROVISION)
        self.assertEqual((res["error"]["code"], res["error"]["retryable"]), ("engine_unavailable", True), res)
        self.assertIsNone(adapter.store.get_site(TENANT))
        self.assertIsNone(adapter.frappe_backend.load_site_state(TENANT))
        sim.ensure_site(site).locks.discard(key)  # the first run ends: the next run goes on and releases the lock
        self.assertTrue(adapter.call("provision_site", bpl027.ctx(), PROVISION)["ok"])
        self.assertNotIn(key, sim.ensure_site(site).locks)


if __name__ == "__main__":
    unittest.main()
