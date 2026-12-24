"""ERP-025 slice 8b: a queued email never carries a tax invoice its sender may not read.

Upstream (frappe v15.131.0, frappe/email/doctype/email_queue/email_queue.py) keeps a print attachment
as parameters when the mail is queued (``QueueBuilder.get_attachments``, lines 789-801) and renders it
only when it is sent (``SendMailContext.attachments``, lines 448-475, ``frappe.attach_print``). The mail
job runs as Administrator, so the slice 8a checks in ``bilingual_tax_invoice`` passed there: a user
who may email an invoice but not read its customer card still sent the full print.

This class (registered from hooks.py, ``override_doctype_class``; upstream code is not edited) covers
every queue row that carries a Sales Invoice print attachment, whatever its print format (the sender
must read the invoice itself for every format; the slice 8a card and field checks run in our template):

- When sent (``send``), the print's HTML is made with the rights of the user who queued the mail (the
  row's ``owner``), never the job's user, and handed to the engine's own attachment code as ``html``;
  the engine then makes the PDF from it exactly as before, so a permitted sender's attachment is
  unchanged. Every send path resolves this class: the scheduled flush, an immediate send, bulk
  (``send_emails``) and a retry.
- The sender must still exist and be enabled. A row queued by Administrator, Guest or no user has no
  person behind it: no recorded rule lets such a row carry a customer document, so it is refused.
- A refusal (``SenderMailRefused`` or the slice 8a ``InvoiceReadRefused``, which the engine's print
  view wraps in its own print error) sends nothing: the row ends
  as ``Error`` with the refusal code in its error field, its email record shows the delivery status
  ``Error``, and it is not retried. Any other error behaves as upstream (retry, then ``Error``).
- When queued (``before_insert``), a person sending from a request is checked at once, so the
  refusal reaches them and nothing is stored. A row made by a background job or by an automated
  message (a notification) is not refused there: that would undo the user's own save. Its send refuses.

Rows that carry no Sales Invoice print attachment, and attachments already rendered when they were
queued (``html``), are unchanged. A print format the engine renders through another path (a beta
builder format, or a PDF generator other than wkhtmltopdf) cannot be rendered this way and is refused.
"""

from __future__ import annotations

import contextlib
import json

import frappe
from frappe.email.doctype.email_queue.email_queue import EmailQueue

from change_engine.print_formats.bilingual_tax_invoice import InvoiceReadRefused, _load_doc_safe

INVOICE_DOCTYPE = "Sales Invoice"
NO_PERSON = "invoice_mail_no_sender"
SENDER_INACTIVE = "invoice_mail_sender_not_active"
FORMAT_NOT_SUPPORTED = "invoice_mail_format_not_supported"


class SenderMailRefused(ValueError):
    """The queued invoice mail cannot be sent with its sender's rights; ``code`` is stable."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code


_REFUSED = (InvoiceReadRefused, SenderMailRefused)


def refusal_in(exc):
    """The refusal behind ``exc``, if any. The engine's print view re-raises an error from the print
    template as its own print error (frappe/utils/pdf.py, ``pdf_body_html``, lines 68-82), so the
    refusal is found along the chain of causes."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, _REFUSED):
            return exc
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return None


def invoice_prints(attachments) -> list[int]:
    """Positions of the Sales Invoice print attachments the engine would render when sending."""
    return [i for i, att in enumerate(attachments or [])
            if isinstance(att, dict) and att.get("print_format_attachment") == 1
            and att.get("doctype") == INVOICE_DOCTYPE and not att.get("html")]


def check_sender(user) -> None:
    """Refuse a sender who is no person (Administrator, Guest, none) or no longer an enabled user."""
    if user == "Administrator":
        raise SenderMailRefused(NO_PERSON, "the mail has no person behind it")
    if not isinstance(user, str) or user in ("", "Guest"):
        raise SenderMailRefused(SENDER_INACTIVE, "the mail has no sender")
    if not frappe.db.get_value("User", user, "enabled"):  # missing or disabled
        raise SenderMailRefused(SENDER_INACTIVE, "the sender is no longer an active user")


@contextlib.contextmanager
def acting_as(user: str):
    """Run as ``user`` and put the caller's session back afterwards (``set_user`` clears it)."""
    session = frappe.local.session
    previous = session.user
    if user == previous:
        yield
        return
    saved = (session.sid, session.data, frappe.local.form_dict)
    frappe.set_user(user)
    try:
        yield
    finally:
        frappe.set_user(previous)
        session.sid, session.data, frappe.local.form_dict = saved


def _check_format(print_format) -> None:
    """Only formats ``attach_print`` renders through ``get_print`` and wkhtmltopdf take given HTML unchanged."""
    if not print_format or print_format == "Standard":
        return
    builder, generator = frappe.get_cached_value(
        "Print Format", print_format, ["print_format_builder_beta", "pdf_generator"]) or (0, None)
    if builder or (generator or "wkhtmltopdf") != "wkhtmltopdf":
        raise SenderMailRefused(FORMAT_NOT_SUPPORTED, "this print format cannot be mailed from the queue")


def print_html(att: dict):
    """The attachment's print as the current user may read it, in the form ``attach_print(html=...)`` uses.

    Mirrors ``frappe.attach_print`` (frappe/__init__.py, lines 2158-2218): the same letterhead, language
    and print view. A PDF is then made from this HTML by the engine; an HTML attachment is the scrubbed
    bytes ``attach_print`` would have produced.
    """
    from frappe.translate import print_language
    from frappe.utils import cint, scrub_urls

    print_format = att.get("print_format")
    _check_format(print_format)
    print_letterhead = att.get("print_letterhead", True)
    letterhead = att.get("letterhead")
    if print_letterhead and not letterhead:
        doc = frappe.get_doc(att["doctype"], att["name"])
        letterhead = doc.get("letter_head") or frappe.get_cached_value("Letter Head", {"is_default": 1}, "name")
    flags = frappe.local.flags
    ignored = flags.ignore_print_permissions
    flags.ignore_print_permissions = True  # as attach_print: emailing needs no print right
    try:
        with print_language(att.get("lang") or frappe.local.lang):
            html = frappe.get_print(att["doctype"], att["name"], print_format=print_format,
                                    style=att.get("style"), no_letterhead=not print_letterhead,
                                    letterhead=letterhead, password=att.get("password"))
    finally:
        flags.ignore_print_permissions = ignored
    if cint(frappe.db.get_single_value("Print Settings", "send_print_as_pdf")):
        return html
    return scrub_urls(html).encode("utf-8")


def render_as(user, attachments, positions) -> dict[int, object]:
    """Each covered attachment's print made with ``user``'s rights; a refusal raises.

    The user must read the invoice itself whatever the print format: only our template runs the slice 8a
    checks, and the engine's print view skips its own when, as for any mail, print rights are ignored.
    """
    check_sender(user)
    with acting_as(user):
        for i in positions:
            _load_doc_safe(frappe, user, INVOICE_DOCTYPE, attachments[i]["name"])  # missing or unreadable: refused
        return {i: print_html(attachments[i]) for i in positions}


def _automated(communication) -> bool:
    return bool(communication) and frappe.db.get_value(
        "Communication", communication, "communication_type") == "Automated Message"


class SenderRightsEmailQueue(EmailQueue):
    _sender_render = False

    @property
    def attachments_list(self):
        items = json.loads(self.attachments) if self.attachments else []
        if not self._sender_render:
            return items
        # Read only inside send(), after the engine marked the row as sending: a refusal or an error
        # raised here goes through the engine's own handling of a failed send.
        for i, html in render_as(self.owner, items, invoice_prints(items)).items():
            items[i] = {**items[i], "html": html}
        return items

    def before_insert(self):
        parent = getattr(super(), "before_insert", None)
        if parent:
            parent()
        positions = invoice_prints(self.attachments_list)
        if not positions or getattr(frappe.local, "job", None) or _automated(self.communication):
            return
        try:
            render_as(frappe.session.user, self.attachments_list, positions)
        except Exception as exc:  # the refusal itself reaches the sender, not the engine's wrapper
            refused = refusal_in(exc)
            if refused is None:
                raise
            raise refused from None

    def send(self, smtp_server_instance=None, force_send=False):
        if not invoice_prints(json.loads(self.attachments) if self.attachments else []):
            return super().send(smtp_server_instance=smtp_server_instance, force_send=force_send)
        self._sender_render = True
        try:
            return super().send(smtp_server_instance=smtp_server_instance, force_send=force_send)
        except Exception as exc:
            refused = refusal_in(exc)
            if refused is None:
                raise
            # Final: the attachment is made before this send's first recipient, so it reaches no one more
            # (a "Partially Sent" row keeps the recipients an earlier send reached); a retry would only
            # refuse again. The code names no record.
            self.update_status(status="Error", error=refused.code, commit=True)
        finally:
            self._sender_render = False
