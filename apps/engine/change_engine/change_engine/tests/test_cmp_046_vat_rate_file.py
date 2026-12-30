"""CMP-046 slice 3 (Q-945, ADR-0142 point 3): the one UAE VAT file and its reader.

The AE pack's ``tax.taxCodesRef`` names the file; the pack holds no rate (Q-657). The reader follows
only the allowed reference, reads strictly, and chooses the rate by the date of supply. The real
file is a draft, so it gives no rate; a test-only signed copy, written to a temporary folder and
never committed, shows what a reviewed file gives. Standard library and the reader only.
"""

from __future__ import annotations

import copy
from datetime import date, datetime, timedelta
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from change_engine.print_formats import uae_vat_account as acct
from change_engine.print_formats import uae_vat_rates as vat

REPO = Path(__file__).resolve().parents[5]
REF = vat.ALLOWED_FILES["AE"]
REAL = REPO / REF
AE_PACK = REPO / "components/compliance/country_pack/packs/ae/0.1.0/pack.json"
SUPPLY = date(2026, 12, 8)
TODAY = date(2026, 12, 24)  # the tests' clock: the reader's own clock is replaced by this day


def signed_vat_copy(root: Path, rates: list | None = None, *, verified: bool = True,
                    treatment_review: str = "reviewed") -> Path:
    """A test-only copy of the UAE VAT file under ``root``, signed by synthetic reviewers: the file
    and its treatment marked reviewed and, unless ``verified`` is false, its rates labelled
    VERIFIED-OFFICIAL (the real file says UNVERIFIED). Written to a temporary folder and never
    committed; the real file stays a draft. The reader takes it only once it is pinned (``trust``)."""
    data = json.loads(REAL.read_text(encoding="utf-8"))
    data.update(status="reviewed", review="reviewed", signoffs={
        who: {"name": f"Synthetic {who}", "ref": "TEST-ONLY", "date": "2026-12-24"}
        for who in ("accountant", "lawyer")})
    treatment = data["treatments"]["domestic_sale_standard"]
    treatment["review"] = treatment_review
    if rates is not None:
        treatment["rates"] = rates
    elif verified:
        for entry in treatment["rates"]:
            entry["evidence"] = "VERIFIED-OFFICIAL"
    path = root / REF
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def trust(case: unittest.TestCase, path: Path, signed: bool = True) -> None:
    """For the rest of ``case``: pin ``path`` (as signed unless ``signed`` is false) and set the
    reader's clock."""
    data = path.read_bytes()
    pin = (json.loads(data)["version"], hashlib.sha256(data).hexdigest(), signed)
    for patcher in (mock.patch.dict(vat.PINNED_FILES, {"AE": pin}),
                    mock.patch.object(vat, "_today", return_value=TODAY)):
        patcher.start()
        case.addCleanup(patcher.stop)


def signed_account_copy(root: Path, entries: list | None = None, **account) -> Path:
    """A test-only copy of the VAT account file, signed by a synthetic accountant and pinned for the
    reader by ``trust_account``; never committed. ``account`` changes the fields of its first
    account; ``entries``, each a change of that account, replace the list (Medium 3 on #982)."""
    data = json.loads((REPO / acct.ACCOUNT_FILE).read_text(encoding="utf-8"))
    data.update(status="reviewed", review="reviewed",
                signoffs={"accountant": {"name": "Synthetic accountant", "ref": "TEST-ONLY",
                                         "date": "2026-12-24"}})
    first = data["vat_output_accounts"][0]
    first.update(account)
    if entries is not None:
        data["vat_output_accounts"] = [{**first, **entry} for entry in entries]
    path = root / acct.ACCOUNT_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def trust_account(case: unittest.TestCase, path: Path) -> None:
    data = path.read_bytes()
    patcher = mock.patch.object(acct, "PINNED_ACCOUNT_FILE",
                                (json.loads(data)["version"], hashlib.sha256(data).hexdigest(), True))
    patcher.start()
    case.addCleanup(patcher.stop)


def use_signed_vat_copy(case: unittest.TestCase, rates: list | None = None, *,
                        account: bool = True, vat_file: bool = True) -> Path:
    """Point the readers at a signed, pinned copy of the VAT file (unpinned, so no rate, when
    ``vat_file`` is false) and, unless ``account`` is false, of the VAT account file, for the rest
    of ``case``."""
    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    path = signed_vat_copy(Path(folder.name), rates)
    if vat_file:
        trust(case, path)
    else:
        patcher = mock.patch.object(vat, "_today", return_value=TODAY)
        patcher.start()
        case.addCleanup(patcher.stop)
    if account:
        trust_account(case, signed_account_copy(Path(folder.name)))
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
        content = vat.read_vat_file(REF, "AE", [REPO], today=TODAY)  # matches its pin, and parses
        self.assertFalse(content["reviewed"])
        # Labelled UNVERIFIED until the lawyer reads the binding Arabic text.
        self.assertEqual(content["standard"], [(date(2018, 1, 1), None, Decimal("0.05"), False)])
        raw = json.loads(REAL.read_text(encoding="utf-8"))
        self.assertEqual((raw["status"], raw["review"]), ("draft", "unreviewed"))
        self.assertEqual(raw["signoffs"], {"accountant": None, "lawyer": None})
        source = raw["treatments"]["domestic_sale_standard"]["rates"][0]["source"]
        self.assertIn("Art. 3", source["rate_article"])
        self.assertIn("Art. 85", source["start_article"])
        self.assertTrue(source["url"].startswith("https://tax.gov.ae/"))
        self.assertIn("Arabic", source["note"])

    def test_the_pin_names_the_real_file(self):
        data = REAL.read_bytes()
        self.assertEqual(vat.PINNED_FILES["AE"],
                         (json.loads(data)["version"], hashlib.sha256(data).hexdigest(), False))

    def test_each_pin_says_signed_exactly_when_its_file_is_reviewed(self):
        # Medium 1 on #982: the PR that signs a file must flip its pin, or posting stays open.
        rates = vat.parse_vat_file(REAL.read_text(encoding="utf-8"), "AE", today=TODAY)
        account = acct.parse_account_file((REPO / acct.ACCOUNT_FILE).read_text(encoding="utf-8"))
        self.assertIs(vat.PINNED_FILES["AE"][2], rates["reviewed"])
        self.assertIs(acct.PINNED_ACCOUNT_FILE[2], account["reviewed"])
        self.assertIs(vat.pinned_signed(), False)

    def test_no_signature_while_the_notes_items_of_adr_0178_are_open(self):
        # Review M1 and M2 on #1111: OPEN 1 and 2 of ADR-0178. ADR-0179 (Proposed) builds both as strict
        # readings, but the accountant has not answered, so the file stays unsigned. Read raw, so a
        # changed or half-signed file still reaches this message instead of raising first.
        raw = json.loads(REAL.read_text(encoding="utf-8"))
        state = {"file status": raw.get("status"), "file review": raw.get("review"),
                 "rate pin signed": vat.PINNED_FILES["AE"][2], "pin read as signed": vat.pinned_signed()}
        self.assertEqual(state, {"file status": "draft", "file review": "unreviewed", "rate pin signed": False,
                                 "pin read as signed": False},
                         "The UAE VAT rate file may not be signed while ADR-0178 lists OPEN items for credit "
                         "and debit notes: OPEN 1, a note's VAT against its original invoice's; OPEN 2, a note's "
                         "amounts, quantities, currency and exchange rate against its original's, earlier notes "
                         "added up. ADR-0179 builds both as strict readings that wait for the accountant's answers. "
                         "Money a debit note charged cannot be given back by any credit note until the accountant "
                         "answers ADR-0179 question 5. Open question Q-1030 must be answered too: a note of a UAE "
                         "company without a TRN may carry VAT today (ADR-0183 point 7). Settle them first (the "
                         "accountant's answers, ADR-0179 accepted, and Q-1030), then remove this test in that "
                         "same PR.")

    def test_signed_as_it_stands_the_unverified_label_alone_gives_no_rate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = signed_vat_copy(Path(folder), verified=False)
            trust(self, path)
            content = vat.read_vat_file(REF, "AE", [Path(folder)])
            self.assertTrue(content["reviewed"])
            self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[Path(folder)]),
                             (None, vat.UNAVAILABLE))
            signed_vat_copy(Path(folder))  # the same, labelled VERIFIED-OFFICIAL and pinned
            trust(self, path)
            self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[Path(folder)]),
                             (Decimal("0.05"), None))

    def test_the_draft_gives_no_rate_in_any_environment(self):
        for env in ("test", "dev", "production"):
            with self.subTest(env=env), mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": env}):
                self.assertEqual(vat.standard_rate(REF, SUPPLY), (None, vat.UNAVAILABLE))


class TestTheReferenceIsAClosedList(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        trust(self, signed_vat_copy(self.root))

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
            trust(self, outside)
            linked = Path(other) / "linked"
            (linked / REF).parent.mkdir(parents=True)
            (linked / REF).symlink_to(outside)
            self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[linked]), (None, vat.UNAVAILABLE))


class TestStrictReading(unittest.TestCase):
    """Anything the reader does not know refuses the whole file."""

    def _refused(self, text: str) -> None:
        with self.assertRaises(vat.VatFileRefused):
            vat.parse_vat_file(text, "AE", today=TODAY)

    def _changed(self, change) -> str:
        data = _signed()
        change(data)
        return json.dumps(data)

    def test_the_signed_copy_is_read(self):
        content = vat.parse_vat_file(json.dumps(_signed()), "AE", today=TODAY)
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
        trust(self, signed_vat_copy(self.root, periods))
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


class TestASignOffIsCheckedNotTrusted(unittest.TestCase):
    """Fix round 1 of PR #975: a half-signed file, a future date and an unpinned change give no rate."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def _signed_text(self, change=None, **kwargs) -> str:
        path = signed_vat_copy(self.root, **kwargs)
        if change is not None:
            data = json.loads(path.read_text(encoding="utf-8"))
            change(data)
            path.write_text(json.dumps(data), encoding="utf-8")
        return path.read_text(encoding="utf-8")

    def test_a_reviewed_file_with_an_unreviewed_treatment_is_refused(self):
        text = self._signed_text(treatment_review="unreviewed")
        with self.assertRaisesRegex(vat.VatFileRefused, "the treatment is not"):
            vat.parse_vat_file(text, "AE", today=TODAY)
        trust(self, self.root / REF)
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]), (None, vat.UNAVAILABLE))
        trust(self, signed_vat_copy(self.root))  # control: fully signed
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]), (Decimal("0.05"), None))

    def test_a_signoff_or_access_date_after_today_is_refused(self):
        tomorrow = (TODAY + timedelta(days=1)).isoformat()
        source = ("treatments", "domestic_sale_standard", "rates")
        for where, change in (
                ("signoffs.lawyer.date", lambda d: d["signoffs"]["lawyer"].update(date=tomorrow)),
                ("signoffs.accountant.date",
                 lambda d: d["signoffs"]["accountant"].update(date=tomorrow)),
                ("source.accessed", lambda d: d[source[0]][source[1]][source[2]][0]["source"]
                 .update(accessed=tomorrow))):
            with self.subTest(where=where):
                text = self._signed_text(change)
                with self.assertRaisesRegex(vat.VatFileRefused, "after today"):
                    vat.parse_vat_file(text, "AE", today=TODAY)
                # The same file is read once that day has come; the clock is the reader's own.
                self.assertTrue(vat.parse_vat_file(text, "AE", today=TODAY + timedelta(days=1))
                                ["reviewed"])
                trust(self, self.root / REF)
                self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]),
                                 (None, vat.UNAVAILABLE))
        self.assertTrue(vat.parse_vat_file(self._signed_text(), "AE", today=TODAY)["reviewed"])

    def test_a_file_changed_without_its_pin_is_refused(self):
        path = signed_vat_copy(self.root)
        trust(self, path)
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]), (Decimal("0.05"), None))
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")  # one byte
        with self.assertRaisesRegex(vat.VatFileRefused, "not the pinned file"):
            vat.read_vat_file(REF, "AE", [self.root])
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]), (None, vat.UNAVAILABLE))

    def test_a_version_other_than_the_pinned_one_is_refused(self):
        path = signed_vat_copy(self.root)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["version"] = "0.1.1"
        path.write_text(json.dumps(data), encoding="utf-8")
        trust(self, path)
        with mock.patch.dict(vat.PINNED_FILES, {"AE": ("0.1.0", vat.PINNED_FILES["AE"][1])}):
            with self.assertRaisesRegex(vat.VatFileRefused, "not the pinned version"):
                vat.read_vat_file(REF, "AE", [self.root])
        with mock.patch.dict(vat.PINNED_FILES, clear=True):
            self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]),
                             (None, vat.UNAVAILABLE))

    def test_the_reader_refuses_a_pinned_file_it_cannot_read(self):
        # #975 item 5: each refusal with its bytes pinned, so the hash check is not what refuses.
        path = self.root / REF
        path.parent.mkdir(parents=True, exist_ok=True)
        for data, words in ((b" " * (64 * 1024 + 1), "too large"), (b'{"status": "\xff"}', "not UTF-8"),
                            (b"[" * 30000 + b"]" * 30000, "not readable JSON")):
            path.write_bytes(data)
            with self.subTest(words=words), mock.patch.dict(
                    vat.PINNED_FILES, {"AE": ("0.1.0", hashlib.sha256(data).hexdigest(), True)}):
                with self.assertRaisesRegex(vat.VatFileRefused, words):
                    vat.read_vat_file(REF, "AE", [self.root], today=TODAY)
        trust(self, signed_vat_copy(self.root))
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("not allowed")):
            self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]), (None, vat.UNAVAILABLE))

    def test_the_pin_does_not_make_the_draft_usable(self):
        content = vat.read_vat_file(REF, "AE", [REPO], today=TODAY)
        self.assertFalse(content["reviewed"])
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[REPO]), (None, vat.UNAVAILABLE))

    def test_a_signed_file_whose_pin_says_unsigned_gives_no_rate(self):
        # Eldon's item 1 on #1027: otherwise posting would open again once the file breaks.
        path = signed_vat_copy(self.root)
        trust(self, path)
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]), (Decimal("0.05"), None))
        trust(self, path, signed=False)
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]), (None, vat.UNAVAILABLE))
        self.assertTrue(vat.read_vat_file(REF, "AE", [self.root], today=TODAY)["reviewed"])

    def test_a_date_of_supply_that_is_not_a_date_gives_the_code(self):
        trust(self, signed_vat_copy(self.root))
        self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]), (Decimal("0.05"), None))
        for supply in (datetime(2026, 12, 8, 10, 0), "2026-12-08", None, 20261208):
            with self.subTest(supply=supply):
                self.assertEqual(vat.standard_rate(REF, supply, roots=[self.root]),
                                 (None, vat.UNAVAILABLE))


    def test_a_draft_labelled_verified_official_gives_no_rate(self):
        # #975 fix-check, Medium: the draft must be refused by its status, not only by its label.
        for signed in (False, True):
            data = json.loads(REAL.read_text(encoding="utf-8"))
            data["treatments"]["domestic_sale_standard"]["rates"][0]["evidence"] = "VERIFIED-OFFICIAL"
            if signed:
                data["signoffs"] = {who: {"name": "Synthetic", "ref": "TEST-ONLY", "date": "2026-12-24"}
                                    for who in ("accountant", "lawyer")}
            path = self.root / REF
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data), encoding="utf-8")
            trust(self, path)
            with self.subTest(signed=signed):
                self.assertFalse(vat.read_vat_file(REF, "AE", [self.root], today=TODAY)["reviewed"])
                self.assertEqual(vat.standard_rate(REF, SUPPLY, roots=[self.root]),
                                 (None, vat.UNAVAILABLE))


class TestTheVatAccountFile(unittest.TestCase):
    """The accountant names the VAT output account in a small file, signed and pinned ("R. A")."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        patcher = mock.patch.object(vat, "_today", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_real_file_is_a_pinned_draft_that_names_no_account(self):
        data = (REPO / acct.ACCOUNT_FILE).read_bytes()
        self.assertEqual(acct.PINNED_ACCOUNT_FILE[1], hashlib.sha256(data).hexdigest())
        content = acct.parse_account_file(data.decode("utf-8"))
        self.assertFalse(content["reviewed"])
        self.assertIn("UNVERIFIED", json.loads(data)["vat_output_accounts"][0]["note"])
        self.assertIsNone(acct.signed_accounts([REPO]))

    def test_the_vat_file_is_not_reviewed_before_the_account_file(self):
        # The partner's answer ("R. A"): the account is named before the VAT file is signed.
        vat_file = vat.parse_vat_file(REAL.read_text(encoding="utf-8"), "AE", today=TODAY)
        account = acct.parse_account_file((REPO / acct.ACCOUNT_FILE).read_text(encoding="utf-8"))
        self.assertTrue(account["reviewed"] or not vat_file["reviewed"])

    def test_a_signed_pinned_copy_names_the_account(self):
        trust_account(self, signed_account_copy(self.root))
        self.assertEqual(acct.signed_accounts([self.root]),
                         [{"from": date(2018, 1, 1), "number": "2210", "type": "Tax", "root": "Liability"}])

    def test_unsigned_unpinned_or_unreadable_names_no_account(self):
        path = signed_account_copy(self.root)
        self.assertIsNone(acct.signed_accounts([self.root]))  # not pinned
        for change in ({"status": "draft"}, {"review": "unreviewed"}, {"signoffs": {"accountant": None}},
                       {"signoffs": {"accountant": {"name": "A", "ref": "B", "date": "2026-12-25"}}},
                       {"country": "SA"}, {"extra": 1}):
            data = json.loads(signed_account_copy(self.root).read_text(encoding="utf-8"))
            data.update(change)  # one change at a time, on a fresh signed copy
            path.write_text(json.dumps(data), encoding="utf-8")
            trust_account(self, path)
            with self.subTest(change=change):
                self.assertIsNone(acct.signed_accounts([self.root]))
        for account in ({"account_number": 2210}, {"account_number": "Output VAT"},
                        {"account_type": ""}, {"note": None}):
            trust_account(self, signed_account_copy(self.root, **account))
            with self.subTest(account=account):
                self.assertIsNone(acct.signed_accounts([self.root]))
        trust_account(self, signed_account_copy(self.root, account_number="\u0662\u0662\u0661\u0660"))
        self.assertIsNone(acct.signed_accounts([self.root]))  # Arabic-Indic digits: not a number here
        path = signed_account_copy(self.root)
        path.write_bytes(b'{"status": "reviewed", "status": "draft"}')
        with mock.patch.object(acct, "PINNED_ACCOUNT_FILE",
                               ("0.2.0", hashlib.sha256(path.read_bytes()).hexdigest(), True)):
            self.assertIsNone(acct.signed_accounts([self.root]))

    def test_a_pinned_file_that_is_too_large_of_another_version_or_unsigned_in_the_pin(self):
        # Eldon's items 2 and 6 on #982 (uae_vat_account.py, the size and the version and signed test).
        path = signed_account_copy(self.root)
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(data) + " " * (16 * 1024), encoding="utf-8")
        trust_account(self, path)
        self.assertIsNone(acct.signed_accounts([self.root]))  # pinned, but too large
        path = signed_account_copy(self.root)
        trust_account(self, path)
        pin = acct.PINNED_ACCOUNT_FILE
        self.assertIsNotNone(acct.signed_accounts([self.root]))
        # Only the exact value True says signed (review F8 on the own-account slice), never another truthy one.
        for other in (("0.2.1", pin[1], True), (pin[0], pin[1], False), pin[:2], (pin[0], pin[1], 1),
                      (pin[0], pin[1], "signed")):
            with self.subTest(pin=other), mock.patch.object(acct, "PINNED_ACCOUNT_FILE", other):
                self.assertIsNone(acct.signed_accounts([self.root]))
        for value in (1, "signed", "True"):
            with self.subTest(rate_pin=value), mock.patch.dict(vat.PINNED_FILES, {"AE": vat.PINNED_FILES["AE"][:2] + (value,)}):
                self.assertIs(vat.pinned_signed(), False)

    def test_a_draft_under_a_pin_that_says_signed_names_no_account(self):
        # Eldon's item 7 on #1027 (uae_vat_account.py, the reviewed test): the pin alone is not enough.
        pin = acct.PINNED_ACCOUNT_FILE
        with mock.patch.object(acct, "PINNED_ACCOUNT_FILE", (pin[0], pin[1], True)):
            self.assertIsNone(acct.signed_accounts([REPO]))

    def test_a_signed_pinned_file_outside_the_folder_names_no_account(self):
        # The folder guard: a link to a signed, pinned copy elsewhere is not read.
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        trust_account(self, signed_account_copy(Path(outside.name)))
        link = self.root / acct.ACCOUNT_FILE
        link.parent.mkdir(parents=True)
        link.symlink_to(Path(outside.name) / acct.ACCOUNT_FILE)
        self.assertIsNotNone(acct.signed_accounts([Path(outside.name)]))  # the copy itself is good
        self.assertIsNone(acct.signed_accounts([self.root]))


class TestTheCompanysAccount(unittest.TestCase):
    """The company's account is found by the named number, type and root type, inside the company."""

    NAMED = {"number": "2210", "type": "Tax", "root": "Liability"}
    ROW = {"name": "2210 - Output VAT - SC", "company": "Synthetic Co", "account_number": "2210",
           "account_type": "Tax", "root_type": "Liability", "is_group": 0}

    def _site(self, rows):
        sent = []

        def get_all(doctype, filters=None, fields=None):
            sent.append(filters)
            if isinstance(rows, Exception):
                raise rows
            return rows
        return mock.Mock(db=mock.Mock(get_all=get_all)), sent

    def test_a_disabled_account_is_still_the_account_so_old_invoices_reprint(self):
        site, sent = self._site([{**self.ROW, "disabled": 1}])
        self.assertEqual(acct.company_account(site, "Synthetic Co", self.NAMED), self.ROW["name"])
        self.assertEqual(sent, [{"company": "Synthetic Co", "account_number": "2210"}])

    def test_arabic_indic_digits_or_a_failed_read_give_no_account(self):
        site, _ = self._site([{**self.ROW, "account_number": "\u0662\u0662\u0661\u0660"}])
        self.assertIsNone(acct.company_account(site, "Synthetic Co", self.NAMED))
        site, sent = self._site(RuntimeError("the database is gone"))
        self.assertIsNone(acct.company_account(site, "Synthetic Co", self.NAMED))
        self.assertEqual(len(sent), 1)  # it was read, and the failure refuses


if __name__ == "__main__":
    unittest.main()
