"""CMP-046: UAE tax invoice layout for the branded invoice, and no neutral print for the UAE.

Source: Cabinet Decision No. 52 of 2017, Art. 59, Ministry of Finance consolidated text
(docs/compliance/uae-tax-invoice.md, accessed 2026-12-16). Synthetic data only.
"""

from __future__ import annotations

import copy
import os
import unittest
from unittest import mock

from change_engine.print_formats import (
    UaeTaxInvoiceModeUnavailable,
    render_branded_tax_invoice_html,
    render_tax_invoice_html,
    verify_locked_layout,
)
from change_engine.print_formats.document_labels import UnreviewedArabicLabelError
from change_engine.print_formats.uae_tax_invoice import (
    UaeTaxInvoiceRefused,
    render_branded_uae_tax_invoice_html,
)

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
KIND = "tax_invoice_ae"


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _uae_invoice() -> dict:
    return {
        "invoice_id": "INV-AE-0001", "issue_date": "2026-12-10", "currency": "AED",
        "transaction_type": "invoice", "invoice_type": "standard", "reverse_charge": False,
        "seller": {"name": "Synthetic Trading LLC", "name_ar": "شركة تجارية تجريبية",
                   "vat_number": "100000000000003", "country_code": "AE",
                   "address": {"street": "Street 1", "city": "Dubai", "country_code": "AE"}},
        "buyer": {"name": "Sample Buyer LLC", "name_ar": "مشتر تجريبي",
                  "vat_number": "100000000000099",
                  "address": {"street": "Street 2", "city": "Abu Dhabi", "country_code": "AE"}},
        "lines": [{"item_code": "ITEM-1", "description": "Office chair", "quantity": "2",
                   "unit_price": "100.00", "discount": "0.00", "vat_rate": "0.05"}],
        "totals": {"total_taxable_amount": "200.00", "total_vat_amount": "10.00",
                   "grand_total": "210.00"},
    }


def _render(data: dict) -> str:
    return render_branded_uae_tax_invoice_html(data)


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
        data = _uae_invoice()
        self.assertNotIn("تاريخ التوريد", _render(data))
        data["supply_date"] = "2026-12-10"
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
        for value in (None, "", "false", 0):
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


class TestUnreviewedArabicIsRefusedInProduction(unittest.TestCase):
    def test_production_refuses_the_unreviewed_uae_labels(self):
        with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "production"}):
            with self.assertRaises(UnreviewedArabicLabelError):
                _render(_uae_invoice())


class TestNeutralPrintIsRefusedForTheUae(unittest.TestCase):
    """Q-553: ERP-007's own neutral print and the branded neutral print both refuse the UAE."""

    def _variants(self):
        aed = _uae_invoice()
        aed["seller"]["country_code"] = "QA"
        aed["seller"]["address"]["country_code"] = "QA"
        usd = _uae_invoice()
        usd["currency"] = "USD"
        return {"aed_currency": aed, "uae_supplier": usd}

    def test_erp_007_neutral_print_refuses(self):
        for name, data in self._variants().items():
            with self.subTest(name), self.assertRaises(UaeTaxInvoiceModeUnavailable) as caught:
                render_tax_invoice_html(copy.deepcopy(data), mode="neutral")
            self.assertEqual(caught.exception.code, "uae_tax_invoice_mode_unavailable")

    def test_branded_neutral_print_refuses(self):
        for name, data in self._variants().items():
            with self.subTest(name), self.assertRaises(UaeTaxInvoiceModeUnavailable):
                render_branded_tax_invoice_html(copy.deepcopy(data), mode="neutral")

    def test_other_neutral_invoices_still_print(self):
        data = _uae_invoice()
        data["currency"] = "QAR"
        data["seller"]["country_code"] = "QA"
        data["seller"]["address"]["country_code"] = "QA"
        self.assertIn('data-print-mode="neutral"', render_tax_invoice_html(data, mode="neutral"))


if __name__ == "__main__":
    unittest.main()
