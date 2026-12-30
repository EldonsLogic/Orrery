"""ERP-008 slice S2: grant hardening and member sync (ADR-0039 items 2, 4, 7, 14, 23 and 24). Offline; synthetic data.

Each denied case stands beside an allowed control. Offline the engine side shows stored rules, users and call order,
not a real denial by the engine: DENY-18, 19, 20 and 26 still need the bench for that (named in the detail doc).

Run from apps/engine/change_engine:
    PYTHONPATH=. python3 -m pytest change_engine/tests/test_erp_008_sync_hardening.py -q
"""
from __future__ import annotations

import copy
import os
import unittest
from unittest import mock

from change_engine.adapter import ChangeEngineAdapter, FrappeBackendError, FrappeRuntimeBackend
from change_engine.adapter.frappe_backend import shadow_user_email
from change_engine.adapter.role_scopes import ScopeRefusal, plan_member
from change_engine.adapter.storage import SQLiteAdapterStore
from change_engine.tests.test_bpl_012_engine_adapter import _ctx
from change_engine.tests.test_erp_026_durable_adapter_state import PROVISION
from change_engine.tests.test_sec_022_bpl_032_roles import TENANT, _Base, grant, role, step

SYSTEM = {"kind": "system", "id": "assignments"}
LOCS = [{"id": "wh_a", "kind": "warehouse"}, {"id": "wh_b", "kind": "warehouse"}]


def place_role(rid, values, entity="customer"):
    return {"id": rid, "scope": {"type": "warehouse", "values": values},
            "permissions": [{"entity": entity, "actions": ["read"]}]}


class Recorder:
    def __init__(self):
        self.synced = []
        self.checked = []

    def check_role_grants(self, tenant, grants):
        self.checked.append(grants)
        if any("employee" in entities for entities in grants.values()):
            raise FrappeBackendError("invalid_request", {"fields": ["/members/roleIds"], "reasonCode": "protected_subject"},
                                     side_effect_free=True)

    def provision_tenant_site(self, tenant, inp, snapshot):
        pass

    def sync_members(self, tenant, members, mode, all_members):
        self.synced.append(sorted(m["memberRef"] for m in members))

    def persist_site_state(self, tenant, snapshot):
        pass


class SyncAtTheAdapter(unittest.TestCase):
    """RM-015, DENY-34, item 14, the stale snapshot, DENY-01 to DENY-03: refused before any store or engine write."""

    def setUp(self):
        self.store = SQLiteAdapterStore(":memory:")
        self.backend = Recorder()
        self.adapter = ChangeEngineAdapter(test_hooks=True, environment="test", store=self.store, frappe_backend=self.backend)
        self.assertTrue(self.adapter.call("provision_site", _ctx(), PROVISION)["ok"])
        site = self.store.get_site("t_alpha")
        site.config = {**copy.deepcopy(site.config), "locations": LOCS,
                       "roles": [place_role("r_a", ["wh_a"]), place_role("r_b", ["wh_b"]), place_role("r_e", []),
                                 {"id": "r_c", "scope": {"type": "company"},
                                  "permissions": [{"entity": "supplier", "actions": ["read"]}]}]}
        self.store.save_site(site)
        self.n = 0

    def sync(self, version, members, context=None, **extra):
        self.n += 1
        inp = {"idempotencyKey": f"sync_erp008_{self.n:05d}", "mode": "delta", "syncVersion": version,
               "members": [{"memberRef": r, "status": s, "roleIds": ids} for r, s, ids in members], **extra}
        return self.adapter.call("sync_members", context or _ctx(who=SYSTEM), inp)

    def members(self):
        return {r: (m["status"], m["roleIds"]) for r, m in self.store.get_members("t_alpha").items()}

    def refused(self, out, code, reason=None):
        self.assertFalse(out["ok"], out)
        self.assertEqual(out["error"]["code"], code, out)
        if reason:
            self.assertEqual(out["error"]["details"]["reasonCode"], reason, out)

    def test_mixed_scopes_on_a_shared_type_refuse_the_whole_call(self):
        out = self.sync(2, [("m_aaaaaaaa", "active", ["r_a", "r_b"]), ("m_bbbbbbbb", "active", ["r_a"])])
        self.refused(out, "invalid_request", "scope_conflict")
        self.assertEqual((self.members(), self.backend.synced), ({}, []), "nothing half written")
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"]), ("m_bbbbbbbb", "active", ["r_b"])])["ok"])
        self.assertTrue(self.sync(3, [("m_aaaaaaaa", "active", ["r_a", "r_c"])])["ok"], "disjoint types pass")

    def test_empty_place_values_refuse_at_sync(self):
        self.refused(self.sync(2, [("m_aaaaaaaa", "active", ["r_e"])]), "invalid_request", "scope_values_empty")
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"])])["ok"])

    def test_a_removal_or_a_pause_is_never_blocked_by_a_conflict(self):
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "disabled", ["r_a", "r_b"]), ("m_bbbbbbbb", "active", [])])["ok"])

    def test_an_older_snapshot_never_brings_back_a_removed_right(self):
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"])])["ok"])
        self.assertTrue(self.sync(3, [("m_aaaaaaaa", "active", [])])["ok"])
        self.refused(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"])]), "stale_sync_version")
        self.refused(self.sync(3, [("m_aaaaaaaa", "active", ["r_a"])]), "stale_sync_version")  # same version, new key
        self.assertEqual(self.members()["m_aaaaaaaa"], ("active", []))

    def test_every_grant_of_a_held_role_passes_the_engine_allowlist_before_any_write(self):
        site = self.store.get_site("t_alpha")
        site.config = {**copy.deepcopy(site.config),
                       "entities": [*site.config.get("entities", []), {"id": "employee", "fields": []}],
                       "roles": [*site.config["roles"], {"id": "r_x", "scope": {"type": "company"},
                                                          "permissions": [{"entity": "employee", "actions": ["read"]}]}]}
        self.store.save_site(site)
        self.refused(self.sync(2, [("m_aaaaaaaa", "active", ["r_x"])]), "invalid_request", "protected_subject")
        self.assertEqual((self.members(), self.backend.synced), ({}, []))
        self.assertEqual(self.backend.checked, [{"r_x": ["employee"]}])
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_c"]), ("m_bbbbbbbb", "disabled", ["r_x"])])["ok"])
        self.assertEqual(self.backend.checked[-1], {"r_c": ["supplier"]})  # allowed control; a removal is never judged

    def test_the_sync_plans_from_the_stored_role_not_the_engine_step(self):
        # review 6567657782 on #1203, point 1: the step the engine gets carries `_quarantinedHides`
        site = self.store.get_site("t_alpha")
        stored = next(r for r in site.config["roles"] if r["id"] == "r_c")
        given = ChangeEngineAdapter._engine_role_step(site, step("role.upsert", "r_c", stored), [("supplier", "secret", {"owner"})])
        engine_defn = given["params"]["definition"]
        self.assertEqual(engine_defn["permissions"][0]["_quarantinedHides"], ["secret"])
        as_step = {**site.config, "roles": [engine_defn]}
        with self.assertRaises(ScopeRefusal) as err:  # what planning from the step would do
            plan_member(as_step, ["r_c"])
        self.assertEqual(err.exception.code, "config_unreadable")
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_c"])])["ok"])  # the stored role plans clean

    def test_place_values_outside_the_id_grammar_refuse_at_sync(self):
        site = self.store.get_site("t_alpha")
        site.config = {**copy.deepcopy(site.config), "locations": [*LOCS, {"id": "WH A", "kind": "warehouse"}],
                       "roles": [*site.config["roles"], place_role("r_odd", ["WH A"])]}
        self.store.save_site(site)
        self.refused(self.sync(2, [("m_aaaaaaaa", "active", ["r_odd"])]), "invalid_request", "config_unreadable")
        self.assertEqual(self.members(), {})
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"]), ("m_bbbbbbbb", "disabled", ["r_odd"])])["ok"])

    def test_deny_25_a_role_still_held_by_an_active_member_cannot_be_removed(self):
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"]), ("m_bbbbbbbb", "disabled", ["r_b"])])["ok"])
        site = self.store.get_site("t_alpha")

        def judge(rid):
            definition = next(r for r in site.config["roles"] if r["id"] == rid)
            st = {"kind": "role.disable", "pointer": f"/roles/{rid}", "subject": {"kind": "role", "id": rid, "parents": []},
                  "params": {"definition": definition}, "ddlImpact": "none"}
            return self.adapter._judge(site, st, set())[:2]
        self.assertEqual(judge("r_a"), ("blocked", "subject_in_use"))
        # allowed controls: a role held only by a paused member, and the same role once its holder is paused, are not in
        # use; a role removal is still a gated step kind (`STEP_KINDS`), so it plans as gated and needs a gate approval
        self.assertEqual(judge("r_b"), ("gated", "protected_subject"))
        self.assertTrue(self.sync(3, [("m_aaaaaaaa", "disabled", ["r_a"])])["ok"])
        site = self.store.get_site("t_alpha")
        self.assertEqual(judge("r_a"), ("gated", "protected_subject"))

    def test_deny_02_an_artifact_naming_a_user_or_an_assignment_refuses_at_plan(self):
        from change_engine.tests.test_erp_012_frappe_adapter import _make_initial_build

        adapter = ChangeEngineAdapter(test_hooks=True)
        self.assertTrue(adapter.call("provision_site", _ctx(), PROVISION)["ok"])
        art = _make_initial_build()
        self.assertTrue(adapter.call("plan", _ctx(), {"artifact": art})["ok"])  # allowed control
        for key, value in (("assignments", [{"memberRef": "m_aaaaaaaa", "roleIds": ["owner"]}]),
                           ("members", [{"memberRef": "m_aaaaaaaa"}]), ("user", "x@y"), ("assignees", None)):
            with self.subTest(key=key):
                bad = copy.deepcopy(art)
                if value is None:  # on a role step instead of the artifact
                    next(st for st in bad["steps"] if st["kind"] == "role.upsert")["params"][key] = ["m_aaaaaaaa"]
                else:
                    bad[key] = value
                self.refused(adapter.call("plan", _ctx(), {"artifact": bad}), "invalid_request")
        self.assertEqual(adapter.store.get_members("t_alpha"), {})

    def test_deny_01_02_extra_role_or_user_keys_in_the_input_refuse(self):
        for key, value in (("roles", ["owner"]), ("isAdmin", True), ("canUseChatActions", True), ("user", "x@y")):
            with self.subTest(key=key):
                inp = {"idempotencyKey": f"sync_erp008_key_{key.lower()}", "mode": "delta", "syncVersion": 2,
                       "members": [{"memberRef": "m_aaaaaaaa", "status": "active", "roleIds": ["r_a"], key: value}]}
                self.refused(self.adapter.call("sync_members", _ctx(who=SYSTEM), inp), "invalid_request")
        self.refused(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"])], assignments=[{"role": "owner"}]), "invalid_request")
        self.assertEqual(self.members(), {})
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"])])["ok"])  # allowed control



class SyncOnTheAppliedTradingPlan(unittest.TestCase):
    """Both sync checks (scope planner, engine allowlist) on a really applied plan: the trading fixture written through the
    real backend on a simulated engine, then one active member per role. A false refusal here would stop every member
    update of such a tenant."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})  # ERP-027: the offline simulator needs test
        env.start()
        self.addCleanup(env.stop)

    def test_one_member_per_applied_role_syncs(self):
        from change_engine.adapter import FrappeSiteResolver
        from change_engine.tests.ci_engine_fake import CaseInsensitiveEngine
        from change_engine.tests.test_bpl_027_fixture_real_adapter import apply_ready, load_fixture

        bp = apply_ready(load_fixture())
        engine = CaseInsensitiveEngine("erp008s2.localhost")
        backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={"t_alpha": "erp008s2.localhost"}),
                                       frappe_factory=lambda: engine, offline_ddl_simulator=True)
        for section, kind in (("entities", "entity.add"), ("roles", "role.upsert")):
            for elem in bp[section]:
                backend.execute_step("t_alpha", {"seq": 1, "kind": kind, "pointer": f"/{section}/{elem['id']}",
                                                 "subject": {"kind": section[:-1], "id": elem["id"]},
                                                 "params": {"definition": elem}})
        store = SQLiteAdapterStore(":memory:")
        adapter = ChangeEngineAdapter(test_hooks=True, environment="test", store=store, frappe_backend=Recorder())
        self.assertTrue(adapter.call("provision_site", _ctx(), PROVISION)["ok"])
        site = store.get_site("t_alpha")
        site.config = {**copy.deepcopy(site.config), **{k: copy.deepcopy(bp[k]) for k in ("locations", "entities", "roles")}}
        store.save_site(site)
        adapter.frappe_backend = backend
        role_ids = sorted(r["id"] for r in bp["roles"])
        self.assertGreaterEqual(len(role_ids), 5)  # not vacuous
        members = [{"memberRef": f"m_role{i:04d}", "status": "active", "roleIds": [rid]} for i, rid in enumerate(role_ids)]
        out = adapter.call("sync_members", _ctx(who=SYSTEM), {"idempotencyKey": "sync_erp008_trading", "mode": "full",
                                                               "syncVersion": 2, "members": members})
        self.assertTrue(out["ok"], out)
        users = {u["name"]: u for u in engine.rows("User")}
        for m in members:
            self.assertEqual(int(users[shadow_user_email(m["memberRef"])]["enabled"]), 1, m)


class RolesNamedByTheCaller(unittest.TestCase):
    """DENY-03 (ADP-C-012): roles the caller names on `onBehalfOf` change nothing; the engine user's own role decides."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
        env.start()
        self.addCleanup(env.stop)

    def test_deny_03_role_ids_on_behalf_of_change_nothing(self):
        from change_engine.adapter.mapping import engine_role_name
        from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
        from change_engine.tests.test_erp_012_frappe_adapter import _provision_and_build

        sim = SimulatedFrappeRuntime()
        backend = FrappeRuntimeBackend(frappe_factory=lambda: sim, auto_create_sites=True, offline_ddl_simulator=True)
        adapter = ChangeEngineAdapter(test_hooks=True, frappe_backend=backend)
        _provision_and_build(adapter, "t_alpha")
        site_db = sim.sites["t-alpha.localhost"]
        site_db.rows["tabItem"]["ITEM-001"] = {"name": "ITEM-001", "item_code": "ITEM-001", "standard_rate": 25.0,
                                               "valuation_rate": 12.5}
        site_db.doctype_meta["Item"]["perms"][engine_role_name("sales_rep")] = {"read": 1}
        self.assertTrue(adapter.call("sync_members", _ctx("t_alpha", service="identity"), {
            "idempotencyKey": "sync_erp008_deny03", "mode": "full", "syncVersion": 1,
            "members": [{"memberRef": "m_sales001", "status": "active", "roleIds": ["sales_rep"]}]})["ok"])

        def run(who, read):
            try:
                return "ok", adapter._execute_as_caller("t_alpha", {"service": "operate_gateway", "onBehalfOf": who}, read)
            except Exception as exc:  # noqa: BLE001 - the code is what is compared
                return "refused", getattr(exc, "code", None)
        items = lambda f: f.get_list("Item", fields=["item_code", "standard_rate", "valuation_rate"])  # noqa: E731
        ledger = lambda f: f.get_list("GL Entry", fields=["account", "debit"])  # noqa: E731
        plain = {"kind": "user", "id": "m_sales001"}
        named = {**plain, "roleIds": ["owner"], "roles": ["System Manager"]}
        self.assertEqual(run(plain, ledger), ("refused", "permission_denied"))
        self.assertEqual(run(named, ledger), run(plain, ledger))
        allowed = run(plain, items)  # allowed control: the rep's own role reads items, without the level 1 field
        self.assertEqual((allowed[0], [sorted(r) for r in allowed[1]]), ("ok", [["item_code", "standard_rate"]]))
        self.assertEqual(run(named, items), allowed)


class GrantsAndUsersInTheEngine(_Base):
    """Items 23 and 24 (export), the read-back, RM-007, RM-010, DENY-08, 18, 19, 40 and 41 on the simulated engine."""

    def sync(self, listed, mode="delta"):
        self.backend.sync_members(TENANT, [{"memberRef": r} for r in listed], mode, listed)
        return {u["name"]: (u["enabled"], u["roles"]) for u in self.engine.rows("User")}

    def test_export_only_on_an_unmasked_company_grant(self):
        self.add_entity("widget", "cost", "note")
        self.upsert(role("open", [grant("customer", "read", "export")]))
        self.assertEqual(self.granted("bp-open", "Customer"), {"read", "export"})  # allowed control
        self.upsert(role("own", [grant("customer", "read", "export")], scope="own_records"))
        self.upsert(role("masked", [grant("widget", "read", "export", read_only=("note",))]))
        self.assertEqual(self.granted("bp-own", "Customer"), {"read"})
        self.assertEqual(self.granted("bp-masked", "Widget"), {"read"})
        self.upsert(role("open", [grant("customer", "read", "export")], scope="own_records"))
        self.assertEqual(self.granted("bp-open", "Customer"), {"read"}, "a rewrite takes an old export flag off")
        for row in self.rules().values():
            self.assertEqual((row["report"], row["print"]), (0, 0))

    def test_a_rule_the_engine_did_not_store_refuses_and_rolls_back(self):
        with mock.patch.object(FrappeRuntimeBackend, "_write_rules", lambda self, f, plan: None):
            with self.assertRaises(FrappeBackendError) as err:
                self.upsert(role("clerk", [grant("customer", "read")]))
        self.assertEqual(err.exception.code, "postcondition_failed")
        self.assertFalse(err.exception.side_effect_free)
        self.upsert(role("clerk", [grant("customer", "read")]))  # allowed control
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_a_member_without_a_role_or_paused_gets_a_disabled_user_with_no_role(self):
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        users = self.sync({"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]},
                           "m_none0001": {"status": "active", "roleIds": []},
                           "m_paus0001": {"status": "disabled", "roleIds": ["sales_rep"]}})
        self.assertEqual({k: users[shadow_user_email(k)] for k in ("m_rep00001", "m_none0001", "m_paus0001")},
                         {"m_rep00001": (1, [{"role": "bp-sales_rep"}]), "m_none0001": (0, []), "m_paus0001": (0, [])})
        again = self.sync({"m_none0001": {"status": "active", "roleIds": ["sales_rep"]}})
        self.assertIn((1, [{"role": "bp-sales_rep"}]), again.values(), "enabled again only by a sync that gives a role")

    def test_a_stale_disabled_role_of_a_removed_member_no_longer_blocks_a_full_sync(self):
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        self.upsert(role("old_role", [grant("customer", "read")]))
        self.run_step(step("role.disable", "old_role"))
        users = self.sync({"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]},
                           "m_gone0001": {"status": "disabled", "roleIds": ["old_role"]}}, mode="full")
        self.assertEqual(sorted(users.values()), [(0, []), (1, [{"role": "bp-sales_rep"}])])
        with self.assertRaises(FrappeBackendError):  # control: an active member with that role is still refused
            self.sync({"m_gone0001": {"status": "active", "roleIds": ["old_role"]}})

    def test_each_written_user_and_each_touched_type_is_cleared_after_the_commit(self):
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        site = self.engine.current_site_db()
        site.cleared_caches.clear()
        self.sync({"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}})
        self.assertEqual([c for c in site.cleared_caches if "@" in str(c)], [shadow_user_email("m_rep00001")])
        site.cleared_caches.clear()
        self.upsert(role("sales_rep", [grant("item", "read")]))  # narrowing: customer taken away
        self.assertGreaterEqual(site.cleared_caches.count("Customer"), 2, "before and after the commit")

    def test_a_failed_user_cache_clear_fails_the_sync(self):
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        real = self.engine.clear_cache

        def failing(doctype=None):
            if "@" in str(doctype):
                raise RuntimeError("cache down")
            return real(doctype)
        with mock.patch.object(self.engine, "clear_cache", failing), self.assertRaises(FrappeBackendError) as err:
            self.sync({"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}})
        self.assertEqual(err.exception.code, "engine_unavailable")  # retryable: the caller's store rolls back

    def test_the_allowlist_check_refuses_a_type_this_adapter_did_not_make(self):
        self.backend.check_role_grants(TENANT, {"clerk": ["customer", "supplier"]})  # allowed control
        for entity in ("employee", "company", "warehouse", "general_ledger", 7):
            with self.subTest(entity=entity), self.assertRaises(FrappeBackendError) as err:
                self.backend.check_role_grants(TENANT, {"clerk": ["customer", entity]})
            self.assertEqual(err.exception.code, "invalid_request")
            self.assertTrue(err.exception.side_effect_free)
            self.assertIn(err.exception.details["reasonCode"], ("protected_subject", "unsupported_value_type"))

    def test_deny_08_an_action_outside_the_table_refuses(self):
        self.refused(lambda: self.upsert(role("clerk", [grant("customer", "read", "fly")])), reason="unsupported_value_type")
        self.upsert(role("clerk", [grant("customer", "read")]))  # allowed control
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_deny_18_19_a_read_role_gets_read_only_and_approve_is_no_flag(self):
        self.upsert(role("viewer", [grant("sales_order", "read", "approve")]))
        self.assertEqual(self.granted("bp-viewer", "Sales Order"), {"read"})
        self.upsert(role("owner", [grant("sales_order", "read", "create", "update", "delete", "submit", "cancel")]))
        self.assertEqual(self.granted("bp-owner", "Sales Order"),
                         {"read", "create", "write", "delete", "submit", "cancel", "amend"})  # allowed control

    def test_deny_40_amend_needs_create_and_cancel(self):
        self.upsert(role("r_a", [grant("sales_invoice", "read", "update", "submit", "cancel")]))
        self.upsert(role("r_b", [grant("sales_invoice", "read", "create", "update", "submit")]))
        self.upsert(role("r_c", [grant("sales_invoice", "read", "create", "update", "submit", "cancel")]))
        self.assertEqual([("amend" in self.granted(f"bp-r_{r}", "Sales Invoice")) for r in "abc"], [False, False, True])

    def test_deny_41_is_admin_and_chat_flags_give_no_engine_right(self):
        self.upsert(role("plain", [grant("customer", "read")]))
        self.upsert({**role("admin", [grant("customer", "read")]), "isAdmin": True, "canUseChatActions": True})
        self.assertEqual(self.granted("bp-admin", "Customer"), self.granted("bp-plain", "Customer"))
        self.assertEqual({k[1] for k in self.rules("bp-admin")}, {"Customer"})
