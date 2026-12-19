"""The quote, payment-receipt and payment-reminder emails (ERP-017). Layouts only: input checks, escaping, branding,
pinning and the engine-name scan are those of ``branded_emails.py``.

Renders only; nothing sends these. Each value is passed in as the document states it, and nothing
is computed. A quote is not an invoice or a tax document, and its copy says so. A receipt states
only what the posted payment says: it names no invoice and claims nothing about what is still owed.
The renderer cannot see the document, so a caller must pass an issued quotation, or a submitted and
not cancelled incoming payment. A reminder states the open amount it is given: it does not work it
out or say how late it is, and nothing open is refused. Its caller must pass the posted ledger's
open amount of a submitted, not cancelled invoice, never the invoice total.
"""

from __future__ import annotations

from typing import Any, Mapping

from .branded_emails import (AMOUNT, CURRENCY, DATE, NAME, NUMBER, SLOTS, Layout, RenderedEmail,
                             pin, render_pinned)

QUOTE = pin(Layout(
    "etp_quote", 1,
    {"customer_name": NAME, "quote_number": NUMBER, "issue_date": DATE, "valid_until": DATE,
     "amount": AMOUNT, "currency": CURRENCY},
    rows=("quote_number", "issue_date", "valid_until", "amount"),
    dates=("issue_date", "valid_until"), notes=("not_tax_document",)))

PAYMENT_RECEIPT = pin(Layout(
    "etp_payment_receipt", 1,
    {"customer_name": NAME, "receipt_number": NUMBER, "payment_date": DATE, "amount": AMOUNT,
     "currency": CURRENCY},
    rows=("receipt_number", "payment_date", "amount"), dates=("payment_date",),
    positive_amount=True))

# The invoice notice's slots and rows; ``amount`` is what is still open.
PAYMENT_REMINDER = pin(Layout(
    "etp_payment_reminder", 1, SLOTS,
    rows=("invoice_number", "issue_date", "due_date", "amount"), dates=("issue_date", "due_date"),
    notes=("already_paid", "not_tax_document"), positive_amount=True))


def render_quote_email(
    *, language: str, params: Mapping[str, Any], branding: Any
) -> RenderedEmail:
    """Render the quotation email in ``language`` ('ar' or 'en'); raises instead of degrading."""
    return render_pinned(QUOTE, language=language, params=params, branding=branding)


def render_payment_receipt_email(
    *, language: str, params: Mapping[str, Any], branding: Any
) -> RenderedEmail:
    """Render the payment-receipt email in ``language``; raises instead of degrading."""
    return render_pinned(PAYMENT_RECEIPT, language=language, params=params, branding=branding)


def render_payment_reminder_email(
    *, language: str, params: Mapping[str, Any], branding: Any
) -> RenderedEmail:
    """Render the payment-reminder email in ``language``; raises instead of degrading."""
    return render_pinned(PAYMENT_REMINDER, language=language, params=params, branding=branding)
