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
    """The state answer (contracts/connector-payments.md section 3.1, in the same words). `open`: the payer can pay what is
    due now at `redirect_url` until `expires_at`, 24 hours from now at most. `pending`: a payment is being confirmed.
    `paid`: nothing is left to pay. `ended`: something is left to pay, and no money can come in any more on the checkout
    of this key. The last three fields come with `open` only."""

    tenant_id: str
    invoice_id: str
    state: str
    checkout_id: str | None = None
    redirect_url: str | None = None
    expires_at: datetime | None = None


class Payments(Protocol):
    def checkout(self, *, tenant_id: str, invoice_id: str, idempotency_key: str, timeout_s: float) -> Checkout:
        """The state of the invoice now and, while it is open, its hosted checkout. The rules are section 3.1 of
        contracts/connector-payments.md, in the same words.

        The same key gives the same checkout, also when asked twice at once. A new key ends the invoice's older checkouts
        first, one whose `expires_at` has passed included, and makes nothing before each end is confirmed. If an end
        cannot be confirmed: raise. While a payment on an older checkout is being confirmed the answer is `pending`, for
        a new key too. The service works out the amount itself and names the company and invoice it answers for. It keeps
        to `timeout_s`, because the caller cannot cut it off, and raises on any doubt.

        A key whose amount has changed, for example after a part payment (its first answer may never have reached us):
        end that checkout at the payment company, read it again, and answer `ended` only when it is certain that no money
        can come in on it any more. A payment on it that is not settled yet is `pending`. If the end cannot be confirmed:
        raise. `ended` is for good, and every later call with that key gets it again.

        What we do: at `ended`, and at nothing else before `expires_at`, the invoice gets a new key. After an error or a
        late answer the key stays, because its checkout may be payable, and at the second failure in a row an alert goes
        out, then at most one a day until the key has worked again. So an invoice can be stuck until a person ends the
        old checkout, and is not open for payment twice. Both hold only as long as `ended` and `expires_at` are true: we
        cannot check them. We only refuse, like any malformed answer, an `expires_at` more than 24 hours and 5 minutes
        away. A real service has to pass the cases of `AmountTests` (services/gateway/tests/
        test_web_061_adapter_postgres.py) before a real pay link goes out. Those drive a stand-in: the harness for a
        real service is still to be written, and no real service exists yet."""
        ...
