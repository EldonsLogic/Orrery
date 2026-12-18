"""ERP-040: the doc copies of the engine pins equal infra/dev/docker/engine-pins.json.

Each check reads one named row of one doc (an anchor that starts the line) and compares only what
that row says about frappe, erpnext, hrms and the base image. History sentences elsewhere in the
same files (older versions named as dated reads) are never looked at. A missing anchor fails
closed, so deleting a row cannot make the guard pass.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PINS = json.loads((ROOT / "infra/dev/docker/engine-pins.json").read_text(encoding="utf-8"))["x-pins"]
APPS = PINS["apps"]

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
    expect(set(re.findall(r"frappe/erpnext@(sha256:[0-9a-f]{64})", cell(base, 1))), PINS["base_image"].split("@", 1)[1], "base image row", w)
    frappe = cell(row(text, "| Frappe Framework |", w), 1)
    expect(versions(frappe), APPS["frappe"]["version"], "Frappe row", w)
    expect(set(SHA40.findall(frappe)) or {APPS["frappe"]["commit"]}, APPS["frappe"]["commit"], "Frappe row commit", w)
    erpnext = cell(row(text, "| ERPNext |", w), 1)
    expect(versions(erpnext), APPS["erpnext"]["version"], "ERPNext row", w)
    expect(set(SHA40.findall(erpnext)) or {APPS["erpnext"]["commit"]}, APPS["erpnext"]["commit"], "ERPNext row commit", w)
    hrms = cell(row(text, "| Frappe HRMS |", w), 1)
    expect(versions(hrms), APPS["hrms"]["version"], "HRMS row", w)
    expect(set(SHA40.findall(hrms)), APPS["hrms"]["commit"], "HRMS row commit", w)
    bands = row(text, "- **What the pinned engine supports:**", w)
    expect(set(re.findall(r"Frappe `(\d+\.\d+\.\d+)`", bands)), APPS["frappe"]["version"], "install-check bullet", w)
    if "Proposed (`Q-26`)" in text:
        raise AssertionError(f"{w}: still calls the pin manifest proposed")


def check_readme(text):
    w = README
    for anchor, key in (("- Frappe Framework:", "frappe"), ("- ERPNext:", "erpnext"), ("- Frappe HRMS:", "hrms")):
        line = row(text, anchor, w)
        expect(versions(line), APPS[key]["version"], f"{key} line", w)
        if key != "hrms":  # a commit named on the frappe or erpnext line must be the pinned one
            expect(set(SHA40.findall(line)) or {APPS[key]["commit"]}, APPS[key]["commit"], f"{key} line commit", w)
        else:
            expect(set(SHA40.findall(line)), APPS[key]["commit"], "hrms line commit", w)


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
        digest = PINS["base_image"].split("@sha256:", 1)[1]
        with self.assertRaises(AssertionError):
            check_policy(self.read(POLICY).replace(digest, "0" * 64))

    def test_stale_hrms_commit_is_flagged(self):
        with self.assertRaises(AssertionError):
            check_policy(self.read(POLICY).replace(APPS["hrms"]["commit"], "1" * 40))


if __name__ == "__main__":
    unittest.main()
