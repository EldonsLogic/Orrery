"""DSC-024: the connector's validator code against the contract's fixtures and the reference cases of
contracts/tests/test_messaging_contracts.py and contracts/tests/test_messaging_rules.py (the same tables, run against
connector code instead of the reference functions)."""
import copy

import pytest

from msg_world import (AUTO, CAP_WA, CONV, CROSS_STOP, DRAFT, FIRST_STOP, GRANT, INBOUND, MKT, NOW, OTHER, REGRANT,
                       SMS_STOP, SMS_UTIL, STATUS, STOP, T, World, fx, mkt_job, other_tenant)
from messaging_connector import Refused
from messaging_connector.consent import chain_refusal, keyword_binding_refusal, standing_revoke, stop_keys
from messaging_connector.contract import (SCHEMA, inbound_dedup_key, manifest_hash, payload_hash, schema_ok, sha,
                                          status_dedup_key)
from messaging_connector.send import auto_reply_refusal, outbound_refusal

RULES = SCHEMA["x-validator-rules"]


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


def refused(fn, *a, **kw):
    with pytest.raises(Refused) as e:
        fn(*a, **kw)
    return e.value.code


def copied(r):
    return {"consentId": r["consentId"], "revokedBy": r["revokedBy"], "revokedAt": r["revokedAt"]}


def tenant_grant(**kw):
    return {**GRANT, "consentId": "cns_0042_mkt_t1", "capturedBy": "tenant_user", "method": "in_person",
            "evidenceHash": "sha256:" + "2" * 64, "capturedAt": "2026-03-01T10:00:00Z",
            "recordedAt": "2026-03-01T10:00:02Z", **kw}


def tenant_revoke(**kw):
    return {**GRANT, "consentId": "cns_0042_mkt_tr1", "state": "revoked", "capturedBy": "tenant_user",
            "method": "in_person", "evidenceHash": sha("tenant revoke"), "capturedAt": "2026-01-10T10:00:00Z",
            "recordedAt": "2026-01-10T10:00:02Z", "revokedAt": "2026-01-10T10:00:00Z", "revokedBy": "tenant_user",
            "supersedes": STOP["consentId"], **kw}


# --- fixture hashes: the connector computes the contract's own values (rules 20, 34, 40, 42) ---------------------
def test_fixture_hashes_are_reproduced():
    for name in ("send-agent-draft-reply", "send-marketing-template", "send-sms-utility-template", "send-auto-reply"):
        s = fx(name)
        assert payload_hash(s) == s["payloadHash"], name
    assert manifest_hash([MKT["payloadHash"]]) == MKT["batch"]["manifestHash"]
    assert inbound_dedup_key(CAP_WA["connectorId"], "ca_wa_test_1", INBOUND["webhook"]["providerEventId"]) == \
        INBOUND["webhook"]["dedupKey"]
    w = STATUS["webhook"]
    assert status_dedup_key(STATUS["channel"], STATUS["channelAccountRef"], STATUS["providerMessageId"],
                            STATUS["status"], w["providerTimestampRaw"]) == w["dedupKey"]
    assert sha(INBOUND["content"]["text"]) == INBOUND["content"]["contentHash"]


# --- consent chain (rules 13 to 16) ------------------------------------------------------------------------------
def test_chain_accepts_the_example_history():
    assert chain_refusal([], GRANT) is None
    assert chain_refusal([GRANT], STOP) is None
    assert chain_refusal([GRANT, STOP], REGRANT) is None


@pytest.mark.parametrize("history,new,reason", [
    ([GRANT, STOP], tenant_grant(), "supersedes is not the latest record"),
    ([GRANT, STOP], tenant_grant(supersedes="cns_0042_mkt"), "supersedes is not the latest record"),
    ([GRANT, STOP], tenant_grant(supersedes="cns_0042_mkt_r1"), "afterRevocation is not the standing revoke"),
    ([GRANT, STOP], tenant_grant(supersedes="cns_0042_mkt", capturedAt="2025-12-15T10:00:00Z"),
     "supersedes is not the latest record"),
    ([GRANT], {**GRANT, "consentId": "cns_0042_mkt_b", "recordedAt": "2026-03-01T10:00:00Z"},
     "supersedes is not the latest record"),
    ([GRANT, STOP], {**REGRANT, "recordedAt": "2026-01-01T11:00:01Z"}, "recordedAt not after the latest record"),
    ([GRANT, STOP], tenant_revoke(), "a tenant revoke cannot supersede a revoke"),
])
def test_chain_refuses(history, new, reason):
    assert chain_refusal(history, new) == reason


def test_a_stop_stands_under_a_later_tenant_revoke_and_only_the_contact_lifts_it():
    tr = tenant_revoke()
    assert standing_revoke([GRANT, STOP, tr])["consentId"] == STOP["consentId"]
    lift = tenant_grant(supersedes=tr["consentId"], afterRevocation=copied(tr), recordedAt="2026-03-01T10:00:02Z")
    assert chain_refusal([GRANT, STOP, tr], lift) == "afterRevocation is not the standing revoke"
    own = {**REGRANT, "supersedes": tr["consentId"], "afterRevocation": copied(STOP), "recordedAt": "2026-03-01T10:00:02Z"}
    assert chain_refusal([GRANT, STOP, tr], own) is None and standing_revoke([GRANT, STOP, tr, own]) is None


def test_old_stop_cannot_end_a_later_contact_grant_but_tenant_grants_never_make_a_stop_stale():
    replay = {**STOP, "consentId": "cns_0042_mkt_r2", "supersedes": REGRANT["consentId"],
              "recordedAt": "2026-02-05T10:00:00Z", "evidenceHash": sha("replayed stop")}
    assert chain_refusal([GRANT, STOP, REGRANT], replay) == "stop older than the grant"
    fresh = {**replay, "providerSentAt": "2026-02-05T09:59:58Z", "revokedAt": "2026-02-05T09:59:58Z"}
    assert chain_refusal([GRANT, STOP, REGRANT], fresh) is None
    tg = tenant_grant(supersedes=None)
    late = {**STOP, "consentId": "cns_0042_mkt_r3", "supersedes": tg["consentId"], "evidenceHash": sha("late stop"),
            "providerSentAt": "2026-03-01T09:59:00Z", "revokedAt": "2026-03-01T09:59:00Z",
            "recordedAt": "2026-03-01T10:05:00Z"}
    assert chain_refusal([tg], late) is None


def test_ledger_refuses_a_tenant_path_writing_contact_capture(w):
    assert refused(w.conn.ledger.append, {**REGRANT, "consentId": "cns_new"}, "tenant_user", T) == "captured_by_not_from_path"
    head = w.conn.ledger.of_key((T, "ct_0042", "whatsapp", "SA", "marketing"))
    assert len(head) == 3
    bad = tenant_grant(supersedes=None)  # null supersedes after a STOP: the M3 bypass
    assert refused(w.conn.ledger.append, bad, "tenant_user", T) == "consent_chain"


def test_ledger_sets_recorded_at_and_appends_tenant_grant(w):
    rec = tenant_grant(contactRef="ct_0099", supersedes=None, recordedAt="1999-01-01T00:00:00Z")
    out = w.conn.ledger.append(rec, "tenant_user", T)
    assert out["recordedAt"] == "2026-01-01T12:00:00Z"


# --- STOP scope and cross-channel marketing revoke (rule 17, Q-725) ----------------------------------------------
def test_stop_scope():
    keys = stop_keys("whatsapp")
    assert len(keys) == 8 + 4 * 4
    assert ("sms", "SA", "marketing") in keys and ("sms", "SA", "utility") not in keys


def test_whatsapp_stop_appends_one_revoke_per_key(w):
    w.post_meta(w.wa_body([w.wa_text("stop", sender="+966500000045")]))
    recs = [r for r in w.conn.ledger.records if r["contactRef"] == "ct_0044" and r["state"] == "revoked"]
    assert len(recs) == 8 + 3 * 4   # email is recorded by the DSC-025 connector
    assert {r["providerSentAt"] for r in recs} == {recs[0]["providerSentAt"]} and recs[0]["providerSentAt"]
    assert all(schema_ok(r) for r in recs)
    sms_mkt = [r for r in recs if (r["channel"], r["purpose"], r["country"]) == ("sms", "marketing", "SA")]
    assert sms_mkt[0]["supersedes"] == "cns_0044_sms_mkt_g1"
    assert w.post_meta(w.wa_body([w.wa_text("stop", sender="+966500000045")])).objects == []  # replay deduplicated


def test_cross_channel_fixture_blocks_sms_marketing_and_leaves_utility():
    assert ("sms", CROSS_STOP["country"], "marketing") in stop_keys(FIRST_STOP["channel"])
    assert chain_refusal([], FIRST_STOP) is None


# --- undated SMS STOP (rules 30, 37) -----------------------------------------------------------------------------
def sms_message(text, mid, ts=None):
    e = {"type": "message", "id": mid, "from": "+966500000044", "text": text}
    return {"accountId": "SMSTEST0001", "events": [e]}


def test_undated_sms_stop_is_recorded_with_null_time(w):
    r = w.post_sms(sms_message("STOP", "sms.stop.1"))
    assert r.objects[0]["providerSentAt"] is None
    recs = [r for r in w.conn.ledger.records if r["contactRef"] == "ct_0044" and r["state"] == "revoked"]
    assert recs and all(r["providerSentAt"] is None for r in recs)
    assert SMS_STOP["providerSentAt"] is None and schema_ok(SMS_STOP)


def test_undated_stop_replay_after_dedup_expiry_compares_as_its_first_receipt(w):
    first = w.post_sms(sms_message("STOP", "sms.stop.9")).objects[0]
    first_at = first["webhook"]["receivedAt"]
    w.tick(days=30)
    w.conn.durable.purge_dedup("2100-01-01T00:00:00Z")  # dedup retention long past
    replay = w.post_sms(sms_message("STOP", "sms.stop.9")).objects[0]
    assert replay["webhook"]["dedupKey"] == first["webhook"]["dedupKey"]
    from messaging_connector.contract import instant
    assert instant(w.conn.first_receipt_for(T, replay["messageId"])) == instant(first_at)


def test_null_provider_time_only_from_an_undated_sms_source(w):
    src = w.conn.registry.inbound[(T, INBOUND["messageId"])]
    rec = {**FIRST_STOP, "providerSentAt": None, "supersedes": None, "consentId": "cns_x"}
    assert refused(w.conn.ledger.append, rec, "contact_keyword", T, src) == "null_time_from_dated_source"


# --- keyword opt-in (rules 5, 18, 19) ----------------------------------------------------------------------------
CLEAN = {**INBOUND, "messageId": "msg_0003", "content": {**INBOUND["content"], "flags": []}}
MATCHED = (REGRANT["purpose"], REGRANT["textVersion"])
OPT_IN = {**CLEAN, "messageId": REGRANT["sourceMessageId"], "providerSentAt": REGRANT["capturedAt"],
          "content": {**CLEAN["content"], "flags": ["opt_in_keyword"]}}
OPT_CONV = {**CONV, "contactRef": REGRANT["contactRef"]}
SMS_PATH_WH = {**OPT_IN["webhook"], "verification": "secret_path_ip_allowlist", "signatureVerified": False}


@pytest.mark.parametrize("grant,inbound,conv,reason", [
    (REGRANT, OPT_IN, OPT_CONV, None),
    ({**REGRANT, "purpose": "utility"}, OPT_IN, OPT_CONV, "grant purpose or textVersion is not the matched keyword's"),
    ({**REGRANT, "textVersion": "mkt-ar-2"}, OPT_IN, OPT_CONV, "grant purpose or textVersion is not the matched keyword's"),
    (REGRANT, {**OPT_IN, "tenantId": "t_other"}, OPT_CONV, "source message of another tenant or channel"),
    (REGRANT, OPT_IN, {**OPT_CONV, "contactRef": "ct_0099"}, "source message of another contact"),
    (REGRANT, {**OPT_IN, "content": {**OPT_IN["content"], "flags": []}}, OPT_CONV, "source message is not an opt-in keyword"),
    ({**REGRANT, "channel": "sms", "method": "sms_keyword"}, {**OPT_IN, "channel": "sms", "webhook": SMS_PATH_WH},
     OPT_CONV, "source message is not signed"),
    ({**REGRANT, "channel": "sms", "method": "sms_keyword"}, {**OPT_IN, "channel": "sms", "providerSentAt": None},
     OPT_CONV, "source message is undated"),
    ({**REGRANT, "capturedAt": "2026-02-02T10:00:00Z"}, OPT_IN, OPT_CONV, "grant time is not the signed event time"),
    ({**REGRANT, "afterRevocation": {**REGRANT["afterRevocation"], "revokedAt": "2026-02-01T10:00:01Z"}}, OPT_IN,
     OPT_CONV, "opt-in is not after the standing revoke"),
    (REGRANT, None, OPT_CONV, "no source message"),
])
def test_keyword_grant_binding(grant, inbound, conv, reason):
    assert keyword_binding_refusal(grant, inbound, conv, MATCHED) == reason


def test_keyword_opt_in_by_webhook_grants_in_the_number_country_only(w):
    r = w.post_meta(w.wa_body([w.wa_text("نعم عروض", sender="+966500000099")]))
    msg = r.objects[0]
    assert "opt_in_keyword" in msg["content"]["flags"]
    grants = [g for g in w.conn.ledger.records if g.get("sourceMessageId") == msg["messageId"]]
    assert [(g["country"], g["purpose"], g["capturedBy"], g["providerSentAt"]) for g in grants] == \
        [("SA", "marketing", "contact", msg["providerSentAt"])]


def test_messenger_and_undated_sms_opt_ins_are_refused(w):
    body = {"object": "page", "entry": [{"id": "100200300500", "messaging": [
        {"sender": {"id": "7700000000000042"}, "recipient": {"id": "100200300500"},
         "timestamp": int(NOW.timestamp() * 1000) - 1000, "message": {"mid": "m_opt", "text": "yes offers"}}]}]}
    msg = w.post_meta(body, endpoint="meta-fb").objects[0]
    assert not [g for g in w.conn.ledger.records if g.get("sourceMessageId") == msg["messageId"]]
    sms = w.post_sms(sms_message("yes offers", "sms.optin.1")).objects[0]
    assert not [g for g in w.conn.ledger.records if g.get("sourceMessageId") == sms["messageId"]]
    assert sum(1 for a in w.conn.audit_log if a["event"] == "consent.grant_refused") == 2


# --- send binding and taint (rules 8, 9, 22) ---------------------------------------------------------------------
def test_marketing_only_revoke_leaves_a_service_reply(w):
    w.conn.ledger.records.append({**CROSS_STOP, "consentId": "cns_0042_wa_mkt_x", "contactRef": "ct_0042",
                                  "channel": "whatsapp", "supersedes": None, "recordedAt": "2026-03-01T00:00:00Z"})
    assert w.send(DRAFT)["messageId"]


def test_untainted_send_to_a_thread_with_inbound_is_refused(w):
    s = w.prepare({**SMS_UTIL, "contactRef": "ct_0042", "channel": "whatsapp", "channelAccountRef": "ca_wa_test_1",
                   "tainted": False, "consentRef": "cns_x"})
    assert refused(w.send, s) == "taint_mismatch"


def test_agent_draft_needs_the_envelope_and_a_human_sender(w):
    assert refused(w.conn.execute_send, DRAFT, (T, "usr_0003"), None) == "envelope_mismatch"
    env = {"user_id": "usr_0003", "agent_id": "agt_other", "approval_id": None, "tainted": True}
    assert refused(w.conn.execute_send, DRAFT, (T, "usr_0003"), env) == "envelope_mismatch"
    assert refused(w.send, DRAFT, caller=(T, "usr_0004")) == "caller_not_sender"
    svc = w.prepare({**DRAFT, "sentBy": "usr_svc"})
    assert refused(w.send, svc, caller=(T, "usr_svc")) == "sender_not_human"


def test_payload_mismatch_voids_confirmation(w):
    tampered = {**DRAFT, "text": "Your order SO-0013 ships tomorrow."}
    assert refused(w.send, tampered) == "payload_mismatch"
    assert w.conn.registry.confirmations[(T, "cnf_0011")]["void"] is True
    assert refused(w.send, DRAFT) == "confirmation_mismatch"


def test_idempotency(w):
    first = w.send(DRAFT)
    assert w.send(DRAFT) == first and len(w.conn.provider.outbox) == 1
    other = w.prepare({**DRAFT, "text": "Another text."})
    assert refused(w.send, other) == "idempotency_conflict"


# --- auto-reply (rules 23, 38) -----------------------------------------------------------------------------------
def test_auto_reply_is_refused_while_risk_class_is_null(w):
    assert AUTO["riskClass"] is None and schema_ok(AUTO)
    assert refused(w.send, AUTO, caller=(T, "usr_0003")) == "no_policy_row"


def auto_world(w):
    reg = w.conn.registry
    reg.policies[(T, "arp_wa_test_1")] = {"channelAccountRef": "ca_wa_test_1", "confidenceThreshold": 0.85}
    reg.approved_texts[(T, "art_handoff_ar")] = {"policyRef": "arp_wa_test_1", "intent": "handoff_ack", "text": "x"}
    reg.inbound[(T, "msg_0003")] = copy.deepcopy(CLEAN)


@pytest.mark.parametrize("send,replied,reason", [
    ({**AUTO, "inboundMessageId": "msg_0003"}, set(), None),
    (AUTO, set(), "inbound has flags"),
    ({**AUTO, "inboundMessageId": "msg_0003", "confidenceThreshold": 0.9}, set(), "threshold is not the policy's"),
    ({**AUTO, "inboundMessageId": "msg_0003", "confidence": 0.84}, set(), "threshold is not the policy's"),
    ({**AUTO, "inboundMessageId": "msg_0003"}, {("conv_0001", CONV["windowOpenUntil"])}, "one per window"),
    ({**AUTO, "inboundMessageId": "msg_0003", "classifiedIntent": "location"}, set(), "approved text is not for the intent"),
])
def test_auto_reply_checks(w, send, replied, reason):
    auto_world(w)
    assert auto_reply_refusal(w.conn, send, NOW, replied) == reason


# --- batch membership from the job (rules 39, 40) ----------------------------------------------------------------
@pytest.mark.parametrize("change,job,reason", [
    ({}, mkt_job(), None),
    ({"drop_batch": True}, mkt_job(), "batch_missing"),
    ({"batch": {**MKT["batch"], "manifestHash": sha("other")}}, mkt_job(), "batch_mismatch"),
    ({}, None, "batch_not_from_job"),
    ({}, {**mkt_job(), "payloadHashes": [sha("x")]}, "batch_mismatch"),
    ({"batch": {**MKT["batch"], "size": 2}}, mkt_job(), "batch_mismatch"),
])
def test_batch_membership(w, change, job, reason):
    s = copy.deepcopy(MKT)
    if change.pop("drop_batch", False):
        s.pop("batch")
    s.update(change)
    if reason is None:
        assert w.send(s, job=job)["messageId"]
    else:
        assert refused(w.send, s, job=job) == reason


def test_marketing_needs_step_up(w):
    w.conn.registry.approvals[(T, "apr_0007")]["stepUp"] = False
    assert refused(w.send, MKT, job=mkt_job()) == "step_up_missing"


# --- outbound filter keeps ordinary text -------------------------------------------------------------------------
def test_outbound_filter_keeps_ordinary_text():
    assert outbound_refusal(["Your order SO-0012 ships tomorrow.", "طلبك جاهز", "10%"]) is None


def test_every_validator_rule_is_listed():
    assert len(RULES) == 49


# --- partner review round 1 at 4287099a (M2, M3, M4, M7, L1 to L3, L7, L8, L10) ----------------------------------
def test_review2_m2_send_refusal_and_consent_records(w):
    w.send(SMS_UTIL)
    rec = [a for a in w.conn.audit_log if a["event"] == "message.send_requested"][-1]
    want = {"channel": "sms", "templateId": SMS_UTIL["template"]["templateId"], "consentRef": SMS_UTIL["consentRef"],
            "country": SMS_UTIL["country"], "sentBy": "usr_0003", "confirmationId": SMS_UTIL["confirmationId"],
            "templateLanguage": SMS_UTIL["template"]["language"]}
    assert {k: rec[k] for k in want} == want and "draftedBy" in rec
    assert refused(w.send, w.prepare({**SMS_UTIL, "country": "AE"})) == "MSG-005"
    assert refused(w.send, other_tenant(SMS_UTIL)) == "MSG-014"
    refusals = [(a["code"], a["tenantId"]) for a in w.conn.audit_log if a["event"] == "message.send_refused"]
    assert refusals == [("MSG-005", T), ("MSG-014", T)]   # under the caller's tenant, never the payload's
    w.post_meta(w.wa_body([w.wa_text("STOP", mid="wamid.M2", sender="+966500000045")]))
    assert any(a["event"] == "consent.revoked" and a["contactRef"] == "ct_0044" for a in w.conn.audit_log)
    w.conn.ledger.append(tenant_grant(contactRef="ct_0099", supersedes=None), "tenant_user", T)
    assert w.conn.audit_log[-1]["event"] == "consent.recorded"
    assert all("text" not in a for a in w.conn.audit_log)


def test_review2_m3_ledger_append_guards_itself(w):
    theirs = {**tenant_grant(contactRef="ct_0099", supersedes=None), "tenantId": OTHER}
    assert refused(w.conn.ledger.append, theirs, "tenant_user", T) == "MSG-014"
    w.conn.ledger.append({**theirs, "consentId": MKT["consentRef"]}, "tenant_user", OTHER)  # A's id, used by B
    assert refused(w.conn.ledger.append, {**theirs, "consentId": MKT["consentRef"]}, "tenant_user",
                   OTHER) == "duplicate_consent_id"
    assert w.send(MKT, job=mkt_job())["messageId"]    # B's record never blocks A's own consent
    ghost = {**REGRANT, "consentId": "cns_ghost", "sourceMessageId": "msg_missing"}
    assert refused(w.conn.ledger.append, ghost, "contact_keyword", T) == "keyword_binding"
    assert w.send(DRAFT)["messageId"]


def test_review2_m4_country_is_per_number(w):
    reg = w.conn.registry
    reg.add_contact(T, "ct_m4", "sms", "+971500000010", "AE")
    reg.add_contact(T, "ct_m4", "whatsapp", "+966500000010", "SA")
    msg = w.post_meta(w.wa_body([w.wa_text("yes offers", mid="wamid.M4", sender="+966500000010")])).objects[0]
    assert [g["country"] for g in w.conn.ledger.records if g.get("sourceMessageId") == msg["messageId"]] == ["SA"]
    reg.contacts[(T, "ct_0044")]["countries"]["sms"] = None   # unknown number country: the send fails closed
    assert refused(w.send, SMS_UTIL) == "MSG-005"


def test_review2_m7_agent_draft_is_tainted_unless_the_envelope_says_false(w):
    # a utility template drafted by an agent, to a contact with no inbound thread: only the envelope decides
    clean = w.prepare({**SMS_UTIL, "origin": "agent_draft", "draftedBy": DRAFT["draftedBy"], "tainted": False})
    env = {"user_id": "usr_0003", "agent_id": DRAFT["draftedBy"], "approval_id": SMS_UTIL.get("approvalId")}
    assert refused(w.conn.execute_send, clean, (T, "usr_0003"), env) == "taint_mismatch"
    assert refused(w.conn.execute_send, clean, (T, "usr_0003"), {**env, "tainted": True}) == "taint_mismatch"
    assert w.conn.execute_send(clean, (T, "usr_0003"), {**env, "tainted": False})["messageId"]


def test_review3_n2_a_tainted_envelope_makes_a_human_send_tainted(w):
    # a human-written utility template to a contact with no inbound thread: only the envelope marks it tainted
    s = w.prepare(SMS_UTIL)
    env = {"user_id": "usr_0003", "agent_id": None, "approval_id": None}
    assert refused(w.conn.execute_send, s, (T, "usr_0003"), {**env, "tainted": True}) == "taint_mismatch"
    assert w.conn.execute_send(s, (T, "usr_0003"), {**env, "tainted": False})["messageId"]


def test_review3_n2_send_country_is_the_country_of_this_channels_number(w):
    countries = w.conn.registry.contacts[(T, "ct_0044")]["countries"]
    countries.clear()
    countries.update(whatsapp="SA", sms="AE")                       # the other channel's number listed first
    assert refused(w.send, w.prepare(SMS_UTIL)) == "MSG-005"          # SA is the other channel's number
    countries.update(sms="SA", whatsapp="AE")
    utl = next(r for r in w.conn.ledger.records if r["consentId"] == SMS_UTIL["consentRef"])
    w.conn.ledger.records.append({**utl, "consentId": "cns_0044_sms_utl_ae", "country": "AE",
                                  "evidenceHash": sha("sms utility grant AE")})
    assert refused(w.send, w.prepare({**SMS_UTIL, "country": "AE", "consentRef": "cns_0044_sms_utl_ae"})) == "MSG-005"
    assert w.send(w.prepare(SMS_UTIL))["messageId"]


def test_review2_l1_store_failure_after_the_provider_accepted_is_alerted(w, monkeypatch):
    def down(*a):
        raise RuntimeError("store down")
    monkeypatch.setattr(w.conn.durable, "register_send", down)
    assert refused(w.send, DRAFT) == "internal_error" and len(w.conn.provider.outbox) == 1
    assert w.conn.alerts[-1]["code"] == "send_outcome_unknown"
    assert any(a["event"] == "message.send_outcome_unknown" for a in w.conn.audit_log)
    assert refused(w.send, DRAFT) == "request_in_progress"


def test_review2_l2_a_colleague_cannot_void_a_confirmation_or_approval(w):
    assert refused(w.send, {**DRAFT, "text": "x"}, caller=(T, "usr_0004")) == "caller_not_sender"
    assert refused(w.send, {**DRAFT, "text": "x", "sentBy": "usr_0004"}, caller=(T, "usr_0004")) == "payload_mismatch"
    own = w.prepare({**DRAFT, "sentBy": "usr_0004", "confirmationId": "cnf_own", "approvalId": "apr_0007"})
    assert refused(w.send, {**own, "text": "x"}, caller=(T, "usr_0004")) == "payload_mismatch"  # own cnf, their apr
    hijack = {**MKT, "sentBy": "usr_0004", "payloadHash": sha("x")}
    assert refused(w.send, hijack, caller=(T, "usr_0004"), job=mkt_job()) == "payload_mismatch"
    reg = w.conn.registry
    assert reg.confirmations[(T, "cnf_own")]["void"] is True
    assert not reg.confirmations[(T, "cnf_0011")].get("void") and not reg.approvals[(T, "apr_0007")].get("void")
    assert w.send(DRAFT)["messageId"] and w.send(MKT, job=mkt_job())["messageId"]


def test_review2_l3_connect_checks_the_token_ref_before_reading_it(w, monkeypatch):
    reads, real = [], w.conn.secrets.read
    monkeypatch.setattr(w.conn.secrets, "read", lambda ref, who: reads.append(ref) or real(ref, who))
    draft = {k: v for k, v in CAP_WA.items() if k != "credentialCheck"}
    stolen = {**draft, "tenantId": OTHER, "channelAccountRef": "ca_x",
              "webhookSecretRef": "secret://tenant/t_other_co/msg/x-whsec"}
    assert refused(w.conn.connect, stolen) == "MSG-014" and reads == []
    assert refused(w.conn.connect, {**draft, "tokenRef": "secret://tenant/t_demo_trading/msg/missing"}) == "MSG-016"
    assert refused(w.conn.connect, {**draft, "tokenRef": draft["webhookSecretRef"]}) == "MSG-016"
    assert refused(w.conn.connect, {k: v for k, v in draft.items() if k != "tokenRef"}) == "schema_invalid"


def test_review2_l7_arabic_script_links_are_refused():
    assert outbound_refusal(["زوروا متجر.السعودية"]) == "MSG-009"
    assert outbound_refusal(["طلبك جاهز. شكرا"]) is None


@pytest.mark.parametrize("change,reason", [({"void": True}, "approval_mismatch"),
                                           ({"approverId": "usr_svc"}, "approval_mismatch"),
                                           ({"approverId": "usr_0003"}, "approver_is_sender")])
def test_review2_l8_approval_is_live_human_and_from_another_user(w, change, reason):
    w.conn.registry.approvals[(T, "apr_0007")].update(change)
    assert refused(w.send, MKT, job=mkt_job()) == reason


def test_review2_recheck_refused_send_audit_holds_no_caller_text(w):
    assert refused(w.send, {**SMS_UTIL, "contactRef": "SECRET MESSAGE TEXT here"})
    rec = [a for a in w.conn.audit_log if a["event"] == "message.send_refused"][-1]
    assert "contactRef" not in rec and rec["channel"] == "sms"


def test_review2_recheck_a_stop_on_another_contact_with_the_number_blocks_marketing(w):
    w.post_meta(w.wa_body([w.wa_text("STOP", mid="wamid.N4", sender="+966500000060")]))   # unknown number
    reg = w.conn.registry
    reg.add_contact(T, "ct_0060", "sms", "+966500000060", "SA")
    reg.allowlists[(T, "tal_demo")].add("ct_0060")
    w.conn.ledger.append({**tenant_grant(contactRef="ct_0060", channel="sms", supersedes=None),
                          "consentId": "cns_0060_mkt"}, "tenant_user", T)
    reg.templates[(T, "tpl_spring_offer")].add(("ar", "marketing"))
    mkt = w.prepare({**SMS_UTIL, "contactRef": "ct_0060", "consentRef": "cns_0060_mkt", "approvalId": "apr_n4",
                     "template": {**SMS_UTIL["template"], "category": "marketing", "templateId": "tpl_spring_offer"}},
                    approval=True)
    assert refused(w.send, mkt) == "MSG-006"


def test_review2_recheck_a_stop_revokes_every_key_before_failing(w):
    from messaging_connector.consent import stop_keys
    assert len(stop_keys("whatsapp")) == 24
    real = w.conn.ledger.append

    def one_bad(rec, *a):
        if (rec["channel"], rec["purpose"], rec["country"]) == ("whatsapp", "utility", "AE"):
            raise Refused("consent_chain")
        return real(rec, *a)
    w.conn.ledger.append = one_bad
    assert w.post_meta(w.wa_body([w.wa_text("STOP", mid="wamid.N6", sender="+966500000045")])).http == 500
    assert len([r for r in w.conn.ledger.records if r["contactRef"] == "ct_0044" and r["state"] == "revoked"]) == 19


def test_review2_recheck2_own_opt_in_lifts_a_revoke_kept_on_another_holder(w):
    reg = w.conn.registry
    reg.add_contact(T, "ct_a", "whatsapp", "+966500000070", "SA")
    reg.add_contact(T, "ct_b", "sms", "+966500000070", "SA")
    reg.allowlists[(T, "tal_demo")].add("ct_a")
    w.post_meta(w.wa_body([w.wa_text("STOP", mid="wamid.R1", ts=str(int(NOW.timestamp()) - 120),
                                     sender="+966500000070")]))
    w.tick(minutes=1)
    msg = w.post_meta(w.wa_body([w.wa_text("yes offers", mid="wamid.R2", sender="+966500000070",
                                                     ts=str(int(NOW.timestamp()) + 55))])).objects[0]
    grant = [g for g in w.conn.ledger.records if g.get("sourceMessageId") == msg["messageId"]][0]
    s = {k: v for k, v in MKT.items() if k not in ("batch", "conversationId")}
    s = w.prepare({**s, "contactRef": "ct_a", "consentRef": grant["consentId"]}, approval=True)
    assert w.send(s)["messageId"]


def test_review2_recheck2_a_stop_tries_every_holder_before_failing(w):
    reg = w.conn.registry
    reg.add_contact(T, "ct_a", "whatsapp", "+966500000071", "SA")
    reg.add_contact(T, "ct_b", "sms", "+966500000071", "SA")
    real = w.conn.ledger.append

    def refuse_a(rec, *a):
        if rec["contactRef"] == "ct_a" and rec["channel"] == "sms":
            raise Refused("consent_chain")
        return real(rec, *a)
    w.conn.ledger.append = refuse_a
    assert w.post_meta(w.wa_body([w.wa_text("STOP", mid="wamid.R3", sender="+966500000071")])).http == 500
    assert len([r for r in w.conn.ledger.records if r["contactRef"] == "ct_b" and r["state"] == "revoked"]) == 20


def test_review2_recheck3_a_delayed_opt_in_older_than_the_stop_lifts_nothing(w):
    reg = w.conn.registry
    reg.add_contact(T, "ct_b", "sms", "+966500000072", "SA")
    w.tick(minutes=10)
    stop = {"accountId": "SMSTEST0001", "events": [{"type": "message", "id": "sms.r4", "from": "+966500000072",
                                                    "text": "STOP"}]}
    assert w.post_sms(stop).http == 200                       # revoked at 12:10
    reg.add_contact(T, "ct_a", "whatsapp", "+966500000072", "SA")
    reg.allowlists[(T, "tal_demo")].add("ct_a")
    w.tick(minutes=1)
    late = w.wa_text("yes offers", mid="wamid.R4", sender="+966500000072", ts=str(int(NOW.timestamp()) + 60))
    msg = w.post_meta(w.wa_body([late])).objects[0]           # sent 12:01, arrives 12:11
    grant = [g for g in w.conn.ledger.records if g.get("sourceMessageId") == msg["messageId"]][0]
    s = {k: v for k, v in MKT.items() if k not in ("batch", "conversationId")}
    s = w.prepare({**s, "contactRef": "ct_a", "consentRef": grant["consentId"]}, approval=True)
    assert refused(w.send, s) == "MSG-006"
