"""CMP-046: UAE tax invoice layout for the branded invoice, and no neutral print for the UAE.

Source: Cabinet Decision No. 52 of 2017, Art. 59, Ministry of Finance consolidated text
(docs/compliance/uae-tax-invoice.md, accessed 2026-12-16). Synthetic data only.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import functools
import json
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
from typing import Any
import unittest
from unittest import mock

from change_engine.print_formats import (
    InvoiceBranding,
    UaeTaxInvoiceModeUnavailable,
    render_branded_tax_invoice_html,
    render_frappe_sales_invoice_html as _engine_page,
    render_tax_invoice_html,
    sales_invoice_to_zatca_dict,
    uae_invoice_routing as routing,
    verify_locked_layout,
)
from change_engine.print_formats.brand_tokens import BrandingError
from change_engine.print_formats.bilingual_tax_invoice import (
    CompanyCountryMissing,
    InvoiceReadRefused,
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
from change_engine.print_formats.bilingual_tax_invoice import _country_to_iso
from change_engine.print_formats.uae_invoice_facts import _is_note
from change_engine.print_formats.uae_party_facts import PARTY_FACTS_FIELD, party_copy
from change_engine.tests.test_cmp_046_vat_rate_file import use_signed_vat_copy

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})


def render_frappe_sales_invoice_html(doc, *, frappe_module=None, **kwargs):
    """The engine's page of ``doc`` posted on ``frappe_module``: a UAE company's posting check first copies
    the parties from the same records (ADR-0142 point 8). A test that sets the copy itself, or whose
    records the user may not read, gets none here."""
    if (isinstance(doc, SimpleNamespace) and getattr(doc, PARTY_FACTS_FIELD, None) is None
            and getattr(doc, "docstatus", None) == 1 and not _is_note(doc)
            and _country_to_iso(getattr(frappe_module, "country", None)) == "AE"):
        with contextlib.suppress(InvoiceReadRefused):
            setattr(doc, PARTY_FACTS_FIELD, party_copy(frappe_module, doc))
    return _engine_page(doc, frappe_module=frappe_module, **kwargs)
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
        "profit_margin_scheme": False,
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
        "uae_profit_margin_scheme_unsupported": lambda d: d.update(profit_margin_scheme=True),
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
        for key in ("raised_by_buyer", "agent_supply", "implementing_state_supply", "profit_margin_scheme"):
            for value in (None, "", 0):
                with self.subTest(key=key, value=value):
                    self.assertIn(key, _refused(self, lambda d, k=key, v=value: d.update({k: v})))
            with self.subTest(key=key, value="absent"):
                self.assertIn(key, _refused(self, lambda d, k=key: d.pop(k)))

    def test_a_flag_that_is_not_a_real_bool_is_not_stated(self):  # Eldon's item 19
        for key in ("reverse_charge", "raised_by_buyer", "agent_supply",
                    "implementing_state_supply", "profit_margin_scheme"):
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
            session = SimpleNamespace(user="Administrator")  # ERP-025 slice 8
            has_permission = staticmethod(lambda d, p="read", doc=None, throw=False: doc is not None)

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


# ------------------------------------------------------------------ routing the installed print
_STATED = {"custom_uae_supply_date": "2026-12-08", "custom_uae_buyer_vat_registered": "Yes",
           "custom_uae_reverse_charge": "No", "custom_uae_raised_by_buyer": "No",
           "custom_uae_agent_supply": "No", "custom_uae_implementing_state_supply": "No",
           "custom_uae_profit_margin_scheme": "No"}


def _record(**fields) -> SimpleNamespace:
    return SimpleNamespace(**fields)


def _posted(**changes) -> SimpleNamespace:
    """A posted engine invoice of a UAE company that states every fact the layout needs."""
    fields = {
        "name": "SYNTH-AE-1", "docstatus": 1, "company": "Synthetic Co",
        "company_tax_id": "100000000000003",  # the site's Company TRN, as a draft save fills it (#1182 review High)
        "company_address": "SELLER", "customer": "CUST", "customer_name": "Sample Buyer LLC",
        "customer_address": "BUYER", "tax_id": "100000000000099", "posting_date": "2026-12-10",
        "posting_time": "10:00:00", "currency": "AED", "net_total": 200.0,
        "total_taxes_and_charges": 10.0, "grand_total": 210.0, "rounding_adjustment": 0.0,
        "remarks": "No Remarks", "terms": '<div class="editor"><p><br></p></div>',
        "items": [_item()], **_STATED, **changes}
    # The VAT row carries the invoice's whole tax unless a test gives its own rows.
    fields.setdefault("taxes", [_vat_row(amount=fields["total_taxes_and_charges"])])
    return _record(**fields)


# The company's VAT output account on the synthetic site, found by the number the (test-only signed)
# account file names; its name carries the company's abbreviation, as the engine names accounts.
VAT_ACCOUNT = "2210 - Output VAT - SC"
# The synthetic company's accounts by type, for a typed tax row (Eldon's item 3 on #1027). "VAT 5% - SC"
# is a tax account without the number, as the engine's own UAE set-up makes one.
CHART = {VAT_ACCOUNT: "Tax", "VAT 5% - SC": "Tax", "Freight - SC": "Chargeable", "Fees - SC": "Chargeable"}


def _vat_row(rate=5.0, amount=10.0, **fields) -> SimpleNamespace:
    fields.setdefault("charge_type", "On Net Total")
    return _record(rate=rate, account_head=VAT_ACCOUNT, tax_amount_after_discount_amount=amount, **fields)


def _item(**changes) -> SimpleNamespace:
    return _record(**{"item_code": "ITEM-1", "item_name": "Office chair", "qty": 2.0,
                      "price_list_rate": 100.0, "rate": 100.0, "discount_amount": 0.0,
                      "discount_percentage": 0.0, "net_amount": 200.0, "is_zero_rated": 0,
                      "is_exempt": 0, **changes})


class _Site:
    """A synthetic engine site: the Company record, two addresses and the settings."""

    def __init__(self, country="United Arab Emirates", row_rounding=0, trn="100000000000003",
                 line2=None):
        self.country, self.trn = country, trn
        self.address = {"address_line2": line2}

        def single(doctype, field):
            if field == "round_row_wise_tax":
                if isinstance(row_rounding, Exception):
                    raise row_rounding
                return row_rounding
            return "Asia/Dubai"
        def accounts(doctype, filters, fields):
            if doctype == "Account" and set(filters) == {"name", "company"}:  # an account's type
                kind = CHART.get(filters["name"])
                return [] if kind is None or filters["company"] != "Synthetic Co" else [
                    {"name": filters["name"], "company": "Synthetic Co", "account_type": kind}]
            return [{"name": VAT_ACCOUNT, "company": "Synthetic Co", "account_number": "2210",
                     "account_type": "Tax", "root_type": "Liability", "is_group": 0}
                    ] if (doctype, filters) == ("Account", {"company": "Synthetic Co",
                                                             "account_number": "2210"}) else []
        self.db = _record(get_single_value=single, get_all=accounts)

    def get_doc(self, doctype, name):
        if doctype == "Company":
            return _record(company_name="Synthetic Trading LLC", country=self.country,
                           tax_id=self.trn)
        if doctype == "Address":
            return _record(address_line1="Street 1", city="Dubai", country=self.country,
                           **self.address)
        if doctype == "Customer":  # ERP-025 slice 8: a linked record must exist; a blank card
            return _record()
        raise LookupError(name)

    session = _record(user="Administrator")  # ERP-025 slice 8: every record is read as the user

    @staticmethod
    def has_permission(doctype, ptype="read", doc=None, throw=False):
        return doc is not None


def _pack(**tax) -> dict:
    """The AE pack as shipped, with any tax field changed. It holds no rate (Q-657)."""
    pack = json.loads(_AE_PACK.read_text(encoding="utf-8"))
    pack["tax"].update(tax)
    return pack



class TestInstalledPrintRoutesAUaeCompany(unittest.TestCase):
    """The Company record's country sends the installed print to the UAE layout (ADR-0125)."""

    def setUp(self):
        patcher = mock.patch.object(routing, "_load_ae_pack", return_value=_pack())
        self.load = patcher.start()
        self.addCleanup(patcher.stop)
        use_signed_vat_copy(self)

    def _print(self, doc=None, site=None, **kwargs) -> str:
        return render_frappe_sales_invoice_html(doc or _posted(), frappe_module=site or _Site(),
                                                **kwargs)

    def _codes(self, doc=None, site=None) -> tuple[str, ...]:
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
            self._print(doc, site)
        error = caught.exception
        self.assertEqual(error.code, error.codes[0])
        self.assertEqual(str(error), " ".join(DOCUMENT_LABELS[c][1] for c in error.codes))
        self.assertEqual(error.message_ar, " ".join(DOCUMENT_LABELS[c][0] for c in error.codes))
        self.assertLessEqual(set(error.codes), UNREVIEWED_ARABIC_LABELS)
        for name in ("frappe", "erpnext", "custom_"):  # ADR-0016
            self.assertNotIn(name, str(error).lower())
        return error.codes

    def test_a_uae_company_prints_the_uae_tax_invoice(self):
        for country in ("United Arab Emirates", "UAE", "AE"):
            with self.subTest(country=country):
                doc = self._print(site=_Site(country))
                self.assertEqual(verify_locked_layout(doc, KIND), [])
        for text in ("Tax Invoice", "100000000000003", "100000000000099", "SYNTH-AE-1",
                     "2026-12-10", "2026-12-08", "200.00 AED", "10.00 AED", "210.00 AED"):
            self.assertIn(text, doc)
        self.assertNotIn("No Remarks", doc)

    def test_the_callers_mode_never_moves_a_uae_company_off_its_layout(self):
        self.assertEqual(verify_locked_layout(self._print(mode="zatca_sa"), KIND), [])
        with self.assertRaises(UaeTaxInvoiceModeUnavailable):
            self._print(mode="neutral")
        with self.assertRaises(ValueError):
            self._print(mode="tax_invoice_ae")

    def test_a_uae_company_is_never_taken_for_a_saudi_one(self):
        doc, site = _posted(currency="SAR", company_tax_id="310122393500003"), _Site(trn="310122393500003")
        self.assertEqual(sales_invoice_to_zatca_dict(doc, frappe_module=site)[1], "neutral")
        self.assertEqual(self._codes(doc, site), ("uae_tax_invoice_currency_unsupported",))
        # A company with no country keeps the Saudi rule it had.
        self.assertEqual(sales_invoice_to_zatca_dict(
            doc, frappe_module=_Site(None, trn="310122393500003"))[1], "zatca_sa")

    def test_a_missing_or_inexact_country_is_refused(self):
        for country in (None, "", "\u200f"):
            with self.subTest(country=country), self.assertRaises(CompanyCountryMissing):
                self._print(site=_Site(country))
        for country in ("Dubai, UAE", "AE-DU", "Non-UAE", "U.A.E."):
            with self.subTest(country=country), self.assertRaises(UaeTaxInvoiceModeUnavailable):
                self._print(site=_Site(country))

    def test_other_countries_never_reach_the_uae_layout(self):
        with mock.patch.object(routing, "render_uae_sales_invoice_html",
                               side_effect=AssertionError("routed")):
            for country, currency in (("Qatar", "QAR"), ("Egypt", "EGP"), ("Qatar", "AED")):
                with self.subTest(country=country, currency=currency):
                    self.assertIn('data-print-mode="neutral"', self._print(
                        _posted(currency=currency), _Site(country)))

    def test_each_unstated_fact_is_refused(self):
        codes = {"custom_uae_supply_date": "uae_supply_date_missing",
                 "custom_uae_buyer_vat_registered": "uae_buyer_registration_missing"}
        for field in _STATED:
            # 0 and False are what an unticked box holds: nobody's answer (never a "No").
            unstated = (None, "") if field == "custom_uae_supply_date" else (
                None, "", 0, 1, False, True, "0", "no", "Maybe")
            for value in unstated:
                with self.subTest(field=field, value=value):
                    self.assertEqual(self._codes(_posted(**{field: value})),
                                     (codes.get(field, "uae_special_cases_missing"),))

    def test_an_invoice_without_the_fields_names_everything_missing(self):
        doc = _posted()
        for field in _STATED:
            delattr(doc, field)
        self.assertEqual(self._codes(doc), (
            "uae_supply_date_missing", "uae_buyer_registration_missing",
            "uae_special_cases_missing"))

    def test_a_stated_special_case_keeps_the_layouts_own_refusal(self):
        for field, code in (("reverse_charge", "uae_reverse_charge_unsupported"),
                            ("raised_by_buyer", "uae_buyer_raised_invoice_unsupported"),
                            ("agent_supply", "uae_agent_invoice_unsupported"),
                            ("implementing_state_supply",
                             "uae_implementing_state_supply_unsupported"),
                            ("profit_margin_scheme", "uae_profit_margin_scheme_unsupported")):
            with self.subTest(field=field):
                self.assertEqual(self._codes(_posted(**{f"custom_uae_{field}": "Yes"})), (code,))

    def test_credit_and_debit_notes_are_refused_as_notes(self):
        for field in ("is_return", "is_debit_note"):
            with self.subTest(field=field):
                self.assertEqual(self._codes(_posted(**{field: 1}, custom_uae_supply_date=None)),
                                 ("uae_tax_note_unsupported",))

    def test_a_hidden_filled_field_only_the_uae_page_reads_is_refused(self):
        """#965 review, point 1: the UAE page reads these fields itself, after the converter, so only the
        invoice check at the print's entry point stops them for a person whose field levels hide them."""
        class _LevelledSite(_Site):
            session = _record(user="accounts.user@example.test")

            def __init__(self, hidden):
                super().__init__()
                self.hidden = hidden

            def get_meta(self, doctype):
                levels = (self.hidden,) if doctype == "Sales Invoice" else ()
                return _record(fields=[_record(fieldname=f, permlevel=1) for f in levels],
                               get_table_fields=lambda: [])

        for field, changes in (("terms", {}), ("rounding_adjustment", {}),  # 0.0 counts as filled
                               ("custom_uae_reverse_charge", {}),
                               (routing.SUPPLY_DATE_FIELD, {"is_return": 1})):  # a credit note
            with self.subTest(field=field):
                doc = _posted(**changes)
                self.assertNotIn(getattr(doc, field), (None, ""))
                doc.get_permlevel_access = lambda ptype: [0] if ptype == "read" else [0, 1]
                with self.assertRaises(InvoiceReadRefused) as caught:
                    self._print(doc, _LevelledSite(field))
                self.assertEqual(caught.exception.code, "invoice_field_not_readable")

    def test_every_code_of_the_layout_has_words_in_the_catalogue(self):
        source = Path(routing.__file__).with_name("uae_tax_invoice.py").read_text(encoding="utf-8")
        codes = set(re.findall(r'"(uae_\w+_(?:unsupported|not_in_uae))"', source))
        self.assertEqual(len(codes), 9)  # the table of ADR-0125 item 5, and the profit margin (ADR-0142 point 7)
        self.assertLessEqual(codes, UNREVIEWED_ARABIC_LABELS)

    def test_the_stated_registration_must_agree_with_the_trn(self):
        self.assertEqual(self._codes(_posted(tax_id=None)), ("uae_buyer_trn_missing",))
        self.assertEqual(self._codes(_posted(custom_uae_buyer_vat_registered="No")),
                         ("uae_buyer_trn_unexpected",))
        doc = self._print(_posted(custom_uae_buyer_vat_registered="No", tax_id=None))
        self.assertEqual(verify_locked_layout(doc, KIND), [])

    def test_the_buyer_trn_is_only_the_one_the_posted_invoice_carries(self):
        # ADR-0142 point 8: never the customer record's TRN, read when the page is printed.
        class _SiteWithCustomerTrn(_Site):
            def get_doc(self, doctype, name):
                if doctype == "Customer":
                    return _record(customer_name="Sample Buyer LLC", tax_id="100000000000077")
                return super().get_doc(doctype, name)
        page = self._print(_posted(custom_uae_buyer_vat_registered="No", tax_id=None),
                           _SiteWithCustomerTrn())
        self.assertEqual(verify_locked_layout(page, KIND), [])
        self.assertNotIn("100000000000077", page)
        self.assertEqual(self._codes(_posted(tax_id=None), _SiteWithCustomerTrn()), ("uae_buyer_trn_missing",))

    def test_a_customer_abroad_answered_not_registered_prints_without_its_foreign_number(self):
        class _SiteWithBuyerAbroad(_Site):
            def get_doc(self, doctype, name):
                if doctype == "Address" and name == "BUYER":
                    return _record(address_line1="Rue 1", city="Paris", country="France")
                return super().get_doc(doctype, name)
        page = self._print(_posted(custom_uae_buyer_vat_registered="No", tax_id="100000000000099"),
                           _SiteWithBuyerAbroad())
        self.assertEqual(verify_locked_layout(page, KIND), [])
        self.assertNotIn("100000000000099", page)
        # A customer in the UAE answered not registered with a number on file is still refused.
        self.assertEqual(self._codes(_posted(custom_uae_buyer_vat_registered="No")), ("uae_buyer_trn_unexpected",))
        # A missing country is not abroad (ADR-0142, D13): the number stays and is refused.
        for country in (None, ""):
            class _SiteWithBuyerCountry(_Site):
                def get_doc(self, doctype, name, c=country):
                    if doctype == "Address" and name == "BUYER":
                        return _record(address_line1="Street 2", city="Abu Dhabi", country=c)
                    return super().get_doc(doctype, name)
            with self.subTest(country=country):
                self.assertEqual(self._codes(_posted(custom_uae_buyer_vat_registered="No", tax_id="100000000000099"),
                                             _SiteWithBuyerCountry()), ("uae_buyer_trn_unexpected",))

    def test_an_allocated_advance_or_several_deliveries_is_refused(self):
        # One date of supply cannot state them (Regulation Art. 19, 59(6), 59(13)): until the lawyer answers.
        self.assertEqual(self._codes(_posted(advances=[_record(allocated_amount=50.0)])),
                         ("uae_advance_allocated_unsupported",))
        self._print(_posted(advances=[_record(allocated_amount=0.0)]))
        two = [_item(delivery_note="DN-1"), _item(delivery_note="DN-2")]
        self.assertEqual(self._codes(_posted(items=two)), ("uae_several_deliveries_unsupported",))
        self._print(_posted(items=[_item(delivery_note="DN-1")]))

    def test_a_party_without_a_name_address_or_valid_trn_is_refused(self):
        nobody = {"customer": None, "customer_name": None, "tax_id": None,
                  "customer_address": None, "custom_uae_buyer_vat_registered": "No"}
        for changes in (nobody, {"customer_address": None},
                        {"customer": None, "customer_name": None}):
            with self.subTest(changes=changes):
                self.assertEqual(self._codes(_posted(**changes)), ("uae_buyer_details_missing",))
        self.assertEqual(self._codes(_posted(company_address=None)),
                         ("uae_supplier_details_missing",))
        self.assertEqual(self._codes(_posted(tax_id="1234")), ("uae_buyer_trn_invalid",))
        for trn in (None, "1234"):
            with self.subTest(trn=trn):
                self.assertEqual(self._codes(site=_Site(trn=trn)), ("uae_supplier_trn_invalid",))

    def test_the_second_address_line_prints_once(self):
        site = _Site(line2="Office 5")
        page = self._print(site=site)
        self.assertEqual(page.count("Street 1, Office 5, Dubai, "), 2)  # seller and buyer
        self.assertNotIn("Office 5, Street 1", page)
        site.address = {"custom_building_no": "12", "custom_district": "Marina"}
        self.assertEqual(self._print(site=site).count("12, Street 1, Marina, Dubai, "), 2)

    def test_the_saudi_simplified_guess_does_not_apply(self):  # Art. 59(4)
        for field, value in (("is_pos", 1), ("custom_zatca_invoice_type", "simplified")):
            with self.subTest(field=field):
                self.assertEqual(verify_locked_layout(self._print(_posted(**{field: value})),
                                                      KIND), [])

    def test_only_a_posted_invoice_prints(self):
        for docstatus in (0, 2, None):
            with self.subTest(docstatus=docstatus):
                self.assertEqual(self._codes(_posted(docstatus=docstatus)),
                                 ("uae_invoice_not_posted",))

    def test_discounts_the_page_would_hide_are_refused(self):
        for changes in ({"discount_amount": 20.0}, {"discount_percentage": 10.0},
                        {"price_list_rate": 120.0}):
            with self.subTest(changes=changes):
                self.assertEqual(self._codes(_posted(items=[_item(**changes)])),
                                 ("uae_item_discount_unsupported",))
        # A price above the list price is not a discount.
        self._print(_posted(items=[_item(price_list_rate=90.0)]))
        spread = {"net_total": 180.0, "total_taxes_and_charges": 9.0, "grand_total": 189.0,
                  "discount_amount": 20.0, "apply_discount_on": "Net Total",
                  "items": [_item(net_amount=180.0, distributed_discount_amount=20.0)]}
        self.assertIn("20.00", self._print(_posted(**spread)))
        self.assertEqual(self._codes(_posted(**{**spread, "discount_amount": 21.0,
                                                "apply_discount_on": "Grand Total"})),
                         ("uae_discount_after_vat_unsupported",))

    def test_a_rounded_total_is_refused(self):
        # The customer would be asked for another amount than the printed total.
        self.assertEqual(self._codes(_posted(rounding_adjustment=-0.25)),
                         ("uae_rounded_total_unsupported",))

    def test_row_tax_rounding_must_be_known_to_be_off(self):
        for value in (1, "1", None, "", RuntimeError("synthetic")):
            with self.subTest(value=value):
                self.assertEqual(self._codes(site=_Site(row_rounding=value)),
                                 ("uae_row_tax_rounding_unsupported",))

    def test_the_rate_must_be_the_vat_files_standard_rate(self):
        doc = _posted(taxes=[_vat_row(15.0, 30.0)], total_taxes_and_charges=30.0, grand_total=230.0)
        self.assertEqual(self._codes(doc), ("uae_vat_rate_not_standard",))
        # A rate written into the pack is never read: only the file the pack names (Q-945).
        self.load.return_value = _pack(standardVatRate="0.15")
        self.assertEqual(self._codes(doc), ("uae_vat_rate_not_standard",))

    def test_a_line_without_vat_needs_a_stated_treatment(self):
        def zero(**item):
            return _posted(taxes=[], total_taxes_and_charges=0.0, grand_total=200.0,
                           items=[_item(**item)])
        self.assertEqual(verify_locked_layout(self._print(zero(custom_vat_category="Z")), KIND), [])
        # The engine can set its zero-rated mark by itself, so the mark alone states nothing.
        for item in ({}, {"is_zero_rated": 1}):
            with self.subTest(item=item):
                self.assertEqual(self._codes(zero(**item)), ("uae_vat_treatment_not_stated",))
        for item in ({"is_exempt": 1}, {"is_exempt": 1, "custom_vat_category": "Z"},
                     {"custom_vat_category": "O", "is_zero_rated": 1}, {"custom_vat_category": "S"},
                     {"custom_vat_category": "Z", "custom_exemption_reason_text": "Export"}):
            with self.subTest(item=item):
                self.assertEqual(self._codes(zero(**item)), ("uae_vat_treatment_unsupported",))
        for item in ({"is_zero_rated": 1}, {"custom_vat_category": "Z"}):  # yet taxed at 5%
            with self.subTest(item=item):
                self.assertEqual(self._codes(_posted(items=[_item(**item)])),
                                 ("uae_vat_treatment_unsupported",))

    def test_prices_that_include_vat_are_refused_in_words(self):
        doc = _posted(taxes=[_vat_row(amount=5.0, included_in_print_rate=1)], net_total=100.0,
                      total_taxes_and_charges=5.0, grand_total=105.0,
                      items=[_item(qty=1.0, rate=105.0, price_list_rate=105.0, net_amount=100.0)])
        self.assertEqual(self._codes(doc), ("uae_tax_inclusive_prices_unsupported",))
        self._print(_posted(taxes=[_vat_row(included_in_print_rate=0)]))

    def test_an_unreadable_supply_date_is_refused(self):
        self.assertEqual(self._codes(_posted(custom_uae_supply_date="08/12/2026")),
                         ("uae_supply_date_invalid",))

    def test_terms_and_a_stated_amendment_reason_are_refused_not_dropped(self):
        for terms in ("<p>Net 30</p>", '<p><img src="/files/terms.png"></p>',
                      "<table><tr><td></td></tr></table>"):
            with self.subTest(terms=terms):
                self.assertEqual(self._codes(_posted(terms=terms)), ("uae_terms_unsupported",))
        for blank in (None, "", "<p>&nbsp;</p>", "<div><strong> </strong><br/></div>"):
            with self.subTest(terms=blank):
                self._print(_posted(terms=blank))
        self.assertEqual(self._codes(_posted(custom_amendment_reason="Wrong price")),
                         ("uae_amendment_reason_unsupported",))

    def test_any_other_layout_refusal_is_put_in_words(self):
        # VAT that does not match the lines: no check of the router names it.
        doc = _posted(total_taxes_and_charges=11.0, grand_total=211.0)
        self.assertEqual(self._codes(doc), ("uae_invoice_details_disagree",))
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
            self._print(doc)
        self.assertIn("Total VAT 11.00", str(caught.exception.__cause__))  # kept for support
        with self.assertRaises(BrandingError):  # a branding fault is not an invoice fault
            self._print(branding={"not_a_field": "x"})

    def test_the_pack_gives_the_trn_pattern_and_must_be_readable(self):
        self.load.return_value = _pack(vatNumberPattern="^[A-Z]{3}$")
        self.assertEqual(self._codes(), ("uae_supplier_trn_invalid", "uae_buyer_trn_invalid"))
        self.load.side_effect = OSError("synthetic")
        self.assertEqual(self._codes(), ("uae_country_pack_unavailable",))

    def test_tenant_branding_reaches_the_page(self):
        doc = self._print(branding=InvoiceBranding(display_name="Synthetic Brand"))
        self.assertIn("Synthetic Brand", doc)
        self.assertIn("Synthetic Brand", self._print(branding={"display_name": "Synthetic Brand"}))


class TestThePackFileIsChecked(unittest.TestCase):
    """The real loader on files in a folder of its own: anything unusable is refused."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / routing._AE_PACK
        self.file.parent.mkdir(parents=True)
        use_signed_vat_copy(self)

    def _print_codes(self, content, root=None):
        self.file.write_text(content if isinstance(content, str) else json.dumps(content),
                             encoding="utf-8")
        routing._load_ae_pack.cache_clear()
        self.addCleanup(routing._load_ae_pack.cache_clear)
        with mock.patch.dict(os.environ, {"PLATFORM_COMPONENTS_ROOT": str(root or self.root)}):
            try:
                render_frappe_sales_invoice_html(_posted(), frappe_module=_Site())
            except routing.UaeInvoiceNotPrintable as exc:
                return exc.codes
        return "printed"

    def test_the_configured_folder_wins_over_the_shipped_copy(self):
        # Either spelling of the folder works, as in the i18n loader. Only the configured copy has
        # a TRN pattern that refuses the synthetic TRNs, so its refusal shows which file was read.
        for root in (self.root, self.root / "components"):
            with self.subTest(root=root.name):
                self.assertEqual(self._print_codes(_pack(), root), "printed")
                self.assertEqual(self._print_codes(_pack(vatNumberPattern="^9[0-9]{14}$"), root),
                                 ("uae_supplier_trn_invalid", "uae_buyer_trn_invalid"))

    def test_an_unusable_pack_file_is_refused(self):
        def changed(**fields):
            return {**_pack(), **fields}
        templates = [{"templates": None}, {"templates": {}}, {"templates": ["x"]}, {}, None, "x"]
        for content in ("", "{", "[]", changed(countryCode="SA"), changed(packId="sa"),
                        changed(version="9.9.9"), changed(tax=None),
                        *(_pack(vatNumberPattern=p) for p in (None, 15, "", " ", "[")),
                        *(changed(printFormats=p) for p in templates)):
            with self.subTest(content=str(content)[-80:]):
                self.assertEqual(self._print_codes(content), ("uae_country_pack_unavailable",))

    def test_a_missing_pack_file_is_refused(self):
        with mock.patch.object(routing, "_AE_PACK", Path("components/none/pack.json")):
            self.assertEqual(self._print_codes(_pack()), ("uae_country_pack_unavailable",))


class TestUaePrintStaysClosedUntilReleased(unittest.TestCase):
    """ADR-0125 item 6: the shipped pack opens nothing. Outside dev and test the pack needs
    a production status, as in the pack loader, and a ``templateRef`` that names the layout."""

    def test_the_shipped_pack_and_draft_vat_file_print_nothing(self):
        routing._load_ae_pack.cache_clear()
        self.addCleanup(routing._load_ae_pack.cache_clear)
        self.assertEqual(routing._load_ae_pack(), json.loads(_AE_PACK.read_text(encoding="utf-8")))
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
            render_frappe_sales_invoice_html(_posted(), frappe_module=_Site())
        # Changed in the VAT-account slice: the VAT is read from the named account, whose file is
        # unsigned, so no rate is read or compared.
        self.assertEqual(caught.exception.codes, ("uae_vat_account_not_named",))

    def test_production_needs_the_pack_to_name_the_layout_and_the_arabic_review(self):
        for status in ("certified", "regulated"):
            for named, error in ((False, routing.UaeInvoiceNotPrintable),
                                 (True, UnreviewedArabicLabelError)):
                with self.subTest(status=status, named=named):
                    self._assert_production_refuses(self._pack_with(status, named=named), error)

    def test_production_refuses_every_other_pack_status(self):
        schema = json.loads((_AE_PACK.parents[3] / "pack.schema.json").read_text(encoding="utf-8"))
        known = schema["properties"]["status"]["enum"]
        self.assertLessEqual({"draft", "tested", "reviewed", "certified", "regulated"}, set(known))
        missing = self._pack_with("certified")
        del missing["status"]
        refused = [self._pack_with(status) for status in (
            *(s for s in known if s not in ("certified", "regulated")),
            "approved", "Certified", " certified", "", None, True, 1, ["certified"],
            {"certified": True})]
        for pack in (missing, *refused):
            with self.subTest(status=pack.get("status", "missing")):
                self._assert_production_refuses(pack, routing.UaeInvoiceNotPrintable)

    def test_the_production_statuses_are_the_pack_loaders(self):
        # Read from its source: importing the loader needs a library the bench does not have.
        tree = ast.parse((_AE_PACK.parents[3] / "loader.py").read_text(encoding="utf-8"))
        values = [node.value for node in tree.body if isinstance(node, ast.Assign)
                  and [getattr(t, "id", None) for t in node.targets] == ["PRODUCTION_STATUSES"]]
        self.assertEqual([ast.literal_eval(value.args[0]) for value in values],
                         [set(routing._PRODUCTION_STATUSES)])

    @staticmethod
    def _pack_with(status, *, named=True) -> dict:
        pack = {**_pack(), "status": status}
        if named:
            pack["printFormats"]["templates"][0]["templateRef"] = routing.TEMPLATE_REF
        return pack

    def _assert_production_refuses(self, pack, error) -> None:
        """In production, and where the environment is unknown or not set."""
        use_signed_vat_copy(self)
        for env in ("production", "staging", None):
            with self.subTest(env=env), mock.patch.dict(os.environ), \
                    mock.patch.object(routing, "_load_ae_pack", return_value=pack):
                os.environ.pop("CHANGE_ENGINE_ENV", None)
                if env:
                    os.environ["CHANGE_ENGINE_ENV"] = env
                with self.assertRaises(error) as caught:
                    render_frappe_sales_invoice_html(_posted(), frappe_module=_Site())
                if error is routing.UaeInvoiceNotPrintable:
                    self.assertEqual(caught.exception.codes, ("uae_tax_invoice_not_released",))

    def test_the_reference_names_this_layout(self):
        path, _, kind = routing.TEMPLATE_REF.partition("#")
        self.assertEqual(kind, KIND)
        self.assertIn(f'KIND = "{kind}"', (_AE_PACK.parents[6] / path).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
