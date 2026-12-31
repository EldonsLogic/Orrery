"""ERP-025 slice 6: the receipt and the statement read from real engine records, and their PDF.

Runs inside the pinned bench through the CE-SEC-005 live connection (RealBenchTestCase): with
``CE_SEC_005_REAL_BENCH=1`` a missing engine or site fails closed; offline it skips. It checks what
the offline suite cannot: the engine's own permission checks for restricted users (one answer for
not found, not allowed and wrong company), the real General Ledger report and the reader's ledger sum
against the engine's own ``get_balance_on`` (imported here only: tests may, ADR-0080 point 2),
real field types (floats, dates) through the exact conversion, and the WeasyPrint PDF in the image:
A4, Arabic text in the file, fonts embedded, no URL fetched, no engine word in the text, the decoded
streams or the properties, the customer's name and a page number on later pages, and the closing rows
never alone on the last page.

The immutable ledger is turned on here and read back, as tenant provisioning does for every site
(ERP-022), and its old value is put back at the end (Eldon's review of #939, item 51): in CI an
earlier module had turned it on, and a run without it saw another ledger. With it, a cancel
books reversing entries on the cancel date, so the cancelled payment of test_05 has its own
customer and the 599.95 anchor of the main customer stays independent; test_11 prints a
statement with a payment cancelled today, in date order (items 14 and 51).

ERP-025 slice 7c part 2 (test_13 to test_17): the route's statement through our record ids, the account the engine
uses, the entry count, the one answer for a hidden or missing customer even over the PDF cap, the cap refused before
the report, a ledger field moved to a permission level the user may not read (ADR-0145 1.8), on both statements,
and a customer with entries on a second receivable account of the company, which the route refuses rather than
print a statement that leaves them out.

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

from change_engine.print_formats.customer_statement import StatementRefused as _StatementRefused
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
CANCEL_CUSTOMER = "ERP025 Cancelled Payment Customer"  # test_05's own: its cancel moves no other figure
SEQUENCE_CUSTOMER = "ERP025 Date Order Customer"  # test_11's own
TWO_ACCOUNTS_CUSTOMER = "ERP025 Two Accounts Customer"  # test_17's own
SECOND_RECEIVABLE = "ERP025 Second Receivable"
POSTED = _e37.POSTING_DATE
ACCOUNTS_USER = "accounts.erp025@example.invalid"
UAE_USER = "uae.erp025@example.invalid"
STOCK_USER = "stock.erp025@example.invalid"
# Eldon's item 43: an accounts user of company 1 limited to another customer.
LIMITED_USER = "limited.erp025@example.invalid"
HIDDEN = ("document_not_available", "document_not_available: the document is not available")
ENGINE_WORDS = ("frappe", "erpnext", "weasyprint")  # ADR-0016: none may be in a customer's PDF


def _engine_words(pdf: bytes) -> list[str]:
    """The engine words found anywhere in the PDF (ADR-0145 tests, the #1177 review's Low): the raw file, each
    page's extracted text, the properties (title, author, creator, producer and the rest), every object and every
    decoded stream (page content, fonts and their name tables, XMP metadata), in ASCII and in UTF-16BE, any case.
    A stream that cannot be decoded raises, so the test fails instead of skipping it."""
    from pypdf import PdfReader
    from pypdf.generic import StreamObject

    reader = PdfReader(io.BytesIO(pdf), strict=True)
    blobs = [pdf] + [page.extract_text().encode("utf-8") for page in reader.pages]
    blobs += [f"{key} {value}".encode("utf-8") for key, value in (reader.metadata or {}).items()]
    for number in range(1, int(reader.trailer["/Size"])):
        obj = reader.get_object(number)
        if isinstance(obj, StreamObject):
            blobs.append(obj.get_data())
        blobs.append(repr(obj).encode("utf-8"))
    return [word for word in ENGINE_WORDS
            if any(form in blob.lower() for blob in blobs for form in (word.encode(), word.encode("utf-16-be")))]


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
    _ledger_was: int = 0

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._created = []
        frappe.set_user("Administrator")
        for co in (_e37.KSA, _e37.UAE):
            _e37._ensure_company(co)
        _e37._ensure_fiscal_year(POSTED)
        today = str(frappe.utils.getdate())
        _e37._ensure_fiscal_year(today)  # reversals are booked on the cancel date
        cls._ledger_was = frappe.db.get_single_value("Accounts Settings", "enable_immutable_ledger") or 0
        frappe.db.set_single_value("Accounts Settings", "enable_immutable_ledger", 1)
        if frappe.db.get_single_value("Accounts Settings", "enable_immutable_ledger") != 1:
            raise AssertionError("the immutable ledger did not turn on")
        if not frappe.db.exists("Item", _e37.ITEM):
            frappe.get_doc({"doctype": "Item", "item_code": _e37.ITEM, "item_name": "ERP037 Service",
                            "item_group": _e37._leaf("Item Group"), "stock_uom": "Nos",
                            "is_stock_item": 0}).insert(ignore_permissions=True)
        for name in (CUSTOMER, CANCEL_CUSTOMER, SEQUENCE_CUSTOMER):
            if not frappe.db.exists("Customer", name):
                frappe.get_doc({"doctype": "Customer", "customer_name": name, "customer_type": "Company",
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
        _user(LIMITED_USER, "Accounts User", company)
        if not frappe.db.exists("User Permission", {"user": LIMITED_USER, "allow": "Customer"}):
            frappe.get_doc({"doctype": "User Permission", "user": LIMITED_USER, "allow": "Customer",
                            "for_value": CANCEL_CUSTOMER, "apply_to_all_doctypes": 1}).insert(
                                ignore_permissions=True)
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
                for email in (ACCOUNTS_USER, UAE_USER, STOCK_USER, LIMITED_USER):
                    for perm in frappe.get_all("User Permission", {"user": email}, pluck="name"):
                        frappe.delete_doc("User Permission", perm, ignore_permissions=True, force=True)
                    if frappe.db.exists("User", email):
                        frappe.delete_doc("User", email, ignore_permissions=True, force=True)
                frappe.db.set_single_value("Accounts Settings", "enable_immutable_ledger",
                                           cls._ledger_was)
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
        # Eldon's item 22: no queued engine message ("... not found") tells whether it exists.
        self.assertEqual(frappe.local.message_log, [], (user, request))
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
            self._hidden(LIMITED_USER, "payment_receipt", {"name": self._payment}),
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
            self._hidden(LIMITED_USER, "customer_statement", self._statement_request()),
            self._hidden(UAE_USER, "customer_statement", self._statement_request()),
            self._hidden(ACCOUNTS_USER, "customer_statement",
                         self._statement_request(company=_e37.UAE["company"])),
        }
        self.assertEqual(answers, {HIDDEN})

    def test_05_cancelled_receipt_is_refused_not_printed(self) -> None:
        frappe.set_user("Administrator")
        copy = frappe.copy_doc(frappe.get_doc("Payment Entry", self._payment))
        copy.update({"party": CANCEL_CUSTOMER, "party_name": CANCEL_CUSTOMER, "references": []})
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
        # The immutable ledger (on, as on every tenant site): the cancel leaves the payment's entry
        # live on its own date and books a live reversal on the cancel date.
        today = frappe.utils.getdate()
        rows = frappe.get_all("GL Entry", filters={"voucher_no": copy.name, "party": CANCEL_CUSTOMER},
                              fields=["posting_date", "is_cancelled", "debit_in_account_currency",
                                      "credit_in_account_currency"], order_by="posting_date asc")
        self.assertEqual([(str(r.posting_date), r.is_cancelled, float(r.debit_in_account_currency),
                           float(r.credit_in_account_currency)) for r in rows],
                         [(POSTED, 0, 0.0, 400.05), (str(today), 0, 400.05, 0.0)])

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
        self.assertEqual(_engine_words(render_document_pdf(doc)), [])  # text, streams and properties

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

        for count in (18, 40, 41, 70, 100):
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
                pdf = render_document_pdf(html)
                self.assertEqual(_engine_words(pdf), [])
                pages = [p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages]
                self.assertGreater(len(pages), 1)
                for number, text in enumerate(pages, start=1):
                    self.assertRegex(text, rf"\b{number}\s*/\s*{len(pages)}\b")
                    self.assertIn(data["customer"]["name"], text)
                last = pages[-1]
                self.assertIn(f"INV-LONG-{count - 1:04d}", last)  # an entry stands with the totals
                self.assertTrue(re.search("Amount you owe", last))
                # Every seam: no entry is split, so on each page its number, date and type label
                # come together, and each number is on exactly one page.
                seen = []
                for number, text in enumerate(pages, start=1):
                    numbers = re.findall(r"INV-LONG-\d{4}", text)
                    self.assertEqual((len(re.findall("2026-11-03", text)),
                                      text.count("Invoice")),  # joined to its neighbours
                                     (len(numbers), len(numbers)), f"page {number}")
                    seen += numbers
                self.assertEqual(sorted(seen), [f"INV-LONG-{i:04d}" for i in range(count)])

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

    def test_11_a_payment_cancelled_today_prints_in_date_order(self) -> None:
        # Eldon's items 51 and 14: invoice, payment, second invoice, then the payment cancelled
        # today. The report groups the reversal with its payment; the statement up to today
        # prints every entry in date order, and its last line equals the engine's balance.
        from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
        from erpnext.accounts.utils import get_balance_on

        frappe.set_user("Administrator")
        company, today = _e37.KSA["company"], str(frappe.utils.getdate())
        second_day = str(frappe.utils.add_days(POSTED, 1))

        def invoice(day: str, rate: float) -> str:
            doc = frappe.get_doc({
                "doctype": "Sales Invoice", "company": company, "customer": SEQUENCE_CUSTOMER,
                "currency": "SAR", "posting_date": day, "set_posting_time": 1, "due_date": day,
                "update_stock": 0, "debit_to": self._receivable,
                "items": [{"item_code": _e37.ITEM, "qty": 1, "rate": rate}]}).insert(ignore_permissions=True)
            self._created.append(("Sales Invoice", doc.name))
            doc.submit()
            return doc.name

        first = invoice(POSTED, 500.00)
        payment = get_payment_entry("Sales Invoice", first)
        payment.update({"posting_date": POSTED, "reference_no": "TRF-011", "reference_date": POSTED,
                        "paid_to": _e37._account(company, "Asset", "Cash"), "paid_amount": 300.00,
                        "received_amount": 300.00})
        payment.references[0].allocated_amount = 300.00
        payment.insert(ignore_permissions=True)
        self._created.append(("Payment Entry", payment.name))
        payment.submit()
        second = invoice(second_day, 200.00)
        payment.reload()
        payment.cancel()
        frappe.db.commit()

        doc = self._as(ACCOUNTS_USER, "customer_statement",
                       self._statement_request(customer=SEQUENCE_CUSTOMER, to_date=today))
        body = doc[doc.index("<tbody>"):].replace("<wbr/>", "")
        days = re.findall(r"\d{4}-\d{2}-\d{2}", body)
        self.assertEqual(days, sorted(days))
        self.assertEqual(days, [POSTED, POSTED, second_day, today])
        for number, times in ((first, 1), (second, 1), (payment.name, 2)):
            self.assertEqual(body.count(number), times, number)
        frappe.set_user(ACCOUNTS_USER)
        try:
            engine = get_balance_on(account=self._receivable, date=today, party_type="Customer",
                                    party=SEQUENCE_CUSTOMER, company=company, in_account_currency=True)
        finally:
            frappe.set_user("Administrator")
        self.assertEqual(_reader._exact(engine, 2, "engine"), "700.00")
        last = doc[doc.index('<tr class="grand-row last-line">'):]
        self.assertIn("700.00", last)
        self.assertIn("Amount you owe", last)

    def test_12_an_engine_word_in_a_compressed_stream_or_a_property_is_found(self) -> None:
        """The check of test_06 is not a raw byte search: a word planted in a Flate stream, or in a UTF-16 title,
        is not in the raw bytes and is still found."""
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import DecodedStreamObject, NameObject

        doc = self._as(ACCOUNTS_USER, "payment_receipt", {"name": self._payment})
        clean = render_document_pdf(doc)
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 9 Tf (Frappe) Tj ET")
        title = "\u0625\u064a\u0635\u0627\u0644 ERPNext"  # Arabic first: the title is written in UTF-16BE
        for word in ("frappe", "erpnext"):
            with self.subTest(word=word):
                writer = PdfWriter(clone_from=PdfReader(io.BytesIO(clean)))
                if word == "frappe":
                    writer._root_object[NameObject("/Planted")] = writer._add_object(stream.flate_encode())
                else:
                    writer.add_metadata({"/Title": title})
                out = io.BytesIO()
                writer.write(out)
                planted = out.getvalue()
                self.assertNotIn(word.encode(), planted.lower())  # a raw byte search misses it
                self.assertEqual(_engine_words(planted), [word])

    # ERP-025 slice 7c part 2: the route's statement (`read_member_statement`), read as the user on the real engine.
    # No PDF is rendered here: the reader's page and entry count are enough, and the CE-SEC-005 phase stays short.

    def _member(self, user: str, _who: str = CUSTOMER, **change):
        from change_engine.adapter.record_events import _live_subject_id
        from change_engine.api.act_as_hook import member_statement_request

        frappe.set_user("Administrator")
        ids = {"customer": _live_subject_id(frappe.db, "customer", _who),
               "company": _live_subject_id(frappe.db, "company", _e37.KSA["company"])}
        self.assertTrue(all(ids.values()), "every customer and company has a live record id")
        body = {"customer": ids["customer"], "from_date": POSTED[:8] + "01", "to_date": POSTED, **change}
        body = {k: (ids[v[1:]] if isinstance(v, str) and v.startswith("@") else v) for k, v in body.items()
                if v is not None}
        frappe.set_user(user)
        try:
            with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"}):
                return _reader.read_member_statement(member_statement_request(body))
        finally:
            frappe.set_user("Administrator")

    def test_13_route_statement_maps_ids_picks_the_account_and_counts_its_entries(self) -> None:
        page = self._as(ACCOUNTS_USER, "customer_statement", self._statement_request())
        for change in ({}, {"company": "@company"}):
            with self.subTest(change=change):
                html, entries = self._member(ACCOUNTS_USER, **change)
                self.assertEqual(html, page)  # the company's default receivable account: the same statement
                self.assertEqual(entries, 2)  # the invoice and the payment
        from change_engine.adapter.record_events import _live_subject_id

        other = _live_subject_id(frappe.db, "company", _e37.UAE["company"])
        with self.assertRaises(DocumentReadRefused) as caught:  # a company the user may not read
            self._member(ACCOUNTS_USER, company=other)
        self.assertEqual(caught.exception.code, "document_not_available")

    def test_14_a_hidden_or_missing_customer_is_the_one_answer_even_over_the_cap(self) -> None:
        answers = set()
        with mock.patch.object(_reader, "PDF_MAX_STATEMENT_ENTRIES", 0):
            for user, change in ((LIMITED_USER, {}), (STOCK_USER, {}),
                                 (ACCOUNTS_USER, {"customer": "rec_01KDQ0V3C70R000000000000ZZ"}),
                                 (ACCOUNTS_USER, {"customer": CUSTOMER})):  # a name is not our id
                with self.subTest(user=user, change=change), self.assertRaises(DocumentReadRefused) as caught:
                    self._member(user, **change)
                answers.add((caught.exception.code, str(caught.exception)))
                self.assertEqual(frappe.local.message_log, [])
        self.assertEqual(answers, {HIDDEN})

    def test_15_over_the_pdf_cap_is_refused_before_the_report_runs(self) -> None:
        with mock.patch.object(_reader, "PDF_MAX_STATEMENT_ENTRIES", 1), \
                mock.patch.object(_reader, "_report_rows", side_effect=AssertionError("the report ran")):
            with self.assertRaises(DocumentReadRefused) as caught:
                self._member(ACCOUNTS_USER)
        self.assertEqual(caught.exception.code, "document_pdf_too_long")
        with mock.patch.object(_reader, "PDF_MAX_STATEMENT_ENTRIES", 2):
            self.assertEqual(self._member(ACCOUNTS_USER)[1], 2)  # exactly the cap prints

    def test_16_a_ledger_field_the_users_role_hides_refuses_the_statement(self) -> None:
        """ADR-0145 1.8: a top-level ledger entry field moved to a permission level the user's role may not read: a
        printed one, and a company-currency side the report nets and sides its rows on."""
        from frappe.custom.doctype.property_setter.property_setter import make_property_setter

        for field in ("voucher_no", "debit"):
            with self.subTest(field=field):
                frappe.set_user("Administrator")
                setter = make_property_setter("GL Entry", field, "permlevel", 1, "Int")

                def remove(name: str = setter.name) -> None:
                    frappe.set_user("Administrator")
                    if frappe.db.exists("Property Setter", name):
                        frappe.delete_doc("Property Setter", name, ignore_permissions=True, force=True)
                    frappe.clear_cache(doctype="GL Entry")
                    frappe.db.commit()

                self.addCleanup(remove)
                frappe.clear_cache(doctype="GL Entry")
                frappe.db.commit()
                self.assertEqual(frappe.get_meta("GL Entry").get_field(field).permlevel, 1)
                for call in (lambda: self._member(ACCOUNTS_USER),
                             lambda: self._as(ACCOUNTS_USER, "customer_statement", self._statement_request())):
                    with self.assertRaises(DocumentReadRefused) as caught:
                        call()
                    self.assertEqual(caught.exception.code, "statement_rows_may_be_hidden")
                remove()
                self.assertEqual(self._member(ACCOUNTS_USER)[1], 2)  # the same user prints once the field is back

    def test_17_entries_on_a_second_receivable_account_refuse_the_route_statement(self) -> None:
        """The route reads one account; a customer with live entries on another account of the company is refused."""
        frappe.set_user("Administrator")
        company = _e37.KSA["company"]
        if not frappe.db.exists("Customer", TWO_ACCOUNTS_CUSTOMER):
            frappe.get_doc({"doctype": "Customer", "customer_name": TWO_ACCOUNTS_CUSTOMER, "customer_type": "Company",
                            "customer_group": _e37._leaf("Customer Group"),
                            "territory": _e37._leaf("Territory")}).insert(ignore_permissions=True)
        second = frappe.db.get_value("Account", {"account_name": SECOND_RECEIVABLE, "company": company}) or \
            frappe.get_doc({"doctype": "Account", "account_name": SECOND_RECEIVABLE, "company": company,
                            "parent_account": frappe.db.get_value("Account", self._receivable, "parent_account"),
                            "account_type": "Receivable", "account_currency": "SAR", "is_group": 0,
                            }).insert(ignore_permissions=True).name
        frappe.db.set_value("Account", second, "disabled", 0)  # a run before this one switched it off
        invoices = []

        def remove() -> None:
            frappe.set_user("Administrator")
            for name in reversed(invoices):
                if frappe.db.get_value("Sales Invoice", name, "docstatus") == 1:
                    frappe.get_doc("Sales Invoice", name).cancel()
                frappe.delete_doc("Sales Invoice", name, ignore_permissions=True, force=True)
            try:  # the cancelled entries still name it; then it stays, switched off
                frappe.delete_doc("Account", second, ignore_permissions=True, force=True)
            except Exception:
                frappe.db.rollback()
                frappe.db.set_value("Account", second, "disabled", 1)
            frappe.db.commit()

        self.addCleanup(remove)
        for account in (self._receivable, second):
            invoice = frappe.get_doc({
                "doctype": "Sales Invoice", "company": company, "customer": TWO_ACCOUNTS_CUSTOMER, "currency": "SAR",
                "posting_date": POSTED, "set_posting_time": 1, "due_date": POSTED, "update_stock": 0,
                "debit_to": account, "items": [{"item_code": _e37.ITEM, "qty": 1, "rate": 100.00}],
            }).insert(ignore_permissions=True)
            invoices.append(invoice.name)
            invoice.submit()
        frappe.db.commit()
        for change in ({}, {"company": "@company"}):
            with self.subTest(change=change), self.assertRaises(DocumentReadRefused) as caught:
                self._member(ACCOUNTS_USER, TWO_ACCOUNTS_CUSTOMER, **change)
            self.assertEqual(caught.exception.code, "statement_entries_on_other_account")
        # A User Permission on Account for ledger entries that names the chosen account hides the second account's
        # entries from the route's count, so the route refuses any Account permission on ledger entries before it
        # counts. (One for every record type also hides the company, whose record links other accounts, so the
        # route refuses that one before any count.)
        permission = frappe.get_doc({"doctype": "User Permission", "user": ACCOUNTS_USER, "allow": "Account",
                                     "for_value": self._receivable, "apply_to_all_doctypes": 0,
                                     "applicable_for": "GL Entry"}).insert(ignore_permissions=True)

        def unlimit() -> None:
            frappe.set_user("Administrator")
            if frappe.db.exists("User Permission", permission.name):
                frappe.delete_doc("User Permission", permission.name, ignore_permissions=True, force=True)
            frappe.db.commit()

        self.addCleanup(unlimit)
        frappe.db.commit()
        for change in ({}, {"company": "@company"}):
            with self.subTest(limit="the chosen account", change=change), \
                    self.assertRaises(DocumentReadRefused) as caught:
                self._member(ACCOUNTS_USER, TWO_ACCOUNTS_CUSTOMER, **change)
            self.assertEqual(caught.exception.code, "statement_rows_may_be_hidden")
        unlimit()
        # the slice-6 statement names its account and still prints each one
        for account, invoice in zip((self._receivable, second), invoices):
            page = self._as(ACCOUNTS_USER, "customer_statement",
                            {"customer": TWO_ACCOUNTS_CUSTOMER, "account": account,
                             "from_date": POSTED[:8] + "01", "to_date": POSTED})
            self.assertIn(invoice, page)
            self.assertNotIn(invoices[1 - invoices.index(invoice)], page)

    def test_18_an_advance_account_and_a_foreign_currency_account_refuse_the_route_statement(self) -> None:
        """Card 25 A on the real engine: a customer's live entries on an advance account (a receivable-type
        liability carrying the party, as the engine books advances in a separate party account) or on a receivable
        account in another currency not set on the customer refuse the whole statement before the report."""
        frappe.set_user("Administrator")
        company = _e37.KSA["company"]
        made: list[tuple[str, str]] = []

        def remove() -> None:
            frappe.set_user("Administrator")
            frappe.db.rollback()
            for doctype, name in reversed(made):
                if not frappe.db.exists(doctype, name):
                    continue
                if doctype == "Account":
                    try:  # the cancelled entries still name it; then it stays, switched off
                        frappe.delete_doc("Account", name, ignore_permissions=True, force=True)
                    except Exception:
                        frappe.db.rollback()
                        frappe.db.set_value("Account", name, "disabled", 1)
                    continue
                if frappe.db.get_value(doctype, name, "docstatus") == 1:
                    frappe.get_doc(doctype, name).cancel()
                frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
            frappe.db.commit()

        self.addCleanup(remove)
        parent = frappe.db.get_value("Account", self._receivable, "parent_account")
        liabilities = frappe.get_all("Account", filters={"company": company, "is_group": 1, "root_type": "Liability",
                                                         "parent_account": ["is", "set"]}, pluck="name", limit=1)[0]
        cash = _e37._account(company, "Asset", "Cash")
        cases = (("ERP025 Advance Customer", "ERP025 Advances Received", liabilities, "SAR", 0, 300),
                 ("ERP025 USD Customer", "ERP025 Debtors USD", parent, "USD", 10, 0))
        for customer, account_name, account_parent, currency, debit, credit in cases:
            with self.subTest(customer=customer):
                frappe.set_user("Administrator")
                if not frappe.db.exists("Customer", customer):
                    frappe.get_doc({"doctype": "Customer", "customer_name": customer, "customer_type": "Company",
                                    "customer_group": _e37._leaf("Customer Group"),
                                    "territory": _e37._leaf("Territory")}).insert(ignore_permissions=True)
                account = frappe.db.get_value("Account", {"account_name": account_name, "company": company})
                if not account:
                    account = frappe.get_doc({"doctype": "Account", "account_name": account_name, "company": company,
                                              "parent_account": account_parent, "account_type": "Receivable",
                                              "account_currency": currency, "is_group": 0,
                                              }).insert(ignore_permissions=True).name
                made.append(("Account", account))
                frappe.db.set_value("Account", account, "disabled", 0)
                rate = 3.75 if currency == "USD" else 1
                amount = (debit or credit) * rate
                entry = frappe.get_doc({
                    "doctype": "Journal Entry", "company": company, "posting_date": POSTED, "voucher_type":
                    "Journal Entry", "multi_currency": int(currency != "SAR"), "user_remark": "ERP025 card 25",
                    "accounts": [
                        {"account": account, "party_type": "Customer", "party": customer, "exchange_rate": rate,
                         "debit_in_account_currency": debit, "credit_in_account_currency": credit,
                         "is_advance": "Yes" if credit else "No"},
                        {"account": cash, "exchange_rate": 1, "debit_in_account_currency": amount if credit else 0,
                         "credit_in_account_currency": 0 if credit else amount}]}).insert(ignore_permissions=True)
                made.append(("Journal Entry", entry.name))
                entry.submit()
                frappe.db.commit()
                self.assertTrue(frappe.db.count("GL Entry", {"account": account, "party": customer,
                                                             "is_cancelled": 0}))
                for change in ({}, {"company": "@company"}):
                    with self.subTest(change=change), self.assertRaises(DocumentReadRefused) as caught, \
                            mock.patch.object(_reader, "_report_rows", side_effect=AssertionError("the report ran")):
                        self._member(ACCOUNTS_USER, customer, **change)
                    self.assertEqual(caught.exception.code, "statement_entries_on_other_account")

    def test_19_a_finance_book_pair_that_nets_to_zero_refuses_the_route_statement(self) -> None:
        """The report leaves out entries of a finance book other than the company's, and the ledger sum keeps them:
        a pair that nets to zero would print neither with sums that agree. The route refuses before the report."""
        frappe.set_user("Administrator")
        company, customer, book = _e37.KSA["company"], "ERP025 Finance Book Customer", "ERP025 Book"
        made: list[tuple[str, str]] = []

        def remove() -> None:
            frappe.set_user("Administrator")
            frappe.db.rollback()
            for doctype, name in reversed(made):
                if frappe.db.exists(doctype, name):
                    if frappe.db.get_value(doctype, name, "docstatus") == 1:
                        frappe.get_doc(doctype, name).cancel()
                    frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
            frappe.db.commit()

        self.addCleanup(remove)
        if not frappe.db.exists("Customer", customer):
            frappe.get_doc({"doctype": "Customer", "customer_name": customer, "customer_type": "Company",
                            "customer_group": _e37._leaf("Customer Group"),
                            "territory": _e37._leaf("Territory")}).insert(ignore_permissions=True)
        if not frappe.db.exists("Finance Book", book):
            frappe.get_doc({"doctype": "Finance Book", "finance_book_name": book}).insert(ignore_permissions=True)
        cash = _e37._account(company, "Asset", "Cash")
        for debit, credit in ((75, 0), (0, 75)):
            entry = frappe.get_doc({
                "doctype": "Journal Entry", "company": company, "posting_date": POSTED, "finance_book": book,
                "voucher_type": "Journal Entry", "user_remark": "ERP025 finance book pair", "accounts": [
                    {"account": self._receivable, "party_type": "Customer", "party": customer,
                     "debit_in_account_currency": debit, "credit_in_account_currency": credit},
                    {"account": cash, "debit_in_account_currency": credit, "credit_in_account_currency": debit}],
            }).insert(ignore_permissions=True)
            made.append(("Journal Entry", entry.name))
            entry.submit()
        frappe.db.commit()
        self.assertEqual(frappe.db.count("GL Entry", {"party": customer, "finance_book": book, "is_cancelled": 0}), 2)
        for change in ({}, {"company": "@company"}):
            with self.subTest(change=change), self.assertRaises(_StatementRefused) as caught, \
                    mock.patch.object(_reader, "_report_rows", side_effect=AssertionError("the report ran")):
                self._member(ACCOUNTS_USER, customer, **change)
            self.assertEqual(caught.exception.code, "statement_closing_balance_disagrees")


if __name__ == "__main__":
    unittest.main()
