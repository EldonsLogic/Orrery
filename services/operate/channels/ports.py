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

from .models import Binding, Consent, InboxItem, Outbound, Person, SendResult


class ChannelAdapter(Protocol):
    """`follows_redirects` must be the literal False, else the service refuses the adapter: a redirect would leave the
    checked host, so a 3xx answer is a failure. It is a declaration; each real adapter proves it with a test against a
    redirecting server. An adapter connects to exactly the host in `message.address`, over verified TLS. The service
    checks names, not what they resolve to: each real adapter also refuses loopback, private and link-local
    addresses (owed, ADR-0143). `NotSent` is the
    only error that means that the message is not out: an adapter raises it when the provider refused the request, or
    when no connection was made. Every other error, a timeout too, counts as a message that may be out."""
    channel: str
    follows_redirects: bool

    def send(self, message: Outbound) -> SendResult:
        """Raises on any failure, `NotSent` only when the message is certainly not out. The service runs it on its own
        thread and stops waiting after `SendGuards.send_seconds`; a real adapter sets shorter connect and read timeouts,
        so that thread ends too. It sends once: no retry of its own."""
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


class People(Protocol):
    """Who is a member now, from the identity service. The channel stores never decide it."""

    def member(self, tenant_id: str, user_id: str) -> Person | None:
        """The person with the version of their membership and their roles of now, or None when they are not an active
        member of an open company. The version changes whenever every session of the person there ends: second factor
        changed, suspended, removed. A phone link counts only for the version it was made under, so a leaver loses it
        at once and does not get it back; and only while they hold every role they had then."""
        ...

    def has_left(self, tenant_id: str, user_id: str) -> bool: ...  # True only when no membership exists; paused is one

    def whose(self, claims) -> tuple[str, str]:
        """(tenant, user) that a verified session was made for, or `PersonRefused`. It reads only the session, asks
        nobody and returns at once, so the session may have been ended since: enough to take rights away, never to give
        or show anything."""
        ...

    def signed_in(self, claims, *, fresh: bool = False) -> Person:
        """The person behind a live, verified session, or `PersonRefused`. `fresh` also asks for a recent sign-in with
        a second factor."""
        ...


class BudgetStore(Protocol):
    """Per-tenant WhatsApp spend for the current budget period, shared and durable in production. Every call names the
    attempt it is for, so a repeat changes nothing and a unit goes back to the period it came from.

    `reserve` is atomic: it adds `units` and returns True only when spent + units stays within the tenant's budget and
    this person's part of it within `person_percent` of that budget, or one unit where the share is smaller. Otherwise it
    changes nothing and returns False (the budget) or "person" (their share). `charge` adds units already spent (the actual cost above a
    reservation) without a limit check, because the message is already out. `release` undoes the attempt's reservation
    when nothing was sent, also one that was cut off and lands later."""

    def reserve(self, tenant_id: str, attempt_id: str, units: int, user_id: str,
                person_percent: int) -> bool | str: ...

    def charge(self, tenant_id: str, attempt_id: str, units: int) -> None: ...

    def release(self, tenant_id: str, attempt_id: str) -> None: ...


class ClaimStore(Protocol):
    """Idempotency ledger, shared and durable in production. `claim` is atomic: True only for the first claim of
    (tenant_id, event_id, user_id, channel), False for every later one. One event may notify several users. The
    service releases a claim only when it refused before any send; once a send was attempted the claim is kept (at most
    once). `is_claimed` is the same question as a read: it returns True or False and changes nothing, so a refusal can
    tell a redelivery from a first delivery.

    A claim belongs to its attempt. A `claim` that raised may still have been written, or land later, so the service
    then releases it: `release` frees only that attempt's own claim, however often it is called, and a claim of that
    attempt that lands afterwards holds nothing."""

    def is_claimed(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> bool: ...

    def claim(self, tenant_id: str, event_id: str, user_id: str, channel: str, attempt_id: str) -> bool: ...

    def release(self, tenant_id: str, event_id: str, user_id: str, channel: str, attempt_id: str) -> None: ...


class OptInStore(Protocol):
    """Opt-ins and the links they make. Times are the store's clock. Every step is atomic and names the signed-in person;
    a step on somebody else's opt-in answers as if it did not exist."""

    def start(self, person: Person, opt_in_id: str, channel: str, text_version: str, language: str, *,
              keep: int) -> None: ...  # of the person's offers without a code, the newest `keep` stay

    def set_code(self, person: Person, opt_in_id: str, channel: str, phone: str, code: str, *, valid: float,
                 offer_age: float, per_person: int, per_number: int) -> str:
        """The one code of this opt-in: "ok", "gone", "person_limit" (every try of the person in the last day, sent or
        not), "stopped" (the number answered STOP and sent no START since) or "number_limit" (codes that went out to the
        number in the last day, from all companies). Keeps the number sealed and the code only as a keyed hash."""
        ...

    def is_open(self, person: Person, opt_in_id: str) -> bool: ...  # its code may still go out: nobody ended it

    def unsent(self, person: Person, opt_in_id: str) -> None: ...  # it did not go out: closed, no code for the number

    def confirm(self, person: Person, opt_in_id: str, code: str, consent_id: str, purpose: str, *, tries: int) -> str:
        """The right code, once and in time, writes the consent and the link in one step: "ok", "wrong", "taken" (another
        person's link has the number) or "gone". `consent_id` is new for every call a person makes."""
        ...

    def holder(self, person: Person, opt_in_id: str) -> tuple[str, str] | None: ...  # who has that number; never shown

    def close(self, tenant_id: str, user_id: str, channel: str | None, reason: str) -> None:
        """Ends the open opt-ins, the consent and the link, and wipes the number. No channel: every one, and the inbox."""
        ...

    def stop(self, channel: str, phone: str) -> list[tuple[str, str]]:
        """The same for a number, in every company, and no code goes to it until its START. Answers (tenant, user) of the
        links that its STOP ended, also when the same STOP comes again, and nobody once the number was linked anew."""
        ...

    def start_again(self, channel: str, phone: str, sent_at: float) -> None:
        """Lifts a STOP that was stored before `sent_at`, and no later one."""
        ...

    def sweep(self, *, opt_in_age: float, link_kept: float, link_age: float) -> list[tuple[str, str, str]]:
        """Removes what is past its age, in every company. Answers (tenant, user, channel) of the links it ended, with
        their consent. An age under a day is refused: the codes of a number are counted for a day."""
        ...


class InboxStore(Protocol):
    """A person's reminders. An item has a kind and a count, and a link opens it once, for that person only."""

    def put(self, tenant_id: str, user_id: str, event_id: str, kind: str, count: int, link_hash: str,
            valid: float) -> None: ...  # a repeated event keeps its item and gets one more link

    def unlink(self, tenant_id: str, user_id: str, link_hash: str) -> None: ...  # no message with this link is out

    def items(self, person: Person, limit: int) -> list[InboxItem]: ...  # newest first

    def open(self, person: Person, link_hash: str) -> tuple[str, InboxItem | None]:
        """("ok", item) once, then "used", "expired" after its time, or "unknown" for one that is not this person's."""
        ...


class SecretBox(Protocol):
    """The key service's authenticated encryption, as for second-factor secrets: `open` raises when the bytes or the
    context differ from those used to seal."""

    def seal(self, plaintext: bytes, context: str) -> bytes: ...

    def open(self, sealed: bytes, context: str) -> bytes: ...


class AuditSink(Protocol):
    """Writes one audit event. It must raise on any failure; a return value of False, or an awaitable that nobody would
    wait for, is also treated as a failure. Any other return value means written. It must return or raise within a
    bounded time (placeholder 2 seconds): a row after a send is retried up to `audit_retries` times inside `notify`. A
    late answer writes its row from the send thread, so the sink, the alert and `BudgetStore.charge` must be safe to
    call from several threads."""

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
