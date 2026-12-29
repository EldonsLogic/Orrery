"""Value objects of the channel port (OPR-015). Everything is immutable; identity fields come from the verified
caller (event stream), never from message text."""
from __future__ import annotations

from dataclasses import dataclass

KINDS = ("approval_waiting", "report_ready", "run_failed")  # closed set; no kind can carry an action
CHANNELS = ("push", "whatsapp")
LOCALES = ("en", "ar")
PURPOSE = "notifications"


@dataclass(frozen=True)
class Notification:
    tenant_id: str
    user_id: str
    kind: str
    count: int
    link_id: str  # one-time opaque id minted by the app; not tenant or record data
    event_id: str  # id of the verified event envelope; one send per (tenant, event, user, channel) (idempotency)
    locale: str = "ar"


@dataclass(frozen=True)
class Outbound:
    """What an adapter receives. No tenant or user id: the adapter is where data leaves for Meta, Apple or Google
    (design sections 2 and 9), so it gets only the channel, the template, the text, the link and the address."""
    channel: str
    template_id: str
    locale: str
    text: str
    link: str
    address: str  # the address itself: push endpoint or E.164 number
    idempotency_key: str | None = None  # the attempt id; a real adapter passes it to the provider to de-duplicate


@dataclass(frozen=True)
class SendResult:
    message_id: str
    cost_units: int = 0


@dataclass(frozen=True)
class Consent:
    consent_id: str
    tenant_id: str
    user_id: str
    channel: str
    purpose: str
    granted_at: float
    revoked_at: float | None = None
    granted_by: str | None = None  # user who gave it; must equal user_id (design section 9), else refused
    text_version: str | None = None  # version of the consent text the user saw (design section 9), else refused
    language: str | None = None  # language of that text, one of LOCALES (design section 9), else refused


@dataclass(frozen=True)
class Binding:
    tenant_id: str
    user_id: str
    channel: str
    address: str
    verified_at: float
    active: bool = True
    # What the person was when they proved the address (`People`). Another membership, or one role less, refuses.
    member_version: int | None = None
    roles: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Delivery:
    channel: str
    status: str  # "sent" | "refused" | "unknown"
    reason: str | None = None
    message_id: str | None = None


@dataclass(frozen=True)
class Person:
    """An active member of one company, made by `People` and never from a request."""
    tenant_id: str
    user_id: str
    member_version: int
    roles: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Offer:
    """What the opt-in screen shows. The version and the language are recorded from here, not from the screen."""
    opt_in_id: str
    text_version: str
    language: str
    text: str


@dataclass(frozen=True)
class InboxItem:
    event_id: str
    kind: str
    count: int
    created_at: float
    opened_at: float | None = None
