"""CMP-046 notes slice: a UAE credit or debit note gets the invoice's VAT account, VAT row and rate
checks at posting once the rate pin says signed, read on its original invoice's date of supply.

Which date counts for a note is an UNVERIFIED tax reading for the accountant and the lawyer (the
ADR on notes at posting). While the files are unsigned nothing changes, and other countries are
untouched. The facts of a note (Art. 60) and its print stay refused as before. Synthetic data only;
the signed files are test-only copies, the real files stay unsigned drafts.
"""

from __future__ import annotations

import unittest
from datetime import date

from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_vat_account as account
from change_engine.print_formats.document_labels import DOCUMENT_LABELS, UNREVIEWED_ARABIC_LABELS
from change_engine.print_formats.uae_vat_rates import UNAVAILABLE
from change_engine.tests import test_cmp_046_vat_rate_print as print_tests
from change_engine.tests.test_cmp_046_draft_warning import NEW_VAT, _two_numbers_site
from change_engine.tests.test_cmp_046_uae_tax_invoice import _ENV_PATCH, _item, _record, _vat_row
from change_engine.tests.test_cmp_046_vat_rate_file import (
    period,
    signed_account_copy,
    trust_account,
    use_signed_vat_copy,
)

SUPPLY = facts.SUPPLY_DATE_FIELD
NOTE_CODES = (facts.NOTE_ORIGINAL_MISSING, facts.NOTE_ORIGINAL_UNUSABLE, facts.NOTE_ORIGINAL_NO_SUPPLY_DATE,
              facts.NOTE_ORIGINALS_DISAGREE)
KINDS = ({"is_return": 1}, {"is_debit_note": 1}, {"is_return": 1, "is_debit_note": 1})  # the last ticks both


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _original(name="SYNTH-AE-1", **changes):
    return {"name": name, "docstatus": 1, "company": "Synthetic Co", "customer": "CUST", "is_return": 0,
            "is_debit_note": 0, SUPPLY: "2026-12-08", **changes}


def _books(engine, invoices=(), lines=None, country="United Arab Emirates", broken=False):
    """``engine`` with Sales Invoice and Sales Invoice Item records; ``broken``: every such read fails.
    ``engine.reads`` lists every record read by ``get_value``, the Company's country included."""
    held, engine.reads = {row["name"]: row for row in invoices}, []

    def get_value(doctype, name, field, as_dict=False):
        engine.reads.append((doctype, name))
        if doctype not in ("Sales Invoice", "Sales Invoice Item"):
            return country
        if broken:
            raise RuntimeError("read failed")
        row = held.get(name) if doctype == "Sales Invoice" else (lines or {}).get(name)
        return dict(row) if row else None
    engine.db.get_value = get_value
    return engine


def _engine(*invoices, **kw):
    return _books(print_tests._Engine(), invoices or (_original(),), **kw)


def _note(kind=None, rate=5.0, **changes):
    """A credit note against SYNTH-AE-1: amounts negative, no date of supply of its own."""
    fields = {"name": "SYNTH-AE-CN-1", "return_against": "SYNTH-AE-1", SUPPLY: None, "posting_date": "2026-12-20",
              "net_total": -200.0, "total_taxes_and_charges": -10.0, "grand_total": -210.0,
              "items": [_item(qty=-2.0, net_amount=-200.0)],
              "taxes": [_vat_row(rate, -2 * rate, tax_amount=-2 * rate)], **(kind or KINDS[0]), **changes}
    return print_tests.TestPostingComparesTheRateOnceTheFileIsReviewed._invoice(None, **fields)


def _post(doc, engine=None):
    """None when it posts, else the refusal's words."""
    try:
        facts.check_before_posting(doc, frappe_module=engine or _engine())
    except ValueError as exc:
        return str(exc)
    return None


def _words(code):
    return DOCUMENT_LABELS[code][1]


class TestNothingChangesWhileUnsignedOrAbroad(unittest.TestCase):
    def test_unsigned_files_post_every_note_and_read_no_invoice(self):
        for kind in KINDS:
            for doc in (_note(kind, 15.0), _note(kind, 15.0, return_against=None)):
                with self.subTest(kind=kind, against=doc.return_against):
                    engine = _engine(broken=True)
                    self.assertIsNone(_post(doc, engine))
                    self.assertEqual(engine.reads, [])

    def test_other_countries_post_every_note_with_signed_files(self):
        use_signed_vat_copy(self)
        for kind in KINDS:
            engine = _engine(broken=True, country="Saudi Arabia")
            with self.subTest(kind=kind):
                self.assertIsNone(_post(_note(kind, 15.0, return_against=None), engine))
                self.assertEqual(engine.reads, [("Company", "Synthetic Co")])  # its country; no invoice


class TestASignedNoteGetsTheInvoiceChecks(unittest.TestCase):
    def setUp(self):
        use_signed_vat_copy(self)

    def test_the_standard_rate_posts_and_a_wrong_rate_is_refused(self):
        for kind in KINDS:  # a return, a debit note, and a note that ticks both boxes
            with self.subTest(kind=kind):
                self.assertIsNone(_post(_note(kind)))
                self.assertIn(_words("uae_vat_rate_not_standard"), _post(_note(kind, 15.0)) or "")

    def test_the_cases_of_a_note(self):
        fee = _record(rate=0.0, account_head="Freight - SC", charge_type="Actual", tax_amount=-20.0,
                      tax_amount_after_discount_amount=-20.0, description="Freight")
        cases = {  # name: (note, posts at 5 %)
            "partial return": _note(items=[_item(qty=-1.0, net_amount=-100.0)], net_total=-100.0,
                                    total_taxes_and_charges=-5.0, grand_total=-105.0,
                                    taxes=[_vat_row(5.0, -5.0, tax_amount=-5.0)]),
            "negative amounts": _note(grand_total=-210.0),
            "another currency": _note(currency="USD", conversion_rate=3.6725),
            "fee row beside the VAT": _note(taxes=[_vat_row(5.0, -10.0), fee]),
            "rounding": _note(rounding_adjustment=-0.01, grand_total=-210.01,
                              taxes=[_vat_row(5.0, -10.01)]),
        }
        for name, doc in cases.items():
            with self.subTest(name=name):
                self.assertIsNone(_post(doc))
                doc.taxes[0].rate = 15.0
                self.assertIn(_words("uae_vat_rate_not_standard"), _post(doc) or "")

    def test_a_tax_amount_typed_on_a_tax_account_is_refused_and_named(self):
        typed = _record(rate=0.0, account_head="VAT 5% - SC", charge_type="Actual", tax_amount=-30.0,
                        tax_amount_after_discount_amount=-30.0, description="City fee")
        words = _post(_note(taxes=[_vat_row(5.0, -10.0), typed])) or ""
        self.assertIn(_words(account.TYPED_BESIDE_VAT), words)
        self.assertIn('"City fee"', words)

    def test_the_facts_of_a_note_are_not_asked(self):
        blank = dict.fromkeys(facts.ANSWER_FIELDS, "")
        self.assertIsNone(_post(_note(tax_id="", **blank)))

    def test_nothing_is_written_to_the_note(self):
        doc = _note(**{SUPPLY: "2027-02-01"})
        _post(doc)
        self.assertEqual(getattr(doc, SUPPLY), "2027-02-01")


class TestTheOriginalInvoicesDateOfSupplyCounts(unittest.TestCase):
    def test_the_rate_on_the_originals_date_counts_not_the_notes(self):
        use_signed_vat_copy(self, [period(end="2026-12-31"), period(rate="0.1", start="2027-01-01")])
        late = {"posting_date": "2027-01-05", SUPPLY: "2027-01-05"}  # a date typed on the note is not read
        self.assertIsNone(_post(_note(**late)))
        self.assertIn(_words("uae_vat_rate_not_standard"), _post(_note(rate=10.0, **late)) or "")

    def test_the_account_in_force_on_the_originals_date_counts(self):
        use_signed_vat_copy(self)
        _, engine = _two_numbers_site()
        _books(engine, [_original()])
        trust_account(self, signed_account_copy(print_tests.rates.search_roots()[0], entries=[
            {"account_number": "2210", "valid_from": "2018-01-01"},
            {"account_number": "2211", "valid_from": "2026-12-09"}]))
        on_new = _note(taxes=[_record(rate=5.0, account_head=NEW_VAT, charge_type="On Net Total",
                                      tax_amount_after_discount_amount=-10.0)], **{SUPPLY: "2026-12-10"})
        self.assertIsNone(_post(_note(), engine))  # 2210, in force on 2026-12-08
        words = _post(on_new, engine) or ""  # the message names the original's account, not the note's
        self.assertIn(_words(account.ROW_MISSING), words)
        self.assertIn(_words("uae_vat_account_number") + " 2210", words)


class TestANoteWithoutAUsableOriginalIsRefused(unittest.TestCase):
    def setUp(self):
        use_signed_vat_copy(self)

    def test_each_reason(self):
        other = _original("SYNTH-AE-2", **{SUPPLY: "2026-12-01"})
        same = _original("SYNTH-AE-3", **{SUPPLY: date(2026, 12, 8)})  # the database gives a date
        line = lambda ref: _item(qty=-1.0, net_amount=-100.0, sales_invoice_item=ref)
        lines = {"L2": {"parent": "SYNTH-AE-2", "parenttype": "Sales Invoice"},
                 "L3": {"parent": "SYNTH-AE-3", "parenttype": "Sales Invoice"},
                 "LP": {"parent": "SYNTH-AE-1", "parenttype": "POS Invoice"}}
        cases = [  # (name, invoices on the books, note changes, code)
            ("names none", [_original()], {"return_against": None}, facts.NOTE_ORIGINAL_MISSING),
            ("not found", [], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("draft", [_original(docstatus=0)], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("cancelled", [_original(docstatus=2)], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("another company", [_original(company="Other Co")], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("another customer", [_original(customer="CUST-2")], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("itself a note", [_original(is_return=1)], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("no date of supply", [_original(**{SUPPLY: None})], {}, facts.NOTE_ORIGINAL_NO_SUPPLY_DATE),
            ("date not a date", [_original(**{SUPPLY: "08/12/2026"})], {}, facts.NOTE_ORIGINAL_NO_SUPPLY_DATE),
            ("two dates", [_original(), other], {"items": [_item(), line("L2")]}, facts.NOTE_ORIGINALS_DISAGREE),
            ("line of another kind", [_original()], {"items": [line("LP")]}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("line not found", [_original()], {"items": [line("L9")]}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("no header, a line unlinked", [same], {"return_against": None, "items": [line("L3"), _item()]},
             facts.NOTE_ORIGINAL_MISSING),
        ]
        for name, invoices, changes, code in cases:
            with self.subTest(name=name):
                words = _post(_note(**changes), _books(print_tests._Engine(), invoices, lines))
                self.assertIn(_words(code), words or "")
        self.assertIsNone(_post(_note(items=[_item(), line("L3")]),
                                _books(print_tests._Engine(), [_original(), same], lines)))
        self.assertIsNone(_post(_note(return_against=None, items=[line("L3")]),  # every line linked
                                _books(print_tests._Engine(), [same], lines)))
        self.assertIn(_words(facts.NOTE_ORIGINAL_UNUSABLE), _post(_note(), _engine(broken=True)) or "")

    def test_every_original_is_judged_not_only_one(self):
        lines = {"L2": {"parent": "SYNTH-AE-2", "parenttype": "Sales Invoice"}}
        two = {"items": [_item(), _item(qty=-1.0, net_amount=-100.0, sales_invoice_item="L2")]}
        for name, second in (("another company", {"company": "Other Co"}), ("another customer", {"customer": "CUST-2"}),
                             ("a debit note", {"is_debit_note": 1}), ("same date, usable", {})):
            with self.subTest(name=name):  # the same date as SYNTH-AE-1, so only the second's flaw refuses
                words = _post(_note(**two), _books(print_tests._Engine(), [_original(), _original("SYNTH-AE-2",
                                                                                                    **second)], lines))
                if second:
                    self.assertIn(_words(facts.NOTE_ORIGINAL_UNUSABLE), words or "")
                else:
                    self.assertIsNone(words)

    def test_the_new_words_are_in_both_languages_and_name_no_engine(self):
        for code in NOTE_CODES:
            arabic, english = DOCUMENT_LABELS[code]
            with self.subTest(code=code):
                self.assertTrue(arabic.strip() and english.strip())
                self.assertIn(code, UNREVIEWED_ARABIC_LABELS)
                for name in ("frappe", "erpnext"):
                    self.assertNotIn(name, (arabic + english).lower())


class TestEveryInvoiceCodeReachesANote(unittest.TestCase):
    def setUp(self):
        self.path = use_signed_vat_copy(self)

    def test_a_note_as_a_dict_is_judged_on_its_originals_date(self):
        for rate, posts in ((5.0, True), (15.0, False)):
            with self.subTest(rate=rate):
                words = _post(dict(vars(_note(rate=rate))))  # no date of supply of its own
                self.assertEqual(words is None, posts)

    def test_untyped_other_tax_and_an_unusable_rate_file(self):
        fee = {"rate": 0.0, "charge_type": "Actual", "tax_amount": -30.0, "tax_amount_after_discount_amount": -30.0}
        cases = {account.UNTYPED: _record(account_head="Unknown - SC", description="Fee", **fee),
                 account.OTHER_TAX: _record(account_head="VAT 5% - SC", charge_type="On Net Total", rate=7.0,
                                            tax_amount=-14.0, tax_amount_after_discount_amount=-14.0)}
        for code, row in cases.items():  # beside a right VAT row, so this code is the only one
            with self.subTest(code=code):
                self.assertIn(_words(code), _post(_note(taxes=[_vat_row(5.0, -10.0, tax_amount=-10.0), row])) or "")
        self.path.unlink()  # signed pin, rate file gone
        self.assertIn(_words(UNAVAILABLE), _post(_note()) or "")


if __name__ == "__main__":
    unittest.main()
