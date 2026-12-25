"""Opt-in: a signed-in person agrees, proves that a phone is theirs, and can end it at any time (OPR-015, design
sections 5 and 9; ADR-0151).

A phone number is an address and not an identity. It counts for a person once they entered, in their own signed-in
session, the code that was sent to it: six digits, one per opt-in, for ten minutes and five wrong tries. Consent and link
are written in that one step and never without each other. The link then counts only while the person's membership stays
the one it was made under and they keep every role they had then. A number that somebody holds goes to another person
only when its holder has left or has unlinked it.

Ending is easier than starting: withdrawing needs only a session, and a STOP only the phone. Both end the consent, the
link and every open opt-in at once and wipe the number. After a STOP no code goes to that number either, whoever asks,
until a START comes from the phone itself. Then its owner links it like the first time."""
from __future__ import annotations

import hashlib
import hmac
import math
import re
import secrets
import uuid

from .errors import ChannelFailure, PersonRefused
from .models import CHANNELS, LOCALES, PURPOSE, Offer
from .people import BoundedPeople
from .service import audit_written, critical, is_phone
from .templates import CONSENT_VERSIONS, consent_text

_CODE = re.compile(r"[0-9]{6}")
_DIGITS = {start + i: str(i) for start in (0x0660, 0x06F0) for i in range(10)}  # Arabic-Indic, as Arabic keyboards type
# Placeholders, for one day. A person may ask for CODES_PER_PERSON codes, sent or not, so they guess at most CODE_TRIES
# times that many of a million codes. The owner of a number gets at most CODES_PER_NUMBER, from every company together.
CODE_MINUTES, CODE_TRIES, OFFER_SECONDS = 10, 5, 3600
CODES_PER_PERSON, CODES_PER_NUMBER = 5, 3
OPEN_OFFERS = 5  # placeholder: a person's newest offers without a code; an older one has to be asked for again
OPT_IN_KEPT, LINK_KEPT = 2 * 86400, 7 * 86400  # placeholders for `sweep`: seconds after which it removes them
CHANNEL = "whatsapp"  # a push link needs no code; it comes with the push adapter


# Saudi Arabia, the UAE and Egypt dial a 0 before a number at home and never after the country code. With it the code might
# still arrive, but the provider would report the phone without it, and its STOP would not match (UNVERIFIED).
_HOME_ZERO = re.compile(r"\+(?:966|971|20)0")
_BETWEEN = re.compile("[\\s().\u2010-\u2015\u200e\u200f\u202a-\u202e\u2066-\u2069-]+")


def sender_number(value) -> str | None:
    """A number as a provider reports a sender, in the one form that links are stored in: a plus, the country code and the
    number. Providers leave the plus out. One phone has to give one hash, or its STOP finds nothing. This is for senders
    only: with a number that a person typed nobody knows whether the country code is there."""
    if type(value) is not str or len(value) > 64:
        return None
    number = "+" + re.sub(r"\A(?:\+|00)", "", _BETWEEN.sub("", value.translate(_DIGITS)))
    return number if is_phone(number) else None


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
    def __init__(self, people, store, channels, audit, clock, *, catalog_dir: str | None = None):
        # people: People. store: OptInStore. channels: ChannelService, which sends the code behind its own guards.
        self._people, self._store, self._channels = BoundedPeople(people), store, channels
        self._audit, self._clock, self._catalog = audit, clock, catalog_dir

    def _member(self, claims, *, fresh: bool = False):
        person = self._try(lambda: self._people.signed_in(claims, fresh=fresh))
        if not person.roles:
            raise PersonRefused("no_role")
        return person

    def offer(self, claims, locale: str) -> Offer:
        """The text the person is about to agree to. Its version and language are written down here and now."""
        person = self._member(claims)
        try:
            self._channels.check_open(CHANNEL, person.tenant_id)
        except ChannelFailure:
            raise PersonRefused("not_offered") from None
        locale = locale if locale in LOCALES else "ar"
        version, opt_in_id = CONSENT_VERSIONS[CHANNEL][-1], secrets.token_urlsafe(24)
        text = self._try(lambda: consent_text(CHANNEL, version, locale, self._catalog))
        self._try(lambda: self._store.start(person, opt_in_id, CHANNEL, version, locale, keep=OPEN_OFFERS))
        return Offer(opt_in_id, version, locale, text)

    def send_code(self, claims, opt_in_id: str, phone: str, locale: str) -> None:
        """The person agreed and entered a number. Needs a recent sign-in with a second factor."""
        person = self._member(claims, fresh=True)
        phone = phone.translate(_DIGITS) if type(phone) is str else phone
        if not is_phone(phone) or _HOME_ZERO.match(phone):
            raise PersonRefused("phone_format")
        locale, code = locale if locale in LOCALES else "ar", f"{secrets.randbelow(10 ** 6):06d}"
        answer = self._try(lambda: self._store.set_code(
            person, opt_in_id, CHANNEL, phone, code, valid=CODE_MINUTES * 60, offer_age=OFFER_SECONDS,
            per_person=CODES_PER_PERSON, per_number=CODES_PER_NUMBER))
        if answer != "ok":
            # A number that answered STOP reads like any other code that did not go out: its text names the way back for
            # everybody, so that nobody learns here which numbers sent one.
            why = {"person_limit": "too_many_tries", "number_limit": "too_many_codes",
                   "stopped": "code_not_sent"}.get(answer)
            self._log(person.tenant_id, person.user_id, f"code_{answer if why else 'refused'}")
            raise PersonRefused(why or "code_closed")
        sent = self._channels.send_code(person, opt_in_id, phone, code, locale, CODE_MINUTES)
        if sent.status == "refused":  # an unknown one may have arrived: the person can still enter it
            self._try(lambda: self._store.unsent(person, opt_in_id))
            raise PersonRefused("code_not_sent")

    def confirm(self, claims, opt_in_id: str, code: str) -> None:
        """The code links the phone to this person, once. A link whose audit row is refused is undone. Where that fails
        too, or the store does not say whether it made the link, a CRITICAL log names the person and the consent."""
        person, consent_id = self._member(claims), str(uuid.uuid4())
        code = code.translate(_DIGITS) if type(code) is str else ""
        if not _CODE.fullmatch(code):
            raise PersonRefused("code_wrong")

        def ask():
            try:
                return self._store.confirm(person, opt_in_id, code, consent_id, PURPOSE, tries=CODE_TRIES)
            except Exception:
                self._log(person.tenant_id, person.user_id, "confirm_unknown", consent_id)
                self._may_exist(person, consent_id)
                raise PersonRefused("try_again") from None

        answer = ask()
        if answer == "taken" and self._try(lambda: self._holder_left(person, opt_in_id)):
            answer = ask()
        if answer != "ok":
            self._log(person.tenant_id, person.user_id, f"confirm_{answer if answer in ('wrong', 'taken') else 'gone'}")
            raise PersonRefused({"wrong": "code_wrong", "taken": "phone_taken"}.get(answer, "code_closed"))
        if not self._log(person.tenant_id, person.user_id, "linked", consent_id):
            try:
                self._store.close(person.tenant_id, person.user_id, CHANNEL, "audit_unavailable")
            except Exception:
                self._may_exist(person, consent_id)
            raise PersonRefused("try_again")

    @staticmethod
    def _may_exist(person, consent_id) -> None:
        critical("phone link may exist without an audit row: tenant_id=%s user_id=%s consent_id=%s", person.tenant_id,
                 person.user_id, consent_id)

    def _holder_left(self, person, opt_in_id) -> bool:
        """Whoever has the proven number left the company, and nobody said so (`leave`): say it now, so the number goes
        to the person who has the phone. Everybody else keeps it, also when they are suspended or have to link it anew
        because their sessions ended; they can unlink it."""
        holder = self._store.holder(person, opt_in_id)
        if holder is not None:
            if self._people.has_left(*holder) is not True:
                return False
            self.leave(*holder)
        return True

    def withdraw(self, claims, channel: str) -> None:
        """From the settings screen. It holds from the moment this returns, whatever the audit does. It only takes rights
        away, so the verified session is enough and no question about the person can hold it up."""
        tenant_id, user_id = self._try(lambda: self._people.whose(claims))
        if channel not in CHANNELS:
            raise PersonRefused("try_again")
        self._try(lambda: self._store.close(tenant_id, user_id, channel, "withdrawn"))
        self._log(tenant_id, user_id, "withdrawn", channel=channel)

    def stop(self, phone: str) -> None:
        """A STOP from this number, as the provider reports it. The inbound webhook calls it, after its signature check,
        for a message that the messaging connector's `sanitise` flags `opt_out_keyword`. Every STOP leaves an audit row:
        whose link it ended, the same one when it comes again, or that the number had none. The link ends first, whatever
        the audit does. This raises when the store fails, and also when the row was refused: the webhook then answers
        with an error, the provider sends the STOP again, and the row is written from what the store kept."""
        number = sender_number(phone)
        if number is None:
            raise ValueError("not a phone number")
        ended = self._store.stop(CHANNEL, number) or [(None, None)]
        if not all([self._log(t, u, "stopped" if t else "stopped_without_link") for t, u in ended]):
            raise ChannelFailure("audit_unavailable")

    def start_again(self, phone: str, sent_at: float) -> None:
        """A START from this number: the only way back after a STOP, because only whoever holds the phone can send it. It
        links nobody; it lets a signed-in person ask for a code to it again. The webhook calls it like `stop`, for a
        message flagged `opt_in_keyword`, with the time at which the provider says it was sent: one from before the STOP
        lifts nothing. It gives a right back, so its audit row comes first, and without the row nothing changes."""
        number = sender_number(phone)
        if number is None or type(sent_at) not in (int, float) or not math.isfinite(sent_at):
            raise ValueError("not a phone number with a time")
        if not self._log(None, None, "started"):
            raise ChannelFailure("audit_unavailable")
        self._store.start_again(CHANNEL, number, min(sent_at, self._clock()))

    def sweep(self) -> None:
        """For a daily job. Ends the links that are past their age, with their consent, and removes old offers, codes and
        inbox links. Each link that ends leaves an audit row; it ends whatever the audit does."""
        for tenant_id, user_id, channel in self._store.sweep(opt_in_age=OPT_IN_KEPT, link_kept=LINK_KEPT,
                                                             link_age=self._channels.link_age):
            self._log(tenant_id, user_id, "expired", channel=channel)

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
