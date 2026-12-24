"""ERP-025 slice 8d, offline: outgoing mail names no engine, ready prints of any DocType and Auto Repeat invoice
mail are refused, and stored invoice copies leave the email record.

The engine's mail queue stubs come from test_erp_025_queued_invoice_email (module import: its classes are not
collected twice). A whole raw mail from the real engine is read in test_erp_025_outgoing_mail_real_bench.py.
"""
from __future__ import annotations

import ast
import contextlib
import email
import importlib
import json
import sys
import types
import unittest
from email.mime.text import MIMEText
from pathlib import Path
from unittest import mock

from change_engine.tests import test_erp_025_queued_invoice_email as qie

ENGINE_PKG = Path(__file__).resolve().parents[1]
RAW = ("From: a@x.invalid\r\nX-Frappe-Site: https://t1.example.invalid\r\nSubject: Hi\r\n"
       "X-Frappe-site: https://folded.example.invalid\r\n\tmore\r\n\r\n"
       "body X-Frappe-Site: stays <!--email_open_check--> and <!--email_open_check_text--> <!--unsubscribe_url-->")


@contextlib.contextmanager
def _mail_module(**state):
    with qie._engine(**state) as (queue_module, st):
        sys.modules.pop("change_engine.outgoing_mail", None)
        yield importlib.import_module("change_engine.outgoing_mail"), queue_module, st
    sys.modules.pop("change_engine.outgoing_mail", None)


class TestNoEngineNameInTheMessage(unittest.TestCase):
    def test_the_header_and_its_folded_line_go_the_body_and_other_headers_stay(self):
        with _mail_module() as (mail, _, _):
            out = mail.neutral_message(RAW)
        head, body = out.split("\r\n\r\n", 1)
        self.assertEqual(head, "From: a@x.invalid\r\nSubject: Hi")
        self.assertEqual(body, "body X-Frappe-Site: stays  and  <!--unsubscribe_url-->")
        self.assertEqual(mail.neutral_message("X-Frappe-Site: u\nTo: b\n\nx"), "To: b\n\nx")
        self.assertEqual(mail.neutral_message("To: b\nX-Frappe-Site: u\n\nx"), "To: b\n\nx")
        self.assertIsNone(mail.neutral_message(None))

    def test_the_hook_drops_the_header_of_a_new_mail(self):
        with _mail_module() as (mail, _, _):
            msg = MIMEText("x")
            msg["X-Frappe-Site"], msg["Subject"] = "https://t1.example.invalid", "Hi"
            mail.drop_engine_header(types.SimpleNamespace(msg_root=msg))
            mail.drop_engine_header(types.SimpleNamespace(msg_root=msg))  # absent: no error
        self.assertEqual((msg["X-Frappe-Site"], msg["Subject"]), (None, "Hi"))

    def test_the_engine_unsubscribe_link_leaves_mail_about_one_document_and_mass_mail_keeps_its_way_out(self):
        cases = (({"reference_doctype": "Sales Invoice"}, 0), ({"reference_doctype": "Newsletter"}, 1),
                 ({"reference_doctype": "Email Campaign"}, 1), ({"reference_doctype": "Email Digest"}, 1),
                 ({"reference_doctype": "Sales Invoice", "unsubscribe_method": "/unsubscribe"}, 1),
                 ({"reference_doctype": "Sales Invoice",
                   "unsubscribe_method": "/api/method/frappe.email.queue.unsubscribe"}, 0))
        with _mail_module() as (mail, _, _):
            for fields, kept in cases:
                with self.subTest(fields=fields):
                    row = types.SimpleNamespace(**{"message": RAW, "add_unsubscribe_link": 1,
                                                   "email_read_tracker_url": "/t", "unsubscribe_method": None, **fields})
                    mail.neutral_row(row)
                    self.assertEqual((row.add_unsubscribe_link, row.email_read_tracker_url), (kept, None))
                    self.assertNotIn("X-Frappe-Site: https", row.message)

    def test_every_row_is_made_neutral_before_it_is_sent(self):
        with _mail_module() as (_, queue_module, state):
            seen = []
            upstream_send = sys.modules["frappe.email.doctype.email_queue.email_queue"].EmailQueue.send

            def send(row, smtp_server_instance=None, force_send=False):
                seen.append(row.message)
                return upstream_send(row, smtp_server_instance, force_send)

            with mock.patch.object(sys.modules["frappe.email.doctype.email_queue.email_queue"].EmailQueue, "send", send):
                qie._row(queue_module, "alice@x.invalid", {"fid": "F-1"}, message=RAW).send()
            invoice = qie._row(queue_module, "alice@x.invalid", qie.INVOICE, message=RAW)
            invoice.send()
        self.assertEqual(len(seen), 1)
        for message in (seen[0], invoice.message):
            self.assertNotIn("X-Frappe-Site: https", message)
            self.assertNotIn("email_open_check", message)

    def test_settings_are_switched_and_kept_neutral(self):
        with _mail_module() as (mail, _, _):
            settings = types.SimpleNamespace(disable_standard_email_footer=0, attach_view_link=1)
            account = types.SimpleNamespace(send_unsubscribe_message=1, track_email_status=1)
            printing = types.SimpleNamespace(send_print_as_pdf=0)
            mail.keep_settings_neutral(settings)
            mail.keep_account_neutral(account)
            mail.keep_print_as_pdf(printing)
            calls = []
            frappe = sys.modules["frappe"]
            frappe.db.set_single_value = lambda *a: calls.append(("single", a))
            frappe.db.set_default = lambda *a: calls.append(("default", a))
            frappe.db.set_value = lambda *a, **k: calls.append(("value", a, k))
            frappe.get_all = lambda doctype, filters, pluck: ["Acc"] if "send_unsubscribe_message" in filters else []
            mail.enforce_settings()
        self.assertEqual((settings.disable_standard_email_footer, settings.attach_view_link), (1, 0))
        self.assertEqual((account.send_unsubscribe_message, account.track_email_status, printing.send_print_as_pdf),
                         (0, 0, 1))
        self.assertEqual(calls, [
            ("single", ("System Settings", {"disable_standard_email_footer": 1, "attach_view_link": 0})),
            ("default", ("disable_standard_email_footer", 1)),
            ("single", ("Print Settings", "send_print_as_pdf", 1)),
            ("value", ("Email Account", "Acc", {"send_unsubscribe_message": 0, "track_email_status": 0}),
             {"update_modified": False})])


class TestAMovedAutoRepeatNeverStopsMail(unittest.TestCase):
    def test_without_the_auto_repeat_module_plain_mail_and_invoice_mail_still_go_out(self):
        with qie._engine() as (queue_module, state):
            sys.modules.pop("frappe.automation.doctype.auto_repeat.auto_repeat")  # the engine moved it
            sys.modules["frappe.automation.doctype.auto_repeat"].__path__ = []  # a package without that module
            sys.modules.pop("change_engine.outgoing_mail", None)
            mail = importlib.import_module("change_engine.outgoing_mail")
            self.assertIsNone(mail.upstream_auto_repeat)
            plain = qie._row(queue_module, "alice@x.invalid", {"fid": "F-1"}, message=RAW)
            plain.send()
            invoice = qie._row(queue_module, "alice@x.invalid", qie.INVOICE)
            invoice.send()
            self.assertEqual((plain.status, invoice.status), ("Sent", "Sent"))
        sys.modules.pop("change_engine.outgoing_mail", None)


class TestReadyPrintsOfEveryDocType(unittest.TestCase):
    ORDER = {"print_format_attachment": 1, "doctype": "Sales Order", "name": "SO-1", "html": "<img src='/private/x'>"}

    def test_a_ready_print_of_another_doctype_is_refused_at_send_with_a_notice(self):
        with _mail_module() as (_, queue_module, state):
            row = qie._row(queue_module, "alice@x.invalid", self.ORDER)
            row.send()
            self.assertEqual((row.status, row.error, state["sent"], state["made"]), ("Error", "mail_ready_print", [], []))
            self.assertTrue(state["notices"][0]["subject"].endswith("(mail_ready_print)"))
            row.send()  # an Error row is not refused twice
            self.assertEqual(len(state["notices"]), 1)
            plain = qie._row(queue_module, "alice@x.invalid", {**self.ORDER, "html": None})
            plain.send()  # a print of another DocType made from parameters keeps upstream behaviour
            self.assertEqual(plain.status, "Sent")

    def test_a_person_is_refused_when_queueing_and_a_job_is_left_to_the_send(self):
        with _mail_module(job_user="alice@x.invalid") as (mail, queue_module, _):
            with self.assertRaises(queue_module.SenderMailRefused) as caught:
                qie._row(queue_module, "alice@x.invalid", self.ORDER).before_insert()
            self.assertEqual(caught.exception.code, "mail_ready_print")
            with self.assertRaises(queue_module.SenderMailRefused) as caught:
                qie._row(queue_module, "alice@x.invalid", {**qie.INVOICE, "html": "<b>x</b>"}).before_insert()
            self.assertEqual(caught.exception.code, "invoice_mail_ready_print")
        with _mail_module(job_user="alice@x.invalid", job={"job_id": "1"}) as (_, queue_module, _):
            qie._row(queue_module, "alice@x.invalid", self.ORDER).before_insert()  # no raise

    def test_the_new_code_has_its_own_label_in_both_languages(self):
        from change_engine.i18n import document_label_catalogue as catalogue

        ar, en = catalogue.labels("documents")["mail_ready_print"]
        self.assertTrue(en.startswith("This email was not sent") and ar)


class TestAnotherPathToTheInvoicePrintIsAlwaysRefused(unittest.TestCase):
    def test_a_second_upstream_send_method_with_every_checked_name_present_is_refused(self):
        """Review of #1025, Low: a new entry point beside ``send`` (no gap) reads ``attachments_list``."""
        with qie._engine(job={"job_id": "1"}) as (module, state):
            upstream = sys.modules["frappe.email.doctype.email_queue.email_queue"].EmailQueue
            upstream.send_v2 = upstream.send
            self.assertEqual(module.upstream_gaps(), [])
            row = qie._row(module, "alice@x.invalid", qie.INVOICE)
            with self.assertRaises(module.SenderMailRefused) as caught:
                row.send_v2()
            self.assertEqual(caught.exception.code, "invoice_mail_engine_changed")
            self.assertEqual((state["made"], state["sent"]), ([], []))
            other = qie._row(module, "alice@x.invalid", {"fid": "F-1"})
            other.send_v2()
            self.assertEqual(other.status, "Sent")


class TestAutoRepeatMailsNoInvoice(unittest.TestCase):
    def test_an_invoice_repeat_sends_nothing_leaves_a_notice_and_commits_nothing(self):
        with _mail_module() as (mail, _, state):
            repeat = mail.NoInvoiceMailAutoRepeat()
            repeat.doctype, repeat.name, repeat.owner = "Auto Repeat", "AR-1", "alice@x.invalid"
            repeat.send_notification(types.SimpleNamespace(doctype="Sales Invoice", name="SINV-2"))
            self.assertEqual((state.get("auto_repeat_mails"), state["made"], state["renders"]), (None, [], []))
            self.assertEqual([(n["for_user"], n["document_name"]) for n in state["notices"]],
                             [("alice@x.invalid", "AR-1")])
            self.assertTrue(state["notices"][0]["subject"].endswith("(invoice_mail_no_sender)"))
            self.assertNotIn(("commit",), state["db"])
            repeat.send_notification(types.SimpleNamespace(doctype="Sales Order", name="SO-2"))
            self.assertEqual(state["auto_repeat_mails"], ["SO-2"])  # other DocTypes keep upstream mail


class TestOldStoredCopiesLeaveTheEmailRecord(unittest.TestCase):
    def _run(self, files, queues, comms):
        frappe = types.ModuleType("frappe")
        writes = []

        def get_all(doctype, filters, fields, order_by=None):
            if doctype == "File":
                return [types.SimpleNamespace(**f) for f in files
                        if f["attached_to_doctype"] == "Communication" and f["is_private"]]
            return [types.SimpleNamespace(**q) for q in queues if q["communication"] == filters["communication"]]

        def set_value(doctype, name, values, update_modified=True):
            writes.append((name, values, update_modified))
            next(f for f in files if f["name"] == name).update(values)

        frappe.get_all, frappe.db = get_all, types.SimpleNamespace(
            set_value=set_value, get_value=lambda d, n, f, as_dict: types.SimpleNamespace(**comms[n]) if n in comms else None)
        with mock.patch.dict(sys.modules, {"frappe": frappe}):
            sys.modules.pop("change_engine.patches.erp_025_move_stored_invoice_copies", None)
            patch = importlib.import_module("change_engine.patches.erp_025_move_stored_invoice_copies")
            return patch.move_stored_invoice_copies(), patch.move_stored_invoice_copies(), writes

    def test_tied_copies_move_to_their_row_untied_ones_are_detached_and_a_second_run_changes_nothing(self):
        inv = {"print_format_attachment": 1, "doctype": "Sales Invoice", "name": "ACC/SINV 1"}
        files = [dict(name="F1", file_name="ACC-SINV1.pdf", attached_to_doctype="Communication", attached_to_name="C1", is_private=1),
                 dict(name="F2", file_name="ACC-SINV1a1b2c3.pdf", attached_to_doctype="Communication", attached_to_name="C1", is_private=1),
                 dict(name="F3", file_name="SINV-9.pdf", attached_to_doctype="Communication", attached_to_name="C2", is_private=1),
                 dict(name="F4", file_name="notes.pdf", attached_to_doctype="Communication", attached_to_name="C2", is_private=1),
                 dict(name="F5", file_name="SO-1.pdf", attached_to_doctype="Communication", attached_to_name="C3", is_private=1)]
        queues = [dict(name="EQ1", communication="C1", attachments=json.dumps([{"fid": "x"}, inv]))]
        comms = {"C1": dict(reference_doctype="Sales Invoice", reference_name="ACC/SINV 1"),
                 "C2": dict(reference_doctype="Sales Invoice", reference_name="SINV-9"),
                 "C3": dict(reference_doctype="Sales Order", reference_name="SO-1")}
        first, second, writes = self._run(files, queues, comms)
        self.assertEqual(first, {"moved": 2, "detached": 1})
        self.assertEqual(second, {"moved": 0, "detached": 0})
        self.assertEqual([(w[0], w[1].get("attached_to_name"), w[2]) for w in writes],
                         [("F1", "EQ1", False), ("F2", "EQ1", False), ("F3", None, False)])
        self.assertEqual([f["attached_to_doctype"] for f in files],
                         ["Email Queue", "Email Queue", None, "Communication", "Communication"])


class TestRegistration(unittest.TestCase):
    def test_hooks_register_every_slice_8d_entry_and_the_patch_runs_after_the_model_sync(self):
        hooks = {}
        tree = ast.parse((ENGINE_PKG / "hooks.py").read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                with contextlib.suppress(ValueError):
                    hooks[node.targets[0].id] = ast.literal_eval(node.value)
        self.assertIn("change_engine.outgoing_mail.drop_engine_header", hooks["make_email_body_message"])
        self.assertIn("change_engine.outgoing_mail.enforce_settings", hooks["after_migrate"])
        self.assertIn("change_engine.outgoing_mail.enforce_settings", hooks["after_install"])
        self.assertEqual(hooks["override_doctype_class"]["Auto Repeat"], "change_engine.outgoing_mail.NoInvoiceMailAutoRepeat")
        source = (ENGINE_PKG / "hooks.py").read_text(encoding="utf-8")
        self.assertIn('"System Settings": {"validate": "change_engine.outgoing_mail.keep_settings_neutral"}', source)
        self.assertIn('"Email Account": {"validate": "change_engine.outgoing_mail.keep_account_neutral"}', source)
        self.assertIn('"Print Settings": {"validate": "change_engine.outgoing_mail.keep_print_as_pdf"}', source)
        patches = (ENGINE_PKG / "patches.txt").read_text(encoding="utf-8").split("[post_model_sync]")[1]
        self.assertIn("change_engine.patches.erp_025_move_stored_invoice_copies", patches)


if __name__ == "__main__":
    unittest.main()
