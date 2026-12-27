"""DSC-026: a waiting event, the entry it became, and the lift of that entry, whatever keys are held in between.

The mail went out under key_v1. The first delivery finds only key_v2 and waits under it; a later one is applied.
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

from email_connector.gate import SendRefused, suppressed  # noqa: E402
from email_connector.key_rotation import rehash_suppressions, rows_per_version  # noqa: E402
from email_connector.memory_store import StoreUnavailable  # noqa: E402
from email_connector.suppression import record_lift  # noqa: E402
from test_send_gate import OTHER, T  # noqa: E402
from test_webhooks import (A_ADDR, ACTIVE, AGAIN, B_ADDR, FAKE_ASYM_KEY, KEYS, LATE, NEW_ADDR, NOW, SES, UNPROVED, active, audit_codes,  # noqa: E402
                           hold, iso, lost_event, mailed_under_the_first_key, receive, sns_string, unrecorded, waits)

LIFT_AT = AGAIN + timedelta(hours=1)
REASON = {"complained": "complaint", "bounced": "hard_bounce"}


def answer(store, address=A_ADDR):
    """The gate's word on one address, for an invoice and for a campaign: closed, open, or nobody can tell."""
    said = set()
    for purpose in ("transactional", "marketing"):
        try:
            said.add("closed" if suppressed(store, T, address, purpose) else "open")
        except SendRefused as refusal:
            said.add(refusal.code)
    [word] = said
    return word


def lift_all(store, reason, at=LIFT_AT):
    """A valid lift of each entry: a user after a new check of the address, or the contact's own new opt-in."""
    stamp = iso(at)
    for i, entry in enumerate(active(store, reason)):
        row = {k: entry[k] for k in ("tenantId", "addressHash", "addressHashKeyId", "contactRef", "reason", "scope")}
        row.update(kind="suppression_entry", suppressionId="sup_lift_%s_%d" % (stamp, i), supersedes=entry["suppressionId"], state="lifted",
                   providerSync="pending", liftBasis="address_reverified", liftedBy="usr_sender")
        if reason == "complaint":
            store.consents.append({"id": "cr_" + stamp, "tenantId": T, "contactRef": "ct_a", "channel": "email", "country": "EG",
                                   "purpose": "marketing", "status": "granted", "recordedAt": stamp, "capturedBy": "contact",
                                   "capturedAt": stamp})
            row.update(liftBasis="contact_opt_in", liftedBy="ct_a", liftConsentRef="cr_" + stamp)
        record_lift(store, T, row, row["liftedBy"], at)


def waiting(state, etype, to=A_ADDR, first=("key_v2",)):
    """The first delivery waits under key_v2, or without any key, and its row counts or not."""
    s = mailed_under_the_first_key()
    hold(s, *first)
    s.contacts[(T, "ct_a")]["address"] = A_ADDR if state == ACTIVE else NEW_ADDR
    assert receive(s, lost_event(SES, etype, to=to)) == 503
    s.contacts[(T, "ct_a")]["address"] = A_ADDR
    assert waits(s)[first[0] if first else None][1] == state
    return s


AFTER = {  # keys held in the end, whether the list was moved to the newest one before that
    "the row's key stays lost": (("key_v1",), False),
    "it comes back": (("key_v2", "key_v1"), False),
    "it comes back, a newer key takes over": (("key_v1", "key_v2", "key_v3"), True),
    "it comes back, the entry's key is retired": (("key_v2", "key_v3"), True),
    "it comes back, the entry's key is lost": (("key_v2",), False),
}


@pytest.mark.parametrize("after", AFTER)
@pytest.mark.parametrize("at_lift", [None, ("key_v1",), ("key_v2", "key_v1"), ("key_v2",)])
@pytest.mark.parametrize("at_event", [("key_v1",), ("key_v2", "key_v1")])
@pytest.mark.parametrize("eid", ["ev_1", "ev_2"])
@pytest.mark.parametrize("first", [("key_v2",), ()])
@pytest.mark.parametrize("etype,state", [("bounced", ACTIVE), ("bounced", UNPROVED), ("complained", ACTIVE)])
def test_an_applied_event_is_closed_until_its_entry_is_lifted_and_open_from_then_on(etype, state, first, eid, at_event, at_lift, after):
    s = waiting(state, etype, first=first)
    hold(s, *at_event)
    assert receive(s, lost_event(SES, etype, eid=eid), now=AGAIN) == 200
    if at_lift:
        hold(s, *at_lift)
        lift_all(s, REASON[etype])
    held, moved = AFTER[after]
    if moved:
        hold(s, *KEYS)
        rehash_suppressions(s, T)
    hold(s, *held)
    # nobody can compare the row: under a key that is lost, or, for another event id, without an address
    unread = state == ACTIVE and ("key_v2" not in (*at_event, *held) if first else eid == "ev_2")
    entry_gone = "key_v1" not in held and not moved
    if entry_gone:  # nobody can read the entry: the row still closes the address, or the whole company stops
        assert answer(s) in ("closed", "unavailable")
    else:
        assert answer(s) == ("open" if at_lift else "closed")
    assert answer(s, B_ADDR) == ("unavailable" if entry_gone or unread else "open")
    if moved:  # nothing holds the row's key any more
        assert rows_per_version(s, T).get("key_v2", {}).get("events_waiting_for_key", 0) == 0


def test_the_lift_of_one_person_leaves_the_other_one_named_for_the_same_mail_closed():
    s = waiting(ACTIVE, "complained", to=B_ADDR)
    hold(s, "key_v1")
    assert receive(s, lost_event(SES, "complained", eid="ev_2"), now=AGAIN) == 200
    lift_all(s, "complaint")
    assert (answer(s), answer(s, B_ADDR)) == ("open", "unavailable")
    hold(s, *KEYS)
    rehash_suppressions(s, T)
    assert (answer(s), answer(s, B_ADDR)) == ("open", "closed")


@pytest.mark.parametrize("eid", ["ev_1", "ev_2"])
def test_a_lifted_bounce_leaves_the_complaint_about_the_same_mail_closed(eid):
    s = waiting(ACTIVE, "complained")
    hold(s, "key_v1")
    assert receive(s, lost_event(SES, "bounced", eid=eid), now=AGAIN) == 200
    lift_all(s, "hard_bounce")
    assert answer(s) == "unavailable"  # the complaint waits under a key that is lost
    hold(s, *KEYS)
    rehash_suppressions(s, T)
    assert answer(s) == "closed"


@pytest.mark.parametrize("change", ["another mail", "another connection", "another company"])
def test_a_lift_that_belongs_to_something_else_leaves_the_wait_closed(change):
    s = waiting(ACTIVE, "complained")
    hold(s, "key_v1")
    assert receive(s, lost_event(SES, "complained", eid="ev_2"), now=AGAIN) == 200
    lift_all(s, "complaint")
    hold(s, *KEYS)
    assert answer(s) == "open"
    [event] = s.delivery_events
    event.update({"another mail": {"providerMessageId": "sbx_other"}, "another connection": {"connectionRef": "con_two"},
                  "another company": {"tenantId": OTHER}}[change])
    rehash_suppressions(s, T)
    assert answer(s) == "closed" and waits(s)


@pytest.mark.parametrize("step", ["the event is applied", "the key change"])
def test_the_waiting_row_of_another_company_stays(step):
    """Event ids and connection names can be the same in two companies."""
    s = waiting(ACTIVE, "complained")
    [((_, place), row)] = s.events_waiting_for_key.items()
    hold(s, *(("key_v1",) if step == "the key change" else ("key_v2", "key_v1")))
    s.events_waiting_for_key[(OTHER, place)] = dict(row)
    if step == "the key change":
        assert receive(s, lost_event(SES, "complained", eid="ev_2"), now=AGAIN) == 200
        hold(s, *KEYS)
        rehash_suppressions(s, T)
    else:
        assert receive(s, lost_event(SES, "complained"), now=AGAIN) == 200
    assert s.events_waiting_for_key == {(OTHER, place): row}


def test_a_complaint_that_comes_after_the_lift_closes_the_address_again():
    """A person can complain or unsubscribe twice about one mail. Under a lost key the second one waits, and it counts."""
    s = waiting(ACTIVE, "complained")
    hold(s, "key_v1")
    assert receive(s, lost_event(SES, "complained", eid="ev_2"), now=AGAIN) == 200
    lift_all(s, "complaint")
    hold(s, "key_v2")
    assert receive(s, lost_event(SES, "complained", eid="ev_3"), now=LIFT_AT + timedelta(hours=1)) == 503
    hold(s, *KEYS)
    rehash_suppressions(s, T)
    assert answer(s) == "closed" and waits(s)


@pytest.mark.parametrize("step", ["the event is applied", "the key change"])
def test_a_wait_that_a_delivery_writes_again_meanwhile_is_not_ended(step):
    """Between reading the rows and ending one, another delivery of a complaint can wait in the same place."""
    s = waiting(ACTIVE, "complained")
    hold(s, *(("key_v1",) if step == "the key change" else ("key_v2", "key_v1")))
    if step == "the key change":
        assert receive(s, lost_event(SES, "complained", eid="ev_2"), now=AGAIN) == 200
        hold(s, *KEYS)
    [(place, row)] = s.events_waiting_for_key.items()
    newer = dict(row, seen=LIFT_AT, dedupKey="sha256:ev_3")

    written = []

    def then_write(read):
        def call(table, *key):
            found = read(table, *key)
            if table == "events_waiting_for_key" and not written and (step == "the key change" or (s.suppressions and key == (place,))):
                written.append(1)
                s.events_waiting_for_key[place] = newer
            return found
        return call
    s.items, s.get = then_write(s.items), then_write(s.get)
    if step == "the key change":
        rehash_suppressions(s, T)
    else:
        assert receive(s, lost_event(SES, "complained"), now=AGAIN) == 200
    assert s.events_waiting_for_key == {place: newer}


@pytest.mark.parametrize("eid", ["ev_1", "ev_2"])
def test_an_address_two_contacts_share_is_freed_by_its_lift_too(eid):
    s = mailed_under_the_first_key()
    hold(s, "key_v1")
    s.contacts[(T, "ct_b")]["address"] = A_ADDR
    unrecorded(SES, contact="ct_b", key="01JF0000000000000000000001", store=s)
    hold(s, "key_v2")
    assert receive(s, lost_event(SES, "bounced")) == 503
    hold(s, "key_v1")
    assert receive(s, lost_event(SES, "bounced", eid=eid), now=AGAIN) == 200 and "ambiguous_recipient" in audit_codes(s)
    hold(s, "key_v2", "key_v1")
    assert answer(s) == "closed"
    lift_all(s, "hard_bounce")
    assert answer(s) == "open"


def test_a_bounce_that_counts_from_a_later_delivery_on_is_audited_once():
    s = waiting(UNPROVED, "bounced")
    assert "optout_wait_counts" not in audit_codes(s)
    for _ in range(2):
        assert receive(s, lost_event(SES, "bounced"), now=AGAIN) == 503
    [row] = [r for r in s.audit if r.get("code") == "optout_wait_counts"]
    [(_, place)] = s.events_waiting_for_key
    assert (row["tenantId"], row["waitingKey"], row["addressHashKeyId"], row["alert"]) == (T, place, "key_v2", True)
    assert A_ADDR not in str(row)


def test_a_wait_never_counts_without_its_audit_row():
    s = waiting(UNPROVED, "bounced")
    append, s.append = s.append, lambda *row: (_ for _ in ()).throw(StoreUnavailable("stopped here"))
    assert receive(s, lost_event(SES, "bounced"), now=AGAIN) == 503 and waits(s)["key_v2"][1] == UNPROVED
    s.append = append
    assert receive(s, lost_event(SES, "bounced"), now=AGAIN) == 503 and waits(s)["key_v2"][1] == ACTIVE
    assert audit_codes(s).count("optout_wait_counts") == 1


def test_a_wait_that_counts_from_the_start_has_only_its_first_audit_row():
    s = waiting(ACTIVE, "bounced")
    assert receive(s, lost_event(SES, "bounced"), now=AGAIN) == 503
    assert [c for c in audit_codes(s) if c.startswith("optout")] == ["optout_key_missing"]


# --- a delivery ends a wait only for the address it names, and never the wait of a newer event -------------------

@pytest.mark.parametrize("known", [False, True])  # whether the other address was mailed too, so that the repeat is applied
@pytest.mark.parametrize("held", [("key_v2", "key_v1"), ("key_v1",)])
@pytest.mark.parametrize("etype", ["complained", "bounced"])
def test_a_repeat_of_an_event_id_that_names_another_address_does_not_free_the_first_one(etype, held, known):
    s = waiting(ACTIVE, etype)
    if known:
        hold(s, "key_v2", "key_v1")
        unrecorded(SES, contact="ct_b", key="01JF0000000000000000000001", store=s)
    before = dict(s.events_waiting_for_key)
    hold(s, *held)
    assert receive(s, lost_event(SES, etype, to=B_ADDR), now=AGAIN) == 200
    assert [e["contactRef"] for e in active(s)] == (["ct_b"] if known else [])
    assert s.events_waiting_for_key == before
    assert answer(s) == ("closed" if "key_v2" in held else "unavailable")
    hold(s, *KEYS)
    rehash_suppressions(s, T)
    assert (answer(s), answer(s, B_ADDR)) == ("closed", "closed" if known else "open")


OLD, OPT_IN = LATE - timedelta(minutes=20), LATE - timedelta(minutes=10)  # both after the send, before the event at LATE


def new_opt_in(store, at=OPT_IN):
    store.consents.append({"id": "cr_new", "tenantId": T, "contactRef": "ct_a", "channel": "email", "country": "EG",
                           "purpose": "marketing", "status": "granted", "recordedAt": iso(at), "capturedBy": "contact",
                           "capturedAt": iso(at)})


@pytest.mark.parametrize("old_waits", ["no", "before the newer one", "after the newer one"])
def test_a_stale_event_leaves_the_wait_of_a_newer_complaint_about_the_same_mail(old_waits):
    s = mailed_under_the_first_key()
    new_opt_in(s)
    hold(s, "key_v2")
    old, new = [lost_event(SES, "complained", eid=eid, when=when) for eid, when in (("ev_old", OLD), ("ev_new", LATE))]
    for event in {"no": [new], "before the newer one": [old, new], "after the newer one": [new, old]}[old_waits]:
        assert receive(s, event) == 503
    hold(s, "key_v2", "key_v1")
    assert receive(s, old) == 200 and audit_codes(s)[-1] == "stale_revoke" and active(s) == []
    assert answer(s) == "closed" and waits(s)["key_v2"][0] == NOW
    assert receive(s, new, now=AGAIN) == 200  # past the window, so only the first delivery's time still finds the send
    assert [e["contactRef"] for e in active(s, "complaint")] == ["ct_a"] and s.events_waiting_for_key == {}
    assert answer(s) == "closed"


def test_a_stale_event_ends_its_own_wait():
    s = mailed_under_the_first_key()
    new_opt_in(s)
    hold(s, "key_v2")
    old = lost_event(SES, "complained", when=OLD)
    assert receive(s, old) == 503 and answer(s) == "closed"
    hold(s, "key_v2", "key_v1")
    assert receive(s, old) == 200 and s.events_waiting_for_key == {} and answer(s) == "open"


@pytest.mark.parametrize("etype", ["complained", "bounced"])
def test_an_event_from_before_the_send_leaves_the_wait_of_a_newer_one(etype):
    """It fits no send of ours, so it writes no entry and has nothing to say about the newer event."""
    s = waiting(ACTIVE, etype)
    hold(s, "key_v2", "key_v1")
    assert receive(s, lost_event(SES, etype, eid="ev_old", when=LATE - timedelta(hours=2))) == 200
    assert audit_codes(s)[-1] == "EML-002" and answer(s) == "closed"
    assert receive(s, lost_event(SES, etype), now=AGAIN) == 200 and len(active(s)) == 1


def test_an_event_without_a_time_leaves_the_wait_of_one_that_has_one():
    s = waiting(ACTIVE, "complained")
    hold(s, "key_v2", "key_v1")
    event = lost_event(SES, "complained", eid="ev_2")
    env = json.loads(event["body"])
    message = json.loads(env["Message"])
    del message["complaint"]["timestamp"]
    env["Message"] = json.dumps(message)
    env["Signature"] = base64.b64encode(hmac.new(FAKE_ASYM_KEY, sns_string(env), hashlib.sha256).digest()).decode()
    assert receive(s, dict(event, body=json.dumps(env).encode())) == 200
    assert audit_codes(s)[-1] == "EML-002" and answer(s) == "closed"


def test_a_newer_bounce_that_does_not_count_yet_keeps_its_place_too():
    s = mailed_under_the_first_key()
    hold(s, "key_v2")
    s.contacts[(T, "ct_a")]["address"] = NEW_ADDR
    older = lost_event(SES, "bounced", eid="ev_old", when=LATE - timedelta(minutes=40))  # before the send
    for event in (lost_event(SES, "bounced", eid="ev_mid", when=OLD), lost_event(SES, "bounced", eid="ev_new")):
        assert receive(s, event) == 503
    hold(s, "key_v2", "key_v1")
    assert receive(s, older) == 200 and waits(s)["key_v2"][:2] == (NOW, UNPROVED)
    [row] = s.events_waiting_for_key.values()
    assert row["occurred"] == LATE


def test_two_deliveries_at_once_keep_the_time_of_the_newer_event():
    s = mailed_under_the_first_key()
    hold(s, "key_v2")
    old, new = [lost_event(SES, "complained", eid=eid, when=when) for eid, when in (("ev_old", OLD), ("ev_new", LATE))]
    assert receive(s, old) == 503
    claim, done = s.claim, []

    def newer_first(table, *args):
        if table == "events_waiting_for_key" and not done:
            done.append(1)
            assert receive(s, new) == 503
        return claim(table, *args)
    s.claim = newer_first
    assert receive(s, old) == 503 and done
    assert [row["occurred"] for row in s.events_waiting_for_key.values()] == [LATE]
