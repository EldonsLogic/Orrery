"""INF-006: the Q-27 thresholds and the waiver file, against small Grype-shaped reports."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_image_vulnerabilities as civ  # noqa: E402

TODAY = date(2030, 6, 15)


def match(severity, vid="CVE-1", package="libx", exploited=False, related_exploited=False):
    vulnerability = {"id": vid, "severity": severity, "fix": {"versions": ["2.0"]}}
    if exploited:
        vulnerability["knownExploited"] = [{"cve": vid}]
    found = {"vulnerability": vulnerability, "artifact": {"name": package, "version": "1.0"}}
    if related_exploited:
        found["relatedVulnerabilities"] = [{"id": "CVE-9", "knownExploited": [{"cve": "CVE-9"}]}]
    return found


def report(*matches, ignored=None):
    data = {
        "matches": list(matches),
        "source": {"type": "image"},
        "distro": {"name": "debian"},
        "descriptor": {"name": "grype", "db": {"providers": {"kev": {}, "debian": {}}}},
    }
    if ignored:
        data["ignoredMatches"] = ignored
    return data


def waiver(**changes):
    data = {"vulnerability": "CVE-1", "package": "libx", "reason": "not reachable",
            "waived_by": "partner", "reviewed_by": "eldon", "granted": "2030-06-01", "expires": "2030-07-01"}
    data.update(changes)
    return data


class CheckImageVulnerabilities(unittest.TestCase):
    def run_check(self, report_data, waivers=(), gate=None, waiver_text=None, report_text=None):
        with tempfile.TemporaryDirectory() as folder:
            report_file = Path(folder, "report.json")
            waiver_file = Path(folder, "waivers.json")
            report_file.write_text(report_text if report_text is not None else json.dumps(report_data))
            waiver_file.write_text(waiver_text if waiver_text is not None else json.dumps({"waivers": list(waivers)}))
            argv = ["--report", str(report_file), "--waivers", str(waiver_file)]
            if gate:
                argv += ["--gate", gate]
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = civ.main(argv, today=TODAY)
        return code, out.getvalue()

    def codes(self, *matches, **kwargs):
        """Exit codes for the deploy gate and the promotion gate."""
        return tuple(self.run_check(report(*matches), gate=g, **kwargs)[0] for g in ("deploy", "promotion"))

    def test_thresholds(self):
        self.assertEqual(self.codes(match("Critical")), (1, 1))
        self.assertEqual(self.codes(match("High")), (0, 1))
        for severity in ("Medium", "Low", "Negligible", "Unknown"):
            self.assertEqual(self.codes(match(severity)), (0, 0), severity)
        self.assertEqual(self.codes(), (0, 0))

    def test_known_exploited_blocks_deploys_at_any_severity(self):
        self.assertEqual(self.codes(match("Low", exploited=True)), (1, 1))
        self.assertEqual(self.codes(match("Medium", related_exploited=True)), (1, 1))

    def test_the_highest_rating_of_any_source_counts(self):
        def rated(own, related):
            found = match(own)
            found["relatedVulnerabilities"] = [{"id": "CVE-1", "severity": related}]
            return found

        self.assertEqual(self.codes(rated("Negligible", "Critical")), (1, 1))
        self.assertEqual(self.codes(rated("Medium", "High")), (0, 1))
        self.assertEqual(self.codes(rated("Critical", "Low")), (1, 1))
        self.assertEqual(self.codes(rated("Low", "CRITICAL")), (2, 2))

    def test_default_gate_is_promotion(self):
        code, out = self.run_check(report(match("High")))
        self.assertEqual(code, 1)
        self.assertIn("CVE-1 libx 1.0 High; fixed in: 2.0", out)
        self.assertIn("Gate 'promotion': BLOCKED", out)

    def test_findings_the_scanner_ignored_still_count(self):
        self.assertEqual(self.run_check(report(ignored=[match("Critical")]))[0], 1)

    def test_waiver_excuses_only_its_vulnerability_and_package(self):
        self.assertEqual(self.codes(match("Critical"), waivers=[waiver()]), (0, 0))
        self.assertEqual(self.codes(match("Low", exploited=True), waivers=[waiver()]), (0, 0))
        self.assertEqual(self.codes(match("Critical", package="liby"), waivers=[waiver()]), (1, 1))
        self.assertEqual(self.codes(match("Critical", vid="CVE-2"), waivers=[waiver()]), (1, 1))

    def test_unused_waiver_is_reported(self):
        code, out = self.run_check(report(), [waiver()])
        self.assertEqual(code, 0)
        self.assertIn("matches nothing", out)

    def test_waiver_is_valid_on_its_expiry_day_and_not_after(self):
        self.assertEqual(self.run_check(report(match("Critical")), [waiver(expires="2030-06-15")])[0], 0)
        code, out = self.run_check(report(match("Critical")), [waiver(expires="2030-06-14")])
        self.assertEqual(code, 2)
        self.assertIn("expired", out)

    def test_expired_waiver_fails_even_when_nothing_matches_it(self):
        self.assertEqual(self.run_check(report(), [waiver(granted="2029-12-01", expires="2030-01-01")])[0], 2)

    def test_waiver_needs_a_real_granted_day_that_is_not_after_today(self):
        missing = waiver()
        del missing["granted"]
        cases = [
            (missing, "needs exactly the fields"),
            (waiver(granted=""), "every field must be non-empty text"),
            (waiver(granted="today"), "granted must be a real date"),
            (waiver(granted="20300601"), "granted must be a real date"),
            (waiver(granted="2030-02-30"), "granted must be a real date"),
            (waiver(granted="2030-06-16"), "after today"),
        ]
        for item, message in cases:
            code, out = self.run_check(report(), [item])
            self.assertEqual(code, 2, item)
            self.assertIn(message, out)
        self.assertEqual(self.run_check(report(), [waiver(granted="2030-06-15")])[0], 0)

    def test_waiver_lasts_at_most_90_days(self):
        ninety = waiver(granted="2030-06-15", expires="2030-09-13")
        self.assertEqual(self.run_check(report(match("Critical")), [ninety])[0], 0)
        ninety_one = waiver(granted="2030-06-15", expires="2030-09-14")
        code, out = self.run_check(report(match("Critical")), [ninety_one])
        self.assertEqual(code, 2)
        self.assertIn("more than 90 days", out)

    def test_malformed_waivers_fail_closed(self):
        missing = waiver()
        del missing["expires"]
        bad = [
            missing,
            waiver(extra="x"),
            waiver(reason="  "),
            waiver(expires=None),
            waiver(expires="never"),
            waiver(expires="20300701"),
            waiver(expires="2030-02-30"),
            waiver(reviewed_by="partner"),
            waiver(reviewed_by="someone"),
            "CVE-1",
        ]
        for item in bad:
            self.assertEqual(self.run_check(report(), [item])[0], 2, item)
        self.assertEqual(self.run_check(report(), [waiver(), waiver()])[0], 2)

    def test_malformed_waiver_file_fails_closed(self):
        twice = json.dumps({"waivers": [waiver()]}).replace('"expires"', '"expires": "2000-01-01", "expires"')
        for text in ("", "not json", "[]", "{}", '{"waivers": {}}', '{"waivers": [], "more": 1}', twice):
            self.assertEqual(self.run_check(report(), waiver_text=text)[0], 2, text)

    def test_missing_waiver_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            report_file = Path(folder, "report.json")
            report_file.write_text(json.dumps(report()))
            with contextlib.redirect_stdout(io.StringIO()):
                code = civ.main(["--report", str(report_file), "--waivers", str(Path(folder, "none.json"))])
        self.assertEqual(code, 2)

    def test_missing_report_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            waiver_file = Path(folder, "waivers.json")
            waiver_file.write_text('{"waivers": []}')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = civ.main(["--report", str(Path(folder, "none.json")), "--waivers", str(waiver_file)])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", out.getvalue())

    def test_report_text_cannot_start_a_workflow_command(self):
        hostile = match("Critical", vid="::error::one", package="libx\r\n::warning::two\x1b##[error]three")
        code, out = self.run_check(report(hostile))
        self.assertEqual(code, 1)
        self.assertIn("  - ::error::one libx??::warning::two?##?error]three 1.0 Critical", out)
        for text in out.splitlines():
            self.assertFalse(text.lstrip().startswith("::"), text)
        code, out = self.run_check(report(match("CRITICAL", vid="CVE-1\r\n::error::x##[error]y")))
        self.assertEqual(code, 2)
        self.assertEqual(out.splitlines(), ["ERROR: unknown severity 'CRITICAL' on CVE-1??::error::x##?error]y"])

    def test_unusable_reports_fail_closed(self):
        def changed(key, value):
            data = report()
            data[key] = value
            return data

        no_matches = report()
        del no_matches["matches"]
        bad = [
            {},
            [],
            no_matches,
            changed("matches", None),
            changed("distro", {"name": ""}),
            changed("source", {"type": "directory"}),
            changed("descriptor", {"name": "grype", "db": {"providers": {"debian": {}}}}),
            changed("descriptor", {"name": "other", "db": {"providers": {"kev": {}}}}),
            report(match("CRITICAL")),
            report({"vulnerability": {"id": "CVE-1"}}),
        ]
        for data in bad:
            self.assertEqual(self.run_check(data)[0], 2, data)
        self.assertEqual(self.run_check(None, report_text="")[0], 2)

    def test_committed_waiver_file_is_well_formed(self):
        # Each waiver is judged as of the day it was granted: shape and length only, so a waiver that expires
        # later does not fail this test.
        data = civ.load_json(ROOT / "infra" / "image-scan-waivers.json")
        self.assertEqual(set(data), {"waivers"})
        keys = []
        for item in data["waivers"]:
            keys += civ.parse_waivers({"waivers": [item]}, date.fromisoformat(item["granted"]))
        self.assertEqual(len(keys), len(set(keys)), "the same waiver is listed twice")


if __name__ == "__main__":
    unittest.main()
