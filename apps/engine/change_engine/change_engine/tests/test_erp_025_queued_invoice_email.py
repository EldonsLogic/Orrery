"""ERP-025 slice 8b, offline: a queued email makes its tax invoice with the sender's rights.

The engine's Email Queue and mail context are stubs that follow upstream's send order (mark the row as
sending, make the attachments with ``attach_print`` before the first recipient, a failure retries) and the
stub ``attach_print`` renders with whoever is the session user, as the real mail job does as Administrator.
The stubs live only inside each test (``patch.dict(sys.modules)``). The real engine runs in
test_erp_025_queued_invoice_email_real_bench.py.
"""
from __future__ import annotations

import ast
import contextlib
from functools import cached_property
import importlib
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from change_engine.print_formats.bilingual_tax_invoice import InvoiceReadRefused

MODULE = "change_engine.queued_invoice_email"
ENGINE_PKG = Path(__file__).resolve().parents[1]
INVOICE = {"print_format_attachment": 1, "doctype": "Sales Invoice", "name": "SINV-1",
           "print_format": "Bilingual Tax Invoice", "lang": "ar", "print_letterhead": True}
ALL_CODES = ("invoice_mail_no_sender", "invoice_mail_sender_not_active", "invoice_mail_format_not_supported",
             "invoice_mail_ready_print", "invoice_mail_sender_cannot_read", "invoice_mail_engine_changed")


class _Dict(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


def _stubs(state):
    frappe = types.ModuleType("frappe")
    local = types.SimpleNamespace(
        session=_Dict(user=state["job_user"], sid="job-sid", data=_Dict(keep=1)),
        form_dict=_Dict(keep=1), lang="en",
        flags=_Dict(ignore_print_permissions=False, in_test=state.get("in_test", True),
                    testing_email=state.get("testing_email")),
        jenv_restricted="jr", jenv_unrestricted="ju", job=state.get("job"), message_log=[])
    frappe.local, frappe.session, frappe.flags, frappe._dict = local, local.session, local.flags, _Dict

    def set_user(user):
        state["switches"].append(user)
        local.session.user, local.session.sid = user, user
        local.session.data, local.form_dict = _Dict(), _Dict()
        local.jenv_restricted = local.jenv_unrestricted = None

    def get_value(doctype, name, field):
        return state["tables"].get(doctype, {}).get(name, {}).get(field)

    def render(name, kwargs):
        user = local.session.user
        state["renders"].append((user, name, kwargs, local.flags.ignore_print_permissions, local.session.sid))
        if user in state["refuse"]:
            if not state.get("wrap"):
                raise state["refuse"][user]
            try:  # the real print view re-raises a template error as its own print error (pdf_body_html)
                raise state["refuse"][user]
            except Exception as exc:
                local.message_log.append(f"Error in print format on line 1: {exc}")  # frappe.throw shows it
                raise RuntimeError(f"Error in print format on line 1: {exc}")  # noqa: B904 (upstream keeps the context)
        return f"<html>{name} as {user}</html>"

    def get_print(doctype, name, **kwargs):  # the print view page: logs the print and commits (M1)
        html = render(name, kwargs)
        state["print_view_commits"].append(name)
        return html

    def get_html_and_style(doc, name=None, **kwargs):  # printview: same template, no log line, no commit
        html = render(name, kwargs)
        return {"html": None if state.get("no_template") else html, "style": ""}

    def attach_print(doctype, name, lang=None, **kwargs):  # upstream: no restore when the render raises
        local.flags.ignore_print_permissions = True
        if lang:
            local.lang, local.jenv_restricted, local.jenv_unrestricted = lang, None, None
        html = get_print(doctype, name, **kwargs)
        state["made"].append((local.session.user, local.session.sid, kwargs))
        local.flags.ignore_print_permissions = False
        return {"fname": f"{name}.pdf", "fcontent": html}

    def get_cached_value(doctype, name, field):
        return state["formats"].get(name)

    def get_doc(doctype, name=None):
        if isinstance(doctype, dict):
            return types.SimpleNamespace(insert=lambda ignore_permissions=False: _notice(doctype))
        if name in state.get("missing", ()):
            raise state.get("missing_error", LookupError(name))
        return _Dict(letter_head="Tenant LH")

    def _notice(doc):
        if state.get("notice_breaks"):
            breaks = state["notice_breaks"]
            raise breaks if isinstance(breaks, Exception) else RuntimeError("notification table locked")
        state["notices"].append(doc)

    def has_permission(doctype, ptype, doc=None, throw=False):
        state["reads"].append((local.session.user, doctype, ptype))
        if state.get("read_error"):
            raise state["read_error"]
        return local.session.user not in state.get("no_read", ())

    def new_doc(doctype, **fields):
        file = _Dict(fields)
        file.insert = lambda ignore_permissions=False: state["files"].append((dict(fields), ignore_permissions))
        return file

    def logger(name):
        return types.SimpleNamespace(error=lambda *a, **k: state["logged"].append(a[0]))

    frappe.set_user, frappe.get_print, frappe.get_cached_value, frappe.attach_print = (
        set_user, get_print, get_cached_value, attach_print)
    frappe.get_doc, frappe.has_permission, frappe.new_doc, frappe.logger = get_doc, has_permission, new_doc, logger
    frappe.get_meta = lambda doctype: types.SimpleNamespace(fields=[], get_table_fields=lambda: [],
                                                            default_print_format=state.get("default_format"))
    frappe.QueryTimeoutError = type("QueryTimeoutError", (Exception,), {})
    frappe.QueryDeadlockError = type("QueryDeadlockError", (Exception,), {})
    frappe.get_system_settings = lambda key: state.get("store", 0)

    class _Db(types.SimpleNamespace):
        OperationalError = type("OperationalError", (Exception,), {})
        InternalError = type("InternalError", (Exception,), {})

    def exists(doctype, filters):
        return doctype == "File" and any(dict(f) == dict(filters) for f, _ in state["files"])

    frappe.db = _Db(get_value=get_value, exists=exists,
                    savepoint=lambda name: state["db"].append(("savepoint", name)),
                    rollback=lambda save_point=None: state["db"].append(("rollback", save_point)),
                    commit=lambda: state["db"].append(("commit",)))

    user_module = types.ModuleType("frappe.utils.user")
    user_module.get_system_managers = lambda only_name=False: ["sm@x.invalid"]

    def sendmail(from_addr, to_addrs, msg):
        if state.get("smtp_fails"):
            state["smtp_fails"] -= 1
            raise ConnectionError("smtp down")
        state["smtp"].append((from_addr, to_addrs, msg))

    class SendMailContext:  # upstream order: lines 252-300 and 448-475
        def __init__(self, queue_doc, smtp_server_instance=None):
            self.queue_doc, self.email_account_doc = queue_doc, None
            self.smtp_server = types.SimpleNamespace(session=types.SimpleNamespace(sendmail=sendmail))

        def __enter__(self):
            self.queue_doc.update_status("Sending")
            return self

        def __exit__(self, exc_type, exc, tb):
            if exc_type:
                self.queue_doc.update_status("Not Sent", error="traceback", retry=self.queue_doc.retry + 1)
            else:
                self.queue_doc.update_status("Sent")

        def fetch_smtp_server(self):
            self.email_account_doc = types.SimpleNamespace(
                append_emails_to_sent_folder=state.get("sent_folder", 0),
                append_email_to_sent_folder=lambda message: state["sent_folder_copies"].append(message))

        @cached_property
        def attachments(self):
            files = []
            for att in self.queue_doc.attachments_list:
                if att.get("fid"):
                    files.append({"fname": att["fid"], "fcontent": b"file"})
                elif att.get("print_format_attachment") == 1:
                    att.pop("print_format_attachment")
                    files.append(attach_print(**att))
            return files

        def build_message(self, recipient):
            state["sent"].append(self.attachments)
            return f"message to {recipient}".encode()

        def update_recipient_status_to_sent(self, recipient):
            recipient.sent = True
            state["marked_sent"].append(recipient.recipient)

    class EmailQueue:
        def __init__(self, **fields):
            self.__dict__.update({"doctype": "Email Queue", "name": "EQ-1", "status": "Not Sent", "error": None,
                                  "retry": 0, "communication": None, "attachments": "[]", "owner": "Administrator",
                                  "sender": "s@x.invalid", "recipients": [_Recipient()]}, **fields)

        @property
        def attachments_list(self):
            return json.loads(self.attachments) if self.attachments else []

        def can_send_now(self):
            return self.status in ("Not Sent", "Partially Sent")

        def update_status(self, status, commit=False, **fields):
            self.status = status
            self.__dict__.update(fields)
            state["statuses"].append((status, fields.get("error")))
            state.setdefault("status_commits", []).append(commit)

        def send(self, smtp_server_instance=None, force_send=False):
            if not self.can_send_now() and not force_send:
                return
            with SendMailContext(self) as ctx:
                ctx.fetch_smtp_server()
                for recipient in self.recipients:
                    ctx.build_message(recipient.recipient)

    upstream = types.ModuleType("frappe.email.doctype.email_queue.email_queue")
    upstream.EmailQueue, upstream.SendMailContext = EmailQueue, SendMailContext
    upstream.get_hook_method = lambda hook: state.get("hooks", {}).get(hook)
    for name in state.get("upstream_missing", ()):
        delattr(SendMailContext, name)
    if state.get("rename_send"):  # upstream renames EmailQueue.send: our override is never called
        EmailQueue.send_v2 = EmailQueue.send
        del EmailQueue.send
    auto_repeat = types.ModuleType("frappe.automation.doctype.auto_repeat.auto_repeat")  # slice 8d

    class AutoRepeat:
        def send_notification(self, new_doc):
            state.setdefault("auto_repeat_mails", []).append(new_doc.name)

    auto_repeat.AutoRepeat = AutoRepeat
    printview = types.ModuleType("frappe.www.printview")
    printview.get_html_and_style = get_html_and_style
    modules = {"frappe": frappe, "frappe.utils": types.ModuleType("frappe.utils"), "frappe.utils.user": user_module,
               "frappe.email.doctype.email_queue.email_queue": upstream, "frappe.www.printview": printview,
               "frappe.automation.doctype.auto_repeat.auto_repeat": auto_repeat}
    for parent in ("frappe.email", "frappe.email.doctype", "frappe.email.doctype.email_queue", "frappe.www",
                   "frappe.automation", "frappe.automation.doctype", "frappe.automation.doctype.auto_repeat"):
        modules[parent] = types.ModuleType(parent)
    return modules


class _Recipient:
    def __init__(self, recipient="to@x.invalid", sent=False):
        self.recipient, self.sent = recipient, sent

    def is_mail_sent(self):
        return self.sent


@contextlib.contextmanager
def _engine(**overrides):
    state = {"job_user": "Administrator", "renders": [], "made": [], "sent": [], "reads": [], "statuses": [],
             "switches": [], "refuse": {}, "formats": {}, "notices": [], "files": [], "db": [], "logged": [],
             "print_view_commits": [], "smtp": [], "marked_sent": [], "sent_folder_copies": [],
             "tables": {"User": {"alice@x.invalid": {"enabled": 1}, "bob@x.invalid": {"enabled": 1},
                                 "off@x.invalid": {"enabled": 0}, "Guest": {"enabled": 1}}}}
    state.update(overrides)
    with mock.patch.dict(sys.modules, _stubs(state)):
        sys.modules.pop(MODULE, None)
        module = importlib.import_module(MODULE)
        yield module, state
    sys.modules.pop(MODULE, None)


def _row(module, owner, *attachments, **fields):
    return module.SenderRightsEmailQueue(owner=owner, attachments=json.dumps(list(attachments)), **fields)


class TestSendMakesTheAttachmentWithTheSendersRights(unittest.TestCase):
    def test_a_permitted_sender_gets_the_attachment_made_as_them_and_the_job_is_put_back(self):
        with _engine() as (module, state):
            frappe = sys.modules["frappe"]
            _row(module, "alice@x.invalid", INVOICE).send()
            self.assertEqual(state["sent"], [[{"fname": "SINV-1.pdf", "fcontent": "<html>SINV-1 as alice@x.invalid</html>"}]])
            user, sid, kwargs = state["made"][0]  # the whole attach_print, PDF step included, as the sender
            self.assertEqual((user, sid), ("alice@x.invalid", "alice@x.invalid"))  # never the job's live sid
            self.assertEqual(kwargs, {"print_format": "Bilingual Tax Invoice", "print_letterhead": True})
            self.assertEqual(state["statuses"][-1], ("Sent", None))
            self.assertEqual((frappe.session.user, frappe.session.sid), ("Administrator", "job-sid"))
            self.assertEqual((frappe.session.data, frappe.local.form_dict), ({"keep": 1}, {"keep": 1}))
            self.assertEqual((frappe.local.lang, frappe.local.jenv_restricted, frappe.local.jenv_unrestricted),
                             ("en", "jr", "ju"))
            self.assertFalse(frappe.local.flags.ignore_print_permissions)

    def test_every_attachment_setting_reaches_attach_print_unchanged(self):
        att = {**INVOICE, "password": "pw", "letterhead": "LH-2", "print_letterhead": False, "style": "Modern",
               "file_name": "INV 1"}
        with _engine() as (module, state):
            _row(module, "alice@x.invalid", att).send()
            self.assertEqual(state["made"][0][2], {k: v for k, v in att.items()
                                                   if k not in ("print_format_attachment", "doctype", "name", "lang")})

    def test_a_sender_who_may_not_read_a_card_gets_nothing_sent_a_final_error_and_a_notice(self):
        for code in ("invoice_not_available", "invoice_field_not_readable"):
            with self.subTest(code=code), _engine() as (module, state):
                state["refuse"]["bob@x.invalid"] = InvoiceReadRefused(code, "hidden")
                row = _row(module, "bob@x.invalid", INVOICE, communication="COMM-1")
                row.send()  # no raise: bulk sending swallows errors, and a retry would refuse again
                self.assertEqual(state["sent"], [])
                self.assertEqual((row.status, row.error), ("Error", code))
                frappe = sys.modules["frappe"]
                self.assertEqual(frappe.session.user, "Administrator")
                self.assertFalse(frappe.local.flags.ignore_print_permissions)
                self.assertEqual((frappe.local.lang, frappe.local.jenv_restricted), ("en", "jr"))  # put back after a refusal
                self.assertEqual([n["for_user"] for n in state["notices"]], ["bob@x.invalid"])
                self.assertTrue(state["notices"][0]["subject"].endswith(f"({code})"))
                row.send()  # an Error row is not sent again
                self.assertEqual(len(state["renders"]), 1)

    def test_a_refusal_wrapped_by_the_print_view_is_still_a_refusal(self):
        with _engine(wrap=True) as (module, state):
            state["refuse"]["bob@x.invalid"] = InvoiceReadRefused("invoice_not_available", "hidden")
            row = _row(module, "bob@x.invalid", INVOICE)
            row.send()
            self.assertEqual((row.status, row.error, state["sent"]), ("Error", "invoice_not_available", []))
        with _engine(wrap=True, job_user="bob@x.invalid") as (module, state):
            state["refuse"]["bob@x.invalid"] = InvoiceReadRefused("invoice_field_not_readable", "hidden")
            with self.assertRaises(InvoiceReadRefused) as caught:  # the sender gets the refusal, not the wrapper
                _row(module, "bob@x.invalid", INVOICE).before_insert()
            self.assertEqual(caught.exception.code, "invoice_field_not_readable")
        with _engine(wrap=True) as (module, state):  # a wrapped error that is no refusal stays an error
            state["refuse"]["alice@x.invalid"] = KeyError("broken")
            with self.assertRaises(RuntimeError):
                _row(module, "alice@x.invalid", INVOICE).send()
            self.assertIsNone(module.refusal_in(ValueError("plain")))

    def test_the_sender_must_read_the_invoice_itself_whatever_the_format(self):
        standard = {**INVOICE, "print_format": "Standard"}
        for fields in ({"no_read": ("bob@x.invalid",)}, {"missing": ("SINV-1",)}):
            with self.subTest(fields=fields), _engine(**fields) as (module, state):
                row = _row(module, "bob@x.invalid", standard)
                row.send()  # a stock format never runs the slice 8a checks
                self.assertEqual((row.status, row.error, state["renders"], state["sent"]),
                                 ("Error", "invoice_not_available", [], []))
        with _engine() as (module, state):
            _row(module, "alice@x.invalid", standard).send()
            self.assertEqual(state["reads"], [("alice@x.invalid", "Sales Invoice", "read")])
            self.assertEqual(state["statuses"][-1], ("Sent", None))

    def test_a_sender_disabled_deleted_or_absent_is_refused_before_anything_renders(self):
        for owner, code in (("off@x.invalid", "invoice_mail_sender_not_active"),
                            ("gone@x.invalid", "invoice_mail_sender_not_active"),
                            ("Guest", "invoice_mail_sender_not_active"), ("", "invoice_mail_sender_not_active"),
                            (None, "invoice_mail_sender_not_active"), ("Administrator", "invoice_mail_no_sender")):
            with self.subTest(owner=owner), _engine() as (module, state):
                row = _row(module, owner, INVOICE)
                row.send()
                self.assertEqual((row.status, row.error, state["renders"], state["sent"]), ("Error", code, [], []))
                self.assertEqual([n["for_user"] for n in state["notices"]], ["sm@x.invalid"])  # no person: System Managers

    def test_a_ready_made_invoice_print_is_refused_never_cleaned(self):
        given = {**INVOICE, "html": '<img src="/private/files/secret.png">'}
        with _engine() as (module, state):
            row = _row(module, "alice@x.invalid", given)
            row.send()
            self.assertEqual((row.status, row.error, state["renders"], state["sent"]),
                             ("Error", "invoice_mail_ready_print", [], []))
        with _engine(job_user="alice@x.invalid") as (module, state):
            with self.assertRaises(module.SenderMailRefused) as caught:
                _row(module, "alice@x.invalid", given).before_insert()
            self.assertEqual(caught.exception.code, "invoice_mail_ready_print")

    def test_mail_without_a_sales_invoice_print_is_unchanged(self):
        other = {"print_format_attachment": 1, "doctype": "Sales Order", "name": "SO-1", "print_format": None}
        for attachments in ([other], [{"fid": "F-1"}], []):
            with self.subTest(attachments=attachments), _engine() as (module, state):
                _row(module, "bob@x.invalid", *attachments).send()
                self.assertEqual(state["statuses"][-1], ("Sent", None))
                self.assertEqual(state["switches"], [])
                self.assertTrue(all(r[0] == "Administrator" for r in state["renders"]))

    def test_every_invoice_print_of_a_row_is_made_as_the_sender_beside_other_attachments(self):
        with _engine() as (module, state):
            second = {**INVOICE, "name": "SINV-2", "print_format": None}
            _row(module, "alice@x.invalid", {"fid": "F-1"}, INVOICE, second).send()
            self.assertEqual([(r[0], r[1]) for r in state["renders"]],
                             [("alice@x.invalid", "SINV-1"), ("alice@x.invalid", "SINV-2")])
            self.assertEqual([f["fname"] for f in state["sent"][0]], ["F-1", "SINV-1.pdf", "SINV-2.pdf"])

    def test_another_error_follows_the_engine_retry_not_a_refusal(self):
        for error in (RuntimeError("renderer broke"), "read", "load"):
            with self.subTest(error=error), _engine() as (module, state):
                if error in ("read", "load"):  # a lost database while reading the invoice: retried, not refused (M2)
                    lost = sys.modules["frappe"].db.OperationalError(2013, "Lost connection")
                    state.update({"read_error": lost} if error == "read" else {"missing": ("SINV-1",), "missing_error": lost})
                    error = lost
                else:
                    state["refuse"]["alice@x.invalid"] = error
                row = _row(module, "alice@x.invalid", INVOICE)
                with self.assertRaises(type(error)):
                    row.send()
                self.assertEqual((row.status, row.retry, state["notices"]), ("Not Sent", 1, []))
                self.assertEqual(sys.modules["frappe"].session.user, "Administrator")
                self.assertEqual(sys.modules["frappe"].local.lang, "en")

    def test_a_row_that_may_not_be_sent_now_renders_nothing(self):
        with _engine() as (module, state):
            _row(module, "alice@x.invalid", INVOICE, status="Sent").send()
            self.assertEqual((state["renders"], state["switches"]), ([], []))

    def test_the_sender_sending_at_once_keeps_their_own_request(self):
        with _engine(job_user="alice@x.invalid") as (module, state):
            _row(module, "alice@x.invalid", INVOICE).send()
            self.assertEqual(state["switches"], [])  # set_user would clear the request's form data
            self.assertEqual(sys.modules["frappe"].local.form_dict, {"keep": 1})
            self.assertEqual(state["renders"][0][0], "alice@x.invalid")
            self.assertEqual(sys.modules["frappe"].local.lang, "en")  # put back on the early-return path too

    def test_a_format_the_engine_renders_another_way_is_refused(self):
        for values in ((1, None), (0, "chrome")):
            with self.subTest(values=values), _engine(formats={"Bilingual Tax Invoice": values}) as (module, state):
                row = _row(module, "alice@x.invalid", INVOICE)
                row.send()
                self.assertEqual((row.status, row.error, state["sent"]),
                                 ("Error", "invoice_mail_format_not_supported", []))
        with _engine(formats={"Bilingual Tax Invoice": (0, "wkhtmltopdf")}) as (module, state):
            _row(module, "alice@x.invalid", INVOICE).send()
            self.assertEqual(state["statuses"][-1], ("Sent", None))


class TestStoredCopyAndNotice(unittest.TestCase):
    def test_the_stored_invoice_copy_is_kept_on_the_queue_row_not_the_email_record(self):
        with _engine(store=1) as (module, state):
            _row(module, "alice@x.invalid", INVOICE, communication="COMM-1").send()
            self.assertEqual(state["files"], [({"file_name": "SINV-1.pdf", "is_private": 1,
                                                "attached_to_doctype": "Email Queue", "attached_to_name": "EQ-1"},
                                               True)])
        with _engine(store=0) as (module, state):
            _row(module, "alice@x.invalid", INVOICE, communication="COMM-1").send()
            self.assertEqual(state["files"], [])

    def test_a_broken_notice_never_undoes_the_refusal(self):
        with _engine(notice_breaks=True) as (module, state):
            row = _row(module, "Administrator", INVOICE)
            row.send()
            self.assertEqual((row.status, row.error), ("Error", "invoice_mail_no_sender"))
            self.assertEqual(state["db"], [("savepoint", "erp025_refusal_notice"),
                                           ("rollback", "erp025_refusal_notice")])
            self.assertEqual(len(state["logged"]), 1)

    def test_the_notice_text_comes_from_the_catalogue_english_only_where_arabic_is_unreviewed_in_production(self):
        from change_engine.i18n import document_label_catalogue as catalogue

        self.assertLessEqual(set(ALL_CODES), set(catalogue.labels("documents")))  # each refusal has its own text
        with _engine() as (module, state):
            for env, arabic in (("test", True), ("", False), ("production", False)):
                with self.subTest(env=env), mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": env}):
                    for code in (*ALL_CODES, "invoice_not_available"):
                        text = module._notice_text(code)
                        self.assertTrue(text.startswith("This invoice was not sent"), text)
                        self.assertTrue(text.endswith(f"({code})"))
                        self.assertEqual(any("\u0600" <= ch <= "\u06ff" for ch in text), arabic)


class TestQueueingChecksAPersonAtOnce(unittest.TestCase):
    def test_a_person_sending_from_a_request_is_refused_when_queueing(self):
        with _engine(job_user="bob@x.invalid") as (module, state):
            state["refuse"]["bob@x.invalid"] = InvoiceReadRefused("invoice_not_available", "hidden")
            with self.assertRaises(InvoiceReadRefused):
                _row(module, "bob@x.invalid", INVOICE).before_insert()
            self.assertEqual(state["made"], [])  # a check only: no PDF when queueing
        with _engine(job_user="Administrator") as (module, state):
            with self.assertRaises(module.SenderMailRefused):
                _row(module, "Administrator", INVOICE).before_insert()
        with _engine(job_user="Guest") as (module, state):  # an enabled Guest row: still refused
            with self.assertRaises(module.SenderMailRefused):
                _row(module, "Guest", INVOICE).before_insert()
            self.assertEqual(state["renders"], [])

    def test_an_error_that_is_no_refusal_reaches_the_caller_unchanged_when_queueing(self):
        with _engine(job_user="alice@x.invalid") as (module, state):
            state["refuse"]["alice@x.invalid"] = KeyError("broken")
            with self.assertRaises(KeyError):
                _row(module, "alice@x.invalid", INVOICE).before_insert()
            self.assertEqual(sys.modules["frappe"].local.flags.ignore_print_permissions, False)

    def test_a_permitted_person_queues_without_a_switch(self):
        with _engine(job_user="alice@x.invalid") as (module, state):
            _row(module, "alice@x.invalid", INVOICE).before_insert()
            self.assertEqual((len(state["renders"]), state["switches"]), (1, []))
            self.assertTrue(state["renders"][0][3])  # emailing needs no print right, as attach_print

    def test_a_job_or_an_automated_message_is_left_to_the_send_refusal(self):
        refusal = {"bob@x.invalid": InvoiceReadRefused("invoice_not_available", "hidden")}
        with _engine(job_user="bob@x.invalid", job={"job_id": "1"}, refuse=refusal) as (module, state):
            _row(module, "bob@x.invalid", INVOICE).before_insert()
            self.assertEqual(state["renders"], [])
        tables = {"User": {"bob@x.invalid": {"enabled": 1}},
                  "Communication": {"C-1": {"communication_type": "Automated Message"}}}
        with _engine(job_user="bob@x.invalid", refuse=refusal, tables=tables) as (module, state):
            _row(module, "bob@x.invalid", INVOICE, communication="C-1").before_insert()
            self.assertEqual(state["renders"], [])

    def test_mail_without_an_invoice_print_is_not_checked_when_queued(self):
        with _engine(job_user="Guest") as (module, state):
            _row(module, "Guest", {"fid": "F-1"}).before_insert()
            self.assertEqual(state["renders"], [])


class TestQueueingSavesNothing(unittest.TestCase):
    """Review M1: the check when queueing renders the print's HTML without the print view's log line and commit."""

    def test_queueing_renders_without_the_print_view_and_commits_nothing(self):
        with _engine(job_user="alice@x.invalid") as (module, state):
            _row(module, "alice@x.invalid", INVOICE).before_insert()
            self.assertEqual(state["print_view_commits"], [])  # frappe.get_print would log and commit
            self.assertEqual(state["db"], [])
            self.assertEqual(state["made"], [])  # no PDF when queueing (L5)
            self.assertEqual(state["renders"][0][:2], ("alice@x.invalid", "SINV-1"))
            self.assertEqual(state["renders"][0][2], {"print_format": "Bilingual Tax Invoice", "no_letterhead": False})

    def test_the_format_comes_from_the_attachment_or_the_invoice_never_from_the_request(self):
        no_format = {**INVOICE, "print_format": None}
        for default, expected in ((None, "Standard"), ("Bilingual Tax Invoice", "Bilingual Tax Invoice")):
            with self.subTest(default=default), _engine(job_user="alice@x.invalid", default_format=default) as (
                    module, state):
                sys.modules["frappe"].local.form_dict.format = "Request Format"  # a live request's own key
                _row(module, "alice@x.invalid", no_format).before_insert()
                self.assertEqual(state["renders"][0][2]["print_format"], expected)

    def test_a_default_format_the_engine_renders_another_way_is_refused_too(self):
        no_format = {**INVOICE, "print_format": None}
        with _engine(default_format="Builder Format", formats={"Builder Format": (1, None)}) as (module, state):
            row = _row(module, "alice@x.invalid", no_format)
            row.send()
            self.assertEqual((row.status, row.error, state["renders"]), ("Error", "invoice_mail_format_not_supported", []))

    def test_a_missing_template_is_refused_when_queueing_never_passed(self):
        with _engine(job_user="alice@x.invalid", no_template=True) as (module, state):
            with self.assertRaises(module.SenderMailRefused) as caught:
                _row(module, "alice@x.invalid", INVOICE).before_insert()
            self.assertEqual(caught.exception.code, "invoice_mail_format_not_supported")

    def test_a_short_fault_when_queueing_reaches_the_sender_without_the_print_error_text(self):
        """c251 N3: the print view wraps a template error as "Error in print format ...: <its text>"."""
        with _engine(job_user="alice@x.invalid", wrap=True) as (module, state):
            frappe = sys.modules["frappe"]
            lost = frappe.db.OperationalError(2013, "Lost connection to server at 'db-internal'")
            state["refuse"]["alice@x.invalid"] = lost
            frappe.local.message_log.append("earlier message")
            with self.assertRaises(frappe.db.OperationalError) as caught:
                _row(module, "alice@x.invalid", INVOICE).before_insert()
            self.assertIs(caught.exception, lost)
            self.assertEqual(frappe.local.message_log, ["earlier message"])
        with _engine(job_user="bob@x.invalid", wrap=True) as (module, state):  # a refusal: same, its text dropped
            state["refuse"]["bob@x.invalid"] = InvoiceReadRefused("invoice_not_available", "hidden")
            with self.assertRaises(InvoiceReadRefused):
                _row(module, "bob@x.invalid", INVOICE).before_insert()
            self.assertEqual(sys.modules["frappe"].local.message_log, [])


class TestTheCopiedSendingLoop(unittest.TestCase):
    """Review M2: test mode off, a stand-in mail server, two people, one already served."""

    def _two(self, module, **fields):
        return _row(module, "alice@x.invalid", INVOICE, sender="Shop <shop@x.invalid>",
                    recipients=[_Recipient("served@x.invalid", sent=True), _Recipient("new@x.invalid")], **fields)

    def test_exactly_one_mail_from_the_sender_to_the_one_not_yet_served_and_a_second_run_sends_none(self):
        with _engine(in_test=False) as (module, state):
            row = self._two(module)
            row.send()
            self.assertEqual(state["smtp"], [("Shop <shop@x.invalid>", "new@x.invalid", b"message to new@x.invalid")])
            self.assertEqual(state["marked_sent"], ["new@x.invalid"])
            self.assertEqual(state["statuses"][-1], ("Sent", None))
            self.assertEqual(state["sent_folder_copies"], [])  # the account keeps no copy unless asked
            for force in (False, True):  # force passes can_send_now: the per-person rule alone holds
                with self.subTest(force=force):
                    row.send(force_send=force)
                    self.assertEqual(len(state["smtp"]), 1)
                    self.assertEqual(state["marked_sent"], ["new@x.invalid"])

    def test_the_account_keeps_a_copy_of_the_last_message_when_asked(self):
        with _engine(in_test=False, sent_folder=1) as (module, state):
            self._two(module).send()
            self.assertEqual(state["sent_folder_copies"], [b"message to new@x.invalid"])

    def test_a_send_hook_replaces_the_mail_server(self):
        calls = []
        hook = lambda row, sender, recipient, message: calls.append((sender, recipient, message))  # noqa: E731
        with _engine(in_test=False, hooks={"override_email_send": hook}) as (module, state):
            self._two(module).send()
            self.assertEqual(calls, [("Shop <shop@x.invalid>", "new@x.invalid", b"message to new@x.invalid")])
            self.assertEqual((state["smtp"], state["marked_sent"]), ([], ["new@x.invalid"]))

    def test_test_mode_never_reaches_the_mail_server_unless_mail_is_under_test(self):
        with _engine() as (module, state):
            self._two(module).send()
            self.assertEqual(state["smtp"], [])
            self.assertEqual(sys.modules["frappe"].flags.sent_mail, b"message to new@x.invalid")
            self.assertEqual(state["marked_sent"], ["new@x.invalid"])
        with _engine(testing_email=True, sent_folder=1) as (module, state):
            self._two(module).send()
            self.assertEqual([to for _, to, _ in state["smtp"]], ["new@x.invalid"])
            self.assertEqual(len(state["sent_folder_copies"]), 1)

    def test_a_failed_server_retries_and_the_stored_copy_is_kept_once(self):
        """L5: the retry makes the invoice again but finds the stored copy (``_store_invoice_copy``)."""
        with _engine(in_test=False, store=1, smtp_fails=1) as (module, state):
            row = self._two(module)
            with self.assertRaises(ConnectionError):
                row.send()
            self.assertEqual((row.status, row.retry, state["smtp"]), ("Not Sent", 1, []))
            row.send()
            self.assertEqual([to for _, to, _ in state["smtp"]], ["new@x.invalid"])
            self.assertEqual(len(state["made"]), 2)
            self.assertEqual(len(state["files"]), 1)


class TestAChangedUpstreamRefusesInvoiceMail(unittest.TestCase):
    """Review L3 (c251 N2): while upstream's send code no longer fits, invoice mail is refused, other mail goes on."""

    def test_invoice_mail_is_refused_and_other_mail_goes_on(self):
        with _engine() as (module, state), mock.patch.object(module, "upstream_gaps",
                                                              return_value=["SendMailContext.attachments"]):
            row = _row(module, "alice@x.invalid", INVOICE, communication="COMM-1")
            row.send()
            self.assertEqual((row.status, row.error, state["renders"], state["sent"]),
                             ("Error", "invoice_mail_engine_changed", [], []))
            self.assertEqual([n["for_user"] for n in state["notices"]], ["alice@x.invalid"])
            self.assertTrue(state["notices"][0]["subject"].endswith("(invoice_mail_engine_changed)"))
            other = _row(module, "alice@x.invalid", {"fid": "F-1"})
            other.send()
            self.assertEqual(other.status, "Sent")
            sys.modules["frappe"].session.user = "alice@x.invalid"
            with self.assertRaises(module.SenderMailRefused) as caught:
                _row(module, "alice@x.invalid", INVOICE).before_insert()
            self.assertEqual(caught.exception.code, "invoice_mail_engine_changed")

    def test_a_module_loaded_in_production_with_a_gap_refuses_before_the_mail_context_opens(self):
        state = {"job_user": "Administrator", "upstream_missing": ("build_message",), "logged": [], "renders": [],
                 "statuses": [], "notices": [], "db": [], "made": [], "sent": [], "files": [], "switches": [],
                 "print_view_commits": [], "refuse": {}, "formats": {},
                 "tables": {"User": {"alice@x.invalid": {"enabled": 1}}}}
        with mock.patch.dict(sys.modules, _stubs(state)), mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": ""}):
            sys.modules["frappe"].local.flags.in_test = False
            sys.modules.pop(MODULE, None)
            module = importlib.import_module(MODULE)
            row = _row(module, "alice@x.invalid", INVOICE)
            row.send()
            self.assertEqual((row.status, row.error, state["renders"]), ("Error", "invoice_mail_engine_changed", []))
            self.assertNotIn(("Sending", None), state["statuses"])
        sys.modules.pop(MODULE, None)


    def test_a_renamed_upstream_send_still_cannot_make_an_invoice_as_the_job(self):
        """The renamed method runs upstream's own mail context, which reads ``attachments_list``."""
        state = {"job_user": "Administrator", "rename_send": True, "logged": [], "renders": [], "statuses": [],
                 "notices": [], "db": [], "made": [], "sent": [], "files": [], "switches": [], "refuse": {},
                 "print_view_commits": [], "formats": {}, "job": {"job_id": "1"},
                 "tables": {"User": {"alice@x.invalid": {"enabled": 1}}}}
        with mock.patch.dict(sys.modules, _stubs(state)), mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": ""}):
            sys.modules["frappe"].local.flags.in_test = False
            sys.modules.pop(MODULE, None)
            module = importlib.import_module(MODULE)
            self.assertIn("EmailQueue.send", module.upstream_gaps())
            row = _row(module, "alice@x.invalid", INVOICE)
            row.before_insert()  # queued by a job: left to the send
            with self.assertRaises(module.SenderMailRefused):
                row.send_v2()
            self.assertEqual((row.status, state["renders"], state["made"], state["sent"]), ("Not Sent", [], [], []))
            other = _row(module, "alice@x.invalid", {"fid": "F-1"})
            other.send_v2()
            self.assertEqual(other.status, "Sent")
        sys.modules.pop(MODULE, None)


class TestShortFaults(unittest.TestCase):
    """Review L1: each of the six short faults is retried, never a final refusal; any other error is one."""

    def test_each_of_the_six_kinds_is_raised_again_and_another_error_is_a_refusal(self):
        fake = {"pymysql": types.ModuleType("pymysql"), "pymysql.err": types.ModuleType("pymysql.err"),
                "rq": types.ModuleType("rq"), "rq.timeouts": types.ModuleType("rq.timeouts")}
        fake["pymysql.err"].InterfaceError = type("InterfaceError", (Exception,), {})
        fake["rq.timeouts"].JobTimeoutException = type("JobTimeoutException", (Exception,), {})
        with _engine() as (module, state), mock.patch.dict(sys.modules, fake):
            frappe = sys.modules["frappe"]
            kinds = (frappe.db.OperationalError, frappe.db.InternalError, frappe.QueryTimeoutError,
                     frappe.QueryDeadlockError, fake["pymysql.err"].InterfaceError,
                     fake["rq.timeouts"].JobTimeoutException)
            self.assertEqual(len({k.__mro__[1] for k in kinds}), 1)  # unrelated: none caught through another
            for kind in kinds:
                for where in ("read", "load"):
                    with self.subTest(kind=kind.__name__, where=where):
                        state.update({"read_error": None, "missing": (), "statuses": [], "notices": []})
                        state.update({"read_error": kind("short")} if where == "read" else
                                     {"missing": ("SINV-1",), "missing_error": kind("short")})
                        row = _row(module, "alice@x.invalid", INVOICE)
                        with self.assertRaises(kind):
                            row.send()
                        self.assertEqual((row.status, row.retry, state["notices"]), ("Not Sent", 1, []))
            state.update({"read_error": LookupError("cache down"), "missing": ()})
            row = _row(module, "alice@x.invalid", INVOICE)
            row.send()
            self.assertEqual((row.status, row.error), ("Error", "invoice_not_available"))


class TestRegistrationAndUpstream(unittest.TestCase):
    def test_hooks_route_the_email_queue_through_the_class(self):
        hooks = {}
        for node in ast.parse((ENGINE_PKG / "hooks.py").read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                with contextlib.suppress(ValueError):
                    hooks[node.targets[0].id] = ast.literal_eval(node.value)
        self.assertEqual(hooks["override_doctype_class"]["Email Queue"],
                         "change_engine.queued_invoice_email.SenderRightsEmailQueue")

    def test_a_changed_upstream_fails_loudly_in_tests_and_only_logs_in_production(self):
        with self.assertRaisesRegex(RuntimeError, "SendMailContext.build_message"):
            with _engine(upstream_missing=("build_message",)):
                pass
        state = {"job_user": "Administrator", "upstream_missing": ("build_message",), "logged": [], "tables": {}}
        with mock.patch.dict(sys.modules, _stubs(state)), mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": ""}):
            sys.modules["frappe"].local.flags.in_test = False
            sys.modules.pop(MODULE, None)
            importlib.import_module(MODULE)  # the mail queue still loads
            self.assertEqual(len(state["logged"]), 1)
        sys.modules.pop(MODULE, None)

    def test_the_module_imports_no_print_format_module(self):
        tree = ast.parse((ENGINE_PKG / "queued_invoice_email.py").read_text(encoding="utf-8"))
        top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        self.assertFalse([n for n in top if "print_formats" in (getattr(n, "module", "") or "")])


if __name__ == "__main__":
    unittest.main()
