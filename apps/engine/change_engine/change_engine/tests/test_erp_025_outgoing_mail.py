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
import io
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
            settings = types.SimpleNamespace(disable_standard_email_footer=0, attach_view_link=1,
                                             otp_issuer_name="Frappe Framework")
            named = types.SimpleNamespace(otp_issuer_name="Tenant Co")  # a name a person set stays
            account = types.SimpleNamespace(send_unsubscribe_message=1, track_email_status=1)
            printing = types.SimpleNamespace(send_print_as_pdf=0)
            mail.keep_settings_neutral(settings)
            mail.keep_settings_neutral(named)
            mail.keep_account_neutral(account)
            mail.keep_print_as_pdf(printing)
            calls = []
            frappe = sys.modules["frappe"]
            frappe.db.set_single_value = lambda *a: calls.append(("single", a))
            frappe.db.set_default = lambda *a: calls.append(("default", a))
            frappe.db.set_value = lambda *a, **k: calls.append(("value", a, k))
            frappe.get_all = lambda doctype, filters, pluck: ["Acc"] if "send_unsubscribe_message" in filters else ["Acc2"]
            frappe.db.get_single_value = lambda doctype, field: None
            mail.enforce_settings()
            for stored in ("Frappe Framework", "Tenant Co"):
                frappe.db.get_single_value = lambda doctype, field, stored=stored: stored
                mail.enforce_settings()
        self.assertEqual((settings.disable_standard_email_footer, settings.attach_view_link), (1, 0))
        self.assertEqual((account.send_unsubscribe_message, account.track_email_status, printing.send_print_as_pdf),
                         (0, 0, 1))
        self.assertEqual((settings.otp_issuer_name, named.otp_issuer_name), ("Seshna", "Tenant Co"))
        neutral = {"send_unsubscribe_message": 0, "track_email_status": 0}
        run = [("single", ("System Settings", {"disable_standard_email_footer": 1, "attach_view_link": 0})),
               ("default", ("disable_standard_email_footer", 1)), ("single", ("Print Settings", "send_print_as_pdf", 1))]
        accounts = [("value", ("Email Account", "Acc", neutral), {"update_modified": False}),
                    ("value", ("Email Account", "Acc2", neutral), {"update_modified": False})]
        issuer = [("single", ("System Settings", "otp_issuer_name", "Seshna"))]
        self.assertEqual(calls, (run + issuer + accounts) * 2 + run + accounts)  # empty, engine default, a person's

    def test_the_welcome_mail_names_the_company_or_the_product(self):
        with _mail_module() as (mail, _, _):
            frappe = sys.modules["frappe"]
            frappe._ = lambda text: text
            for company, subject in ((None, "Welcome to Seshna"), ("Tenant Co", "Welcome to Tenant Co")):
                frappe.db.get_single_value = lambda doctype, field, company=company: company
                self.assertEqual(mail.welcome_email(), subject)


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
            with self.assertRaises(queue_module.SenderMailRefused) as caught:
                qie._row(queue_module, "alice@x.invalid", qie.INVOICE, self.ORDER).before_insert()
            self.assertEqual(caught.exception.code, "mail_ready_print")
        with _mail_module(job_user="alice@x.invalid", job={"job_id": "1"}) as (_, queue_module, _):
            qie._row(queue_module, "alice@x.invalid", self.ORDER).before_insert()  # no raise

    def test_a_ready_print_is_refused_first_also_beside_an_invoice_print_and_only_a_print_counts(self):
        """Review of #1041, L1 and answer 8: a job's row with an invoice print and another DocType's ready HTML."""
        with _mail_module() as (mail, queue_module, state):
            row = qie._row(queue_module, "alice@x.invalid", qie.INVOICE, self.ORDER)
            row.send()
            self.assertEqual((row.status, row.error, state["sent"], state["made"], state["renders"]),
                             ("Error", "mail_ready_print", [], [], []))
            self.assertEqual(state["status_commits"], [True])  # the refusal is committed before the notice
            invoice = qie._row(queue_module, "alice@x.invalid", {**qie.INVOICE, "html": "<b>x</b>"})
            invoice.send()
            self.assertEqual(invoice.error, "invoice_mail_ready_print")
            self.assertEqual(mail.ready_prints([{"html": "<b>x</b>", "doctype": "Sales Order"}]), [])  # no print

    def test_newsletter_and_campaign_mail_are_refused_at_send_and_a_digest_still_goes(self):
        """Review of #1041, item 2: their way out is refused by the route guard, so they are not sent."""
        with _mail_module() as (_, queue_module, state):
            rows = {}  # the engine's rows, one per reader; a notice joins its row (one query)
            sys.modules["frappe"].db.sql = lambda query, values: [(1,)] if any(
                (rows[n["document_name"]].reference_doctype, rows[n["document_name"]].reference_name,
                 rows[n["document_name"]].error) == values for n in state["notices"] if n["document_type"] == "Email Queue"
            ) else []
            exists = sys.modules["frappe"].db.exists  # a refused row of the mailing, as the database answers it
            sys.modules["frappe"].db.exists = lambda doctype, filters: any(
                r.reference_name == filters["reference_name"] and r.error == filters["error"]
                and r.name != filters["name"][1] for r in rows.values()) \
                if doctype == "Email Queue" else exists(doctype, filters)
            # Eldon's Low 2: two jobs at the same moment, each reader's row already refused before either looks
            first, second = (qie._row(queue_module, "alice@x.invalid", reference_doctype="Newsletter",
                                      reference_name="NL-0", name=f"P{i}") for i in range(2))
            rows.update(P0=first, P1=second)
            second.status, second.error = "Error", "mail_no_way_out"  # the other job's refusal, its notice not yet in
            first.send()
            self.assertEqual([n["document_name"] for n in state["notices"]], ["P0"])  # a notice, not none
            del state["notices"][:]
            for i, (doctype, mailing) in enumerate((("Newsletter", "NL-1"), ("Newsletter", "NL-1"), ("Email Campaign", "EC-1"))):
                row = qie._row(queue_module, "alice@x.invalid", reference_doctype=doctype, reference_name=mailing, name=f"Q{i}")
                rows[row.name] = row
                row.send()
                self.assertEqual((row.status, row.error), ("Error", "mail_no_way_out"))
            self.assertEqual([n["document_name"] for n in state["notices"]], ["Q0", "Q2"])  # one per mailing
            digest = qie._row(queue_module, "alice@x.invalid", reference_doctype="Email Digest")
            digest.send()
            self.assertEqual((digest.status, state["status_commits"][:2]), ("Sent", [True, True]))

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


class TestABusyDatabaseIsNeverSwallowedInsideAnAutoRepeat(unittest.TestCase):
    def test_a_deadlock_is_raised_again_without_commit_and_logged_with_it(self):
        """Review of #1041, L4: the savepoint is gone after a deadlock; its rollback error must not hide it."""
        with _mail_module() as (mail, queue_module, state):
            frappe = sys.modules["frappe"]
            frappe.db.rollback = mock.Mock(side_effect=frappe.db.OperationalError("SAVEPOINT does not exist"))
            row = types.SimpleNamespace(doctype="Auto Repeat", name="AR-1", owner="alice@x.invalid")
            state["notice_breaks"] = frappe.QueryDeadlockError("deadlock")
            with self.assertRaises(frappe.QueryDeadlockError):
                queue_module.write_notice(row, "invoice_mail_no_sender", commit=False)
            queue_module.write_notice(row, "invoice_mail_no_sender", commit=True)  # a sent mail's notice: logged
            state["notice_breaks"] = frappe.QueryTimeoutError("lock wait")
            with self.assertRaises(frappe.QueryTimeoutError):
                queue_module.write_notice(row, "invoice_mail_no_sender", commit=False)
            for other in (True, frappe.db.OperationalError("gone"), frappe.db.InternalError("x")):
                state["notice_breaks"] = other
                queue_module.write_notice(row, "invoice_mail_no_sender", commit=False)  # any other error: logged
            self.assertEqual(len(state["logged"]), 4)


class TestOldStoredCopiesLeaveTheEmailRecord(unittest.TestCase):
    def _run(self, files, queues, comms):
        frappe = types.ModuleType("frappe")
        writes = []

        def fits(item, filters):
            return all(item.get(k) in v[1] if isinstance(v, list) else item.get(k) == v for k, v in filters.items())

        def get_all(doctype, filters, fields, order_by=None):
            items = {"File": files, "Communication": comms, "Email Queue": queues}[doctype]
            found = [types.SimpleNamespace(**{f: i.get(f) for f in fields}) for i in items if fits(i, filters)]
            return sorted(found, key=lambda r: next(q["creation"] for q in queues if q["name"] == r.name)) \
                if order_by == "creation asc" else found

        def set_value(doctype, name, values, update_modified=True):
            writes.append((name, values, update_modified))
            next(f for f in files if f["name"] == name).update(values)

        frappe.get_all, frappe.db = get_all, types.SimpleNamespace(set_value=set_value)
        with mock.patch.dict(sys.modules, {"frappe": frappe}):
            sys.modules.pop("change_engine.patches.erp_025_move_stored_invoice_copies", None)
            patch = importlib.import_module("change_engine.patches.erp_025_move_stored_invoice_copies")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                patch.execute()
            return out.getvalue(), patch.move_stored_invoice_copies(), writes

    def test_files_on_mail_we_sent_move_or_detach_and_a_customers_reply_keeps_its_file(self):
        """Review of #1041, M2, L6 and answer 8 (name matcher, .html, is_private, order_by, invoice DocType).

        F13 is a colleague's hand-attached file with a six-character suffix: owner and suffix do not tell it from
        the engine's copy, so it moves with it (ADR-0147, the patch docstring and the PR text say so)."""
        inv = {"print_format_attachment": 1, "doctype": "Sales Invoice", "name": "ACC/SINV 1"}

        def file(name, file_name, record, owner="Administrator", **extra):
            return {"name": name, "file_name": file_name, "attached_to_doctype": "Communication", "is_private": 1,
                    "attached_to_name": record, "owner": owner, "attached_to_field": None, **extra}

        files = [file("F1", "ACC-SINV1.pdf", "C1", owner="alice@x.invalid"),
                 file("F2", "ACC-SINV1a1b2c3.pdf", "C1"),
                 file("F3", "SINV-9.html", "C2"), file("F4", "notes.pdf", "C2"), file("F5", "SO-1.pdf", "C3"),
                 file("F6", "SINV-9.pdf", "C4"),  # a customer's reply on SINV-9 with their own "SINV-9.pdf"
                 file("F7", "SINV-10.pdf", "C5"), file("F8", "SINV-1.pdf", "C5", is_private=0),
                 file("F9", "SINV-1.pdf", "C5", owner="alice@x.invalid"), file("F10", "SINV-1.pdf", "C5", attached_to_field="x"),
                 file("F11", "SINV-5.pdf", "C6", owner="alice@x.invalid"),
                 file("F12", "SINV-7.pdf", "C7", owner="alice@x.invalid"),  # sent by the person as their own file
                 file("F13", "ACC-SINV1d4e5f6.pdf", "C1", owner="bob@x.invalid")]
        queues = [dict(name="EQ2", communication="C1", creation=2, attachments=json.dumps([inv])),
                  dict(name="EQ1", communication="C1", creation=1, attachments=json.dumps([{"fid": "x"}, inv])),
                  dict(name="EQ6", communication="C6", creation=3, attachments=json.dumps(
                      [{"print_format_attachment": 1, "doctype": "Sales Order", "name": "SINV-5"}])),
                  dict(name="EQ7", communication="C7", creation=4, attachments=json.dumps(
                      [{"fid": "F12"}, {**inv, "name": "SINV-7"}]))]
        comms = [dict(name=n, sent_or_received=d, reference_doctype=t, reference_name=r) for n, d, t, r in (
            ("C1", "Sent", "Sales Invoice", "ACC/SINV 1"), ("C2", "Sent", "Sales Invoice", "SINV-9"),
            ("C3", "Sent", "Sales Order", "SO-1"), ("C4", "Received", "Sales Invoice", "SINV-9"),
            ("C5", "Sent", "Sales Invoice", "SINV-1"), ("C6", "Sent", "Sales Invoice", "SINV-5"),
            ("C7", "Sent", "Sales Invoice", "SINV-7"))]
        printed, second, writes = self._run(files, queues, comms)
        self.assertEqual([(w[0], w[1].get("attached_to_name"), w[2]) for w in writes],
                         [("F1", "EQ1", False), ("F2", "EQ1", False), ("F3", None, False),
                          ("F13", "EQ1", False)])  # the oldest row ties
        self.assertEqual([f["attached_to_doctype"] for f in files],
                         ["Email Queue", "Email Queue", None] + ["Communication"] * 9 + ["Email Queue"])
        self.assertEqual(second, {"moved": [], "detached": [], "left": [("F6", "C4"), ("F9", "C5"), ("F10", "C5"),
                                                                       ("F11", "C6"), ("F12", "C7")]})
        self.assertIn("File F1 moved from Communication C1 to Email Queue EQ1", printed)
        self.assertIn("File F13 moved from Communication C1 to Email Queue EQ1", printed)
        self.assertIn("File F3 detached from Communication C2", printed)
        self.assertIn("File F6 left on Communication C4", printed)
        self.assertNotIn(".pdf", printed)  # File ids and records only, never a file name


class TestRegistration(unittest.TestCase):
    def test_hooks_register_every_slice_8d_entry_and_the_patch_runs_after_the_model_sync(self):
        hooks = {}
        tree = ast.parse((ENGINE_PKG / "hooks.py").read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                with contextlib.suppress(ValueError):
                    hooks[node.targets[0].id] = ast.literal_eval(node.value)
        self.assertIn("change_engine.outgoing_mail.drop_engine_header", hooks["make_email_body_message"])
        self.assertEqual(hooks["welcome_email"], "change_engine.outgoing_mail.welcome_email")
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
