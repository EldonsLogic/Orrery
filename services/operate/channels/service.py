"""Channel service (OPR-015): push first, WhatsApp opt-in behind a flag; notification only, never an authority.

Per channel, in order: valid notification, channel flag, tenant clearance, user consent (not revoked), verified
binding (not revoked, not expired, not verified in the future), render and lint, adapter present, WhatsApp budget
reservation, mandatory "attempt" audit, send. Any missing fact, store fault, audit fault or adapter fault before the
send refuses, is audited when the audit is up, and nothing is sent (fail closed). Once the provider accepted the
message the result is always "sent": a failed spend update is audited as `spend_record_failed`, never turned into a
refusal. A unit reserved for a send that then fails stays spent (the cap errs low, never high). Push is always tried
first and is not blocked by a WhatsApp refusal; whether WhatsApp should go only when push is refused is design
section 12 question 9, and the flag stays off until it is answered. There is no approve, decide or inbound path
here; inbound Q&A is a later row. `tenant_id` must come from the verified event envelope (design section 13)."""
from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass

from .errors import ChannelFailure
from .models import CHANNELS, KINDS, LOCALES, PURPOSE, Delivery, Notification, Outbound
from .templates import lint_text, render_template

_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")
_REF = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
EXPECTED_WHATSAPP_COST = 1  # units reserved before a WhatsApp send until provider rates exist


@dataclass(frozen=True)
class ChannelConfig:
    platform_domain: str
    whatsapp_enabled: bool = False  # the flag; off until founders answer design section 12
    binding_max_age: float = 90 * 86400  # placeholder from design section 5.4
    catalog_dir: str | None = None  # web catalog folder; None means web/app/messages in this repo


class ChannelService:
    def __init__(self, config, adapters, consent, bindings, settings, audit, clock, spend):
        # spend: BudgetStore port, required. Missing or faulty means every WhatsApp send is budget_exhausted.
        self._cfg, self._adapters = config, dict(adapters)
        self._consent, self._bindings, self._settings = consent, bindings, settings
        self._audit, self._clock, self._spend = audit, clock, spend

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
                         "attempt_id": str(uuid.uuid4()), "at": self._clock(),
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
        attempt_id = str(uuid.uuid4())
        try:
            msg = self._prepare(n, channel)
            adapter = self._adapters.get(channel)
            if adapter is None or getattr(adapter, "channel", None) != channel:
                raise ChannelFailure("adapter_failed")
            reserved = 0
            if channel == "whatsapp":
                reserved = EXPECTED_WHATSAPP_COST
                if self._reserve(n.tenant_id, reserved) is not True:
                    raise ChannelFailure("budget_exhausted")
            self._write_audit(n, channel, attempt_id, msg.text, "attempt", None, strict=True)
        except ChannelFailure as f:
            if f.code != "audit_unavailable":
                self._write_audit(n, channel, attempt_id, "", f.code, None)
            return Delivery(channel, "refused", f.code)
        except Exception:
            self._write_audit(n, channel, attempt_id, "", "store_unavailable", None)
            return Delivery(channel, "refused", "store_unavailable")
        try:
            result = adapter.send(msg)
        except Exception:  # provider detail never leaves, not even the exception type
            self._write_audit(n, channel, attempt_id, msg.text, "adapter_failed", None)
            return Delivery(channel, "refused", "adapter_failed")
        return self._record_sent(n, channel, attempt_id, msg, result, reserved)

    def _record_sent(self, n, channel, attempt_id, msg, result, reserved) -> Delivery:
        """The message is out: nothing here may raise or turn it into a refusal."""
        mid, cost = None, max(reserved, 1)
        try:
            raw_mid, raw_cost = getattr(result, "message_id", None), getattr(result, "cost_units", None)
            mid = raw_mid if isinstance(raw_mid, str) and _REF.fullmatch(raw_mid) else None
            cost = raw_cost if type(raw_cost) is int and raw_cost >= 1 else cost
        except Exception:
            pass
        self._write_audit(n, channel, attempt_id, msg.text, "sent", mid, cost=cost)
        extra = cost - reserved if channel == "whatsapp" else 0
        if extra > 0:
            try:
                self._spend.charge(n.tenant_id, extra)
            except Exception:
                self._write_audit(n, channel, attempt_id, msg.text, "spend_record_failed", mid, cost=extra)
        return Delivery(channel, "sent", None, mid)

    def _reserve(self, tenant_id: str, units: int):
        try:
            return self._spend.reserve(tenant_id, units)
        except Exception:  # missing or faulty budget store: no WhatsApp spend without a working cap
            return False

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
        now = self._clock()
        if b.verified_at > now or now - b.verified_at > self._cfg.binding_max_age:
            raise ChannelFailure("binding_expired")  # a binding verified in the future is bad data: re-verify
        link = f"https://{self._cfg.platform_domain}/n/{n.link_id}"
        text = render_template(n.kind, n.locale, n.count, link, self._cfg.catalog_dir)
        lint_text(text, self._cfg.platform_domain)
        return Outbound(n.tenant_id, n.user_id, channel, n.kind, n.locale, text, link, b.address)

    @staticmethod
    def _guard(fn):
        try:
            return fn()
        except Exception:
            raise ChannelFailure("store_unavailable") from None

    def _write_audit(self, n, channel, attempt_id, text, outcome, message_id, strict=False, cost=None):
        try:
            event = {"event": "channel.notification", "direction": "out", "attempt_id": attempt_id,
                     "at": self._clock(), "tenant_id": n.tenant_id, "user_id": n.user_id, "channel": channel,
                     "template_id": n.kind, "locale": n.locale, "outcome": outcome, "message_id": message_id,
                     "content_sha256": hashlib.sha256(text.encode()).hexdigest()}
            if cost is not None:
                event["cost_units"] = cost
            self._audit(event)
        except Exception:
            if strict:
                raise ChannelFailure("audit_unavailable") from None
