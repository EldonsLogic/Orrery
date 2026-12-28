"""ERP-022: a tenant's saved site state that cannot be read is never taken for a new site.

`load_site_state` returns None only when the site does not exist (the engine's "this site does not exist" at init; on
the real engine only when the site's folder is not there either, test_erp_022_site_session.py) or holds no row; a missing table is made before the read. Any other failure (table check, read) is a retryable refusal, a
copy that cannot be parsed a refusal that is not retryable, and `provision_site` then writes nothing: no defaults, no
state copy, no operation-store row. Offline only (the simulated engine runtime, which cannot show a process staying on
the wrong site: test_erp_022_site_session.py does, with a fake that follows the engine). Synthetic data only.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

from change_engine.adapter import ADAPTER_ID, make_frappe_adapter
from change_engine.adapter.engine import AUTHZ, SERVICES, SITE_STATES, AdapterError
from change_engine.adapter.frappe_backend import FrappeBackendError
from change_engine.adapter.storage import SiteRecord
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


# ----------------------------------------------------------------------------------------------- #1047 security read
STATE_TABLE = "tabChange Engine Blueprint State"
REVISION = {"hash": "sha256:" + "a" * 64, "revision": 2}
APPLIED = {"artifactId": "art_erp022_one", "revision": REVISION}
REV_TEXT = '{"hash": "sha256:x", "revision": 1}'

# Columns of the row the real writer stored, changed to values `persist_site_state` never writes. SQL NULL in
# applied_json ("nothing applied yet") is the one NULL that is good; NOT NULL columns cannot hold one. A bad `applied`
# sits on top of a history that ends with it, and a bad history entry before a good last one, so each rule is met alone.
GOOD = json.dumps(APPLIED)
BAD_APPLIED = [
    "[]", "{}", '{"artifactId": "art_x"}', '{"revision": %s}' % REV_TEXT, '{"artifactId": "", "revision": %s}' % REV_TEXT,
    '{"artifactId": "art_x", "revision": {}}', '{"artifactId": "art_x", "revision": {"revision": 1}}',
    '{"artifactId": "art_x", "revision": {"hash": "", "revision": 1}}', '{"artifactId": "art_x", "revision": {"hash": "sha256:x"}}',
    '{"artifactId": "art_x", "revision": {"hash": "sha256:x", "revision": "1"}}',
    '{"artifactId": "art_x", "revision": {"hash": "sha256:x", "revision": 0}}',
    '{"artifactId": "art_x", "revision": {"hash": "sha256:x", "revision": 0.0}}',
    '{"artifactId": "art_x", "revision": {"hash": "sha256:x", "revision": 1.5}}',
    '{"artifactId": "art_x", "revision": {"hash": "sha256:x", "revision": NaN}}',
    '{"artifactId": "art_x", "revision": {"hash": "sha256:x", "revision": Infinity}}',
    '{"artifactId": "art_x", "revision": {"hash": "sha256:x", "revision": true}}',
]
SECTIONS = ("settings", "components", "locations", "entities", "roles", "workflows", "approvals", "reports")
CONFIG = SiteRecord(TENANT, PROVISION).config  # what the writer stores for a new site
IDS = json.dumps(["art_erp022_one", "art_erp022_two", "art_x"])  # every id the history entries below name
ENTITY = {"id": "customer", "label": "Customer", "fields": [{"id": "tax_id", "label": "Tax id", "type": "string"}]}
HELD = {"state": "quarantined", "definition": {"id": "x"}, "index": 0}  # held at /entities/x: its key is the last segment
OPTION = {"value": "a", "labels": {"en": "A"}}


def _with(**sections) -> dict:
    return {"config_json": json.dumps({**CONFIG, **sections})}


def _entry(entry: dict) -> dict:
    return {"applied_json": json.dumps(entry), "history_json": json.dumps([entry]), "applied_ids_json": IDS}


# #1047 round 3 (review High 2, Medium a; #1100 5.6.5): what is inside the parts is checked, not only that they exist.
DAMAGED_CONTENT = [
    # a key this release does not know, in a part whose keys the adapter sets
    {"engine_target_json": json.dumps({**TARGET, "engineId": "x"})},
    _entry({**APPLIED, "note": "x"}), _entry({**APPLIED, "revision": {**REVISION, "signature": None}}),
    _with(payroll=[]), _with(**{"_typeChangedPointersV2": []}),
    {"retained_json": json.dumps({"/entities/x": {**HELD, "reason": "x"}})},
    # sections of the wrong kind, or null
    {"config_json": json.dumps(dict.fromkeys(SECTIONS))}, *(_with(**{k: None}) for k in SECTIONS),
    _with(settings=[]), _with(settings={"payroll": {}}), _with(settings={"company": []}), _with(settings={"company": None}),
    _with(roles={}), _with(entities=["customer"]), _with(entities=[None]),
    # elements without the key the adapter finds them by, and child lists the adapter walks that hold junk
    _with(roles=[{}]), _with(roles=[{"label": "no key"}]),
    *(_with(**{sec: [{"id": "p", child: junk}]}) for sec, child in (("entities", "fields"), ("entities", "relations"),
                                                                     ("workflows", "states"), ("workflows", "transitions"))
      for junk in ("x", {}, ["x"], [None], [{}], [{"label": "no key"}])),
    *(_with(entities=[{**ENTITY, "fields": [{"id": "f", "type": "select", "options": junk}]}])
      for junk in ({}, 3, None, ["a"], [None], [{}], [{"id": "a"}], [{"value": 1}])),
    _with(_typeChangedPointers="/x"), _with(_typeChangedPointers=[1]), _with(_typeChangedPointers=[""]),
    _with(_typeChangedPointers=None),
    # junk in retained
    {"retained_json": '{"/x": 1}'}, {"retained_json": '{"/x": null}'}, {"retained_json": '{"/x": {}}'},
    {"retained_json": json.dumps({"x": HELD})}, {"retained_json": json.dumps({"": HELD})},
    {"retained_json": json.dumps({"/x": HELD})},  # a pointer with no list
    {"retained_json": json.dumps({"/entities/y": HELD})},  # an element held under another element's key
    {"retained_json": json.dumps({"/entities/x": {**HELD, "definition": {}}})},
    {"retained_json": json.dumps({"/entities/x": {**HELD, "definition": {"id": "x", "fields": "x"}}})},
    {"retained_json": json.dumps({"/entities/e/fields/f/options/a": {**HELD, "definition": {"id": "a"}}})},
    *({"retained_json": json.dumps({"/entities/x": {**HELD, **bad}})} for bad in (
        {"state": "deleted"}, {"state": None}, {"definition": None}, {"definition": []}, {"definition": "x"},
        {"index": -1}, {"index": True}, {"index": "0"}, {"index": 1.0}, {"index": None})),
    *({"retained_json": json.dumps({"/entities/x": {k: v for k, v in HELD.items() if k != gone}})} for gone in HELD),
    # parts that contradict each other: an id the applied list never got, written twice
    {"applied_json": GOOD, "history_json": f"[{GOOD}]"},
    {"applied_json": GOOD, "history_json": "[%s, %s]" % (json.dumps({**APPLIED, "artifactId": "art_erp022_two"}), GOOD),
     "applied_ids_json": '["art_erp022_one"]'},
    {"applied_ids_json": '["art_x", "art_x"]'},
]
DAMAGED = [
    {"state": "unknown_state"}, {"state": ""}, {"site_class": "staging"}, {"site_class": ""},
    {"engine_target_json": "[]"}, {"engine_target_json": "null"}, {"engine_target_json": '"x"'},
    {"engine_target_json": '{"versionSet": "set-example"}'},
    {"engine_target_json": '{"adapter": "other_engine", "versionSet": "set-example"}'},
    {"engine_target_json": '{"adapter": "change_engine"}'},
    {"engine_target_json": '{"adapter": "change_engine", "versionSet": ""}'},
    {"applied_json": ""}, {"applied_json": "null"},
    *({"applied_json": bad, "history_json": f"[{bad}]", "applied_ids_json": '["art_x"]'} for bad in BAD_APPLIED),
    {"history_json": "null"}, {"history_json": "{}"},
    *({"history_json": f"[{bad}, {GOOD}]", "applied_json": GOOD, "applied_ids_json": IDS}
      for bad in ["1", '{"op": "x"}'] + BAD_APPLIED),
    # applied is the last history entry, and nothing applied means an empty history
    {"history_json": f"[{GOOD}]", "applied_ids_json": IDS}, {"applied_json": GOOD, "applied_ids_json": IDS},
    {"applied_json": GOOD, "history_json": "[%s]" % json.dumps({**APPLIED, "artifactId": "art_erp022_two"}),
     "applied_ids_json": IDS},
    {"applied_ids_json": "null"}, {"applied_ids_json": '"art_x"'}, {"applied_ids_json": '{"art_x": 1}'},
    {"applied_ids_json": "[1]"}, {"applied_ids_json": '[""]'},
    {"config_json": "null"}, {"config_json": "[]"}, {"config_json": "{}"}, {"config_json": json.dumps(list(SECTIONS))},
    *({"config_json": json.dumps({k: v for k, v in CONFIG.items() if k != gone})} for gone in SECTIONS),
    {"retained_json": "null"}, {"retained_json": '"x"'},
    {"blueprint_id": ""}, {"blueprint_id": None}, {"country_pack": ""},
    {"tenant_id": "t_other"}, {"tenant_id": TENANT.upper()},
    {"sync_version": -1}, {"sync_version": "3"}, {"sync_version": 1.5}, {"sync_version": True},
    *DAMAGED_CONTENT,
]


class TestDamagedCopyShapes(unittest.TestCase):
    """ERP-022 (#1047 security read, gap 2): a copy that parses but says what the adapter never writes is damaged too."""

    def setUp(self) -> None:
        self.sim = SimulatedFrappeRuntime()
        self.first = _adapter(self.sim)
        self.assertTrue(self.first.call("provision_site", bpl027.ctx(), PROVISION)["ok"])
        self.backend = self.first.frappe_backend
        site = self.backend.site_resolver.resolve(TENANT)
        self.table = self.sim.ensure_site(site).rows[STATE_TABLE]
        self.row = dict(self.table[TENANT])  # as the real writer stored it

    def test_every_damaged_shape_is_refused_and_never_hydrated(self) -> None:
        for change in DAMAGED:
            with self.subTest(change=change):
                self.table[TENANT] = {**self.row, **change}
                with self.assertRaises(FrappeBackendError) as raised:
                    self.backend.load_site_state(TENANT)
                err = raised.exception
                self.assertEqual((err.code, err.stage, err.side_effect_free), ("recovery_required", "acquire", True))
                second = _adapter(self.sim)  # an empty operation store: only the copy could say what the site is
                with mock.patch.object(second.frappe_backend, "provision_tenant_site") as provisioned:
                    for op, inp in (("site_status", {}), ("provision_site", PROVISION)):
                        res = second.call(op, bpl027.ctx(), inp)
                        self.assertEqual((res["error"]["code"], res["error"]["retryable"]),
                                         ("recovery_required", False), (op, res))
                provisioned.assert_not_called()
                self.assertIsNone(second.store.get_site(TENANT), "a damaged copy is never saved to the store")
                self.assertEqual(self.table[TENANT], {**self.row, **change}, "the copy is left as it is")

    def test_copies_the_real_writer_makes_read_back_unchanged(self) -> None:
        base = {k: v for k, v in self.backend.load_site_state(TENANT).items() if k != "tenant_id"}
        good = [
            ("as provisioned", {}),
            ("legacy adapter id", {"engine_target": {"adapter": "frappe", "versionSet": "set-example"}}),
            ("after an apply", {"applied": APPLIED, "history": [APPLIED], "applied_ids": {"art_erp022_one"},
                                "sync_version": 3, "write_token": "cp_example"}),
            ("after a rollback to nothing", {"applied": None, "history": [], "applied_ids": {"art_erp022_one"}}),
            ("held for a person", {"state": "recovery_required", "applied": APPLIED, "history": [APPLIED],
                                   "applied_ids": {"art_erp022_one"}, "retained": {"/entities/x": HELD}}),
            ("production", {"site_class": "production", "config": {**base["config"], "_typeChangedPointers": ["/x"]}}),
            ("revision written as 1.0", {"applied": {**APPLIED, "revision": {**REVISION, "revision": 1.0}},
                                         "history": [{**APPLIED, "revision": {**REVISION, "revision": 1.0}}],
                                         "applied_ids": {"art_erp022_one"}}),
            ("a filled config", {"config": {**base["config"], "settings": {"company": {"name": "Example"}, "i18n": {}},
                                            "entities": [{**ENTITY, "relations": [], "fields": [
                                                *ENTITY["fields"], {"id": "kind", "type": "select", "options": [OPTION]},
                                                {"id": "legacy", "type": "select", "options": "a\nb"}]}],
                                            "workflows": [{"id": "wf", "states": [{"id": "draft"}], "transitions": []}],
                                            "roles": [{"id": "clerk"}]},
                                 "retained": {"/entities/customer/fields/old": {**HELD, "state": "disabled", "index": 3,
                                                                                "definition": {"id": "old"}},
                                              "/entities/customer/fields/kind/options/b": {**HELD, "definition": {
                                                  "value": "b", "labels": {"en": "B"}}}}}),
            ("older ids kept after a rollback", {"applied": APPLIED, "history": [APPLIED],
                                                 "applied_ids": {"art_erp022_one", "art_erp022_two"}}),
        ] + [(f"state {state}", {"state": state}) for state in sorted(SITE_STATES)]
        for name, change in good:
            with self.subTest(name):
                snap = {**base, **change}
                self.assertTrue(self.backend.persist_site_state(TENANT, snap))
                self.assertEqual(self.backend.load_site_state(TENANT), {**snap, "tenant_id": TENANT})
                res = _adapter(self.sim).call("site_status", bpl027.ctx(), {})  # an empty store: hydrated from the copy
                self.assertTrue(res["ok"], res)
        # a copy from before the token column existed: the column is added with NULL
        self.table[TENANT] = {**self.row, "write_token": None}
        self.assertIsNone(self.backend.load_site_state(TENANT)["write_token"])

    def test_the_state_list_is_the_contract_list(self) -> None:
        from pathlib import Path
        schema = Path(__file__).resolve().parents[5] / "contracts" / "engine-adapter" / "common.schema.json"
        if not schema.is_file():
            self.skipTest("contracts folder not in this checkout")
        states = json.loads(schema.read_text())["$defs"]["siteStatus"]["properties"]["state"]["enum"]
        self.assertEqual(SITE_STATES, set(states) - {"absent"})

    def test_a_blueprint_revision_written_as_1_0_compiles_applies_and_reads_back(self) -> None:
        # The schema's "integer" takes 1.0; the compiler copies it into the target, the apply stores it (#1047 round 2).
        from change_engine.tests import test_bpl_008_blueprint_rollback as bpl008
        for p in (bpl008.SERVICES_BP_DIR, bpl008.SERVICES_BP_DIR / "diff"):
            if str(p) not in sys.path:
                sys.path.insert(0, str(p))
        from compiler import compile_blueprint  # type: ignore[import-not-found]
        from registry import Registry  # type: ignore[import-not-found]
        bp = json.loads((bpl008.SERVICES_BP_DIR / "fixtures" / "trading-distribution.blueprint.json").read_text("utf-8"))
        for ent in bp["entities"]:
            for fld in ent["fields"]:
                if fld["type"] == "attachment":
                    fld["type"] = "string"
        bp = bpl027.without_unbuilt(bpl027.without_unenforceable_constraints(bp))
        bp["meta"]["revision"] = 1.0
        reg = Registry.from_manifests([json.loads(p.read_text("utf-8"))
                                       for p in sorted((bpl008.SERVICES_BP_DIR / "fixtures" / "registry").glob("*.json"))])
        mapping = json.loads((bpl008.EXAMPLES_DIR / "engine-mapping-golden-path.json").read_text("utf-8"))
        res = compile_blueprint(bp, reg, mapping, environment="sandbox")
        self.assertTrue(res.ok, [str(e) for e in res.errors])
        art = dict(res.artifact, engineTarget={"adapter": ADAPTER_ID, "versionSet": "set-example"})
        art = bpl008._seal(art)
        self.assertIsInstance(art["blueprint"]["target"]["revision"], float)
        sim = SimulatedFrappeRuntime()
        adapter = _adapter(sim)
        tenant = "t_compile"
        self.assertTrue(adapter.call("provision_site", bpl008._ctx(tenant), {
            "idempotencyKey": "idemp_erp022_rev10", "engineTarget": art["engineTarget"],
            "blueprintId": art["blueprint"]["id"], "siteClass": "sandbox", "countryPack": "sa"})["ok"])
        self.assertEqual(bpl008._apply(adapter, tenant, art, "erp022_rev10")["result"]["status"], "applied")
        copy_read = adapter.frappe_backend.load_site_state(tenant)
        self.assertEqual(copy_read["applied"]["revision"]["revision"], 1)
        res = _adapter(sim).call("site_status", bpl008._ctx(tenant), {})  # an empty store: read from the copy
        self.assertTrue(res["ok"], res)

    def test_a_sync_version_given_as_2_0_is_stored_as_a_whole_number(self) -> None:
        res = self.first.call("sync_members", {**bpl027.ctx(), "caller": {"service": "control_plane", "onBehalfOf": {
            "kind": "system", "id": "sys"}}}, {"idempotencyKey": "idemp_erp022_sync20", "mode": "delta",
            "syncVersion": 2.0, "members": [{"memberRef": "m_aaaaaaaa", "status": "active", "roleIds": []}]})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.backend.load_site_state(TENANT)["sync_version"], 2)
        self.assertTrue(_adapter(self.sim).call("site_status", bpl027.ctx(), {})["ok"])


class TestRepairOfADamagedCopy(unittest.TestCase):
    """#1047 round 2: the store stays the source of truth; a damaged copy is rewritten from it, fenced by its token."""

    def setUp(self) -> None:
        self.sim = SimulatedFrappeRuntime()
        self.adapter = _adapter(self.sim)
        self.assertTrue(self.adapter.call("provision_site", bpl027.ctx(), PROVISION)["ok"])
        self.backend = self.adapter.frappe_backend
        self.table = self.sim.ensure_site(self.backend.site_resolver.resolve(TENANT)).rows[STATE_TABLE]
        self.damaged = {**self.table[TENANT], "state": "unknown_state", "write_token": "tok_old"}
        self.table[TENANT] = dict(self.damaged)
        site = self.adapter.store.get_site(TENANT)
        site.state = "recovery_required"  # a blocked site: the fence matters most here
        self.adapter.store.save_site(site)

    def test_a_damaged_copy_is_rewritten_from_the_store_and_fenced(self) -> None:
        with self.assertLogs("change_engine.adapter.engine", level="WARNING") as logs:
            self.adapter._repair_state_copy(TENANT)
        self.assertTrue(any(TENANT in m and "recovery_required" in m for m in logs.output), logs.output)
        self.assertFalse(any("unknown_state" in m for m in logs.output), "no row content in the log")
        healed = self.backend.load_site_state(TENANT)
        self.assertEqual(healed["state"], "recovery_required")
        self.assertNotEqual(healed["write_token"], "tok_old")
        stale = {**healed, "state": "ready", "write_token": "tok_late", "expect_token": "tok_old"}
        self.assertFalse(self.backend.persist_site_state(TENANT, stale), "an earlier writer's compare-and-set fails")

    def test_a_copy_that_changed_since_the_read_is_kept(self) -> None:
        real = self.backend.load_site_state

        def load(tenant):
            try:
                return real(tenant)
            finally:
                self.table[TENANT] = {**self.damaged, "write_token": "tok_new"}
        with mock.patch.object(self.backend, "load_site_state", side_effect=load):
            self.adapter._repair_state_copy(TENANT)
        self.assertEqual(self.table[TENANT]["write_token"], "tok_new")

    def test_no_store_row_leaves_the_copy(self) -> None:
        self.adapter.store.conn.execute("DELETE FROM adapter_sites")
        self.adapter._repair_state_copy(TENANT)
        self.assertEqual(self.table[TENANT], self.damaged)
        other = _adapter(self.sim)
        self.assertTrue(other.call("provision_site", bpl027.ctx(), {**PROVISION, "idempotencyKey": "idemp_erp022_x"})
                        ["error"]["code"] == "recovery_required")
        self.assertIsNone(other.store.get_site(TENANT))

    def test_a_copy_with_no_token_is_rewritten_too(self) -> None:
        self.table[TENANT] = {**self.damaged, "write_token": None}  # what a freshly provisioned copy holds
        self.adapter._repair_state_copy(TENANT)
        self.assertEqual(self.backend.load_site_state(TENANT)["state"], "recovery_required")

    def test_a_held_site_leaves_the_copy(self) -> None:
        site = self.adapter.store.get_site(TENANT)
        site.lock = "op_erp022_held"
        self.adapter.store.save_site(site)
        self.adapter._repair_state_copy(TENANT)
        self.assertEqual(self.table[TENANT], self.damaged)

    def test_a_failed_rewrite_never_escapes(self) -> None:
        with mock.patch.object(self.backend, "persist_site_state", side_effect=RuntimeError("lost connection")), \
                self.assertLogs("change_engine.adapter.engine", level="WARNING") as logs:
            self.adapter._repair_state_copy(TENANT)
        self.assertTrue(any("repair" in m and TENANT in m and "RuntimeError" in m for m in logs.output), logs.output)
        self.assertFalse(any("lost connection" in m for m in logs.output), "no error text in the log")
        self.assertEqual(self.table[TENANT], self.damaged)


def _old_authorize(op: str, context: dict, site) -> bool:
    """The caller rule as it stood before ERP-022's security read, kept frozen as the reference."""
    services, rule = AUTHZ[op]
    who = context["caller"]["onBehalfOf"]
    kind = who["kind"] if who else None
    ok = context["caller"]["service"] in services
    if ok and rule == "system_or_user":
        ok = kind in ("system", "user")
    if ok and rule == "change" and site is not None and site.site_class == "production":
        ok = kind == "user" or (kind == "support" and bool(who.get("supportGrantId")))
    if ok and rule == "change" and site is not None and site.site_class == "sandbox":
        ok = kind is not None
    if ok and rule == "change" and site is None:
        ok = kind is not None
    return ok


CALLERS = [None, {"kind": "system", "id": "sys"}, {"kind": "user", "id": "usr"}, {"kind": "agent", "id": "agt"},
           {"kind": "support", "id": "sup", "supportGrantId": "grant_erp022"}, {"kind": "support", "id": "sup"}]


def _caller_ctx(service: str, who) -> dict:
    ctx = bpl027.ctx()
    ctx["caller"] = {"service": service, "onBehalfOf": who}
    return ctx


class TestCallerCheckedBeforeTheCopyIsRead(unittest.TestCase):
    """ERP-022 (#1047 security read, gap 1): the caller is checked before the copy is read; an unknown class is refused."""

    def test_the_two_checks_refuse_exactly_who_the_old_rule_refused(self) -> None:
        adapter = _adapter(SimulatedFrappeRuntime())
        for op in sorted(AUTHZ):
            for service in SERVICES + ["unknown_service"]:
                for who in CALLERS:
                    for cls in (None, "production", "sandbox", "staging"):
                        ctx = _caller_ctx(service, who)
                        site = None if cls is None else SiteRecord(TENANT, {**PROVISION, "siteClass": cls})
                        with self.subTest(op=op, service=service, who=who, cls=cls):
                            before = len(adapter.store.events(TENANT))
                            try:
                                adapter._authorize_service(op, ctx)
                                adapter._authorize(op, ctx, site)
                                allowed = True
                            except AdapterError as exc:
                                self.assertEqual(exc.code, "permission_denied")
                                allowed = False
                            events = [e for e in adapter.store.events(TENANT)[before:]]
                            self.assertEqual([e["type"] for e in events], [] if allowed else ["permission.denied"])
                            want = _old_authorize(op, ctx, site)
                            if cls == "staging" and AUTHZ[op][1] == "change":
                                want = False  # the one row that changes: fail closed
                            self.assertEqual(allowed, want)

    def test_a_refused_service_never_reads_the_copy(self) -> None:
        # 5.6.5 step 2: only the calling service comes before the read; a refused one gets permission_denied and its event
        sim = SimulatedFrappeRuntime()
        self.assertTrue(_adapter(sim).call("provision_site", bpl027.ctx(), PROVISION)["ok"])
        for op in sorted(AUTHZ):
            for service in SERVICES:  # the context check refuses an unknown service earlier
                if service in AUTHZ[op][0]:
                    continue
                with self.subTest(op=op, service=service):
                    second = _adapter(sim)
                    with mock.patch.object(second.frappe_backend, "load_site_state",
                                           side_effect=AssertionError("copy read for a refused service")):
                        res = second.call(op, _caller_ctx(service, {"kind": "user", "id": "usr"}), {})
                    self.assertEqual(res["error"]["code"], "permission_denied", res)
                    self.assertIsNone(second.store.get_site(TENANT))
                    self.assertEqual([e["type"] for e in second.store.events(TENANT)], ["permission.denied"])

    def _refused_callers(self):
        """Every allowed service with an onBehalfOf its rule refuses (no grant: the context check refuses that earlier)."""
        for op in sorted(AUTHZ):
            for service in AUTHZ[op][0]:
                for who in CALLERS[:-1]:
                    if not _old_authorize(op, _caller_ctx(service, who), SiteRecord(TENANT, PROVISION)):
                        yield op, service, who

    def test_a_refused_on_behalf_of_on_a_damaged_copy_gets_recovery_required_and_no_event(self) -> None:
        # 5.6.5 steps 3 and 4 (#1047 review Medium b): the state comes before the onBehalfOf rule; the audit record stays
        sim = SimulatedFrappeRuntime()
        backend = _adapter(sim).frappe_backend
        self.assertTrue(_adapter(sim).call("provision_site", bpl027.ctx(), PROVISION)["ok"])
        table = sim.ensure_site(backend.site_resolver.resolve(TENANT)).rows[STATE_TABLE]
        table[TENANT] = {**table[TENANT], "state": "unknown_state"}
        seen = list(self._refused_callers())
        self.assertTrue({"provision_site", "sync_members", "apply", "rollback"} <= {op for op, _, _ in seen})
        for op, service, who in seen:
            with self.subTest(op=op, service=service, who=who):
                second = _adapter(sim)
                res = second.call(op, _caller_ctx(service, who), {})
                self.assertEqual((res["error"]["code"], res["error"]["stage"]), ("recovery_required", "acquire"), res)
                self.assertEqual(second.store.events(TENANT), [], "no permission.denied on a damaged copy")
                audit = second.store.conn.execute("SELECT operation, service, result FROM adapter_audit_log WHERE "
                                                  "audit_id = ?", (res["auditId"],)).fetchall()
                self.assertEqual([tuple(a) for a in audit], [(op, service, "recovery_required")])

    def test_a_refused_on_behalf_of_on_a_good_copy_is_refused_after_the_read(self) -> None:
        sim = SimulatedFrappeRuntime()
        self.assertTrue(_adapter(sim).call("provision_site", bpl027.ctx(), PROVISION)["ok"])
        for op, service, who in self._refused_callers():
            with self.subTest(op=op, service=service, who=who):
                second = _adapter(sim)
                res = second.call(op, _caller_ctx(service, who), {})
                self.assertEqual(res["error"]["code"], "permission_denied", res)
                self.assertEqual([e["type"] for e in second.store.events(TENANT)], ["permission.denied"])

    def test_a_site_of_an_unknown_class_takes_no_change(self) -> None:
        adapter = _adapter(SimulatedFrappeRuntime())
        adapter.store.create_site(TENANT, {**PROVISION, "siteClass": "staging"})
        for op in ("apply", "rollback"):
            res = adapter.call(op, bpl027.ctx(), {})
            self.assertEqual(res["error"]["code"], "permission_denied", (op, res))


class TestRoundThreeOrderAndDoors(unittest.TestCase):
    """#1047 round 3: the order of 5.6.5 for capabilities and the input's shape, nested junk, and the writer's doors."""

    def setUp(self) -> None:
        self.sim = SimulatedFrappeRuntime()
        self.first = _adapter(self.sim)
        self.assertTrue(self.first.call("provision_site", bpl027.ctx(), PROVISION)["ok"])
        self.backend = self.first.frappe_backend
        self.table = self.sim.ensure_site(self.backend.site_resolver.resolve(TENANT)).rows[STATE_TABLE]
        self.row = dict(self.table[TENANT])

    def _damage(self) -> None:
        self.table[TENANT] = {**self.row, "state": "unknown_state"}

    def test_nested_junk_the_export_cannot_read_is_damaged(self) -> None:
        for name, cfg in (("field list null", {"entities": [{**ENTITY, "fields": None}]}),
                          ("element without id", {"roles": [{"label": "Clerk"}]}),
                          ("field list a number", {"entities": [{**ENTITY, "fields": 3}]}),
                          # each element has its key, but the export cannot sort keys of two kinds: only it catches this
                          ("ids of two kinds", {"roles": [{"id": 3}, {"id": "clerk"}]})):
            with self.subTest(name):
                self.table[TENANT] = {**self.row, **_with(**cfg)}
                second = _adapter(self.sim)
                for op, inp in (("site_status", {}), ("export_config", {}), ("provision_site", PROVISION)):
                    res = second.call(op, bpl027.ctx(), inp)
                    self.assertEqual((res["error"]["code"], res["error"]["stage"], res["error"]["retryable"]),
                                     ("recovery_required", "acquire", False), (op, res))
                self.assertIsNone(second.store.get_site(TENANT), "never hydrated")

    def test_capabilities_never_reads_the_copy(self) -> None:
        self._damage()
        second = _adapter(self.sim)
        with mock.patch.object(second.frappe_backend, "load_site_state",
                               side_effect=AssertionError("capabilities needs no state")):
            res = second.call("capabilities", bpl027.ctx(), {})
        self.assertTrue(res["ok"], res)
        self.assertTrue(_adapter(self.sim).call("capabilities", bpl027.ctx(), {})["ok"], "a damaged copy blocks nothing")

    def test_an_input_that_is_no_object_comes_after_the_state(self) -> None:
        for inp in ([], "x", None, 3):
            with self.subTest(inp=inp):
                res = _adapter(self.sim).call("site_status", bpl027.ctx(), inp)
                self.assertEqual((res["error"]["code"], res["error"].get("details")), ("invalid_request",
                                                                                       {"fields": ["/input"]}), res)
        self._damage()
        for op in ("site_status", "provision_site", "plan", "sync_members"):
            with self.subTest(op=op):
                res = _adapter(self.sim).call(op, bpl027.ctx(), [])
                self.assertEqual(res["error"]["code"], "recovery_required", (op, res))

    def test_an_input_that_is_no_object_is_measured_too(self) -> None:
        from change_engine.adapter.engine import MAX_REQUEST_BYTES
        res = _adapter(self.sim).call("site_status", bpl027.ctx(), ["x" * MAX_REQUEST_BYTES])
        self.assertEqual((res["error"]["code"], res["error"]["details"]["limit"]), ("limit_exceeded", "request_bytes"))
        for value in ({"x"}, float("nan")):  # no JSON value (an in-process caller only): invalid, never retryable
            res = _adapter(self.sim).call("site_status", bpl027.ctx(), value)
            self.assertEqual((res["error"]["code"], res["error"]["retryable"]), ("invalid_request", False), res)

    def test_provisioning_again_checks_the_tenant_of_the_copy_exactly(self) -> None:
        # #1047 review Low 4: the database matches the tenant id without regard to case, so the row read back can carry
        # another spelling; only the reader's exact check refuses it. The guard before it (`tenant_id <> %s`) is passed.
        same = {k: v for k, v in self.backend.load_site_state(TENANT).items() if k not in ("tenant_id", "write_token")}
        real = self.sim.db.sql

        def sql(query, params=None, as_dict=False):
            rows = real(query, params, as_dict=as_dict) if as_dict else real(query, params)
            if "SELECT * FROM" in query and STATE_TABLE in query:
                return [{**r, "tenant_id": TENANT.upper()} for r in rows]
            return rows
        with mock.patch.object(self.sim.db, "sql", side_effect=sql), \
                mock.patch("change_engine.adapter.frappe_backend.apply_sales_discount_rule") as rule:
            with self.assertRaises(FrappeBackendError) as raised:
                self.backend.provision_tenant_site(TENANT, PROVISION, same)
        self.assertEqual(raised.exception.code, "engine_unavailable")
        rule.assert_not_called()
        with mock.patch("change_engine.adapter.frappe_backend.apply_sales_discount_rule") as rule:
            self.backend.provision_tenant_site(TENANT, PROVISION, same)  # the exact spelling goes on
        rule.assert_called_once()


class TestTheWriterStoresOnlyWhatTheReaderTakes(unittest.TestCase):
    """#1047 round 3: the engine image has no schema validator, so its fallback must refuse what the copy reader would
    refuse; otherwise a provision or an apply would store a copy that blocks its own site once the store is lost."""

    def setUp(self) -> None:
        patcher = mock.patch("change_engine.adapter.contracts_support._validator_for", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sim = SimulatedFrappeRuntime()
        self.adapter = _adapter(self.sim)

    def test_provision_input_the_copy_could_not_hold_is_refused_before_any_write(self) -> None:
        bad = [({"engineTarget": {**TARGET, "engineId": "x"}}, "/input/engineTarget"),
               ({"engineTarget": {"adapter": ADAPTER_ID}}, "/input/engineTarget"),
               ({"engineTarget": [ADAPTER_ID]}, "/input/engineTarget"),
               ({"blueprintId": ""}, "/input/blueprintId"), ({"countryPack": 1}, "/input/countryPack"),
               ({"siteClass": "staging"}, "/input/siteClass"), ({"extra": 1}, "/input/extra"),
               ({"idempotencyKey": ""}, "/input/idempotencyKey"), ({"idempotencyKey": 7}, "/input/idempotencyKey")]
        for change, field in bad:
            with self.subTest(change=change):
                res = self.adapter.call("provision_site", bpl027.ctx(), {**PROVISION, **change})
                self.assertEqual(res["error"]["code"], "invalid_request", res)
                self.assertIn(field, res["error"]["details"]["fields"])
                self.assertIsNone(self.adapter.frappe_backend.load_site_state(TENANT), "no copy written")
        missing = {k: v for k, v in PROVISION.items() if k != "siteClass"}
        self.assertEqual(self.adapter.call("provision_site", bpl027.ctx(), missing)["error"]["details"]["fields"],
                         ["/input"])
        self.assertTrue(self.adapter.call("provision_site", bpl027.ctx(), PROVISION)["ok"])

    def test_an_apply_whose_target_the_copy_could_not_hold_is_refused(self) -> None:
        from change_engine.adapter.contracts_support import validate_operation_request
        good = {"idempotencyKey": "idemp_erp022_apply", "planToken": "x", "approvals": [],
                "artifact": {"blueprint": {"id": "bp-offline", "base": None, "target": REVISION}}}
        self.assertEqual(validate_operation_request("apply", bpl027.ctx(), good), [])
        for target in ({**REVISION, "signature": None}, {"hash": "", "revision": 1}, {"hash": "sha256:x", "revision": 0},
                       {"hash": "sha256:x", "revision": "1"}, None, [REVISION]):
            with self.subTest(target=target):
                inp = {**good, "artifact": {"blueprint": {**good["artifact"]["blueprint"], "target": target}}}
                self.assertEqual(validate_operation_request("apply", bpl027.ctx(), inp),
                                 ["/input/artifact/blueprint/target"])


if __name__ == "__main__":
    unittest.main()
