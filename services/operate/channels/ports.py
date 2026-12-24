"""Ports of the channel service (OPR-015). Everything external is injected; no provider calls live here.

Every port call must return or raise within a bounded wall time (placeholder 2 seconds; an adapter has its own limit,
below). The service does not enforce it: a store that hangs blocks `notify`, before the claim with nothing sent, and from
the claim on it also holds a place in flight (`service.MAX_SENDS_IN_FLIGHT`).

A late answer is recorded from the send thread: `BudgetStore.charge`, the clock, `AuditSink`, `AuditAlert` and
`ChannelAdapter.send` must be safe to call from several threads. That thread does not carry the caller's `ContextVar`s,
so none of them may read one (owed by the real stores)."""
from __future__ import annotations

from collections.abc import Collection
from typing import Protocol

from .models import Binding, Consent, Outbound, SendResult


class ChannelAdapter(Protocol):
    """`follows_redirects` must be the literal False, else the service refuses the adapter: a redirect would leave the
    checked host, so a 3xx answer is a failure. It is a declaration; each real adapter proves it with a test against a
    redirecting server. An adapter connects to exactly the host in `message.address`, over verified TLS. The service
    checks names, not what they resolve to: the first real adapter also refuses loopback, private and link-local
    addresses (owed, ADR-0143). HTTP libraries
    have timeout errors of their own that are no `TimeoutError`; each real adapter proves with a test that every one of
    them, and a connection lost after the request went out, is raised as `TimeoutError`. Any other error means that the
    message is not out."""
    channel: str
    follows_redirects: bool

    def send(self, message: Outbound) -> SendResult:
        """Raises on any failure, and TimeoutError when the provider's answer did not come in time (the message may be
        out). The service runs it on its own thread and stops waiting after `SendGuards.send_seconds`; a real adapter
        sets shorter connect and read timeouts, so that thread ends too. It sends once: no retry of its own."""
        ...


class SendGuards(Protocol):
    """Platform-wide guard settings from stored, reviewed configuration, read for every send. No tenant, user or
    notification value is passed in or can change the answer. A missing, faulty or malformed answer refuses. Both must
    return or raise within a bounded time (placeholder 2 seconds)."""

    def push_hosts(self) -> Collection[str]:
        """Exact lower-case host names: no wildcard, port, IP or punycode. Two entries stand for all subdomains (and not
        for the bare domain) and are written with a leading dot: `.notify.windows.com` and `.push.apple.com`."""
        ...

    def send_seconds(self, channel: str) -> float: ...  # `service.MIN_SEND_SECONDS` to `service.MAX_SEND_SECONDS`


class ConsentStore(Protocol):
    """Consent records, append-only: the audit row carries only `consent_id`, so the evidence of what the user agreed
    to rests on the row never changing. A grant or re-grant is a new row with a new id; revocation sets `revoked_at`
    only and never rewrites `text_version`, `language` or `granted_at`; no row is updated or deleted otherwise.
    `latest` returns the newest row for exactly that tenant, user, channel and purpose, or None."""

    def latest(self, tenant_id: str, user_id: str, channel: str, purpose: str) -> Consent | None: ...


class BindingStore(Protocol):
    """`address` is the address itself, opened by the store when it is kept sealed (design section 5): an https push
    endpoint, or a phone number in E.164. The service refuses any other form. The plain value is opened here, at `get`,
    and passes through the service to the adapter; it is never written to an audit row or a log."""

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
any send; once a send was attempted the claim is kept (at most once). `is_claimed` is the same question as a read: it
    returns True or False and changes nothing, so a refusal can tell a redelivery from a first delivery.

    A duty of the durable store: `claim` raises only when nothing was written. The service does not release a claim that
    raised, so a written one would answer every redelivery `duplicate` and the message would never go out. That store
    keeps a test of this."""

    def is_claimed(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> bool: ...

    def claim(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> bool: ...

    def release(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> None: ...


class AuditSink(Protocol):
    """Writes one audit event. It must raise on any failure; a return value of False is also treated as a failure.
    Any other return value means written. It must return or raise within a bounded time (placeholder 2 seconds):
    a row after a send is retried up to `audit_retries` times inside `notify`. A late answer writes its row from the
    send thread, so the sink, the alert and `BudgetStore.charge` must be safe to call from several threads."""

    def __call__(self, event: dict) -> object: ...


class AuditAlert(Protocol):
    """Raised when an audit row written after a send attempt (`sent`, `sent_late`, `outcome_unknown`,
    `adapter_failed`, `spend_record_failed`) could not be written after every retry.
    `event` is {"event": "channel.audit_lost", "reason": "audit_row_lost", "tries": n, "row": <the lost row>};
    the row holds ids, codes and a content hash only, never the text or the address, so the receiver (on-call page, durable queue) can replay it into the audit store. It returns the literal
    True only once the row is durably handed over; any other return or an exception counts as a failure and the
    service then logs at CRITICAL level. It must not be the audit sink itself. Like the audit sink, it must return
    or raise within a bounded time (placeholder 2 seconds), because it runs after the send, inside `notify`."""

    def __call__(self, event: dict) -> object: ...
