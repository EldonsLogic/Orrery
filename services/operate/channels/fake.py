"""In-memory fakes for tests and local runs (OPR-015). No network, no secrets."""
from __future__ import annotations

from .models import CHANNELS, Binding, Consent, Outbound, SendResult


class FakeAdapter:
    def __init__(self, channel: str):
        if channel not in CHANNELS:
            raise ValueError("unknown channel")
        self.channel = channel
        self.sent: list[Outbound] = []
        self.fail_with: Exception | None = None

    def send(self, message: Outbound) -> SendResult:
        if self.fail_with is not None:
            raise self.fail_with
        if message.channel != self.channel:
            raise ValueError("wrong channel")
        self.sent.append(message)
        return SendResult(message_id=f"fake-{self.channel}-{len(self.sent)}", cost_units=1)


class MemoryConsentStore:
    def __init__(self):
        self._rows: dict[tuple, Consent] = {}
        self.fail = False

    def grant(self, tenant_id, user_id, channel, purpose, now: float) -> Consent:
        c = Consent(f"consent-{len(self._rows) + 1}", tenant_id, user_id, channel, purpose, now)
        self._rows[(tenant_id, user_id, channel, purpose)] = c
        return c

    def revoke(self, tenant_id, user_id, channel, purpose, now: float) -> None:
        key = (tenant_id, user_id, channel, purpose)
        c = self._rows.get(key)
        if c is not None:
            self._rows[key] = Consent(c.consent_id, c.tenant_id, c.user_id, c.channel, c.purpose, c.granted_at, now)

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
    def __init__(self, whatsapp_cleared: set[str] | None = None):
        self._cleared = set(whatsapp_cleared or ())

    def whatsapp_cleared(self, tenant_id: str) -> bool:
        return tenant_id in self._cleared
