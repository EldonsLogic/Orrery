"""ERP-025 slice 4: the tenant-branded bilingual payment receipt. All data is synthetic.

The receipt prints one posted incoming payment from a customer, as the record states it: amount,
currency, method and reference. Every case it cannot print correctly is refused with a stable code.
"""

from __future__ import annotations

import os
import re
import unittest
from decimal import Decimal
from unittest import mock

from change_engine.print_formats import UNREVIEWED_ARABIC_LABELS, LockedLayoutViolation
from change_engine.print_formats import document_labels
from change_engine.print_formats.document_labels import UnreviewedArabicLabelError
from change_engine.print_formats.payment_receipt import (
    PAYMENT_RECEIPT_SPEC,
    PaymentReceiptRefused,
    render_branded_payment_receipt_html,
    verify_payment_receipt_layout,
)

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
NEW_LABELS = ("payment_receipt_title", "receipt_number", "payment_date", "amount_received",
              "payment_method", "payment_reference", "reference_date", "receipt_not_tax_invoice")


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _receipt() -> dict:
    return {
        "name": "ACC-PAY-2026-00042",
        "docstatus": 1,
        "payment_type": "Receive",
        "party_type": "Customer",
        "posting_date": "2026-12-20",
        "paid_amount": "11500.00",
        "received_amount": Decimal("11500.00"),
        "paid_from_account_currency": "SAR",
        "paid_to_account_currency": "SAR",
        "mode_of_payment": "Bank Transfer",
        "reference_no": "TRX-88123",
        "reference_date": "2026-12-19",
        "deductions": [],
        "taxes": [],
        "total_taxes_and_charges": "0",
        "difference_amount": 0,
        "seller": {"name": "Al Nakhla Trading", "name_ar": "النخلة للتجارة",
                   "vat_number": "300000000000003"},
        "customer": {"name": "Gulf Office Supplies", "name_ar": "الخليج للوازم المكتبية"},
    }


def _code(test: unittest.TestCase, data: dict) -> str:
    with test.assertRaises(PaymentReceiptRefused) as caught:
        render_branded_payment_receipt_html(data)
    return caught.exception.code


def _regions(doc: str) -> list[str]:
    return re.findall(r'data-locked-region="([^"]+)"', doc)


class TestPaymentReceiptPrints(unittest.TestCase):
    def _doc(self, data=None, **kwargs) -> str:
        doc = render_branded_payment_receipt_html(data or _receipt(), **kwargs)
        self.assertEqual(verify_payment_receipt_layout(doc), [])
        return doc

    def test_bilingual_rtl_page_with_the_posted_amount(self):
        doc = self._doc(branding={"primary_color": "#0B5FA5", "accent_color": "#B43200"})
        self.assertEqual(_regions(doc), ["header", "seller", "buyer", "payment", "note", "footer"])
        self.assertIn('<html lang="ar" dir="rtl">', doc)
        self.assertIn('data-document-kind="payment_receipt"', doc)
        for text in ("سند قبض", "Payment Receipt", "المبلغ المستلم", "Amount Received",
                     "النخلة للتجارة", "الخليج للوازم المكتبية", "Bank Transfer",
                     "This receipt is not a tax invoice"):
            self.assertIn(text, doc)
        for value in ("ACC-PAY-2026-00042", "2026-12-20", "11,500.00 SAR", "TRX-88123",
                      "2026-12-19"):
            self.assertIn(f'<bdi dir="ltr">{value}</bdi>', doc)

    def test_three_decimal_currency_prints_on_its_own_grid(self):
        data = _receipt()
        data.update(paid_amount="1250.125", received_amount="1250.125",
                    paid_from_account_currency="KWD", paid_to_account_currency="KWD")
        self.assertIn('<bdi dir="ltr">1,250.125 KWD</bdi>', self._doc(data))

    def test_missing_method_and_reference_print_a_dash(self):
        data = _receipt()
        for key in ("mode_of_payment", "reference_no", "reference_date"):
            data.pop(key)
        doc = self._doc(data)
        self.assertEqual(doc.count('<td class="meta-value"><bdi dir="ltr">-</bdi></td>'), 3)

    def test_fields_that_are_not_printed_do_not_change_the_page(self):
        data = _receipt()
        data.update(references=[{"reference_name": "INV-1", "allocated_amount": "1"}],
                    unallocated_amount="11499.00", base_paid_amount="99999.99",
                    source_exchange_rate="3.75", outstanding_amount="5.00")
        self.assertEqual(self._doc(data), self._doc())

    def test_no_engine_name_and_colours_only_in_the_token_block(self):
        body = self._doc().split("</style>", 1)[1].lower()
        for word in ("frappe", "erpnext", "payment entry", "docstatus", "seshna"):
            self.assertNotIn(word, body)
        self.assertNotRegex(body, r"#[0-9a-f]{3,8}\b")
        self.assertNotIn("style=", body)

    def test_hijri_row_is_off_by_default_and_sits_under_the_payment_date_when_on(self):
        plain = self._doc()
        self.assertNotIn("Hijri Date", plain)
        doc = self._doc(compliance_profile={"hijriDisplay": {"enabled": True}})
        date_row = ('<th class="meta-label-ar">تاريخ الدفع</th><td class="meta-value">'
                    '<bdi dir="ltr">2026-12-20</bdi></td><th class="meta-label-en">Payment Date'
                    '</th></tr><tr><th class="meta-label-ar">التاريخ الهجري</th>')
        self.assertIn(date_row, doc)
        self.assertIn("1448", doc)

    def test_the_locked_spec_needs_every_region(self):
        doc = self._doc()
        broken = doc.replace('data-locked-region="payment"', 'data-locked-region="other"')
        self.assertTrue(verify_payment_receipt_layout(broken))
        self.assertEqual(PAYMENT_RECEIPT_SPEC.regions,
                         ("header", "seller", "buyer", "payment", "note", "footer"))


class TestPaymentReceiptRefusals(unittest.TestCase):
    def _refused(self, code: str, **changes) -> None:
        data = _receipt()
        for key, value in changes.items():
            if value is _DROP:
                data.pop(key)
            else:
                data[key] = value
        self.assertEqual(_code(self, data), code)

    def test_only_a_posted_record_prints(self):
        for status in (0, 2, "1", True, None, _DROP):
            with self.subTest(status=status):
                self._refused("receipt_not_posted", docstatus=status)

    def test_only_an_incoming_payment_from_a_customer_prints(self):
        for kind in ("Pay", "Internal Transfer", "receive", None):
            with self.subTest(kind=kind):
                self._refused("receipt_not_incoming", payment_type=kind)
        for party in ("Supplier", "Employee", None):
            with self.subTest(party=party):
                self._refused("receipt_payer_not_customer", party_type=party)

    def test_no_currency_conversion(self):
        self._refused("receipt_currency_conversion_unsupported", paid_to_account_currency="USD")
        self._refused("receipt_currency_conversion_unsupported", paid_to_account_currency=_DROP)

    def test_an_amount_that_disagrees_with_the_record_is_refused_not_corrected(self):
        self._refused("receipt_amounts_disagree", received_amount="11499.99")
        self._refused("receipt_amounts_disagree", received_amount=_DROP)

    def test_deductions_taxes_and_differences_are_refused(self):
        self._refused("receipt_deductions_unsupported",
                      deductions=[{"account": "Bank Charges", "amount": "10.00"}])
        self._refused("receipt_deductions_unsupported", deductions="none")
        self._refused("receipt_taxes_unsupported", taxes=[{"tax_amount": "5.00"}])
        self._refused("receipt_taxes_unsupported", taxes={"a": 1})
        self._refused("receipt_taxes_unsupported", total_taxes_and_charges="0.01")
        self._refused("receipt_taxes_unsupported", total_taxes_and_charges="x")
        self._refused("receipt_difference_unsupported", difference_amount="-0.50")
        self._refused("receipt_difference_unsupported", difference_amount=1.5)

    def test_amount_must_be_positive_known_and_on_the_currency_grid(self):
        for amount in ("0", "0.00", "-5.00"):
            with self.subTest(amount=amount):
                self._refused("receipt_amount_not_positive", paid_amount=amount,
                              received_amount=amount)
        self._refused("receipt_amount_off_grid", paid_amount="10.005", received_amount="10.005")
        self._refused("receipt_currency_unsupported", paid_from_account_currency="XYZ",
                      paid_to_account_currency="XYZ")
        for amount in (11500.0, "abc", "NaN", None):
            with self.subTest(amount=amount):
                self._refused("receipt_invalid", paid_amount=amount, received_amount=amount)

    def test_missing_or_malformed_fields_are_refused(self):
        for changes in ({"name": " "}, {"posting_date": "20-12-2026"},
                        {"posting_date": "2026-02-30"}, {"reference_date": "soon"},
                        {"seller": {"name": ""}}, {"customer": None}):
            with self.subTest(changes=changes):
                self._refused("receipt_invalid", **changes)
        with self.assertRaises(PaymentReceiptRefused) as caught:
            render_branded_payment_receipt_html(["not", "a", "mapping"])
        self.assertEqual(caught.exception.code, "receipt_invalid")

    def test_refusals_are_value_errors_with_the_code_first(self):
        with self.assertRaises(ValueError) as caught:
            render_branded_payment_receipt_html({**_receipt(), "docstatus": 2})
        self.assertTrue(str(caught.exception).startswith("receipt_not_posted: "))

    def test_a_tampered_layout_is_refused(self):
        from change_engine.print_formats import payment_receipt

        with mock.patch.object(payment_receipt, "_note_region", lambda: ""), \
                self.assertRaises(LockedLayoutViolation):
            render_branded_payment_receipt_html(_receipt())


class TestPaymentReceiptLabels(unittest.TestCase):
    def test_new_labels_are_unreviewed_arabic(self):
        self.assertLessEqual(set(NEW_LABELS), UNREVIEWED_ARABIC_LABELS)

    def test_refused_outside_dev_and_test(self):
        for value in ("", "production", "staging"):
            with self.subTest(env=value), \
                    mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": value}), \
                    self.assertRaises(UnreviewedArabicLabelError):
                render_branded_payment_receipt_html(_receipt())

    def test_each_new_label_alone_is_refused_until_reviewed(self):
        env = {k: v for k, v in os.environ.items() if k != "CHANGE_ENGINE_ENV"}
        for label in NEW_LABELS:
            with self.subTest(label), \
                    mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(document_labels, "UNREVIEWED_ARABIC_LABELS",
                                      frozenset({label})), \
                    self.assertRaises(UnreviewedArabicLabelError) as caught:
                render_branded_payment_receipt_html(_receipt())
            self.assertEqual(caught.exception.key, label)


_DROP = object()


if __name__ == "__main__":
    unittest.main()
