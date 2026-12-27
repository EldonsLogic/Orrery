"""DSC-026: one event id that names two people, two mails or two times. A waiting row is settled for one address only by an
entry of that address, made after the row's last delivery or for exactly the event that waits (gate.settled_waits).

Everybody was mailed under key_v1. A delivery is cut off after it wrote an entry; a later one with the same id waits.
"""

import base64
import hashlib
import hmac
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector.gate import address_hash  # noqa: E402
from email_connector.key_rotation import rehash_suppressions  # noqa: E402
from email_connector.memory_store import StoreUnavailable  # noqa: E402
from email_connector.suppression import record_lift  # noqa: E402
from test_send_gate import T  # noqa: E402
from test_waiting_lifts import LOST, REASON, SENDGRID, answer, nameless  # noqa: E402
from test_webhooks import (A_ADDR, B_ADDR, FAKE_ASYM_KEY, KEYS, LATE, NEW_ADDR, NOW, SES, active, hold, iso, lost_event,  # noqa: E402
                           mailed_under_the_first_key, receive, sns_string, unrecorded)

WHO = {A_ADDR: "ct_a", B_ADDR: "ct_b"}
FIRST, LIFTED, WAITS, AGAIN = [NOW + timedelta(hours=h) for h in (1, 2, 4, 5)]  # the first other event, its lift, the wait, applied
NEW = NOW + timedelta(hours=3)  # an event that happened after the lift
BOTH = pytest.mark.parametrize("scheme,etype", [(s, e) for s in (SES, SENDGRID) for e in ("complained", "bounced")])


def event(scheme, etype, now, to=A_ADDR, eid="ev_1", mid=LOST, when=LATE):
    if scheme == SENDGRID:
        return nameless(etype, eid=eid, mid=mid, to=to, when=when, now=now)
    return lost_event(SES, etype, eid=eid, mid=mid, to=to, when=when)


def naming(people, etype, eid="ev_1"):
    """One SES event about several people."""
    signed = lost_event(SES, etype, eid=eid)
    env = json.loads(signed["body"])
    message = json.loads(env["Message"])
    part, listed = {"complained": ("complaint", "complainedRecipients"), "bounced": ("bounce", "bouncedRecipients")}[etype]
    message[part][listed] = [{"emailAddress": a} for a in people]
    env["Message"] = json.dumps(message)
    env["Signature"] = base64.b64encode(hmac.new(FAKE_ASYM_KEY, sns_string(env), hashlib.sha256).digest()).decode()
    return dict(signed, body=json.dumps(env).encode())


def two_people(scheme):
    s = mailed_under_the_first_key(scheme)
    unrecorded(scheme, contact="ct_b", key="01JF0000000000000000000001", store=s, claimed=NOW - timedelta(minutes=90))
    hold(s, "key_v1")
    return s


def cut_off(s, request, now=NOW, entries=1):
    """The delivery writes this many entries of the list, and nothing after them."""
    append, left = s.append, [entries]

    def stop(table, row):
        if not left[0]:
            raise StoreUnavailable("stopped here")
        left[0] -= table == "suppressions"
        append(table, row)
    s.append = stop
    assert receive(s, request, now=now) == 503
    s.append = append


def lift(s, address, at=LIFTED):
    """A valid lift of every entry of one person."""
    contact = WHO[address]
    for i, entry in enumerate([e for e in active(s) if e["contactRef"] == contact]):
        ref = "%s_%d_%d" % (contact, at.timestamp(), i)
        row = {k: entry[k] for k in ("tenantId", "addressHash", "addressHashKeyId", "contactRef", "reason", "scope")}
        row.update(kind="suppression_entry", suppressionId="sup_l_" + ref, supersedes=entry["suppressionId"], state="lifted",
                   providerSync="pending", liftBasis="address_reverified", liftedBy="usr_sender")
        if entry["reason"] == "complaint":
            s.consents.append({"id": "cr_" + ref, "tenantId": T, "contactRef": contact, "channel": "email",
                               "country": s.contacts[(T, contact)]["country"], "purpose": "marketing", "status": "granted",
                               "recordedAt": iso(at), "capturedBy": "contact", "capturedAt": iso(at)})
            row.update(liftBasis="contact_opt_in", liftedBy=contact, liftConsentRef="cr_" + ref)
        record_lift(s, T, row, row["liftedBy"], at)
    assert answer(s, address) == "open"


def closed_while_it_waits(s, address):
    """The key of the sends is lost, is back, and the list is moved to the newest key: closed all the time."""
    assert answer(s, address) in ("closed", "unavailable")
    before = dict(s.events_waiting_for_key)
    for held in (("key_v2", "key_v1"), ("key_v1", "key_v2")):
        hold(s, *held)
        assert answer(s, address) == "closed"
    rehash_suppressions(s, T)
    assert answer(s, address) == "closed" and s.events_waiting_for_key == before != {}


# --- (a) one event id names two people -----------------------------------------------------------------------------

@pytest.mark.parametrize("when", [LATE, NEW])
@pytest.mark.parametrize("mid", [LOST, "sbx_b"])
@BOTH
def test_an_event_id_that_comes_back_with_another_person_keeps_that_person_closed_while_it_waits(scheme, etype, mid, when):
    s = two_people(scheme)
    cut_off(s, event(scheme, etype, NOW))
    assert receive(s, event(scheme, etype, FIRST, to=B_ADDR, eid="ev_0", mid="sbx_b"), now=FIRST) == 200
    lift(s, B_ADDR)
    hold(s, "key_v2")
    assert receive(s, event(scheme, etype, WAITS, to=B_ADDR, mid=mid, when=when), now=WAITS) == 503
    closed_while_it_waits(s, B_ADDR)
    assert receive(s, event(scheme, etype, AGAIN, to=B_ADDR, mid=mid, when=when), now=AGAIN) == 200
    assert s.events_waiting_for_key == {}
    if etype == "complained" and when == LATE:  # from before the person's own opt-in (contract section 5, rule 3)
        assert answer(s, B_ADDR) == "open"
    else:
        assert answer(s, B_ADDR) == "closed"
        lift(s, B_ADDR, at=AGAIN + timedelta(hours=1))
    assert answer(s, A_ADDR) == "closed"


@pytest.mark.parametrize("mid", [LOST, "sbx_b"])
@pytest.mark.parametrize("held", [("key_v1",), ("key_v1", "key_v2")])
@BOTH
def test_an_event_id_that_comes_back_with_another_person_closes_that_person_too(scheme, etype, held, mid):
    """No key was lost: the event is applied at once, with an entry of its own."""
    s = two_people(scheme)
    cut_off(s, event(scheme, etype, NOW))
    hold(s, *held)
    if len(held) > 1:
        rehash_suppressions(s, T)
    for hours in (1, 2):  # cut off once more after the entry
        now = NOW + timedelta(hours=hours)
        again = event(scheme, etype, now, to=B_ADDR, mid=mid)
        cut_off(s, again, now) if hours == 1 else receive(s, again, now=now)
    assert [e["contactRef"] for e in active(s, REASON[etype])] == ["ct_a", "ct_b"]
    assert (answer(s), answer(s, B_ADDR)) == ("closed", "closed")
    lift(s, B_ADDR, at=NOW + timedelta(hours=3))
    assert answer(s) == "closed"


# --- (b) one event about two people, cut off after the entry of the first ------------------------------------------

@pytest.mark.parametrize("etype", ["complained", "bounced"])
def test_an_event_about_two_people_that_was_cut_off_between_them_keeps_the_second_one_closed(etype):
    s = two_people(SES)
    first, second = sorted(WHO, key=lambda a: address_hash(KEYS["key_v1"], a))  # in the order the entries are written
    cut_off(s, naming([A_ADDR, B_ADDR], etype))
    assert receive(s, event(SES, etype, FIRST, to=second, eid="ev_0"), now=FIRST) == 200
    lift(s, second)
    hold(s, "key_v2")
    assert receive(s, naming([A_ADDR, B_ADDR], etype), now=WAITS) == 503
    closed_while_it_waits(s, second)
    hold(s, "key_v1", "key_v2")
    assert receive(s, naming([A_ADDR, B_ADDR], etype), now=AGAIN) == 200 and s.events_waiting_for_key == {}
    assert (answer(s, first), answer(s, second)) == ("closed", "closed")
    ref = [e["addressHash"] for e in active(s) if e["contactRef"] is None]
    assert sorted(ref) == sorted(address_hash(KEYS["key_v1"], a) for a in WHO)  # one for each, none twice


@pytest.mark.parametrize("etype", ["complained", "bounced"])
@pytest.mark.parametrize("moved", [False, True])  # whether B has another address by now
@pytest.mark.parametrize("first", [("key_v2",), ("key_v1", "key_v2")])
def test_an_event_about_two_people_waits_for_both_while_the_key_of_one_send_is_lost(etype, first, moved):
    """Applied to A alone, it would be acknowledged, and nothing would remember B."""
    s = mailed_under_the_first_key(SES)
    hold(s, "key_v1", "key_v3")
    unrecorded(SES, contact="ct_b", key="01JF0000000000000000000001", store=s, claimed=NOW - timedelta(minutes=90))
    if moved:
        s.contacts[(T, "ct_b")]["address"] = NEW_ADDR
    hold(s, *first)
    assert receive(s, naming([A_ADDR, B_ADDR], etype)) == 503
    hold(s, "key_v1", "key_v2")
    assert receive(s, naming([A_ADDR, B_ADDR], etype), now=FIRST) == 503
    assert (answer(s), answer(s, B_ADDR)) == ("closed", "closed")
    hold(s, *KEYS)
    assert receive(s, naming([A_ADDR, B_ADDR], etype), now=WAITS) == 200 and s.events_waiting_for_key == {}
    assert (answer(s), answer(s, B_ADDR)) == ("closed", "closed") and len(active(s)) == 2


# --- (c) the same event id about another mail, or at another time ---------------------------------------------------

@pytest.mark.parametrize("mid,when", [("sbx_new", NEW), (LOST, NEW), ("sbx_new", LATE)])
@BOTH
def test_an_event_id_that_comes_back_about_something_else_keeps_the_address_closed_while_it_waits(scheme, etype, mid, when):
    s = two_people(scheme)
    cut_off(s, event(scheme, etype, NOW))
    lift(s, A_ADDR)
    hold(s, "key_v2")
    assert receive(s, event(scheme, etype, WAITS, mid=mid, when=when), now=WAITS) == 503
    closed_while_it_waits(s, A_ADDR)
    assert receive(s, event(scheme, etype, AGAIN, mid=mid, when=when), now=AGAIN) == 200 and s.events_waiting_for_key == {}
    if etype == "complained" and when == LATE:
        assert answer(s) == "open"
    else:
        assert answer(s) == "closed"
        lift(s, A_ADDR, at=AGAIN + timedelta(hours=1))


@pytest.mark.parametrize("mid", [LOST, "sbx_new"])
@BOTH
def test_an_event_id_that_comes_back_about_a_newer_event_closes_the_address_again(scheme, etype, mid):
    """No key was lost."""
    s = two_people(scheme)
    cut_off(s, event(scheme, etype, NOW))
    lift(s, A_ADDR)
    assert receive(s, event(scheme, etype, WAITS, mid=mid, when=NEW), now=WAITS) == 200
    assert len(active(s)) == 2 and answer(s) == "closed"
    lift(s, A_ADDR, at=AGAIN)


@pytest.mark.parametrize("first,then", [("complained", "bounced"), ("bounced", "complained")])
@pytest.mark.parametrize("scheme", [SES, SENDGRID])
def test_an_event_id_that_comes_back_with_another_type_gets_its_own_entry(scheme, first, then):
    s = two_people(scheme)
    cut_off(s, event(scheme, first, NOW))
    assert receive(s, event(scheme, then, FIRST), now=FIRST) == 200
    assert [e["reason"] for e in active(s)] == [REASON[first], REASON[then]]


# --- exactly the event of the entry, delivered again: its lift frees the address ------------------------------------

@pytest.mark.parametrize("first,then,when", [
    (LOST, LOST, LATE), (None, LOST, LATE), (LOST, None, LATE), (None, None, LATE),
    (None, None, NOW + timedelta(minutes=4))])  # the provider's clock may run a little ahead of ours
@pytest.mark.parametrize("etype", ["complained", "bounced"])
def test_the_same_event_that_waits_after_the_lift_of_its_entry_does_not_close_the_address_again(etype, first, then, when):
    s = two_people(SENDGRID)
    cut_off(s, event(SENDGRID, etype, NOW, mid=first, when=when))
    lift(s, A_ADDR)
    hold(s, "key_v2")
    assert receive(s, event(SENDGRID, etype, WAITS, mid=then, when=when), now=WAITS) == 503
    hold(s, "key_v2", "key_v1")
    assert answer(s) == "open"
    hold(s, "key_v1", "key_v2")
    rehash_suppressions(s, T)
    assert answer(s) == "open" and s.events_waiting_for_key == {}


@pytest.mark.parametrize("entered", [("ev_1", "ev_2"), ("ev_1",)])
@pytest.mark.parametrize("etype", ["complained", "bounced"])
def test_a_row_with_two_events_is_settled_once_both_have_their_entry(etype, entered):
    """Both were applied and cut off, so no new entry is made when they are applied again."""
    s = two_people(SES)
    for eid in entered:
        cut_off(s, event(SES, etype, NOW, eid=eid))
    lift(s, A_ADDR)
    hold(s, "key_v2")
    for eid in ("ev_1", "ev_2", "ev_1"):
        assert receive(s, event(SES, etype, WAITS, eid=eid), now=WAITS) == 503
    [row] = s.events_waiting_for_key.values()
    assert len(row["events"]) == 2 and "@" not in repr(row)
    hold(s, "key_v2", "key_v1")
    assert answer(s) == ("open" if len(entered) == 2 else "closed")


def test_a_repeat_after_the_list_was_moved_to_a_new_key_adds_no_entry():
    s = two_people(SES)
    cut_off(s, event(SES, "bounced", NOW))
    lift(s, A_ADDR)
    hold(s, "key_v1", "key_v2")
    assert rehash_suppressions(s, T)["moved"] == 2
    assert receive(s, event(SES, "bounced", WAITS), now=WAITS) == 200
    assert len(active(s)) == 1 and answer(s) == "open"


def test_a_new_address_of_the_same_contact_gets_its_own_entry():
    """The two hashes stand under two key versions, and the contact's address of today proves only one of them."""
    s = two_people(SES)
    cut_off(s, event(SES, "bounced", NOW))
    hold(s, "key_v1", "key_v2")
    s.contacts[(T, "ct_a")]["address"] = NEW_ADDR
    unrecorded(SES, key="01JF0000000000000000000002", store=s, claimed=NOW - timedelta(minutes=90))
    assert len(s.recipient_claims) == 3
    assert receive(s, event(SES, "bounced", FIRST, to=NEW_ADDR), now=FIRST) == 200
    assert len(active(s)) == 2 and (answer(s), answer(s, NEW_ADDR)) == ("closed", "closed")


def test_an_entry_answers_for_the_event_it_was_written_for_and_not_for_one_that_wrote_none():
    """The first delivery was cut off before its entry; the id then came back with an older event, which was applied."""
    s = two_people(SES)
    newer = event(SES, "complained", NOW, when=LATE + timedelta(minutes=30))
    cut_off(s, newer, entries=0)
    assert active(s) == []
    cut_off(s, event(SES, "complained", NOW))
    lift(s, A_ADDR)
    hold(s, "key_v2")
    assert receive(s, newer, now=WAITS) == 503
    closed_while_it_waits(s, A_ADDR)


def test_no_entry_is_written_without_the_record_of_its_event():
    s = two_people(SES)
    s.fail_tables = {"entered_events"}
    assert receive(s, event(SES, "complained", NOW)) == 503 and s.suppressions == []


def test_a_second_contact_with_the_address_adds_no_entry_for_the_same_event():
    s = two_people(SES)
    cut_off(s, event(SES, "bounced", NOW))
    lift(s, A_ADDR)
    s.contacts[(T, "ct_c")]["address"] = A_ADDR
    unrecorded(SES, contact="ct_c", key="01JF0000000000000000000002", store=s, claimed=NOW - timedelta(minutes=90))
    assert len(s.recipient_claims) == 3
    assert receive(s, event(SES, "bounced", WAITS), now=WAITS) == 200
    assert len(active(s)) == 1 and answer(s) == "open"
