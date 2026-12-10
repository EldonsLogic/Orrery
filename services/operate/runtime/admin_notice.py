"""Tenant-admin notice when a scheduled agent is suspended (OPR-013, ALP-026; ADR-0064 Proposed). Port plus fake.

The scheduler builds a `SuspensionNotice` from the stored schedule (never from a request) and hands it to an
`AdminNotifier`. The notice carries ids and codes only: no text, tool arguments or model output. What the admin reads
comes from the i18n catalogue through `message_key`, rendered by the delivery channel. The real notifier (a later
slice) resolves the admins of `notice.tenant_id` from the identity service (PLT-005) and delivers to them only; it
raises on any failure, and the scheduler keeps the notice pending and retries it on the next tick. It must be
idempotent on `notice_id`, because a retry can follow a delivery whose answer was lost."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Protocol

REASONS = frozenset({"owner_permission_lost", "budget_exhausted", "repeated_failures"})
MESSAGE_KEY = "operate.schedule.suspended.{reason}"


class NoTenantAdmins(Exception):
    """The tenant has no admin on record: the notice cannot be delivered and stays pending."""


@dataclass(frozen=True)
class SuspensionNotice:
    notice_id: str
    tenant_id: str
    schedule_id: str
    owner_id: str
    reason: str
    version: int
    at: float | None
    message_key: str

    def as_dict(self) -> dict:
        return asdict(self)


def notice_for(tenant_id, schedule_id, owner_id, reason, version, at) -> SuspensionNotice:
    if reason not in REASONS:
        raise ValueError("unknown suspension reason")
    if not all(isinstance(v, str) and v for v in (tenant_id, schedule_id, owner_id)) or type(version) is not int:
        raise ValueError("malformed notice")
    return SuspensionNotice(f"{schedule_id}_v{version}_suspended", tenant_id, schedule_id, owner_id, reason, version,
                            at, MESSAGE_KEY.format(reason=reason))


class AdminNotifier(Protocol):
    def notify(self, notice: SuspensionNotice) -> None:
        """Deliver to the admins of `notice.tenant_id` only. Raise on any failure; never deliver across tenants."""


class FakeAdminNotifier:
    """In-memory notifier for tests: `admins` maps tenant id to that tenant's admin user ids."""

    def __init__(self, admins: dict):
        self._admins = {t: tuple(a) for t, a in admins.items()}
        self.sent: list = []
        self.inbox: dict = {}

    def notify(self, notice: SuspensionNotice) -> None:
        if not isinstance(notice, SuspensionNotice):
            raise TypeError("not a suspension notice")
        if any(n.notice_id == notice.notice_id for n in self.sent):
            return                                                # idempotent on notice_id
        admins = self._admins.get(notice.tenant_id, ())
        if not admins:
            raise NoTenantAdmins(notice.tenant_id)
        self.sent.append(notice)
        for user in admins:
            self.inbox.setdefault(user, []).append(notice)
