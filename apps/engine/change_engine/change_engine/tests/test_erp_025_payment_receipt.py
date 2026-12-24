"""ERP-025 slice 4: the tenant-branded bilingual payment receipt. All data is synthetic.

The receipt prints one posted incoming payment from a customer, as the record states it: amount,
currency, method and reference. Every case it cannot print correctly is refused with a stable code.
"""

from __future__ import annotations

import os
import re
import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from change_engine.print_formats import UNREVIEWED_ARABIC_LABELS, LockedLayoutViolation
from change_engine.print_formats import document_labels
from change_engine.print_formats.document_labels import UnreviewedArabicLabelError
from change_engine.print_formats.document_text import (
    MAX_MARKS,
    MAX_TEXT,
    DocumentTextError,
    clean_text,
    joins_previous,
)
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


TODAY = date(2026, 12, 24)


def _render(data, **kwargs) -> str:
    kwargs.setdefault("site_today", TODAY)
    return render_branded_payment_receipt_html(data, **kwargs)


def _code(test: unittest.TestCase, data: dict) -> str:
    with test.assertRaises(PaymentReceiptRefused) as caught:
        _render(data)
    return caught.exception.code


def _regions(doc: str) -> list[str]:
    return re.findall(r'data-locked-region="([^"]+)"', doc)


class TestPaymentReceiptPrints(unittest.TestCase):
    def _doc(self, data=None, **kwargs) -> str:
        doc = _render(data or _receipt(), **kwargs)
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
            _render(["not", "a", "mapping"])
        self.assertEqual(caught.exception.code, "receipt_invalid")

    def test_refusals_are_value_errors_with_the_code_first(self):
        with self.assertRaises(ValueError) as caught:
            _render({**_receipt(), "docstatus": 2})
        self.assertTrue(str(caught.exception).startswith("receipt_not_posted: "))

    def test_a_tampered_layout_is_refused(self):
        from change_engine.print_formats import payment_receipt

        with mock.patch.object(payment_receipt, "_note_region", lambda: ""), \
                self.assertRaises(LockedLayoutViolation):
            _render(_receipt())


class TestPaymentReceiptLabels(unittest.TestCase):
    def test_new_labels_are_unreviewed_arabic(self):
        self.assertLessEqual(set(NEW_LABELS), UNREVIEWED_ARABIC_LABELS)

    def test_refused_outside_dev_and_test(self):
        for value in ("", "production", "staging"):
            with self.subTest(env=value), \
                    mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": value}), \
                    self.assertRaises(UnreviewedArabicLabelError):
                _render(_receipt())

    def test_each_new_label_alone_is_refused_until_reviewed(self):
        env = {k: v for k, v in os.environ.items() if k != "CHANGE_ENGINE_ENV"}
        for label in NEW_LABELS:
            with self.subTest(label), \
                    mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(document_labels, "UNREVIEWED_ARABIC_LABELS",
                                      frozenset({label})), \
                    self.assertRaises(UnreviewedArabicLabelError) as caught:
                _render(_receipt())
            self.assertEqual(caught.exception.key, label)


# Every free-text field the receipt takes from the record, as a path into the payload.
TEXT_FIELDS = (
    ("name",), ("mode_of_payment",), ("reference_no",),
    *((party, key) for party in ("seller", "customer")
      for key in ("name", "name_ar", "vat_number", "cr_number", "buyer_id_type", "buyer_id_value")),
    *((party, "address", key) for party in ("seller", "customer")
      for key in ("building_no", "street", "district", "city", "postal_code", "country_code",
                  "street_ar", "district_ar", "city_ar")),
)
DATE_FIELDS = (("posting_date",), ("reference_date",))
PRINTABLE_HOSTILE = ("<script>alert(1)</script>", '"><img src=//x>')
REFUSED = ("TRX\u202e321", "Cash\u200b", {"a": 1}, ["a"], True, 12345, 1.5, "x" * 5000, "   ")


def _full() -> dict:
    data = _receipt()
    address = {"building_no": "12", "street": "King Road", "district": "Olaya", "city": "Riyadh",
               "postal_code": "12211", "country_code": "SA", "street_ar": "طريق الملك",
               "district_ar": "العليا", "city_ar": "الرياض"}
    for party in ("seller", "customer"):
        data[party].update(cr_number="1010000000", buyer_id_type="CRN",
                           buyer_id_value="1010000001", address=dict(address))
    data["seller"]["vat_number"] = "300000000000003"
    data["customer"]["vat_number"] = "300000000000004"
    return data


def _set(data: dict, path: tuple, value) -> dict:
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return data


class TestPaymentReceiptText(unittest.TestCase):
    """M1, M2: free text is plain text, escaped, capped; refusals never echo the value."""

    def test_the_full_record_prints(self):
        self.assertEqual(verify_payment_receipt_layout(_render(_full())), [])

    def test_markup_in_any_text_field_prints_escaped_and_the_layout_holds(self):
        for path in TEXT_FIELDS:
            for value in PRINTABLE_HOSTILE:
                with self.subTest(path=path, value=value):
                    doc = _render(_set(_full(), path, value))
                    self.assertEqual(verify_payment_receipt_layout(doc), [])
                    self.assertNotIn("<script", doc)
                    self.assertNotIn("<img", doc)
                    self.assertIn("&lt;", doc)

    def test_number_and_method_are_escaped_where_they_print(self):
        data = _full()
        data.update(name="<b>N1</b>", mode_of_payment="<i>M1</i>")
        doc = _render(data)
        self.assertIn("<title>سند قبض / Payment Receipt — &lt;b&gt;N1&lt;/b&gt;</title>", doc)
        self.assertIn("&lt;i&gt;M1&lt;/i&gt;", doc)
        self.assertNotIn("<b>", doc)
        self.assertNotIn("<i>", doc)

    def test_bidi_invisible_non_text_and_long_values_are_refused_in_every_field(self):
        for path in TEXT_FIELDS + DATE_FIELDS:
            for value in REFUSED:
                with self.subTest(path=path, value=repr(value)[:20]):
                    with self.assertRaises(PaymentReceiptRefused) as caught:
                        _render(_set(_full(), path, value))
                    self.assertEqual(caught.exception.code, "receipt_invalid")
                    self.assertLess(len(str(caught.exception)), 200)
                    if isinstance(value, str) and value.strip():
                        self.assertNotIn(value, str(caught.exception))

    def test_markup_in_a_date_is_refused_without_echoing_it(self):
        for path in DATE_FIELDS:
            for value in PRINTABLE_HOSTILE:
                with self.subTest(path=path, value=value):
                    with self.assertRaises(PaymentReceiptRefused) as caught:
                        _render(_set(_full(), path, value))
                    self.assertEqual(caught.exception.code, "receipt_invalid")
                    self.assertNotIn(value, str(caught.exception))

    def test_dates_are_trimmed_by_the_text_rule_then_read_strictly(self):
        doc = _render({**_receipt(), "posting_date": " 2026-12-20 ",
                       "reference_date": "2026-12-19 "})
        self.assertIn('<bdi dir="ltr">2026-12-20</bdi>', doc)
        self.assertIn('<bdi dir="ltr">2026-12-19</bdi>', doc)
        for value in ("٢٠٢٦-١٢-٢٠", "2026-12-20T00:00", "20261220"):
            with self.subTest(value=value):
                self.assertEqual(_code(self, {**_receipt(), "posting_date": value}),
                                 "receipt_invalid")

    def test_absent_optional_text_prints_a_dash(self):
        for value in (None, ""):
            data = _receipt()
            data.update(mode_of_payment=value, reference_no=value, reference_date=value)
            with self.subTest(value=value):
                doc = _render(data)
                self.assertEqual(
                    doc.count('<td class="meta-value"><bdi dir="ltr">-</bdi></td>'), 3)

    def test_falsy_non_text_is_refused_not_printed_as_a_dash(self):
        for value in (0, False, [], {}):
            for path in (("reference_no",), ("customer", "cr_number")):
                with self.subTest(path=path, value=value):
                    self.assertEqual(_code(self, _set(_full(), path, value)), "receipt_invalid")

    def test_a_party_that_is_not_a_mapping_or_has_a_bad_address_is_refused(self):
        for party in ("seller", "customer"):
            for value in ("Gulf", ["Gulf"], {"name_ar": "الخليج"}):
                with self.subTest(party=party, value=value):
                    self.assertEqual(_code(self, _set(_full(), (party,), value)),
                                     "receipt_invalid")
            with self.subTest(party=party, address="text"):
                self.assertEqual(_code(self, _set(_full(), (party, "address"), "Riyadh")),
                                 "receipt_invalid")

    def test_refusal_reasons_carry_no_caller_text(self):
        hostile = "<script>" + "y" * 300
        for changes in ({"paid_from_account_currency": hostile,
                         "paid_to_account_currency": hostile},
                        {"paid_amount": hostile, "received_amount": hostile}):
            with self.subTest(changes=list(changes)):
                with self.assertRaises(PaymentReceiptRefused) as caught:
                    _render({**_receipt(), **changes})
                self.assertNotIn("<script>", str(caught.exception))
                self.assertLess(len(str(caught.exception)), 200)


ROW_REFUSED = "f has more than 4 combining marks or joining letters in a row"


class TestDocumentTextHelper(unittest.TestCase):
    """The shared rule, equal to the customer statement's ``_text``; the ERP-017 email set plus a
    limit of 4 combining marks or joining letters in a row, which the emails do not have."""

    def test_plain_text_is_stripped_and_kept(self):
        self.assertEqual(clean_text("f", "  Gulf <Office>  "), "Gulf <Office>")
        self.assertEqual(clean_text("f", "x" * 140), "x" * 140)
        self.assertEqual(clean_text("f", "النخلة"), "النخلة")

    def test_refusals_name_the_field_only(self):
        cases = {
            "f is required and must be text": (None, "", "  ", 1, True, {"a": 1}, ["a"], b"x"),
            "f contains control, invisible or bidi characters": (
                "a\u202eb", "a\u200bb", "a\u200cb", "a\u200db", "a\u2066b", "a\x00b",
                "a\nb", "a\u2028b", "a\u2029b", "a\ue000b", "a\u3164b", "a\ufe0fb",
                "a\U000e0041b", "a\u0378b"),
            "f is longer than 140": ("x" * 141, "x" * 5000),
        }
        for reason, values in cases.items():
            for value in values:
                with self.subTest(value=repr(value)[:20]):
                    with self.assertRaises(DocumentTextError) as caught:
                        clean_text("f", value)
                    self.assertEqual(str(caught.exception), reason)
                    self.assertIsInstance(caught.exception, ValueError)

    def test_more_than_4_combining_marks_in_a_row_are_refused(self):
        """Eldon D9 (Medium): 4 marks on one letter pass, 5 are refused, wherever they stand."""
        self.assertEqual(MAX_MARKS, 4)
        for mark in ("\u0301", "\u0bcc", "\u17be", "\u0d4b", "\u20dd"):  # Mn, Mc, Mc, Mc, Me
            with self.subTest(mark=hex(ord(mark))):
                self.assertEqual(clean_text("f", "x" + mark * 4 + "y"), "x" + mark * 4 + "y")
                for value in ("x" + mark * 5, "ab " + "\u0301\u0302" + mark * 3 + " c",
                              "\u0bcc" * 60, "x" + "\u0301" * 139):
                    with self.assertRaises(DocumentTextError) as caught:
                        clean_text("f", value)
                    self.assertEqual(str(caught.exception), ROW_REFUSED)

    def test_more_than_4_joining_letters_in_a_row_are_refused(self):
        """#912 review, new finding: jamo, SARA AM and skin tones count like marks, mixed too."""
        for char in ("\u1100", "\u1161", "\u11a8", "\u11ff", "\ua960", "\ua97c", "\ud7b0",
                     "\ud7cb", "\ud7fb", "\u0e33", "\u0eb3", "\U0001f3fb", "\U0001f3ff"):
            with self.subTest(char=hex(ord(char))):
                self.assertEqual(clean_text("f", "x" + char * 4 + "y"), "x" + char * 4 + "y")
                for value in ("x" + char * 5, "ab " + char * 5 + " c", "x" + char * 139):
                    with self.assertRaises(DocumentTextError) as caught:
                        clean_text("f", value)
                    self.assertEqual(str(caught.exception), ROW_REFUSED)
        mixed = "\u1161\u0301\u0e33\U0001f3fb"
        self.assertEqual(clean_text("f", "x" + mixed + "y"), "x" + mixed + "y")
        for extra in ("\u11a8", "\u0eb3", "\u0301", "\U0001f3ff"):
            with self.subTest(extra=hex(ord(extra))), self.assertRaises(DocumentTextError):
                clean_text("f", "x" + mixed + extra)

    def test_korean_thai_lao_and_one_skin_tone_pass(self):
        for value in ("서울 무역 주식회사", "น้ำ กำลัง ทำ", "ນ້ຳ ຄຳ ລາວ", "\U0001f44d\U0001f3fd",
                      "\u1100\u1161\u11a8 \u1100\u1161"):  # one decomposed syllable: 3 jamo
            with self.subTest(value=value):
                self.assertEqual(clean_text("f", value), value)
        # Decomposed Korean: two syllables of 2 jamo pass, more than 4 jamo together are refused.
        self.assertEqual(clean_text("f", "\u1112\u1161\u1102\u1161"), "\u1112\u1161\u1102\u1161")
        with self.assertRaises(DocumentTextError):
            clean_text("f", "\u1112\u1161\u11ab\u1102\u1161")

    def test_fully_vocalised_arabic_and_other_marked_scripts_pass(self):
        """Measured runs: Arabic, Thai, Devanagari and pointed Hebrew 2 to 3; a Quranic stack 4."""
        for value in (VOCALISED_ARABIC,
                      "ذَٰلِكَ الْكِتَابُ لَا رَيْبَ ۛ فِيهِ ۛ هُدًى لِّلْمُتَّقِينَ",
                      "ر\u0651\u064e\u0670\u0653", "น้ำ ที่ ปั้น กุ้ง", "ज़िंदगी श्रीमती",
                      "בְּרֵאשִׁ֖ית שָׁלוֹם", "கௌசல்யா"):
            with self.subTest(value=value):
                self.assertEqual(clean_text("f", value), value)

    def test_the_cap_is_the_callers(self):
        self.assertEqual(clean_text("f", "abcd", max_len=4), "abcd")
        with self.assertRaises(DocumentTextError):
            clean_text("f", "abcde", max_len=4)
        self.assertEqual(MAX_TEXT, 140)


class TestPaymentDateNotInTheFuture(unittest.TestCase):
    """L2: the caller passes the site's today; the renderer never reads a clock."""

    def test_today_prints_and_tomorrow_is_refused(self):
        self.assertIn("2026-12-24", _render({**_receipt(), "posting_date": "2026-12-24"}))
        with self.assertRaises(PaymentReceiptRefused) as caught:
            _render({**_receipt(), "posting_date": "2026-12-25"})
        self.assertEqual(caught.exception.code, "receipt_date_in_future")
        self.assertEqual(_code(self, {**_receipt(), "posting_date": "2099-01-01"}),
                         "receipt_date_in_future")

    def test_a_post_dated_bank_reference_still_prints(self):
        self.assertIn("2027-01-15", _render({**_receipt(), "reference_date": "2027-01-15"}))

    def test_site_today_is_required_and_must_be_a_plain_date(self):
        with self.assertRaises(TypeError):
            render_branded_payment_receipt_html(_receipt())
        for value in (None, "2026-12-24", datetime(2026, 12, 24, 9, 0), 20261224):
            with self.subTest(value=value):
                with self.assertRaises(PaymentReceiptRefused) as caught:
                    _render(_receipt(), site_today=value)
                self.assertEqual(caught.exception.code, "receipt_site_today_required")


LONG_LATIN, LONG_ARABIC = "W" * 140, "ب" * 140
SENTENCE_ARABIC = "تحويل بنكي من حساب الشركة لدى مصرف الراجحي فرع العليا"
VOCALISED_ARABIC = "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ"


def _runs(doc: str, char: str) -> list[int]:
    """Lengths of the runs of ``char`` between break points in the printed page."""
    return [len(run) for run in re.findall(f"{char}+", doc)]


class TestLongMethodAndReference(unittest.TestCase):
    """Eldon item 10 (High): a long method or reference wraps; the amount prints whole."""

    def test_140_characters_without_a_space_get_a_break_point_every_20(self):
        for path in (("reference_no",), ("mode_of_payment",)):
            for value, char in ((LONG_LATIN, "W"), (LONG_ARABIC, "ب")):
                with self.subTest(path=path, char=char):
                    doc = _render(_set(_full(), path, value))
                    self.assertEqual(verify_payment_receipt_layout(doc), [])
                    self.assertIn('<bdi dir="ltr">11,500.00 SAR</bdi>', doc)
                    pieces = "<wbr/>".join([char * 20] * 7)
                    self.assertIn(pieces, doc)
                    self.assertEqual(max(_runs(doc, char)), 20)

    def test_short_text_has_no_break_point(self):
        doc = _render(_receipt())
        self.assertNotIn("<wbr", doc)
        self.assertIn('<bdi dir="ltr">TRX-88123</bdi>', doc)
        self.assertIn('<td class="meta-value">Bank Transfer</td>', doc)

    def test_a_break_point_never_falls_inside_an_escaped_character(self):
        data = _receipt()
        data.update(reference_no="<script>alert(1)</script>", mode_of_payment="&" * 25)
        doc = _render(data)
        self.assertEqual(verify_payment_receipt_layout(doc), [])
        self.assertIn('<bdi dir="ltr">&lt;script&gt;alert(1)&lt;/sc<wbr/>ript&gt;</bdi>', doc)
        self.assertIn("&amp;" * 20 + "<wbr/>" + "&amp;" * 5, doc)
        self.assertNotIn("<script", doc)

    def test_a_break_point_does_not_split_a_letter_from_its_mark(self):
        value = "ب" * 19 + "بَ" + "ب" * 5  # the 20th letter carries a fatha
        doc = _render({**_receipt(), "mode_of_payment": value})
        self.assertIn("ب" * 19 + "بَ<wbr/>" + "ب" * 5, doc)

    def test_markup_bidi_and_non_text_in_number_method_and_reference(self):
        for path in (("name",), ("mode_of_payment",), ("reference_no",)):
            with self.subTest(path=path, value="markup"):
                doc = _render(_set(_full(), path, "<b>x</b>"))
                self.assertEqual(verify_payment_receipt_layout(doc), [])
                self.assertIn("&lt;b&gt;x&lt;/b&gt;", doc)
                self.assertNotIn("<b>", doc)
            for value in ("<script>alert(1)</script>",):
                with self.subTest(path=path, value=value):
                    doc = _render(_set(_full(), path, value))
                    self.assertNotIn("<script", doc)
                    self.assertIn("&lt;script&gt;", doc)
            for value in ("TRX\u202e321", {"a": 1}):
                with self.subTest(path=path, value=repr(value)):
                    self.assertEqual(_code(self, _set(_full(), path, value)), "receipt_invalid")
        doc = _render(_set(_full(), ("customer", "name"), "<b>x</b>"))
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", doc)
        self.assertNotIn("<b>", doc)


class TestMoneyFieldsMustBePresent(unittest.TestCase):
    """Eldon item 7 (Medium): a record without the four money fields is refused, not read as 0."""

    def test_each_missing_field_is_refused(self):
        for key in ("deductions", "taxes", "total_taxes_and_charges", "difference_amount"):
            with self.subTest(key=key):
                data = _receipt()
                data.pop(key)
                self.assertEqual(_code(self, data), "receipt_invalid")

    def test_each_field_set_to_none_is_refused(self):
        for key in ("deductions", "taxes", "total_taxes_and_charges", "difference_amount"):
            with self.subTest(key=key):
                self.assertEqual(_code(self, {**_receipt(), key: None}), "receipt_invalid")

    def test_each_field_set_to_an_empty_string_is_refused_as_invalid(self):
        """The Low kept open at 1a935cdd: "" is a field not read, not a difference or a tax."""
        for key in ("deductions", "taxes", "total_taxes_and_charges", "difference_amount"):
            with self.subTest(key=key):
                self.assertEqual(_code(self, {**_receipt(), key: ""}), "receipt_invalid")

    def test_empty_tables_and_exact_zeros_print(self):
        for zero in (0, "0", "0.00", Decimal("0"), 0.0):
            with self.subTest(zero=zero):
                data = {**_receipt(), "total_taxes_and_charges": zero, "difference_amount": zero}
                self.assertEqual(verify_payment_receipt_layout(_render(data)), [])


class TestLockedLabels(unittest.TestCase):
    """Eldon item 5 (Low): the title, the reference and its date are locked labels."""

    def test_the_spec_locks_title_reference_and_reference_date(self):
        labels = document_labels.ALL_LABELS
        self.assertIn(labels["payment_receipt_title"][0], PAYMENT_RECEIPT_SPEC.labels["header"])
        for key in ("payment_reference", "reference_date"):
            self.assertIn(labels[key][0], PAYMENT_RECEIPT_SPEC.labels["payment"])

    def test_a_changed_title_or_a_missing_locked_label_is_refused(self):
        doc = _render(_receipt())
        tax_title = document_labels.ALL_LABELS["uae_tax_invoice_title"][0]  # فاتورة ضريبية
        self.assertTrue(verify_payment_receipt_layout(doc.replace("سند قبض", tax_title)))
        for region, needed in PAYMENT_RECEIPT_SPEC.labels.items():
            for label in needed:
                with self.subTest(region=region, label=label):
                    self.assertIn(label, doc)
                    self.assertTrue(verify_payment_receipt_layout(doc.replace(label, "x")))

    def test_an_empty_reference_still_prints_its_locked_label_with_a_dash(self):
        data = _receipt()
        data.update(reference_no="", reference_date=None)
        self.assertEqual(verify_payment_receipt_layout(_render(data)), [])


class TestLongTextStaysOnThePage(unittest.TestCase):
    """#919 review H1 on the receipt: cards, header values and the footer wrap long text.

    CI checks the rule is in the locked stylesheet; only a print (Chrome to A4 PDF, recorded in
    the PR) shows that nothing runs past the page or over the other card.
    """

    def test_cards_header_values_and_footer_may_break_anywhere(self):
        from change_engine.print_formats.document_layout import locked_document_css

        self.assertIn(".party-card, .meta-value, .doc-footer { overflow-wrap: anywhere; }",
                      locked_document_css())

    def test_hostile_cards_still_pass_the_layout_check(self):
        data = _full()
        for party in ("seller", "customer"):
            data[party].update(name=LONG_LATIN, name_ar=LONG_ARABIC, vat_number=LONG_LATIN)
            data[party]["address"]["street"] = LONG_LATIN
        data["name"] = LONG_LATIN
        doc = _render(data)
        self.assertEqual(verify_payment_receipt_layout(doc), [])
        self.assertIn('<bdi dir="ltr">11,500.00 SAR</bdi>', doc)


class TestCombiningMarksAndWordBreaks(unittest.TestCase):
    """Eldon D9: a row of marks cannot be wrapped, and break points must not cut ordinary words."""

    def test_a_row_of_marks_is_refused_in_number_method_and_reference(self):
        for path in (("name",), ("mode_of_payment",), ("reference_no",), ("customer", "name")):
            for value in ("\u0bcc" * 60, "x" + "\u0301" * 139, "\u1161" * 140, "\u1100" * 140,
                          "\u0e01" + "\u0e33" * 139, "\U0001f44d" + "\U0001f3fb" * 139):
                with self.subTest(path=path, value=hex(ord(value[-1]))):
                    self.assertEqual(_code(self, _set(_full(), path, value)), "receipt_invalid")

    def test_the_longest_marked_text_allowed_prints_with_the_amount_whole(self):
        value = ("க" + "\u0bcc" * 4) * 28  # 140 characters, 4 marks on every letter
        for path in (("mode_of_payment",), ("reference_no",)):
            with self.subTest(path=path):
                doc = _render(_set(_full(), path, value))
                self.assertEqual(verify_payment_receipt_layout(doc), [])
                self.assertIn('<bdi dir="ltr">11,500.00 SAR</bdi>', doc)
                self.assertIn("<wbr/>க", doc)
                self.assertNotIn("<wbr/>\u0bcc", doc)

    def test_a_long_receipt_number_breaks_in_the_header_and_the_footer(self):
        pieces = "<wbr/>".join(["W" * 20] * 7)
        doc = _render({**_receipt(), "name": "W" * 140})
        self.assertEqual(verify_payment_receipt_layout(doc), [])
        self.assertIn(f'<td class="meta-value"><bdi dir="ltr">{pieces}</bdi></td>', doc)
        self.assertIn(f'<span class="footer-ref"><bdi dir="ltr">{pieces}</bdi></span>', doc)
        self.assertNotIn("&lt;wbr", doc)
        self.assertIn('<bdi dir="ltr">11,500.00 SAR</bdi>', doc)

    def test_a_footer_without_the_number_once_is_refused(self):
        from change_engine.print_formats import payment_receipt

        shared = payment_receipt._footer_region
        for name, change in (("missing", lambda f: f.replace("ACC-PAY", "XXX")),
                             ("twice", lambda f: f.replace("</div>", f + "</div>", 1))):
            with self.subTest(name), mock.patch.object(
                    payment_receipt, "_footer_region", lambda b, n: change(shared(b, n))):
                with self.assertRaises(LockedLayoutViolation):
                    _render(_receipt())

    def test_a_break_point_never_falls_before_a_joining_letter(self):
        # Groups of 3 characters put the 21st character on a joining letter.
        for group in ("\u0e19\u0e49\u0e33", "\u0e99\u0ec9\u0eb3", "x\uac00\u11a8",
                      "a\U0001f44d\U0001f3fd"):
            for path in (("name",), ("mode_of_payment",), ("reference_no",)):
                with self.subTest(group=hex(ord(group[-1])), path=path):
                    doc = _render(_set(_full(), path, group * 10))
                    self.assertIn("<wbr/>", doc)
                    self.assertIn(group * 2, doc.replace("<wbr/>", ""))
                    for char in group[1:]:
                        if joins_previous(char):
                            self.assertNotIn("<wbr/>" + char, doc)

    def test_ordinary_arabic_prints_without_a_break_point(self):
        for value in (SENTENCE_ARABIC, VOCALISED_ARABIC):
            for path in (("mode_of_payment",), ("reference_no",)):
                with self.subTest(path=path, value=value[:5]):
                    doc = _render(_set(_full(), path, value))
                    self.assertNotIn("<wbr", doc)
                    self.assertIn(value, doc)

    def test_the_count_starts_again_after_a_space_only(self):
        doc = _render({**_receipt(), "mode_of_payment": "a" * 19 + " " + "b" * 20 + "c"})
        self.assertIn("a" * 19 + " " + "b" * 20 + "<wbr/>c", doc)
        # A no-break space joins its neighbours, so it does not start the count again.
        doc = _render({**_receipt(), "mode_of_payment": "a" * 15 + "\u00a0" + "b" * 15})
        self.assertIn("a" * 15 + "\u00a0" + "b" * 4 + "<wbr/>" + "b" * 11, doc)


_DROP = object()


if __name__ == "__main__":
    unittest.main()
