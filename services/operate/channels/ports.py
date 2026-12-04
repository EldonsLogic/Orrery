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


class BudgetStore(Protocol):
    """Per-tenant WhatsApp spend for the current budget period, shared and durable in production.

    `reserve` is atomic: it adds `units` and returns True only when spent + units stays within the tenant's budget;
    otherwise it changes nothing and returns False. `charge` adds units already spent (the actual cost above a
    reservation) without a limit check, because the message is already out."""

    def reserve(self, tenant_id: str, units: int) -> bool: ...

    def charge(self, tenant_id: str, units: int) -> None: ...
