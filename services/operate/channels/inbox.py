"""The reminder inbox and the links into it (OPR-015, design sections 3, 4 and 8).

Every reminder is in the person's inbox before any channel is asked, so one that cannot be sent is never lost: the inbox
is the way out for each refusal. A message holds a link with a random one-time id and nothing else. The id opens one
item, for the signed-in person it was made for; it signs nobody in. An item says what kind of thing is waiting and how
many. The app then shows that list with its own checks, a fresh second factor for an approval included (ADR-0047)."""
from __future__ import annotations

import hashlib
import secrets

from .errors import PersonRefused
from .models import Delivery, InboxItem, Notification
from .people import BoundedPeople

LINK_SECONDS = 86400  # placeholder from design section 4
MAX_ITEMS = 50


def _hash(link_id: str) -> str:
    return hashlib.sha256(link_id.encode()).hexdigest()  # the id has 192 random bits: a plain hash is enough


class Inbox:
    def __init__(self, people, store, channels) -> None:  # People, InboxStore, ChannelService
        self._people, self._store, self._channels = BoundedPeople(people), store, channels

    def deliver(self, tenant_id: str, user_id: str, kind: str, count: int, event_id: str,
                locale: str = "ar") -> tuple[Delivery, ...]:
        """For the event consumer: `tenant_id` comes from the verified event envelope. A repeated event keeps its one
        item. When the item cannot be written nothing is sent, and the event has to be delivered again. For a person who
        has left nothing is kept; when nobody can say, it is kept, because without a session they cannot read it."""
        link_id = secrets.token_urlsafe(24)
        n = Notification(tenant_id, user_id, kind, count, link_id, event_id, locale)
        if not self._channels.is_valid(n):
            return self._channels.notify(n)
        if self._answer(lambda: self._people.has_left(tenant_id, user_id)) is True:
            return self._channels.refuse(n, "no_binding", "not_a_member")
        try:
            self._store.put(tenant_id, user_id, event_id, kind, count, _hash(link_id), LINK_SECONDS)
        except Exception:
            return self._channels.refuse(n, "store_unavailable", "inbox")
        deliveries = self._channels.notify(n)
        if all(d.status == "refused" for d in deliveries):  # nobody has this link; if this fails, `sweep` removes it
            self._answer(lambda: self._store.unlink(tenant_id, user_id, _hash(link_id)))
        return deliveries

    @staticmethod
    def _answer(question):
        try:
            return question()
        except Exception:
            return None

    def items(self, claims) -> list[InboxItem]:
        try:
            return self._store.items(self._people.signed_in(claims), MAX_ITEMS)
        except PersonRefused:
            raise
        except Exception:
            raise PersonRefused("try_again") from None

    def open(self, claims, link_id: str) -> InboxItem:
        """Once, for its own person. Signed out, the link is asked for again after the sign-in and is still unused."""
        try:
            status, item = self._store.open(self._people.signed_in(claims), _hash(link_id))
        except PersonRefused:
            raise
        except Exception:
            raise PersonRefused("try_again") from None
        if status != "ok" or item is None:
            raise PersonRefused(f"link_{status}" if status in ("used", "expired") else "link_unknown")
        return item
