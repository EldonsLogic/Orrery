"""connector-messaging 0.3.0 (WEB-035, ADR-0149): Instagram, and a person's withdrawal of a message.

Fictional data only. The rules JSON Schema cannot express are run against the connector's own code in
connectors/messaging/tests/test_msg_instagram.py. Run: python3 -m pytest contracts/tests -q
"""
import pytest

from test_messaging_contracts import C, DOC, SCHEMA, V, load

RULES = " ".join(SCHEMA["x-validator-rules"])


def fx(name):
    return load(C / ("examples/connector-messaging-%s.json" % name))


CAP, INBOUND, GONE = fx("capability-instagram"), fx("inbound-instagram-text"), fx("inbound-instagram-withdrawn")
DELETION, REPLY = fx("message-deletion-instagram"), fx("send-instagram-reply")


def with_hook(obj, **kw):
    return {**obj, "webhook": {**obj["webhook"], **kw}}


# every fixed value of the Instagram capability: another value is refused
@pytest.mark.parametrize("change", [
    {"channel": "messenger"}, {"serviceWindowHours": 168}, {"serviceWindowHours": None},
    {"templatesRequiredOutsideWindow": False}, {"maxTextBytes": 2000}, {"maxTextBytes": 999},
])
def test_v030_instagram_capability_values_are_fixed(change):
    assert V.is_valid(CAP) and not V.is_valid({**CAP, **change})


@pytest.mark.parametrize("change", [
    {"verification": "provider_signature"}, {"signedTimestamp": True, "replayWindowSeconds": 600},
    {"payloadTimestamp": False, "maxEventAgeHours": None, "timestampFormat": "none"},
    {"timestampFormat": "string_10_or_13_digits"}, {"providerRetryHours": 168}, {"providerRetryHours": None},
    {"maxEventAgeHours": 37}, {"dedupRetentionHours": 61},
])
def test_v030_instagram_webhook_values_are_fixed(change):
    assert not V.is_valid(with_hook(CAP, **change))


def test_v030_the_age_limit_covers_every_retry_and_sits_inside_dedup_retention():
    wh = CAP["webhook"]
    assert wh["maxEventAgeHours"] == wh["providerRetryHours"] + 24
    assert wh["dedupRetentionHours"] >= wh["maxEventAgeHours"] + 1


def test_v030_an_instagram_message_needs_its_integer_time_and_the_meta_signature():
    assert V.is_valid(INBOUND)
    assert not V.is_valid({k: v for k, v in INBOUND.items() if k != "providerTimestampRaw"})
    assert not V.is_valid({**INBOUND, "providerSentAt": None})
    assert not V.is_valid(with_hook(INBOUND, verification="provider_signature"))


def test_v030_an_instagram_stop_with_a_rejected_time_is_kept_like_the_other_channels():
    stop = {k: v for k, v in INBOUND.items() if k != "providerTimestampRaw"}
    stop.update(providerSentAt=None, providerTimeRejected="malformed",
                content={**INBOUND["content"], "text": "STOP", "flags": ["opt_out_keyword"]})
    assert V.is_valid(stop)
    assert not V.is_valid({**stop, "content": {**stop["content"], "flags": []}})


def test_v030_an_instagram_send_is_a_reply_of_at_most_999_characters():
    assert V.is_valid(REPLY)
    assert V.is_valid({**REPLY, "text": "a" * 999}) and not V.is_valid({**REPLY, "text": "a" * 1000})
    assert V.is_valid({**fx("send-agent-draft-reply"), "text": "a" * 1000})   # the other channels keep their limit


def test_v030_a_withdrawn_message_keeps_its_hash_and_flags_and_no_words():
    assert V.is_valid(GONE)
    assert not V.is_valid({**GONE, "content": {**GONE["content"], "payload": "x"}})
    stop = {**GONE, "content": {**GONE["content"], "flags": ["opt_out_keyword"]}}
    assert V.is_valid(stop)


@pytest.mark.parametrize("obj,ok", [
    ({**DELETION, "messageId": None}, True),                             # it came before its message
    (with_hook(DELETION, providerTimestampRaw=None), True),              # honoured whatever its time
    (with_hook(DELETION, providerTimestampRaw="1767268740000"), False),
    (with_hook(DELETION, eventType="message"), False),
    (with_hook(DELETION, verification="secret_path_ip_allowlist"), False),
    ({**DELETION, "channel": "messenger"}, False),                       # only a channel whose page states it
])
def test_v030_message_deletion_shape(obj, ok):
    assert V.is_valid(obj) is ok


def test_v030_an_instagram_delivery_status_has_an_integer_time():
    st = {**fx("status-delivered"), "channel": "instagram", "channelAccountRef": "ca_ig_test_1"}
    assert V.is_valid(with_hook(st, providerTimestampRaw=1767268740000))
    assert not V.is_valid(with_hook(st, providerTimestampRaw="1767268740000"))
    assert not V.is_valid(with_hook(st, providerTimestampRaw=1767268740000, verification="provider_signature"))


def test_v030_sources_conflicts_and_open_points_are_recorded():
    base = "https://developers.facebook.com/documentation/"
    for page in ("instagram-platform/webhooks/setup", "instagram-platform/webhooks/examples",
                 "business-messaging/messenger-platform/webhooks", "business-messaging/instagram-messaging/webhooks",
                 "business-messaging/instagram-messaging/overview",
                 "business-messaging/instagram-messaging/features/send-message",
                 "instagram-platform/instagram-api-with-instagram-login/messaging-api"):
        assert base + page in DOC, page
    for needle in ("2026-12-24", "36 hours", "1000 bytes", "escaped", "UNVERIFIED which of the two",
                   "ids are strings on the wire", "still revokes for its sender, its own repeat adds nothing"):
        assert needle in DOC, needle
    for needle in ("message_deletion", "whatever its time", "before it looks for the message", "never lifts a revoke",
                   "UTF-8", "is_echo", "MSG-017", "the channel of the account", "compared and keyed as text",
                   "blank id names nobody", "an opt-out in such a message still revokes for its sender"):
        assert needle in RULES, needle


def test_v030_what_a_withdrawal_reaches_and_what_stays_is_said_plainly():
    """#1006 review, M1 to M4: the text claims no more than the connector does."""
    for needle in ("Which stores lose the words today", "`is_withdrawn(tenantId, messageId)`", "SHA-256 with no key",
                   "the same in every company", "names nobody", "No real Instagram account is connected before that"):
        assert needle in DOC, needle
    for needle in ("the JSON value true", "one record and one messageId", "from another sender", "asks is_withdrawn",
                   "evicted with the dedup keys", "a short text can be guessed", "waits for Q-MT-17 and Q-MT-18"):
        assert needle in RULES, needle
    for claim in ("every stored record", "kept as long as the contact's consent records, never evicted"):
        assert claim not in DOC.split("## 13.", 1)[1] and claim not in RULES, claim


def test_v030_questions_are_answered_in_the_open_questions_file():
    rows = (C.parent / "docs/open-questions.md").read_text(encoding="utf-8").splitlines()
    q724 = next(r for r in rows if r.startswith("| Q-724 "))
    assert "ANSWERED 2026-12-24" in q724 and "ADR-0149" in q724
