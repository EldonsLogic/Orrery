import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from evstream import default_registry, validate_event
from evstream.registry import KINDS, SCHEMA_DIR
from ev_helpers import DATA, concrete_type, make, stamp

CONTRACT = Path(__file__).resolve().parents[4] / "contracts" / "events.md"
# Backticked tokens in contract section 3 that are not event types.
NOT_TYPES = {"<domain>.<past_tense_verb>"}
# Intentional exclusions: none. Platform events are included with kind "platform".
EXCLUDED: set = set()


def contract_types():
    text = CONTRACT.read_text(encoding="utf-8")
    sec = text.split("## 3. Event types", 1)[1].split("\n## 4.", 1)[0]
    toks = set(re.findall(r"`([<>a-z_]+\.[<>a-z_]+)`", sec))
    return toks - NOT_TYPES


def test_all_schema_files_are_valid_json_schemas():
    files = sorted(SCHEMA_DIR.glob("*.schema.json"))
    assert len(files) >= 6
    for f in files:
        doc = json.loads(f.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(doc)
        for name, sub in doc.get("$defs", {}).items():
            Draft202012Validator.check_schema(sub)


def test_registry_refs_resolve_and_kinds_known():
    reg = default_registry()
    for t in reg.entries():
        assert t.kind in KINDS
        Draft202012Validator.check_schema(reg.data_schema(t.data_schema))


def test_registry_covers_every_contract_type():
    found = contract_types()
    assert len(found) > 50, "contract parse failed"
    keys = set(default_registry().keys())
    missing = (found - EXCLUDED) - keys
    assert not missing, f"types in contracts/events.md missing from types.json: {sorted(missing)}"


def test_registry_has_no_invented_types():
    extra_ok = {"build.sandbox_ready", "build.simulation_completed", "build.cutover_started"}  # build-states.md
    keys = set(default_registry().keys())
    assert keys - contract_types() <= extra_ok


def test_every_registry_type_has_a_passing_sample():
    reg = default_registry()
    assert set(reg.keys()) == set(DATA), set(reg.keys()) ^ set(DATA)
    for key in reg.keys():
        ev = make(key)
        r = validate_event(stamp(ev, 1), reg)
        assert r.ok and not r.unknown_type, (key, r.as_dict())
        assert ev["schema_version"] == reg.lookup(concrete_type(key)).schema_version


def test_pattern_types_match_any_entity_but_not_reserved_domains():
    reg = default_registry()
    assert reg.lookup("purchase_order.transitioned").kind == "record"
    assert reg.lookup("auth.created") is None and reg.lookup("tenant.deleted") is None
    assert reg.lookup("nodot") is None and reg.lookup(5) is None and reg.lookup("a.b.c") is None


def test_scheduler_types_do_not_take_over_any_entity_domain():
    # The scheduler types are verbs inside the already reserved `agent` domain (PR #286 review):
    # no entity id that a Blueprint may declare resolves differently than before.
    reg = default_registry()
    for entity in ("schedule", "scheduler", "agent_schedule", "platform_scheduler"):
        for verb in ("created", "updated", "deleted", "submitted", "cancelled", "transitioned", "clock_gap"):
            info = reg.lookup(f"{entity}.{verb}")
            if verb in ("created", "updated", "deleted", "submitted", "cancelled", "transitioned"):
                assert info is not None and info.kind == "record" and info.data_class == "business", (entity, verb)
            else:
                assert info is None, (entity, verb)
    for name in ("agent.schedule_created", "agent.schedule_updated", "agent.schedule_disabled", "agent.schedule_suspended",
                 "agent.schedule_resumed", "agent.schedule_change_refused", "agent.spend_window_reset", "agent.notice_sent", "agent.scheduler_clock_fault",
                 "agent.scheduler_clock_gap", "agent.scheduler_clock_rebase"):
        info = reg.lookup(name)
        assert info is not None and info.pattern is None and info.data_class == "operational", name


@pytest.mark.parametrize("change", [{"staff_id": "s_1"}, {"reason": "asked by phone"}, {"audit_ref": "Sara asked for it"},
                                    {"window_after_s": 60}, {"audit_ref": None}])
def test_a_window_reset_names_our_record_and_nothing_about_us(change):
    ev = make("agent.spend_window_reset")
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {**ev["data"], **change}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("change", [{"text": "Your agent"}, {"cost": 5}, {"kind": "paused"}, {"recipients": []},
                                    {"recipients": ["u_1", "u_1"]}, {"drafts": -1}, {"drafts": None}])
def test_a_notice_to_people_holds_ids_and_codes_only(change):
    ev = make("agent.notice_sent")
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {**ev["data"], **change}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("ref,ok", [("aud_7", True), ("Sara asked for it", False), ("a" * 65, False), ("", False), (None, False)])
def test_a_reset_that_did_not_happen_names_our_record_in_the_same_form(ref, ok):
    ev = make("agent.schedule_change_refused")
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {**ev["data"], "owner_id": "u_1", "audit_ref": ref}
    assert validate_event(stamp(ev, 1)).ok is ok


@pytest.mark.parametrize("change,ok", [("agent.schedule_disabled", True), ("stopped by Sara", False), ("", False), (None, False)])
def test_a_refused_change_names_the_type_of_the_change_and_no_text(change, ok):
    ev = make("agent.schedule_change_refused")
    ev["data"] = {**ev["data"], "change": change}
    assert validate_event(stamp(ev, 1)).ok is ok


def test_chat_turn_forbids_content():
    ev = make("chat.turn_completed")
    ev["data"] = {**ev["data"], "content": "hello"}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("key,extra", [
    ("chat.message_received", {"session_id": "s1", "message_id": "m1", "run_id": "r1", "locale": "ar", "mixed": False,
                               "mode": "ask"}),
    ("chat.message_sent", {"session_id": "s1", "message_id": "m2", "in_reply_to": "m1", "run_id": "r1", "locale": "ar",
                           "outcome": "done"}),
])
def test_chat_message_accepts_the_fields_chat_service_emits(key, extra):
    # Sam round 2: ChatService emits text_sha256 and text_len, not hash and length
    ev = make(key)
    ev["data"] = {"text_sha256": "a" * 64, "text_len": 12, **extra}
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {"hash": "h", "length": 1}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("key", ["chat.message_received", "chat.message_sent"])
@pytest.mark.parametrize("bad", ["hello", "h1", "sha256:ab", "A" * 64, "a" * 63, "a" * 65, "g" * 64])
def test_chat_message_text_sha256_must_be_64_lowercase_hex(key, bad):
    ev = make(key)
    ev["data"] = {"text_sha256": bad, "text_len": 5}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("key", ["chat.message_received", "chat.message_sent"])
def test_chat_message_text_sha256_rejects_a_trailing_newline(key):
    # Sam finding: Python's `$` matches before a final newline, so the pattern alone let this through
    ev = make(key)
    ev["data"] = {"text_sha256": "a" * 64 + "\n", "text_len": 5}
    assert not validate_event(stamp(ev, 1)).ok


def test_memory_hash_schema_rejects_a_trailing_newline():
    # the sink's 64-character cap hides this at event level, so check the schema itself
    schema = json.loads((SCHEMA_DIR / "data.agent.schema.json").read_text())
    node = schema["$defs"]["memory_audit"]["properties"]["hash"]
    assert node.get("maxLength") == 64
    v = Draft202012Validator(node)
    assert v.is_valid(_HMAC) and not v.is_valid(_HMAC + "\n") and not v.is_valid("hmac-sha256:" + _HMAC)


@pytest.mark.parametrize("key", ["chat.message_received", "chat.message_sent"])
@pytest.mark.parametrize("extra", ["text", "body", "content", "message", "raw", "anything_else"])
def test_chat_message_data_is_closed(key, extra):
    ev = make(key)
    ev["data"] = {"text_sha256": "0f" * 32, "text_len": 5, extra: "x"}
    assert not validate_event(stamp(ev, 1)).ok


def test_support_access_needs_reason_and_expiry():
    ev = make("support.access_requested")
    del ev["data"]["expires_at"]
    r = validate_event(stamp(ev, 1))
    assert any(i.code == "EVS-DATA-001" for i in r.errors)


def test_envelope_additional_properties_only_on_data():
    env = json.loads((SCHEMA_DIR / "envelope.schema.json").read_text())
    assert env["additionalProperties"] is False
    assert "additionalProperties" not in env["properties"]["data"]
    for k in ("actor", "source", "subject", "trace"):
        assert env["properties"][k]["additionalProperties"] is False
    assert set(env["required"]) == {"event_id", "type", "schema_version", "occurred_at", "tenant_id", "sequence",
                                    "actor", "source", "correlation_id", "data", "data_class"}


@pytest.mark.parametrize("mutate,code", [
    (lambda e: e.pop("event_id"), "EVS-ENV-001"),
    (lambda e: e.update(event_id="not-a-ulid"), "EVS-ENV-001"),
    (lambda e: e.pop("tenant_id"), "EVS-ENV-001"),
    (lambda e: e.update(tenant_id="t a"), "EVS-ENV-001"),
    (lambda e: e.pop("actor"), "EVS-ENV-001"),
    (lambda e: e["actor"].update(kind="robot"), "EVS-ENV-001"),
    (lambda e: e["source"].pop("service"), "EVS-ENV-001"),
    (lambda e: e.update(sequence=0), "EVS-ENV-001"),
    (lambda e: e.update(sequence="5"), "EVS-ENV-001"),
    (lambda e: e.update(occurred_at="yesterday"), "EVS-ENV-001"),
    (lambda e: e.update(data_class="secret"), "EVS-ENV-001"),
    (lambda e: e.update(data=[]), "EVS-ENV-001"),
    (lambda e: e.update(extra_field=1), "EVS-ENV-001"),
    (lambda e: e.update(schema_version=0), "EVS-ENV-001"),
    (lambda e: e.update(correlation_id=""), "EVS-ENV-001"),
    (lambda e: e.update(subject=None), "EVS-SUBJ-001"),
    (lambda e: e.update(subject={"entity": "x"}), "EVS-ENV-001"),
    (lambda e: e.update(causation_id=e["event_id"]), "EVS-CAUSE-002"),
    (lambda e: e.update(tenant_id="platform"), "EVS-TENANT-002"),
])
def test_envelope_invalid_matrix(mutate, code):
    ev = stamp(make("<entity>.created"), 3)
    mutate(ev)
    r = validate_event(ev)
    assert not r.ok and code in {i.code for i in r.errors}, r.as_dict()


def test_valid_envelope_with_optional_fields_absent():
    ev = stamp(make("<entity>.created"), 3)
    for k in ("recorded_at", "causation_id", "trace"):
        ev.pop(k, None)
    assert validate_event(ev).ok


def test_non_events_never_raise():
    for bad in [None, 5, "x", [], {}, {"data": {"a": object()}}, {"data": 5}, b"x"]:
        r = validate_event(bad)
        assert not r.ok


def test_unknown_type_is_accepted_but_flagged():
    ev = stamp(make("<entity>.created"), 1)
    ev["type"] = "loyalty.points_expired"
    r = validate_event(ev)
    assert r.ok and r.unknown_type and r.warnings[0].code == "EVS-TYPE-001"


def test_unknown_type_with_extra_data_fields_ok_and_unknown_data_fields_ignored():
    ev = stamp(make("<entity>.created"), 1)
    ev["data"]["new_additive_field"] = 1
    assert validate_event(ev).ok


def test_older_schema_version_warns_not_fails():
    ev = stamp(make("meter.storage"), 1)
    ev["schema_version"] = 2
    r = validate_event(ev)
    assert r.ok and any(i.code == "EVS-TYPE-002" for i in r.warnings)


def test_trace_rules():
    ev = stamp(make("agent.run_started"), 1)
    ev["trace"] = None
    assert any(i.code == "EVS-TRACE-001" for i in validate_event(ev).errors)
    ev = stamp(make("<entity>.created"), 1)
    ev["actor"]["kind"] = "agent"
    assert any(i.code == "EVS-TRACE-001" for i in validate_event(ev).errors)
    ev = stamp(make("<entity>.created"), 1)
    ev["trace"] = {"model_id": "m", "prompt_version": "p", "tool": None, "audit_id": None}
    assert validate_event(ev).ok
    ev = stamp(make("meter.ai_usage"), 1)
    ev["trace"] = {"model_id": None}
    assert any(i.code == "EVS-TRACE-001" for i in validate_event(ev).errors)


def test_platform_scope():
    ev = make("component.published")
    assert ev["tenant_id"] == "platform"
    assert validate_event(stamp(ev, 1)).ok
    ev["tenant_id"] = "t_acme"
    assert any(i.code == "EVS-TENANT-002" for i in validate_event(stamp(ev, 1)).errors)


# Eldon line-by-line item 16: memory, rate-limit and component-request data are allowlists, shaped by the real emitters
_HMAC = "ab" * 32  # PLT-044: the service emits the bare keyed digest, within the 64-character cap
MEMORY_EMITTED = [  # services/operate/memory/service.py payloads, key for key
    ("memory.read", {"count": 2, "length": 40, "hash": _HMAC, "memory_ids": ["mem_mem_1", "mem_mem_2"]}),
    ("memory.read", {"count": 0, "length": 0, "hash": None, "memory_ids": []}),
    ("memory.listed", {"count": 3}),
    ("memory.confirmed", {"memory_id": "mem_1", "length": 12, "hash": _HMAC}),
    ("memory.confirmed", {"memory_id": "mem_1", "length": 12, "hash": None}),
    ("memory.deleted", {"memory_id": "mem_1", "count": 1}),
    ("memory.erased", {"count": 4}),
    ("memory.tenant_erased", {"count": 9}),
    ("memory.write_quarantined", {"memory_id": "mem_1", "kind": "preference", "length": 12, "hash": None,
                                  "author": "agent", "source_turn": "t_1", "expires_at": 1767225600.5}),
]


@pytest.mark.parametrize("key,data", MEMORY_EMITTED)
def test_memory_audit_accepts_what_the_memory_service_emits(key, data):
    ev = make(key)
    ev["data"] = data
    r = validate_event(stamp(ev, 1))
    assert r.ok, [i.code for i in r.errors]


@pytest.mark.parametrize("key,data", [
    ("memory.read", {"count": 1, "memory_text": "x"}), ("memory.read", {"count": 1, "note": "x"}),
    ("memory.confirmed", {"memory_id": "mem_1", "payload": "x"}), ("memory.listed", {"count": 1, "text": "x"}),
    ("memory.read", {"count": 1, "hash": "plain-sha"}), ("memory.read", {"memory_ids": ["a"] * 101}),
])
def test_memory_audit_data_is_closed(key, data):
    ev = make(key)
    ev["data"] = data
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("key,base", [
    ("chat.rate_limited", {"kind": "turn", "reason": "user_limit", "retry_after_s": 30}),
    ("component_request.created", {"request_id": "cr_1", "record_digest": "d1"}),
])
@pytest.mark.parametrize("extra", ["text", "content", "note", "payload"])
def test_rate_limited_and_component_request_data_are_closed(key, base, extra):
    ev = make(key)
    ev["data"] = base
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {**base, extra: "x"}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("mid", ["m" * 128, "123456789012", "AB12CDEFGHIJKLMNO"])
def test_chat_message_accepts_every_client_message_id_the_chat_service_allows(mid):
    # Eldon line-by-line item 17: chat ids are up to 128 chars and may be all digits; a personal class would refuse them
    for key, field in (("chat.message_received", "message_id"), ("chat.message_sent", "in_reply_to")):
        ev = make(key)
        ev["data"] = {"text_sha256": "a" * 64, "text_len": 5, field: mid}
        r = validate_event(stamp(ev, 1))
        assert r.ok, [i.code for i in r.errors]


def test_entity_created_accepts_amended_from_id():
    # Eldon line-by-line item 6: events.md documents data.amended_from_id on <entity>.created
    ev = make("<entity>.created")
    ev["data"] = {**ev.get("data", {}), "amended_from_id": "rec_01JDQ8Z5V2K3M4N5P6Q7R8S9TA"}
    r = validate_event(stamp(ev, 1))
    assert r.ok, [i.code for i in r.errors]


EMAIL_SCHEMA = Path(__file__).resolve().parents[4] / "contracts" / "connector-email.schema.json"


def test_email_types_registered_and_domain_reserved():
    """DSC-025: every email event type is registered; record patterns cannot claim the email domain."""
    reg = default_registry()
    declared = set(json.loads(EMAIL_SCHEMA.read_text(encoding="utf-8"))["x-event-types"])
    assert {k for k in reg.keys() if k.startswith("email.")} == declared
    for verb in ("created", "updated", "transitioned", "deleted"):
        assert reg.lookup(f"email.{verb}") is None
    assert reg.lookup("email.bounced").data_class == "personal"
    assert reg.lookup("email.bounced").requires_subject


@pytest.mark.parametrize("key,field,bad", [
    ("email.clicked", "url", "https://shop.example/offer"),
    ("email.bounced", "diagnostic", "550 user unknown"),
    ("email.send_requested", "subject_line", "Spring offer"),
    ("email.suppressed", "address", "someone@example.test"),
])
def test_email_events_refuse_content_and_addresses(key, field, bad):
    ev = make(key)
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {**ev["data"], field: bad}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("key,field,bad", [
    ("email.bounced", "dedup_key", "sha256:" + "a" * 64),
    ("email.suppressed", "address_hash", "hmac-sha256:" + "c" * 64),
    ("email.webhook_rejected", "error_code", "EML-005"),
    ("email.send_requested", "risk_class", "R1"),
])
def test_email_event_values_are_constrained(key, field, bad):
    ev = make(key)
    ev["data"] = {**ev["data"], field: bad}
    assert not validate_event(stamp(ev, 1)).ok


def test_email_hard_bounce_and_complaint_name_their_suppression():
    for key, field in (("email.bounced", "suppression_id"), ("email.complained", "consent_revocation_ref")):
        ev = make(key)
        ev["data"] = {k: v for k, v in ev["data"].items() if k != field}
        assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("code", ["EML-002", "EML-013"])
def test_email_webhook_rejected_is_only_a_failed_verification(code):
    """#409 Low 12: unknown endpoints and unknown types are not 'known endpoint, failed verification'."""
    ev = make("email.webhook_rejected")
    ev["data"] = {**ev["data"], "error_code": code}
    assert not validate_event(stamp(ev, 1)).ok


def test_email_suppression_lifted_names_who_lifted_it():
    ev = make("email.suppression_lifted")
    assert ev["data"]["lifted_by"].startswith("ct_")
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {k: v for k, v in ev["data"].items() if k != "lifted_by"}
    assert not validate_event(stamp(ev, 1)).ok
    ev = make("email.suppression_lifted")
    ev["data"] = {**ev["data"], "reason": "manual", "scope": "all", "lift_basis": "tenant_user", "lifted_by": "usr_1"}
    ev["data"].pop("lift_consent_ref")
    assert validate_event(stamp(ev, 1)).ok


def test_email_send_requested_pins_the_template_revision():
    """#409 High 1: the audit event names the exact template revision sent."""
    ev = make("email.send_requested")
    for field in ("template_version", "template_hash"):
        bad = {k: v for k, v in ev["data"].items() if k != field}
        assert not validate_event(stamp({**ev, "data": bad}, 1)).ok
    ev["data"] = {**ev["data"], "notice_type": "account_notice"}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("patch", [
    {"lift_consent_ref": None},
    {"lifted_by": "usr_1"},
    {"supersedes": None},
])
def test_email_contact_opt_in_lift_needs_consent_contact_and_target(patch):
    ev = make("email.suppression_lifted")
    data = {**ev["data"], **patch}
    ev["data"] = {k: v for k, v in data.items() if v is not None or k == "supersedes"}
    assert not validate_event(stamp(ev, 1)).ok


def test_email_tenant_or_reverified_lift_needs_a_user():
    ev = make("email.suppression_lifted")
    ev["data"] = {**ev["data"], "lift_basis": "tenant_user", "lifted_by": "ct_1"}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("patch", [{"approval_id": None}, {"origin": "agent_draft"}])
def test_email_marketing_send_needs_human_origin_and_approval(patch):
    ev = make("email.send_requested")
    ev["data"] = {**ev["data"], **patch}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("patch", [
    {"lift_basis": "address_reverified", "lifted_by": "usr_1"},
    {"contact_ref": None},
])
def test_email_unsubscribe_lift_basis_and_contact_are_fixed(patch):
    ev = make("email.suppression_lifted")
    ev["data"] = {**ev["data"], **patch}
    assert not validate_event(stamp(ev, 1)).ok


PAYMENTS_SCHEMA = Path(__file__).resolve().parents[4] / "contracts" / "connector-payments.schema.json"


def payment_types():
    doc = json.loads(PAYMENTS_SCHEMA.read_text(encoding="utf-8"))
    return set(doc["$defs"]["payment_event"]["properties"]["type"]["enum"])


def test_payment_types_registered_and_domain_reserved():
    """DSC-021: every payment_event type is registered; record patterns cannot claim the payment domain."""
    reg = default_registry()
    assert {k for k in reg.keys() if k.startswith("payment.")} == payment_types()
    for verb in ("created", "updated", "transitioned", "deleted"):
        assert reg.lookup(f"payment.{verb}") is None
    assert reg.lookup("payment.captured").data_class == "financial"
    assert reg.lookup("payment.captured").requires_subject


def test_payment_webhook_rejected_forbids_payment_fields():
    ev = make("payment.webhook_rejected")
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {**ev["data"], "payment_id": "pay_1"}
    assert not validate_event(stamp(ev, 1)).ok


def test_payment_gateway_ref_optional_only_before_the_gateway_knows_it():
    ev = make("payment.checkout_created")
    ev["data"] = {k: v for k, v in ev["data"].items() if k != "gateway_payment_ref"}
    assert validate_event(stamp(ev, 1)).ok
    ev = make("payment.captured")
    ev["data"] = {k: v for k, v in ev["data"].items() if k != "gateway_payment_ref"}
    assert not validate_event(stamp(ev, 1)).ok


def test_payment_refund_events_are_keyed_by_gateway_refund_ref():
    ev = make("payment.refunded")
    ev["data"] = {k: v for k, v in ev["data"].items() if k != "gateway_refund_ref"}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("key,field,bad", [
    ("payment.failed", "failure_code", "PAY-AMT-002"),
    ("payment.webhook_rejected", "error_code", "PAY-RECON-001"),
    ("payment.reconciliation_mismatch", "error_code", "PAY-HOOK-001"),
])
def test_payment_error_codes_are_tied_to_their_event_type(key, field, bad):
    ev = make(key)
    ev["data"] = {**ev["data"], field: bad}
    assert not validate_event(stamp(ev, 1)).ok


MESSAGING_TYPES = {"message.received", "message.send_requested", "message.status_changed", "message.withdrawn",
                   "consent.recorded", "consent.revoked"}


def test_messaging_types_registered_and_domains_reserved():
    """DSC-022: every messaging type in contracts/events.md is registered; record patterns cannot claim the domains."""
    reg = default_registry()
    assert {k for k in reg.keys() if k.split(".")[0] in ("message", "consent")} == MESSAGING_TYPES
    assert MESSAGING_TYPES | {"meter.message_sent"} <= contract_types()
    for verb in ("created", "updated", "transitioned", "deleted"):
        assert reg.lookup(f"message.{verb}") is None and reg.lookup(f"consent.{verb}") is None
    for key in MESSAGING_TYPES:
        assert reg.lookup(key).data_class == "personal"
    assert reg.lookup("meter.message_sent").kind == "meter"


@pytest.mark.parametrize("key,field", [("message.received", "text"), ("message.send_requested", "text"),
                                       ("message.withdrawn", "text"), ("message.withdrawn", "content_hash"),
                                       ("message.send_requested", "params"), ("consent.recorded", "phone")])
def test_message_events_carry_no_body_or_number(key, field):
    ev = make(key)
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {**ev["data"], field: "x"}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("field", ["message_id", "provider_message_id", "dedup_key"])
def test_message_withdrawn_names_our_record_and_the_providers_message(field):
    """#1006 review, M1: a consumer finds its copy by either id, and a repeat by the dedup key."""
    ev = make("message.withdrawn")
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {k: v for k, v in ev["data"].items() if k != field}
    assert not validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("key", sorted(payment_types()))
def test_payment_event_data_is_closed(key):
    """#393 round 2 Low 4: no payer name or other extra field on the bus."""
    ev = make(key)
    assert validate_event(stamp(ev, 1)).ok
    ev["data"] = {**ev["data"], "payer_name": "Synthetic Payer"}
    assert not validate_event(stamp(ev, 1)).ok
    if "amount" in ev["data"]:
        ev = make(key)
        ev["data"] = {**ev["data"], "amount": {**ev["data"]["amount"], "note": "x"}}
        assert not validate_event(stamp(ev, 1)).ok


def test_payment_expired_needs_no_gateway_ref():
    """#393 round 2 Low 8: a session nobody tried to pay has no gateway ref."""
    ev = make("payment.expired")
    ev["data"] = {k: v for k, v in ev["data"].items() if k != "gateway_payment_ref"}
    assert validate_event(stamp(ev, 1)).ok


@pytest.mark.parametrize("key", ["consent.recorded", "consent.revoked"])
def test_consent_events_accept_instagram(key):
    """#394 review at 28f898fb, Medium 5: the Q-725 cross-channel STOP appends an Instagram marketing revoke. Since
    messaging contract 0.3.0 (ADR-0149) Instagram carries messages too."""
    ev = make(key)
    ev["data"] = {**ev["data"], "channel": "instagram", "purpose": "marketing"}
    assert validate_event(stamp(ev, 1)).ok
    for other in ("message.received", "message.send_requested", "message.status_changed", "meter.message_sent"):
        ev = make(other)
        ev["data"] = {**ev["data"], "channel": "instagram"}
        assert validate_event(stamp(ev, 1)).ok


def test_payment_data_shared_fields_do_not_drift():
    """#393 line-by-line item 29: the registry builds each validator from its own $defs node, so an internal $ref
    would not resolve and the shared fields are copied; every copy must equal the checkout_event one."""
    path = Path(SCHEMA_DIR) / "data.payment.schema.json"
    defs = json.loads(path.read_text(encoding="utf-8"))["$defs"]
    base = defs["checkout_event"]["properties"]
    for name, node in defs.items():
        for field, spec in node["properties"].items():
            if field in base:
                assert spec == base[field], (name, field)


def test_message_received_flags_match_the_contract():
    """#394 line-by-line item 25: every inbound flag, opt_in_keyword included, can reach message.received."""
    root = Path(__file__).resolve().parents[4]
    contract = json.loads((root / "contracts/connector-messaging.schema.json").read_text(encoding="utf-8"))
    inbound = contract["$defs"]["inboundMessage"]["properties"]["content"]["properties"]["flags"]["items"]["enum"]
    events = json.loads((Path(SCHEMA_DIR) / "data.message.schema.json").read_text(encoding="utf-8"))
    assert sorted(events["$defs"]["received"]["properties"]["flags"]["items"]["enum"]) == sorted(inbound)
    ev = make("message.received")
    ev["data"] = {**ev["data"], "flags": ["opt_in_keyword"]}
    assert validate_event(stamp(ev, 1)).ok


def test_payment_link_ids_are_seshna_record_ids():
    """#393 round 4 Low 3: the bus refuses an engine document name as a link id; a ULID passes."""
    ev = make("payment.captured")
    assert validate_event(stamp(ev, 1)).ok
    for bad in ("SINV-00042", "pay_1"):
        ev = make("payment.captured")
        ev["data"] = {**ev["data"], "links": [{"entity": "sales_invoice", "id": bad}]}
        assert not validate_event(stamp(ev, 1)).ok, bad


def test_payment_link_id_uuid_is_lowercase():
    ev = make("payment.captured")
    ev["data"] = {**ev["data"], "links": [{"entity": "sales_invoice", "id": "0190F3A2-7C1B-7D4E-8A2B-3C4D5E6F7A8B"}]}
    assert not validate_event(stamp(ev, 1)).ok
    ev["data"]["links"] = [{"entity": "sales_invoice", "id": "0190f3a2-7c1b-7d4e-8a2b-3c4d5e6f7a8b"}]
    assert validate_event(stamp(ev, 1)).ok


# --- country_pack.pin_changed (CMP-047, ADR-0166) -----------------------------------------------------------------------

PIN = DATA["country_pack.pin_changed"]
SIGNED = ("content_digest", "publish_id", "index_seq", "kid", "urgent", "follow_up_open")
OF_A_ROLLBACK = ("approval_ref", "emergency")


def pin_event(drop=(), **change):
    ev = make("country_pack.pin_changed")
    ev["data"] = {k: v for k, v in {**PIN, **change}.items() if k not in drop}
    return validate_event(stamp(ev, 1)).ok


def draft(**change):
    return {"source": "repo", "change_kind": "upgrade", "drop": SIGNED + OF_A_ROLLBACK, **change}


@pytest.mark.parametrize("ok", [
    {"emergency": False}, {"urgent": False, "follow_up_open": False}, {"follow_up_open": False},
    {"change_kind": "upgrade", "drop": OF_A_ROLLBACK}, {"change_kind": "republish", "drop": OF_A_ROLLBACK},
    {"change_kind": "initial", "drop": OF_A_ROLLBACK}, {"change_kind": "initial", "from_version": None, "drop": OF_A_ROLLBACK},
    draft(), draft(change_kind="initial", from_version=None), draft(change_kind="removed", to_version=None)])
def test_pin_changed_accepts_every_change_of_a_pin(ok):
    assert pin_event(**ok)


@pytest.mark.parametrize("bad", [
    *({"drop": (k,)} for k in PIN), {"changed_by": "staff:a"}, {"reason_ref": "reason:1"}, {"step_up_ref": "stepup:1"},
    {"country": "XX"}, {"pack_id": "SA"}, {"to_version": "1.0"}, {"from_version": "0.3.0\n"}, {"to_version": None},
    {"from_version": None}, {"source": "cache"}, {"change_kind": "emergency"}, {"pin_seq": 0}, {"pin_seq": True},
    {"site_class": "live"}, {"content_digest": "a" * 64}, {"publish_id": "x"}, {"index_seq": 0}, {"kid": ""}, {"kid": "a b"}, {"kid": "kid-sa-1\n"}, {"urgent": None},
    {"urgent": False}, {"follow_up_open": "yes"}, {"approval_ref": "a person@example.test"}, {"emergency": None},
    {"change_kind": "upgrade"}, {"change_kind": "upgrade", "drop": ("emergency",)},
    {"change_kind": "upgrade", "from_version": None, "drop": OF_A_ROLLBACK},
    {"change_kind": "removed", "to_version": None, "drop": OF_A_ROLLBACK}, draft(change_kind="removed"),
    draft(change_kind="removed", from_version=None, to_version=None), draft(change_kind="republish"),
    draft(change_kind="rollback", drop=SIGNED), draft(from_version=None), draft(to_version=None),
    *(draft(drop=tuple(x for x in SIGNED if x != k) + OF_A_ROLLBACK) for k in SIGNED)], ids=str)
def test_pin_changed_refuses_anything_else(bad):
    """Closed data: no staff id, reason or sign-in; the signed fields only for a signed pin; the mark `urgent` never
    without an answer, and never `false` beside an open follow-up."""
    assert not pin_event(**bad)


def test_pin_changed_takes_no_entity_name():
    """`country_pack` stays free as an entity name: only the one exact type is new (as with 0.2.0, PR #286)."""
    assert default_registry().lookup("country_pack.created").pattern == "<entity>.created"
