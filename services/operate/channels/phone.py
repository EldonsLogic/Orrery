"""Opt-in: a signed-in person agrees, proves that a phone is theirs, and can end it at any time (OPR-015, design
sections 5 and 9; ADR-0151).

A phone number is an address and not an identity. It counts for a person once they entered, in their own signed-in
session, the code that was sent to it: six digits, one per opt-in, for ten minutes and five tries. Consent and link are
written in that one step and never without each other. The link then counts only while the person's membership stays the
one it was made under.

Ending is easier than starting: withdrawing needs only a session, and a STOP only the phone. Both end the consent, the
link and every open opt-in at once and wipe the number."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid

from .errors import ChannelFailure, PersonRefused
from .models import CHANNELS, LOCALES, PURPOSE, Offer
from .service import audit_written, critical, is_phone
from .templates import CONSENT_VERSIONS, consent_text

_CODE = re.compile(r"[0-9]{6}")
# Placeholders. A guesser gets at most CODES_PER_PERSON * CODE_TRIES tries a day against a million codes, and the owner of
# a number at most CODES_PER_NUMBER messages a day, from every company together.
CODE_MINUTES, CODE_TRIES, OFFER_SECONDS = 10, 5, 3600
CODES_PER_PERSON, CODES_PER_NUMBER = 5, 3
CHANNEL = "whatsapp"  # a push link needs no code; it comes with the push adapter


class AddressVault:
    """Numbers at rest: sealed by the key service, plus a keyed hash to find one. `lookup_key` comes from the secret store
    and is never logged or stored next to the hashes; a code is hashed with it too, because six digits have too few
    values for a plain hash. Changing the key breaks every stored hash, STOP included, so that needs a re-hash first."""

    def __init__(self, box, lookup_key: bytes) -> None:
        if type(lookup_key) is not bytes or len(lookup_key) < 32:
            raise ValueError("lookup_key must be at least 32 bytes")
        self._box, self._key = box, lookup_key

    def seal(self, address: str, tenant_id: str, user_id: str, channel: str) -> bytes:
        return self._box.seal(address.encode(), f"channel-address:{channel}:{tenant_id}/{user_id}")

    def open(self, sealed: bytes, tenant_id: str, user_id: str, channel: str) -> str:
        return self._box.open(sealed, f"channel-address:{channel}:{tenant_id}/{user_id}").decode()

    def lookup(self, channel: str, address: str) -> str:
        return self._hash("address", channel, address)

    def code(self, opt_in_id: str, code: str) -> str:
        return self._hash("code", opt_in_id, code)

    def _hash(self, *parts: str) -> str:
        return hmac.new(self._key, "\n".join(parts).encode(), hashlib.sha256).hexdigest()


class PhoneOptIn:
    def __init__(self, people, store, channels, audit, clock, *, link_age: float, catalog_dir: str | None = None):
        # people: People. store: OptInStore. channels: ChannelService, which sends the code behind its own guards.
        # link_age: `ChannelConfig.binding_max_age`, after which a link no longer keeps its number from somebody else.
        self._people, self._store, self._channels = people, store, channels
        self._audit, self._clock, self._link_age, self._catalog = audit, clock, link_age, catalog_dir

    def offer(self, claims, locale: str) -> Offer:
        """The text the person is about to agree to. Its version and language are written down here and now."""
        person = self._people.signed_in(claims)
        try:
            self._channels.check_open(CHANNEL, person.tenant_id)
        except ChannelFailure:
            raise PersonRefused("not_offered") from None
        locale = locale if locale in LOCALES else "ar"
        version, opt_in_id = CONSENT_VERSIONS[CHANNEL][-1], secrets.token_urlsafe(24)
        text = self._try(lambda: consent_text(CHANNEL, version, locale, self._catalog))
        self._try(lambda: self._store.start(person, opt_in_id, CHANNEL, version, locale))
        return Offer(opt_in_id, version, locale, text)

    def send_code(self, claims, opt_in_id: str, phone: str, locale: str) -> None:
        """The person agreed and entered a number. Needs a recent sign-in with a second factor."""
        person = self._people.signed_in(claims, fresh=True)
        if not is_phone(phone):
            raise PersonRefused("phone_format")
        locale, code = locale if locale in LOCALES else "ar", f"{secrets.randbelow(10 ** 6):06d}"
        answer = self._try(lambda: self._store.set_code(
            person, opt_in_id, CHANNEL, phone, code, valid=CODE_MINUTES * 60, offer_age=OFFER_SECONDS,
            per_person=CODES_PER_PERSON, per_number=CODES_PER_NUMBER))
        if answer != "ok":
            self._log(person.tenant_id, person.user_id, f"code_{'limited' if answer == 'limited' else 'refused'}")
            raise PersonRefused("too_many_codes" if answer == "limited" else "code_closed")
        sent = self._channels.send_code(person.tenant_id, person.user_id, opt_in_id, phone, code, locale, CODE_MINUTES)
        if sent.status == "refused":  # an unknown one may have arrived: the person can still enter it
            raise PersonRefused("code_not_sent")

    def confirm(self, claims, opt_in_id: str, code: str) -> None:
        """The code links the phone to this person, once. No link without its audit row."""
        person, consent_id = self._people.signed_in(claims), str(uuid.uuid4())
        if type(code) is not str or not _CODE.fullmatch(code):
            raise PersonRefused("code_wrong")

        def ask():
            return self._store.confirm(person, opt_in_id, code, consent_id, PURPOSE, tries=CODE_TRIES,
                                       link_age=self._link_age)

        answer = self._try(ask)
        if answer == "taken" and self._try(lambda: self._holder_left(person, opt_in_id)):
            answer = self._try(ask)
        if answer != "ok":
            self._log(person.tenant_id, person.user_id, f"confirm_{answer if answer in ('wrong', 'taken') else 'gone'}")
            raise PersonRefused({"wrong": "code_wrong", "taken": "phone_taken"}.get(answer, "code_closed"))
        if not self._log(person.tenant_id, person.user_id, "linked", consent_id):
            self._try(lambda: self._store.close(person.tenant_id, person.user_id, CHANNEL, "audit_unavailable"))
            raise PersonRefused("try_again")

    def _holder_left(self, person, opt_in_id) -> bool:
        """The proven number still belongs to a link that counts for nobody: its person left. End it, so the number goes
        to the person who holds the phone now. A holder who is still a member keeps it."""
        h = self._store.holder(person, opt_in_id)
        if h is None:
            return True  # gone in the meantime
        if self._people.member_version(h.tenant_id, h.user_id) == h.member_version:
            return False
        self._store.close(h.tenant_id, h.user_id, CHANNEL, "membership_ended")
        self._log(h.tenant_id, h.user_id, "membership_ended")
        return True

    def withdraw(self, claims, channel: str) -> None:
        """From the settings screen. It holds from the moment this returns, whatever the audit does."""
        person = self._people.signed_in(claims)
        if channel not in CHANNELS:
            raise PersonRefused("try_again")
        self._try(lambda: self._store.close(person.tenant_id, person.user_id, channel, "withdrawn"))
        self._log(person.tenant_id, person.user_id, "withdrawn", channel=channel)

    def stop(self, phone: str) -> None:
        """A STOP from this number. The inbound webhook calls it, after its signature check, for a message that the
        messaging connector's `sanitise` flags `opt_out_keyword`. It raises when the store fails, so that the webhook
        answers with an error and the provider sends the STOP again."""
        if not is_phone(phone):
            raise ValueError("not a phone number")
        for tenant_id, user_id in self._store.stop(CHANNEL, phone):
            self._log(tenant_id, user_id, "stopped")

    def leave(self, tenant_id: str, user_id: str) -> None:
        """For whoever ends a membership: wipes the numbers and empties the inbox now. The links stopped counting with
        the membership already, so a call that fails sends nothing; it raises and is repeated."""
        self._store.close(tenant_id, user_id, None, "membership_ended")
        self._log(tenant_id, user_id, "membership_ended", channel=None)

    @staticmethod
    def _try(step):
        try:
            return step()
        except PersonRefused:
            raise
        except Exception:
            raise PersonRefused("try_again") from None

    def _log(self, tenant_id, user_id, outcome, consent_id=None, channel=CHANNEL) -> bool:
        """One audit row: ids and a word, no number and no code. A row that is refused is logged at CRITICAL."""
        try:
            if audit_written(self._audit({
                    "event": "channel.opt_in", "at": self._clock(), "tenant_id": tenant_id, "user_id": user_id,
                    "channel": channel, "outcome": outcome, "consent_id": consent_id})):
                return True
        except Exception:
            pass
        critical("channel opt-in audit row lost: outcome=%s channel=%s tenant_id=%s user_id=%s consent_id=%s",
                 outcome, channel, tenant_id, user_id, consent_id)
        return False
