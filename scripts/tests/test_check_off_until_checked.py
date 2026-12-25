"""Tests of the list and the check of ADR-0164. Each test takes a small copy of the real files, breaks one thing and
expects the check to say so. A change to this file needs a founder's own read (ADR-0164 point 6)."""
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
EXPERT, ACCOUNTANT = "outside security expert", "qualified accountant"


def git(root, *args):
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def commit(root, message="x"):
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "--no-verify", "-m", message)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def root(tmp_path):
    files = {c.LIST, c.SCRIPT, SELF, c.CI, c.MAIN_GUARD, "scripts/lanes.json", KEYS, OPENING, VAT_REPORT,
             *(path for path, _ in c.LOCKS)}
    files |= {p.relative_to(REPO).as_posix() for n in ("pack.json", "manifest.json")
              for p in (REPO / "components").rglob(n) if "tests" not in p.parts}
    for f in files:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / f, tmp_path / f)
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path)
    return tmp_path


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
    lines = {"Part": part, "Checked by": "Example Security Ltd", "Role": EXPERT, "Date": "2026-12-20",
             "What was checked": "the whole part", "Commit": git(root, "rev-parse", "HEAD"), "Result": "passed",
             "Switches": "none"} | changes
    founders = lines.pop("founders", ("eldon", "partner"))
    text = "# Outside check\n\n" + "".join(f"- {k}: {v}\n" for k, v in lines.items() if v is not None)
    text += "".join(f"- Founder yes: {f} (chat, 2026-12-21)\n" for f in founders)
    name = f"outside-check-{c.slug(part)}-{number}.md"
    (root / c.RECORDS / name).write_text(text, encoding="utf-8")
    rows = (root / c.LIST).read_text(encoding="utf-8").splitlines()
    i = next(i for i, r in enumerate(rows) if r.startswith(f"| {part} |"))
    cells = rows[i].split("|")
    cells[5] = f" [{name}]({name}) " if cells[5].strip() == "none" else f"{cells[5].rstrip()}, [{name}]({name}) "
    rows[i] = "|".join(cells)
    (root / c.LIST).write_text("\n".join(rows) + "\n", encoding="utf-8")


def says(root, *words):
    found = c.problems(root)
    assert any(all(w in p for w in words) for p in found), found


# --- the repository and the list --------------------------------------------------------------------------------------

def test_the_repository_as_it_stands_passes():
    assert c.problems(REPO) == []


def test_the_small_copy_passes(root):
    assert c.problems(root) == []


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
    'LIVE_POSTING_ALLOWED = False\nglobals()["LIVE_POSTING_ALLOWED"] = True',
])
def test_opening_balances_must_be_one_plain_false(root, new):
    edit(root, OPENING, "LIVE_POSTING_ALLOWED = False", new)
    says(root, "opening-balances", "is on")


@pytest.mark.parametrize("line", ["live_store.LIVE_POSTING_ALLOWED = True",
                                  'setattr(live_store, "LIVE_POSTING_ALLOWED", True)'])
def test_opening_balances_switched_on_from_another_file(root, line):
    (root / "apps/engine/other.py").write_text(line + "\n", encoding="utf-8")
    says(root, "opening-balances", "is on")


def test_opening_balances_switched_on_in_a_test_does_not_count(root):
    (root / "apps/engine/tests").mkdir()
    (root / "apps/engine/tests/test_x.py").write_text("live.LIVE_POSTING_ALLOWED = True\n", encoding="utf-8")
    assert c.problems(root) == []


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


def test_a_component_away_from_money_may_be_certified(root):
    set_json(root, "components/core/trading_ar/manifest.json", "certified", "certification", "level")
    assert c.problems(root) == []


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
    (root / path).write_text(text[:start] + text[start:].replace('"certified"', '"certified", "tested"')
                             if name == "PRODUCTION_STATUSES" else
                             text[:start] + text[start:].replace('"production": (', '"production": ("tested", ', 1),
                             encoding="utf-8")
    says(root, path, name, "lets more through")


# --- a switch that is on, with checks on record -----------------------------------------------------------------------

def check_all_without_switch(root):
    for part in ("Sign-in", "Separation of customers", "Secrets"):
        claim(root, part)


def test_a_switch_may_be_on_once_everything_is_on_record(root):
    check_all_without_switch(root)
    for n, role in enumerate((EXPERT, ACCOUNTANT), 1):
        claim(root, "Tax", n, Role=role, Switches="`country-pack:eg/0.1.0`")
    set_json(root, PACK, "certified", "status")
    assert c.problems(root) == []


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
    assert c.problems(root) == []


@pytest.mark.parametrize("field", ["Part", "Checked by", "Role", "Date", "What was checked", "Commit", "Result",
                                   "Switches"])
def test_a_record_needs_every_line(root, field):
    claim(root, "Sign-in", **{field: None})
    says(root, "outside-check-sign-in-1.md", field)


@pytest.mark.parametrize("field, value", [
    ("Part", "Secrets"), ("Role", "founder"), ("Role", ACCOUNTANT), ("Date", "soon"), ("Date", "2199-01-01"),
    ("Commit", "abc1234"), ("Commit", "0" * 40), ("Result", "passed, two points open"),
    ("Checked by", "Eldon"), ("Checked by", "sayegh9"), ("Checked by", "Claude Opus 5.6"), ("Checked by", "<name>"),
])
def test_a_record_with_a_wrong_line_fails(root, field, value):
    claim(root, "Sign-in", **{field: value})
    says(root, "outside-check-sign-in-1.md", field)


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

@pytest.mark.parametrize("path, text", [
    (c.CI, "python3 scripts/check_off_until_checked.py\n"), (c.CI, "--guard --base"),
    (c.MAIN_GUARD, "python3 scripts/check_off_until_checked.py\n")])
def test_the_check_runs_in_ci_and_after_every_merge(root, path, text):
    edit(root, path, text, "true\n")
    says(root, path, "no longer runs")


@pytest.mark.parametrize("path", [c.CI, c.MAIN_GUARD])
def test_a_change_that_takes_the_check_out_of_a_workflow_fails(root, path):
    base = git(root, "rev-parse", "HEAD")
    edit(root, path, "python3 scripts/check_off_until_checked.py\n", "true\n")
    commit(root)
    assert "no longer runs" in c.guard(root, base, "HEAD")[0]


def test_a_branch_older_than_the_check_is_not_blamed(root):
    edit(root, c.CI, "python3 scripts/check_off_until_checked.py\n", "true\n")
    base = commit(root)
    edit(root, "scripts/lanes.json", "{", "{ ")
    commit(root)
    assert c.guard(root, base, "HEAD") == []


# --- a change needs a founder's own read ------------------------------------------------------------------------------

LOG = "docs/log/2026-12-26-eldon-x.md"


def change(root, path, log=None):
    base = git(root, "rev-parse", "HEAD")
    with (root / path).open("a", encoding="utf-8") as f:
        f.write("\n")
    if log is not None:
        commit(root)
        (root / "docs/log").mkdir(parents=True, exist_ok=True)
        (root / LOG).write_text(log.replace("PRINT", c.fingerprint(root, "HEAD")), encoding="utf-8")
    commit(root)
    return c.guard(root, base, "HEAD")


READ = "# Log\n\nFounder read: eldon (chat with the coordinator, 2026-12-26, text PRINT)\n"


@pytest.mark.parametrize("path", [c.LIST, c.SCRIPT, SELF, f"{c.RECORDS}/outside-check-tax-1.md"])
def test_a_change_without_a_founders_read_fails(root, path):
    assert "Founder read:" in change(root, path)[0]


def test_removing_the_list_needs_a_read(root):
    base = git(root, "rev-parse", "HEAD")
    git(root, "rm", "-q", c.LIST)
    commit(root)
    assert c.guard(root, base, "HEAD")


def test_moving_the_test_away_needs_a_read(root):
    base = git(root, "rev-parse", "HEAD")
    git(root, "mv", SELF, "scripts/tests/other.py")
    commit(root)
    assert c.guard(root, base, "HEAD")


def test_another_change_needs_no_read(root):
    assert change(root, "scripts/lanes.json") == []


@pytest.mark.parametrize("log", [READ, READ.replace("eldon (", "partner ("), READ.replace("Founder", "- Founder")])
def test_a_change_with_a_founders_read_passes(root, log):
    assert change(root, c.LIST, log) == []


@pytest.mark.parametrize("log", [
    "# Log\n\nFounder read: <eldon|partner> (where and when, text PRINT)\n",
    READ.replace("eldon (", "claude ("),
    READ.replace("2026-12-26, ", ""),
    READ.replace("chat with the coordinator, ", ""),
    READ.replace(", text PRINT", ""),
    READ.replace("PRINT", "0123456789ab"),
    READ.replace("Founder read: eldon (", "Founder read: eldon (open, "),
    "# Log\n\n```\n" + READ + "```\n",
    "# Log\n\n<!--\n" + READ + "-->\n",
])
def test_a_line_that_is_no_founders_read_fails(root, log):
    assert change(root, c.LIST, log)


def test_a_later_edit_makes_the_read_old(root):
    base = git(root, "rev-parse", "HEAD")
    assert change(root, c.LIST, READ) == []
    edit(root, c.LIST, "| Secrets |", "| Secret things |")
    commit(root)
    assert "earlier text" in c.guard(root, base, "HEAD")[0]


def test_a_line_in_an_old_log_does_not_count(root):
    (root / "docs/log").mkdir(parents=True)
    (root / LOG).write_text(READ.replace("PRINT", c.fingerprint(root, "HEAD")), encoding="utf-8")
    commit(root)
    assert change(root, c.LIST)


def test_a_line_added_to_an_old_log_does_not_count(root):
    (root / "docs/log").mkdir(parents=True)
    (root / LOG).write_text("# Log\n", encoding="utf-8")
    commit(root)
    assert change(root, c.LIST, READ)


def test_a_base_that_cannot_be_read_fails(root):
    assert c.guard(root, "0" * 40, "HEAD")


def test_the_command_line_ends_red(root):
    run = [sys.executable, str(REPO / c.SCRIPT)]
    assert subprocess.run(run, cwd=root, capture_output=True).returncode == 0
    edit(root, OPENING, "LIVE_POSTING_ALLOWED = False", "LIVE_POSTING_ALLOWED = True")
    base = commit(root)
    assert subprocess.run(run, cwd=root, capture_output=True).returncode == 1
    edit(root, c.LIST, "| Secrets |", "| Secret things |")
    commit(root)
    guard = [*run, "--guard", "--base", base, "--head", "HEAD"]
    assert subprocess.run(guard, cwd=root, capture_output=True).returncode == 1
