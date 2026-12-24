"""ERP-025 slice 8b, offline: a queued email renders its tax invoice with the sender's rights.

The engine's EmailQueue is a stub that follows upstream's send order (mark the row as sending, make the
attachments with ``attach_print``, a failure retries) and its ``attach_print`` renders with whoever is the
session user, as the real mail job does as Administrator. The stubs live only inside each test
(``patch.dict(sys.modules)``). The real engine runs in test_erp_025_queued_invoice_email_real_bench.py.
"""
from __future__ import annotations

import ast
import contextlib
import importlib
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from change_engine.print_formats.bilingual_tax_invoice import InvoiceReadRefused

MODULE = "change_engine.print_formats.queued_invoice_email"
ENGINE_PKG = Path(__file__).resolve().parents[1]
INVOICE = {"print_format_attachment": 1, "doctype": "Sales Invoice", "name": "SINV-1",
           "print_format": "Bilingual Tax Invoice", "lang": "ar", "print_letterhead": True}


class _Dict(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


def _stubs(state):
    frappe = types.ModuleType("frappe")
    local = types.SimpleNamespace(
        session=_Dict(user=state["job_user"], sid="job-sid", data=_Dict(keep=1)),
        form_dict=_Dict(keep=1), flags=_Dict(ignore_print_permissions=False), lang="en",
        job=state.get("job"))
    frappe.local, frappe.session = local, local.session

    def set_user(user):
        state["switches"].append(user)
        local.session.user, local.session.sid = user, user
        local.session.data, local.form_dict = _Dict(), _Dict()

    def get_value(doctype, name, field):
        return state["tables"].get(doctype, {}).get(name, {}).get(field)

    def get_print(doctype, name, **kwargs):
        user = local.session.user
        state["renders"].append((user, name, kwargs, local.flags.ignore_print_permissions))
        if user in state["refuse"]:
            if not state.get("wrap"):
                raise state["refuse"][user]
            try:  # the real print view re-raises a template error as its own print error (pdf_body_html)
                raise state["refuse"][user]
            except Exception as exc:
                raise RuntimeError(f"Error in print format on line 1: {exc}")  # noqa: B904 (upstream keeps the context)
        return f"<html>{name} as {user}</html>"

    def get_cached_value(doctype, name, field):
        if doctype == "Letter Head":
            return "Default LH"
        return state["formats"].get(name)

    frappe.set_user, frappe.get_print, frappe.get_cached_value = set_user, get_print, get_cached_value
    def get_doc(doctype, name):
        if name in state.get("missing", ()):
            raise LookupError(name)
        return _Dict(letter_head=state.get("letter_head"))

    def has_permission(doctype, ptype, doc=None, throw=False):
        state["reads"].append((local.session.user, doctype, ptype))
        return local.session.user not in state.get("no_read", ())

    frappe.get_doc, frappe.has_permission = get_doc, has_permission
    frappe.get_meta = lambda doctype: types.SimpleNamespace(fields=[], get_table_fields=lambda: [])
    frappe.db = types.SimpleNamespace(
        get_value=get_value, get_single_value=lambda doctype, field: state["as_pdf"])

    translate = types.ModuleType("frappe.translate")
    translate.print_language = lambda lang: contextlib.nullcontext()
    utils = types.ModuleType("frappe.utils")
    utils.cint = lambda v: int(v or 0)
    utils.scrub_urls = lambda html: html.replace("<html>", "<html scrubbed>")

    def attach_print(doctype, name, html=None, **kwargs):
        if html is None:  # upstream renders here, as the session user
            html = get_print(doctype, name, print_format=kwargs.get("print_format"))
        return {"fname": f"{name}.pdf", "fcontent": html}

    frappe.attach_print = attach_print

    class EmailQueue:  # upstream order: lines 183-212 and 448-475
        def __init__(self, **fields):
            self.__dict__.update({"status": "Not Sent", "error": None, "retry": 0, "communication": None,
                                  "attachments": "[]", "owner": "Administrator"}, **fields)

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
            self.update_status("Sending")
            try:
                files = []
                for att in self.attachments_list:
                    if att.get("print_format_attachment") == 1:
                        att.pop("print_format_attachment")
                        files.append(attach_print(**att))
            except Exception:
                self.update_status("Not Sent", error="traceback", retry=self.retry + 1)
                raise
            state["sent"].append(files)
            self.update_status("Sent")

    upstream = types.ModuleType("frappe.email.doctype.email_queue.email_queue")
    upstream.EmailQueue = EmailQueue
    modules = {"frappe": frappe, "frappe.translate": translate, "frappe.utils": utils,
               "frappe.email.doctype.email_queue.email_queue": upstream}
    for parent in ("frappe.email", "frappe.email.doctype", "frappe.email.doctype.email_queue"):
        modules[parent] = types.ModuleType(parent)
    return modules


@contextlib.contextmanager
def _engine(**overrides):
    state = {"job_user": "Administrator", "renders": [], "sent": [], "reads": [], "statuses": [], "switches": [],
             "refuse": {}, "formats": {}, "as_pdf": 1, "letter_head": "Tenant LH",
             "tables": {"User": {"alice@x.invalid": {"enabled": 1}, "bob@x.invalid": {"enabled": 1},
                                 "off@x.invalid": {"enabled": 0}}}}
    state.update(overrides)
    with mock.patch.dict(sys.modules, _stubs(state)):
        sys.modules.pop(MODULE, None)
        module = importlib.import_module(MODULE)
        yield module, state
    sys.modules.pop(MODULE, None)


def _row(module, owner, *attachments, **fields):
    return module.SenderRightsEmailQueue(owner=owner, attachments=json.dumps(list(attachments)), **fields)


class TestSendRendersWithTheSendersRights(unittest.TestCase):
    def test_a_permitted_sender_gets_the_print_made_with_their_rights_and_the_job_is_put_back(self):
        with _engine() as (module, state):
            frappe = sys.modules["frappe"]
            _row(module, "alice@x.invalid", INVOICE).send()
            self.assertEqual(state["sent"], [[{"fname": "SINV-1.pdf", "fcontent": "<html>SINV-1 as alice@x.invalid</html>"}]])
            self.assertEqual([r[0] for r in state["renders"]], ["alice@x.invalid"])  # never as Administrator
            self.assertTrue(state["renders"][0][3])  # emailing needs no print right, as attach_print
            self.assertEqual(state["statuses"][-1], ("Sent", None))
            self.assertEqual((frappe.session.user, frappe.session.sid), ("Administrator", "job-sid"))
            self.assertEqual((frappe.session.data, frappe.local.form_dict), ({"keep": 1}, {"keep": 1}))
            self.assertFalse(frappe.local.flags.ignore_print_permissions)

    def test_a_sender_who_may_not_read_a_card_gets_nothing_sent_and_a_final_error(self):
        for code in ("invoice_not_available", "invoice_field_not_readable"):
            with self.subTest(code=code), _engine() as (module, state):
                state["refuse"]["bob@x.invalid"] = InvoiceReadRefused(code, "hidden")
                row = _row(module, "bob@x.invalid", INVOICE, communication="COMM-1")
                row.send()  # no raise: bulk sending swallows errors, and a retry would refuse again
                self.assertEqual(state["sent"], [])
                self.assertEqual((row.status, row.error), ("Error", code))
                self.assertEqual(sys.modules["frappe"].session.user, "Administrator")
                self.assertFalse(sys.modules["frappe"].local.flags.ignore_print_permissions)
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

    def test_mail_without_a_sales_invoice_print_is_unchanged(self):
        other = {"print_format_attachment": 1, "doctype": "Sales Order", "name": "SO-1", "print_format": None}
        given = {**INVOICE, "html": "<html>made when queued</html>"}
        for attachments in ([other], [{"fid": "F-1"}], [given], []):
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

    def test_another_error_follows_the_engine_retry_not_a_refusal(self):
        with _engine() as (module, state):
            state["refuse"]["alice@x.invalid"] = RuntimeError("renderer broke")
            row = _row(module, "alice@x.invalid", INVOICE)
            with self.assertRaises(RuntimeError):
                row.send()
            self.assertEqual((row.status, row.retry), ("Not Sent", 1))
            self.assertEqual(sys.modules["frappe"].session.user, "Administrator")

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


class TestPrintMatchesTheEngineAttachment(unittest.TestCase):
    def test_letterhead_and_language_follow_attach_print(self):
        with _engine() as (module, state):
            _row(module, "alice@x.invalid", INVOICE, {**INVOICE, "name": "SINV-2", "print_letterhead": False}).send()
            first, second = (r[2] for r in state["renders"])
            self.assertEqual((first["letterhead"], first["no_letterhead"]), ("Tenant LH", False))
            self.assertEqual((second["letterhead"], second["no_letterhead"]), (None, True))
            self.assertEqual(first["print_format"], "Bilingual Tax Invoice")
        with _engine(letter_head=None) as (module, state):
            _row(module, "alice@x.invalid", INVOICE).send()
            self.assertEqual(state["renders"][0][2]["letterhead"], "Default LH")

    def test_html_mode_gives_the_scrubbed_bytes(self):
        with _engine(as_pdf=0) as (module, state):
            _row(module, "alice@x.invalid", INVOICE).send()
            self.assertEqual(state["sent"][0][0]["fcontent"], b"<html scrubbed>SINV-1 as alice@x.invalid</html>")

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


class TestQueueingChecksAPersonAtOnce(unittest.TestCase):
    def test_a_person_sending_from_a_request_is_refused_when_queueing(self):
        with _engine(job_user="bob@x.invalid") as (module, state):
            state["refuse"]["bob@x.invalid"] = InvoiceReadRefused("invoice_not_available", "hidden")
            with self.assertRaises(InvoiceReadRefused):
                _row(module, "bob@x.invalid", INVOICE).before_insert()
        with _engine(job_user="Administrator") as (module, state):
            with self.assertRaises(module.SenderMailRefused):
                _row(module, "Administrator", INVOICE).before_insert()

    def test_a_permitted_person_queues_without_a_switch(self):
        with _engine(job_user="alice@x.invalid") as (module, state):
            _row(module, "alice@x.invalid", INVOICE).before_insert()
            self.assertEqual((len(state["renders"]), state["switches"]), (1, []))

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


class TestRegistration(unittest.TestCase):
    def test_hooks_route_the_email_queue_through_the_class(self):
        hooks = {}
        for node in ast.parse((ENGINE_PKG / "hooks.py").read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                with contextlib.suppress(ValueError):
                    hooks[node.targets[0].id] = ast.literal_eval(node.value)
        self.assertEqual(hooks["override_doctype_class"]["Email Queue"],
                         "change_engine.print_formats.queued_invoice_email.SenderRightsEmailQueue")


if __name__ == "__main__":
    unittest.main()
