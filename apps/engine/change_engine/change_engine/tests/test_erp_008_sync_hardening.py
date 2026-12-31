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
from change_engine.adapter.mapping import RULE_FLAGS, grant_plan_reason
from change_engine.adapter.simulated_frappe import ENGINE_TABLE_COLUMNS, SimulatedUnknownColumn
from change_engine.tests.ci_engine_fake import CaseInsensitiveEngine
from change_engine.adapter.role_scopes import ScopeRefusal, plan_member
from change_engine.adapter.storage import SQLiteAdapterStore
from change_engine.tests.test_bpl_012_engine_adapter import _ctx
from change_engine.tests.test_erp_026_durable_adapter_state import PROVISION
from change_engine.tests.test_sec_022_bpl_032_roles import TENANT, _Base, grant, role, step
from change_engine.adapter.harness import make_old_sample_adapter  # ERP-046: pre-binding refusal off by name (0.1.0 samples on production sites)

SYSTEM = {"kind": "system", "id": "assignments"}
LOGGER = "change_engine.adapter.frappe_backend"
LOST = "lost_shadow_users_switched_off"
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

    def conflict(self, out, *named):
        """Contract 5.9 (ADP-C-082): `scope_conflict`, not retryable, no reasonCode, exactly these details."""
        self.refused(out, "scope_conflict")
        self.assertFalse(out["error"]["retryable"])
        self.assertEqual(out["error"]["messageKey"], "errors.adapter.scope_conflict")
        self.assertEqual(out["error"]["details"], {"fields": ["/members/roleIds"],
                                                   "conflicts": [{"memberRef": r, "entities": e} for r, e in named]})

    def test_mixed_scopes_on_a_shared_type_refuse_the_whole_call(self):
        out = self.sync(2, [("m_aaaaaaaa", "active", ["r_a", "r_b"]), ("m_bbbbbbbb", "active", ["r_a"])])
        self.conflict(out, ("m_aaaaaaaa", ["customer"]))
        self.assertEqual((self.members(), self.backend.synced), ({}, []), "nothing half written")
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"]), ("m_bbbbbbbb", "active", ["r_b"])])["ok"])
        self.assertTrue(self.sync(3, [("m_aaaaaaaa", "active", ["r_a", "r_c"])])["ok"], "disjoint types pass")

    def test_empty_place_values_refuse_at_sync(self):
        self.refused(self.sync(2, [("m_aaaaaaaa", "active", ["r_e"])]), "invalid_request", "scope_values_empty")
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"])])["ok"])

    def test_a_call_of_only_pauses_and_removals_is_never_refused_for_a_conflict(self):
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "disabled", ["r_a", "r_b"]), ("m_bbbbbbbb", "active", [])])["ok"])

    def test_a_mixed_call_is_refused_whole_and_names_the_member_and_the_pause_alone_goes_through(self):
        # review 6567858383 M2: all or nothing per call (contract 5.9); the pause is sent on its own first
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"]), ("m_bbbbbbbb", "active", ["r_b"])])["ok"])
        out = self.sync(3, [("m_aaaaaaaa", "disabled", ["r_a"]), ("m_bbbbbbbb", "active", ["r_a", "r_b"])])
        self.conflict(out, ("m_bbbbbbbb", ["customer"]))
        self.assertEqual(self.members(), {"m_aaaaaaaa": ("active", ["r_a"]), "m_bbbbbbbb": ("active", ["r_b"])})
        self.assertTrue(self.sync(3, [("m_aaaaaaaa", "disabled", ["r_a"])])["ok"])  # the pause alone, as a delta
        self.assertEqual(self.members()["m_aaaaaaaa"], ("disabled", ["r_a"]))

    def test_a_paused_member_listed_with_a_role_that_is_gone_refuses_and_with_no_role_passes(self):
        # contract 5.9 and ADP-C-064: every roleId, a paused member's too, must be an active role
        self.refused(self.sync(2, [("m_aaaaaaaa", "disabled", ["r_gone"])]), "unknown_role")
        self.assertEqual(self.members(), {})
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "disabled", [])])["ok"])

    def test_the_same_member_twice_in_one_call_is_refused_whatever_the_entries_say(self):
        # contract 5.9 "Each member once" (ADP-C-084): before the version, the key and every other check; nothing written
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_a"])])["ok"])
        for twice in ([("m_aaaaaaaa", "disabled", []), ("m_aaaaaaaa", "active", ["r_a"])],
                      [("m_aaaaaaaa", "active", ["r_a"]), ("m_bbbbbbbb", "active", ["r_b"]), ("m_aaaaaaaa", "active", ["r_a"])],
                      [("m_aaaaaaaa", "active", ["r_a", "r_b"]), ("m_aaaaaaaa", "active", ["r_gone"])]):
            for version in (3, 2):  # 2 is stale: the duplicate is answered first
                out = self.sync(version, twice, idempotencyKey="sync_erp008_twice_001")
                self.refused(out, "invalid_request")
                self.assertEqual(out["error"]["details"], {"fields": ["/members/memberRef"]})
        self.assertEqual((self.members(), self.backend.synced), ({"m_aaaaaaaa": ("active", ["r_a"])}, [["m_aaaaaaaa"]]))
        # neither the key nor the version was used up
        out = self.sync(3, [("m_aaaaaaaa", "disabled", [])], idempotencyKey="sync_erp008_twice_001")
        self.assertEqual((out["ok"], out["replayed"], out["result"]["syncVersion"]), (True, False, 3), out)
        self.assertEqual(self.members(), {"m_aaaaaaaa": ("disabled", [])})

    def test_every_member_with_two_ranges_is_named_sorted_and_the_first_100_entities(self):
        site = self.store.get_site("t_alpha")
        many = [f"ent_{n:03d}" for n in range(101, 0, -1)]
        site.config = {**copy.deepcopy(site.config),
                       "entities": [*site.config.get("entities", []), *({"id": e, "fields": []} for e in many)],
                       "roles": [*site.config["roles"],
                                 {"id": "r_wide", "scope": {"type": "company"}, "permissions": [{"entity": e, "actions": ["read"]} for e in many]},
                                 {"id": "r_own", "scope": {"type": "own_records"}, "permissions": [{"entity": e, "actions": ["read"]} for e in many]}]}
        self.store.save_site(site)
        out = self.sync(2, [("m_cccccccc", "active", ["r_b", "r_a"]), ("m_aaaaaaaa", "active", ["r_a"]),
                            ("m_bbbbbbbb", "active", ["r_own", "r_wide"]), ("m_dddddddd", "active", ["r_a", "r_b"])])
        self.conflict(out, ("m_bbbbbbbb", sorted(many)[:100]), ("m_cccccccc", ["customer"]), ("m_dddddddd", ["customer"]))
        self.assertEqual((self.members(), self.backend.synced), ({}, []))
        self.assertTrue(self.sync(2, [("m_bbbbbbbb", "active", ["r_wide"]), ("m_cccccccc", "active", ["r_a"])])["ok"])

    def test_two_entities_kept_in_one_engine_record_count_as_one_and_both_are_named(self):
        # contract 5.9 and review M2: `site_visit` and `site__visit` are both the engine's `Site Visit`
        site = self.store.get_site("t_alpha")
        site.config = {**copy.deepcopy(site.config),
                       "entities": [*site.config.get("entities", []), {"id": "site_visit", "fields": []}, {"id": "site__visit", "fields": []}],
                       "roles": [*site.config["roles"],
                                 {"id": "r_one", "scope": {"type": "company"}, "permissions": [{"entity": "site_visit", "actions": ["read"]}]},
                                 {"id": "r_two", "scope": {"type": "own_records"}, "permissions": [{"entity": "site__visit", "actions": ["read"]}]},
                                 {"id": "r_three", "scope": {"type": "company"}, "permissions": [{"entity": "site__visit", "actions": ["read"]}]}]}
        self.store.save_site(site)
        self.conflict(self.sync(2, [("m_aaaaaaaa", "active", ["r_one", "r_two"])]), ("m_aaaaaaaa", ["site__visit", "site_visit"]))
        self.assertTrue(self.sync(2, [("m_aaaaaaaa", "active", ["r_one", "r_three"])])["ok"])  # one range: allowed control

    def test_the_order_is_stale_version_then_unknown_role_then_two_ranges(self):
        self.assertTrue(self.sync(5, [("m_aaaaaaaa", "active", ["r_a"])])["ok"])
        mixed, gone = ("m_bbbbbbbb", "active", ["r_a", "r_b"]), ("m_cccccccc", "disabled", ["r_gone"])
        self.refused(self.sync(5, [mixed, gone]), "stale_sync_version")
        self.refused(self.sync(6, [mixed, gone]), "unknown_role")
        self.conflict(self.sync(6, [mixed]), ("m_bbbbbbbb", ["customer"]))
        self.assertTrue(self.sync(6, [("m_bbbbbbbb", "active", ["r_a"])])["ok"])  # none of the three used the version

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
        # review 6567657782 on #1203, point 1; M3 of review 6567903311: a field with a rule on the role's type is put aside,
        # so the step the engine is given for that role carries `_quarantinedHides`, which the planner refuses
        site = self.store.get_site("t_alpha")
        site.retained = {**site.retained, "/entities/supplier/fields/secret": {
            "state": "quarantined", "definition": {"id": "secret", "type": "string", "visibleToRoles": ["owner"]}}}
        self.store.save_site(site)
        site = self.store.get_site("t_alpha")
        stored = next(r for r in site.config["roles"] if r["id"] == "r_c")
        given = ChangeEngineAdapter._engine_role_step(site, step("role.upsert", "r_c", stored),
                                                      ChangeEngineAdapter._quarantined_rules(site))
        engine_defn = given["params"]["definition"]
        self.assertEqual(engine_defn["permissions"][0]["_quarantinedHides"], ["secret"])  # not vacuous
        with self.assertRaises(ScopeRefusal) as err:  # what planning from the step would do
            plan_member({**site.config, "roles": [engine_defn]}, ["r_c"])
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

    def test_deny_08_an_action_outside_the_table_is_blocked_at_plan(self):
        site = self.store.get_site("t_alpha")
        defn = {"id": "r_f", "scope": {"type": "company"}, "permissions": [{"entity": "customer", "actions": ["read", "fly"]}]}
        st = {"kind": "role.upsert", "pointer": "/roles/r_f", "subject": {"kind": "role", "id": "r_f", "parents": []},
              "params": {"definition": defn}, "ddlImpact": "none"}
        self.assertEqual(self.adapter._judge(site, st, set())[:2], ("blocked", "unsupported_value_type"))
        self.assertEqual(grant_plan_reason(defn, set()), "unsupported_value_type")
        ok = {**defn, "permissions": [{"entity": "customer", "actions": ["read", "export"]}]}  # allowed control
        self.assertIsNone(grant_plan_reason(ok, set()))
        self.assertNotEqual(self.adapter._judge(site, {**st, "params": {"definition": ok}}, set())[0], "blocked")

    def test_deny_02_an_artifact_naming_a_user_or_an_assignment_refuses_at_plan(self):
        from change_engine.tests.test_erp_012_frappe_adapter import _make_initial_build

        adapter = make_old_sample_adapter()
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
        adapter = make_old_sample_adapter(frappe_backend=backend)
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

    def test_a_rule_the_engine_did_not_store_refuses_with_its_effects_flagged(self):
        # review 6567858383 L2: this engine has no transaction; the rollback itself is shown in TransactionalEngine below
        with mock.patch.object(FrappeRuntimeBackend, "_write_rules", lambda self, f, plan: None):
            with self.assertRaises(FrappeBackendError) as err:
                self.upsert(role("clerk", [grant("customer", "read")]))
        self.assertEqual(err.exception.code, "postcondition_failed")
        self.assertFalse(err.exception.side_effect_free)
        self.upsert(role("clerk", [grant("customer", "read")]))  # allowed control
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_the_read_back_selects_only_columns_the_pinned_engine_has(self):
        # B1 of review 6567903311: the simulator refuses an unknown column as the engine does
        self.assertLessEqual({*RULE_FLAGS, "if_owner", "permlevel", "role", "parent", "name"}, ENGINE_TABLE_COLUMNS["Custom DocPerm"])
        self.assertNotIn("set_user_permissions", RULE_FLAGS)
        with self.assertRaises(SimulatedUnknownColumn):
            self.engine.get_all("Custom DocPerm", filters={"role": "x"}, fields=["set_user_permissions"])
        self.upsert(role("clerk", [grant("customer", "read")]))  # allowed control: the read-back runs on this engine
        self.run_step(step("role.disable", "clerk"))
        self.assertEqual(self.granted("bp-clerk", "Customer"), set())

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

    def test_a_failed_clear_tries_every_user_and_leaves_every_written_user_disabled(self):
        # M1 of reviews 6567858383 and 6567903311; the failure is on a user who is not the last one
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        listed = {"m_aaaa0001": {"status": "active", "roleIds": ["sales_rep"]},
                  "m_bbbb0001": {"status": "active", "roleIds": ["sales_rep"]}}
        tried, real = [], self.engine.clear_cache

        def failing(user=None, doctype=None):
            tried.append(user or doctype)
            if user == shadow_user_email("m_aaaa0001"):
                raise RuntimeError("cache down")
            return real(user, doctype)
        real_set = self.engine.db.set_value

        def set_value(doctype, *args, **kwargs):  # the engine's set_value clears a cache first, which is down
            if doctype == "User":
                raise RuntimeError("cache down")
            return real_set(doctype, *args, **kwargs)
        with mock.patch.object(self.engine, "clear_cache", failing), mock.patch.object(self.engine.db, "set_value", set_value), \
                self.assertRaises(FrappeBackendError) as err:
            self.sync(listed)
        self.assertEqual(err.exception.code, "engine_unavailable")
        self.assertEqual([t for t in tried if "@" in str(t)], [shadow_user_email("m_aaaa0001"), shadow_user_email("m_bbbb0001")])
        users = {u["name"]: int(u["enabled"]) for u in self.engine.rows("User")}
        self.assertEqual({users[shadow_user_email(r)] for r in listed}, {0})
        again = self.sync(listed)  # the same call again brings everybody back
        self.assertEqual({again[shadow_user_email(r)][0] for r in listed}, {1})

    # #1207 (contract 5.9, "`full` mode disables every shadow user not listed"): also a shadow user the store never knew
    def put_users(self, users):
        rows = self.engine.current_site_db().rows["tabUser"]
        for name, (enabled, roles) in users.items():
            rows[name] = {"doctype": "User", "name": name, "email": name, "enabled": enabled,
                          "roles": [{"role": r} for r in roles]}

    def shadow_case(self):
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        hexes = "0123456789abcdef"
        lost = {f"mem_{c * 16}@shadow.internal.invalid": state for c, state in
                (("a", (1, ["bp-sales_rep"])), ("b", (0, ["bp-sales_rep"])), ("c", (0, [])), ("d", (1, [])))}
        others = {name: (1, ["bp-sales_rep"]) for name in (
            "Administrator", "Guest", "owner@example.com", "agent_ops@example.com",
            f"memx{hexes}@shadow.internal.invalid", f"mem_{hexes[:15]}@shadow.internal.invalid",
            f"mem_{hexes}0@shadow.internal.invalid", f"mem_{hexes[:15]}g@shadow.internal.invalid",
            f"MEM_{hexes.upper()}@SHADOW.INTERNAL.INVALID", f"mem_{hexes}@shadow.internal.invalid.example.com",
            f"xmem_{hexes}@shadow.internal.invalid")}
        self.put_users({**lost, **others})
        return lost, others

    def test_a_full_sync_disables_every_shadow_user_it_does_not_list_and_no_other_user(self):
        lost, others = self.shadow_case()
        site = self.engine.current_site_db()
        site.cleared_caches.clear()
        users = self.sync({"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}}, mode="full")
        self.assertEqual({n: users[n] for n in lost}, dict.fromkeys(lost, (0, [])), "disabled, no role")
        self.assertEqual({n: users[n] for n in others}, {n: (1, [{"role": "bp-sales_rep"}]) for n in others})
        self.assertEqual(users[shadow_user_email("m_rep00001")], (1, [{"role": "bp-sales_rep"}]))  # allowed control
        self.assertEqual(sorted(c for c in site.cleared_caches if "@" in str(c)),
                         sorted([*lost, shadow_user_email("m_rep00001")]), "every one cleared, a clean one too")

    def test_a_delta_sync_leaves_every_shadow_user_it_does_not_list(self):
        lost, _others = self.shadow_case()
        before = {u["name"]: (u["enabled"], u["roles"]) for u in self.engine.rows("User")}
        users = self.sync({"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}})
        self.assertEqual({n: users[n] for n in lost}, {n: before[n] for n in lost})

    def test_the_shadow_users_are_read_in_one_query_for_1000_members(self):
        self.shadow_case()
        listed = {f"m_{i:08d}": {"status": "active", "roleIds": ["sales_rep"]} for i in range(1000)}
        real, reads = self.engine.db.sql, []

        def sql(query, *args, **kwargs):
            reads.append("tabHas Role" in query)
            return real(query, *args, **kwargs)
        with mock.patch.object(self.engine.db, "sql", sql):
            users = self.sync(listed, mode="full")
            self.assertEqual(reads.count(True), 1)
            self.sync(listed)
        self.assertEqual(reads.count(True), 1, "a delta reads none")
        self.assertEqual(sum(1 for e, _r in users.values() if e), 1000 + 11)

    def test_a_failed_read_of_the_shadow_users_fails_the_full_sync_with_nothing_written(self):
        lost, _others = self.shadow_case()
        real = self.engine.db.sql

        def sql(query, *args, **kwargs):
            if "tabHas Role" in query:
                raise RuntimeError("read failed")
            return real(query, *args, **kwargs)
        with mock.patch.object(self.engine.db, "sql", sql):
            with self.assertRaises(FrappeBackendError) as err:
                self.sync({"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}}, mode="full")
            self.assertEqual(err.exception.code, "engine_unavailable")
            with self.assertRaises(FrappeBackendError) as err:  # the order stays: an unknown role is refused first
                self.sync({"m_rep00001": {"status": "active", "roleIds": ["no_such_role"]}}, mode="full")
            self.assertEqual(err.exception.code, "unknown_role")
        users = {u["name"]: (u["enabled"], u["roles"]) for u in self.engine.rows("User")}
        self.assertNotIn(shadow_user_email("m_rep00001"), users, "nothing written")
        self.assertEqual(users[next(iter(lost))], (1, [{"role": "bp-sales_rep"}]))

    def test_a_failed_clear_of_a_shadow_user_is_cleared_again_by_the_next_full(self):
        lost, _others = self.shadow_case()
        clean = "mem_" + "c" * 16 + "@shadow.internal.invalid"  # already disabled with no role: never saved
        site, real = self.engine.current_site_db(), self.engine.clear_cache

        def failing(user=None, doctype=None):
            if user == clean:
                raise RuntimeError("cache down")
            return real(user, doctype)
        member = {"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}}
        with mock.patch.object(self.engine, "clear_cache", failing), self.assertRaises(FrappeBackendError):
            self.sync(member, mode="full")
        users = {u["name"]: int(u["enabled"]) for u in self.engine.rows("User")}
        self.assertEqual({users[n] for n in lost}, {0})
        site.cleared_caches.clear()
        self.sync(member, mode="full")
        self.assertIn(clean, site.cleared_caches)

    # #950 comment 8245445366, point 3: one log line with the tenant, the site and how many, opaque ids only
    def lost_lines(self, fn):
        with self.assertLogs(LOGGER, "WARNING") as logs:
            fn()
        return [line for line in logs.output if LOST in line]

    def test_a_full_that_switches_off_enabled_lost_users_logs_how_many_and_no_name(self):
        self.shadow_case()  # lost: a (enabled, role), b (off, role), c (off, none), d (enabled, none)
        member = {"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}}
        lines = self.lost_lines(lambda: self.sync(member, mode="full"))
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("WARNING:"), lines)
        self.assertIn(f"tenant={TENANT} site=ci.localhost count=2;", lines[0], "only the two that could act")
        for word in ("mem_", "@", "shadow.internal", "m_rep", "Member ", "sales_rep"):
            self.assertNotIn(word, lines[0])
        with self.assertNoLogs(LOGGER, "WARNING"):  # allowed control: nothing left to switch off
            self.sync(member, mode="full")

    def test_no_line_for_a_delta_or_for_lost_users_that_could_not_act(self):
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        self.put_users({"mem_" + "b" * 16 + "@shadow.internal.invalid": (0, ["bp-sales_rep"]),
                        "mem_" + "c" * 16 + "@shadow.internal.invalid": (0, [])})
        member = {"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}}
        with self.assertNoLogs(LOGGER, "WARNING"):
            self.sync(member, mode="full")
        self.shadow_case()
        with self.assertNoLogs(LOGGER, "WARNING"):
            self.sync(member)

    def test_the_line_is_written_although_a_cache_clear_fails_after_the_commit(self):
        self.shadow_case()
        real = self.engine.clear_cache

        def failing(user=None, doctype=None):
            if "@" in str(user):
                raise RuntimeError("cache down")
            return real(user, doctype)
        member = {"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}}
        with mock.patch.object(self.engine, "clear_cache", failing):
            lines = self.lost_lines(lambda: self.assertRaises(FrappeBackendError, self.sync, member, "full"))
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("count=2;", lines[0])

    def test_a_failed_user_write_logs_nothing(self):
        self.shadow_case()
        real = self.engine.get_doc

        def get_doc(*args, **kwargs):
            if args and args[0] == "User" and str(args[1]).startswith("mem_aaaa"):
                raise RuntimeError("engine write failed")
            return real(*args, **kwargs)
        with mock.patch.object(self.engine, "get_doc", get_doc), self.assertNoLogs(LOGGER, "WARNING"), \
                self.assertRaises(FrappeBackendError):
            self.sync({"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}}, mode="full")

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


class _TxEngine(CaseInsensitiveEngine):
    """The simulated engine with a transaction: a commit keeps the rows, a rollback puts back the last committed ones.
    Commits, rollbacks and cache clears are logged in order (review 6567858383 L2, M3 of review 6567903311)."""

    def __init__(self, site_name):
        super().__init__(site_name)
        self.log = []
        self._kept = copy.deepcopy(self.current_site_db().rows)
        self.db.commit = self._commit
        self.db.rollback = self._rollback

    def _commit(self):
        self.log.append("commit")
        self._kept = copy.deepcopy(self.current_site_db().rows)

    def _rollback(self):
        self.log.append("rollback")
        rows = self.current_site_db().rows
        rows.clear()
        rows.update(copy.deepcopy(self._kept))

    def clear_cache(self, user=None, doctype=None):
        self.log.append(("clear", doctype or user))
        super().clear_cache(user, doctype)


class ReadBackOnATransactionalEngine(_Base):
    """The read-back runs before the commit, row by row, on every planned row, setter and level; a difference rolls back
    and clears the touched types. Each test goes red when its guard is taken out."""

    def setUp(self):
        super().setUp()
        self.engine = _TxEngine("ci.localhost")

    def doc_rows(self):
        return self.engine.current_site_db().rows["tabCustom DocPerm"]

    def with_after_write(self, change):
        real = FrappeRuntimeBackend._write_rules

        def write(backend, f, plan):
            real(backend, f, plan)
            change(plan)
        return mock.patch.object(FrappeRuntimeBackend, "_write_rules", write)

    def refused_and_put_back(self, fn):
        before = copy.deepcopy(self.engine.current_site_db().rows)
        self.engine.log.clear()
        with self.assertRaises(FrappeBackendError) as err:
            fn()
        self.assertEqual((err.exception.code, err.exception.details.get("reasonCode")), ("postcondition_failed", "rule_readback"))
        self.assertNotIn("commit", self.engine.log, "read back before the commit")
        self.assertIn("rollback", self.engine.log)
        after_rollback = self.engine.log[self.engine.log.index("rollback"):]
        self.assertTrue(any(isinstance(e, tuple) for e in after_rollback), "touched types cleared after the rollback")
        self.assertEqual(self.engine.current_site_db().rows, before, "rolled back")

    def test_a_stray_unrestricted_row_beside_an_own_records_row_refuses_and_rolls_back(self):
        def stray(plan):
            if plan["doctype"] == "Customer":
                self.engine.get_doc({"doctype": "Custom DocPerm", "parent": "Customer", "role": "bp-rep", "permlevel": 0,
                                     "read": 1, "if_owner": 0}).insert(ignore_permissions=True)
        with self.with_after_write(stray):
            self.refused_and_put_back(lambda: self.upsert(role("rep", [grant("customer", "read")], scope="own_records")))
        self.upsert(role("rep", [grant("customer", "read")], scope="own_records"))  # allowed control
        self.assertEqual(self.rules("bp-rep", "Customer")[("bp-rep", "Customer", 0)]["if_owner"], 1)

    def test_a_stray_extra_level_refuses(self):
        def stray(plan):
            self.engine.get_doc({"doctype": "Custom DocPerm", "parent": plan["doctype"], "role": "bp-clerk", "permlevel": 3,
                                 "read": 1}).insert(ignore_permissions=True)
        with self.with_after_write(stray):
            self.refused_and_put_back(lambda: self.upsert(role("clerk", [grant("customer", "read")])))

    def test_a_lost_owner_only_flag_refuses(self):
        def flip(plan):
            for r in self.doc_rows().values():
                if r.get("role") == "bp-rep":
                    r["if_owner"] = 0
        with self.with_after_write(flip):
            self.refused_and_put_back(lambda: self.upsert(role("rep", [grant("customer", "read")], scope="own_records")))

    def test_a_role_disable_is_read_back_too(self):
        self.upsert(role("clerk", [grant("customer", "read")]))
        with mock.patch.object(FrappeRuntimeBackend, "_write_rules", lambda self, f, plan: None):
            self.refused_and_put_back(lambda: self.run_step(step("role.disable", "clerk")))
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})
        self.assertEqual(self.roles()["bp-clerk"]["disabled"], 0)
        self.run_step(step("role.disable", "clerk"))  # allowed control
        self.assertEqual(self.granted("bp-clerk", "Customer"), set())

    def test_another_role_s_lost_level_row_and_a_lost_level_setter_refuse(self):
        self.add_entity("widget", "cost", "note")
        self.upsert(role("reader", [grant("widget", "read")]))

        def drop_other(plan):
            for r in self.doc_rows().values():
                if r.get("role") == "bp-reader" and int(r.get("permlevel") or 0) >= 1:
                    r["read"] = 0
        with self.with_after_write(drop_other):
            self.refused_and_put_back(lambda: self.upsert(role("hider", [grant("widget", "read", hidden=("cost",))])))
        with mock.patch.object(self.engine, "make_property_setter", lambda *a, **k: None):
            self.refused_and_put_back(lambda: self.upsert(role("hider", [grant("widget", "read", hidden=("cost",))])))
        self.upsert(role("hider", [grant("widget", "read", hidden=("cost",))]))  # allowed control
        lvl = self.level("Widget", "custom_cost")
        self.assertGreaterEqual(lvl, 1)
        self.assertEqual((self.granted("bp-reader", "Widget", lvl), self.granted("bp-hider", "Widget", lvl)), ({"read"}, set()))

    def test_another_role_s_row_added_after_the_plan_refuses(self):
        # fix round 2: a managed row of another role that was not there when the write planned, at a level it does not set
        def stray(plan):
            if plan["doctype"] == "Customer":
                self.assertNotIn(("bp-other", 0), plan["target"])
                self.engine.get_doc({"doctype": "Custom DocPerm", "parent": "Customer", "role": "bp-other", "permlevel": 0,
                                     "read": 1}).insert(ignore_permissions=True)
        with self.with_after_write(stray):
            self.refused_and_put_back(lambda: self.upsert(role("clerk", [grant("customer", "read")])))

    def test_another_role_s_cleared_row_left_set_refuses(self):
        # fix round 2: unhiding a field frees its level; the reader's old level row is cleared by the plan and must stay 0
        self.add_entity("widget", "cost", "note")
        self.upsert(role("reader", [grant("widget", "read")]))
        self.upsert(role("hider", [grant("widget", "read", hidden=("cost",))]))
        lvl = self.level("Widget", "custom_cost")
        self.assertEqual(self.granted("bp-reader", "Widget", lvl), {"read"})

        def set_back(plan):
            if plan["doctype"] == "Widget":
                self.assertIn(("bp-reader", lvl), {(r["role"], int(r["permlevel"])) for r in plan["clear"]})
                for r in self.doc_rows().values():
                    if r.get("role") == "bp-reader" and int(r.get("permlevel") or 0) == lvl:
                        r["read"] = 1
        with self.with_after_write(set_back):
            self.refused_and_put_back(lambda: self.upsert(role("hider", [grant("widget", "read")])))
        self.upsert(role("hider", [grant("widget", "read")]))  # allowed control
        self.assertEqual((self.level("Widget", "custom_cost"), self.granted("bp-reader", "Widget", lvl)), (0, set()))

    def test_a_select_set_on_a_planned_row_refuses(self):
        # fix round 2: `select` is one of the rule columns read back (B1 of review 6567903311)
        def select(plan):
            for r in self.doc_rows().values():
                if r.get("role") == "bp-clerk":
                    r["select"] = 1
        with self.with_after_write(select):
            self.refused_and_put_back(lambda: self.upsert(role("clerk", [grant("customer", "read")])))

    def test_each_written_user_is_cleared_after_the_commit(self):
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        self.engine.log.clear()
        self.backend.sync_members(TENANT, [{"memberRef": "m_rep00001"}], "delta",
                                  {"m_rep00001": {"status": "active", "roleIds": ["sales_rep"]}})
        email = shadow_user_email("m_rep00001")
        self.assertLess(self.engine.log.index("commit"), self.engine.log.index(("clear", email)))


    def test_a_failed_user_write_rolls_back_and_clears_the_users_written_before_it(self):
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        site = self.engine.current_site_db()
        plain, second = site.upsert_doc, shadow_user_email("m_bbbb0001")

        def upsert_doc(data, is_insert):
            if data.get("doctype") == "User" and data.get("email") == second:
                raise RuntimeError("engine write failed")
            return plain(data, is_insert)
        site.upsert_doc = upsert_doc
        self.engine.log.clear()
        with self.assertRaises(FrappeBackendError):
            self.backend.sync_members(TENANT, [{"memberRef": "m_aaaa0001"}, {"memberRef": "m_bbbb0001"}], "delta",
                                      {r: {"status": "active", "roleIds": ["sales_rep"]} for r in ("m_aaaa0001", "m_bbbb0001")})
        log = self.engine.log
        self.assertNotIn("commit", log)
        self.assertIn(("clear", shadow_user_email("m_aaaa0001")), log[log.index("rollback"):])
        self.assertNotIn(shadow_user_email("m_aaaa0001"), {u["name"] for u in self.engine.rows("User")}, "rolled back")


class FailedCommitOnATransactionalEngine(_Base):
    """Fix round 2 (the Medium of review round 2): the engine's `commit()` runs queued after-commit jobs after the SQL
    commit, so it can raise when the rows are already kept, or raise before keeping them. Either way no user this call
    wrote stays enabled without the store knowing it, and the same call again brings everyone back. The engine's
    rollback drops the jobs still queued, as this test engine does."""

    OLD, NEW = "m_old00001", "m_new00001"

    def setUp(self):
        super().setUp()
        self.engine = _TxEngine("ci.localhost")
        self.upsert(role("sales_rep", [grant("customer", "read")]))
        self.listed = {r: {"status": "active", "roleIds": ["sales_rep"]} for r in (self.OLD, self.NEW)}
        self.sync({self.OLD: self.listed[self.OLD]})
        self.jobs, self.before, self.raised = [], False, []
        keep, put_back = self.engine.db.commit, self.engine.db.rollback

        def commit():
            if self.before:
                self.before = False
                self.raised.append(RuntimeError("before the commit"))
                raise self.raised[-1]
            keep()
            while self.jobs:  # one queued after-commit job per saved user, the first that raises stops the run
                self.raised.append(RuntimeError(f"after-commit job {self.jobs.pop(0)}"))
                raise self.raised[-1]

        def rollback():
            self.jobs.clear()
            put_back()
        self.engine.db.commit, self.engine.db.rollback = commit, rollback

    def sync(self, listed):
        self.backend.sync_members(TENANT, [{"memberRef": r} for r in listed], "delta", listed)

    def enabled(self):
        """`enabled` as the database holds it once this session ends: what was not committed is gone."""
        self.engine.db.rollback()
        users = {u["name"]: int(u["enabled"]) for u in self.engine.rows("User")}
        return {r: users.get(shadow_user_email(r)) for r in (self.OLD, self.NEW)}

    def failed_sync(self):
        with self.assertRaises(FrappeBackendError) as err:
            self.sync(self.listed)
        self.assertEqual(err.exception.code, "engine_unavailable")
        return err.exception

    def test_a_commit_that_raises_after_keeping_the_rows_leaves_every_written_user_disabled(self):
        self.jobs[:] = [1, 2]  # the second job is still queued after the first raised
        self.engine.log.clear()
        self.failed_sync()
        self.assertEqual(self.engine.log.count("commit"), 2, "the failed commit, then the disabling's")
        self.assertEqual(len(self.raised), 1, "the rollback dropped the job still queued")
        self.assertEqual(self.enabled(), {self.OLD: 0, self.NEW: 0})
        self.sync(self.listed)  # the same call again brings everybody back
        self.assertEqual(self.enabled(), {self.OLD: 1, self.NEW: 1})

    def test_when_every_commit_raises_after_keeping_the_disabling_is_kept_and_the_first_error_raised(self):
        jobs = self.jobs
        keep = self.engine.db.commit

        def always():
            jobs[:] = ["again"]
            keep()
        self.engine.db.commit = always
        err = self.failed_sync()
        self.assertEqual(self.enabled(), {self.OLD: 0, self.NEW: 0})
        self.assertEqual(len(self.raised), 2)
        self.assertIn(self.raised[0], (err.__cause__, err.__context__))

    def test_a_failed_commit_then_a_failed_clear_raises_the_commit_s_error(self):
        self.jobs[:] = [1]
        real = self.engine.clear_cache

        def clear(user=None, doctype=None):
            if "@" in str(user):
                raise RuntimeError("cache down")
            return real(user, doctype)
        with mock.patch.object(self.engine, "clear_cache", clear):
            err = self.failed_sync()
        self.assertIs(err.__cause__ or err.__context__, self.raised[0])
        self.assertEqual(self.enabled(), {self.OLD: 0, self.NEW: 0})

    def test_a_commit_that_raises_after_keeping_logs_the_lost_user_once_after_the_disabling(self):
        lost = "mem_" + "a" * 16 + "@shadow.internal.invalid"
        self.engine.current_site_db().rows["tabUser"][lost] = {"doctype": "User", "name": lost, "email": lost,
                                                                "enabled": 1, "roles": [{"role": "bp-sales_rep"}]}
        self.engine.db.commit()
        self.jobs[:] = [1]
        with self.assertLogs(LOGGER, "WARNING") as logs, self.assertRaises(FrappeBackendError):
            self.backend.sync_members(TENANT, [{"memberRef": r} for r in self.listed], "full", self.listed)
        self.assertEqual([line for line in logs.output if LOST in line],
                         [f"WARNING:{LOGGER}:{LOST}: tenant={TENANT} site=ci.localhost count=1; a full member sync "
                          "switched off enabled shadow users the member store does not hold"])
        self.engine.db.rollback()
        self.assertEqual(int(self.engine.current_site_db().rows["tabUser"][lost]["enabled"]), 0)

    def test_a_commit_that_raises_before_keeping_anything_keeps_no_new_user_and_disables_the_others(self):
        self.before = True
        self.failed_sync()
        # the new user's rows were never kept; the member who was right before is switched off (fail safe)
        self.assertEqual(self.enabled(), {self.OLD: 0, self.NEW: None})
        self.sync(self.listed)  # the same call again brings everybody back
        self.assertEqual(self.enabled(), {self.OLD: 1, self.NEW: 1})


class FailedRoleCommitOnATransactionalEngine(_Base):
    """Fix round 2: a role write whose commit raises (kept or not) leaves the role with all-zero rules, so no holder keeps
    a right the store does not show; a later write of the role writes them again. A refused read-back zeroes nothing."""

    def setUp(self):
        super().setUp()
        self.engine = _TxEngine("ci.localhost")
        self.upsert(role("clerk", [grant("customer", "read")]))
        self.fault, self.down = None, set()
        keep, clear = self.engine.db.commit, self.engine.clear_cache

        def commit():
            fault, self.fault = self.fault, None
            if fault == "before":
                raise RuntimeError("before the commit")
            keep()
            if fault == "after":
                raise RuntimeError("after-commit job")
            if fault == "clear":
                self.down.add("Customer")

        def clear_cache(user=None, doctype=None):
            clear(user, doctype)  # logged first, so the attempt shows
            if doctype in self.down:
                raise RuntimeError("cache down")
        self.engine.db.commit, self.engine.clear_cache = commit, clear_cache
        self.wider = role("clerk", [grant("customer", "read", "create"), grant("item", "read")])

    def kept_rules(self):
        self.engine.db.rollback()
        return {(k[1], k[2]): {f for f, v in row.items() if v} for k, row in self.rules("bp-clerk").items()}

    def test_a_commit_that_raises_after_keeping_a_wider_rule_leaves_the_role_with_no_right(self):
        self.fault = "after"
        self.engine.log.clear()
        with self.assertRaises(Exception):
            self.upsert(self.wider)
        log = self.engine.log
        last = len(log) - 1 - log[::-1].index("commit")
        self.assertEqual(log.count("commit"), 2, "the failed commit, then the zeroing's")
        self.assertTrue({("clear", "Customer"), ("clear", "Item")} <= set(log[last:]), "cleared after the zeroing")
        rules = self.kept_rules()
        self.assertIn(("Item", 0), rules, "the wider rows were kept by the commit")
        self.assertEqual(set().union(*rules.values()), set())
        self.upsert(self.wider)  # a later write of the role writes its rules again
        self.assertEqual((self.granted("bp-clerk", "Customer"), self.granted("bp-clerk", "Item")),
                         ({"read", "create"}, {"read"}))

    def test_the_zeroing_touches_only_the_failed_role(self):
        # #1207 check, Low: another managed role on the same types keeps every rule row (a zeroing of every role fails)
        self.upsert(role("viewer", [grant("customer", "read"), grant("item", "read")]))
        before = self.rules("bp-viewer")
        self.fault = "after"
        with self.assertRaises(Exception):
            self.upsert(self.wider)
        self.assertEqual(set().union(*self.kept_rules().values()), set(), "the failed role is zeroed")
        self.assertEqual(self.rules("bp-viewer"), before)
        self.assertEqual((self.granted("bp-viewer", "Customer"), self.granted("bp-viewer", "Item")), ({"read"}, {"read"}))

    def test_a_failed_type_clear_after_the_commit_leaves_the_role_with_no_right(self):
        self.fault = "clear"  # the commit keeps the wider rows, then every clear of Customer fails
        self.engine.log.clear()
        with self.assertRaises(Exception):
            self.upsert(self.wider)
        log = self.engine.log
        last = len(log) - 1 - log[::-1].index("commit")
        self.assertEqual(log.count("commit"), 2, "the write's commit, then the zeroing's")
        self.assertIn(("clear", "Item"), log[last:], "the other type is cleared although Customer's clear fails")
        self.assertEqual(set().union(*self.kept_rules().values()), set())

    def test_a_commit_that_raises_before_keeping_takes_the_old_rule_away_too(self):
        self.fault = "before"
        with self.assertRaises(Exception):
            self.upsert(self.wider)
        rules = self.kept_rules()
        self.assertNotIn(("Item", 0), rules, "nothing of the failed write was kept")
        self.assertEqual(rules[("Customer", 0)], set(), "fail safe: the old read is taken away as well")

    def test_a_disable_whose_commit_raises_after_keeping_tries_every_type_after_a_failed_clear(self):
        # #1207 review Low 1: the clear after the rollback tries each type on its own; the commit's error still raises
        self.upsert(self.wider)
        keep = self.engine.db.commit

        def commit():  # keeps the rows, then the cache of Customer goes down and an after-commit job raises
            keep()
            self.down.add("Customer")
            raise RuntimeError("after-commit job")
        self.engine.db.commit = commit
        self.engine.log.clear()
        with self.assertRaises(FrappeBackendError) as err:
            self.run_step(step("role.disable", "clerk"))
        self.assertEqual(repr(err.exception.__cause__), "RuntimeError('after-commit job')", "the commit's error")
        log = self.engine.log
        after = log[log.index("rollback"):]
        self.assertIn(("clear", "Item"), after, "the other type is cleared although Customer's clear fails")
        self.assertIn(("clear", "Customer"), after)

    def test_a_refused_read_back_zeroes_nothing(self):
        with mock.patch.object(FrappeRuntimeBackend, "_write_rules", lambda self, f, plan: None):
            with self.assertRaises(FrappeBackendError):
                self.upsert(self.wider)
        self.assertEqual(self.kept_rules(), {("Customer", 0): {"read"}})


class FailedClearAtTheAdapter(unittest.TestCase):
    """M1 of reviews 6567858383 and 6567903311, end to end: a failed user cache clear after the engine commit leaves no
    user enabled that the store does not know, and the same call again brings everybody back."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
        env.start()
        self.addCleanup(env.stop)
        from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
        from change_engine.tests.test_erp_012_frappe_adapter import _provision_and_build

        self.sim = SimulatedFrappeRuntime()
        backend = FrappeRuntimeBackend(frappe_factory=lambda: self.sim, auto_create_sites=True, offline_ddl_simulator=True)
        self.adapter = make_old_sample_adapter(frappe_backend=backend)
        _provision_and_build(self.adapter, "t_alpha")
        from change_engine.adapter.mapping import engine_role_name
        self.sim.sites["t-alpha.localhost"].doctype_meta["Item"]["perms"][engine_role_name("sales_rep")] = {"read": 1}
        self.assertTrue(self.sync("sync_erp008_m1_00001", 1, ["m_old00001"])["ok"])

    def sync(self, key, version, refs):
        return self.adapter.call("sync_members", _ctx("t_alpha", service="identity"), {
            "idempotencyKey": key, "mode": "full", "syncVersion": version,
            "members": [{"memberRef": r, "status": "active", "roleIds": ["sales_rep"]} for r in refs]})

    def enabled(self, ref):
        row = self.sim.sites["t-alpha.localhost"].rows["tabUser"].get(shadow_user_email(ref)) or {}
        return int(row.get("enabled") or 0)

    def acts(self, ref):
        try:
            self.adapter._execute_as_caller("t_alpha", {"service": "operate_gateway", "onBehalfOf": {"kind": "user", "id": ref}},
                                            lambda f: f.get_list("Item", fields=["item_code"]))
            return True
        except Exception:  # noqa: BLE001 - only refused or not matters
            return False

    def failing_clear(self):
        real = self.sim.clear_cache

        def clear(user=None, doctype=None):
            if user == shadow_user_email("m_new00001"):
                raise RuntimeError("cache down")
            return real(user, doctype)
        return mock.patch.object(self.sim, "clear_cache", clear)

    def test_the_disabling_write_needs_no_cache(self):
        # the engine's set_value clears a document cache before its update; with the cache down it would fail too
        real_set = self.sim.db.set_value

        def set_value(doctype, *args, **kwargs):
            if doctype == "User":
                raise RuntimeError("cache down")
            return real_set(doctype, *args, **kwargs)
        with self.failing_clear(), mock.patch.object(self.sim.db, "set_value", set_value):
            self.assertFalse(self.sync("sync_erp008_m1_00002", 2, ["m_new00001", "m_old00001"])["ok"])
        self.assertEqual((self.enabled("m_new00001"), self.acts("m_new00001")), (0, False))

    def test_a_full_snapshot_without_the_new_member_leaves_it_unable_to_act(self):
        self.assertTrue(self.acts("m_old00001"))  # allowed control
        with self.failing_clear():
            out = self.sync("sync_erp008_m1_00002", 2, ["m_new00001", "m_old00001"])
        self.assertEqual(out["error"]["code"], "engine_unavailable", out)
        self.assertNotIn("m_new00001", self.adapter.store.get_members("t_alpha"))
        self.assertEqual((self.enabled("m_new00001"), self.acts("m_new00001")), (0, False))
        self.assertTrue(self.sync("sync_erp008_m1_00003", 2, ["m_old00001"])["ok"])
        self.assertEqual((self.enabled("m_new00001"), self.acts("m_new00001")), (0, False))
        self.assertTrue(self.acts("m_old00001"))

    def test_the_same_call_again_brings_everybody_back(self):
        with self.failing_clear():
            self.assertFalse(self.sync("sync_erp008_m1_00002", 2, ["m_new00001", "m_old00001"])["ok"])
        self.assertEqual((self.enabled("m_new00001"), self.enabled("m_old00001")), (0, 0))
        self.assertTrue(self.sync("sync_erp008_m1_00002", 2, ["m_new00001", "m_old00001"])["ok"])
        self.assertEqual((self.enabled("m_new00001"), self.acts("m_new00001"), self.acts("m_old00001")), (1, True, True))

    def test_a_new_full_after_a_failed_clear_lets_everybody_act_also_one_counted_unchanged(self):
        # Eldon's side's question 3 (contract 5.9 is silent): `engine_unavailable`, no stored result, the version unused;
        # their store then sends a NEW `full` (new key, next version), and every listed active member with a role acts
        with self.failing_clear():
            out = self.sync("sync_erp008_m1_00002", 2, ["m_new00001", "m_old00001"])
        self.assertEqual((out["error"]["code"], out["error"]["retryable"]), ("engine_unavailable", True), out)
        self.assertEqual(self.adapter.store.get_site("t_alpha").sync_version, 1, "the version was not used up")
        self.assertEqual((self.acts("m_new00001"), self.acts("m_old00001")), (False, False))  # both locked
        out = self.sync("sync_erp008_m1_00003", 3, ["m_new00001", "m_old00001"])
        self.assertEqual((out["ok"], out["replayed"]), (True, False), out)
        self.assertEqual(out["result"], {"syncVersion": 3, "created": 1, "updated": 0, "disabled": 0, "unchanged": 1})
        self.assertEqual((self.acts("m_new00001"), self.acts("m_old00001")), (True, True))
        # no result was stored under the failed call's key: it is free for another input
        out = self.sync("sync_erp008_m1_00002", 4, ["m_old00001"])
        self.assertEqual((out["ok"], out["replayed"]), (True, False), out)


class LostStoreWriteAtTheAdapter(unittest.TestCase):
    """#1207 (check point 4): the engine commits a new member, then the store's own commit fails (or the worker stops), so
    the store never records the member. The next `full` call that leaves the member out switches the user off, takes its
    roles off and clears its cache (contract 5.9: "`full` mode disables every shadow user not listed"); a `delta` call
    leaves it. The answer counts only members the store knows, so a retry of the same call answers the same."""

    setUp = FailedClearAtTheAdapter.setUp
    sync = FailedClearAtTheAdapter.sync
    enabled = FailedClearAtTheAdapter.enabled
    acts = FailedClearAtTheAdapter.acts
    NEW, OLD = "m_new00001", "m_old00001"

    def lose_the_store_write(self):
        """The backend writes and commits the users, then an error inside the store's transaction rolls the store back:
        the same state as a store commit that fails after the engine commit."""
        backend = self.adapter.frappe_backend
        real = backend.sync_members

        def then_fail(*args, **kwargs):
            real(*args, **kwargs)
            raise RuntimeError("store commit lost")
        with mock.patch.object(backend, "sync_members", then_fail):
            self.assertFalse(self.sync("sync_erp008_gap_00002", 2, [self.NEW, self.OLD])["ok"])
        self.assertNotIn(self.NEW, self.adapter.store.get_members("t_alpha"))
        self.assertEqual((self.enabled(self.NEW), self.acts(self.NEW)), (1, True), "the engine kept the new user")

    def user(self, ref):
        row = self.sim.sites["t-alpha.localhost"].rows["tabUser"][shadow_user_email(ref)]
        return int(row["enabled"]), row["roles"]

    def test_the_next_full_that_leaves_the_member_out_switches_it_off(self):
        self.lose_the_store_write()
        cleared = self.sim.sites["t-alpha.localhost"].cleared_caches
        cleared.clear()
        inp = ("sync_erp008_gap_00003", 2, [self.OLD])
        out = self.sync(*inp)
        self.assertEqual(out["result"], {"syncVersion": 2, "created": 0, "updated": 0, "disabled": 0, "unchanged": 1}, out)
        self.assertEqual((self.user(self.NEW), self.acts(self.NEW)), ((0, []), False))
        self.assertIn(shadow_user_email(self.NEW), cleared)
        self.assertTrue(self.acts(self.OLD))  # allowed control
        again = self.sync(*inp)
        self.assertEqual((again["replayed"], again["result"]), (True, out["result"]), "a retry answers the same")

    def test_a_delta_leaves_the_member_and_a_later_full_switches_it_off(self):
        self.lose_the_store_write()
        self.assertTrue(self.adapter.call("sync_members", _ctx("t_alpha", service="identity"), {
            "idempotencyKey": "sync_erp008_gap_00003", "mode": "delta", "syncVersion": 2,
            "members": [{"memberRef": self.OLD, "status": "active", "roleIds": ["sales_rep"]}]})["ok"])
        self.assertTrue(self.acts(self.NEW), "a delta touches only listed members (5.9)")
        self.assertTrue(self.sync("sync_erp008_gap_00004", 3, [self.OLD])["ok"])
        self.assertEqual((self.user(self.NEW), self.acts(self.NEW)), ((0, []), False))

    def test_a_full_that_lists_the_member_again_lets_it_act(self):
        self.lose_the_store_write()
        self.assertTrue(self.sync("sync_erp008_gap_00003", 2, [self.OLD])["ok"])
        out = self.sync("sync_erp008_gap_00004", 3, [self.NEW, self.OLD])
        self.assertEqual(out["result"]["created"], 1, out)
        self.assertEqual((self.user(self.NEW)[0], self.acts(self.NEW)), (1, True))

    def test_a_failed_read_of_the_shadow_users_leaves_the_version_unused_and_the_same_call_then_works(self):
        self.lose_the_store_write()
        real = self.sim.db.sql

        def sql(query, *args, **kwargs):
            if "tabHas Role" in query:
                raise RuntimeError("read failed")
            return real(query, *args, **kwargs)
        with mock.patch.object(self.sim.db, "sql", sql):
            out = self.sync("sync_erp008_gap_00003", 2, [self.OLD])
        self.assertEqual((out["error"]["code"], out["error"]["retryable"]), ("engine_unavailable", True), out)
        self.assertEqual(self.adapter.store.get_site("t_alpha").sync_version, 1)
        self.assertTrue(self.sync("sync_erp008_gap_00003", 2, [self.OLD])["ok"])
        self.assertFalse(self.acts(self.NEW))


class InMemoryActionProbe(unittest.TestCase):
    """ADP-C-066 on the adapter without an engine: an active member with no role cannot act, like a disabled one."""

    def test_an_active_member_without_a_role_cannot_act(self):
        adapter = ChangeEngineAdapter(test_hooks=True, environment="test", store=SQLiteAdapterStore(":memory:"))
        self.assertTrue(adapter.call("provision_site", _ctx(), PROVISION)["ok"])
        site = adapter.store.get_site("t_alpha")
        role_id = "r_c"
        site.config = {**copy.deepcopy(site.config), "roles": [{"id": role_id, "scope": {"type": "company"},
                                                                 "permissions": [{"entity": "supplier", "actions": ["read"]}]}]}
        adapter.store.save_site(site)
        out = adapter.call("sync_members", _ctx(who=SYSTEM), {"idempotencyKey": "sync_erp008_probe_01", "mode": "full",
                           "syncVersion": 2, "members": [{"memberRef": "m_aaaaaaaa", "status": "active", "roleIds": [role_id]},
                                                         {"memberRef": "m_bbbbbbbb", "status": "active", "roleIds": []}]})
        self.assertTrue(out["ok"], out)
        self.assertEqual((adapter.action_probe("t_alpha", "m_aaaaaaaa")["allowed"],
                          adapter.action_probe("t_alpha", "m_bbbbbbbb")["allowed"]), (True, False))
