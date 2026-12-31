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
    """`open`: the payer can pay what is due now at `redirect_url` until `expires_at`. `pending`: a payment is being
    confirmed. `paid`: nothing is left to pay. `ended`: something is left to pay, and nobody can pay it with the checkout
    of this key any more. The last three fields come with `open` only."""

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
        older checkout first, and if that end is not confirmed it raises. It works out the amount itself and names the
        company and invoice it answers for. It keeps to `timeout_s` and raises on any doubt.

        A key whose checkout no longer fits (`idempotency_conflict`, for example after a part payment; its first answer
        may never have reached us): end that checkout at the payment company, read it again, and answer `ended` only
        when it is certain that no money can come in on it. A payment on it that is not settled yet is `pending`. If the
        end cannot be confirmed: raise. `ended` is for good, and every later call with that key gets it again.

        What we do: at `ended`, and at nothing else before `expires_at`, the invoice gets a new key. After an error or a
        late answer the key stays, because its checkout may be payable, and at the second failure in a row an alert goes
        out, once until the key has worked again. So an invoice can be stuck until a person ends the old checkout, and is
        not open for payment twice. Both hold only as long as `ended` is true: we cannot check it, and no payments
        service exists yet."""
        ...
