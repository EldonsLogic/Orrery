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
             "invoice_mail_ready_print", "invoice_mail_sender_cannot_read")


class _Dict(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


def _stubs(state):
    frappe = types.ModuleType("frappe")
    local = types.SimpleNamespace(
        session=_Dict(user=state["job_user"], sid="job-sid", data=_Dict(keep=1)),
        form_dict=_Dict(keep=1), flags=_Dict(ignore_print_permissions=False, in_test=True), lang="en",
        jenv_restricted="jr", jenv_unrestricted="ju", job=state.get("job"), message_log=[])
    frappe.local, frappe.session, frappe.flags, frappe._dict = local, local.session, local.flags, _Dict

    def set_user(user):
        state["switches"].append(user)
        local.session.user, local.session.sid = user, user
        local.session.data, local.form_dict = _Dict(), _Dict()
        local.jenv_restricted = local.jenv_unrestricted = None

    def get_value(doctype, name, field):
        return state["tables"].get(doctype, {}).get(name, {}).get(field)

    def get_print(doctype, name, **kwargs):
        user = local.session.user
        state["renders"].append((user, name, kwargs, local.flags.ignore_print_permissions, local.session.sid))
        if user in state["refuse"]:
            if not state.get("wrap"):
                raise state["refuse"][user]
            try:  # the real print view re-raises a template error as its own print error (pdf_body_html)
                raise state["refuse"][user]
            except Exception as exc:
                raise RuntimeError(f"Error in print format on line 1: {exc}")  # noqa: B904 (upstream keeps the context)
        return f"<html>{name} as {user}</html>"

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
            raise RuntimeError("notification table locked")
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
    frappe.get_meta = lambda doctype: types.SimpleNamespace(fields=[], get_table_fields=lambda: [])
    frappe.get_system_settings = lambda key: state.get("store", 0)

    class _Db(types.SimpleNamespace):
        OperationalError = type("OperationalError", (Exception,), {})

    frappe.db = _Db(get_value=get_value, exists=lambda doctype, filters: False,
                    savepoint=lambda name: state["db"].append(("savepoint", name)),
                    rollback=lambda save_point=None: state["db"].append(("rollback", save_point)),
                    commit=lambda: state["db"].append(("commit",)))

    user_module = types.ModuleType("frappe.utils.user")
    user_module.get_system_managers = lambda only_name=False: ["sm@x.invalid"]

    class SendMailContext:  # upstream order: lines 252-300 and 448-475
        def __init__(self, queue_doc, smtp_server_instance=None):
            self.queue_doc, self.email_account_doc = queue_doc, None

        def __enter__(self):
            self.queue_doc.update_status("Sending")
            return self

        def __exit__(self, exc_type, exc, tb):
            if exc_type:
                self.queue_doc.update_status("Not Sent", error="traceback", retry=self.queue_doc.retry + 1)
            else:
                self.queue_doc.update_status("Sent")

        def fetch_smtp_server(self):
            self.email_account_doc = types.SimpleNamespace(append_emails_to_sent_folder=0)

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
            return b"message"

        def update_recipient_status_to_sent(self, recipient):
            recipient.sent = True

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

        def send(self, smtp_server_instance=None, force_send=False):
            if not self.can_send_now() and not force_send:
                return
            with SendMailContext(self) as ctx:
                ctx.fetch_smtp_server()
                for recipient in self.recipients:
                    ctx.build_message(recipient.recipient)

    upstream = types.ModuleType("frappe.email.doctype.email_queue.email_queue")
    upstream.EmailQueue, upstream.SendMailContext, upstream.get_hook_method = EmailQueue, SendMailContext, lambda h: None
    for name in state.get("upstream_missing", ()):
        delattr(SendMailContext, name)
    modules = {"frappe": frappe, "frappe.utils": types.ModuleType("frappe.utils"), "frappe.utils.user": user_module,
               "frappe.email.doctype.email_queue.email_queue": upstream}
    for parent in ("frappe.email", "frappe.email.doctype", "frappe.email.doctype.email_queue"):
        modules[parent] = types.ModuleType(parent)
    return modules


class _Recipient:
    recipient, sent = "to@x.invalid", False

    def is_mail_sent(self):
        return self.sent


@contextlib.contextmanager
def _engine(**overrides):
    state = {"job_user": "Administrator", "renders": [], "made": [], "sent": [], "reads": [], "statuses": [],
             "switches": [], "refuse": {}, "formats": {}, "notices": [], "files": [], "db": [], "logged": [],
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
