"""Channel service (OPR-015): push first, WhatsApp opt-in behind a flag; notification only, never an authority.

Per channel, in order: valid notification, channel flag, tenant clearance, user consent (given by the user, not
revoked, not in the future, with its text version and language), verified binding (literal-true active, not expired, not verified in the future), render
and lint, address and send guards (below), adapter present, idempotency claim on (tenant, event, user, channel), WhatsApp budget reservation, mandatory
"attempt" audit, send. Times from stores and the clock must be finite numbers, else the channel refuses. Any missing fact, store fault, audit fault or adapter fault before the
send refuses, is audited when the audit is up, and nothing is sent (fail closed). Once the provider accepted the
message the result is always "sent": a failed spend update is audited as `spend_record_failed`, never turned into a
refusal. A reservation is released when the attempt audit fails (nothing was sent); a unit reserved for a send that
then fails at the provider stays spent (the cap errs low, never high). A claim is released when the channel refuses
before the send (nothing went out, so a redelivery may try again) and kept once a send was attempted, so a redelivered
event is sent at most once per user and channel. A row written after a send attempt (`sent`, `adapter_failed`,
`spend_record_failed`) is retried, then alerted through the required `AuditAlert` port, then logged at CRITICAL; it
never changes the result and never causes a second send. Each `Outbound` carries the attempt id as the provider
idempotency key. Push has its own literal-true flag (`push_enabled`, default off) and a per-tenant switch (`TenantSettings.push_enabled`, literal True only). Push is always tried
first and is not blocked by a WhatsApp refusal; whether WhatsApp should go only when push is refused is design
section 12 question 9, and the flag stays off until it is answered. There is no approve, decide or inbound path
here; inbound Q&A is a later row. `tenant_id` must come from the verified event envelope (design section 13).

Send guards, all before the claim: the address must fit its channel, a push host must be on the stored allow-list, the
stored time limit must be readable, and the adapter must declare that it never follows redirects. A send that passes
its limit is "unknown": neither sent nor refused. Its claim and reservation are kept, so nothing sends it again; an
acceptance that comes later only adds a `sent_late` row and its cost. Both rows are retried and alerted like `sent`."""
from __future__ import annotations

import dataclasses
import hashlib
import logging
import math
import re
import uuid
from dataclasses import dataclass
from threading import Event, Lock, Thread

from .errors import OUTCOME_UNKNOWN, ChannelFailure
from .models import CHANNELS, KINDS, LOCALES, PURPOSE, Delivery, Notification, Outbound
from .templates import lint_text, render_template

_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")
_REF = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_HOST = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")
_LOG = logging.getLogger("seshna.channels")
EXPECTED_WHATSAPP_COST = 1  # units reserved before a WhatsApp send until provider rates exist
MAX_SEND_SECONDS = 10  # placeholder: a stored send limit above it is refused as bad configuration
MAX_OVERDUE_SENDS = 50  # placeholder, per process and channel: sends past their limit whose adapter is still running
_PHONE = re.compile(r"\+[1-9][0-9]{6,14}")  # E.164: country code first, at most 15 digits
# A DNS name whose last label starts with a letter: no IP address in any notation, no single label, no punycode.
_NAME = r"(?!(?:[^@]*\.)?xn--)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])"
_PUSH_HOST = re.compile(_NAME)
_EMAIL = re.compile(r"(?=.{1,254}\Z)(?=[^@]{1,64}@)[a-z0-9_%+'-]+(?:\.[a-z0-9_%+'-]+)*@" + _NAME, re.IGNORECASE)
_ENDPOINT = re.compile(r"https://([a-z0-9.-]+)(?::443)?(/[a-z0-9._~!$&'()*+,;=:@%/?-]*)", re.IGNORECASE)


def _finite(v) -> bool:
    return type(v) in (int, float) and math.isfinite(v)


def check_address(channel: str, address, push_hosts) -> str:
    """The address to hand to the adapter, or `no_binding`. One strict pattern per channel over plain ASCII, so no
    parser can read another host or recipient into it; a push endpoint comes back rebuilt from the checked parts."""
    if isinstance(address, str) and address.isascii():
        if channel == "whatsapp" and _PHONE.fullmatch(address):
            return address
        if channel == "email" and _EMAIL.fullmatch(address):
            return address
        if channel == "push" and (m := _ENDPOINT.fullmatch(address)):
            host = m[1].lower().removesuffix(".")
            if host not in push_hosts:
                raise ChannelFailure("no_binding", "push_host")
            return f"https://{host}{m[2]}"
    raise ChannelFailure("no_binding", "address_format")


@dataclass(frozen=True)
class ChannelConfig:
    platform_domain: str
    whatsapp_enabled: bool = False  # the flag; off until founders answer design section 12
    push_enabled: bool = False  # push has its own off switch (literal True), off until the first real adapter
    binding_max_age: float = 90 * 86400  # placeholder from design section 5.4
    catalog_dir: str | None = None  # web catalog folder; None means web/app/messages in this repo
    whatsapp_max_cost_units: int = 10  # placeholder: a provider-reported WhatsApp cost above it is flagged, not cut
    address_max_len: int = 2048  # placeholder limit on a binding address; each adapter adds its own format check
    audit_retries: int = 3  # placeholder: tries for a row written after a send attempt before the alert (1 to 10)

    def __post_init__(self):
        cap = self.whatsapp_max_cost_units
        if type(cap) is not int or cap < 1:
            raise ValueError("whatsapp_max_cost_units must be a positive int")
        if type(self.address_max_len) is not int or self.address_max_len < 1:
            raise ValueError("address_max_len must be a positive int")
        if type(self.audit_retries) is not int or not 1 <= self.audit_retries <= 10:
            raise ValueError("audit_retries must be an int from 1 to 10")
        if not (isinstance(self.platform_domain, str) and _HOST.fullmatch(self.platform_domain)):
            raise ValueError("platform_domain must be a lower-case host name")  # fail at start-up, not per send


class ChannelService:
    def __init__(self, config, adapters, consent, bindings, settings, audit, clock, spend, claims, guards, alert):
        # spend: BudgetStore port, required. Missing or faulty means every WhatsApp send is budget_exhausted.
        # claims: ClaimStore port, required. Missing or faulty means every send is store_unavailable.
        # guards: SendGuards port, required. Missing or faulty means every send is store_unavailable.
        # audit: AuditSink; it must raise on failure, and a return of False counts as a failure.
        # alert: AuditAlert port, required and callable (checked here, at start-up): a row lost after a send attempt
        # is retried `audit_retries` times, then alerted, then logged at CRITICAL; it is never silently dropped.
        if not callable(alert) or alert is audit:
            raise TypeError("alert must be a callable AuditAlert other than the audit sink")
        self._alert = alert
        self._cfg, self._adapters = config, dict(adapters)
        self._consent, self._bindings, self._settings = consent, bindings, settings
        self._audit, self._clock, self._spend, self._claims = audit, clock, spend, claims
        self._guards, self._overdue, self._overdue_lock = guards, dict.fromkeys(CHANNELS, 0), Lock()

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
            msg = dataclasses.replace(self._prepare(n, channel, ctx), idempotency_key=attempt_id)
            adapter = self._adapters.get(channel)
            if adapter is None or getattr(adapter, "channel", None) != channel:
                raise ChannelFailure("adapter_failed")
            if getattr(adapter, "follows_redirects", None) is not False:
                raise ChannelFailure("adapter_failed", "redirects_not_refused")
            if self._overdue[channel] >= MAX_OVERDUE_SENDS:  # a stuck provider must not pile up threads
                raise ChannelFailure("adapter_failed", "sends_overdue")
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
                self._write_audit(n, channel, attempt_id, "", code, None, ctx.get("consent_id"),
                                  detail=getattr(e, "detail", None))
            return Delivery(channel, "refused", code)
        return self._send(n, channel, attempt_id, msg, adapter, ctx["limit"], reserved, ctx.get("consent_id"))

    def _send(self, n, channel, attempt_id, msg, adapter, limit, reserved, consent_id) -> Delivery:
        """Runs the adapter on its own thread and waits at most `limit` seconds. `lock` decides once, for both threads,
        whether the answer came in time: either the waiting side records it, or the send is recorded as unknown and the
        answer is late. The unknown row is written under the lock, so it always comes before a `sent_late` row."""
        lock, done, answers, late = Lock(), Event(), [], []

        def run():
            try:
                answer = ("sent", adapter.send(msg))
            except BaseException as e:  # provider detail never leaves, not even the exception type
                sure = isinstance(e, Exception) and not isinstance(e, TimeoutError)
                answer = ("adapter_failed" if sure else OUTCOME_UNKNOWN, None)
            with lock:
                if not late:
                    answers.append(answer)
                    return done.set()
            try:
                if answer[0] == "sent":  # a late error proves nothing, so the outcome stays unknown
                    self._record_sent(n, channel, attempt_id, msg, answer[1], reserved, consent_id, "sent_late")
            except BaseException:  # the row was alerted or logged by `_write_durable`; nobody waits on this thread
                pass
            finally:
                with self._overdue_lock:
                    self._overdue[channel] -= 1

        interrupt = None
        try:
            Thread(target=run, name="channel-send", daemon=True).start()
            done.wait(limit)
        except RuntimeError:  # the thread could not start, so nothing was sent
            answers.append(("adapter_failed", None))
        except BaseException as e:  # e.g. cancellation: record what is known, then let it through
            interrupt = e
        with lock:
            if not answers:
                late.append(True)
                with self._overdue_lock:
                    self._overdue[channel] += 1
            outcome, result = answers[0] if answers else (OUTCOME_UNKNOWN, None)
            if outcome != "sent":
                self._write_durable(n, channel, attempt_id, msg.text, outcome, None, consent_id)
        if outcome == "sent":
            delivery = self._record_sent(n, channel, attempt_id, msg, result, reserved, consent_id)
        else:
            delivery = Delivery(channel, "unknown" if outcome == OUTCOME_UNKNOWN else "refused", outcome)
        if interrupt is not None:
            raise interrupt
        return delivery

    def _record_sent(self, n, channel, attempt_id, msg, result, reserved, consent_id, outcome="sent") -> Delivery:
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
        extra = cost - reserved if channel == "whatsapp" else 0
        charge_failed = extra > 0  # stays True unless the charge completes, so an interrupt in it is recorded too
        try:
            if extra > 0:  # charged before the audit rows, so a slow or dying audit path never leaves the budget low
                try:
                    self._spend.charge(n.tenant_id, extra)
                    charge_failed = False
                except Exception:
                    pass
        finally:  # the message is out: the sent row is written even when an interrupt propagates from the charge
            try:
                self._write_durable(n, channel, attempt_id, msg.text, outcome, mid, consent_id, cost=cost,
                                    clamped=clamped)
            finally:  # also when an interrupt propagates from the sent row
                if charge_failed:
                    self._write_durable(n, channel, attempt_id, msg.text, "spend_record_failed", mid, consent_id,
                                        cost=extra)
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
            raise ChannelFailure("no_binding", "address_format")
        address = check_address(channel, a, self._push_hosts() if channel == "push" else ())
        ctx["limit"] = self._send_limit(channel)
        link = f"https://{self._cfg.platform_domain}/n/{n.link_id}"
        text = render_template(n.kind, n.locale, n.count, link, self._cfg.catalog_dir)
        lint_text(text, self._cfg.platform_domain, link=link)
        return Outbound(channel, n.kind, n.locale, text, link, address)

    def _push_hosts(self):
        """The stored allow-list. One bad entry refuses the whole list: it is damaged or was never reviewed."""
        try:
            hosts = self._guards.push_hosts()
            if type(hosts) in (list, tuple, set, frozenset) and hosts and all(
                    isinstance(h, str) and _PUSH_HOST.fullmatch(h) for h in hosts):
                return frozenset(hosts)
        except Exception:
            pass
        raise ChannelFailure("store_unavailable", "push_hosts_unreadable")

    def _send_limit(self, channel: str):
        try:
            seconds = self._guards.send_seconds(channel)
            if _finite(seconds) and 0 < seconds <= MAX_SEND_SECONDS:
                return seconds
        except Exception:
            pass
        raise ChannelFailure("store_unavailable", "send_limit_unreadable")

    @staticmethod
    def _guard(fn):
        try:
            return fn()
        except Exception:
            raise ChannelFailure("store_unavailable") from None

    def _event(self, n, channel, attempt_id, text, outcome, message_id, consent_id, cost, clamped, at):
        event = {"event": "channel.notification", "direction": "out", "attempt_id": attempt_id,
                 "at": at, "tenant_id": n.tenant_id, "user_id": n.user_id, "event_id": n.event_id,
                 "channel": channel, "consent_id": consent_id, "template_id": n.kind, "locale": n.locale,
                 "outcome": outcome, "message_id": message_id,
                 "content_sha256": hashlib.sha256(text.encode()).hexdigest()}
        if cost is not None:
            event["cost_units"] = cost
        if clamped:
            event["cost_clamped"] = True
        return event

    def _write_audit(self, n, channel, attempt_id, text, outcome, message_id, consent_id=None, strict=False,
                     cost=None, clamped=False, detail=None):
        try:
            event = self._event(n, channel, attempt_id, text, outcome, message_id, consent_id, cost, clamped,
                                self._clock())
            if detail is not None:
                event["detail"] = detail
            if self._audit(event) is False:
                raise ChannelFailure("audit_unavailable")
        except Exception:
            if strict:
                raise ChannelFailure("audit_unavailable") from None

    def _write_durable(self, n, channel, attempt_id, text, outcome, message_id, consent_id=None, cost=None,
                       clamped=False) -> None:
        """A row written after a send attempt: the message may be out, so the row must not be lost and nothing here
        may raise. The same row (same `attempt_id`, `outcome` and `at`) is tried `audit_retries` times, so a sink
        that wrote but then failed leaves duplicates a reader de-duplicates on (`attempt_id`, `outcome`). After the
        last failure the row goes to the alert port; if that fails too, a CRITICAL log names the ids. The send, the
        claim and the budget are never touched here, so a lost row never causes a second send."""
        try:
            at, at_ok = self._clock(), True
            if not _finite(at):
                at, at_ok = None, False
        except Exception:
            at, at_ok = None, False
        try:
            event = self._event(n, channel, attempt_id, text, outcome, message_id, consent_id, cost, clamped, at)
            if not at_ok:
                event["at_unavailable"] = True
        except Exception:  # cannot happen for a validated notification; keep the validated ids
            event = {"event": "channel.notification", "direction": "out", "attempt_id": attempt_id, "at": at,
                     "tenant_id": n.tenant_id, "user_id": n.user_id, "event_id": n.event_id, "channel": channel,
                     "outcome": outcome, "message_id": message_id, "row_incomplete": True}
        tries, interrupt = self._cfg.audit_retries, None
        for _ in range(tries):
            try:
                if self._audit(dict(event)) is not False:
                    return
            except Exception:
                pass
            except BaseException as e:  # e.g. cancellation: still alert or log the row, then let it through
                interrupt = e
                break
        handed = False
        try:  # only a literal True counts as handed over
            handed = self._alert({"event": "channel.audit_lost", "reason": "audit_row_lost", "tries": tries,
                                  "row": dict(event)}) is True
        except Exception:
            pass
        except BaseException as e:
            interrupt = interrupt or e
        if handed:
            if interrupt is not None:
                raise interrupt
            return
        _LOG.critical("channel audit row lost and alert failed: attempt_id=%s outcome=%s channel=%s tenant_id=%s "
                      "event_id=%s message_id=%s", attempt_id, outcome, channel, event.get("tenant_id"),
                      event.get("event_id"), event.get("message_id"))
        if interrupt is not None:
            raise interrupt
