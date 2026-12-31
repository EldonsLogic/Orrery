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

Slice 8b round 2 (review of #970): the whole attachment, PDF step included, is made as the sender, so a
private image the sender may not open is not inlined (test_13, with a positive control when it is shared with
them); a print that arrives ready-made is refused (test_12); a refusal leaves a notice for the owner (test_14);
the stored copy sits on the queue row (test_10); upstream's send code is pinned by source (test_01).

Slice 8c (Eldon's review of #970): queueing with test mode off saves nothing of the caller's work, with a
control that the engine's print view does commit (test_15, M1); a sender limited to another company is
refused at send (test_16) and an invoice cancelled after queueing is not sent and is retried (test_17, L5).

Mail is captured with ``frappe.flags.in_test`` (upstream then keeps the message instead of calling SMTP).
The invoice, roles, users, permission rows, property setter, notification and mail account made here
are removed at the end. All data is synthetic and the CI site is throwaway.
"""
from __future__ import annotations

import contextlib
import email
import hashlib
import http.server
import inspect
import io
import re
import struct
import zlib
import threading
import uuid
from unittest import mock

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.print_formats.bilingual_tax_invoice import InvoiceReadRefused, install_bilingual_tax_invoice_print_format
from change_engine.queued_invoice_email import refusal_in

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


# Source pins of the upstream code queued_invoice_email mirrors or reuses (frappe 15.131.0, 60bcacf2).
UPSTREAM_PINS = {"EmailQueue.send": "0441ea764c9b3ae3d053bf41abf0449888f1f6a3b0c03b7c421da05d59b7bee0",
                 "SendMailContext.attachments": "f563dc1b68a7768d37a7015cea8598c76d7243fb1673c5d5767e1c68c42dbe39",
                 "SendMailContext._store_file": "ea79c53bd581a77b4f0a4c1873113c0eb1ff7b87503642cf23434c8b8919e432",
                 "printview.get_html_and_style": "b1b551588fce19dea63a7d0f52347f6c04a2b999a1edba8140c9ef9e4657c604",
                 # slice 8d: outgoing_mail.NoInvoiceMailAutoRepeat overrides the first; the second calls it
                 "AutoRepeat.send_notification": "b000da35e506c434ae7bc5dd8f37f7245712c79485a86110919bdd3af7f1ad6f",
                 "AutoRepeat.create_documents": "39cd4bfe2577ecf691bbb7a66e6509966ab50edb641b5e936cb9eedd1dd10f72"}
SECRET_SIZE = (7, 5)  # the private image's size, unlike any other image of a print


def _source_pin(fn) -> str:
    text = "\n".join(line.rstrip() for line in inspect.getsource(fn).splitlines()).strip()
    return hashlib.sha256(text.encode()).hexdigest()


def _png(width: int, height: int) -> bytes:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xcc\x22\x22" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _has_secret_image(pdf: bytes) -> bool:
    """Whether the PDF embeds an image of the private file's size."""
    from pypdf import PdfReader

    for page in PdfReader(io.BytesIO(pdf)).pages:
        objects = (page.get("/Resources") or {}).get("/XObject") or {}
        for ref in objects.values():
            obj = ref.get_object()
            if obj.get("/Subtype") == "/Image" and (obj.get("/Width"), obj.get("/Height")) == SECRET_SIZE:
                return True
    return False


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

    def _mail(self, user, *, now, job=False, subject=None, print_format=PF, invoice=None, in_test=True):
        """The form email (``communication.email.make``) as ``user``; returns the queue row or raises."""
        from frappe.core.doctype.communication.email import make

        subject, invoice = subject or f"ERP025 {uuid.uuid4().hex[:8]}", invoice or self._invoice
        frappe.set_user(user)
        frappe.local.job = frappe._dict(job_id="erp025b") if job else None
        frappe.flags.in_test, frappe.flags.sent_mail = in_test, None
        try:
            make(doctype="Sales Invoice", name=invoice, content="Your invoice", subject=subject,
                 recipients=RECIPIENT, send_email=1, print_format=print_format, now=now)
        finally:
            frappe.local.job = None
            frappe.set_user("Administrator")
        return frappe.get_doc("Email Queue", {"reference_name": invoice, "message": ["like", f"%{subject}%"]})

    def _flush(self, row):
        """Send a queued row as the scheduled flush does: as Administrator, through ``get_doc``."""
        frappe.set_user("Administrator")
        frappe.flags.in_test, frappe.flags.sent_mail = True, None
        doc = frappe.get_doc("Email Queue", row.name, for_update=True)
        self.assertEqual(type(doc).__name__, "SenderRightsEmailQueue")
        doc.send()
        frappe.flags.in_test = False
        return frappe.get_doc("Email Queue", row.name), frappe.flags.sent_mail

    def _engine_send(self, doc):
        """The engine's own send, as before slice 8b, for a control. Since slice 8d our ``attachments_list``
        refuses an invoice print read by any other mail context, so the engine's reader is put back here only."""
        upstream = self._queue_class.__mro__[1]
        with mock.patch.object(self._queue_class, "attachments_list", upstream.attachments_list):
            upstream.send(doc)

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

    def test_01b_upstream_send_code_is_the_pinned_one(self):
        upstream = self._queue_class.__mro__[1]
        from frappe.email.doctype.email_queue.email_queue import SendMailContext
        from frappe.automation.doctype.auto_repeat.auto_repeat import AutoRepeat
        from frappe.www.printview import get_html_and_style

        self.assertEqual(self._queue_class.__module__, "change_engine.queued_invoice_email")  # no other app overrides it
        self.assertEqual({"EmailQueue.send": _source_pin(upstream.send),
                          "SendMailContext.attachments": _source_pin(SendMailContext.attachments.func),
                          "SendMailContext._store_file": _source_pin(SendMailContext._store_file),
                          "printview.get_html_and_style": _source_pin(get_html_and_style),
                          "AutoRepeat.send_notification": _source_pin(AutoRepeat.send_notification),
                          "AutoRepeat.create_documents": _source_pin(AutoRepeat.create_documents)}, UPSTREAM_PINS)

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
        self._engine_send(old)  # the engine's own send: renders as Administrator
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


    def test_10_with_stored_copies_on_the_invoice_copy_is_the_senders_print_kept_on_the_queue_row(self):
        """Upstream stores each print attachment as a private File on the email record when this setting is on,
        and whoever may read that record (its sender, Inbox Users and System Managers who read the invoice) may
        open it. The invoice copy, made with the sender's rights, is kept on the queue row instead: only System
        Managers read that. Sending at once works too (the copy is stored without the sender's write right)."""
        frappe.db.set_single_value("System Settings", "store_attached_pdf_document", 1)
        try:
            row, sent = self._flush(self._mail(PERMITTED, now=False))
            self.assertEqual(row.status, "Sent")
            self.assertEqual(frappe.get_all("File", {"attached_to_doctype": "Communication",
                                                     "attached_to_name": row.communication}), [])
            stored = frappe.get_all("File", {"attached_to_doctype": "Email Queue", "attached_to_name": row.name},
                                    ["name", "is_private"])
            self.assertEqual([f.is_private for f in stored], [1])
            file = frappe.get_doc("File", stored[0].name)
            self.assertEqual(file.get_content(), _attachment(sent))
            # An Inbox User who reads the invoice reads its email record (role All reads only its own), and so
            # would open a copy kept there; not this one.
            frappe.get_doc("User", NO_CUSTOMER).add_roles("Inbox User")
            self.assertTrue(frappe.has_permission("Communication", "read", doc=row.communication, user=NO_CUSTOMER))
            self.assertFalse(frappe.has_permission("File", "read", doc=file, user=NO_CUSTOMER))
            for user in (NO_CUSTOMER, NO_ADDRESS):
                self.assertRaises(InvoiceReadRefused, self._mail, user, now=False)  # refused before anything is stored
            at_once = self._mail(PERMITTED, now=True)
            self.assertEqual(at_once.status, "Sent")
            self.assertEqual(len(frappe.get_all("File", {"attached_to_doctype": "Email Queue",
                                                         "attached_to_name": at_once.name})), 1)
        finally:
            frappe.db.rollback()
            frappe.db.delete("Has Role", {"parent": NO_CUSTOMER, "role": "Inbox User"})
            frappe.clear_cache(user=NO_CUSTOMER)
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


    def test_12_a_ready_made_invoice_print_is_refused_by_every_path(self):
        """``communication.email.make(print_html=...)`` queues the caller's HTML as the attachment; the engine
        made the PDF from it as Administrator, inlining any private image. It is refused, never cleaned."""
        from frappe.core.doctype.communication.email import make

        html = '<img src="/private/files/anything.png">'
        for job in (False, True):
            with self.subTest(job=job):
                subject = f"ERP025 ready {uuid.uuid4().hex[:8]}"
                frappe.set_user(PERMITTED)
                frappe.local.job = frappe._dict(job_id="erp025b") if job else None
                frappe.flags.in_test, frappe.flags.sent_mail = True, None
                try:
                    with contextlib.ExitStack() as stack:
                        if not job:
                            caught = stack.enter_context(self.assertRaises(Exception))
                        make(doctype="Sales Invoice", name=self._invoice, content="Your invoice", subject=subject,
                             recipients=RECIPIENT, send_email=1, print_format=PF, print_html=html, now=False)
                finally:
                    frappe.local.job = None
                    frappe.set_user("Administrator")
                if job:
                    row = frappe.get_doc("Email Queue", {"reference_name": self._invoice,
                                                         "message": ["like", f"%{subject}%"]})
                    self._assert_refused_send(row, "invoice_mail_ready_print")
                else:
                    self.assertEqual(refusal_in(caught.exception).code, "invoice_mail_ready_print")
                frappe.db.rollback()

    def test_13_a_private_image_in_a_stock_format_text_field_is_in_the_pdf_only_for_a_sender_who_may_open_it(self):
        """The Standard format prints the item description as HTML. A private image there was inlined into the
        mailed PDF as Administrator; now as the sender, so only a sender who may open the file gets it."""
        settings = frappe.db.get_single_value("Print Settings", "send_print_as_pdf")
        frappe.db.set_single_value("Print Settings", "send_print_as_pdf", 1)
        secret = frappe.get_doc({"doctype": "File", "file_name": f"erp025-{uuid.uuid4().hex[:6]}.png",
                                 "is_private": 1, "content": _png(*SECRET_SIZE)}).insert(ignore_permissions=True)
        item = frappe.get_all("Sales Invoice Item", {"parent": self._invoice}, ["name", "description"])[0]
        frappe.db.set_value("Sales Invoice Item", item.name, "description",
                            f'{item.description}<img src="{secret.file_url}">', update_modified=False)
        frappe.db.commit()
        try:
            self.assertFalse(frappe.has_permission("File", "read", doc=secret, user=PERMITTED))
            before = self._mail(PERMITTED, now=False, print_format="Standard")
            frappe.flags.in_test, frappe.flags.sent_mail = True, None
            self._engine_send(frappe.get_doc("Email Queue", before.name))  # the engine's own send
            frappe.flags.in_test = False
            self.assertTrue(_has_secret_image(_attachment(frappe.flags.sent_mail)))  # the hole this closes
            row, sent = self._flush(self._mail(PERMITTED, now=False, print_format="Standard"))
            self.assertEqual(row.status, "Sent")
            self.assertFalse(_has_secret_image(_attachment(sent)))
            frappe.share.add_docshare("File", secret.name, PERMITTED, read=1, flags={"ignore_share_permission": True})
            frappe.db.commit()
            row, sent = self._flush(self._mail(PERMITTED, now=False, print_format="Standard"))
            self.assertEqual(row.status, "Sent")
            self.assertTrue(_has_secret_image(_attachment(sent)))  # a sender who may open it: as before
        finally:
            frappe.db.rollback()
            frappe.db.set_value("Sales Invoice Item", item.name, "description", item.description, update_modified=False)
            frappe.db.delete("DocShare", {"share_doctype": "File", "share_name": secret.name})
            frappe.delete_doc("File", secret.name, ignore_permissions=True, force=True)
            frappe.db.set_single_value("Print Settings", "send_print_as_pdf", settings)
            frappe.db.commit()

    def test_14_a_refusal_leaves_a_notice_for_the_owner_or_the_system_managers(self):
        before = frappe.db.count("Notification Log")
        row = self._mail(NO_CUSTOMER, now=False, job=True)
        self._assert_refused_send(row, "invoice_not_available")
        notices = frappe.get_all("Notification Log", {"document_type": "Email Queue", "document_name": row.name},
                                 ["for_user", "subject", "type"])
        self.assertEqual([(n.for_user, n.type) for n in notices], [(NO_CUSTOMER, "Alert")])
        self.assertTrue(notices[0].subject.endswith("(invoice_not_available)"))
        for word in (CUSTOMER, self._invoice, "Sales Invoice"):
            self.assertNotIn(word, notices[0].subject)
        row = self._mail("Administrator", now=False, job=True)
        self._assert_refused_send(row, "invoice_mail_no_sender")
        users = frappe.get_all("Notification Log", {"document_type": "Email Queue", "document_name": row.name},
                               pluck="for_user")
        from frappe.utils.user import get_system_managers

        self.assertEqual(sorted(users), sorted(get_system_managers(only_name=True) or ["Administrator"]))
        self.assertGreater(frappe.db.count("Notification Log"), before)
        frappe.db.delete("Notification Log", {"document_type": "Email Queue"})
        frappe.db.commit()


    def test_15_queueing_with_test_mode_off_saves_nothing_of_the_callers_work(self):
        """Review M1: the check when queueing used the print view, which writes an access log line and commits
        outside test mode (so earlier tests could not see it). A marker row the caller has not saved must still
        go with the caller's rollback. Control first: the print view itself does commit it."""
        from frappe.automation.doctype.auto_repeat.auto_repeat import AutoRepeat
        from frappe.www.printview import get_html_and_style

        def marker():
            return frappe.get_doc({"doctype": "ToDo", "description": f"ERP025 marker {uuid.uuid4().hex}"}).insert(
                ignore_permissions=True).name

        def logs():
            return frappe.db.count("Access Log", {"user": PERMITTED})

        frappe.db.commit()
        before, todo = logs(), marker()
        frappe.set_user(PERMITTED)
        frappe.flags.in_test = False
        try:
            page = frappe.get_print("Sales Invoice", self._invoice, print_format=PF)
            body = get_html_and_style("Sales Invoice", self._invoice, print_format=PF, no_letterhead=False)["html"]
        finally:
            frappe.set_user("Administrator")
        frappe.db.rollback()
        try:
            self.assertTrue(frappe.db.exists("ToDo", todo))  # committed by the print view's access log
            self.assertEqual(logs(), before + 1)
            self.assertIn(CUSTOMER, body)
            self.assertIn(body, page)  # the same page as the print view renders, without its wrapper
        finally:
            frappe.delete_doc("ToDo", todo, ignore_permissions=True, force=True)
            frappe.db.delete("Access Log", {"user": PERMITTED})
            frappe.db.commit()
        before, todo, subject = logs(), marker(), f"ERP025 nocommit {uuid.uuid4().hex[:8]}"
        row = self._mail(PERMITTED, now=False, subject=subject, in_test=False)
        self.assertEqual((row.status, frappe.flags.in_test), ("Not Sent", False))  # checked and queued, test mode off
        frappe.db.rollback()
        self.assertFalse(frappe.db.exists("ToDo", todo))
        self.assertFalse(frappe.db.exists("Email Queue", row.name))
        self.assertFalse(frappe.db.exists("Communication", {"subject": subject}))
        self.assertEqual(logs(), before)
        with self.assertRaises(InvoiceReadRefused):  # the check still refuses on this path
            self._mail(NO_CUSTOMER, now=False, in_test=False)
        frappe.db.rollback()

    def test_16_a_sender_limited_to_another_company_is_refused_at_send(self):
        company = frappe.db.get_value("Sales Invoice", self._invoice, "company")
        other = next(co["company"] for co in (_e37.KSA, _e37.UAE) if co["company"] != company)
        for allowed, expected in ((other, ("Error", "invoice_not_available")), (company, ("Sent", None))):
            with self.subTest(allowed=allowed):
                row = self._mail(PERMITTED, now=False)
                limit = frappe.get_doc({"doctype": "User Permission", "user": PERMITTED, "allow": "Company",
                                        "for_value": allowed}).insert(ignore_permissions=True)
                frappe.clear_cache(user=PERMITTED)
                try:
                    row, sent = self._flush(row)
                    self.assertEqual((row.status, row.error if expected[1] else None), expected)
                    self.assertEqual(sent is None, expected[0] == "Error")
                finally:
                    frappe.db.rollback()
                    frappe.db.delete("User Permission", {"name": limit.name})
                    frappe.clear_cache(user=PERMITTED)
                    frappe.db.commit()

    def test_17_an_invoice_cancelled_after_queueing_is_not_sent_and_the_row_is_retried(self):
        """The engine refuses to print a cancelled invoice (Print Settings, off by default) before our template
        runs: not one of our refusals, so the row is retried as any other error, and nothing is sent."""
        allowed_was = frappe.db.get_single_value("Print Settings", "allow_print_for_cancelled")
        frappe.db.set_single_value("Print Settings", "allow_print_for_cancelled", 0)
        e37 = _e37.TestErp037BrandedRealBench
        invoice = e37._ksa_invoice(e37, customer=CUSTOMER,
                                   customer_address=frappe.db.get_value("Sales Invoice", self._invoice,
                                                                        "customer_address")).name
        self._created.append(("Sales Invoice", invoice))
        try:
            row = self._mail(PERMITTED, now=False, invoice=invoice)
            frappe.get_doc("Sales Invoice", invoice).cancel()
            frappe.db.commit()
            with self.assertRaises(frappe.PermissionError) as caught:  # printview.py:140-141
                self._flush(row)
            self.assertIsNone(refusal_in(caught.exception))
            self.assertIsNone(frappe.flags.sent_mail)
            frappe.db.rollback()
            row = frappe.get_doc("Email Queue", row.name)
            self.assertEqual((row.status, row.retry), ("Not Sent", 1))
        finally:
            frappe.flags.in_test = False
            frappe.db.rollback()
            for name in frappe.get_all("Email Queue", {"reference_name": invoice}, pluck="name"):
                frappe.db.delete("Email Queue Recipient", {"parent": name})
                frappe.db.delete("Email Queue", {"name": name})
            for name in frappe.get_all("Communication", {"reference_name": invoice}, pluck="name"):
                frappe.delete_doc("Communication", name, ignore_permissions=True, force=True)
            frappe.db.set_single_value("Print Settings", "allow_print_for_cancelled", allowed_was or 0)
            frappe.db.commit()


    def test_18_old_stored_copies_on_the_email_record_are_moved_or_detached_by_the_patch(self):
        """Slice 8d, open path 1: before slice 8b the engine kept each mailed print, made as the job, on the email
        record, which an Inbox User who reads the invoice may open. The patch moves a copy to its queue row, or
        detaches it when that row is gone; a second run changes nothing."""
        from change_engine.patches.erp_025_move_stored_invoice_copies import move_stored_invoice_copies

        frappe.db.set_single_value("System Settings", "store_attached_pdf_document", 1)
        # ERP-008 S4 (ADR-0191) takes the automatic `All` rule on File away; the old leak rode on it, so this test gives
        # it back for its own run and `finally` puts it back as it was
        all_file = frappe.db.get_value("Custom DocPerm", {"parent": "File", "role": "All", "permlevel": 0}, ["name", "read"])
        try:
            if all_file:
                frappe.db.set_value("Custom DocPerm", all_file[0], "read", 1)
                frappe.clear_cache(doctype="File")
            frappe.get_doc("User", NO_CUSTOMER).add_roles("Inbox User")
            copies = []
            for _ in range(2):
                row = self._mail(PERMITTED, now=False)
                frappe.flags.in_test = True
                self._engine_send(frappe.get_doc("Email Queue", row.name))  # as before slice 8b
                frappe.flags.in_test = False
                stored = frappe.get_all("File", {"attached_to_doctype": "Communication",
                                                 "attached_to_name": row.communication}, pluck="name")
                self.assertEqual(len(stored), 1)
                self.assertTrue(frappe.has_permission("File", "read", doc=stored[0], user=NO_CUSTOMER))  # the old leak
                copies.append((row.name, stored[0]))
            frappe.db.delete("Email Queue Recipient", {"parent": copies[1][0]})
            frappe.db.delete("Email Queue", {"name": copies[1][0]})  # cleared by the old-log cleanup: cannot be tied
            reply = frappe.get_doc({"doctype": "Communication", "communication_type": "Communication",  # review M2
                                    "sent_or_received": "Received", "subject": "Re: invoice", "content": "attached",
                                    "reference_doctype": "Sales Invoice", "reference_name": self._invoice,
                                    "sender": RECIPIENT}).insert(ignore_permissions=True)
            theirs = frappe.get_doc({"doctype": "File", "file_name": f"{self._invoice}.pdf", "is_private": 1,
                                     "attached_to_doctype": "Communication", "attached_to_name": reply.name,
                                     "content": frappe.get_doc("File", copies[1][1]).get_content()  # a real PDF
                                     }).insert(ignore_permissions=True)
            could_read = frappe.has_permission("File", "read", doc=theirs.name, user=NO_CUSTOMER)
            done = move_stored_invoice_copies()
            self.assertEqual([(m[0], m[2]) for m in done["moved"]], [(copies[0][1], copies[0][0])])
            self.assertEqual([d[0] for d in done["detached"]], [copies[1][1]])
            self.assertIn((theirs.name, reply.name), done["left"])
            self.assertEqual(frappe.db.get_value("File", theirs.name, ["attached_to_doctype", "attached_to_name"]),
                             ("Communication", reply.name))
            self.assertEqual(frappe.has_permission("File", "read", doc=theirs.name, user=NO_CUSTOMER), could_read)
            again = move_stored_invoice_copies()
            self.assertEqual((again["moved"], again["detached"]), ([], []))
            moved, detached = (frappe.get_doc("File", name) for _, name in copies)
            self.assertEqual((moved.attached_to_doctype, moved.attached_to_name), ("Email Queue", copies[0][0]))
            self.assertEqual((detached.attached_to_doctype, detached.attached_to_name), (None, None))
            for file in (moved, detached):
                self.assertFalse(frappe.has_permission("File", "read", doc=file, user=NO_CUSTOMER))
        finally:
            frappe.db.rollback()
            frappe.db.delete("Has Role", {"parent": NO_CUSTOMER, "role": "Inbox User"})
            if all_file:
                frappe.db.set_value("Custom DocPerm", all_file[0], "read", all_file[1])
                frappe.clear_cache(doctype="File")
            frappe.clear_cache(user=NO_CUSTOMER)
            frappe.db.set_single_value("System Settings", "store_attached_pdf_document", 0)
            frappe.db.commit()

    def test_19_an_auto_repeat_of_the_invoice_makes_the_new_invoice_and_mails_nothing(self):
        """Slice 8d, open path 3: the scheduled run makes the new invoice, then mailed it as a file made as
        Administrator. Now nothing is rendered, stored or queued, the owner is told, and the schedule stays on.
        Auto Repeat of invoices is off on a fresh site; a tenant switches it on in Customize Form, as here."""
        frappe.make_property_setter({"doctype": "Sales Invoice", "doctype_or_field": "DocType",
                                     "property": "allow_auto_repeat", "value": "1", "property_type": "Check"})
        frappe.clear_cache(doctype="Sales Invoice")
        try:
            repeat = frappe.get_doc({"doctype": "Auto Repeat", "reference_doctype": "Sales Invoice",
                                     "reference_document": self._invoice, "frequency": "Daily",
                                     "start_date": frappe.utils.today(), "notify_by_email": 1,
                                     "recipients": RECIPIENT}).insert(ignore_permissions=True)
            files = frappe.db.count("File")
            repeat.create_documents()
            made = frappe.get_all("Sales Invoice", {"auto_repeat": repeat.name, "name": ["!=", self._invoice]},
                                  pluck="name")  # the original invoice carries the link too
            self.assertEqual(len(made), 1, frappe.get_all("Error Log", {"reference_name": repeat.name}, pluck="error"))
            self.assertEqual((frappe.db.count("Email Queue", {"reference_name": made[0]}),
                              frappe.db.count("Communication", {"reference_name": made[0]}), frappe.db.count("File")),
                             (0, 0, files))
            notices = frappe.get_all("Notification Log", {"document_name": repeat.name}, pluck="subject")
            self.assertTrue(notices and all(s.endswith("(invoice_mail_no_sender)") for s in notices))
            self.assertEqual(frappe.db.get_value("Auto Repeat", repeat.name, "disabled"), 0)
        finally:
            frappe.db.rollback()
            frappe.db.delete("Property Setter", {"doc_type": "Sales Invoice", "property": "allow_auto_repeat"})
            frappe.clear_cache(doctype="Sales Invoice")
            frappe.db.commit()


    def test_20_the_mailed_invoice_pdf_names_the_engine_only_in_the_print_views_hidden_link(self):
        """ADR-0016 covers PDFs. Made without the engine's stylesheet (as here), the one engine name left in a
        mailed invoice PDF is the print view page's "Get PDF" link (open; with the stylesheet, UNVERIFIED)."""
        from change_engine.tests.test_erp_025_outgoing_mail_real_bench import pdf_engine_names

        row, sent = self._flush(self._mail(PERMITTED, now=False))
        in_pdf = pdf_engine_names(sent if isinstance(sent, bytes) else sent.encode())
        print(f"ERP-025 8d: engine names in the mailed invoice PDF: {in_pdf}")
        self.assertEqual((row.status, [n for n in in_pdf if "print_format.download_pdf" not in n]), ("Sent", []))


def _user(email_id: str, roles) -> None:
    if not frappe.db.exists("User", email_id):
        frappe.get_doc({"doctype": "User", "email": email_id, "first_name": "ERP025b", "send_welcome_email": 0,
                        "user_type": "System User", "roles": [{"role": r} for r in roles]}).insert(ignore_permissions=True)


# ERP-025 slice 8d: the outgoing mail class is collected here, as the real-bench runner lists this module only.
from change_engine.tests.test_erp_025_outgoing_mail_real_bench import TestErp025OutgoingMailRealBench  # noqa: E402,F401
