"""DSC-026: an address with an event that waits for its answer is never open (contract section 5, rule 2).

Generated: up to two other deliveries around one that waits, each the same or another in company or connection, address,
type, event id, mail and time, in every order, whole or cut off, with the key of the sends lost and back, and with lifts
before and after. The gate is compared with a model that knows the deliveries and their outcome only, not our tables. It
also says that an address is closed from an event that was applied until the next lift.
"""

import sys
from collections import Counter, namedtuple
from datetime import timedelta
from functools import lru_cache
from itertools import product
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector.gate import address_hash, suppressed  # noqa: E402
from email_connector.key_rotation import record_key_check, rehash_suppressions  # noqa: E402
from email_connector.memory_store import MemoryStore, StoreUnavailable  # noqa: E402
from email_connector.suppression import LIFT_BASIS, record_lift  # noqa: E402
from test_send_gate import OTHER, T  # noqa: E402
from test_waiting_lifts import SENDGRID, nameless  # noqa: E402
from test_webhooks import A_ADDR, B_ADDR, EP, KEY, KEYS, NOW, hold, iso, receive, wh_store  # noqa: E402

Event = namedtuple("Event", "place type address id mail time")
HERE, NEXT_DOOR, ELSEWHERE = (T, "con_main"), (T, "con_two"), (OTHER, "con_main")  # another connection, another company
ENDPOINTS = {HERE: EP, NEXT_DOOR: "ep_two", ELSEWHERE: "ep_other"}
CONTACTS = {A_ADDR: "ct_a", B_ADDR: "ct_b"}
CLOSES = {"complained": ("transactional", "marketing"), "bounced": ("transactional", "marketing"), "unsubscribed": ("marketing",)}
OLD, LATER, LATEST = NOW - timedelta(minutes=40), NOW - timedelta(minutes=20), NOW + timedelta(hours=2, minutes=30)
TABLES = (*MemoryStore.TABLES, "consents", "suppressions", "delivery_events", "audit", "unmatched_email_events")


nameless = lru_cache(None)(nameless)  # the same signed requests come again and again


def at(hour):
    return NOW + timedelta(hours=hour)


class World:
    """The connector, and beside it what the model knows: every delivery and how it ended."""

    def __init__(self):
        s = self.store = wh_store(SENDGRID, send=False)
        s.capabilities[NEXT_DOOR] = dict(s.capabilities[HERE])
        s.capabilities[ELSEWHERE] = dict(s.capabilities[HERE], tenantId=OTHER)
        for place, endpoint in ENDPOINTS.items():
            tenant, connection = place
            s.webhook_secrets[place] = s.webhook_secrets[HERE]
            s.endpoints[endpoint] = {"tenantId": tenant, "connectionRef": connection}
            for address, contact in CONTACTS.items():  # each was mailed once; the record of the send was lost
                s.contacts[(tenant, contact)] = {"address": address, "country": "EG"}
                s.recipient_claims[(tenant, "send_" + connection, contact)] = {
                    "connectionRef": connection, "contactRef": contact, "country": "EG", "sendRef": "snd_1", "addressHashKeyId": "key_v1",
                    "addressHash": address_hash(KEY, address), "claimedAt": iso(NOW - timedelta(hours=1)), "purpose": "transactional"}
        for tenant, version in product((T, OTHER), ("key_v1", "key_v2")):
            if s.hash_key_checks.get((tenant, version)) is None:
                record_key_check(s, tenant, version, KEYS[version])
        self.said = []  # (hour, event, how: it "waits", was "applied", is "stale", or was "dropped" as its id was acknowledged)
        self.lifts, self.acknowledged = [], []

    def copy(self):
        new, new.store = World.__new__(World), MemoryStore()
        for table in TABLES:
            setattr(new.store, table, getattr(self.store, table).copy())
        new.said, new.lifts, new.acknowledged = list(self.said), list(self.lifts), list(self.acknowledged)
        return new

    def hold(self, *versions):
        hold(self.store, *versions)
        for table in (self.store.hash_keys, self.store.hash_key_current):
            table[OTHER] = table[T]

    def deliver(self, event, hour, way):
        """``way``: the key of the sends is "lost" or held "alone" or with the new one ("both"), or it is held and the
        delivery is cut off after its "entry" was written, or before it is marked as "done"."""
        s = self.store
        self.hold(*{"lost": ("key_v2",), "both": ("key_v1", "key_v2")}.get(way, ("key_v1",)))
        append, put, listed = s.append, s.put, len(s.suppressions)

        def stop_after_the_entry(table, row):
            if len(s.suppressions) > listed:
                raise StoreUnavailable("stopped here")
            append(table, row)

        def never_done(table, key, value):
            if table == "dedup":
                raise StoreUnavailable("stopped here")
            put(table, key, value)
        if way == "entry":
            s.append = stop_after_the_entry
        if way == "done":
            s.put = never_done
        request = nameless(event.type, eid=event.id, mid=event.mail, to=event.address, when=event.time, now=at(hour))
        status = receive(s, request, endpoint=ENDPOINTS[event.place], now=at(hour))
        s.append, s.put = append, put
        known = any((event.place, event.id) == (given.place, given.id) for given in self.acknowledged)
        stale = event.type != "bounced" and self.lifts and event.time < at(self.lifts[-1])
        self.said.append((hour, event, "dropped" if known else "waits" if way == "lost" else "stale" if stale else "applied"))
        assert status == (200 if known or way in ("alone", "both") else 503 if way == "lost" else status)
        self.acknowledged += [event] if status == 200 else []

    def lift(self, hour):
        """Everybody of the company is freed as far as the list allows it: a new check of the address, a new opt-in."""
        s, stamp = self.store, iso(at(hour))
        self.lifts.append(hour)
        for entry in [e for e in s.suppressions if e["tenantId"] == T and e["state"] == "active"]:
            ref = "%s_%s" % (entry["suppressionId"][4:], hour)
            row = {k: entry[k] for k in ("tenantId", "addressHash", "addressHashKeyId", "contactRef", "reason", "scope")}
            row.update(kind="suppression_entry", suppressionId="sup_l_" + ref, supersedes=entry["suppressionId"], state="lifted",
                       providerSync="pending", liftBasis=LIFT_BASIS[entry["reason"]], liftedBy="usr_sender")
            if row["liftBasis"] == "contact_opt_in":
                s.consents.append({"id": "cr_" + ref, "tenantId": T, "contactRef": entry["contactRef"], "channel": "email", "country": "EG",
                                   "purpose": "marketing", "status": "granted", "recordedAt": stamp, "capturedBy": "contact", "capturedAt": stamp})
                row.update(liftedBy=entry["contactRef"], liftConsentRef="cr_" + ref)
            record_lift(s, T, row, row["liftedBy"], at(hour))

    def closing(self, address):
        """The model: the events that close this address now.

        One that waits does until that same event came to its end or to its entry on the list: same place, type, address
        and time, and the same id and mail (one of the two may name none), or the same mail under another id, but then
        after it. One that was applied does until the next lift, unless it is the repeat of one that had its answer.
        """
        def same(given, event):
            return given._replace(id=0, mail=0) == event._replace(id=0, mail=0)

        def repeat(given, event):
            return same(given, event) and given.id == event.id and (given.mail == event.mail or None in (given.mail, event.mail))
        answered, last = [said[:2] for said in self.said if said[2] in ("applied", "stale")], max(self.lifts, default=0)
        for hour, event, how in self.said:
            if event.place[0] != T or event.address != address:
                continue
            if how == "waits":
                if not any(repeat(given, event) or (then > hour and same(given, event) and given.mail == event.mail is not None)
                           for then, given in answered):
                    yield event
            elif how == "applied" and hour > last and not any(then < hour and repeat(given, event) for then, given in answered):
                yield event

    def check(self, seen):
        """Every address that has to be closed is asked about; of the others one is, to see that it can be open at all."""
        self.hold("key_v1", "key_v2")
        for address in CONTACTS:
            closed = {purpose for event in self.closing(address) for purpose in CLOSES[event.type]}
            for purpose in closed or ({"marketing"} if address == A_ADDR else ()):
                is_open = not suppressed(self.store, T, address, purpose)
                seen["closed" if closed else "free", is_open] += 1
                assert not (closed and is_open), "%s is open for %s mail:\n%s" % (address, purpose, "\n".join(map(str, self.said)))


def events(places, types, mails, times):
    return [Event(*e) for e in product(places, types, (A_ADDR, B_ADDR), ("ev_1", "ev_2"), mails, times)]


def walk(world, steps, seen):
    """Every way through ``steps``: (hour, the events that can come then, their ways), or (hour, None, whether to lift)."""
    if not steps:
        world.check(seen)
        world.lift(9)
        rehash_suppressions(world.store, T)
        return world.check(seen)
    (hour, come, ways), rest = steps[0], steps[1:]
    if come is None:
        for lifts in ways:
            then = world.copy()
            if lifts:
                then.lift(hour)
            walk(then, rest, seen)
        return
    for event, way in product(come, ways):
        if event.time < at(hour):
            then = world.copy()
            then.deliver(event, hour, way)
            walk(then, rest, seen)


def judged(seen):
    """The walk met both: an address that had to be closed, and one that was free and open."""
    assert seen["closed", False] > 100 and seen["free", True] > 100


@pytest.mark.parametrize("mail,time", [("m_1", LATER), (None, LATER), ("m_1", LATEST)])  # LATEST: after the lift in between
@pytest.mark.parametrize("etype", CLOSES)
def test_no_other_event_opens_an_address_while_one_waits(etype, mail, time):
    waits, seen = Event(HERE, etype, A_ADDR, "ev_1", mail, time), Counter()
    other = events((HERE, NEXT_DOOR, ELSEWHERE), CLOSES, ("m_1", "m_2", None), (OLD, LATER, LATEST))
    walk(World(), [(1, other, ("lost", "alone", "entry", "done")), (2, None, (False, True)), (3, [waits], ["lost"])], seen)
    if time != LATEST:
        walk(World(), [(1, [waits], ["lost"]), (2, None, [True]), (3, other, ("lost", "alone", "both", "done"))], seen)
    judged(seen)


@pytest.mark.parametrize("first,second,waits", [  # the hour and the way of each; everybody is lifted at hour 2
    ((1, ["done"]), (4, ["alone", "both"]), 3), ((0.9, ["done"]), (1.1, ["done"]), 3),
    ((3, ["both"]), (4, ["alone", "both"]), 1), ((1, ["lost"]), (4, ["alone", "both"]), 3)],
    ids=["one before, one after", "both before", "both after", "another one waits too"])
def test_no_two_other_events_open_an_address_while_one_waits(first, second, waits):
    seen, other = Counter(), events((HERE,), CLOSES, ("m_1", "m_2", None), (OLD, LATER))
    waiting = Event(HERE, "complained", A_ADDR, "ev_1", "m_1", LATER)
    steps = [(first[0], other, first[1]), (second[0], other, second[1]), (waits, [waiting], ["lost"]), (2, None, [True])]
    walk(World(), sorted(steps, key=lambda step: step[0]), seen)
    judged(seen)
