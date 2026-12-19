"""QA-028: engine image build licence gate (ADR-0074 rule 7), against fixture registers and Dockerfiles."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_engine_image_licences.py"
POLICY = (ROOT / "scripts" / "licence_policy.json").read_text(encoding="utf-8")

REGISTER = """# Register

## 1. Engine and ERP runtime components

| Component | Upstream / source | Pinned version | Licence | Role |
|---|---|---|---|---|
| **Frappe Framework** | [github.com/frappe/frappe](https://github.com/frappe/frappe) | 15 | MIT | Core |
| **ERPNext** | [github.com/frappe/erpnext](https://github.com/frappe/erpnext) | 15 | GNU GPL v3.0 | ERP |
| **Change engine module** | `apps/engine/change_engine/` | 0.1.0 | Proprietary / Founder contribution | Ours |
| **Frappe HRMS** | [github.com/frappe/hrms](https://github.com/frappe/hrms) | 15 | GNU GPL v3.0 | HR |
| **psycopg2** (`psycopg2-binary`) | [github.com/psycopg/psycopg2](https://github.com/psycopg/psycopg2) | 2.9 | LGPL-3.0-or-later with a special exception | Driver |
| **Gplapp** | somewhere | 1 | GNU GPL v3.0 | Not an allowed GPL app |
| **Mystery** | somewhere | 1 | Home-made licence | Names no known licence |

## 2. Forbidden components

| App | Licence | SPDX | Source (licence file) | Accessed |
|---|---|---|---|---|
| **Frappe CRM** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/crm](https://github.com/frappe/crm/blob/develop/LICENSE) | 2026-11-27 |
| **lavaloon ZATCA app (`ksa_compliance`)** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/lavaloon-eg/ksa_compliance](https://github.com/lavaloon-eg/ksa_compliance/blob/master/LICENSE) | 2026-11-27 |

## 3. Infrastructure base containers

| Component | Upstream / image | Pinned version | Licence | Role |
|---|---|---|---|---|
| **MariaDB** | `mariadb` official Docker image | 11.4 | GNU GPL v2.0 | Database |
| **Redis** | `redis` official Docker image | 7.2 | BSD-3-Clause (source; counsel review pending) | Cache |
| **Sspl thing** | `sspl-thing` image | 1 | SSPL-1.0 | Blocked licence in the register itself |

## 4. Python packages

| Package | Role | Licence | Boundary notes |
|---|---|---|---|
| **requests** | HTTP | Apache-2.0 | Library. |
| **pytz** | Time zones | MIT | Library. |
| **dual** | Dual licensed | MIT OR GPL-3.0-only | Library. |
| **flit_core** | Build backend | BSD-3-Clause | Pinned 3.12.0. |
| **Weirdlib** | Odd licence | Weird-1.0 | Library, pinned 2.0. |
| **frappe-bench** | Builds and runs the engine | GPL-3.0-only | Engine image only. |
| **barcodenumber** | Checks barcodes | GPL-3 | Engine image only. |
| **Unidecode** | Latin letters | GPL v2 or later | Engine image only. |
"""

DIGEST = "@sha256:" + "a" * 64
GOOD_DOCKERFILE = f"""FROM frappe/erpnext{DIGEST} AS bench
RUN git clone --depth 1 --branch v15 https://github.com/frappe/hrms.git /bench/apps/hrms && \\
    pip install --no-cache-dir -e /bench/apps/hrms
FROM bench AS development
"""


def run_check(files=None, args=(), register=REGISTER, policy=POLICY, make_infra=True, extra_files=None):
    """Write a temp repo ({relative path: text}) and run the check on it, with optional runtime inputs.

    args may contain {name} placeholders for files in extra_files (written outside the repo tree)."""
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "repo"
        (root / "docs" / "legal").mkdir(parents=True)
        (root / "scripts").mkdir()
        if make_infra:
            (root / "infra" / "dev" / "docker").mkdir(parents=True)
        if register is not None:
            (root / "docs" / "legal" / "licence-register.md").write_text(register, encoding="utf-8")
        if policy is not None:
            (root / "scripts" / "licence_policy.json").write_text(policy, encoding="utf-8")
        for rel, text in (files or {}).items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        outside = {}
        for name, text in (extra_files or {}).items():
            path = Path(temp) / name
            path.write_text(text, encoding="utf-8")
            outside[name] = str(path)
        argv = [a.format(**outside) for a in args]
        r = subprocess.run([sys.executable, str(SCRIPT), "--root", str(root), *argv], capture_output=True, text=True)
        return r.returncode, r.stdout


def dockerfile(text):
    return {"infra/dev/docker/Dockerfile": text}


class StaticDockerfileTests(unittest.TestCase):
    def test_gpl_allowed_for_erpnext_layer_and_hrms_app(self):
        code, out = run_check(dockerfile(GOOD_DOCKERFILE))
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_internal_stage_alias_and_scratch_skipped(self):
        code, out = run_check(dockerfile("FROM scratch AS a\nFROM a AS b\nFROM b\n"))
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_gpl_2_mariadb_layer_allowed(self):
        code, out = run_check(dockerfile(f"FROM mariadb:11.4{DIGEST}\n"))
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_forbidden_app_by_clone_flagged(self):
        code, out = run_check(dockerfile("FROM frappe/erpnext:v15\nRUN git clone https://github.com/frappe/crm.git\n"))
        self.assertEqual(code, 1)
        self.assertIn("infra/dev/docker/Dockerfile:2: app crm is a forbidden component", out)

    def test_forbidden_lavaloon_app_by_bench_get_app_flagged(self):
        src = "FROM frappe/erpnext:v15\nRUN bench get-app --branch main https://github.com/lavaloon-eg/ksa_compliance\n"
        code, out = run_check(dockerfile(src))
        self.assertEqual(code, 1)
        self.assertIn("app ksa_compliance is a forbidden component", out)

    def test_bench_install_app_without_row_flagged(self):
        code, out = run_check(dockerfile("FROM frappe/erpnext:v15\nRUN bench install-app webshop\n"))
        self.assertEqual(code, 1)
        self.assertIn("Dockerfile:2: app webshop has no row in docs/legal/licence-register.md", out)

    def test_pip_install_of_app_path_checked(self):
        code, out = run_check(dockerfile("FROM frappe/erpnext:v15\nRUN pip install -e /bench/apps/payments\n"))
        self.assertEqual(code, 1)
        self.assertIn("app payments has no row", out)

    def test_image_layer_without_row_flagged(self):
        code, out = run_check(dockerfile("FROM ubuntu:24.04\n"))
        self.assertEqual(code, 1)
        self.assertIn("Dockerfile:1: image layer ubuntu has no row", out)

    def test_forbidden_image_layer_flagged(self):
        code, out = run_check(dockerfile("FROM docker.io/frappe/crm@sha256:abc\n"))
        self.assertEqual(code, 1)
        self.assertIn("image layer crm is a forbidden component", out)

    def test_variable_image_fails_closed(self):
        code, out = run_check(dockerfile("ARG BASE=frappe/erpnext\nFROM ${BASE}\n"))
        self.assertEqual(code, 1)
        self.assertIn("built from a variable", out)

    def test_gpl_row_outside_allowed_apps_flagged(self):
        code, out = run_check(dockerfile("FROM frappe/erpnext:v15\nRUN bench get-app gplapp\n"))
        self.assertEqual(code, 1)
        self.assertIn("app gplapp (GNU GPL v3.0): GPL-3.0 is allowed only for ERPNext, HRMS, Webshop and MariaDB", out)

    def test_register_row_with_blocklisted_licence_flagged(self):
        code, out = run_check(dockerfile("FROM sspl-thing:1\n"))
        self.assertEqual(code, 1)
        self.assertIn("SSPL-1.0 is blocklisted", out)

    def test_unrecognised_register_licence_fails_closed(self):
        code, out = run_check(dockerfile("FROM frappe/erpnext:v15\nRUN bench get-app mystery\n"))
        self.assertEqual(code, 1)
        self.assertIn("names no known licence", out)

    def test_proprietary_allowed_only_for_own_change_engine(self):
        code, out = run_check(dockerfile(f"FROM frappe/erpnext{DIGEST}\nRUN pip install -e /bench/apps/change_engine\n"))
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_apps_txt_next_to_the_build_is_read(self):
        files = dockerfile(GOOD_DOCKERFILE)
        files["infra/dev/docker/apps.txt"] = "frappe\nerpnext\nhrms  # pinned\ncrm\n"
        code, out = run_check(files)
        self.assertEqual(code, 1)
        self.assertIn("infra/dev/docker/apps.txt: app crm is a forbidden component", out)
        self.assertNotIn("app frappe", out)


class RuntimeInputTests(unittest.TestCase):
    def test_bench_list_apps_output_allowed(self):
        listing = "frappe 15.126.0 version-15\nerpnext 15.124.5 version-15\nhrms 15.64.8 version-15\n"
        code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--apps", "{apps}"], extra_files={"apps": listing})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_bench_list_apps_with_forbidden_and_unrecorded_app_flagged(self):
        listing = "frappe 15.126.0\ncrm 1.0\nwebshop 1.0\n"
        code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--apps", "{apps}"], extra_files={"apps": listing})
        self.assertEqual(code, 1)
        self.assertIn("app crm is a forbidden component", out)
        self.assertIn("app webshop has no row", out)

    def test_empty_apps_file_fails_closed(self):
        code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--apps", "{apps}"], extra_files={"apps": "# nothing\n"})
        self.assertEqual(code, 1)
        self.assertIn("no app listed", out)

    def test_layers_file_checked(self):
        code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--layers", "{layers}"],
                              extra_files={"layers": "frappe/erpnext@sha256:abc\nredis:7.2.7-alpine\nalpine:3.20\n"})
        self.assertEqual(code, 1)
        self.assertIn("image layer alpine has no row", out)
        self.assertNotIn("redis", out)

    def pip(self, inventory):
        return run_check(dockerfile(GOOD_DOCKERFILE), ["--pip", "{pip}"], extra_files={"pip": json.dumps(inventory)})

    def test_pip_allow_listed_licences_with_a_row_pass(self):
        code, out = self.pip([{"name": "requests", "version": "2.32", "licence": "Apache-2.0"},
                              {"name": "pytz", "version": "1", "licence": "MIT"}])
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_pip_gpl_package_flagged_but_erpnext_allowed(self):
        code, out = self.pip([{"name": "somelib", "version": "1", "licence": "GPL-3.0-or-later"},
                              {"name": "erpnext", "version": "15", "licence": "GPL-3.0-only"}])
        self.assertEqual(code, 1)
        self.assertIn("pip somelib==1 (GPL-3.0-or-later)", out)
        self.assertNotIn("pip erpnext", out)

    def test_pip_gpl_in_any_spelling_is_not_cleared_by_a_row(self):
        for expr in ("GPL", "GPLv2", "GPLv3", "gpl-3", "GPL3", "gpl3+", "(GPL)", "GNU-GPL-3.0", "LicenseRef-GPL",
                     "LicenseRef-GPL-3.0", "GNU-General-Public-License-v3.0", "GeneralPublicLicense-3.0"):
            with self.subTest(expr=expr):
                lic = expr.strip("()")
                # the row spells the very same token, so only the GPL rule can refuse it
                register = REGISTER.replace("GNU GPL v3.0 | Not an allowed GPL app", f"{lic} | Not an allowed GPL app")
                inventory = json.dumps([{"name": "gplapp", "version": "1", "licence": expr}])
                code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--pip", "{pip}"], register=register,
                                      extra_files={"pip": inventory})
                self.assertEqual(code, 1, out)
                self.assertIn(f"{lic} is allowed only for ERPNext, HRMS, Webshop and MariaDB", out)
                code, out = self.pip([{"name": "erpnext", "version": "15", "licence": expr}])
                self.assertEqual(code, 0, out)

    def test_pip_lgpl_spellings_are_not_taken_for_gpl(self):
        for expr in ("LGPL-2.1-only", "GNU-LGPL-3.0", "LicenseRef-LGPL", "GNU-Lesser-General-Public-License-v3.0"):
            with self.subTest(expr=expr):
                register = REGISTER.replace("GNU GPL v3.0 | Not an allowed GPL app", f"{expr} | Not an allowed GPL app")
                inventory = json.dumps([{"name": "gplapp", "version": "1", "licence": expr}])
                code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--pip", "{pip}"], register=register,
                                      extra_files={"pip": inventory})
                self.assertEqual((code, out.strip()), (0, "OK"))

    def test_pip_metadata_cannot_add_output_lines_or_workflow_commands(self):
        hostile = "x\n::error::one\r\n:::two ::three"
        for item in ({"name": "flit_core", "version": "3.12.0", "licence": hostile},
                     {"name": "flit_core", "version": "3.12.0", "licence": "AGPL " + hostile},
                     {"name": "unlisted" + hostile, "version": hostile, "licence": "MIT"}):
            with self.subTest(item=item):
                code, out = self.pip([item])
                self.assertEqual(code, 1, out)
                self.assertNotIn("::", out)
                self.assertEqual(len(out.strip().splitlines()), 2, out)  # one problem line and the "Fix:" line

    def test_pip_blocklisted_licence_flagged_even_with_a_row(self):
        code, out = self.pip([{"name": "psycopg2-binary", "version": "2.9", "licence": "AGPL-3.0-only"}])
        self.assertEqual(code, 1)
        self.assertIn("is blocklisted", out)

    def test_pip_free_text_blocklisted_metadata_flagged_even_with_a_row(self):
        code, out = self.pip([{"name": "erpnext", "version": "15", "licence": "GNU Affero General Public License v3"},
                              {"name": "psycopg2-binary", "version": "2.9", "licence": "AGPLv3"},
                              {"name": "other", "version": "1", "licence": "Server Side Public License"}])
        self.assertEqual(code, 1)
        self.assertEqual(out.count("is blocklisted"), 3)

    def test_pip_blocklisted_alternative_flagged(self):
        code, out = self.pip([{"name": "dual", "version": "1", "licence": "MIT OR AGPL-3.0-only"}])
        self.assertEqual(code, 1)
        self.assertIn("blocklisted", out)

    def test_pip_licence_outside_allow_list_needs_register_row(self):
        code, out = self.pip([{"name": "psycopg2-binary", "version": "2.9", "licence": "LGPL-3.0-or-later"},
                              {"name": "othernet", "version": "1", "licence": "LGPL-3.0-or-later"}])
        self.assertEqual(code, 1)
        self.assertIn("pip othernet==1", out)
        self.assertIn("has no licence-register row", out)
        self.assertNotIn("pip psycopg2", out)

    def test_pip_or_expression_passes_with_one_allowed_alternative(self):
        code, out = self.pip([{"name": "dual", "version": "1", "licence": "MIT OR GPL-3.0-only"}])
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_pip_missing_licence_falls_back_to_register_row_or_fails(self):
        code, out = self.pip([{"name": "hrms", "version": "15"}, {"name": "mystery-lib", "version": "1"}])
        self.assertEqual(code, 1)
        self.assertIn("pip mystery-lib==1 (no licence): licence unknown", out)
        self.assertNotIn("pip hrms", out)

    def test_pip_forbidden_package_flagged(self):
        code, out = self.pip([{"name": "crm", "version": "1", "licence": "MIT"}])
        self.assertEqual(code, 1)
        self.assertIn("pip crm==1 is a forbidden component", out)

    def test_pip_empty_or_broken_inventory_fails_closed(self):
        for payload in ([], {"a": 1}):
            code, out = self.pip(payload)
            self.assertEqual(code, 1)
            self.assertIn("empty or not a list", out)
        code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--pip", "{pip}"], extra_files={"pip": "not json"})
        self.assertEqual(code, 1)
        self.assertIn("unreadable", out)


# name, version and licence exactly as the built engine image reports them (workflow run 48502613715)
ENGINE_GPL = [{"name": "frappe-bench", "version": "5.31.1", "licence": "GPL-3.0-only"},
              {"name": "barcodenumber", "version": "0.5.0", "licence": "GPL-3"},
              {"name": "Unidecode", "version": "1.3.8", "licence": "GPL"}]


class EngineImageGplAllowListTests(unittest.TestCase):
    """QA-043: three more GPL packages are allowed in the engine image, and only those."""

    def pip(self, inventory, register=REGISTER):
        return run_check(dockerfile(GOOD_DOCKERFILE), ["--pip", "{pip}"], register=register,
                         extra_files={"pip": json.dumps(inventory)})

    def test_the_three_packages_pass_with_their_rows(self):
        code, out = self.pip(ENGINE_GPL)
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_the_repo_register_has_their_rows(self):
        register = (ROOT / "docs" / "legal" / "licence-register.md").read_text(encoding="utf-8")
        code, out = self.pip(ENGINE_GPL, register=register)
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_the_three_packages_still_need_a_row(self):
        register = REGISTER
        for first in ("| **frappe-bench**", "| **barcodenumber**", "| **Unidecode**"):
            register = "\n".join(ln for ln in register.splitlines() if not ln.startswith(first))
        code, out = self.pip(ENGINE_GPL, register=register)
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("has no licence-register row"), 3, out)

    def test_another_gpl_package_is_refused_even_with_a_row(self):
        # near names too; "bench" also matches the frappe-bench row, so it has one without adding it
        for name in ("somelib", "bench", "text-unidecode", "unidecode2", "python-barcodenumber", "frappe-bench-extra"):
            with self.subTest(name=name):
                register = REGISTER if name == "bench" else REGISTER + f"| **{name}** | x | GPL-3.0-only | x |\n"
                code, out = self.pip([{"name": name, "version": "1", "licence": "GPL-3.0-only"}], register=register)
                self.assertEqual(code, 1, out)
                self.assertIn("GPL-3.0-only is allowed only for ERPNext, HRMS, Webshop and MariaDB", out)
                self.assertNotIn("has no licence-register row", out)

    def test_the_allowance_does_not_cover_a_blocklisted_licence(self):
        code, out = self.pip([{**item, "licence": "AGPL-3.0-only"} for item in ENGINE_GPL])
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("is blocklisted"), 3, out)


class ReviewRoundOneTests(unittest.TestCase):
    """Review findings on #540: unregistered permissive packages, row clearing metadata, basename image match."""

    def pip(self, inventory):
        return run_check(dockerfile(GOOD_DOCKERFILE), ["--pip", "{pip}"], extra_files={"pip": json.dumps(inventory)})

    def test_unregistered_permissive_package_fails(self):
        code, out = self.pip([{"name": "unlisted-lib", "version": "1.0", "licence": "MIT"}])
        self.assertEqual(code, 1)
        self.assertIn("pip unlisted-lib==1.0 (MIT): has no licence-register row", out)

    def test_row_does_not_clear_conflicting_metadata(self):
        for expr in ("Totally-Unknown-9.9", "BSD-3-Clause WITH Unreviewed-exception", "GNU General Public License v3",
                     "Proprietary EULA"):
            with self.subTest(expr=expr):
                code, out = self.pip([{"name": "flit_core", "version": "3.12.0", "licence": expr}])
                self.assertEqual(code, 1, out)
                self.assertIn("pip flit_core==3.12.0", out)

    def test_row_does_not_clear_blocked_metadata(self):
        code, out = self.pip([{"name": "flit_core", "version": "3.12.0", "licence": "AGPL-3.0-only"}])
        self.assertEqual(code, 1)
        self.assertIn("blocklisted", out)

    def test_noassertion_needs_a_row_that_records_the_version(self):
        code, out = self.pip([{"name": "flit_core", "version": "9.9.9", "licence": "NOASSERTION"}])
        self.assertEqual(code, 1)
        self.assertIn("does not record version 9.9.9", out)

    def test_missing_metadata_with_a_matching_reviewed_record_passes(self):
        code, out = self.pip([{"name": "flit_core", "version": "3.12.0", "licence": "NOASSERTION"},
                              {"name": "flit_core", "version": "3.12.0"}])
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_missing_metadata_without_a_version_fails(self):
        code, out = self.pip([{"name": "flit_core", "licence": ""}])
        self.assertEqual(code, 1)
        self.assertIn("does not record version", out)

    def test_row_that_names_the_id_authorizes_it(self):
        code, out = self.pip([{"name": "weirdlib", "version": "2.0", "licence": "Weird-1.0"}])
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_reviewed_with_operand_passes_and_unreviewed_fails(self):
        code, out = self.pip([{"name": "requests", "version": "1", "licence": "Apache-2.0 WITH LLVM-exception"}])
        self.assertEqual((code, out.strip()), (0, "OK"))
        code, out = self.pip([{"name": "requests", "version": "1", "licence": "Apache-2.0 WITH Made-Up-exception"}])
        self.assertEqual(code, 1)
        self.assertIn("WITH operand Made-Up-exception is unreviewed", out)

    def test_policy_exception_authorizes_the_specific_package_and_id(self):
        policy = json.loads(POLICY)
        policy["exceptions"].append({"package": "weirdlib", "licence": "Odd-2.0", "register": "x", "why": "test"})
        code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--pip", "{pip}"], policy=json.dumps(policy),
                              extra_files={"pip": json.dumps([{"name": "weirdlib", "version": "2.0", "licence": "Odd-2.0"}])})
        self.assertEqual((code, out.strip()), (0, "OK"))

    def layers(self, text):
        return run_check(dockerfile(GOOD_DOCKERFILE), ["--layers", "{layers}"], extra_files={"layers": text})

    def test_image_with_other_registry_or_namespace_does_not_inherit_the_row(self):
        for ref in ("example.invalid/other/erpnext:1", "other/erpnext:1", "ghcr.io/frappe/erpnext:1",
                    "example.invalid/mariadb:11.4", "other/mariadb"):
            with self.subTest(ref=ref):
                code, out = self.layers(ref + "\n")
                self.assertEqual(code, 1, out)
                self.assertIn("has no row for this source", out)

    def test_dockerfile_from_with_other_namespace_fails(self):
        code, out = run_check(dockerfile("FROM example.invalid/other/erpnext:1\n"))
        self.assertEqual(code, 1)
        self.assertIn("Dockerfile:1: image layer example.invalid/other/erpnext has no row for this source", out)

    def test_docker_hub_spellings_of_a_registered_image_pass(self):
        code, out = self.layers("frappe/erpnext@sha256:abc\ndocker.io/frappe/erpnext:15\ndocker.io/library/mariadb:11.4\n"
                                "library/mariadb\nmariadb:11.4\nindex.docker.io/library/redis:7.2.7-alpine\n")
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_forbidden_image_name_fails_under_any_namespace(self):
        code, out = self.layers("example.invalid/team/crm:1\n")
        self.assertEqual(code, 1)
        self.assertIn("image layer crm is a forbidden component", out)

    def test_clone_destination_does_not_name_the_app(self):
        src = "FROM frappe/erpnext:v15\nRUN git clone https://github.com/frappe/crm.git /bench/apps/hrms\n"
        code, out = run_check(dockerfile(src))
        self.assertEqual(code, 1)
        self.assertIn("app crm is a forbidden component", out)

    def test_clone_of_an_unrecorded_source_with_a_registered_name_fails(self):
        src = "FROM frappe/erpnext:v15\nRUN git clone https://github.com/other/hrms.git /bench/apps/hrms\n"
        code, out = run_check(dockerfile(src))
        self.assertEqual(code, 1)
        self.assertIn("is fetched from https://github.com/other/hrms.git, which is not a source recorded", out)

    def test_unparseable_or_local_clone_source_fails_closed(self):
        for cmd in ("git clone https://10.0.0.5/other/hrms.git /bench/apps/hrms",
                    "git clone http://localhost/x/hrms.git /bench/apps/hrms",
                    "git clone https://evil.example/hrms.git /bench/apps/hrms",
                    "git clone ssh://git@evil/x/hrms /bench/apps/hrms",
                    "bench get-app ./hrms", "bench get-app frappe/hrms"):
            with self.subTest(cmd=cmd):
                code, out = run_check(dockerfile("FROM frappe/erpnext:v15\nRUN " + cmd + "\n"))
                self.assertEqual(code, 1, out)
                self.assertIn("not a source recorded", out)

    def test_bare_app_name_still_needs_only_its_row(self):
        code, out = run_check(dockerfile(f"FROM frappe/erpnext{DIGEST}\nRUN bench get-app hrms && bench install-app hrms\n"))
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_free_text_gpl_with_a_permissive_word_fails(self):
        for expr in ("GNU General Public License v3 or MIT", "GPLv3, MIT", "GPLv3+", "GNU GPL v2 and Apache-2.0 text",
                     "MIT, gpl v3"):
            with self.subTest(expr=expr):
                code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--pip", "{pip}"],
                                      extra_files={"pip": json.dumps([{"name": "flit_core", "version": "3.12.0", "licence": expr}])})
                self.assertEqual(code, 1, out)
                self.assertIn("GPL", out)

    def test_free_text_lgpl_is_not_read_as_gpl(self):
        code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--pip", "{pip}"],
                              extra_files={"pip": json.dumps([{"name": "psycopg2-binary", "version": "2.9",
                                                               "licence": "GNU Lesser General Public License v3 or later (LGPLv3+)"}])})
        self.assertEqual((code, out.strip()), (0, "OK"))  # read as LGPL-3.0-or-later, which the row names

    def test_get_app_and_ssh_clone_of_the_recorded_source_pass(self):
        src = (f"FROM frappe/erpnext{DIGEST}\nRUN bench get-app --branch v15 https://github.com/frappe/hrms \\\n"
               " && git clone git@github.com:frappe/hrms.git /bench/apps/hrms\n")
        code, out = run_check(dockerfile(src))
        self.assertEqual((code, out.strip()), (0, "OK"))


class BaseImageFromManifestTests(unittest.TestCase):
    """ERP-040: the one variable FROM the gate accepts, and only with a digest from the manifest beside it."""

    FROM = "ARG ENGINE_BASE_IMAGE\nFROM ${ENGINE_BASE_IMAGE} AS bench\n"

    def check(self, source, base=f"frappe/erpnext{DIGEST}", manifest=None, where="infra/dev/docker"):
        files = dockerfile(source)
        pins = {"services": {"engine": {"build": {"args": {"ENGINE_BASE_IMAGE": base}}}}}
        files[f"{where}/engine-pins.json"] = json.dumps(pins) if manifest is None else manifest
        return run_check(files)

    def refused(self, *args, why="does not resolve to a pinned digest", **kwargs):
        code, out = self.check(*args, **kwargs)
        self.assertEqual(code, 1, out)
        self.assertIn(why, out)

    def test_manifest_digest_resolves(self):
        for source in (self.FROM, self.FROM.replace("${ENGINE_BASE_IMAGE}", "$ENGINE_BASE_IMAGE"),
                       self.FROM + "ARG ENGINE_BASE_IMAGE\nFROM bench AS development\n"):
            with self.subTest(source=source):
                code, out = self.check(source)
                self.assertEqual((code, out.strip()), (0, "OK"))

    def test_resolved_image_still_needs_its_register_row(self):
        code, out = self.check(self.FROM, base=f"ubuntu{DIGEST}")
        self.assertEqual(code, 1)
        self.assertIn("image layer ubuntu has no row", out)

    def test_manifest_value_that_is_not_a_pinned_digest_is_refused(self):
        for base in ("frappe/erpnext:v15", "frappe/erpnext@sha256:abc", f"frappe/erpnext{DIGEST}0", DIGEST,
                     f"frappe/erpnext{DIGEST}\n", f"${{X}}{DIGEST}", "", None, ["x"]):
            with self.subTest(base=base):
                self.refused(self.FROM, base=base)

    def test_missing_or_broken_manifest_is_refused(self):
        for manifest in ("{", "[]", "{}", '{"services": {"engine": {"build": {"args": {}}}}}'):
            with self.subTest(manifest=manifest):
                self.refused(self.FROM, manifest=manifest)
        self.refused(self.FROM, where="infra/other")  # only the manifest beside the Dockerfile counts

    def test_an_arg_that_could_set_the_value_is_refused(self):
        for arg in ("ARG ENGINE_BASE_IMAGE=frappe/erpnext:v15", "ARG ENGINE_BASE_IMAGE=", 'ARG "ENGINE_BASE_IMAGE"=x',
                    'ARG ENGINE_"BASE"_IMAGE=x', "ARG A=1 ENGINE_BASE_IMAGE=x", "arg\tENGINE_BASE_IMAGE=x",
                    "ARG A=1 \\\n  ENGINE_BASE_IMAGE=x", "ARG A=ENGINE_BASE_IMAGE\nARG ${A}=x"):
            with self.subTest(arg=arg):
                self.refused(f"{arg}\n{self.FROM}", why="may stand before the first FROM")
        self.refused(f"{self.FROM}ARG ENGINE_BASE_IMAGE=x\n", why="line 3: an ARG gives ENGINE_BASE_IMAGE a value")

    def test_a_default_hidden_by_spelling_is_refused(self):
        """Docker reads ENGINE_BASE_IMAGE=evil from each of these (`docker buildx build --call=outline`)."""
        before = "may stand before the first FROM"
        for arg, why in (("ARG ENGINE_BASE_\\\nIMAGE=evil", before), ("  ARG ENGINE_BASE_\\\nIMAGE=evil", before),
                         ("ARG A=1 \\\n\nENGINE_BASE_IMAGE=evil", before),
                         ("ARG A=1\fENGINE_BASE_IMAGE=evil", "character U+000C"),
                         ("ARG A=1\vENGINE_BASE_IMAGE=evil", "character U+000B"),
                         ("ARG A=1\rENGINE_BASE_IMAGE=evil", "character U+000D"),
                         ("# escape=`\nARG A=1 `\nENGINE_BASE_IMAGE=evil", "`# escape=` directive"),
                         ("  # Escape = `\nARG A=1 `\nENGINE_BASE_IMAGE=evil", "`# escape=` directive")):
            with self.subTest(arg=arg):
                self.refused(f"{arg}\n{self.FROM}", why=why)

    def test_only_the_exact_lines_may_stand_before_the_first_from(self):
        for line in ("ARG A=1", " ARG ENGINE_BASE_IMAGE", "ARG ENGINE_BASE_IMAGE ", "arg ENGINE_BASE_IMAGE", "FRO\\\nM evil",
                     "FROM\\\n evil", "\u00a0"):
            with self.subTest(line=line):
                self.refused(f"ARG ENGINE_BASE_IMAGE\n{line}\n{self.FROM}", why="line 2: only comments, blank lines")
        for source in (f"# check=skip=X\n\n \t\n  # note\n{self.FROM}", self.FROM.replace("\n", "\r\n")):
            with self.subTest(source=source):
                code, out = self.check(source)
                self.assertEqual((code, out.strip()), (0, "OK"))

    def test_a_later_arg_with_a_variable_is_refused_and_named_as_the_cause(self):
        for arg in ("ARG A=$B", "ARG X=ENGINE_BASE\nARG ${X}_IMAGE=y"):
            with self.subTest(arg=arg):
                self.refused(f"{self.FROM}{arg}\n", why="an ARG line that uses a variable is not analysed")
                self.assertNotIn("does not resolve", self.check(f"{self.FROM}{arg}\n")[1])

    def test_a_from_hidden_by_line_joining_is_refused(self):
        """Docker reads a `FROM evil` in each of these; joined or split differently, the gate would not see it."""
        good = f"FROM frappe/erpnext{DIGEST} AS bench\n"
        for source, why in ((good + "FRO\\\nM evil\n", "image layer evil has no row"),
                            ("FRO\\\nM evil\n" + good, "image layer evil has no row"),
                            (good + "FROM bench\\\nevil\n", "image layer benchevil has no row"),
                            (good + "FROM bench\\\n\nevil\n", "blank line inside a continued instruction"),
                            (good + "LABEL x=\\\\\nFROM evil\n", "does not continue it in Docker"),
                            (good + "LABEL x=1 \\\u00a0\nFROM evil\n", "does not continue it in Docker"),
                            (good + "LABEL x=1 \\\u2028\nFROM evil\n", "character U+2028"),
                            ("\ufeffFROM evil\n" + good, "character U+FEFF"),
                            (f"# escape=`\n{good}LABEL x=1 \\\nFROM evil\n", "`# escape=` directive")):
            with self.subTest(source=source):
                code, out = run_check(dockerfile(source))
                self.assertEqual(code, 1, out)
                self.assertIn(why, out)

    def test_undeclared_partial_or_other_variables_are_refused(self):
        for source in ("FROM ${ENGINE_BASE_IMAGE}\n",
                       "FROM scratch\nARG ENGINE_BASE_IMAGE\nFROM ${ENGINE_BASE_IMAGE}\n"):
            with self.subTest(source=source):
                self.refused(source, why="no `ARG ENGINE_BASE_IMAGE` line before the first FROM")
        for source in ("ARG ENGINE_BASE_IMAGE\nFROM ${ENGINE_BASE_IMAGE:-frappe/erpnext:v15}\n",
                       "ARG ENGINE_BASE_IMAGE\nFROM ${ENGINE_BASE_IMAGE}-slim\n",
                       "ARG BASE\nFROM ${BASE}\n",
                       "ARG DIGEST\nFROM frappe/erpnext@${DIGEST}\n"):
            with self.subTest(source=source):
                self.refused(source)

    def test_literal_from_without_a_full_digest_is_refused(self):
        for ref in ("frappe/erpnext", "frappe/erpnext:v15", "frappe/erpnext@sha256:abc"):
            with self.subTest(ref=ref):
                code, out = run_check(dockerfile(f"FROM {ref}\n"))
                self.assertEqual(code, 1)
                self.assertIn(f"FROM {ref} is not pinned as name@sha256:digest", out)

    def test_inventory_reads_the_base_of_the_repo_dockerfile(self):
        """The weekly licence job's inventory step takes its base image from the same resolver."""
        from unittest import mock
        sys.path.insert(0, str(ROOT / "scripts"))
        import engine_image_inventory as inventory
        docker = ROOT / "infra/dev/docker"
        pins = json.loads((docker / "engine-pins.json").read_text(encoding="utf-8"))
        with mock.patch.object(inventory, "rootfs", return_value=["sha:1"]):
            refs = inventory.layer_inventory("engine:t", docker / "Dockerfile")
        self.assertEqual(refs, [pins["services"]["engine"]["build"]["args"]["ENGINE_BASE_IMAGE"]])


class PreCommitTests(unittest.TestCase):
    def test_hook_runs_when_the_shared_licence_parser_changes(self):
        import re
        text = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
        block = text[text.index("id: engine-image-licences"):]
        pattern = re.search(r"^\s+files:\s*(.+)$", block, re.M).group(1).strip()
        for path in ("scripts/check_licences.py", "scripts/check_engine_image_licences.py",
                     "docs/legal/licence-register.md", "scripts/licence_policy.json", "infra/dev/docker/Dockerfile",
                     "infra/dev/docker/engine-pins.json"):
            with self.subTest(path=path):
                self.assertTrue(re.search(pattern, path), path)


class FailClosedTests(unittest.TestCase):
    def test_missing_register_or_policy_fails(self):
        for kwargs in ({"register": None}, {"policy": None}):
            code, out = run_check(dockerfile(GOOD_DOCKERFILE), **kwargs)
            self.assertEqual(code, 1)
            self.assertIn("is missing; fail closed", out)

    def test_register_without_forbidden_table_fails(self):
        code, out = run_check(dockerfile(GOOD_DOCKERFILE), register=REGISTER.split("## 2.")[0])
        self.assertEqual(code, 1)
        self.assertIn("no forbidden-components table", out)

    def test_missing_infra_folder_fails(self):
        code, out = run_check({}, make_infra=False)
        self.assertEqual(code, 1)
        self.assertIn("infra/ is missing", out)

    def test_no_input_at_all_fails(self):
        code, out = run_check({})
        self.assertEqual(code, 1)
        self.assertIn("nothing to check", out)

    def test_dockerfile_flag_checks_the_named_file_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "Dockerfile.x"
            path.write_text("FROM ubuntu:24.04\n", encoding="utf-8")
            code, out = run_check(dockerfile(GOOD_DOCKERFILE), ["--dockerfile", str(path)])
        self.assertEqual(code, 1)
        self.assertIn("image layer ubuntu has no row", out)


class RepoTests(unittest.TestCase):
    def test_current_repo_builds_pass(self):
        r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "OK"), r.stdout)

    def test_repo_dockerfile_layers_and_apps_are_seen(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import check_engine_image_licences as mod
        text = (ROOT / "infra" / "dev" / "docker" / "Dockerfile").read_text(encoding="utf-8")
        images, apps, bad = mod.dockerfile_items(text)
        self.assertEqual(bad, [])
        self.assertIn("erpnext", [mod.image_name(ref) for _, ref in images])
        self.assertIn("hrms", [name for _, name, _source in apps])


if __name__ == "__main__":
    unittest.main()
