"""ERP-040: the doc copies of the engine pins equal infra/dev/docker/engine-pins.json.

Each check reads one named row of one doc (an anchor that starts the line) and compares only what
that row says about the pin it names. In the policy table that is the base image, Frappe, ERPNext,
HRMS, change engine, MariaDB, Redis and the Python and Node runtimes. History sentences elsewhere
in the same files (older versions named as dated reads) are never looked at. A missing anchor
fails closed, so deleting a row cannot make the guard pass.

Not covered on purpose: dated URL citations (the licence register's rule 4 links, the `setup_db.py`
link and the bench-state paragraph in the policy). They record what was read on a date, and a bump
needs a fresh read, not a changed link. Rows in other files for MariaDB, Redis, Python, Node and
change engine are not read either (only the policy table copies them).
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "infra/dev/docker/engine-pins.json").read_text(encoding="utf-8"))
PINS = MANIFEST["x-pins"]
APPS = PINS["apps"]
RUNTIMES = PINS["runtimes"]
SERVICES = MANIFEST["services"]
BASE_IMAGE = SERVICES["engine"]["build"]["args"]["ENGINE_BASE_IMAGE"]
WORKFLOW = ".github/workflows/tests.yml"

NOTICE = "NOTICE.md"
REGISTER = "docs/legal/licence-register.md"
CHECKLIST = "docs/legal/checklist.md"
POLICY = "docs/architecture/engine-version-policy.md"
README = "apps/engine/README.md"

VERSION = re.compile(r"(?<![\w.])v?(\d+\.\d+\.\d+)(?![\w.])")
SHA40 = re.compile(r"\b[0-9a-f]{40}\b")


def row(text, anchor, where):
    """The single line that starts with `anchor`; fail closed when there is none or more than one."""
    hits = [ln for ln in text.splitlines() if ln.startswith(anchor)]
    if len(hits) != 1:
        raise AssertionError(f"{where}: expected exactly one line starting {anchor!r}, found {len(hits)}")
    return hits[0]


def cell(line, index):
    return [c.strip() for c in line.strip().strip("|").split("|")][index]


def versions(fragment):
    return set(VERSION.findall(fragment))


def expect(found, wanted, what, where):
    """`found` is the set of values the row names; it must be exactly {wanted}."""
    if found != {wanted}:
        raise AssertionError(f"{where}: {what} names {sorted(found) or 'nothing'}, engine-pins.json has {wanted}")


def check_notice(text):
    w = NOTICE
    expect(versions(cell(row(text, "| Frappe Framework |", w), 1)), APPS["frappe"]["version"], "Frappe row", w)
    expect(versions(cell(row(text, "| ERPNext |", w), 1)), APPS["erpnext"]["version"], "ERPNext row", w)
    expect(versions(cell(row(text, "| Frappe HRMS |", w), 1)), APPS["hrms"]["version"], "HRMS row", w)


def check_register(text):
    w = REGISTER
    expect(versions(cell(row(text, "| **Frappe Framework** |", w), 2)), APPS["frappe"]["version"], "Frappe row", w)
    expect(versions(cell(row(text, "| **ERPNext** |", w), 2)), APPS["erpnext"]["version"], "ERPNext row", w)
    expect(versions(cell(row(text, "| **Frappe HRMS** |", w), 2)), APPS["hrms"]["version"], "HRMS row", w)
    psycopg = cell(row(text, "| **psycopg2** ", w), 2)
    expect(set(re.findall(r"Frappe v(\d+\.\d+\.\d+) pins", psycopg)), APPS["frappe"]["version"], "psycopg2 pin claim", w)


def check_checklist(text):
    """Row 5 only. Row 10 is another owner's status note and is deliberately not read."""
    w = CHECKLIST
    line = row(text, "| 5 |", w)
    expect(set(re.findall(r"Frappe (\d+\.\d+\.\d+)", line)), APPS["frappe"]["version"], "row 5 Frappe", w)
    expect(set(re.findall(r"ERPNext (\d+\.\d+\.\d+)", line)), APPS["erpnext"]["version"], "row 5 ERPNext", w)


def check_policy(text):
    w = POLICY
    base = row(text, "| Engine base OCI image |", w)
    expect(set(re.findall(r"frappe/erpnext@(sha256:[0-9a-f]{64})", cell(base, 1))), BASE_IMAGE.split("@", 1)[1], "base image row", w)
    frappe = cell(row(text, "| Frappe Framework |", w), 1)
    expect(versions(frappe), APPS["frappe"]["version"], "Frappe row", w)
    expect(set(SHA40.findall(frappe)), APPS["frappe"]["commit"], "Frappe row commit", w)
    erpnext = cell(row(text, "| ERPNext |", w), 1)
    expect(versions(erpnext), APPS["erpnext"]["version"], "ERPNext row", w)
    expect(set(SHA40.findall(erpnext)), APPS["erpnext"]["commit"], "ERPNext row commit", w)
    hrms = cell(row(text, "| Frappe HRMS |", w), 1)
    expect(versions(hrms), APPS["hrms"]["version"], "HRMS row", w)
    expect(set(SHA40.findall(hrms)), APPS["hrms"]["commit"], "HRMS row commit", w)
    expect(versions(cell(row(text, "| Change engine |", w), 1)), APPS["change_engine"]["version"], "change engine row", w)
    maria = cell(row(text, "| MariaDB |", w), 1)
    expect(set(re.findall(r"`(mariadb:[^`\s]+)`", maria)), SERVICES["mariadb"]["image"], "MariaDB row", w)
    redis = cell(row(text, "| Redis (", w), 1)
    expect(set(re.findall(r"`(redis:[^`\s]+)`", redis)), SERVICES["redis"]["image"], "Redis row", w)
    runtimes = row(text, "| Python and Node runtimes |", w)
    wanted = {RUNTIMES["python"], RUNTIMES["node"]}
    if versions(cell(runtimes, 1)) != wanted:
        raise AssertionError(f"{w}: runtimes row names {sorted(versions(cell(runtimes, 1)))}, engine-pins.json has {sorted(wanted)}")
    bands = row(text, "- **What the pinned engine supports:**", w)
    expect(set(re.findall(r"Frappe `(\d+\.\d+\.\d+)`", bands)), APPS["frappe"]["version"], "install-check bullet", w)
    if "Proposed (`Q-26`)" in text:
        raise AssertionError(f"{w}: still calls the pin manifest proposed")


def check_readme(text):
    w = README
    for anchor, key in (("- Frappe Framework:", "frappe"), ("- ERPNext:", "erpnext"), ("- Frappe HRMS:", "hrms")):
        line = row(text, anchor, w)
        expect(versions(line), APPS[key]["version"], f"{key} line", w)
        expect(set(SHA40.findall(line)), APPS[key]["commit"], f"{key} line commit", w)


CHECKS = ((NOTICE, check_notice), (REGISTER, check_register), (CHECKLIST, check_checklist), (POLICY, check_policy), (README, check_readme))


class PinCopiesMatchManifest(unittest.TestCase):
    pass


def _make(path, fn):
    def test(self):
        fn((ROOT / path).read_text(encoding="utf-8"))
    return test


for _path, _fn in CHECKS:
    setattr(PinCopiesMatchManifest, "test_" + re.sub(r"\W", "_", _path), _make(_path, _fn))


class GuardFailsClosed(unittest.TestCase):
    """The checks themselves: stale text and a missing row both fail."""

    def read(self, path):
        return (ROOT / path).read_text(encoding="utf-8")

    def test_stale_frappe_version_is_flagged(self):
        for path, fn in CHECKS:
            stale = self.read(path).replace(APPS["frappe"]["version"], "15.126.0")
            with self.subTest(path), self.assertRaises(AssertionError):
                fn(stale)

    def test_stale_erpnext_version_is_flagged(self):
        for path, fn in CHECKS:
            stale = self.read(path).replace(APPS["erpnext"]["version"], "15.124.5")
            with self.subTest(path), self.assertRaises(AssertionError):
                fn(stale)

    def test_deleted_anchor_row_fails_closed(self):
        for path, fn in CHECKS:
            lines = [ln for ln in self.read(path).splitlines() if not ln.startswith(("| Frappe Framework |", "| **Frappe Framework** |", "| 5 |", "- Frappe Framework:"))]
            with self.subTest(path), self.assertRaises(AssertionError):
                fn("\n".join(lines))

    def test_history_outside_the_row_is_not_flagged(self):
        """Adding a history line changes nothing about the outcome, whether the real doc is right or wrong."""
        def outcome(text):
            try:
                check_policy(text)
            except AssertionError as err:
                return str(err)
            return None

        base = self.read(POLICY)
        history = "\nHistory: Frappe 15.126.0 and ERPNext 15.124.5 `v15.126.0` were pinned earlier.\n"
        self.assertEqual(outcome(base), outcome(base + history))

    def test_stale_base_image_digest_is_flagged(self):
        digest = BASE_IMAGE.split("@sha256:", 1)[1]
        with self.assertRaises(AssertionError):
            check_policy(self.read(POLICY).replace(digest, "0" * 64))

    def test_policy_rows_beyond_frappe_are_guarded(self):
        """Changing the value in one of these table rows alone fails the check."""
        text = self.read(POLICY)
        cases = (
            ("| Python and Node runtimes |", PINS["runtimes"]["python"], "3.11.19"),
            ("| Python and Node runtimes |", PINS["runtimes"]["node"], "22.24.1"),
            ("| Change engine |", APPS["change_engine"]["version"], "0.1.1"),
            ("| MariaDB |", SERVICES["mariadb"]["image"], "mariadb:11.4@sha256:" + "0" * 64),
            ("| Redis (", SERVICES["redis"]["image"], "redis:7.2.7-alpine@sha256:" + "0" * 64),
        )
        for anchor, value, stale in cases:
            line = row(text, anchor, POLICY)
            self.assertIn(value, line)
            with self.subTest(anchor, value=value), self.assertRaises(AssertionError):
                check_policy(text.replace(line, line.replace(value, stale, 1)))

    def test_stale_commit_is_flagged_or_dropped(self):
        text = self.read(POLICY)
        for key in ("frappe", "erpnext"):
            commit = APPS[key]["commit"]
            with self.subTest(key, how="short"), self.assertRaises(AssertionError):
                check_policy(text.replace(commit, commit[:7]))
            with self.subTest(key, how="dropped"), self.assertRaises(AssertionError):
                check_policy(text.replace(f", commit `{commit}`", ""))

    def test_readme_stale_commit_is_flagged_or_dropped(self):
        text = self.read(README)
        for key in ("frappe", "erpnext"):
            commit = APPS[key]["commit"]
            self.assertIn(commit, text)
            with self.subTest(key, how="short"), self.assertRaises(AssertionError):
                check_readme(text.replace(commit, commit[:7]))
            with self.subTest(key, how="dropped"), self.assertRaises(AssertionError):
                check_readme(text.replace(f" (commit `{commit}`", " (", 1) if f" (commit `{commit}`" in text else text.replace(commit, ""))

    def test_stale_hrms_commit_is_flagged(self):
        with self.assertRaises(AssertionError):
            check_policy(self.read(POLICY).replace(APPS["hrms"]["commit"], "1" * 40))


class GuardRunsInCi(unittest.TestCase):
    """This file runs in CI when only the manifest or only one of the checked documents changes."""

    def setUp(self):
        self.text = (ROOT / WORKFLOW).read_text(encoding="utf-8")

    def test_every_checked_document_starts_the_workflow(self):
        """Every pull request starts it. On main, the last matching pattern of a paths list wins, so each document must
        follow the exclusions."""
        self.assertRegex(self.text, r"(?m)^  pull_request:\n  push:\n", "pull_request has no filter (INF-006)")
        blocks = re.findall(r"^    paths:\n((?:      .*\n)+)", self.text, re.M)
        self.assertEqual(len(blocks), 1, "push only")
        for block in blocks:
            patterns = re.findall(r'^      - "(.+)"$', block, re.M)
            self.assertEqual(patterns[0], "**")  # the manifest: nothing below excludes infra/
            self.assertFalse([p for p in patterns if p.startswith("!infra")])
            excluded = max(patterns.index("!docs/**"), patterns.index("!**.md"))
            for path, _ in CHECKS:
                with self.subTest(path=path):
                    self.assertIn(path, patterns[excluded:])

    def test_the_guard_step_has_no_path_filter(self):
        steps = [s for s in re.split(r"^      - ", self.text, flags=re.M) if "unittest scripts/tests/test_erp_040_pin_copies.py" in s]
        self.assertEqual(len(steps), 1)
        self.assertEqual(re.findall(r"^\s+if: (.+)$", steps[0], re.M), ["${{ !cancelled() }}"])

    def test_the_workflow_mariadb_service_is_the_manifest_image(self):
        self.assertEqual(re.findall(r"^\s+image: (mariadb\S+)$", self.text, re.M), [SERVICES["mariadb"]["image"]])


if __name__ == "__main__":
    unittest.main()
