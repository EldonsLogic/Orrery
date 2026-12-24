"""ERP-037: the Lows from the ERP-016 (PR #204) reviews, fixed before any hook or caller uses the
branded renderers.

Sources (PR #204): Eldon's approving re-review 6007168748, items 1, 3 and 4, and its open
`tr.info-row` row (first raised in 6005534869); the cross-model comment 7021338719 (blank
primary colour). Items 2 and 5 of 6007168748 are recorded in the ERP-037 session log (one is
in infra, the other would relax a refusal). The real-bench smoke render is
``test_erp_037_branded_real_bench``. All data is synthetic.
"""

from __future__ import annotations

import os
import re
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from change_engine.print_formats import (
    BrandingError,
    ENTITLEMENT_REMOVE_POWERED_BY,
    LOCKED_DOCUMENT_CSS,
    render_branded_quote_html,
    render_branded_tax_invoice_html,
    render_frappe_sales_invoice_html,
    resolve_document_branding,
    sales_invoice_to_zatca_dict,
    verify_locked_layout,
)
from change_engine.print_formats.branded_documents import UaeTaxInvoiceModeUnavailable
from change_engine.print_formats.document_labels import UnreviewedArabicLabelError
from change_engine.tests import test_erp_016_branded_templates as erp016

# Unreviewed Arabic labels render only in dev and test (ADR-0033); the suite runs as test and
# each production case patches the variable for that call only.
_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _env(value):
    env = {k: v for k, v in os.environ.items() if k != "CHANGE_ENGINE_ENV"}
    if value is not None:
        env["CHANGE_ENGINE_ENV"] = value
    return mock.patch.dict(os.environ, env, clear=True)


# ------------------------------------------------------------------ 6007168748 item 1
def _engine(company: SimpleNamespace):
    """A minimal engine module: only the Company record and the system time zone."""
    return SimpleNamespace(
        db=SimpleNamespace(get_single_value=lambda doctype, field: "Asia/Dubai"),
        get_doc=lambda doctype, name: company if doctype == "Company" else SimpleNamespace(),
        session=SimpleNamespace(user="Administrator"),  # ERP-025 slice 8
        has_permission=lambda d, p="read", doc=None, throw=False: doc is not None,
    )


def _sales_invoice(currency: str, *, company: str = "Synthetic Co") -> SimpleNamespace:
    """An engine invoice with no company address (so the seller has no address block)."""
    return SimpleNamespace(
        name="ACC-SINV-ERP037-0001", company=company, customer="CUST-1", customer_name="CUST-1",
        posting_date="2026-11-17", posting_time="10:00:00", currency=currency,
        is_return=0, is_debit_note=0, net_total=Decimal("150.00"),
        total_taxes_and_charges=Decimal("0.00"), grand_total=Decimal("150.00"), taxes=[],
        items=[SimpleNamespace(item_code="ITEM-1", item_name="Trading Item", qty=10,
                               rate=Decimal("15.00"), net_amount=Decimal("150.00"))],
    )


class TestAdapterSendsTheSellerCountry(unittest.TestCase):
    """6007168748 item 1: the UAE gate must not fail open when the invoice has no company address."""

    def _payload(self, country, currency):
        company = SimpleNamespace(company_name="Synthetic Co", country=country)
        return sales_invoice_to_zatca_dict(_sales_invoice(currency), frappe_module=_engine(company))

    def test_uae_company_without_an_address_is_refused_in_neutral_mode(self):
        for country in ("United Arab Emirates", "UAE", "AE"):
            payload, mode = self._payload(country, "USD")
            with self.subTest(country=country):
                self.assertEqual(mode, "neutral")
                self.assertNotIn("address", payload["seller"])
                self.assertEqual(payload["seller"]["country_code"], "AE")
                with self.assertRaises(UaeTaxInvoiceModeUnavailable):
                    render_branded_tax_invoice_html(payload, mode="neutral")

    def test_other_companies_without_an_address_still_render(self):
        payload, mode = self._payload("Qatar", "QAR")
        self.assertEqual((mode, payload["seller"]["country_code"]), ("neutral", "QA"))
        doc = render_branded_tax_invoice_html(payload, mode="neutral")
        self.assertEqual(verify_locked_layout(doc, "tax_invoice_neutral"), [])

    def test_no_company_country_adds_no_key(self):
        payload, _ = self._payload(None, "QAR")
        self.assertNotIn("country_code", payload["seller"])

    def test_the_address_country_is_unchanged(self):
        from change_engine.tests import test_erp_007_bilingual_tax_invoice as erp007

        fm = erp007.TestFrappeSalesInvoiceIntegration(
            "test_ksa_sales_invoice_maps_and_renders_with_qr")._mock_ksa_frappe_env()[0]
        invoice = erp016.TestAdapterEmitsDiscountFields._invoice(discount=False)
        payload, mode = sales_invoice_to_zatca_dict(invoice, frappe_module=fm)
        self.assertEqual(mode, "zatca_sa")
        self.assertEqual(payload["seller"]["country_code"], "SA")
        self.assertEqual(payload["seller"]["address"]["country_code"], "SA")
        doc = render_branded_tax_invoice_html(payload, mode="zatca_sa")
        self.assertEqual(verify_locked_layout(doc, "tax_invoice_zatca_sa_standard"), [])


# ------------------------------------------------------------------ 6007168748 item 3
class TestNeutralInvoiceLinesNeedAVatRate(unittest.TestCase):
    """6007168748 item 3: a neutral line without its rate would print 0% while totals carry VAT."""

    def test_missing_or_blank_vat_rate_is_refused(self):
        for missing in ("drop", None, "", "  "):
            data = erp016._neutral_invoice_data()
            if missing == "drop":
                data["lines"][0].pop("vat_rate")
            else:
                data["lines"][0]["vat_rate"] = missing
            with self.subTest(vat_rate=missing), \
                    self.assertRaisesRegex(ValueError, "Line 1: vat_rate is required"):
                render_branded_tax_invoice_html(data, mode="neutral")

    def test_a_second_line_is_checked_too(self):
        data = erp016._neutral_invoice_data()
        second = dict(data["lines"][0], item_code="ITEM-002")
        second.pop("vat_rate")
        data["lines"].append(second)
        data["totals"] = {"total_taxable_amount": "300.00", "total_vat_amount": "0.00",
                          "grand_total": "300.00"}
        with self.assertRaisesRegex(ValueError, "Line 2: vat_rate is required"):
            render_branded_tax_invoice_html(data, mode="neutral")

    def test_zero_rated_line_still_prints_zero(self):
        doc = render_branded_tax_invoice_html(erp016._neutral_invoice_data(), mode="neutral")
        self.assertIn('<bdi dir="ltr">0%</bdi>', doc)
        self.assertEqual(verify_locked_layout(doc, "tax_invoice_neutral"), [])


# ------------------------------------------------------------------ 6007168748 item 4
class TestHijriTextNeedsANativeReviewOutsideDevAndTest(unittest.TestCase):
    """6007168748 item 4: CMP-005's Arabic month names are unreviewed copy (ADR-0033)."""

    HIJRI_ON = {"compliance_profile": {"hijriDisplay": {"enabled": True}}}
    # The only unreviewed label on a plain invoice is the Powered-by line; removing it (with the
    # entitlement) leaves the Hijri text as the one thing under test.
    REVIEWED_ONLY = {"branding": {"show_powered_by": False},
                     "entitlements": {ENTITLEMENT_REMOVE_POWERED_BY: True}}
    CASES = (("zatca_sa", erp016._tax_invoice_data),
             ("zatca_sa", erp016._simplified_invoice_data),
             ("neutral", erp016._neutral_invoice_data))

    def test_hijri_text_is_refused_outside_dev_and_test(self):
        for value in (None, "", "production", "staging"):
            for mode, factory in self.CASES:
                with self.subTest(env=value, mode=mode, data=factory.__name__), _env(value):
                    with self.assertRaises(UnreviewedArabicLabelError) as caught:
                        render_branded_tax_invoice_html(factory(), mode=mode, **self.HIJRI_ON,
                                                        **self.REVIEWED_ONLY)
                    self.assertEqual(caught.exception.key, "hijri_month_names")

    def test_without_hijri_the_same_invoice_renders_in_production(self):
        for mode, factory in self.CASES:
            with self.subTest(mode=mode, data=factory.__name__), _env("production"):
                doc = render_branded_tax_invoice_html(factory(), mode=mode, **self.REVIEWED_ONLY)
            self.assertNotIn("data-review-status", doc)

    def test_dev_and_test_still_print_the_hijri_row(self):
        for value in ("dev", "test"):
            for mode, factory in self.CASES:
                with self.subTest(env=value, mode=mode, data=factory.__name__), _env(value):
                    doc = render_branded_tax_invoice_html(factory(), mode=mode, **self.HIJRI_ON,
                                                          **self.REVIEWED_ONLY)
                self.assertIn('data-review-status="unreviewed"', doc)


# ------------------------------------------------------------------ 6005534869 / 6007168748
class TestInformationRowHasALockedRule(unittest.TestCase):
    """`tr.info-row` (the invoice discount already in the line amounts) had no stylesheet rule."""

    RULE = re.compile(r"^\.totals-table tr\.info-row th, \.totals-table tr\.info-row td \{([^}]*)\}$",
                      re.MULTILINE)

    def test_the_locked_stylesheet_styles_the_information_row(self):
        match = self.RULE.search(LOCKED_DOCUMENT_CSS)
        self.assertIsNotNone(match)
        declarations = {part.split(":", 1)[0].strip() for part in match.group(1).split(";")
                        if part.strip()}
        # Typography only: never hidden, moved or faded (the locked regions stay visible).
        self.assertTrue(declarations)
        self.assertLessEqual(declarations, {"color", "font-weight", "font-size"})

    def test_the_row_prints_inside_the_verified_totals(self):
        # The ERP-016 round-5 fixture: a Net Total discount the engine spread into the line.
        doc = erp016._go("tax", erp016._engine_doc("tax", **erp016._NET))
        _, totals, _ = erp016._region_text(doc, "totals")
        self.assertIn('<tr class="info-row">', totals)
        self.assertEqual(verify_locked_layout(doc, "tax_invoice_zatca_sa_standard"), [])


# ------------------------------------------------------------------ #678 round 1, M1
def _vat_charged_invoice(taxes, items=None, vat="7.50"):
    """A Qatar engine invoice that charges VAT; the line rate comes only from ``taxes``."""
    net = Decimal("150.00")
    return SimpleNamespace(
        name="ACC-SINV-ERP037-0002", company="Synthetic Co", customer="CUST-1",
        customer_name="CUST-1", posting_date="2026-11-17", posting_time="10:00:00",
        currency="QAR", is_return=0, is_debit_note=0, net_total=net,
        total_taxes_and_charges=Decimal(vat), grand_total=net + Decimal(vat), taxes=taxes,
        items=items or [SimpleNamespace(item_code="ITEM-1", item_name="Trading Item", qty=10,
                                        rate=Decimal("15.00"), net_amount=net)],
    )


_QATAR = SimpleNamespace(company_name="Synthetic Co", country="Qatar")
_AMOUNT_ONLY_ROWS = {
    "no rate": [SimpleNamespace(charge_type="Actual", tax_amount=7.5)],
    "rate 0.0": [SimpleNamespace(charge_type="Actual", rate=0.0, tax_amount=7.5)],
    "amount-only row first": [SimpleNamespace(charge_type="Actual", rate=0.0, tax_amount=7.5),
                              SimpleNamespace(charge_type="On Net Total", rate=15.0)],
}


class TestAdapterSendsNoRateItDidNotFind(unittest.TestCase):
    """#678 round 1, M1: the adapter sent ``0.00`` when it found no rate, so a neutral line printed
    0% while the totals carried VAT. In neutral mode it now leaves the rate out and the branded
    renderer refuses; ZATCA mode and the installed print are unchanged."""

    def test_no_rate_found_while_vat_is_charged_is_refused(self):
        for shape, taxes in _AMOUNT_ONLY_ROWS.items():
            payload, mode = sales_invoice_to_zatca_dict(_vat_charged_invoice(taxes),
                                                        frappe_module=_engine(_QATAR))
            with self.subTest(shape=shape):
                self.assertEqual(mode, "neutral")
                self.assertNotIn("vat_rate", payload["lines"][0])
                with self.assertRaisesRegex(ValueError, "Line 1: vat_rate is required"):
                    render_branded_tax_invoice_html(payload, mode="neutral")

    def test_zatca_mode_payload_is_unchanged(self):
        for shape, taxes in _AMOUNT_ONLY_ROWS.items():
            payload, mode = sales_invoice_to_zatca_dict(_vat_charged_invoice(taxes), mode="zatca_sa",
                                                        frappe_module=_engine(_QATAR))
            with self.subTest(shape=shape):
                self.assertEqual(mode, "zatca_sa")
                self.assertEqual(payload["lines"][0]["vat_rate"],
                                 "0.00" if shape == "no rate" else "0")

    def test_installed_print_is_unchanged(self):
        html = render_frappe_sales_invoice_html(_vat_charged_invoice(_AMOUNT_ONLY_ROWS["no rate"]),
                                                frappe_module=_engine(_QATAR))
        self.assertIn('data-print-mode="neutral"', html)
        self.assertIn("0%", html)

    def test_a_line_with_its_own_zero_rate_still_renders(self):
        items = [SimpleNamespace(item_code="ITEM-1", item_name="Taxed", qty=1, rate=Decimal("50.00"),
                                 net_amount=Decimal("50.00"), item_tax_rate='{"VAT": 15}'),
                 SimpleNamespace(item_code="ITEM-2", item_name="Exempt", qty=1,
                                 rate=Decimal("100.00"), net_amount=Decimal("100.00"),
                                 item_tax_rate='{"VAT": 0}')]
        invoice = _vat_charged_invoice(_AMOUNT_ONLY_ROWS["no rate"], items=items)
        payload, _ = sales_invoice_to_zatca_dict(invoice, frappe_module=_engine(_QATAR))
        self.assertEqual([line["vat_rate"] for line in payload["lines"]], ["0.15", "0"])
        doc = render_branded_tax_invoice_html(payload, mode="neutral")
        self.assertEqual(verify_locked_layout(doc, "tax_invoice_neutral"), [])

    def test_no_vat_charged_keeps_zero(self):
        for taxes in ([], [SimpleNamespace(charge_type="On Net Total", rate=0.0)]):
            payload, _ = sales_invoice_to_zatca_dict(_vat_charged_invoice(taxes, vat="0.00"),
                                                     frappe_module=_engine(_QATAR))
            with self.subTest(taxes=taxes):
                self.assertIn(payload["lines"][0]["vat_rate"], ("0.00", "0"))
                doc = render_branded_tax_invoice_html(payload, mode="neutral")
                self.assertIn('<bdi dir="ltr">0%</bdi>', doc)


# ------------------------------------------------------------------ #678 round 1, L1
class TestCompanyThatCannotBeLoadedIsRefused(unittest.TestCase):
    """#678 round 1, L1: a Company that fails to load gave no country, so a UAE invoice printed as
    neutral. Since ERP-025 slice 8 the adapter refuses in every mode (a missing seller fact is a
    refusal); with no engine module nothing changes."""

    @staticmethod
    def _engine_failing(how):
        def get_doc(doctype, name):
            if how == "raises":
                raise RuntimeError("synthetic database error")
            return None

        return SimpleNamespace(db=SimpleNamespace(get_single_value=lambda d, f: "Asia/Dubai"),
                               get_doc=get_doc, session=SimpleNamespace(user="Administrator"),
                               has_permission=lambda d, p="read", doc=None, throw=False:
                               doc is not None)

    def test_every_mode_refuses(self):
        for how in ("raises", "returns None"):
            for mode in ("auto", "neutral", "zatca_sa"):
                with self.subTest(how=how, mode=mode), \
                        self.assertRaisesRegex(ValueError, "^invoice_not_available: "):
                    sales_invoice_to_zatca_dict(_sales_invoice("USD"), mode=mode,
                                                frappe_module=self._engine_failing(how))

    def test_without_an_engine_module_nothing_changes(self):
        payload, mode = sales_invoice_to_zatca_dict(_sales_invoice("USD"), mode="neutral")
        self.assertEqual(mode, "neutral")
        self.assertNotIn("country_code", payload["seller"])


# ------------------------------------------------------------------ 7021338719
class TestBlankPrimaryColourIsRefused(unittest.TestCase):
    """7021338719: a blank primary colour fell back to the default while a blank accent raised."""

    def test_blank_or_non_text_primary_is_refused_like_the_accent(self):
        for field in ("primary_color", "accent_color"):
            for value in ("", "   ", False, 0):
                with self.subTest(field=field, value=value), self.assertRaises(BrandingError):
                    resolve_document_branding({field: value})

    def test_an_absent_primary_still_uses_the_token_default(self):
        from change_engine.print_formats.document_layout import default_primary

        for branding in (None, {}, {"primary_color": None}):
            with self.subTest(branding=branding):
                self.assertEqual(resolve_document_branding(branding).primary_color,
                                 default_primary().lower())

    def test_documents_refuse_a_blank_primary(self):
        with self.assertRaises(BrandingError):
            render_branded_quote_html(erp016._quote_data(), branding={"primary_color": ""})


# ------------------------------------------------------------------ ERP-025 slice 2
class TestDeliveryNoteInTheSharedRegistry(unittest.TestCase):
    """ERP-025 slice 2: the delivery note is a locked kind in ``DOCUMENT_KINDS``, so the shared
    verifier and ``assert_locked_layout`` cover it; ``verify_delivery_note_layout`` delegates."""

    def _doc(self, **kwargs):
        from change_engine.print_formats.delivery_note import render_branded_delivery_note_html

        return render_branded_delivery_note_html(erp016._delivery_note_data(), **kwargs)

    def _tampered(self):
        doc = self._doc()
        price = erp016.BILINGUAL_LABELS["unit_price"][1]
        return {
            "missing region": doc.replace('data-locked-region="delivery"',
                                          'data-locked-region="x"'),
            "forbidden tag": doc.replace("</body>", "<script>1</script></body>"),
            "price label": doc.replace("</tbody>", f"<tr><td>{price}</td></tr></tbody>"),
            "missing label": doc.replace(erp016.BILINGUAL_LABELS["quantity"][0], "كمية"),
        }

    def test_the_kind_is_registered(self):
        from change_engine.print_formats.document_layout import DOCUMENT_KINDS

        self.assertIn("delivery_note", DOCUMENT_KINDS)

    def test_the_shared_verifier_accepts_the_slice_1_notes(self):
        hijri = erp016.TestCommercialHijriDate.ON
        for name, kwargs in (("plain", {}), ("hijri row", hijri)):
            with self.subTest(name), _env("test"):
                doc = self._doc(**kwargs)
                self.assertEqual(verify_locked_layout(doc, "delivery_note"), [])
                self.assertEqual(erp016.BILINGUAL_LABELS["hijri_date"][1] in doc, bool(kwargs))

    def test_the_thin_delegate_reports_what_the_shared_verifier_reports(self):
        from change_engine.print_formats.delivery_note import verify_delivery_note_layout

        for name, tampered in self._tampered().items():
            with self.subTest(name):
                problems = verify_locked_layout(tampered, "delivery_note")
                self.assertEqual(verify_delivery_note_layout(tampered), problems)
        for name in ("missing region", "forbidden tag", "missing label"):
            with self.subTest(name):
                self.assertTrue(verify_locked_layout(self._tampered()[name], "delivery_note"))

    def test_assert_locked_layout_raises_on_a_tampered_note(self):
        from change_engine.print_formats import LockedLayoutViolation, assert_locked_layout

        for name in ("missing region", "forbidden tag", "missing label"):
            with self.subTest(name), self.assertRaises(LockedLayoutViolation):
                assert_locked_layout(self._tampered()[name], "delivery_note")

    def test_the_renderer_is_exported_from_the_package(self):
        import change_engine.print_formats as print_formats

        self.assertIn("render_branded_delivery_note_html", print_formats.__all__)
        self.assertTrue(callable(print_formats.render_branded_delivery_note_html))


if __name__ == "__main__":
    unittest.main()
