"""Tests of the list and the check of ADR-0164. Each test takes a small copy of the real files, breaks one thing and
expects the check to say so. A change to this file needs the own read of both founders (ADR-0164)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import check_off_until_checked as c  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SELF = "scripts/tests/test_check_off_until_checked.py"
PACK = "components/compliance/country_pack/packs/eg/0.1.0/pack.json"
PACK_MANIFEST = "components/compliance/country_pack/packs/eg/0.1.0/manifest.json"
KEYS = "components/compliance/country_pack/trusted_publish_keys.production.json"
ZATCA = "components/compliance/zatca_sa/manifest.json"
VAT_REPORT = "services/blueprint/library/reports/reports.vat_summary.json"
OPENING = "apps/engine/change_engine/change_engine/importer/live_store.py"
REGISTRY = "services/blueprint/registry/registry.py"
ENGINE = "apps/engine/change_engine/change_engine/adapter/engine.py"
IMPORTER = "apps/engine/change_engine/change_engine/importer/backend.py"
STORE = "apps/engine/change_engine/change_engine/adapter/store_api.py"
LABELS = "apps/engine/change_engine/change_engine/print_formats/document_labels.py"
MACHINES = [("apps/engine/change_engine/change_engine/adapter/frappe_backend.py", "OFFLINE_SIMULATOR_ENVS"), (LABELS, "REVIEW_EXEMPT_ENVS"),
            ("apps/engine/change_engine/change_engine/queued_invoice_email.py", "REVIEW_EXEMPT_ENVS"), (STORE, "DEV_ENVIRONMENTS")]
EXAMPLES = "services/blueprint/fixtures/registry/core.item.json"
RULE = "docs/decisions/ADR-0164-risky-changes-off-until-an-outside-check.md"
FLOW, MAIN_GUARD = ".github/workflows/off-until-checked.yml", ".github/workflows/main-guard.yml"
EXPERT, ACCOUNTANT = "outside security expert", "qualified accountant"


def git(root, *args):
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def commit(root, message="x"):
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "--no-verify", "-m", message)
    return git(root, "rev-parse", "HEAD")


def set_status(root, status):
    lines = (root / RULE).read_text(encoding="utf-8").splitlines()
    i = next(i for i, ln in enumerate(lines) if ln.startswith("Status: "))
    lines[i] = f"Status: {status}"
    (root / RULE).write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture(scope="session")
def small_copy(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("small") / "copy"
    files = {c.LIST, c.SCRIPT, SELF, c.CI, FLOW, MAIN_GUARD, "scripts/lanes.json", KEYS, OPENING, VAT_REPORT,
             ".github/workflows/tests.yml", IMPORTER, EXAMPLES, RULE, *(path for path, _ in [*c.LOCKS, *MACHINES])}
    files |= {p.relative_to(REPO).as_posix() for n in ("pack.json", "manifest.json")
              for p in (REPO / "components").rglob(n) if "tests" not in p.parts}
    for f in files:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / f, tmp_path / f)
    set_status(tmp_path, "Accepted")
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path)
    return tmp_path


@pytest.fixture
def root(small_copy, tmp_path):
    shutil.copytree(small_copy, tmp_path / "copy", symlinks=True)
    return tmp_path / "copy"


def problems(root):
    """What the check says about the files as they are now: it reads commits, so they are committed first."""
    commit(root)
    return c.problems(c.Tree(root, "HEAD"), ["HEAD"])


def guard(root, base, head="HEAD"):
    return c.guard(c.Tree(root, base), c.Tree(root, head))


def edit(root, path, old, new, count=1):
    text = (root / path).read_text(encoding="utf-8")
    assert old in text, (path, old)
    (root / path).write_text(text.replace(old, new, count), encoding="utf-8")


def set_json(root, path, value, *keys):
    data = json.loads((root / path).read_text(encoding="utf-8"))
    at = data
    for k in keys[:-1]:
        at = at[k]
    at[keys[-1]] = value
    (root / path).write_text(json.dumps(data), encoding="utf-8")


def claim(root, part, number=1, **changes):
    """Write a complete record for `part` and name it in the list."""
    lines = {"Part": part, "Checked by": "Example Security Ltd", "Role": EXPERT, "Date": "2026-12-25",
             "What was checked": "the whole part", "Commit": git(root, "rev-parse", "HEAD"), "Result": "passed",
             "Switches": "`country-pack:eg/0.1.0`"} | changes
    founders = lines.pop("founders", ("eldon", "partner"))
    text = "# Outside check\n\n" + "".join(f"- {k}: {v}\n" for k, v in lines.items() if v is not None)
    text += "".join(f"- Founder yes: {f} (chat, 2026-12-25)\n" for f in founders)
    name = f"outside-check-{c.slug(part)}-{number}.md"
    (root / c.RECORDS / name).write_text(text, encoding="utf-8")
    rows = (root / c.LIST).read_text(encoding="utf-8").splitlines()
    i = next(i for i, r in enumerate(rows) if r.startswith(f"| {part} |"))
    cells = rows[i].split("|")
    cells[5] = f" [{name}]({name}) " if cells[5].strip() == "none" else f"{cells[5].rstrip()}, [{name}]({name}) "
    rows[i] = "|".join(cells)
    (root / c.LIST).write_text("\n".join(rows) + "\n", encoding="utf-8")


def says(root, *words):
    found = problems(root)
    assert any(all(w in p for w in words) for p in found), found


# --- the repository and the list --------------------------------------------------------------------------------------

def test_the_repository_as_it_stands_passes():
    assert c.problems(c.Tree(REPO, "HEAD"), ["HEAD"]) == []


def test_the_small_copy_passes(root):
    assert problems(root) == []


def test_a_missing_list_fails(root):
    (root / c.LIST).unlink()
    says(root, c.LIST)


def test_the_list_names_all_seven_parts(root):
    rows = (root / c.LIST).read_text(encoding="utf-8").splitlines()
    (root / c.LIST).write_text("\n".join(r for r in rows if not r.startswith("| Payroll")), encoding="utf-8")
    says(root, "seven parts")


def test_a_part_without_a_switch_named_fails(root):
    edit(root, c.LIST, "`compliance.zatca_sa`", "")
    says(root, "E-invoicing", "switch")


def test_a_part_cannot_say_it_has_no_switch_when_it_has_one(root):
    edit(root, c.LIST, "`opening-balances`", "the opening balances")
    says(root, "Ledger", "switch")


def test_a_list_cannot_drop_a_checker(root):
    edit(root, c.LIST, f"{EXPERT} and {ACCOUNTANT}", EXPERT)
    says(root, "Tax", "who must check")


def test_a_check_claimed_in_words_only_fails(root):
    rows = (root / c.LIST).read_text(encoding="utf-8")
    line = next(r for r in rows.splitlines() if r.startswith("| Secrets |"))
    edit(root, c.LIST, line, line.replace("| none |", "| none |", 1)[:-len("none |")] + "done in January |")
    says(root, "Secrets", "claims a check")


def test_a_claimed_record_that_is_not_there_fails(root):
    claim(root, "Secrets")
    (root / c.RECORDS / "outside-check-secrets-1.md").unlink()
    says(root, "outside-check-secrets-1.md", "not there")


# --- the switches -----------------------------------------------------------------------------------------------------

def test_opening_balances_switched_on(root):
    edit(root, OPENING, "LIVE_POSTING_ALLOWED = False", "LIVE_POSTING_ALLOWED = True")
    says(root, "Ledger", "opening-balances", "is on")


@pytest.mark.parametrize("new", [
    'LIVE_POSTING_ALLOWED = bool(os.environ.get("X"))',
    "LIVE_POSTING_ALLOWED = False\nLIVE_POSTING_ALLOWED = True",
    "LIVE_POSTING_ALLOWED: bool = 1",
    "LIVE_POSTING_ALLOWED = 0",
])
def test_opening_balances_must_be_one_plain_false(root, new):
    edit(root, OPENING, "LIVE_POSTING_ALLOWED = False", new)
    says(root, "opening-balances", "is on")


BENT = [
    "live_store.LIVE_POSTING_ALLOWED = True", 'setattr(live_store, "LIVE_POSTING_ALLOWED", True)',
    "from .flags import ON as LIVE_POSTING_ALLOWED", "vars(live_store).update(LIVE_POSTING_ALLOWED=True)",
    'globals()["LIVE_POSTING_ALLOWED"] = True', "def LIVE_POSTING_ALLOWED(): return 1", 'exec("LIVE_POSTING_ALLOWED = 1", vars(live_store))',
    'registry.ELIGIBLE_LEVELS["production"] = ("tested",)', 'ELIGIBLE_LEVELS.update(production=("tested",))',
    "Registry._ELIGIBLE_LEVELS = {}", "from .registry import ELIGIBLE_LEVELS as levels", "levels = ELIGIBLE_LEVELS",
    'loader.PRODUCTION_STATUSES |= {"tested"}', "change(uae._PRODUCTION_STATUSES)", "del live_store.LIVE_POSTING_ALLOWED",
]


@pytest.mark.parametrize("line", BENT)
@pytest.mark.parametrize("path", ["services/other.py", OPENING, REGISTRY])
def test_a_switch_or_lock_changed_a_second_time(root, path, line):
    old = (root / path).read_text(encoding="utf-8") if (root / path).exists() else ""
    (root / path).write_text(f"{old}\n{line}\n", encoding="utf-8")
    says(root, path, "is used for more than a question")


@pytest.mark.parametrize("path, line", [(OPENING, "from .flags import LIVE_POSTING_ALLOWED"),
                                        (REGISTRY, "from .levels import ELIGIBLE_LEVELS")])
def test_an_import_over_a_switch_in_its_own_file(root, path, line):
    with (root / path).open("a", encoding="utf-8") as f:
        f.write(f"\n{line}\n")
    says(root, path, "is used for more than a question")


def test_a_switch_file_that_is_a_link_named_like_the_switch(root):
    """git keeps a link's target as its text, so a target called "NAME = False" would read as off while Python runs it."""
    target = root / OPENING
    real = target.with_name("LIVE_POSTING_ALLOWED = False")
    real.write_text("LIVE_POSTING_ALLOWED = True\n", encoding="utf-8")
    target.unlink()
    target.symlink_to(real.name)
    says(root, OPENING, "is a link")


def test_a_star_import_over_a_switch(root):
    with (root / OPENING).open("a", encoding="utf-8") as f:
        f.write("\nfrom .flags import *\n")
    says(root, OPENING, "is used for more than a question")


@pytest.mark.parametrize("line", ["from .live_store import LIVE_POSTING_ALLOWED", "if LIVE_POSTING_ALLOWED:\n    pass",
                                  'ok = "tested" in ELIGIBLE_LEVELS.get("production")', '__all__ = ["ELIGIBLE_LEVELS"]',
                                  'x = level not in loader.PRODUCTION_STATUSES', '"""LIVE_POSTING_ALLOWED stays off."""'])
def test_a_plain_question_about_a_switch_is_fine(root, line):
    (root / "services/other.py").write_text(line + "\n", encoding="utf-8")
    assert problems(root) == []


def test_a_file_with_a_switch_that_cannot_be_parsed_fails(root):
    (root / "services/other.py").write_text("LIVE_POSTING_ALLOWED = = 1\n", encoding="utf-8")
    says(root, "services/other.py", "cannot be read")


@pytest.mark.parametrize("path, line", [
    ("infra/compose.yml", "      CHANGE_ENGINE_ENV: test"), ("infra/compose.yml", "      CHANGE_ENGINE_ENV: dev # production"),
    ("infra/Dockerfile", "ENV CHANGE_ENGINE_ENV test"), ("infra/pod.yml", "- name: CHANGE_ENGINE_ENV\n  value: test"),
    ("infra/run.py", 'os.environ["CHANGE_ENGINE_ENV"] = "test"'), ("infra/run.py", 'env = {"CHANGE_ENGINE_ENV": "dev"}'),
    ("infra/run.py", 'args = ["-e", "CHANGE_ENGINE_ENV=test"]'), ("infra/run.py", "os.environ.setdefault(ENGINE_ENV_VAR, 'dev')"),
    ("infra/up.sh", "docker run -eCHANGE_ENGINE_ENV=test x"), ("infra/run.py", 'args = ["-eCHANGE_ENGINE_ENV=test"]'),
    ("infra/two.json", '{"a": {"CHANGE_ENGINE_ENV": "test"}, "b": {"CHANGE_ENGINE_ENV": "production"}}'),
    ("infra/two.json", '{"a": {"CHANGE_ENGINE_ENV": "production"}, "b": {"CHANGE_ENGINE_ENV": "test"}}'),
    (".github/workflows/tests.yml", "          CHANGE_ENGINE_ENV: test")])
def test_a_server_set_up_as_a_test_machine(root, path, line):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    with (root / path).open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    says(root, path, "test machine")


@pytest.mark.parametrize("path, line", [("infra/compose.yml", "      CHANGE_ENGINE_ENV: production"),
                                        ("infra/up.sh", "docker run -eCHANGE_ENGINE_ENV=production"),
                                        ("infra/two.json", '{"a": {"CHANGE_ENGINE_ENV": "production"}, "b": {"CHANGE_ENGINE_ENV": "production"}}'),
                                        ("infra/README.md", "Set `CHANGE_ENGINE_ENV: test` for tests."),
                                        ("infra/run.py", 'ok = os.environ.get("CHANGE_ENGINE_ENV", "").strip().lower() in {"dev", "test"}'),
                                        ("infra/run.py", 'ok = os.getenv("CHANGE_ENGINE_ENV") not in ("test",)'),
                                        ("infra/run.py", '"""Reads CHANGE_ENGINE_ENV."""')])
def test_a_server_set_up_as_a_real_one_is_fine(root, path, line):
    (root / "infra").mkdir()
    (root / path).write_text(line + "\n", encoding="utf-8")
    assert problems(root) == []


@pytest.mark.parametrize("path, name", MACHINES)
@pytest.mark.parametrize("more", ['""', '"production"', '"staging"', "None"])
def test_the_names_of_a_test_machine_do_not_grow(root, path, name, more):
    text = (root / path).read_text(encoding="utf-8")
    start = text.index(f"\n{name} = ")
    (root / path).write_text(text[:start] + text[start:].replace('"dev", ', f'"dev", {more}, ', 1), encoding="utf-8")
    says(root, path, name, "test machine")


@pytest.mark.parametrize("path", [IMPORTER, OPENING])
@pytest.mark.parametrize("more", ['""', '"production"', "None", "*MORE"])
def test_the_names_of_a_test_machine_inside_a_question_do_not_grow(root, path, more):
    edit(root, path, 'os.environ.get("CHANGE_ENGINE_ENV") in {"dev", "test"}',
         f'os.environ.get("CHANGE_ENGINE_ENV") in {{"dev", "test", {more}}}')
    says(root, path, "test machine")


@pytest.mark.parametrize("line", [
    'on = os.environ.get("CHANGE_ENGINE_ENV", "test") in {"dev", "test"}', 'on = os.environ.get("CHANGE_ENGINE_ENV", "") in ""',
    'on = os.environ.get("CHANGE_ENGINE_ENV") != "production"', 'on = (os.environ.get("CHANGE_ENGINE_ENV") or "dev") in {"dev"}',
    'on = os.environ.get("CHANGE_ENGINE_ENV") != {"dev", "test"}', 'on = os.environ.get("CHANGE_ENGINE_ENV") in NAMES', 'env = os.environ.get("CHANGE_ENGINE_ENV", "")', 'on = "CHANGE_ENGINE_ENV" not in os.environ',
    'V = "CHANGE_ENGINE_ENV"\nos.environ[V] = "test"', "from .document_labels import ENGINE_ENV_VAR as V", 'ENGINE_ENV_VAR = "KIND"',
    'env = dict(os.environ, CHANGE_ENGINE_ENV="test")', 'env = f"CHANGE_ENGINE_ENV={kind}"',
    'os.environb[b"CHANGE_ENGINE_ENV"] = b"test"', 'env = {b"CHANGE_ENGINE_ENV": b"test"}', 'args = [b"-eCHANGE_ENGINE_ENV=test"]',
    'os.environ["CHANGE\\x5fENGINE_ENV"] = "test"', 'os.putenv("CHANGE_" "ENGINE_ENV", "test")'])
@pytest.mark.parametrize("path", ["infra/run.py", LABELS, STORE])
def test_only_the_known_question_about_a_test_machine_is_fine(root, path, line):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    with (root / path).open("a", encoding="utf-8") as f:
        f.write(f"\n{line}\n")
    says(root, path, "test machine")


@pytest.mark.parametrize("line", ['labels.REVIEW_EXEMPT_ENVS |= {""}', 'REVIEW_EXEMPT_ENVS = ("",)', "store_api.DEV_ENVIRONMENTS.add('')",
                                  "from .names import OFFLINE_SIMULATOR_ENVS as names"])
def test_the_names_of_a_test_machine_changed_a_second_time(root, line):
    (root / "services/other.py").write_text(f"{line}\n", encoding="utf-8")
    says(root, "services/other.py", "is used for more than a question")


def test_every_list_of_test_machine_names_is_locked():
    assert set(c.TEST_NAMES) == set(MACHINES)


@pytest.mark.parametrize("line", [
    'os.environ[key] = "test"', 'os.environ.update([(key, "test")])', "os.environ.update(values)", "os.environ.update(**values)",
    'os.environ.update({key: "test"})', 'os.environ.setdefault(key, "test")', 'os.putenv(key, "test")', "os.environ |= values",
    "os.environ = values", 'from os import environ\nenviron["CHANGE_" + "ENGINE_ENV"] = "test"', "from os import environ as e\ne[key] = 1",
    'os.environb[key] = b"test"', "os.environb.update(values)", 'os.environb[b"CHANGE\\x5fENGINE_ENV"] = b"test"', 'os.putenv(b"CHANGE\\x5fENGINE_ENV", b"test")',
    "from os import environb as e\ne[key] = 1"])
def test_a_server_variable_set_under_a_name_that_cannot_be_read(root, line):
    (root / "services/other.py").write_text(f"import os\n{line}\n", encoding="utf-8")
    says(root, "services/other.py", "a name that is not written out")


@pytest.mark.parametrize("line", ['os.environ["TZ"] = "UTC"', 'os.environ.update({"TZ": "UTC"}, LANG="C")', 'os.environ.setdefault("TZ", "UTC")',
                                  "x = os.environ.get(key)", 'env = dict(os.environ, TZ="UTC")', "x = os.environ[key]", "x = os.environb[key]",
                                  "from os import path\ndef app(environ, start):\n    environ[key] = 1", "values.update(more)", 'os.environ |= {"TZ": "UTC"}'])
def test_another_server_variable_is_fine(root, line):
    (root / "services/other.py").write_text(f"import os\n{line}\n", encoding="utf-8")
    assert problems(root) == []


@pytest.mark.parametrize("line", ["from apps.engine.tests.helpers import switch_on", "from .tests import helpers", "from . import tests",
                                  "import apps.engine.tests.helpers as h"])
def test_product_code_does_not_load_code_from_a_tests_folder(root, line):
    (root / "services/other.py").write_text(f"{line}\n", encoding="utf-8")
    says(root, "services/other.py", "tests folder")
    (root / "services/other.py").unlink()
    (root / "services/tests").mkdir()
    (root / "services/tests/test_x.py").write_text(f"{line}\n", encoding="utf-8")
    assert problems(root) == []


def test_a_server_file_in_a_tests_folder_counts(root):
    (root / "infra/tests").mkdir(parents=True)
    (root / "infra/tests/compose.yml").write_text("      CHANGE_ENGINE_ENV: test\n", encoding="utf-8")
    says(root, "infra/tests/compose.yml", "test machine")


@pytest.mark.parametrize("link, target", [
    ("components/compliance/country_pack/packs/eg/0.2.0", "../../../../../elsewhere"),
    (PACK, "../../../../../../elsewhere/pack.json"), ("services/blueprint/library/more", "../../../elsewhere")])
def test_a_link_in_place_of_a_pack_or_component(root, link, target):
    if (root / link).exists():
        (root / link).unlink()
    (root / link).symlink_to(target)
    says(root, link, "link")


def test_a_country_pack_in_another_folder_is_seen(root):
    new = "infra/image/country_pack/packs/eg/0.1.0"
    shutil.copytree(root / PACK.rsplit("/", 1)[0], root / new)
    set_json(root, f"{new}/pack.json", "certified", "status")
    says(root, f"country-pack:{new}", "is on")


def test_opening_balances_switched_on_in_a_test_does_not_count(root):
    (root / "apps/engine/tests").mkdir()
    (root / "apps/engine/tests/test_x.py").write_text("live.LIVE_POSTING_ALLOWED = True\n", encoding="utf-8")
    assert problems(root) == []


@pytest.mark.parametrize("value", ["certified", "regulated", "something new", None])
def test_a_country_pack_marked_for_real_companies(root, value):
    set_json(root, PACK, value, "status")
    says(root, "Tax", "country-pack:eg/0.1.0", "is on")


def test_a_country_pack_marked_in_its_manifest_only(root):
    set_json(root, PACK_MANIFEST, "certified", "certification", "level")
    says(root, "country-pack:eg/0.1.0", "is on")


def test_a_new_country_pack_version_is_seen(root):
    new = "components/compliance/country_pack/packs/eg/0.2.0"
    shutil.copytree(root / PACK.rsplit("/", 1)[0], root / new)
    set_json(root, f"{new}/pack.json", "certified", "status")
    says(root, "country-pack:eg/0.2.0", "is on")


def test_a_production_signing_key(root):
    set_json(root, KEYS, [{"kid": "k1"}], "keys")
    says(root, "Tax", "pack-signing-key", "is on")


def test_a_component_marked_for_real_companies(root):
    set_json(root, ZATCA, "regulated", "certification", "level")
    says(root, "E-invoicing", "compliance.zatca_sa@0.1.0", "is on")


def test_a_money_component_no_part_names(root):
    set_json(root, VAT_REPORT, "certified", "certification", "level")
    says(root, "reports.vat_summary", "no part of the list names it")


def test_a_component_away_from_money_waits_for_the_three_parts_without_a_switch(root):
    """It says itself that it touches no money, so the security expert's three results have to name it."""
    set_json(root, "components/core/trading_ar/manifest.json", "certified", "certification", "level")
    for part in ("Sign-in", "Separation of customers", "Secrets"):
        says(root, part, "core.trading_ar@")
    version = json.loads((root / "components/core/trading_ar/manifest.json").read_text(encoding="utf-8"))["version"]
    check_all_without_switch(root, Switches=f"`core.trading_ar@{version}`")
    assert problems(root) == []


@pytest.mark.parametrize("path", [EXAMPLES, "services/new/x.json", "components/core/trading_ar/other.json"])
def test_a_component_marked_for_real_companies_in_another_place(root, path):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(json.dumps({"id": "x.y", "version": "1", "certification": {"level": "certified"}}), encoding="utf-8")
    says(root, path, "is marked for real companies")


@pytest.mark.parametrize("text", ['["certification"]', '{"certification": "ISO 9001"}', '{"certification": {}}', '{"properties": {"certification": {}}}', '{"certification": {"level": "tested"}}'])
def test_a_file_that_only_names_the_mark_is_fine(root, text):
    (root / "services/x.json").write_text(text, encoding="utf-8")
    assert problems(root) == []


def test_a_certified_sample_in_a_tests_folder_is_fine(root):
    (root / "services/tests").mkdir()
    (root / "services/tests/x.json").write_text('{"certification": {"level": "certified"}}', encoding="utf-8")
    assert problems(root) == []


@pytest.mark.parametrize("path", [KEYS, ZATCA, OPENING])
def test_a_switch_that_is_gone_fails(root, path):
    (root / path).unlink()
    says(root, "cannot be read")


def test_no_country_pack_found_fails(root):
    shutil.rmtree(root / "components/compliance/country_pack/packs")
    says(root, "country-pack", "cannot be read")


@pytest.mark.parametrize("path, name", c.LOCKS)
def test_a_lock_that_lets_more_through_fails(root, path, name):
    text = (root / path).read_text(encoding="utf-8")
    start = text.index(f"{name} = ")
    (root / path).write_text(text[:start] + text[start:].replace('"certified"', '"certified", "tested"', 1)
                             if name.endswith("PRODUCTION_STATUSES") else
                             text[:start] + text[start:].replace('"production": (', '"production": ("tested", ', 1),
                             encoding="utf-8")
    says(root, path, name, "lets more through")


@pytest.mark.parametrize("path", [p for p, name in c.LOCKS if name == "ELIGIBLE_LEVELS"])
@pytest.mark.parametrize("old, new", [('"production": (', '"pilot": ("draft", "tested"), "production": ('), ('"sandbox": (', '"sandboxes": (')])
def test_a_lock_names_sandbox_and_production_and_no_third_kind(root, path, old, new):
    text = (root / path).read_text(encoding="utf-8")
    start = text.index("ELIGIBLE_LEVELS = ")
    (root / path).write_text(text[:start] + text[start:].replace(old, new, 1), encoding="utf-8")
    says(root, path, "ELIGIBLE_LEVELS", "sandbox and production")


def test_every_place_that_asks_for_the_certified_mark_is_a_lock():
    found = subprocess.run(["git", "grep", "-l", "-E", r"""^_?[A-Z_]+ = .*["']certified["'], ["']regulated["']""", "--",
                            "apps", "services", "components", ":!**/tests/**"], cwd=REPO, capture_output=True, text=True)
    looked_at = {"services/blueprint/component_request/pipeline.py",  # what a drafted component is compared with
                 "services/operate/toolapi/policy.py", "services/operate/toolapi/provenance.py"}  # lists of all levels
    registry = {REGISTRY}  # written over several lines
    assert set(found.stdout.split()) - looked_at | registry == {path for path, _ in c.LOCKS}


# --- a switch that is on, with checks on record -----------------------------------------------------------------------

def check_all_without_switch(root, **changes):
    for part in ("Sign-in", "Separation of customers", "Secrets"):
        claim(root, part, **changes)


def test_a_check_of_sign_in_counts_for_the_version_it_names(root):
    check_all_without_switch(root, Switches="`country-pack:eg/0.0.9`")
    for n, role in enumerate((EXPERT, ACCOUNTANT), 1):
        claim(root, "Tax", n, Role=role)
    set_json(root, PACK, "certified", "status")
    for part in ("Sign-in", "Separation of customers", "Secrets"):
        says(root, part, "no switch", "country-pack:eg/0.1.0")


def test_a_switch_may_be_on_once_everything_is_on_record(root):
    check_all_without_switch(root)
    for n, role in enumerate((EXPERT, ACCOUNTANT), 1):
        claim(root, "Tax", n, Role=role, Switches="`country-pack:eg/0.1.0`")
    set_json(root, PACK, "certified", "status")
    assert problems(root) == []


def test_a_part_without_a_switch_holds_every_other_switch(root):
    claim(root, "Sign-in")
    claim(root, "Secrets")
    for n, role in enumerate((EXPERT, ACCOUNTANT), 1):
        claim(root, "Tax", n, Role=role, Switches="`country-pack:eg/0.1.0`")
    set_json(root, PACK, "certified", "status")
    says(root, "Separation of customers", "no switch", "country-pack:eg/0.1.0")


def test_both_kinds_of_checker_are_needed(root):
    check_all_without_switch(root)
    claim(root, "Tax", Switches="`country-pack:eg/0.1.0`")
    set_json(root, PACK, "certified", "status")
    says(root, "country-pack:eg/0.1.0", ACCOUNTANT)


def test_a_check_of_one_country_does_not_open_another(root):
    check_all_without_switch(root)
    for n, role in enumerate((EXPERT, ACCOUNTANT), 1):
        claim(root, "Tax", n, Role=role, Switches="`country-pack:sa/0.1.0`")
    set_json(root, PACK, "certified", "status")
    says(root, "country-pack:eg/0.1.0", "is on")


# --- the form of a record ---------------------------------------------------------------------------------------------

def test_a_complete_record_passes(root):
    claim(root, "Sign-in")
    assert problems(root) == []


@pytest.mark.parametrize("field", ["Part", "Checked by", "Role", "Date", "What was checked", "Commit", "Result",
                                   "Switches"])
def test_a_record_needs_every_line(root, field):
    claim(root, "Sign-in", **{field: None})
    says(root, "outside-check-sign-in-1.md", field)


@pytest.mark.parametrize("field, value", [
    ("Part", "Secrets"), ("Role", "founder"), ("Role", ACCOUNTANT), ("Date", "soon"), ("Date", "2199-01-01"),
    ("Commit", "abc1234"), ("Commit", "0" * 40), ("Result", "passed, two points open"),
    ("Checked by", "Eldon"), ("Checked by", "sayegh9"), ("Checked by", "Claude Opus 5.6"), ("Checked by", "<name>"),
    ("Checked by", "Sam"), ("Checked by", "Internal team"), ("Checked by", "Seshna"), ("Date", "2026-12-24"),
    ("Switches", "none"),
])
def test_a_record_with_a_wrong_line_fails(root, field, value):
    claim(root, "Sign-in", **{field: value})
    says(root, "outside-check-sign-in-1.md", field)


@pytest.mark.parametrize("name", ["Eldon", "EldonsLogic", "Sam", "sayegh9", "Partner"])
def test_a_founder_is_no_outside_checker_even_with_an_empty_lane_file(root, name):
    (root / "scripts/lanes.json").write_text('{"founders": {}}\n', encoding="utf-8")
    claim(root, "Sign-in", **{"Checked by": name})
    says(root, "outside-check-sign-in-1.md", "Checked by must name")


def test_a_check_of_a_commit_outside_the_history_fails(root):
    git(root, "switch", "-q", "-c", "side")
    side = commit(root, "side")
    git(root, "switch", "-q", "main")
    claim(root, "Sign-in", Commit=side)
    says(root, "outside-check-sign-in-1.md", "Commit")


def test_a_commit_by_name_or_cut_short_fails(root):
    for n, value in enumerate(("HEAD", "main", git(root, "rev-parse", "--short", "HEAD")), 1):
        claim(root, "Sign-in", n, Commit=value)
        says(root, f"outside-check-sign-in-{n}.md", "Commit")


@pytest.mark.parametrize("founders", [(), ("eldon",), ("partner",), ("eldon", "eldon")])
def test_a_record_needs_the_yes_of_both_founders(root, founders):
    claim(root, "Sign-in", founders=founders)
    says(root, "outside-check-sign-in-1.md", "Founder yes")


# --- the wiring -------------------------------------------------------------------------------------------------------

def test_the_check_is_wired_in():
    """Main's copy judges every pull request; the required job and the run after a merge carry it too."""
    flow, ci, after = ((REPO / p).read_text(encoding="utf-8") for p in (FLOW, c.CI, MAIN_GUARD))
    assert "\n  pull_request_target:\n    types: [opened, synchronize, reopened, edited]\n" in flow
    assert "\npermissions:\n  contents: read\n" in flow and "secrets." not in flow and "\n          ref: main\n" in flow
    assert '\n          python3 -I scripts/check_off_until_checked.py --pr "$HEAD_SHA"\n' in flow
    assert "\n  off-until-checked:\n" in flow and "    if:" not in flow and "continue-on-error" not in flow
    job = c.guard_part(ci)
    assert "\n          python3 -I scripts/check_off_until_checked.py\n" in job
    assert '\n          python3 -I "$GUARD" --pr "$HEAD_SHA" --main origin/main\n' in job
    assert "\n          python3 -I scripts/check_off_until_checked.py\n" in after
    assert '\n          python3 -I "$GUARD" --guard --base "$BEFORE" --head "$AFTER"\n' in after


def test_every_run_ignores_modules_that_lie_beside_the_check():
    """Without -I a file scripts/json.py would take the place of Python's own module."""
    for path in (FLOW, c.CI, MAIN_GUARD):
        runs = [ln.strip() for ln in (REPO / path).read_text(encoding="utf-8").splitlines()
                if ln.strip().startswith("python3 ") and ("off_until" in ln or "$GUARD" in ln)]
        assert runs and all(ln.startswith("python3 -I ") for ln in runs)


# --- a change needs a founder's own read ------------------------------------------------------------------------------

LOG = "docs/log/2026-12-25-eldon-x.md"


def change(root, path, log=None, first=False):
    base = git(root, "rev-parse", "HEAD")
    with (root / path).open("a", encoding="utf-8") as f:
        f.write("\n")
    if log is not None:
        commit(root)
        (root / "docs/log").mkdir(parents=True, exist_ok=True)
        (root / LOG).write_text(log.replace("PRINT", c.fingerprint(c.Tree(root, "HEAD"), first)), encoding="utf-8")
    commit(root)
    return guard(root, base)


READ = "# Log\n\nFounder read: eldon (the page, chat with the coordinator, 2026-12-25, text PRINT)\n"


@pytest.mark.parametrize("path", [c.LIST, c.SCRIPT, SELF, f"{c.RECORDS}/outside-check-tax-1.md", FLOW, MAIN_GUARD, c.CI])
def test_a_change_without_a_founders_read_fails(root, path):
    assert "Founder read:" in change(root, path)[0]


WORKED_OUT = ["name: ${{ format('pr-log-{0}', 'gate') }}", 'name: "pr-log\\x2dgate"', "name: >-\n      pr-log-\n      gate",
              "'name' : ${{ 'pr-log' }}-gate", "name:\n      ${{ 'pr-log' }}-gate"]


@pytest.mark.parametrize("old, new", [
    ("  pr-log-gate:\n", "  pr-log-gate:\n    continue-on-error: true\n"),
    ("    if: github.event_name == 'pull_request'", "    if: false && github.event_name == 'pull_request'"),
    ('          python3 -I "$GUARD"', '          GUARD=/dev/null\n          python3 -I "$GUARD"'),
    ("permissions:\n", "defaults:\n  run:\n    shell: 'true {0}'\npermissions:\n"),
    ("on:\n  pull_request:\n", "on:\n  workflow_dispatch:\n"),
    ("  pr-log-gate:\n", '  "docs-gate2":\n    x: 1\n  pr-log-gate:\n'),
    ("  docs-gate:\n", "  off-until-checked:\n"),
    ("  docs-gate:\n", "  docs-gate:\n    name: pr-log-gate\n"),
    ("  secret-scan:\n", "  another-job:\n    name: off-until-checked\n    runs-on: x\n\n  secret-scan:\n"),
    *(("  secret-scan:\n", f"  another-job:\n    {name}\n    runs-on: x\n\n  secret-scan:\n") for name in WORKED_OUT)])
def test_switching_the_steps_off_needs_a_read(root, old, new):
    base = git(root, "rev-parse", "HEAD")
    edit(root, c.CI, old, new)
    commit(root)
    assert c.CI in guard(root, base)[0]


@pytest.mark.parametrize("old, new", [("        run: python3 scripts/check_docs.py", "        run: python3 scripts/check_docs.py -v"),
                                      ("  secret-scan:\n", "  another-job:\n    runs-on: x\n\n  secret-scan:\n")])
def test_another_job_of_the_same_file_needs_no_read(root, old, new):
    base = git(root, "rev-parse", "HEAD")
    edit(root, c.CI, old, new)
    commit(root)
    assert guard(root, base) == []


def test_a_look_alike_workflow_needs_a_read(root):
    base = git(root, "rev-parse", "HEAD")
    (root / ".github/workflows/new.yml").write_text("jobs:\n  off-until-checked:\n    steps: []\n", encoding="utf-8")
    commit(root)
    assert "new.yml" in guard(root, base)[0]


@pytest.mark.parametrize("name", [*WORKED_OUT, "steps: [{name: \"${{ 'x' }}\"}]"])
def test_a_workflow_with_a_name_worked_out_while_running_needs_a_read(root, name):
    base = git(root, "rev-parse", "HEAD")
    (root / ".github/workflows/new.yml").write_text(f"jobs:\n  x:\n    {name}\n", encoding="utf-8")
    commit(root)
    assert "new.yml" in guard(root, base)[0]


def test_a_workflow_with_a_plain_name_needs_no_read(root):
    base = git(root, "rev-parse", "HEAD")
    (root / ".github/workflows/new.yml").write_text("name: New\njobs:\n  x:\n    name: A plain name\n    steps:\n"
                                                    "      - name: Run ${{ github.ref }}\n        run: echo\n", encoding="utf-8")
    commit(root)
    assert guard(root, base) == []


@pytest.mark.parametrize("path", [c.LIST, FLOW, MAIN_GUARD])
def test_removing_a_guarded_file_needs_a_read(root, path):
    base = git(root, "rev-parse", "HEAD")
    git(root, "rm", "-q", path)
    commit(root)
    assert guard(root, base)


def test_moving_the_test_away_needs_a_read(root):
    base = git(root, "rev-parse", "HEAD")
    git(root, "mv", SELF, "scripts/tests/other.py")
    commit(root)
    assert guard(root, base)


def test_another_change_needs_no_read(root):
    assert change(root, "scripts/lanes.json") == []


@pytest.mark.parametrize("log", [READ, READ.replace("eldon (", "partner ("), READ.replace("Founder", "- Founder"),
                                 READ.replace("the page, ", "the page and the check line by line, ")])
def test_a_change_with_a_founders_read_passes(root, log):
    assert change(root, MAIN_GUARD, log) == []


@pytest.mark.parametrize("log", [
    "# Log\n\nFounder read: <eldon|partner> (where and when, text PRINT)\n",
    READ.replace("the page, ", ""),
    READ.replace("the page, ", "page, "),
    READ.replace("the page, ", "the page is not read yet, "),
    READ.replace("the page, ", "<what>, "),
    READ.replace("eldon (", "claude ("),
    READ.replace("2026-12-25, ", ""),
    READ.replace("chat with the coordinator, ", ""),
    READ.replace(", text PRINT", ""),
    READ.replace("PRINT", "0123456789ab"),
    READ.replace("Founder read: eldon (", "Founder read: eldon (open, "),
    READ.replace("Founder read: eldon (", "Founder read: eldon (not read yet, "),
    READ.replace("2026-12-25", "2001-01-01"),
    READ.replace("2026-12-25", "2026-12-24"),
    "# Log\n\n```\n" + READ + "```\n",
    "# Log\n\n<!--\n" + READ + "-->\n",
])
def test_a_line_that_is_no_founders_read_fails(root, log):
    assert change(root, MAIN_GUARD, log)


PARTNER = READ.replace("# Log\n\n", "").replace("eldon (", "partner (")


def first_change(root, log, status="Accepted"):
    """The first pull request: the record is not Accepted on main yet, and the change brings `status`."""
    set_status(root, "Proposed. Accepted once both founders have said yes")
    commit(root)
    base = git(root, "rev-parse", "HEAD")
    set_status(root, status)
    change(root, c.LIST, log, first=True)
    return guard(root, base)


@pytest.mark.parametrize("log, missing", [(READ, "partner"), (READ.replace("eldon (", "partner ("), "eldon"), (READ + READ, "partner")])
def test_before_the_record_is_accepted_one_read_is_not_enough(root, log, missing):
    found = first_change(root, log)
    assert found and "both founders" in found[0] and f"missing: {missing}" in found[0]


def test_both_reads_and_an_accepted_record_start_the_rule(root):
    assert first_change(root, READ + PARTNER) == []


@pytest.mark.parametrize("status", ["Proposed. Accepted once both founders have said yes", "Accepted?", "", "accepted soon"])
def test_two_reads_do_not_start_a_rule_that_is_not_accepted(root, status):
    found = first_change(root, READ + PARTNER, status)
    assert found and RULE in found[0] and "Accepted" in found[0]


def test_a_missing_record_counts_as_not_accepted(root):
    git(root, "rm", "-q", RULE)
    commit(root)
    found = change(root, c.LIST, READ + PARTNER)
    assert found and RULE in found[0]


CORE = [c.LIST, c.SCRIPT, SELF, RULE, FLOW]


@pytest.mark.parametrize("path", CORE)
@pytest.mark.parametrize("log, missing", [(READ, "partner"), (READ.replace("eldon (", "partner ("), "eldon")])
def test_the_core_of_the_rule_changes_only_with_both_reads(root, path, log, missing):
    found = change(root, path, log)
    assert found and "both founders" in found[0] and f"missing: {missing}" in found[0]


@pytest.mark.parametrize("path", CORE)
def test_the_core_of_the_rule_changes_with_both_reads(root, path):
    assert change(root, path, READ + PARTNER) == []


@pytest.mark.parametrize("old, new", [("Status: Accepted", "Status: Proposed"), ("\n## Decision\n", "\n## Decision\nOne founder is enough.\n"),
                                      ("Approved by: ", "Approved by: Eldon alone. ")])
def test_the_accepted_record_changes_only_with_both_reads(root, old, new):
    base = git(root, "rev-parse", "HEAD")
    edit(root, RULE, old, new)
    commit(root)
    assert RULE in guard(root, base)[0] and "both founders" in guard(root, base)[0]


OPEN = "Eldon's answer: open. The partner's answer: open."
GIVEN = ("Eldon's answer: \"Yes, I accept\" (chat, 2026-12-25, 18:02Z, "
         "[PR #1095](https://github.com/EldonsLogic/Orrery/pull/1095#issuecomment-2)). The partner's answer: \"نعم: both, please\" (chat, 2026-12-25, about 18:10Z, "
         "[PR #1095](https://github.com/EldonsLogic/Orrery/pull/1095#issuecomment-1)).")
LINK = ", [PR #1095](https://github.com/EldonsLogic/Orrery/pull/1095#issuecomment-2)"


def fill(root, new, count=0):
    """Write `new` into the places of the record that wait for the founders' own words."""
    text, n = c.ANSWERS.subn(lambda _: new, (root / RULE).read_text(encoding="utf-8"), count=count)
    assert n
    (root / RULE).write_text(text, encoding="utf-8", newline="")  # a carriage return stays one


def last_push(root):
    """The last push of the first pull request: both have read a Proposed record with open answers; then their words go in."""
    set_status(root, "Proposed. Accepted once both founders have said yes")
    fill(root, OPEN)
    commit(root)
    base = git(root, "rev-parse", "HEAD")
    change(root, c.LIST, READ + PARTNER, first=True)
    set_status(root, "Accepted")
    fill(root, GIVEN)
    commit(root)
    return base


def test_the_last_push_leaves_the_reads_valid(root):
    assert (REPO / RULE).read_text(encoding="utf-8").count("The partner's answer: ") == 4  # Approved by, and three questions
    assert guard(root, last_push(root)) == []


@pytest.mark.parametrize("new", [
    f"{OPEN} One founder may loosen this record.", OPEN.replace("open", "one founder is enough", 1), OPEN.replace("Eldon's", "Nobody's"),
    GIVEN.replace("18:02Z", "18:02Z. One founder is enough"), GIVEN.replace("2026-12-25, 18:02Z", "chat"), GIVEN.replace("(chat, ", "(one founder is enough, ", 1), GIVEN.replace("I accept", "x" * 500),
    GIVEN.replace("EldonsLogic", "somebody"), GIVEN.replace(f' (chat, 2026-12-25, 18:02Z{LINK})', ""),
    GIVEN.replace(LINK, ""), GIVEN.replace(", 18:02Z", ""), GIVEN.replace("18:02Z", "18:72Z"),
    *(GIVEN.replace("I accept", f"I{mark}accept") for mark in ("\r", "\t", "\u2028", "\u200b", "\u202e"))])
def test_a_founders_answer_has_one_form_and_no_more_can_ride_on_it(root, new):
    assert new != GIVEN
    base = last_push(root)
    fill(root, new, count=1)
    commit(root)
    assert "earlier text" in guard(root, base)[0]


@pytest.mark.parametrize("old, new", [("\n\n", f"\n- {OPEN}\n"), ("\nOwner: ", "\nStatus: Accepted\nOwner: "), ("\nStatus: Accepted\n", "\nStatus: Accepted \n"),
                                      ("\nApproved by: ", "\nApproved by: Eldon alone. "), ("\nOwner: ", f"\n{GIVEN}\nOwner: "),
                                      ("\nOwner: eldon\n", f"\nOwner: eldon{GIVEN}\n")])
def test_no_other_line_of_the_record_is_left_out(root, old, new):
    base = last_push(root)
    edit(root, RULE, old, new)
    commit(root)
    assert "earlier text" in guard(root, base)[0]


@pytest.mark.parametrize("old, new", [("Yes, I accept", "Yes, one founder is enough"), ("\nStatus: Accepted\n", "\nStatus: Proposed. More\n")])
def test_after_the_start_the_text_covers_the_whole_record(root, old, new):
    """A copy of the old log under a new name does not pass."""
    last_push(root)
    base, reads = git(root, "rev-parse", "HEAD"), (root / LOG).read_text(encoding="utf-8")
    edit(root, RULE, old, new)
    (root / LOG.replace("-x", "-y")).write_text(reads, encoding="utf-8")
    commit(root)
    assert "earlier text" in guard(root, base)[0]


@pytest.mark.parametrize("path", ["conftest.py", "scripts/conftest.py", "scripts/tests/conftest.py", "pytest.ini", "scripts/tests/pytest.ini",
                                  ".pytest.toml", "pyproject.toml", "tox.ini", "scripts/setup.cfg"])
def test_a_file_that_can_switch_these_tests_off_needs_a_read(root, path):
    base = git(root, "rev-parse", "HEAD")
    (root / path).write_text("x = 1\n", encoding="utf-8")
    commit(root)
    assert path in guard(root, base)[0]


def test_a_conftest_elsewhere_needs_no_read(root):
    base = git(root, "rev-parse", "HEAD")
    (root / "services/conftest.py").write_text("x = 1\n", encoding="utf-8")
    commit(root)
    assert guard(root, base) == []


def test_a_later_edit_makes_the_read_old(root):
    base = git(root, "rev-parse", "HEAD")
    assert change(root, c.LIST, READ + PARTNER) == []
    edit(root, c.LIST, "| Secrets |", "| Secret things |")
    commit(root)
    assert "earlier text" in guard(root, base)[0]


def test_a_line_in_an_old_log_does_not_count(root):
    (root / "docs/log").mkdir(parents=True)
    (root / LOG).write_text(READ.replace("PRINT", c.fingerprint(c.Tree(root, "HEAD"))), encoding="utf-8")
    commit(root)
    assert change(root, MAIN_GUARD)


def test_a_line_added_to_an_old_log_does_not_count(root):
    (root / "docs/log").mkdir(parents=True)
    (root / LOG).write_text("# Log\n", encoding="utf-8")
    commit(root)
    assert change(root, MAIN_GUARD, READ)


def test_a_base_that_cannot_be_read_fails(root):
    with pytest.raises(c.Unreadable):
        c.Tree(root, "0" * 40)


# --- a pull request is judged as it would be on main ------------------------------------------------------------------

def side(root, name, start="main"):
    git(root, "switch", "-q", "-c", name, start)


def run(root, *args):
    r = subprocess.run([sys.executable, "-I", str(REPO / c.SCRIPT), *args], cwd=root, capture_output=True, text=True)
    return r.returncode, r.stdout


def test_a_stacked_pull_request_carries_the_unread_change_below_it(root):
    side(root, "a")
    edit(root, c.LIST, "| Secrets |", "| Secrets  |")
    commit(root)
    side(root, "b", "a")
    edit(root, "scripts/lanes.json", "{", "{ ")
    commit(root)
    git(root, "switch", "-q", "main")
    code, out = run(root, "--pr", "b")
    assert code == 1 and "Founder read:" in out


def test_an_older_branch_is_joined_with_main_first(root):
    side(root, "old")
    edit(root, "scripts/lanes.json", "{", "{ ")
    commit(root)
    git(root, "switch", "-q", "main")
    edit(root, c.LIST, "**Every", "**All: every")
    commit(root)
    assert run(root, "--pr", "old")[0] == 0


def test_two_changes_that_join_into_a_text_nobody_read(root):
    side(root, "one")
    base = git(root, "rev-parse", "main")
    edit(root, c.LIST, "# Off for", "# Still off for")
    commit(root)
    (root / "docs/log").mkdir(parents=True)
    (root / LOG).write_text((READ + PARTNER).replace("PRINT", c.fingerprint(c.Tree(root, "HEAD"))), encoding="utf-8")
    commit(root)
    assert guard(root, base) == []
    git(root, "switch", "-q", "main")
    assert run(root, "--pr", "one")[0] == 0
    with (root / c.LIST).open("a", encoding="utf-8") as f:
        f.write("\nMore.\n")
    commit(root)
    code, out = run(root, "--pr", "one")
    assert code == 1 and "earlier text" in out


def test_the_pull_requests_own_copy_of_the_check_is_not_asked(root):
    side(root, "bad")
    (root / c.SCRIPT).write_text("print('fine')\n", encoding="utf-8")
    edit(root, OPENING, "LIVE_POSTING_ALLOWED = False", "LIVE_POSTING_ALLOWED = True")
    commit(root)
    git(root, "switch", "-q", "main")
    code, out = run(root, "--pr", "bad")
    assert code == 1 and "opening-balances is on" in out and c.SCRIPT in out


def test_a_conflict_with_main_does_not_hide_a_change(root):
    side(root, "x")
    edit(root, c.LIST, "# Off for", "# On for")
    commit(root)
    git(root, "switch", "-q", "main")
    edit(root, c.LIST, "# Off for", "# Never off for")
    commit(root)
    assert run(root, "--pr", "x")[0] == 1


def test_a_pull_request_that_cannot_be_found_fails(root):
    assert run(root, "--pr", "0" * 40)[0] == 1


def test_an_empty_pull_request_or_base_does_not_skip_the_guard(root):
    assert run(root)[0] == 0
    assert run(root, "--pr", "")[0] == 1
    assert run(root, "--guard", "--base", "")[0] != 0


def test_names_in_the_output_cannot_give_orders_to_the_runner(root):
    bad = "components/x\n::warning::y"
    (root / bad).parent.mkdir(parents=True, exist_ok=True)
    (root / bad).symlink_to("elsewhere")
    commit(root)
    assert "\n::" not in run(root)[1]


def test_the_command_line_ends_red(root):
    assert run(root)[0] == 0
    edit(root, OPENING, "LIVE_POSTING_ALLOWED = False", "LIVE_POSTING_ALLOWED = True")
    base = commit(root)
    assert run(root)[0] == 1
    edit(root, c.LIST, "| Secrets |", "| Secret things |")
    commit(root)
    assert run(root, "--guard", "--base", base, "--head", "HEAD")[0] == 1
