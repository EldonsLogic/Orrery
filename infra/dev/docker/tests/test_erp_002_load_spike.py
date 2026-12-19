"""Offline unit and contract tests for ERP-002 50-tenant load spike tooling."""

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

DOCKER_DIR = Path(__file__).resolve().parents[1]
if str(DOCKER_DIR) not in sys.path:
    sys.path.insert(0, str(DOCKER_DIR))

import run_50_tenant_load_spike as spike  # noqa: E402


class TestLoadSpikeHelpers(unittest.TestCase):
    """Validate input checks, statistics, and secret redaction."""

    def test_site_names_and_deterministic_db_names(self):
        sites = spike.site_names_for_count(50)
        self.assertEqual(len(sites), 50)
        self.assertEqual(sites[0], "t-load-001.localhost")
        self.assertEqual(sites[-1], "t-load-050.localhost")
        dbs = {spike.db_name_for_site(s) for s in sites}
        self.assertEqual(len(dbs), 50)
        for db in dbs:
            self.assertRegex(db, r"^_l50_[a-f0-9]{10}$")

    def test_tenant_ids_are_chosen_first_and_pass_the_rule(self):
        ids = spike.tenant_ids_for_count(50)
        self.assertEqual((ids[0], ids[-1]), ("t_load_001", "t_load_050"))
        for tenant_id in spike.tenant_ids_for_count(200):
            self.assertTrue(spike._TENANT_ID_RULE.is_valid_tenant_id(tenant_id), tenant_id)
        with self.assertRaises(ValueError):
            spike.tenant_ids_for_count(3, "a-b")  # `-` is not in the id grammar
        with self.assertRaises(ValueError):
            spike.tenant_ids_for_count(3, "frappe")  # an id naming the engine is refused

    def test_site_is_the_adr_0099_label_of_its_id(self):
        """ADR-0099 1.2: `_` -> `-`, at most 63 octets, never ends in `-`; the map is built from the ids."""
        mapping = spike.tenant_id_map_for_count(200)
        self.assertEqual(list(mapping), spike.site_names_for_count(200))
        for site, tenant_id in mapping.items():
            label = site.removesuffix(".localhost")
            self.assertEqual(label, tenant_id.replace("_", "-"))
            self.assertLessEqual(len(label), 63)
            self.assertFalse(label.endswith("-"))
        longest = "t_" + "a" * 61  # the longest id the grammar allows (63 characters)
        self.assertEqual(len(spike.site_for_tenant_id(longest).removesuffix(".localhost")), 63)
        for bad in ("load-001", "t_load_", "T_load_001", "t_frappe_001", "t_" + "a" * 62, "", None):
            with self.subTest(tenant_id=bad), self.assertRaises(ValueError):
                spike.site_for_tenant_id(bad)

    def test_nothing_maps_a_site_back_to_a_tenant_id(self):
        """Q-311 (offline pin on the source): the old parse-back is gone and nothing splits a site name."""
        self.assertFalse(hasattr(spike, "tenant_id_for_site"))
        source = Path(spike.__file__).read_text(encoding="utf-8")
        for parse_back in ('split(".", 1)', 'partition(".")', "rsplit("):  # ERP-039 round 1 (L3): the other spellings too
            self.assertNotIn(parse_back, source)

    def test_template_and_clone_pass_the_given_tenant_id_to_the_bench(self):
        done = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with mock.patch.object(spike, "compose_exec", return_value=done) as ex:
            spike._provision_template_site("p", Path("c"), "t-load-001.localhost", "t_load_001", "_l50_0123456789", "r", "a")
            self.assertEqual(ex.call_args.args[-1], "t_load_001")
            spike._clone_single_site("p", Path("c"), "t-load-002.localhost", "t_load_002", "_l50_0123456789", "r")
            self.assertEqual(ex.call_args.args[-1], "t_load_002")

    def test_a_site_that_is_not_the_label_of_its_id_is_refused_before_any_bench_call(self):
        with mock.patch.object(spike, "compose_exec") as ex:
            for site, tenant_id in (("load-001.localhost", "t_load_001"), ("t-load-002.localhost", "t_load_001")):
                with self.subTest(site=site), self.assertRaises(ValueError):
                    spike._provision_template_site("p", Path("c"), site, tenant_id, "_l50_0123456789", "r", "a")
                with self.subTest(site=site), self.assertRaises(ValueError):
                    spike._clone_single_site("p", Path("c"), site, tenant_id, "_l50_0123456789", "r")
            ex.assert_not_called()

    def test_rejects_unsafe_identifiers(self):
        with self.assertRaises(ValueError):
            spike.validate_project_name("../bad")
        with self.assertRaises(ValueError):
            spike.validate_site_name("prod.example.com")
        with self.assertRaises(ValueError):
            spike.site_names_for_count(1)
        with self.assertRaises(ValueError):
            spike.parse_concurrency_levels("0,10")
        with self.assertRaises(ValueError):
            spike.parse_concurrency_levels("999")

    def test_latency_percentiles_and_docker_mem_parser(self):
        self.assertEqual(spike.compute_latency_stats([])["p95_ms"], 0.0)
        stats = spike.compute_latency_stats([10.0, 20.0, 30.0, 40.0, 100.0])
        self.assertEqual(stats["min_ms"], 10.0)
        self.assertEqual(stats["p50_ms"], 30.0)
        self.assertGreaterEqual(stats["p95_ms"], 88.0)
        self.assertEqual(stats["max_ms"], 100.0)

        self.assertEqual(spike.parse_docker_mem_to_mib("199.2MiB / 62.76GiB"), 199.2)
        self.assertEqual(spike.parse_docker_mem_to_mib("1.5GiB / 62.76GiB"), 1536.0)
        self.assertEqual(spike.parse_docker_mem_to_mib("512KiB / 62.76GiB"), 0.5)

    def test_secret_redaction(self):
        raw = "failed with -p'super-secret-root' and admin='adm-secret'"
        masked = spike.redact_secrets(raw, ["super-secret-root", "adm-secret"])
        self.assertNotIn("super-secret-root", masked)
        self.assertNotIn("adm-secret", masked)
        self.assertIn("<REDACTED>", masked)


class TestLoadSpikeCliAndFlow(unittest.TestCase):
    """Validate CLI entry points and orchestrated spike logic offline."""

    def test_dry_run_cli_outputs_valid_json_plan(self):
        res = subprocess.run(
            [
                sys.executable,
                str(DOCKER_DIR / "run_50_tenant_load_spike.py"),
                "--compose-project", "erp002-dry",
                "--tenants", "50",
                "--concurrency-levels", "10,25,50",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        plan = json.loads(res.stdout)
        self.assertEqual(plan["status"], "dry_run")
        self.assertEqual(plan["tenant_count"], 50)
        self.assertEqual(plan["concurrency_levels"], [10, 25, 50])

    def test_missing_passwords_fail_closed(self):
        env = {k: v for k, v in os.environ.items() if k not in ("DB_ROOT_PASSWORD", "ADMIN_PASSWORD")}
        res = subprocess.run(
            [
                sys.executable,
                str(DOCKER_DIR / "run_50_tenant_load_spike.py"),
                "--compose-project", "erp002-missing-pw",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("DB_ROOT_PASSWORD", res.stderr)

    def test_mocked_run_spike_flow(self):
        store = {}  # host -> list of ToDo descriptions (stateful fake of per-site DBs)

        def fake_http(port, host, method, path, headers=None, body=None, timeout=30.0):
            if "get_logged_user" in path:
                return 200, '{"message":"Administrator"}', 4.5
            if method == "POST" and "/ToDo" in path:
                store.setdefault(host, []).append(json.loads(body)["description"])
                return 200, body or "{}", 8.0
            if method == "GET" and "/api/resource/ToDo" in path:
                return 200, json.dumps({"data": [{"description": d} for d in store.get(host, [])]}), 5.0
            return 200, '{"message":"pong"}', 2.0

        fake_snap = {"containers": {}, "mariadb": {"load_db_count": 3}, "redis_cache": {"dbsize": 12}}
        fake_sites = spike.site_names_for_count(3)
        fake_tokens = {site: f"key{i}:sec{i}" for i, site in enumerate(fake_sites, 1)}

        with mock.patch.object(spike, "_collect_snapshots", return_value=fake_snap), \
             mock.patch.object(spike, "_collect_host_info", return_value={"host_cpu_count": 4}), \
             mock.patch.object(spike, "_provision_template_site", return_value={"site_name": fake_sites[0], "db_name": "_l50_x", "cold_provision_seconds": 120.0}), \
             mock.patch.object(spike, "_dump_template_db", return_value={"dump_seconds": 1.2, "dump_bytes": 1024, "dump_path": "/tmp/t.sql"}), \
             mock.patch.object(spike, "_clone_single_site", return_value=1.5) as clone, \
             mock.patch.object(spike, "compose_exec", return_value=subprocess.CompletedProcess([], 0, "", "")), \
             mock.patch.object(spike, "_generate_per_site_api_tokens", return_value=fake_tokens), \
             mock.patch.object(spike, "_verify_cross_tenant_db_isolation", return_value={"isolated": True, "errno": 1142}), \
             mock.patch.object(spike, "_host_http_request", side_effect=fake_http):
            report = spike.run_spike(
                project="erp002-mock",
                compose_file=spike.DEFAULT_COMPOSE_FILE,
                engine_port=18222,
                tenant_count=3,
                concurrency_levels=[2],
                requests_per_level=30,
                clone_workers=2,
                db_root_password="mock-root-password",
                admin_password="mock-admin-password",
            )

        # ERP-039: each clone gets the id its site was derived from (t-load-002.localhost <- t_load_002)
        self.assertEqual(sorted(c.args[2:4] for c in clone.call_args_list),
                         [("t-load-002.localhost", "t_load_002"), ("t-load-003.localhost", "t_load_003")])
        self.assertEqual(report["tenant_count"], 3)
        self.assertTrue(report["cross_tenant_db_check"]["isolated"])
        self.assertEqual(report["cold_cache_warming"]["sites_verified_200"], 3)
        self.assertEqual(len(report["load_waves"]), 1)
        self.assertEqual(report["load_waves"][0]["http_200"], 30)
        self.assertEqual(report["load_waves"][0]["response_check_failures"], 0)
        self.assertNotIn("isolation_mismatches", report["load_waves"][0])
        self.assertEqual(report["host"], {"host_cpu_count": 4})
        self.assertTrue(report["tag_isolation_check"]["passed"], report["tag_isolation_check"])
        self.assertGreater(report["tag_isolation_check"]["tags_written"], 0)


class TestTagIsolationCheck(unittest.TestCase):
    """verify_tag_isolation must detect wrong-site placement, which in-wave checks cannot."""

    SITES = ["load-001.localhost", "load-002.localhost"]
    TOKENS = {"load-001.localhost": "k1:s1", "load-002.localhost": "k2:s2"}
    TAGS = {
        "load-001.localhost": ["erp002-load-001.localhost-aa"],
        "load-002.localhost": ["erp002-load-002.localhost-bb"],
    }

    def _check(self, db, status=200):
        def fake_http(port, host, method, path, headers=None, body=None, timeout=30.0):
            return status, json.dumps({"data": [{"description": d} for d in db.get(host, [])]}), 1.0

        with mock.patch.object(spike, "_host_http_request", side_effect=fake_http):
            return spike.verify_tag_isolation(18222, self.SITES, self.TOKENS, self.TAGS)

    def test_passes_when_each_tag_only_in_own_site(self):
        res = self._check({s: list(t) for s, t in self.TAGS.items()})
        self.assertTrue(res["passed"])
        self.assertEqual((res["missing_tags"], res["foreign_tags"]), (0, 0))

    def test_detects_foreign_tag_from_wrong_site_routing(self):
        db = {s: list(t) for s, t in self.TAGS.items()}
        db["load-002.localhost"].append("erp002-load-001.localhost-aa")  # leaked/misrouted row
        res = self._check(db)
        self.assertFalse(res["passed"])
        self.assertEqual(res["foreign_tags"], 1)

    def test_detects_missing_tag(self):
        res = self._check({"load-001.localhost": list(self.TAGS["load-001.localhost"])})
        self.assertFalse(res["passed"])
        self.assertEqual(res["missing_tags"], 1)

    def test_fails_closed_on_read_error_or_no_writes(self):
        self.assertFalse(self._check({}, status=401)["passed"])
        with mock.patch.object(spike, "_host_http_request", return_value=(200, '{"data": []}', 1.0)):
            res = spike.verify_tag_isolation(18222, self.SITES, self.TOKENS, {})
        self.assertFalse(res["passed"])  # nothing written means nothing proven


if __name__ == "__main__":
    unittest.main()
