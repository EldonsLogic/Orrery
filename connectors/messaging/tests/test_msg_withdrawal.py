"""connector-messaging 0.3.0 (WEB-035, ADR-0149): what a withdrawal reaches, who may make one, and what is kept of it
(review of #1006, 2026-12-25). Made-up data and test accounts only."""
import copy
import json
import os

import pytest

from msg_world import FB_PSID, NOW, OTHER, SMS_NUMBER, T
from test_msg_instagram import (ACCOUNT, CAP_IG, IGSID, NOW_MS, REF, body, conv, fail_once, item, post, refused, reply,
                                stored, w, withdraw)
from messaging_connector import Refused, registry, withdrawal
from messaging_connector.contract import withdrawal_mark
from messaging_connector.send import auto_reply_refusal

SOMEBODY = "880000000000099"
KEPT_HOURS = CAP_IG["webhook"]["dedupRetentionHours"]


def marks(w):
    return w.conn.durable._db.execute("SELECT * FROM withdrawn").fetchall()


def sms(w, text, mid="sms.1", sender=SMS_NUMBER):
    return w.post_sms({"accountId": "SMSTEST0001", "events": [{"type": "message", "id": mid, "from": sender, "text": text}]})


# --- M1: one message is one record, and the deletion names it --------------------------------------------------------
@pytest.mark.parametrize("step", ["is_withdrawn", "message.received", "revoke_from_stop"])
def test_v030_after_a_failure_and_a_repeat_the_deletion_names_the_message_that_was_handed_on(w, monkeypatch, step):
    if step == "is_withdrawn":
        fail_once(monkeypatch, w.conn.durable, step)
    elif step == "revoke_from_stop":
        fail_once(monkeypatch, w.conn.ledger, step)
    else:
        fail_once(monkeypatch, w.conn, "audit", lambda event, *_: event == step)
    words = "STOP" if step == "revoke_from_stop" else "words"
    broken = post(w, item(text=words))
    assert broken.http == 500 and broken.objects == []
    handed_on = post(w, item(text=words)).objects[0]["messageId"]
    assert [m["messageId"] for m in stored(w)] == [handed_on]
    assert withdraw(w).objects[0]["messageId"] == handed_on and "text" not in stored(w)[0]["content"]


@pytest.mark.parametrize("known", [True, False])
def test_v030_two_first_deliveries_of_a_stop_at_once_make_one_record(w, monkeypatch, known):
    """A STOP is never held back by the repeat list, so its second delivery may run inside the first."""
    sender = IGSID if known else SOMEBODY      # SOMEBODY never wrote before, so the contact is made here too
    stop, inner, real = item(text="STOP", sender=sender), [], w.conn.durable.seen_inbound

    def seen(key):
        if not inner:
            inner.append(None)
            inner[0] = post(w, stop)
        return real(key)
    monkeypatch.setattr(w.conn.durable, "seen_inbound", seen)
    outer = post(w, stop)
    assert (outer.http, inner[0].http, outer.drops, inner[0].drops) == (200, 200, [], [])
    ids = {m["messageId"] for m in outer.objects + inner[0].objects}
    assert ids == {m["messageId"] for m in stored(w)} and len(stored(w)) == 1
    assert len([k for k, c in w.conn.registry.contact_by_handle.items() if k[1] == "instagram"]) == (1 if known else 2)
    assert {withdraw(w, sender=sender).objects[0]["messageId"]} == ids and "text" not in stored(w)[0]["content"]


def test_v030_a_whatsapp_message_has_one_record_after_a_failure_and_a_repeat_too(w, monkeypatch):
    fail_once(monkeypatch, w.conn, "audit", lambda event, *_: event == "message.received")
    message = w.wa_body([w.wa_text("hi", mid="wamid.R1")])
    assert w.post_meta(message).http == 500
    assert [m["messageId"] for m in w.post_meta(message).objects] == [m["messageId"] for m in stored(w, "wamid.R1")]


def test_v030_a_repeated_stop_adds_no_second_record_and_a_replay_brings_no_words_back(w):
    """A STOP is applied on every delivery, also long after the repeat list is emptied; its record stays the one."""
    stop = item(text="No thanks", quick_reply={"payload": "STOP"})
    first = post(w, stop).objects[0]["messageId"]
    assert post(w, stop).objects == [] and len(stored(w)) == 1
    withdraw(w)
    w.tick(hours=KEPT_HOURS + 1)
    w.conn.purge()
    again = post(w, stop).objects
    assert [m["messageId"] for m in again] == [first] and len(stored(w)) == 1
    assert "No thanks" not in json.dumps([again, stored(w)])


def test_v030_a_mark_holds_for_its_own_account_only(w):
    args = ("ig_mid.1", IGSID)
    assert withdrawal_mark(REF, *args) != withdrawal_mark("ca_fb_test_1", *args)


def test_v030_only_the_same_message_of_the_same_person_takes_up_a_record(w):
    """An SMS provider may give an old event id to a new message once the repeat list is emptied."""
    first = sms(w, "one").objects[0]
    others = []
    for words, sender in (("two", SMS_NUMBER), ("one", "+966500000077")):
        w.conn.durable.purge_dedup("2100-01-01T00:00:00Z")
        others.append(sms(w, words, sender=sender).objects[0])
    assert len({m["messageId"] for m in [first, *others]}) == 3 and first["content"]["text"] == "one"


def test_v030_a_record_of_another_tenant_is_never_taken_up(w):
    """The event's key names one account of one tenant already; this holds even if another tenant's record carries it."""
    ours = post(w, item(text="STOP")).objects[0]
    theirs = copy.deepcopy({**ours, "tenantId": OTHER, "messageId": "msg_theirs"})
    w.conn.registry.inbound = {(OTHER, "msg_theirs"): theirs}
    w.conn.durable.purge_dedup("2100-01-01T00:00:00Z")
    assert post(w, item(text="STOP")).objects[0]["tenantId"] == T and (T, "msg_theirs") not in w.conn.registry.inbound


# --- M2: the mark names nobody and has an end ------------------------------------------------------------------------
def test_v030_the_mark_holds_no_name_and_goes_with_the_repeat_list(w):
    withdraw(w)
    (mark,) = marks(w)
    for known in (REF, "ig_mid.1", IGSID, ACCOUNT, T):
        assert known not in json.dumps(mark)
    w.tick(hours=KEPT_HOURS)
    w.conn.purge()
    assert marks(w) == [mark]                             # to the hour ...
    w.tick(seconds=1)
    w.conn.purge()
    assert marks(w) == []                                 # ... and not a second longer
    assert not w.conn.durable._db.execute("SELECT 1 FROM dedup").fetchall()


def test_v030_the_mark_outlives_every_message_that_could_still_be_taken(w):
    withdraw(w)
    sent = item(ts=NOW_MS + 299 * 1000, text="words")     # as late as our clocks may differ
    w.tick(hours=CAP_IG["webhook"]["maxEventAgeHours"])
    w.conn.purge()
    assert post(w, sent).objects[0]["content"]["type"] == "withdrawn"
    withdraw(w, "ig_mid.2")
    w.tick(hours=KEPT_HOURS + 1)
    w.conn.purge()
    assert marks(w) == [] and post(w, item("ig_mid.2", ts=sent["timestamp"], text="words")).drops == ["too_old"]
    assert stored(w, "ig_mid.2") == []


def test_v030_a_message_that_lands_while_its_withdrawal_is_written_loses_its_words(w, monkeypatch):
    """The mark is written first and the message looked for after it, so no message slips between the two."""
    real, landed = w.conn.durable.keep_withdrawal, []

    def keep(mark, at):
        if not landed:
            landed.append(post(w, item(text="words")).objects[0])
        real(mark, at)
    monkeypatch.setattr(w.conn.durable, "keep_withdrawal", keep)
    d = withdraw(w).objects[0]
    assert landed[0]["content"]["type"] == "withdrawn" and d["messageId"] == landed[0]["messageId"]


def test_v030_the_purge_waits_for_the_longest_period_of_any_account(w):
    w.conn.registry.capabilities["ca_wa_test_1"]["webhook"]["dedupRetentionHours"] = KEPT_HOURS + 100
    withdraw(w)
    w.tick(hours=KEPT_HOURS + 99)
    w.conn.purge()
    assert len(marks(w)) == 1


# --- M3: no real account while the kept hash can be guessed ----------------------------------------------------------
def test_v030_no_real_instagram_account_before_its_open_points_are_closed(w, monkeypatch):
    token = os.urandom(16)
    ref = "secret://tenant/t_demo_trading/msg/ig-live"
    w.conn.secrets.put(ref, "v1", token, "token")
    w.conn.provider.accounts[token] = {"providerAccountId": "100200300888", "accountClass": "live"}
    w.conn.registry.bind_account(T, "ca_ig_live", "100200300888")
    draft = {k: v for k, v in CAP_IG.items() if k != "credentialCheck"}
    draft.update(channelAccountRef="ca_ig_live", tokenRef=ref, sandbox=False, siteClass="production",
                 legalClearanceRef="lgc_t_demo_ig_1")
    monkeypatch.setattr(registry, "OPEN_LEGAL", ())       # as if counsel had answered
    assert refused(w.conn.connect, draft) == "production_hold"
    assert registry.OPEN_BEFORE_LIVE["instagram"] == ("Q-MT-17", "Q-MT-18")
    monkeypatch.setitem(registry.OPEN_BEFORE_LIVE, "instagram", ())
    assert w.conn.connect(draft)["siteClass"] == "production"


# --- M4: whoever holds a copy can ask, and is told again -------------------------------------------------------------
def test_v030_whoever_holds_a_copy_can_ask_whether_the_message_was_withdrawn(w):
    mid = post(w, item(text="words")).objects[0]["messageId"]
    assert w.conn.is_withdrawn(T, mid) is False
    withdraw(w)
    w.tick(hours=KEPT_HOURS + 1)
    w.conn.purge()                                        # the answer does not depend on the mark
    assert w.conn.is_withdrawn(T, mid) is True
    assert refused(w.conn.is_withdrawn, OTHER, mid) == "MSG-014"
    assert refused(w.conn.is_withdrawn, T, "msg_unknown") == "unknown_ref"   # never "no"


def test_v030_a_repeated_withdrawal_is_handed_on_again_and_audited_once(w):
    """The caller may have stopped before it told anybody, so the provider's repeat gives it the same object."""
    post(w, item(text="words"))
    first = withdraw(w).objects
    lines = len(w.conn.audit_log)
    w.tick(minutes=5)
    again = withdraw(w).objects
    assert len(first) == len(again) == 1 and len(w.conn.audit_log) == lines
    for field in ("messageId", "providerMessageId"):
        assert again[0][field] == first[0][field]
    assert again[0]["webhook"]["dedupKey"] == first[0]["webhook"]["dedupKey"]


# --- L1 to L4, L7, L8, L10 -------------------------------------------------------------------------------------------
def test_v030_a_deletion_whose_object_is_refused_still_erases_and_is_repeated(w, monkeypatch):
    post(w, item(text="words"))
    real, left = withdrawal.require_schema, [1]

    def broken(obj):
        if left:
            left.pop()
            raise Refused("schema_unchecked")
        return real(obj)
    monkeypatch.setattr(withdrawal, "require_schema", broken)
    r = withdraw(w)
    assert r.http == 500 and r.objects == [] and "text" not in stored(w)[0]["content"] and len(marks(w)) == 1
    assert len(withdraw(w).objects) == 1


@pytest.mark.parametrize("mark", ["is_deleted", "is_echo", "is_self"])
@pytest.mark.parametrize("value", ["false", "true", 0, 1, [], {}])
def test_v030_a_mark_that_is_no_boolean_is_unknown_and_erases_nothing(w, mark, value):
    post(w, item(text="words"))
    r = post(w, item(text="words", **{mark: value}))
    assert r.objects == [] and r.drops == ["MSG-013"] and marks(w) == []
    assert stored(w)[0]["content"]["text"] == "words"


@pytest.mark.parametrize("mark", ["is_deleted", "is_echo", "is_self"])
def test_v030_an_empty_mark_counts_as_none_so_a_stop_beside_it_counts(w, mark):
    before = len(w.conn.ledger.records)
    r = post(w, item(text="STOP", **{mark: None}))
    assert r.drops == [] and r.objects[0]["content"]["flags"] == ["opt_out_keyword"] and marks(w) == []
    assert len(w.conn.ledger.records) > before


@pytest.mark.parametrize("marks_sent", [{}, {"is_echo": None}, {"is_self": None}, {"is_deleted": None}, {"is_echo": False}])
@pytest.mark.parametrize("channel", ["instagram", "messenger"])
@pytest.mark.parametrize("named", ["recipient", "entry"])
def test_v030_what_the_account_itself_sent_is_never_a_customers_whatever_the_marks_say(w, marks_sent, channel, named):
    """Meta names the business's account as the sender of what it sent, and in entry.id. The person's own STOP counts."""
    obj, endpoint, ours, person = (("instagram", "meta-ig", ACCOUNT, IGSID) if channel == "instagram"
                                   else ("page", "meta-fb", "100200300500", FB_PSID))
    reg = w.conn.registry
    sender = ours if named == "recipient" else "100000000000077"     # each id is enough when the other one differs
    sent = {**body(item(text="STOP", sender=sender, recipient=ours, **marks_sent)), "object": obj}
    sent["entry"][0]["id"] = sender if named == "entry" else None
    state = lambda: (len(reg.contacts), len(reg.inbound), len(reg.conversations), len(w.conn.ledger.records))
    before = state()
    r = w.post_meta(sent, endpoint=endpoint)
    assert (r.http, r.objects, r.drops, state()) == (200, [], ["MSG-013"], before)
    theirs = {**body(item(text="STOP", sender=person, recipient=ours, **marks_sent)), "object": obj}
    theirs["entry"][0]["id"] = ours
    r = w.post_meta(theirs, endpoint=endpoint)
    assert r.drops == [] and r.objects[0]["content"]["flags"] == ["opt_out_keyword"]
    assert len(w.conn.ledger.records) > before[3]


META = {"instagram": ("instagram", "meta-ig", ACCOUNT, IGSID), "messenger": ("page", "meta-fb", "100200300500", FB_PSID)}


def meta_post(w, channel, entry_id, **kw):
    obj, endpoint, ours, person = META[channel]
    sent = {**body(item(**{"sender": person, "recipient": ours, **kw})), "object": obj}
    sent["entry"][0]["id"] = entry_id
    return w.post_meta(sent, endpoint=endpoint)


@pytest.mark.parametrize("channel", ["instagram", "messenger"])
@pytest.mark.parametrize("number_at", [("sender",), ("named",), ("sender", "named")])
@pytest.mark.parametrize("named", ["recipient", "entry"])
def test_v030_the_accounts_own_message_is_dropped_also_when_an_id_is_a_number(w, channel, number_at, named):
    ours = META[channel][2]
    own = ours if named == "recipient" else "100000000000077"
    sender, other = (int(own) if at in number_at else own for at in ("sender", "named"))
    reg = w.conn.registry
    state = lambda: (len(reg.contacts), len(reg.inbound), len(reg.conversations), len(w.conn.ledger.records))
    before = state()
    r = meta_post(w, channel, other if named == "entry" else None, text="STOP", sender=sender, is_echo=None,
                  recipient=other if named == "recipient" else ours)
    assert (r.http, r.objects, r.drops, state()) == (200, [], ["MSG-013"], before)


@pytest.mark.parametrize("channel", ["instagram", "messenger"])
def test_v030_a_persons_stop_counts_when_ids_are_numbers_and_stays_one_person_and_one_message(w, channel):
    reg, (_, _, ours, person) = w.conn.registry, META[channel]
    before = len(w.conn.ledger.records)
    r = meta_post(w, channel, int(ours), mid=71, text="STOP", sender=int(person), recipient=int(ours))
    assert r.drops == [] and r.objects[0]["content"]["flags"] == ["opt_out_keyword"]
    contacts, records = len(reg.contacts), len(w.conn.ledger.records)
    assert records > before
    again = meta_post(w, channel, ours, mid="71", text="STOP")
    assert (again.objects, again.drops) == ([], [])          # the same message, whichever way its ids are written
    assert len(meta_post(w, channel, ours, mid="72", text="hi").objects) == 1
    assert (len(reg.contacts), len(w.conn.ledger.records)) == (contacts, records)
    assert len({m["conversationId"] for m in reg.inbound.values() if m["channel"] == channel}) == 1


def test_v030_a_withdrawal_with_number_ids_reaches_its_message(w):
    post(w, item("71", text="words"))
    assert withdraw(w, 71, sender=int(IGSID)).drops == []
    assert stored(w, "71")[0]["content"]["type"] == "withdrawn"


@pytest.mark.parametrize("bad", [True, False, 1234.0, 0.5, float("nan"), -5, 0, ["880000000000060"], {"id": "x"}])
@pytest.mark.parametrize("where", ["sender", "recipient", "entry", "mid"])
@pytest.mark.parametrize("channel", ["instagram", "messenger"])
def test_v030_anything_else_in_place_of_an_id_is_dropped(w, channel, where, bad):
    before = len(w.conn.ledger.records)
    r = meta_post(w, channel, bad if where == "entry" else None, text="STOP", **({} if where == "entry" else {where: bad}))
    assert (r.http, r.objects, r.drops, len(w.conn.ledger.records)) == (200, [], ["MSG-013"], before)


BLANK = ["", " ", "\t\r\n", "\u00a0\u2003"]     # no text at all, or nothing but white space


@pytest.mark.parametrize("empty", [None, *BLANK])
def test_v030_an_empty_entry_id_never_loses_a_stop(w, empty):
    assert meta_post(w, "instagram", empty, text="STOP").objects[0]["content"]["flags"] == ["opt_out_keyword"]


@pytest.mark.parametrize("blank", [None, *BLANK])
@pytest.mark.parametrize("channel", ["instagram", "messenger"])
def test_v030_a_blank_message_id_is_refused_so_it_never_hides_somebody_elses_message(w, channel, blank):
    """Two people write to one account, each message with a blank id: the second one is no repeat of the first."""
    reg = w.conn.registry
    state = lambda: (len(reg.contacts), len(reg.inbound), len(reg.conversations), len(w.conn.ledger.records))
    before = state()
    for sender in (META[channel][3], SOMEBODY):
        r = meta_post(w, channel, None, mid=blank, text="words", sender=sender)
        assert (r.http, r.objects, r.drops, state()) == (200, [], ["MSG-013"], before)
        assert w.conn.alerts[-1]["code"] == "MSG-013" and w.conn.audit_log[-1]["event"] == "webhook.dropped"


@pytest.mark.parametrize("blank", [None, *BLANK])
def test_v030_a_withdrawal_with_a_blank_message_id_erases_nothing_and_leaves_no_mark(w, blank):
    post(w, item(text="words"))
    r = withdraw(w, blank)
    assert (r.objects, r.drops, marks(w)) == ([], ["MSG-013"], [])
    assert stored(w)[0]["content"]["text"] == "words"


@pytest.mark.parametrize("blank", BLANK)
@pytest.mark.parametrize("channel", ["instagram", "messenger"])
@pytest.mark.parametrize("where,code", [("sender", "MSG-013"), ("recipient", "MSG-002")])
def test_v030_a_blank_id_is_neither_a_person_nor_an_account(w, channel, where, code, blank):
    contacts = len(w.conn.registry.contacts)
    r = meta_post(w, channel, None, text="STOP", **{where: blank})
    assert (r.http, r.objects, r.drops, len(w.conn.registry.contacts)) == (200, [], [code], contacts)


def test_v030_each_bad_id_in_a_delivery_notice_is_refused_on_its_own(w):
    """The good ids beside them still count: as a status of our own send, or parked until that send is recorded."""
    for message_id, provider_id in (("msg_ours_1", "m_ours"), ("msg_ours_2", "71")):
        w.conn.durable.register_send(message_id, T, "messenger", "ca_fb_test_1", provider_id, "2026-01-01T11:59:00Z")
    bad = [True, False, 1234.0, float("nan"), 0, -5, ["m_ours"], {"id": "m_ours"}, None, *BLANK]
    notice = {k: v for k, v in item(sender=FB_PSID, recipient="100200300500").items() if k != "message"}
    notice["delivery"] = {"mids": [*bad, "m_ours", 71, "m_not_yet"], "watermark": NOW_MS}
    r = w.post_meta({**body(notice), "object": "page"}, endpoint="meta-fb")
    assert r.http == 200 and r.drops == ["MSG-013"] * len(bad)
    assert [(o["messageId"], o["providerMessageId"]) for o in r.objects] == [("msg_ours_1", "m_ours"), ("msg_ours_2", "71")]
    parked = w.conn.durable._db.execute("SELECT providerMessageId FROM parked").fetchall()
    assert parked == [("m_not_yet",)]


def test_v030_a_bad_piece_in_a_batch_never_loses_the_good_ones_beside_it(w):
    post(w, item("ig_mid.0", text="to be withdrawn"))
    sent = body(item("", text="bad"), item("ig_mid.1", text="good"), item(True, text="bad"), 5,
                item("", is_deleted=True), item("ig_mid.0", is_deleted=True), item(["ig_mid.2"], text="bad"),
                item("ig_mid.2", text="STOP", sender=SOMEBODY))
    bad_entry = {**body(item("ig_mid.3", text="bad"))["entry"][0], "id": True}
    sent["entry"] += [bad_entry, None, body(item("ig_mid.4", text="good too"))["entry"][0]]
    r = w.post_meta(sent, endpoint="meta-ig")
    assert r.http == 200 and r.drops == ["MSG-013"] * 7
    assert [(o["kind"], o["providerMessageId"]) for o in r.objects] == [
        ("inbound_message", "ig_mid.1"), ("message_deletion", "ig_mid.0"), ("inbound_message", "ig_mid.2"),
        ("inbound_message", "ig_mid.4")]
    assert "text" not in stored(w, "ig_mid.0")[0]["content"]
    contact = w.conn.registry.conversations[(T, r.objects[2]["conversationId"])]["contactRef"]
    assert [c for c in w.conn.ledger.records if c["contactRef"] == contact and c["state"] == "revoked"]


# --- one company's message never touches another's -------------------------------------------------------------------
def post_all(w, *items):
    return w.post_meta(body(*items), endpoint="meta-app")


@pytest.fixture
def three(w):
    """Three Instagram accounts behind one Meta app secret: two of one company, one of another."""
    platform = "secret://platform/msg/meta-app-whsec"      # where the secret lies, never its value
    accounts = (("ca_ig_a1", T, "100200300701"), ("ca_ig_a2", T, "100200300702"), ("ca_ig_b1", OTHER, "100200300703"))
    for ref, tenant, account in accounts:
        cap = copy.deepcopy(CAP_IG)
        cap.update(tenantId=tenant, channelAccountRef=ref, webhookSecretRef=platform,
                   tokenRef="secret://tenant/%s/msg/%s" % (tenant, ref.replace("_", "-")))
        cap["credentialCheck"]["providerAccountId"] = account
        w.add_capability(cap)
    w.conn.register_endpoint("meta-app", "meta", platform)
    return accounts


def words_by_account(w):
    reg = w.conn.registry
    return {(t, reg.conversations[(t, m["conversationId"])]["channelAccountRef"]): m["content"].get("text")
            for (t, _), m in reg.inbound.items() if m["channel"] == "instagram"}


def test_v030_the_same_ordinary_ids_at_three_accounts_are_three_messages(w, three):
    """The repeat key, the withdrawal and its mark count for one account, and an account belongs to one company."""
    to = {ref: account for ref, _, account in three}
    all_words = {(tenant, ref): "words" for ref, tenant, _ in three}
    first = post_all(w, *(item(text="words", recipient=a) for a in to.values()))
    assert first.drops == [] and [o["tenantId"] for o in first.objects] == [T, T, OTHER]
    assert len({o["webhook"]["dedupKey"] for o in first.objects}) == 3 and words_by_account(w) == all_words
    assert post_all(w, *(item(text="words", recipient=a) for a in to.values())).objects == []
    for ref, tenant, account in three:                    # each withdrawal reaches its own account's message only
        r = post_all(w, item(recipient=account, is_deleted=True))
        assert r.drops == [] and [(o["tenantId"], o["channelAccountRef"]) for o in r.objects] == [(tenant, ref)]
        all_words[(tenant, ref)] = None
        assert words_by_account(w) == all_words


def test_v030_a_withdrawal_or_a_stop_at_one_account_holds_back_nothing_at_another(w, three):
    a1, a2, b1 = (account for _, _, account in three)
    post_all(w, item(recipient=a1, is_deleted=True))                         # comes before any message
    r = post_all(w, *(item(text="words", recipient=a) for a in (a1, a2, b1)))
    assert [o["content"].get("text") for o in r.objects] == [None, "words", "words"]
    r = post_all(w, *(item("ig_mid.2", text="STOP", recipient=a) for a in (a1, b1)))
    assert [o["tenantId"] for o in r.objects] == [T, OTHER]                  # both companies must hear it
    assert {t: any(c["tenantId"] == t and c["channel"] == "instagram" and c["state"] == "revoked"
                   for c in w.conn.ledger.records) for t in (T, OTHER)} == {T: True, OTHER: True}


def test_v030_a_mark_that_is_false_is_an_ordinary_message(w):
    r = post(w, item(text="words", is_deleted=False, is_echo=False, is_self=False))
    assert r.objects[0]["content"]["text"] == "words"


def test_v030_somebody_else_cannot_withdraw_a_message(w):
    post(w, item(text="words"))
    r = withdraw(w, sender=SOMEBODY)
    assert r.objects == [] and r.drops == ["MSG-013"]
    assert stored(w)[0]["content"]["text"] == "words" and w.conn.alerts[-1]["code"] == "MSG-013"
    assert w.conn.audit_log[-1]["event"] == "webhook.dropped" and w.conn.audit_log[-1]["tenantId"] == T


def test_v030_somebody_elses_withdrawal_that_came_first_reaches_nothing_either(w):
    withdraw(w, sender=SOMEBODY)
    assert post(w, item(text="words")).objects[0]["content"]["text"] == "words"
    assert conv(w)["windowOpenUntil"] is not None


@pytest.mark.parametrize("sender", [None, {}, {"id": None}, {"id": 5.0}, {"id": ""}, {"id": " "}])
def test_v030_a_withdrawal_that_names_nobody_erases_nothing(w, sender):
    post(w, item(text="words"))
    r = post(w, {**item(is_deleted=True), "sender": sender})
    assert r.objects == [] and r.drops == ["MSG-013"] and marks(w) == []
    assert stored(w)[0]["content"]["text"] == "words"


def test_v030_the_audit_line_names_the_message_when_its_withdrawal_came_first(w):
    withdraw(w)
    assert w.conn.audit_log[-1] == {"event": "message.withdrawn", "tenantId": T, "messageId": None,
                                    "providerMessageId": "ig_mid.1", "channel": "instagram"}


@pytest.mark.parametrize("mark", [{}, {"is_echo": True}])
def test_v030_a_deletion_of_our_own_message_leaves_no_mark_and_no_object(w, mark):
    post(w, item(text="hi"))
    ours = w.send(reply(w))["providerMessageId"]
    r = withdraw(w, ours, **mark)
    assert r.objects == [] and r.drops == ["MSG-013"] and marks(w) == []
    assert w.conn.durable.lookup_send(REF, ours) and stored(w)[0]["content"]["text"] == "hi"


@pytest.mark.parametrize("text,ok", [("a" * 999, True), ("a" * 1000, False), ("ن" * 500, True), ("ن" * 501, False)])
def test_msg_017_the_limit_holds_for_an_approved_text_too(w, text, ok):
    msg = post(w, item(text="hi")).objects[0]
    reg = w.conn.registry
    reg.policies[(T, "arp_1")] = {"channelAccountRef": REF, "confidenceThreshold": 0.9}
    reg.approved_texts[(T, "atx_1")] = {"policyRef": "arp_1", "intent": "greeting_ack", "text": text}
    send = {"tenantId": T, "autoReplyPolicyRef": "arp_1", "approvedTextId": "atx_1", "inboundMessageId": msg["messageId"],
            "conversationId": conv(w)["conversationId"], "channelAccountRef": REF, "classifiedIntent": "greeting_ack",
            "confidence": 0.95, "confidenceThreshold": 0.9}
    assert auto_reply_refusal(w.conn, send, NOW, set()) == (None if ok else "MSG-017")


def test_v030_only_instagram_bodies_are_read_out_of_a_list(w):
    """Meta's pages show the list for Instagram; every other channel keeps the one object it had before 0.3.0."""
    page = {**body(item(sender="7700000000000042", recipient="100200300500", text="hi")), "object": "page"}
    wa = w.wa_body([w.wa_text("hi")])
    assert w.post_meta([page], endpoint="meta-fb").drops == ["MSG-013"]
    assert w.post_meta([wa]).drops == ["MSG-013"]
    assert len(w.post_meta(page, endpoint="meta-fb").objects) == len(w.post_meta(wa).objects) == 1
