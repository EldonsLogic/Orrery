"""ERP-025 slice 6: the receipt and the statement read from real engine records, and their PDF.

Runs inside the pinned bench through the CE-SEC-005 live connection (RealBenchTestCase): with
``CE_SEC_005_REAL_BENCH=1`` a missing engine or site fails closed; offline it skips. It checks what
the offline suite cannot: the engine's own permission checks for restricted users (one answer for
not found, not allowed and wrong company), the real General Ledger report and the reader's ledger sum
against the engine's own ``get_balance_on`` (imported here only: tests may, ADR-0080 point 2),
real field types (floats, dates) through the exact conversion, and the WeasyPrint PDF in the image:
A4, Arabic text in the file, fonts embedded, no URL fetched, the customer's name and a page number
on later pages, and the closing rows never alone on the last page.

Reuses the ERP-037 companies and helpers. The invoice, the payment and the users made here are
cancelled or deleted at the end. All data is synthetic and the CI site is throwaway.
"""
from __future__ import annotations

import io
import os
import re
import unittest
from unittest import mock

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.print_formats.customer_statement import render_customer_statement_html
from change_engine.print_formats import document_reader as _reader
from change_engine.print_formats.document_reader import (
    DocumentReadRefused,
    render_document_for_user,
    render_document_pdf,
)

# Import modules, not classes: a TestCase class bound by name here would be collected again.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench
from change_engine.tests import test_erp_025_customer_statement as _stmt
from change_engine.tests import test_erp_037_branded_real_bench as _e37

CUSTOMER = "ERP025 Reader Customer"
POSTED = _e37.POSTING_DATE
ACCOUNTS_USER = "accounts.erp025@example.invalid"
UAE_USER = "uae.erp025@example.invalid"
STOCK_USER = "stock.erp025@example.invalid"
HIDDEN = ("document_not_available", "document_not_available: the document is not available")


def _user(email: str, role: str, company: str) -> None:
    if not frappe.db.exists("User", email):
        frappe.get_doc({"doctype": "User", "email": email, "first_name": "ERP025",
                        "send_welcome_email": 0, "user_type": "System User",
                        "roles": [{"role": role}]}).insert(ignore_permissions=True)
    if not frappe.db.exists("User Permission", {"user": email, "allow": "Company"}):
        frappe.get_doc({"doctype": "User Permission", "user": email, "allow": "Company",
                        "for_value": company, "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)


class TestErp025DocumentReaderRealBench(_sec005_bench.RealBenchTestCase):
    _created: list = []
    _invoice: str = ""
    _payment: str = ""
    _receivable: str = ""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._created = []
        frappe.set_user("Administrator")
        for co in (_e37.KSA, _e37.UAE):
            _e37._ensure_company(co)
        _e37._ensure_fiscal_year(POSTED)
        if not frappe.db.exists("Item", _e37.ITEM):
            frappe.get_doc({"doctype": "Item", "item_code": _e37.ITEM, "item_name": "ERP037 Service",
                            "item_group": _e37._leaf("Item Group"), "stock_uom": "Nos",
                            "is_stock_item": 0}).insert(ignore_permissions=True)
        if not frappe.db.exists("Customer", CUSTOMER):
            frappe.get_doc({"doctype": "Customer", "customer_name": CUSTOMER, "customer_type": "Company",
                            "customer_group": _e37._leaf("Customer Group"),
                            "territory": _e37._leaf("Territory")}).insert(ignore_permissions=True)
        company = _e37.KSA["company"]
        cls._receivable = frappe.get_cached_value("Company", company, "default_receivable_account")
        invoice = frappe.get_doc({
            "doctype": "Sales Invoice", "company": company, "customer": CUSTOMER, "currency": "SAR",
            "posting_date": POSTED, "set_posting_time": 1, "due_date": POSTED, "update_stock": 0,
            "debit_to": cls._receivable, "items": [{"item_code": _e37.ITEM, "qty": 1, "rate": 1000.00}],
        }).insert(ignore_permissions=True)
        cls._created.append(("Sales Invoice", invoice.name))
        invoice.submit()
        cls._invoice = invoice.name
        from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

        payment = get_payment_entry("Sales Invoice", invoice.name)
        payment.update({"posting_date": POSTED, "reference_no": "TRF-025", "reference_date": POSTED,
                        "paid_to": _e37._account(company, "Asset", "Cash"), "paid_amount": 400.05,
                        "received_amount": 400.05})
        payment.references[0].allocated_amount = 400.05
        payment.insert(ignore_permissions=True)
        cls._created.append(("Payment Entry", payment.name))
        payment.submit()
        cls._payment = payment.name
        _user(ACCOUNTS_USER, "Accounts User", company)
        _user(UAE_USER, "Accounts User", _e37.UAE["company"])
        _user(STOCK_USER, "Stock User", company)
        frappe.db.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None:
                frappe.set_user("Administrator")
                for doctype, name in reversed(cls._created):
                    if frappe.db.exists(doctype, name):
                        if frappe.db.get_value(doctype, name, "docstatus") == 1:
                            frappe.get_doc(doctype, name).cancel()
                        frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
                for email in (ACCOUNTS_USER, UAE_USER, STOCK_USER):
                    for perm in frappe.get_all("User Permission", {"user": email}, pluck="name"):
                        frappe.delete_doc("User Permission", perm, ignore_permissions=True, force=True)
                    if frappe.db.exists("User", email):
                        frappe.delete_doc("User", email, ignore_permissions=True, force=True)
                frappe.db.commit()
        finally:
            super().tearDownClass()

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def _as(self, user: str, kind: str, request: dict) -> str:
        frappe.set_user(user)
        try:
            with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"}):
                return render_document_for_user(kind, request)
        finally:
            frappe.set_user("Administrator")

    def _statement_request(self, **extra) -> dict:
        return {"customer": CUSTOMER, "account": self._receivable, "from_date": POSTED[:8] + "01",
                "to_date": POSTED, **extra}

    def _hidden(self, user: str, kind: str, request: dict) -> tuple[str, str]:
        with self.assertRaises(DocumentReadRefused) as caught:
            self._as(user, kind, request)
        return caught.exception.code, str(caught.exception)

    def test_01_receipt_prints_from_the_record_for_a_permitted_user(self) -> None:
        doc = self._as(ACCOUNTS_USER, "payment_receipt", {"name": self._payment})
        for text in (self._payment, "400.05", CUSTOMER, "TRF-025", _e37.KSA["company"]):
            self.assertIn(text, doc)
        for marker in _e37.ENGINE_MARKERS:
            self.assertNotIn(marker, doc.replace("<!DOCTYPE html>", "", 1).lower(), marker)

    def test_02_receipt_not_found_not_allowed_wrong_company_give_one_answer(self) -> None:
        answers = {
            self._hidden(ACCOUNTS_USER, "payment_receipt", {"name": "ACC-PAY-NONE-0000"}),
            self._hidden(STOCK_USER, "payment_receipt", {"name": self._payment}),
            self._hidden(UAE_USER, "payment_receipt", {"name": self._payment}),
            self._hidden(ACCOUNTS_USER, "payment_receipt",
                         {"name": self._payment, "company": _e37.UAE["company"]}),
            self._hidden("Guest", "payment_receipt", {"name": self._payment}),
        }
        self.assertEqual(answers, {HIDDEN})

    def test_03_statement_prints_the_ledger_for_a_permitted_user(self) -> None:
        doc = self._as(ACCOUNTS_USER, "customer_statement", self._statement_request())
        for text in (self._invoice, self._payment, "1,000.00", "400.05", "599.95", CUSTOMER):
            self.assertIn(text, doc)
        self.assertIn("Amount you owe", doc)

    def test_04_statement_not_found_not_allowed_wrong_company_give_one_answer(self) -> None:
        answers = {
            self._hidden(ACCOUNTS_USER, "customer_statement",
                         self._statement_request(customer="ERP025 Nobody")),
            self._hidden(STOCK_USER, "customer_statement", self._statement_request()),
            self._hidden(UAE_USER, "customer_statement", self._statement_request()),
            self._hidden(ACCOUNTS_USER, "customer_statement",
                         self._statement_request(company=_e37.UAE["company"])),
        }
        self.assertEqual(answers, {HIDDEN})

    def test_05_cancelled_receipt_is_refused_not_printed(self) -> None:
        frappe.set_user("Administrator")
        copy = frappe.copy_doc(frappe.get_doc("Payment Entry", self._payment))
        copy.references = []
        copy.insert(ignore_permissions=True)
        self._created.append(("Payment Entry", copy.name))
        with self.assertRaises(ValueError) as caught:  # a draft
            self._as(ACCOUNTS_USER, "payment_receipt", {"name": copy.name})
        self.assertEqual(caught.exception.code, "receipt_not_posted")
        frappe.set_user("Administrator")
        copy.submit()
        copy.cancel()
        frappe.db.commit()
        with self.assertRaises(ValueError) as caught:
            self._as(ACCOUNTS_USER, "payment_receipt", {"name": copy.name})
        self.assertEqual(caught.exception.code, "receipt_not_posted")

    def test_06_pdf_is_a4_with_arabic_text_and_embedded_fonts(self) -> None:
        from pypdf import PdfReader

        doc = self._as(ACCOUNTS_USER, "payment_receipt", {"name": self._payment})
        pdf = PdfReader(io.BytesIO(render_document_pdf(doc)))
        box = pdf.pages[0].mediabox
        self.assertEqual((round(float(box.width)), round(float(box.height))), (595, 842))
        text = pdf.pages[0].extract_text()
        self.assertIn(self._payment, text)
        self.assertRegex(text, "[\u0600-\u06ff]")
        fonts = pdf.pages[0]["/Resources"]["/Font"]
        for ref in fonts.values():
            descendant = ref.get_object().get("/DescendantFonts")
            font = descendant[0].get_object() if descendant else ref.get_object()
            descriptor = font["/FontDescriptor"].get_object()
            self.assertTrue(any(k in descriptor for k in ("/FontFile", "/FontFile2", "/FontFile3")))
        raw = render_document_pdf(doc).lower()
        for marker in (b"frappe", b"erpnext"):
            self.assertNotIn(marker, raw)

    def test_07_pdf_fetches_no_file_and_no_url(self) -> None:
        page = "<html><body><img src='{}'/><p>x</p></body></html>"
        for url in ("file:///etc/passwd", "http://127.0.0.1:9/x.png", "https://example.invalid/x.css"):
            with self.subTest(url=url), self.assertRaises(DocumentReadRefused) as caught:
                render_document_pdf(page.format(url))
            self.assertEqual(caught.exception.code, "document_pdf_fetch_refused")
        self.assertTrue(render_document_pdf(page.format(
            "data:image/gif;base64,R0lGODlhAQABAAAAACw=")).startswith(b"%PDF-"))

    def test_08_long_statement_later_pages_and_closing_rows(self) -> None:
        from pypdf import PdfReader

        for count in (18, 40):
            with self.subTest(entries=count):
                data = _stmt._statement()
                data["entries"] = [_stmt._entry("2026-11-03", "Sales Invoice", "Sales Invoice",
                                                f"INV-LONG-{i:04d}", dr="10.00")
                                   for i in range(count)]
                total = f"{10 * count}.00"
                data["total"] = {_stmt.DR: total, _stmt.CR: "0.00"}
                data.update(_stmt._close(f"{1000 + 10 * count}.00", "0.00"))
                with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"}):
                    html = render_customer_statement_html(data)
                pages = [p.extract_text() for p in PdfReader(io.BytesIO(render_document_pdf(html))).pages]
                self.assertGreater(len(pages), 1)
                for number, text in enumerate(pages, start=1):
                    self.assertRegex(text, rf"\b{number}\s*/\s*{len(pages)}\b")
                    self.assertIn(data["customer"]["name"], text)
                last = pages[-1]
                self.assertIn(f"INV-LONG-{count - 1:04d}", last)  # an entry stands with the totals
                self.assertTrue(re.search("Amount you owe", last))

    def test_09_ledger_sum_equals_the_engines_balance(self) -> None:
        from erpnext.accounts.utils import get_balance_on

        company = _e37.KSA["company"]
        day_before = str(frappe.utils.add_days(POSTED, -1))
        for end in (POSTED, day_before):
            with self.subTest(end=end):
                frappe.set_user(ACCOUNTS_USER)
                try:
                    ours = _reader._ledger_balance(frappe, self._receivable, CUSTOMER, company,
                                                   end, 2)
                    engine = get_balance_on(account=self._receivable, date=end,
                                            party_type="Customer", party=CUSTOMER,
                                            company=company, in_account_currency=True)
                finally:
                    frappe.set_user("Administrator")
                self.assertEqual(ours, _reader._exact(engine, 2, "engine"))
                self.assertEqual(ours, "0.00" if end == day_before else "599.95")

    def test_10_a_limit_that_could_hide_ledger_entries_is_refused(self) -> None:
        company = _e37.KSA["company"]
        centre = frappe.get_cached_value("Company", company, "cost_center")
        perm = frappe.get_doc({"doctype": "User Permission", "user": ACCOUNTS_USER,
                               "allow": "Cost Center", "for_value": centre,
                               "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
        frappe.db.commit()
        try:
            with self.assertRaises(DocumentReadRefused) as caught:
                self._as(ACCOUNTS_USER, "customer_statement", self._statement_request())
            self.assertEqual(caught.exception.code, "statement_rows_may_be_hidden")
        finally:
            frappe.delete_doc("User Permission", perm.name, ignore_permissions=True, force=True)
            frappe.db.commit()
        self.assertIn("599.95", self._as(ACCOUNTS_USER, "customer_statement",
                                         self._statement_request()))


if __name__ == "__main__":
    unittest.main()
