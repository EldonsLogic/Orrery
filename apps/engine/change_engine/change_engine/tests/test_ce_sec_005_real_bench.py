"""CE-SEC-005: Real Frappe bench integration & security regression suite.

Runs ONLY against a live pinned Frappe/ERPNext/HRMS/change_engine bench with
real MariaDB 11.4 and Redis — NO mocks, NO SimulatedFrappeRuntime, NO fake
frappe namespaces.

- When ``CE_SEC_005_REAL_BENCH=1`` is set, missing Frappe/DB/apps MUST fail
  closed (never skip).
- When running in offline unit-test environments without ``CE_SEC_005_REAL_BENCH=1``
  and without an active Frappe site connection, the suite skips cleanly.
- SEC-021 / R-032 rides on this runner: ``TestSec021RqJobSiteScope`` checks the exact ``<site>::``
  background-job scoping in-process on the real bench.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import os
import unittest
import urllib.request
import uuid
from typing import Any, Dict, Optional

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.tenant_id import site_label  # standard library only; no engine import (ERP-039)

if frappe is not None:
    from change_engine.adapter import (
        ADAPTER_ID,
        ChangeEngineAdapter,
        FrappeRuntimeBackend,
        FrappeSiteResolver,
    )
    from change_engine.adapter import contracts_support as cs
    from change_engine.api import endpoints
    from change_engine.guarded_apply.policy_enforcer import (
        PolicyType,
        RuntimePolicy,
        RuntimePolicyViolation,
        policy_catalog,
    )
    from change_engine.guarded_apply.policy_expression import PolicyExpressionError
    from change_engine.guarded_apply.policy_store import get_current_site_id, policy_store

EXPECTED_APPS = ("frappe", "erpnext", "hrms", "change_engine")
EXPECTED_VERSIONS = {
    "frappe": "15.131.0",
    "erpnext": "15.129.2",
    "hrms": "15.64.8",
    "change_engine": "0.1.0",
}
EXPECTED_MARIADB_SERIES = "11.4."
REQUIRE_REAL_BENCH = os.environ.get("CE_SEC_005_REAL_BENCH") == "1"


def _set_machine_name(value: Optional[str]) -> None:
    """BPL-050: name this process's machine (CHANGE_ENGINE_ENV), or with None leave it unnamed (counts as production)."""
    if value is None:
        os.environ.pop("CHANGE_ENGINE_ENV", None)
    else:
        os.environ["CHANGE_ENGINE_ENV"] = value


def _has_active_frappe_db() -> bool:
    if frappe is None:
        return False
    try:
        site = getattr(getattr(frappe, "local", None), "site", None)
        db = getattr(frappe, "db", None)
        return bool(site and db is not None and callable(getattr(db, "sql", None)))
    except Exception:
        return False


def _resolve_sites_path() -> str:
    env_path = os.environ.get("FRAPPE_SITES_PATH")
    if env_path and os.path.isdir(env_path):
        return env_path
    cwd = os.getcwd()
    if os.path.basename(cwd) == "sites" and os.path.isfile(os.path.join(cwd, "common_site_config.json")):
        return cwd
    cand = os.path.join(cwd, "sites")
    if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "common_site_config.json")):
        return cand
    bench_sites = os.path.expanduser("~/frappe-bench/sites")
    if os.path.isdir(bench_sites):
        return bench_sites
    return cwd


def _seal_artifact(art: Dict[str, Any]) -> Dict[str, Any]:
    sealed = copy.deepcopy(art)
    if sealed.get("inverse"):
        sealed["inverse"] = _seal_artifact(sealed["inverse"])
    digest, art_id = cs.artifact_hashes(sealed)
    sealed["artifactId"] = art_id
    sealed["integrity"] = {
        "algorithm": "sha256-canonical-json-v1",
        "contentHash": digest,
        "signature": None,
    }
    return sealed


def _adapter_ctx(tenant: str, suffix: str) -> Dict[str, Any]:
    digest = hashlib.sha256(f"{tenant}:{suffix}".encode("utf-8")).hexdigest()[:23].upper()
    return {
        "contractVersion": "0.1.2",
        "requestId": f"01J{digest}",
        "correlationId": f"corr_ce005_{suffix}",
        "tenantId": tenant,
        "caller": {
            "service": "control_plane",
            "onBehalfOf": {"kind": "user", "id": "usr_ce005_owner"},
        },
        "deadlineMs": 30000,
    }


def _build_initial_customer_artifact() -> Dict[str, Any]:
    rev1_target = {"hash": "sha256:" + ("a" * 64), "revision": 1}
    forward = {
        "artifactSchema": "0.1.0",
        "kind": "forward",
        "compiler": {"name": "bpl-compiler", "version": "0.1.0"},
        "blueprint": {
            "id": "bp_ce005_init",
            "base": None,
            "target": rev1_target,
            "diffHash": None,
        },
        "engineTarget": {"adapter": "frappe", "versionSet": "set-example"},
        "components": [{"id": "core.customer", "version": "0.1.0"}],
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
                "params": {"definition": {"id": "customer", "fields": []}},
                "sourceOps": ["/entities/customer"],
            }
        ],
        "skippedOps": [],
        "postConditions": [
            {"id": "pc_init_001", "check": "exists", "pointer": "/entities/customer"},
        ],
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
    return _seal_artifact(forward)


def _build_add_field_artifact(
    field_id: str,
    label: str = "CE005 Test Field",
    blueprint_id: str | None = None,
) -> Dict[str, Any]:
    bp_id = blueprint_id or f"bp_ce005_{field_id}"
    base_target = {"hash": "sha256:" + ("a" * 64), "revision": 1}
    next_target = {"hash": "sha256:" + ("b" * 64), "revision": 2}
    defn = {
        "id": field_id,
        "type": "string",
        "labels": {"en": label},
        "required": False,
        "readOnly": False,
    }
    step = {
        "seq": 1,
        "phase": 5,
        "kind": "field.add",
        "subject": {"kind": "field", "id": field_id, "parents": [{"kind": "entity", "id": "customer"}]},
        "pointer": f"/entities/customer/fields/{field_id}",
        "impact": "data_shape",
        "ddlImpact": "additive",
        "reversible": True,
        "params": {"definition": defn},
        "sourceOps": [f"/entities/customer/fields/{field_id}"],
    }
    inverse = {
        "artifactSchema": "0.1.0",
        "kind": "inverse",
        "compiler": {"name": "bpl-compiler", "version": "0.1.0"},
        "blueprint": {
            "id": bp_id,
            "base": next_target,
            "target": base_target,
            "diffHash": "sha256:" + ("c" * 64),
        },
        "engineTarget": {"adapter": "frappe", "versionSet": "set-example"},
        "components": [{"id": "core.customer", "version": "0.1.0"}],
        "steps": [
            {
                "seq": 1,
                "phase": 15,
                "kind": "field.quarantine",
                "subject": {"kind": "field", "id": field_id, "parents": [{"kind": "entity", "id": "customer"}]},
                "pointer": f"/entities/customer/fields/{field_id}",
                "impact": "destructive",
                "ddlImpact": "none",
                "reversible": True,
                "params": {"definition": defn},
                "sourceOps": [f"/entities/customer/fields/{field_id}"],
            }
        ],
        "skippedOps": [],
        "postConditions": [
            {"id": "pc_q_001", "check": "quarantined", "pointer": f"/entities/customer/fields/{field_id}"},
        ],
        "risk": {
            "counts": {
                "cosmetic": 0,
                "config": 0,
                "data_shape": 0,
                "destructive": 1,
                "compliance": 0,
                "access": 0,
                "branding": 0,
            },
            "total": 1,
            "maxImpact": "destructive",
            "needsDdlPlanGate": False,
            "touchesCompliance": False,
            "touchesAccess": False,
            "touchesLedgerOrTax": False,
            "requiresTeamReview": False,
            "irreversibleSteps": 0,
        },
        "inverse": None,
    }
    forward = {
        "artifactSchema": "0.1.0",
        "kind": "forward",
        "compiler": {"name": "bpl-compiler", "version": "0.1.0"},
        "blueprint": {
            "id": bp_id,
            "base": base_target,
            "target": next_target,
            "diffHash": "sha256:" + ("d" * 64),
        },
        "engineTarget": {"adapter": "frappe", "versionSet": "set-example"},
        "components": [{"id": "core.customer", "version": "0.1.0"}],
        "steps": [step],
        "skippedOps": [],
        "postConditions": [
            {"id": "pc_a_001", "check": "exists", "pointer": f"/entities/customer/fields/{field_id}"},
        ],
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
        "inverse": inverse,
    }
    return _seal_artifact(forward)


class RealBenchTestCase(unittest.TestCase):
    """Connects to the live pinned Frappe bench (shared by the CE-SEC-005 live suites)."""

    _connected_here: bool = False
    _prev_cwd: Optional[str] = None
    _site: str = ""
    _sites_path: str = ""
    _run_tag: str = ""

    @classmethod
    def _site_tenant_id(cls, fallback: str) -> str:
        """ERP-039: the tenant id the bench site was provisioned with, the only id the site's name may be mapped from.

        The runner chooses the id first and derives the site from it (ADR-0099 1.2), then passes the id as
        ``CE_SEC_005_TENANT_ID``. A live class must use it as its ``site_map`` key: any other id would map to a site
        that is the default name of this one, which the resolver refuses (CE-SEC-011). ``fallback`` is used only
        when a person runs a class by hand on a site of their own, never under ``CE_SEC_005_REAL_BENCH=1``.
        """
        tenant_id = os.environ.get("CE_SEC_005_TENANT_ID", "")
        if not tenant_id:
            if REQUIRE_REAL_BENCH:
                raise AssertionError("CE_SEC_005_REAL_BENCH=1 requires CE_SEC_005_TENANT_ID (the id the site was made from).")
            return fallback
        if f"{site_label(tenant_id)}.localhost" != cls._site:
            raise AssertionError(f"Site {cls._site} is not the label form of tenant id {tenant_id}.")
        return tenant_id

    @classmethod
    def _drop_site_state(cls, tenant_id: str) -> None:
        """ERP-039: remove this tenant's copy of the site state when its test ends.

        The runner now gives every class on this site the same tenant id (the site is that id's label). The adapter
        reads the stored copy back into any later adapter for that id, so a copy left by one class would make the next
        provision a different target (`site_exists_different_target`) and start the next case from this one's history.
        Before this change each class used an id of its own, so each started without a copy; this restores that.
        """
        if frappe.db.table_exists("Change Engine Blueprint State"):
            frappe.db.sql("DELETE FROM `tabChange Engine Blueprint State` WHERE tenant_id = %s", (tenant_id,))
            frappe.db.commit()

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._run_tag = uuid.uuid4().hex[:8]
        if frappe is None:
            if REQUIRE_REAL_BENCH:
                raise AssertionError("CE_SEC_005_REAL_BENCH=1 requires real Frappe runtime, but frappe import failed.")
            raise unittest.SkipTest("Offline environment without Frappe runtime; set CE_SEC_005_REAL_BENCH=1 in bench CI.")

        if not _has_active_frappe_db():
            site = os.environ.get("CE_SEC_005_SITE") or os.environ.get("SITE_NAME") or ""
            if not site:
                if REQUIRE_REAL_BENCH:
                    raise AssertionError(
                        "CE_SEC_005_REAL_BENCH=1 requires CE_SEC_005_SITE or SITE_NAME when Frappe is not pre-connected."
                    )
                raise unittest.SkipTest("No active Frappe site connection; skipping offline real-bench tests.")

            cls._sites_path = _resolve_sites_path()
            cls._prev_cwd = os.getcwd()
            os.chdir(cls._sites_path)
            frappe.init(site=site, sites_path=".")
            frappe.connect()
            cls._connected_here = True

        cls._sites_path = cls._sites_path or _resolve_sites_path()
        cls._site = str(frappe.local.site)
        frappe.set_user("Administrator")

        # Verify this is genuinely real MariaDB 11.4 (never SQLite or a mock)
        row = frappe.db.sql("SELECT VERSION()")
        db_ver = str(row[0][0]) if row and row[0] else ""
        if not db_ver.startswith(EXPECTED_MARIADB_SERIES):
            raise AssertionError(f"Expected real MariaDB {EXPECTED_MARIADB_SERIES}x, got {db_ver!r}")

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None and _has_active_frappe_db():
                frappe.set_user("Administrator")
        finally:
            if cls._connected_here and frappe is not None:
                try:
                    frappe.destroy()
                except Exception:
                    pass
            if cls._prev_cwd:
                try:
                    os.chdir(cls._prev_cwd)
                except Exception:
                    pass
        super().tearDownClass()

    def setUp(self) -> None:
        frappe.set_user("Administrator")

    def tearDown(self) -> None:
        if frappe is not None and _has_active_frappe_db():
            try:
                frappe.db.rollback()
            except Exception:
                pass
        frappe.set_user("Administrator")


class TestCeSec005RealBench(RealBenchTestCase):
    """End-to-end change engine verification inside a live pinned Frappe bench."""

    # ------------------------------------------------------------------ 1. Pinned bench & tables
    def test_01_pinned_versions_services_and_policy_tables_live(self) -> None:
        installed = set(frappe.get_installed_apps())
        self.assertTrue(
            set(EXPECTED_APPS).issubset(installed),
            f"Missing apps on site {self._site}: {set(EXPECTED_APPS) - installed}",
        )

        import erpnext  # type: ignore[import-not-found]
        import hrms  # type: ignore[import-not-found]
        import change_engine

        actual_versions = {
            "frappe": frappe.__version__,
            "erpnext": erpnext.__version__,
            "hrms": hrms.__version__,
            "change_engine": change_engine.__version__,
        }
        self.assertEqual(actual_versions, EXPECTED_VERSIONS)

        # Redis cache ping
        self.assertTrue(frappe.cache().ping())

        # CE-SEC-003 migration/before_install tables exist in MariaDB
        tables = {
            r[0]
            for r in frappe.db.sql(
                """
                SELECT TABLE_NAME
                FROM information_schema.TABLES
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME IN ('tabChange Engine Policy', 'tabChange Engine Policy Audit')
                """
            )
        }
        self.assertEqual(tables, {"tabChange Engine Policy", "tabChange Engine Policy Audit"})

        # Live Frappe HTTP worker answers for the site
        port = os.environ.get("ENGINE_PORT", "8000")
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/method/ping",
            headers={"Host": self._site},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn(b"pong", resp.read())

    # ------------------------------------------------------------------ 2. Plan & DDL gate
    def test_02_plan_ddl_gate_and_zone_guardrails_against_live_schema(self) -> None:
        fieldname = f"custom_ce005_plan_{self._run_tag}"
        res = endpoints.propose_configuration_change(
            "Customer",
            {
                "intent": "add_custom_fields",
                "changes": [
                    {
                        "fieldname": fieldname,
                        "fieldtype": "Data",
                        "label": "CE005 Plan Field",
                    }
                ],
            },
        )
        self.assertTrue(res["success"], res)
        self.assertEqual(res["status"], "PROPOSED")
        ddl_plan = res["ddl_plan"]
        self.assertIsNotNone(ddl_plan)
        self.assertTrue(ddl_plan["inspectable"])
        self.assertTrue(ddl_plan["is_approved_additive_only"])
        self.assertEqual(len(ddl_plan["statements"]), 1)
        self.assertIn(f"ALTER TABLE `tabCustomer` ADD COLUMN `{fieldname}`", ddl_plan["statements"][0])
        self.assertEqual(
            res["base_revision_hash"],
            endpoints.FrappeDeploymentAdapter().get_doctype_revision_hash("Customer"),
        )

        # Negative plan: unique constraint / index rejected by DDL gate
        rejected_unique = endpoints.propose_configuration_change(
            "Customer",
            {
                "intent": "add_custom_fields",
                "changes": [
                    {
                        "fieldname": f"custom_ce005_uniq_{self._run_tag}",
                        "fieldtype": "Data",
                        "label": "Unique Disallowed",
                        "unique": 1,
                    }
                ],
            },
        )
        self.assertFalse(rejected_unique["success"])
        self.assertEqual(rejected_unique["status"], "REJECTED")

        # Negative plan: SQL injection attempt in fieldname rejected
        rejected_sqli = endpoints.propose_configuration_change(
            "Customer",
            {
                "intent": "add_custom_fields",
                "changes": [
                    {
                        "fieldname": "custom_bad; DROP TABLE tabCustomer;--",
                        "fieldtype": "Data",
                        "label": "Bad",
                    }
                ],
            },
        )
        self.assertFalse(rejected_sqli["success"])
        self.assertEqual(rejected_sqli["status"], "REJECTED")

        # Negative plan: Zone 2 locked doctype & prohibited destructive intent refused
        for bad_dt, bad_payload in (
            ("GL Entry", {"intent": "add_custom_fields", "changes": [{"fieldname": fieldname, "fieldtype": "Data"}]}),
            ("User", {"intent": "add_custom_fields", "changes": [{"fieldname": fieldname, "fieldtype": "Data"}]}),
            ("Customer", {"intent": "drop_table"}),
        ):
            rej = endpoints.propose_configuration_change(bad_dt, bad_payload)
            self.assertFalse(rej["success"], f"{bad_dt} should be rejected")
            self.assertEqual(rej["disposition"], "ZONE_SAFETY_VIOLATION")

    # ------------------------------------------------------------------ 3. Apply, idempotency, rollback
    def _ensure_customer(self, suffix: str) -> str:
        cust_name = f"CE005 Customer {suffix}"
        if frappe.db.exists("Customer", cust_name):
            return cust_name
        group = frappe.get_all("Customer Group", pluck="name", limit=1)
        territory = frappe.get_all("Territory", pluck="name", limit=1)
        if not group:
            frappe.get_doc({"doctype": "Customer Group", "customer_group_name": "All Customer Groups"}).insert(
                ignore_permissions=True
            )
            group = ["All Customer Groups"]
        if not territory:
            frappe.get_doc({"doctype": "Territory", "territory_name": "All Territories"}).insert(
                ignore_permissions=True
            )
            territory = ["All Territories"]
        doc = frappe.get_doc(
            {
                "doctype": "Customer",
                "customer_name": cust_name,
                "customer_type": "Company",
                "customer_group": group[0],
                "territory": territory[0],
            }
        )
        doc.insert(ignore_permissions=True)
        frappe.db.commit()
        return doc.name

    def test_03_apply_idempotency_and_soft_quarantine_rollback_real_db(self) -> None:
        fieldname = f"custom_ce005_tag_{self._run_tag}"
        field_def = {
            "fieldname": fieldname,
            "fieldtype": "Data",
            "label": "CE005 External Tag",
            "reqd": 0,
            "read_only": 0,
        }
        proposal = endpoints.propose_configuration_change(
            "Customer",
            {"intent": "add_custom_fields", "changes": [field_def]},
        )
        self.assertTrue(proposal["success"], proposal)

        dep_id = f"dep_ce005_{self._run_tag}"
        idemp_key = f"idemp_ce005_{self._run_tag}"
        # BPL-050: on a machine that is not a dev or test machine (CHANGE_ENGINE_ENV unset) the direct field and property
        # endpoints refuse before any write. The rest of this test runs on a test machine. The cleanup puts the old
        # name back however the test ends.
        self.addCleanup(_set_machine_name, os.environ.get("CHANGE_ENGINE_ENV"))
        _set_machine_name(None)
        closed = endpoints.apply_configuration_change(
            doctype="Customer", deployment_id=f"{dep_id}_closed", field_def=field_def, proposal=proposal)
        closed_ps = endpoints.apply_property_setter_change(
            doctype="Customer", deployment_id=f"dep_ps_ce005_{self._run_tag}_closed", fieldname="customer_name",
            property_name="description", value="CE005 closed", property_type="Text")
        for out in (closed, closed_ps):
            self.assertEqual((out["status"], out["disposition"]), ("REJECTED", "DIRECT_CHANGE_CLOSED"), out)
        self.assertIsNone(frappe.db.get_value("Custom Field", {"dt": "Customer", "fieldname": fieldname}, "name"))
        self.assertIsNone(frappe.db.get_value("Property Setter", {"doc_type": "Customer", "field_name": "customer_name",
                                                                  "property": "description", "value": "CE005 closed"}))
        self.assertIsNone(endpoints.FrappeDeploymentAdapter().get_deployment_record(f"{dep_id}_closed"))
        _set_machine_name("test")
        apply_res = endpoints.apply_configuration_change(
            doctype="Customer",
            deployment_id=dep_id,
            field_def=field_def,
            idempotency_key=idemp_key,
            proposal=proposal,
        )
        self.assertTrue(apply_res["success"], apply_res)
        self.assertEqual(apply_res["status"], "APPLIED")

        # Physical verification in MariaDB Custom Field + information_schema + Audit table
        cf_name = frappe.db.get_value("Custom Field", {"dt": "Customer", "fieldname": fieldname}, "name")
        self.assertIsNotNone(cf_name)
        cols = frappe.db.sql(
            """
            SELECT COLUMN_NAME, COLUMN_TYPE
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tabCustomer' AND COLUMN_NAME = %s
            """,
            (fieldname,),
        )
        self.assertEqual(len(cols), 1, "Physical column was not created on tabCustomer")

        audit_row = endpoints.FrappeDeploymentAdapter().get_deployment_record(dep_id)
        self.assertIsNotNone(audit_row)
        self.assertEqual(audit_row["status"], "APPLIED")

        # Write synthetic data into the new physical column on a real Customer document
        cust_name = self._ensure_customer(self._run_tag)
        sentinel_val = f"ce005-val-{self._run_tag}"
        frappe.db.set_value("Customer", cust_name, fieldname, sentinel_val)
        frappe.db.commit()
        self.assertEqual(frappe.db.get_value("Customer", cust_name, fieldname), sentinel_val)

        # Idempotent replay (exact same key + payload) returns original outcome without re-running DDL
        replay_res = endpoints.apply_configuration_change(
            doctype="Customer",
            deployment_id=f"{dep_id}_replay",
            field_def=field_def,
            idempotency_key=idemp_key,
        )
        self.assertEqual(replay_res["status"], "APPLIED")
        self.assertEqual(replay_res["deployment_id"], dep_id)

        # Idempotency conflict (same key + altered payload) rejects cleanly
        conflict_res = endpoints.apply_configuration_change(
            doctype="Customer",
            deployment_id=f"{dep_id}_conflict",
            field_def={**field_def, "label": "Tampered Label"},
            idempotency_key=idemp_key,
        )
        self.assertFalse(conflict_res["success"])
        self.assertEqual(conflict_res["disposition"], "IDEMPOTENCY_CONFLICT")

        # BPL-050: with no machine name set, the revert of this direct field deployment refuses before its hold
        _set_machine_name(None)
        closed_rb = endpoints.revert_configuration_change(deployment_id=dep_id)
        _set_machine_name("test")
        self.assertEqual((closed_rb["status"], closed_rb["disposition"], closed_rb["reason_code"]),
                         ("REJECTED", "DIRECT_CHANGE_CLOSED", "direct_change_revert_closed"), closed_rb)
        self.assertEqual(endpoints.FrappeDeploymentAdapter().get_deployment_record(dep_id)["status"], "APPLIED")

        # Soft-quarantine rollback preserves column and customer data while hiding field
        rb_res = endpoints.revert_configuration_change(deployment_id=dep_id)
        self.assertTrue(rb_res["success"], rb_res)
        self.assertEqual(rb_res["status"], "QUARANTINED")

        ps_rows = frappe.db.sql(
            """
            SELECT property, value
            FROM `tabProperty Setter`
            WHERE doc_type = 'Customer' AND field_name = %s
            """,
            (fieldname,),
            as_dict=True,
        )
        ps_map = {r["property"]: str(r["value"]) for r in ps_rows}
        self.assertEqual(ps_map.get("hidden"), "1")
        self.assertEqual(ps_map.get("reqd"), "0")

        # Column and data MUST remain intact (zero destructive DROP COLUMN)
        cols_after = frappe.db.sql(
            """
            SELECT COLUMN_NAME
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tabCustomer' AND COLUMN_NAME = %s
            """,
            (fieldname,),
        )
        self.assertEqual(len(cols_after), 1)
        self.assertEqual(frappe.db.get_value("Customer", cust_name, fieldname), sentinel_val)

        # Property Setter deployment + exact rollback
        ps_dep_id = f"dep_ps_ce005_{self._run_tag}"
        ps_apply = endpoints.apply_property_setter_change(
            doctype="Customer",
            deployment_id=ps_dep_id,
            fieldname="customer_name",
            property_name="description",
            value=f"CE005 Desc {self._run_tag}",
            property_type="Text",
        )
        self.assertEqual(ps_apply["status"], "APPLIED", ps_apply)
        ps_rb = endpoints.revert_configuration_change(deployment_id=ps_dep_id)
        self.assertTrue(ps_rb["success"], ps_rb)
        self.assertEqual(ps_rb["status"], "ROLLED_BACK")

    # ------------------------------------------------------------------ 4. Adapter FrappeRuntimeBackend
    def test_04_change_engine_adapter_with_real_frappe_backend(self) -> None:
        tenant = self._site_tenant_id(f"t_ce005_{self._run_tag}")  # ERP-039: the id the site was provisioned with
        self.addCleanup(self._drop_site_state, tenant)  # the next class on this site starts without this one's record
        backend = FrappeRuntimeBackend(
            site_resolver=FrappeSiteResolver(site_map={tenant: self._site}),
            sites_path=self._sites_path,
        )
        adapter = ChangeEngineAdapter(environment="test", frappe_backend=backend)

        # ERP-046 (contract 4.4, ADP-C-075): a build without test hooks refuses a pre-binding (0.1.0) artifact on a
        # production site, so this run applies and rolls back bound 0.3.0 artifacts (forward and inverse, certified,
        # with the core.customer manifest digest of the 0.3.0 sample) at contract 0.3.0, on the same production site.
        digest = "sha256:9a80438b51824a7a20a3858f058bb204e9333d4eb26a40d34b3d1fec05526f4e"

        def bound(art: Dict[str, Any]) -> Dict[str, Any]:
            out = copy.deepcopy(art)
            for part in (out, out.get("inverse")):
                if part:
                    part["artifactSchema"] = "0.3.0"
                    part["components"] = [
                        {**c, "certificationLevel": "certified", "manifestDigest": digest} for c in part["components"]
                    ]
            return _seal_artifact(out)

        def ctx(suffix: str) -> Dict[str, Any]:
            return {**_adapter_ctx(tenant, suffix), "contractVersion": "0.3.0"}

        bp_id = "bp_ce005_init"
        prov = adapter.call(
            "provision_site",
            _adapter_ctx(tenant, "prov"),
            {
                "idempotencyKey": f"prov_{self._run_tag}_0001",
                "engineTarget": {"adapter": ADAPTER_ID, "versionSet": "set-example"},
                "blueprintId": bp_id,
                "siteClass": "production",
                "countryPack": "sa",
            },
        )
        self.assertTrue(prov["ok"], prov)

        health = adapter.call("health", _adapter_ctx(tenant, "health"), {})
        self.assertTrue(health["ok"], health)
        checks = {c["name"]: c["status"] for c in health["result"]["checks"]}
        self.assertEqual(checks.get("database"), "ok")
        self.assertEqual(checks.get("site_lock"), "ok")
        self.assertEqual(checks.get("recovery"), "ok")

        # Initial build from base=None to revision 1
        init_art = bound(_build_initial_customer_artifact())
        init_plan = adapter.call("plan", ctx("init_plan"), {"artifact": init_art})
        self.assertTrue(init_plan["ok"], init_plan)
        init_apply = adapter.call(
            "apply",
            ctx("init_apply"),
            {
                "idempotencyKey": f"apply_init_{self._run_tag}_0001",
                "artifact": init_art,
                "planToken": init_plan["result"]["planToken"],
                "approvals": {"changeApproved": "01J00000000000000000000009"},
            },
        )
        self.assertTrue(init_apply["ok"] and init_apply["result"]["status"] == "applied", init_apply)

        # Forward additive field deployment (revision 1 -> revision 2)
        field_id = f"ce005_note_{self._run_tag}"
        frappe_col = f"custom_{field_id}"
        artifact = bound(_build_add_field_artifact(field_id, label="CE005 Adapter Note", blueprint_id=bp_id))

        plan_res = adapter.call("plan", ctx("plan"), {"artifact": artifact})
        self.assertTrue(plan_res["ok"], plan_res)
        self.assertEqual(plan_res["result"]["verdict"], "auto_approved", plan_res)

        apply_res = adapter.call(
            "apply",
            ctx("apply"),
            {
                "idempotencyKey": f"apply_bp_{self._run_tag}_0001",
                "artifact": artifact,
                "planToken": plan_res["result"]["planToken"],
                "approvals": {"changeApproved": "01J00000000000000000000010"},
            },
        )
        self.assertTrue(apply_res["ok"] and apply_res["result"]["status"] == "applied", apply_res)

        col_exists = frappe.db.sql(
            """
            SELECT COLUMN_NAME
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tabCustomer' AND COLUMN_NAME = %s
            """,
            (frappe_col,),
        )
        self.assertEqual(len(col_exists), 1)

        # Write real data into the column on an existing customer and rollback (quarantine)
        cust_name = self._ensure_customer(f"adp_{self._run_tag}")
        frappe.db.set_value("Customer", cust_name, frappe_col, "preserved-adapter-data")
        frappe.db.commit()

        # A fresh adapter must reload the applied revision from the site.
        adapter = ChangeEngineAdapter(environment="test", frappe_backend=backend)
        rb_res = adapter.call(
            "rollback",
            ctx("rb"),
            {
                "idempotencyKey": f"rb_bp_{self._run_tag}_0001",
                "forwardArtifact": artifact,
                "reason": "ce_sec_005_verification",
                "approvals": {"rollbackApproved": "01J00000000000000000000011"},
            },
        )
        self.assertTrue(rb_res["ok"] and rb_res["result"]["status"] == "applied", rb_res)
        self.assertEqual(frappe.db.get_value("Customer", cust_name, frappe_col), "preserved-adapter-data")

        ps_hidden = frappe.db.get_value(
            "Property Setter",
            {"doc_type": "Customer", "field_name": frappe_col, "property": "hidden"},
            "value",
        )
        self.assertEqual(str(ps_hidden), "1")

    # ------------------------------------------------------------------ 5. Policy DB persistence & hooks.py
    def test_05_runtime_policy_persistence_audit_and_doc_events_hook(self) -> None:
        policy_id = f"POL_CE005_TODO_{self._run_tag}".upper()
        role_policy_id = f"POL_CE005_ROLE_{self._run_tag}".upper()
        pol_v1 = {
            "policy_id": policy_id,
            "doctype": "ToDo",
            "policy_type": "INVARIANT_GUARD",
            "condition_expr": "description == 'FORBIDDEN_CE005_V1'",
            "required_role": None,
            "error_message": "Blocked by CE-SEC-005 runtime policy v1.",
        }
        pol_v2 = {
            "policy_id": policy_id,
            "doctype": "ToDo",
            "policy_type": "INVARIANT_GUARD",
            "condition_expr": "description == 'FORBIDDEN_CE005_V2'",
            "required_role": None,
            "error_message": "Blocked by CE-SEC-005 runtime policy v2.",
        }
        pol_role = {
            "policy_id": role_policy_id,
            "doctype": "ToDo",
            "policy_type": "INVARIANT_GUARD",
            "condition_expr": "description == 'ADMIN_ONLY_CE005'",
            "required_role": "System Manager",
            "error_message": "Requires System Manager role.",
        }

        created_todos = []
        staff_email = self._ensure_staff_user()
        try:
            res1 = endpoints.register_runtime_policy(pol_v1)
            self.assertTrue(res1["success"])
            self.assertEqual(res1["revision"], 1)
            self.assertEqual(res1["action"], "CREATED")

            res2 = endpoints.register_runtime_policy(pol_v2)
            self.assertTrue(res2["success"])
            self.assertEqual(res2["revision"], 2)
            self.assertEqual(res2["action"], "UPDATED")

            endpoints.register_runtime_policy(pol_role)
            frappe.db.commit()

            # Verify DB persistence & audit trail in MariaDB
            revs = endpoints.get_policy_revisions(policy_id)
            self.assertEqual([r["revision"] for r in revs], [1, 2])
            audit = endpoints.get_policy_audit_trail(policy_id=policy_id)
            self.assertEqual([a["action"] for a in audit], ["CREATED", "UPDATED"])

            # Clear in-memory policy cache to simulate fresh worker reading from MariaDB
            policy_catalog.reset()

            # Real Frappe doc.insert() triggers hooks.py doc_events['*']['validate']
            bad_todo = frappe.get_doc({"doctype": "ToDo", "description": "FORBIDDEN_CE005_V2"})
            with self.assertRaises((RuntimePolicyViolation, frappe.ValidationError)):
                bad_todo.insert(ignore_permissions=True)

            good_todo = frappe.get_doc({"doctype": "ToDo", "description": f"Allowed CE005 {self._run_tag}"})
            good_todo.insert(ignore_permissions=True)
            created_todos.append(good_todo.name)

            # Role-gated policy allows Administrator (System Manager) but blocks Sales User
            admin_only_ok = frappe.get_doc({"doctype": "ToDo", "description": "ADMIN_ONLY_CE005"})
            admin_only_ok.insert(ignore_permissions=True)
            created_todos.append(admin_only_ok.name)
            frappe.db.commit()

            frappe.set_user(staff_email)
            blocked_for_staff = frappe.get_doc({"doctype": "ToDo", "description": "ADMIN_ONLY_CE005"})
            with self.assertRaises((RuntimePolicyViolation, frappe.ValidationError)):
                blocked_for_staff.insert(ignore_permissions=True)
            frappe.set_user("Administrator")

            # Site isolation: explicit different site is refused inside live Frappe
            self.assertEqual(get_current_site_id(), self._site)
            with self.assertRaises(PermissionError):
                get_current_site_id("other-tenant.localhost")
            with self.assertRaises(PermissionError):
                policy_store.get_policies(site_id="other-tenant.localhost")
        finally:
            frappe.set_user("Administrator")
            for name in created_todos:
                if frappe.db.exists("ToDo", name):
                    frappe.delete_doc("ToDo", name, ignore_permissions=True, force=True)
            endpoints.unregister_runtime_policy(policy_id, doctype="ToDo")
            endpoints.unregister_runtime_policy(role_policy_id, doctype="ToDo")
            frappe.db.commit()

    # ------------------------------------------------------------------ 6. Negative security regressions
    def _ensure_staff_user(self) -> str:
        email = f"ce005-staff-{self._run_tag}@example.invalid"
        if not frappe.db.exists("User", email):
            u = frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": "CE005 Staff",
                    "enabled": 1,
                    "send_welcome_email": 0,
                    "user_type": "System User",
                    "roles": [{"role": "Sales User"}],
                }
            )
            u.insert(ignore_permissions=True)
            frappe.db.commit()
        return email

    def test_06_negative_security_regressions_real_session_and_fail_closed(self) -> None:
        staff_email = self._ensure_staff_user()

        # CE-SEC-004: no LLM endpoint in the module or among the whitelisted functions.
        # frappe.whitelisted holds function objects, so resolve each to its dotted path.
        self.assertFalse(hasattr(endpoints, "test_llm_connection"))
        self.assertFalse(hasattr(endpoints, "get_llm_config"))
        whitelisted = {f"{fn.__module__}.{fn.__qualname__}" for fn in frappe.whitelisted}
        # Positive control: the resolution finds the change engine's own endpoints.
        self.assertIn("change_engine.api.endpoints.apply_configuration_change", whitelisted)
        engine_llm = sorted(p for p in whitelisted if p.startswith("change_engine.") and "llm" in p.lower())
        self.assertEqual(engine_llm, [])

        # CE-SEC-001 & CE-SEC-003 under a real non-admin Frappe user session
        try:
            frappe.set_user(staff_email)
            self.assertNotIn("System Manager", endpoints.get_current_user_roles())

            spoofed_apply = endpoints.apply_configuration_change(
                doctype="Customer",
                field_def={"fieldname": f"custom_ce005_spoof_{self._run_tag}", "fieldtype": "Data", "label": "Spoof"},
                user_roles=["System Manager"],
            )
            self.assertFalse(spoofed_apply["success"])
            self.assertEqual(spoofed_apply["disposition"], "UNAUTHORIZED_ROLE")

            # No caller_roles here: the admin permission check itself must refuse the call
            # (with caller_roles, _reject_caller_context would refuse it first).
            with self.assertRaisesRegex(PermissionError, "admin permission required"):
                endpoints.register_runtime_policy(
                    {
                        "policy_id": f"POL_SPOOF_{self._run_tag}",
                        "doctype": "ToDo",
                        "policy_type": "INVARIANT_GUARD",
                        "condition_expr": "description == 'x'",
                    }
                )
            with self.assertRaises(PermissionError):
                endpoints.get_runtime_policies()
            with self.assertRaises(PermissionError):
                endpoints.get_policy_audit_trail()
            with self.assertRaises(PermissionError):
                endpoints.evaluate_document_policies("ToDo", {"description": "x"})
        finally:
            frappe.set_user("Administrator")

        # CE-SEC-002: Role lookup error fails closed (returns [], denies deploy & policy write)
        orig_get_roles = frappe.get_roles
        try:
            def _broken_roles(_user):
                raise RuntimeError("simulated DB role lookup outage")

            frappe.get_roles = _broken_roles
            self.assertEqual(endpoints.get_current_user_roles(), [])
            fail_closed_apply = endpoints.apply_configuration_change(
                doctype="Customer",
                field_def={"fieldname": f"custom_ce005_fc_{self._run_tag}", "fieldtype": "Data", "label": "FailClosed"},
                user_roles=["System Manager"],
            )
            self.assertFalse(fail_closed_apply["success"])
            self.assertEqual(fail_closed_apply["disposition"], "UNAUTHORIZED_ROLE")
            with self.assertRaises(PermissionError):
                endpoints.register_runtime_policy(
                    {
                        "policy_id": f"POL_FC_{self._run_tag}",
                        "doctype": "ToDo",
                        "policy_type": "INVARIANT_GUARD",
                        "condition_expr": "description == 'x'",
                    }
                )
        finally:
            frappe.get_roles = orig_get_roles

        # CE-SEC-003: Admin cannot override Tier 0, supply forbidden context params, or inject eval
        with self.assertRaises(PermissionError):
            endpoints.register_runtime_policy(
                RuntimePolicy(
                    policy_id="TIER0_SO_CREDIT_LIMIT_BYPASS",
                    doctype="Sales Order",
                    policy_type=PolicyType.INVARIANT_GUARD,
                    governance_tier=1,
                    condition_expr="1 == 2",
                    error_message="Should fail",
                )
            )
        with self.assertRaises(PermissionError):
            endpoints.unregister_runtime_policy("TIER0_SI_GL_POSTING_PROTECTION")
        with self.assertRaises(PermissionError):
            endpoints.register_runtime_policy(
                {
                    "policy_id": f"POL_CTX_{self._run_tag}",
                    "doctype": "ToDo",
                    "policy_type": "INVARIANT_GUARD",
                    "condition_expr": "description == 'x'",
                },
                site_id="tenant-b.localhost",
            )
        with self.assertRaises(PolicyExpressionError):
            endpoints.register_runtime_policy(
                {
                    "policy_id": f"POL_EVAL_{self._run_tag}",
                    "doctype": "ToDo",
                    "policy_type": "INVARIANT_GUARD",
                    "condition_expr": "__import__('os').system('id')",
                }
            )


class TestSec021RqJobSiteScope(RealBenchTestCase):
    """SEC-021 / R-032: the RQ Job list, count, single read and failed-job cleanup see only this site's exact
    `<site>::` job ids, in both directions (`acme` vs `acme2`, `x` vs `x.sa`).

    Jobs with crafted ids are planted straight into the `short` queue's failed registry (never enqueued, so
    no worker runs them) and deleted in tearDown. The "other" sites need not exist: the controller scopes by
    `frappe.local.site`, which the reverse-direction checks set to the twin name for one call."""

    UPSTREAM_CLEANUP = "frappe.core.doctype.rq_job.rq_job.remove_failed_jobs"

    def setUp(self) -> None:
        from frappe.utils.background_jobs import get_queue, get_redis_conn
        from rq.job import Job, JobStatus

        self.conn = get_redis_conn()
        self.queue = get_queue("short")
        self.registry = self.queue.failed_job_registry
        tag = f"sec021-{self._run_tag}-{uuid.uuid4().hex[:6]}"
        site = self._site
        self.ids = {
            "own": f"{site}::{tag}",
            "digit_twin": f"{site}2::{tag}",  # acme -> acme2
            "dot_twin": f"{site}.sa::{tag}",  # x -> x.sa
            "no_separator": f"{site}{tag}",
        }
        self.marks = {key: f"SEC021-{key}-{tag}" for key in self.ids}
        for key, job_id in self.ids.items():
            job = Job.create(
                "frappe.ping", kwargs={"marker": self.marks[key]}, id=job_id, connection=self.conn,
                origin=self.queue.name, status=JobStatus.FAILED,
            )
            job.save()
            self.registry.add(job, ttl=900, exc_string=f"Traceback: {self.marks[key]}")
        # The list walks only queues registered in Redis; enqueue registers them, planting does not.
        self.conn.sadd(self.queue.redis_queues_keys, self.queue.key)
        self.args = frappe._dict(
            filters=[["RQ Job", "queue", "=", "short"], ["RQ Job", "status", "=", "failed"]], page_length=100000
        )

    def tearDown(self) -> None:
        from rq.exceptions import NoSuchJobError
        from rq.job import Job

        for job_id in self.ids.values():
            try:
                self.registry.remove(job_id)
            except Exception:
                pass
            try:
                Job.fetch(job_id, connection=self.conn).delete()
            except NoSuchJobError:
                pass

    def _as_site(self, site: str, fn):
        saved = frappe.local.site
        frappe.local.site = site
        try:
            return fn()
        finally:
            frappe.local.site = saved

    def _controller(self):
        from frappe.model.document import get_controller

        return get_controller("RQ Job")

    def test_hooks_select_the_site_scoped_controller_and_cleanup(self) -> None:
        from change_engine.rq_job_controller import SiteScopedRQJob

        self.assertIs(self._controller(), SiteScopedRQJob)
        self.assertEqual(
            frappe.override_whitelisted_method(self.UPSTREAM_CLEANUP), "change_engine.rq_job_controller.remove_failed_jobs"
        )

    def test_list_and_count_show_only_exact_site_ids_both_ways(self) -> None:
        ctl = self._controller()
        for site, own_key in (
            (self._site, "own"),
            (f"{self._site}2", "digit_twin"),
            (f"{self._site}.sa", "dot_twin"),
        ):
            with self.subTest(site=site):
                rows = self._as_site(site, lambda: ctl.get_list(self.args))
                matched = self._as_site(site, lambda: ctl.get_matching_job_ids(self.args))
                count = self._as_site(site, lambda: ctl.get_count(self.args))
                planted = set(self.ids.values())
                self.assertEqual({r.name for r in rows} & planted, {self.ids[own_key]})  # positive control
                self.assertEqual(set(matched) & planted, {self.ids[own_key]})
                self.assertEqual(count, len(matched))
                text = json.dumps(rows, default=str)
                self.assertIn(self.marks[own_key], text)
                for key, mark in self.marks.items():
                    if key != own_key:
                        self.assertNotIn(mark, text, f"{key} job leaked into {site}'s list")

    def _refusal(self, job_id: str):
        with self.assertRaises(frappe.DoesNotExistError) as caught:
            frappe.get_doc("RQ Job", job_id)
        exc = caught.exception
        return type(exc), exc.args, exc.__cause__, exc.__context__

    def test_single_read_is_exact(self) -> None:
        """Round 1: a foreign id is refused exactly like a missing one (same class, args, no chained cause),
        so an existing foreign job cannot be told apart from an absent id."""
        doc = frappe.get_doc("RQ Job", self.ids["own"])  # positive control
        self.assertIn(self.marks["own"], doc.arguments)
        missing = self._refusal(f"{self._site}::sec021-missing-{uuid.uuid4().hex}")
        self.assertEqual(missing, (frappe.DoesNotExistError, (), None, None))
        for key in ("digit_twin", "dot_twin", "no_separator"):
            with self.subTest(key=key):
                self.assertEqual(self._refusal(self.ids[key]), missing)
                self.assertEqual(self._refusal(f"{self.ids[key]}-missing"), missing)

    def test_override_bypass_refused_in_process(self) -> None:
        """Round 1: the before_request hook is registered on this site and refuses the upload callback and
        re-exported aliases that would reach the upstream cleanup without the override. Round 2 (ADR-0016):
        the refusal is the route guard's fixed plain 404, never an engine exception with a traceback."""
        from werkzeug.exceptions import NotFound

        from change_engine.rq_job_controller import refuse_override_bypass

        self.assertIn("change_engine.rq_job_controller.refuse_override_bypass", frappe.get_hooks("before_request"))
        saved = frappe.local.form_dict
        try:
            for form in (
                {"method": self.UPSTREAM_CLEANUP},
                {"cmd": "frappe.tests.test_background_jobs.remove_failed_jobs"},
                {"method": "frappe.core.doctype.rq_job.test_rq_job.remove_failed_jobs"},
            ):
                with self.subTest(form=form):
                    frappe.local.form_dict = frappe._dict(form)
                    with self.assertRaises(NotFound) as caught:
                        refuse_override_bypass()
                    resp = caught.exception.get_response()
                    self.assertEqual((resp.status_code, resp.get_data(), resp.mimetype), (404, b"Not Found", "text/plain"))
            for form in ({"cmd": self.UPSTREAM_CLEANUP}, {"method": "frappe.client.get_list"}, {}):
                with self.subTest(form=form):  # positive controls: supported routes pass
                    frappe.local.form_dict = frappe._dict(form)
                    self.assertIsNone(refuse_override_bypass())
        finally:
            frappe.local.form_dict = saved

    def test_failed_job_cleanup_deletes_only_this_sites_jobs(self) -> None:
        from rq.job import Job

        frappe.get_attr(frappe.override_whitelisted_method(self.UPSTREAM_CLEANUP))()
        self.assertFalse(Job.exists(self.ids["own"], connection=self.conn), "own failed job not removed")
        for key in ("digit_twin", "dot_twin", "no_separator"):
            with self.subTest(key=key):
                self.assertTrue(Job.exists(self.ids[key], connection=self.conn), f"{key} job was deleted")
                self.assertIn(self.ids[key], self.registry.get_job_ids())

    # ---------------------------------------------------------------- round 5 (Eldon items 27 and New 2)
    ALIASES = (
        "frappe.tests.test_background_jobs.remove_failed_jobs",
        "frappe.core.doctype.rq_job.test_rq_job.remove_failed_jobs",
    )
    OURS = "change_engine.rq_job_controller.remove_failed_jobs"
    RUN_SCHEDULED = "frappe.core.doctype.scheduled_job_type.scheduled_job_type.run_scheduled_job"
    CALL_WHITELISTED = "frappe.utils.safe_exec.call_whitelisted_function"

    def _assert_jobs_kept(self, keys) -> None:
        from rq.job import Job

        for key in keys:
            self.assertTrue(Job.exists(self.ids[key], connection=self.conn), f"{key} failed job was deleted")
            self.assertIn(self.ids[key], self.registry.get_job_ids())

    def _run_as_worker(self, queue_args: dict):
        """Run one job as the worker does (upstream background_jobs.execute_job, before_job hooks first), in-process."""
        from frappe.utils.background_jobs import execute_job

        saved = getattr(frappe.local, "job", None)
        try:
            return execute_job(**{**queue_args, "is_async": False})
        finally:
            frappe.local.job = saved

    def _job_args(self, method: str, **kwargs) -> dict:
        return dict(site=self._site, method=method, event=None, job_name=method, kwargs=kwargs, user="Administrator")

    def test_jobs_naming_the_upstream_cleanup_are_refused_before_they_run(self) -> None:
        """Item 27: a job whose method, Scheduled Job Type `job_type` or `frappe.enqueue` `function` names the upstream
        cleanup or an alias is refused by the before_job hook, so no planted job is deleted, the caller's own included.
        The replacement run through the same worker path is the positive control: it deletes only this site's job."""
        self.assertIn("change_engine.rq_job_controller.refuse_override_bypass_job", frappe.get_hooks("before_job"))
        cases = [(name, {}) for name in (self.UPSTREAM_CLEANUP, *self.ALIASES)]
        cases += [(self.RUN_SCHEDULED, {"job_type": name}) for name in (self.UPSTREAM_CLEANUP, *self.ALIASES)]
        cases += [(self.CALL_WHITELISTED, {"function": name}) for name in self.ALIASES]
        for method, kwargs in cases:
            with self.subTest(method=method, kwargs=kwargs):
                with self.assertRaises(frappe.PermissionError):
                    self._run_as_worker(self._job_args(method, **kwargs))
                self._assert_jobs_kept(self.ids)
        self._run_as_worker(self._job_args(self.OURS))  # positive control
        from rq.job import Job

        self.assertFalse(Job.exists(self.ids["own"], connection=self.conn), "the replacement did not run as a job")
        self._assert_jobs_kept(("digit_twin", "dot_twin", "no_separator"))

    def _drop_scheduled_rows(self, *methods: str) -> None:
        from frappe.utils.background_jobs import get_job

        for method in methods:
            for name in frappe.get_all("Scheduled Job Type", filters={"method": method}, pluck="name"):
                frappe.delete_doc("Scheduled Job Type", name, force=True, ignore_permissions=True)
            job = get_job(f"scheduled_job::{method}")
            if job:
                job.delete()
        frappe.db.commit()

    def test_scheduled_job_type_naming_the_upstream_cleanup_is_refused_on_save(self) -> None:
        """Item 27: the Scheduled Job Type validate hook refuses the upstream cleanup and its aliases, on insert and on a
        later edit, with the route guard's plain 404 (ADR-0016); the replacement is accepted (positive control)."""
        from werkzeug.exceptions import NotFound

        self._drop_scheduled_rows(self.UPSTREAM_CLEANUP, *self.ALIASES, self.OURS)
        try:
            for method in (self.UPSTREAM_CLEANUP, *self.ALIASES, f" {self.UPSTREAM_CLEANUP} "):
                with self.subTest(insert=method):
                    doc = frappe.get_doc({"doctype": "Scheduled Job Type", "method": method, "frequency": "Daily"})
                    with self.assertRaises(NotFound) as caught:
                        doc.insert()
                    resp = caught.exception.get_response()
                    self.assertEqual((resp.status_code, resp.get_data(), resp.mimetype), (404, b"Not Found", "text/plain"))
                    self.assertFalse(frappe.db.exists("Scheduled Job Type", {"method": method}))
            ours = frappe.get_doc({"doctype": "Scheduled Job Type", "method": self.OURS, "frequency": "Daily"}).insert()
            self.assertTrue(frappe.db.exists("Scheduled Job Type", ours.name))  # positive control
            ours.method = self.UPSTREAM_CLEANUP
            with self.assertRaises(NotFound):
                ours.save()
        finally:
            frappe.db.rollback()
            self._drop_scheduled_rows(self.UPSTREAM_CLEANUP, *self.ALIASES, self.OURS)

    def test_forced_run_of_a_saved_upstream_row_spares_the_twins(self) -> None:
        """Item 27: a Scheduled Job Type row saved before the validate hook existed (inserted here past validate) is
        forced through the whitelisted `execute_event`; the queued job, run as the worker runs it, is refused and every
        planted failed job survives. Round 7: a row runs only a hook-registered method, so a replacement row is refused
        too and a forced run of an upstream hook row is the positive control (its last run time moves)."""
        import json as _json

        from frappe.core.doctype.scheduled_job_type.scheduled_job_type import execute_event
        from frappe.utils.background_jobs import get_job

        self._drop_scheduled_rows(self.UPSTREAM_CLEANUP, self.OURS)
        try:
            row = frappe.get_doc({"doctype": "Scheduled Job Type", "method": self.UPSTREAM_CLEANUP, "frequency": "Daily"})
            row.db_insert()  # past validate, as a row saved before this fix
            frappe.db.commit()
            self.assertTrue(frappe.db.exists("Scheduled Job Type", row.name))
            execute_event(_json.dumps({"name": row.name}))
            job = get_job(f"scheduled_job::{self.UPSTREAM_CLEANUP}")
            self.assertIsNotNone(job, "the forced run did not queue a job")
            with self.assertRaises(frappe.PermissionError):
                self._run_as_worker(job.kwargs)
            self._assert_jobs_kept(self.ids)

            ours = frappe.get_doc({"doctype": "Scheduled Job Type", "method": self.OURS, "frequency": "Daily"}).insert()
            frappe.db.commit()
            execute_event(_json.dumps({"name": ours.name}))
            job = get_job(f"scheduled_job::{self.OURS}")
            self.assertIsNotNone(job, "the forced run did not queue a job")
            self._run_as_worker(job.kwargs)
            self._assert_jobs_kept(self.ids)  # round 7: not a hook method, so it does not run

            hook_row = frappe.db.get_value("Scheduled Job Type", {"method": self.HOOK_METHOD}, "name")
            frappe.db.set_value("Scheduled Job Type", hook_row, "last_execution", "2000-01-01 00:00:00")
            frappe.db.commit()
            execute_event(_json.dumps({"name": hook_row}))
            job = get_job(f"scheduled_job::{self.HOOK_METHOD}")
            self.assertIsNotNone(job, "the forced run did not queue a job")
            self._run_as_worker(job.kwargs)  # positive control
            ran = frappe.db.get_value("Scheduled Job Type", hook_row, "last_execution")
            self.assertGreater(str(ran), "2000-01-01 00:00:00", "the hook row did not run")
        finally:
            self._drop_scheduled_rows(self.UPSTREAM_CLEANUP, self.OURS)
            job = get_job(f"scheduled_job::{self.HOOK_METHOD}")
            if job:
                job.delete()

    def test_bypass_refusal_logs_each_value_cut_to_200_characters(self) -> None:
        """New 2: the bypass hook runs before auth, so each caller value it logs is cut to 200 characters.

        A real handler on the engine's own logger, at the level the bench sets (ERROR unless DEV_SERVER), so the
        test also proves the refusal is written at all; a WARNING record would be dropped there.
        """
        import logging

        from werkzeug.exceptions import NotFound

        from change_engine.rq_job_controller import refuse_override_bypass

        logged = []

        class Capture(logging.Handler):
            def emit(self, record):
                logged.append(record.getMessage())

        capture = Capture()
        engine_logger = frappe.logger("rq_job_scope")
        engine_logger.addHandler(capture)
        saved = frappe.local.form_dict
        try:
            frappe.local.form_dict = frappe._dict(cmd="c" * 5000, method=" " * 5000 + self.UPSTREAM_CLEANUP)
            with self.assertRaises(NotFound):
                refuse_override_bypass()
        finally:
            frappe.local.form_dict = saved
            engine_logger.removeHandler(capture)
        self.assertEqual(len(logged), 1, "the refusal was not written at the logger's level")
        self.assertIn("cmd='" + "c" * 199 + " ", logged[0])
        self.assertNotIn("c" * 200, logged[0])
        self.assertLess(len(logged[0]), 700)

    # ---------------------------------------------------------------- round 6 (Eldon New 1)
    # A System Manager's Email Template, rendered through the whitelisted get_email_template, reached frappe.call and
    # frappe.enqueue(now=True), which ran the upstream cleanup in-process (no request hook, no job, so neither bypass
    # hook saw it) and deleted the prefix twin's failed jobs. The bench config written by infra/dev/docker/entrypoint.sh
    # (`disable_render_safe_exec: 0`) gives every render the restricted globals. One test per route, so each starts
    # with its own planted jobs.
    TWINS_FIRST = ("digit_twin", "dot_twin", "no_separator", "own")
    # Our own refusals (change_engine.sec_021_rq_sinks), each with its exact message.
    SINK_REFUSAL = (SyntaxError, "Reading Job attributes is not allowed")
    CALLBACK_REFUSAL = (frappe.PermissionError if frappe else None,
                        "A background job callback must be a function, not a name")

    @contextlib.contextmanager
    def _post_request(self, path: str):
        """A real POST request object, as on the HTTP route: upstream execute_cmd checks the request's method before
        it runs a whitelisted function, so without one a sandboxed `frappe.call` stops before the call."""
        from werkzeug.test import EnvironBuilder

        had_request = hasattr(frappe.local, "request")
        saved_request = getattr(frappe.local, "request", None)
        frappe.local.request = EnvironBuilder(method="POST", path=path).get_request()
        try:
            yield
        finally:
            if had_request:
                frappe.local.request = saved_request
            else:
                del frappe.local.request

    def _render_stored_template(self, body: str):
        """Store `body` as an Email Template and render it through get_email_template under a real POST request object.
        Return the rendered email, or the AttributeError the render raised."""
        from frappe.email.doctype.email_template.email_template import get_email_template

        name = f"sec021-tpl-{self._run_tag}-{uuid.uuid4().hex[:6]}"
        try:
            with self._post_request(
                "/api/method/frappe.email.doctype.email_template.email_template.get_email_template"
            ):
                frappe.get_doc(
                    {"doctype": "Email Template", "name": name, "subject": "sec021", "use_html": 1, "response_html": body}
                ).insert()
                return get_email_template(name, "{}")
        except AttributeError as exc:
            return exc
        finally:
            frappe.delete_doc("Email Template", name, force=True, ignore_permissions=True)
            frappe.db.commit()

    def _assert_template_cannot_run_the_cleanup(self, body: str, name: str) -> None:
        outcome = self._render_stored_template(body)
        self._assert_jobs_kept(self.TWINS_FIRST)
        self.assertIsInstance(outcome, AttributeError, "the template rendered")
        self.assertEqual(str(outcome), f"module has no attribute '{name}'")

    def test_template_frappe_call_of_a_cleanup_alias_deletes_nothing(self) -> None:
        self._assert_template_cannot_run_the_cleanup(
            "{{ frappe.call('frappe.tests.test_background_jobs.remove_failed_jobs') }}", "call"
        )

    def test_template_frappe_call_through_the_upload_callback_deletes_nothing(self) -> None:
        self._assert_template_cannot_run_the_cleanup(
            "{{ frappe.call('frappe.handler.upload_file', method='%s') }}" % self.UPSTREAM_CLEANUP, "call"
        )

    def test_template_enqueue_now_of_a_cleanup_alias_deletes_nothing(self) -> None:
        self._assert_template_cannot_run_the_cleanup(
            "{{ frappe.enqueue('frappe.tests.test_background_jobs.remove_failed_jobs', now=True) }}", "enqueue"
        )

    def test_bench_config_restricts_render_globals(self) -> None:
        """The mechanism, with positive controls: a benign template renders through the same route, and the ERP-007
        print helper stays a render global, so the restricted globals do not break the engine's print path."""
        from frappe.utils.jinja import get_jenv
        from frappe.utils.safe_exec import is_render_exec_enabled

        self.assertTrue(is_render_exec_enabled(), "the bench config leaves Jinja renders unrestricted")
        jenv = get_jenv()
        # NamespaceDict answers a missing name with a raising stub, so test membership, never hasattr.
        self.assertNotIn("call", jenv.globals["frappe"])
        self.assertNotIn("enqueue", jenv.globals["frappe"])
        self.assertIn("render_frappe_sales_invoice_html", jenv.globals)
        rendered = self._render_stored_template("{{ 'sec021-' ~ frappe.utils.cint('7') }}")
        self.assertIn("sec021-7", rendered["message"])

    # ---------------------------------------------------------------- round 7 (the sinks themselves)
    # Every route above ends in upstream code that matches by site-name prefix, trims every site, or hands a sandbox
    # the shared Redis queue client. These tests reach that code by routes no name check sees: the function objects
    # themselves, a virtual field's options, a Notification condition, a template given a live document, a Scheduled
    # Job Type, and the failure callback. Production installs the sinks when the before_request or before_job hook
    # imports rq_job_controller, so each test imports it first, as those hooks do.
    PURGE = ("frappe.utils.doctor.purge_pending_jobs", "frappe.tests.test_scheduler.purge_pending_jobs")
    HOOK_METHOD = "frappe.deferred_insert.save_to_db"  # in upstream scheduler_events; flushes deferred inserts

    def _hooks_import(self) -> None:
        import change_engine.rq_job_controller  # noqa: F401  (what before_request and before_job import)

    def _redis_delete_twins(self, receiver: str) -> str:
        keys = ", ".join(repr(f"rq:job:{self.ids[key]}") for key in ("digit_twin", "dot_twin"))
        return f"{receiver}.connection.delete({keys})"

    def _own_queued(self) -> set:
        from frappe.utils.background_jobs import get_queues

        return {j for q in get_queues() for j in q.get_job_ids() if j.startswith(f"{self._site}::")}

    def _drop_jobs(self, job_ids) -> None:
        from rq.exceptions import NoSuchJobError
        from rq.job import Job

        for job_id in job_ids:
            try:
                Job.fetch(job_id, connection=self.conn).delete()
            except NoSuchJobError:
                pass

    def _todo(self):
        return frappe.get_doc({"doctype": "ToDo", "description": f"sec021 {self._run_tag}"}).insert()

    def _drop_todo(self, name: str) -> None:
        try:
            frappe.get_doc("ToDo", name).unlock()
        except Exception:
            pass
        frappe.delete_doc("ToDo", name, force=True, ignore_permissions=True)

    def _read_virtual_field(self, options: str):
        """A virtual Custom Field on ToDo: upstream evaluates its `options` on every read (model/document.py
        get_valid_dict, safe_eval with the live document as `doc`). Since frappe 15.131 (commit 7299d685) those globals
        are only `expression_safe_globals()`, the data helpers, and a document gives an expression only its read
        methods (commit 57c9bb6a); before, they were the full exec globals. Return the read row, or what the insert or
        read raised."""
        self._hooks_import()
        fieldname = f"sec021_v{uuid.uuid4().hex[:6]}"
        queued_before, todo_name, field = self._own_queued(), None, None
        try:
            with self._post_request("/api/resource/ToDo"):
                field = frappe.get_doc({
                    "doctype": "Custom Field", "dt": "ToDo", "fieldname": fieldname, "label": fieldname,
                    "fieldtype": "Data", "is_virtual": 1, "options": options,
                }).insert()
                todo_name = self._todo().name
                return frappe.get_doc("ToDo", todo_name).as_dict()
        except Exception as exc:
            return exc
        finally:
            frappe.db.rollback()
            if todo_name:
                self._drop_todo(todo_name)
            if field:
                frappe.delete_doc("Custom Field", field.name, force=True, ignore_permissions=True)
            frappe.db.commit()
            frappe.clear_cache(doctype="ToDo")
            self._drop_jobs(self._own_queued() - queued_before)

    def _eval_with_full_globals(self, code: str, **eval_locals):
        """The route that still hands an expression the full exec globals: `safe_eval` with `get_safe_globals()`, what
        a virtual field's `options` got before frappe 15.131, under a real POST request (as `_read_virtual_field`).
        This is where the sinks themselves must refuse. Return the value, or what the evaluation raised."""
        from frappe.utils.safe_exec import get_safe_globals

        self._hooks_import()
        try:
            with self._post_request("/api/resource/ToDo"):
                return frappe.safe_eval(code=code, eval_globals=get_safe_globals(), eval_locals=eval_locals)
        except Exception as exc:
            return exc

    def _assert_refused(self, outcome, *accepted) -> None:
        """`outcome` is one of the `accepted` refusals, each an (exception type, exact message) pair. Never any
        exception: a refusal that is not listed fails, and so does a value (the expression ran)."""
        self.assertTrue(
            any(isinstance(outcome, kind) and str(outcome) == message for kind, message in accepted),
            f"not one of the expected refusals {accepted!r}: {outcome!r}",
        )

    def _callback_named_jobs(self, job_ids) -> list:
        """The ids among `job_ids` of jobs whose success or failure callback is stored as the name `builtins.print`."""
        from rq.job import Job

        return [job.id for job in Job.fetch_many(list(job_ids), connection=self.conn) if job and "builtins.print" in (
            job._success_callback_name, job._failure_callback_name)]

    def _plant_own_failed_job(self) -> None:
        from rq.job import Job, JobStatus

        if not Job.exists(self.ids["own"], connection=self.conn):
            job = Job.create("frappe.ping", kwargs={"marker": self.marks["own"]}, id=self.ids["own"],
                             connection=self.conn, origin=self.queue.name, status=JobStatus.FAILED)
            job.save()
            self.registry.add(job, ttl=900, exc_string=f"Traceback: {self.marks['own']}")

    def test_upstream_cleanup_and_list_code_scope_exact_ids_by_every_name(self) -> None:
        """The sink: the upstream function objects (no override, no hook in the way) delete and list only this
        site's exact ids, so no route that reaches them by any name can touch a prefix twin."""
        import importlib

        from frappe.core.doctype.rq_job.rq_job import RQJob

        self._hooks_import()
        self.assertEqual(set(RQJob.get_matching_job_ids(self.args)) & set(self.ids.values()), {self.ids["own"]})
        for dotted in (self.UPSTREAM_CLEANUP, *self.ALIASES):
            with self.subTest(dotted=dotted):
                module, name = dotted.rsplit(".", 1)
                getattr(importlib.import_module(module), name)()
                self._assert_jobs_kept(("digit_twin", "dot_twin", "no_separator"))
        from rq.job import Job

        self.assertFalse(Job.exists(self.ids["own"], connection=self.conn), "positive control: own job not removed")

    def test_virtual_field_options_cannot_run_a_cleanup_alias(self) -> None:
        """Round 10. A virtual field's `options` no longer has `frappe.call` or `frappe.enqueue` (frappe 15.131,
        expression globals), so upstream refuses the read before the alias runs and nothing is deleted, this site's
        own job included. Positive control, on the route that still has the full exec globals: the alias does run
        (this site's own failed job, planted again for each case, is deleted), so the twins' jobs survive because the
        cleanup is exact, not because the expression never ran."""
        from rq.job import Job

        for options, name in (
            ("frappe.call('frappe.tests.test_background_jobs.remove_failed_jobs')", "call"),
            ("frappe.enqueue('frappe.tests.test_background_jobs.remove_failed_jobs', now=True)", "enqueue"),
        ):
            with self.subTest(options=options):
                self._plant_own_failed_job()
                outcome = self._read_virtual_field(options)
                self._assert_jobs_kept(self.TWINS_FIRST)  # the own job too: the refused read ran nothing
                self._assert_refused(outcome, (AttributeError, f"module has no attribute '{name}'"))
                outcome = self._eval_with_full_globals(options)
                self.assertNotIsInstance(outcome, Exception, f"positive control: the alias did not run: {outcome!r}")
                self._assert_jobs_kept(("digit_twin", "dot_twin", "no_separator"))
                self.assertFalse(Job.exists(self.ids["own"], connection=self.conn),
                                 "positive control: the alias did not run the cleanup")

    def test_virtual_field_options_cannot_reach_the_redis_queue_client(self) -> None:
        """`frappe.enqueue(...)`, `doc.queue_action(...)` and the RQ Job document's `job` return an RQ job whose
        `connection` is the bench's shared Redis queue client. Through a virtual field the read is refused: by the sink,
        or, since frappe 15.131, earlier by upstream (no `frappe.enqueue` or `frappe.get_doc` in the expression globals,
        and no `queue_action` on a document in any expression). Given the full exec globals, the sink itself refuses
        every attribute read on the job; `queue_action`'s job is handed in as a value there, because the document check
        now refuses `doc.queue_action` in every `safe_eval`."""
        upstream = {
            "frappe.enqueue('frappe.handler.ping')": (AttributeError, "module has no attribute 'enqueue'"),
            "doc.queue_action('get_title', enqueue_after_commit=False)": (
                frappe.DocumentAccessNotAllowedError, "Expressions cannot use <strong>queue_action</strong> of a document"),
            f"frappe.get_doc('RQ Job', {self.ids['own']!r}).job": (AttributeError, "module has no attribute 'get_doc'"),
        }
        for receiver, refusal in upstream.items():
            with self.subTest(receiver=receiver):
                outcome = self._read_virtual_field(self._redis_delete_twins(receiver))
                self._assert_jobs_kept(self.TWINS_FIRST)
                self._assert_refused(outcome, self.SINK_REFUSAL, refusal)
        row = self._read_virtual_field("doc.description + frappe.utils.cstr(1)")  # positive control
        self.assertIsInstance(row, dict, row)

        queued_before, todo = self._own_queued(), self._todo()
        try:
            queued_job = todo.queue_action("get_title", enqueue_after_commit=False)
            for receiver, eval_locals in (
                ("frappe.enqueue('frappe.handler.ping')", {}),
                ("job", {"job": queued_job}),
                (f"frappe.get_doc('RQ Job', {self.ids['own']!r}).job", {}),
            ):
                with self.subTest(full_globals=receiver):
                    outcome = self._eval_with_full_globals(self._redis_delete_twins(receiver), doc=todo, **eval_locals)
                    self._assert_jobs_kept(self.TWINS_FIRST)
                    self._assert_refused(outcome, self.SINK_REFUSAL)
        finally:
            self._drop_todo(todo.name)
            frappe.db.commit()
            self._drop_jobs(self._own_queued() - queued_before)

    def test_notification_condition_cannot_reach_the_redis_queue_client(self) -> None:
        """Notification, Webhook, Service Level Agreement and Inventory Dimension conditions all run safe_eval with
        the live document; a Notification is the representative real route (evaluated on the ToDo's insert). Its save
        check evaluates the condition on a plain dict, where `doc.queue_action` is None, so the `and` passes it."""
        self._hooks_import()
        receiver = "doc.queue_action('get_title', enqueue_after_commit=False)"
        condition = f"doc.queue_action and {self._redis_delete_twins(receiver)}"
        queued_before, todo_name = self._own_queued(), None
        alert = frappe.get_doc({
            "doctype": "Notification", "name": f"sec021-n-{self._run_tag}-{uuid.uuid4().hex[:6]}",
            "document_type": "ToDo", "event": "New", "channel": "System Notification", "subject": "sec021",
            "condition": condition, "enabled": 1, "recipients": [{"receiver_by_document_field": "owner"}],
        }).insert()
        frappe.db.commit()  # so the rollback below keeps it and its delete clears the notification cache
        try:
            try:
                todo_name = self._todo().name
            except Exception as exc:
                outcome = exc
            else:
                outcome = None
            self._assert_jobs_kept(self.TWINS_FIRST)
            self.assertIsNotNone(outcome, "the condition ran without a refusal")
        finally:
            frappe.db.rollback()
            if todo_name:
                self._drop_todo(todo_name)
            frappe.delete_doc("Notification", alert.name, force=True, ignore_permissions=True)
            frappe.db.commit()
            self._drop_jobs(self._own_queued() - queued_before)

    def test_template_given_a_live_document_cannot_reach_the_redis_queue_client(self) -> None:
        from jinja2.exceptions import SecurityError

        self._hooks_import()
        queued_before, todo = self._own_queued(), self._todo()
        try:
            body = "{{ %s }}" % self._redis_delete_twins("doc.queue_action('get_title', enqueue_after_commit=False)")
            with self.assertRaises(frappe.ValidationError) as raised:  # upstream wraps every TemplateError
                frappe.render_template(body, {"doc": todo})
            self.assertIsInstance(raised.exception.__context__, SecurityError)
            self._assert_jobs_kept(self.TWINS_FIRST)
            self.assertEqual(frappe.render_template("{{ doc.description }}", {"doc": todo}), todo.description)
        finally:
            self._drop_todo(todo.name)
            frappe.db.commit()
            self._drop_jobs(self._own_queued() - queued_before)

    def test_scheduled_job_type_runs_only_hook_methods(self) -> None:
        """A Scheduled Job Type runs its method by name with no whitelist check. `purge_pending_jobs()` (and its
        upstream test re-export) empties every queue of every site, so a row naming it is refused in-process, through
        `run_scheduled_job`, and through a forced run on the worker path; the twins' queued jobs survive."""
        from frappe.core.doctype.scheduled_job_type.scheduled_job_type import execute_event, run_scheduled_job
        from frappe.utils.background_jobs import get_job
        from rq.job import Job

        self._hooks_import()
        queued = {}
        for key in ("digit_twin", "dot_twin", "own"):
            job = Job.create("frappe.ping", id=f"{self.ids[key]}-queued", connection=self.conn, origin=self.queue.name)
            self.queue.enqueue_job(job)
            queued[key] = job.id
        self._drop_scheduled_rows(*self.PURGE)
        try:
            for method in self.PURGE:
                with self.subTest(method=method):
                    row = frappe.get_doc({"doctype": "Scheduled Job Type", "method": method, "frequency": "Daily"})
                    row.insert()
                    frappe.db.commit()
                    with self.assertRaises(frappe.PermissionError):
                        row.execute()
                    run_scheduled_job(method)
                    execute_event(json.dumps({"name": row.name}))
                    job = get_job(f"scheduled_job::{method}")
                    self.assertIsNotNone(job, "the forced run did not queue a job")
                    self._run_as_worker(job.kwargs)
                    for key in ("digit_twin", "dot_twin", "own"):
                        self.assertIn(queued[key], self.queue.get_job_ids(), f"{key} queued job was purged")
            frappe.get_doc("Scheduled Job Type", {"method": self.HOOK_METHOD}).execute()  # positive control
        finally:
            self._drop_scheduled_rows(*self.PURGE)
            self._drop_jobs(queued.values())

    def test_job_callbacks_named_by_a_string_are_refused(self) -> None:
        """RQ stores a callback given as a dotted name and the worker imports and calls it when the job ends, with the
        job and the shared Redis queue client. A sandbox can pass one through `frappe.enqueue(on_failure=...)`; upstream
        only ever passes functions. Refused directly, given the full exec globals and through a virtual field, so no
        such job is queued."""
        import frappe.utils.background_jobs as background_jobs
        from frappe.utils.background_jobs import enqueue

        self._hooks_import()
        queued_before = self._own_queued()
        try:
            for name in ("on_success", "on_failure"):
                with self.subTest(direct=name):
                    with self.assertRaises(frappe.PermissionError):
                        enqueue("frappe.handler.ping", **{name: "builtins.print"})
            expression = (
                "frappe.enqueue('frappe.handler.ping', on_success='builtins.print', on_failure='builtins.print').id"
            )
            # Through a virtual field: our refusal, or, since frappe 15.131, upstream's (no `frappe.enqueue` there).
            outcome = self._read_virtual_field(expression)
            self._assert_refused(outcome, self.CALLBACK_REFUSAL, (AttributeError, "module has no attribute 'enqueue'"))
            # Given the full exec globals the expression reaches `enqueue`, and our refusal is what stops it: no job
            # with such a callback is queued (checked first, so a stored name fails here), and the refusal is ours.
            outcome = self._eval_with_full_globals(expression.removesuffix(".id"))
            self.assertEqual(self._callback_named_jobs(self._own_queued() - queued_before), [],
                             "a job with a callback named by a string was queued")
            self._assert_refused(outcome, self.CALLBACK_REFUSAL)
            self.assertEqual(background_jobs.Callback(frappe.ping).name, "frappe.ping")  # positive control: a function
        finally:
            self._drop_jobs(self._own_queued() - queued_before)

    def test_failure_callback_trims_only_the_failing_jobs_site(self) -> None:
        """The default failure callback trims the failed-job registry to `rq_failed_jobs_limit`; upstream trims every
        site's jobs. With a limit of 1 (keep none), a failure of this site's job trims only this site's jobs."""
        import frappe.utils.background_jobs as background_jobs
        from rq.job import Job
        from rq.utils import import_attribute

        self._hooks_import()
        failing = Job.create("frappe.ping", kwargs={"site": self._site}, connection=self.conn)
        had_limit, saved = "rq_failed_jobs_limit" in frappe.local.conf, frappe.local.conf.get("rq_failed_jobs_limit")
        frappe.local.conf.rq_failed_jobs_limit = 1
        try:
            # RQ resolves the callback by its stored dotted name when a job fails, so resolve it the same way.
            import_attribute("frappe.utils.background_jobs.truncate_failed_registry")(failing, self.conn, None, None, None)
        finally:
            if had_limit:
                frappe.local.conf.rq_failed_jobs_limit = saved
            else:
                frappe.local.conf.pop("rq_failed_jobs_limit", None)
        self._assert_jobs_kept(("digit_twin", "dot_twin", "no_separator"))
        self.assertFalse(Job.exists(self.ids["own"], connection=self.conn), "positive control: own job not trimmed")
        self.assertNotEqual(background_jobs.truncate_failed_registry.__module__, "frappe.utils.background_jobs")

    # ---------------------------------------------------------------- round 10 (start-up install, fresh processes)
    # Eldon's round-9 item 1: every engine entry installs the sinks at start-up, not when a hook first runs. Each test
    # starts a fresh process the way the running engine's own entry starts one.
    ENTRYPOINT = os.path.join("/", "home", "frappe", "entrypoint.sh")  # the image's copy of the repo's entrypoint.sh
    GUNICORN_REPLAY = """
import json, sys
from gunicorn.app.wsgiapp import WSGIApplication
app = WSGIApplication("%(prog)s [OPTIONS] [APP_MODULE]", prog="gunicorn")  # the master: argv and GUNICORN_CMD_ARGS
app.load()  # a worker after the fork: imports the app module
import frappe.core.doctype.rq_job.rq_job as rq_job, frappe.utils.background_jobs as jobs, frappe.utils.safe_exec as ex
from jinja2.sandbox import SandboxedEnvironment
print(json.dumps({"filter": rq_job.filter_current_site_jobs.__module__,
    "trim": jobs.truncate_failed_registry.__module__, "callback": jobs.Callback.__module__,
    "attribute_read": getattr(ex._validate_attribute_read, "sec_021", False),
    "jinja": getattr(SandboxedEnvironment.is_safe_attribute, "sec_021", False),
    "hook_module_loaded": "change_engine.rq_job_controller" in sys.modules,
    "gunicorn_settings_set": sorted(set(vars(sys.modules.get("change_engine.sec_021_rq_sinks", json)))
                                    & set(app.cfg.settings))}))
"""

    def _gunicorn_replay(self, argv, env) -> dict:
        import json
        import subprocess
        import sys

        run = subprocess.run([sys.executable, "-c", self.GUNICORN_REPLAY, *argv], env=env, cwd=self._sites_path,
                             capture_output=True, text=True, timeout=180, check=False)
        self.assertEqual(run.returncode, 0, run.stderr[-2000:])
        return json.loads(run.stdout.strip().splitlines()[-1])

    def test_web_entries_install_the_sinks_before_any_request(self) -> None:
        """The running engine is PID 1 of this container (the entrypoint execs gunicorn). Its exact argv and
        environment are replayed in a fresh interpreter through gunicorn's own loader: the master's config load, then
        the app import a worker does after the fork. No request is served, so no hook has run, and the five sinks are
        already installed. The same for the hosted app (`change_engine.wsgi`, same gunicorn settings). Control: without
        the entry's `GUNICORN_CMD_ARGS` the same replay leaves every upstream sink in place."""
        from pathlib import Path

        argv = [arg.decode() for arg in Path("/proc/1/cmdline").read_bytes().split(b"\0") if arg]
        environ = dict(item.decode().split("=", 1)
                       for item in Path("/proc/1/environ").read_bytes().split(b"\0") if b"=" in item)
        self.assertTrue(argv[1].endswith("/gunicorn"), f"PID 1 is not gunicorn: {argv[:2]}")
        self.assertIn("GUNICORN_CMD_ARGS", environ, "the entrypoint did not export the sinks config to gunicorn")
        installed = {"filter": "change_engine.sec_021_rq_sinks", "trim": "change_engine.sec_021_rq_sinks",
                     "callback": "change_engine.sec_021_rq_sinks", "attribute_read": True, "jinja": True,
                     "hook_module_loaded": False, "gunicorn_settings_set": []}  # the sinks module sets no setting
        gunicorn_args = argv[2:]  # after the interpreter and the gunicorn script: what gunicorn parses
        hosted = [*gunicorn_args[:-1], "change_engine.wsgi:application"]
        for label, args in (("running entry " + gunicorn_args[-1], gunicorn_args), ("hosted", hosted)):
            with self.subTest(entry=label):
                self.assertEqual(self._gunicorn_replay(args, environ), installed)
        without = {k: v for k, v in environ.items() if k != "GUNICORN_CMD_ARGS"}
        control = self._gunicorn_replay(gunicorn_args, without)
        self.assertEqual((control["filter"], control["trim"], control["attribute_read"]),
                         ("frappe.core.doctype.rq_job.rq_job", "frappe.utils.background_jobs", False), control)

    def test_worker_entry_installs_the_sinks_before_any_job(self) -> None:
        """A fresh burst worker, started with the entrypoint's own worker command, takes one job that carries the
        upstream failure-callback name (as a job queued before a deploy does) and fails before any before_job hook:
        its site has a config (`rq_failed_jobs_limit` 2) but no database, so `frappe.connect` fails. Only a start-up
        install makes that trim site-scoped (the security review's M1): upstream would trim every site's failed jobs
        to one. This site's and the twins' failed jobs survive; positive control: two of the job's own site's three
        failed jobs are trimmed. The `long` queue's waiting jobs are set aside so the worker runs only this one."""
        import re
        import shutil
        import subprocess
        import sys

        from frappe.utils.background_jobs import get_queue
        from rq import Callback
        from rq.exceptions import NoSuchJobError
        from rq.job import Job, JobStatus

        with open(self.ENTRYPOINT, encoding="utf-8") as handle:
            found = re.search(r"exec python -c '([^']+)' \\\n\s*frappe worker ", handle.read())
        self.assertIsNotNone(found, "the entrypoint's worker no longer starts through the sinks wrapper")
        ghost = f"sec021w-{uuid.uuid4().hex[:8]}"
        ghost_dir = os.path.join(self._sites_path, ghost)
        ghost_ids = [f"{ghost}::{self._run_tag}-{n}" for n in range(3)]
        failing_id = f"{ghost}::{self._run_tag}-failing"
        long_queue = get_queue("long")
        waiting = long_queue.get_job_ids()
        os.mkdir(ghost_dir)
        try:
            with open(os.path.join(ghost_dir, "site_config.json"), "w", encoding="utf-8") as handle:
                json.dump({"rq_failed_jobs_limit": 2}, handle)
            for job_id in ghost_ids:
                job = Job.create("frappe.ping", id=job_id, connection=self.conn, origin=self.queue.name,
                                 status=JobStatus.FAILED)
                job.save()
                self.registry.add(job, ttl=900, exc_string="sec021")
            self.conn.delete(long_queue.key)
            failing = Job.create(
                "frappe.utils.background_jobs.execute_job", id=failing_id, connection=self.conn,
                kwargs={"site": ghost, "method": "frappe.ping", "event": None, "job_name": "frappe.ping", "kwargs": {},
                        "user": "Administrator", "is_async": True},
                on_failure=Callback("frappe.utils.background_jobs.truncate_failed_registry"), timeout=60)
            long_queue.enqueue_job(failing)
            run = subprocess.run(
                [sys.executable, "-c", found.group(1), "frappe", "worker", "--queue", "long", "--burst"],
                cwd=self._sites_path, capture_output=True, text=True, timeout=180, check=False)
            self.assertEqual(run.returncode, 0, run.stderr[-2000:])
            failed = Job.fetch(failing_id, connection=self.conn)
            self.assertEqual(failed.get_status(), JobStatus.FAILED)
            self.assertIn("site must be fully initialized", failed.exc_info or "", "the job did not fail before hooks")
            self._assert_jobs_kept(("own", "digit_twin", "dot_twin", "no_separator"))
            kept = [job_id for job_id in ghost_ids if Job.exists(job_id, connection=self.conn)]
            self.assertEqual(len(kept), 1, f"positive control: the job's own site was not trimmed to one ({kept})")
        finally:
            shutil.rmtree(ghost_dir, ignore_errors=True)
            for job_id in (*ghost_ids, failing_id):
                for registry in (self.registry, long_queue.failed_job_registry):
                    registry.remove(job_id)
                try:
                    Job.fetch(job_id, connection=self.conn).delete()
                except NoSuchJobError:
                    pass
            self.conn.delete(long_queue.key)
            if waiting:
                self.conn.rpush(long_queue.key, *waiting)


ERP022_COMPANY, ERP022_ABBR = "ERP022 Synthetic Trading", "E22"


class TestErp022ClerkInvoiceRealBench(RealBenchTestCase):
    """ERP-022: a user with only Accounts User bills in company currency; every exchange-rate route stays refused."""

    POLICY = "TIER0_SI_CURRENCY_OVERRIDE"
    USD_LINES = {"currency": "USD", "conversion_rate": 3.75}

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        from erpnext.setup.setup_wizard.setup_wizard import setup_complete

        today = frappe.utils.getdate()
        if not frappe.db.exists("Company", ERP022_COMPANY):
            setup_complete(frappe._dict({
                "country": "Saudi Arabia", "currency": "SAR", "fy_start_date": f"{today.year}-01-01",
                "fy_end_date": f"{today.year}-12-31", "company_name": ERP022_COMPANY, "company_abbr": ERP022_ABBR,
                "chart_of_accounts": "Standard", "domain": "Distribution", "full_name": "ERP022 Owner",
                "email": "owner.erp022@example.invalid", "language": "English",
            }))
            frappe.set_user("Administrator")

        def ensure(doctype: str, name: str, **fields: Any) -> str:
            if not frappe.db.exists(doctype, name):
                frappe.get_doc({"doctype": doctype, **fields}).insert(ignore_permissions=True)
            return name

        def leaf(doctype: str) -> str:
            return frappe.get_all(doctype, filters={"is_group": 0}, pluck="name", order_by="name asc", limit=1)[0]

        debtors = frappe.db.get_value("Company", ERP022_COMPANY, "default_receivable_account")
        cls.usd_debtors = ensure(
            "Account", f"ERP022 Debtors USD - {ERP022_ABBR}", account_name="ERP022 Debtors USD", company=ERP022_COMPANY,
            parent_account=frappe.db.get_value("Account", debtors, "parent_account"), account_type="Receivable",
            account_currency="USD")
        party = {"customer_type": "Company", "customer_group": leaf("Customer Group"), "territory": leaf("Territory")}
        ensure("Customer", "ERP022 Customer", customer_name="ERP022 Customer", **party)
        ensure("Customer", "ERP022 Customer USD", customer_name="ERP022 Customer USD", default_currency="USD",
               accounts=[{"company": ERP022_COMPANY, "account": cls.usd_debtors}], **party)
        ensure("Item", "ERP022-ITEM", item_code="ERP022-ITEM", item_name="ERP022 Item", item_group=leaf("Item Group"),
               stock_uom="Nos", is_stock_item=1)
        cls.warehouse = frappe.db.get_value("Warehouse", {"company": ERP022_COMPANY, "warehouse_name": "Stores"})
        stock = frappe.get_doc({
            "doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": ERP022_COMPANY,
            "items": [{"item_code": "ERP022-ITEM", "qty": 50, "basic_rate": 10, "t_warehouse": cls.warehouse}]})
        stock.insert(ignore_permissions=True).submit()
        cls.users = {}
        for key, roles in (("clerk", ["Accounts User"]), ("manager", ["Accounts User", "Accounts Manager"])):
            email = f"erp022-{key}-{cls._run_tag}@example.invalid"
            cls.users[key] = ensure("User", email, email=email, first_name=f"ERP022 {key}", enabled=1,
                                    send_welcome_email=0, user_type="System User", roles=[{"role": role} for role in roles])
        frappe.db.commit()

    def _invoice(self, **fields: Any):
        return frappe.get_doc({
            "doctype": "Sales Invoice", "customer": "ERP022 Customer", "company": ERP022_COMPANY, "currency": "SAR",
            "items": [{"item_code": "ERP022-ITEM", "qty": 1, "rate": 15}], **fields})

    def _usd_invoice(self, **fields: Any):
        return self._invoice(**{"customer": "ERP022 Customer USD", "debit_to": self.usd_debtors, **self.USD_LINES, **fields})

    def _delivery(self):
        """A delivery made from a sales order, both by Administrator."""
        from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

        order = frappe.get_doc({
            "doctype": "Sales Order", "customer": "ERP022 Customer", "company": ERP022_COMPANY, "currency": "SAR",
            "delivery_date": frappe.utils.today(),
            "items": [{"item_code": "ERP022-ITEM", "qty": 2, "rate": 15, "warehouse": self.warehouse}]}).insert()
        order.submit()
        note = make_delivery_note(order.name).insert()
        note.submit()
        return order, note

    def _refused(self, action) -> None:
        with self.assertRaises(frappe.ValidationError) as ctx:
            action()
        self.assertIn(self.POLICY, str(ctx.exception), "refused by this policy, not by another check")

    def test_clerk_bills_in_company_currency_from_every_ordinary_source(self) -> None:
        from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return
        from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice as from_order
        from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice as from_delivery

        order, note = self._delivery()
        other_order, _ = self._delivery()
        frappe.set_user(self.users["clerk"])
        self.assertNotIn("Accounts Manager", frappe.get_roles())
        for source, make in (("typed in", self._invoice), ("delivery note", lambda: from_delivery(note.name)),
                             ("sales order", lambda: from_order(other_order.name))):
            with self.subTest(source):
                invoice = make().insert()
                self.assertEqual((invoice.conversion_rate, invoice.party_account_currency), (1.0, "SAR"))
                invoice = frappe.get_doc("Sales Invoice", invoice.name)
                invoice.save()
                invoice.submit()
                self.assertEqual(invoice.docstatus, 1)
        with self.subTest("return"):
            credit = make_sales_return(invoice.name).insert()
            credit.submit()
            self.assertEqual(credit.grand_total, -invoice.grand_total)
        with self.subTest("amended"):
            first = self._invoice().insert()
            first.submit()
            frappe.set_user("Administrator")  # the role's own cancel right is not what this test checks
            frappe.get_doc("Sales Invoice", first.name).cancel()
            frappe.set_user(self.users["clerk"])
            amended = frappe.copy_doc(first)
            amended.amended_from, amended.docstatus = first.name, 0
            self.assertEqual(amended.insert().amended_from, first.name)

    def test_clerk_is_refused_every_foreign_currency_route_and_a_manager_is_not(self) -> None:
        frappe.set_user(self.users["clerk"])
        for name, fields in (("rate 3.75", {}), ("rate 1", {"conversion_rate": 1})):
            with self.subTest(name):
                self._refused(self._usd_invoice(**fields).insert)
        # A customer with a posting skips the engine's own account currency check, and the engine keeps the rate of 1
        # when only the currency is edited: without the guard 15 USD would post as 15 SAR.
        self._invoice().insert().submit()
        draft = self._invoice().insert()
        draft.currency = "USD"
        self._refused(draft.save)

        frappe.set_user(self.users["manager"])
        foreign = self._usd_invoice().insert()
        self.assertEqual((foreign.conversion_rate, foreign.party_account_currency), (3.75, "USD"))
        frappe.set_user(self.users["clerk"])
        foreign = frappe.get_doc("Sales Invoice", foreign.name)
        foreign.save()  # unchanged, as before
        foreign.conversion_rate = 3.8
        self._refused(foreign.save)


if __name__ == "__main__":
    unittest.main()
