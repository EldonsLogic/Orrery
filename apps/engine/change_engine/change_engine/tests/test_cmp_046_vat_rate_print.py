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
from change_engine.print_formats import uae_vat_account as account
from change_engine.print_formats.document_labels import DOCUMENT_LABELS, UNREVIEWED_ARABIC_LABELS
from change_engine.tests.test_cmp_046_uae_tax_invoice import (
    _ENV_PATCH,
    VAT_ACCOUNT,
    _Site,
    _item,
    _pack,
    _posted,
    _record,
    _vat_row,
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
        # Changed in the VAT-account slice: the VAT is read from the named account, and its file is
        # unsigned, so no rate is read or compared.
        self.assertEqual(caught.exception.codes, ("uae_vat_account_not_named",))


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
        doc = _posted(taxes=[_vat_row(15.0, 30.0)], total_taxes_and_charges=30.0, grand_total=230.0)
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
        for raw in ('{"VAT": five}', "[5]", '"5"', '{"VAT": "five"}', '{"VAT": NaN}',
                    '{"A": "1e999999999"}', '{"A": 15, "A": 5}', '{"A": 5, "A": 0}', '{"A": "N/A"}'):
            with self.subTest(raw=raw):
                self.assertEqual(self._codes(zero_line(raw)), ("uae_vat_rate_not_standard",))
        for raw in ('{"A": 5, "B": 15}', '{"A": 0, "B": 5}'):
            with self.subTest(raw=raw):  # changed: readable, so the account decides, and it is unsigned
                self.assertEqual(self._codes(zero_line(raw)), ("uae_vat_account_not_named",))
        for raw in ("", "  ", "{}", '{"A": 0, "B": 0.0}', None):
            with self.subTest(raw=raw):
                self.assertEqual(self._codes(zero_line(raw)), "printed")
        use_signed_vat_copy(self)
        mixed = _posted(items=[_record(**{**vars(_posted().items[0]),
                                          "item_tax_rate": '{"A": 5, "B": 15}'})])
        self.assertEqual(self._codes(mixed), "printed")  # changed: only the VAT account's key is read
        own_rate = _posted(items=[_record(**{**vars(_posted().items[0]), "vat_rate": 5.0,
                                             "item_tax_rate": "not read"})])
        self.assertEqual(self._codes(own_rate), "printed")  # the line's own rate is read first

    def test_the_vat_row_is_the_row_on_the_named_account(self):
        use_signed_vat_copy(self)
        freight = _record(rate=0.0, account_head="Freight - SC", tax_amount_after_discount_amount=0.0)
        self.assertEqual(self._codes(_posted(taxes=[freight, _vat_row()])), "printed")
        self.assertEqual(self._codes(_posted(taxes=[freight, _vat_row(15.0, 30.0)],
                                             total_taxes_and_charges=30.0, grand_total=230.0)),
                         ("uae_vat_rate_not_standard",))
        fee = _record(rate=2.0, account_head="Fees - SC", tax_amount_after_discount_amount=2.0)
        self.assertEqual(self._codes(_posted(taxes=[fee, _vat_row(amount=8.0)])),
                         ("uae_invoice_details_disagree",))  # the VAT row is not the whole tax
        other = _record(rate=5.0, account_head="2210 - Output VAT - OC", tax_amount_after_discount_amount=10.0)
        self.assertEqual(self._codes(_posted(taxes=[other])), ("uae_vat_row_missing",))
        self.assertEqual(self._codes(_posted(taxes=[_vat_row(amount=5.0), _vat_row(amount=5.0)])),
                         ("uae_vat_rows_several",))

    def test_no_named_signed_account_of_this_company_is_refused(self):
        use_signed_vat_copy(self, account=False)
        self.assertEqual(self._codes(), ("uae_vat_account_not_named",))
        use_signed_vat_copy(self)
        good = _Site().db.get_all("Account", {"company": "Synthetic Co", "account_number": "2210"}, [])[0]
        for change in ({"company": "Other Co"}, {"account_type": "Chargeable"}, {"root_type": "Asset"},
                       {"is_group": 1}, {"account_number": "2210 "},
                       {"account_number": "\u0662\u0662\u0661\u0660"}, None, "twice", "failed"):
            site = _Site()
            rows = ([] if change is None else [good, {**good, "name": "2210 - VAT 2 - SC"}]
                    if change == "twice" else None if change == "failed" else [{**good, **change}])

            def get_all(*args, rows=rows, **kwargs):
                if rows is None:
                    raise RuntimeError("the database is gone")
                return rows
            site.db = _record(get_single_value=site.db.get_single_value, get_all=get_all)
            with self.subTest(change=change):
                try:
                    render_frappe_sales_invoice_html(_posted(), frappe_module=site)
                except routing.UaeInvoiceNotPrintable as exc:
                    self.assertEqual(exc.codes, ("uae_vat_account_not_in_books",))
                else:
                    self.fail("printed")

    def test_a_vat_row_with_a_blank_rate_reads_the_lines_under_its_account(self):
        use_signed_vat_copy(self)
        item = _item(item_tax_rate=f'{{"{VAT_ACCOUNT}": 5}}')
        for blank in (None, ""):
            with self.subTest(blank=blank):
                doc = _posted(items=[item], taxes=[_vat_row(rate=blank)])
                self.assertEqual(account.line_rates(doc, _Site())[:2], ([Decimal("0.05")], None))
                self.assertEqual(self._codes(doc), "printed")

    def test_a_note_with_rates_that_cannot_be_read_keeps_its_own_reason(self):
        for raw in ('{"VAT": five}', {"A": "five"}):
            for field in ("is_return", "is_debit_note"):
                note = _posted(items=[_item(item_tax_rate=raw)], **{field: 1})
                with self.subTest(raw=raw, field=field):
                    self.assertEqual(self._codes(note), ("uae_tax_note_unsupported",))

    def test_an_invoice_without_any_rate_needs_no_account(self):
        # A freight row with an amount and no rate is not VAT: no account is needed, and the layout's
        # totals check refuses the page; zero-rated lines with a VAT row at 0% print.
        use_signed_vat_copy(self)
        zero = [_item(custom_vat_category="Z")]
        freight = _record(rate=0.0, account_head="Freight - SC", tax_amount_after_discount_amount=50.0)
        self.assertEqual(self._codes(_posted(items=zero, taxes=[freight], total_taxes_and_charges=50.0,
                                             grand_total=250.0)), ("uae_invoice_details_disagree",))
        self.assertEqual(self._codes(_posted(items=zero, taxes=[_vat_row(0.0, 0.0)],
                                             total_taxes_and_charges=0.0, grand_total=200.0)), "printed")

    def test_two_lines_at_their_own_rates_are_judged_per_line(self):
        use_signed_vat_copy(self)
        zero = _item(item_code="ITEM-2", net_amount=100.0, rate=50.0, price_list_rate=50.0,
                     custom_vat_category="Z", item_tax_rate=f'{{"{VAT_ACCOUNT}": 0, "Freight - SC": 7}}')
        two = dict(items=[_item(), zero], net_total=300.0, grand_total=310.0)
        self.assertEqual(self._codes(_posted(**two)), "printed")
        # A key the account no longer has (renamed after posting) is not read: the row's rate is,
        # and the totals check refuses the page.
        stale = _item(item_code="ITEM-2", net_amount=100.0, rate=50.0, price_list_rate=50.0,
                      item_tax_rate='{"2210 - VAT old - SC": 0}')
        self.assertEqual(self._codes(_posted(**{**two, "items": [_item(), stale]})),
                         ("uae_invoice_details_disagree",))

    def test_an_unreadable_mapping_is_refused_before_the_adapter_for_a_uae_company(self):
        doc = _posted(items=[_item(item_tax_rate={"A": "five"})])
        self.assertEqual(self._codes(doc), ("uae_vat_rate_not_standard",))
        with self.assertRaises(ValueError) as caught:  # the Saudi print: unchanged
            render_frappe_sales_invoice_html(doc, frappe_module=_Site(country="Saudi Arabia"))
        self.assertNotIsInstance(caught.exception, routing.UaeInvoiceNotPrintable)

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
                            exists=lambda doctype, name: True, get_all=_Site().db.get_all)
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

    @staticmethod
    def _refusals(doc, engine=None):
        return facts.rate_refusals(doc, engine or _Engine())

    def test_a_wrong_rate_is_refused_at_posting(self):
        use_signed_vat_copy(self)
        doc = self._invoice(taxes=[_vat_row(15.0)])
        self.assertEqual(self._refusals(doc), ["uae_vat_rate_not_standard"])
        with self.assertRaises(ValueError) as caught:
            self._post(doc)
        self.assertIn(DOCUMENT_LABELS["uae_vat_rate_not_standard"][1], str(caught.exception))
        self.assertEqual(self._refusals(self._invoice()), [])
        self._post(self._invoice())
        use_signed_vat_copy(self, [period(end="2026-12-31"), period(rate="0.1", start="2027-01-01")])
        across = self._invoice(custom_uae_supply_date="2026-12-31", posting_date="2027-01-02")
        self.assertEqual(self._refusals(across), [])
        later = self._invoice(custom_uae_supply_date="2027-01-01", posting_date="2027-01-02")
        self.assertEqual(self._refusals(later), ["uae_vat_rate_not_standard"])

    def test_the_draft_file_does_not_stop_posting(self):
        # Today's behaviour, decided by the partner on 2026-12-24 (option A): a UAE invoice may be
        # entered while the file is unsigned; only the print refuses. Release condition in
        # docs/compliance/uae-tax-invoice.md: the file is on the engine and reviewed before any UAE
        # invoice is released.
        doc = self._invoice(taxes=[_vat_row(15.0)])
        self.assertEqual(self._refusals(doc), [])
        self._post(doc)

    def test_the_four_states_of_the_two_files_at_posting(self):
        # Fix round 1 of #982 (L6). Q = A: while the VAT file is unsigned posting goes on and only
        # the print refuses. R = A: the account is named before the VAT file is signed. Was: with
        # the VAT file signed and no usable account file, a wrong rate posted. That state is out of
        # R = A's order, so an invoice that carries a VAT rate is refused (fail closed).
        wrong, right = self._invoice(taxes=[_vat_row(15.0)]), self._invoice()
        untaxed = self._invoice(items=[_item(custom_vat_category="Z")], taxes=[])
        self.assertEqual(self._refusals(wrong), [])  # none signed: posts, as today
        self._post(wrong)
        use_signed_vat_copy(self, vat_file=False)  # only the account file: posts, as today
        self.assertEqual(self._refusals(wrong), [])
        self._post(wrong)
        use_signed_vat_copy(self, account=False)  # only the VAT file: refused
        for doc in (wrong, right):
            self.assertEqual(self._refusals(doc), ["uae_vat_account_not_named"])
            with self.assertRaises(ValueError) as caught:
                self._post(doc)
            self.assertIn(DOCUMENT_LABELS["uae_vat_account_not_named"][1], str(caught.exception))
        self.assertEqual(self._refusals(untaxed), [])  # no rate anywhere needs no account, as at print
        saudi = _Engine()
        saudi.db.get_value = lambda doctype, name, field: "Saudi Arabia"
        facts.check_before_posting(wrong, frappe_module=saudi)  # other countries: unchanged
        for field in ("is_return", "is_debit_note"):  # notes: unchanged
            self._post(self._invoice(taxes=[_vat_row(15.0)], **{field: 1}))
        use_signed_vat_copy(self)  # both
        self.assertEqual(self._refusals(wrong), ["uae_vat_rate_not_standard"])
        self.assertEqual(self._refusals(right), [])
        self._post(right)

    def test_no_rate_on_the_date_or_no_date_does_not_refuse_here(self):
        use_signed_vat_copy(self, [period(start="2027-01-01")])
        self.assertEqual(self._refusals(self._invoice(taxes=[_vat_row(15.0)])), [])
        self.assertEqual(self._refusals(self._invoice(custom_uae_supply_date="")), [])

    def test_a_line_rate_that_cannot_be_read_is_refused_once_the_file_is_signed(self):
        doc = self._invoice(items=[_record(**{**vars(_posted().items[0]), "vat_rate": "five"})])
        self.assertEqual(self._refusals(doc), [])  # the draft file: posting goes on
        use_signed_vat_copy(self)
        self.assertEqual(self._refusals(doc), ["uae_vat_rate_not_standard"])

    def test_the_vat_row_on_the_named_account_is_read_not_the_first_row(self):
        # Was test_the_first_tax_row_with_a_rate_is_read_as_the_lines_rate. The partner decided on
        # 2026-12-24 (R = A) that the VAT is read from the account the accountant names, so both
        # pinned answers turn: [0, 15] is now refused, [7, 5] now posts.
        use_signed_vat_copy(self)
        freight_first = self._invoice(taxes=[_record(rate=0.0, account_head="Freight - SC"), _vat_row(15.0)])
        self.assertEqual(self._refusals(freight_first), ["uae_vat_rate_not_standard"])
        fee_first = self._invoice(taxes=[_record(rate=7.0, account_head="Fees - SC"), _vat_row(5.0)])
        self.assertEqual(self._refusals(fee_first), [])

    def test_once_both_files_are_signed_the_account_is_checked_as_at_print(self):
        use_signed_vat_copy(self)
        lacking = _Engine()
        lacking.db.get_all = lambda *args, **kwargs: []
        self.assertEqual(self._refusals(self._invoice(), lacking), ["uae_vat_account_not_in_books"])
        failing = _Engine()
        failing.db.get_all = mock.Mock(side_effect=RuntimeError("the database is gone"))
        self.assertEqual(self._refusals(self._invoice(), failing), ["uae_vat_account_not_in_books"])
        other = _record(rate=5.0, account_head="Output VAT - OC")
        self.assertEqual(self._refusals(self._invoice(taxes=[other])), ["uae_vat_row_missing"])
        self.assertEqual(self._refusals(self._invoice(taxes=[_vat_row(), _vat_row()])),
                         ["uae_vat_rows_several"])
        self.assertEqual(self._refusals(self._invoice(taxes=[]), lacking), [])  # nothing taxed
        freight = _record(rate=0.0, account_head="Freight - SC", tax_amount_after_discount_amount=50.0)
        zero = [_item(custom_vat_category="Z")]
        for engine in (_Engine(), lacking):  # posts today: never refused for the account
            self.assertEqual(self._refusals(self._invoice(items=zero, taxes=[freight]), engine), [])

    def test_an_item_tax_rate_that_cannot_be_read_is_refused_once_the_file_is_signed(self):
        unreadable, unnamed = ["uae_vat_rate_not_standard"], ["uae_vat_account_not_named"]
        # (raw, only the VAT file signed, both signed)
        cases = (('{"VAT": five}', unreadable, unreadable), ({"VAT": "five"}, unreadable, unreadable),
                 ('{"A": "1e999999999"}', unreadable, unreadable),  # #976 fix-check, Low
                 ('{"A": 15, "A": 5}', unreadable, unreadable),  # #976 fix-check, Low
                 # changed: readable, and only the VAT account's key counts
                 ('{"A": 5, "B": 15}', unnamed, []), ({"A": 5, "B": 15}, unnamed, []),
                 (f'{{"{VAT_ACCOUNT}": 15, "B": 5}}', unnamed, unreadable))
        docs = [(self._invoice(items=[_record(**{**vars(_posted().items[0]), "item_tax_rate": raw})]),
                 raw, rate_only, signed) for raw, rate_only, signed in cases]
        for doc, raw, rate_only, _ in docs:
            with self.subTest(raw=raw):
                self.assertEqual(self._refusals(doc), [])  # the draft file: posting goes on
                with mock.patch.object(facts, "standard_rate", return_value=(Decimal("0.05"), None)):
                    # Changed in fix round 1 of #982 (L6): the VAT file signed while the account
                    # file is a draft refuses, where it posted before.
                    self.assertEqual(self._refusals(doc), rate_only)
        use_signed_vat_copy(self)
        for doc, raw, _, signed in docs:
            with self.subTest(raw=raw, signed=True):
                self.assertEqual(self._refusals(doc), signed)

    def test_notes_skip_the_rate_check_at_posting(self):
        # Pinned, to close before Art. 60 notes are built: a note at 15% posts with a signed file.
        use_signed_vat_copy(self)
        for field in ("is_return", "is_debit_note"):
            with self.subTest(field=field):
                self._post(self._invoice(taxes=[_vat_row(15.0)], **{field: 1}))

    def test_lines_without_vat_are_left_alone(self):
        use_signed_vat_copy(self)
        self.assertEqual(self._refusals(self._invoice(taxes=[])), [])


if __name__ == "__main__":
    unittest.main()
