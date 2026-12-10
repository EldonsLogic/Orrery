"""Channel service (OPR-015): push first, WhatsApp opt-in behind a flag; notification only, never an authority.

Per channel, in order: valid notification, channel flag, tenant clearance, user consent (given by the user, not
revoked, not in the future, with its text version and language), verified binding (literal-true active, not expired, not verified in the future), render
and lint, adapter present, idempotency claim on (tenant, event, user, channel), WhatsApp budget reservation, mandatory
"attempt" audit, send. Times from stores and the clock must be finite numbers, else the channel refuses. Any missing fact, store fault, audit fault or adapter fault before the
send refuses, is audited when the audit is up, and nothing is sent (fail closed). Once the provider accepted the
message the result is always "sent": a failed spend update is audited as `spend_record_failed`, never turned into a
refusal. A reservation is released when the attempt audit fails (nothing was sent); a unit reserved for a send that
then fails at the provider stays spent (the cap errs low, never high). A claim is released when the channel refuses
before the send (nothing went out, so a redelivery may try again) and kept once a send was attempted, so a redelivered
event is sent at most once per user and channel. Push has its own literal-true flag (`push_enabled`, default off) and a per-tenant switch (`TenantSettings.push_enabled`, literal True only). Push is always tried
first and is not blocked by a WhatsApp refusal; whether WhatsApp should go only when push is refused is design
section 12 question 9, and the flag stays off until it is answered. There is no approve, decide or inbound path
here; inbound Q&A is a later row. `tenant_id` must come from the verified event envelope (design section 13)."""
from __future__ import annotations

import hashlib
import math
import re
import uuid
from dataclasses import dataclass

from .errors import ChannelFailure
from .models import CHANNELS, KINDS, LOCALES, PURPOSE, Delivery, Notification, Outbound
from .templates import lint_text, render_template

_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")
_REF = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_HOST = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")
EXPECTED_WHATSAPP_COST = 1  # units reserved before a WhatsApp send until provider rates exist


def _finite(v) -> bool:
    return type(v) in (int, float) and math.isfinite(v)


@dataclass(frozen=True)
class ChannelConfig:
    platform_domain: str
    whatsapp_enabled: bool = False  # the flag; off until founders answer design section 12
    push_enabled: bool = False  # push has its own off switch (literal True), off until the first real adapter
    binding_max_age: float = 90 * 86400  # placeholder from design section 5.4
    catalog_dir: str | None = None  # web catalog folder; None means web/app/messages in this repo
    whatsapp_max_cost_units: int = 10  # placeholder: a provider-reported WhatsApp cost above it is flagged, not cut
    address_max_len: int = 2048  # placeholder limit on a binding address; each adapter adds its own format check

    def __post_init__(self):
        cap = self.whatsapp_max_cost_units
        if type(cap) is not int or cap < 1:
            raise ValueError("whatsapp_max_cost_units must be a positive int")
        if type(self.address_max_len) is not int or self.address_max_len < 1:
            raise ValueError("address_max_len must be a positive int")
        if not (isinstance(self.platform_domain, str) and _HOST.fullmatch(self.platform_domain)):
            raise ValueError("platform_domain must be a lower-case host name")  # fail at start-up, not per send


class ChannelService:
    def __init__(self, config, adapters, consent, bindings, settings, audit, clock, spend, claims):
        # spend: BudgetStore port, required. Missing or faulty means every WhatsApp send is budget_exhausted.
        # claims: ClaimStore port, required. Missing or faulty means every send is store_unavailable.
        # audit: AuditSink; it must raise on failure, and a return of False counts as a failure.
        self._cfg, self._adapters = config, dict(adapters)
        self._consent, self._bindings, self._settings = consent, bindings, settings
        self._audit, self._clock, self._spend, self._claims = audit, clock, spend, claims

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
                         "tenant_id": ref(getattr(n, "tenant_id", None)), "user_id": ref(getattr(n, "user_id", None)),
                         "event_id": ref(getattr(n, "event_id", None))})
        except Exception:
            pass

    def _validate(self, n) -> None:
        ok = (isinstance(n, Notification) and n.kind in KINDS and n.locale in LOCALES
              and type(n.count) is int and 1 <= n.count <= 999
              and all(isinstance(v, str) and _REF.fullmatch(v) for v in (n.tenant_id, n.user_id, n.event_id))
              and isinstance(n.link_id, str) and _ID.fullmatch(n.link_id))
        if not ok:
            raise ChannelFailure("invalid_notification")

    def _one(self, n: Notification, channel: str) -> Delivery:
        attempt_id, reserved, claimed, ctx = str(uuid.uuid4()), 0, False, {}
        try:
            msg = self._prepare(n, channel, ctx)
            adapter = self._adapters.get(channel)
            if adapter is None or getattr(adapter, "channel", None) != channel:
                raise ChannelFailure("adapter_failed")
            if self._guard(lambda: self._claims.claim(n.tenant_id, n.event_id, n.user_id, channel)) is not True:
                raise ChannelFailure("duplicate")
            claimed = True
            if channel == "whatsapp":
                if self._reserve(n.tenant_id, EXPECTED_WHATSAPP_COST) is not True:
                    raise ChannelFailure("budget_exhausted")
                reserved = EXPECTED_WHATSAPP_COST
            self._write_audit(n, channel, attempt_id, msg.text, "attempt", None, ctx.get("consent_id"), strict=True)
        except Exception as e:
            code = e.code if isinstance(e, ChannelFailure) else "store_unavailable"
            self._release(n.tenant_id, reserved)
            if claimed:  # nothing was sent, so a redelivery may try again
                self._unclaim(n, channel)
            if code != "audit_unavailable":
                self._write_audit(n, channel, attempt_id, "", code, None, ctx.get("consent_id"))
            return Delivery(channel, "refused", code)
        consent_id = ctx.get("consent_id")
        try:
            result = adapter.send(msg)
        except Exception:  # provider detail never leaves, not even the exception type
            self._write_audit(n, channel, attempt_id, msg.text, "adapter_failed", None, consent_id)
            return Delivery(channel, "refused", "adapter_failed")
        return self._record_sent(n, channel, attempt_id, msg, result, reserved, consent_id)

    def _record_sent(self, n, channel, attempt_id, msg, result, reserved, consent_id) -> Delivery:
        """The message is out: nothing here may raise or turn it into a refusal. Push is free unless the adapter
        reports a cost; WhatsApp costs at least 1. A reported cost above the configured maximum is charged in full
        and flagged `cost_clamped` in the audit row, so the budget never counts less than the provider charged; a
        wrong huge cost stops that tenant's WhatsApp for the period (push still goes) until someone looks."""
        floor = 1 if channel == "whatsapp" else 0
        mid, cost, clamped = None, max(reserved, floor), False
        try:
            raw_mid, raw_cost = getattr(result, "message_id", None), getattr(result, "cost_units", None)
            mid = raw_mid if isinstance(raw_mid, str) and _REF.fullmatch(raw_mid) else None
            cost = raw_cost if type(raw_cost) is int and raw_cost >= floor else cost
            clamped = channel == "whatsapp" and cost > self._cfg.whatsapp_max_cost_units  # alert flag only
        except Exception:
            pass
        self._write_audit(n, channel, attempt_id, msg.text, "sent", mid, consent_id, cost=cost, clamped=clamped)
        extra = cost - reserved if channel == "whatsapp" else 0
        if extra > 0:
            try:
                self._spend.charge(n.tenant_id, extra)
            except Exception:
                self._write_audit(n, channel, attempt_id, msg.text, "spend_record_failed", mid, consent_id, cost=extra)
        return Delivery(channel, "sent", None, mid)

    def _unclaim(self, n, channel) -> None:
        try:
            self._claims.release(n.tenant_id, n.event_id, n.user_id, channel)
        except Exception:  # a claim that cannot be released keeps the event refused: errs towards no double send
            pass

    def _release(self, tenant_id: str, units: int) -> None:
        if units:
            try:
                self._spend.release(tenant_id, units)
            except Exception:  # a failed release keeps the unit spent: the cap errs low
                pass

    def _reserve(self, tenant_id: str, units: int):
        try:
            return self._spend.reserve(tenant_id, units)
        except Exception:  # missing or faulty budget store: no WhatsApp spend without a working cap
            return False

    def _prepare(self, n: Notification, channel: str, ctx: dict) -> Outbound:
        """Run the checks and build the message; sets ctx["consent_id"] as soon as consent passes, so later
        refusals are audited with it."""
        now = self._guard(self._clock)
        if not _finite(now):
            raise ChannelFailure("store_unavailable")
        if channel == "push":
            if self._cfg.push_enabled is not True:
                raise ChannelFailure("channel_disabled")
            if self._guard(lambda: self._settings.push_enabled(n.tenant_id)) is not True:
                raise ChannelFailure("channel_disabled")  # per-tenant switch (Eldon, 2026-12-05); an error fails closed
        if channel == "whatsapp":
            if self._cfg.whatsapp_enabled is not True:
                raise ChannelFailure("channel_disabled")
            if self._guard(lambda: self._settings.whatsapp_cleared(n.tenant_id)) is not True:
                raise ChannelFailure("tenant_not_cleared")
        consent = self._guard(lambda: self._consent.latest(n.tenant_id, n.user_id, channel, PURPOSE))
        if consent is None or (consent.tenant_id, consent.user_id, consent.channel) != (n.tenant_id, n.user_id, channel):
            raise ChannelFailure("no_consent")
        if consent.purpose != PURPOSE or consent.granted_by != n.user_id:
            raise ChannelFailure("no_consent")  # a consent given by an admin for a staff member is refused
        if not _finite(consent.granted_at) or consent.granted_at > now:
            raise ChannelFailure("no_consent")
        if not (isinstance(consent.consent_id, str) and _REF.fullmatch(consent.consent_id)):
            raise ChannelFailure("no_consent")  # no send without a consent id to link it to (PDPL accountability)
        ctx["consent_id"] = consent.consent_id
        if consent.revoked_at is not None:
            raise ChannelFailure("consent_revoked")
        if not (type(consent.text_version) is str and _REF.fullmatch(consent.text_version)):
            raise ChannelFailure("no_consent")  # cannot show which consent text the user agreed to
        if type(consent.language) is not str or consent.language not in LOCALES:
            raise ChannelFailure("no_consent")  # nor in which language they read it (design section 9)
        b = self._guard(lambda: self._bindings.get(n.tenant_id, n.user_id, channel))
        if b is None or b.active is not True or (b.tenant_id, b.user_id, b.channel) != (n.tenant_id, n.user_id, channel):
            raise ChannelFailure("no_binding")
        if not _finite(b.verified_at) or b.verified_at > now or now - b.verified_at > self._cfg.binding_max_age:
            raise ChannelFailure("binding_expired")  # a binding verified in the future is bad data: re-verify
        a = b.address  # the one store field that leaves for the provider: bad data refuses before claim and spend
        if not (isinstance(a, str) and 0 < len(a) <= self._cfg.address_max_len and a.isprintable() and " " not in a):
            raise ChannelFailure("no_binding")
        link = f"https://{self._cfg.platform_domain}/n/{n.link_id}"
        text = render_template(n.kind, n.locale, n.count, link, self._cfg.catalog_dir)
        lint_text(text, self._cfg.platform_domain, link=link)
        return Outbound(channel, n.kind, n.locale, text, link, b.address)

    @staticmethod
    def _guard(fn):
        try:
            return fn()
        except Exception:
            raise ChannelFailure("store_unavailable") from None

    def _write_audit(self, n, channel, attempt_id, text, outcome, message_id, consent_id=None, strict=False,
                     cost=None, clamped=False):
        try:
            event = {"event": "channel.notification", "direction": "out", "attempt_id": attempt_id,
                     "at": self._clock(), "tenant_id": n.tenant_id, "user_id": n.user_id, "event_id": n.event_id,
                     "channel": channel, "consent_id": consent_id, "template_id": n.kind, "locale": n.locale,
                     "outcome": outcome, "message_id": message_id,
                     "content_sha256": hashlib.sha256(text.encode()).hexdigest()}
            if cost is not None:
                event["cost_units"] = cost
            if clamped:
                event["cost_clamped"] = True
            if self._audit(event) is False:
                raise ChannelFailure("audit_unavailable")
        except Exception:
            if strict:
                raise ChannelFailure("audit_unavailable") from None
