"""Channel service (OPR-015): push first, WhatsApp opt-in behind a flag; notification only, never an authority.

Per channel, in order: valid notification, channel flag, tenant clearance, user consent (not revoked), verified
binding (not revoked, not expired), budget, render and lint, mandatory audit, send. Any missing fact, store fault,
audit fault or adapter fault refuses and nothing is sent (fail closed). Push is always tried first and is not
blocked by a WhatsApp refusal. There is no approve, decide or inbound path here; inbound Q&A is a later row."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .errors import ChannelFailure
from .models import CHANNELS, KINDS, LOCALES, PURPOSE, Delivery, Notification, Outbound
from .templates import lint_text, render_template

_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")
_REF = re.compile(r"[A-Za-z0-9_.:-]{1,128}")


@dataclass(frozen=True)
class ChannelConfig:
    platform_domain: str
    whatsapp_enabled: bool = False  # the flag; off until founders answer design section 12
    tenant_whatsapp_budget: int = 0  # message units per budget period; zero blocks all WhatsApp sends
    binding_max_age: float = 90 * 86400  # placeholder from design section 5.4


class ChannelService:
    def __init__(self, config, adapters, consent, bindings, settings, audit, clock, spend=None):
        self._cfg, self._adapters = config, dict(adapters)
        self._consent, self._bindings, self._settings = consent, bindings, settings
        self._audit, self._clock = audit, clock
        self._spend = spend if spend is not None else {}  # tenant_id -> units used this period

    def notify(self, n: Notification) -> tuple[Delivery, ...]:
        try:
            self._validate(n)
        except ChannelFailure:
            self._audit_invalid(n)
            return tuple(Delivery(c, "refused", "invalid_notification") for c in CHANNELS)
        return tuple(self._one(n, c) for c in CHANNELS)

    def _audit_invalid(self, n) -> None:
        ref = lambda v: v if isinstance(v, str) and _REF.fullmatch(v) else None  # noqa: E731
        try:
            self._audit({"event": "channel.notification", "direction": "out", "outcome": "invalid_notification",
                         "tenant_id": ref(getattr(n, "tenant_id", None)), "user_id": ref(getattr(n, "user_id", None))})
        except Exception:
            pass

    def _validate(self, n) -> None:
        ok = (isinstance(n, Notification) and n.kind in KINDS and n.locale in LOCALES
              and type(n.count) is int and 1 <= n.count <= 999
              and all(isinstance(v, str) and _REF.fullmatch(v) for v in (n.tenant_id, n.user_id))
              and isinstance(n.link_id, str) and _ID.fullmatch(n.link_id))
        if not ok:
            raise ChannelFailure("invalid_notification")

    def _one(self, n: Notification, channel: str) -> Delivery:
        try:
            msg = self._prepare(n, channel)
            self._write_audit(n, channel, msg.text, "attempt", None, strict=True)
            adapter = self._adapters.get(channel)
            if adapter is None or getattr(adapter, "channel", None) != channel:
                raise ChannelFailure("adapter_failed")
            try:
                result = adapter.send(msg)
            except Exception:  # provider detail never leaves, not even the exception type
                self._write_audit(n, channel, msg.text, "adapter_failed", None)
                raise ChannelFailure("adapter_failed") from None
            # The message is out: nothing below may turn it into a refusal (a bad result must still count spend).
            mid = getattr(result, "message_id", None)
            mid = mid if isinstance(mid, str) and _REF.fullmatch(mid) else None
            cost = getattr(result, "cost_units", None)
            cost = cost if type(cost) is int and cost >= 1 else 1
            if channel == "whatsapp":
                self._spend[n.tenant_id] = self._spend.get(n.tenant_id, 0) + cost
            self._write_audit(n, channel, msg.text, "sent", mid, cost=cost)
            return Delivery(channel, "sent", None, mid)
        except ChannelFailure as f:
            if f.code not in ("adapter_failed", "audit_unavailable"):
                self._write_audit(n, channel, "", f.code, None)
            return Delivery(channel, "refused", f.code)
        except Exception:
            return Delivery(channel, "refused", "store_unavailable")

    def _prepare(self, n: Notification, channel: str) -> Outbound:
        if channel == "whatsapp":
            if self._cfg.whatsapp_enabled is not True:
                raise ChannelFailure("channel_disabled")
            if self._guard(lambda: self._settings.whatsapp_cleared(n.tenant_id)) is not True:
                raise ChannelFailure("tenant_not_cleared")
        consent = self._guard(lambda: self._consent.latest(n.tenant_id, n.user_id, channel, PURPOSE))
        if consent is None or (consent.tenant_id, consent.user_id, consent.channel) != (n.tenant_id, n.user_id, channel):
            raise ChannelFailure("no_consent")
        if consent.purpose != PURPOSE:
            raise ChannelFailure("no_consent")
        if consent.revoked_at is not None:
            raise ChannelFailure("consent_revoked")
        b = self._guard(lambda: self._bindings.get(n.tenant_id, n.user_id, channel))
        if b is None or not b.active or (b.tenant_id, b.user_id, b.channel) != (n.tenant_id, n.user_id, channel):
            raise ChannelFailure("no_binding")
        if self._clock() - b.verified_at > self._cfg.binding_max_age:
            raise ChannelFailure("binding_expired")
        if channel == "whatsapp" and self._spend.get(n.tenant_id, 0) >= self._cfg.tenant_whatsapp_budget:
            raise ChannelFailure("budget_exhausted")
        link = f"https://{self._cfg.platform_domain}/n/{n.link_id}"
        text = render_template(n.kind, n.locale, n.count, link)
        lint_text(text, self._cfg.platform_domain)
        return Outbound(n.tenant_id, n.user_id, channel, n.kind, n.locale, text, link, b.address)

    @staticmethod
    def _guard(fn):
        try:
            return fn()
        except Exception:
            raise ChannelFailure("store_unavailable") from None

    def _write_audit(self, n, channel, text, outcome, message_id, strict=False, cost=None):
        event = {"event": "channel.notification", "direction": "out", "tenant_id": n.tenant_id, "user_id": n.user_id,
                 "channel": channel, "template_id": n.kind, "locale": n.locale, "outcome": outcome, "message_id": message_id,
                 "content_sha256": hashlib.sha256(text.encode()).hexdigest()}
        if cost is not None:
            event["cost_units"] = cost
        try:
            self._audit(event)
        except Exception:
            if strict:
                raise ChannelFailure("audit_unavailable") from None
