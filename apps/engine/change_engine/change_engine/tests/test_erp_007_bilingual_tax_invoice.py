"""Unit and integration tests for ERP-007 bilingual Arabic/English tax invoice print format."""

from __future__ import annotations

import base64
from datetime import date, timedelta
from decimal import Decimal
import json
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from change_engine.compliance import ZatcaValidationError, decode_phase1_tlv
from change_engine.print_formats import (
    DEFAULT_BRANDING_PRIMARY,
    InvoiceBranding,
    build_qr_matrix,
    contrast_ratio,
    contrast_ratio_on_white,
    install_bilingual_tax_invoice_print_format,
    render_frappe_sales_invoice_html,
    render_qr_svg,
    render_tax_invoice_html,
    render_tax_invoice_pdf,
    resolve_invoice_branding,
    sales_invoice_to_zatca_dict,
)

# 1x1 transparent PNG
TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
TINY_PNG_URI = f"data:image/png;base64,{TINY_PNG_B64}"


def _sample_zatca_standard() -> dict:
    return {
        "invoice_id": "INV-2026-0001",
        "issue_date": "2026-11-17",
        "issue_time": "14:30:00",
        "hijri_date": "1448-06-07",
        "timezone": "Asia/Riyadh",
        "currency": "SAR",
        "invoice_type": "standard",
        "transaction_type": "tax_invoice",
        "seller": {
            "name": "Al-Noor Trading Est",
            "name_ar": "مؤسسة النور للتجارة",
            "vat_number": "300000000000003",
            "cr_number": "1010123456",
            "address": {
                "street": "King Fahd Road",
                "street_ar": "طريق الملك فهد",
                "building_no": "1234",
                "postal_code": "12345",
                "city": "Riyadh",
                "city_ar": "الرياض",
                "district": "Al-Olaya",
                "district_ar": "العليا",
                "country_code": "SA",
            },
        },
        "buyer": {
            "name": "Gulf Enterprises LLC",
            "name_ar": "شركة المشاريع الخليجية",
            "vat_number": "310122393500003",
            "address": {
                "street": "Prince Sultan Street",
                "street_ar": "شارع الأمير سلطان",
                "building_no": "5678",
                "postal_code": "23456",
                "city": "Jeddah",
                "city_ar": "جدة",
                "district": "Al-Rawdah",
                "district_ar": "الروضة",
                "country_code": "SA",
            },
        },
        "lines": [
            {
                "item_code": "ITEM-001",
                "description": "Office Desk Chair",
                "description_ar": "كرسي مكتب",
                "quantity": "2",
                "unit_price": "100.00",
                "discount": "0.00",
                "vat_rate": "0.15",
                "vat_category": "S",
            }
        ],
        "totals": {
            "total_taxable_amount": "200.00",
            "total_vat_amount": "30.00",
            "grand_total": "230.00",
        },
    }


def _sample_neutral_golden_path() -> dict:
    return {
        "invoice_id": "SINV-QA-0001",
        "issue_date": "2026-11-17",
        "currency": "QAR",
        "transaction_type": "invoice",
        "seller": {
            "name": "Golden Trading Co",
            "name_ar": "شركة التجارة الذهبية",
        },
        "buyer": {
            "name": "CUST-001",
            "name_ar": "العميل الأول",
        },
        "lines": [
            {
                "item_code": "ITEM-001",
                "description": "Trading Item (piece)",
                "description_ar": "صنف تجاري (قطعة)",
                "quantity": "10",
                "unit_price": "15.00",
                "discount": "0.00",
                "vat_rate": "0",
                "vat_category": "",
            }
        ],
        "totals": {
            "total_taxable_amount": "150.00",
            "total_vat_amount": "0.00",
            "grand_total": "150.00",
        },
    }


class TestBilingualTaxInvoiceHTML(unittest.TestCase):
    def test_standard_zatca_invoice_html_and_tlv_qr(self):
        doc_html = render_tax_invoice_html(_sample_zatca_standard(), mode="zatca_sa")

        self.assertIn('<html lang="ar" dir="rtl">', doc_html)
        self.assertIn("فاتورة ضريبية", doc_html)
        self.assertIn("Tax Invoice", doc_html)
        self.assertIn("مؤسسة النور للتجارة", doc_html)
        self.assertIn("Al-Noor Trading Est", doc_html)
        self.assertIn("شركة المشاريع الخليجية", doc_html)
        self.assertIn("Gulf Enterprises LLC", doc_html)
        self.assertIn('<bdi dir="ltr">INV-2026-0001</bdi>', doc_html)
        self.assertIn('<bdi dir="ltr">2026-11-17</bdi>', doc_html)
        self.assertIn('<bdi dir="ltr">1448-06-07</bdi>', doc_html)
        self.assertIn('<bdi dir="ltr">230.00 SAR</bdi>', doc_html)
        self.assertIn('<bdi dir="ltr">Seshna</bdi>', doc_html)
        self.assertIn('class="qr-clear-zone"', doc_html)
        self.assertIn('data-zatca-tlv="', doc_html)

        # Extract Base64 TLV from SVG attribute and verify round-trip decode
        tlv_b64 = doc_html.split('data-zatca-tlv="', 1)[1].split('"', 1)[0]
        decoded = decode_phase1_tlv(tlv_b64)
        self.assertEqual(decoded[1], "مؤسسة النور للتجارة")
        self.assertEqual(decoded[2], "300000000000003")
        self.assertEqual(decoded[3], "2026-11-17T11:30:00Z")
        self.assertEqual(decoded[4], "230.00")
        self.assertEqual(decoded[5], "30.00")

    def test_simplified_invoice_and_zero_rated_exemption_reason(self):
        data = _sample_zatca_standard()
        data["invoice_type"] = "simplified"
        data["transaction_type"] = "simplified_tax_invoice"
        data["lines"] = [
            {
                "item_code": "MED-01",
                "description": "Qualified Medicine",
                "description_ar": "دواء مؤهل",
                "quantity": "1",
                "unit_price": "100.00",
                "vat_rate": "0.00",
                "vat_category": "Z",
                "exemption_reason_code": "VATEX-SA-32",
                "exemption_reason_text": "Supply of qualifying medicines",
            }
        ]
        data["totals"] = {
            "total_taxable_amount": "100.00",
            "total_vat_amount": "0.00",
            "grand_total": "100.00",
        }
        doc_html = render_tax_invoice_html(data, mode="zatca_sa")
        self.assertIn("فاتورة ضريبية مبسطة", doc_html)
        self.assertIn("Simplified Tax Invoice", doc_html)
        self.assertIn("VATEX-SA-32", doc_html)
        self.assertIn("Supply of qualifying medicines", doc_html)

    def test_credit_and_debit_notes_render_preceding_reference(self):
        data = _sample_zatca_standard()
        data["invoice_id"] = "CN-2026-0001"
        data["transaction_type"] = "credit_note"
        data["preceding_invoice_reference"] = "INV-2026-0001"
        data["amendment_reason"] = "Damaged goods returned"
        cn_html = render_tax_invoice_html(data, mode="zatca_sa")
        self.assertIn("إشعار دائن ضريبي", cn_html)
        self.assertIn("Tax Credit Note", cn_html)
        self.assertIn('<bdi dir="ltr">INV-2026-0001</bdi>', cn_html)
        self.assertIn("Damaged goods returned", cn_html)

        data["invoice_id"] = "DN-2026-0001"
        data["transaction_type"] = "debit_note"
        dn_html = render_tax_invoice_html(data, mode="zatca_sa")
        self.assertIn("إشعار مدين ضريبي", dn_html)
        self.assertIn("Tax Debit Note", dn_html)

    def test_neutral_mode_is_independent_of_zatca_module(self):
        with patch.dict(sys.modules, {"change_engine.compliance": None}):
            doc_html = render_tax_invoice_html(_sample_neutral_golden_path(), mode="neutral")
        self.assertIn("فاتورة", doc_html)
        self.assertIn("Invoice", doc_html)
        self.assertIn('<bdi dir="ltr">150.00 QAR</bdi>', doc_html)
        self.assertNotIn("data-zatca-tlv", doc_html)

    def test_fail_closed_on_engine_total_mismatch(self):
        bad_zatca = _sample_zatca_standard()
        bad_zatca["totals"]["grand_total"] = "999.99"
        with self.assertRaises(ZatcaValidationError):
            render_tax_invoice_html(bad_zatca, mode="zatca_sa")

        bad_neutral = _sample_neutral_golden_path()
        bad_neutral["totals"]["grand_total"] = "149.99"
        with self.assertRaises(ValueError) as ctx:
            render_tax_invoice_html(bad_neutral, mode="neutral")
        self.assertIn("Engine totals disagree", str(ctx.exception))


class TestSeshnaTypographyAndName(unittest.TestCase):
    """GOV-071 (#328 review): the Seshna font stack (Readex Pro body, Cairo titles and figures, ADR-0066, BRD-011,
    WEB-028) and the product name kept in Latin letters inside the Arabic footer."""

    def setUp(self):
        self.doc_html = render_tax_invoice_html(_sample_zatca_standard(), mode="zatca_sa")

    def test_retired_brand_fonts_are_gone(self):
        for font in ("Alexandria", "Arial"):
            with self.subTest(font=font):
                self.assertNotIn(font, self.doc_html)

    def test_font_stack_and_colours_come_from_the_document_tokens(self):
        import re

        from change_engine.print_formats.document_tokens import document_tokens

        tokens = document_tokens()
        self.assertEqual(re.findall(r"--font-doc:\s*([^;]+);", self.doc_html), [tokens.font_stack])
        self.assertTrue(tokens.font_stack.startswith("'Readex Pro'"), tokens.font_stack)
        stacks = re.findall(r"font-family:\s*([^;]+);", self.doc_html)
        self.assertTrue(stacks and set(stacks) == {"var(--font-doc)", "var(--font-heading)"}, stacks)
        self.assertIn("tabular-nums", self.doc_html)
        self.assertEqual(DEFAULT_BRANDING_PRIMARY.lower(), tokens.primary.lower())
        style = self.doc_html[self.doc_html.index("<style>"):self.doc_html.index("</style>")]  # the QR svg is black
        for hex_value in set(re.findall(r"#[0-9a-fA-F]{6}\b", style)):
            self.assertIn(hex_value.lower(),
                          {tokens.primary.lower(), tokens.surface.lower(),
                           tokens.background.lower(), tokens.text.lower()}, hex_value)

    @staticmethod
    def _css_rules(doc_html: str) -> dict[str, str]:
        import re

        style = doc_html[doc_html.index("<style>"):doc_html.index("</style>")]
        return {sel.strip(): body for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", style)}

    def test_heading_stack_comes_from_the_tokens_and_styles_titles_and_figures(self):
        import re

        from change_engine.print_formats.document_tokens import document_tokens

        tokens = document_tokens()
        self.assertEqual(re.findall(r"--font-heading:\s*([^;]+);", self.doc_html),
                         [tokens.heading_font_stack])
        self.assertTrue(tokens.heading_font_stack.startswith("'Cairo'"), tokens.heading_font_stack)
        rules = self._css_rules(self.doc_html)
        for selector in (".doc-title-ar, .doc-title-en", ".num-col"):
            with self.subTest(selector):
                self.assertIn("font-family: var(--font-heading);", rules[selector])
        self.assertIn("font-variant-numeric: tabular-nums;", rules[".num-col"])

    def test_muted_text_uses_opacity_not_a_literal_and_stays_wcag_aa(self):
        import re

        from change_engine.print_formats.document_tokens import document_tokens

        tokens = document_tokens()
        text = [int(tokens.text[i:i + 2], 16) for i in (1, 3, 5)]
        rules = self._css_rules(self.doc_html)
        muted = (".doc-badge-row", ".detail-row", ".muted", ".item-desc-en", ".item-exemption",
                 ".qr-caption", ".notes-body", ".doc-footer")
        for selector in muted:
            with self.subTest(selector):
                body = rules[selector]
                self.assertIn("color: var(--doc-text);", body)
                opacity = float(re.search(r"opacity:\s*([0-9.]+);", body).group(1))
                self.assertTrue(0 < opacity < 1, opacity)
                for bg_hex in (tokens.surface, tokens.background):  # cells sit on both
                    bg = [int(bg_hex[i:i + 2], 16) for i in (1, 3, 5)]
                    blended = "#" + "".join(f"{round(b - opacity * (b - c)):02x}" for c, b in zip(text, bg))
                    self.assertGreaterEqual(contrast_ratio(blended, bg_hex), 4.5, (selector, blended, bg_hex))

    def test_borders_use_a_hairline_on_the_token_not_a_literal(self):
        import re

        rules = self._css_rules(self.doc_html)
        borders = [(sel, decl) for sel, body in rules.items()
                   for decl in re.findall(r"(?<![\w-])border(?:-(?:top|bottom|left|right))?:[^;]+;",
                                          body)]
        self.assertGreater(len(borders), 10)
        for selector, decl in borders:
            with self.subTest(selector=selector, decl=decl):
                self.assertIn("var(--", decl)
                self.assertNotRegex(decl, r"#[0-9a-fA-F]{3,8}\b")
                if "var(--doc-border)" in decl:
                    self.assertIn("0.5pt solid", decl)
        self.assertEqual(re.findall(r"--doc-border:\s*([^;]+);", self.doc_html),
                         [self._tokens_text()])

    @staticmethod
    def _tokens_text() -> str:
        from change_engine.print_formats.document_tokens import document_tokens

        return document_tokens().text

    def test_token_load_failure_fails_closed(self):
        import os
        from unittest import mock

        from change_engine.print_formats import document_tokens as dt

        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "nope.json")
            dt.document_tokens.cache_clear()
            try:
                with mock.patch.dict(os.environ, {dt.ENV_TOKENS_PATH: missing}):
                    with self.assertRaises(dt.DocumentTokenError):
                        render_tax_invoice_html(_sample_zatca_standard(), mode="zatca_sa")
                    with self.assertRaises(dt.DocumentTokenError):
                        resolve_invoice_branding(None)
                    import change_engine.print_formats as pf
                    from change_engine.print_formats import bilingual_tax_invoice as bti

                    for mod in (pf, bti):  # the lazy default primary fails closed too
                        with self.assertRaises(dt.DocumentTokenError):
                            getattr(mod, "DEFAULT_BRANDING_PRIMARY")
            finally:
                dt.document_tokens.cache_clear()

    def test_footer_keeps_seshna_in_a_latin_isolate(self):
        self.assertIn('مدعوم من <bdi dir="ltr">Seshna</bdi>', self.doc_html)
        self.assertNotIn("سيشنا", self.doc_html)


class TestBrandingAndSecurity(unittest.TestCase):
    def test_branding_contrast_and_logo_guardrails(self):
        self.assertGreaterEqual(contrast_ratio_on_white(DEFAULT_BRANDING_PRIMARY), 4.5)
        branding = InvoiceBranding(
            display_name={"ar": "النخلة للتجارة", "en": "Al Nakhla Trading"},
            primary_color="#0F766E",
            logo_data_uri=TINY_PNG_URI,
            remove_powered_by=True,
        )
        doc_html = render_tax_invoice_html(_sample_zatca_standard(), branding=branding)
        self.assertIn("#0F766E", doc_html)
        self.assertIn("النخلة للتجارة", doc_html)
        self.assertIn("Al Nakhla Trading", doc_html)
        self.assertIn("data:image/png;base64,", doc_html)
        self.assertNotIn("Powered by", doc_html)

    def test_low_contrast_or_invalid_color_rejected(self):
        with self.assertRaises(ValueError):
            resolve_invoice_branding({"primary_color": "#FFD400"})
        with self.assertRaises(ValueError):
            resolve_invoice_branding({"primary_color": "red"})

    def test_unsafe_logo_uris_rejected(self):
        svg_uri = "data:image/svg+xml;base64," + base64.b64encode(b"<svg onload='alert(1)'/>").decode()
        for bad in (
            svg_uri,
            "https://evil.example/logo.png",
            "javascript:alert(1)",
            "data:image/png;base64,!!!not-base64!!!",
        ):
            with self.subTest(uri=bad):
                with self.assertRaises(ValueError):
                    resolve_invoice_branding({"logo_data_uri": bad})

    def test_xss_payloads_are_escaped(self):
        data = _sample_neutral_golden_path()
        data["seller"]["name"] = '<script>alert("xss")</script>'
        data["lines"][0]["description"] = '<img src=x onerror="alert(1)">'
        data["notes"] = 'Note "quoted" & <tag>'
        doc_html = render_tax_invoice_html(
            data,
            mode="neutral",
            branding={"display_name": 'Tenant <b>"X"</b>'},
        )
        self.assertNotIn("<script>", doc_html)
        self.assertNotIn("<img src=x", doc_html)
        self.assertIn("&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;", doc_html)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", doc_html)
        self.assertIn("Tenant &lt;b&gt;&quot;X&quot;&lt;/b&gt;", doc_html)


class TestQrSvgGenerator(unittest.TestCase):
    def test_qr_matrix_and_svg_structure(self):
        payload = "ARVCb2JzIEJhc2VtZW50IFJlY29yZHMCDzEwMDAyNTkwNjcwMDAwMw=="
        matrix = build_qr_matrix(payload)
        self.assertGreaterEqual(len(matrix), 21)
        self.assertEqual(len(matrix), len(matrix[0]))
        svg = render_qr_svg(payload, size_mm=32.0, quiet_modules=4)
        self.assertIn("<svg ", svg)
        self.assertIn('width="32.0mm"', svg)
        self.assertIn('fill="#ffffff"', svg)
        self.assertIn('fill="#000000"', svg)
        with self.assertRaises(ValueError):
            render_qr_svg(payload, quiet_modules=2)


class TestFrappeSalesInvoiceIntegration(unittest.TestCase):
    def _mock_ksa_frappe_env(self):
        company = SimpleNamespace(
            company_name="Al-Noor Trading Est",
            custom_company_name_ar="مؤسسة النور للتجارة",
            tax_id="300000000000003",
            custom_cr_number="1010123456",
            country="Saudi Arabia",
        )
        seller_addr = SimpleNamespace(
            address_line1="King Fahd Road",
            custom_building_no="1234",
            pincode="12345",
            city="Riyadh",
            custom_district="Al-Olaya",
            country="Saudi Arabia",
        )
        customer = SimpleNamespace(
            customer_name="Gulf Enterprises LLC",
            custom_customer_name_ar="شركة المشاريع الخليجية",
            tax_id="310122393500003",
            customer_primary_address="ADDR-CUST-1",
        )
        cust_addr = SimpleNamespace(
            address_line1="Prince Sultan Street",
            custom_building_no="5678",
            pincode="23456",
            city="Jeddah",
            custom_district="Al-Rawdah",
            country="Saudi Arabia",
        )
        docs = {
            ("Company", "Al-Noor Trading Est"): company,
            ("Address", "ADDR-COMP-1"): seller_addr,
            ("Customer", "CUST-GULF"): customer,
            ("Address", "ADDR-CUST-1"): cust_addr,
        }
        stored_pfs = {}

        class _SavedDoc:
            def __init__(self, payload):
                for k, v in payload.items():
                    setattr(self, k, v)
                self.doctype = "Print Format"

            def insert(self, ignore_permissions=False):
                if self.name in stored_pfs:
                    raise RuntimeError("Duplicate Print Format")
                stored_pfs[self.name] = self

            def save(self, ignore_permissions=False):
                if self.name not in stored_pfs:
                    raise RuntimeError("Print Format does not exist")
                stored_pfs[self.name] = self

        fm = SimpleNamespace(
            session=SimpleNamespace(user="Administrator"),  # ERP-025 slice 8
            has_permission=lambda d, p="read", doc=None, throw=False: doc is not None,
            db=SimpleNamespace(
                get_single_value=lambda dt, fn: "Asia/Riyadh" if dt == "System Settings" else None,
                exists=lambda dt, name: name in stored_pfs,
                commit=lambda: None,
            ),
            get_doc=lambda arg1, arg2=None: (
                docs[(arg1, arg2)]
                if arg2 is not None and (arg1, arg2) in docs
                else (stored_pfs[arg2] if arg2 is not None else _SavedDoc(arg1))
            ),
            make_property_setter=lambda cfg: None,
        )
        return fm, stored_pfs

    def test_ksa_sales_invoice_maps_and_renders_with_qr(self):
        fm, _ = self._mock_ksa_frappe_env()
        si = SimpleNamespace(
            name="ACC-SINV-2026-0001",
            company="Al-Noor Trading Est",
            company_address="ADDR-COMP-1",
            customer="CUST-GULF",
            customer_name="Gulf Enterprises LLC",
            customer_address="ADDR-CUST-1",
            posting_date=date(2026, 11, 17),
            posting_time=timedelta(hours=14, minutes=30),
            currency="SAR",
            is_pos=0,
            is_return=0,
            is_debit_note=0,
            net_total=Decimal("200.00"),
            total_taxes_and_charges=Decimal("30.00"),
            grand_total=Decimal("230.00"),
            taxes=[SimpleNamespace(rate=15.0)],
            items=[
                SimpleNamespace(
                    item_code="ITEM-001",
                    item_name="Office Desk Chair",
                    custom_item_name_ar="كرسي مكتب",
                    qty=2,
                    rate=Decimal("100.00"),
                    discount_amount=Decimal("0.00"),
                    net_amount=Decimal("200.00"),
                    item_tax_rate=json.dumps({"VAT 15%": 15.0}),
                )
            ],
        )
        inv_dict, mode = sales_invoice_to_zatca_dict(si, frappe_module=fm)
        self.assertEqual(mode, "zatca_sa")
        self.assertEqual(inv_dict["invoice_type"], "standard")
        rendered = render_frappe_sales_invoice_html(si, frappe_module=fm)
        self.assertIn("فاتورة ضريبية", rendered)
        self.assertIn("data-zatca-tlv=", rendered)

    def test_erpnext_negative_return_invoice_maps_to_zatca_credit_note(self):
        fm, _ = self._mock_ksa_frappe_env()
        si_ret = SimpleNamespace(
            name="ACC-SINV-RET-2026-0001",
            company="Al-Noor Trading Est",
            company_address="ADDR-COMP-1",
            customer="CUST-GULF",
            customer_name="Gulf Enterprises LLC",
            customer_address="ADDR-CUST-1",
            posting_date=date(2026, 11, 17),
            posting_time=timedelta(hours=15, minutes=0),
            currency="SAR",
            is_pos=0,
            is_return=1,
            return_against="ACC-SINV-2026-0001",
            custom_amendment_reason="Returned damaged unit",
            is_debit_note=0,
            net_total=Decimal("-100.00"),
            total_taxes_and_charges=Decimal("-15.00"),
            grand_total=Decimal("-115.00"),
            taxes=[SimpleNamespace(rate=15.0)],
            items=[
                SimpleNamespace(
                    item_code="ITEM-001",
                    item_name="Office Desk Chair",
                    qty=-1,
                    rate=Decimal("100.00"),
                    discount_amount=Decimal("0.00"),
                    net_amount=Decimal("-100.00"),
                )
            ],
        )
        inv_dict, mode = sales_invoice_to_zatca_dict(si_ret, frappe_module=fm)
        self.assertEqual(mode, "zatca_sa")
        self.assertEqual(inv_dict["transaction_type"], "credit_note")
        self.assertEqual(inv_dict["totals"]["grand_total"], "115.00")
        rendered = render_frappe_sales_invoice_html(si_ret, frappe_module=fm)
        self.assertIn("إشعار دائن ضريبي", rendered)
        self.assertIn("ACC-SINV-2026-0001", rendered)
        self.assertIn("Returned damaged unit", rendered)

    def test_qatar_golden_path_sales_invoice_auto_selects_neutral_mode(self):
        company_qa = SimpleNamespace(company_name="Golden Trading Co", country="Qatar")
        fm = SimpleNamespace(
            db=SimpleNamespace(get_single_value=lambda dt, fn: "Asia/Qatar"),
            get_doc=lambda dt, name: company_qa if dt == "Company" else SimpleNamespace(),
            session=SimpleNamespace(user="Administrator"),  # ERP-025 slice 8
            has_permission=lambda d, p="read", doc=None, throw=False: doc is not None,
        )
        si_qa = SimpleNamespace(
            name="ACC-SINV-QA-0001",
            company="Golden Trading Co",
            customer="CUST-001",
            customer_name="CUST-001",
            posting_date="2026-11-17",
            posting_time="10:00:00",
            currency="QAR",
            is_return=0,
            is_debit_note=0,
            net_total=Decimal("150.00"),
            total_taxes_and_charges=Decimal("0.00"),
            grand_total=Decimal("150.00"),
            taxes=[],
            items=[
                SimpleNamespace(
                    item_code="ITEM-001",
                    item_name="Trading Item",
                    qty=10,
                    rate=Decimal("15.00"),
                    net_amount=Decimal("150.00"),
                )
            ],
        )
        rendered = render_frappe_sales_invoice_html(si_qa, frappe_module=fm)
        self.assertIn('data-print-mode="neutral"', rendered)
        self.assertIn("150.00 QAR", rendered)

    def test_install_print_format_is_idempotent_and_hooks_registered(self):
        from change_engine import hooks

        self.assertIn(
            "change_engine.print_formats.bilingual_tax_invoice.render_frappe_sales_invoice_html",
            hooks.jinja["methods"],
        )
        fm, stored_pfs = self._mock_ksa_frappe_env()
        res1 = install_bilingual_tax_invoice_print_format(frappe_module=fm)
        self.assertEqual(res1["action"], "created")
        self.assertIn("Bilingual Tax Invoice", stored_pfs)
        res2 = install_bilingual_tax_invoice_print_format(frappe_module=fm)
        self.assertEqual(res2["action"], "updated")
        self.assertEqual(
            stored_pfs["Bilingual Tax Invoice"].html,
            "{{ render_frappe_sales_invoice_html(doc) }}",
        )

    def test_real_pdf_generation_when_backend_present(self):
        try:
            pdf_bytes = render_tax_invoice_pdf(_sample_zatca_standard(), mode="zatca_sa")
        except RuntimeError as exc:
            self.skipTest(f"No PDF backend installed in unit test environment: {exc}")
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        self.assertGreater(len(pdf_bytes), 5000)


if __name__ == "__main__":
    unittest.main()


class TestBrandPrimaryContrastOnEverySurface(unittest.TestCase):
    """ERP-035 review: the brand primary is drawn on the panel background too, not only on white."""

    def test_a_primary_that_passes_on_white_but_fails_on_the_panel_is_refused(self):
        self.assertGreaterEqual(contrast_ratio_on_white("#757575"), 4.5)  # passes on white alone
        with self.assertRaisesRegex(ValueError, "WCAG AA"):
            resolve_invoice_branding({"primary_color": "#757575"})

    def test_the_default_primary_passes_on_every_surface(self):
        resolve_invoice_branding(None)


def _totals_table(doc_html: str) -> str:
    return doc_html.split('<table class="totals-table">', 1)[1].split("</table>", 1)[0]


class TestLineDiscountAllocation(unittest.TestCase):
    """ERP-030: ERP-007's own line rows show each line's share of a document discount.

    The share is the engine's ``distributed_discount_amount``, printed as held under the line
    discount. A discounted invoice is first cross-checked exactly as the branded invoice checks it
    (``check_amounts``, ERP-016) and refused on any mismatch; the invoice-level discount rows are
    printed from that check (Q-552). The share's label is unreviewed Arabic (ADR-0033), so it
    prints in dev and test only.
    """

    _TEST_ENV = {"CHANGE_ENGINE_ENV": "test"}
    # The line's own discount cell, directly followed by the share note under it.
    _DISCOUNT_CELL_BESIDE_NOTE = ('<td class="num-col"><bdi dir="ltr">0.00</bdi>'
                                  '<div class="line-alloc">')

    def _neutral(self, allocation="25.00", net="125.00", taxable="125.00", discount="25.00"):
        data = _sample_neutral_golden_path()  # one line: 10 x 15.00 = 150.00
        line = data["lines"][0]
        if allocation is not None:
            line["distributed_discount_amount"] = allocation
        if net is not None:
            line["line_net_amount"] = net
        data["totals"] = {"total_taxable_amount": taxable, "total_vat_amount": "0.00",
                          "grand_total": taxable}
        if discount is not None:
            data["totals"].update({"discount_amount": discount, "apply_discount_on": "Net Total"})
        return data

    def _zatca(self, allocation="20.00", net="180.00", discount="20.00",
               totals=("180.00", "27.00", "207.00")):
        data = _sample_zatca_standard()  # one line: 2 x 100.00 = 200.00 at 15%
        data["lines"][0].update({"distributed_discount_amount": allocation,
                                 "line_net_amount": net})
        data["totals"] = dict(zip(("total_taxable_amount", "total_vat_amount", "grand_total"),
                                  totals), discount_amount=discount, apply_discount_on="Net Total")
        return data

    def test_the_held_share_prints_under_the_line_discount(self):
        from change_engine.print_formats.document_labels import label_pair

        with patch.dict("os.environ", self._TEST_ENV):
            doc_html = render_tax_invoice_html(self._neutral(), mode="neutral")
            ar, en = label_pair("invoice_discount_included")
        cell = doc_html.split('<div class="line-alloc">', 1)[1].split("</div>", 1)[0]
        self.assertIn(ar, cell)
        self.assertIn(en, cell)
        self.assertIn('<bdi dir="ltr">25.00</bdi>', cell)
        self.assertIn('<bdi dir="ltr">125.00</bdi>', doc_html)  # the engine's line amount
        # A note beside the line's own discount (0.00), never also added into the Discount column.
        self.assertIn(self._DISCOUNT_CELL_BESIDE_NOTE, doc_html)

    def test_zatca_invoice_prints_the_share_and_keeps_its_qr(self):
        with patch.dict("os.environ", self._TEST_ENV):
            doc_html = render_tax_invoice_html(self._zatca(), mode="zatca_sa")
        self.assertIn(self._DISCOUNT_CELL_BESIDE_NOTE, doc_html)
        cell = doc_html.split('<div class="line-alloc">', 1)[1].split("</div>", 1)[0]
        self.assertIn('<bdi dir="ltr">20.00</bdi>', cell)
        self.assertIn('<bdi dir="ltr">180.00</bdi>', doc_html)
        tlv_b64 = doc_html.split('data-zatca-tlv="', 1)[1].split('"', 1)[0]
        decoded = decode_phase1_tlv(tlv_b64)
        self.assertEqual((decoded[4], decoded[5]), ("207.00", "27.00"))

    def test_a_share_that_does_not_add_up_is_refused(self):
        cases = {
            "share above the line": (
                "neutral", self._neutral("1000.00", discount="1000.00"), "exceeds the line amount"),
            "line amount without its share": (
                "neutral", self._neutral(net="130.00"), r"line_net_amount 130\.00 !="),
            "shares above the document discount": (
                "neutral", self._neutral(discount="20.00"), "carry 25.00 of the document discount"),
            "share without a document discount": (
                "neutral", self._neutral(discount=None), "carry 25.00 of the document discount"),
            "lines disagree with the totals": (
                "neutral", self._neutral(taxable="120.00"), r"!= total_taxable_amount 120\.00"),
            "zatca line amount without its share": (
                "zatca_sa", self._zatca(net="190.00"), r"line_net_amount 190\.00 !="),
            "zatca shares above the document discount": (
                "zatca_sa", self._zatca(discount="10.00"), "carry 20.00 of the document discount"),
        }
        with patch.dict("os.environ", self._TEST_ENV):
            for name, (mode, data, message) in cases.items():
                with self.subTest(name), self.assertRaisesRegex(ValueError, message):
                    render_tax_invoice_html(data, mode=mode)

    def test_the_invoice_discount_total_is_printed(self):
        from change_engine.print_formats.document_labels import label_pair

        with patch.dict("os.environ", self._TEST_ENV):
            ar, en = label_pair("invoice_discount_included")
            for invoice_type in ("standard", "simplified"):  # as the branded invoice (Q-552)
                with self.subTest(invoice_type):
                    data = self._zatca()
                    data["invoice_type"] = invoice_type
                    if invoice_type == "simplified":
                        data["transaction_type"] = "simplified_tax_invoice"
                    totals = _totals_table(render_tax_invoice_html(data, mode="zatca_sa"))
                    row = totals.split('<tr class="info-row">', 1)[1].split("</tr>", 1)[0]
                    self.assertIn(ar, row)
                    self.assertIn(en, row)
                    self.assertIn('<bdi dir="ltr">20.00 SAR</bdi>', row)
                    self.assertNotIn(">Discount<", totals)  # the lines carry all of it
            # Net Total discount of 30.00 of which the lines carry 20.00: 10.00 is left to print.
            data = self._zatca(discount="30.00", totals=("170.00", "25.50", "195.50"))
            totals = _totals_table(render_tax_invoice_html(data, mode="zatca_sa"))
            self.assertIn('<bdi dir="ltr">20.00 SAR</bdi>', totals.split("info-row", 1)[1])
            discount = totals.split(">Discount<", 1)[0].rsplit("<tr>", 1)[1]
            self.assertIn('<bdi dir="ltr">10.00 SAR</bdi>', discount)
            # Neutral mode prints the Discount row only, as the branded neutral invoice does.
            neutral = _totals_table(render_tax_invoice_html(
                self._neutral(discount="35.00", taxable="115.00"), mode="neutral"))
            self.assertNotIn("info-row", neutral)
            self.assertIn('<bdi dir="ltr">10.00 QAR</bdi>',
                          neutral.split(">Discount<", 1)[0].rsplit("<tr>", 1)[1])
            neutral = _totals_table(render_tax_invoice_html(self._neutral(), mode="neutral"))
            self.assertNotIn("info-row", neutral)
            self.assertNotIn(">Discount<", neutral)

    def test_an_invoice_without_a_discount_is_not_checked_and_prints_as_before(self):
        zero_fields = _sample_neutral_golden_path()
        zero_fields["totals"].update({"discount_amount": "0.00",
                                      "is_cash_or_non_trade_discount": "0"})
        zero_fields["lines"][0]["distributed_discount_amount"] = "0.00"
        samples = {"zatca": (_sample_zatca_standard(), "zatca_sa"),
                   "neutral": (_sample_neutral_golden_path(), "neutral"),
                   "explicit zeros": (zero_fields, "neutral")}
        # A whitespace-only cash discount flag is blank, as the check reads it (Eldon, #716 2/10).
        for where in ("top level", "totals"):
            for flag in ("  ", "\t"):
                data = _sample_neutral_golden_path()
                (data if where == "top level" else data["totals"])[
                    "is_cash_or_non_trade_discount"] = flag
                samples[f"whitespace cash flag {flag!r} at {where}"] = (data, "neutral")
        target = "change_engine.print_formats.document_reconciliation.check_amounts"
        with patch.dict("os.environ", {"CHANGE_ENGINE_ENV": ""}), \
                patch(target, side_effect=AssertionError("checked")):
            for name, (data, mode) in samples.items():
                with self.subTest(name):
                    totals = _totals_table(render_tax_invoice_html(data, mode=mode))
                    self.assertNotIn("info-row", totals)
                    self.assertNotIn(">Discount<", totals)
        # The check is stricter (unknown currency, 3-decimal unit price), so it must stay scoped
        # to discounted invoices: without a discount this invoice prints as it always has.
        strict = _sample_neutral_golden_path()
        strict["currency"] = "JPY"
        strict["lines"][0]["unit_price"] = "15.125"
        with patch.dict("os.environ", {"CHANGE_ENGINE_ENV": ""}):
            self.assertIn('<bdi dir="ltr">151.25</bdi>', render_tax_invoice_html(strict, mode="neutral"))
        strict["totals"].update({"discount_amount": "5.00", "apply_discount_on": "Net Total"})
        with self.assertRaisesRegex(ValueError, "currency 'JPY' is not supported"):
            render_tax_invoice_html(strict, mode="neutral")

    def test_a_line_only_discount_is_not_checked(self):
        # A line's own discount is no share of a document discount: the print does not send it to
        # the check (Eldon, #716 2/10) and prints it as before ERP-030.
        neutral = _sample_neutral_golden_path()  # 10 x 15.00 - 5.00 = 145.00
        neutral["lines"][0].update({"discount": "5.00", "line_net_amount": "145.00"})
        neutral["totals"] = {"total_taxable_amount": "145.00", "total_vat_amount": "0.00",
                             "grand_total": "145.00"}
        zatca = _sample_zatca_standard()  # 2 x 100.00 - 10.00 = 190.00 at 15%
        zatca["lines"][0].update({"discount": "10.00", "line_net_amount": "190.00"})
        zatca["totals"] = {"total_taxable_amount": "190.00", "total_vat_amount": "28.50",
                           "grand_total": "218.50"}
        target = "change_engine.print_formats.document_reconciliation.check_amounts"
        with patch.dict("os.environ", {"CHANGE_ENGINE_ENV": ""}), \
                patch(target, side_effect=AssertionError("checked")):
            for mode, data, discount, net in (("neutral", neutral, "5.00", "145.00"),
                                              ("zatca_sa", zatca, "10.00", "190.00")):
                with self.subTest(mode):
                    doc_html = render_tax_invoice_html(data, mode=mode)
                    self.assertIn(f'<td class="num-col"><bdi dir="ltr">{discount}</bdi></td>',
                                  doc_html)
                    self.assertIn(f'<bdi dir="ltr">{net}</bdi>', doc_html)
                    totals = _totals_table(doc_html)
                    self.assertNotIn("info-row", totals)
                    self.assertNotIn(">Discount<", totals)

    def test_a_grand_total_share_is_held_to_one_unit(self):
        # Grand Total basis (Eldon, #716 6/10): the lines' share must be within one unit (0.01) of
        # discount x the lines before it / the grand total before it. Within prints; outside, by
        # less than two units, is refused by that rule itself.
        def neutral(share):  # 10 x 15.00 with a 25.00 Grand Total discount, no VAT
            data = _sample_neutral_golden_path()
            net = format(Decimal("150.00") - Decimal(share), "f")
            data["lines"][0].update({"distributed_discount_amount": share,
                                     "line_net_amount": net})
            data["totals"] = {"total_taxable_amount": net, "total_vat_amount": "0.00",
                              "grand_total": net, "discount_amount": "25.00",
                              "apply_discount_on": "Grand Total"}
            return data

        def zatca(share, net, vat, grand):  # 2 x 100.00 at 15% with a 10.00 Grand Total discount
            data = _sample_zatca_standard()
            data["lines"][0].update({"distributed_discount_amount": share,
                                     "line_net_amount": net})
            data["totals"] = {"total_taxable_amount": net, "total_vat_amount": vat,
                              "grand_total": grand, "discount_amount": "10.00",
                              "apply_discount_on": "Grand Total"}
            return data

        with patch.dict("os.environ", self._TEST_ENV):
            # 25.00 x 150.00 / 150.01 = 24.9983: 24.99 is within one unit.
            totals = _totals_table(render_tax_invoice_html(neutral("24.99"), mode="neutral"))
            self.assertNotIn("info-row", totals)
            self.assertNotIn(">Discount<", totals)  # the lines carry all of it
            # 10.00 x 200.00 / 230.00 = 8.6957: the engine's 8.70 is within one unit.
            totals = _totals_table(render_tax_invoice_html(
                zatca("8.70", "191.30", "28.70", "220.00"), mode="zatca_sa"))
            self.assertIn('<bdi dir="ltr">8.70 SAR</bdi>', totals.split("info-row", 1)[1])
            self.assertNotIn(">Discount<", totals)
            refused = {
                # 25.00 x 150.00 / 150.02 = 24.9967; 24.98 is 0.0167 off.
                "neutral": (neutral("24.98"), r"carry 24\.98 of the Grand Total discount 25\.00; "
                                              r"the engine spreads"),
                # 10.00 x 200.00 / 230.02 = 8.6949; 8.68 is 0.0149 off.
                "zatca_sa": (zatca("8.68", "191.32", "28.70", "220.02"),
                             r"carry 8\.68 of the Grand Total discount 10\.00; the engine spreads"),
            }
            for mode, (data, message) in refused.items():
                with self.subTest(mode), self.assertRaisesRegex(ValueError, message):
                    render_tax_invoice_html(data, mode=mode)

    def test_a_discount_the_check_cannot_honour_is_refused(self):
        neutral = self._neutral
        cases = {
            "cash discount": ({"is_cash_or_non_trade_discount": "1"}, "is not supported"),
            "other discount name": ({"additional_discount_amount": "25.00"}, "is not supported"),
            "missing apply_discount_on": ({"apply_discount_on": None}, "is required"),
        }
        with patch.dict("os.environ", self._TEST_ENV):
            for name, (fields, message) in cases.items():
                data = neutral()
                data["totals"].update(fields)
                with self.subTest(name), self.assertRaisesRegex(ValueError, message):
                    render_tax_invoice_html(data, mode="neutral")
            data = neutral()
            data["lines"][0]["unit_price"] = "15.001"
            with self.assertRaisesRegex(ValueError, "more than 2 decimals"):
                render_tax_invoice_html(data, mode="neutral")
            data = neutral()
            data["lines"] = iter(data["lines"])  # read once only: refused, never half-checked
            with self.assertRaisesRegex(ValueError, "unsupported value"):
                render_tax_invoice_html(data, mode="neutral")

    def test_each_discount_field_alone_is_checked(self):
        # Every field the check knows, set alone on an invoice with no other discount, sends it to
        # the check, which refuses it: a narrower trigger would print it with the discount dropped.
        document = {
            "discount_amount": ("15.00", "apply_discount_on is required"),
            "additional_discount_amount": ("15.00", "additional_discount_amount is not supported"),
            "additional_discount_percentage": ("10", "needs the engine's discount_amount"),
            "is_cash_or_non_trade_discount": (1, "is_cash_or_non_trade_discount is not supported"),
        }
        cases = {}
        for field, (value, message) in document.items():
            for where in ("top level", "totals"):
                data = _sample_neutral_golden_path()
                (data if where == "top level" else data["totals"])[field] = value
                cases[f"{where} {field}"] = (data, message)
        for field, message in (
            ("distributed_discount_amount", "needs the engine's line_net_amount"),
            ("allocated_discount_amount", "allocated_discount_amount is not supported"),
            ("discount_allocation", "discount_allocation is not supported"),
        ):
            data = _sample_neutral_golden_path()
            data["lines"][0][field] = "15.00"
            cases[f"line {field}"] = (data, message)
        data = _sample_neutral_golden_path()
        data["lines"] = iter(data["lines"])  # not a list
        cases["lines not a list"] = (data, "unsupported value of type list_iterator")
        with patch.dict("os.environ", self._TEST_ENV):
            for name, (data, message) in cases.items():
                with self.subTest(name), self.assertRaisesRegex(ValueError, message):
                    render_tax_invoice_html(data, mode="neutral")

    def test_a_shape_the_trigger_cannot_read_is_refused(self):
        # An invoice, its totals or a line that is not a mapping counts as discounted, so the
        # check refuses it rather than the print showing an unchecked share or discount; with a
        # discount or without one, and outside dev and test too.
        class NotAMapping:  # reads like a dict (.get, [], keys) but is not a Mapping
            def __init__(self, data):
                self._data = data

            def get(self, key, default=None):
                return self._data.get(key, default)

            def __getitem__(self, key):
                return self._data[key]

            def __contains__(self, key):
                return key in self._data

            def __iter__(self):
                return iter(self._data)

            def keys(self):
                return self._data.keys()

        def share():  # 2 x 100.00 at 15%, a 999.00 share on the line, no document discount
            data = _sample_zatca_standard()
            data["lines"][0].update({"distributed_discount_amount": "999.00",
                                     "line_net_amount": "180.00"})
            data["totals"] = {"total_taxable_amount": "180.00", "total_vat_amount": "27.00",
                              "grand_total": "207.00"}
            return data

        def totals_object(discount):  # 30.00 Net Total discount the line does not carry
            data = _sample_zatca_standard()
            data["totals"] = {"total_taxable_amount": "170.00", "total_vat_amount": "25.50",
                              "grand_total": "195.50"}
            if discount:
                data["totals"].update({"discount_amount": "30.00", "apply_discount_on": "Net Total"})
            data["totals"] = NotAMapping(data["totals"])
            return data

        def lines_object(data):
            data["lines"] = [NotAMapping(line) for line in data["lines"]]
            return data

        unreadable = "unsupported value of type NotAMapping"
        cases = {
            "same data as plain mappings": (share(), r"999\.00 exceeds the line amount 200"),
            "line not a mapping, 999.00 share": (lines_object(share()), unreadable),
            "line not a mapping, no discount": (lines_object(_sample_zatca_standard()), unreadable),
            "invoice as key/value pairs, 999.00 share": (list(share().items()),
                                                         "document data must be a mapping"),
            "invoice as key/value pairs, no discount": (list(_sample_zatca_standard().items()),
                                                        "document data must be a mapping"),
            "totals not a mapping, 30.00 discount": (totals_object(True), unreadable),
            "totals not a mapping, no discount": (totals_object(False), unreadable),
        }
        for env in ("test", ""):
            with patch.dict("os.environ", {"CHANGE_ENGINE_ENV": env}):
                for name, (data, message) in cases.items():
                    with self.subTest(name, env=env), self.assertRaisesRegex(ValueError, message):
                        render_tax_invoice_html(data, mode="zatca_sa")

    def test_engine_path_prints_the_share_from_the_sales_invoice(self):
        company_qa = SimpleNamespace(company_name="Golden Trading Co", country="Qatar")
        fm = SimpleNamespace(
            db=SimpleNamespace(get_single_value=lambda dt, fn: "Asia/Qatar"),
            get_doc=lambda dt, name: company_qa if dt == "Company" else SimpleNamespace(),
            session=SimpleNamespace(user="Administrator"),  # ERP-025 slice 8
            has_permission=lambda d, p="read", doc=None, throw=False: doc is not None,
        )
        si_qa = SimpleNamespace(
            name="ACC-SINV-QA-0002", company="Golden Trading Co", customer="CUST-001",
            customer_name="CUST-001", posting_date="2026-11-17", posting_time="10:00:00",
            currency="QAR", is_return=0, is_debit_note=0, net_total=Decimal("130.00"),
            total_taxes_and_charges=Decimal("0.00"), grand_total=Decimal("130.00"), taxes=[],
            discount_amount=Decimal("20.00"), apply_discount_on="Net Total",
            items=[SimpleNamespace(item_code="ITEM-001", item_name="Trading Item", qty=10,
                                   rate=Decimal("15.00"), net_amount=Decimal("130.00"),
                                   distributed_discount_amount=Decimal("20.00"))],
        )
        with patch.dict("os.environ", self._TEST_ENV):
            rendered = render_frappe_sales_invoice_html(si_qa, frappe_module=fm)
        cell = rendered.split('<div class="line-alloc">', 1)[1].split("</div>", 1)[0]
        self.assertIn('<bdi dir="ltr">20.00</bdi>', cell)
        self.assertIn('<bdi dir="ltr">130.00</bdi>', rendered)  # the engine's net amount

    def test_no_share_prints_nothing_and_needs_no_review(self):
        with patch.dict("os.environ", {"CHANGE_ENGINE_ENV": ""}):
            for allocation in (None, "0.00"):
                with self.subTest(allocation=allocation):
                    doc_html = render_tax_invoice_html(
                        self._neutral(allocation, "150.00", "150.00", None), mode="neutral")
                    self.assertNotIn('class="line-alloc"', doc_html)

    def test_unreviewed_label_refuses_outside_dev_and_test(self):
        from change_engine.print_formats.document_labels import UnreviewedArabicLabelError

        for env in ("", "production", "staging"):
            with self.subTest(env=env), patch.dict("os.environ", {"CHANGE_ENGINE_ENV": env}):
                with self.assertRaises(UnreviewedArabicLabelError):
                    render_tax_invoice_html(self._neutral(), mode="neutral")
                with self.assertRaises(UnreviewedArabicLabelError):
                    render_tax_invoice_html(self._zatca(), mode="zatca_sa")

    def test_a_bad_share_is_refused_never_corrected(self):
        cases = {
            "-5.00": "cannot be negative",
            "25.005": "has more than 2 decimals",
            "abc": "not a valid decimal",
        }
        with patch.dict("os.environ", self._TEST_ENV):
            for value, message in cases.items():
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, message):
                    render_tax_invoice_html(self._neutral(value), mode="neutral")
            with self.assertRaisesRegex(ValueError, "needs the engine's line_net_amount"):
                render_tax_invoice_html(self._neutral(net=None), mode="neutral")

    def test_the_print_still_refuses_a_bad_share_without_the_check(self):
        # The line print's own guard stays as a second line of defence behind the check.
        from change_engine.print_formats.bilingual_tax_invoice import prepare_tax_invoice_view

        cases = {
            "-5.00": "cannot be negative",
            "25.005": "must already be rounded",
            "abc": "not a valid decimal",
        }
        with patch.dict("os.environ", self._TEST_ENV):
            for value, message in cases.items():
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, message):
                    prepare_tax_invoice_view(self._neutral(value), "neutral",
                                             show_line_allocation=True)
            with self.assertRaisesRegex(ValueError, "needs the engine's line amount"):
                prepare_tax_invoice_view(self._neutral(net=None), "neutral",
                                         show_line_allocation=True)

    def test_the_share_style_uses_tokens_only(self):
        with patch.dict("os.environ", self._TEST_ENV):
            doc_html = render_tax_invoice_html(self._neutral(), mode="neutral")
        style = doc_html[doc_html.index(".line-alloc {"):doc_html.index(".summary-section {")]
        self.assertNotRegex(style, r"#[0-9a-fA-F]{3,6}\b|font-family")
        self.assertIn("var(--doc-text)", style)


# ------------------------------------------------------------------ ERP-025 slice 8
def _card(**fields) -> SimpleNamespace:
    """An engine record: attributes, ``get`` and the field levels a user may read (level 0)."""
    card = SimpleNamespace(**fields)
    card.get = lambda key, default=None: getattr(card, key, default)
    card.get_permlevel_access = lambda ptype: [0] if ptype == "read" else [0, 1]  # only read levels count
    return card


class _RightsEngine:
    """A synthetic engine that answers rights per record, as the signed-in ``user``."""

    def __init__(self, records, invoice, *, user="accounts.user@example.test", denied=(),
                 levels=None, country="Saudi Arabia"):
        self.session = SimpleNamespace(user=user)
        self.db = SimpleNamespace(get_single_value=lambda dt, f: "Asia/Riyadh")
        self.records, self.invoice, self.denied = records, invoice, set(denied)
        self.levels = levels or {}  # doctype -> {fieldname: permlevel}
        self.asked = []
        self.local = SimpleNamespace(message_log=[{"message": "an earlier message"}])

    def get_doc(self, doctype, name):
        if (doctype, name) not in self.records:  # the engine queues a message, then raises
            self.local.message_log.append({"message": f"{doctype} {name} not found"})
            raise LookupError(name)
        return self.records[(doctype, name)]

    def has_permission(self, doctype, ptype="read", doc=None, throw=False):
        known = doc is self.invoice or any(doc is r for r in self.records.values())
        self.asked.append((doctype, ptype))
        return known and not throw and (doctype, ptype) not in self.denied

    def get_meta(self, doctype):
        fields = [SimpleNamespace(fieldname=f, permlevel=lvl)
                  for f, lvl in self.levels.get(doctype, {}).items()]
        if doctype == "Sales Invoice":
            tables = [SimpleNamespace(fieldname="items", options="Sales Invoice Item")]
        else:
            tables = []
        return SimpleNamespace(fields=fields, get_table_fields=lambda: tables)


def _ksa_records() -> dict:
    return {
        ("Company", "Al-Noor Trading Est"): _card(
            company_name="Al-Noor Trading Est", custom_company_name_ar="مؤسسة النور للتجارة",
            tax_id="300000000000003", custom_cr_number="1010123456", country="Saudi Arabia"),
        ("Address", "ADDR-COMP-1"): _card(
            address_line1="King Fahd Road", custom_building_no="1234", pincode="12345",
            city="Riyadh", custom_district="Al-Olaya", country="Saudi Arabia"),
        ("Customer", "CUST-GULF"): _card(
            customer_name="Gulf Enterprises LLC", custom_customer_name_ar="شركة المشاريع الخليجية",
            tax_id="310122393500003", customer_primary_address="ADDR-CUST-1"),
        ("Address", "ADDR-CUST-1"): _card(
            address_line1="Prince Sultan Street", custom_building_no="5678", pincode="23456",
            city="Jeddah", custom_district="Al-Rawdah", country="Saudi Arabia"),
    }


def _ksa_invoice(**changes) -> SimpleNamespace:
    fields = dict(
        name="ACC-SINV-2026-0001", company="Al-Noor Trading Est", company_address="ADDR-COMP-1",
        customer="CUST-GULF", customer_name="Gulf Enterprises LLC", customer_address="ADDR-CUST-1",
        posting_date=date(2026, 11, 17), posting_time=timedelta(hours=14, minutes=30),
        currency="SAR", is_pos=0, is_return=0, is_debit_note=0, net_total=Decimal("200.00"),
        total_taxes_and_charges=Decimal("30.00"), grand_total=Decimal("230.00"),
        taxes=[SimpleNamespace(rate=15.0)],
        items=[_card(item_code="ITEM-001", item_name="Office Desk Chair", qty=2,
                     rate=Decimal("100.00"), discount_amount=Decimal("0.00"),
                     net_amount=Decimal("200.00"), item_tax_rate=json.dumps({"VAT 15%": 15.0}))])
    fields.update(changes)
    return _card(**fields)


def _qatar_records() -> dict:
    return {
        ("Company", "Golden Trading Co"): _card(company_name="Golden Trading Co", country="Qatar"),
        ("Address", "ADDR-QA-1"): _card(address_line1="Corniche Street", city="Doha",
                                        country="Qatar"),
        ("Customer", "CUST-001"): _card(customer_name="CUST-001"),
    }


def _qatar_invoice() -> SimpleNamespace:
    return _card(
        name="ACC-SINV-QA-0001", company="Golden Trading Co", company_address="ADDR-QA-1",
        customer="CUST-001", customer_name="CUST-001", posting_date="2026-11-17",
        posting_time="10:00:00", currency="QAR", is_return=0, is_debit_note=0,
        net_total=Decimal("150.00"), total_taxes_and_charges=Decimal("0.00"),
        grand_total=Decimal("150.00"), taxes=[],
        items=[_card(item_code="ITEM-001", item_name="Trading Item", qty=10,
                     rate=Decimal("15.00"), net_amount=Decimal("150.00"))])


def _sha(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class TestInvoiceRecordsReadWithTheUsersRights(unittest.TestCase):
    """ERP-025 slice 8: the invoice and the cards it prints are read only with the user's rights."""

    # sha256 of the print on base 4dc65d44 (the old loader), all records readable.
    _PINS = {"ksa": "172c54fa96928bd32c3b4724665882b7cd38b1604cea44e0211afd73be0e30bd",
             "neutral": "ca18a89012621f28c7a176d273c7c86a3681174c3ba3fa66a5acafcaa35cebac",
             "uae": "99182dd802023d84c3b53b178967e7319323f953302086ec6542b3bf356daca7"}

    def _engine(self, kind="ksa", **kwargs):
        records, invoice = ((_ksa_records(), _ksa_invoice()) if kind == "ksa"
                            else (_qatar_records(), _qatar_invoice()))
        return _RightsEngine(records, invoice, **kwargs), invoice

    @staticmethod
    def _sha_of_print(invoice, engine) -> str:
        with patch.dict("os.environ", {"CHANGE_ENGINE_ENV": "test"}):
            return _sha(render_frappe_sales_invoice_html(invoice, frappe_module=engine))

    def _refused(self, code, engine, invoice, mode="auto"):
        from change_engine.print_formats.bilingual_tax_invoice import InvoiceReadRefused

        with self.assertRaises(InvoiceReadRefused) as caught:
            render_frappe_sales_invoice_html(invoice, mode=mode, frappe_module=engine)
        self.assertEqual(caught.exception.code, code)
        for word in ("frappe", "erpnext", "Sales Invoice", "Address", "CUST", "Al-Noor"):
            self.assertNotIn(word, str(caught.exception))

    def test_a_permitted_users_print_is_byte_for_byte_the_same(self):
        for kind in ("ksa", "neutral"):
            with self.subTest(kind=kind):
                engine, invoice = self._engine(kind)
                self.assertEqual(self._sha_of_print(invoice, engine), self._PINS[kind])
                self.assertIn(("Sales Invoice", "read"), engine.asked)
        from change_engine.tests import test_cmp_046_uae_tax_invoice as uae
        from change_engine.tests.test_cmp_046_vat_rate_file import use_signed_vat_copy

        use_signed_vat_copy(self)  # the shipped UAE VAT file is a draft (CMP-046 slice 3)
        posted = uae._posted()  # posting copies the parties (CMP-046, ADR-0142 point 8); the page is unchanged
        posted.custom_uae_party_facts = uae.party_copy(uae._Site(), posted)
        with patch.object(uae.routing, "_load_ae_pack", return_value=uae._pack()):
            self.assertEqual(self._sha_of_print(posted, uae._Site()), self._PINS["uae"])

    def test_a_blank_copy_of_the_parties_changes_no_saudi_or_neutral_print(self):
        # #1161 review Low 3: every saved invoice holds "" in the UAE copy field (CMP-046, ADR-0142 point 8).
        for kind in ("ksa", "neutral"):
            with self.subTest(kind=kind):
                engine, invoice = self._engine(kind)
                invoice.custom_uae_party_facts = ""
                self.assertEqual(self._sha_of_print(invoice, engine), self._PINS[kind])

    def test_each_record_the_user_may_not_read_is_refused_in_every_mode(self):
        for kind, mode in (("ksa", "auto"), ("ksa", "zatca_sa"), ("neutral", "auto"),
                           ("neutral", "neutral")):
            doctypes = ("Sales Invoice", "Company", "Customer", "Address")
            for doctype in doctypes:
                with self.subTest(kind=kind, mode=mode, doctype=doctype):
                    engine, invoice = self._engine(kind, denied={(doctype, "read")})
                    self._refused("invoice_not_available", engine, invoice, mode)
        engine, invoice = self._engine(denied={("Sales Invoice", "read")})  # the adapter alone
        with self.assertRaisesRegex(ValueError, "^invoice_not_available: "):
            sales_invoice_to_zatca_dict(invoice, frappe_module=engine)

    def test_each_address_alone_is_refused(self):
        for which in ("ADDR-COMP-1", "ADDR-CUST-1"):
            with self.subTest(address=which):
                engine, invoice = self._engine()
                card = engine.records[("Address", which)]
                engine.has_permission = (lambda d, p="read", doc=None, throw=False, card=card:
                                         doc is not card)
                self._refused("invoice_not_available", engine, invoice)

    def test_an_unreadable_customer_address_never_turns_into_a_simplified_invoice(self):
        engine, _ = self._engine()
        invoice = _ksa_invoice(customer_address=None, tax_id=None)  # reached through the card
        card = engine.records[("Address", "ADDR-CUST-1")]
        engine.invoice = invoice
        engine.has_permission = lambda d, p="read", doc=None, throw=False: doc is not card
        self._refused("invoice_not_available", engine, invoice)

    def test_a_missing_record_no_user_and_guest_are_refused(self):
        engine, invoice = self._engine()
        del engine.records[("Customer", "CUST-GULF")]
        self._refused("invoice_not_available", engine, invoice)
        # Missing and not allowed must look the same: the lookup's message is gone, others stay.
        self.assertEqual(engine.local.message_log, [{"message": "an earlier message"}])
        for user in (None, "", "Guest"):
            with self.subTest(user=user):
                engine, invoice = self._engine(user=user)
                self._refused("invoice_not_available", engine, invoice)
                self.assertEqual(engine.asked, [])

    def test_a_hidden_filled_field_is_refused_and_the_invoice_is_not_changed(self):
        for doctype, field in (("Company", "tax_id"), ("Customer", "tax_id"),
                               ("Address", "city"), ("Sales Invoice", "grand_total"),
                               ("Sales Invoice Item", "rate")):
            with self.subTest(doctype=doctype):
                engine, invoice = self._engine(levels={doctype: {field: 1}})
                before = dict(vars(invoice))
                self._refused("invoice_field_not_readable", engine, invoice)
                self.assertEqual(vars(invoice), before)

    def test_hidden_fields_that_are_blank_or_never_read_and_administrator_print_as_before(self):
        engine, invoice = self._engine(levels={
            "Company": {"custom_vat_note": 1, "default_bank_account": 1},
            "Sales Invoice": {"margin_note": 1, "custom_zatca_invoice_type": 1},
            "Sales Invoice Item": {"valuation_rate": 1, "margin_rate_or_amount": 1}})
        engine.records[("Company", "Al-Noor Trading Est")].default_bank_account = "BANK-1"
        invoice.margin_note = "internal"
        invoice.custom_zatca_invoice_type = None  # read by the print, but blank
        invoice.items[0].valuation_rate = Decimal("55.00")
        invoice.items[0].margin_rate_or_amount = 0  # the engine stores an unset number as 0
        self.assertEqual(self._sha_of_print(invoice, engine), self._PINS["ksa"])
        engine, invoice = self._engine(user="Administrator", levels={"Company": {"tax_id": 1}})
        self.assertEqual(self._sha_of_print(invoice, engine), self._PINS["ksa"])

    def test_a_person_who_holds_the_level_prints_and_a_hidden_zero_is_refused(self):
        """#965 review, point 3: a level the person may read hides nothing; 0 is a value, not a blank."""
        engine, invoice = self._engine(levels={"Company": {"tax_id": 1}})
        engine.records[("Company", "Al-Noor Trading Est")].get_permlevel_access = (
            lambda ptype: [0, 1] if ptype == "read" else [0])
        self.assertEqual(self._sha_of_print(invoice, engine), self._PINS["ksa"])
        engine, invoice = self._engine(levels={"Sales Invoice Item": {"rate": 1}})
        invoice.items[0].rate = 0
        self._refused("invoice_field_not_readable", engine, invoice)

    def test_a_lost_or_busy_database_is_raised_again_never_a_refusal(self):
        """ERP-025 slice 8b, review M2: a retry can clear it, so it is no final answer."""
        lost = type("OperationalError", (Exception,), {})

        def gone(*args, **kwargs):
            raise lost(2013, "Lost connection")

        for target in ("has_permission", "get_meta", "get_doc"):
            with self.subTest(target=target):
                engine, invoice = self._engine()
                engine.db.OperationalError = lost
                if target == "get_doc":
                    engine.get_doc = gone
                else:
                    setattr(engine, target, gone)
                with self.assertRaises(lost):
                    render_frappe_sales_invoice_html(invoice, frappe_module=engine)

    def test_an_engine_error_while_checking_is_a_refusal(self):
        engine, invoice = self._engine()

        def boom(*args, **kwargs):
            raise RuntimeError("synthetic")

        engine.has_permission = boom
        self._refused("invoice_not_available", engine, invoice)
        engine, invoice = self._engine()
        engine.get_meta = boom
        self._refused("invoice_field_not_readable", engine, invoice)
