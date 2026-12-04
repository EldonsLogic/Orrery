"""Ports of the channel service (OPR-015). Everything external is injected; no provider calls live here."""
from __future__ import annotations

from typing import Protocol

from .models import Binding, Consent, Outbound, SendResult


class ChannelAdapter(Protocol):
    channel: str

    def send(self, message: Outbound) -> SendResult: ...  # raises on any failure


class ConsentStore(Protocol):
    def latest(self, tenant_id: str, user_id: str, channel: str, purpose: str) -> Consent | None: ...


class BindingStore(Protocol):
    def get(self, tenant_id: str, user_id: str, channel: str) -> Binding | None: ...


class TenantSettings(Protocol):
    def whatsapp_cleared(self, tenant_id: str) -> bool: ...  # counsel cleared the country and the tenant enabled it
