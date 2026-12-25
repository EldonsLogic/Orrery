"""connector-messaging 0.3.0 (WEB-035, ADR-0149): what a withdrawal reaches, who may make one, and what is kept of it
(review of #1006, 2026-12-25). Made-up data and test accounts only."""
import copy
import json
import os

import pytest

from msg_world import NOW, OTHER, SMS_NUMBER, T
from test_msg_instagram import (ACCOUNT, CAP_IG, IGSID, NOW_MS, REF, body, conv, fail_once, item, post, refused, reply,
                                stored, w, withdraw)
from messaging_connector import Refused, registry, withdrawal
from messaging_connector.send import auto_reply_refusal

SOMEBODY = "880000000000099"
KEPT_HOURS = CAP_IG["webhook"]["dedupRetentionHours"]


def marks(w):
    return w.conn.durable._db.execute("SELECT * FROM withdrawn").fetchall()


def sms(w, text, mid="sms.1", sender=SMS_NUMBER):
    return w.post_sms({"accountId": "SMSTEST0001", "events": [{"type": "message", "id": mid, "from": sender, "text": text}]})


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


@pytest.mark.parametrize("mark", ["is_deleted", "is_echo", "is_self"])
@pytest.mark.parametrize("value", ["false", "true", 0, 1, None, [], {}])
def test_v030_a_mark_that_is_no_boolean_is_unknown_and_erases_nothing(w, mark, value):
    post(w, item(text="words"))
    r = post(w, item(text="words", **{mark: value}))
    assert r.objects == [] and r.drops == ["MSG-013"] and marks(w) == []
    assert stored(w)[0]["content"]["text"] == "words"


def test_v030_a_mark_that_is_false_is_an_ordinary_message(w):
    r = post(w, item(text="words", is_deleted=False, is_echo=False, is_self=False))
    assert r.objects[0]["content"]["text"] == "words"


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
