"""Tenant-admin notice when a scheduled agent is suspended (OPR-013, ALP-026; ADR-0064 Proposed). Port plus fake.

The scheduler builds a `SuspensionNotice` from the stored schedule (never from a request) and hands it to an
`AdminNotifier`. The notice carries ids and codes only: no text, tool arguments or model output. What the admin reads
comes from the i18n catalogue through `message_key`, rendered by the delivery channel. The real notifier (a later
slice) resolves the admins of `notice.tenant_id` from the identity service (PLT-005) and delivers to them only; it
raises on any failure, and the scheduler keeps the notice pending and retries it with back-off. It must be idempotent
per (`tenant_id`, `notice_id`) and per recipient, because a retry can follow a delivery whose answer was lost or that
reached some admins only. The channel must escape every field it renders; ids are opaque, never markup.
A notice can arrive after the owner resumed the schedule: it reports a past event ("was suspended at `at`")."""
from __future__ import annotations

import math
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

    def __post_init__(self):
        if self.reason not in REASONS:
            raise ValueError("unknown suspension reason")
        if not (all(isinstance(v, str) and v for v in (self.tenant_id, self.schedule_id, self.owner_id))
                and type(self.version) is int
                and (self.at is None or (type(self.at) in (int, float) and math.isfinite(self.at)))
                and self.notice_id == f"{self.schedule_id}_v{self.version}_suspended"):
            raise ValueError("malformed notice")

    @property
    def message_key(self) -> str:
        return MESSAGE_KEY.format(reason=self.reason)            # derived from the checked reason, never supplied

    def as_dict(self) -> dict:
        return asdict(self) | {"message_key": self.message_key}


def notice_for(tenant_id, schedule_id, owner_id, reason, version, at) -> SuspensionNotice:
    return SuspensionNotice(f"{schedule_id}_v{version}_suspended", tenant_id, schedule_id, owner_id, reason, version, at)


class AdminNotifier(Protocol):
    def notify(self, notice: SuspensionNotice) -> None:
        """Deliver to the admins of `notice.tenant_id` only, idempotent per (`tenant_id`, `notice_id`) and per
        recipient. Raise on any failure; never deliver across tenants."""


class FakeAdminNotifier:
    """In-memory notifier for tests: `admins` maps tenant id to that tenant's admin user ids."""

    def __init__(self, admins: dict):
        self._admins = {t: tuple(a) for t, a in admins.items()}
        self.sent: list = []
        self.inbox: dict = {}

    def notify(self, notice: SuspensionNotice) -> None:
        if not isinstance(notice, SuspensionNotice):
            raise TypeError("not a suspension notice")
        if any((n.tenant_id, n.notice_id) == (notice.tenant_id, notice.notice_id) for n in self.sent):
            return                                                # idempotent per tenant and notice id
        admins = self._admins.get(notice.tenant_id, ())
        if not admins:
            raise NoTenantAdmins(notice.tenant_id)
        self.sent.append(notice)
        for user in admins:
            self.inbox.setdefault(user, []).append(notice)
