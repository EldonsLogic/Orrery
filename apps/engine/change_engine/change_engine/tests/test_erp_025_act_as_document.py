"""ERP-025 slice 7b part 2: the method's success path, offline (contracts/document-routes.md section 4).

The engine is the stand-in of test_erp_025_act_as_hook; the reader and the PDF are replaced, so these tests prove the
method's order and forms: no lease store gives `other` to everything, the body is parsed again, a statement waits for
7c, the slot is taken before the reader and given back exactly once, and the PDF form carries exactly its headers.
"""
from __future__ import annotations

import ast
import json
import pathlib
import unittest
from unittest import mock

from change_engine.api import act_as
from change_engine.api import act_as_hook as hook
from change_engine.print_formats import document_reader as reader
from change_engine.print_formats.document_reader import DocumentReadRefused
from change_engine.tests import test_erp_025_act_as_hook as base  # the module, so its tests are not collected twice

RECEIPT = "ACC-PAY-2026-00001"
PDF = b"%PDF-1.7 synthetic receipt"


class Store:
    """A test lease store with `slots` free slots; it records every call."""

    def __init__(self, slots=1, fail_acquire=False, fail_release=False):
        self.slots, self.fail_acquire, self.fail_release, self.calls = slots, fail_acquire, fail_release, []

    def acquire(self, site):
        self.calls.append(("acquire", site))
        if self.fail_acquire:
            raise ConnectionError("store down")
        if self.slots < 1:
            return None
        self.slots -= 1
        return "lease-1"

    def release(self, lease):
        self.calls.append(("release", lease))
        self.slots += 1
        if self.fail_release:
            raise ConnectionError("store down")


class DocumentCase(base.EngineCase):
    def setUp(self):
        super().setUp()
        self.reads = []

        def read(kind, request):
            self.reads.append((kind, request, self.frappe.session.user))
            return "<html>receipt</html>"

        self.pages = mock.patch.object(reader, "render_document_pdf_pages", return_value=(PDF, 2))
        self.read = mock.patch.object(reader, "render_document_for_user", side_effect=read)
        for p in (self.pages, self.read):
            p.start()
            self.addCleanup(p.stop)

    def store(self, store):
        p = mock.patch.object(hook, "LEASE_STORE", store)
        p.start()
        self.addCleanup(p.stop)
        return store

    def answer(self, body=None):
        body = json.dumps({"kind": "payment_receipt", "name": RECEIPT}, sort_keys=True,
                          separators=(",", ":")).encode() if body is None else body
        kind = act_as.body_object(body)["kind"]
        self.sent = getattr(self, "sent", 0) + 1  # a fresh nonce for each request of a test
        self.request(header=[base.mint(body=body, kind=kind, nonce=f"{self.sent:032x}")], body=body)
        self.run_hook()
        self.calls.clear()
        return hook.render_document_pdf_as_member()

    def code(self, response):
        self.assertEqual(response.headers.get("Content-Type"), "application/json")
        return json.loads(response.get_data())["code"]


class SuccessTests(DocumentCase):
    def test_receipt_is_the_pdf_form_with_exactly_its_headers(self):
        store = self.store(Store())
        response = self.answer()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(), PDF)
        self.assertEqual(sorted(response.headers.items()), [
            ("Content-Length", str(len(PDF))), ("Content-Type", "application/pdf"),
            ("X-Document-Entries", "0"), ("X-Document-Pages", "2")])
        shadow = base.shadow_user_email(base.MEMBER)
        self.assertEqual(self.reads, [("payment_receipt", {"name": RECEIPT}, shadow)])  # read as the shadow user
        self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])
        self.assertEqual(self.calls, ["rollback", ("set_user", "Guest")])
        self.assertEqual(self.frappe.session.user, "Guest")
        self.assertEqual(self.logs, [{"method": act_as.METHOD, "outcome": "pdf",
                                      "audit_id": "aud_01KDQ0V3C70R00000000000001"}])
        self.assertEqual(list(self.db.rows), ["0" * 31 + "1"])  # only the nonce was committed

    def test_the_whitelisted_wrapper_returns_the_pdf(self):
        from change_engine.api import endpoints

        self.store(Store())
        body = b'{"kind":"payment_receipt","name":"ACC-PAY-2026-00001"}'
        self.request(header=[base.mint(body=body)], body=body)
        self.run_hook()
        response = endpoints.render_document_pdf_as_member()
        self.assertEqual((response.status_code, response.get_data()), (200, PDF))

    def test_slots_are_given_back_so_requests_in_a_row_all_print(self):
        store = self.store(Store(slots=1))
        for nonce in ("0" * 32, "1" * 32, "2" * 32):
            body = b'{"kind":"payment_receipt","name":"ACC-PAY-2026-00001"}'
            self.request(header=[base.mint(body=body, nonce=nonce)], body=body)
            self.run_hook()
            self.assertEqual(hook.render_document_pdf_as_member().get_data(), PDF)
        self.assertEqual(store.slots, 1)

    def test_a_failing_rollback_or_guest_restore_after_a_pdf_gives_no_bytes(self):
        """ADR-0145 1.7: if restoring Guest raises, the request ends in an error with no document bytes."""
        self.store(Store())
        self.answer()  # the stand-in works once, so the next request gets a fresh nonce
        for broken in ("rollback", "set_user"):
            with self.subTest(broken=broken):
                body = b'{"kind":"payment_receipt","name":"ACC-PAY-2026-00001"}'
                self.sent += 1
                self.request(header=[base.mint(body=body, nonce=f"{self.sent:032x}")], body=body)
                self.run_hook()
                target = self.db if broken == "rollback" else self.frappe
                with mock.patch.object(target, broken, side_effect=RuntimeError("x")), \
                        self.assertRaises(RuntimeError):
                    hook.render_document_pdf_as_member()
                if broken == "rollback":
                    self.assertEqual(self.frappe.session.user, "Guest")

    def test_pdf_cap_is_eight_mebibytes(self):
        self.store(Store())
        self.assertEqual(hook.MAX_PDF_BYTES, 8 * 1024 * 1024)
        exact = b"%PDF-" + b"0" * (hook.MAX_PDF_BYTES - 5)
        for pdf, want in ((exact, None), (exact + b"0", "document_pdf_too_long")):
            with self.subTest(size=len(pdf)), mock.patch.object(reader, "render_document_pdf_pages",
                                                                return_value=(pdf, 1)):
                response = self.answer()
                if want is None:
                    self.assertEqual(response.headers["Content-Length"], str(hook.MAX_PDF_BYTES))
                else:
                    self.assertEqual(self.code(response), want)


class RefusalTests(DocumentCase):
    def test_without_a_lease_store_every_request_is_other_and_nothing_is_read(self):
        self.assertIsNone(hook.LEASE_STORE)  # production: no store until 7c names one
        for body in (None, b'{"customer":"C","from_date":"2026-01-01","kind":"customer_statement","to_date":"2026-01-31"}',
                     b'{"company":"X","kind":"payment_receipt","name":"R"}'):
            with self.subTest(body=body):
                self.assertEqual(self.code(self.answer(body)), "other")
        self.assertEqual(self.reads, [])
        self.assertEqual({entry["outcome"] for entry in self.logs}, {"other"})

    def test_body_not_in_its_form_is_request_invalid_before_any_slot(self):
        store = self.store(Store())
        bodies = [b'{"company":"X","kind":"payment_receipt","name":"R"}', b'{"kind":"payment_receipt"}',
                  b'{"kind":"payment_receipt","name":7}', b'{"kind":"payment_receipt","name":null}',
                  b'{"kind":"payment_receipt","name":["R"]}', b'{"kind":"payment_receipt","name":" R"}',
                  b'{"kind":"payment_receipt","name":""}', b'{"customer":"C","kind":"customer_statement"}',
                  b'{"account":"A","customer":"C","from_date":"2026-01-01","kind":"customer_statement",'
                  b'"to_date":"2026-01-31"}']
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.code(self.answer(body)), "document_request_invalid")
        for body in (b'{"kind":"payment_receipt","kind":"payment_receipt","name":"R"}', b'[1]', b'\xff',
                     b'{"kind":"tax_invoice","name":"R"}', b'{"kind":["payment_receipt"],"name":"R"}'):
            with self.subTest(direct=body), self.assertRaises(DocumentReadRefused) as caught:
                hook._read_receipt(body, base.SITE)  # bodies the hook refuses first, refused here too
            self.assertEqual(caught.exception.code, "document_request_invalid")
        self.assertEqual((self.reads, store.calls), ([], []))

    def test_shared_id_texts_pass_the_method_as_they_pass_the_reader(self):
        self.store(Store())
        for text in base.IDS["accepted"]:
            with self.subTest(accepted=text):
                self.reads.clear()
                body = json.dumps({"kind": "payment_receipt", "name": text}).encode()
                self.assertEqual(hook._read_receipt(body, base.SITE), (PDF, 2))
                self.assertEqual(self.reads[0][1], {"name": text})
        for text in base.IDS["refused"]:
            with self.subTest(refused=ascii(text)), self.assertRaises(DocumentReadRefused) as caught:
                hook._read_receipt(json.dumps({"kind": "payment_receipt", "name": text}).encode(), base.SITE)
            self.assertEqual(caught.exception.code, "document_request_invalid")

    def test_statement_waits_for_the_account_mapping(self):
        store = self.store(Store())
        for body in (b'{"customer":"C","from_date":"2026-01-01","kind":"customer_statement","to_date":"2026-01-31"}',
                     b'{"company":"X","customer":"C","from_date":"2026-01-01","kind":"customer_statement",'
                     b'"to_date":"2026-01-31"}'):
            with self.subTest(body=body):
                self.assertEqual(self.code(self.answer(body)), "document_kind_unsupported")
        self.assertEqual((self.reads, store.calls), ([], []))

    def test_no_free_slot_is_render_limit_and_nothing_is_read(self):
        store = self.store(Store(slots=0))
        self.assertEqual(self.code(self.answer()), "document_render_limit")
        self.assertEqual((self.reads, store.calls), ([], [("acquire", base.SITE)]))

    def test_store_faults_are_other_and_a_slot_is_released_once(self):
        store = self.store(Store(fail_acquire=True))
        self.assertEqual(self.code(self.answer()), "other")
        self.assertEqual((self.reads, store.calls), ([], [("acquire", base.SITE)]))
        store = self.store(Store(fail_release=True))
        self.assertEqual(self.code(self.answer()), "other")  # even after a finished PDF
        self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])

    def test_reader_refusals_pass_listed_codes_and_log_the_original(self):
        cases = [(DocumentReadRefused("document_not_available", "x"), "document_not_available", "document_not_available"),
                 (DocumentReadRefused("document_amount_inexact", "x"), "other", "document_amount_inexact"),
                 (RuntimeError("engine text with RECEIPT-1"), "other", "other"),
                 (DocumentReadRefused("made_up_code", "x"), "other", "other")]
        for exc, answered, logged in cases:
            with self.subTest(exc=exc):
                store = self.store(Store())
                self.logs.clear()
                with mock.patch.object(reader, "render_document_for_user", side_effect=exc):
                    response = self.answer()
                self.assertEqual(self.code(response), answered)
                self.assertNotIn("X-Document-Pages", response.headers)
                self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])
                self.assertEqual([entry["outcome"] for entry in self.logs], [logged])
                self.assertNotIn("RECEIPT-1", json.dumps(self.logs))
                self.assertEqual(self.frappe.session.user, "Guest")

    def test_pdf_fault_is_released_and_answered(self):
        store = self.store(Store())
        with mock.patch.object(reader, "render_document_pdf_pages",
                               side_effect=DocumentReadRefused("document_pdf_failed", "x")):
            self.assertEqual(self.code(self.answer()), "other")
        self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])


class _Fatal(BaseException):
    pass


class PageCountTests(unittest.TestCase):
    def pdf(self, finisher_document):
        class HTML:
            def __init__(self, **kwargs):
                pass

            def write_pdf(self, finisher=None):
                info = {"Title": "x", "Producer": "WeasyPrint 70.0"}
                if finisher_document is not None:
                    finisher(finisher_document, type("P", (), {"info": info})())
                return b"%PDF-1.7 synthetic"

        weasy = type("W", (), {"HTML": HTML})
        urls = type("U", (), {"URLFetcher": lambda **kw: object(), "FatalURLFetchingError": _Fatal})
        with mock.patch.dict("sys.modules", {"weasyprint": weasy, "weasyprint.urls": urls}):
            return reader.render_document_pdf_pages("<html></html>")

    def test_pages_come_from_the_laid_out_document(self):
        self.assertEqual(self.pdf(type("D", (), {"pages": [1, 2, 3]})()), (b"%PDF-1.7 synthetic", 3))

    def test_no_page_count_is_pdf_failed(self):
        for document in (None, type("D", (), {"pages": []})(), object()):
            with self.subTest(document=document), self.assertRaises(DocumentReadRefused) as caught:
                self.pdf(document)
            self.assertEqual(caught.exception.code, "document_pdf_failed")


class LeaseStoreTests(unittest.TestCase):
    def test_only_test_code_sets_the_lease_store(self):
        """ADR-0145 3.3: no switch in production code; the store is set nowhere outside tests/ (an AST scan)."""
        setters = []
        for path in sorted(base.PKG.rglob("*.py")):
            if "tests" in path.relative_to(base.PKG).parts:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                targets = getattr(node, "targets", None) or [getattr(node, "target", None)]
                for target in targets:
                    name = getattr(target, "attr", None) or getattr(target, "id", None)
                    if name == "LEASE_STORE":
                        setters.append((path.name, node.lineno))
                if isinstance(node, ast.Call) and any(isinstance(a, ast.Constant) and a.value == "LEASE_STORE"
                                                      for a in node.args):
                    setters.append((path.name, node.lineno))
        self.assertEqual(setters, [("act_as_hook.py", next(
            n.lineno for n in ast.parse((base.PKG / "api" / "act_as_hook.py").read_text(encoding="utf-8")).body
            if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", None) == "LEASE_STORE"))])
        self.assertIsNone(hook.LEASE_STORE)

    def test_the_test_wsgi_module_is_under_tests(self):
        wrapper = pathlib.Path(base.HERE / "erp_025_lease_test_wsgi.py")
        self.assertIn("act_as_hook.LEASE_STORE = ", wrapper.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
