"""ERP-025 slice 8d: no outgoing mail names the engine (ADR-0016), and an Auto Repeat never mails a tax invoice.

Where the pinned engine (frappe 15.131.0, erpnext 15.129.2) puts its name into a mail, and what is done here:

- Header ``X-Frappe-Site: <site url>`` (``frappe/email/email_body.py`` line 353), on every mail: taken off by the
  ``make_email_body_message`` hook (lines 369-370) for new mail, and at send for a row queued before this code.
- Footer "Sent via ERPNext" with a link to the engine's site (erpnext ``hooks.py`` lines 536-543, added by
  ``email_body.get_footer`` lines 554-555 unless the default ``disable_standard_email_footer`` is 1): the
  setting and its default are switched on at install and at every migrate, and kept on when System Settings is
  saved. A row queued before carries the footer in its stored message; it is not rewritten.
- Read pixel ``/api/method/frappe.core.doctype.communication.email.mark_email_as_seen`` (``email_queue.py``
  line 377) and any other tracker URL (line 370): the two pixel marks are taken out of the message at send, so no
  tracker URL is ever put in. Lost: the "read by recipient" mark. The headless engine refuses that path anyway
  (route guard), so nothing that works today is lost.
- Unsubscribe link ``/api/method/frappe.email.queue.unsubscribe`` (``queue.py`` line 17): for mail about one
  document ("Leave this conversation" of the email account, and auto replies) the account setting is switched
  off and kept off, and at send the engine's link is left out of any row that is not mass mail. Newsletter and
  Email Campaign rows are refused at send (``mail_no_way_out``, with a notice): their unsubscribe paths
  (``/unsubscribe``, the engine's method) are refused by our route guard, so a reader could not leave the list
  (review of #1041, item 2). Email Digest (to the tenant's own users) keeps the engine's link, which the guard
  also refuses: open until the gateway serves a neutral route.
- "View this in your browser" link (System Settings ``attach_view_link``, ``templates/emails/print_link.html``):
  a key that opens the document's print without any rights. Switched off and kept off.
- An ``.html`` print attachment (Print Settings ``send_print_as_pdf`` off) carries the engine's asset paths: the
  setting is kept on, as the footer.
- Welcome mail "Welcome to ERPNext" without a default company (erpnext ``setup/utils.py`` lines 290-293, hook
  ``welcome_email``): our own hook, read last (``user.py`` line 424), names the company or the product.
- Login-code and two-factor mails name ``otp_issuer_name`` (``twofactor.py`` lines 257, 442), whose default is
  "Frappe Framework" (``system_settings.json`` line 372): set to the product name while it is empty or that
  default; a name a person set is kept.
- Not closed here: a site-config mail account (``mail_server``) is named "Frappe" unless ``email_sender_name`` is
  set (``email_account.py`` line 468); tenant provisioning must set it. No site of ours uses one today. And a
  print-view PDF made without the engine's stylesheet keeps the page's "Get PDF" link to
  ``/api/method/frappe.utils.print_format.download_pdf`` (``www/printview.html`` line 21; bench test_20, which
  serves an empty stylesheet). With the real one, ``.print-hide`` hides that bar: whether the link then leaves
  the PDF is UNVERIFIED.
- Message-Id (``email_body.py`` line 530) and Reply-To carry the site name and the account's address, never the
  engine's name.
"""

from __future__ import annotations

import re

import frappe

try:  # a moved Auto Repeat must never stop the mail queue, which loads this module (ADR-0147: other mail goes on)
    from frappe.automation.doctype.auto_repeat import auto_repeat as upstream_auto_repeat
except ImportError:  # then Auto Repeat itself fails to load (closed); bench test_01b pins its source
    upstream_auto_repeat = None

ENGINE_HEADER = "X-Frappe-Site"
PIXEL_MARKS = ("<!--email_open_check_text-->", "<!--email_open_check-->")  # text mark first: the other is its prefix
ENGINE_UNSUBSCRIBE = "/api/method/frappe.email.queue.unsubscribe"  # upstream queue.UNSUBSCRIBE_METHOD (bench-pinned)
MASS_MAIL = ("Newsletter", "Email Campaign", "Email Digest")  # their own unsubscribe text and a legal way out
NO_WAY_OUT = ("Newsletter", "Email Campaign")  # mail to people outside the tenant whose way out is not served
NO_WAY_OUT_CODE = "mail_no_way_out"
READY_PRINT_ANY = "mail_ready_print"
INVOICE_DOCTYPE = "Sales Invoice"
ENGINE_OTP_ISSUER = "Frappe Framework"  # upstream default of System Settings otp_issuer_name (bench-pinned)


def _product() -> str:
    from change_engine.hooks import app_publisher  # the product name the app already carries

    return app_publisher


def welcome_email() -> str:
    """``welcome_email`` hook: the welcome mail's subject and header name the company, else the product."""
    company = frappe.db.get_single_value("Global Defaults", "default_company")
    return frappe._("Welcome to {0}").format(company or _product())


def _engine_issuer(value) -> bool:
    return (value or "").strip() in ("", ENGINE_OTP_ISSUER)


def drop_engine_header(mail) -> None:
    """``make_email_body_message`` hook: runs after upstream has set every header of a new mail."""
    if ENGINE_HEADER in mail.msg_root:
        del mail.msg_root[ENGINE_HEADER]


def neutral_message(message: str | None) -> str | None:
    """A stored message without the engine's header (header block only) and without the pixel marks."""
    if not message:
        return message
    end = re.search(r"\r?\n\r?\n", message)
    head, body = (message[:end.start()], message[end.start():]) if end else (message, "")
    kept, dropping = [], False
    for line in head.splitlines(keepends=True):
        if dropping and line[:1] in (" ", "\t"):  # a folded line of the dropped header
            continue
        dropping = line.lower().startswith(ENGINE_HEADER.lower() + ":")
        if not dropping:
            kept.append(line)
    if kept and not head.endswith(("\n", "\r")):  # the dropped header was the last one
        kept[-1] = kept[-1].rstrip("\r\n")
    for mark in PIXEL_MARKS:
        body = body.replace(mark, "")
    return "".join(kept) + body


def neutral_row(row) -> None:
    """At send, in memory only (the row is not saved): the engine's header, every pixel and, unless the row is
    mass mail, the engine's unsubscribe link are left out."""
    row.message = neutral_message(getattr(row, "message", None))
    row.email_read_tracker_url = None
    if getattr(row, "add_unsubscribe_link", 0) and getattr(row, "reference_doctype", None) not in MASS_MAIL and \
            (getattr(row, "unsubscribe_method", None) or ENGINE_UNSUBSCRIBE) == ENGINE_UNSUBSCRIBE:
        row.add_unsubscribe_link = 0


def ready_prints(attachments) -> list[int]:
    """Positions of print attachments of any DocType that arrive as ready-made HTML."""
    return [i for i, att in enumerate(attachments or [])
            if isinstance(att, dict) and att.get("print_format_attachment") == 1 and att.get("html")]


def keep_settings_neutral(doc, method=None) -> None:
    """System Settings ``validate``: its ``on_update`` copies the footer switch into the default upstream reads."""
    doc.disable_standard_email_footer = 1
    doc.attach_view_link = 0
    if _engine_issuer(getattr(doc, "otp_issuer_name", None)):  # never a name a person set
        doc.otp_issuer_name = _product()


def keep_print_as_pdf(doc, method=None) -> None:
    """Print Settings ``validate``: a mailed print is a PDF, never the page with the engine's asset paths."""
    doc.send_print_as_pdf = 1


def keep_account_neutral(doc, method=None) -> None:
    """Email Account ``validate``: no "Leave this conversation" link and no read pixel."""
    doc.send_unsubscribe_message = 0
    doc.track_email_status = 0


def enforce_settings() -> None:
    """``after_install`` and ``after_migrate``: existing sites included. Writes the values only, so a migrate is
    never stopped by another check of a settings document."""
    frappe.db.set_single_value("System Settings", {"disable_standard_email_footer": 1, "attach_view_link": 0})
    frappe.db.set_default("disable_standard_email_footer", 1)
    frappe.db.set_single_value("Print Settings", "send_print_as_pdf", 1)
    if _engine_issuer(frappe.db.get_single_value("System Settings", "otp_issuer_name")):
        frappe.db.set_single_value("System Settings", "otp_issuer_name", _product())
    for name in frappe.get_all("Email Account", filters={"send_unsubscribe_message": 1}, pluck="name") + \
            frappe.get_all("Email Account", filters={"track_email_status": 1}, pluck="name"):
        frappe.db.set_value("Email Account", name, {"send_unsubscribe_message": 0, "track_email_status": 0},
                            update_modified=False)


def refuse_invoice_auto_repeat(auto_repeat, new_doc) -> bool:
    """True when the Auto Repeat's mail is refused: a tax invoice mailed with no person behind it (ADR-0147;
    the founders' answer: keep refusing; automatic mail is a later design with a named person). The new
    invoice stays made; nothing is rendered, stored or queued; the owner gets a notice. Never commits: the
    Auto Repeat's own run commits. Raises only a deadlock or a lock wait (``write_notice``): upstream
    ``create_documents`` then logs it, switches the Auto Repeat off and tells its owner, but still moves the
    schedule date on; after a deadlock the new invoice is rolled back too and must be made by hand."""
    if new_doc.doctype != INVOICE_DOCTYPE:
        return False
    from change_engine.queued_invoice_email import NO_PERSON, write_notice

    write_notice(auto_repeat, NO_PERSON, commit=False)
    return True


class NoInvoiceMailAutoRepeat(getattr(upstream_auto_repeat, "AutoRepeat", object)):
    """Auto Repeat (``frappe/automation/doctype/auto_repeat/auto_repeat.py`` lines 388-442) renders the new
    document as whoever runs the schedule (Administrator) and mails it as a ready file; for a tax invoice the
    mail is refused before anything is rendered. Other DocTypes keep upstream behaviour."""

    def send_notification(self, new_doc):
        if refuse_invoice_auto_repeat(self, new_doc):
            return None
        return super().send_notification(new_doc)
