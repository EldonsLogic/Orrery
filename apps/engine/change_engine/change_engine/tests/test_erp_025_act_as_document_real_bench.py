"""ERP-025 slice 7b part 2: the receipt PDF through an accepted proof on the real engine image, over raw HTTP.

Runs inside the pinned bench through the CE-SEC-005 live connection (`RealBenchTestCase`): with
`CE_SEC_005_REAL_BENCH=1` a missing engine or site fails closed; offline it skips. Production has no lease store, so
the engine on port 8000 answers `other` (test_06). For the success path this class starts its own gunicorn on a free
loopback port, serving `tests/erp_025_lease_test_wsgi.py`: the headless entry with a one-slot test store put in from
test code, and `CHANGE_ENGINE_ENV=test` in that process only (labels not yet reviewed print there, ADR-0140). It
checks, from contracts/document-routes.md section 6: both 200 forms on the wire with one `Content-Length` equal to the
body, no `Transfer-Encoding` and a close after the last byte; another member's receipt gives the reader's one
`document_not_available` (the gateway's 404), the same as a missing receipt; a shadow user holding System Manager
cannot read another company's receipt, while the same roles for the receipt's own company print it.
The invoice, payment, users and user permissions made here, and this site's `act_as_keys`, are removed at the end.
All data is synthetic and the CI site is throwaway.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import signal
import socket
import struct
import subprocess
import sys
import time
import unittest

from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench
from change_engine.tests import test_erp_037_branded_real_bench as _e37

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

if frappe is not None:
    from frappe.installer import update_site_config

    from change_engine.adapter.frappe_backend import shadow_user_email
    from change_engine.api import act_as
    from change_engine.api.act_as_hook import NONCE_TABLE, PATH

KEY_ID = "bench-7b2"
OWN_CUSTOMER = "ERP025 Act As Own Customer"
OTHER_CUSTOMER = "ERP025 Act As Other Customer"
NOT_AVAILABLE = b'{"code": "document_not_available"}'


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class TestErp025ActAsDocumentRealBench(_sec005_bench.RealBenchTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._made, cls._users, cls.server = [], [], None
        try:
            cls._set_up()
        except BaseException:  # tearDownClass does not run after a failed setUpClass
            try:
                cls._tear_down()
            finally:
                super().tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls._tear_down()
        finally:
            super().tearDownClass()

    @classmethod
    def _set_up(cls) -> None:
        frappe.set_user("Administrator")
        for co in (_e37.KSA, _e37.UAE):
            _e37._ensure_company(co)
        _e37._ensure_fiscal_year(_e37.POSTING_DATE)
        _e37._ensure_fiscal_year(str(frappe.utils.getdate()))  # a cancel may book on today
        if not frappe.db.exists("Item", _e37.ITEM):
            frappe.get_doc({"doctype": "Item", "item_code": _e37.ITEM, "item_name": "ERP037 Service",
                            "item_group": _e37._leaf("Item Group"), "stock_uom": "Nos",
                            "is_stock_item": 0}).insert(ignore_permissions=True)
        for name in (OWN_CUSTOMER, OTHER_CUSTOMER):
            if not frappe.db.exists("Customer", name):
                frappe.get_doc({"doctype": "Customer", "customer_name": name, "customer_type": "Company",
                                "customer_group": _e37._leaf("Customer Group"),
                                "territory": _e37._leaf("Territory")}).insert(ignore_permissions=True)
        company, posted = _e37.KSA["company"], _e37.POSTING_DATE
        receivable = frappe.get_cached_value("Company", company, "default_receivable_account")
        invoice = frappe.get_doc({
            "doctype": "Sales Invoice", "company": company, "customer": OWN_CUSTOMER, "currency": "SAR",
            "posting_date": posted, "set_posting_time": 1, "due_date": posted, "update_stock": 0,
            "debit_to": receivable, "items": [{"item_code": _e37.ITEM, "qty": 1, "rate": 1000.00}],
        }).insert(ignore_permissions=True)
        cls._made.append(("Sales Invoice", invoice.name))
        invoice.submit()
        from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

        payment = get_payment_entry("Sales Invoice", invoice.name)
        payment.update({"posting_date": posted, "reference_no": "TRF-7B2", "reference_date": posted,
                        "paid_to": _e37._account(company, "Asset", "Cash"), "paid_amount": 250.25,
                        "received_amount": 250.25})
        payment.references[0].allocated_amount = 250.25
        payment.insert(ignore_permissions=True)
        cls._made.append(("Payment Entry", payment.name))
        payment.submit()
        cls.payment = payment.name
        cls.own = cls._member(["Accounts User"], company, OWN_CUSTOMER)
        cls.other = cls._member(["Accounts User"], company, OTHER_CUSTOMER)
        cls.manager_own = cls._member(["System Manager", "Accounts User"], company)
        cls.manager_other = cls._member(["System Manager", "Accounts User"], _e37.UAE["company"])
        cls.key = secrets.token_bytes(32)
        cls.tenant = frappe.conf.get("tenant_id")
        cls.old_keys = frappe.conf.get("act_as_keys")
        update_site_config("act_as_keys", {"current": {"id": KEY_ID, "key": cls.key.hex()}})
        frappe.db.commit()
        cls.port = _free_port()
        cls.server_log = open(os.path.join("/tmp", f"erp025-7b2-{cls.port}.log"), "wb")
        cls.server = subprocess.Popen(
            [sys.executable, "-m", "gunicorn", f"--chdir={frappe.local.sites_path}", f"--bind=127.0.0.1:{cls.port}",
             "--workers=1", "--threads=2", "--worker-class=gthread", "--timeout=120",
             "change_engine.tests.erp_025_lease_test_wsgi:application"],
            env={**os.environ, "CHANGE_ENGINE_ENV": "test"}, stdout=cls.server_log, stderr=subprocess.STDOUT,
            start_new_session=True)
        deadline = time.monotonic() + 90
        while True:
            try:
                socket.create_connection(("127.0.0.1", cls.port), timeout=2).close()
                break
            except OSError:
                if cls.server.poll() is not None or time.monotonic() > deadline:
                    raise AssertionError("the test engine server did not start") from None
                time.sleep(0.5)

    @classmethod
    def _member(cls, roles, company, customer=None) -> str:
        member = "m_" + secrets.token_hex(8)
        user = shadow_user_email(member)
        cls._users.append(user)
        frappe.get_doc({"doctype": "User", "email": user, "first_name": "Member Bench", "enabled": 1,
                        "send_welcome_email": 0, "user_type": "System User",
                        "roles": [{"role": role} for role in roles]}).insert(ignore_permissions=True)
        for doctype, value in (("Company", company), ("Customer", customer)):
            if value:
                frappe.get_doc({"doctype": "User Permission", "user": user, "allow": doctype, "for_value": value,
                                "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
        return member

    @classmethod
    def _tear_down(cls) -> None:
        try:
            if cls.server is not None:
                try:
                    os.killpg(cls.server.pid, signal.SIGTERM)
                    cls.server.wait(timeout=30)
                except (ProcessLookupError, subprocess.TimeoutExpired):
                    os.killpg(cls.server.pid, signal.SIGKILL)
                finally:
                    cls.server_log.close()
        finally:
            cls._remove_data()

    @classmethod
    def _remove_data(cls) -> None:
        frappe.set_user("Administrator")
        frappe.db.rollback()
        if hasattr(cls, "old_keys"):
            update_site_config("act_as_keys", cls.old_keys if cls.old_keys is not None else "None")
        for doctype, name in reversed(cls._made):
            if frappe.db.exists(doctype, name):
                if frappe.db.get_value(doctype, name, "docstatus") == 1:
                    frappe.get_doc(doctype, name).cancel()
                frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
        for user in cls._users:
            for perm in frappe.get_all("User Permission", {"user": user}, pluck="name"):
                frappe.delete_doc("User Permission", perm, ignore_permissions=True, force=True)
            if frappe.db.exists("User", user):
                frappe.delete_doc("User", user, ignore_permissions=True, force=True)
        frappe.db.commit()

    def body(self, name=None):
        return json.dumps({"kind": "payment_receipt", "name": name or self.payment}, sort_keys=True,
                          separators=(",", ":")).encode()

    def mint(self, member, body):
        now = int(time.time())
        items = [act_as.VERSION, KEY_ID, "human", self._site, self.tenant, member, act_as.METHOD,
                 json.loads(body)["kind"], hashlib.sha256(body).hexdigest(), "aud_01KDQ0V3C70R0000000007B2PT",
                 "bench_session", str(now), str(now + 30), secrets.token_hex(16)]
        payload = b"".join(struct.pack(">I", len(v.encode())) + v.encode() for v in items)
        stamp = hmac.new(self.key, payload, hashlib.sha256).digest()
        return "v1." + base64.urlsafe_b64encode(payload + stamp).rstrip(b"=").decode(), items[-1]

    def raw(self, member, body=None, port=None):
        """One request on its own connection; returns (status line, header lines, body, seconds from head to close)."""
        body = body or self.body()
        header, _ = self.mint(member, body)
        head = (f"POST {PATH} HTTP/1.1\r\nHost: {self._site}\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\nConnection: close\r\n"
                f"X-Internal-Token: {os.environ['ENGINE_INTERNAL_TOKEN']}\r\nX-Act-As: {header}\r\n\r\n").encode()
        with socket.create_connection(("127.0.0.1", port or self.port), timeout=60) as conn:
            conn.sendall(head + body)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            started = time.monotonic()
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            closed_after = time.monotonic() - started
        head_bytes, _, rest = data.partition(b"\r\n\r\n")
        lines = head_bytes.decode("latin-1").split("\r\n")
        return lines[0], lines[1:], rest, closed_after

    @staticmethod
    def values(lines, name):
        return [line.split(":", 1)[1].strip() for line in lines if line.split(":", 1)[0].strip().lower() == name.lower()]

    def assert_pdf(self, answer):
        from pypdf import PdfReader

        status, lines, body, closed_after = answer
        self.assertEqual(status, "HTTP/1.1 200 OK", body[:200])
        self.assertEqual(self.values(lines, "Content-Type"), ["application/pdf"])
        self.assertEqual(self.values(lines, "Content-Length"), [str(len(body))])
        self.assertEqual(self.values(lines, "Transfer-Encoding"), [])
        self.assertEqual(self.values(lines, "X-Document-Entries"), ["0"])
        pdf = PdfReader(io.BytesIO(body))
        self.assertGreaterEqual(len(pdf.pages), 1)
        self.assertEqual(self.values(lines, "X-Document-Pages"), [str(len(pdf.pages))])
        self.assertTrue(body.startswith(b"%PDF-"))
        self.assertLess(closed_after, 2.0, "the engine closes right after the last byte")
        for cookie in self.values(lines, "Set-Cookie"):
            self.assertFalse(cookie.startswith("sid=") and not cookie.startswith("sid=Guest"), "no live session cookie")
        return "".join(page.extract_text() for page in pdf.pages)

    def assert_refusal(self, answer, expected):
        status, lines, body, closed_after = answer
        self.assertEqual((status, body), ("HTTP/1.1 200 OK", expected))
        self.assertEqual(self.values(lines, "Content-Type"), ["application/json"])
        self.assertEqual(self.values(lines, "Content-Length"), [str(len(body))])
        self.assertEqual(self.values(lines, "Transfer-Encoding"), [])
        self.assertEqual([v for v in lines if v.lower().startswith("x-document-")], [])
        self.assertLess(closed_after, 2.0)

    def _footprint(self, member):
        frappe.db.rollback()
        user = frappe.db.get_value("User", shadow_user_email(member), ["last_active", "last_login", "modified"])
        return (user, frappe.db.sql("SELECT COUNT(*) FROM `tabSessions`")[0][0],
                frappe.db.sql(f"SELECT COUNT(*) FROM `{NONCE_TABLE}`")[0][0])

    def test_01_own_receipt_is_the_pdf_form_on_the_wire(self):
        user, sessions, nonces = self._footprint(self.own)
        text = self.assert_pdf(self.raw(self.own))
        self.assertIn(self.payment, text)
        self.assertIn("250.25", text)
        self.assertEqual(self._footprint(self.own), (user, sessions, nonces + 1))  # only the nonce was committed

    def test_02_another_members_receipt_and_a_missing_one_give_the_same_answer(self):
        self.assert_refusal(self.raw(self.other), NOT_AVAILABLE)
        self.assert_refusal(self.raw(self.own, self.body("ACC-PAY-NONE-7B2-0000")), NOT_AVAILABLE)

    def test_03_system_manager_cannot_read_another_companys_receipt(self):
        self.assert_refusal(self.raw(self.manager_other), NOT_AVAILABLE)
        self.assertIn(self.payment, self.assert_pdf(self.raw(self.manager_own)))  # the same roles, its own company

    def test_04_receipts_in_a_row_all_print(self):
        for _ in range(3):  # the one-slot store is given back after each render
            self.assert_pdf(self.raw(self.own))

    def test_05_statement_and_a_body_off_its_form_are_refused_in_the_200_form(self):
        statement = b'{"customer":"C","from_date":"2026-01-01","kind":"customer_statement","to_date":"2026-01-31"}'
        self.assert_refusal(self.raw(self.own, statement), b'{"code": "document_kind_unsupported"}')
        extra = json.dumps({"company": _e37.KSA["company"], "kind": "payment_receipt", "name": self.payment},
                           sort_keys=True, separators=(",", ":")).encode()
        self.assert_refusal(self.raw(self.own, extra), b'{"code": "document_request_invalid"}')

    def test_06_production_engine_without_a_lease_store_answers_other(self):
        self.assert_refusal(self.raw(self.own, port=int(os.environ.get("ENGINE_PORT", "8000"))), b'{"code": "other"}')


if __name__ == "__main__":
    unittest.main()
