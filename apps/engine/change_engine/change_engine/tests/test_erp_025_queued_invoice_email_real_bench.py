"""ERP-025 slices 8a and 8b on the real bench: the tax invoice prints and mails only with the user's rights.

Runs inside the pinned bench through the CE-SEC-005 live connection (RealBenchTestCase): with
``CE_SEC_005_REAL_BENCH=1`` a missing engine or site fails closed; offline it skips. It checks what the
offline suites cannot: the engine's real role and field-level permission checks, its print view and PDF,
its form email (``communication.email.make``), bulk mail, a notification and the mail queue, with
the queued mail sent by Administrator as the scheduled flush does (``frappe.get_doc`` then ``send``).

Users, each holding the "may read, print and email the invoice and read the company" role:
- PERMITTED also reads the customer and address cards;
- NO_CUSTOMER may not read the customer card; NO_ADDRESS may not read the address cards;
- with the invoice's ``tax_id`` raised to field level 2 (this class only), PERMITTED may not read it (stock
  ERPNext gives every role read on level 1 of the invoice, so level 1 hides nothing).
A refused user gets the slice 8a code by print view and PDF, and by mail sent at once or queued: from a
request the mail is refused when queued and nothing is stored; from a job or a notification it is
queued and its send ends as ``Error`` with the code and sends nothing. Every refusal has a permitted
control on the same path that does produce the attachment, so muted mail cannot pass a refusal.
A permitted sender's queued attachment is byte for byte what the engine made before (its own send,
which renders as Administrator), with the PDF's creation date set aside.

Mail is captured with ``frappe.flags.in_test`` (upstream then keeps the message instead of calling SMTP).
The invoice, roles, users, permission rows, property setter, notification and mail account made here
are removed at the end. All data is synthetic and the CI site is throwaway.
"""
from __future__ import annotations

import contextlib
import email
import http.server
import re
import threading
import uuid

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.print_formats.bilingual_tax_invoice import InvoiceReadRefused, install_bilingual_tax_invoice_print_format
from change_engine.print_formats.queued_invoice_email import refusal_in

# Import modules, not classes: a TestCase class bound by name here would be collected again.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench
from change_engine.tests import test_erp_037_branded_real_bench as _e37

PF = "Bilingual Tax Invoice"
CUSTOMER = "ERP025 Mail Customer"
MAILER, CARDS, CUSTOMER_ONLY, ADDRESS_ONLY = ("ERP025 Invoice Mailer", "ERP025 Card Reader",
                                              "ERP025 Customer Reader", "ERP025 Address Reader")
PERMITTED = "permitted.erp025b@example.invalid"
NO_CUSTOMER = "nocustomer.erp025b@example.invalid"
NO_ADDRESS = "noaddress.erp025b@example.invalid"
DOOMED = "deleted.erp025b@example.invalid"
ROLES = {PERMITTED: (MAILER, CARDS), NO_CUSTOMER: (MAILER, ADDRESS_ONLY), NO_ADDRESS: (MAILER, CUSTOMER_ONLY),
         DOOMED: (MAILER, CARDS)}
GRANTS = {MAILER: {"Sales Invoice": ("read", "print", "email"), "Company": ("read",)},
          CARDS: {"Customer": ("read",), "Address": ("read",)},
          CUSTOMER_ONLY: {"Customer": ("read",)}, ADDRESS_ONLY: {"Address": ("read",)}}
RECIPIENT = "buyer.erp025b@example.invalid"


def _attachment(message) -> bytes:
    """The one print attachment of a sent message."""
    if isinstance(message, bytes):
        message = message.decode()
    parts = [p for p in email.message_from_string(message).walk() if p.get_filename()]
    if len(parts) != 1:
        raise AssertionError(f"expected one attachment, found {len(parts)}")
    return parts[0].get_payload(decode=True)


def _pdf_without_dates(content: bytes) -> bytes:
    return re.sub(rb"/(CreationDate|ModDate) \(D:[^)]*\)", b"", content)


class _EmptyAssets(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (the handler's own name)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


class TestErp025QueuedInvoiceEmailRealBench(_sec005_bench.RealBenchTestCase):
    _created: list = []
    _invoice: str = ""
    _account: str = ""
    _store_was: int = 0
    _queue_class = None

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._created, tag = [], uuid.uuid4().hex[:6]
        frappe.set_user("Administrator")
        # Some invoice labels are not yet reviewed in Arabic and print only in dev and test (ERP-037 does the same).
        cls._env = contextlib.ExitStack()
        cls._env.enter_context(_e37._as_env("test"))
        # The PDF maker (wkhtmltopdf) fetches the print's assets from the site URL and fails on any refused or
        # missing one. The headless engine serves no assets (route guard: 404), so here a stand-in answers every
        # asset with an empty 200; both sides of each byte comparison use it. In memory only, put back at the end.
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _EmptyAssets)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls._env.callback(server.server_close)
        cls._env.callback(server.shutdown)
        cls._host_was = frappe.local.conf.get("host_name")
        frappe.local.conf.host_name = f"http://127.0.0.1:{server.server_address[1]}"
        cls._env.callback(lambda: frappe.local.conf.__setitem__("host_name", cls._host_was))
        e37 = _e37.TestErp037BrandedRealBench
        e37.setUpClass.__func__(e37)  # companies, item, VAT account, seller and buyer addresses (its own cleanup)
        if not frappe.db.exists("Customer", CUSTOMER):
            frappe.get_doc({"doctype": "Customer", "customer_name": CUSTOMER, "customer_type": "Company",
                            "customer_group": _e37._leaf("Customer Group"), "territory": _e37._leaf("Territory"),
                            "tax_id": "310122393500003"}).insert(ignore_permissions=True)
        buyer = _e37._address("ERP025 Mail Buyer", "Customer", CUSTOMER)
        cls._created.append(("Address", buyer))
        invoice = e37._ksa_invoice(e37, customer=CUSTOMER, customer_address=buyer)
        cls._invoice = invoice.name
        cls._created.append(("Sales Invoice", invoice.name))  # cancelled and deleted here, first
        cls._e37_created = [row for row in e37._created if row != ("Sales Invoice", invoice.name)]
        install_bilingual_tax_invoice_print_format(frappe)
        for role, grants in GRANTS.items():
            if not frappe.db.exists("Role", role):
                frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)
            cls._created.append(("Role", role))
            for doctype, rights in grants.items():
                frappe.permissions.add_permission(doctype, role, 0)
                for right in rights:
                    frappe.permissions.update_permission_property(doctype, role, 0, right, 1)
        for user, roles in ROLES.items():
            _user(user, roles)
            cls._created.append(("User", user))
        frappe.flags.in_test = True  # the account is not checked against a server
        try:
            account = frappe.get_doc({
                "doctype": "Email Account", "email_account_name": f"ERP025 Outgoing {tag}",
                "email_id": f"outgoing.{tag}.erp025b@example.invalid", "enable_outgoing": 1,
                "default_outgoing": 1, "smtp_server": "localhost", "no_smtp_authentication": 1,
                "awaiting_password": 0}).insert(ignore_permissions=True)
        finally:
            frappe.flags.in_test = False
        cls._account = account.name
        # Upstream keeps a copy of each print attachment as a File on the email record when this is on (it is on
        # here). Sending at once as a user who may not write that record then fails in upstream code, whoever the
        # sender is; test_10 turns it on for the queued path, which stores the copy as the job's user.
        cls._store_was = frappe.db.get_single_value("System Settings", "store_attached_pdf_document") or 0
        frappe.db.set_single_value("System Settings", "store_attached_pdf_document", 0)
        cls._queue_class = type(frappe.new_doc("Email Queue"))  # the class every send path resolves
        frappe.db.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None:
                frappe.set_user("Administrator")
                frappe.db.rollback()
                frappe.db.set_single_value("System Settings", "store_attached_pdf_document", cls._store_was)
                for name in frappe.get_all("Email Queue", {"reference_name": cls._invoice}, pluck="name"):
                    frappe.db.delete("Email Queue Recipient", {"parent": name})
                    frappe.db.delete("Email Queue", {"name": name})
                for name in frappe.get_all("Communication", {"reference_name": cls._invoice}, pluck="name"):
                    frappe.delete_doc("Communication", name, ignore_permissions=True, force=True)
                frappe.db.delete("Custom DocPerm", {"role": ["in", list(GRANTS)]})
                if cls._account:
                    frappe.delete_doc("Email Account", cls._account, ignore_permissions=True, force=True)
                for doctype, name in reversed(cls._created):
                    if frappe.db.exists(doctype, name):
                        if frappe.db.get_value(doctype, name, "docstatus") == 1:
                            frappe.get_doc(doctype, name).cancel()
                        frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
                for doctype in ("Sales Invoice", "Customer", "Address", "Company"):
                    frappe.clear_cache(doctype=doctype)
                frappe.db.commit()
                cls._env.close()  # before the ERP-037 cleanup, while the site is still connected
                e37 = _e37.TestErp037BrandedRealBench
                e37._created = cls._e37_created
                # The connection is this class's: an earlier ERP-037 run in the same process left its own flag set,
                # and its cleanup would then close the site under this class.
                connected, e37._connected_here = e37._connected_here, False
                try:
                    e37.tearDownClass.__func__(e37)
                finally:
                    e37._connected_here = connected
        finally:
            cls._env.close()
            super().tearDownClass()

    def tearDown(self) -> None:
        frappe.flags.in_test = False
        frappe.local.job = None
        frappe.set_user("Administrator")
        frappe.db.rollback()

    # helpers
    def _print(self, user, as_pdf=False):
        """The print view as ``user``; the engine wraps a refusal in its print error, the refusal is raised."""
        frappe.set_user(user)
        try:
            return frappe.get_print("Sales Invoice", self._invoice, print_format=PF, as_pdf=as_pdf)
        except Exception as exc:
            refused = refusal_in(exc)
            if refused is None:
                raise
            raise refused from None
        finally:
            frappe.set_user("Administrator")

    def _mail(self, user, *, now, job=False, subject=None, print_format=PF):
        """The form email (``communication.email.make``) as ``user``; returns the queue row or raises."""
        from frappe.core.doctype.communication.email import make

        subject = subject or f"ERP025 {uuid.uuid4().hex[:8]}"
        frappe.set_user(user)
        frappe.local.job = frappe._dict(job_id="erp025b") if job else None
        frappe.flags.in_test, frappe.flags.sent_mail = True, None
        try:
            make(doctype="Sales Invoice", name=self._invoice, content="Your invoice", subject=subject,
                 recipients=RECIPIENT, send_email=1, print_format=print_format, now=now)
        finally:
            frappe.local.job = None
            frappe.set_user("Administrator")
        return frappe.get_doc("Email Queue", {"reference_name": self._invoice, "message": ["like", f"%{subject}%"]})

    def _flush(self, row):
        """Send a queued row as the scheduled flush does: as Administrator, through ``get_doc``."""
        frappe.set_user("Administrator")
        frappe.flags.in_test, frappe.flags.sent_mail = True, None
        doc = frappe.get_doc("Email Queue", row.name, for_update=True)
        self.assertEqual(type(doc).__name__, "SenderRightsEmailQueue")
        doc.send()
        frappe.flags.in_test = False
        return frappe.get_doc("Email Queue", row.name), frappe.flags.sent_mail

    def _assert_refused_send(self, row, code):
        row, sent = self._flush(row)
        self.assertEqual((row.status, row.error, sent), ("Error", code, None))
        if row.communication:
            self.assertEqual(frappe.db.get_value("Communication", row.communication, "delivery_status"), "Error")

    @contextlib.contextmanager
    def _hidden_tax_id(self):
        frappe.make_property_setter({"doctype": "Sales Invoice", "fieldname": "tax_id", "property": "permlevel",
                                     "value": "2", "property_type": "Int"})
        frappe.clear_cache(doctype="Sales Invoice")
        try:
            yield
        finally:
            frappe.db.delete("Property Setter", {"doc_type": "Sales Invoice", "field_name": "tax_id",
                                                 "property": "permlevel"})
            frappe.clear_cache(doctype="Sales Invoice")
            frappe.db.commit()

    # tests
    def test_01_the_queue_class_and_the_mail_are_live(self):
        self.assertEqual(self._queue_class.__name__, "SenderRightsEmailQueue")
        self.assertFalse(frappe.are_emails_muted())
        self.assertTrue(frappe.db.get_value("Sales Invoice", self._invoice, "tax_id"))

    def test_02_print_view_and_pdf_refuse_each_restricted_user_and_pass_the_permitted_one(self):
        self.assertIn(CUSTOMER, self._print(PERMITTED))
        self.assertTrue(self._print(PERMITTED, as_pdf=True).startswith(b"%PDF"))
        cases = [(NO_CUSTOMER, "invoice_not_available"), (NO_ADDRESS, "invoice_not_available")]
        for user, code in cases:
            for as_pdf in (False, True):
                with self.subTest(user=user, as_pdf=as_pdf), self.assertRaises(InvoiceReadRefused) as caught:
                    self._print(user, as_pdf=as_pdf)
                self.assertEqual(caught.exception.code, code)
        with self._hidden_tax_id():
            for as_pdf in (False, True):
                with self.subTest(hidden=True, as_pdf=as_pdf), self.assertRaises(InvoiceReadRefused) as caught:
                    self._print(PERMITTED, as_pdf=as_pdf)
                self.assertEqual(caught.exception.code, "invoice_field_not_readable")

    def test_03_mail_from_a_request_refuses_when_queued_or_sent_at_once_and_stores_nothing(self):
        row = self._mail(PERMITTED, now=True)
        self.assertEqual(row.status, "Sent")
        self.assertTrue(_attachment(frappe.flags.sent_mail))
        frappe.db.rollback()
        for user, code in ((NO_CUSTOMER, "invoice_not_available"), (NO_ADDRESS, "invoice_not_available")):
            for now in (True, False):
                with self.subTest(user=user, now=now):
                    before = frappe.db.count("Email Queue", {"reference_name": self._invoice})
                    with self.assertRaises(InvoiceReadRefused) as caught:
                        self._mail(user, now=now)
                    self.assertEqual(caught.exception.code, code)
                    frappe.db.rollback()  # the request's own rollback: nothing is stored
                    self.assertEqual(frappe.db.count("Email Queue", {"reference_name": self._invoice}), before)
                    self.assertIsNone(frappe.flags.sent_mail)

    def test_04_a_permitted_sender_gets_the_same_bytes_as_before(self):
        ours, before = self._mail(PERMITTED, now=False), self._mail(PERMITTED, now=False)
        ours_row, ours_sent = self._flush(ours)
        self.assertEqual(ours_row.status, "Sent")
        frappe.flags.in_test, frappe.flags.sent_mail = True, None
        old = frappe.get_doc("Email Queue", before.name)
        self._queue_class.__mro__[1].send(old)  # the engine's own send: renders as Administrator
        frappe.flags.in_test = False
        new_bytes, old_bytes = _attachment(ours_sent), _attachment(frappe.flags.sent_mail)
        as_pdf = frappe.db.get_single_value("Print Settings", "send_print_as_pdf")
        if as_pdf:
            self.assertTrue(new_bytes.startswith(b"%PDF"))
            self.assertEqual(_pdf_without_dates(new_bytes), _pdf_without_dates(old_bytes))
        else:  # the print view names its user in an HTML comment
            self.assertEqual(new_bytes.replace(PERMITTED.encode(), b"Administrator"), old_bytes)

    def test_05_queued_from_a_job_each_restricted_user_ends_as_error_with_the_code(self):
        self.assertEqual(self._flush(self._mail(PERMITTED, now=False, job=True))[0].status, "Sent")
        for user in (NO_CUSTOMER, NO_ADDRESS):
            with self.subTest(user=user):
                self._assert_refused_send(self._mail(user, now=False, job=True), "invoice_not_available")
        row = self._mail(PERMITTED, now=False, job=True)
        with self._hidden_tax_id():
            self._assert_refused_send(row, "invoice_field_not_readable")

    def test_06_a_sender_who_lost_the_right_or_was_disabled_or_deleted_is_refused_at_send(self):
        row = self._mail(PERMITTED, now=False)
        frappe.db.delete("Has Role", {"parent": PERMITTED, "role": CARDS})
        frappe.clear_cache(user=PERMITTED)
        try:
            self._assert_refused_send(row, "invoice_not_available")
        finally:
            frappe.get_doc("User", PERMITTED).add_roles(CARDS)
        row = self._mail(PERMITTED, now=False)
        frappe.db.set_value("User", PERMITTED, "enabled", 0)
        try:
            self._assert_refused_send(row, "invoice_mail_sender_not_active")
        finally:
            frappe.db.set_value("User", PERMITTED, "enabled", 1)
        row = self._mail(DOOMED, now=False)
        frappe.db.commit()
        frappe.delete_doc("User", DOOMED, ignore_permissions=True, force=True)
        self._assert_refused_send(row, "invoice_mail_sender_not_active")
        self.assertEqual(self._flush(self._mail(PERMITTED, now=False))[0].status, "Sent")  # control

    def test_07_a_row_with_no_person_behind_it_is_refused(self):
        self._assert_refused_send(self._mail("Administrator", now=False, job=True), "invoice_mail_no_sender")

    def test_08_bulk_mail_sent_separately_follows_the_same_check(self):
        att = {"print_format_attachment": 1, "doctype": "Sales Invoice", "name": self._invoice, "print_format": PF}
        for user, refused in ((PERMITTED, False), (NO_CUSTOMER, True)):
            with self.subTest(user=user):
                frappe.set_user(user)
                frappe.flags.in_test, frappe.flags.sent_mail = True, None  # upstream then runs the bulk job inline
                try:
                    with contextlib.ExitStack() as stack:
                        if refused:
                            stack.enter_context(self.assertRaises(InvoiceReadRefused))
                        frappe.sendmail(recipients=[RECIPIENT, "second.erp025b@example.invalid"], subject="ERP025 bulk",
                                        message="Bulk", reference_doctype="Sales Invoice",
                                        reference_name=self._invoice, attachments=[dict(att)], queue_separately=True)
                finally:
                    frappe.set_user("Administrator")
                if not refused:
                    self.assertTrue(_attachment(frappe.flags.sent_mail))
                frappe.db.rollback()

    def test_09_a_notification_by_a_restricted_user_is_refused_at_send_without_undoing_their_work(self):
        notification = frappe.get_doc({
            "doctype": "Notification", "name": f"ERP025 Invoice Notice {uuid.uuid4().hex[:6]}",
            "subject": "ERP025 notice", "document_type": "Sales Invoice", "event": "Method", "method": "erp025b",
            "channel": "Email", "enabled": 0, "message": "Invoice", "attach_print": 1, "print_format": PF,
            "recipients": [{"receiver_by_document_field": "", "cc": RECIPIENT}],
        }).insert(ignore_permissions=True)
        self._created.append(("Notification", notification.name))
        frappe.db.commit()
        for user, code in ((PERMITTED, None), (NO_CUSTOMER, "invoice_not_available")):
            with self.subTest(user=user):
                frappe.set_user(user)
                try:
                    notification.send(frappe.get_doc("Sales Invoice", self._invoice))  # no raise
                finally:
                    frappe.set_user("Administrator")
                row = frappe.get_last_doc("Email Queue", {"reference_name": self._invoice, "owner": user})
                if code:
                    self._assert_refused_send(row, code)
                else:
                    row, sent = self._flush(row)
                    self.assertEqual(row.status, "Sent")
                    self.assertTrue(_attachment(sent))


    def test_10_with_stored_copies_on_the_queued_copy_is_the_senders_print(self):
        """Upstream stores each print attachment as a private File on the email record (or the queue row)
        when this setting is on. The queued path stores the print made with the sender's rights, as the job's
        user; who may open that File is upstream's rule (read on the email record), not changed here."""
        frappe.db.set_single_value("System Settings", "store_attached_pdf_document", 1)
        try:
            row, sent = self._flush(self._mail(PERMITTED, now=False))
            self.assertEqual(row.status, "Sent")
            stored = frappe.get_all("File", {"attached_to_doctype": "Communication",
                                             "attached_to_name": row.communication}, ["name", "is_private"])
            self.assertEqual([f.is_private for f in stored], [1])
            content = frappe.get_doc("File", stored[0].name).get_content()
            self.assertEqual(content, _attachment(sent))
            for user in (NO_CUSTOMER, NO_ADDRESS):
                self.assertRaises(InvoiceReadRefused, self._mail, user, now=False)  # refused before anything is stored
        finally:
            frappe.db.set_single_value("System Settings", "store_attached_pdf_document", 0)
            frappe.db.commit()


    def test_11_a_stock_format_still_needs_read_on_the_invoice(self):
        """Only our template runs the slice 8a checks; for any other format the sender must still read the invoice."""
        self.assertEqual(self._flush(self._mail(PERMITTED, now=False, print_format="Standard"))[0].status, "Sent")
        row = self._mail(PERMITTED, now=False, print_format="Standard")
        frappe.db.delete("Has Role", {"parent": PERMITTED, "role": MAILER})
        frappe.clear_cache(user=PERMITTED)
        try:
            self._assert_refused_send(row, "invoice_not_available")
        finally:
            frappe.get_doc("User", PERMITTED).add_roles(MAILER)
            frappe.db.commit()


def _user(email_id: str, roles) -> None:
    if not frappe.db.exists("User", email_id):
        frappe.get_doc({"doctype": "User", "email": email_id, "first_name": "ERP025b", "send_welcome_email": 0,
                        "user_type": "System User", "roles": [{"role": r} for r in roles]}).insert(ignore_permissions=True)
