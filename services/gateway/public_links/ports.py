"""What the public links need from other services. Only the payments service is asked during a call.

Contacts, documents and storefronts are not asked: the company side writes them into the store ahead of time
(`publish_document`, `set_storefront`), and whoever sends mail asks the store (`opted_out_at`). So an acceptance or an
opt-out is one transaction, with nothing outside it that can be down or answer for another company.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class Checkout:
    """`open`: the payer can pay at `redirect_url` until `expires_at`. `pending`: a payment is being confirmed.
    `paid`: nothing is left to pay. The last three fields come with `open` only."""

    tenant_id: str
    invoice_id: str
    state: str
    checkout_id: str | None = None
    redirect_url: str | None = None
    expires_at: datetime | None = None


class Payments(Protocol):
    def checkout(self, *, tenant_id: str, invoice_id: str, idempotency_key: str, timeout_s: float) -> Checkout:
        """The state of the invoice now and, while it is open, its hosted checkout (contracts/connector-payments.md
        section 3). The same key gives the same checkout, also when asked twice at once; a new key ends the invoice's
        older checkout first. It works out the amount itself and names the company and invoice it answers for. It keeps
        to `timeout_s` and raises on any doubt."""
        ...
