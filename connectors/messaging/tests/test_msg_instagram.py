"""connector-messaging 0.3.0 (WEB-035, ADR-0149): Instagram through the connector's own entry points. Signature over the
raw bytes, repeats and age, echoes, a person's withdrawal of a message in either arrival order, and the reply limits.
And on every channel: a message id that names nothing, and the STOP beside it.
Made-up data and test accounts only."""
import copy
import hashlib
import hmac
import json
import sqlite3

import pytest

from msg_world import FB_PSID, INBOUND, NOW, OTHER, SMS_NUMBER, T, WA_NUMBER, World, fx
from messaging_connector import Refused, withdrawal
from messaging_connector.contract import inbound_dedup_key, instant, schema_ok, withdrawal_mark
from messaging_connector.durable import DurableStore, StoreUnavailable
from messaging_connector.send import auto_reply_refusal

CAP_IG, REPLY = fx("capability-instagram"), fx("send-instagram-reply")
ACCOUNT, IGSID, REF = CAP_IG["credentialCheck"]["providerAccountId"], "880000000000060", "ca_ig_test_1"
SOMEBODY = "880000000000099"                              # never wrote before
MIN, HOUR = 60 * 1000, 3600 * 1000
NOW_MS = int(NOW.timestamp() * 1000)


@pytest.fixture
def w(tmp_path):
    world = World(tmp_path)
    world.add_capability(CAP_IG)
    world.conn.register_endpoint("meta-ig", "meta", CAP_IG["webhookSecretRef"])
    world.conn.registry.add_contact(T, "ct_0060", "instagram", IGSID, None)
    world.conn.registry.allowlists[(T, "tal_demo")].add("ct_0060")
    return world


def item(mid="ig_mid.1", ts=NOW_MS - MIN, sender=IGSID, recipient=ACCOUNT, **message):
    return {"sender": {"id": sender}, "recipient": {"id": recipient}, "timestamp": ts, "message": {"mid": mid, **message}}


def body(*items):
    return {"object": "instagram", "entry": [{"id": ACCOUNT, "time": NOW_MS, "messaging": list(items)}]}


def post(w, *items):
    return w.post_meta(body(*items), endpoint="meta-ig")


META = {"instagram": ("instagram", "meta-ig", ACCOUNT, IGSID), "messenger": ("page", "meta-fb", "100200300500", FB_PSID)}


def meta_post(w, channel, entry_id, **kw):
    obj, endpoint, ours, person = META[channel]
    sent = {**body(item(**{"sender": person, "recipient": ours, **kw})), "object": obj}
    sent["entry"][0]["id"] = entry_id
    return w.post_meta(sent, endpoint=endpoint)


def withdraw(w, mid="ig_mid.1", **kw):
    return post(w, item(mid, is_deleted=True, **kw))


def stored(w, mid="ig_mid.1"):
    return [m for m in w.conn.registry.inbound.values() if m["providerMessageId"] == mid]


def conv(w):
    return next(c for c in w.conn.registry.conversations.values() if c["channel"] == "instagram")


def reply(w, **kw):
    return w.prepare({**REPLY, "conversationId": conv(w)["conversationId"], **kw})


def refused(fn, *a, **kw):
    with pytest.raises(Refused) as e:
        fn(*a, **kw)
    return e.value.code


# --- incoming ----------------------------------------------------------------------------------------------------
def test_v030_an_instagram_message_becomes_an_untrusted_inbound_message(w):
    msg = post(w, item(text="هل الكرسي متوفر؟")).objects[0]
    assert schema_ok(msg) and msg["channel"] == "instagram" and msg["trust"] == "untrusted"
    assert msg["content"]["text"] == "هل الكرسي متوفر؟" and msg["providerTimestampRaw"] == NOW_MS - MIN
    assert msg["webhook"]["dedupKey"] == inbound_dedup_key("msg.meta_instagram", REF, "ig_mid.1")
    assert conv(w)["contactRef"] == "ct_0060" and conv(w)["windowOpenUntil"] == "2026-01-02T11:59:00Z"


def test_v030_the_signature_covers_the_raw_bytes_as_they_came(w):
    """Meta signs the escaped form of the body, so the check runs on the bytes received, never on a re-encoded copy."""
    raw = json.dumps(body(item(text="مرحبا"))).encode("utf-8")
    assert b"\\u0645" in raw
    assert w.conn.receive("meta-ig", raw, w.meta_sign(raw, "meta-ig")).http == 200
    decoded = json.dumps(body(item("ig_mid.2", text="مرحبا")), ensure_ascii=False).encode("utf-8")
    escaped = json.dumps(body(item("ig_mid.2", text="مرحبا"))).encode("utf-8")
    assert w.conn.receive("meta-ig", escaped, w.meta_sign(decoded, "meta-ig")).http == 401
    sha1 = {"X-Hub-Signature": "sha1=" + hmac.new(w.whsec[CAP_IG["webhookSecretRef"]], raw, hashlib.sha1).hexdigest()}
    for headers in ({}, sha1, w.meta_sign(raw, "meta-fb")):
        r = w.conn.receive("meta-ig", raw, headers)
        assert r.http == 401 and r.objects == [] and r.drops == ["MSG-001"]


def test_v030_a_body_wrapped_in_a_list_is_read_and_its_bad_pieces_are_dropped(w):
    """One of Meta's two pages shows the message example inside a JSON list."""
    r = w.post_meta([body(item(text="hi")), "x", [body(item("ig_mid.2", text="nested"))]], endpoint="meta-ig")
    assert len(r.objects) == 1 and r.drops == ["MSG-013", "MSG-013"]
    assert w.post_meta([], endpoint="meta-ig").drops == ["MSG-013"]


def test_v030_repeats_are_dropped_and_late_retries_kept_to_the_age_limit(w):
    assert len(post(w, item(text="hi")).objects) == 1
    again = post(w, item(text="hi"))
    assert (again.http, again.objects, again.drops) == (200, [], [])
    late = post(w, item("ig_mid.36", ts=NOW_MS - 36 * HOUR, text="the last retry")).objects
    assert len(late) == 1
    assert post(w, item("ig_mid.61", ts=NOW_MS - 61 * HOUR, text="old")).drops == ["too_old"]
    assert post(w, item("ig_mid.s", ts=str(NOW_MS), text="hi")).drops == ["bad_timestamp"]


def test_v030_a_36_hour_old_message_opens_no_window(w):
    post(w, item(ts=NOW_MS - 36 * HOUR, text="late"))
    assert instant(conv(w)["windowOpenUntil"]) < NOW and refused(w.send, reply(w)) == "MSG-003"


def test_v030_media_carries_no_content_and_no_link_and_words_beside_it_still_count(w):
    msg = post(w, item(attachments=[{"type": "image", "payload": {"url": "https://example.test/x"}}])).objects[0]
    assert msg["content"]["type"] == "unsupported" and "example.test" not in json.dumps(msg)
    assert post(w, item("ig_mid.2", is_unsupported=True)).objects[0]["content"]["type"] == "unsupported"
    story = {"story": {"url": "https://example.test/story", "id": "17900000000000060"}}
    answer = post(w, item("ig_mid.4", text="how much?", reply_to=story)).objects[0]
    assert answer["content"]["text"] == "how much?" and "example.test" not in json.dumps(answer)
    stop = post(w, item("ig_mid.3", text="STOP", attachments=[{"type": "share", "payload": {"url": "https://example.test/y"}}]))
    assert stop.objects[0]["content"]["flags"] == ["opt_out_keyword"] and "example.test" not in json.dumps(stop.objects)


@pytest.mark.parametrize("change", [
    {"message_edit": {"mid": "ig_mid.1", "text": "new words", "num_edit": 1}},
    {"reaction": {"mid": "ig_mid.1", "action": "react"}}, {"read": {"mid": "ig_mid.1"}},
    {"postback": {"mid": "ig_mid.1", "title": "Yes", "payload": "YES"}}, {"message": {"admin_text": "handover"}},
    {"delivery": {"mids": ["ig_mid.1"], "watermark": NOW_MS}},   # a Page has this notice; Instagram's pages show none
])
def test_v030_other_instagram_events_are_dropped_alerted_and_audited(w, change):
    ev = {k: v for k, v in item().items() if k != "message"}
    r = post(w, {**ev, **change})
    assert r.objects == [] and r.drops == ["MSG-013"]
    assert [a["code"] for a in w.conn.alerts] == ["MSG-013"] and w.conn.audit_log[-1]["event"] == "webhook.dropped"


@pytest.mark.parametrize("mark", ["is_echo", "is_self"])
def test_v030_our_own_message_is_never_an_inbound_message(w, mark):
    """Meta also reports what the business itself sent. Even with the ids turned round it opens and stores nothing."""
    for sender, recipient in ((ACCOUNT, IGSID), (IGSID, ACCOUNT)):
        r = post(w, item(sender=sender, recipient=recipient, text="Our answer", **{mark: True}))
        assert r.objects == [] and r.drops == ["MSG-013"]
    assert not [c for c in w.conn.registry.conversations.values() if c["channel"] == "instagram"]


def test_v030_the_object_type_must_be_the_channel_of_the_account(w):
    """One Meta app can serve a Page and an Instagram account with one secret: each body type reaches its own only."""
    assert w.post_meta({**body(item(text="hi")), "object": "page"}, endpoint="meta-ig").drops == ["MSG-013"]
    fb = item(sender=FB_PSID, recipient="100200300500", text="hi")
    assert w.post_meta(body(fb), endpoint="meta-fb").drops == ["MSG-013"]
    assert len(w.post_meta({**body(fb), "object": "page"}, endpoint="meta-fb").objects) == 1


def test_v030_a_tapped_quick_reply_can_only_revoke(w):
    msg = post(w, item(text="No thanks", quick_reply={"payload": "STOP"})).objects[0]
    assert msg["content"]["text"] == "No thanks" and msg["content"]["flags"] == ["opt_out_keyword"]


def test_v030_an_instagram_stop_revokes_and_no_opt_in_can_grant(w):
    post(w, item(text="yes offers"))
    assert not [r for r in w.conn.ledger.records if r["channel"] == "instagram"]   # no number, so no country
    post(w, item("ig_mid.2", text="STOP"))
    mine = [r for r in w.conn.ledger.records if r["contactRef"] == "ct_0060" and r["state"] == "revoked"]
    assert len([r for r in mine if r["channel"] == "instagram"]) == 8
    assert {r["purpose"] for r in mine if r["channel"] != "instagram"} == {"marketing"}
    assert refused(w.send, reply(w)) == "MSG-006"


# --- a message id that names nothing, on every channel --------------------------------------------------------------
MISSING = object()
NO_ID = [MISSING, None, "", " \t", 0, ["ig_mid.1"], True, 1234.0, {"id": "x"}]
PERSON = {"instagram": IGSID, "messenger": FB_PSID, "whatsapp": WA_NUMBER, "sms": SMS_NUMBER}
STRANGER = {"instagram": SOMEBODY, "messenger": SOMEBODY, "whatsapp": "+966500000098", "sms": "+966500000098"}
every_channel = pytest.mark.parametrize("channel", list(PERSON))
no_id = pytest.mark.parametrize("bad", NO_ID)


def without_id(w, channel="instagram", bad=None, at=NOW_MS - MIN, notified=NOW_MS, sender=None, **message):
    """One message whose id is ``bad``. ``at`` is in milliseconds; an SMS of this provider carries no time."""
    sender = PERSON[channel] if sender is None else sender
    if channel in META:
        obj, endpoint, ours, _ = META[channel]
        one = item(bad, ts=at, sender=sender, recipient=ours, **message)
        holder, key = one["message"], "mid"
        send = lambda: w.post_meta({"object": obj, "entry": [{"id": ours, "time": notified, "messaging": [one]}]},
                                   endpoint=endpoint)
    elif channel == "whatsapp":
        one = holder = {**w.wa_text(message["text"], mid=bad, sender=sender),
                        "timestamp": str(at // 1000) if isinstance(at, int) else at}
        if "quick_reply" in message:
            one.update(type="button", button={"text": message["text"], "payload": message["quick_reply"]["payload"]})
        key, send = "id", lambda: w.post_meta(w.wa_body([one]))
    else:
        one = holder = {"type": "message", "id": bad, "from": sender, "text": message["text"],
                        **({"timestamp": at} if isinstance(at, str) else {})}
        key, send = "id", lambda: w.post_sms({"accountId": "SMSTEST0001", "events": [one]})
    if bad is MISSING:
        del holder[key]
    return send()


def revoked(w, channel, handle):
    reg = w.conn.registry
    contact = reg.contact_by_handle.get((T, channel, reg.handle_key(channel, handle)))
    return {(r["channel"], r["country"], r["purpose"]) for r in w.conn.ledger.records
            if contact and r["contactRef"] == contact and r["state"] == "revoked"}


def kept(w):
    """Everything a repeat must leave as it is."""
    reg, db = w.conn.registry, w.conn.durable._db
    return copy.deepcopy([w.conn.ledger.records, reg.inbound, reg.conversations, reg.contacts, reg.keyword_match,
                          *(db.execute("SELECT * FROM " + t).fetchall() for t in ("dedup", "stop_evidence", "parked"))])


def sources(w, channel):
    """The records of STOPs without an id: the made-up world holds one WhatsApp message of its own."""
    return [m for m in w.conn.registry.inbound.values() if m["channel"] == channel and m["messageId"] != INBOUND["messageId"]]


@every_channel
@no_id
def test_v030_a_message_without_a_usable_id_is_refused_on_every_channel(w, channel, bad):
    """Two people, one account, both ids name nothing: neither message is taken for a repeat of the other."""
    before = kept(w)
    for person in (PERSON[channel], STRANGER[channel]):
        r = without_id(w, channel, bad, sender=person, text="words")
        assert (r.http, r.objects, r.drops) == (200, [], ["MSG-013"]) and kept(w) == before
        assert w.conn.alerts[-1]["code"] == "MSG-013" and w.conn.audit_log[-1]["event"] == "webhook.dropped"


@every_channel
@no_id
@pytest.mark.parametrize("words", [{"text": "STOP"}, {"text": "إلغاء"},
                                   {"text": "My name is Huda", "quick_reply": {"payload": "STOP"}}])
def test_v030_a_stop_without_a_usable_message_id_still_revokes_for_its_sender(w, channel, bad, words):
    """The id names the message; the STOP is about the person. The message itself is dropped as any other without an id."""
    if channel == "sms":
        words = {"text": words["text"].replace("My name is Huda", "الغاء الاشتراك")}      # an SMS has no buttons
    person = STRANGER[channel]
    r = without_id(w, channel, bad, sender=person, **words)
    assert (r.http, r.objects, r.drops) == (200, [], ["MSG-013"]) and [a["code"] for a in w.conn.alerts] == ["MSG-013"]
    assert w.conn.audit_log[-1]["event"] == "webhook.dropped" and w.conn.audit_log[-1]["tenantId"] == T
    assert len(revoked(w, channel, person)) == 8 + 3 * 4
    (source,) = sources(w, channel)
    assert schema_ok(source) and source["content"]["flags"] == ["opt_out_keyword"]
    contact = w.conn.registry.conversations[(T, source["conversationId"])]["contactRef"]
    revokes = [c for c in w.conn.ledger.records if c["contactRef"] == contact]
    assert {c["sourceMessageId"] for c in revokes} == {source["messageId"]}
    assert not {"text", "payload"} & set(source["content"])
    assert "message.received" not in [a["event"] for a in w.conn.audit_log]
    assert words["text"] not in json.dumps([source, w.conn.audit_log, w.conn.alerts, revokes], ensure_ascii=False)
    before = kept(w)
    w.tick(minutes=5)
    assert without_id(w, channel, bad, sender=person, **words).drops == ["MSG-013"] and kept(w) == before


def test_v030_after_a_stop_without_an_id_nothing_goes_out_to_that_person(w):
    post(w, item(text="hi"))
    assert w.send(reply(w))["messageId"]
    without_id(w, text="STOP")
    assert refused(w.send, reply(w, idempotencyKey="01J8ZK3QW5V6X7Y8Z9A0B1C261")) == "MSG-006"
    assert conv(w)["windowOpenUntil"] == "2026-01-02T11:59:00Z"      # the STOP itself opens and moves nothing


@every_channel
@pytest.mark.parametrize("at,why", [(NOW_MS - MIN, None), (None, "missing"), ("soon", "malformed"),
                                    (1000000000000, "implausible")])
def test_v030_two_stops_without_an_id_are_never_one(w, channel, at, why):
    """Two people, the same words, the same time, or none: each STOP counts, whatever else came without an id."""
    without_id(w, channel, at=at, text="words", sender=STRANGER[channel])
    for person in (STRANGER[channel], PERSON[channel]):
        assert "MSG-013" in without_id(w, channel, at=at, text="STOP", sender=person).drops
        assert len({k for k in revoked(w, channel, person) if k[0] == channel}) == 8
    found = sources(w, channel)
    assert len({m["webhook"]["dedupKey"] for m in found}) == 2 and all(schema_ok(m) for m in found)
    assert {m.get("providerTimeRejected") for m in found} == {why if channel != "sms" or at == "soon" else None}


def opt_in_on_whatsapp(w, at, number=WA_NUMBER):
    """The keyword grants marketing in the number's country."""
    r = w.post_meta(w.wa_body([w.wa_text("yes offers", mid="wamid.in", sender=number, ts=str(int(at.timestamp())))]))
    assert r.drops == [] and len(r.objects) == 1


def may_market(w, contact="ct_0042"):
    mine = [r for r in w.conn.ledger.records if (r["contactRef"], r["channel"], r["country"], r["purpose"])
            == (contact, "whatsapp", "SA", "marketing")]
    return bool(mine) and mine[-1]["state"] == "granted"


@pytest.fixture
def later(w):
    w.tick(days=60)                                       # past the consent records of the made-up world
    return w


@pytest.mark.parametrize("channel", ["messenger", "whatsapp"])       # ct_0042 writes on both
@pytest.mark.parametrize("at", ["its own", None, "soon", 1000000000000])
@pytest.mark.parametrize("minutes", [1, 10])                         # inside and outside the allowed clock skew
def test_v030_a_stop_without_an_id_counts_again_after_the_persons_own_opt_in(later, channel, at, minutes):
    """Without an id or a usable time the second STOP looks like the first one's repeat. It still counts."""
    w = later
    now = lambda: int(w.clock[0].timestamp() * 1000)
    stop = lambda: without_id(w, channel, text="STOP", at=now() if at == "its own" else at)
    stop()
    assert not may_market(w)
    w.tick(minutes=minutes)
    opt_in_on_whatsapp(w, w.clock[0])
    assert may_market(w)
    w.tick(minutes=minutes)
    stop()
    assert not may_market(w)


def test_v030_an_sms_stop_without_an_id_counts_again_for_everybody_with_that_number(later):
    """The opt-in may be another contact's: one number, one contact on SMS and one on WhatsApp."""
    w, number = later, "+966500000097"
    w.conn.registry.add_contact(T, "ct_s", "sms", number, "SA")
    w.conn.registry.add_contact(T, "ct_w", "whatsapp", number, "SA")
    without_id(w, "sms", text="STOP", sender=number)
    w.tick(minutes=10)
    opt_in_on_whatsapp(w, w.clock[0], number)
    assert may_market(w, "ct_w")
    w.tick(minutes=10)
    without_id(w, "sms", text="STOP", sender=number)
    assert not may_market(w, "ct_w")


@pytest.mark.parametrize("channel", ["messenger", "whatsapp"])
def test_v030_an_old_stop_without_an_id_does_not_end_a_later_opt_in(later, channel):
    """Its own time says that it is the older one (rule 16), also long after the repeat list is emptied."""
    w = later
    sent = int(w.clock[0].timestamp() * 1000)
    without_id(w, channel, text="STOP", at=sent)
    w.tick(minutes=10)
    opt_in_on_whatsapp(w, w.clock[0])
    for hours in (1, 24 * 30):
        w.tick(hours=hours)
        w.conn.purge()
        without_id(w, channel, text="STOP", at=sent)
        assert may_market(w)


def test_v030_an_opt_in_sent_between_two_stops_without_id_or_time_lifts_nothing(later):
    """The opt-in is delivered after both. The time of the notification tells the second STOP from the first."""
    w = later
    stop = lambda: without_id(w, "messenger", text="STOP", at=None, notified=int(w.clock[0].timestamp() * 1000))
    stop()
    w.tick(minutes=5)
    between = w.clock[0]
    w.tick(minutes=5)
    stop()
    opt_in_on_whatsapp(w, between)
    assert not may_market(w)


@every_channel
def test_v030_a_failure_while_a_stop_without_an_id_is_applied_is_finished_by_the_repeat(w, monkeypatch, channel):
    fail_once(monkeypatch, w.conn.ledger, "append", lambda rec, *_: rec["country"] == "QA")
    stop = lambda: without_id(w, channel, text="STOP", at=None, sender=STRANGER[channel])
    broken = stop()
    assert broken.http == 500 and broken.objects == []
    again = stop()
    assert (again.http, again.objects) == (200, []) and again.drops == ["MSG-013"]
    assert len(revoked(w, channel, STRANGER[channel])) == 20 and len(sources(w, channel)) == 1


@every_channel
@no_id
@pytest.mark.parametrize("words", [{"text": "yes offers"}, {"text": "نعم عروض"}, {"text": "START"},
                                   {"text": "words", "quick_reply": {"payload": "yes offers"}}])
@pytest.mark.parametrize("stopped", [False, True])
def test_v030_a_word_that_gives_consent_opens_nothing_without_a_message_id(w, channel, bad, words, stopped):
    if stopped:
        without_id(w, channel, text="STOP")
        w.tick(minutes=5)
    before = kept(w)
    for person in (PERSON[channel], STRANGER[channel]):
        r = without_id(w, channel, bad, sender=person, at=NOW_MS + stopped * 4 * MIN, **words)
        assert (r.http, r.objects, r.drops) == (200, [], ["MSG-013"]) and kept(w) == before


@every_channel
@pytest.mark.parametrize("nobody", ["", 0, "the account"])
def test_v030_a_stop_without_an_id_from_nobody_or_from_the_account_itself_revokes_nothing(w, channel, nobody):
    if nobody == "the account":
        nobody = META[channel][2] if channel in META else "SMSTEST0001"
    before = kept(w)
    r = without_id(w, channel, text="STOP", sender=nobody)
    assert (r.http, r.objects) == (200, []) and len(r.drops) == 1 and kept(w) == before


def test_v030_a_deleted_or_marked_item_without_an_id_is_no_stop(w):
    before = kept(w)
    for mark in ("is_deleted", "is_echo", "is_self"):
        assert without_id(w, text="STOP", **{mark: True}).drops == ["MSG-013"] and kept(w) == before


@pytest.mark.parametrize("channel", ["whatsapp", "sms"])
def test_v030_a_delivery_notice_without_a_usable_id_is_refused_and_the_good_one_beside_it_counts(w, channel):
    account = "ca_wa_test_1" if channel == "whatsapp" else "ca_sms_test_1"
    w.conn.durable.register_send("msg_ours_1", T, channel, account, "71", "2026-01-01T11:59:00Z")
    before = kept(w)
    if channel == "whatsapp":
        notices = [{"id": x, "status": "delivered", "timestamp": str(NOW_MS // 1000)} for x in (*NO_ID[1:], 71)]
        r = w.post_meta(w.wa_body(statuses=notices))
    else:
        notices = [{"type": "status", "id": "ev", "messageId": x, "status": "delivered"} for x in (*NO_ID[1:], 71)]
        r = w.post_sms({"accountId": "SMSTEST0001", "events": notices})
    assert r.http == 200 and r.drops == ["MSG-013"] * len(NO_ID[1:]) and [o["messageId"] for o in r.objects] == ["msg_ours_1"]
    assert kept(w)[-1] == before[-1] == []                # nothing without an id is parked


@pytest.mark.parametrize("channel", ["whatsapp", "sms"])
def test_v030_a_number_and_its_text_are_one_message_on_every_channel(w, channel):
    assert len(without_id(w, channel, 71, text="hi").objects) == 1
    again = without_id(w, channel, "71", text="hi")
    assert (again.objects, again.drops) == ([], [])


# --- a person withdraws a message --------------------------------------------------------------------------------
def test_v030_a_withdrawal_removes_the_words_and_keeps_the_proof(w):
    msg = post(w, item(text="my private address")).objects[0]
    before = copy.deepcopy(msg["content"])
    msg["content"]["payload"] = "PRIVATE_BUTTON"          # no Instagram message has one today; the rule names both
    r = withdraw(w, text="my private address")           # words beside the mark are never read or stored
    d = r.objects[0]
    assert schema_ok(d) and d["kind"] == "message_deletion" and d["messageId"] == msg["messageId"]
    assert r.drops == [] and "private" not in json.dumps([r.objects, list(w.conn.registry.inbound.values())])
    assert msg["content"] == {"type": "withdrawn", "contentHash": before["contentHash"], "flags": [], "dataClass": "C3"}
    assert schema_ok(msg) and "private" not in json.dumps(w.conn.audit_log)
    assert w.conn.audit_log[-1] == {"event": "message.withdrawn", "tenantId": T, "messageId": msg["messageId"],
                                    "providerMessageId": "ig_mid.1", "channel": "instagram"}


def test_v030_a_withdrawal_is_no_repeat_of_its_message_and_its_own_repeat_records_nothing(w):
    post(w, item(text="hi"))
    assert len(withdraw(w).objects) == 1
    n = len(w.conn.audit_log)
    withdraw(w)
    assert len(w.conn.audit_log) == n and len(stored(w)) == 1


def test_v030_both_arrival_orders_end_the_same(w):
    post(w, item("ig_mid.a", text="words"))
    withdraw(w, "ig_mid.a")
    first = withdraw(w, "ig_mid.b").objects[0]
    assert first["messageId"] is None and schema_ok(first)
    late = post(w, item("ig_mid.b", text="words")).objects[0]
    a, b = stored(w, "ig_mid.a")[0], stored(w, "ig_mid.b")[0]
    assert late is b and a["content"] == b["content"] and "text" not in b["content"] and schema_ok(b)
    assert conv(w)["windowOpenUntil"] is None and refused(w.send, reply(w)) == "MSG-003"


@pytest.mark.parametrize("ts,why", [(None, "missing"), ("1767268740000", "malformed"), (NOW_MS - 90 * 24 * HOUR, None),
                                    (NOW_MS + 5 * HOUR, None)])
def test_v030_a_withdrawal_is_honoured_whatever_its_time(w, ts, why):
    post(w, item(text="words"))
    d = withdraw(w, ts=ts).objects[0]
    assert stored(w)[0]["content"]["type"] == "withdrawn" and schema_ok(d)
    assert d["webhook"]["providerTimestampRaw"] == (None if why else ts)
    assert [a["code"] for a in w.conn.alerts] == (["bad_timestamp"] if why else [])


@pytest.mark.parametrize("first", ["message", "withdrawal"])
def test_v030_a_withdrawn_stop_stays_a_stop(w, first):
    steps = [lambda: post(w, item(text="STOP")), lambda: withdraw(w)]
    for step in steps if first == "message" else reversed(steps):
        step()
    m = stored(w)[0]
    assert m["content"]["type"] == "withdrawn" and m["content"]["flags"] == ["opt_out_keyword"] and schema_ok(m)
    assert len([r for r in w.conn.ledger.records if r["contactRef"] == "ct_0060"]) == 20
    assert refused(w.send, reply(w)) in ("MSG-003", "MSG-006")


def test_v030_the_window_falls_back_to_the_last_message_that_still_stands(w):
    post(w, item("ig_mid.1", ts=NOW_MS - 120 * MIN, text="first"))
    post(w, item("ig_mid.2", ts=NOW_MS - 10 * MIN, text="second"))
    withdraw(w, "ig_mid.2")
    assert conv(w)["windowOpenUntil"] == "2026-01-02T10:00:00Z" and w.send(reply(w))["messageId"]
    withdraw(w, "ig_mid.1")
    assert conv(w)["windowOpenUntil"] is None and refused(w.send, reply(w)) == "MSG-003"


def test_v030_a_withdrawal_never_moves_the_window_later(w):
    post(w, item("ig_mid.1", text="first"))
    c = conv(w)
    c.update(windowOpenUntil="2026-01-01T13:00:00Z", lastInboundAt="2025-12-31T13:00:00Z")
    post(w, item("ig_mid.2", ts=NOW_MS - 30 * HOUR, text="older"))
    withdraw(w, "ig_mid.2")
    assert c["windowOpenUntil"] == "2026-01-01T13:00:00Z"


def test_v030_a_withdrawal_reaches_only_its_own_tenant(w):
    """The account belongs to one tenant already; this holds even if another tenant's record names the same account."""
    msg = post(w, item(text="ours")).objects[0]
    reg, theirs = w.conn.registry, copy.deepcopy({**msg, "tenantId": OTHER})
    reg.inbound[(OTHER, "msg_x")] = theirs
    reg.conversations[(OTHER, msg["conversationId"])] = {**copy.deepcopy(conv(w)), "tenantId": OTHER}
    withdraw(w)
    assert msg["content"]["type"] == "withdrawn" and theirs["content"]["text"] == "ours"


def test_v030_the_window_never_falls_back_to_a_stop(w):
    post(w, item("ig_mid.1", ts=NOW_MS - 120 * MIN, text="first"))
    post(w, item("ig_mid.2", ts=NOW_MS - 60 * MIN, text="STOP"))
    post(w, item("ig_mid.3", ts=NOW_MS - 10 * MIN, text="third"))
    withdraw(w, "ig_mid.3")
    assert conv(w)["windowOpenUntil"] == "2026-01-02T10:00:00Z"


def test_v030_a_withdrawal_reaches_only_its_own_account_and_message(w):
    w.post_meta({**body(item(sender=FB_PSID, recipient="100200300500", text="kept")), "object": "page"}, endpoint="meta-fb")
    post(w, item("ig_mid.2", text="kept too"))
    withdraw(w)
    kept = [m["content"].get("text") for m in stored(w) + stored(w, "ig_mid.2")]
    assert kept == ["kept", "kept too"]


def fail_once(monkeypatch, obj, name, when=lambda *a: True):
    """The next matching call of one step fails, every later one works."""
    real, left = getattr(obj, name), [1]

    def call(*a, **kw):
        if left and when(*a):
            left.pop()
            raise RuntimeError("made-up failure")
        return real(*a, **kw)
    monkeypatch.setattr(obj, name, call)


@pytest.mark.parametrize("step", ["keep_withdrawal", "erase", "seen_inbound", "alert", "webhook.time_rejected",
                                  "message.withdrawn", "claim_inbound"])
def test_v030_a_failure_at_any_step_of_a_withdrawal_is_finished_by_the_repeat(w, monkeypatch, step):
    """#1006 review, Medium: whoever holds a copy erases it on the object, so one failure must never swallow it."""
    msg = post(w, item(text="words")).objects[0]
    if step in ("keep_withdrawal", "seen_inbound", "claim_inbound"):
        fail_once(monkeypatch, w.conn.durable, step)
    elif step == "erase":
        fail_once(monkeypatch, withdrawal, "erase")
    elif step == "alert":
        fail_once(monkeypatch, w.conn, "alert")
    else:
        fail_once(monkeypatch, w.conn, "audit", lambda event, *_: event == step)
    broken = withdraw(w, ts=None)                        # no time, so the alert and its audit line are steps too
    assert broken.http == 500 and broken.objects == []
    again = withdraw(w, ts=None)
    assert again.http == 200 and [o["messageId"] for o in again.objects] == [msg["messageId"]]
    assert "text" not in msg["content"] and w.conn.audit_log[-1]["event"] == "message.withdrawn"
    lines = len(w.conn.audit_log)
    withdraw(w, ts=None)
    assert len(w.conn.audit_log) == lines


def test_v030_a_withdrawal_is_marked_seen_after_its_audit_line(w, monkeypatch):
    """A process that is stopped, not only one that raises, must leave the withdrawal to the next delivery."""
    post(w, item(text="words"))
    real, key = w.conn.audit, inbound_dedup_key("msg.meta_instagram", REF, "ig_mid.1:deleted")
    seen = []
    monkeypatch.setattr(w.conn, "audit", lambda event, *a: (seen.append((event, w.conn.durable.seen_inbound(key))),
                                                           real(event, *a)))
    withdraw(w)
    assert seen == [("message.withdrawn", False)] and w.conn.durable.seen_inbound(key)


def test_v030_an_old_store_file_gets_the_new_table_and_a_lost_one_is_refused(tmp_path):
    path = tmp_path / "old.db"
    DurableStore.create(path)._db.close()
    db = sqlite3.connect(path)
    db.executescript("DROP TABLE withdrawn; PRAGMA user_version = 0;")   # a file made by 0.2.0
    db.close()
    s = DurableStore(path)
    s.keep_withdrawal(withdrawal_mark(REF, "ig_mid.1", IGSID), "2026-01-01T12:00:00Z")
    assert s.is_withdrawn(withdrawal_mark(REF, "ig_mid.1", IGSID))
    assert not s.is_withdrawn(withdrawal_mark("ca_fb_test_1", "ig_mid.1", IGSID))
    s._db.execute("DROP TABLE withdrawn")
    s._db.close()
    with pytest.raises(StoreUnavailable):
        DurableStore(path)


# --- outgoing ----------------------------------------------------------------------------------------------------
def test_v030_a_reply_goes_out_inside_the_window_only(w):
    post(w, item(text="hi"))
    out = w.send(reply(w))
    assert w.conn.provider.outbox[-1]["text"] == REPLY["text"] and out["providerMessageId"]
    s = reply(w, idempotencyKey="01J8ZK3QW5V6X7Y8Z9A0B1C261")
    w.tick(hours=24)
    assert refused(w.send, s) == "MSG-003"


def test_v030_instagram_has_no_template_send(w):
    post(w, item(text="hi"))
    tpl = {k: v for k, v in REPLY.items() if k not in ("text", "conversationId")}
    tpl.update(mode="template", consentRef="cns_x",
               template={"templateId": "tpl_order_update", "category": "utility", "language": "ar", "params": []})
    assert refused(w.send, w.prepare(tpl)) == "MSG-003"


@pytest.mark.parametrize("text,ok", [
    ("a" * 999, True), ("a" * 1000, False),               # Meta's page says both: under 1,000 characters ...
    ("ن" * 500, True), ("ن" * 501, False),                 # ... and 1000 bytes; an Arabic letter takes two
    ("ن" * 499 + "ab", True), ("ن" * 499 + "abc", False), ("🙂" * 250, True), ("🙂" * 251, False),
])
def test_msg_017_text_limit_is_counted_in_bytes(w, text, ok):
    post(w, item(text="hi"))
    if ok:
        assert w.send(reply(w, text=text))["messageId"]
    else:
        assert refused(w.send, reply(w, text=text)) == "MSG-017" and w.conn.provider.outbox == []


def test_v030_no_automatic_reply_to_a_withdrawn_message(w):
    msg = post(w, item(text="hi")).objects[0]
    post(w, item("ig_mid.2", text="still here"))
    reg = w.conn.registry
    reg.policies[(T, "arp_1")] = {"channelAccountRef": REF, "confidenceThreshold": 0.9}
    reg.approved_texts[(T, "atx_1")] = {"policyRef": "arp_1", "intent": "greeting_ack", "text": "Hello"}
    send = {"tenantId": T, "autoReplyPolicyRef": "arp_1", "approvedTextId": "atx_1", "inboundMessageId": msg["messageId"],
            "conversationId": conv(w)["conversationId"], "channelAccountRef": REF, "classifiedIntent": "greeting_ack",
            "confidence": 0.95, "confidenceThreshold": 0.9}
    assert auto_reply_refusal(w.conn, send, NOW, set()) is None
    withdraw(w)
    assert auto_reply_refusal(w.conn, send, NOW, set()) == "inbound was withdrawn"
