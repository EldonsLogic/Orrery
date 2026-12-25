"""Channel service (OPR-015): push first, WhatsApp opt-in behind a flag; notification only, never an authority.

Per channel, in order: valid notification, channel flag, tenant clearance, user consent (given by the user, not revoked,
not in the future, a text version that counts and its language), verified binding (literal-true active, made under the
person's membership of now and with no role lost since, not expired, not verified in the future), address and send
guards (below), render and lint, adapter present, idempotency claim on (tenant, event, user, channel), WhatsApp budget
reservation, mandatory "attempt" audit, consent and binding once more, send. A code for an opt-in has no consent and no
link yet: its second look is at the person and at the opt-in. So a withdrawal, a STOP, a lost role or the
end of a membership wins until the send begins; a lost role also ends the link for good. Times from stores and the clock
must be finite numbers, else the channel refuses. Any missing fact, store fault, audit fault or adapter fault before the
send refuses, is audited when the audit is up, and nothing is sent (fail closed). Once the provider accepted the message
in time the result is always "sent" (a later acceptance leaves it "unknown"): a failed spend update is audited as
`spend_record_failed`, never turned into a refusal.

Claim and reservation name their attempt and are given back whenever nothing was sent (a refusal, an exit, a send
thread stopped before it could call the adapter), also when the call that made them failed, so a redelivery may try
again. Once a send was attempted the claim is kept: an event is sent at most once per user and channel. The unit is
kept when the message went out or may have gone out, and given back only for `NotSent`, the adapter's word that it did
not. Any other error of an adapter is "unknown", like a time limit that passed. A row
written after a send attempt (`sent`, `sent_late`, `outcome_unknown`, `adapter_failed`, `spend_record_failed`) is
retried, then alerted through the required `AuditAlert` port, then logged at CRITICAL; it never changes the result and
never causes a second send. Each `Outbound` carries the attempt id as the provider idempotency key. Push has its own
literal-true flag (`push_enabled`, default off) and a per-tenant switch (`TenantSettings.push_enabled`, literal True
only). Push is always tried first and is not blocked by a WhatsApp refusal; whether WhatsApp should go only when push
is refused is design section 12 question 9, and the flag stays off until it is answered. There is no approve, decide
or inbound path here; inbound Q&A is a later row. `tenant_id` must come from the verified event envelope (design
section 13).

Send guards, all before the claim: the address must fit its channel, a push host must be on the stored allow-list, the
stored time limit must be readable, the adapter must declare that it never follows redirects, and the send needs a place
in flight. A send that passes its limit is "unknown": neither sent nor refused. Its claim and reservation are kept, so
nothing sends it again; an acceptance that comes later only adds a `sent_late` row and the cost above the reservation.
A redelivery of an event that was claimed before is a `duplicate`, also where the refusal would otherwise be
`adapter_failed`, `lint_failed`, `template_unavailable` or `store_unavailable`, because its first send may be out; when
the claim store cannot say, those four give `store_unavailable`. Any other refusal, such as a switched-off channel or a
revoked consent, keeps its own code."""
from __future__ import annotations

import dataclasses
import hashlib
import inspect
import logging
import math
import re
import uuid
from dataclasses import dataclass
from threading import Event, Lock, Thread

from .errors import OUTCOME_UNKNOWN, ChannelFailure, NotSent
from .models import CHANNELS, KINDS, LOCALES, PURPOSE, Delivery, Notification, Outbound, Person
from .people import BoundedPeople
from .templates import CONSENT_VERSIONS, lint_text, render_code, render_template

# Refusals whose text says that nothing went out: before one is given, the claim store is asked about an earlier send.
_SAYS_NOT_SENT = frozenset({"adapter_failed", "lint_failed", "template_unavailable", "store_unavailable"})
_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")
_REF = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
_LOG = logging.getLogger("seshna.channels")
EXPECTED_WHATSAPP_COST = 1  # units reserved before a WhatsApp send until provider rates exist
PERSON_BUDGET_PERCENT = 20  # placeholder: what the messages of one person may use of the company's monthly budget
MIN_SEND_SECONDS, MAX_SEND_SECONDS = 1, 10  # placeholders: a stored send limit outside them is bad configuration
# Placeholders, per channel and `ChannelService` (one per process): sends in flight, overdue or not. Each has one thread,
# so this bounds the threads too. One company gets at most its share, so its stuck sends leave places for the others.
MAX_SENDS_IN_FLIGHT, MAX_TENANT_SENDS_IN_FLIGHT = 50, 10
_PHONE = re.compile(r"\+[1-9][0-9]{6,14}")  # E.164: country code first, at most 15 digits
# A DNS name whose last label starts with a letter: no IP address in any notation, no single label, no punycode.
_NAME = r"(?!(?:[^@]*\.)?xn--)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])"
_PUSH_HOST = re.compile(_NAME)
# The only entries that stand for every subdomain, and only when stored: both vendors publish the domain and not the
# names below it (sources: design section 13). Another one is a code change with a review, never stored configuration.
_PUSH_SUFFIXES = (".notify.windows.com", ".push.apple.com")
_EMAIL = re.compile(r"(?=.{1,254}\Z)(?=[^@]{1,64}@)[a-z0-9_+'-]+(?:\.[a-z0-9_+'-]+)*@" + _NAME, re.IGNORECASE)
_ENDPOINT = re.compile(r"https://([a-z0-9.-]+)(?::443)?(/[a-z0-9._~!$&'()*+,;=:@%/?-]*)", re.IGNORECASE)


def _finite(v) -> bool:
    return type(v) in (int, float) and math.isfinite(v)


def _is(value, wanted: str) -> bool:
    """Exactly this text: a store's odd object that only claims to be equal does not count."""
    return type(value) is str and value == wanted


def is_phone(value) -> bool:
    return type(value) is str and _PHONE.fullmatch(value) is not None


def audit_written(answer) -> bool:
    """Whether the audit sink wrote the row. An `async` sink has done nothing yet, and nobody would wait for it."""
    if inspect.isawaitable(answer):
        getattr(answer, "close", lambda: None)()
        return False
    return answer is not False


def critical(message: str, *args) -> BaseException | None:
    """A last-resort log line. A broken log handler or filter changes nothing; an exit from one is returned."""
    try:
        _LOG.critical(message, *args)
    except Exception:
        pass
    except BaseException as e:
        return e
    return None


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
            if not (len(host) <= 253 and _PUSH_HOST.fullmatch(host) and (  # 253: the longest name DNS can carry
                    host in push_hosts or any(s in push_hosts and host.endswith(s) for s in _PUSH_SUFFIXES))):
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
        if not (_finite(self.binding_max_age) and self.binding_max_age > 0):
            raise ValueError("binding_max_age must be a positive number")
        if type(cap) is not int or cap < 1:
            raise ValueError("whatsapp_max_cost_units must be a positive int")
        if type(self.address_max_len) is not int or self.address_max_len < 1:
            raise ValueError("address_max_len must be a positive int")
        if type(self.audit_retries) is not int or not 1 <= self.audit_retries <= 10:
            raise ValueError("audit_retries must be an int from 1 to 10")
        if not (isinstance(self.platform_domain, str) and _HOST.fullmatch(self.platform_domain)):
            raise ValueError("platform_domain must be a lower-case host name")  # fail at start-up, not per send


class ChannelService:
    def __init__(self, config, adapters, consent, bindings, settings, audit, clock, spend, claims, guards, alert,
                 people, links):
        # spend: BudgetStore port, required. Missing or faulty means every WhatsApp send is budget_exhausted.
        # claims: ClaimStore port, required. Missing or faulty means every send is store_unavailable.
        # guards: SendGuards port, required. Missing or faulty means every send is store_unavailable.
        # people: People port, required. Missing or faulty means every send is store_unavailable.
        # links: OptInStore port, required, to end the link of a person who lost a role.
        # audit: AuditSink; it must raise on failure, and a return of False counts as a failure.
        # alert: AuditAlert port, required and callable (checked here, at start-up): a row lost after a send attempt
        # is retried `audit_retries` times, then alerted, then logged at CRITICAL; it is never silently dropped.
        if not callable(alert) or alert == audit:  # `==`: a bound method is a new object each time it is read
            raise TypeError("alert must be a callable AuditAlert other than the audit sink")
        self._alert = alert
        self._cfg, self._adapters = config, dict(adapters)
        self._consent, self._bindings, self._settings = consent, bindings, settings
        self._audit, self._clock, self._spend, self._claims = audit, clock, spend, claims
        self._guards, self._people, self._links = guards, BoundedPeople(people), links
        self._in_flight, self._flight_lock = {}, Lock()  # (channel, tenant_id): sends in flight, never 0

    @property
    def link_age(self) -> float:
        """Seconds that a link counts after its phone was proven."""
        return self._cfg.binding_max_age

    def notify(self, n: Notification) -> tuple[Delivery, ...]:
        if not self.is_valid(n):
            self._audit_invalid(n)
            return tuple(Delivery(c, "refused", "invalid_notification") for c in CHANNELS)
        return tuple(self._one(n, c, self._prepare) for c in CHANNELS)

    def check_open(self, channel: str, tenant_id: str) -> None:
        """Raises ChannelFailure unless the platform and this company have the channel switched on."""
        if channel == "push":
            if self._cfg.push_enabled is not True:
                raise ChannelFailure("channel_disabled")
            if self._guard(lambda: self._settings.push_enabled(tenant_id)) is not True:
                raise ChannelFailure("channel_disabled")  # per-tenant switch (Eldon, 2026-12-05); an error fails closed
        if channel == "whatsapp":
            if self._cfg.whatsapp_enabled is not True:
                raise ChannelFailure("channel_disabled")
            if self._guard(lambda: self._settings.whatsapp_cleared(tenant_id)) is not True:
                raise ChannelFailure("tenant_not_cleared")

    def send_code(self, person: Person, opt_in_id: str, phone: str, code: str, locale: str, minutes: int) -> Delivery:
        """The one-time code of a phone opt-in (design section 5), for `PhoneOptIn` only: the person asked for it and has
        no consent or link yet. Every other guard of a notification holds, and one opt-in sends one code. The audit row
        carries the hash of the text without the code, because six digits could be found from a hash."""
        n = Notification(person.tenant_id, person.user_id, "phone_code", 1, "", opt_in_id, locale)

        def prepare(n, channel, ctx):
            if not (locale in LOCALES and all(isinstance(v, str) and _REF.fullmatch(v)
                                              for v in (n.tenant_id, n.user_id, opt_in_id))):
                raise ChannelFailure("invalid_notification")
            self.check_open(channel, n.tenant_id)
            address = check_address(channel, phone, ())
            ctx["limit"] = self._send_limit(channel)
            text = render_code(locale, code, minutes, self._cfg.catalog_dir)
            lint_text(text, self._cfg.platform_domain)
            ctx["audited"] = render_code(locale, "", minutes, self._cfg.catalog_dir)
            ctx["still"] = lambda: self._still_asked(person, opt_in_id)
            return Outbound(channel, n.kind, locale, text, "", address)

        return self._one(n, "whatsapp", prepare)

    def _still_asked(self, person: Person, opt_in_id: str) -> bool:
        """Whether the person is who they were when they asked for the code, and nobody ended the opt-in since. The store
        comes last, because a STOP or a withdrawal is written there and the question before it may take its time."""
        now = self._guard(lambda: self._people.member(person.tenant_id, person.user_id))
        if type(now) is not Person or now.member_version != person.member_version or not person.roles <= now.roles:
            return False
        return self._guard(lambda: self._links.is_open(person, opt_in_id)) is True

    def refuse(self, n: Notification, code: str, detail: str) -> tuple[Delivery, ...]:
        """For a step in front of the channels that failed: every channel refuses, each with its audit row."""
        for c in CHANNELS:
            self._write_audit(n, c, str(uuid.uuid4()), "", code, None, detail=detail)
        return tuple(Delivery(c, "refused", code) for c in CHANNELS)

    def _audit_invalid(self, n) -> None:
        ref = lambda v: v if isinstance(v, str) and _REF.fullmatch(v) else None  # noqa: E731
        try:
            self._audit({"event": "channel.notification", "direction": "out", "outcome": "invalid_notification",
                         "attempt_id": str(uuid.uuid4()), "at": self._clock(),
                         "tenant_id": ref(getattr(n, "tenant_id", None)), "user_id": ref(getattr(n, "user_id", None)),
                         "event_id": ref(getattr(n, "event_id", None))})
        except Exception:
            pass

    @staticmethod
    def is_valid(n) -> bool:
        return (isinstance(n, Notification) and n.kind in KINDS and n.locale in LOCALES
                and type(n.count) is int and 1 <= n.count <= 999
                and all(isinstance(v, str) and _REF.fullmatch(v) for v in (n.tenant_id, n.user_id, n.event_id))
                and isinstance(n.link_id, str) and _ID.fullmatch(n.link_id) is not None)

    def _one(self, n: Notification, channel: str, prepare) -> Delivery:
        attempt_id, reserved, entered, claimed, ctx = str(uuid.uuid4()), 0, False, False, {}
        try:
            msg = dataclasses.replace(prepare(n, channel, ctx), idempotency_key=attempt_id)
            text = ctx.get("audited", msg.text)
            adapter = self._adapters.get(channel)
            if adapter is None or getattr(adapter, "channel", None) != channel:
                raise ChannelFailure("adapter_failed")
            if getattr(adapter, "follows_redirects", None) is not False:
                raise ChannelFailure("adapter_failed", "redirects_not_refused")
            self._enter(channel, n.tenant_id)
            entered = True
            claimed = True  # before the call: one that raises may still have been written, and is given back by attempt
            key = (n.tenant_id, n.event_id, n.user_id, channel)
            if self._guard(lambda: self._claims.claim(*key, attempt_id)) is not True:
                claimed = False
                raise ChannelFailure("duplicate")
            if channel == "whatsapp":
                reserved = EXPECTED_WHATSAPP_COST  # before the call, for the same reason
                fits = self._reserve(n, attempt_id, reserved)
                if fits is not True:
                    share_used = _is(fits, "person")
                    reserved = 0 if fits is False or share_used else reserved  # a clear no reserved nothing
                    raise ChannelFailure("person_share_used" if share_used else "budget_exhausted")
            self._write_audit(n, channel, attempt_id, text, "attempt", None, ctx.get("consent_id"), strict=True)
            if ctx["still"]() is not True:
                raise ChannelFailure("no_binding")  # withdrawn, stopped, left or linked anew since the first look
        except BaseException as e:
            if entered:
                self._leave(channel, n.tenant_id)
            # Nothing was sent, so a redelivery may try again: give back the unit, and the claim if this call holds it.
            _, again = self._give_back(n, channel, attempt_id, reserved, claimed)
            if not isinstance(e, Exception):  # e.g. cancellation; it goes on, whatever the give-back met
                raise
            if again is not None:
                raise again
            # Only our own refusals carry a detail: an attribute of a library's exception may hold an address.
            code, detail = (e.code, e.detail) if isinstance(e, ChannelFailure) else ("store_unavailable", None)
            if not claimed and not entered and code in _SAYS_NOT_SENT:  # once entered, only the claim can have failed
                code, detail = self._if_claimed_before(n, channel, code, detail)
            if code != "audit_unavailable":
                self._write_audit(n, channel, attempt_id, "", code, None, ctx.get("consent_id"), detail=detail)
            return Delivery(channel, "refused", code)
        return self._send(n, channel, attempt_id, msg, text, adapter, ctx["limit"], reserved, ctx.get("consent_id"))

    def _if_claimed_before(self, n, channel, code, detail):
        """The earlier send of a claimed event may be out, so a refusal in `_SAYS_NOT_SENT` turns into `duplicate` on
        its redelivery. When the store cannot say, the refusal names the store and not the delivery."""
        try:
            before = self._claims.is_claimed(n.tenant_id, n.event_id, n.user_id, channel)
        except Exception:
            before = None
        if before is True:
            return "duplicate", None
        return (code if before is False else "store_unavailable"), detail

    def _enter(self, channel, tenant_id) -> None:
        """Take a place in flight before the claim, or refuse. It is kept until the send's thread is done with it."""
        with self._flight_lock:
            mine = self._in_flight.get((channel, tenant_id), 0)
            if mine >= MAX_TENANT_SENDS_IN_FLIGHT:
                raise ChannelFailure("adapter_failed", "tenant_sends_in_flight")
            if sum(v for (c, _), v in self._in_flight.items() if c == channel) >= MAX_SENDS_IN_FLIGHT:
                raise ChannelFailure("adapter_failed", "sends_in_flight")
            self._in_flight[channel, tenant_id] = mine + 1

    def _leave(self, channel, tenant_id) -> None:
        with self._flight_lock:
            left = self._in_flight.pop((channel, tenant_id)) - 1
            if left:
                self._in_flight[channel, tenant_id] = left

    def _send(self, n, channel, attempt_id, msg, text, adapter, limit, reserved, consent_id) -> Delivery:
        """Runs the adapter on its own thread and waits at most `limit` seconds. `lock` decides once, for both threads,
        whether the answer came in time: either the waiting side records it, or the send is recorded as unknown and the
        answer is late. The unknown row is written under the lock, so it always comes before a `sent_late` row. The
        place in flight is given back once: by the thread, or here when the thread never sends. `cancelled` is set only
        while the thread has not begun, under the lock it takes first, so the adapter is then never called and the claim
        and the reserved unit are given back."""
        lock, done = Lock(), Event()
        answer, started, begun, late, cancelled = None, False, False, False, False

        def run():
            nonlocal answer, begun
            with lock:
                if cancelled:  # already recorded as not sent
                    return
                begun = True
            try:
                got = ("sent", adapter.send(msg))
            except BaseException as e:  # provider detail never leaves, not even the exception type
                got = ("adapter_failed" if isinstance(e, NotSent) else OUTCOME_UNKNOWN, None)
            with lock:
                if not late:
                    answer = got
                    self._leave(channel, n.tenant_id)  # before `done`: the caller's next send finds the place free
                    return done.set()
            try:
                if got[0] == "sent":  # a late error proves nothing, so the outcome stays unknown
                    self._record_sent(n, channel, attempt_id, text, got[1], reserved, consent_id, "sent_late")
            except BaseException:  # the row was alerted or logged by `_write_durable`; nobody waits on this thread
                pass
            finally:
                self._leave(channel, n.tenant_id)

        interrupt = None
        try:
            Thread(target=run, name="channel-send", daemon=True).start()  # daemon: a stuck send cannot block an exit
            started = True
            done.wait(limit)
        except Exception:  # e.g. no thread or no memory left; whether the send began is decided below
            pass
        except BaseException as e:  # e.g. cancellation: record what is known, then let it through
            interrupt = e
        with lock:
            if answer is None:  # an exit also stops a thread that has not begun; a time limit does not
                late, cancelled = True, not begun and (not started or interrupt is not None)
                answer = ("adapter_failed" if cancelled else OUTCOME_UNKNOWN, None)
                if cancelled:
                    self._leave(channel, n.tenant_id)
                    reserved, again = self._give_back(n, channel, attempt_id, reserved, claimed=True)
                    interrupt = interrupt or again
            outcome, result = answer
            if outcome == "adapter_failed" and not cancelled:  # it is not out: no unit for it, but the claim stays
                reserved, again = self._give_back(n, channel, attempt_id, reserved, claimed=False)
                interrupt = interrupt or again
            if outcome != "sent":
                self._write_durable(n, channel, attempt_id, text, outcome, None, consent_id, held=reserved)
        if outcome == "sent":
            delivery = self._record_sent(n, channel, attempt_id, text, result, reserved, consent_id)
        else:
            delivery = Delivery(channel, "unknown" if outcome == OUTCOME_UNKNOWN else "refused", outcome)
        if interrupt is not None:
            raise interrupt
        return delivery

    def _record_sent(self, n, channel, attempt_id, text, result, reserved, consent_id, outcome="sent") -> Delivery:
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
                    self._spend.charge(n.tenant_id, attempt_id, extra)
                    charge_failed = False
                except Exception:
                    pass
        finally:  # the message is out: the sent row is written even when an interrupt propagates from the charge
            try:
                self._write_durable(n, channel, attempt_id, text, outcome, mid, consent_id, cost=cost,
                                    clamped=clamped)
            finally:  # also when an interrupt propagates from the sent row
                if charge_failed:
                    self._write_durable(n, channel, attempt_id, text, "spend_record_failed", mid, consent_id,
                                        cost=extra)
        return Delivery(channel, "sent", None, mid)

    def _give_back(self, n, channel, attempt_id, units: int, claimed: bool):
        """Only for a message that is not out. Returns `units`, or 0 once released, and an exit met on the way:
        it does not raise, so one failed step neither stops the other nor hides what the caller is already raising."""
        interrupt = None
        if units:
            try:
                self._spend.release(n.tenant_id, attempt_id)
                units = 0
            except Exception:  # a failed release keeps the unit spent: the cap errs low
                pass
            except BaseException as e:
                interrupt = e
        if claimed:
            try:  # frees this attempt's own claim only
                self._claims.release(n.tenant_id, n.event_id, n.user_id, channel, attempt_id)
            except Exception:  # a claim that cannot be released keeps the event refused: errs towards no double send
                e = critical("channel claim not given back, the message may never be sent: "
                             "tenant=%s event=%s channel=%s", n.tenant_id, n.event_id, channel)
                interrupt = interrupt or e
            except BaseException as e:
                interrupt = interrupt or e
        return units, interrupt

    def _reserve(self, n: Notification, attempt_id: str, units: int):
        try:
            return self._spend.reserve(n.tenant_id, attempt_id, units, n.user_id, PERSON_BUDGET_PERCENT)
        except Exception:  # missing or faulty budget store: no WhatsApp spend without a working cap
            return None

    def _prepare(self, n: Notification, channel: str, ctx: dict) -> Outbound:
        """Run the checks and build the message."""
        self.check_open(channel, n.tenant_id)
        a = self._agreed(n, channel, ctx)
        ctx["still"] = lambda: self._agreed(n, channel, ctx) == a
        address = check_address(channel, a, self._push_hosts() if channel == "push" else ())
        ctx["limit"] = self._send_limit(channel)
        link = f"https://{self._cfg.platform_domain}/n/{n.link_id}"
        text = render_template(n.kind, n.locale, n.count, link, self._cfg.catalog_dir)
        lint_text(text, self._cfg.platform_domain, link=link)
        return Outbound(channel, n.kind, n.locale, text, link, address)

    def _agreed(self, n: Notification, channel: str, ctx: dict) -> str:
        """The stored address of a person who agreed, linked it and is still a member; asked first, and once more right
        before the send. Sets ctx["consent_id"] as soon as consent passes, so later refusals are audited with it."""
        now = self._guard(self._clock)
        if not _finite(now):
            raise ChannelFailure("store_unavailable")
        consent = self._guard(lambda: self._consent.latest(n.tenant_id, n.user_id, channel, PURPOSE))
        if consent is None or not (_is(consent.tenant_id, n.tenant_id) and _is(consent.user_id, n.user_id)
                                   and _is(consent.channel, channel)):
            raise ChannelFailure("no_consent")
        if not (_is(consent.purpose, PURPOSE) and _is(consent.granted_by, n.user_id)):
            raise ChannelFailure("no_consent")  # a consent given by an admin for a staff member is refused
        if not _finite(consent.granted_at) or consent.granted_at > now:
            raise ChannelFailure("no_consent")
        if not (isinstance(consent.consent_id, str) and _REF.fullmatch(consent.consent_id)):
            raise ChannelFailure("no_consent")  # no send without a consent id to link it to (PDPL accountability)
        ctx["consent_id"] = consent.consent_id
        if consent.revoked_at is not None:
            raise ChannelFailure("consent_revoked")
        if type(consent.text_version) is not str or consent.text_version not in CONSENT_VERSIONS[channel]:
            raise ChannelFailure("no_consent")  # no published text that counts for this channel
        if type(consent.language) is not str or consent.language not in LOCALES:
            raise ChannelFailure("no_consent")  # nor in which language they read it (design section 9)
        b = self._guard(lambda: self._bindings.get(n.tenant_id, n.user_id, channel))
        if b is None or b.active is not True or not (_is(b.tenant_id, n.tenant_id) and _is(b.user_id, n.user_id)
                                                     and _is(b.channel, channel)):
            raise ChannelFailure("no_binding")
        person = self._guard(lambda: self._people.member(n.tenant_id, n.user_id))
        if (type(person) is not Person or type(person.member_version) is not int or type(b.member_version) is not int
                or person.member_version != b.member_version):
            raise ChannelFailure("no_binding")  # left, suspended, or every session ended since the phone was linked
        if type(person.roles) is not frozenset or type(b.roles) is not frozenset or not b.roles:
            raise ChannelFailure("no_binding")
        if not b.roles <= person.roles:  # ended here, so that getting the role back does not bring the link back
            self._guard(lambda: self._links.close(n.tenant_id, n.user_id, channel, "role_removed"))
            raise ChannelFailure("no_binding", "role_removed")
        if not _finite(b.verified_at) or b.verified_at > now or now - b.verified_at > self._cfg.binding_max_age:
            raise ChannelFailure("binding_expired")  # a binding verified in the future is bad data: re-verify
        a = b.address  # the one store field that leaves for the provider: bad data refuses before claim and spend
        if not (isinstance(a, str) and 0 < len(a) <= self._cfg.address_max_len and a.isprintable() and " " not in a):
            raise ChannelFailure("no_binding", "address_format")
        return a

    def _push_hosts(self):
        """The stored allow-list. One bad entry refuses the whole list: it is damaged or was never reviewed."""
        try:
            hosts = self._guards.push_hosts()
            if type(hosts) in (list, tuple, set, frozenset):
                hosts = tuple(hosts)  # one copy is both checked and used
                if hosts and all(type(h) is str and (h in _PUSH_SUFFIXES or _PUSH_HOST.fullmatch(h)) for h in hosts):
                    return frozenset(hosts)
        except Exception:
            pass
        raise ChannelFailure("store_unavailable", "push_hosts_unreadable")

    def _send_limit(self, channel: str):
        try:
            seconds = self._guards.send_seconds(channel)
            if _finite(seconds) and MIN_SEND_SECONDS <= seconds <= MAX_SEND_SECONDS:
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
            if not audit_written(self._audit(event)):
                raise ChannelFailure("audit_unavailable")
        except Exception:
            if strict:
                raise ChannelFailure("audit_unavailable") from None

    def _write_durable(self, n, channel, attempt_id, text, outcome, message_id, consent_id=None, cost=None,
                       clamped=False, held=0) -> None:
        """A row written after a send attempt: the message may be out, so the row must not be lost and nothing here
        may raise. The same row (same `attempt_id`, `outcome` and `at`) is tried `audit_retries` times, so a sink
        that wrote but then failed leaves duplicates a reader de-duplicates on (`attempt_id`, `outcome`). After the
        last failure the row goes to the alert port; if that fails too, a CRITICAL log names the ids. The send, the
        claim and the budget are never touched here, so a lost row never causes a second send."""
        interrupt = None
        try:
            at, at_ok = self._clock(), True
            if not _finite(at):
                at, at_ok = None, False
        except BaseException as e:  # an exit too: the row is written first, then the exit goes on
            at, at_ok = None, False
            interrupt = None if isinstance(e, Exception) else e
        try:
            event = self._event(n, channel, attempt_id, text, outcome, message_id, consent_id, cost, clamped, at)
            if not at_ok:
                event["at_unavailable"] = True
            if held:  # the reserved unit stays spent; not `cost_units`, so a sum with a `sent_late` row counts it once
                event["units_reserved"] = held
        except Exception:  # cannot happen for a validated notification; keep the validated ids
            event = {"event": "channel.notification", "direction": "out", "attempt_id": attempt_id, "at": at,
                     "tenant_id": n.tenant_id, "user_id": n.user_id, "event_id": n.event_id, "channel": channel,
                     "outcome": outcome, "message_id": message_id, "row_incomplete": True}
        written, tries = False, 0
        while not written and tries < self._cfg.audit_retries:
            tries += 1
            try:
                written = audit_written(self._audit(dict(event)))
            except Exception:
                pass
            except BaseException as e:  # e.g. cancellation: still alert or log the row, then let it through
                interrupt = interrupt or e
                break
        if not written:
            exit_met = self._row_lost(event, tries)  # on its own line: after an exit too, the row is handed over
            interrupt = interrupt or exit_met
        if interrupt is not None:
            raise interrupt

    def _row_lost(self, event: dict, tries: int) -> BaseException | None:
        """Hand the row to the alert, else log it. Returns an exit met on the way."""
        exit_met = None
        try:  # only a literal True counts as handed over
            if self._alert({"event": "channel.audit_lost", "reason": "audit_row_lost", "tries": tries,
                            "row": dict(event)}) is True:
                return None
        except Exception:
            pass
        except BaseException as e:
            exit_met = e
        logged = critical("channel audit row lost and alert failed: attempt_id=%s outcome=%s channel=%s tenant_id=%s "
                          "user_id=%s event_id=%s message_id=%s at=%s cost_units=%s",
                          *(event.get(k) for k in ("attempt_id", "outcome", "channel", "tenant_id", "user_id",
                                                   "event_id", "message_id", "at", "cost_units")))
        return exit_met or logged
