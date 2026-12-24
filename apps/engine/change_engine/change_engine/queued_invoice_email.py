"""ERP-025 slice 8b: a queued email never carries a tax invoice, or a private file inside one, its sender may not open.

Upstream (frappe v15.131.0, frappe/email/doctype/email_queue/email_queue.py) keeps a print attachment as
parameters when the mail is queued (``QueueBuilder.get_attachments``, lines 789-801) and makes it only when
the mail is sent (``SendMailContext.attachments``, lines 448-475, ``frappe.attach_print``). The mail job runs
as Administrator, so the slice 8a checks in ``bilingual_tax_invoice`` passed there, and the PDF step
(``frappe/utils/pdf.py``, ``get_pdf``) inlined every private image Administrator may open (lines 334-356)
and gave wkhtmltopdf the session cookie of a request (lines 254-268).

This class (registered from hooks.py, ``override_doctype_class``; upstream code is not edited) covers every
queue row that carries a Sales Invoice print attachment, whatever its print format:

- When sent, the whole attachment, PDF step included, is made by the engine's own ``frappe.attach_print``
  as the user who queued the mail (the row's ``owner``): the slice 8a checks, the private images inlined
  and the cookie wkhtmltopdf gets are the sender's, never the job's. ``send`` mirrors upstream lines
  183-212 with a mail context whose ``attachments`` does this; the bench test pins upstream's source.
  The sender must read the invoice itself for every format; the 8a card and field checks run in our
  template only.
- A print attachment that arrives with ready-made HTML (``communication.email.make(print_html=...)``,
  ``mixins.py`` lines 206-219) is refused, never cleaned: the engine's own mail form never sends one
  (``communication.js`` lines 708-716 pass null), and HTML made by a caller cannot be trusted to hold
  only what the sender may see.
- The sender must exist and be enabled. Administrator, Guest or no user is no person: refused (ADR-0147).
- A refusal sends nothing: the row ends as ``Error`` with the refusal code, it is not retried, and a
  Notification Log tells the owner (enabled System Managers when the owner is no active person), code
  and catalogue text only. Any other error, a lost database connection or a time limit included,
  behaves as upstream (retry, then ``Error``).
- When stored copies are on (``store_attached_pdf_document``), the invoice copy is kept on the queue row
  (upstream's own place when a mail has no email record), never on the email record: whoever may read
  that record (its sender, Inbox Users and System Managers who read the invoice) may open its files.
- When queued, a person sending from a request is checked at once, so the refusal reaches them. A row
  made by a background job or an automated message (a notification) is refused at send instead. The
  check renders the print's HTML with ``frappe.www.printview.get_html_and_style``: the same template as
  the print view, but no access log line and no commit, so queueing never saves the caller's work (M1).
- While the upstream code this class mirrors has changed (``upstream_gaps``), every invoice mail is
  refused (``invoice_mail_engine_changed``) before the mail context opens; other mail goes on (L3).

Slice 8d (``outgoing_mail``): every row is sent without the engine's name; a ready-made print of any DocType
is refused (``mail_ready_print``); an Auto Repeat never mails a tax invoice; stored copies made before this class
are moved by the patch ``erp_025_move_stored_invoice_copies``. Still open: other DocTypes' prints made from
parameters keep upstream behaviour (made as the job), and so do ready files a caller renders itself (``fid``).
"""

from __future__ import annotations

import contextlib
import json
import os
from functools import cached_property

import frappe
from frappe.email.doctype.email_queue import email_queue as upstream

INVOICE_DOCTYPE = "Sales Invoice"
NO_PERSON = "invoice_mail_no_sender"
SENDER_INACTIVE = "invoice_mail_sender_not_active"
FORMAT_NOT_SUPPORTED = "invoice_mail_format_not_supported"
READY_PRINT = "invoice_mail_ready_print"
ENGINE_CHANGED = "invoice_mail_engine_changed"
CANNOT_READ = "invoice_mail_sender_cannot_read"  # notice text for the slice 8a codes
REVIEW_EXEMPT_ENVS = ("dev", "test")  # as print_formats.document_labels (ADR-0033)
# What send() and the mail context use of upstream; checked once at import (L4).
_UPSTREAM_NEEDS = {"SendMailContext": ("attachments", "fetch_smtp_server", "build_message",
                                       "update_recipient_status_to_sent", "__enter__", "__exit__"),
                   "EmailQueue": ("attachments_list", "can_send_now", "update_status", "send")}


class SenderMailRefused(ValueError):
    """The queued invoice mail cannot be sent with its sender's rights; ``code`` is stable."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code


def upstream_gaps() -> list[str]:
    gaps = [f"{cls}.{name}" for cls, names in _UPSTREAM_NEEDS.items() for name in names
            if not hasattr(getattr(upstream, cls, None), name)]
    return gaps + [name for name in ("get_hook_method",) if not callable(getattr(upstream, name, None))]


def _in_test() -> bool:
    return bool(getattr(frappe.local, "flags", None) and frappe.local.flags.in_test) or \
        os.environ.get("CHANGE_ENGINE_ENV", "").strip().lower() in REVIEW_EXEMPT_ENVS


if upstream_gaps():  # loud in tests; in production a log line and invoice mail refused (check_upstream)
    if _in_test():
        raise RuntimeError(f"ERP-025: upstream Email Queue changed: {upstream_gaps()}")
    frappe.logger("change_engine").error("ERP-025: upstream Email Queue changed: %s", upstream_gaps())


def refusal_in(exc):
    """The refusal behind ``exc``, if any. The engine's print view re-raises an error from the print
    template as its own print error (frappe/utils/pdf.py, ``pdf_body_html``, lines 68-82), so the
    refusal is found along the chain of causes."""
    from change_engine.print_formats.bilingual_tax_invoice import InvoiceReadRefused

    seen = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, (InvoiceReadRefused, SenderMailRefused)):
            return exc
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return None


def invoice_prints(attachments) -> list[int]:
    """Positions of the Sales Invoice print attachments, ready-made HTML ones included."""
    return [i for i, att in enumerate(attachments or [])
            if isinstance(att, dict) and att.get("print_format_attachment") == 1
            and att.get("doctype") == INVOICE_DOCTYPE]


def check_upstream() -> None:
    """Refuse invoice mail while upstream's send code no longer fits this class (review L3)."""
    if upstream_gaps():
        raise SenderMailRefused(ENGINE_CHANGED, "the mail queue changed and must be checked first")


def short_fault_in(exc):
    """A lost or busy database or a time limit along the chain of causes (see ``refusal_in``), if any."""
    from change_engine.print_formats.bilingual_tax_invoice import _transient

    seen = set()
    while exc is not None and id(exc) not in seen:
        if _transient(frappe, exc):
            return exc
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return None


def _deadlock_or_lock_wait(exc) -> bool:
    """Only these two along the chain of causes (review of #1041, L4); any other error is logged as before."""
    kinds = tuple(k for k in (getattr(frappe, "QueryDeadlockError", None), getattr(frappe, "QueryTimeoutError", None))
                  if isinstance(k, type))
    seen = set()
    while exc is not None and id(exc) not in seen:
        if kinds and isinstance(exc, kinds):
            return True
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return False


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
    frappe.set_user(user)  # also sets the session id to the user's name: no live cookie for wkhtmltopdf
    try:
        yield
    finally:
        frappe.set_user(previous)
        session.sid, session.data, frappe.local.form_dict = saved


@contextlib.contextmanager
def print_state_kept():
    """Language, both template environments and the print-rights flag are put back on every way out:
    ``print_language`` and ``attach_print`` restore them only when nothing raised."""
    local = frappe.local
    saved = (local.lang, getattr(local, "jenv_restricted", None), getattr(local, "jenv_unrestricted", None),
             local.flags.ignore_print_permissions)
    try:
        yield
    finally:
        (local.lang, local.jenv_restricted, local.jenv_unrestricted,
         local.flags.ignore_print_permissions) = saved


def print_format_of(att: dict) -> str:
    """The format the print view renders: the attachment's, else the invoice's default, else Standard
    (``printview.get_print_format_doc``), never one taken from the caller's request."""
    meta = frappe.get_meta(INVOICE_DOCTYPE)
    return att.get("print_format") or getattr(meta, "default_print_format", None) or "Standard"


def _check_attachment(att: dict) -> None:
    """Refuse ready-made HTML and formats ``attach_print`` renders another way; then the sender must
    read the invoice itself (missing or unreadable: refused)."""
    from change_engine.print_formats.bilingual_tax_invoice import _load_doc_safe

    if att.get("html"):
        raise SenderMailRefused(READY_PRINT, "a ready-made print cannot be mailed")
    print_format = print_format_of(att)
    if print_format != "Standard":
        builder, generator = frappe.get_cached_value(
            "Print Format", print_format, ["print_format_builder_beta", "pdf_generator"]) or (0, None)
        if builder or (generator or "wkhtmltopdf") != "wkhtmltopdf":
            raise SenderMailRefused(FORMAT_NOT_SUPPORTED, "this print format cannot be mailed from the queue")
    _load_doc_safe(frappe, frappe.session.user, INVOICE_DOCTYPE, att.get("name"))


def render_as(user, attachments, positions, *, make=True) -> dict[int, dict]:
    """Each covered attachment made by ``frappe.attach_print`` with ``user``'s rights; a refusal raises.

    ``make=False`` (when queued) checks only: the print's HTML is made, so our template's checks run,
    but no PDF, no access log line and no commit (``get_html_and_style``; ``frappe.get_print`` goes
    through the print view page, which logs the print and commits outside test mode).
    """
    check_upstream()
    from frappe.www.printview import get_html_and_style

    check_sender(user)
    made = {}
    with print_state_kept(), acting_as(user):
        for i in positions:
            att = {k: v for k, v in attachments[i].items() if k != "print_format_attachment"}
            _check_attachment(att)
            if make:
                made[i] = frappe.attach_print(**att)
            else:
                frappe.local.flags.ignore_print_permissions = True  # as attach_print: emailing needs no print right
                page = get_html_and_style(INVOICE_DOCTYPE, att["name"], print_format=print_format_of(att),
                                          no_letterhead=False)  # get_print's letterhead: as the print view
                if not page.get("html"):  # a missing template gives None there: refused, never passed
                    raise SenderMailRefused(FORMAT_NOT_SUPPORTED, "this print format cannot be mailed from the queue")
    return made


def _notice_text(code: str) -> str:
    """Catalogue text for the owner's notice: English and Arabic, English only where the Arabic is not
    reviewed and the engine is not in dev or test (ADR-0033); the code always."""
    from change_engine.i18n import document_label_catalogue as catalogue

    labels = catalogue.labels("documents")
    key = code if code in labels else CANNOT_READ
    ar, en = labels[key]
    if key in catalogue.unreviewed("documents") and \
            os.environ.get("CHANGE_ENGINE_ENV", "").strip().lower() not in REVIEW_EXEMPT_ENVS:
        return f"{en} ({code})"
    return f"{en}\n{ar} ({code})"


def _mailing_notified(row, code: str) -> bool:
    """A notice was already written for a row of this mailing refused with this code. Not "another row was
    refused": two jobs refusing one reader each at the same moment would each see the other's row and write none
    (review of #1041, Eldon's Low 2). Two notices at the same moment are possible instead, and accepted."""
    return bool(frappe.db.sql(
        "select 1 from `tabNotification Log` n join `tabEmail Queue` q on q.name = n.document_name"
        " where n.document_type = 'Email Queue' and q.reference_doctype = %s and q.reference_name = %s"
        " and q.error = %s limit 1", (row.reference_doctype, row.reference_name, code)))


def notify_refusal(row, code: str) -> None:
    """A notice for the row's owner after the refusal is committed (see ``write_notice``)."""
    write_notice(row, code, commit=True)


def write_notice(row, code: str, *, commit: bool) -> None:
    """A Notification Log for the row's owner, or for every enabled System Manager when the owner is no
    active person. Never undoes the refusal: it runs under its own savepoint, and commits only when asked (an
    Auto Repeat's run commits itself). Never raises, except, with ``commit=False``, a deadlock or a lock wait:
    the Auto Repeat's run then fails loudly (upstream logs it, switches the repeat off and tells its owner)
    instead of losing a rolled-back invoice without a word (review of #1041, L4)."""
    try:
        try:
            check_sender(row.owner)
            users = [row.owner]
        except SenderMailRefused:
            from frappe.utils.user import get_system_managers

            users = get_system_managers(only_name=True) or ["Administrator"]  # someone must hear of it
        frappe.db.savepoint("erp025_refusal_notice")
        try:
            subject = _notice_text(code)
            for user in users:
                frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert",
                                "subject": subject, "document_type": row.doctype,
                                "document_name": row.name}).insert(ignore_permissions=True)
        except Exception:
            with contextlib.suppress(Exception):  # after a deadlock the savepoint is gone: keep the first error
                frappe.db.rollback(save_point="erp025_refusal_notice")
            raise
        if commit:
            frappe.db.commit()
    except Exception as exc:
        if not commit and _deadlock_or_lock_wait(exc):
            raise
        frappe.logger("change_engine").error("ERP-025: refusal notice not written for %s", row.name, exc_info=True)


class SenderRightsMailContext(getattr(upstream, "SendMailContext", object)):  # never a failed import of the queue
    @cached_property
    def attachments(self) -> list[dict]:
        row = self.queue_doc
        items = json.loads(row.attachments) if row.attachments else []
        made = render_as(row.owner, items, invoice_prints(items))  # first, before any recipient
        row._leave_out_invoice_prints = True
        try:
            others = upstream.SendMailContext.attachments.func(self)  # upstream, for every other attachment
        finally:
            row._leave_out_invoice_prints = False
        for item in made.values():
            self._store_invoice_copy(item["fname"], item["fcontent"])
        return others + list(made.values())

    def _store_invoice_copy(self, file_name, content):
        """Upstream ``_store_file`` (lines 477-499), kept on the queue row: read by System Managers, and by
        the File's owner (the sender, for a mail sent at once), never through the email record."""
        if not frappe.get_system_settings("store_attached_pdf_document"):
            return
        row = self.queue_doc
        data = frappe._dict(file_name=file_name, is_private=1, attached_to_doctype=row.doctype,
                            attached_to_name=row.name)
        if frappe.db.exists("File", data):
            return
        file = frappe.new_doc("File", **data)
        file.content = content
        file.insert(ignore_permissions=True)


class SenderRightsEmailQueue(upstream.EmailQueue):
    _leave_out_invoice_prints = False

    def _items(self) -> list:
        return json.loads(self.attachments) if self.attachments else []

    @property
    def attachments_list(self):
        """What upstream's mail context reads (its only reader). Our own mail context leaves the invoice prints
        out first; any other path that reaches it with an invoice print (a renamed or a new upstream send
        method) is refused, whether or not the checked names are still there (review of #1025, Low)."""
        items = self._items()
        if not self._leave_out_invoice_prints:
            if invoice_prints(items):
                raise SenderMailRefused(ENGINE_CHANGED, "the mail queue reached an invoice print by another path")
            return items
        made_by_us = set(invoice_prints(items))
        return [att for i, att in enumerate(items) if i not in made_by_us]

    def before_insert(self):
        parent = getattr(super(), "before_insert", None)
        if parent:
            parent()
        from change_engine.outgoing_mail import ready_prints

        positions = invoice_prints(self._items())
        if getattr(frappe.local, "job", None) or _automated(self.communication):
            return
        if ready_prints(self._items()):  # any DocType: the caller's HTML is never mailed (slice 8d, open path 2)
            raise SenderMailRefused(_ready_print_code(self._items()), "a ready-made print cannot be mailed")
        if not positions:
            return
        log = getattr(frappe.local, "message_log", None)
        queued = len(log) if isinstance(log, list) else 0
        try:
            render_as(frappe.session.user, self._items(), positions, make=False)
        except Exception as exc:  # the refusal or short fault itself reaches the sender, not the print error
            cause = refusal_in(exc) or short_fault_in(exc)  # whose text could carry database words (N3)
            if cause is None:
                raise
            if isinstance(log, list):
                del log[queued:]
            raise cause from None

    def send(self, smtp_server_instance=None, force_send=False):
        from change_engine import outgoing_mail

        outgoing_mail.neutral_row(self)  # every mail: no engine header, pixel or one-document unsubscribe link
        code = outgoing_mail.NO_WAY_OUT_CODE if getattr(self, "reference_doctype", None) in outgoing_mail.NO_WAY_OUT else \
            _ready_print_code(self._items()) if outgoing_mail.ready_prints(self._items()) else None
        if code:  # first, every row (ADR-0147 decision 8; review of #1041, item 2): never sent
            if self.can_send_now() or force_send:
                self.update_status(status="Error", error=code, commit=True)
                if code != outgoing_mail.NO_WAY_OUT_CODE or not _mailing_notified(self, code):
                    notify_refusal(self, code)  # one notice per mailing, not per reader
            return
        if not invoice_prints(self._items()):
            return super().send(smtp_server_instance=smtp_server_instance, force_send=force_send)
        if not self.can_send_now() and not force_send:
            return
        try:
            check_upstream()  # before the mail context: a renamed upstream method would skip render_as
            self._send_with_sender_rights(smtp_server_instance)
        except Exception as exc:
            refused = refusal_in(exc)
            if refused is None:
                raise
            # Final: the attachment is made before this send's first recipient, so it reaches no one more
            # (a "Partially Sent" row keeps the recipients an earlier send reached); a retry would only
            # refuse again. The code names no record.
            self.update_status(status="Error", error=refused.code, commit=True)
            notify_refusal(self, refused.code)

    def _send_with_sender_rights(self, smtp_server_instance):
        """Upstream ``EmailQueue.send`` (lines 188-212) with ``SenderRightsMailContext``."""
        with SenderRightsMailContext(self, smtp_server_instance) as ctx:
            ctx.fetch_smtp_server()
            message = None
            for recipient in self.recipients:
                if recipient.is_mail_sent():
                    continue
                message = ctx.build_message(recipient.recipient)
                if method := upstream.get_hook_method("override_email_send"):
                    method(self, self.sender, recipient.recipient, message)
                elif not frappe.flags.in_test or frappe.flags.testing_email:
                    ctx.smtp_server.session.sendmail(from_addr=self.sender, to_addrs=recipient.recipient,
                                                     msg=message.decode("utf-8").encode())
                ctx.update_recipient_status_to_sent(recipient)
            if frappe.flags.in_test and not frappe.flags.testing_email:
                frappe.flags.sent_mail = message
                return
            if ctx.email_account_doc.append_emails_to_sent_folder:
                ctx.email_account_doc.append_email_to_sent_folder(message)


def _ready_print_code(items) -> str:
    """The invoice's code when a ready-made print is the invoice itself, else the code of any DocType."""
    from change_engine.outgoing_mail import READY_PRINT_ANY, ready_prints

    return READY_PRINT if set(ready_prints(items)) & set(invoice_prints(items)) else READY_PRINT_ANY


def _automated(communication) -> bool:
    return bool(communication) and frappe.db.get_value(
        "Communication", communication, "communication_type") == "Automated Message"
