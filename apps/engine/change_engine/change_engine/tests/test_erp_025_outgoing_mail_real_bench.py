"""ERP-025 slice 8d on the real bench: a whole raw mail names no engine, and an invoice Auto Repeat mails nothing.

Runs through the CE-SEC-005 live connection (RealBenchTestCase; skips offline). The class is collected from
test_erp_025_queued_invoice_email_real_bench, which the real-bench runner already lists.

The site starts as an old site would: footer default off, "view in browser" link on, an outgoing account with
the "Leave this conversation" link and read tracking on. The control (test_01) proves each engine name the slice
removes is really in such a mail when the change is bypassed, so a clean mail later is not clean by accident. Each
mail is a form email about a record with its print attached, read as bytes: every header, every decoded text
part and every file name are searched for the engine's names. All data is synthetic and removed at the end.
"""
from __future__ import annotations

import contextlib
import email
import http.server
import re
import threading
import uuid
from email import policy
from unittest import mock

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench

ENGINE_NAMES = re.compile(r"frappe|erpnext", re.IGNORECASE)
RECIPIENT = "buyer.erp025d@example.invalid"
OLD_SETTINGS = {"disable_standard_email_footer": 0, "attach_view_link": 1}


def engine_names(raw: bytes) -> list[str]:
    """Each engine name found in a raw mail, with the text around it, after every part is decoded."""
    message = email.message_from_bytes(raw, policy=policy.default)
    places = []
    for part in message.walk():
        places += [f"{key}: {value}" for key, value in part.items()]
        if part.get_filename():
            places.append(f"file name: {part.get_filename()}")
        if part.get_content_maintype() == "text":
            places.append(part.get_content())
    return [place[max(0, m.start() - 40):m.end() + 40] for place in places for m in ENGINE_NAMES.finditer(place)]


def pdf_engine_names(raw: bytes) -> list[str]:
    """Engine names in the PDF attachments: metadata, page text and link targets."""
    import io

    from pypdf import PdfReader

    found = []
    for part in email.message_from_bytes(raw, policy=policy.default).walk():
        if part.get_content_type() != "application/pdf":
            continue
        reader = PdfReader(io.BytesIO(part.get_payload(decode=True)))
        texts = [f"{k}: {v}" for k, v in (reader.metadata or {}).items()]
        for page in reader.pages:
            texts.append(page.extract_text() or "")
            for annot in page.get("/Annots") or []:
                texts.append(str((annot.get_object().get("/A") or {}).get("/URI") or ""))
        found += [t[max(0, m.start() - 40):m.end() + 40] for t in texts for m in ENGINE_NAMES.finditer(t)]
    return found


class _EmptyAssets(http.server.BaseHTTPRequestHandler):  # as the sibling module's: every asset an empty 200
    def do_GET(self):  # noqa: N802 (the handler's own name)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


class TestErp025OutgoingMailRealBench(_sec005_bench.RealBenchTestCase):
    _todo: str = ""
    _account: str = ""
    _settings_were: dict = {}

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        frappe.set_user("Administrator")
        cls._env = contextlib.ExitStack()
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _EmptyAssets)  # the PDF maker's assets
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls._env.callback(server.server_close)
        cls._env.callback(server.shutdown)
        host_was = frappe.local.conf.get("host_name")
        frappe.local.conf.host_name = f"http://127.0.0.1:{server.server_address[1]}"
        cls._env.callback(lambda: frappe.local.conf.__setitem__("host_name", host_was))
        cls._settings_were = {f: frappe.db.get_single_value("System Settings", f) or 0 for f in OLD_SETTINGS}
        cls._default_was = frappe.db.get_default("disable_standard_email_footer")
        cls._todo = frappe.get_doc({"doctype": "ToDo", "description": "ERP025 8d mail"}).insert(ignore_permissions=True).name
        tag = uuid.uuid4().hex[:6]
        frappe.flags.in_test = True  # the account is not checked against a server
        try:
            cls._account = frappe.get_doc({
                "doctype": "Email Account", "email_account_name": f"ERP025 8d Outgoing {tag}",
                "email_id": f"outgoing.{tag}.erp025d@example.invalid", "enable_outgoing": 1, "default_outgoing": 1,
                "smtp_server": "localhost", "no_smtp_authentication": 1, "awaiting_password": 0,
                "send_unsubscribe_message": 1, "track_email_status": 1}).insert(ignore_permissions=True).name
        finally:
            frappe.flags.in_test = False
        frappe.db.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None:
                frappe.set_user("Administrator")
                frappe.db.rollback()
                frappe.db.set_single_value("System Settings", cls._settings_were)
                frappe.db.set_default("disable_standard_email_footer", cls._default_was)
                for name in frappe.get_all("Email Queue", {"reference_name": cls._todo}, pluck="name"):
                    frappe.db.delete("Email Queue Recipient", {"parent": name})
                    frappe.db.delete("Email Queue", {"name": name})
                for name in frappe.get_all("Communication", {"reference_name": cls._todo}, pluck="name"):
                    frappe.delete_doc("Communication", name, ignore_permissions=True, force=True)
                frappe.db.delete("Document Share Key", {"reference_docname": cls._todo})
                for doctype, name in (("Email Account", cls._account), ("ToDo", cls._todo)):
                    if name and frappe.db.exists(doctype, name):
                        frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
                frappe.db.commit()
        finally:
            cls._env.close()
            super().tearDownClass()

    def setUp(self) -> None:  # an old site: before the migrate that runs enforce_settings
        # Saving System Settings (test_04) sets frappe.local.lang to the site's language and never puts it back
        # (frappe set_default_language); each test starts in English and leaves the language as it found it.
        self._lang_was, frappe.local.lang = frappe.local.lang, "en"
        frappe.db.set_single_value("System Settings", OLD_SETTINGS)
        frappe.db.set_default("disable_standard_email_footer", 0)
        frappe.db.set_value("Email Account", self._account, {"send_unsubscribe_message": 1, "track_email_status": 1})

    def tearDown(self) -> None:
        frappe.flags.in_test = False
        frappe.set_user("Administrator")
        frappe.db.rollback()
        frappe.local.lang = self._lang_was

    def _queue(self, *, engine_hook=True):
        """A form email about the record with its print, queued; ``engine_hook=False`` as before this slice."""
        from frappe.core.doctype.communication.email import make

        subject = f"ERP025 8d {uuid.uuid4().hex[:8]}"
        frappe.flags.in_test = True
        with contextlib.ExitStack() as stack:
            if not engine_hook:
                stack.enter_context(mock.patch("change_engine.outgoing_mail.drop_engine_header", lambda mail: None))
            make(doctype="ToDo", name=self._todo, content="Hello", subject=subject, recipients=RECIPIENT,
                 send_email=1, print_format="Standard", now=False)
        return frappe.get_doc("Email Queue", {"reference_name": self._todo, "message": ["like", f"%{subject}%"]})

    def _raw(self, row, *, upstream=False) -> bytes:
        frappe.flags.in_test, frappe.flags.sent_mail = True, None
        doc = frappe.get_doc("Email Queue", row.name)
        (type(doc).__mro__[1].send if upstream else type(doc).send)(doc)
        self.assertTrue(frappe.flags.sent_mail, "nothing was sent")
        return frappe.flags.sent_mail

    def test_01_control_bypassed_the_engine_names_its_header_footer_pixel_and_unsubscribe_link(self):
        found = "\n".join(engine_names(self._raw(self._queue(engine_hook=False), upstream=True)))
        for piece in ("X-Frappe-Site", "Sent via", "frappe.core.doctype.communication.email.mark",
                      "frappe.email.queue.unsubscribe"):
            self.assertIn(piece, found, found)

    def test_02_after_the_migrate_a_whole_raw_mail_names_no_engine(self):
        from change_engine import outgoing_mail

        from frappe.email.queue import UNSUBSCRIBE_METHOD

        self.assertEqual(outgoing_mail.ENGINE_UNSUBSCRIBE, UNSUBSCRIBE_METHOD)
        outgoing_mail.enforce_settings()  # what after_migrate runs on an existing site
        row = self._queue()
        raw = self._raw(row)
        self.assertEqual(engine_names(raw), [])
        message = email.message_from_bytes(raw, policy=policy.default)
        self.assertEqual([p.get_filename() for p in message.walk() if p.get_filename()], [f"{self._todo}.pdf"])
        # Known, open: made without the engine's stylesheet (as here), a print-view PDF keeps the page's "Get PDF"
        # link (frappe www/printview.html line 21); with it, .print-hide hides the bar (link: UNVERIFIED).
        in_pdf = pdf_engine_names(raw)
        self.assertEqual([n for n in in_pdf if "print_format.download_pdf" not in n], [])
        self.assertTrue(in_pdf)
        self.assertNotIn("key=", raw.decode())  # no "view in browser" link that opens the print without rights
        self.assertEqual((frappe.db.get_single_value("System Settings", "disable_standard_email_footer"),
                          frappe.db.get_value("Email Account", self._account, "send_unsubscribe_message")), (1, 0))

    def test_03_a_row_queued_before_loses_header_pixel_and_unsubscribe_link_at_send_and_keeps_its_stored_footer(self):
        found = engine_names(self._raw(self._queue(engine_hook=False)))
        self.assertTrue(found)  # the footer and its link were stored with the row: known limit, not rewritten
        self.assertEqual([f for f in found if "Sent via" not in f and "frappe.io/erpnext" not in f
                          and "ERPNext" not in f], [])

    def test_04_saving_the_settings_cannot_switch_the_engine_footer_or_the_links_back(self):
        settings = frappe.get_doc("System Settings")
        settings.language, settings.time_zone = settings.language or "en", settings.time_zone or "Asia/Riyadh"
        settings.disable_standard_email_footer, settings.attach_view_link = 0, 1
        settings.save(ignore_permissions=True)
        self.assertEqual((settings.disable_standard_email_footer, settings.attach_view_link,
                          frappe.utils.cint(frappe.db.get_default("disable_standard_email_footer"))), (1, 0, 1))
        account = frappe.get_doc("Email Account", self._account)
        account.send_unsubscribe_message = account.track_email_status = 1
        frappe.flags.in_test = True
        account.save(ignore_permissions=True)
        self.assertEqual((account.send_unsubscribe_message, account.track_email_status), (0, 0))

    def test_05_an_invoice_auto_repeat_mails_nothing_and_leaves_a_notice_and_another_doctype_still_mails(self):
        """``send_notification`` itself, as ``create_documents`` calls it after making the new document. The repeat
        is not saved (no invoice is made here), so the notice's link check is set aside for this call only."""
        from frappe.model.document import Document

        from change_engine.outgoing_mail import NoInvoiceMailAutoRepeat

        repeat = frappe.new_doc("Auto Repeat")
        self.assertIsInstance(repeat, NoInvoiceMailAutoRepeat)
        repeat.name, repeat.owner, repeat.recipients = f"AR-ERP025-{uuid.uuid4().hex[:6]}", "Administrator", RECIPIENT
        with mock.patch("frappe.attach_print", side_effect=AssertionError("rendered")), \
                mock.patch.object(Document, "_validate_links", lambda doc: None):
            repeat.send_notification(frappe._dict(doctype="Sales Invoice", name="SINV-ERP025-NONE"))
        self.assertEqual((frappe.db.count("Email Queue", {"reference_name": "SINV-ERP025-NONE"}),
                          frappe.db.count("Communication", {"reference_name": "SINV-ERP025-NONE"})), (0, 0))
        notices = frappe.get_all("Notification Log", {"document_name": repeat.name}, pluck="subject")
        self.assertTrue(notices and all(s.endswith("(invoice_mail_no_sender)") for s in notices))
        before = frappe.db.count("Email Queue", {"reference_name": self._todo})
        frappe.flags.in_test = True
        repeat.send_notification(frappe.get_doc("ToDo", self._todo))  # control: upstream mail, print attached
        self.assertEqual(frappe.db.count("Email Queue", {"reference_name": self._todo}), before + 1)

    def test_06_the_welcome_mail_and_the_login_code_issuer_name_no_engine(self):
        """Review of #1041, M1 (a) and (c): no default company, and an issuer nobody set."""
        from change_engine import outgoing_mail

        self.assertEqual(frappe.get_hooks("welcome_email")[-1], "change_engine.outgoing_mail.welcome_email")
        self.assertEqual(frappe.get_meta("System Settings").get_field("otp_issuer_name").default,
                         outgoing_mail.ENGINE_OTP_ISSUER)
        were = (frappe.db.get_single_value("System Settings", "otp_issuer_name"),
                frappe.db.get_single_value("Global Defaults", "default_company"))  # the send commits: put back below
        for stored, kept in (("", "Seshna"), (outgoing_mail.ENGINE_OTP_ISSUER, "Seshna"), ("Tenant Co", "Tenant Co")):
            frappe.db.set_single_value("System Settings", "otp_issuer_name", stored)
            outgoing_mail.enforce_settings()
            self.assertEqual(frappe.db.get_single_value("System Settings", "otp_issuer_name"), kept)
        frappe.db.set_single_value("Global Defaults", "default_company", None)
        address = f"erp025.welcome.{uuid.uuid4().hex[:6]}@example.invalid"
        user = frappe.get_doc({"doctype": "User", "email": address, "first_name": "Welcome",
                               "send_welcome_email": 0}).insert(ignore_permissions=True)
        try:  # the subject follows the language of whoever sends it (frappe.local.lang); an Arabic site is normal
            for lang, subject in (("en", "Welcome to Seshna"), ("ar", "أهلا وسهلا بك إلى Seshna")):
                frappe.local.lang = lang  # setUp and tearDown put the language back
                frappe.flags.in_test, frappe.flags.sent_mail = True, None  # no SMTP server here
                user.send_welcome_mail_to_user()  # sent at once in this bench, else queued
                raw = frappe.flags.sent_mail or self._raw(frappe.get_last_doc("Email Queue",
                                                                              {"message": ["like", f"%{address}%"]}))
                self.assertEqual(engine_names(raw), [], lang)
                self.assertEqual(email.message_from_bytes(raw, policy=policy.default)["Subject"], subject)
        finally:
            frappe.db.rollback()
            frappe.db.set_single_value("System Settings", "otp_issuer_name", were[0])
            frappe.db.set_single_value("Global Defaults", "default_company", were[1])
            for name in frappe.get_all("Email Queue", {"message": ["like", f"%{address}%"]}, pluck="name"):
                frappe.db.delete("Email Queue Recipient", {"parent": name})
                frappe.db.delete("Email Queue", {"name": name})
            if frappe.db.exists("User", address):
                frappe.delete_doc("User", address, ignore_permissions=True, force=True)
            frappe.db.commit()
