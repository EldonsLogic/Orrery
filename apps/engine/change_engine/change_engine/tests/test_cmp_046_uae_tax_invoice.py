"""CMP-046: UAE tax invoice layout for the branded invoice, and no neutral print for the UAE.

Source: Cabinet Decision No. 52 of 2017, Art. 59, Ministry of Finance consolidated text
(docs/compliance/uae-tax-invoice.md, accessed 2026-12-16). Synthetic data only.
"""

from __future__ import annotations

import copy
import functools
import json
import os
from pathlib import Path
from typing import Any
import unittest
from unittest import mock

from change_engine.print_formats import (
    UaeTaxInvoiceModeUnavailable,
    render_branded_tax_invoice_html,
    render_tax_invoice_html,
    verify_locked_layout,
)
from change_engine.print_formats.bilingual_tax_invoice import (
    CompanyCountryMissing,
    _country_key,
    _names_uae,
)
from change_engine.print_formats.document_labels import (
    DOCUMENT_LABELS,
    UNREVIEWED_ARABIC_LABELS,
    UnreviewedArabicLabelError,
)
from change_engine.print_formats.uae_tax_invoice import (
    UaeTaxInvoiceRefused,
    render_branded_uae_tax_invoice_html,
)

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
KIND = "tax_invoice_ae"
# The caller passes the AE pack's TRN pattern (ADR-0015); read it, never copy it (M6). Read when
# a test runs, not at import, so a run that only imports this module needs no repo checkout.
_AE_PACK = (Path(__file__).resolve().parents[5]
            / "components/compliance/country_pack/packs/ae/0.1.0/pack.json")


@functools.lru_cache(maxsize=1)
def _trn_pattern() -> str:
    return json.loads(_AE_PACK.read_text(encoding="utf-8"))["tax"]["vatNumberPattern"]


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _uae_invoice() -> dict:
    return {
        "invoice_id": "INV-AE-0001", "issue_date": "2026-12-10", "currency": "AED",
        "supply_date": "2026-12-10",
        "transaction_type": "invoice", "invoice_type": "standard", "reverse_charge": False,
        "raised_by_buyer": False, "agent_supply": False, "implementing_state_supply": False,
        "seller": {"name": "Synthetic Trading LLC", "name_ar": "شركة تجارية تجريبية",
                   "vat_number": "100000000000003", "country_code": "AE",
                   "address": {"street": "Street 1", "city": "Dubai", "country_code": "AE"}},
        "buyer": {"name": "Sample Buyer LLC", "name_ar": "مشتر تجريبي",
                  "vat_number": "100000000000099", "vat_registered": True,
                  "address": {"street": "Street 2", "city": "Abu Dhabi", "country_code": "AE"}},
        "lines": [{"item_code": "ITEM-1", "description": "Office chair", "quantity": "2",
                   "unit_price": "100.00", "discount": "0.00", "vat_rate": "0.05",
                   "vat_category": "S"}],
        "totals": {"total_taxable_amount": "200.00", "total_vat_amount": "10.00",
                   "grand_total": "210.00"},
    }


def _render(data: dict) -> str:
    return render_branded_uae_tax_invoice_html(data, vat_number_pattern=_trn_pattern())


class TestUaeTaxInvoiceLayout(unittest.TestCase):
    def test_full_tax_invoice_passes_its_locked_layout(self):
        doc = _render(_uae_invoice())
        self.assertEqual(verify_locked_layout(doc, KIND), [])
        self.assertIn(f'data-document-kind="{KIND}"', doc)

    def test_title_words_are_shown_in_arabic_and_english(self):  # Art. 59(1)(a)
        doc = _render(_uae_invoice())
        self.assertIn("فاتورة ضريبية", doc)
        self.assertIn("Tax Invoice", doc)

    def test_supplier_and_recipient_trn_are_shown(self):  # Art. 59(1)(b), (c)
        doc = _render(_uae_invoice())
        self.assertIn("رقم التسجيل الضريبي", doc)
        self.assertIn("100000000000003", doc)
        self.assertIn("100000000000099", doc)
        self.assertNotIn("VAT Number", doc)

    def test_amounts_are_printed_in_aed(self):  # Art. 59(1)(h), (j), (k)
        doc = _render(_uae_invoice())
        for amount in ("200.00 AED", "10.00 AED", "210.00 AED"):
            self.assertIn(amount, doc)
        self.assertIn("5%", doc)

    def test_supply_date_prints_only_when_it_differs(self):  # Art. 59(1)(f)
        data = _uae_invoice()  # supply date = issue date
        self.assertNotIn("تاريخ التوريد", _render(data))
        data["supply_date"] = "2026-12-08"
        doc = _render(data)
        self.assertIn("تاريخ التوريد", doc)
        self.assertIn("2026-12-08", doc)
        data["supply_date"] = "08/12/2026"
        with self.assertRaises(ValueError):
            _render(data)

    def test_recipient_without_trn_prints_without_a_trn_row(self):
        data = _uae_invoice()
        del data["buyer"]["vat_number"]
        data["buyer"]["vat_registered"] = False
        doc = _render(data)
        self.assertEqual(verify_locked_layout(doc, KIND), [])
        self.assertNotIn("100000000000099", doc)

    def test_engine_name_never_appears(self):
        doc = _render(_uae_invoice()).lower()
        self.assertNotIn("frappe", doc)
        self.assertNotIn("erpnext", doc)

    def test_a_layout_without_the_english_title_is_not_a_uae_tax_invoice(self):
        doc = _render(_uae_invoice()).replace("Tax Invoice", "Invoice")
        self.assertTrue(verify_locked_layout(doc, KIND))


class TestUaeTaxInvoiceRequiredFields(unittest.TestCase):
    def _refused(self, mutate) -> str:
        data = _uae_invoice()
        mutate(data)
        with self.assertRaises(ValueError) as caught:
            _render(data)
        return str(caught.exception)

    def test_supplier_trn_name_and_address_are_required(self):
        self.assertIn("seller TRN", self._refused(lambda d: d["seller"].pop("vat_number")))
        self.assertIn("seller name", self._refused(lambda d: d["seller"].update(name=" ")))
        self.assertIn("seller address", self._refused(lambda d: d["seller"].pop("address")))

    def test_recipient_name_and_address_are_required(self):
        self.assertIn("buyer name", self._refused(lambda d: d["buyer"].update(name="")))
        self.assertIn("buyer address", self._refused(lambda d: d["buyer"].pop("address")))
        self.assertIn("buyer", self._refused(lambda d: d.pop("buyer")))

    def test_number_issue_date_description_and_rate_are_required(self):
        self.assertIn("invoice_id", self._refused(lambda d: d.pop("invoice_id")))
        self.assertIn("issue_date", self._refused(lambda d: d.update(issue_date="")))
        self.assertIn("description", self._refused(lambda d: d["lines"][0].update(description="")))
        self.assertIn("vat_rate", self._refused(lambda d: d["lines"][0].pop("vat_rate")))

    def test_engine_totals_must_add_up(self):
        self._refused(lambda d: d["totals"].update(grand_total="211.00"))
        self.assertIn("Lines total", self._refused(lambda d: d["totals"].update(
            total_taxable_amount="190.00", total_vat_amount="20.00")))

    def test_a_line_discount_is_printed(self):  # Art. 59(1)(i)
        data = _uae_invoice()
        data["lines"][0]["discount"] = "20.00"
        data["totals"] = {"total_taxable_amount": "180.00", "total_vat_amount": "9.00",
                          "grand_total": "189.00"}
        doc = _render(data)
        self.assertEqual(verify_locked_layout(doc, KIND), [])
        for text in ("20.00", "180.00 AED", "9.00 AED", "189.00 AED"):
            self.assertIn(text, doc)

    def test_supplier_outside_the_uae_is_refused(self):
        def mutate(d):
            d["seller"]["country_code"] = "SA"
            d["seller"]["address"]["country_code"] = "SA"
        with self.assertRaises(UaeTaxInvoiceRefused) as caught:
            _render(_mutated(mutate))
        self.assertEqual(caught.exception.code, "uae_tax_invoice_supplier_not_in_uae")

    def test_a_qr_payload_is_refused(self):
        self._refused(lambda d: d.update(qr_code_tlv="AQID"))

    def test_reverse_charge_must_be_stated_as_false(self):  # Art. 59(1)(l), fail closed
        for value in (None, "", "false", 0, 1, 1.0, "true"):
            with self.subTest(value=value):
                self.assertIn("reverse_charge", self._refused(
                    lambda d, v=value: d.update(reverse_charge=v)))
        self.assertIn("reverse_charge", self._refused(lambda d: d.pop("reverse_charge")))

    def test_a_line_amount_needing_rounding_must_come_from_the_engine(self):
        def mutate(d):
            d["lines"][0].update(quantity="1.5", unit_price="10.01")
            d["totals"] = {"total_taxable_amount": "15.02", "total_vat_amount": "0.75",
                           "grand_total": "15.77"}
        self.assertIn("needs rounding", self._refused(mutate))
        data = _mutated(mutate)
        data["lines"][0]["line_net_amount"] = "15.02"
        self.assertIn("15.02", _render(data))
        self.assertIn("unit_price", self._refused(lambda d: d["lines"][0].update(
            unit_price="100.001")))


def _mutated(mutate) -> dict:
    data = _uae_invoice()
    mutate(data)
    return data


class TestUaeCasesNotBuiltYetAreRefused(unittest.TestCase):
    CASES = {
        "uae_simplified_tax_invoice_unsupported": lambda d: d.update(invoice_type="simplified"),
        "uae_tax_invoice_currency_unsupported": lambda d: d.update(currency="USD"),
        "uae_reverse_charge_unsupported": lambda d: d.update(reverse_charge=True),
        "uae_buyer_raised_invoice_unsupported": lambda d: d.update(raised_by_buyer=True),
        "uae_tax_note_unsupported": lambda d: d.update(transaction_type="credit_note",
                                                       preceding_invoice_reference="INV-1"),
        "uae_agent_invoice_unsupported": lambda d: d.update(agent_supply=True),
        "uae_implementing_state_supply_unsupported":
            lambda d: d.update(implementing_state_supply=True),
    }

    def test_each_case_is_refused_with_its_stable_code(self):
        for code, mutate in self.CASES.items():
            with self.subTest(code), self.assertRaises(UaeTaxInvoiceRefused) as caught:
                _render(_mutated(mutate))
            self.assertEqual(caught.exception.code, code)
            self.assertIn(code, str(caught.exception))

    def test_unknown_invoice_type_is_refused(self):
        with self.assertRaises(ValueError):
            _render(_mutated(lambda d: d.pop("invoice_type")))


def _refused(test: unittest.TestCase, mutate, pattern: Any = ...) -> str:
    pattern = _trn_pattern() if pattern is ... else pattern
    data = _mutated(mutate)
    with test.assertRaises(ValueError) as caught:
        render_branded_uae_tax_invoice_html(data, vat_number_pattern=pattern)
    return str(caught.exception)


def _totals(taxable: str, vat: str, grand: str):
    return {"total_taxable_amount": taxable, "total_vat_amount": vat, "grand_total": grand}


class TestVatTotalMatchesTheLineRates(unittest.TestCase):
    """PR 759 round 1, H1: compared with the lines, refused on a mismatch, never recomputed."""

    def test_the_review_table_is_refused(self):
        cases = {
            "5% with VAT 60.00": lambda d: d.update(totals=_totals("200.00", "60.00", "260.00")),
            "5% with VAT 0.00": lambda d: d.update(totals=_totals("200.00", "0.00", "200.00")),
            "0% with VAT 10.00": lambda d: d["lines"][0].update(vat_rate="0", vat_category="Z"),
            "rate 5": lambda d: d["lines"][0].update(vat_rate="5"),
            "rate -0.05": lambda d: d["lines"][0].update(vat_rate="-0.05"),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                message = _refused(self, mutate)
                self.assertTrue("Total VAT" in message or "vat_rate" in message, message)

    def test_freight_in_the_vat_total_is_refused(self):
        # The adapter puts every tax row into total_vat_amount: 10.00 VAT + 50.00 freight.
        self.assertIn("Total VAT 60.00", _refused(self, lambda d: d.update(
            totals=_totals("200.00", "60.00", "260.00"))))

    def test_one_minor_unit_of_rounding_passes_and_two_do_not(self):
        def lines(vat, grand):
            def mutate(d):
                d["lines"] = [
                    {"description": "A", "quantity": "1", "unit_price": "10.10",
                     "vat_rate": "0.05", "vat_category": "S"},  # 0.505
                    {"description": "B", "quantity": "1", "unit_price": "10.10",
                     "vat_rate": "0.05", "vat_category": "S"},  # 0.505
                ]
                d["totals"] = _totals("20.20", vat, grand)
            return mutate
        self.assertIn("1.02 AED", _render(_mutated(lines("1.02", "21.22"))))
        self.assertIn("1.00 AED", _render(_mutated(lines("1.00", "21.20"))))
        self.assertIn("Total VAT", _refused(self, lines("1.04", "21.24")))

    def test_mixed_rates_print_when_the_vat_matches(self):
        def mutate(d):
            d["lines"].append({"description": "Export", "quantity": "1", "unit_price": "50.00",
                               "vat_rate": "0", "vat_category": "Z"})
            d["totals"] = _totals("250.00", "10.00", "260.00")
        doc = _render(_mutated(mutate))
        self.assertIn("0%", doc)
        self.assertIn("10.00 AED", doc)

    def test_mixed_rates_with_an_unspread_document_discount_are_refused(self):
        def mutate(d):
            d["lines"].append({"description": "Export", "quantity": "1", "unit_price": "50.00",
                               "vat_rate": "0", "vat_category": "Z"})
            d["totals"] = {**_totals("240.00", "9.50", "249.50"), "discount_amount": "10.00",
                           "apply_discount_on": "Net Total"}
        self.assertIn("different VAT rates", _refused(self, mutate))

    def test_zero_rated_lines_need_exactly_zero_vat(self):  # Eldon's item 26
        def zero_rated(vat, grand):
            def mutate(d):
                d["lines"][0].update(vat_rate="0", vat_category="Z")
                d["totals"] = _totals("200.00", vat, grand)
            return mutate
        self.assertIn("must be zero", _refused(self, zero_rated("0.01", "200.01")))
        self.assertIn("200.00 AED", _render(_mutated(zero_rated("0.00", "200.00"))))

    def test_a_signed_zero_vat_total_is_refused(self):  # Eldon's review at d58a2481, L-a
        # Decimal("-0.00") == 0, so the item-26 check alone let it through and the page printed
        # "-0.00"; the shared totals check only refuses values below zero. A standard-rated line
        # whose VAT is under half a minor unit (0.01 at 5%) let it through the same way.
        def zero_rated(d):
            d["lines"][0].update(vat_rate="0", vat_category="Z")
            d["totals"] = _totals("200.00", "-0.00", "200.00")

        def tiny_standard_rated(d):
            d["lines"][0].update(quantity="1", unit_price="0.01")
            d["totals"] = _totals("0.01", "-0.00", "0.01")
        for mutate in (zero_rated, tiny_standard_rated):
            with self.subTest(case=mutate.__name__):
                self.assertIn("Total VAT -0.00 must not carry a minus sign",
                              _refused(self, mutate))
        self.assertIn("0.01 AED", _render(_mutated(lambda d: (
            d["lines"][0].update(quantity="1", unit_price="0.01"),
            d.update(totals=_totals("0.01", "0.00", "0.01"))))))

    def test_one_rate_with_an_unspread_document_discount_is_checked(self):
        def mutate(d, vat="9.50", grand="199.50"):
            d["totals"] = {**_totals("190.00", vat, grand), "discount_amount": "10.00",
                           "apply_discount_on": "Net Total"}
        self.assertIn("9.50 AED", _render(_mutated(mutate)))
        self.assertIn("Total VAT", _refused(
            self, lambda d: mutate(d, vat="10.00", grand="200.00")))


class TestWronglyTypedFieldsAreRefused(unittest.TestCase):  # M1
    def test_non_text_values_are_refused(self):
        cases = {
            "transaction_type": lambda d: d.update(transaction_type=381),
            "transaction_type list": lambda d: d.update(transaction_type=["credit_note"]),
            "buyer vat_number": lambda d: d["buyer"].update(vat_number=100000000000099),
            "supply_date": lambda d: d.update(supply_date=20261208),
            "seller name_ar": lambda d: d["seller"].update(name_ar=["x"]),
            "buyer address city": lambda d: d["buyer"]["address"].update(city=5),
            "vat_category": lambda d: d["lines"][0].update(vat_category=1),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                self.assertIn("must be", _refused(self, mutate))

    def test_transaction_type_is_required(self):
        self.assertIn("transaction_type", _refused(self, lambda d: d.pop("transaction_type")))

    def test_a_reference_to_an_earlier_invoice_is_refused(self):
        def mutate(d):
            d.pop("transaction_type")
            d.update(preceding_invoice_reference="INV-1", amendment_reason="price change")
        message = _refused(self, mutate)
        self.assertIn("preceding_invoice_reference", message)
        self.assertIn("amendment_reason", message)


class TestFactsMustBeStated(unittest.TestCase):  # M2
    def test_each_case_flag_must_be_stated_as_false(self):
        for key in ("raised_by_buyer", "agent_supply", "implementing_state_supply"):
            for value in (None, "", 0):
                with self.subTest(key=key, value=value):
                    self.assertIn(key, _refused(self, lambda d, k=key, v=value: d.update({k: v})))
            with self.subTest(key=key, value="absent"):
                self.assertIn(key, _refused(self, lambda d, k=key: d.pop(k)))

    def test_a_flag_that_is_not_a_real_bool_is_not_stated(self):  # Eldon's item 19
        for key in ("reverse_charge", "raised_by_buyer", "agent_supply",
                    "implementing_state_supply"):
            for value in (1, 1.0, "true", "yes"):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError) as caught:
                    _render(_mutated(lambda d, k=key, v=value: d.update({k: v})))
                # Refused as not stated, not taken as the case itself.
                self.assertNotIsInstance(caught.exception, UaeTaxInvoiceRefused)
                self.assertIn(f"{key} must be stated as false", str(caught.exception))

    def test_supply_date_is_required(self):
        self.assertIn("supply_date", _refused(self, lambda d: d.pop("supply_date")))

    def test_recipient_registration_must_be_stated_and_agree_with_its_trn(self):
        self.assertIn("vat_registered", _refused(self, lambda d: d["buyer"].pop("vat_registered")))
        self.assertIn("vat_registered", _refused(
            self, lambda d: d["buyer"].update(vat_registered="yes")))
        self.assertIn("buyer TRN is required", _refused(
            self, lambda d: d["buyer"].pop("vat_number")))
        self.assertIn("not registered", _refused(
            self, lambda d: d["buyer"].update(vat_registered=False)))

    def test_recipient_registration_must_be_a_real_bool(self):  # round 2, M-a and N1
        for value in (1, 1.0, 0, "yes"):
            for with_trn in (True, False):
                def mutate(d, v=value, t=with_trn):
                    d["buyer"]["vat_registered"] = v
                    if not t:
                        d["buyer"].pop("vat_number")
                with self.subTest(value=value, with_trn=with_trn):
                    self.assertIn("vat_registered must be stated as true or false",
                                  _refused(self, mutate))


class TestLineTreatment(unittest.TestCase):  # M5
    def test_unsupported_categories_are_refused(self):
        for category in ("E", "O", "AE", "K", "", None):
            with self.subTest(category=category):
                self.assertIn("vat_category", _refused(
                    self, lambda d, c=category: d["lines"][0].update(vat_category=c)))

    def test_category_and_rate_must_agree(self):
        self.assertIn("does not match", _refused(
            self, lambda d: d["lines"][0].update(vat_category="Z")))

        def zero_as_standard(d):
            d["lines"][0].update(vat_rate="0", vat_category="S")
            d["totals"] = _totals("200.00", "0.00", "200.00")
        self.assertIn("does not match", _refused(self, zero_as_standard))

    def test_an_exemption_reason_is_refused_not_dropped(self):
        def mutate(d):
            d["lines"][0].update(vat_rate="0", vat_category="Z",
                                 exemption_reason_text="Export of goods")
            d["totals"] = _totals("200.00", "0.00", "200.00")
        self.assertIn("exemption_reason_text", _refused(self, mutate))

    def test_a_zero_rated_line_prints(self):
        def mutate(d):
            d["lines"][0].update(vat_rate="0", vat_category="z")
            d["totals"] = _totals("200.00", "0.00", "200.00")
        self.assertIn("0%", _render(_mutated(mutate)))

    def test_an_exempt_line_at_zero_percent_is_refused_by_category(self):  # round 2, L2 and N4
        def mutate(d):
            d["lines"][0].update(vat_rate="0", vat_category="E")
            d["totals"] = _totals("200.00", "0.00", "200.00")
        self.assertIn("vat_category must be 'S' or 'Z'", _refused(self, mutate))

    def test_a_rate_written_as_a_percentage_is_refused_by_range(self):  # round 2, L2
        def mutate(d):
            d["lines"][0].update(vat_rate="5")
            d["totals"] = _totals("200.00", "1000.00", "1200.00")
        self.assertIn("must be a fraction from 0 to 1", _refused(self, mutate))


class TestTrnPatternFromThePack(unittest.TestCase):  # M6
    def test_a_trn_that_does_not_match_the_pack_pattern_is_refused(self):
        for who, value in (("seller", "N/A"), ("seller", "10000000000000"), ("buyer", "TRN-1"),
                           ("buyer", "1000000000000990")):
            with self.subTest(who=who, value=value):
                message = _refused(self, lambda d, w=who, v=value: d[w].update(vat_number=v))
                self.assertIn("vatNumberPattern", message)
                # Caller text, possibly personal data: never echoed (round 2, L5).
                self.assertNotIn(value, message)

    def test_the_pattern_is_required_and_must_compile(self):
        for pattern in (None, "", "  ", "[0-9"):
            with self.subTest(pattern=pattern):
                self.assertIn("vat_number_pattern", _refused(self, lambda d: None, pattern))
        with self.assertRaises(TypeError):
            render_branded_uae_tax_invoice_html(_uae_invoice())  # pylint: disable=missing-kwoa


class TestReviewLows(unittest.TestCase):
    def test_an_address_needs_an_english_street_district_or_city(self):  # L1
        for address in ({"street": "-"}, {"building_no": "5"}, {"city_ar": "دبي"}):
            with self.subTest(address=address):
                self.assertIn("buyer address", _refused(
                    self, lambda d, a=address: d["buyer"].update(address=a)))

    def test_conflicting_supplier_countries_are_refused(self):  # L2
        self.assertIn("disagree", _refused(self, lambda d: d["seller"].update(country_code="SA")))

    def test_notes_are_refused_not_dropped(self):  # L4
        self.assertIn("notes", _refused(self, lambda d: d.update(notes="Thank you")))

    def test_terms_are_refused_not_dropped(self):  # round 2, L3
        self.assertIn("terms", _refused(self, lambda d: d.update(terms="Net 30")))

    def test_debit_notes_and_other_currencies_are_refused_by_code(self):  # L7
        for mutate, code in (
                (lambda d: d.update(transaction_type="debit_note"), "uae_tax_note_unsupported"),
                (lambda d: d.update(transaction_type=" Credit_Note "), "uae_tax_note_unsupported"),
                (lambda d: d.update(currency="SAR"), "uae_tax_invoice_currency_unsupported")):
            with self.subTest(code=code), self.assertRaises(UaeTaxInvoiceRefused) as caught:
                _render(_mutated(mutate))
            self.assertEqual(caught.exception.code, code)

    def test_other_transaction_types_are_refused(self):  # L7
        self.assertIn("transaction_type", _refused(
            self, lambda d: d.update(transaction_type="tax_invoice")))

    def test_the_verifier_needs_the_trn_and_address_labels(self):  # L7
        doc = _render(_uae_invoice())
        for region, label in (("seller", "رقم التسجيل الضريبي"), ("seller", "العنوان"),
                              ("buyer", "العنوان")):
            # Remove the label from that one region only, so each requirement is tested alone.
            start = doc.index(f'data-locked-region="{region}"')
            end = doc.index("</div></div></div>", start)
            changed = doc[:start] + doc[start:end].replace(label, "x") + doc[end:]
            with self.subTest(region=region, label=label):
                self.assertNotEqual(changed, doc)
                problems = verify_locked_layout(changed, KIND)
                self.assertTrue(problems)
                self.assertIn(region, " ".join(problems))


class TestUaeLayoutNeedsAnExactUaeCountry(unittest.TestCase):
    """Eldon's review at d58a2481, F1: the UAE layout lets a supplier in only on an exact UAE
    country (a known spelling or an "AE-xx" code). The broader match of item 6 stays for the
    neutral refusal only, so a value that merely mentions the UAE is refused by both."""

    MENTIONS = ("Non-UAE", "Not the UAE", "Dubai Street, Doha, Qatar", "QUAESTOR")
    EXACT = ("AE", "UAE", "U.A.E.", "United Arab Emirates", "الإمارات العربية المتحدة", "AE-DU")

    @staticmethod
    def _seller_country(value, where):
        def mutate(d):
            for container in (d["seller"], d["seller"]["address"]):
                container.pop("country_code")
            if where in ("top", "both"):
                d["seller"]["country"] = value
            if where in ("address", "both"):
                d["seller"]["address"]["country"] = value
        return mutate

    def test_a_country_that_only_mentions_the_uae_is_not_a_uae_supplier(self):
        for value in self.MENTIONS:
            for where in ("top", "address", "both"):
                with self.subTest(value=value, where=where):
                    with self.assertRaises(UaeTaxInvoiceRefused) as caught:
                        _render(_mutated(self._seller_country(value, where)))
                    self.assertEqual(caught.exception.code,
                                     "uae_tax_invoice_supplier_not_in_uae")

    def test_a_country_that_only_mentions_the_uae_disagrees_with_ae(self):
        for value in self.MENTIONS:
            for where in ("top", "address"):
                def mutate(d, v=value, w=where):
                    (d["seller"] if w == "top" else d["seller"]["address"])["country"] = v
                with self.subTest(value=value, where=where):
                    self.assertIn("disagree", _refused(self, mutate))

    def test_an_exact_uae_country_still_prints(self):
        for value in self.EXACT:
            for where in ("top", "address", "both"):
                with self.subTest(value=value, where=where):
                    doc = _render(_mutated(self._seller_country(value, where)))
                    self.assertEqual(verify_locked_layout(doc, KIND), [])

    def test_the_neutral_print_still_refuses_a_value_that_mentions_the_uae(self):
        for value in self.MENTIONS:
            data = _mutated(self._seller_country(value, "both"))
            data["currency"] = "USD"
            with self.subTest(value=value):
                self.assertTrue(_names_uae(value))
                with self.assertRaises(UaeTaxInvoiceModeUnavailable):
                    render_tax_invoice_html(copy.deepcopy(data), mode="neutral")
                with self.assertRaises(UaeTaxInvoiceModeUnavailable):
                    render_branded_tax_invoice_html(copy.deepcopy(data), mode="neutral")


class TestUnreviewedArabicIsRefusedInProduction(unittest.TestCase):
    def test_production_refuses_the_unreviewed_uae_labels(self):
        with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "production"}):
            with self.assertRaises(UnreviewedArabicLabelError):
                _render(_uae_invoice())


class TestNeutralPrintIsRefusedForTheUae(unittest.TestCase):
    """Q-553: neutral prints refuse a UAE supplier; only the branded one also refuses AED (M4)."""

    def _variants(self):
        aed = _uae_invoice()
        aed["seller"]["country_code"] = "QA"
        aed["seller"]["address"]["country_code"] = "QA"
        usd = _uae_invoice()
        usd["currency"] = "USD"
        return {"aed_currency": aed, "uae_supplier": usd}

    def test_erp_007_neutral_print_refuses_a_uae_supplier(self):
        with self.assertRaises(UaeTaxInvoiceModeUnavailable) as caught:
            render_tax_invoice_html(self._variants()["uae_supplier"], mode="neutral")
        self.assertEqual(caught.exception.code, "uae_tax_invoice_mode_unavailable")

    def test_erp_007_neutral_print_keeps_an_aed_invoice_from_outside_the_uae(self):  # M4
        doc = render_tax_invoice_html(self._variants()["aed_currency"], mode="neutral")
        self.assertIn('data-print-mode="neutral"', doc)

    def test_erp_007_neutral_print_refuses_aed_without_a_supplier_country(self):  # M3
        data = self._variants()["aed_currency"]
        data["seller"].pop("country_code")
        data["seller"]["address"].pop("country_code")
        with self.assertRaises(UaeTaxInvoiceModeUnavailable):
            render_tax_invoice_html(data, mode="neutral")

    def test_branded_neutral_print_refuses(self):
        for name, data in self._variants().items():
            with self.subTest(name), self.assertRaises(UaeTaxInvoiceModeUnavailable) as caught:
                render_branded_tax_invoice_html(copy.deepcopy(data), mode="neutral")
            # The AED refusal does not point at the UAE layout, which refuses that supplier (M4),
            # and says when the installed print still prints it (round 2, L1).
            self.assertEqual("UAE tax invoice layout" in str(caught.exception),
                             name == "uae_supplier")
            self.assertEqual("only when the supplier's country is given and is not the UAE"
                             in str(caught.exception), name == "aed_currency")

    def test_other_neutral_invoices_still_print(self):
        data = _uae_invoice()
        data["currency"] = "QAR"
        data["seller"]["country_code"] = "QA"
        data["seller"]["address"]["country_code"] = "QA"
        self.assertIn('data-print-mode="neutral"', render_tax_invoice_html(data, mode="neutral"))

    def test_uae_spellings_are_recognised(self):  # M3, and Eldon's item 6
        spellings = ("U.A.E.", "Emirates", "الإمارات العربية المتحدة", "784", 784, "AE-DU",
                     "United Arab  Emirates", " uae ",
                     # Eldon's item 6 and the round-2 reviews (M-c, M3 remainder).
                     "\u200fAE", "AE\u200e", "\u061cAE", "United Arab Emirates (the)",
                     "UAE - Dubai", "Abu Dhabi", "Dubai", "Dubai, UAE",
                     "United Arab Emirates (UAE)", "[UAE]", "UAE/HQ", "DubaiUAE",
                     "Ras Al-Khaimah", "Umm Al Quwain",
                     "Sharjah", "Ajman", "Fujairah",
                     "الإمارات العربية المتّحدة",  # shadda
                     "الإِمارات العربية المتحدة",  # kasra
                     "الامارات العربية المتحده",  # ه for ة
                     "إمارات", "دولة الإمارات", "أبوظبي", "أبو ظبي", "دبي", "الشارقة",
                     "رأس الخيمة", "الفجيرة", "عجمان", "أم القيوين")
        for spelling in spellings:
            for where in ("top", "address", "country_name"):
                data = _uae_invoice()
                data["currency"] = "USD"
                data["seller"].pop("country_code")
                data["seller"]["address"].pop("country_code")
                if where == "top":
                    data["seller"]["country"] = spelling
                elif where == "address":
                    data["seller"]["address"]["country"] = spelling
                else:
                    data["seller"]["address"]["country_name"] = spelling
                with self.subTest(spelling=spelling, where=where):
                    with self.assertRaises(UaeTaxInvoiceModeUnavailable):
                        render_tax_invoice_html(copy.deepcopy(data), mode="neutral")
                    with self.assertRaises(UaeTaxInvoiceModeUnavailable):
                        render_branded_tax_invoice_html(copy.deepcopy(data), mode="neutral")

    def test_the_uae_check_is_the_same_on_a_compared_key(self):
        # uae_tax_invoice compares keys that ``_country_key`` already made (L2 check).
        for value in ("\u200fAE", "Dubai, UAE", "United Arab Emirates (the)", "الإمارات", "QA"):
            with self.subTest(value=value):
                self.assertEqual(_names_uae(_country_key(value)), _names_uae(value))

    def test_other_countries_are_not_taken_for_the_uae(self):
        others = ("SA", "KSA", "Saudi Arabia", "Kingdom of Saudi Arabia",
                  "المملكة العربية السعودية", "QA", "Qatar", "State of Qatar", "دولة قطر", "EG",
                  "Egypt", "Arab Republic of Egypt", "جمهورية مصر العربية", "Oman", "Kuwait",
                  "Bahrain", "Arab", "العربية")
        for country in others:
            data = _uae_invoice()
            data["currency"] = "QAR"
            data["seller"]["country_code"] = country
            data["seller"]["address"]["country_code"] = country
            with self.subTest(country=country):
                self.assertFalse(_names_uae(country))
                self.assertIn('data-print-mode="neutral"',
                              render_tax_invoice_html(data, mode="neutral"))
                with self.assertRaises(UaeTaxInvoiceRefused) as caught:
                    _render(_mutated(lambda d, c=country: (
                        d["seller"].update(country_code=c),
                        d["seller"]["address"].update(country_code=c))))
                self.assertEqual(caught.exception.code, "uae_tax_invoice_supplier_not_in_uae")

    def test_a_country_of_format_characters_or_brackets_only_is_blank(self):  # Eldon's item 6
        for top, address in (("\u200f", "\u200e "), ("()", "[ ]"), ("\u200f(", "{}")):
            data = self._variants()["aed_currency"]
            data["seller"]["country_code"] = top
            data["seller"]["address"]["country_code"] = address
            with self.subTest(top=top, address=address):
                with self.assertRaises(UaeTaxInvoiceModeUnavailable):
                    render_tax_invoice_html(data, mode="neutral")

    def test_an_unrecognised_country_still_prints_neutral(self):
        # The gap ADR-0125 records as an open follow-up: a country that is given but names no
        # known country prints in neutral mode, also in AED. This test pins it so that closing the
        # gap changes it on purpose.
        data = self._variants()["aed_currency"]
        data["seller"]["country_code"] = "-"
        data["seller"]["address"]["country_code"] = "-"
        self.assertIn('data-print-mode="neutral"', render_tax_invoice_html(data, mode="neutral"))

    def test_installed_print_refuses_a_company_without_a_country(self):  # M3
        from types import SimpleNamespace

        from change_engine.print_formats import render_frappe_sales_invoice_html

        invoice = SimpleNamespace(
            name="SYNTH-AE", posting_date="2026-12-10", currency="USD", company="Synthetic Co",
            net_total="10.00", total_taxes_and_charges="0.00", grand_total="10.00",
            items=[SimpleNamespace(item_code="SYNTH", qty=1, rate="10.00", net_amount="10.00")])

        class _Engine:
            db = SimpleNamespace(get_single_value=lambda *a: "Asia/Dubai")

            def __init__(self, country):
                self.country = country

            def get_doc(self, doctype, name):
                if doctype == "Company":
                    return SimpleNamespace(company_name="Synthetic Co", country=self.country,
                                           tax_id="100000000000003")
                raise LookupError(name)

        for country in (None, "", "  ", "\u200f"):
            with self.subTest(country=country), self.assertRaises(CompanyCountryMissing) as caught:
                render_frappe_sales_invoice_html(invoice, mode="neutral",
                                                 frappe_module=_Engine(country))
            # Eldon's wording (item 7); the Arabic is in the catalogue, waiting for its review.
            self.assertEqual(str(caught.exception), "The company has no country set. Set the "
                             "country in the company settings, then print the invoice again.")
            self.assertEqual((caught.exception.message_ar, caught.exception.message_en),
                             DOCUMENT_LABELS["company_country_missing"])
            self.assertIn("company_country_missing", UNREVIEWED_ARABIC_LABELS)
            self.assertIsInstance(caught.exception, ValueError)
        self.assertIn('data-print-mode="neutral"', render_frappe_sales_invoice_html(
            invoice, mode="neutral", frappe_module=_Engine("Qatar")))


if __name__ == "__main__":
    unittest.main()
