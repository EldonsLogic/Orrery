"""In-memory test doubles of the channel ports (OPR-015). Test-only: they live outside the `channels` package so no
production wiring can import them. No network, no secrets."""
from __future__ import annotations

import dataclasses

from channels.models import CHANNELS, Binding, Consent, Outbound, SendResult


class FakeAdapter:
    follows_redirects = False

    def __init__(self, channel: str):
        if channel not in CHANNELS:
            raise ValueError("unknown channel")
        self.channel = channel
        self.sent: list[Outbound] = []
        self.fail_with: Exception | None = None
        self.cost = 1

    def send(self, message: Outbound) -> SendResult:
        if self.fail_with is not None:
            raise self.fail_with
        if message.channel != self.channel:
            raise ValueError("wrong channel")
        self.sent.append(message)
        return SendResult(message_id=f"fake-{self.channel}-{len(self.sent)}", cost_units=self.cost)


class MemoryConsentStore:
    """Append-only model of the port: every grant is a new row with a new id (`history`); `_rows` is the latest row
    per (tenant, user, channel, purpose). Revocation sets `revoked_at` only."""

    def __init__(self):
        self._rows: dict[tuple, Consent] = {}
        self.history: list[Consent] = []
        self.fail = False

    def grant(self, tenant_id, user_id, channel, purpose, now: float, *, text_version, language) -> Consent:
        c = Consent(f"consent-{len(self.history) + 1}", tenant_id, user_id, channel, purpose, now, granted_by=user_id,
                    text_version=text_version, language=language)
        self.history.append(c)
        self._rows[(tenant_id, user_id, channel, purpose)] = c
        return c

    def revoke(self, tenant_id, user_id, channel, purpose, now: float) -> None:
        key = (tenant_id, user_id, channel, purpose)
        c = self._rows.get(key)
        if c is not None:
            self._rows[key] = dataclasses.replace(c, revoked_at=now)

    def latest(self, tenant_id, user_id, channel, purpose):
        if self.fail:
            raise OSError("store down")
        return self._rows.get((tenant_id, user_id, channel, purpose))


class MemoryBindingStore:
    def __init__(self):
        self._rows: dict[tuple, Binding] = {}
        self.fail = False

    def bind(self, tenant_id, user_id, channel, address, now: float) -> Binding:
        b = Binding(tenant_id, user_id, channel, address, now)
        self._rows[(tenant_id, user_id, channel)] = b
        return b

    def revoke(self, tenant_id, user_id, channel) -> None:
        b = self._rows.get((tenant_id, user_id, channel))
        if b is not None:
            self._rows[(tenant_id, user_id, channel)] = Binding(b.tenant_id, b.user_id, b.channel, b.address,
                                                                b.verified_at, False)

    def get(self, tenant_id, user_id, channel):
        if self.fail:
            raise OSError("store down")
        return self._rows.get((tenant_id, user_id, channel))


class MemoryTenantSettings:
    def __init__(self, whatsapp_cleared: set[str] | None = None, push_tenants: set[str] | None = None):
        self._cleared = set(whatsapp_cleared or ())
        self._push = set(push_tenants or ())

    def whatsapp_cleared(self, tenant_id: str) -> bool:
        return tenant_id in self._cleared

    def push_enabled(self, tenant_id: str) -> bool:
        return tenant_id in self._push


class MemorySendGuards:
    """Platform-wide send guards; a test sets `hosts` or `seconds` to bad data, or replaces a method to make it fail."""

    def __init__(self, hosts, seconds=5.0):
        self.hosts, self.seconds = hosts, seconds

    def push_hosts(self):
        return self.hosts

    def send_seconds(self, channel: str):
        return self.seconds


class MemoryBudgetStore:
    """Per-tenant WhatsApp units. `reserve` refuses when used + units would pass the tenant's limit (no limit = 0)."""

    def __init__(self, limits: dict[str, int] | None = None):
        self.limits = dict(limits or {})
        self.used: dict[str, int] = {}
        self.fail_reserve = False
        self.fail_charge = False
        self.fail_release = False

    def reserve(self, tenant_id: str, units: int) -> bool:
        if self.fail_reserve:
            raise OSError("budget store down")
        used = self.used.get(tenant_id, 0)
        if used + units > self.limits.get(tenant_id, 0):
            return False
        self.used[tenant_id] = used + units
        return True

    def charge(self, tenant_id: str, units: int) -> None:
        if self.fail_charge:
            raise OSError("budget store down")
        self.used[tenant_id] = self.used.get(tenant_id, 0) + units

    def release(self, tenant_id: str, units: int) -> None:
        if self.fail_release:
            raise OSError("budget store down")
        self.used[tenant_id] = max(0, self.used.get(tenant_id, 0) - units)


class MemoryClaimStore:
    """First claim of (tenant, event, user, channel) wins; later claims return False."""

    def __init__(self):
        self.claimed: set[tuple] = set()
        self.fail = False

    def is_claimed(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> bool:
        if self.fail:
            raise OSError("claim store down")
        return (tenant_id, event_id, user_id, channel) in self.claimed

    def claim(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> bool:
        if self.fail:
            raise OSError("claim store down")
        key = (tenant_id, event_id, user_id, channel)
        if key in self.claimed:
            return False
        self.claimed.add(key)
        return True

    def release(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> None:
        self.claimed.discard((tenant_id, event_id, user_id, channel))
