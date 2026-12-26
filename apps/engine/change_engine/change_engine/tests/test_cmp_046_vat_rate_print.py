"""CMP-046 slice 3 (Q-945, ADR-0142 point 3): the print and posting compare the posted VAT rate
with the UAE VAT file's rate on the date of supply. Nothing is recomputed or corrected (ADR-0031).

The real file is a draft, so nothing new prints; a test-only signed copy shows what a reviewed file
opens. While the pin says unsigned, posting goes on without a usable rate, the draft is warned and
the print refuses ("EE: A"); once it says signed, posting refuses a taxed invoice whose rate cannot
be used, a tax amount typed on an account of type Tax (Eldon's Medium 1 on #982, item 3 on #1027),
and one typed on an account without a type ("OO: A", test_cmp_046_draft_warning.py).
"""

from __future__ import annotations

import contextlib
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from unittest import mock
import unittest

from change_engine.print_formats import render_frappe_sales_invoice_html
from change_engine.print_formats.bilingual_tax_invoice import _line_vat_rate_and_source, sales_invoice_to_zatca_dict
from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_invoice_routing as routing
from change_engine.print_formats import uae_vat_account as account
from change_engine.print_formats import rules_stamp
from change_engine.print_formats import uae_vat_rates as rates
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
from change_engine.tests.test_cmp_046_vat_rate_file import AE_PACK, period, trust, trust_account, use_signed_vat_copy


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
                    '{"A": "1e999999999"}', '{"A": 15, "A": 5}', '{"A": 5, "A": 0}', '{"A": "n/a"}'):
            with self.subTest(raw=raw):
                self.assertEqual(self._codes(zero_line(raw)), ("uae_vat_rate_unreadable",))
        for raw in ('{"A": 5, "B": 15}', '{"A": 0, "B": 5}'):
            with self.subTest(raw=raw):  # changed: readable, so the account decides, and it is unsigned
                self.assertEqual(self._codes(zero_line(raw)), ("uae_vat_account_not_named",))
        # The engine's own "N/A" on another tax is no rate (Eldon's Low 13 on #982).
        for raw in ("", "  ", "{}", '{"A": 0, "B": 0.0}', None, '{"A": "N/A"}'):
            with self.subTest(raw=raw):
                self.assertEqual(self._codes(zero_line(raw)), "printed")
        use_signed_vat_copy(self)
        mixed = _posted(items=[_record(**{**vars(_posted().items[0]),
                                          "item_tax_rate": '{"A": 5, "B": 15}'})])
        self.assertEqual(self._codes(mixed), "printed")  # changed: only the VAT account's key is read
        # Changed (Medium 2 on #982): the engine installs no line field vat_rate, so it is not read.
        own_rate = _posted(items=[_record(**{**vars(_posted().items[0]), "vat_rate": 15.0})])
        self.assertEqual(self._codes(own_rate), "printed")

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
        self.assertEqual(self._codes(doc), ("uae_vat_rate_unreadable",))  # L1 on #1027: own words
        with self.assertRaises(ValueError) as caught:  # the Saudi print: unchanged
            render_frappe_sales_invoice_html(doc, frappe_module=_Site(country="Saudi Arabia"))
        self.assertNotIsInstance(caught.exception, routing.UaeInvoiceNotPrintable)

    def test_the_router_gives_an_unreadable_rate_its_own_words(self):
        # Eldon's Low 7 on #982. Through render_frappe_sales_invoice_html the shared adapter's own
        # check answers first, with the same code since L1 on #1027 (bilingual_tax_invoice.py); the
        # router itself, called directly, uses it too.
        doc = _posted(items=[_item(item_tax_rate='{"VAT": five}')])
        invoice, _ = sales_invoice_to_zatca_dict(doc, frappe_module=_Site())
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
            routing.render_uae_sales_invoice_html(doc, invoice, frappe_module=_Site())
        self.assertEqual(caught.exception.codes, ("uae_vat_rate_unreadable",))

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
    """ADR-0142 point 3: checked at posting. Without a usable rate posting goes on only while the
    rate pin says unsigned ("Q: A", now "EE: A": the draft is warned); once it says signed, it refuses."""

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
        # Fix round 1 of #982 (L6). The partner's "Q: A" (now "EE: A"): while the VAT file is unsigned posting goes
        # on and only the print refuses. "R. A": the account is named before the VAT file is signed. Was: with
        # the VAT file signed and no usable account file, a wrong rate posted. That state is out of
        # "R. A"'s order, so an invoice that carries a VAT rate is refused (fail closed).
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

    def test_no_rate_on_the_date_always_refuses_and_no_date_is_left_to_the_facts(self):
        # Turned (Eldon's Medium 1 on #982, #976 item 10): was test_no_rate_on_the_date_or_no_date_
        # does_not_refuse_here. Only a signed pin can say "no rate in force", so it then refuses; a pin
        # that says unsigned gives no rate at all (item 1 on #1027, below).
        use_signed_vat_copy(self, [period(start="2027-01-01")])
        not_in_force = ["uae_standard_rate_not_in_force"]
        self.assertEqual(self._refusals(self._invoice(taxes=[_vat_row(15.0)])), not_in_force)
        self.assertEqual(self._refusals(self._invoice(custom_uae_supply_date="2017-12-31")), not_in_force)
        typed = self._invoice(taxes=[_vat_row(0.0, 10.0, charge_type="Actual", tax_amount=10.0)])
        self.assertEqual(self._refusals(typed), not_in_force)
        with mock.patch.dict(rates.PINNED_FILES, {"AE": rates.PINNED_FILES["AE"][:2] + (False,)}):
            # Changed (Eldon's item 1 on #1027): a pin that says unsigned gives no rate at all, so
            # "no rate in force" cannot be said and posting goes on ("EE: A").
            self.assertEqual(self._refusals(self._invoice()), [])
        self.assertEqual(self._refusals(self._invoice(custom_uae_supply_date="")), [])
        zero = self._invoice(items=[_item(custom_vat_category="Z")], taxes=[_vat_row(0.0, 0.0)])
        self.assertEqual(self._refusals(zero), [])  # no VAT rate: no rate is needed

    def test_once_the_pin_is_signed_a_rate_that_cannot_be_used_refuses(self):
        # Eldon's Medium 1 on #982: each case posted at 15% with both test copies signed.
        cases = {"one byte changed": lambda path: path.write_text(path.read_text() + " "),
                 "file missing": lambda path: path.unlink(),
                 "unverified": lambda path: use_signed_vat_copy(self, [period(evidence="UNVERIFIED")]),
                 "clock behind": lambda path: mock.patch.object(rates, "_today",
                                                                return_value=date(2026, 12, 20)),
                 "pack unreadable": lambda path: mock.patch.object(
                     routing, "_load_ae_pack", side_effect=OSError("gone")),
                 "another file named": lambda path: mock.patch.object(
                     routing, "_load_ae_pack", return_value=_pack(taxCodesRef="pending:x"))}
        unavailable = ["uae_standard_rate_unavailable"]
        for name, breaking in cases.items():
            with self.subTest(name=name), contextlib.ExitStack() as stack:
                path = use_signed_vat_copy(self)
                self.assertEqual(self._refusals(self._invoice()), [])
                patcher = breaking(path)
                if hasattr(patcher, "start"):
                    stack.enter_context(patcher)
                self.assertEqual(self._refusals(self._invoice(taxes=[_vat_row(15.0)])), unavailable)
                zero = self._invoice(items=[_item(custom_vat_category="Z")], taxes=[_vat_row(0.0, 0.0)])
                self.assertEqual(self._refusals(zero), [])  # nothing to check: still posts
                typed = self._invoice(taxes=[_vat_row(0.0, 10.0, charge_type="Actual", tax_amount=10.0)])
                # VAT typed as an amount. Changed (Eldon's item 3 on #1027): with the clock behind the
                # account file fails too, and the row is still refused by its account's type Tax.
                self.assertEqual(self._refusals(typed), unavailable)
                freight = _record(rate=0.0, account_head="Freight - SC", charge_type="Actual", tax_amount=50.0)
                self.assertEqual(self._refusals(self._invoice(items=[_item(custom_vat_category="Z")],
                                                              taxes=[freight])), [])
                with mock.patch.dict(rates.PINNED_FILES, {"AE": rates.PINNED_FILES["AE"][:2] + (False,)}):
                    self.assertEqual(self._refusals(self._invoice()), [])  # unsigned: "EE: A"
                with self.assertRaises(ValueError) as caught:
                    self._post(self._invoice())
                self.assertIn(DOCUMENT_LABELS["uae_standard_rate_unavailable"][1], str(caught.exception))

    def test_a_line_field_vat_rate_is_not_read(self):
        # Changed (Medium 2 on #982): was test_a_line_rate_that_cannot_be_read_is_refused_once_the_
        # file_is_signed. The engine installs no line field vat_rate, so it neither wins nor refuses.
        use_signed_vat_copy(self)
        for own in ("five", 5.0, 15.0):
            doc = self._invoice(items=[_record(**{**vars(_posted().items[0]), "vat_rate": own})])
            with self.subTest(own=own):
                self.assertEqual(self._refusals(doc), [])
        wrong = self._invoice(items=[_item(vat_rate=5.0)], taxes=[_vat_row(15.0)])
        self.assertEqual(self._refusals(wrong), ["uae_vat_rate_not_standard"])

    def test_every_rate_is_a_percentage_of_the_net_amount_as_the_engine_reads_it(self):
        # Eldon's Medium 2 on #982: the engine divides by 100 (taxes_and_totals.py 719-725).
        use_signed_vat_copy(self)
        not_standard, not_percentage = ["uae_vat_rate_not_standard"], ["uae_vat_row_not_percentage"]
        self.assertEqual(self._refusals(self._invoice(taxes=[_vat_row(0.05, 0.10)])), not_standard)
        line = _item(item_tax_rate=f'{{"{VAT_ACCOUNT}": 0.05}}')
        self.assertEqual(self._refusals(self._invoice(items=[line])), not_standard)
        for kind in ("On Item Quantity", "Actual", "On Previous Row Total", "On Previous Row Amount", None):
            with self.subTest(kind=kind):
                self.assertEqual(self._refusals(self._invoice(taxes=[_vat_row(charge_type=kind)])),
                                 not_percentage)
        typed = _vat_row(rate=0.0, amount=10.0, charge_type="Actual")
        self.assertEqual(self._refusals(self._invoice(taxes=[typed])), not_percentage)
        freight = _record(rate=0.0, account_head="Freight - SC", charge_type="Actual", tax_amount=50.0)
        self.assertEqual(self._refusals(self._invoice(items=[_item(custom_vat_category="Z")],
                                                      taxes=[freight])), [])  # "V: B": posts
        self.assertEqual(self._refusals(self._invoice(taxes=[freight, _vat_row()])), [])
        quiet = _vat_row(rate=0.0, amount=0.0, charge_type="Actual")  # no amount on the VAT account
        self.assertEqual(self._refusals(self._invoice(items=[_item(custom_vat_category="Z")],
                                                      taxes=[freight, quiet])), [])

    def test_the_engines_not_applicable_mark(self):
        # Eldon's Low 13 on #982: "N/A" on another tax does not refuse; under the VAT account it does.
        use_signed_vat_copy(self)
        other = _item(item_tax_rate=f'{{"Excise - SC": "N/A", "{VAT_ACCOUNT}": 5}}')
        self.assertEqual(self._refusals(self._invoice(items=[other])), [])
        on_vat = _item(item_tax_rate=f'{{"{VAT_ACCOUNT}": "N/A"}}')
        # Beside a rate, words of its own: the line needs 0 % (Eldon's side's second read of #1027, Low).
        self.assertEqual(self._refusals(self._invoice(items=[on_vat])), [account.NOT_APPLICABLE_LINE])
        self.assertEqual(self._refusals(self._invoice(items=[on_vat, _item(item_tax_rate='{"x": "1e999999999"}')])),
                         ["uae_vat_rate_unreadable"])  # a value that cannot be read still says so first

    def test_a_lone_line_rate_needs_the_account(self):
        # Eldon's item 16 on #982 (was the line field at uae_vat_account.py:172): a rate only under
        # item_tax_rate still makes the account be read.
        use_signed_vat_copy(self, account=False)
        line = _item(custom_vat_category="Z", item_tax_rate='{"Other - SC": 5}')
        doc = self._invoice(items=[line], taxes=[])
        self.assertEqual(self._refusals(doc), ["uae_vat_account_not_named"])

    def test_the_message_names_the_account_number_to_look_for(self):
        # Eldon's Low 7 on #982: the number comes from the signed file, never from the label.
        use_signed_vat_copy(self)
        other = _record(rate=5.0, account_head="Output VAT - OC", charge_type="On Net Total")
        with self.assertRaises(ValueError) as caught:
            self._post(self._invoice(taxes=[other]))
        self.assertIn(DOCUMENT_LABELS["uae_vat_account_number"][1] + " 2210", str(caught.exception))
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as printed:
            render_frappe_sales_invoice_html(_posted(taxes=[other]), frappe_module=_Site())
        self.assertEqual(printed.exception.codes, ("uae_vat_row_missing",))
        self.assertTrue(printed.exception.message_en.endswith(" 2210"))
        self.assertTrue(printed.exception.message_ar.endswith(" 2210"))
        self.assertNotIn("2210", "".join(DOCUMENT_LABELS["uae_vat_account_number"]))

    def test_the_vat_row_on_the_named_account_is_read_not_the_first_row(self):
        # Was test_the_first_tax_row_with_a_rate_is_read_as_the_lines_rate. The partner decided on
        # 2026-12-24 ("R. A") that the VAT is read from the account the accountant names, so both
        # pinned answers turn: [0, 15] is now refused, [7, 5] now posts.
        use_signed_vat_copy(self)
        freight_first = self._invoice(taxes=[_record(rate=0.0, account_head="Freight - SC"), _vat_row(15.0)])
        self.assertEqual(self._refusals(freight_first), ["uae_vat_rate_not_standard"])
        fee_first = self._invoice(taxes=[_record(rate=7.0, account_head="Fees - SC"), _vat_row(5.0)])
        self.assertEqual(self._refusals(fee_first), [])

    def test_once_both_files_are_signed_the_account_is_checked_as_at_print(self):
        use_signed_vat_copy(self)
        lacking = _Engine()  # the books lack the number 2210; the other accounts are there
        lacking.db.get_all = lambda doctype, filters, fields: (
            [] if "account_number" in filters else _Site().db.get_all(doctype, filters, fields))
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
        # The unreadable code has its own words (Eldon's Low 7 on #982).
        unreadable, unnamed = ["uae_vat_rate_unreadable"], ["uae_vat_account_not_named"]
        # (raw, only the VAT file signed, both signed)
        cases = (('{"VAT": five}', unreadable, unreadable), ({"VAT": "five"}, unreadable, unreadable),
                 ('{"A": "1e999999999"}', unreadable, unreadable),  # #976 fix-check, Low
                 ('{"A": 15, "A": 5}', unreadable, unreadable),  # #976 fix-check, Low
                 # changed: readable, and only the VAT account's key counts
                 ('{"A": 5, "B": 15}', unnamed, []), ({"A": 5, "B": 15}, unnamed, []),
                 (f'{{"{VAT_ACCOUNT}": 15, "B": 5}}', unnamed, ["uae_vat_rate_not_standard"]))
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


class TestATypedTaxAmountNeverPostsOnceTheFileIsSigned(unittest.TestCase):
    """Eldon's item 3 on #1027 (Medium): with both files signed, 30.00 typed on net 200.00 posted when
    the books lacked the number, the account file alone was unsigned, changed or missing, or on another
    tax account. A typed row on an account of type Tax, or on one that cannot be read, is refused."""

    _invoice = TestPostingComparesTheRateOnceTheFileIsReviewed._invoice
    _refusals = staticmethod(TestPostingComparesTheRateOnceTheFileIsReviewed._refusals)

    @staticmethod
    def _typed(head=VAT_ACCOUNT, **fields):
        fields = {"rate": 0.0, "charge_type": "Actual", "tax_amount": 30.0,
                  "tax_amount_after_discount_amount": 30.0, **fields}
        return _record(account_head=head, **fields)

    @staticmethod
    def _engine(get_all=None, *, lacks_number=False):
        engine = _Engine()
        if get_all:
            engine.db.get_all = get_all
        elif lacks_number:  # the books lack the number 2210, as after the engine's own UAE set-up
            engine.db.get_all = lambda doctype, filters, fields: (
                [] if "account_number" in filters else _Site().db.get_all(doctype, filters, fields))
        return engine

    def _account_path(self):
        return rates.search_roots()[0] / account.ACCOUNT_FILE

    def test_each_case_eldon_named_is_refused(self):
        refused = ["uae_vat_account_not_in_books"]  # line 3 of the read at b2122741: the reason itself
        use_signed_vat_copy(self)
        self.assertEqual(self._refusals(self._invoice(taxes=[self._typed()]), self._engine(lacks_number=True)),
                         refused)  # the books lack the number
        engine_set_up = self._invoice(taxes=[self._typed("VAT 5% - SC")])
        self.assertEqual(self._refusals(engine_set_up, self._engine(lacks_number=True)), refused)
        # Another tax account, no row on the VAT account: its own reason (Eldon's item 1 on #1049).
        self.assertEqual(self._refusals(engine_set_up), [account.ROW_MISSING])
        beside = self._invoice(taxes=[_vat_row(), self._typed("VAT 5% - SC")])
        # Also beside a correct 5 % row, since rows "3, 5" of the read of #1027 with words of their own.
        self.assertEqual(self._refusals(beside), [account.TYPED_BESIDE_VAT])
        for state in ("unsigned", "changed", "missing"):  # the account file alone
            with self.subTest(state=state):
                if state == "unsigned":
                    use_signed_vat_copy(self, account=False)
                else:
                    use_signed_vat_copy(self)
                    path = self._account_path()
                    path.write_text(path.read_text() + " ") if state == "changed" else path.unlink()
                self.assertIsNone(account.signed_accounts())
                unnamed = [account.NOT_PERCENTAGE]  # no account named: not the books' fault
                self.assertEqual(self._refusals(self._invoice(taxes=[self._typed()])), unnamed)
                self.assertEqual(self._refusals(engine_set_up), unnamed)

    def test_an_account_that_cannot_be_read_is_refused(self):
        # Changed by "OO: A": still refused, with the words of an account without a type.
        use_signed_vat_copy(self)
        refused = [account.UNTYPED]
        site = _Site().db.get_all

        def failing(doctype, filters, fields):
            if "name" in filters:
                raise RuntimeError("the database is gone")
            return site(doctype, filters, fields)
        for get_all in (failing,
                        lambda doctype, filters, fields: [] if "name" in filters else site(doctype, filters, fields),
                        lambda doctype, filters, fields: [{**row, "company": "Other Co"} for row in
                                                          site(doctype, filters, fields)] if "name" in filters
                        else site(doctype, filters, fields),
                        lambda doctype, filters, fields: [{**row, "account_type": 7} for row in
                                                          site(doctype, filters, fields)] if "name" in filters
                        else site(doctype, filters, fields)):
            with self.subTest(get_all=get_all):
                freight = self._typed("Freight - SC")
                self.assertEqual(self._refusals(self._invoice(taxes=[freight, _vat_row()]), self._engine(get_all)),
                                 refused)  # refused, also beside a right VAT row
        self.assertEqual(self._refusals(self._invoice(taxes=[self._typed("Unknown - SC")])), refused)
        self.assertEqual(self._refusals(self._invoice(taxes=[self._typed("Unknown - SC")]), _Engine()), refused)
        blank_kind = self._invoice(taxes=[self._typed("VAT 5% - SC", charge_type=None)])
        self.assertEqual(self._refusals(blank_kind), [account.ROW_MISSING])  # a blank kind is typed (item 1, #1049)

    def test_freight_and_fees_still_post_and_unsigned_files_change_nothing(self):
        zero = [_item(custom_vat_category="Z")]
        typed_vat = self._invoice(taxes=[self._typed()])
        typed_other = self._invoice(taxes=[self._typed("VAT 5% - SC")])
        for doc in (typed_vat, typed_other):  # today's files: posting unchanged ("EE: A")
            self.assertEqual(self._refusals(doc), [])
            facts.check_before_posting(doc, frappe_module=_Engine())
        use_signed_vat_copy(self)
        freight = self._typed("Freight - SC", tax_amount=50.0, tax_amount_after_discount_amount=50.0)
        self.assertEqual(self._refusals(self._invoice(items=zero, taxes=[freight])), [])  # "V: B"
        self.assertEqual(self._refusals(self._invoice(taxes=[freight, _vat_row()])), [])
        fee = self._typed("Fees - SC", charge_type="")
        self.assertEqual(self._refusals(self._invoice(taxes=[fee, _vat_row()])), [])
        # Changed by "OO: A" (was a known limit of ADR-0148): an account with a blank type refuses.
        site = _Site().db.get_all
        for blank in ("", None):
            def blank_type(doctype, filters, fields, blank=blank):
                rows = site(doctype, filters, fields)
                return [{**row, "account_type": blank} for row in rows] if "name" in filters else rows
            with self.subTest(blank=blank):
                self.assertEqual(self._refusals(self._invoice(taxes=[self._typed("Freight - SC"), _vat_row()]),
                                                self._engine(blank_type)), [account.UNTYPED])
        with self.assertRaises(ValueError) as caught:  # posting itself refuses, in the label's words
            facts.check_before_posting(typed_other, frappe_module=_Engine())
        self.assertIn(DOCUMENT_LABELS[account.ROW_MISSING][1], str(caught.exception))  # item 1 on #1049

    def test_the_amount_fields_and_unreadable_values(self):
        # Eldon's items 8 and 17 on #1027: only tax_amount set; an amount or a rate that cannot be read.
        vat_file = use_signed_vat_copy(self)
        refused = [account.ROW_MISSING]  # no row on the VAT account (Eldon's item 1 on #1049)
        only_tax_amount = self._typed("VAT 5% - SC", tax_amount_after_discount_amount=None)
        self.assertEqual(self._refusals(self._invoice(taxes=[only_tax_amount])), refused)
        unreadable = self._typed("VAT 5% - SC", tax_amount="thirty", tax_amount_after_discount_amount=None)
        self.assertEqual(self._refusals(self._invoice(taxes=[unreadable])), refused)
        vat_file.unlink()  # the VAT file missing: a pinned, signed rate cannot be used
        five = _record(rate="five", account_head="Freight - SC", charge_type="On Net Total")
        self.assertEqual(self._refusals(self._invoice(items=[_item(custom_vat_category="Z")], taxes=[five])),
                         ["uae_standard_rate_unavailable"])
        self.assertTrue(account.carries_rate(self._invoice(taxes=[five])))
        self.assertEqual(self._refusals(self._invoice(taxes=[unreadable])), ["uae_standard_rate_unavailable"])


class TestOnlyTheVatSitsOnATaxAccountOnceSigned(unittest.TestCase):
    """Eldon's side's second read of #1027 (High): a second tax as a percentage, a share or an amount
    per piece on another account of type Tax, beside a right VAT row, is refused once signed."""

    _invoice = TestPostingComparesTheRateOnceTheFileIsReviewed._invoice
    _refusals = staticmethod(TestPostingComparesTheRateOnceTheFileIsReviewed._refusals)

    @staticmethod
    def _row(head="VAT 5% - SC", kind="On Net Total", rate=7.0, amount=14.0, **fields):
        return _record(account_head=head, charge_type=kind, rate=rate, tax_amount=amount,
                       tax_amount_after_discount_amount=amount, **fields)

    def _cases(self):
        keyed = _item(item_tax_rate='{"VAT 5% - SC": 15}')
        return {
            "7 % on another Tax account": ([_item()], [_vat_row(), self._row()]),
            "15 % beside a VAT row at 0 %": ([_item(custom_vat_category="Z")], [_vat_row(0.0, 0.0), self._row(rate=15.0)]),
            "share of another row": ([_item()], [_vat_row(), self._row(kind="On Previous Row Amount", row_id=1)]),
            "rate only in item_tax_rate": ([keyed], [_vat_row(), self._row(rate=0.0, amount=30.0)]),
            "account that cannot be read": ([_item()], [_vat_row(), self._row("Unknown - SC")]),
        }

    def test_refused_once_signed_and_unchanged_while_unsigned(self):
        for name, (items, taxes) in self._cases().items():
            with self.subTest(name=name, signed=False):
                self.assertEqual(self._refusals(self._invoice(items=items, taxes=taxes)), [])
        use_signed_vat_copy(self)
        for name, (items, taxes) in self._cases().items():
            with self.subTest(name=name, signed=True):
                self.assertEqual(self._refusals(self._invoice(items=items, taxes=taxes)), [account.OTHER_TAX])
        wrong = self._invoice(taxes=[_vat_row(15.0, 30.0), self._row()])
        self.assertEqual(self._refusals(wrong), ["uae_vat_rate_not_standard", account.OTHER_TAX])
        # An amount per piece is judged as typed since the own-account slice: its own code, only that one.
        per_piece = self._invoice(taxes=[_vat_row(), self._row(kind="On Item Quantity", rate=2.0, amount=4.0)])
        self.assertEqual(self._refusals(per_piece), [account.TYPED_BESIDE_VAT])

    def test_other_types_a_key_without_a_row_and_the_vat_alone_still_post(self):
        use_signed_vat_copy(self)
        for name, (items, taxes) in {
            "7 % freight on Chargeable": ([_item()], [_vat_row(), self._row("Freight - SC")]),
            "key without a row": ([_item(item_tax_rate=f'{{"VAT 5% - SC": 15, "{VAT_ACCOUNT}": 5}}')], [_vat_row()]),
            "row at 0 without an amount": ([_item()], [_vat_row(), self._row(rate=0.0, amount=0.0)]),
            "row at 7 % whose lines say 0": ([_item(item_tax_rate=f'{{"VAT 5% - SC": 0, "{VAT_ACCOUNT}": 5}}')],
                                             [_vat_row(), self._row(amount=0.0)]),
            "VAT alone": ([_item()], [_vat_row()]),
        }.items():
            with self.subTest(name=name):
                self.assertEqual(self._refusals(self._invoice(items=items, taxes=taxes)), [])
        arabic, english = DOCUMENT_LABELS[account.OTHER_TAX]
        self.assertIn(account.OTHER_TAX, UNREVIEWED_ARABIC_LABELS)
        self.assertNotIn("2210", english)
        self.assertTrue(arabic.strip())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestTheRulesStamp(unittest.TestCase):
    """CMP-046 slice 3e (ADR-0177): posting stamps what its own rate check read, and how it ended,
    from that same read; a stamp the caller sent is overwritten."""

    KEYS = {"stampVersion", "source", "packId", "version", "contentDigest", "publishId", "pinSeq",
            "packFileSha256", "rateCheck", "rateFile", "accountFile"}
    NOT_READ = {"state": "not_read", "version": None, "sha256": None, "signed": False}

    def setUp(self):
        routing._load_ae_pack.cache_clear()
        self.addCleanup(routing._load_ae_pack.cache_clear)

    def _invoice(self, **changes):
        doc = _posted(docstatus=0, custom_uae_rules_stamp='{"rateCheck":"checked"}', **changes)
        doc.meta = mock.Mock(has_field=lambda name: True)
        return doc

    def _untaxed(self):
        return self._invoice(items=[_item(custom_vat_category="Z")], taxes=[], total_taxes_and_charges=0.0)

    def _stamp(self, doc=None):
        doc = doc or self._invoice()
        facts.check_before_posting(doc, frappe_module=_Engine())
        text = doc.custom_uae_rules_stamp
        stamp = json.loads(text)
        self.assertEqual(text, json.dumps(stamp, sort_keys=True, separators=(",", ":")))  # canonical
        self.assertEqual(set(stamp), self.KEYS)
        for word in ("/", "\\", "Synthetic", "TEST-ONLY", "compliance"):  # no path, name or sign-off
            self.assertNotIn(word, text)
        return stamp

    def test_today_the_repo_pack_and_both_unsigned_files_say_not_checked(self):
        self.assertEqual(self._stamp(), {
            "stampVersion": 1, "source": "repo", "packId": "ae", "version": "0.1.0", "contentDigest": None,
            "publishId": None, "pinSeq": None, "packFileSha256": _sha(AE_PACK),
            "rateCheck": "not_checked_rate_file_unsigned",
            "rateFile": {"version": "0.1.0", "sha256": rates.PINNED_FILES["AE"][1], "signed": False},
            "accountFile": self.NOT_READ})

    def test_both_files_signed_stamp_the_bytes_the_check_read(self):
        vat_copy = use_signed_vat_copy(self)
        account_copy = rates.search_roots()[0] / account.ACCOUNT_FILE
        stamp = self._stamp()
        self.assertEqual(stamp["rateCheck"], "checked")
        self.assertEqual(stamp["rateFile"], {"version": json.loads(vat_copy.read_bytes())["version"],
                                             "sha256": _sha(vat_copy), "signed": True})
        self.assertEqual(stamp["accountFile"], {"state": "read", "version": account.PINNED_ACCOUNT_FILE[0],
                                                "sha256": _sha(account_copy), "signed": True})
        untaxed = self._stamp(self._untaxed())
        self.assertEqual((untaxed["rateCheck"], untaxed["accountFile"]), ("checked_no_rate_on_invoice", self.NOT_READ))

    def test_every_state_that_still_posts_has_its_own_word(self):
        with mock.patch.object(rates, "search_roots", return_value=[Path("/nonexistent-c301")]):
            stamp = self._stamp()  # pin unsigned, but no file at all: not "unsigned"
        self.assertEqual((stamp["rateCheck"], stamp["rateFile"]),
                         ("rate_file_unusable", {"version": None, "sha256": None, "signed": False}))
        with mock.patch.object(routing, "_load_ae_pack", return_value=_pack(taxCodesRef="pending:x")):
            self.assertEqual(self._stamp()["rateCheck"], "rate_file_unusable")  # wrongly referenced
        vat_copy = use_signed_vat_copy(self, vat_file=False)  # only the account file signed
        stamp = self._stamp()  # the bytes read are not the pinned file
        self.assertEqual(stamp["rateCheck"], "rate_file_unusable")
        self.assertEqual(stamp["rateFile"], {"version": None, "sha256": _sha(vat_copy), "signed": False})
        use_signed_vat_copy(self)  # VAT at 0 % beside 7 % on a fee account: no VAT rate was compared
        zero = self._invoice(items=[_item(custom_vat_category="Z")], total_taxes_and_charges=0.0,
                             taxes=[_vat_row(0.0, 0.0), _record(account_head="Fees - SC", charge_type="On Net Total",
                                                                rate=7.0, tax_amount=0.0,
                                                                tax_amount_after_discount_amount=0.0)])
        self.assertEqual(self._stamp(zero)["rateCheck"], "checked_no_rate_on_invoice")
        use_signed_vat_copy(self, [period(start="2027-01-01")])
        self.assertEqual(self._stamp(self._untaxed())["rateCheck"], "no_rate_in_force")
        vat_copy = use_signed_vat_copy(self)
        vat_copy.write_bytes(vat_copy.read_bytes() + b" ")  # changed after the sign-off
        stamp = self._stamp(self._untaxed())
        self.assertEqual((stamp["rateCheck"], stamp["rateFile"]),
                         ("rate_file_unusable", {"version": None, "sha256": _sha(vat_copy), "signed": False}))
        vat_copy.unlink()
        stamp = self._stamp(self._untaxed())
        self.assertEqual((stamp["rateCheck"], stamp["rateFile"]),
                         ("rate_file_unusable", {"version": None, "sha256": None, "signed": False}))

    def _freight(self):
        """Untaxed, with a typed freight row on a Chargeable account: the account file is read, and
        the invoice posts ("V: B")."""
        freight = _record(rate=0.0, account_head="Freight - SC", charge_type="Actual", tax_amount=50.0)
        return self._invoice(items=[_item(custom_vat_category="Z")], taxes=[freight])

    def test_signed_is_true_only_when_the_pin_says_signed_too(self):
        # Review M1 (c301): each file says "reviewed", and its pin says unsigned.
        vat_copy = use_signed_vat_copy(self)
        trust(self, vat_copy, signed=False)
        stamp = self._stamp()
        self.assertEqual(stamp["rateCheck"], "not_checked_rate_file_unsigned")
        self.assertEqual(stamp["rateFile"], {"version": json.loads(vat_copy.read_bytes())["version"],
                                             "sha256": _sha(vat_copy), "signed": False})
        vat_copy = use_signed_vat_copy(self)
        account_copy = rates.search_roots()[0] / account.ACCOUNT_FILE
        trust_account(self, account_copy, signed=False)
        stamp = self._stamp(self._freight())
        self.assertEqual(stamp["rateCheck"], "checked_no_rate_on_invoice")
        self.assertEqual(stamp["accountFile"], {"state": "read", "sha256": _sha(account_copy), "signed": False,
                                                "version": json.loads(account_copy.read_bytes())["version"]})

    def test_an_account_file_that_is_not_the_pinned_file_has_its_own_word(self):
        # Review L2 (c301): it was stamped "read".
        use_signed_vat_copy(self)
        account_copy = rates.search_roots()[0] / account.ACCOUNT_FILE
        self.assertEqual(self._stamp(self._freight())["accountFile"]["signed"], True)
        account_copy.write_bytes(account_copy.read_bytes() + b" ")
        stamp = self._stamp(self._freight())  # still posts, as before
        self.assertEqual(stamp["accountFile"], {"state": "not_the_pinned_file", "version": None,
                                                "sha256": _sha(account_copy), "signed": False})

    def test_an_unreadable_pack_stamps_no_pack_and_no_rate_file(self):
        with mock.patch.object(routing, "_load_ae_pack", side_effect=OSError("gone")):
            stamp = self._stamp()
        self.assertEqual((stamp["packId"], stamp["version"], stamp["packFileSha256"], stamp["rateCheck"]),
                         (None, None, None, "pack_unreadable"))
        self.assertEqual(stamp["rateFile"], {"version": None, "sha256": None, "signed": False})

    def test_the_stamp_reads_no_file_of_its_own(self):
        read = []
        real = Path.read_bytes

        def counted(path):
            read.append(path.name)
            return real(path)

        with mock.patch.object(Path, "read_bytes", counted):
            self._stamp()
            self._stamp()
        # The pack once per process (the check's own cached read), the rate file once per posting.
        self.assertEqual(read, ["pack.json", "vat_treatments.json", "vat_treatments.json"])

    def test_a_refused_invoice_gets_no_stamp(self):
        doc = self._invoice(custom_uae_supply_date=None)
        with self.assertRaises(ValueError):
            facts.check_before_posting(doc, frappe_module=_Engine())
        self.assertEqual(doc.custom_uae_rules_stamp, '{"rateCheck":"checked"}', "the save is refused as a whole")

    def test_the_builder_takes_only_known_forms(self):
        sha = "a" * 64
        good = {"rateCheck": [{"state": "checked"}], "pack": [{"packId": "ae", "version": "0.1.0", "sha256": sha}],
                "accountFile": [{"state": "read", "version": "0.2.0", "sha256": sha, "signed": True}]}
        self.assertLess(len(rules_stamp.build(good)), rules_stamp.MAX_CHARS)
        for broken in ({"rateCheck": []}, {"rateCheck": [{"state": "checked"}] * 2},
                       {"rateCheck": [{"state": "fine"}]},
                       {"pack": [{"packId": "ae", "version": "1" * 10 + ".0.0", "sha256": sha}]},
                       {"pack": [{"packId": "<b>", "version": "0.1.0", "sha256": sha}]},
                       {"pack": [{"packId": "ae", "version": "0.1.0", "sha256": "/srv/" + sha}]},
                       {"accountFile": [{"state": "guessed"}]}):
            with self.subTest(broken=broken), self.assertRaises(rules_stamp.StampNotWritten):
                rules_stamp.build({**good, **broken})
        signed = {"state": "read", "version": "0.2.0", "sha256": sha, "signed": True}
        # Review L1 (c301): a read that changed during the check stamps no identity, even when one
        # of its reads was signed.
        for reads, state in (([{"state": "not_found"}], "not_found"), ([{"state": "unreadable"}], "unreadable"),
                             ([signed, {**signed, "sha256": "b" * 64}], "changed_during_check"),
                             ([signed, {"state": "not_found"}], "changed_during_check"),
                             ([signed, {**signed, "state": "not_the_pinned_file"}], "changed_during_check")):
            with self.subTest(reads=reads):
                stamp = json.loads(rules_stamp.build({**good, "accountFile": reads}))
                self.assertEqual(stamp["accountFile"], {"state": state, "version": None, "sha256": None,
                                                        "signed": False})
        with mock.patch.object(rules_stamp, "MAX_CHARS", 100), self.assertRaises(rules_stamp.StampNotWritten):
            rules_stamp.build(good)  # a very long value is refused, never cut

    def test_the_account_reader_says_what_it_found(self):
        seen = {}
        self.assertIsNone(account.signed_accounts(roots=[Path("/nonexistent-c301")], seen=seen))
        self.assertIsNone(account.signed_accounts(seen=seen))  # the shipped file: pinned, unsigned
        self.assertEqual(seen["accountFile"], [
            {"state": "not_found", "sha256": None, "version": None, "signed": False},
            {"state": "read", "sha256": account.PINNED_ACCOUNT_FILE[1], "version": account.PINNED_ACCOUNT_FILE[0],
             "signed": False}])


if __name__ == "__main__":
    unittest.main()
