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
    locale: str = "ar"


@dataclass(frozen=True)
class Outbound:
    tenant_id: str
    user_id: str
    channel: str
    template_id: str
    locale: str
    text: str
    link: str
    address: str  # opaque delivery address from the binding (device or sealed number reference)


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


@dataclass(frozen=True)
class Binding:
    tenant_id: str
    user_id: str
    channel: str
    address: str
    verified_at: float
    active: bool = True


@dataclass(frozen=True)
class Delivery:
    channel: str
    status: str  # "sent" | "refused"
    reason: str | None = None
    message_id: str | None = None
