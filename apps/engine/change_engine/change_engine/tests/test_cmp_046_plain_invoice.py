"""CMP-046, card 32: a UAE company without a TRN prints an invoice that carries no VAT as a plain invoice,
locked as ``plain_invoice_ae``: no "Tax Invoice", no tax number line, no VAT column, rate or VAT total.
The copy made at posting decides. Synthetic data only.
"""

from __future__ import annotations

from decimal import Decimal
import json
import os
import re
from types import SimpleNamespace
import unittest
from unittest import mock

from change_engine.print_formats import document_layout as layout
from change_engine.print_formats import uae_invoice_routing as routing
from change_engine.print_formats import uae_party_facts as parties
from change_engine.print_formats.branded_documents import render_branded_uae_plain_invoice_html
from change_engine.print_formats.document_labels import ALL_LABELS, DOCUMENT_LABELS, UnreviewedArabicLabelError
from change_engine.i18n.document_label_catalogue import CATALOGUE_PATH
from change_engine.tests.test_cmp_046_uae_tax_invoice import _ENV_PATCH, _Site, _item, _pack, _posted
from change_engine.tests.test_cmp_046_vat_rate_file import use_signed_vat_copy
from change_engine.tests.test_cmp_046_vat_rate_print import render_frappe_sales_invoice_html as print_page

KIND = "plain_invoice_ae"
BUYER_TRN = "100000000000099"  # on the posted invoice (``tax_id``): never printed on this page
FORBIDDEN_LABELS = ("vat_rate", "vat_category", "total_vat_amount", "total_taxable_amount", "trn",
                    "vat_number")
# PR 1186 review M1, M2: the plain page's own words for each case it refuses, one list for the draft and the page.
PLAIN_LIST = ("uae_plain_invoice_currency_unsupported", "uae_plain_invoice_note_unsupported",
              "uae_plain_invoice_terms_unsupported", "uae_plain_invoice_amendment_reason_unsupported",
              "uae_plain_invoice_item_discount_unsupported", "uae_plain_invoice_cash_discount_unsupported",
              "uae_plain_invoice_line_discount_too_large", "uae_plain_invoice_line_amount_disagrees",
              "uae_plain_invoice_line_decimals_unsupported", "uae_plain_invoice_line_below_zero",
              "uae_plain_invoice_exemption_reason_unsupported", "uae_plain_invoice_advance_unsupported",
              "uae_plain_invoice_deliveries_unsupported", "uae_plain_invoice_rounded_total_unsupported")
POSTED = "uae_plain_invoice_posted_way_out"  # last: what can still be done once the invoice is posted
WORDS = "uae_plain_invoice_title_words"  # PR 1186 review Low 4
NEW_LABELS = ("plain_invoice_title", "uae_plain_invoice_not_released", "uae_plain_invoice_details_disagree",
              "uae_plain_invoice_posts_but_will_not_print", "uae_plain_invoice_will_not_print", *PLAIN_LIST,
              POSTED, WORDS)
# The tax invoice's own refusals of the cases above: never on the plain page (PR 1186 review M1, M2).
TAX_WORDS = ("uae_tax_invoice_currency_unsupported", "uae_tax_note_unsupported", "uae_terms_unsupported",
             "uae_amendment_reason_unsupported", "uae_item_discount_unsupported", "uae_rounded_total_unsupported",
             "uae_advance_allocated_unsupported", "uae_several_deliveries_unsupported",
             "uae_tax_invoice_supplier_not_in_uae", "uae_plain_invoice_content_unsupported")


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


# A document discount on the net total, spread onto the line by the engine (as in the UAE tax invoice tests).
SPREAD = {"net_total": 180.0, "grand_total": 180.0, "discount_amount": 20.0, "apply_discount_on": "Net Total",
          "items": [_item(net_amount=180.0, distributed_discount_amount=20.0)]}


def _no_vat(**changes) -> SimpleNamespace:
    # A company without a TRN: a draft save fills the invoice's own field from its record, so it is blank
    # (posting refuses another one, ``uae_supplier_trn_not_current``).
    return _posted(**{"taxes": [], "total_taxes_and_charges": 0.0, "grand_total": 200.0, "company_tax_id": "",
                      **changes})


def _copy_without_trn(doc: SimpleNamespace) -> SimpleNamespace:
    """The copy posting makes for a company without a TRN (``uae_party_facts``)."""
    setattr(doc, parties.PARTY_FACTS_FIELD, parties.party_copy(_Site(trn=""), doc))
    return doc


def _plain_payload(**changes) -> dict:
    line = {"item_code": "ITEM-1", "description": "Office chair", "quantity": "2", "unit_price": "100.00",
            "discount": "0.00", "vat_rate": "0.00", "vat_category": "", "line_net_amount": "200.00"}
    party = {"name": "Synthetic Trading LLC", "vat_number": None,
             "address": {"street": "Street 1", "city": "Dubai", "country_code": "AE"}}
    data = {"invoice_id": "SYNTH-AE-1", "issue_date": "2026-12-10", "currency": "AED",
            "transaction_type": "invoice", "seller": party, "buyer": {**party, "name": "Sample Buyer LLC"},
            "lines": [line],
            "totals": {"total_taxable_amount": "200.00", "total_vat_amount": "0.00", "grand_total": "200.00"}}
    data.update(changes)
    return data


class _Case(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(routing, "_load_ae_pack", return_value=_pack())
        patcher.start()
        self.addCleanup(patcher.stop)
        use_signed_vat_copy(self)

    def _codes(self, doc, site=None):
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
            print_page(doc, frappe_module=site or _Site(trn=""))
        return caught.exception.codes


class TestThePlainPage(_Case):
    def test_an_invoice_without_vat_prints_as_a_locked_plain_invoice_in_both_languages(self):
        page = print_page(_no_vat(), frappe_module=_Site(trn=""))
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])
        self.assertIn(f'data-document-kind="{KIND}"', page)
        for ar, en in (ALL_LABELS["plain_invoice_title"], ALL_LABELS["grand_total"], ALL_LABELS["seller"]):
            self.assertIn(ar, page)
            self.assertIn(en, page)
        self.assertIn("200.00 AED", page)
        self.assertIn('<html lang="ar" dir="rtl">', page)

    def test_nothing_on_the_page_says_tax_invoice_tax_number_or_vat(self):
        page = print_page(_no_vat(), frappe_module=_Site(trn=""))
        self.assertNotIn("%", page.partition("</style>")[2])  # no rate; the stylesheet has widths
        for words in ("Tax Invoice", "فاتورة ضريبية", BUYER_TRN):
            self.assertNotIn(words, page)
        for key in FORBIDDEN_LABELS:
            for words in ALL_LABELS[key]:
                with self.subTest(key=key, words=words):
                    self.assertNotIn(words, page)

    def test_the_copy_made_at_posting_decides_not_the_live_company(self):
        doc = _copy_without_trn(_no_vat())
        page = print_page(doc, frappe_module=_Site())  # the company has a TRN since
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])
        self.assertNotIn("100000000000003", page)

    def test_the_way_out_promises_a_plain_invoice_only_while_the_company_has_no_trn(self):  # PR 1186 fix-check Low
        # Still without a TRN at posting: the amended invoice prints plain.
        page = print_page(_copy_without_trn(_no_vat(amended_from="SYNTH-AE-0")), frappe_module=_Site(trn=""))
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])
        # A TRN on the record since: the amended invoice takes it at posting and never prints plain.
        doc = _no_vat(amended_from="SYNTH-AE-0", company_tax_id="100000000000003")
        setattr(doc, parties.PARTY_FACTS_FIELD, parties.party_copy(_Site(), doc))
        self.assertFalse(set(self._codes(doc, _Site())) & set(NEW_LABELS))
        # So the words make it a condition, in both languages, on every refusal that ends with them.
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
            print_page(_no_vat(currency="USD"), frappe_module=_Site(trn=""))
        self.assertEqual(caught.exception.codes[-1], POSTED)
        ar, en = ALL_LABELS[POSTED]
        for words, condition in ((en, "only if the company still has no TRN when it is posted"),
                                 (ar, "إلا إذا بقيت الشركة بلا رقم تسجيل ضريبي عند ترحيلها")):
            self.assertIn(condition, words)
        self.assertIn(en, caught.exception.message_en)
        self.assertIn(ar, caught.exception.message_ar)

    def test_an_invoice_that_carries_vat_never_gets_this_page(self):
        # Imported here: that module needs the engine's test dependencies (``guarded_apply``), the page does not.
        from change_engine.tests.test_cmp_046_party_facts import CARRIES_VAT

        for name, changes in CARRIES_VAT.items():
            if "items" in changes:
                changes = {"items": [_item(**vars(item)) for item in changes["items"]]}
            doc = _no_vat(**changes)
            with self.subTest(case=name):
                with self.assertRaises(ValueError) as caught:  # an unreadable amount: the converter refuses
                    print_page(_copy_without_trn(doc), frappe_module=_Site(trn=""))
                codes = getattr(caught.exception, "codes", ())
                self.assertFalse(set(codes) & set(NEW_LABELS))

    def test_notes_stay_refused_in_the_words_of_their_company(self):
        # A note never holds a copy (posting writes none), so the copy cannot choose its words: the invoice's own
        # company TRN and its VAT do, for the words only; it is refused either way (PR 1186 review M1).
        note = {"is_return": 1, "return_against": "SYNTH-AE-0"}
        self.assertEqual(self._codes(_no_vat(**note)), ("uae_plain_invoice_note_unsupported",))
        self.assertEqual(self._codes(_posted(**note), _Site()), ("uae_tax_note_unsupported",))
        self.assertEqual(self._codes(_no_vat(**note, company_tax_id="100000000000003"), _Site()),
                         ("uae_tax_note_unsupported",))
        # A note that holds a copy without a TRN all the same (posting never writes one) takes the plain path, and
        # its list names it; no "cancel and amend" sentence for a note.
        self.assertEqual(self._codes(_copy_without_trn(_no_vat(**note))), ("uae_plain_invoice_note_unsupported",))

    def test_what_the_plain_page_cannot_show_is_refused_not_dropped(self):
        for code, changes in PLAIN_CASES.items():
            with self.subTest(code=code):
                codes = self._codes(_no_vat(**changes))
                self.assertEqual(codes, (code, POSTED))
        self.assertIn("uae_buyer_details_missing", self._codes(_no_vat(customer_address=None)))

    def test_a_case_shows_the_plain_words_never_the_tax_invoice_words(self):
        doc = _no_vat(**{k: v for changes in PLAIN_CASES.values() for k, v in changes.items() if k != "items"},
                      items=[_item(discount_amount=5.0, delivery_note="DN-1"), _item(delivery_note="DN-2")])
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
            print_page(doc, frappe_module=_Site(trn=""))
        codes = caught.exception.codes
        self.assertEqual(codes[-1], POSTED)
        self.assertFalse(set(codes) & set(TAX_WORDS))
        self.assertGreaterEqual(len(codes), 8)
        for text in (caught.exception.message_en, caught.exception.message_ar):
            self.assertNotIn("tax invoice", text.lower())
            self.assertNotIn("فاتورة ضريبية", text)

    def test_the_company_must_be_in_the_uae_also_without_any_country(self):
        # The tax invoice's own check is not run on the plain path; its rule is kept in the plain words. A copy
        # without the UAE is not read (``uae_party_facts_missing``), so this is the rule on its own.
        doc = _copy_without_trn(_no_vat())
        copy = json.loads(getattr(doc, parties.PARTY_FACTS_FIELD))
        copy["seller"]["country_code"] = ""
        setattr(doc, parties.PARTY_FACTS_FIELD, json.dumps(copy))
        self.assertEqual(self._codes(doc), (parties.MISSING,))
        seller = {**copy["seller"], "address": {**copy["seller"]["address"], "country_code": ""}}
        payload = {"seller": seller, "buyer": copy["buyer"]}
        self.assertEqual(routing._plain_refusals(_no_vat(), payload), ["uae_supplier_address_not_in_uae", POSTED])
        self.assertEqual(routing._plain_refusals(_no_vat(), {**payload, "seller": copy["seller"]}), [])

    def test_a_name_holding_the_tax_invoice_title_is_refused_in_true_words(self):  # PR 1186 review Low 4
        doc = _copy_without_trn(_no_vat())
        copy = json.loads(getattr(doc, parties.PARTY_FACTS_FIELD))
        copy["buyer"]["name"] = "Tax Invoice Ltd"
        setattr(doc, parties.PARTY_FACTS_FIELD, json.dumps(copy))
        for name, case in (("customer", doc), ("item", _no_vat(items=[_item(item_name="Tax Invoice pad")])),
                           ("Arabic", _no_vat(items=[_item(item_name="دفتر فاتورة ضريبية")]))):
            with self.subTest(name):
                self.assertEqual(self._codes(case), (WORDS, POSTED))
        # Another problem beside them keeps the general words.
        with mock.patch.object(layout, "verify_locked_layout", return_value=[
                layout.forbidden_words_problem("Tax Invoice"), "region 'lines' lacks a label"]):
            self.assertEqual(self._codes(_no_vat()), ("uae_plain_invoice_details_disagree",))

    def test_the_supplier_in_the_copy_is_checked(self):
        for code, address in (("uae_supplier_details_missing", {"street": "", "city": "", "district": ""}),
                              ("uae_supplier_address_not_in_uae", {"country_code": "QA"})):
            doc = _copy_without_trn(_no_vat())
            copy = json.loads(getattr(doc, parties.PARTY_FACTS_FIELD))
            copy["seller"]["address"].update(address)
            setattr(doc, parties.PARTY_FACTS_FIELD, json.dumps(copy))
            with self.subTest(code=code):
                self.assertIn(code, self._codes(doc))

    def _discounted(self, basis, **changes):
        return _no_vat(**{**SPREAD, "apply_discount_on": basis, **changes})

    @staticmethod
    def _numbers(page):
        rows = re.findall(r'<th class="tot-en">([^<]+)</th>', page)
        totals = re.findall(r'<td class="tot-val"><bdi dir="ltr">([0-9.]+) AED</bdi></td>', page)
        cells = re.findall(r'<td class="num-col"><bdi dir="ltr">([0-9.]+)</bdi></td>', page)
        lines = [tuple(map(Decimal, cells[i:i + 5])) for i in range(0, len(cells), 5)]  # no, qty, price, disc, amt
        return list(zip(rows, totals)), lines

    def test_an_invoice_discount_on_the_grand_total_posts_and_prints_and_adds_up(self):
        # Imported here: those modules need the engine's test dependencies (``guarded_apply``).
        from change_engine.print_formats import uae_invoice_facts as facts
        from change_engine.tests.test_cmp_046_invoice_facts import _Invoice
        from change_engine.tests.test_cmp_046_party_facts import _NoTrn

        here = {"docstatus": 0, "company": "Gulf LLC", "company_address": "Dubai office",
                "customer_address": "Dubai office"}  # the posting fakes' company, without a TRN
        doc = _Invoice(**{**vars(self._discounted("Grand Total")), **here})
        facts.check_before_posting(doc, frappe_module=_NoTrn())  # posts: nothing refused
        self.assertFalse(json.loads(getattr(doc, parties.PARTY_FACTS_FIELD))["seller"]["vat_number"])
        doc.docstatus = 1
        page = print_page(doc, frappe_module=_Site(trn=""))  # the same document, from the copy posting wrote
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])
        totals, lines = self._numbers(page)
        included = ALL_LABELS["invoice_discount_included"][1]
        self.assertEqual(totals, [(included, "20.00"), ("Grand Total", "180.00")])
        before = sum(quantity * price for _, quantity, price, _, _ in lines)
        self.assertEqual(before - Decimal("20.00"), Decimal("180.00"))  # the lines less the discount: the total
        self.assertEqual(sum(amount for *_, amount in lines), Decimal("180.00"))

    def test_both_bases_print_the_same_page_also_with_an_uneven_spread(self):
        # Three lines of 100.00 and a discount of 10.00, spread as the engine does without a tax row (erpnext
        # 15.129.2 taxes_and_totals.py, apply_discount_amount: 96.67, 96.66 after its rounding step, 96.67).
        items = [_item(item_code=f"ITEM-{n}", qty=1.0, net_amount=net, distributed_discount_amount=share)
                 for n, (net, share) in enumerate(((96.67, 3.33), (96.66, 3.34), (96.67, 3.33)), start=1)]
        uneven = {"net_total": 290.0, "grand_total": 290.0, "discount_amount": 10.0, "items": items}
        cases = {"one line": {}, "three lines": uneven}
        for name, changes in cases.items():
            with self.subTest(name):
                pages = [print_page(self._discounted(basis, **changes), frappe_module=_Site(trn=""))
                         for basis in ("Net Total", "Grand Total")]
                self.assertEqual(pages[0], pages[1])
                totals, lines = self._numbers(pages[1])
                before = sum(quantity * price for _, quantity, price, _, _ in lines)
                self.assertEqual(before - Decimal(totals[0][1]), Decimal(totals[1][1]))
                self.assertEqual(sum(discount for *_, discount, _ in lines), Decimal(totals[0][1]))

    def test_the_tax_invoice_still_refuses_a_discount_on_the_grand_total(self):
        spread = {"net_total": 180.0, "total_taxes_and_charges": 9.0, "grand_total": 189.0, "discount_amount": 21.0,
                  "apply_discount_on": "Grand Total", "items": [_item(net_amount=180.0, distributed_discount_amount=20.0)]}
        self.assertIn("uae_discount_after_vat_unsupported", self._codes(_posted(**spread), _Site()))

    def test_a_discount_that_does_not_add_up_is_refused(self):
        cases = {"the lines do not carry it": {**SPREAD, "apply_discount_on": "Grand Total", "items": [_item()]},
                 "the total does not take it off": {**SPREAD, "apply_discount_on": "Grand Total",
                                                    "grand_total": 200.0, "net_total": 200.0},
                 }
        for name, changes in cases.items():
            with self.subTest(name):
                self.assertEqual(self._codes(_no_vat(**changes)), ("uae_plain_invoice_details_disagree",))
        cash = {**SPREAD, "apply_discount_on": "Grand Total", "is_cash_or_non_trade_discount": 1}
        self.assertEqual(self._codes(_no_vat(**cash)), ("uae_plain_invoice_cash_discount_unsupported", POSTED))
        # A tick without a discount amount prints, as before: the engine takes nothing off.
        page = print_page(_no_vat(is_cash_or_non_trade_discount=1), frappe_module=_Site(trn=""))
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])
        totals = {"total_taxable_amount": "180.00", "total_vat_amount": "0.00", "grand_total": "180.00",
                  "discount_amount": "20.00", "apply_discount_on": "Grand Total"}
        with self.assertRaises(ValueError):  # the line carries none of it, so it is not the engine's spread
            render_branded_uae_plain_invoice_html(_plain_payload(totals=totals))
        # One unit short: ``check_amounts`` allows it on a grand-total basis (for a VAT share); the plain page
        # does not, as on a net-total basis.
        line = {**_plain_payload()["lines"][0], "line_net_amount": "180.01", "distributed_discount_amount": "19.99"}
        for basis in ("Grand Total", "Net Total"):
            with self.subTest(basis), self.assertRaises(ValueError):
                render_branded_uae_plain_invoice_html(_plain_payload(lines=[line], totals={
                    **totals, "total_taxable_amount": "180.01", "grand_total": "180.01", "apply_discount_on": basis}))

    def test_outside_dev_and_test_it_waits_for_its_own_release(self):
        def pack(*templates):
            return {**_pack(), "status": "certified", "printFormats": {"templates": [
                {"kind": kind, "templateRef": ref, "componentId": "x"} for kind, ref in templates]}}

        tax = ("tax_invoice", routing.TEMPLATE_REF)
        plain = ("plain_invoice", routing.PLAIN_TEMPLATE_REF)
        with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "production"}):
            for name, shipped in (("the shipped pack", _pack()), ("the tax invoice released", pack(tax))):
                with self.subTest(name), mock.patch.object(routing, "_load_ae_pack", return_value=shipped):
                    self.assertEqual(self._codes(_no_vat()), ("uae_plain_invoice_not_released",))
            for name, released in (("the plain page alone", pack(plain)), ("both", pack(tax, plain))):
                with self.subTest(name), mock.patch.object(routing, "_load_ae_pack", return_value=released), \
                        self.assertRaises(UnreviewedArabicLabelError):  # its Arabic is not reviewed yet
                    print_page(_no_vat(), frappe_module=_Site(trn=""))
            with mock.patch.object(routing, "_load_ae_pack", return_value=pack(plain)):  # a tax invoice: not
                self.assertEqual(self._codes(_posted(), _Site()), ("uae_tax_invoice_not_released",))


# One case per entry of the plain list (``uae_invoice_facts.plain_blockers``), as posted invoices; the draft and
# posting tests take the same changes (``test_cmp_046_party_facts.TestThePlainDraftIsTold``). The note: above.
HALF_FILS = {"net_total": 0.0, "grand_total": 0.0, "discount_amount": 83.33, "apply_discount_on": "Net Total",
             "items": [_item(qty=2.5, price_list_rate=33.33, rate=33.33, amount=83.33, net_amount=0.0,
                             distributed_discount_amount=83.33)]}
# PR 1186 review Low 2: the engine's line amount half a fils below quantity x price as the page rounds it (2.5 x 33.33 =
# 83.325, stored 83.32), and an exemption reason on a line (a site's own field: none is installed by this repo).
HALF_FILS_AMOUNT = {"net_total": 83.32, "grand_total": 83.32,
                    "items": [_item(qty=2.5, price_list_rate=33.33, rate=33.33, amount=83.32, net_amount=83.32)]}
EXEMPTION_REASON = {"items": [_item(exemption_reason_code="VATEX-AE-1")]}
# PR 1193 review Low 3: a price with 3 decimals (2 x 1.005 = 2.01), and a line below zero beside one above it.
PRICE_DECIMALS = {"net_total": 2.01, "grand_total": 2.01,
                  "items": [_item(qty=2.0, price_list_rate=1.005, rate=1.005, amount=2.01, net_amount=2.01)]}
BELOW_ZERO = {"net_total": 100.0, "grand_total": 100.0,
              "items": [_item(), _item(qty=-1.0, rate=100.0, amount=-100.0, net_amount=-100.0)]}
PLAIN_CASES = {
    "uae_plain_invoice_currency_unsupported": {"currency": "USD"},
    "uae_plain_invoice_terms_unsupported": {"terms": "<p>Pay in 30 days</p>"},
    "uae_plain_invoice_amendment_reason_unsupported": {"custom_amendment_reason": "Corrected"},
    "uae_plain_invoice_item_discount_unsupported": {"items": [_item(discount_amount=5.0)]},
    "uae_plain_invoice_cash_discount_unsupported": {**SPREAD, "is_cash_or_non_trade_discount": 1},
    "uae_plain_invoice_line_discount_too_large": HALF_FILS,
    "uae_plain_invoice_line_amount_disagrees": HALF_FILS_AMOUNT,
    "uae_plain_invoice_line_decimals_unsupported": PRICE_DECIMALS,
    "uae_plain_invoice_line_below_zero": BELOW_ZERO,
    "uae_plain_invoice_exemption_reason_unsupported": EXEMPTION_REASON,
    "uae_plain_invoice_advance_unsupported": {"advances": [SimpleNamespace(allocated_amount=50.0)]},
    "uae_plain_invoice_deliveries_unsupported": {"items": [_item(delivery_note="DN-1"), _item(delivery_note="DN-2")]},
    "uae_plain_invoice_rounded_total_unsupported": {"rounding_adjustment": 0.5},
}


class TestTheLowsOfTheFirstRead(_Case):
    """PR 1186 review Low 3, 5, 6 and Nit 7."""

    def test_a_line_whose_discount_rounds_below_nothing_is_refused_in_its_own_words(self):  # Low 3
        self.assertEqual(self._codes(_no_vat(**HALF_FILS)), ("uae_plain_invoice_line_discount_too_large", POSTED))
        # 2.501 x 33.33 = 83.35833, less 83.36, rounds to 0.00: it prints today and still prints.
        line = _item(qty=2.501, price_list_rate=33.33, rate=33.33, amount=83.36, net_amount=0.0,
                     distributed_discount_amount=83.36)
        page = print_page(_no_vat(**{**HALF_FILS, "discount_amount": 83.36, "items": [line]}),
                          frappe_module=_Site(trn=""))
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])

    def test_hidden_direction_marks_are_left_off_the_plain_page_only(self):  # Low 5
        marks = "\u202e\u202a\u202b\u202c\u202d\u2066\u2067\u2068\u2069\u200b\u2060\ufeff"
        line = {**_plain_payload()["lines"][0], "description": f"Office{marks} chair \u200c\u200d"}
        buyer = {**_plain_payload()["buyer"], "name": "Sample\u202e Buyer LLC"}
        page = render_branded_uae_plain_invoice_html(_plain_payload(lines=[line], buyer=buyer, invoice_id="SYNTH\u202e-1"))
        for mark in marks:
            self.assertNotIn(mark, page)
        self.assertIn("Office chair \u200c\u200d", page)  # the joiners Arabic and Persian text need are kept
        self.assertIn("Sample Buyer LLC", page)

    def test_a_hidden_mark_outside_the_free_texts_is_still_refused(self):  # Low 5: nothing refused before prints
        line = _plain_payload()["lines"][0]
        cases = {"currency": {"currency": "AED\u200b"},
                 "quantity": {"lines": [{**line, "quantity": "2\u200b"}]},
                 "VAT category": {"lines": [{**line, "vat_category": "\u200b"}]},
                 "supplier TRN": {"seller": {**_plain_payload()["seller"], "vat_number": "\u200b"}},
                 "issue date": {"issue_date": "2026-12-10\u202e"}}
        for name, change in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                render_branded_uae_plain_invoice_html(_plain_payload(**change))

    def _with_copy(self, change):
        doc = _copy_without_trn(_no_vat())
        copy = json.loads(getattr(doc, parties.PARTY_FACTS_FIELD))
        change(copy)
        setattr(doc, parties.PARTY_FACTS_FIELD, json.dumps(copy, ensure_ascii=False))
        return doc

    def test_a_country_holding_a_hidden_mark_prints_without_it(self):  # PR 1186 review Low 1
        def change(copy):
            copy["seller"]["address"]["country_code"] = "AE\u2066\u061c"
            copy["buyer"]["address"]["country_code"] = "Q\u202eA\u200b"
        page = print_page(self._with_copy(change), frappe_module=_Site(trn=""))
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])
        for mark in "\u2066\u061c\u202e\u200b":
            self.assertNotIn(mark, page)
        self.assertIn("Street 1, Dubai, QA", page)

    def test_the_arabic_letter_mark_is_left_off_but_the_non_joiner_is_kept(self):  # PR 1186 review Nit
        name = "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645 Trading"  # a Persian word that needs U+200C

        def change(copy):
            copy["buyer"]["name"] = "Sample\u061c Buyer LLC"
            copy["buyer"]["address"]["street"] = "Street\u061c 9"
            copy["seller"]["name"] = name
        doc = self._with_copy(change)
        doc.name, doc.items = "SINV\u061c-9", [_item(item_code="ITEM\u061c-9", item_name="Desk\u061c lamp")]
        page = print_page(doc, frappe_module=_Site(trn=""))
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])
        self.assertNotIn("\u061c", page)
        for text in ("Sample Buyer LLC", name, "Street 9", "SINV-9", "ITEM-9", "Desk lamp"):
            self.assertIn(text, page)

    def test_the_countries_are_cleaned_at_both_levels(self):  # PR 1193 review Low 4
        marked = {key: f"AE\u061c\u2066{key}" for key in ("country_code", "country", "country_name")}
        view = routing._plain_print_view({"seller": {**marked, "address": dict(marked)}, "buyer": dict(marked)})
        for party in (view["seller"], view["seller"]["address"], view["buyer"]):
            self.assertEqual({key: party[key] for key in marked}, {key: f"AE{key}" for key in marked})

    def test_the_title_split_by_a_non_joiner_is_refused_in_its_own_words(self):  # PR 1186 review Nit
        for text in ("Tax\u200cInvoice services", "Tax In\u200cvoice", "T\u200cax\u200cInvoice", "\u0641\u0627\u062a\u0648\u0631\u0629\u200c"
                     "\u0636\u0631\u064a\u0628\u064a\u0629"):
            with self.subTest(text=text):
                self.assertEqual(self._codes(_no_vat(items=[_item(item_name=text)])), (WORDS, POSTED))
        title = "tax\u200cinvoice 7"  # PR 1193 review Low 4: in any printed field the guard reads, any case
        places = {"invoice number": lambda copy, doc: setattr(doc, "name", title),
                  "item code": lambda copy, doc: setattr(doc, "items", [_item(item_code=title)]),
                  "buyer name": lambda copy, doc: copy["buyer"].update(name=title),
                  "seller address": lambda copy, doc: copy["seller"]["address"].update(street=title)}
        for place, change in places.items():
            with self.subTest(place=place):
                doc = _copy_without_trn(_no_vat())
                copy = json.loads(getattr(doc, parties.PARTY_FACTS_FIELD))
                change(copy, doc)
                setattr(doc, parties.PARTY_FACTS_FIELD, json.dumps(copy, ensure_ascii=False))
                self.assertEqual(self._codes(doc), (WORDS, POSTED))
        page = print_page(_no_vat(items=[_item(item_name="Tax\u200c free zone chair")]), frappe_module=_Site(trn=""))
        self.assertIn("Tax\u200c free zone chair", page)  # a non-joiner without the title prints as typed

    def test_the_line_amount_is_compared_in_fils_only(self):  # PR 1186 review Low 2: no untrue reason beside another
        # currency's own: a Bahraini dinar line has three decimals.
        doc = _no_vat(currency="BHD", net_total=1.234, grand_total=1.234,
                      items=[_item(qty=1.0, price_list_rate=1.234, rate=1.234, net_amount=1.234)])
        self.assertEqual(self._codes(doc), ("uae_plain_invoice_currency_unsupported", POSTED))
        # Without net_amount the converter sends amount (PR 1193 review Low 4).
        line = _item(qty=2.5, price_list_rate=33.33, rate=33.33, amount=83.32, net_amount=None)
        self.assertEqual(self._codes(_no_vat(net_total=83.32, grand_total=83.32, items=[line])),
                         ("uae_plain_invoice_line_amount_disagrees", POSTED))

    def test_each_line_case_has_its_own_words_and_a_line_the_page_prints_has_none(self):  # PR 1193 review Low 3
        share = _item(qty=1.0, rate=100.0, amount=100.0, net_amount=99.99, distributed_discount_amount=0.005)
        decimals, below = "uae_plain_invoice_line_decimals_unsupported", "uae_plain_invoice_line_below_zero"
        refused = {"share with 3 decimals": ({"net_total": 99.99, "grand_total": 99.99, "discount_amount": 0.005,
                                              "apply_discount_on": "Net Total", "items": [share]}, decimals),
                   "price with 3 decimals, amount off": ({"net_total": 3.01, "grand_total": 3.01, "items": [_item(
                       qty=3.0, price_list_rate=1.005, rate=1.005, amount=3.01, net_amount=3.01)]}, decimals),
                   "price below zero": ({"net_total": -10.0, "grand_total": -10.0, "items": [_item(
                       qty=2.0, price_list_rate=-5.0, rate=-5.0, amount=-10.0, net_amount=-10.0)]}, below),
                   "below zero, price with 3 decimals": ({"net_total": -2.01, "grand_total": -2.01, "items": [_item(
                       qty=-2.0, price_list_rate=1.005, rate=1.005, amount=-2.01, net_amount=-2.01)]}, decimals),
                   "below zero with a share": ({"net_total": -101.0, "grand_total": -101.0, "discount_amount": 1.0,
                                                "apply_discount_on": "Net Total", "items": [_item(
                       qty=-1.0, rate=100.0, amount=-100.0, net_amount=-101.0, distributed_discount_amount=1.0)]},
                                               "uae_plain_invoice_line_discount_too_large")}
        for name, (changes, code) in refused.items():
            with self.subTest(name):
                self.assertEqual(self._codes(_no_vat(**changes)), (code, POSTED))
        note = _copy_without_trn(_no_vat(is_return=1, return_against="SINV-1", net_total=-102.01, grand_total=-102.01,
                                         items=[_item(qty=-2.0, price_list_rate=1.005, rate=1.005, net_amount=-2.01),
                                                _item(qty=-1.0, rate=100.0, net_amount=-100.0)]))
        self.assertEqual(self._codes(note), ("uae_plain_invoice_note_unsupported",))  # a note is refused as a note
        prints = {"both below zero": (-1.0, -5.0, 5.0), "below zero by less than half a fils": (0.001, -1.0, 0.0),
                  "a price of 1.500": (2.0, "1.500", 3.0), "a quantity with 4 decimals": (1.2345, 10.0, 12.35),
                  # 30 digits, just under half a fils: in 28 digits it would round up (PR 1193 review Nit 7).
                  "a product just under half a fils": ("0.4" + "9" * 29, 0.01, 0.0)}
        for name, (qty, rate, amount) in prints.items():
            with self.subTest(name):
                line = _item(qty=qty, price_list_rate=float(rate), rate=rate, amount=amount, net_amount=amount)
                print_page(_no_vat(net_total=amount, grand_total=amount, items=[line]), frappe_module=_Site(trn=""))

    def test_each_exemption_field_is_read_as_the_converter_sends_it(self):  # PR 1193 review Low 3, 4
        for field in ("custom_exemption_reason_code", "exemption_reason_code", "custom_exemption_reason_text",
                      "exemption_reason_text"):
            for value in ("VATEX-AE-1", 0):
                change = {field: value}
                with self.subTest(change=change):
                    if value == 0 and field.startswith("custom_"):  # the converter then sends the other field: blank
                        print_page(_no_vat(items=[_item(**change)]), frappe_module=_Site(trn=""))
                    else:
                        self.assertEqual(self._codes(_no_vat(items=[_item(**change)])),
                                         ("uae_plain_invoice_exemption_reason_unsupported", POSTED))

    def test_the_profit_margin_scheme_keeps_its_own_words(self):
        doc = _no_vat(**{routing.FLAG_FIELDS["profit_margin_scheme"]: "Yes"})
        self.assertEqual(self._codes(doc), ("uae_profit_margin_scheme_unsupported", POSTED))

    def test_the_list_stays_closed_and_names_only_a_real_share(self):
        from change_engine.print_formats import uae_invoice_facts as facts

        with mock.patch.object(facts, "print_blockers", return_value=["a_case_added_later"]):
            self.assertIn("a_case_added_later", facts.plain_blockers(_no_vat()))
        for item in (_item(qty=1.0, rate=-5.0, net_amount=-5.0, distributed_discount_amount=0.0), _item(rate=-5.0)):
            self.assertFalse(facts._line_discount_too_large(item))

    def test_a_pack_without_templates_is_refused_with_a_code(self):  # Low 6
        broken = {**_pack(), "status": "certified", "printFormats": {}}
        with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "production"}), \
                mock.patch.object(routing, "_load_ae_pack", return_value=broken):
            self.assertEqual(self._codes(_no_vat()), ("uae_plain_invoice_not_released",))
            self.assertEqual(self._codes(_posted(), _Site()), ("uae_tax_invoice_not_released",))
            # #1182 review Nit: true also after the company added a TRN (the copy made at posting decides).
            with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
                print_page(_copy_without_trn(_no_vat()), frappe_module=_Site())
            self.assertEqual(caught.exception.codes, ("uae_plain_invoice_not_released",))
            self.assertIn("was posted when the company had no TRN", caught.exception.message_en)
            for shape in ({}, {"printFormats": None}, {"printFormats": {"templates": [None]}}):
                with self.subTest(shape=shape):
                    self.assertFalse(routing._released({"status": "certified", **shape}))

    def test_the_seller_trn_is_masked_by_the_page_itself(self):  # Nit 7: red when the mask alone is taken out
        from change_engine.print_formats import branded_documents

        seller = {**_plain_payload()["seller"], "vat_number": "100000000000003"}
        with mock.patch.object(branded_documents, "_check_plain"):  # the refusal of a supplier TRN, taken out
            page = render_branded_uae_plain_invoice_html(_plain_payload(seller=seller))
        self.assertNotIn("100000000000003", page)
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])


class TestTheCopyChoosesThePageNotTheFieldOrTheRecord(_Case):
    """Joined with #1182 fix round 2: posting copies the Company record's TRN and refuses an invoice whose own
    ``company_tax_id`` differs. At print the copy alone chooses the page (ADR-0183 point 6), so neither the
    invoice's own field nor the record as it is later moves an invoice from one page to the other."""

    TRN = "100000000000003"  # the synthetic site's Company TRN (``_Site``)

    def test_posted_without_a_trn_it_stays_plain_after_the_company_registers(self):
        # Imported here: those modules need the engine's test dependencies (``guarded_apply``).
        from change_engine.print_formats import uae_invoice_facts as facts
        from change_engine.tests.test_cmp_046_invoice_facts import _Invoice
        from change_engine.tests.test_cmp_046_party_facts import _NoTrn

        here = {"docstatus": 0, "company": "Gulf LLC", "company_address": "Dubai office",
                "customer_address": "Dubai office"}  # the posting fakes' company, without a TRN
        doc = _Invoice(**{**vars(_no_vat()), **here})
        facts.check_before_posting(doc, frappe_module=_NoTrn())  # posts: nothing refused
        doc.docstatus = 1
        page = print_page(doc, frappe_module=_Site())  # the company's record holds a TRN since
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])
        self.assertNotIn(self.TRN, page)

    def test_posted_with_a_trn_it_never_prints_plain_after_the_company_loses_it(self):
        doc = _posted()  # VAT, and the field and the copy hold the record's TRN at posting
        setattr(doc, parties.PARTY_FACTS_FIELD, parties.party_copy(_Site(), doc))
        page = print_page(doc, frappe_module=_Site(trn=""))  # the record has no TRN since
        self.assertEqual(layout.verify_locked_layout(page, "tax_invoice_ae"), [])
        self.assertIn(self.TRN, page)
        without_vat = _no_vat(company_tax_id=self.TRN)
        setattr(without_vat, parties.PARTY_FACTS_FIELD, parties.party_copy(_Site(), without_vat))
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:  # the tax invoice's reasons
            print_page(without_vat, frappe_module=_Site(trn=""))
        self.assertFalse(set(caught.exception.codes) & set(NEW_LABELS))

    def test_the_invoices_own_field_never_chooses_the_page(self):
        # An invoice posted before #1182 fix round 2 could hold a field that is not its copy's TRN.
        stale = _copy_without_trn(_no_vat(company_tax_id=self.TRN))
        page = print_page(stale, frappe_module=_Site())
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])
        self.assertNotIn(self.TRN, page)
        blank = _posted(company_tax_id="")
        setattr(blank, parties.PARTY_FACTS_FIELD, parties.party_copy(_Site(), blank))
        page = print_page(blank, frappe_module=_Site(trn=""))
        self.assertEqual(layout.verify_locked_layout(page, "tax_invoice_ae"), [])
        self.assertIn(self.TRN, page)


class TestTheRendererRefusesVatByItself(unittest.TestCase):
    """Defence in depth: the page refuses VAT in any form, whatever its caller checked."""

    def test_vat_in_any_form_is_refused(self):
        line = _plain_payload()["lines"][0]
        cases = {
            "a VAT total": {"totals": {"total_taxable_amount": "200.00", "total_vat_amount": "10.00",
                                       "grand_total": "210.00"}},
            "a VAT total with a minus sign": {"totals": {"total_taxable_amount": "200.00",
                                                         "total_vat_amount": "-0.00", "grand_total": "200.00"}},
            "a line rate": {"lines": [{**line, "vat_rate": "0.05"}]},
            "a line category": {"lines": [{**line, "vat_category": "Z"}]},
            "an exemption reason": {"lines": [{**line, "exemption_reason_code": "VATEX-AE-1"}]},
            "a supplier TRN": {"seller": {**_plain_payload()["seller"], "vat_number": "100000000000003"}},
            "a note": {"transaction_type": "credit_note"},
            "reverse charge": {"reverse_charge": True},
            "another currency": {"currency": "USD"},
            "a supplier without a name": {"seller": {**_plain_payload()["seller"], "name": " "}},
            "a customer without an address": {"buyer": {**_plain_payload()["buyer"], "address": {"country_code": "AE"}}},
            "no customer": {"buyer": None},
            "a line without a description": {"lines": [{**line, "description": " "}]},
            **{f"{key} given": {key: "x"} for key in ("preceding_invoice_reference", "amendment_reason", "notes",
                                                     "terms", "qr_code_tlv")},
        }
        for name, change in cases.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                render_branded_uae_plain_invoice_html(_plain_payload(**change))

    def test_a_discount_the_lines_do_not_carry_prints_its_own_row(self):
        page = render_branded_uae_plain_invoice_html(_plain_payload(totals={
            "total_taxable_amount": "180.00", "total_vat_amount": "0.00", "grand_total": "180.00",
            "discount_amount": "20.00", "apply_discount_on": "Net Total"}))
        rows = re.findall(r'<th class="tot-en">([^<]+)</th>', page)
        totals = re.findall(r'<td class="tot-val"><bdi dir="ltr">([0-9.]+) AED</bdi></td>', page)
        self.assertEqual(list(zip(rows, totals)), [("Discount", "20.00"), ("Grand Total", "180.00")])
        self.assertIn("<bdi dir=\"ltr\">200.00</bdi></td></tr>", page)  # the line: 200 - 20 = 180
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])

    def test_a_buyer_trn_is_left_off_on_purpose(self):
        buyer = {**_plain_payload()["buyer"], "vat_number": BUYER_TRN, "vat_registered": True}
        page = render_branded_uae_plain_invoice_html(_plain_payload(buyer=buyer))
        self.assertNotIn(BUYER_TRN, page)
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])


class TestTheVerifier(unittest.TestCase):
    """Each guard of the locked kind turns a doctored page red."""

    def setUp(self):
        self.page = render_branded_uae_plain_invoice_html(_plain_payload())

    def _problems(self, old, new):
        self.assertIn(old, self.page)
        return layout.verify_locked_layout(self.page.replace(old, new, 1), KIND)

    def test_tax_invoice_anywhere_is_refused(self):
        for words in ("Tax  invoice", "فاتورة ضريبية"):
            with self.subTest(words=words):
                self.assertTrue(self._problems("Office chair", words))
                self.assertTrue(self._problems("<title>", f"<title>{words} "))

    def test_a_vat_or_tax_number_label_is_refused(self):
        en_amount = ALL_LABELS["line_amount"][1]
        for key in ("vat_rate", "total_vat_amount", "total_taxable_amount"):
            with self.subTest(key=key):
                self.assertTrue(self._problems(f'<div class="th-en">{en_amount}</div>',
                                               f'<div class="th-en">{ALL_LABELS[key][1]}</div>'))
        address_en = ALL_LABELS["address"][1]
        for key in ("trn", "vat_number"):
            with self.subTest(key=key):
                self.assertTrue(self._problems(f'<span class="bi-en">{address_en}:',
                                               f'<span class="bi-en">{ALL_LABELS[key][1]}:'))

    def test_the_title_must_be_exactly_invoice(self):
        ar, en = ALL_LABELS["plain_invoice_title"]
        self.assertTrue(self._problems(f'<span class="doc-title-en">{en}</span>',
                                       f'<span class="doc-title-en">{en} Number</span>'))
        self.assertTrue(self._problems(f'<span class="doc-title-ar">{ar}</span>',
                                       '<span class="doc-title-ar">رقم الفاتورة</span>'))
        self.assertTrue(self._problems('<div class="doc-title-row">', '<div class="doc-title-row">'
                                       f'<span class="doc-title-en">{en}</span>'))  # a second title
        self.assertTrue(self._problems(f'<span class="doc-title-en">{en}</span>', ""))  # none in English

    def test_words_in_a_description_or_a_name_are_not_labels(self):
        page = render_branded_uae_plain_invoice_html(_plain_payload(lines=[{
            **_plain_payload()["lines"][0], "description": "VAT % training by TRN Consulting"}]))
        self.assertEqual(layout.verify_locked_layout(page, KIND), [])

    def test_the_old_kinds_have_no_forbidden_words_or_title(self):
        for kind, spec in layout.DOCUMENT_KINDS.items():
            if kind != KIND:
                self.assertEqual((spec.forbidden, spec.title), ((), None))


class TestTheNewWords(unittest.TestCase):
    def test_both_languages_unreviewed_and_never_tax_invoice_or_the_engine(self):
        group = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["groups"]["documents"]
        for key in NEW_LABELS:
            self.assertFalse(group[key]["reviewed"])
            ar, en = DOCUMENT_LABELS[key]
            self.assertTrue(ar.strip() and en.strip())
            self.assertRegex(ar, "[\u0600-\u06ff]")
            for text in (ar, en):
                self.assertNotIn("Tax Invoice", text)
                self.assertNotIn("فاتورة ضريبية", text)
                self.assertNotRegex(text.lower(), "frappe|erpnext")


if __name__ == "__main__":
    unittest.main()
