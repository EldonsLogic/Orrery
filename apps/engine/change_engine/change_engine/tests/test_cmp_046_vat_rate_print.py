"""CMP-046 slice 3 (Q-945, ADR-0142 point 3): the print and posting compare the posted VAT rate
with the UAE VAT file's rate on the date of supply. Nothing is recomputed or corrected (ADR-0031).

The real file is a draft, so nothing new prints; a test-only signed copy shows what a reviewed file
opens. Without a usable rate posting goes on and the print refuses, as before.
"""

from __future__ import annotations

from decimal import Decimal
from unittest import mock
import unittest

from change_engine.print_formats import render_frappe_sales_invoice_html
from change_engine.print_formats.bilingual_tax_invoice import _line_vat_rate_and_source
from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_invoice_routing as routing
from change_engine.print_formats.document_labels import DOCUMENT_LABELS, UNREVIEWED_ARABIC_LABELS
from change_engine.tests.test_cmp_046_uae_tax_invoice import (
    _ENV_PATCH,
    _Site,
    _pack,
    _posted,
    _record,
)
from change_engine.tests.test_cmp_046_vat_rate_file import period, use_signed_vat_copy


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


class TestTheShippedFilesPrintNothingNew(unittest.TestCase):
    def test_the_shipped_pack_and_file_print_no_standard_rated_line(self):
        routing._load_ae_pack.cache_clear()
        self.addCleanup(routing._load_ae_pack.cache_clear)
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
            render_frappe_sales_invoice_html(_posted(), frappe_module=_Site())
        self.assertEqual(caught.exception.codes, ("uae_standard_rate_unavailable",))


class TestThePrintComparesThePostedRate(unittest.TestCase):
    """The router: the posted rate must be the file's rate on the date of supply."""

    def setUp(self):
        patcher = mock.patch.object(routing, "_load_ae_pack", return_value=_pack())
        self.load = patcher.start()
        self.addCleanup(patcher.stop)

    def _codes(self, doc=None):
        try:
            render_frappe_sales_invoice_html(doc or _posted(), frappe_module=_Site())
        except routing.UaeInvoiceNotPrintable as exc:
            self.assertLessEqual(set(exc.codes), UNREVIEWED_ARABIC_LABELS)
            return exc.codes
        return "printed"

    def test_a_signed_copy_prints_the_posted_amounts(self):
        use_signed_vat_copy(self)
        page = render_frappe_sales_invoice_html(_posted(), frappe_module=_Site())
        for amount in ("200.00", "10.00", "210.00"):
            self.assertIn(amount, page)

    def test_an_old_invoice_still_prints_after_a_change_of_rate(self):
        use_signed_vat_copy(self, [period(end="2026-12-31"), period(rate="0.1", start="2027-01-01")])
        self.assertEqual(self._codes(), "printed")
        later = _posted(custom_uae_supply_date="2027-01-05", posting_date="2027-01-06")
        self.assertEqual(self._codes(later), ("uae_vat_rate_not_standard",))
        # The date of supply decides, not the posting date.
        across = _posted(custom_uae_supply_date="2026-12-31", posting_date="2027-01-02")
        self.assertEqual(self._codes(across), "printed")

    def test_no_rate_on_the_date_of_supply(self):
        use_signed_vat_copy(self, [period(start="2027-01-01")])
        self.assertEqual(self._codes(), ("uae_standard_rate_not_in_force",))

    def test_a_wrong_rate_or_a_pack_naming_another_file_is_refused(self):
        use_signed_vat_copy(self)
        doc = _posted(taxes=[_record(rate=15.0)], total_taxes_and_charges=30.0, grand_total=230.0)
        self.assertEqual(self._codes(doc), ("uae_vat_rate_not_standard",))
        for ref in ("apps/engine/compliance/ksa/vat_treatments.json", "pending:ae_vat_treatments", None):
            self.load.return_value = _pack(taxCodesRef=ref)
            with self.subTest(ref=ref):
                self.assertEqual(self._codes(), ("uae_standard_rate_unavailable",))

    def test_no_date_of_supply_is_refused_once_without_a_rate_code(self):
        use_signed_vat_copy(self)
        self.assertEqual(self._codes(_posted(custom_uae_supply_date="")), ("uae_supply_date_missing",))

    def test_a_line_without_vat_needs_no_rate(self):
        doc = _posted(taxes=[], total_taxes_and_charges=0.0, grand_total=200.0,
                      items=[_record(**{**vars(_posted().items[0]), "custom_vat_category": "Z"})])
        self.assertEqual(self._codes(doc), "printed")  # the real draft file is not read for it

    def test_an_item_tax_rate_that_cannot_be_read_as_one_rate_is_refused(self):
        # Fix round 1 of PR #976: never a silent fall-back to the document's rate, never the first of
        # two rates. Refused also while the file is a draft: a Z line would otherwise print.
        def zero_line(item_tax_rate):
            return _posted(taxes=[], total_taxes_and_charges=0.0, grand_total=200.0,
                           items=[_record(**{**vars(_posted().items[0]), "custom_vat_category": "Z",
                                             "item_tax_rate": item_tax_rate})])
        for raw in ('{"VAT": five}', "[5]", '"5"', '{"VAT": "five"}', '{"A": 5, "B": 15}',
                    '{"A": 0, "B": 5}', '{"VAT": NaN}'):
            with self.subTest(raw=raw):  # a first value of 5 also disagrees with the Z mark
                self.assertIn("uae_vat_rate_not_standard", self._codes(zero_line(raw)))
        for raw in ("", "  ", "{}", '{"A": 0, "B": 0.0}', None):
            with self.subTest(raw=raw):
                self.assertEqual(self._codes(zero_line(raw)), "printed")
        use_signed_vat_copy(self)
        mixed = _posted(items=[_record(**{**vars(_posted().items[0]),
                                          "item_tax_rate": '{"A": 5, "B": 15}'})])
        self.assertEqual(self._codes(mixed), ("uae_vat_rate_not_standard",))
        own_rate = _posted(items=[_record(**{**vars(_posted().items[0]), "vat_rate": 5.0,
                                             "item_tax_rate": "not read"})])
        self.assertEqual(self._codes(own_rate), "printed")  # the line's own rate is read first

    def test_the_shared_adapter_is_unchanged_for_other_countries(self):
        # Only the UAE path refuses; the Saudi and neutral prints read item_tax_rate as before.
        item = _record(vat_rate=None, item_tax_rate='{"VAT": five}')
        self.assertEqual(_line_vat_rate_and_source(item, Decimal("0.15")), (Decimal("0.15"), False))
        item = _record(vat_rate=None, item_tax_rate='{"A": 5, "B": 15}')
        self.assertEqual(_line_vat_rate_and_source(item, None), (Decimal("0.05"), True))

    def test_every_note_is_refused_by_the_print(self):
        # Notes skip the rate check at posting (see the next class); the print refuses every note.
        use_signed_vat_copy(self)
        for field in ("is_return", "is_debit_note"):
            note = _posted(taxes=[_record(rate=15.0)], total_taxes_and_charges=30.0,
                           grand_total=230.0, **{field: 1})
            with self.subTest(field=field):
                self.assertEqual(self._codes(note), ("uae_tax_note_unsupported",))

    def test_the_new_reason_has_words_in_both_languages(self):
        arabic, english = DOCUMENT_LABELS["uae_standard_rate_not_in_force"]
        self.assertTrue(arabic.strip() and english.strip())
        self.assertNotIn("frappe", english.lower())


class _Engine:
    def __init__(self):
        self.db = mock.Mock(get_value=lambda doctype, name, field: "United Arab Emirates",
                            exists=lambda doctype, name: True)
        self.messages = []

    @staticmethod
    def has_permission(*args, **kwargs):
        return True

    @staticmethod
    def throw(message):
        raise ValueError(message)

    def msgprint(self, message):
        self.messages.append(message)


class TestPostingComparesTheRateOnceTheFileIsReviewed(unittest.TestCase):
    """ADR-0142 point 3: checked at posting. Without a usable rate posting goes on as before."""

    def _invoice(self, **changes):
        doc = _posted(docstatus=0, **changes)
        doc.meta = mock.Mock(has_field=lambda name: True)
        return doc

    def _post(self, doc):
        facts.check_before_posting(doc, frappe_module=_Engine())

    def test_a_wrong_rate_is_refused_at_posting(self):
        use_signed_vat_copy(self)
        doc = self._invoice(taxes=[_record(rate=15.0)])
        self.assertEqual(facts.rate_refusals(doc), ["uae_vat_rate_not_standard"])
        with self.assertRaises(ValueError) as caught:
            self._post(doc)
        self.assertIn(DOCUMENT_LABELS["uae_vat_rate_not_standard"][1], str(caught.exception))
        self.assertEqual(facts.rate_refusals(self._invoice()), [])
        self._post(self._invoice())
        use_signed_vat_copy(self, [period(end="2026-12-31"), period(rate="0.1", start="2027-01-01")])
        across = self._invoice(custom_uae_supply_date="2026-12-31", posting_date="2027-01-02")
        self.assertEqual(facts.rate_refusals(across), [])
        later = self._invoice(custom_uae_supply_date="2027-01-01", posting_date="2027-01-02")
        self.assertEqual(facts.rate_refusals(later), ["uae_vat_rate_not_standard"])

    def test_the_draft_file_does_not_stop_posting(self):
        # Today's behaviour, decided by the partner on 2026-12-24 (option A): a UAE invoice may be
        # entered while the file is unsigned; only the print refuses. Release condition in
        # docs/compliance/uae-tax-invoice.md: the file is on the engine and reviewed before any UAE
        # invoice is released.
        doc = self._invoice(taxes=[_record(rate=15.0)])
        self.assertEqual(facts.rate_refusals(doc), [])
        self._post(doc)

    def test_no_rate_on_the_date_or_no_date_does_not_refuse_here(self):
        use_signed_vat_copy(self, [period(start="2027-01-01")])
        self.assertEqual(facts.rate_refusals(self._invoice(taxes=[_record(rate=15.0)])), [])
        self.assertEqual(facts.rate_refusals(self._invoice(custom_uae_supply_date="")), [])

    def test_a_line_rate_that_cannot_be_read_is_refused_once_the_file_is_signed(self):
        doc = self._invoice(items=[_record(**{**vars(_posted().items[0]), "vat_rate": "five"})])
        self.assertEqual(facts.rate_refusals(doc), [])  # the draft file: posting goes on
        use_signed_vat_copy(self)
        self.assertEqual(facts.rate_refusals(doc), ["uae_vat_rate_not_standard"])

    def test_the_first_tax_row_with_a_rate_is_read_as_the_lines_rate(self):
        # Pinned, not chosen: the line's rate is read as the print reads it, from the first tax row
        # with a rate. Another charge before the VAT row therefore misleads both ways. The partner
        # decided on 2026-12-24 (option A) that the VAT is read from the account the accountant
        # names; that is built before the file may be marked reviewed, and this test changes then.
        use_signed_vat_copy(self)
        freight_first = self._invoice(taxes=[_record(rate=0.0), _record(rate=15.0)])
        self.assertEqual(facts.rate_refusals(freight_first), [])
        fee_first = self._invoice(taxes=[_record(rate=7.0), _record(rate=5.0)])
        self.assertEqual(facts.rate_refusals(fee_first), ["uae_vat_rate_not_standard"])

    def test_an_item_tax_rate_that_cannot_be_read_is_refused_once_the_file_is_signed(self):
        for raw in ('{"VAT": five}', '{"A": 5, "B": 15}', {"VAT": "five"}, {"A": 5, "B": 15}):
            doc = self._invoice(items=[_record(**{**vars(_posted().items[0]),
                                                  "item_tax_rate": raw})])
            with self.subTest(raw=raw):
                self.assertEqual(facts.rate_refusals(doc), [])  # the draft file: posting goes on
                with mock.patch.object(facts, "standard_rate", return_value=(Decimal("0.05"), None)):
                    self.assertEqual(facts.rate_refusals(doc), ["uae_vat_rate_not_standard"])

    def test_notes_skip_the_rate_check_at_posting(self):
        # Pinned, to close before Art. 60 notes are built: a note at 15% posts with a signed file.
        use_signed_vat_copy(self)
        for field in ("is_return", "is_debit_note"):
            with self.subTest(field=field):
                self._post(self._invoice(taxes=[_record(rate=15.0)], **{field: 1}))

    def test_lines_without_vat_are_left_alone(self):
        use_signed_vat_copy(self)
        self.assertEqual(facts.rate_refusals(self._invoice(taxes=[])), [])


if __name__ == "__main__":
    unittest.main()
