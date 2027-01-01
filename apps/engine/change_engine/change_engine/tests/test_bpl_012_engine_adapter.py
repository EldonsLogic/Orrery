"""BPL-012 unit tests for change_engine.adapter (SQLite durability, DDL gate, guardrails, production safety)."""
from __future__ import annotations

import copy
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from change_engine.adapter import ChangeEngineHarness, HooksDisabled, make_frappe_adapter, make_harness
from change_engine.adapter import contracts_support as cs
from change_engine.adapter.mapping import (
    bounded_site_lock_key,
    has_prohibited_expression,
    inspect_field_ddl,
    is_protected_entity,
    plan_statements_for_step,
)
from change_engine.adapter.harness import make_old_sample_adapter  # ERP-046: pre-binding refusal off by name (0.1.0 samples on production sites)

REPO_ROOT = Path(__file__).resolve().parents[5]
EXAMPLES_DIR = REPO_ROOT / "contracts" / "examples"


def _ctx(tenant: str = "t_alpha", service: str = "control_plane", who: dict | None = None) -> dict:
    return {
        "contractVersion": "0.1.2",
        "requestId": "01J00000000000000000000001",
        "correlationId": "corr_unit_01",
        "tenantId": tenant,
        "caller": {
            "service": service,
            "onBehalfOf": who if who is not None else {"kind": "user", "id": "usr_owner"},
        },
        "deadlineMs": 30000,
    }


def _seal(art: dict) -> dict:
    art = copy.deepcopy(art)
    if art.get("inverse"):
        art["inverse"] = _seal(art["inverse"])
    digest, art_id = cs.artifact_hashes(art)
    art["artifactId"] = art_id
    art["integrity"] = {"algorithm": "sha256-canonical-json-v1", "contentHash": digest, "signature": None}
    return art


def _load_example(name: str) -> dict:
    return json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))


def _make_initial_build() -> dict:
    bp = _load_example("blueprint-trading-minimal.json")
    customer = copy.deepcopy(next(e for e in bp["entities"] if e["id"] == "customer"))
    add_field = _load_example("compiled-artifact-v0-1-add-field.json")
    return _seal(
        {
            "artifactSchema": "0.1.0",
            "kind": "forward",
            "compiler": {"name": "bpl-compiler", "version": "0.1.0"},
            "blueprint": {
                "id": add_field["blueprint"]["id"],
                "base": None,
                "target": copy.deepcopy(add_field["blueprint"]["base"]),
                "diffHash": None,
            },
            "engineTarget": {"adapter": "frappe", "versionSet": "set-example"},
            "components": copy.deepcopy(add_field["components"]),
            "steps": [
                {
                    "seq": 1,
                    "phase": 4,
                    "kind": "entity.add",
                    "subject": {"kind": "entity", "id": "customer", "parents": []},
                    "pointer": "/entities/customer",
                    "impact": "data_shape",
                    "ddlImpact": "additive",
                    "reversible": True,
                    "params": {"definition": customer},
                    "sourceOps": ["/entities/customer"],
                }
            ],
            "skippedOps": [],
            "postConditions": [{"id": "pc_001", "check": "exists", "pointer": "/entities/customer"}],
            "risk": {
                "counts": {
                    "cosmetic": 0,
                    "config": 0,
                    "data_shape": 1,
                    "destructive": 0,
                    "compliance": 0,
                    "access": 0,
                    "branding": 0,
                },
                "total": 1,
                "maxImpact": "data_shape",
                "needsDdlPlanGate": True,
                "touchesCompliance": False,
                "touchesAccess": False,
                "touchesLedgerOrTax": False,
                "requiresTeamReview": False,
                "irreversibleSteps": 0,
            },
            "inverse": None,
        }
    )


class TestBpl012EngineAdapter(unittest.TestCase):
    def test_make_harness_factory_returns_complete_harness(self):
        h = make_harness()
        self.assertIsInstance(h, ChangeEngineHarness)
        caps = h.call("capabilities", _ctx("platform"), {})
        self.assertTrue(caps["ok"])
        self.assertEqual(caps["result"]["adapterId"], "change_engine")
        self.assertEqual(caps["result"]["versionSets"], ["set-example", "set-example-2"])
        self.assertTrue(caps["result"]["features"]["previewPredictsExport"])

    def test_ddl_plan_gate_supports_decimal_and_blocks_unique_or_index(self):
        ok_money, stmts_money, reason_money = inspect_field_ddl(
            "customer",
            {"id": "credit_buffer", "type": "money", "precision": 9},
        )
        self.assertTrue(ok_money, (stmts_money, reason_money))
        self.assertEqual(len(stmts_money), 1)
        self.assertIn("decimal(21,9)", stmts_money[0])

        ok_pct, stmts_pct, _ = inspect_field_ddl("customer", {"id": "margin_pct", "type": "percent"})
        self.assertTrue(ok_pct)
        self.assertIn("decimal(", stmts_pct[0])

        ok_unique, _, reason_unique = inspect_field_ddl("customer", {"id": "tax_ref", "type": "string", "unique": True})
        self.assertFalse(ok_unique)
        self.assertEqual(reason_unique, "unique_or_index")

        ok_idx, _, reason_idx = inspect_field_ddl("customer", {"id": "ext_ref", "type": "string", "indexed": True})
        self.assertFalse(ok_idx)
        self.assertEqual(reason_idx, "unique_or_index")

        ok_bad, _, reason_bad = inspect_field_ddl("customer", {"id": "blob_x", "type": "attachment"})
        self.assertFalse(ok_bad)
        self.assertEqual(reason_bad, "unsupported_value_type")

    def test_guardrails_block_protected_entities_and_prohibited_expressions(self):
        self.assertTrue(is_protected_entity("general_ledger"))
        self.assertTrue(is_protected_entity("audit_log"))
        self.assertTrue(is_protected_entity("tax_ledger"))
        self.assertFalse(is_protected_entity("customer"))

        self.assertTrue(has_prohibited_expression({"default": "eval:frappe.db.sql('select 1')"}))
        self.assertTrue(has_prohibited_expression({"client_script": "alert(1)"}))
        self.assertFalse(has_prohibited_expression({"definition": {"id": "note", "type": "string"}}))

        adapter = make_old_sample_adapter()
        prov = adapter.call(
            "provision_site",
            _ctx(),
            {
                "idempotencyKey": "prov_guardrails_0001",
                "engineTarget": {"adapter": "frappe", "versionSet": "set-example"},
                "countryPack": "sa",
                "siteClass": "production",
                "blueprintId": "example-trading-001",
            },
        )
        self.assertTrue(prov["ok"], prov)
        initial = _make_initial_build()
        plan0 = adapter.call("plan", _ctx(), {"artifact": initial})
        self.assertTrue(plan0["ok"], plan0)
        p0 = plan0["result"]
        app0 = adapter.call(
            "apply",
            _ctx(),
            {
                "idempotencyKey": "apply_init_guardrails_0001",
                "artifact": initial,
                "planToken": p0["planToken"],
                "approvals": {"changeApproved": "01J00000000000000000000002"},
            },
        )
        self.assertTrue(app0["ok"], app0)
        self.assertEqual(app0["result"]["status"], "applied")

        base_add = _load_example("compiled-artifact-v0-1-add-field.json")
        bad_art = copy.deepcopy(base_add)
        bad_art["steps"][0]["params"]["definition"]["labels"] = {"en": "eval:1+1"}
        bad_art = _seal(bad_art)
        plan_resp = adapter.call("plan", _ctx(), {"artifact": bad_art})
        self.assertTrue(plan_resp["ok"])
        self.assertEqual(plan_resp["result"]["verdict"], "rejected")
        self.assertEqual(plan_resp["result"]["steps"][0]["reasonCode"], "prohibited_expression")

    def test_bounded_lock_key_respects_mariadb_limit(self):
        key = bounded_site_lock_key("t_" + "a" * 60, "blueprint_" + "b" * 80)
        self.assertLessEqual(len(key), 64)
        self.assertTrue(key.startswith("ce:v1:"))

    def test_plan_statements_emit_one_additive_or_quarantine_statement_per_step(self):
        add = _load_example("compiled-artifact-v0-1-add-field.json")
        stmts = plan_statements_for_step(add["steps"][0])
        self.assertEqual(len(stmts), 1)
        self.assertIn("ADD COLUMN", stmts[0])
        rem = _load_example("compiled-artifact-v0-1-remove-field.json")
        q_stmts = plan_statements_for_step(rem["steps"][0])
        self.assertEqual(len(q_stmts), 1)
        self.assertNotIn("DROP", q_stmts[0].upper())

    def test_sqlite_persistence_survives_adapter_reopen_and_quarantine(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = str(Path(tmpdir) / "adapter_state.sqlite")
            a1 = make_old_sample_adapter(db_path=db_file)
            prov = a1.call(
                "provision_site",
                _ctx(),
                {
                    "idempotencyKey": "prov_persist_0001",
                    "engineTarget": {"adapter": "frappe", "versionSet": "set-example"},
                    "countryPack": "sa",
                    "siteClass": "production",
                    "blueprintId": "example-trading-001",
                },
            )
            self.assertTrue(prov["ok"], prov)
            initial = _make_initial_build()
            plan0 = a1.call("plan", _ctx(), {"artifact": initial})
            self.assertTrue(plan0["ok"], plan0)
            p0 = plan0["result"]
            app_init = a1.call(
                "apply",
                _ctx(),
                {
                    "idempotencyKey": "apply_init_persist_0001",
                    "artifact": initial,
                    "planToken": p0["planToken"],
                    "approvals": {"changeApproved": "01J00000000000000000000002"},
                },
            )
            self.assertTrue(app_init["ok"], app_init)
            add_field = _load_example("compiled-artifact-v0-1-add-field.json")
            p1 = a1.call("plan", _ctx(), {"artifact": add_field})["result"]
            app_add = a1.call(
                "apply",
                _ctx(),
                {
                    "idempotencyKey": "apply_add_persist_0001",
                    "artifact": add_field,
                    "planToken": p1["planToken"],
                    "approvals": {"changeApproved": "01J00000000000000000000004"},
                },
            )
            self.assertTrue(app_add["ok"], app_add)
            pointer = "/entities/customer/fields/payment_terms_days"
            a1.data_probe("t_alpha", pointer, 42)
            a1.store.conn.close()

            # Reopen fresh adapter instance against the same SQLite database
            a2 = make_old_sample_adapter(db_path=db_file)
            status = a2.call("site_status", _ctx(), {})
            self.assertTrue(status["ok"])
            self.assertEqual(status["result"]["applied"]["artifactId"], add_field["artifactId"])
            self.assertEqual(a2.data_probe("t_alpha", pointer), 42)

            # Quarantine field and verify stored data and SQLite table column remain intact
            rem_field = _load_example("compiled-artifact-v0-1-remove-field.json")
            p2 = a2.call("plan", _ctx(), {"artifact": rem_field})["result"]
            res_rem = a2.call(
                "apply",
                _ctx(),
                {
                    "idempotencyKey": "apply_rem_persist_0001",
                    "artifact": rem_field,
                    "planToken": p2["planToken"],
                    "approvals": {"changeApproved": "01J00000000000000000000005"},
                },
            )
            self.assertTrue(res_rem["ok"])
            self.assertEqual(res_rem["result"]["status"], "applied")
            self.assertEqual(a2.data_probe("t_alpha", pointer), 42)
            self.assertEqual(a2.dropped_data(), [])

            # Check actual SQLite table count exists
            tables = [
                r[0]
                for r in a2.store.conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'tstore_%'"
                ).fetchall()
            ]
            self.assertGreaterEqual(len(tables), 1)
            a2.store.conn.close()

    def _provision(self, adapter_id: str) -> tuple[ChangeEngineHarness, dict]:
        h = make_harness()
        prov = h.call(
            "provision_site",
            _ctx(),
            {
                "idempotencyKey": "prov_alias_00000001",
                "engineTarget": {"adapter": adapter_id, "versionSet": "set-example"},
                "countryPack": "sa",
                "siteClass": "production",
                "blueprintId": "example-trading-001",
            },
        )
        return h, prov

    def test_provision_site_with_legacy_frappe_id_stores_and_returns_change_engine(self):
        h, prov = self._provision("frappe")
        self.assertTrue(prov["ok"], prov)
        self.assertEqual(prov["result"]["engineTarget"]["adapter"], "change_engine")
        status = h.call("site_status", _ctx(), {})
        self.assertEqual(status["result"]["engineTarget"]["adapter"], "change_engine")

    def test_reprovision_existing_site_with_the_other_id_under_a_new_key_is_the_same_target(self):
        h, prov = self._provision("frappe")
        self.assertTrue(prov["ok"], prov)
        for i, adapter_id in enumerate(("change_engine", "frappe")):
            again = h.call(
                "provision_site",
                _ctx(),
                {
                    "idempotencyKey": f"prov_alias_other_{i:08d}",
                    "engineTarget": {"adapter": adapter_id, "versionSet": "set-example"},
                    "countryPack": "sa",
                    "siteClass": "production",
                    "blueprintId": "example-trading-001",
                },
            )
            self.assertTrue(again["ok"], (adapter_id, again))
            self.assertEqual(again["result"]["engineTarget"]["adapter"], "change_engine")

    def test_site_row_stored_with_the_legacy_id_is_the_same_target_and_reports_change_engine(self):
        # A site provisioned before ADR-0086 holds `frappe`: every path reports `change_engine` (contract 16.12).
        h, prov = self._provision("change_engine")
        self.assertTrue(prov["ok"], prov)
        conn = h.adapter.store.conn
        conn.execute("UPDATE adapter_sites SET engine_target_json = ?",
                     (json.dumps({"adapter": "frappe", "versionSet": "set-example"}),))
        conn.raw.commit()
        for i, adapter_id in enumerate(("change_engine", "frappe")):
            again = h.call(
                "provision_site",
                _ctx(),
                {
                    "idempotencyKey": f"prov_legacy_row_{i:08d}",
                    "engineTarget": {"adapter": adapter_id, "versionSet": "set-example"},
                    "countryPack": "sa",
                    "siteClass": "production",
                    "blueprintId": "example-trading-001",
                },
            )
            self.assertTrue(again["ok"], (adapter_id, again))
            self.assertEqual(again["result"]["engineTarget"]["adapter"], "change_engine")
        self.assertEqual(h.call("site_status", _ctx(), {})["result"]["engineTarget"]["adapter"], "change_engine")
        exported = h.call("export_config", _ctx(), {})["result"]["export"]
        self.assertEqual(exported["engineTarget"]["adapter"], "change_engine")

    def _assert_reads_report_change_engine_and_keep_the_stored_column(self, stored_id: str) -> None:
        """ERP-044: store a site row holding `stored_id`, then check after every read that the answer says
        `change_engine` and the column on disk is still byte for byte what was stored."""
        stored = json.dumps({"adapter": stored_id, "versionSet": "set-example"})
        current = {"adapter": "change_engine", "versionSet": "set-example"}
        provision = {"countryPack": "sa", "siteClass": "production", "blueprintId": "example-trading-001"}
        artifact = _make_initial_build()
        reads = [
            ("site_status", {}, lambda r: r["engineTarget"]),
            ("export_config", {}, lambda r: r["export"]["engineTarget"]),
            ("health", {}, None),
            ("capabilities", {}, None),
            ("plan", {"artifact": artifact}, None),
            ("preview", {"artifact": artifact, "includeExport": True}, lambda r: r["predictedExport"]["engineTarget"]),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = str(Path(tmpdir) / "adapter_state.sqlite")

            def column() -> str:
                # A connection of its own: this sees what is committed, not what the adapter holds.
                conn = sqlite3.connect(db_file)
                try:
                    return conn.execute("SELECT engine_target_json FROM adapter_sites").fetchone()[0]
                finally:
                    conn.close()

            adapter = make_old_sample_adapter(db_path=db_file)
            prov = adapter.call(
                "provision_site",
                _ctx(),
                {**provision, "idempotencyKey": "prov_read_00000001", "engineTarget": current},
            )
            self.assertTrue(prov["ok"], prov)
            adapter.store.conn.execute("UPDATE adapter_sites SET engine_target_json = ?", (stored,))
            adapter.store.conn.raw.commit()
            self.assertEqual(column(), stored)

            # Twice: on the running adapter, then on a new one opened on the same file (a restart).
            for run in range(2):
                # Asking to provision the site that already exists only reads it, under either id.
                repeats = [
                    (
                        "provision_site",
                        {
                            **provision,
                            "idempotencyKey": f"prov_read_again_{run}_{asked}",
                            "engineTarget": {**current, "adapter": asked},
                        },
                        lambda r: r["engineTarget"],
                    )
                    for asked in ("change_engine", "frappe")
                ]
                for operation, inp, target_of in reads + repeats:
                    with self.subTest(run=run, operation=operation):
                        res = adapter.call(operation, _ctx(), inp)
                        self.assertTrue(res["ok"], res)
                        self.assertNotIn('"frappe"', json.dumps(res))
                        if target_of is not None:
                            self.assertEqual(target_of(res["result"]), current)
                        self.assertEqual(column(), stored)
                adapter.store.conn.close()
                adapter = make_old_sample_adapter(db_path=db_file)
                self.assertEqual(column(), stored)
            adapter.store.conn.close()

    def test_reading_a_site_stored_as_frappe_reports_change_engine_and_does_not_rewrite_it(self):
        self._assert_reads_report_change_engine_and_keep_the_stored_column("frappe")

    def test_reading_a_site_stored_as_change_engine_leaves_it_unchanged(self):
        self._assert_reads_report_change_engine_and_keep_the_stored_column("change_engine")

    @mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})  # ERP-027: the offline engine simulator needs dev or test
    def _assert_rebuilt_row_and_copy_keep_the_stored_id(self, stored_id: str) -> None:
        """ERP-044 finding 1: the operation store has lost its row and the tenant-database copy says `stored_id`. Every read
        and a recovery sweep answer `change_engine`, while the rebuilt row and the copy keep saying `stored_id`."""
        copy_target = {"adapter": stored_id, "versionSet": "set-example"}
        current = {"adapter": "change_engine", "versionSet": "set-example"}
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = str(Path(tmpdir) / "adapter_state.sqlite")
            adapter = make_frappe_adapter(simulated=True, test_hooks=True, db_path=db_file)
            backend = adapter.frappe_backend
            prov = adapter.call(
                "provision_site",
                _ctx(),
                {
                    "idempotencyKey": "prov_rebuild_0001",
                    "engineTarget": current,
                    "countryPack": "sa",
                    "siteClass": "production",
                    "blueprintId": "example-trading-001",
                },
            )
            self.assertTrue(prov["ok"], prov)
            backend.persist_site_state("t_alpha", {**backend.load_site_state("t_alpha"), "engine_target": copy_target})
            adapter.store.conn.execute("DELETE FROM adapter_sites")  # the row is gone; only the copy remains
            self.assertIsNone(adapter.store.get_site("t_alpha"))

            def stored_row() -> dict:
                return json.loads(adapter.store.conn.execute("SELECT engine_target_json FROM adapter_sites").fetchone()[0])

            for step, (operation, target_of) in enumerate(
                [
                    ("site_status", lambda r: r["engineTarget"]),
                    ("export_config", lambda r: r["export"]["engineTarget"]),
                    ("health", None),
                ]
            ):
                with self.subTest(operation=operation):
                    res = adapter.call(operation, _ctx(), {})
                    self.assertTrue(res["ok"], res)
                    self.assertNotIn('"frappe"', json.dumps(res))
                    if target_of is not None:
                        self.assertEqual(target_of(res["result"]), current)
                    self.assertEqual(stored_row(), copy_target)
                    self.assertEqual(backend.load_site_state("t_alpha")["engine_target"], copy_target)
            for sweep in range(2):
                with self.subTest(sweep=sweep):
                    adapter.recover_interrupted()
                    self.assertEqual(stored_row(), copy_target)
                    self.assertEqual(backend.load_site_state("t_alpha")["engine_target"], copy_target)
            adapter.store.conn.close()

    def test_rebuilding_a_missing_row_from_a_frappe_copy_saves_frappe_and_reports_change_engine(self):
        self._assert_rebuilt_row_and_copy_keep_the_stored_id("frappe")

    def test_rebuilding_a_missing_row_from_a_change_engine_copy_is_unchanged(self):
        self._assert_rebuilt_row_and_copy_keep_the_stored_id("change_engine")

    def test_replaying_an_outcome_stored_before_the_rename_reports_change_engine_and_keeps_the_bytes(self):
        """ERP-044 finding 2: provision_site, apply, rollback and sync_members replay a stored outcome. The two that carry
        an engine target report `change_engine` even when the stored text says `frappe`; stored bytes never change."""
        current = {"adapter": "change_engine", "versionSet": "set-example"}
        system = {"kind": "system", "id": "assignments"}
        artifact, add_field = _make_initial_build(), _load_example("compiled-artifact-v0-1-add-field.json")
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = str(Path(tmpdir) / "adapter_state.sqlite")
            adapter = make_old_sample_adapter(db_path=db_file)
            calls = [
                ("provision_site", {
                    "idempotencyKey": "prov_replay_00001",
                    "engineTarget": current,
                    "countryPack": "sa",
                    "siteClass": "production",
                    "blueprintId": "example-trading-001",
                }),
                ("apply", {
                    "idempotencyKey": "apply_replay_0001",
                    "artifact": artifact,
                    "approvals": {"changeApproved": "01J00000000000000000000002"},
                }),
                ("apply", {
                    "idempotencyKey": "apply_replay_0002",
                    "artifact": add_field,
                    "approvals": {"changeApproved": "01J00000000000000000000003"},
                }),
                ("rollback", {
                    "idempotencyKey": "rollback_replay_01",
                    "forwardArtifact": add_field,
                    "reason": "owner_request",
                    "approvals": {"rollbackApproved": "01J00000000000000000000021"},
                }),
                ("sync_members", {
                    "idempotencyKey": "sync_replay_00001",
                    "mode": "delta",
                    "syncVersion": 1,
                    "members": [{"memberRef": "m_aaaaaaaa", "status": "active", "roleIds": []}],
                }),
            ]
            for operation, inp in calls:
                if operation == "apply":
                    plan = adapter.call("plan", _ctx(), {"artifact": inp["artifact"]})
                    self.assertTrue(plan["ok"], plan)
                    inp["planToken"] = plan["result"]["planToken"]
                first = adapter.call(operation, _ctx(who=system if operation == "sync_members" else None), inp)
                self.assertTrue(first["ok"], first)
                self.assertEqual(first["result"].get("status", "applied"), "applied", first)
                self.assertFalse(first["replayed"], operation)
                self.assertNotIn('"frappe"', json.dumps(first))

            def stored() -> dict[str, str]:
                rows = adapter.store.conn.execute("SELECT idempotency_key, outcome_json FROM adapter_idempotency").fetchall()
                return {r[0]: r[1] for r in rows}

            # Make the stored outcomes look as they did before the rename.
            for key, text in stored().items():
                outcome = json.loads(text)
                if "engineTarget" in outcome:
                    outcome["engineTarget"]["adapter"] = "frappe"
                if "site" in outcome:
                    outcome["site"]["engineTarget"]["adapter"] = "frappe"
                adapter.store.conn.execute(
                    "UPDATE adapter_idempotency SET outcome_json = ? WHERE idempotency_key = ?", (json.dumps(outcome), key)
                )
            before = stored()
            self.assertEqual(sum('"frappe"' in text for text in before.values()), 4, "provision, two applies, rollback")
            self.assertNotIn("frappe", before["sync_replay_00001"])

            for operation, inp in calls:
                with self.subTest(operation=operation, key=inp["idempotencyKey"]):
                    again = adapter.call(operation, _ctx(who=system if operation == "sync_members" else None), inp)
                    self.assertTrue(again["ok"], again)
                    self.assertTrue(again["replayed"])
                    self.assertNotIn('"frappe"', json.dumps(again))
                    result = again["result"]
                    if operation == "provision_site":
                        self.assertEqual(result["engineTarget"], current)
                    elif operation in ("apply", "rollback"):
                        self.assertEqual(result["site"]["engineTarget"], current)
                    self.assertEqual(stored(), before)
            adapter.store.conn.close()

    def _seed_pre_rename_pending_apply(self, adapter, inp: dict, operation: str = "apply") -> dict:
        """Reserve `inp`'s key as a worker that began before the rename would have: a pending outcome whose
        `site.engineTarget` says `frappe`, a live lease, the site lock taken. Returns the pending outcome."""
        site = adapter.call("site_status", _ctx(), {})["result"]
        artifact = inp.get("artifact") or inp["forwardArtifact"]
        pending = {
            "operationId": "op_pre_rename_0001",
            "operation": operation,
            "artifactId": artifact["artifactId"],
            "status": "in_progress",
            "stages": [{"stage": "acquire", "status": "done"}, {"stage": "inspect", "status": "running"}],
            "steps": [{"seq": st["seq"], "status": "not_run"} for st in artifact["steps"]],
            "postConditions": [],
            "site": {**site, "engineTarget": {**site["engineTarget"], "adapter": "frappe"}, "state": "applying", "lockedBy": "op_pre_rename_0001"},
        }
        verdict, _ = adapter.store.acquire_operation(
            "t_alpha", operation, inp["idempotencyKey"], cs.sha(inp), "op_pre_rename_0001", pending, {"revision": 1},
            lock=True, lease_seconds=3900,
        )
        self.assertEqual(verdict, "acquired")
        return pending

    def _provisioned_adapter_and_apply_input(self, db_file: str) -> tuple:
        adapter = make_old_sample_adapter(db_path=db_file)
        prov = adapter.call(
            "provision_site",
            _ctx(),
            {
                "idempotencyKey": "prov_pending_0001",
                "engineTarget": {"adapter": "change_engine", "versionSet": "set-example"},
                "countryPack": "sa",
                "siteClass": "production",
                "blueprintId": "example-trading-001",
            },
        )
        self.assertTrue(prov["ok"], prov)
        artifact = _make_initial_build()
        plan = adapter.call("plan", _ctx(), {"artifact": artifact})
        self.assertTrue(plan["ok"], plan)
        inp = {
            "idempotencyKey": "apply_pending_0001",
            "artifact": artifact,
            "planToken": plan["result"]["planToken"],
            "approvals": {"changeApproved": "01J00000000000000000000002"},
        }
        return adapter, inp

    def test_a_pending_outcome_with_a_live_lease_reports_change_engine_and_keeps_the_bytes(self):
        """ERP-044 round 1, M1: the same key asked while a worker (one that began before the rename) still holds it answers
        in_progress with the stored pending outcome; that outcome reports `change_engine` too, and the stored text is unchanged."""
        with tempfile.TemporaryDirectory() as tmpdir:
            adapter, inp = self._provisioned_adapter_and_apply_input(str(Path(tmpdir) / "adapter_state.sqlite"))
            self._seed_pre_rename_pending_apply(adapter, inp)

            def stored() -> list:
                return adapter.store.conn.execute(
                    "SELECT idempotency_key, outcome_json FROM adapter_idempotency WHERE idempotency_key = ?",
                    (inp["idempotencyKey"],),
                ).fetchall()

            before = [tuple(r) for r in stored()]
            self.assertIn('"frappe"', before[0][1])
            res = adapter.call("apply", _ctx(), inp)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["result"]["status"], "in_progress", res)
            self.assertNotIn('"frappe"', json.dumps(res))
            self.assertEqual(res["result"]["site"]["engineTarget"]["adapter"], "change_engine")
            self.assertEqual([tuple(r) for r in stored()], before)
            adapter.store.conn.close()

    def test_an_outcome_recovery_closed_from_a_pre_rename_pending_record_reports_change_engine(self):
        """ERP-044 round 1, L1 and L2: a pending record from before the rename whose lease ran out is closed by recovery,
        which copies `pend["site"]` (still `frappe`) into the final outcome. Both the replay and the lost-lease answer
        report `change_engine`; the stored final outcome keeps what recovery wrote."""
        with tempfile.TemporaryDirectory() as tmpdir:
            adapter, inp = self._provisioned_adapter_and_apply_input(str(Path(tmpdir) / "adapter_state.sqlite"))
            self._seed_pre_rename_pending_apply(adapter, inp)
            adapter.store.clock = lambda: time.time() + 10_000_000  # the lease has run out
            self.assertEqual(adapter.recover_interrupted(), 1)
            row = adapter.store.conn.execute(
                "SELECT outcome_json FROM adapter_idempotency WHERE idempotency_key = ?", (inp["idempotencyKey"],)
            ).fetchone()
            recorded = row[0]
            self.assertEqual(json.loads(recorded)["status"], "recovery_required")
            self.assertIn('"frappe"', recorded)

            again = adapter.call("apply", _ctx(), inp)  # L2: replay of the recovered outcome
            self.assertTrue(again["ok"] and again["replayed"], again)
            self.assertEqual(again["result"]["status"], "recovery_required")
            self.assertNotIn('"frappe"', json.dumps(again))
            self.assertEqual(again["result"]["site"]["engineTarget"]["adapter"], "change_engine")

            outcome, ok = adapter._lost_lease_outcome("t_alpha", "apply", inp)  # L1: the lost-lease answer
            self.assertTrue(ok)
            self.assertNotIn('"frappe"', json.dumps(outcome))
            self.assertEqual(outcome["site"]["engineTarget"]["adapter"], "change_engine")
            after = adapter.store.conn.execute(
                "SELECT outcome_json FROM adapter_idempotency WHERE idempotency_key = ?", (inp["idempotencyKey"],)
            ).fetchone()[0]
            self.assertEqual(after, recorded)
            adapter.store.conn.close()

    def test_provision_site_refuses_an_unknown_adapter_id(self):
        _, prov = self._provision("other_engine")
        self.assertFalse(prov["ok"])
        self.assertEqual(prov["error"]["code"], "unsupported_engine_target")

    def test_artifact_with_legacy_frappe_adapter_is_accepted_and_other_engine_is_refused(self):
        h, prov = self._provision("change_engine")
        self.assertTrue(prov["ok"], prov)
        for adapter_id, accepted in (("change_engine", True), ("frappe", True), ("other_engine", False)):
            art = _make_initial_build()
            art["engineTarget"]["adapter"] = adapter_id
            art = _seal(art)
            res = h.call("plan", _ctx(), {"artifact": art})
            if accepted:
                self.assertTrue(res["ok"], (adapter_id, res))
            else:
                self.assertFalse(res["ok"], (adapter_id, res))
                self.assertEqual(res["error"]["code"], "unsupported_engine_target")

    def test_production_without_test_hooks_blocks_all_hooks(self):
        h = make_harness().without_test_hooks()
        for fn in (
            lambda: h.fault("execute", step_seq=1),
            lambda: h.on_lock_held(lambda: None),
            lambda: h.advance_time(60),
            lambda: h.set_site_state("t_alpha", "failed"),
            lambda: h.data_probe("/entities/customer/fields/x"),
            lambda: h.auth_probe("m_aaaaaaaa"),
            lambda: h.action_probe("m_aaaaaaaa"),
            lambda: h.plan_evidence("evd_123"),
            lambda: h.execution_journal(),
        ):
            with self.assertRaises(HooksDisabled):
                fn()

    def test_pure_python_context_validation_fallback(self):
        orig_validator = cs._validator_for
        try:
            cs._validator_for = lambda _ref: None  # force pure-Python path
            self.assertEqual(cs.validate_context(_ctx()), [])
            bad_ctx = _ctx()
            bad_ctx["tenantId"] = "INVALID"
            self.assertIn("/context/tenantId", cs.validate_context(bad_ctx))
        finally:
            cs._validator_for = orig_validator


if __name__ == "__main__":
    unittest.main()
