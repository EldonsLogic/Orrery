"""Reference checks for the connector-messaging validator rules JSON Schema cannot express (#394 review at b872370e).

Each test pins one finding: H1 (a contact STOP stays in force across the chain), M3 (a send is bound to its
conversation, sender and sandbox), M4 (a first-record STOP and its scope), M5 (an old STOP never ends a later grant),
M6 (per-channel timestamp format; Instagram blocked), M7 (status webhooks are deduplicated on message, status and
time), M8 (auto-reply refusal and tracing), M9 (data class, retention, production hold), M10 (keyword consent only
from signed, dated callbacks), L13 (batch approval binding). Fictional data only.
Run: python3 -m pytest contracts/tests -q
"""
import pytest

from test_messaging_contracts import (C, CONTACT_REVOKE, DOC, GRANT, REGRANT, SCHEMA, STOP, V, chain_refusal, instant, load,
                                      sha, standing_revoke, stop_time, tenant_grant)

RULES = " ".join(SCHEMA["x-validator-rules"])
CAP = load(C / "examples/connector-messaging-capability-whatsapp.json")
CONV = load(C / "examples/connector-messaging-conversation-open.json")
INBOUND = load(C / "examples/connector-messaging-inbound-text.json")
DRAFT = load(C / "examples/connector-messaging-send-agent-draft-reply.json")
AUTO = load(C / "examples/connector-messaging-send-auto-reply.json")
MKT = load(C / "examples/connector-messaging-send-marketing-template.json")
STATUS = load(C / "examples/connector-messaging-status-failed.json")
FIRST_STOP = load(C / "examples/connector-messaging-consent-first-stop.json")


def copied(r):
    return {"consentId": r["consentId"], "revokedBy": r["revokedBy"], "revokedAt": r["revokedAt"]}


def tenant_revoke(**kw):
    return {**GRANT, "consentId": "cns_0042_mkt_tr1", "state": "revoked", "capturedBy": "tenant_user",
            "method": "in_person", "evidenceHash": sha("tenant revoke"), "capturedAt": "2026-01-10T10:00:00Z",
            "recordedAt": "2026-01-10T10:00:02Z", "revokedAt": "2026-01-10T10:00:00Z", "revokedBy": "tenant_user",
            "supersedes": STOP["consentId"], **kw}


# H1: the two-step lift from the review: tenant revoke over the STOP, then a tenant grant after that revoke.
def test_h1_tenant_revoke_cannot_supersede_a_contact_stop():
    assert V.is_valid(tenant_revoke())
    assert chain_refusal([GRANT, STOP], tenant_revoke()) == "a tenant revoke cannot supersede a revoke"


def test_h1_a_stop_stays_in_force_even_under_a_later_revoke():
    tr = tenant_revoke()  # suppose it had been appended (older data, or a bug): the STOP still stands
    assert standing_revoke([GRANT, STOP, tr])["consentId"] == STOP["consentId"]
    lift = tenant_grant(supersedes=tr["consentId"], afterRevocation=copied(tr), recordedAt="2026-03-01T10:00:02Z")
    assert V.is_valid(lift)  # the schema alone lets it through: the chain rule refuses it
    assert chain_refusal([GRANT, STOP, tr], lift) == "afterRevocation is not the standing revoke"
    own = {**REGRANT, "supersedes": tr["consentId"], "afterRevocation": copied(STOP), "recordedAt": "2026-03-01T10:00:02Z"}
    assert chain_refusal([GRANT, STOP, tr], own) is None
    assert standing_revoke([GRANT, STOP, tr, own]) is None
    assert "standing" in RULES and "never by a tenant user" in RULES


# M4: a STOP may be the key's first record, and its scope is defined.
def test_m4_a_stop_can_be_the_first_record():
    assert V.is_valid(FIRST_STOP) and FIRST_STOP["supersedes"] is None
    assert chain_refusal([], FIRST_STOP) is None
    after = tenant_grant(supersedes=FIRST_STOP["consentId"], afterRevocation=copied(FIRST_STOP),
                         contactRef=FIRST_STOP["contactRef"], channel=FIRST_STOP["channel"])
    assert chain_refusal([FIRST_STOP], after) == "schema"  # only the contact's own opt-in lifts it


def stop_keys(channel):
    """The keys one STOP revokes: every purpose, on the channel it arrived on, in every phase-1 country."""
    purposes = SCHEMA["$defs"]["consentRecord"]["properties"]["purpose"]["enum"]
    return [(channel, country, purpose) for country in SCHEMA["$defs"]["country"]["enum"] for purpose in purposes]


def test_m4_stop_scope_and_no_country_default():
    assert len(stop_keys("whatsapp")) == 8
    section = DOC.split("## 6. Consent records", 1)[1].split("\n## ", 1)[0]
    assert "STOP scope" in section and "every purpose" in section and "no country" in section


# M5: a replayed or late STOP sent before a later grant does not end it.
def test_m5_old_stop_cannot_end_a_later_grant():
    replay = {**STOP, "consentId": "cns_0042_mkt_r2", "supersedes": REGRANT["consentId"],
              "recordedAt": "2026-02-05T10:00:00Z", "evidenceHash": sha("replayed stop")}
    assert replay["providerSentAt"] < REGRANT["recordedAt"]
    assert chain_refusal([GRANT, STOP, REGRANT], replay) == "stop older than the grant"
    fresh = {**replay, "providerSentAt": "2026-02-05T09:59:58Z", "revokedAt": "2026-02-05T09:59:58Z"}
    assert chain_refusal([GRANT, STOP, REGRANT], fresh) is None
    assert "providerSentAt is earlier" in RULES


# M3: a send is bound to its conversation, its sender account and the capability's sandbox flag.
UTILITY_STOP = {**STOP, "consentId": "cns_0042_utl_r1", "purpose": "utility", "supersedes": None}
def send_refusal(send, conv, cap, records):
    """Send binding: capability channel, sender and sandbox (capability_binding_refusal), the conversation (MSG-015)
    and, for a session reply, a standing contact or provider revoke of the utility purpose only (reply_blocked)."""
    if send["riskClass"] is None:
        return "riskClass null"
    if capability_binding_refusal(send, cap):
        return capability_binding_refusal(send, cap)
    if conv is not None and any(send[k] != conv[k] for k in ("contactRef", "channel", "channelAccountRef")):
        return "MSG-015"
    if send["mode"] == "session_reply" and ((conv or {}).get("state") == "blocked" or reply_blocked(send, records)):
        return "MSG-006"
    return None


def test_m3_channel_account_is_required_and_hashed():
    assert "channelAccountRef" in SCHEMA["$defs"]["sendRequest"]["required"]
    assert DRAFT["channelAccountRef"] == CAP["channelAccountRef"]


@pytest.mark.parametrize("send,conv,standing,reason", [
    (DRAFT, CONV, None, None),
    (DRAFT, {**CONV, "contactRef": "ct_0099"}, None, "MSG-015"),
    (DRAFT, {**CONV, "channel": "messenger"}, None, "MSG-015"),
    (DRAFT, {**CONV, "state": "blocked"}, None, "MSG-006"),
    (DRAFT, CONV, [STOP], None),  # a marketing-only revoke leaves a service reply allowed (Medium 4)
    (DRAFT, CONV, [UTILITY_STOP], "MSG-006"),
    ({**DRAFT, "channel": "messenger"}, None, [], "channel is not the capability's"),
    (MKT, None, None, None),
    ({**MKT, "sandbox": False}, None, None, "sender or sandbox mismatch"),
    ({**MKT, "channelAccountRef": "ca_wa_other"}, None, None, "sender or sandbox mismatch"),
])
def test_m3_send_binding(send, conv, standing, reason):
    assert send_refusal(send, conv, CAP, standing or []) == reason


# M8: auto-reply is refused while riskClass is null, and every check it needs is traceable.
POLICY = {"autoReplyPolicyRef": "arp_wa_test_1", "confidenceThreshold": 0.85}
CLEAN = {**INBOUND, "messageId": "msg_0003", "content": {**INBOUND["content"], "flags": []}}


def auto_reply_refusal(send, inbound, policy, replied_windows, window):
    if send["inboundMessageId"] != inbound["messageId"] or send["conversationId"] != inbound["conversationId"]:
        return "not the triggering message"
    if inbound["content"]["flags"]:
        return "inbound has flags"
    if send["confidenceThreshold"] != policy["confidenceThreshold"] or send["confidence"] < policy["confidenceThreshold"]:
        return "threshold is not the policy's"
    if (send["conversationId"], window) in replied_windows:
        return "one per window"
    return None


def test_m8_auto_reply_refused_for_null_risk_class():
    assert V.is_valid(AUTO) and AUTO["riskClass"] is None
    assert send_refusal(AUTO, CONV, CAP, None) == "riskClass null"


@pytest.mark.parametrize("send,inbound,windows,reason", [
    ({**AUTO, "inboundMessageId": "msg_0003"}, CLEAN, set(), None),
    (AUTO, INBOUND, set(), "inbound has flags"),
    ({**AUTO, "inboundMessageId": "msg_0003", "confidenceThreshold": 0.9}, CLEAN, set(), "threshold is not the policy's"),
    ({**AUTO, "inboundMessageId": "msg_0003"}, CLEAN, {("conv_0001", CONV["windowOpenUntil"])}, "one per window"),
    ({**AUTO, "inboundMessageId": "msg_0009"}, CLEAN, set(), "not the triggering message"),
])
def test_m8_auto_reply_checks(send, inbound, windows, reason):
    assert auto_reply_refusal(send, inbound, POLICY, windows, CONV["windowOpenUntil"]) == reason


def test_m8_floor_adr_is_recorded():
    adr = (C.parent / "docs/decisions/ADR-0078-messaging-and-sms-connector.md").read_text(encoding="utf-8")
    plan = (C.parent / "docs/PLAN.md").read_text(encoding="utf-8")
    oq = (C.parent / "docs/open-questions.md").read_text(encoding="utf-8")
    for text in (adr, next(l for l in plan.splitlines() if l.startswith("| DSC-024 ")),
                 next(l for l in oq.splitlines() if l.startswith("| Q-720 "))):
        assert "floor ADR" in text and "ADR-0027" in text


# M7: status webhooks carry provenance, and dedup is keyed on message, status and provider time.
def status_dedup_key(st):
    w = st["webhook"]
    return sha("|".join([st["channel"], st["channelAccountRef"], st["providerMessageId"], st["status"],
                         str(w["providerTimestampRaw"])]))


def test_m7_status_dedup_key():
    assert STATUS["webhook"]["dedupKey"] == status_dedup_key(STATUS)
    later = {**STATUS, "status": "read", "webhook": {**STATUS["webhook"], "providerTimestampRaw": "1767261700"}}
    assert status_dedup_key(later) != status_dedup_key(STATUS)
    seen, metered = set(), set()
    for st in (STATUS, STATUS, later):  # a replay is dropped; meter.message_sent once per message
        key = status_dedup_key(st)
        if key in seen:
            continue
        seen.add(key)
        metered.add(st["messageId"])
    assert len(seen) == 2 and metered == {STATUS["messageId"]}


# M10: keyword consent only from a signed, dated callback.
def keyword_grant_refusal(record, inbound):
    if record["state"] != "granted" or record["method"] not in ("chat_keyword", "sms_keyword"):
        return None
    if inbound is None or inbound["messageId"] != record["sourceMessageId"]:
        return "no source message"
    if not inbound["webhook"]["signatureVerified"]:
        return "unsigned callback"
    if inbound["providerSentAt"] is None:
        return "undated callback"
    return None


def test_m10_keyword_grants_need_signed_dated_callbacks():
    src = {**CLEAN, "messageId": REGRANT["sourceMessageId"]}
    assert keyword_grant_refusal(REGRANT, src) is None
    path = {**src, "webhook": {**src["webhook"], "verification": "secret_path_ip_allowlist", "signatureVerified": False}}
    assert keyword_grant_refusal(REGRANT, path) == "unsigned callback"
    assert keyword_grant_refusal(REGRANT, {**src, "providerSentAt": None}) == "undated callback"
    assert keyword_grant_refusal(REGRANT, None) == "no source message"
    assert "verification" in SCHEMA["$defs"]["inboundMessage"]["properties"]["webhook"]["required"]


# M6: per-channel timestamp format; Instagram blocked until its webhook page is read.
def test_m6_messenger_numeric_timestamp_and_instagram_blocked():
    msgr = {**INBOUND, "channel": "messenger", "providerTimestampRaw": 1458692752478,
            "webhook": {**INBOUND["webhook"], "verification": "meta_hmac_sha256"}}
    assert V.is_valid(msgr)
    assert not V.is_valid({**msgr, "providerTimestampRaw": "1458692752478"})
    assert not V.is_valid({**INBOUND, "channel": "instagram"})
    assert "msg.meta_instagram" not in SCHEMA["$defs"]["capability"]["properties"]["connectorId"]["enum"]
    assert "messenger-platform/webhooks" in DOC and "Instagram is blocked" in DOC


# M9: classification, retention and the production hold.
def test_m9_data_class_retention_and_hold():
    assert INBOUND["content"]["dataClass"] == "C3"
    section = DOC.split("## 11.", 1)[1].split("\n## ", 1)[0]
    for needle in ("C3", "PD", "data_class", "outbound", "region", "LEG-003", "LEG-012", "D-10"):
        assert needle in section, needle
    assert "shortest placeholder" not in DOC
    dc = (C.parent / "docs/security/data-classification.md").read_text(encoding="utf-8")
    assert "connector-messaging" in dc


# L13: a batch send is bound to the approved manifest of per-send hashes.
def test_l13_batch_manifest_binds_each_send():
    b = MKT["batch"]
    assert b["manifestHash"] == sha("\n".join(sorted([MKT["payloadHash"]]))) and b["size"] == 1
    assert MKT["approvalId"]
    assert "manifestHash" in RULES and "step-up" in DOC


# Q-725 (Eldon, 2026-11-27; partner to confirm): STOP scope across channels.
CROSS_STOP = load(C / "examples/connector-messaging-consent-cross-channel-stop.json")
SMS_UTILITY = load(C / "examples/connector-messaging-send-sms-utility-template.json")
SMS_MARKETING = load(C / "examples/connector-messaging-send-sms-marketing-template.json")
FUTURE_CHANNELS = ("email",)  # the DSC-025 email connector must honour the cross-channel marketing revoke


def stop_revokes(channel):
    """Keys one STOP or provider opt-out revokes: (a) every purpose on its own channel, (b) marketing on every other
    channel of the contact, current and future, in all four countries. Utility on other channels is untouched."""
    countries = SCHEMA["$defs"]["country"]["enum"]
    others = [c for c in SCHEMA["$defs"]["channel"]["enum"] + list(FUTURE_CHANNELS) if c != channel]
    return set(stop_keys(channel)) | {(c, country, "marketing") for c in others for country in countries}


def sms_grant(purpose, consent_id):
    return {**GRANT, "consentId": consent_id, "contactRef": "ct_0044", "channel": "sms", "purpose": purpose,
            "evidenceHash": sha(consent_id)}


def consent_refusal(send, records):
    """MSG-005 / MSG-006 reference: the latest record for the send's key must be its consentRef, granted."""
    key = (send["tenantId"], send["contactRef"], send["channel"], send["country"], send["template"]["category"])
    same = [r for r in records if (r["tenantId"], r["contactRef"], r["channel"], r["country"], r["purpose"]) == key]
    if not same:
        return "MSG-005"
    head = max(same, key=lambda r: instant(r["recordedAt"]))
    if head["state"] == "revoked":
        return "MSG-006"
    return None if head["consentId"] == send["consentRef"] else "MSG-005"


def test_q725_stop_scope_covers_marketing_on_every_other_channel():
    keys = stop_revokes("whatsapp")
    for country in SCHEMA["$defs"]["country"]["enum"]:
        assert ("whatsapp", country, "utility") in keys and ("whatsapp", country, "marketing") in keys
        for other in ("instagram", "messenger", "sms", "email"):
            assert (other, country, "marketing") in keys
            assert (other, country, "utility") not in keys
    assert len(keys) == 8 + 4 * 4


def test_q725_whatsapp_stop_blocks_sms_marketing_and_allows_sms_utility():
    mkt_grant = sms_grant("marketing", "cns_0044_sms_mkt_g1")
    utl_grant = sms_grant("utility", "cns_0044_sms_utl_g1")
    assert V.is_valid(mkt_grant) and V.is_valid(utl_grant)
    # the WhatsApp STOP (msg_0008) appends the SMS marketing revoke as the next record of that key
    assert ("sms", CROSS_STOP["country"], "marketing") in stop_revokes(FIRST_STOP["channel"])
    assert CROSS_STOP["sourceMessageId"] == FIRST_STOP["sourceMessageId"]
    assert CROSS_STOP["providerSentAt"] == FIRST_STOP["providerSentAt"]
    assert chain_refusal([mkt_grant], CROSS_STOP) is None
    records = [mkt_grant, utl_grant, FIRST_STOP, CROSS_STOP]
    assert V.is_valid(SMS_MARKETING) and V.is_valid(SMS_UTILITY)
    assert consent_refusal(SMS_MARKETING, records) == "MSG-006"
    assert consent_refusal(SMS_UTILITY, records) is None
    assert standing_revoke([mkt_grant, CROSS_STOP])["consentId"] == CROSS_STOP["consentId"]


def test_q725_is_recorded():
    section = DOC.split("## 6. Consent records", 1)[1].split("\n## ", 1)[0]
    assert "every other channel" in section and "DSC-025" in section and "Q-725" in section
    assert "Whether a STOP should also cover" not in section
    assert "marketing purpose on every other channel" in RULES
    oq = (C.parent / "docs/open-questions.md").read_text(encoding="utf-8")
    row = next(l for l in oq.splitlines() if l.startswith("| Q-725 "))
    assert "ANSWERED (Eldon, 2026-11-27)" in row and "Partner to confirm." in row


# Q-720 (Eldon, 2026-11-27; partner to confirm): interim step-up rule, fail closed until the AP-MSG rows are accepted.
def test_q720_interim_step_up_is_eldons_decision():
    oq = (C.parent / "docs/open-questions.md").read_text(encoding="utf-8")
    row = next(l for l in oq.splitlines() if l.startswith("| Q-720 "))
    assert "Eldon, 2026-11-27" in row and "Partner to confirm." in row
    assert "no step-up" in row and "fail-closed" in row
    assert "Eldon, 2026-11-27" in DOC.split("**Step-up while R3 is interim", 1)[1].split("\n", 1)[0]


# Production hold (Eldon, 2026-11-27): the schema needs an explicit legalClearanceRef; the validator still refuses.
def capability_refusal(cap, open_legal=("LEG-003", "LEG-012")):
    if not V.is_valid(cap):
        return "schema"
    if cap["siteClass"] == "production" and open_legal:
        return "production hold"
    return None


def test_production_needs_legal_clearance_ref_and_stays_held():
    prod = {**CAP, "sandbox": False, "siteClass": "production",
            "credentialCheck": {**CAP["credentialCheck"], "accountClass": "live"}}
    assert capability_refusal(prod) == "schema"
    assert capability_refusal({**prod, "legalClearanceRef": "lgc_t_demo_wa_1"}) == "production hold"
    assert capability_refusal(CAP) is None
    assert "legalClearanceRef" in RULES and "Eldon, 2026-11-27" in DOC.split("**Production hold:**", 1)[1].split("\n", 1)[0]


# Review by Eldon at 28f898fb.
SMS_STOP = load(C / "examples/connector-messaging-consent-sms-stop-no-provider-time.json")
SMS_CAP = load(C / "examples/connector-messaging-capability-sms.json")


def sms_inbound(received_at):
    return {**INBOUND, "messageId": SMS_STOP["sourceMessageId"], "conversationId": "conv_0010", "channel": "sms",
            "providerSentAt": None, **{"webhook": {**INBOUND["webhook"], "verification": "provider_signature",
                                                   "receivedAt": received_at}}}


# H1: a live account cannot be declared in a sandbox site, so it cannot skip the production hold.
def test_h1_live_account_in_sandbox_site_is_refused():
    assert not V.is_valid({**CAP, "sandbox": False})
    assert capability_refusal({**CAP, "sandbox": False, "siteClass": "production", "legalClearanceRef": "lgc_t_demo_wa_1",
                               "credentialCheck": {**CAP["credentialCheck"], "accountClass": "live"}}) == "production hold"
    assert "siteClass sandbox has sandbox true" in RULES


# H2: an SMS STOP with no provider time is recorded; its time compares as the source message's receivedAt.
def test_h2_sms_stop_without_provider_time_is_recorded():
    src = {k: v for k, v in sms_inbound("2026-01-03T09:00:01Z").items() if k != "providerTimestampRaw"}
    assert V.is_valid(src) and V.is_valid(SMS_STOP) and SMS_STOP["providerSentAt"] is None
    grant = {**GRANT, "consentId": "cns_0045_sms_mkt_g1", "contactRef": "ct_0045", "channel": "sms",
             "evidenceHash": sha("sms grant ct_0045"), "recordedAt": "2026-01-02T10:00:00Z"}
    stop = {**SMS_STOP, "supersedes": grant["consentId"]}
    assert chain_refusal([grant], stop, {src["messageId"]: src}) is None
    late = {**grant, "recordedAt": "2026-01-03T09:00:01.500Z"}  # a tenant grant recorded after the STOP arrived
    assert chain_refusal([late], {**stop, "recordedAt": "2026-01-03T09:00:02Z"}, {src["messageId"]: src}) is None
    own = {**late, "capturedBy": "contact", "method": "sms_keyword", "sourceMessageId": "msg_sms_0099",
           "capturedAt": "2026-01-03T09:00:01.400Z", "providerSentAt": "2026-01-03T09:00:01.400Z"}  # #394 lbl item 10
    assert V.is_valid(own)
    assert chain_refusal([own], {**stop, "recordedAt": "2026-01-03T09:00:02Z"}, {src["messageId"]: src}) \
        == "stop older than the grant"
    # the same STOP's cross-channel copy onto WhatsApp marketing also carries the null time
    copy = {**SMS_STOP, "consentId": "cns_0045_wa_mkt_r1", "channel": "whatsapp", "evidenceHash": sha("copy")}
    assert V.is_valid(copy)
    # a grant never carries a null provider time
    assert not V.is_valid({**GRANT, "providerSentAt": None})
    assert "compares as that message's webhook.receivedAt" in RULES


# M3: the verification method is fixed by the channel, on inbound messages and statuses.
@pytest.mark.parametrize("obj,ok", [
    (INBOUND, True),
    ({**INBOUND, "webhook": {**INBOUND["webhook"], "verification": "secret_path_ip_allowlist", "signatureVerified": False}}, False),
    ({**INBOUND, "webhook": {**INBOUND["webhook"], "verification": "provider_signature"}}, False),
    (STATUS, True),
    ({**STATUS, "webhook": {**STATUS["webhook"], "verification": "secret_path_ip_allowlist", "signatureVerified": False}}, False),
])
def test_m3_verification_by_channel(obj, ok):
    assert V.is_valid(obj) is ok
    assert SMS_CAP["webhook"]["verification"] in ("provider_signature", "secret_path_ip_allowlist")


# M4: UTC Z times only, and format date-time enforced (rfc3339-validator must be installed, as in CI).
def test_m4_times_are_utc_z_and_format_is_enforced():
    from jsonschema import Draft202012Validator
    assert "date-time" in Draft202012Validator.FORMAT_CHECKER.checkers, "install rfc3339-validator"
    for bad in ("2026-01-01T14:00:02+03:00", "2026-01-01T11:00:02", "not-a-date", "2026-13-45T25:61:00Z"):
        assert not V.is_valid({**STOP, "recordedAt": bad}), bad
    for good in ("2026-01-01T11:00:02Z", "2026-01-01T11:00:02.123456Z"):
        assert V.is_valid({**STOP, "recordedAt": good}), good


# Low 7: capturedBy follows the state; provider_report is the provider block's method only.
@pytest.mark.parametrize("change,ok", [
    ({}, True),
    ({"revokedBy": "provider_block", "capturedBy": "provider", "method": "provider_report"}, True),
    ({"revokedBy": "provider_block", "capturedBy": "contact", "method": "provider_report"}, False),
    ({"revokedBy": "provider_block", "capturedBy": "provider", "method": "chat_keyword"}, False),
    ({"revokedBy": "contact_request", "capturedBy": "tenant_user", "method": "web_form"}, False),
    ({"revokedBy": "tenant_user", "capturedBy": "contact", "method": "web_form"}, False),
    ({"revokedBy": "tenant_user", "capturedBy": "tenant_user", "method": "provider_report"}, False),
])
def test_low7_captured_by_follows_state(change, ok):
    rec = {**STOP, **change}
    if rec["revokedBy"] != "contact_keyword":
        rec = {k: v for k, v in rec.items() if k not in ("sourceMessageId", "providerSentAt")} \
            if rec["method"] not in ("chat_keyword", "sms_keyword") else rec
    assert V.is_valid(rec) is ok
    assert V.is_valid({**GRANT, "capturedBy": "tenant_user", "method": "in_person"})
    assert not V.is_valid({**GRANT, "capturedBy": "provider"})


# Low 8 and 9: fixed Meta values; status timestamps typed per channel.
def test_low8_low9_meta_fixed_values_and_status_timestamps():
    assert not V.is_valid({**CAP, "templatesRequiredOutsideWindow": False})
    assert V.is_valid(SMS_CAP)
    assert not V.is_valid({**STATUS, "webhook": {**STATUS["webhook"], "providerTimestampRaw": None}})
    assert not V.is_valid({**STATUS, "webhook": {**STATUS["webhook"], "providerTimestampRaw": 1767261600000}})
    msgr = {**STATUS, "channel": "messenger", "webhook": {**STATUS["webhook"], "providerTimestampRaw": 1767261600000}}
    assert V.is_valid(msgr)
    assert not V.is_valid({**msgr, "webhook": {**msgr["webhook"], "providerTimestampRaw": None}})
    sms = {**STATUS, "channel": "sms", "channelAccountRef": "ca_sms_test_1",
           "webhook": {**STATUS["webhook"], "verification": "provider_signature", "providerTimestampRaw": None}}
    assert V.is_valid(sms)


# Review at a4fae58e (round 2, findings 2 to 10 and the new Medium).
MSGR_CAP = load(C / "examples/connector-messaging-capability-messenger.json")
CHECK_MAX_AGE_HOURS = SCHEMA["$defs"]["capability"]["properties"]["credentialCheck"]["properties"]["maxAgeHours"]["const"]


def credential_refusal(cap, store, now, tenant_supplied=False):
    """High 2 reference: the platform reads the provider account behind tokenRef itself (store maps tokenRef to the
    secret-store version and the account the provider reports for it, or None when the adapter cannot read the
    class) and compares it with the capability's platform-written credentialCheck."""
    if tenant_supplied:
        return "credentialCheck is platform-written"
    if not V.is_valid(cap):
        return "schema"
    seen = store.get(cap["tokenRef"])
    chk = cap["credentialCheck"]
    if seen is None or seen["accountClass"] is None:
        return "MSG-016"  # the adapter cannot tell test from live: fail closed
    if seen["tokenVersion"] != chk["tokenVersion"]:
        return "token rotated: re-check"
    if (seen["providerAccountId"], seen["accountClass"]) != (chk["providerAccountId"], chk["accountClass"]):
        return "MSG-016"
    if (instant(now) - instant(chk["checkedAt"])).total_seconds() > CHECK_MAX_AGE_HOURS * 3600:
        return "check too old: re-check"
    return None


def provider_view(cap, **kw):
    chk = cap["credentialCheck"]
    return {cap["tokenRef"]: {"tokenVersion": chk["tokenVersion"], "providerAccountId": chk["providerAccountId"],
                              "accountClass": chk["accountClass"], **kw}}


NOW = "2026-01-01T12:00:00Z"


@pytest.mark.parametrize("cap,store,now,tenant,reason", [
    (CAP, provider_view(CAP), NOW, False, None),
    (CAP, provider_view(CAP, accountClass="live"), NOW, False, "MSG-016"),  # live credential on a sandbox capability
    (CAP, provider_view(CAP, providerAccountId="999000111"), NOW, False, "MSG-016"),
    (CAP, provider_view(CAP, accountClass=None), NOW, False, "MSG-016"),
    (CAP, {}, NOW, False, "MSG-016"),
    (CAP, provider_view(CAP, tokenVersion="v9"), NOW, False, "token rotated: re-check"),
    (CAP, provider_view(CAP), "2026-01-03T12:00:00Z", False, "check too old: re-check"),
    (CAP, provider_view(CAP), NOW, True, "credentialCheck is platform-written"),
    ({**CAP, "credentialCheck": {**CAP["credentialCheck"], "accountClass": "live"}}, provider_view(CAP), NOW, False, "schema"),
    ({**CAP, "credentialCheck": {**CAP["credentialCheck"], "accountClass": "unknown"}}, provider_view(CAP), NOW, False, "schema"),
    ({k: v for k, v in CAP.items() if k != "credentialCheck"}, provider_view(CAP), NOW, False, "schema"),
])
def test_r2_high2_sandbox_credentials_resolve_to_a_test_account(cap, store, now, tenant, reason):
    assert credential_refusal(cap, store, now, tenant) == reason


def inbound_account_refusal(cap, payload_account_id):
    return None if payload_account_id == cap["credentialCheck"]["providerAccountId"] else "MSG-016"


def test_r2_high2_inbound_from_another_account_is_dropped_and_rules_recorded():
    assert inbound_account_refusal(CAP, CAP["credentialCheck"]["providerAccountId"]) is None
    assert inbound_account_refusal(CAP, "999000111") == "MSG-016"
    assert "credentialCheck is written only by platform code" in RULES
    assert "`MSG-016`" in DOC and "UNVERIFIED" in DOC.split("## 12. Sandbox rules", 1)[1]


# Medium 3: a send without a conversation is still bound to its capability's channel.
def capability_binding_refusal(send, cap):
    if send["channelAccountRef"] != cap["channelAccountRef"] or send["sandbox"] != cap["sandbox"]:
        return "sender or sandbox mismatch"
    if send["channel"] != cap["channel"]:
        return "channel is not the capability's"
    return None


@pytest.mark.parametrize("send,cap,reason", [
    (MKT, CAP, None),
    ({**MKT, "channel": "messenger"}, CAP, "channel is not the capability's"),
    ({**MKT, "channelAccountRef": MSGR_CAP["channelAccountRef"]}, MSGR_CAP, "channel is not the capability's"),
])
def test_r2_m3_template_send_channel_equals_capability_channel(send, cap, reason):
    assert V.is_valid(send)
    assert capability_binding_refusal(send, cap) == reason
    assert "channel equals the channel of that capability" in RULES


# Medium 4: a cross-channel marketing revoke does not block a service reply; a revoke covering utility does.
def reply_blocked(send, records):
    keys = {(r["tenantId"], r["contactRef"], r["channel"], r["country"], r["purpose"]) for r in records}
    for key in keys:
        if key[:3] != (send["tenantId"], send["contactRef"], send["channel"]) or key[4] != "utility":
            continue
        if standing_revoke([r for r in records if (r["tenantId"], r["contactRef"], r["channel"], r["country"],
                                                    r["purpose"]) == key]) is not None:
            return "MSG-006"
    return None


def test_r2_m4_session_reply_blocked_only_by_a_revoke_covering_utility():
    reply = {**DRAFT, "contactRef": "ct_0044"}  # a WhatsApp reply to the contact of the cross-channel copy
    assert V.is_valid(reply)
    copy = {**CROSS_STOP, "consentId": "cns_0044_wa_mkt_r1", "channel": "whatsapp", "supersedes": None,
            "evidenceHash": sha("sms stop copied onto whatsapp marketing")}  # an SMS STOP's marketing copy
    assert V.is_valid(copy)
    assert reply_blocked(reply, [copy]) is None
    own = {**copy, "consentId": "cns_0044_wa_utl_r1", "purpose": "utility", "evidenceHash": sha("own stop utility")}
    assert reply_blocked(reply, [copy, own]) == "MSG-006"
    assert "standing contact or provider revoke of the utility purpose" in RULES


# Medium 5: a keyword opt-in is bound to its source message: tenant, contact, channel, keyword and signed time.
def keyword_binding_refusal(grant, inbound, conv, matched):
    if grant["state"] != "granted" or grant["method"] not in ("chat_keyword", "sms_keyword"):
        return None
    if inbound["tenantId"] != grant["tenantId"] or inbound["channel"] != grant["channel"]:
        return "source message of another tenant or channel"
    if conv["conversationId"] != inbound["conversationId"] or conv["contactRef"] != grant["contactRef"]:
        return "source message of another contact"
    if inbound["content"]["type"] != "text":
        return "source message is not a text message"  # 0.2.0: a button reply never grants (ADR-0123)
    if "opt_in_keyword" not in inbound["content"]["flags"]:
        return "source message is not an opt-in keyword"
    if not inbound["webhook"]["signatureVerified"]:
        return "source message is not signed"          # a path-secret SMS callback may revoke, never grant
    if inbound["providerSentAt"] is None:
        return "source message is undated"
    if grant["providerSentAt"] != inbound["providerSentAt"] or grant["capturedAt"] != inbound["providerSentAt"]:
        return "grant time is not the signed event time"
    if (grant["purpose"], grant["textVersion"]) != (matched["purpose"], matched["textVersion"]):
        return "grant purpose or textVersion is not the matched keyword's"
    after = grant.get("afterRevocation")
    if after and instant(inbound["providerSentAt"]) <= instant(after["revokedAt"]):
        return "opt-in is not after the standing revoke"
    return None


MATCHED = {"purpose": REGRANT["purpose"], "textVersion": REGRANT["textVersion"]}  # the audit record of the message
OPT_IN = {**CLEAN, "messageId": REGRANT["sourceMessageId"], "providerSentAt": REGRANT["capturedAt"],
          "content": {**CLEAN["content"], "flags": ["opt_in_keyword"]}}
OPT_CONV = {**CONV, "contactRef": REGRANT["contactRef"]}


@pytest.mark.parametrize("grant,inbound,conv,reason", [
    (REGRANT, OPT_IN, OPT_CONV, None),
    ({**REGRANT, "purpose": "utility"}, OPT_IN, OPT_CONV, "grant purpose or textVersion is not the matched keyword's"),
    ({**REGRANT, "textVersion": "mkt-ar-2"}, OPT_IN, OPT_CONV, "grant purpose or textVersion is not the matched keyword's"),
    (REGRANT, {**OPT_IN, "tenantId": "t_other"}, OPT_CONV, "source message of another tenant or channel"),
    (REGRANT, OPT_IN, {**OPT_CONV, "contactRef": "ct_0099"}, "source message of another contact"),
    (REGRANT, {**OPT_IN, "content": {**OPT_IN["content"], "flags": []}}, OPT_CONV, "source message is not an opt-in keyword"),
    (REGRANT, {**OPT_IN, "channel": "sms", "webhook": {**OPT_IN["webhook"], "verification": "secret_path_ip_allowlist",
                                                       "signatureVerified": False}},
     OPT_CONV, "source message of another tenant or channel"),   # channel differs; the next row isolates the signature
    ({**REGRANT, "channel": "sms", "method": "sms_keyword"},
     {**OPT_IN, "channel": "sms", "webhook": {**OPT_IN["webhook"], "verification": "secret_path_ip_allowlist",
                                              "signatureVerified": False}},
     OPT_CONV, "source message is not signed"),
    ({**REGRANT, "channel": "sms", "method": "sms_keyword"},
     {**OPT_IN, "channel": "sms", "providerSentAt": None}, OPT_CONV, "source message is undated"),
    (REGRANT, {**OPT_IN, "content": {**OPT_IN["content"], "type": "button_reply"}}, OPT_CONV,
     "source message is not a text message"),
    ({**REGRANT, "capturedAt": "2026-02-02T10:00:00Z"}, OPT_IN, OPT_CONV, "grant time is not the signed event time"),
    ({**REGRANT, "afterRevocation": {**REGRANT["afterRevocation"], "revokedAt": "2026-02-01T10:00:01Z"}}, OPT_IN,
     OPT_CONV, "opt-in is not after the standing revoke"),
])
def test_r2_m5_keyword_grant_is_bound_to_its_opt_in_message(grant, inbound, conv, reason):
    assert V.is_valid(OPT_IN)
    assert keyword_binding_refusal(grant, inbound, conv, MATCHED) == reason
    assert not V.is_valid({k: v for k, v in REGRANT.items() if k != "providerSentAt"})  # keyword grants carry the time
    assert "only in the country of the contact's verified number" in RULES


# Medium 6: a status is accepted only for the outbound send it belongs to.
SENT = {STATUS["messageId"]: {"tenantId": STATUS["tenantId"], "channel": STATUS["channel"],
                              "channelAccountRef": STATUS["channelAccountRef"],
                              "providerMessageId": STATUS["providerMessageId"]}}


def status_binding_refusal(st, sent):
    send = sent.get(st["messageId"])
    if send is None:
        return "MSG-013"
    if any(send[k] != st[k] for k in ("tenantId", "channel", "channelAccountRef", "providerMessageId")):
        return "MSG-013"
    return None


@pytest.mark.parametrize("change,reason", [
    ({}, None), ({"tenantId": "t_other"}, "MSG-013"), ({"channelAccountRef": "ca_wa_other"}, "MSG-013"),
    ({"providerMessageId": "wamid.OTHER"}, "MSG-013"), ({"messageId": "msg_9999"}, "MSG-013"),
])
def test_r2_m6_status_bound_to_its_send(change, reason):
    assert status_binding_refusal({**STATUS, **change}, SENT) == reason
    assert "providerMessageId the provider returned when it accepted that send" in RULES


# Medium 7: the action-policy table states the interim exception and the step-up for marketing to one contact.
def test_r2_m7_interim_exception_is_reconciled_in_the_policy_table():
    apt = (C.parent / "docs/security/action-policy-table.md").read_text(encoding="utf-8")
    assert "Interim exception to the R3 minimum (Q-720)" in apt
    assert "even for an audience of one" in apt
    assert "even for an audience of one" in DOC.split("**Step-up while R3 is interim", 1)[1].split("\n", 1)[0]


# New Medium: an undated STOP keeps its first-receipt evidence as long as the consent records.
def undated_stop_time(inbound, first_receipts):
    """A replay of an undated STOP after dedup expiry resolves to the first receipt of its durable event identity."""
    return first_receipts.setdefault(inbound["webhook"]["dedupKey"], inbound["webhook"]["receivedAt"])


def test_r2_new_medium_undated_stop_replay_after_dedup_expiry_stays_stale():
    first = sms_inbound("2026-01-03T09:00:01Z")
    evidence = {}
    assert undated_stop_time(first, evidence) == "2026-01-03T09:00:01Z"
    regrant_at = "2026-02-01T10:00:04Z"
    replay = sms_inbound("2026-03-01T09:00:00Z")  # same provider event, long after dedupRetentionHours
    assert replay["webhook"]["dedupKey"] == first["webhook"]["dedupKey"]
    assert instant(undated_stop_time(replay, evidence)) < instant(regrant_at)  # compares old: stale, grant stands
    assert "kept as long as the contact's consent records" in RULES


# Low 8: ADR item 8 states 193 hours and the per-channel timestamp types.
def test_r2_low8_adr_item_8():
    adr = (C.parent / "docs/decisions/ADR-0078-messaging-and-sms-connector.md").read_text(encoding="utf-8")
    item = next(l for l in adr.splitlines() if l.startswith("8. "))
    assert "193 hours" in item and "192 hours" not in item.split("age limit")[0]
    assert "Messenger" in item and "integer" in item and "parsed as a string" not in item


# Low 9: batch membership is platform-derived from the job, never from the caller.
def batch_refusal(send, job):
    if job["kind"] in ("campaign", "batch"):
        if "batch" not in send:
            return "campaign send without batch"
        if (send["batch"]["batchId"], send["batch"]["manifestHash"]) != (job["batchId"], job["approvedManifestHash"]):
            return "manifest is not the job's approved manifest"
        return None
    return "caller-supplied batch" if "batch" in send else None


JOB = {"kind": "campaign", "batchId": MKT["batch"]["batchId"], "approvedManifestHash": MKT["batch"]["manifestHash"]}


@pytest.mark.parametrize("send,job,reason", [
    (MKT, JOB, None),
    ({k: v for k, v in MKT.items() if k != "batch"}, JOB, "campaign send without batch"),
    ({**MKT, "batch": {**MKT["batch"], "manifestHash": sha("other")}}, JOB, "manifest is not the job's approved manifest"),
    (MKT, {"kind": "single"}, "caller-supplied batch"),
])
def test_r2_low9_batch_membership_from_the_job(send, job, reason):
    assert batch_refusal(send, job) == reason
    assert "batch is set by platform code from the job" in RULES


# Low 10: GOV-078 dependency handling and the size exception are recorded on the DSC-022 row.
def test_r2_low10_plan_row_records_dependency_and_size():
    plan = (C.parent / "docs/PLAN.md").read_text(encoding="utf-8")
    row = next(l for l in plan.splitlines() if l.startswith("| DSC-022 "))
    assert "GOV-078 is still `doing`" in row and "size exception" in row


# Eldon's line-by-line on #394, item 35: the latest record is picked by parsed instant, never by text.
def test_lbl35_consent_head_is_picked_by_instant_not_text():
    grant = {**GRANT, "recordedAt": "2026-01-05T10:00:00Z"}
    later = {**grant, "consentId": "cns_0042_mkt_rv", "state": "revoked", "revokedBy": "tenant_user",
             "revokedAt": "2026-01-05T10:00:00Z", "recordedAt": "2026-01-05T10:00:00.5Z", "supersedes": grant["consentId"]}
    assert later["recordedAt"] < grant["recordedAt"]  # as text the later record sorts first
    send = {**MKT, "contactRef": grant["contactRef"], "channel": grant["channel"], "country": grant["country"],
            "template": {**MKT["template"], "category": grant["purpose"]}, "consentRef": grant["consentId"]}
    assert consent_refusal(send, [grant, later]) == "MSG-006"


# Item 49: a send to a contact whose conversation on that channel account holds inbound content is tainted.
SENDS = [load(p) for p in sorted(C.glob("examples/connector-messaging-send-*.json"))]
CONVS = [load(p) for p in sorted(C.glob("examples/connector-messaging-conversation-*.json"))]
INBOUNDS = [load(p) for p in sorted(C.glob("examples/connector-messaging-inbound-*.json"))]


def must_be_tainted(send):
    threads = {c["conversationId"] for c in CONVS if (c["tenantId"], c["channelAccountRef"], c["contactRef"]) ==
               (send["tenantId"], send["channelAccountRef"], send["contactRef"])}
    return any(m["conversationId"] in threads for m in INBOUNDS)


def test_lbl49_every_send_example_to_a_thread_with_inbound_is_tainted():
    assert must_be_tainted(MKT)
    for send in SENDS:
        if must_be_tainted(send):
            assert send["tainted"] is True, send["idempotencyKey"]
    assert "whatever the mode or template category" in DOC


# Items 5 and 20: webhook.receivedAt is the only receive time on an inbound message.
def test_lbl5_inbound_has_one_receive_time():
    node = SCHEMA["$defs"]["inboundMessage"]
    assert "receivedAt" not in node["properties"] and "receivedAt" not in node["required"]
    assert "receivedAt" in node["properties"]["webhook"]["required"]
    assert not V.is_valid({**INBOUND, "receivedAt": INBOUND["webhook"]["receivedAt"]})
    for m in INBOUNDS:
        assert "receivedAt" not in m


# Items 9 and 38: the ADR states the same auto-reply limit as the contract.
def test_lbl38_adr_auto_reply_limit_matches_contract():
    adr = (C.parent / "docs/decisions/ADR-0078-messaging-and-sms-connector.md").read_text(encoding="utf-8")
    assert "one per intent per window" not in adr
    assert "at most one per conversation per service window" in adr
    assert "at most one auto-reply per conversation per service window" in DOC


# Item 16: DSC-024 must implement every validator rule.
def test_lbl16_dsc024_acceptance_covers_every_validator_rule():
    plan = (C.parent / "docs/PLAN.md").read_text(encoding="utf-8")
    row = next(l for l in plan.splitlines() if l.startswith("| DSC-024 "))
    assert "every `x-validator-rules` entry and every MSG-001 to MSG-016 refusal of connector-messaging 0.1.0" in row
    assert "test_messaging_contracts.py" in row and "test_messaging_rules.py" in row


# Item 10: only the contact's own later opt-in makes a STOP stale; a tenant-recorded grant never does.
def test_lbl10_tenant_grant_never_makes_a_late_stop_stale():
    tg = tenant_grant(supersedes=None)  # recorded while the contact's STOP was still in the provider's retry queue
    assert V.is_valid(tg) and chain_refusal([], tg) is None
    late = {**STOP, "consentId": "cns_0042_mkt_r3", "supersedes": tg["consentId"], "evidenceHash": sha("late stop"),
            "providerSentAt": "2026-03-01T09:59:00Z", "revokedAt": "2026-03-01T09:59:00Z",
            "recordedAt": "2026-03-01T10:05:00Z"}
    assert instant(late["providerSentAt"]) < instant(tg["recordedAt"])
    assert chain_refusal([tg], late) is None
    # the contact's own later opt-in (a bound keyword grant, as REGRANT) still makes an older STOP stale
    contact_opt_in = {k: v for k, v in REGRANT.items() if k != "afterRevocation"}
    contact_opt_in.update(consentId=tg["consentId"], supersedes=None, capturedAt="2026-03-01T10:00:00Z",
                          providerSentAt="2026-03-01T10:00:00Z", recordedAt="2026-03-01T10:00:02Z")
    assert V.is_valid(contact_opt_in)
    assert chain_refusal([contact_opt_in], late) == "stop older than the grant"
    assert "a grant captured by a tenant user never makes a STOP stale" in RULES and "never makes a STOP stale" in DOC


def test_lbl10_stop_after_the_contacts_signed_opt_in_is_not_stale():
    # sent after the keyword opt-in's signed time, but before that grant was recorded
    stop = {**STOP, "consentId": "cns_0042_mkt_r4", "supersedes": REGRANT["consentId"], "evidenceHash": sha("quick stop"),
            "providerSentAt": "2026-02-01T10:00:02Z", "revokedAt": "2026-02-01T10:00:02Z",
            "recordedAt": "2026-02-01T10:00:06Z"}
    assert instant(REGRANT["providerSentAt"]) < instant(stop["providerSentAt"]) < instant(REGRANT["recordedAt"])
    assert chain_refusal([GRANT, STOP, REGRANT], stop) is None


def test_lbl10_messenger_keyword_opt_in_without_number_country_is_refused():
    assert "no verified number country" in RULES and "no verified number country" in DOC


# Item 23: capturedBy is platform-set from the capture path; only a keyword opt-in lifts a contact STOP.
def test_lbl23_captured_by_is_platform_set_and_web_form_cannot_lift_a_stop():
    bad = load(C / "examples/invalid/connector-messaging-regrant-by-web-form-after-stop.json")
    assert not V.is_valid(bad)
    assert "capturedBy is set by platform code from the authenticated capture path" in RULES
    section = DOC.split("A contact's revoke stands across the whole chain", 1)[1].split("\n", 1)[0]
    assert "web_form" not in section


# Item 11: the tenancy refusals of section 7 are validator rules.
def test_lbl11_tenancy_refusals_are_validator_rules():
    for code in ("MSG-002", "MSG-010", "MSG-011"):
        assert code in RULES, code


# Item 7: taint also follows the drafting turn.
def test_lbl7_agent_draft_from_a_tainted_turn_is_tainted():
    assert "drafting turn is tainted" in RULES and "drafting turn is tainted" in DOC


# Item 12: a signed SMS webhook with no time is refused; statuses obey the age limit.
def test_lbl12_sms_signature_needs_a_time_and_statuses_have_an_age_limit():
    bad = load(C / "examples/invalid/connector-messaging-capability-sms-signature-no-time.json")
    assert not V.is_valid(bad)
    assert "or a delivery_status whose provider time is older than" in RULES


# Item 43: the interim exception names the prompt-injection rule it overrides; auto-reply config is not agent-drafted.
def test_lbl43_policy_rows_and_exception_wording():
    table = (C.parent / "docs/security/action-policy-table.md").read_text(encoding="utf-8")
    row4 = next(l for l in table.splitlines() if l.startswith("| AP-MSG-04 "))
    row3 = next(l for l in table.splitlines() if l.startswith("| AP-MSG-03 "))
    assert "Not allowed, not even a draft" in row4 and "with step-up" in row3
    assert "prompt-injection-defence 4.5 keeps step-up on tainted R3 drafts" in table


# #394 round 4 (partner review at 556638f6), N1, M2, N2, N3: contract wording the validator and workers must follow.
def test_n1_send_worker_does_the_token_binding_rotation_and_expiry_checks():
    sec = DOC.split("## 7.", 1)[1]
    assert "the send worker alone reads `tokenRef`" in sec
    assert "The send worker reads the provider's own account metadata with the token behind `tokenRef` at binding" in sec
    assert "no other identity reads `tokenRef`" in sec
    assert "send worker alone reads tokenRef" in RULES


def test_m2_tenant_only_revoke_regrant_carries_after_revocation():
    revoke = tenant_revoke(supersedes=None, consentId="cns_0042_mkt_tr0", recordedAt="2026-01-10T10:00:02Z")
    history = [GRANT, {**revoke, "supersedes": GRANT["consentId"]}]
    regrant = {**GRANT, "consentId": "cns_0042_mkt_t2", "capturedBy": "tenant_user", "method": "in_person",
               "supersedes": revoke["consentId"], "afterRevocation": copied(revoke), "evidenceHash": sha("tenant regrant"),
               "capturedAt": "2026-03-01T10:00:00Z", "recordedAt": "2026-03-01T10:00:02Z"}
    assert V.is_valid(regrant)
    assert chain_refusal(history, regrant) is None
    assert chain_refusal(history, {k: v for k, v in regrant.items() if k != "afterRevocation"}) is not None
    assert "only chat_keyword or sms_keyword may carry afterRevocation (schema-forced)" not in RULES
    assert "a tenant grant after a tenant-only revoke carries afterRevocation too" in RULES
    assert "only for an afterRevocation whose revokedBy is a contact or provider revoke" in RULES


def test_n2_path_secret_callback_compares_the_account_stored_at_connect_time():
    assert "path-secret callback" in RULES and "credentialCheck.providerAccountId" in RULES.split("path-secret callback", 1)[1]
    assert "never from the callback body" in RULES


def test_n3_early_status_is_parked_and_its_dedup_key_committed_only_on_apply():
    assert "parked" in RULES and "dedup key is committed in the same transaction that applies the status" in RULES
    sec = DOC.split("## 7.", 1)[1]
    assert "parked" in sec and "never committed while the status is only parked" in sec


def test_n1_adr_names_the_send_worker_not_platform_code_as_the_credential_checker():
    adr = (C.parent / "docs/decisions/ADR-0078-messaging-and-sms-connector.md").read_text(encoding="utf-8")
    item = [l for l in adr.splitlines() if l.startswith("7. **Two secrets")][0]
    assert "Platform code also reads the provider account" not in item
    assert "The send worker (the only reader of `tokenRef`) also reads the provider account" in item


@pytest.mark.parametrize("method", ("web_form", "in_person", "phone"))
def test_a_contact_grant_comes_only_from_a_keyword_message(method):
    """#394 re-check A1: capturedBy contact with a non-keyword method would make a late STOP look stale."""
    bad = {**GRANT, "capturedBy": "contact", "method": method}
    bad.pop("sourceMessageId", None)
    assert not V.is_valid(bad)
    assert V.is_valid({**bad, "capturedBy": "tenant_user"})


def test_rules_say_a_contact_grant_is_keyword_only_and_staleness_uses_providersentat():
    rules = " ".join(SCHEMA["x-validator-rules"])
    assert "any grant method, capturedBy tenant_user or contact" not in rules
    assert "else its recordedAt" not in rules + DOC


# Round 5 Medium: a verified status parked before its send is registered is never lost to an interleaving.

class StatusStore:
    """Reference for DSC-024 (section 8 item 2): durable parked rows keyed by (channel account, provider message id), a
    registrar that reads the parked rows under the same key after it registers, a callback that re-reads the registry
    after it parks, and a sweep that expires a parked row only after a pass that began after its expiry found no send.
    One key can hold several parked statuses (sent, delivered, read), each with its own dedupKey; none overwrites
    another (#394 Opus Low)."""

    def __init__(self, careful=True):
        self.careful, self.sent, self.parked, self.applied, self.dropped = careful, {}, {}, [], []

    def cb_lookup(self, key, ctx):
        ctx["send"] = self.sent.get(key)
        if ctx["send"] is not None:
            self.applied.append((key, ctx.get("status", "status")))

    def _release(self, key):
        for status in self.parked.pop(key, []):
            self.applied.append((key, status))

    def cb_park(self, key, ctx):
        if ctx["send"] is not None:
            return
        self.parked.setdefault(key, []).append(ctx.get("status", "status"))   # a list per key: never overwrite
        if self.careful and key in self.sent:        # same transaction: re-read the registry after the insert
            self._release(key)

    def register(self, key, ctx):
        self.sent[key] = "send"
        if self.careful and key in self.parked:     # the registering transaction reads the parked rows under the key
            self._release(key)

    def sweep(self, key, ctx):
        if self.careful and key in self.parked and key in self.sent:
            self._release(key)

    def expire(self, key, ctx):                      # the age limit passed: runs after a sweep that began after expiry
        if key in self.parked:
            if self.careful:
                self.sweep(key, ctx)
            for status in self.parked.pop(key, []):
                self.dropped.append((key, status))


def _orders(careful):
    key = ("acct_1", "wamid.1")
    cb, reg = ("cb_lookup", "cb_park"), ("register",)
    for pos in range(3):                                             # every place the registrar step can fall
        steps = []
        ci, ri = iter(cb), iter(reg)
        for i in range(3):
            steps.append(next(ri) if i == pos else next(ci))
        st, ctx = StatusStore(careful), {}
        for name in steps:
            getattr(st, name)(key, ctx)
        st.sweep(key, ctx)
        st.expire(key, ctx)
        yield steps, st


def test_every_arrival_order_applies_the_parked_status_once():
    for steps, st in _orders(careful=True):
        assert st.applied == [(("acct_1", "wamid.1"), "status")] and not st.dropped and not st.parked, steps


def test_two_statuses_parked_before_registration_are_both_applied():
    """#394 Opus Low: sent and delivered park under one key before the send registers; neither overwrites the other."""
    key = ("acct_1", "wamid.1")
    for careful in (True, False):
        st = StatusStore(careful)
        for status in ("sent", "delivered"):
            ctx = {"status": status}
            st.cb_lookup(key, ctx)
            st.cb_park(key, ctx)
        assert st.parked[key] == ["sent", "delivered"]               # both kept, in arrival order
        st.register(key, {})
        st.sweep(key, {})
        st.expire(key, {})
        if careful:
            assert sorted(st.applied) == [(key, "delivered"), (key, "sent")] and not st.dropped and not st.parked
        else:
            assert sorted(st.dropped) == [(key, "delivered"), (key, "sent")]   # the model still has teeth


def test_the_careless_version_loses_a_status_in_the_known_interleaving():
    """The model has teeth: lookup misses, the send registers, then the park write lands: dropped without the rules."""
    lost = [steps for steps, st in _orders(careful=False) if st.dropped]
    assert ["cb_lookup", "register", "cb_park"] in lost   # the interleaving Sam found; callback-first also needs the registrar read


def test_the_rules_name_the_park_key_and_both_arrival_orders():
    md = (C / "connector-messaging.md").read_text(encoding="utf-8")
    sec = md.split("## 8. Webhooks", 1)[1].split("\n## ", 1)[0]
    for text in (RULES, sec):
        assert "(channelAccountRef, providerMessageId)" in text or "(channel account, provider message id)" in text
        assert "reconciliation sweep" in text


def test_the_contract_requires_a_unique_dedup_key_and_the_sweep():
    """#394 Opus Info: the in-transaction re-reads can miss each other under READ COMMITTED; these two are the backstop."""
    md = (C / "connector-messaging.md").read_text(encoding="utf-8")
    sec = md.split("## 8. Webhooks", 1)[1].split("\n## ", 1)[0]
    assert "a unique `dedupKey` is required and the sweep is mandatory" in sec
    assert "READ COMMITTED" in sec


# --- 0.2.0 (ADR-0123): a STOP whose provider time is missing or malformed, and button replies ----------------------
STOP_CONTENT = {"type": "text", "text": "STOP", "contentHash": "sha256:" + "a" * 64, "flags": ["opt_out_keyword"],
                "dataClass": "C3"}


def rejected(channel="whatsapp", why="malformed", **kw):
    msg = {k: v for k, v in INBOUND.items() if k != "providerTimestampRaw"}
    verification = "provider_signature" if channel == "sms" else INBOUND["webhook"]["verification"]
    return {**msg, "channel": channel, "providerSentAt": None, "providerTimeRejected": why, "content": STOP_CONTENT,
            "webhook": {**INBOUND["webhook"], "verification": verification}, **kw}


def null_time_refusal(revoke, source):
    """Rule 30: a revoke's providerSentAt is null only when its source message has no provider time: an SMS message
    whose provider reports none, or (0.2.0) an opt-out whose time was missing, malformed or implausible (providerTimeRejected)."""
    if revoke["providerSentAt"] is not None:
        return None if revoke["providerSentAt"] == source["providerSentAt"] else "time is not the source's"
    if source["providerSentAt"] is not None:
        return "null time from a dated source"
    if source["channel"] != "sms" and "providerTimeRejected" not in source:
        return "null time from a dated source"
    return None


@pytest.mark.parametrize("channel", ["whatsapp", "messenger", "sms"])
@pytest.mark.parametrize("why", ["missing", "malformed", "implausible"])
def test_v020_an_opt_out_with_a_rejected_time_is_an_inbound_message(channel, why):
    assert V.is_valid(rejected(channel, why))


@pytest.mark.parametrize("change", [
    {"content": {**STOP_CONTENT, "text": "hello", "flags": []}},                # only an opt-out keeps a rejected time
    {"content": {**STOP_CONTENT, "flags": ["opt_out_keyword", "opt_in_keyword"]}},
    {"providerSentAt": "2026-01-01T11:59:00Z"},                                  # no derived time beside the marker
    {"providerTimestampRaw": "1767268740"},                                      # no raw value beside the marker
    {"providerTimeRejected": "late"},
])
def test_v020_a_rejected_time_is_valid_only_on_an_undated_opt_out(change):
    assert not V.is_valid(rejected(**change))


def test_v020_low_b_an_implausible_time_is_valid_only_on_an_undated_opt_out():
    assert not V.is_valid(rejected(why="implausible", content={**STOP_CONTENT, "text": "hello", "flags": []}))
    assert not V.is_valid(rejected(why="implausible", providerTimestampRaw="0000000001"))
    for needle in ("implausible", "first receipt of its dedup key", "kept for every opt-out"):
        assert needle in RULES, needle
    assert "implausible" in DOC and "Low b" not in DOC


def test_v020_a_meta_message_without_the_marker_still_needs_its_time():
    msg = {k: v for k, v in rejected().items() if k != "providerTimeRejected"}
    assert not V.is_valid(msg)


def test_v020_a_null_time_revoke_comes_only_from_an_undated_source():
    src = rejected()
    stop = {**SMS_STOP, "channel": "whatsapp", "method": "chat_keyword", "sourceMessageId": src["messageId"]}
    assert V.is_valid(stop) and null_time_refusal(stop, src) is None
    dated = {k: v for k, v in INBOUND.items()}
    assert null_time_refusal(stop, dated) == "null time from a dated source"
    assert null_time_refusal(stop, {**dated, "providerSentAt": None}) == "null time from a dated source"
    assert null_time_refusal(SMS_STOP, sms_inbound("2026-01-03T09:00:01Z")) is None
    # it compares as the source's receivedAt, so it is never older than an earlier opt-in of the contact
    assert stop_time(stop, {src["messageId"]: src}) == src["webhook"]["receivedAt"]
    for needle in ("providerTimeRejected", "never opens or extends a window", "kept as long as the contact's consent"):
        assert needle in RULES, needle


BUTTON = {"type": "button_reply", "text": "No more offers", "payload": "STOP", "contentHash": "sha256:" + "b" * 64,
          "flags": ["opt_out_keyword"], "dataClass": "C3"}


@pytest.mark.parametrize("content,ok", [
    (BUTTON, True),
    ({**BUTTON, "flags": []}, True),
    ({k: v for k, v in BUTTON.items() if k != "payload"}, True),
    ({**BUTTON, "flags": ["opt_in_keyword"]}, False),                       # a button never grants
    ({k: v for k, v in BUTTON.items() if k != "text"}, False),               # the label is the text
    ({**STOP_CONTENT, "payload": "STOP"}, False),                            # payload only on a button reply
    ({**BUTTON, "payload": "x" * 257}, False),
])
def test_v020_button_reply_content(content, ok):
    assert V.is_valid({**INBOUND, "content": content}) is ok


def test_v020_button_sources_and_unverified_points_are_recorded():
    for url in ("https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/reference/messages/button",
                "https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/reference/messages/interactive",
                "https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/messages",
                "https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/messaging_postbacks"):
        assert url in DOC, url
    assert "2026-12-16" in DOC and "button_reply" in RULES and "list_reply.description" in DOC
    assert SCHEMA["version"] == "0.2.0"
