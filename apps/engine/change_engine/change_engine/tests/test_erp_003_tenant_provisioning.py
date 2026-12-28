"""
Unit tests for ERP-003: Scripted site-per-tenant creation.

Validates:
1. Tenant configuration validation (shared ERP-039 tenant_id rule, strict RFC 1123 site_name, apps, db_name, country).
2. Rejection of injection payloads (including payloads ending in .localhost) and invalid hostnames.
3. Regional market defaults (SA, AE, EG, QA per ADR-0024).
4. Plan generation with redacted credentials, v15-compatible flags, and developer_mode=0 default.
5. Absence of fabricated engine-invisibility keys (ADR-0016 is gateway/network-enforced, not site_config).
6. Safe site_config writes via `bench --site <site> set-config` (no `python -c` or `frappe.conf.save()`).
7. Secret handling: no secrets on host CLI argv, env forwarding via docker compose exec, admin password returned or written to 0600 credentials file, secret masking on errors.
8. Fail-closed verification on missing root password, new-site failure, set-config failure, and list-apps failure/mismatch.
9. Compose runtime targeting (`docker compose exec -T` via provision_tenant_site.py and provision_tenant.sh; no `ce-engine-dev`).
10. BPL-046 index sync right after new-site: Frappe's own updatedb, only ADD INDEX sent, any other DDL fails closed.
11. ERP-022 ledger settings (ADR-0033, Q-23): set before any posting, read back, fail closed, never changed under postings;
    and `--ledger-settings-only`, the same step alone after company setup.
"""

import ast
import json
import os
import secrets
import shlex
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[5]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DOCKER_DIR = REPO_ROOT / "infra" / "dev" / "docker"
sys.path.insert(0, str(SCRIPTS_DIR))

from provision_tenant_site import (  # noqa: E402
    DEFAULT_IN_SCOPE_APPS,
    INDEX_SYNC_PY,
    _COUNT_LINES_NAMING_SITE,
    LEDGER_SETTINGS,
    LOOK_BEFORE_CREATE_PY,
    LEDGER_SETTINGS_PY,
    REGIONAL_SETTINGS_PY,
    SUPPORTED_COUNTRIES,
    ProvisioningError,
    ProvisioningTimeout,
    TenantConfig,
    TenantProvisioner,
    index_sync_command,
    ledger_settings_command,
    look_before_create_command,
    main as cli_main,
    regional_settings_command,
    still_running_check,
)

LOOK_CLEAR = json.dumps({"site_folder": False, "database": False})  # ERP-022: neither the folder nor the database is there
INDEX_SYNC_OK = json.dumps({"tables": 838, "indexes_added": ["ALTER TABLE `tabX` ADD INDEX `creation`(`creation`)"],
                            "modify_not_sent": 0})


def _regional_report(code="SA", before=None):
    want = {"time_zone": SUPPORTED_COUNTRIES[code]["time_zone"], "country": SUPPORTED_COUNTRIES[code]["name"],
            "language": "ar"}
    return json.dumps({"regional_settings": {"country_code": code, "before": before or dict.fromkeys(want, ""),
                                             "after": want, "engine_time_zone": want["time_zone"],
                                             "administrator_time_zone": {"before": "Asia/Kolkata",
                                                                         "after": want["time_zone"]},
                                             "users_changed": 2}})


def _bench_ok(cmd):
    """Every bench call succeeds; the look before creating, index sync, ledger and regional settings steps report."""
    if LOOK_BEFORE_CREATE_PY in cmd:
        return 0, LOOK_CLEAR, ""
    if REGIONAL_SETTINGS_PY in cmd:
        return 0, _regional_report(cmd[-1] or "SA"), ""
    if LEDGER_SETTINGS_PY in cmd:
        return 0, json.dumps({"ledger_settings": json.loads(cmd[-1])}), ""
    return (0, INDEX_SYNC_OK, "") if INDEX_SYNC_PY in cmd else (0, "OK", "")


class TestERP003TenantProvisioning(unittest.TestCase):
    def test_01_valid_tenant_config_defaults(self):
        """Standard valid tenant_id defaults to SA (SAR), Arabic, .localhost domain, and developer_mode=False."""
        cfg = TenantConfig(tenant_id="t_acme_corp", country="SA")
        self.assertEqual(cfg.tenant_id, "t_acme_corp")
        self.assertEqual(cfg.country, "SA")
        self.assertEqual(cfg.currency, "SAR")
        self.assertEqual(cfg.language, "ar")
        self.assertEqual(cfg.time_zone, "Asia/Riyadh")
        self.assertEqual(cfg.site_name, "t-acme-corp.localhost")
        self.assertTrue(cfg.db_name.startswith("_t_"))
        self.assertEqual(cfg.apps, DEFAULT_IN_SCOPE_APPS)
        self.assertFalse(cfg.developer_mode)

    def test_02_invalid_tenant_id_rejection_including_underscores(self):
        """ERP-039 (ADR-0099 1.1-1.3): ids outside the shared rule are refused as given, never lower-cased."""
        invalid_ids = [
            "", "a", "t_", "t_ab", "acme-corp", "acme_corp", "tenant_01", "t-acme-corp", "TENANT_A", "T_ACME",
            "t_Acme", "t_acme_", "t__acme", "t_" + "a" * 62, "t_acme corp", "t_acme\n", " t_acme", "t_acme ",
            "t_acme\x00", "t_acme/../x", "t_acme';DROP TABLE x;--", "t_acme.evil", "t_acme$corp", "platform",
            "t_\u0430cme", "t_acme\uff11", "t_\u0130acme", "t_frappe_co", "t_my_erpnext",
        ]
        for bad_id in invalid_ids:
            with self.subTest(tenant_id=bad_id):
                with self.assertRaises(ProvisioningError):
                    TenantConfig(tenant_id=bad_id, country="SA")
        for not_str in (None, b"t_acme", 12345):
            with self.subTest(tenant_id=not_str):
                with self.assertRaises(ProvisioningError):
                    TenantConfig(tenant_id=not_str, country="SA")

    def test_02b_valid_tenant_ids_are_stored_unchanged(self):
        """Valid ids keep their exact spelling; the default site label swaps `_` for `-` (ADR-0099 1.2)."""
        for good_id, site in (("t_abc", "t-abc.localhost"), ("t_" + "a" * 61, "t-" + "a" * 61 + ".localhost"),
                              ("t_a__b", "t-a--b.localhost"), ("t_0rg_9", "t-0rg-9.localhost")):
            with self.subTest(tenant_id=good_id):
                cfg = TenantConfig(tenant_id=good_id, country="SA")
                self.assertEqual(cfg.tenant_id, good_id)
                self.assertEqual(cfg.site_name, site)

    def test_03_strict_site_name_validation_and_injection_rejection(self):
        """Reject injection payloads ending in .localhost and all malformed hostnames."""
        valid_sites = [
            "acme-corp.localhost",
            "riyadh.tenants.local",
            "sub-1.tenant-a.example",
        ]
        for site in valid_sites:
            with self.subTest(valid_site=site):
                cfg = TenantConfig(tenant_id="t_valid_tenant", country="SA", site_name=site)
                self.assertEqual(cfg.site_name, site)

        invalid_sites = [
            "'; import os; os.system('id'); '.localhost",
            "\"`id`\".localhost",
            "$(whoami).localhost",
            "bad\nname.localhost",
            "bad name.localhost",
            "bad_host.localhost",
            ".localhost",
            "localhost",
            "foo..localhost",
            "-bad.localhost",
            "bad-.localhost",
            "127.0.0.1",
            ("a" * 64) + ".localhost",
            ("ab." * 85) + "com",
        ]
        for bad_site in invalid_sites:
            with self.subTest(invalid_site=bad_site):
                with self.assertRaises(ProvisioningError):
                    TenantConfig(tenant_id="t_valid_tenant", country="SA", site_name=bad_site)

    def test_03b_explicit_site_name_that_is_another_tenants_default_site_is_refused(self):
        """ERP-039 round 4 (RULES 42 M1): an explicit site name may not be another tenant's default site, in any case
        or as a lookalike that reads back as another tenant-shaped id (same check as the backend site_map guard)."""
        for bad_site in ("t-alpha.localhost", "T-Alpha.LOCALHOST", "t-al-pha.localhost", "t-beta-x.localhost",
                         "t-beta-2.localhost", "t-frappe-co.localhost", "t-abc.localhost"):
            with self.subTest(site=bad_site):
                with self.assertRaisesRegex(ProvisioningError, "default site of another tenant"):
                    TenantConfig(tenant_id="t_beta", country="SA", site_name=bad_site)
        # Lookalikes that are not hostnames at all are refused earlier, by the hostname rules.
        for bad_site in ("t_alpha.localhost", "t-аlpha.localhost", "t-alpha-.localhost", "t-alpha.localhost."):
            with self.subTest(site=bad_site):
                with self.assertRaises(ProvisioningError):
                    TenantConfig(tenant_id="t_beta", country="SA", site_name=bad_site)
        for good_site in ("t-beta.localhost", "T-BETA.localhost", "t-alpha.example.test", "t-alpha.sub.localhost",
                          "t-alpha.localhost.sa", "acme-corp.localhost", "t-ab.localhost"):
            with self.subTest(site=good_site):
                cfg = TenantConfig(tenant_id="t_beta", country="SA", site_name=good_site)
                self.assertEqual(cfg.site_name, good_site.lower())

    def test_04_other_input_validation_guards(self):
        """Reject invalid country, apps, db_name, db_host, compose_project, and service_name."""
        with self.assertRaises(ProvisioningError):
            TenantConfig(tenant_id="t_tenant_us", country="US")
        with self.assertRaises(ProvisioningError):
            TenantConfig(tenant_id="t_tenant_sa", country="SA", apps=[])
        with self.assertRaises(ProvisioningError):
            TenantConfig(tenant_id="t_tenant_sa", country="SA", apps=["erpnext; rm -rf /"])
        with self.assertRaises(ProvisioningError):
            TenantConfig(tenant_id="t_tenant_sa", country="SA", db_name="bad-db-name")
        with self.assertRaises(ProvisioningError):
            TenantConfig(tenant_id="t_tenant_sa", country="SA", db_host="mariadb;id")

        cfg = TenantConfig(tenant_id="t_tenant_sa", country="SA")
        with self.assertRaises(ProvisioningError):
            TenantProvisioner(config=cfg, compose_project="bad project!")
        with self.assertRaises(ProvisioningError):
            TenantProvisioner(config=cfg, service_name="engine;id")

    def test_05_four_phase_1_markets(self):
        """All four ADR-0024 markets (SA, AE, EG, QA) configure correct currencies and timezones."""
        expected = {
            "SA": ("SAR", "Asia/Riyadh"),
            "AE": ("AED", "Asia/Dubai"),
            "EG": ("EGP", "Africa/Cairo"),
            "QA": ("QAR", "Asia/Qatar"),
        }
        for country_code, (exp_cur, exp_tz) in expected.items():
            cfg = TenantConfig(tenant_id=f"t_tenant_{country_code.lower()}", country=country_code)
            self.assertEqual(cfg.currency, exp_cur)
            self.assertEqual(cfg.time_zone, exp_tz)
            self.assertEqual(cfg.language, "ar")

    def test_06_plan_redacts_secrets_uses_v15_flags_and_omits_fake_invisibility_keys(self):
        """Dry-run plan redacts passwords, uses v15 flags, sets developer_mode=0, and omits fake keys."""
        root_secret = "test-root-" + secrets.token_hex(8)
        admin_secret = "test-admin-" + secrets.token_hex(8)
        db_secret = "test-db-" + secrets.token_hex(8)

        cfg = TenantConfig(
            tenant_id="t_riyadh_trading",
            country="SA",
            site_name="riyadh.tenants.local",
            admin_password=admin_secret,
            db_password=db_secret,
        )
        provisioner = TenantProvisioner(
            config=cfg,
            compose_project="platform-local",
            mariadb_root_password=root_secret,
        )
        result = provisioner.provision(dry_run=True)
        serialized = json.dumps(result)

        # No secrets leaked in dry-run plan
        self.assertNotIn(root_secret, serialized)
        self.assertNotIn(admin_secret, serialized)
        self.assertNotIn(db_secret, serialized)

        plan = result["plan"]
        cmd = plan["commands"]["new_site"]
        self.assertEqual(cmd[:3], ["bench", "new-site", "riyadh.tenants.local"])
        self.assertIn("--db-host", cmd)
        self.assertIn("--mariadb-user-host-login-scope=%", cmd)
        self.assertIn("--db-root-password", cmd)
        self.assertNotIn("--mariadb-root-password", cmd)
        self.assertNotIn("--no-mariadb-socket", cmd)
        self.assertNotIn("--db-user", cmd)

        for app in DEFAULT_IN_SCOPE_APPS:
            self.assertIn(app, cmd)

        # No fabricated engine-invisibility keys; developer_mode defaults to 0
        overrides = plan["site_config_overrides"]
        self.assertNotIn("engine_invisibility", overrides)
        self.assertNotIn("disable_website", overrides)
        self.assertEqual(overrides["developer_mode"], 0)
        self.assertEqual(overrides["currency"], "SAR")
        self.assertEqual(overrides["country"], "Saudi Arabia")

        # set_config plan uses `bench --site ... set-config`, never python -c (the BPL-046 index sync is python)
        set_cfg_cmds = plan["commands"]["set_config"]
        self.assertTrue(all(c[:4] == ["bench", "--site", "riyadh.tenants.local", "set-config"] for c in set_cfg_cmds))
        self.assertNotIn("frappe.conf.save", serialized)
        self.assertNotIn("python", json.dumps(set_cfg_cmds))
        self.assertEqual(plan["commands"]["index_sync"], index_sync_command("riyadh.tenants.local"))
        self.assertEqual(plan["commands"]["ledger_settings"],
                         ledger_settings_command("riyadh.tenants.local", DEFAULT_IN_SCOPE_APPS))

    def test_07_live_provisioning_uses_set_config_env_secrets_and_returns_admin_password(self):
        """Live flow keeps secrets off command argv, uses bench set-config, and returns admin_password."""
        calls = []
        root_secret = "test-root-" + secrets.token_hex(8)

        def mock_executor(cmd, env_overrides=None):
            calls.append((cmd, env_overrides or {}))
            if cmd[:4] == ["bench", "--site", "t-dubai-logistics.localhost", "list-apps"]:
                return 0, json.dumps({"t-dubai-logistics.localhost": ["frappe", "erpnext", "hrms", "change_engine"]}), ""
            return _bench_ok(cmd)

        cfg = TenantConfig(tenant_id="t_dubai_logistics", country="AE")
        provisioner = TenantProvisioner(
            config=cfg,
            mariadb_root_password=root_secret,
            executor=mock_executor,
        )
        result = provisioner.provision(dry_run=False)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["installed_apps"], ["frappe", "erpnext", "hrms", "change_engine"])
        self.assertTrue(result["admin_password"])
        self.assertFalse(result["developer_mode"])

        # ERP-022: the look before creating runs first, the root password only in its environment
        self.assertEqual(calls[0], (look_before_create_command("t-dubai-logistics.localhost", "mariadb", cfg.db_name),
                                    {"DB_ROOT_PASSWORD": root_secret}))
        # Then: sh -ec invoking bench new-site with secrets strictly in env_overrides, NOT in cmd argv
        new_site_cmd, new_site_env = calls[1]
        self.assertEqual(new_site_cmd[:2], ["sh", "-ec"])
        self.assertEqual(new_site_env["DB_ROOT_PASSWORD"], root_secret)
        self.assertEqual(new_site_env["ADMIN_PASSWORD"], result["admin_password"])
        self.assertEqual(new_site_env["DB_PASSWORD"], result["db_password"])
        flat_cmd = " ".join(new_site_cmd)
        self.assertNotIn(root_secret, flat_cmd)
        self.assertNotIn(result["admin_password"], flat_cmd)
        self.assertNotIn(result["db_password"], flat_cmd)

        # Second call: the BPL-046 index sync, without secrets; its report is returned
        self.assertEqual(calls[2], (index_sync_command("t-dubai-logistics.localhost"), {}))
        self.assertEqual(result["index_sync"], json.loads(INDEX_SYNC_OK))

        # Middle calls: bench --site <site> set-config (no python -c or frappe.conf.save)
        cfg_calls = [cmd for cmd, _ in calls[3:-3]]
        self.assertEqual(len(cfg_calls), 7)
        for cmd in cfg_calls:
            self.assertEqual(cmd[:4], ["bench", "--site", "t-dubai-logistics.localhost", "set-config"])
        self.assertIn(
            ["bench", "--site", "t-dubai-logistics.localhost", "set-config", "--parse", "developer_mode", "0"],
            cfg_calls,
        )

        # Then: bench --site <site> list-apps --format json
        self.assertEqual(
            calls[-3][0],
            ["bench", "--site", "t-dubai-logistics.localhost", "list-apps", "--format", "json"],
        )

        # Then the ERP-022 ledger settings, without secrets; the read-back values are returned
        self.assertEqual(calls[-2], (ledger_settings_command("t-dubai-logistics.localhost", cfg.apps), {}))
        self.assertEqual(result["ledger_settings"], [list(row) for row in LEDGER_SETTINGS])

        # Final call: the ERP-022 regional settings the engine reads (System Settings), for the site's country
        self.assertEqual(calls[-1], (regional_settings_command("t-dubai-logistics.localhost", "AE"), {}))
        self.assertEqual(result["regional_settings"]["engine_time_zone"], "Asia/Dubai")

    def test_08_fail_closed_behaviors_and_error_secret_masking(self):
        """Missing root password, failed set-config, failed/mismatched list-apps all fail closed."""
        cfg = TenantConfig(tenant_id="t_cairo_retail", country="EG")

        # 1. Missing root password fails closed without calling executor
        called = []
        no_pwd_prov = TenantProvisioner(
            config=cfg,
            mariadb_root_password="",
            executor=lambda cmd: called.append(cmd) or (0, "", ""),
        )
        with self.assertRaises(ProvisioningError):
            no_pwd_prov.provision(dry_run=False)
        self.assertEqual(called, [])

        # 2. bench new-site error redacts leaked passwords
        root_secret = "test-root-" + secrets.token_hex(8)
        fail_new_site = TenantProvisioner(
            config=cfg,
            mariadb_root_password=root_secret,
            executor=lambda cmd: (1, "", f"failed with {root_secret}"),
        )
        with self.assertRaises(ProvisioningError) as ctx:
            fail_new_site.provision(dry_run=False)
        self.assertNotIn(root_secret, str(ctx.exception))
        self.assertIn("<REDACTED>", str(ctx.exception))

        # 3. set-config failure raises ProvisioningError
        def fail_on_set_config(cmd):
            if "set-config" in cmd:
                return 1, "", "config write error"
            return _bench_ok(cmd)

        fail_cfg_prov = TenantProvisioner(
            config=cfg,
            mariadb_root_password=root_secret,
            executor=fail_on_set_config,
        )
        with self.assertRaises(ProvisioningError) as ctx_cfg:
            fail_cfg_prov.provision(dry_run=False)
        self.assertIn("Failed applying site_config", str(ctx_cfg.exception))

        # 4. list-apps failure does NOT fall back to requested apps (must fail closed)
        def fail_on_list_apps(cmd):
            if "list-apps" in cmd:
                return 1, "", "site missing"
            return _bench_ok(cmd)

        fail_list_prov = TenantProvisioner(
            config=cfg,
            mariadb_root_password=root_secret,
            executor=fail_on_list_apps,
        )
        with self.assertRaises(ProvisioningError) as ctx_list:
            fail_list_prov.provision(dry_run=False)
        self.assertIn("list-apps failed", str(ctx_list.exception))

        # 5. list-apps missing a requested app fails closed
        def missing_app_list(cmd):
            if "list-apps" in cmd:
                return 0, json.dumps({"t-cairo-retail.localhost": ["frappe", "erpnext"]}), ""
            return _bench_ok(cmd)

        missing_app_prov = TenantProvisioner(
            config=cfg,
            mariadb_root_password=root_secret,
            executor=missing_app_list,
        )
        with self.assertRaises(ProvisioningError) as ctx_missing:
            missing_app_prov.provision(dry_run=False)
        self.assertIn("missing requested apps", str(ctx_missing.exception))

        # 6. list-apps invalid JSON fails closed
        def bad_json_list(cmd):
            if "list-apps" in cmd:
                return 0, "not-json", ""
            return _bench_ok(cmd)

        bad_json_prov = TenantProvisioner(
            config=cfg,
            mariadb_root_password=root_secret,
            executor=bad_json_list,
        )
        with self.assertRaises(ProvisioningError):
            bad_json_prov.provision(dry_run=False)

    def test_09_docker_compose_exec_targets_project_without_cli_secrets(self):
        """_default_executor uses `docker compose exec -T -e VAR` and never targets ce-engine-dev."""
        root_secret = "test-root-" + secrets.token_hex(8)
        admin_secret = "test-admin-" + secrets.token_hex(8)
        cfg = TenantConfig(tenant_id="t_doha_traders", country="QA", admin_password=admin_secret)
        provisioner = TenantProvisioner(
            config=cfg,
            compose_project="platform-test",
            mariadb_root_password=root_secret,
        )

        recorded = []

        def fake_subprocess_run(cmd, **kwargs):
            recorded.append((cmd, kwargs))
            proc = mock.MagicMock()
            proc.returncode = 0
            if "list-apps" in cmd:
                proc.stdout = json.dumps({"t-doha-traders.localhost": ["frappe", "erpnext", "hrms", "change_engine"]})
            else:
                proc.stdout = _bench_ok(cmd)[1]
            proc.stderr = ""
            return proc

        with mock.patch("provision_tenant_site.subprocess.run", side_effect=fake_subprocess_run):
            result = provisioner.provision(dry_run=False)

        self.assertEqual(result["status"], "success")
        first_cmd, first_kwargs = recorded[0]
        self.assertEqual(first_cmd[:2], ["docker", "compose"])
        self.assertIn("--project-name", first_cmd)
        self.assertIn("platform-test", first_cmd)
        self.assertIn("exec", first_cmd)
        self.assertIn("-T", first_cmd)
        self.assertIn("engine", first_cmd)
        self.assertNotIn("ce-engine-dev", " ".join(first_cmd))
        # Forwarded via -e VARNAME only; secret values are in env, never in argv
        self.assertIn("-e", first_cmd)
        self.assertNotIn(root_secret, " ".join(first_cmd))
        self.assertNotIn(admin_secret, " ".join(first_cmd))
        self.assertNotIn(result["db_password"], " ".join(first_cmd))
        self.assertEqual(first_kwargs["env"]["DB_ROOT_PASSWORD"], root_secret)
        self.assertEqual(first_kwargs["env"]["ADMIN_PASSWORD"], admin_secret)

    def test_10_cli_dry_run_and_credentials_file_permissions(self):
        """CLI dry-run redacts secrets; live CLI with --credentials-file writes 0600 file and omits secrets from stdout."""
        cli_script = SCRIPTS_DIR / "provision_tenant_site.py"
        secret_probe = "test-probe-" + secrets.token_hex(8)

        res = subprocess.run(
            [
                sys.executable, str(cli_script),
                "--tenant-id", "t_doha_traders",
                "--country", "QA",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn(secret_probe, res.stdout)
        data = json.loads(res.stdout)
        self.assertEqual(data["status"], "dry_run")
        self.assertEqual(data["plan"]["currency"], "QAR")
        self.assertEqual(data["plan"]["country"], "QA")
        self.assertEqual(data["plan"]["site_config_overrides"]["developer_mode"], 0)

        # Verify main() --credentials-file writes mode 0600 file and omits secrets from stdout JSON
        import io
        from contextlib import redirect_stdout
        from provision_tenant_site import main as cli_main

        def fake_subprocess_run(cmd, **kwargs):
            proc = mock.MagicMock()
            proc.returncode = 0
            if "list-apps" in cmd:
                proc.stdout = json.dumps({"t-doha-traders.localhost": ["frappe", "erpnext", "hrms", "change_engine"]})
            else:
                proc.stdout = _bench_ok(cmd)[1]
            proc.stderr = ""
            return proc

        with tempfile.TemporaryDirectory() as tmpdir:
            creds_path = Path(tmpdir) / "tenant-creds.json"
            stdout_buf = io.StringIO()
            with mock.patch("provision_tenant_site.subprocess.run", side_effect=fake_subprocess_run), \
                 mock.patch.dict(os.environ, {"DB_ROOT_PASSWORD": secret_probe}), \
                 redirect_stdout(stdout_buf):
                rc = cli_main([
                    "--tenant-id", "t_doha_traders",
                    "--country", "QA",
                    "--compose-project", "platform-test",
                    "--credentials-file", str(creds_path),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            out_json = json.loads(stdout_buf.getvalue())
            self.assertEqual(out_json["status"], "success")
            self.assertNotIn("admin_password", out_json)
            self.assertNotIn("db_password", out_json)
            self.assertEqual(out_json["credentials_file"], str(creds_path))
            mode = stat.S_IMODE(os.stat(creds_path).st_mode)
            self.assertEqual(mode, 0o600)
            written = json.loads(creds_path.read_text(encoding="utf-8"))
            self.assertTrue(written["admin_password"])
            self.assertTrue(written["db_password"])

    def test_credentials_file_refuses_existing_files_and_symlinks(self):
        """Credential storage never overwrites an existing file or follows a symlink."""
        from provision_tenant_site import _write_credentials_file
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "existing"
            target.write_text("preserve", encoding="utf-8")
            link = Path(tmpdir) / "link"
            link.symlink_to(target)
            for path in (target, link):
                with self.assertRaises(FileExistsError):
                    _write_credentials_file(path, {"password": "secret"})
            self.assertEqual(target.read_text(encoding="utf-8"), "preserve")

    def test_cli_rejects_password_arguments(self):
        """Callers supply passwords in the environment, not process arguments."""
        from provision_tenant_site import parse_args
        for option in ("--admin-password", "--mariadb-root-password"):
            with self.assertRaises(SystemExit):
                parse_args(["--tenant-id", "t_tenant_one", option, "secret"])

    def test_11_wrapper_script_targets_compose_project_and_rejects_missing_project(self):
        """infra/dev/docker/provision_tenant.sh requires COMPOSE_PROJECT_NAME and has no ce-engine-dev reference."""
        wrapper = DOCKER_DIR / "provision_tenant.sh"
        wrapper_text = wrapper.read_text(encoding="utf-8")
        self.assertNotIn("ce-engine-dev", wrapper_text)
        self.assertIn("COMPOSE_PROJECT_NAME", wrapper_text)

        env_no_project = os.environ.copy()
        env_no_project.pop("COMPOSE_PROJECT_NAME", None)
        missing_res = subprocess.run(
            ["bash", str(wrapper), "t_doha_traders", "QA"],
            env=env_no_project,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(missing_res.returncode, 0)
        self.assertIn("COMPOSE_PROJECT_NAME", missing_res.stderr)

        env_with_project = os.environ.copy()
        env_with_project["COMPOSE_PROJECT_NAME"] = "platform-test"
        for no_country in (["t_doha_traders"], ["t_doha_traders", "", "", "--dry-run", "--json"]):
            refused = subprocess.run(
                ["bash", str(wrapper), *no_country],
                env=env_with_project,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("no default", refused.stderr)
            self.assertEqual(refused.stdout, "")

        dry_res = subprocess.run(
            ["bash", str(wrapper), "t_doha_traders", "QA", "", "--dry-run", "--json"],
            env=env_with_project,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(dry_res.returncode, 0, dry_res.stderr)
        payload = json.loads(dry_res.stdout)
        self.assertEqual(payload["status"], "dry_run")
        self.assertEqual(payload["plan"]["compose_project"], "platform-test")
        self.assertEqual(payload["plan"]["service"], "engine")
        self.assertEqual(payload["plan"]["site_name"], "t-doha-traders.localhost")

    def test_12_credentials_file_precheck_aborts_before_provisioning_and_cleans_up_on_error(self):
        """Existing/invalid credentials-file aborts before subprocess runs; failed provision removes empty reservation."""
        from provision_tenant_site import main as cli_main

        with tempfile.TemporaryDirectory() as tmpdir:
            existing = Path(tmpdir) / "already-here.json"
            existing.write_text("{}", encoding="utf-8")

            with mock.patch("provision_tenant_site.subprocess.run") as run_mock:
                rc = cli_main([
                    "--tenant-id", "t_doha_traders",
                    "--country", "QA",
                    "--compose-project", "platform-test",
                    "--credentials-file", str(existing),
                    "--json",
                ])
            self.assertEqual(rc, 1)
            run_mock.assert_not_called()

            reserved = Path(tmpdir) / "failed-run.json"
            with mock.patch("provision_tenant_site.TenantProvisioner.provision", side_effect=ProvisioningError("boom")):
                rc_fail = cli_main([
                    "--tenant-id", "t_doha_traders",
                    "--country", "QA",
                    "--compose-project", "platform-test",
                    "--credentials-file", str(reserved),
                    "--json",
                ])
            self.assertEqual(rc_fail, 1)
            self.assertFalse(reserved.exists())


class TestBPL046IndexSync(unittest.TestCase):
    """Provisioning adds the indexes the engine's own schema sync expects, before any apply, and fails closed."""

    def test_a_failed_or_unreadable_index_sync_stops_provisioning_before_set_config(self):
        root_secret = "test-root-" + secrets.token_hex(8)
        for rc, out in ((1, f"boom {root_secret}"), (0, "OK"), (0, json.dumps({"tables": 0, "indexes_added": []})),
                        (0, json.dumps({"tables": 5}))):
            with self.subTest(rc=rc, out=out):
                calls = []

                def executor(cmd, env_overrides=None, calls=calls, rc=rc, out=out):
                    calls.append(cmd)
                    return (rc, out, "") if INDEX_SYNC_PY in cmd else _bench_ok(cmd)

                prov = TenantProvisioner(TenantConfig(tenant_id="t_doha_retail", country="QA"),
                                         mariadb_root_password=root_secret, executor=executor)
                with self.assertRaisesRegex(ProvisioningError, "Index sync failed") as ctx:
                    prov.provision(dry_run=False)
                self.assertNotIn(root_secret, str(ctx.exception))
                self.assertEqual(len(calls), 3, "nothing runs after a failed index sync")

    def _run_program(self, statements_by_doctype):
        """Run INDEX_SYNC_PY against a stand-in frappe whose updatedb emits the given DDL."""
        sent, destroyed = [], []
        db = types.SimpleNamespace(sql_ddl=lambda query, debug=False: sent.append(query))
        db.updatedb = lambda doctype: [db.sql_ddl(q) for q in statements_by_doctype[doctype]]
        fake = types.SimpleNamespace(
            init=lambda site, sites_path: None, connect=lambda: None, destroy=lambda: destroyed.append(1), db=db,
            get_all=lambda doctype, filters, pluck, order_by: sorted(statements_by_doctype),
        )
        out = StringIO()
        with mock.patch.dict(sys.modules, {"frappe": fake}), mock.patch.object(sys, "argv", ["-c", "t.localhost"]):
            try:
                with redirect_stdout(out):
                    exec(compile(INDEX_SYNC_PY, "index_sync", "exec"), {"__name__": "__main__"})  # noqa: S102
            finally:
                self.assertEqual(destroyed, [1], "the connection is always released")
        return sent, out.getvalue()

    def test_only_index_additions_are_sent_and_reported(self):
        add = "ALTER TABLE `tabSales Invoice Item` ADD INDEX `creation`(`creation`)"
        modify = "ALTER TABLE `tabSales Invoice Item` MODIFY `rate` decimal(21,9) not null default 0"
        sent, out = self._run_program({"Sales Invoice Item": [modify, add], "Customer": []})
        self.assertEqual(sent, [add])
        self.assertEqual(json.loads(out), {"tables": 2, "indexes_added": [add], "modify_not_sent": 1})

    def test_any_other_ddl_fails_closed(self):
        for stmt in ("ALTER TABLE `tabX` ADD COLUMN `y` int(11)", "ALTER TABLE `tabX` DROP INDEX `y_index`",
                     "ALTER TABLE `tabX` MODIFY `y` int(11), ADD UNIQUE INDEX IF NOT EXISTS y (`y`)",
                     "create table `tabX` (name varchar(140) primary key)",
                     # #381 review: a statement that starts with ADD INDEX may carry more clauses or a second statement
                     "ALTER TABLE `tabX` ADD INDEX `a`(`a`), DROP INDEX `b`",
                     "ALTER TABLE `tabX` ADD INDEX `a`(`a`), DROP COLUMN `c`",
                     "ALTER TABLE `tabX` ADD INDEX `a`(`a`), CHANGE `c` `d` int(11)",
                     "ALTER TABLE `tabX` ADD INDEX `a`(`a`); DROP TABLE `tabX`",
                     "ALTER TABLE `tabX` ADD INDEX `a`(`a`",
                     "ALTER TABLE `tabX` MODIFY `y` varchar(140) unique",
                     # #381 re-review: a quote inside a comment moves the parser's clause ends; the strict index shape
                     # refuses the whole statement, so the hidden DROP COLUMN is never sent
                     "ALTER TABLE `t` ADD INDEX `a`(`a`) /* ' */ , DROP COLUMN `c`, ADD INDEX `b`(`b`) /* ' */",
                     "ALTER TABLE `tabX` ADD INDEX `a`(`a`) -- x",
                     "ALTER TABLE `tabX` ADD INDEX `a`(`a`(140))",
                     "ALTER TABLE `tabX` ADD INDEX IF NOT EXISTS `a`(`a`)"):
            with self.subTest(stmt):
                with self.assertRaisesRegex(SystemExit, "index sync refused DDL"):
                    self._run_program({"X": [stmt]})

    def test_a_mixed_statement_sends_only_its_index_clauses(self):
        """Frappe's alter() joins clauses: MODIFY plus ADD INDEX sends the ADD INDEX part, never skips it (#381)."""
        mixed = ("ALTER TABLE `tabX` MODIFY `note` varchar(140) default '#fff, -- b; c', ADD INDEX `creation`(`creation`), "
                 "ADD INDEX `unique_code_index`(`unique_code`)")
        sent, out = self._run_program({"X": [mixed]})
        rebuilt = "ALTER TABLE `tabX` ADD INDEX `creation`(`creation`), ADD INDEX `unique_code_index`(`unique_code`)"
        self.assertEqual(sent, [rebuilt])
        self.assertEqual(json.loads(out), {"tables": 1, "indexes_added": [rebuilt], "modify_not_sent": 1})


class TestERP022LedgerSettings(unittest.TestCase):
    """Provisioning sets Moving Average, Commercial Rounding and the immutable ledger, or stops (ADR-0033, Q-23)."""
    DEFAULTS = {("Stock Settings", "valuation_method"): "FIFO",
                ("System Settings", "rounding_method"): "Banker's Rounding (legacy)",
                ("Accounts Settings", "enable_immutable_ledger"): "0"}
    REQUIRED = {("Stock Settings", "valuation_method"): "Moving Average",
                ("System Settings", "rounding_method"): "Commercial Rounding",
                ("Accounts Settings", "enable_immutable_ledger"): "1"}

    def test_the_values_are_the_decided_ones_and_match_the_engine_adapter(self):
        self.assertEqual({(d, f): v for d, f, v in LEDGER_SETTINGS}, self.REQUIRED)
        # The adapter sets the same settings for sites it creates; both must move together.
        source = REPO_ROOT / "apps/engine/change_engine/change_engine/adapter/frappe_backend.py"
        adapter = {}
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "set_value" and len(node.args) == 4 \
                    and all(isinstance(a, ast.Constant) for a in node.args):
                doctype, _name, field, value = (a.value for a in node.args)
                adapter[(doctype, field)] = str(value)
        self.assertEqual({key: adapter.get(key) for key in self.REQUIRED}, self.REQUIRED)

    def test_a_site_without_the_accounting_app_gets_the_rounding_rule_only(self):
        self.assertEqual(json.loads(ledger_settings_command("t-x.localhost", ["change_engine"])[-1]),
                         [["System Settings", "rounding_method", "Commercial Rounding"]])

    def test_provisioning_stops_unless_every_value_is_read_back(self):
        root_secret = "test-root-" + secrets.token_hex(8)
        right = json.dumps({"ledger_settings": [list(row) for row in LEDGER_SETTINGS]})
        wrong = [list(row) for row in LEDGER_SETTINGS]
        wrong[0][2] = "FIFO"
        for rc, out in ((1, f"boom {root_secret}"), (1, right), (0, "OK"), (0, ""), (0, "[]"), (0, json.dumps({"ledger_settings": []})),
                        (0, json.dumps({"ledger_settings": wrong}))):
            with self.subTest(rc=rc, out=out):
                def executor(cmd, env_overrides=None, rc=rc, out=out):
                    if LEDGER_SETTINGS_PY in cmd:
                        return rc, out, ""
                    if "list-apps" in cmd:
                        return 0, json.dumps({"t-doha-retail.localhost": ["frappe", *DEFAULT_IN_SCOPE_APPS]}), ""
                    return _bench_ok(cmd)

                prov = TenantProvisioner(TenantConfig(tenant_id="t_doha_retail", country="QA"),
                                         mariadb_root_password=root_secret, executor=executor)
                with self.assertRaisesRegex(ProvisioningError, "Ledger settings failed") as ctx:
                    prov.provision(dry_run=False)
                self.assertNotIn(root_secret, str(ctx.exception))

    def _run_program(self, singles, posted=(), commit_works=True, known=True):
        """Run LEDGER_SETTINGS_PY against a stand-in frappe: a connection sees its own writes, only a commit keeps them."""
        stored, pending, destroyed = dict(singles), {}, []
        self.writes = []

        def sql(query, values=None):
            if "tabSingles" in query:
                value = {**stored, **pending}.get(tuple(values))
                return [] if value is None else [(value,)]
            return [(1,)] if any(f"`tab{doctype}`" in query for doctype in posted) else []

        def commit():
            if commit_works:
                stored.update(pending)
                pending.clear()

        db = types.SimpleNamespace(
            sql=sql, commit=commit, table_exists=lambda doctype: True,
            set_single_value=lambda doctype, field, value: (
                self.writes.append((doctype, field)), pending.__setitem__((doctype, field), value)))
        meta = types.SimpleNamespace(get_field=lambda field: object() if known else None)
        fake = types.SimpleNamespace(
            init=lambda site, sites_path: None, connect=lambda: None, db=db, clear_cache=lambda: None,
            get_meta=lambda doctype: meta, destroy=lambda: (pending.clear(), destroyed.append(1)))
        out = StringIO()
        argv = ["-c", "t.localhost", ledger_settings_command("t.localhost", DEFAULT_IN_SCOPE_APPS)[-1]]
        error = None
        with mock.patch.dict(sys.modules, {"frappe": fake}), mock.patch.object(sys, "argv", argv), redirect_stdout(out):
            try:
                exec(compile(LEDGER_SETTINGS_PY, "ledger_settings", "exec"), {"__name__": "__main__"})  # noqa: S102
            except SystemExit as exc:
                error = str(exc)
        self.assertTrue(destroyed, "the connection is always released")
        return stored, out.getvalue(), error

    def test_a_new_site_gets_the_settings_and_reports_what_it_read_back(self):
        stored, out, error = self._run_program(self.DEFAULTS)
        self.assertEqual((stored, error), (self.REQUIRED, None))
        self.assertEqual(json.loads(out), {"ledger_settings": [list(row) for row in LEDGER_SETTINGS]})

    def test_a_site_with_postings_is_never_changed(self):
        for doctype in ("GL Entry", "Stock Ledger Entry"):
            with self.subTest(doctype):
                stored, out, error = self._run_program(self.DEFAULTS, posted=(doctype,))
                self.assertEqual((stored, out), (self.DEFAULTS, ""))
                self.assertIn("has postings", error)
                self.assertIsNone(self._run_program(self.REQUIRED, posted=(doctype,))[2], "already right: nothing to change")

    def test_a_value_that_did_not_stick_or_is_unknown_to_the_engine_fails(self):
        # The writing connection still shows the new values here; only the read-back on a new connection finds the loss.
        stored, out, error = self._run_program(self.DEFAULTS, commit_works=False)
        self.assertIn("did not stick", error or "")
        self.assertEqual(stored, self.DEFAULTS)
        self.assertEqual(out, "")
        stored, out, error = self._run_program(self.DEFAULTS, known=False)
        self.assertIn("unknown setting", error)
        self.assertEqual((stored, out), (self.DEFAULTS, ""))

    def test_valuation_put_back_by_company_setup_is_repaired_and_a_second_run_writes_nothing(self):
        after_setup = {**self.REQUIRED, ("Stock Settings", "valuation_method"): "FIFO"}
        stored, _out, error = self._run_program(after_setup)
        self.assertEqual((stored, error), (self.REQUIRED, None))
        self.assertTrue(self.writes)
        stored, out, error = self._run_program(stored)
        self.assertEqual((stored, error, self.writes), (self.REQUIRED, None, []))
        self.assertEqual(json.loads(out), {"ledger_settings": [list(row) for row in LEDGER_SETTINGS]})


class TestERP022LedgerSettingsOnly(unittest.TestCase):
    """`--ledger-settings-only <site>`, run after company setup: creates nothing and exits non-zero unless all is right."""
    SITE = "t-doha-retail.localhost"
    APPS = ["frappe", *DEFAULT_IN_SCOPE_APPS]
    RIGHT = {"ledger_settings": [list(row) for row in LEDGER_SETTINGS]}

    def _cli(self, *argv, apps=None, ledger=None, site=SITE):
        """Run the command line against a stand-in bench; returns the exit code, its output and the in-container commands."""
        apps = (0, json.dumps({self.SITE: self.APPS}), "") if apps is None else apps
        ledger = (0, json.dumps(self.RIGHT), "") if ledger is None else ledger
        calls, out = [], StringIO()

        def run(cmd, **_kwargs):
            inner = cmd[cmd.index("engine") + 1:]
            calls.append(inner)
            return subprocess.CompletedProcess(cmd, *(apps if "list-apps" in inner else ledger))
        with mock.patch("provision_tenant_site.subprocess.run", side_effect=run), redirect_stdout(out), redirect_stderr(out):
            try:
                code = cli_main(["--ledger-settings-only", site, "--compose-project", "platform-test", *argv])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), calls

    def test_it_creates_nothing_and_reports_every_value(self):
        expected = [["bench", "--site", self.SITE, "list-apps", "--format", "json"], ledger_settings_command(self.SITE, self.APPS)]
        code, out, calls = self._cli()
        self.assertEqual((code, calls), (0, expected))
        for doctype, field, value in LEDGER_SETTINGS:
            self.assertIn(f"Ledger rule   : {doctype}.{field} = {value}\n", out)
        code, out, calls = self._cli("--json")
        self.assertEqual((code, calls, json.loads(out)["ledger_settings"]), (0, expected, self.RIGHT["ledger_settings"]))

    def test_the_installed_apps_come_from_the_site_and_anything_unclear_stops_before_the_settings(self):
        for name, apps in (("command failed", (1, json.dumps({self.SITE: self.APPS}), "boom")), ("not JSON", (0, "OK", "")),
                           ("another site", (0, json.dumps({"t-other.localhost": self.APPS}), "")),
                           ("no apps", (0, json.dumps({self.SITE: []}), "")),
                           ("no accounting app", (0, json.dumps({self.SITE: ["frappe", "change_engine"]}), ""))):
            with self.subTest(name):
                code, _out, calls = self._cli(apps=apps)
                self.assertEqual((code, len(calls)), (1, 1))

    def test_an_error_or_a_wrong_read_back_exits_non_zero(self):
        fifo = {"ledger_settings": [["Stock Settings", "valuation_method", "FIFO"], *self.RIGHT["ledger_settings"][1:]]}
        for name, ledger in (("refused: postings", (1, "", "the site has postings")), ("failed after a report", (1, json.dumps(self.RIGHT), "")),
                             ("no report", (0, "", "")), ("wrong value", (0, json.dumps(fifo), "")),
                             ("missing setting", (0, json.dumps({"ledger_settings": self.RIGHT["ledger_settings"][:2]}), ""))):
            with self.subTest(name):
                code, out, _calls = self._cli(ledger=ledger)
                self.assertEqual(code, 1)
                self.assertIn("Ledger settings failed", out)
                self.assertNotIn("Ledger rule", out)

    def test_a_known_secret_in_the_output_of_a_failed_command_is_never_printed(self):
        secrets = {"DB_ROOT_PASSWORD": "synthetic-root-pw", "ADMIN_PASSWORD": "synthetic-admin-pw"}
        for name, secret in secrets.items():
            for step in ("apps", "ledger"):
                for failed in ((1, "", f"refused {secret} end"), (1, f"refused {secret} end", "")):
                    for argv in ((), ("--json",)):
                        with self.subTest(secret=name, step=step, failed=failed, argv=argv), mock.patch.dict(os.environ, secrets):
                            code, out, _calls = self._cli(*argv, **{step: failed})
                            self.assertEqual(code, 1)
                            self.assertIn("refused <REDACTED> end", out)
                            self.assertNotIn(secret, out)

    def test_the_target_options_are_accepted_at_their_default(self):
        self.assertEqual(self._cli("--service", "engine")[0], 0)

    def test_provisioning_options_and_a_bad_site_name_are_refused_before_any_command(self):
        for argv in (["--tenant-id", "t_doha_retail"], ["--apps", "change_engine"], ["--site-name", self.SITE], ["--dry-run"],
                     ["--credentials-file", "x.json"], ["--developer-mode"],
                     # Given at their default value: still refused, in every spelling the parser accepts.
                     ["--country", "SA"], ["--db-host", "mariadb"], ["--db-host=mariadb"], ["--countr", "SA"], ["--currency", ""]):
            with self.subTest(argv):
                code, _out, calls = self._cli(*argv)
                self.assertEqual((code, calls), (2, []))
        for site in ("", "all", "t-x.localhost; id"):
            with self.subTest(site):
                code, _out, calls = self._cli(site=site)
                self.assertEqual((code, calls), (1, []))
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            cli_main(["--json"])


class TestERP022RegionalSettings(unittest.TestCase):
    """ERP-022 run finding 2: the engine reads its time zone from System Settings, not site_config.json (empty there,
    the engine falls back to Asia/Kolkata). Provisioning sets it; a site whose zone is empty or not its country's is
    refused; an existing site gets a reported repair, or a reported refusal when it already has postings."""
    RIYADH = {"time_zone": "Asia/Riyadh", "country": "Saudi Arabia", "language": "ar"}
    EMPTY = dict.fromkeys(RIYADH, "")

    def test_the_country_table_matches_the_engine_adapter(self):
        source = (REPO_ROOT / "apps/engine/change_engine/change_engine/adapter/frappe_backend.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in ast.walk(tree) if isinstance(n, ast.AnnAssign)
                    and getattr(n.target, "id", "") == "COUNTRY_DEFAULTS")
        adapter = ast.literal_eval(node.value)
        mine = {code.lower(): {"country": m["name"], "timezone": m["time_zone"], "language": m["default_language"],
                               "currency": m["currency"]} for code, m in SUPPORTED_COUNTRIES.items()}
        self.assertEqual(mine, adapter)

    def test_provisioning_sets_system_settings_after_the_site_config(self):
        calls = []

        def executor(cmd, env_overrides=None):
            calls.append(cmd)
            if "list-apps" in cmd:
                return 0, json.dumps({"t-acme.localhost": ["frappe", *DEFAULT_IN_SCOPE_APPS]}), ""
            return _bench_ok(cmd)
        result = TenantProvisioner(TenantConfig(tenant_id="t_acme", country="SA"), mariadb_root_password="x",
                                   executor=executor).provision()
        self.assertEqual(result["regional_settings"]["after"], self.RIYADH)
        regional = calls.index(regional_settings_command("t-acme.localhost", "SA"))
        self.assertGreater(regional, max(i for i, c in enumerate(calls) if "set-config" in c))
        plan = TenantProvisioner(TenantConfig(tenant_id="t_acme", country="SA")).build_provisioning_plan()
        self.assertEqual(plan["commands"]["regional_settings"], regional_settings_command("t-acme.localhost", "SA"))

    def test_provisioning_stops_unless_the_engine_reads_the_countrys_zone(self):
        kolkata = json.loads(_regional_report())
        kolkata["regional_settings"]["engine_time_zone"] = "Asia/Kolkata"
        # Review item 10: a new site whose Administrator still has the install zone is not finished either.
        admin = json.loads(_regional_report())
        admin["regional_settings"]["administrator_time_zone"]["after"] = "Asia/Kolkata"
        for rc, out in ((1, ""), (0, "OK"), (0, json.dumps(kolkata)), (0, _regional_report("AE")), (1, _regional_report()),
                        (0, json.dumps(admin))):
            with self.subTest(rc=rc, out=out):
                def executor(cmd, env_overrides=None, rc=rc, out=out):
                    if REGIONAL_SETTINGS_PY in cmd:
                        return rc, out, ""
                    if "list-apps" in cmd:
                        return 0, json.dumps({"t-acme.localhost": ["frappe", *DEFAULT_IN_SCOPE_APPS]}), ""
                    return _bench_ok(cmd)
                with self.assertRaisesRegex(ProvisioningError, "Regional settings failed"):
                    TenantProvisioner(TenantConfig(tenant_id="t_acme", country="SA"), mariadb_root_password="x",
                                      executor=executor).provision()

    APPS = ["frappe", *DEFAULT_IN_SCOPE_APPS]
    TABLES = {"Communication", "Email Queue", "Version", "Scheduled Job Log", "GL Entry", "Stock Ledger Entry",
              "Employee Checkin", "Sales Order", "Timesheet"}

    NEW_SITE_USERS = {"Administrator": ("Asia/Kolkata", "Asia/Kolkata"), "Guest": ("Asia/Kolkata", "Asia/Kolkata")}

    def _run_program(self, singles, defaults=None, conf=None, records=(), commit_works=True, expected="",
                     tables=None, engine_zone=None, apps=None, users=None, user_writes_work=True, lost=()):
        """Run REGIONAL_SETTINGS_PY against a stand-in frappe. Like a database, one connection sees its own uncommitted
        writes (System Settings, defaults, users) and loses them when it is released; only a commit keeps them, so a
        lost commit shows only on a new connection. `records` are the tables holding rows (a submittable doctype:
        submitted rows); the cached table list is stale (empty), only a database read sees `tables`. `users` maps a user
        to (own zone, own default row zone; '' = none); the state after the run is in self.users, the number of cache
        clears in self.cleared. `lost` holds (user, "zone") or (user, "row") writes that never reach the database."""
        stored, pending, destroyed = dict(singles), {}, []
        dflt = dict(defaults if defaults is not None else singles)
        own = {u: d for u, (_z, d) in (self.NEW_SITE_USERS if users is None else users).items() if d}
        zones = {u: z for u, (z, _d) in (self.NEW_SITE_USERS if users is None else users).items()}
        pend_dflt, pend_users, cleared = {}, {}, []
        conf = {"country_code": "SA", "language": "ar"} if conf is None else conf
        tables = {f"tab{t}" for t in (self.TABLES if tables is None else tables)}

        def sql(query, values=None):
            if "tabSingles" in query:
                return [(f, v) for f, v in {**stored, **pending}.items()]
            name = query.split("`tab", 1)[1].split("`", 1)[0]
            if name == "User":
                return [(u, pend_users.get(u, z)) for u, z in zones.items()]
            if name == "DefaultValue":
                rows = {**{("__default", k): v for k, v in dflt.items()}, **{(u, "time_zone"): v for u, v in own.items()},
                        **pend_dflt}
                return [(parent, v) for (parent, k), v in rows.items() if k == "time_zone"]
            return [(1,)] if name in records else []

        def get_tables(cached=True):
            return [] if cached else sorted(tables)

        def commit():
            if commit_works:
                stored.update(pending)
                for (parent, key), value in pend_dflt.items():
                    (dflt.__setitem__(key, value) if parent == "__default" else own.__setitem__(parent, value))
                zones.update(pend_users)
                release()
            # A lost commit keeps the writes visible to this connection only, as an open transaction would.

        def release():
            pending.clear()
            pend_dflt.clear()
            pend_users.clear()

        def set_default(key, value, parent="__default"):
            if (parent, "row") not in lost:
                pend_dflt[(parent, key)] = value

        def get_default(key, parent="__default"):
            committed = dflt.get(key) if parent == "__default" else (own.get(parent) if key == "time_zone" else None)
            return pend_dflt.get((parent, key), committed)

        def set_value(doctype, name, field, value, update_modified=True):
            self.assertEqual((doctype, field, update_modified), ("User", "time_zone", False))
            if user_writes_work and (name, "zone") not in lost:
                pend_users[name] = value
        db = types.SimpleNamespace(sql=sql, commit=commit, get_tables=get_tables, set_value=set_value,
                                   table_exists=lambda doctype, cached=True: f"tab{doctype}" in get_tables(cached),
                                   set_single_value=lambda doctype, field, value: pending.__setitem__(field, value),
                                   set_default=set_default, get_default=get_default)
        fake = types.SimpleNamespace(
            init=lambda site, sites_path: None, connect=lambda: None, db=db, clear_cache=lambda: cleared.append(1),
            conf=conf, get_installed_apps=lambda: list(self.APPS if apps is None else apps),
            get_all=lambda doctype, filters, pluck: ["Sales Order", "Timesheet"],
            utils=types.SimpleNamespace(
                get_system_timezone=lambda: engine_zone or {**stored, **pending}.get("time_zone") or "Asia/Kolkata"),
            destroy=lambda: (release(), destroyed.append(1)))
        out, error = StringIO(), None
        argv = ["-c", *regional_settings_command("t.localhost", expected)[-3:]]
        with mock.patch.dict(sys.modules, {"frappe": fake}), mock.patch.object(sys, "argv", argv), redirect_stdout(out):
            try:
                exec(compile(REGIONAL_SETTINGS_PY, "regional_settings", "exec"), {"__name__": "__main__"})  # noqa: S102
            except SystemExit as exc:
                error = str(exc)
        self.assertTrue(destroyed, "the connection is always released")
        self.users = {u: (z, own.get(u, "")) for u, z in zones.items()}
        self.cleared = len(cleared)
        return stored, dflt, out.getvalue(), error

    def test_an_empty_site_gets_its_countrys_zone_and_reports_before_and_after(self):
        stored, dflt, out, error = self._run_program(self.EMPTY, expected="SA")
        self.assertIsNone(error)
        self.assertEqual((stored, {k: dflt[k] for k in self.RIYADH}), (self.RIYADH, self.RIYADH))
        report = json.loads(out)["regional_settings"]
        self.assertEqual((report["before"], report["after"], report["engine_time_zone"]),
                         (self.EMPTY, self.RIYADH, "Asia/Riyadh"))
        # Review item 16: the language also goes to the `lang` default the engine's sessions read.
        self.assertEqual(dflt["lang"], "ar")

    def test_a_right_site_is_left_alone_and_an_owners_language_is_kept(self):
        right = {**self.RIYADH, "language": "en"}
        users = {"Administrator": ("Asia/Riyadh", "Asia/Riyadh")}
        stored, dflt, out, error = self._run_program(right, records=self.TABLES, users=users)
        self.assertEqual((stored, dflt, error, self.users), (right, right, None, users))
        self.assertEqual(json.loads(out)["regional_settings"]["after"], right)
        # Review items 4 and 16: a run with nothing to change still clears the cache (a run that stopped after its
        # commit left old values there).
        self.assertEqual(self.cleared, 1)

    def test_a_site_with_postings_is_refused_with_the_repair_it_needs(self):
        wrong = {**self.RIYADH, "time_zone": ""}
        stored, _dflt, out, error = self._run_program(wrong, records=("GL Entry",))
        self.assertEqual((stored, out), (wrong, ""))
        self.assertIn("holds records (GL Entry)", error)
        self.assertIn("time_zone: '' -> 'Asia/Riyadh'", error)

    def test_a_country_that_disagrees_with_the_site_config_or_no_country_is_refused(self):
        for name, singles, conf in (("other country", {**self.RIYADH, "country": "Qatar"}, None),
                                    ("no country_code", self.EMPTY, {}), ("unknown", self.EMPTY, {"country_code": "IN"}),
                                    ("not the provisioned one", self.EMPTY, None)):
            with self.subTest(name):
                stored, _dflt, out, error = self._run_program(singles, conf=conf, expected="AE" if conf is None and
                                                              singles == self.EMPTY else "")
                self.assertEqual((stored, out), (singles, ""))
                self.assertIn("nothing was changed", error)

    def test_every_kind_of_held_record_refuses_a_change_and_a_new_site_holds_none(self):
        """Review M1: not only ledger rows; each of these alone stops the change, and nothing is written."""
        wrong = {**self.RIYADH, "time_zone": "Asia/Kolkata"}
        for table in ("Communication", "Email Queue", "Version", "Scheduled Job Log", "Employee Checkin",
                      "Stock Ledger Entry", "Sales Order", "Timesheet"):
            with self.subTest(table):
                stored, dflt, out, error = self._run_program(wrong, records=(table,))
                self.assertEqual((stored, dflt, out), (wrong, wrong, ""))
                self.assertIn(f"holds records ({table})", error or "")
        self.assertIsNone(self._run_program(self.EMPTY, expected="SA")[3])
        # The app list is a cached default: a stale one never hides a counted table that exists.
        for apps in ([], ["frappe"]):
            with self.subTest(apps=apps):
                stored, _dflt, out, error = self._run_program(wrong, records=("GL Entry",), apps=apps)
                self.assertEqual((stored, out), (wrong, ""))
                self.assertTrue(error)

    def test_a_missing_table_of_an_installed_app_is_a_refusal_read_from_the_database(self):
        """Review M2: the table list comes from the database (the cached one here is stale and empty)."""
        wrong = {**self.RIYADH, "time_zone": ""}
        stored, _dflt, out, error = self._run_program(wrong, records=("GL Entry",))
        self.assertEqual((stored, out), (wrong, ""))
        for table in ("GL Entry", "Version", "Employee Checkin"):
            with self.subTest(table):
                stored, _dflt, out, error = self._run_program(wrong, tables=self.TABLES - {table})
                self.assertEqual((stored, out), (wrong, ""))
                self.assertIn(f"no {table} table", error or "")

    def test_a_site_with_records_keeps_its_defaults_and_an_empty_language_is_no_reason_to_refuse(self):
        """Review L1: lagging defaults on a site with records are refused, not written. L2: there an empty language alone
        neither refuses nor is filled; a site without records still gets it filled (a repair after a failed step 5)."""
        stored, dflt, out, error = self._run_program(self.RIYADH, defaults={}, records=("Version",))
        self.assertEqual((stored, dflt, out), (self.RIYADH, {}, ""))
        self.assertIn("default time_zone: '' -> 'Asia/Riyadh'", error or "")
        no_language = {**self.RIYADH, "language": ""}
        stored, dflt, out, error = self._run_program(no_language, records=self.TABLES)
        self.assertEqual((stored, dflt, error), (no_language, no_language, None))
        stored, _dflt, _out, error = self._run_program(no_language)
        self.assertEqual((stored, error), (self.RIYADH, None), "a site without records gets its empty language filled")

    def test_a_new_site_takes_the_configured_language_an_existing_one_keeps_its_own(self):
        english = {**self.RIYADH, "language": "en"}
        self.assertEqual(self._run_program(english, expected="SA")[0], self.RIYADH)
        self.assertEqual(self._run_program(english)[0], english)

    def test_stale_defaults_are_repaired_and_a_lost_write_fails(self):
        stored, dflt, _out, error = self._run_program(self.RIYADH, defaults={})
        self.assertIsNone(error)
        self.assertEqual(dflt["time_zone"], "Asia/Riyadh")
        # Review item 16: the read-back is on a new connection; the old one still sees its own uncommitted writes.
        _stored, _dflt, _out, error = self._run_program(self.EMPTY, commit_works=False)
        self.assertIn("did not stick", error or "")
        _stored, _dflt, _out, error = self._run_program(self.RIYADH, commit_works=False)
        self.assertIn("Administrator time_zone 'Asia/Kolkata'", error or "")
        _stored, _dflt, _out, error = self._run_program(self.RIYADH, engine_zone="Asia/Kolkata")
        self.assertIn("the engine reads 'Asia/Kolkata'", error or "")

    def test_users_with_no_zone_or_the_install_zone_get_the_countrys_and_others_keep_theirs(self):
        """Review item 10: new-site leaves Administrator and Guest on Asia/Kolkata, as their own zone and their own
        default row; both become the country's in the same commit. A user who chose another zone keeps it."""
        users = {**self.NEW_SITE_USERS, "blank@example.invalid": ("", ""),
                 "dubai@example.invalid": ("Asia/Dubai", "Asia/Dubai"), "row@example.invalid": ("Asia/Riyadh", "Asia/Kolkata")}
        stored, _dflt, out, error = self._run_program(self.EMPTY, expected="SA", users=users)
        self.assertIsNone(error)
        riyadh = ("Asia/Riyadh", "Asia/Riyadh")
        self.assertEqual(self.users, {"Administrator": riyadh, "Guest": riyadh, "blank@example.invalid": riyadh,
                                      "dubai@example.invalid": ("Asia/Dubai", "Asia/Dubai"), "row@example.invalid": riyadh})
        report = json.loads(out)["regional_settings"]
        self.assertEqual((report["administrator_time_zone"], report["users_changed"]),
                         ({"before": "Asia/Kolkata", "after": "Asia/Riyadh"}, 4))
        self.assertNotIn("example.invalid", out, "user names are email addresses: never printed")
        # An existing site whose Administrator chose another zone keeps it, and is not refused for it.
        for chosen in (("Asia/Dubai", ""), ("Asia/Dubai", "Asia/Riyadh")):
            with self.subTest(chosen=chosen):
                _stored, _dflt, _out, error = self._run_program(self.RIYADH, users={"Administrator": chosen})
                self.assertEqual((error, self.users), (None, {"Administrator": chosen}))
        # A user write that does not stick is caught on the new connection.
        _stored, _dflt, _out, error = self._run_program(self.EMPTY, expected="SA", user_writes_work=False)
        self.assertIn("Administrator time_zone 'Asia/Kolkata'", error or "")

    def test_a_chosen_zone_is_kept_when_only_its_default_row_is_the_install_zone(self):
        """Review item 16 and N2 (A): a user who chose another zone keeps it; only the default row on Asia/Kolkata is
        fixed, to the user's own zone, not the country's (the engine's own setup screen leaves such a row)."""
        users = {**self.NEW_SITE_USERS, "dubai@example.invalid": ("Asia/Dubai", "Asia/Kolkata")}
        _stored, _dflt, _out, error = self._run_program(self.EMPTY, expected="SA", users=users)
        self.assertIsNone(error)
        self.assertEqual(self.users["dubai@example.invalid"], ("Asia/Dubai", "Asia/Dubai"))

    def test_a_lost_write_for_a_second_user_is_caught_on_the_new_connection(self):
        """Review item 16 and N2 (E): Administrator's writes stick, another user's zone or own default row does not;
        only the read-back of every user catches it, and no user name is printed."""
        users = {**self.NEW_SITE_USERS, "second@example.invalid": ("Asia/Kolkata", "Asia/Kolkata")}
        for kind in ("zone", "row"):
            with self.subTest(kind):
                _stored, _dflt, out, error = self._run_program(self.EMPTY, expected="SA", users=users,
                                                               lost={("second@example.invalid", kind)})
                self.assertIn("1 user(s) still with zone '' or 'Asia/Kolkata'", error or "")
                self.assertEqual(self.users["Administrator"], ("Asia/Riyadh", "Asia/Riyadh"))
                self.assertNotIn("example.invalid", f"{out}{error}")
        # Administrator's own default row lost while its zone sticks: caught by the same read-back.
        _stored, _dflt, _out, error = self._run_program(self.EMPTY, expected="SA", lost={("Administrator", "row")})
        self.assertIn("user(s) still with zone", error or "")

    def test_on_a_site_with_records_only_users_are_repaired_and_a_needed_settings_change_writes_nothing(self):
        """Review item 10: a user's zone relabels no stored time, so a site with records whose System Settings and
        defaults are right gets its users repaired; when the settings need a change too, nothing is written."""
        stored, dflt, _out, error = self._run_program(self.RIYADH, records=("GL Entry",))
        self.assertEqual((stored, dflt, error), (self.RIYADH, self.RIYADH, None))
        self.assertEqual(set(self.users.values()), {("Asia/Riyadh", "Asia/Riyadh")})
        wrong = {**self.RIYADH, "time_zone": "Asia/Kolkata"}
        stored, dflt, _out, error = self._run_program(wrong, records=("GL Entry",))
        self.assertEqual((stored, dflt, self.users), (wrong, wrong, self.NEW_SITE_USERS))
        self.assertIn("2 user(s) with zone '' or 'Asia/Kolkata' -> 'Asia/Riyadh'", error or "")

    def test_the_repair_mode_reports_old_and_new_and_creates_nothing(self):
        before = {**self.EMPTY, "country": "Saudi Arabia"}
        calls, out = [], StringIO()

        def run(cmd, **_kwargs):
            inner = cmd[cmd.index("engine") + 1:]
            calls.append(inner)
            return subprocess.CompletedProcess(cmd, 0, _regional_report(before=before), "")
        with mock.patch("provision_tenant_site.subprocess.run", side_effect=run), redirect_stdout(out):
            code = cli_main(["--regional-settings-only", "t-acme.localhost", "--compose-project", "platform-test"])
        self.assertEqual((code, calls), (0, [regional_settings_command("t-acme.localhost")]))
        self.assertIn("Regional      : time_zone '' -> 'Asia/Riyadh'", out.getvalue())
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            cli_main(["--regional-settings-only", "t-acme.localhost", "--country", "AE"])

    def test_a_missing_country_is_refused_before_anything_runs(self):
        """Review M3: no default country; forgetting it never stamps Riyadh on a Cairo company."""
        for extra in ([], ["--dry-run"]):
            with self.subTest(extra), mock.patch("provision_tenant_site.subprocess.run") as run, \
                    redirect_stderr(StringIO()) as err, self.assertRaises(SystemExit) as ctx:
                cli_main(["--tenant-id", "t_cairo_retail", "--compose-project", "platform-test", *extra])
            self.assertEqual(ctx.exception.code, 2)
            self.assertIn("--country is required", err.getvalue())
            run.assert_not_called()

    def test_a_program_caller_must_name_the_country_too(self):
        with self.assertRaisesRegex(ProvisioningError, "country is required"):
            TenantConfig(tenant_id="t_cairo")

    def test_a_time_zone_other_than_the_countrys_is_refused(self):
        """Review L5: site_config and System Settings never get two different zones."""
        self.assertEqual(TenantConfig(tenant_id="t_cairo", country="EG", time_zone="Africa/Cairo").time_zone,
                         "Africa/Cairo")
        with self.assertRaisesRegex(ProvisioningError, "not the zone of EG"):
            TenantConfig(tenant_id="t_cairo", country="EG", time_zone="Asia/Riyadh")

    def test_a_failure_after_the_site_exists_keeps_the_credentials_file(self):
        """Review L4: the random admin password of a site that exists is kept (0600) and the message says where;
        a failed new-site still leaves no file."""
        def run(cmd, **_kwargs):
            if REGIONAL_SETTINGS_PY in cmd:
                return subprocess.CompletedProcess(cmd, 1, "", "boom")
            if "list-apps" in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"t-cairo.localhost": self.APPS}), "")
            failed_new_site = "new-site" in " ".join(cmd) and fail_new_site
            return subprocess.CompletedProcess(cmd, 1 if failed_new_site else 0, *_bench_ok(cmd)[1:])
        for fail_new_site in (False, True):
            with self.subTest(fail_new_site=fail_new_site), tempfile.TemporaryDirectory() as tmp:
                creds, out = Path(tmp) / "creds.json", StringIO()
                with mock.patch("provision_tenant_site.subprocess.run", side_effect=run), \
                        mock.patch.dict(os.environ, {"DB_ROOT_PASSWORD": "root"}), redirect_stdout(out):
                    code = cli_main(["--tenant-id", "t_cairo", "--country", "EG", "--compose-project", "platform-test",
                                     "--credentials-file", str(creds), "--json"])
                self.assertEqual(code, 1)
                self.assertEqual(creds.exists(), not fail_new_site)
                if not fail_new_site:
                    self.assertEqual(stat.S_IMODE(os.stat(creds).st_mode), 0o600)
                    self.assertTrue(json.loads(creds.read_text(encoding="utf-8"))["admin_password"])
                    self.assertIn(f"credentials are kept in {creds}", json.loads(out.getvalue())["error"])


    def test_without_a_credentials_file_a_later_failure_names_the_site_and_never_prints_the_password(self):
        """Review item 13: the site exists, the message says so and what to do; a generated password is lost, never
        printed; with a password the operator gave, the repair modes are advised after step 4 or 5."""
        password = "test-erp022-" + secrets.token_hex(8)

        def run(cmd, **kwargs):
            text = " ".join(cmd)
            failed = (step == "config" and "set-config" in text) or (step == "regional" and REGIONAL_SETTINGS_PY in cmd)
            if "list-apps" in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"t-cairo.localhost": self.APPS}), "")
            return subprocess.CompletedProcess(cmd, 1 if failed else 0, *(("", "boom") if failed else _bench_ok(cmd)[1:]))
        cases = (("config", {}, "generated admin password was not kept; remove the site and start again"),
                 ("regional", {}, "generated admin password was not kept; remove the site and start again"),
                 ("config", {"ADMIN_PASSWORD": password}, "(the site t-cairo.localhost exists; remove the site"),
                 ("regional", {"ADMIN_PASSWORD": password}, "--regional-settings-only t-cairo.localhost"))
        for step, env, advice in cases:
            for as_json in (True, False):
                with self.subTest(step=step, supplied=bool(env), as_json=as_json):
                    out, err = StringIO(), StringIO()
                    with mock.patch("provision_tenant_site.subprocess.run", side_effect=run), \
                            mock.patch("provision_tenant_site.secrets.token_urlsafe", return_value=password), \
                            mock.patch.dict(os.environ, {"DB_ROOT_PASSWORD": "root", **env}), \
                            redirect_stdout(out), redirect_stderr(err):
                        code = cli_main(["--tenant-id", "t_cairo", "--country", "EG", "--compose-project",
                                         "platform-test", *(["--json"] if as_json else [])])
                    shown = out.getvalue() + err.getvalue()
                    self.assertEqual(code, 1)
                    self.assertIn("the site t-cairo.localhost exists", shown)
                    self.assertIn(advice, shown)
                    self.assertNotIn(password, shown)

    def test_the_two_repair_modes_are_advised_only_after_a_failure_of_step_4_or_5(self):
        """Review item 13: the repair modes run no index sync, site config or app install, so after an earlier failure
        the advice is to remove the site and start again; the credentials file is named either way. A credentials
        file that cannot be written never hides the first failure."""
        def run(cmd, **_kwargs):
            text = " ".join(cmd)
            failed = ((step == "index" and INDEX_SYNC_PY in cmd) or (step == "config" and "set-config" in text)
                      or (step == "ledger" and LEDGER_SETTINGS_PY in cmd) or (step == "regional" and REGIONAL_SETTINGS_PY in cmd))
            if "list-apps" in cmd:
                apps = self.APPS if step != "apps" else ["frappe", "erpnext"]
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"t-cairo.localhost": apps}), "")
            return subprocess.CompletedProcess(cmd, 1 if failed else 0, *(("", "boom") if failed else _bench_ok(cmd)[1:]))
        for step, repair in (("index", False), ("config", False), ("apps", False), ("ledger", True), ("regional", True)):
            with self.subTest(step), tempfile.TemporaryDirectory() as tmp:
                creds, out = Path(tmp) / "creds.json", StringIO()
                with mock.patch("provision_tenant_site.subprocess.run", side_effect=run), \
                        mock.patch.dict(os.environ, {"DB_ROOT_PASSWORD": "root"}), redirect_stdout(out):
                    code = cli_main(["--tenant-id", "t_cairo", "--country", "EG", "--compose-project", "platform-test",
                                     "--credentials-file", str(creds), "--json"])
                error = json.loads(out.getvalue())["error"]
                self.assertEqual(code, 1)
                self.assertIn(f"credentials are kept in {creds}", error)
                self.assertEqual("--regional-settings-only SITE" in error, repair, error)
                self.assertEqual("remove the site and start again" in error, not repair, error)
        step = "regional"
        with tempfile.TemporaryDirectory() as tmp:
            out = StringIO()
            with mock.patch("provision_tenant_site.subprocess.run", side_effect=run), \
                    mock.patch("provision_tenant_site._write_reserved_credentials_file", side_effect=OSError("disk full")), \
                    mock.patch.dict(os.environ, {"DB_ROOT_PASSWORD": "root"}), redirect_stdout(out):
                code = cli_main(["--tenant-id", "t_cairo", "--country", "EG", "--compose-project", "platform-test",
                                 "--credentials-file", str(Path(tmp) / "creds.json"), "--json"])
            error = json.loads(out.getvalue())["error"]
            self.assertEqual(code, 1)
            self.assertIn("Regional settings failed", error)
            self.assertIn("could not be written", error)


class TestLookBeforeCreate(unittest.TestCase):
    """ERP-022 (#1052 Low 1): an existing site folder or database may be a live company on a lost or wrong sites folder;
    the script refuses before anything is made, and no message advises removal unless this run made the site."""

    def _cli(self, look=(0, LOOK_CLEAR), fail=None, new_site_raises=False, env=None, times_out=None, creds=None,
             creds_lost=False):
        calls = []

        def run(cmd, **_kwargs):
            inner = cmd[cmd.index("engine") + 1:]
            calls.append(inner)
            if LOOK_BEFORE_CREATE_PY in inner:
                if look is None:
                    raise subprocess.TimeoutExpired(cmd, 600)
                return subprocess.CompletedProcess(cmd, look[0], look[1], "")
            if new_site_raises and "new-site" in " ".join(inner):
                raise subprocess.TimeoutExpired(cmd, 600)
            if times_out is not None and times_out in " ".join(inner):
                raise subprocess.TimeoutExpired(cmd, 600)
            if "list-apps" in inner:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"t-cairo.localhost": ["frappe", *DEFAULT_IN_SCOPE_APPS]}), "")
            failed = fail is not None and fail in " ".join(inner)
            return subprocess.CompletedProcess(cmd, *((1, "", "boom") if failed else _bench_ok(inner)))
        out = StringIO()
        lost = mock.patch("provision_tenant_site._write_reserved_credentials_file", side_effect=OSError("disk full"))
        with mock.patch("provision_tenant_site.subprocess.run", side_effect=run), \
                mock.patch.dict(os.environ, {"DB_ROOT_PASSWORD": "root", **(env or {})}), redirect_stdout(out), \
                (lost if creds_lost else mock.patch.dict({})):
            code = cli_main(["--tenant-id", "t_cairo", "--country", "EG", "--compose-project", "platform-test", "--json",
                             *(["--credentials-file", str(creds)] if creds else [])])
        self.assertEqual(code, 1)
        return json.loads(out.getvalue())["error"], calls

    def test_an_existing_folder_or_database_is_refused_before_anything_is_made(self):
        for look, what in (({"site_folder": False, "database": True}, "database already there"),
                           ({"site_folder": True, "database": False}, "site folder already there"),
                           ({"site_folder": True, "database": True}, "site folder and database already there"),
                           ({"site_folder": False, "database": None}, "database already there")):
            with self.subTest(look):
                error, calls = self._cli(look=(0, json.dumps(look)))
                self.assertEqual(len(calls), 1, "nothing runs after the look")
                self.assertIn(what, error)
                self.assertIn("nothing was created", error)
                self.assertIn("do not remove anything", error)
                self.assertNotIn("start again", error)

    def test_a_look_that_fails_or_cannot_be_read_is_a_refusal(self):
        for look in ((1, LOOK_CLEAR), (0, "OK"), (0, ""), (0, "[]"), (0, json.dumps({"site_folder": False})), None):
            with self.subTest(look):
                error, calls = self._cli(look=look)
                self.assertEqual(len(calls), 1, "nothing runs after the look")
                self.assertIn("nothing was created, do not remove anything", error)
                self.assertNotIn("SHOW DATABASES", error)  # a timeout does not print the program

    def test_a_failed_or_lost_new_site_never_advises_removal(self):
        for raises in (False, True):
            with self.subTest(raises=raises):
                error, _ = self._cli(fail=None if raises else "new-site", new_site_raises=raises)
                self.assertIn("bench new-site failed", error)
                self.assertIn("do not remove anything", error)
                self.assertNotIn("remove it and start again", error)
                self.assertNotIn("remove the site", error)

    def test_removal_is_advised_only_with_why_it_is_safe(self):
        """After the engine's setup returned 0 (it refuses an existing folder or database), this run made both."""
        db = TenantConfig(tenant_id="t_cairo", country="EG").db_name
        for step, password in (("set-config", "operator-given-pw"), ("set-config", None)):
            with self.subTest(step=step, given=bool(password)):
                error, _ = self._cli(fail=step, env={"ADMIN_PASSWORD": password} if password else {})
                self.assertIn("remove the site and start again", error)
                self.assertIn(f"this run made t-cairo.localhost and its database {db}", error)
                self.assertIn(f"only while t-cairo.localhost's site_config.json still names {db}", error)
                # #1130 read F7: how, with the check first, folder and database together, password never on argv
                self.assertIn(f"must print exactly {db}; then bench drop-site t-cairo.localhost removes the folder", error)
                self.assertIn("and that database together", error)
                self.assertIn("never put it on the command line", error)
                self.assertIn("Never remove only the folder", error)
                self.assertIn("if that backup fails, stop and remove nothing", error)
                self.assertNotIn("--no-backup", error)
                self.assertNotIn("--force", error)

    def test_the_check_before_removal_prints_only_the_database_name(self):
        """#1130 read F7: the check in the removal advice, run in a bench folder, prints the name and no secret."""
        db = TenantConfig(tenant_id="t_cairo", country="EG").db_name
        error, _ = self._cli(fail="set-config", env={"ADMIN_PASSWORD": "operator-given-pw"})
        check = error.split("interactively: first ", 1)[1].split(f" must print exactly {db}", 1)[0]
        argv = shlex.split(check)
        self.assertEqual((argv[0], argv[1], argv[-1]), ("env/bin/python", "-c", "t-cairo.localhost"))
        with tempfile.TemporaryDirectory() as bench:
            os.makedirs(os.path.join(bench, "sites", "t-cairo.localhost"))
            with open(os.path.join(bench, "sites", "t-cairo.localhost", "site_config.json"), "w", encoding="utf-8") as fh:
                json.dump({"db_name": db, "db_password": "dummy-s3cret"}, fh)
            done = subprocess.run([sys.executable, *argv[1:]], cwd=bench, capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, f"{db}\n", ""))

    # Review 6530812409 Low 3: after a later step times out, its program in the container may still be running.
    STEPS = (("index sync", INDEX_SYNC_PY), ("site config", "set-config"), ("app list", "list-apps"),
             ("ledger settings", LEDGER_SETTINGS_PY), ("regional settings", REGIONAL_SETTINGS_PY))
    BRANCHES = ("no file, password given", "no file, password generated", "file kept", "file not written")

    def _after(self, branch, **kwargs):
        env = {"ADMIN_PASSWORD": "operator-given-pw"} if branch == "no file, password given" else {}
        if not branch.startswith("file"):
            return self._cli(env=env, **kwargs)[0]
        with tempfile.TemporaryDirectory() as tmp:
            return self._cli(env=env, creds=Path(tmp) / "creds.json", creds_lost=branch == "file not written",
                             **kwargs)[0]

    def test_a_timeout_after_the_site_was_made_asks_to_check_that_it_ended_before_any_advice(self):
        for (step, marker), branch in [(s, b) for s in self.STEPS for b in self.BRANCHES]:
            with self.subTest(step=step, branch=branch):
                error = self._after(branch, times_out=marker)
                self.assertIn("timed out", error)
                self.assertIn("a step timed out, and its program in the engine container may still be running", error)
                check = error.index("check that it has ended")
                advice = [error.index(w) for w in ("finish it with", "remove the site", "may be removed now") if w in error]
                self.assertTrue(advice, error)
                self.assertLess(check, min(advice), error)
                self.assertIn("run where this script ran (not inside the engine container)", error)
                command = error.split("must print exactly 0: ", 1)[1].split(" (end of the command). An error", 1)[0]
                self.assertEqual(command, still_running_check("t-cairo.localhost", "platform-test", "engine"))
                self.assertIn("label=com.docker.compose.project=platform-test", command)
                self.assertIn("label=com.docker.compose.service=engine", command)
                shlex.split(command)
                self.assertIn("An error, no output or a larger number proves nothing", error)

    def test_a_failure_that_is_no_timeout_keeps_its_text(self):
        steps = [s for s in self.STEPS if s[1] != "list-apps"]  # the stub always answers the app list
        for (step, marker), branch in [(s, b) for s in steps for b in self.BRANCHES]:
            with self.subTest(step=step, branch=branch):
                error = self._after(branch, fail=marker)
                self.assertIn("boom", error)
                self.assertNotIn("timed out", error)
                self.assertNotIn("check that it has ended", error)
                self.assertNotIn("docker top", error)

    def test_the_executor_raises_a_timeout_as_its_own_kind_with_the_same_text(self):
        config = TenantConfig(tenant_id="t_cairo", country="EG")
        for project in ("platform-test", None):
            for raised, kind in ((subprocess.TimeoutExpired(["x"], 600), ProvisioningTimeout),
                                 (OSError("no docker"), ProvisioningError)):
                with self.subTest(project=project, raised=type(raised).__name__):
                    provisioner = TenantProvisioner(config=config, compose_project=project)
                    with mock.patch("provision_tenant_site.subprocess.run", side_effect=raised), \
                            self.assertRaises(ProvisioningError) as caught:
                        provisioner._run(["bench", "version"])
                    self.assertIs(type(caught.exception), kind)
                    prefix = "Docker Compose execution failed: " if project else "Command execution failed: "
                    self.assertEqual(str(caught.exception), prefix + str(raised))

    def test_the_check_counts_only_lines_naming_the_site_and_never_shows_them(self):
        """The printed command, run with a stand-in `docker` and `ps`: 0 when no process names the site, the count
        when one does (its command line, with a password on it, is not shown), and no output when the list fails."""
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp)
            (stub / "docker").write_text(
                "#!/bin/sh\n"
                "echo \"$*\" >> \"$STUB_LOG\"\n"
                "case \"$1\" in\n"
                "  ps) echo c0ffee ;;\n"
                "  top) [ \"$2\" = c0ffee ] || { echo 'invalid container' >&2; exit 1; }\n"
                "       [ -z \"$STUB_FAIL\" ] || { echo 'daemon down' >&2; exit 1; }\n"
                "       printf 'PID COMMAND\\n%s\\n' \"$STUB_LINES\" ;;\n"
                "esac\n", encoding="utf-8")
            (stub / "ps").write_text("#!/bin/sh\necho \"$*\" >> \"$STUB_LOG\"\n"
                                     "[ -z \"$STUB_FAIL\" ] || exit 1\nprintf 'PID COMMAND\\n%s\\n' \"$STUB_LINES\"\n",
                                     encoding="utf-8")
            for name in ("docker", "ps"):
                os.chmod(stub / name, 0o755)
            log = stub / "calls.log"
            setup = "1 bench new-site t-cairo.localhost --db-root-password dummy-s3cret\n2 python -c x t-cairo.localhost"
            as_printed = [(p, still_running_check("t-cairo.localhost", p, "engine")) for p in ("platform-test", None)]
            # the run book's form, with the name typed by hand in mixed case: a running step is still counted
            by_hand = [(p, c.replace("S=t-cairo.localhost", "S=T-Cairo.Localhost")) for p, c in as_printed]
            self.assertNotEqual(as_printed, by_hand)
            for project, command in as_printed + by_hand:
                for lines, failing, printed, code in (("1 gunicorn --bind 0.0.0.0:8000", "", "0\n", 0),
                                                      (setup, "", "2\n", 0),
                                                      ("1 python -c x t-other.localhost", "", "0\n", 0),
                                                      ("", "1", "", 2)):
                    with self.subTest(command=command, lines=lines, failing=bool(failing)):
                        done = subprocess.run(["sh", "-c", command], capture_output=True, text=True, timeout=60,
                                              env={"PATH": f"{stub}{os.pathsep}{os.environ['PATH']}",
                                                   "STUB_LINES": lines, "STUB_FAIL": failing, "STUB_LOG": str(log)})
                        self.assertEqual((done.stdout, done.returncode), (printed, code), done.stderr)
                        self.assertNotIn("s3cret", done.stdout + done.stderr)
            calls = log.read_text(encoding="utf-8")
            self.assertIn("ps -q --filter label=com.docker.compose.project=platform-test "
                          "--filter label=com.docker.compose.service=engine", calls)
            self.assertIn("top c0ffee -ww -eo pid,args", calls)
            self.assertIn("\n-ww -eo pid,args", "\n" + calls)  # the local form
        runbook = Path(__file__).resolve().parents[5] / "docs/runbooks/adapter-recovery-required.md"
        self.assertIn(_COUNT_LINES_NAMING_SITE, runbook.read_text(encoding="utf-8"))  # the same counter in both

    def test_the_local_check_runs_on_the_real_process_list_and_never_counts_itself(self):
        """Without a compose project the steps run on this computer: the check reads the real `ps`, run through
        `sh -c` (whose own command line holds the site name too)."""
        site = f"t-check{os.getpid()}.localhost"
        command = still_running_check(site, None)

        def count():
            done = subprocess.run(["sh", "-c", command], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout
        self.assertEqual(count(), "0\n")
        step = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", site])
        try:
            self.assertEqual(count(), "1\n")
        finally:
            step.kill()
            step.wait(timeout=30)
        self.assertEqual(count(), "0\n")

    def test_the_program_looks_at_the_folder_and_the_database(self):
        """LOOK_BEFORE_CREATE_PY against a stand-in driver: a dangling link counts, names compare without case."""
        with tempfile.TemporaryDirectory() as tmp:
            stub, sites = Path(tmp) / "stub", Path(tmp) / "sites"
            stub.mkdir()
            sites.mkdir()
            (stub / "pymysql.py").write_text(
                "import json, os\n"
                "class _Cur:\n"
                "    def __enter__(self): return self\n"
                "    def __exit__(self, *a): return False\n"
                "    def execute(self, q): assert q == 'SHOW DATABASES'\n"
                "    def fetchall(self): return [(n,) for n in json.loads(os.environ['STUB_DBS'])]\n"
                "class _Conn:\n"
                "    def cursor(self): return _Cur()\n"
                "    def close(self): pass\n"
                "def connect(**kw):\n"
                "    print(json.dumps({k: kw[k] for k in ('host', 'port', 'user', 'password')}), file=open('conn.log', 'w'))\n"
                "    return _Conn()\n", encoding="utf-8")
            (sites / "common_site_config.json").write_text(json.dumps({"db_port": 3307}), encoding="utf-8")

            def look(dbs, site="t-new.localhost", db="_t_abc"):
                done = subprocess.run([sys.executable, "-c", LOOK_BEFORE_CREATE_PY, site, "mariadb", db], cwd=sites,
                                      env={"PYTHONPATH": str(stub), "DB_ROOT_PASSWORD": "dummy-root",
                                           "STUB_DBS": json.dumps(dbs)}, capture_output=True, text=True, timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr)
                return json.loads(done.stdout.strip().splitlines()[-1])
            self.assertEqual(look(["mysql", "_t_other"]), {"site_folder": False, "database": False})
            self.assertEqual(json.loads((sites / "conn.log").read_text()),
                             {"host": "mariadb", "port": 3307, "user": "root", "password": "dummy-root"})
            self.assertEqual(look(["_T_ABC"]), {"site_folder": False, "database": True})
            os.symlink(Path(tmp) / "gone", sites / "t-new.localhost")
            self.assertEqual(look([]), {"site_folder": True, "database": False})
            self.assertNotIn("new-site", LOOK_BEFORE_CREATE_PY)  # the stubs above tell the steps apart by such words


if __name__ == "__main__":
    unittest.main()
