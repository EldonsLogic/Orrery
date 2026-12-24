"""CMP-046 slice 3 (Q-945, ADR-0142 point 3): the one UAE VAT file and its reader.

The AE pack's ``tax.taxCodesRef`` names the file; the pack holds no rate (Q-657). The reader follows
only the allowed reference, reads strictly, and chooses the rate by the date of supply. The real
file is a draft, so it gives no rate; a test-only signed copy, written to a temporary folder and
never committed, shows what a reviewed file gives. Standard library and the reader only.
"""

from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from change_engine.print_formats import uae_vat_rates as vat

REPO = Path(__file__).resolve().parents[5]
REF = vat.ALLOWED_FILES["AE"]
REAL = REPO / REF
AE_PACK = REPO / "components/compliance/country_pack/packs/ae/0.1.0/pack.json"
SUPPLY = date(2026, 12, 8)


def signed_vat_copy(root: Path, rates: list | None = None) -> Path:
    """A test-only copy of the UAE VAT file under ``root``, signed by synthetic reviewers. It is
    written to a temporary folder and never committed; the real file stays a draft."""
    data = json.loads(REAL.read_text(encoding="utf-8"))
    data.update(status="reviewed", review="reviewed", signoffs={
        who: {"name": f"Synthetic {who}", "ref": "TEST-ONLY", "date": "2026-12-24"}
        for who in ("accountant", "lawyer")})
    if rates is not None:
        data["treatments"]["domestic_sale_standard"]["rates"] = rates
    path = root / REF
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def use_signed_vat_copy(case: unittest.TestCase, rates: list | None = None) -> Path:
    """Point the reader at a signed copy for the rest of ``case``."""
    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    path = signed_vat_copy(Path(folder.name), rates)
    patcher = mock.patch.object(vat, "search_roots", return_value=[Path(folder.name)])
    patcher.start()
    case.addCleanup(patcher.stop)
    return path


def _signed() -> dict:
    with tempfile.TemporaryDirectory() as folder:
        return json.loads(signed_vat_copy(Path(folder)).read_text(encoding="utf-8"))


def period(rate="0.05", start="2018-01-01", end=None, evidence="VERIFIED-OFFICIAL") -> dict:
    """One rate period of the signed copy, changed."""
    entry = copy.deepcopy(_signed()["treatments"]["domestic_sale_standard"]["rates"][0])
    entry.update(rate=rate, valid_from=start, valid_to=end, evidence=evidence)
    return entry


class TestTheRealFile(unittest.TestCase):
    """The shipped file: one sourced rate, a draft, and so no rate for any code."""

    def test_the_pack_names_the_file_and_holds_no_rate(self):
        pack = json.loads(AE_PACK.read_text(encoding="utf-8"))
        self.assertEqual(pack["tax"]["taxCodesRef"], REF)
        self.assertNotIn("0.05", json.dumps(pack))
        self.assertNotIn("standardVatRate", pack["tax"])

    def test_the_file_is_a_draft_with_one_sourced_rate(self):
        content = vat.parse_vat_file(REAL.read_text(encoding="utf-8"), "AE")
        self.assertFalse(content["reviewed"])
        self.assertEqual(content["standard"], [(date(2018, 1, 1), None, Decimal("0.05"), True)])
        raw = json.loads(REAL.read_text(encoding="utf-8"))
        self.assertEqual((raw["status"], raw["review"]), ("draft", "unreviewed"))
        self.assertEqual(raw["signoffs"], {"accountant": None, "lawyer": None})
        source = raw["treatments"]["domestic_sale_standard"]["rates"][0]["source"]
        self.assertIn("Art. 3", source["rate_article"])
        self.assertIn("Art. 85", source["start_article"])
        self.assertTrue(source["url"].startswith("https://tax.gov.ae/"))
        self.assertIn("Arabic", source["note"])

    def test_the_draft_gives_no_rate_in_any_environment(self):
        for env in ("test", "dev", "production"):
            with self.subTest(env=env), mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": env}):
                self.assertEqual(vat.standard_rate(REF, SUPPLY), (None, vat.UNAVAILABLE))


class TestTheReferenceIsAClosedList(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        signed_vat_copy(self.root)

    def test_only_the_allowed_file_of_the_country(self):
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]), (Decimal("0.05"), None))
        for ref in ("apps/engine/compliance/ksa/vat_treatments.json", f"./{REF}", f"/{REF}",
                    str(self.root / REF), f"apps/engine/compliance/uae/../uae/vat_treatments.json",
                    "pending:ae_vat_treatments", "https://example.com/vat.json", "", None, 5,
                    f"{REF} ", REF.upper()):
            with self.subTest(ref=ref):
                self.assertEqual(vat.standard_rate(ref, SUPPLY, roots=[self.root]),
                                 (None, vat.UNAVAILABLE))
        self.assertEqual(vat.standard_rate(REF, SUPPLY, country="SA", roots=[self.root]),
                         (None, vat.UNAVAILABLE))

    def test_a_missing_file_or_a_link_out_of_the_folder_is_refused(self):
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root / "none"]),
                         (None, vat.UNAVAILABLE))
        with tempfile.TemporaryDirectory() as other:
            outside = signed_vat_copy(Path(other))
            linked = Path(other) / "linked"
            (linked / REF).parent.mkdir(parents=True)
            (linked / REF).symlink_to(outside)
            self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[linked]), (None, vat.UNAVAILABLE))


class TestStrictReading(unittest.TestCase):
    """Anything the reader does not know refuses the whole file."""

    def _refused(self, text: str) -> None:
        with self.assertRaises(vat.VatFileRefused):
            vat.parse_vat_file(text, "AE")

    def _changed(self, change) -> str:
        data = _signed()
        change(data)
        return json.dumps(data)

    def test_the_signed_copy_is_read(self):
        content = vat.parse_vat_file(json.dumps(_signed()), "AE")
        self.assertTrue(content["reviewed"])

    def test_unreadable_duplicate_or_number(self):
        text = json.dumps(_signed())
        for bad in ("", "{", "[]", "null", text.replace('"status": "reviewed"',
                                                         '"status": "reviewed", "status": "reviewed"'),
                    text.replace('"0.05"', "0.05"), text.replace('"0.05"', "5"),
                    text.replace('"0.05"', "NaN"), text.replace('"2018-01-01"', "20180101")):
            with self.subTest(bad=bad[:60]):
                self._refused(bad)

    def test_unknown_missing_or_wrongly_typed_fields(self):
        rates = ("treatments", "domestic_sale_standard", "rates")

        def at(data, *path):
            for key in path:
                data = data[key]
            return data
        changes = [
            lambda d: d.update(extra="x"), lambda d: d.pop("version"),
            lambda d: d.update(country="SA"), lambda d: d.update(status="approved"),
            lambda d: d.update(version="1"), lambda d: d.update(review=True),
            lambda d: d["treatments"].update(sale_zero_rated={}),
            lambda d: d["treatments"]["domestic_sale_standard"].update(invoice_category="Z"),
            lambda d: d["treatments"]["domestic_sale_standard"].update(extra=1),
            lambda d: d["treatments"]["domestic_sale_standard"]["label"].update(ar=""),
            lambda d: d["treatments"]["domestic_sale_standard"].update(rates=[]),
            lambda d: at(d, *rates)[0].update(extra="x"),
            lambda d: at(d, *rates)[0].pop("evidence"),
            lambda d: at(d, *rates)[0].update(evidence="SECONDARY"),
            lambda d: at(d, *rates)[0]["source"].pop("url"),
            lambda d: at(d, *rates)[0]["source"].update(url="http://tax.gov.ae/x.pdf"),
            lambda d: at(d, *rates)[0]["source"].update(sha256="abc"),
            lambda d: at(d, *rates)[0]["source"].update(accessed="24/12/2026"),
            lambda d: d["signoffs"].update(lawyer={"name": "x", "ref": "y"}),
            lambda d: d["signoffs"].update(lawyer={"name": " ", "ref": "y", "date": "2026-12-24"}),
        ]
        for index, change in enumerate(changes):
            with self.subTest(change=index):
                self._refused(self._changed(change))

    def test_rates_are_fractions_above_zero_as_text(self):
        for rate in ("5", "0.00", "0", "0.05%", " 0.05", "1.00", "0.12345", "-0.05", ".05"):
            with self.subTest(rate=rate):
                self._refused(self._changed(lambda d: d["treatments"]["domestic_sale_standard"]
                                            ["rates"][0].update(rate=rate)))

    def test_dates_must_be_real_and_in_order(self):
        for start, end in (("2018-02-30", None), ("2018-1-1", None), ("2020-01-01", "2019-12-31")):
            with self.subTest(start=start, end=end):
                self._refused(self._changed(lambda d: d["treatments"]["domestic_sale_standard"]
                                            .update(rates=[period(start=start, end=end)])))

    def test_two_rates_valid_on_one_date_refuse_the_file(self):
        for periods in ([period(), period(rate="0.1", start="2030-01-01")],
                        [period(end="2029-12-31"), period(rate="0.1", start="2029-12-31")],
                        [period(start="2018-01-01", end="2020-01-01"), period(start="2019-06-01",
                                                                                end="2019-07-01")]):
            with self.subTest(periods=[(p["valid_from"], p["valid_to"]) for p in periods]):
                self._refused(self._changed(lambda d: d["treatments"]["domestic_sale_standard"]
                                            .update(rates=periods)))

    def test_reviewed_needs_both_signoffs(self):
        for who in ("accountant", "lawyer"):
            with self.subTest(who=who):
                self._refused(self._changed(lambda d: d["signoffs"].update({who: None})))
        self._refused(self._changed(lambda d: d.update(review="unreviewed")))


class TestTheRateOfTheDateOfSupply(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def _rate(self, periods, day):
        signed_vat_copy(self.root, periods)
        return vat.standard_rate(REF, day, roots=[self.root])

    def test_the_period_that_holds_the_date_decides(self):
        # Synthetic: a later change of rate leaves the rate of an earlier supply as it was.
        periods = [period(end="2029-12-31"), period(rate="0.1", start="2030-01-01")]
        self.assertEqual(self._rate(periods, date(2029, 12, 31)), (Decimal("0.05"), None))
        self.assertEqual(self._rate(periods, date(2030, 1, 1)), (Decimal("0.1"), None))
        self.assertEqual(self._rate(periods, date(2017, 12, 31)), (None, vat.NOT_IN_FORCE))
        self.assertEqual(self._rate([period(end="2026-12-07")], SUPPLY), (None, vat.NOT_IN_FORCE))

    def test_an_unverified_rate_is_not_usable(self):
        self.assertEqual(self._rate([period(evidence="UNVERIFIED")], SUPPLY),
                         (None, vat.UNAVAILABLE))


if __name__ == "__main__":
    unittest.main()
