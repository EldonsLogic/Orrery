"""Ports of the channel service (OPR-015). Everything external is injected; no provider calls live here."""
from __future__ import annotations

from typing import Protocol

from .models import Binding, Consent, Outbound, SendResult


class ChannelAdapter(Protocol):
    channel: str

    def send(self, message: Outbound) -> SendResult:
        """Raises on any failure. It must return or raise within a bounded time (placeholder 10 seconds): the claim
        and the caller wait on it, so a real adapter sets its own connect and read timeouts."""
        ...


class ConsentStore(Protocol):
    """Consent records, append-only: the audit row carries only `consent_id`, so the evidence of what the user agreed
    to rests on the row never changing. A grant or re-grant is a new row with a new id; revocation sets `revoked_at`
    only and never rewrites `text_version`, `language` or `granted_at`; no row is updated or deleted otherwise.
    `latest` returns the newest row for exactly that tenant, user, channel and purpose, or None."""

    def latest(self, tenant_id: str, user_id: str, channel: str, purpose: str) -> Consent | None: ...


class BindingStore(Protocol):
    def get(self, tenant_id: str, user_id: str, channel: str) -> Binding | None: ...


class TenantSettings(Protocol):
    def whatsapp_cleared(self, tenant_id: str) -> bool: ...  # counsel cleared the country and the tenant enabled it

    def push_enabled(self, tenant_id: str) -> bool: ...  # the tenant's own push switch; only literal True allows push


class BudgetStore(Protocol):
    """Per-tenant WhatsApp spend for the current budget period, shared and durable in production.

    `reserve` is atomic: it adds `units` and returns True only when spent + units stays within the tenant's budget;
    otherwise it changes nothing and returns False. `charge` adds units already spent (the actual cost above a
    reservation) without a limit check, because the message is already out."""

    def reserve(self, tenant_id: str, units: int) -> bool: ...

    def charge(self, tenant_id: str, units: int) -> None: ...

    def release(self, tenant_id: str, units: int) -> None: ...  # undo a reservation when nothing was sent


class ClaimStore(Protocol):
    """Idempotency ledger, shared and durable in production. `claim` is atomic: True only for the first claim of
    (tenant_id, event_id, user_id, channel), False for every later one. One event may notify several users. The
    service releases a claim only when it refused before
any send; once a send was attempted the claim is kept (at most once)."""

    def claim(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> bool: ...

    def release(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> None: ...


class AuditSink(Protocol):
    """Writes one audit event. It must raise on any failure; a return value of False is also treated as a failure.
    Any other return value means written. It must return or raise within a bounded time (placeholder 2 seconds):
    a row after a send is retried up to `audit_retries` times inside `notify`."""

    def __call__(self, event: dict) -> object: ...


class AuditAlert(Protocol):
    """Raised when an audit row written after a send attempt (`sent`, `adapter_failed`, `spend_record_failed`) could
    not be written after every retry. `event` is {"event": "channel.audit_lost", "reason": "audit_row_lost",
    "tries": n, "row": <the lost row>}; the row holds ids, codes and a content hash only, never the text or the
    address, so the receiver (on-call page, durable queue) can replay it into the audit store. It returns the literal
    True only once the row is durably handed over; any other return or an exception counts as a failure and the
    service then logs at CRITICAL level. It must not be the audit sink itself. Like the audit sink, it must return
    or raise within a bounded time (placeholder 2 seconds), because it runs after the send, inside `notify`."""

    def __call__(self, event: dict) -> object: ...
