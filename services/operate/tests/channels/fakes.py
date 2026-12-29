"""In-memory test doubles of the channel ports (OPR-015). Test-only: they live outside the `channels` package so no
production wiring can import them. No network, no secrets. `test_channels_store_contract.py` holds the stores here and
the PostgreSQL ones to the same tests."""
from __future__ import annotations

import dataclasses
import hashlib
import hmac
from datetime import datetime, timezone
from threading import RLock

from channels.errors import PersonRefused
from channels.models import CHANNELS, Binding, Consent, InboxItem, Outbound, Person, SendResult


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

    def grant(self, tenant_id, user_id, channel, purpose, now: float, *, text_version, language,
              consent_id=None) -> Consent:
        c = Consent(consent_id or f"consent-{len(self.history) + 1}", tenant_id, user_id, channel, purpose, now, granted_by=user_id,
                    text_version=text_version, language=language)
        self.history.append(c)
        self._rows[(tenant_id, user_id, channel, purpose)] = c
        return c

    def revoke(self, tenant_id, user_id, channel, purpose, now: float) -> None:
        for i, c in enumerate(self.history):  # every open grant of the key, not only the newest
            if (c.tenant_id, c.user_id, c.channel, c.purpose) == (tenant_id, user_id, channel, purpose) \
                    and c.revoked_at is None:
                self.history[i] = dataclasses.replace(c, revoked_at=now)
        key = (tenant_id, user_id, channel, purpose)
        if key in self._rows:
            self._rows[key] = dataclasses.replace(self._rows[key], revoked_at=self._rows[key].revoked_at or now)

    def latest(self, tenant_id, user_id, channel, purpose):
        if self.fail:
            raise OSError("store down")
        return self._rows.get((tenant_id, user_id, channel, purpose))


class MemoryBindingStore:
    def __init__(self):
        self._rows: dict[tuple, Binding] = {}
        self.fail = False

    def bind(self, tenant_id, user_id, channel, address, now: float, member_version: int = 1,
             roles=("sales",)) -> Binding:
        b = Binding(tenant_id, user_id, channel, address, now, True, member_version, frozenset(roles))
        self._rows[(tenant_id, user_id, channel)] = b
        return b

    def revoke(self, tenant_id, user_id, channel) -> None:
        self._rows.pop((tenant_id, user_id, channel), None)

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
    """Per-tenant WhatsApp units of the clock's month. `reserve` refuses when used + units would pass the tenant's limit
    (no limit = 0) or the person's share of it. `used` is this month's; the attempts remember their month and person."""

    def __init__(self, limits: dict[str, int] | None = None, clock=lambda: 0.0):
        self.limits, self.clock = dict(limits or {}), clock
        self.months: dict[str, dict[str, int]] = {}
        self.attempts: dict[tuple, dict] = {}
        self.fail_reserve = self.fail_charge = self.fail_release = False
        self._lock = RLock()

    def _month(self) -> str:
        return datetime.fromtimestamp(self.clock(), timezone.utc).strftime("%Y-%m")

    @property
    def used(self) -> dict[str, int]:
        return self.months.setdefault(self._month(), {})

    def _add(self, tenant_id, month, units):
        used = self.months.setdefault(month, {})
        used[tenant_id] = used.get(tenant_id, 0) + units

    def reserve(self, tenant_id: str, attempt_id: str, units: int, user_id: str, person_percent: int):
        if self.fail_reserve:
            raise OSError("budget store down")
        with self._lock:
            a = self.attempts.get((tenant_id, attempt_id))
            if a is not None:
                return not a["released"]
            limit, month = self.limits.get(tenant_id, 0), self._month()
            if self.used.get(tenant_id, 0) + units > limit:
                return False
            mine = sum(a["units"] + a["extra"] for (t, _), a in self.attempts.items()
                       if (t, a.get("user"), a["month"]) == (tenant_id, user_id, month) and not a["released"])
            if mine + units > max(1, limit * person_percent // 100):
                return "person"
            self.attempts[tenant_id, attempt_id] = {"month": month, "user": user_id, "units": units, "extra": 0,
                                                    "released": False}
            self._add(tenant_id, self._month(), units)
            return True

    def charge(self, tenant_id: str, attempt_id: str, units: int) -> None:
        if self.fail_charge:
            raise OSError("budget store down")
        with self._lock:
            a = self.attempts.get((tenant_id, attempt_id))
            if a is None or a["released"] or a["extra"] not in (0, units):
                raise ValueError("no such reservation")
            if not a["extra"]:
                a["extra"] = units
                self._add(tenant_id, a["month"], units)

    def release(self, tenant_id: str, attempt_id: str) -> None:
        if self.fail_release:
            raise OSError("budget store down")
        with self._lock:
            a = self.attempts.setdefault((tenant_id, attempt_id), {"month": "", "units": 0, "extra": 0, "released": True})
            if not a["released"]:
                a["released"] = True
                self._add(tenant_id, a["month"], -a["units"])


class MemoryClaimStore:
    """First claim of (tenant, event, user, channel) wins; later claims return False."""

    def __init__(self):
        self.rows: dict[tuple, str] = {}  # key -> the attempt that holds it
        self.given_back: set[tuple] = set()  # (key, attempt)
        self.fail = False
        self._lock = RLock()

    @property
    def claimed(self) -> set[tuple]:
        return set(self.rows)

    def is_claimed(self, tenant_id: str, event_id: str, user_id: str, channel: str) -> bool:
        if self.fail:
            raise OSError("claim store down")
        return (tenant_id, event_id, user_id, channel) in self.claimed

    def claim(self, tenant_id: str, event_id: str, user_id: str, channel: str, attempt_id: str) -> bool:
        if self.fail:
            raise OSError("claim store down")
        key = (tenant_id, event_id, user_id, channel)
        with self._lock:
            if (key, attempt_id) not in self.given_back:
                self.rows.setdefault(key, attempt_id)
            return self.rows.get(key) == attempt_id

    def release(self, tenant_id: str, event_id: str, user_id: str, channel: str, attempt_id: str) -> None:
        key = (tenant_id, event_id, user_id, channel)
        with self._lock:
            self.given_back.add((key, attempt_id))
            if self.rows.get(key) == attempt_id:
                del self.rows[key]


class XorBox:
    """Stands in for the key service: bound to its context like the real one, and in no way secret."""

    def _pad(self, context, n):
        return hashlib.shake_256(context.encode()).digest(n)

    def seal(self, plaintext: bytes, context: str) -> bytes:
        body = bytes(a ^ b for a, b in zip(plaintext, self._pad(context, len(plaintext))))
        return hmac.new(context.encode(), body, hashlib.sha256).digest() + body

    def open(self, sealed: bytes, context: str) -> bytes:
        tag, body = sealed[:32], sealed[32:]
        if not hmac.compare_digest(tag, hmac.new(context.encode(), body, hashlib.sha256).digest()):
            raise ValueError("wrong context")
        return bytes(a ^ b for a, b in zip(body, self._pad(context, len(body))))


class FakePeople:
    """Members by (tenant, user) with their version and roles; without a version they left, and a paused one is no active
    member. A verified session is the pair itself, or ("fresh", tenant, user)."""

    def __init__(self, members=()):
        self.versions = dict.fromkeys(members, 1)
        self.roles = {m: {"sales"} for m in self.versions}
        self.paused, self.fail = set(), False

    def member(self, tenant_id, user_id):
        if self.fail:
            raise OSError("identity down")
        who = (tenant_id, user_id)
        if who not in self.versions or who in self.paused:
            return None
        return Person(*who, self.versions[who], frozenset(self.roles[who]))

    def has_left(self, tenant_id, user_id):
        if self.fail:
            raise OSError("identity down")
        return (tenant_id, user_id) not in self.versions

    def whose(self, claims):
        if not isinstance(claims, tuple):
            raise PersonRefused("signed_out")
        return claims[-2:]

    def signed_in(self, claims, *, fresh=False):
        person = self.member(*self.whose(claims))
        if person is None:
            raise PersonRefused("signed_out")
        if fresh and claims[0] != "fresh":
            raise PersonRefused("confirm_identity")
        return person


class MemoryOptInStore:
    """Shares the consent and binding doubles, so a confirmed opt-in is what the service then reads."""

    def __init__(self, consent, bindings, inbox, vault, clock):
        self.consent, self.bindings, self.inbox, self.vault, self.clock = consent, bindings, inbox, vault, clock
        self.rows: dict[str, dict] = {}
        self.stopped: dict[tuple, tuple] = {}  # (tenant, user, channel) -> the number whose STOP ended it, and when
        self.opted_out: dict[tuple, float] = {}  # (channel, number) -> when its last STOP came
        self.fail = False
        self._lock = RLock()

    def _mine(self, person, opt_in_id):
        if self.fail:
            raise OSError("store down")
        r = self.rows.get(opt_in_id)
        return r if r and (r["tenant"], r["user"]) == (person.tenant_id, person.user_id) else None

    def start(self, person, opt_in_id, channel, text_version, language, *, keep):
        self._mine(person, opt_in_id)
        with self._lock:
            self.rows.setdefault(opt_in_id, dict(
                tenant=person.tenant_id, user=person.user_id, channel=channel, version=text_version, language=language,
                created=self.clock(), phone=None, code=None, coded=None, until=None, tries=0, wrong=None, consent=None,
                closed=False))
            mine = [k for k, r in self.rows.items() if r["code"] is None and (r["tenant"], r["user"], r["channel"]) == (
                person.tenant_id, person.user_id, channel)]
            for k in sorted(mine, key=lambda k: (k != opt_in_id, -self.rows[k]["created"], k))[keep:]:
                del self.rows[k]

    def is_open(self, person, opt_in_id):
        r = self._mine(person, opt_in_id)
        return r is not None and not r["closed"] and r["phone"] is not None

    def set_code(self, person, opt_in_id, channel, phone, code, *, valid, offer_age, per_person, per_number):
        with self._lock:
            r, now = self._mine(person, opt_in_id), self.clock()
            if r is None or r["closed"] or r["created"] < now - offer_age:
                return "gone"
            if r["code"] is not None:
                if r["code"] != self.vault.code(opt_in_id, code):
                    return "gone"
                return "ok" if r["phone"] else "stopped" if (r["channel"], phone) in self.opted_out else "number_limit"
            day = [x for x in self.rows.values() if x["coded"] is not None and x["coded"] > now - 86400]
            if sum((x["tenant"], x["user"]) == (r["tenant"], r["user"]) for x in day) >= per_person:
                return "person_limit"
            if (r["channel"], phone) in self.opted_out:
                r.update(code=self.vault.code(opt_in_id, code), coded=now, until=0)
                return "stopped"
            if sum(x["phone"] == phone for x in day) >= per_number:
                r.update(code=self.vault.code(opt_in_id, code), coded=now, until=0)
                return "number_limit"
            r.update(phone=phone, code=self.vault.code(opt_in_id, code), coded=now, until=now + valid)
            return "ok"

    def unsent(self, person, opt_in_id):
        with self._lock:
            r = self._mine(person, opt_in_id)
            if r is not None:
                r["closed"] = True
                if not r["tries"] and r["consent"] is None:
                    r["phone"] = None

    def _held_by(self, channel, phone):
        return next((b for (_, _, c), b in self.bindings._rows.items() if c == channel and b.address == phone), None)

    def confirm(self, person, opt_in_id, code, consent_id, purpose, *, tries):
        with self._lock:
            r, now = self._mine(person, opt_in_id), self.clock()
            if r is None:
                return "gone"
            if consent_id in (r["consent"], r["wrong"]):  # this call again
                return "ok" if r["consent"] == consent_id else "wrong"
            if r["closed"] or r["code"] is None or r["until"] <= now or r["tries"] >= tries:
                return "gone"
            if r["code"] != self.vault.code(opt_in_id, code):
                r.update(tries=r["tries"] + 1, wrong=consent_id)
                return "wrong"
            b = self._held_by(r["channel"], r["phone"])
            if b is not None and (b.tenant_id, b.user_id) != (r["tenant"], r["user"]):
                return "taken"
            c = self.consent.grant(r["tenant"], r["user"], r["channel"], purpose, now, text_version=r["version"],
                                   language=r["language"], consent_id=consent_id)
            self.bindings.bind(r["tenant"], r["user"], r["channel"], r["phone"], now, person.member_version, person.roles)
            self.stopped.pop((r["tenant"], r["user"], r["channel"]), None)
            self.stopped = {k: v for k, v in self.stopped.items() if (k[2], v[0]) != (r["channel"], r["phone"])}
            r.update(consent=c.consent_id, closed=True)
            return "ok"

    def holder(self, person, opt_in_id):
        r = self._mine(person, opt_in_id)
        b = None if r is None or r["closed"] else self._held_by(r["channel"], r["phone"])
        return None if b is None else (b.tenant_id, b.user_id)

    def close(self, tenant_id, user_id, channel, reason):
        if self.fail:
            raise OSError("store down")
        with self._lock:
            for r in self.rows.values():
                if (r["tenant"], r["user"]) == (tenant_id, user_id) and channel in (None, r["channel"]):
                    r["closed"] = True
            for c in CHANNELS if channel is None else (channel,):
                for purpose in {x.purpose for x in self.consent.history}:
                    self.consent.revoke(tenant_id, user_id, c, purpose, self.clock())
                self.bindings.revoke(tenant_id, user_id, c)
            if channel is None:
                self.inbox.empty(tenant_id, user_id)
                self.stopped = {k: v for k, v in self.stopped.items() if k[:2] != (tenant_id, user_id)}

    def stop(self, channel, phone):
        if self.fail:
            raise OSError("store down")
        with self._lock:
            self.opted_out[channel, phone] = max(self.clock(), self.opted_out.get((channel, phone), 0))
            for r in self.rows.values():
                if (r["channel"], r["phone"]) == (channel, phone):
                    r["closed"] = True
            b = self._held_by(channel, phone)
            if b is None:
                return [k[:2] for k, (number, _) in self.stopped.items() if (k[2], number) == (channel, phone)]
            self.close(b.tenant_id, b.user_id, channel, "stop")
            self.stopped[b.tenant_id, b.user_id, channel] = (phone, self.clock())
            return [(b.tenant_id, b.user_id)]

    def start_again(self, channel, phone, sent_at):
        if self.fail:
            raise OSError("store down")
        with self._lock:
            if self.opted_out.get((channel, phone), sent_at) < sent_at:
                del self.opted_out[channel, phone]

    def sweep(self, *, opt_in_age, link_kept, link_age):
        now, ended = self.clock(), []
        if not all(age >= 86400 for age in (opt_in_age, link_kept, link_age)):
            raise ValueError("an age under a day")
        self.rows = {k: r for k, r in self.rows.items() if max(r["created"], r["coded"] or 0) >= now - opt_in_age}
        self.inbox.links = {k: v for k, v in self.inbox.links.items() if v["until"] >= now - link_kept}
        self.stopped = {k: v for k, v in self.stopped.items() if v[1] >= now - link_age}
        for b in list(self.bindings._rows.values()):
            if b.verified_at < now - link_age:
                ended.append((b.tenant_id, b.user_id, b.channel))
                self.bindings.revoke(*ended[-1])
                for purpose in {x.purpose for x in self.consent.history}:
                    self.consent.revoke(*ended[-1], purpose, now)
        return ended


class MemoryInboxStore:
    def __init__(self, clock):
        self.clock, self.rows, self.links, self.fail = clock, {}, {}, False
        self._lock = RLock()

    def put(self, tenant_id, user_id, event_id, kind, count, link_hash, valid):
        if self.fail:
            raise OSError("store down")
        key = (tenant_id, user_id, event_id)
        self.rows.setdefault(key, InboxItem(event_id, kind, count, self.clock()))
        self.links.setdefault(link_hash, {"key": key, "until": self.clock() + valid, "used": False})

    def unlink(self, tenant_id, user_id, link_hash):
        if self.fail:
            raise OSError("store down")
        link = self.links.get(link_hash)
        if link and link["key"][:2] == (tenant_id, user_id) and not link["used"]:
            del self.links[link_hash]

    def items(self, person, limit):
        if self.fail:
            raise OSError("store down")
        mine = [i for (t, u, _), i in self.rows.items() if (t, u) == (person.tenant_id, person.user_id)]
        return sorted(mine, key=lambda i: (-i.created_at, i.event_id))[:limit]

    def open(self, person, link_hash):
        if self.fail:
            raise OSError("store down")
        with self._lock:
            link = self.links.get(link_hash)
            if link is None or link["key"][:2] != (person.tenant_id, person.user_id):
                return "unknown", None
            if link["used"] or link["until"] <= self.clock():
                return ("used" if link["used"] else "expired"), None
            link["used"] = True
            item = self.rows[link["key"]]
            item = self.rows[link["key"]] = dataclasses.replace(item, opened_at=item.opened_at or self.clock())
            return "ok", item

    def empty(self, tenant_id, user_id):
        self.rows = {k: v for k, v in self.rows.items() if k[:2] != (tenant_id, user_id)}
        self.links = {k: v for k, v in self.links.items() if v["key"][:2] != (tenant_id, user_id)}
