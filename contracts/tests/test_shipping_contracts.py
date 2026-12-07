"""Conformance tests for the shipping connector contract (DSC-028, contracts/shipping-connector.md, ADR-0090).

Valid fixtures in connectors/shipping/fixtures/ must pass. Every fixture in fixtures/invalid/ must fail for its stated
reason: EXPECTED pairs each file with the JSON Schema keyword and the property that must appear in a failing error's
path or message (checked against the object's own $defs subschema, so an unrelated failure cannot keep it green) and,
where the runtime refuses it with a catalog code, that code. Also checks that the Markdown and JSON agree, that no
fixture carries a secret or a clear-text address, and that money is integer minor units only.
Run: python3 -m pytest contracts/tests -q
"""
import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

C = Path(__file__).resolve().parent.parent
ROOT = C.parent
FIX = ROOT / "connectors" / "shipping" / "fixtures"
SCHEMA = json.loads((C / "shipping-connector.schema.json").read_text(encoding="utf-8"))
DOC = (C / "shipping-connector.md").read_text(encoding="utf-8")
V = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
VALID = sorted(FIX.glob("shipping-*.json"))
INVALID = sorted((FIX / "invalid").glob("shipping-*.json"))
DEFS = {"capability": "capability", "connect_request": "connectRequest", "shipment_request": "shipmentRequest",
        "shipment": "shipment", "tracking_event": "trackingEvent", "cod_remittance": "codRemittance"}

# file stem (after shipping-) -> (keyword, property in the error path or message, runtime code or None)
EXPECTED = {
    "capability-live-unverified": ("const", "sandboxVerified", "SHP-010"),
    "capability-dedup-in-memory": ("const", "dedupStore", None),
    "capability-qatar": ("enum", "country", "SHP-011"),
    "capability-unknown-courier": ("enum", "connectorId", "SHP-011"),
    "connect-not-r4": ("const", "riskClass", None),
    "connect-secret-in-request": ("additionalProperties", "apiKey", None),
    "create-no-idempotency-key": ("required", "idempotencyKey", "SHP-002"),
    "create-address-in-clear": ("additionalProperties", "address", None),
    "create-cod-float": ("type", "amountMinor", None),
    "create-cod-wrong-currency": ("const", "currency", "SHP-005"),
    "create-cod-risk-r2": ("const", "riskClass", None),
    "create-by-agent-unconfirmed": ("required", "confirmationId", None),
    "shipment-label-not-pdf": ("const", "format", None),
    "event-trusted": ("const", "trust", None),
    "event-unverified-webhook": ("const", "sourceVerified", "SHP-001"),
    "event-unknown-status": ("enum", "status", "SHP-003"),
    "event-free-text": ("additionalProperties", "note", None),
    "event-no-dedup-key": ("required", "dedupKey", "SHP-004"),
    "remittance-posts-ledger": ("const", "ledgerEffect", None),
    "remittance-trusted": ("const", "trust", None),
    "remittance-no-dedup-key": ("required", "dedupKey", "SHP-007"),
    "connect-agent-requester": ("pattern", "requestedBy", None),
    "cancel-no-shipment-id": ("required", "shipmentId", "SHP-013"),
    "create-cod-zero": ("minimum", "amountMinor", "SHP-005"),
    "remittance-no-content-hash": ("required", "contentHash", "SHP-007"),
    "connect-duplicate-slot": ("maxContains", "stagedSecrets", None),
    "create-cod-by-rule": ("enum", "origin", None),
    "create-human-as-rule": ("pattern", "requestedBy", None),
    "create-prepaid-r3": ("const", "riskClass", None),
    "event-webhook-no-event-id": ("required", "providerEventId", None),
    "connect-no-api-key": ("contains", "stagedSecrets", None),
    "event-transition-from-terminal": ("const", "stateEffect", None),
    "event-transition-backward": ("enum", "status", None),
    "remittance-duplicate-cod-line": ("uniqueItems", "lines", "SHP-006"),
    "cancel-past-created-by-rule": ("enum", "origin", "SHP-013"),
    "event-webhook-final-applied": ("const", "stateEffect", "SHP-008"),
    "event-webhook-returning-applied": ("const", "stateEffect", "SHP-008"),
    "event-webhook-exception-applied": ("const", "stateEffect", "SHP-008"),
    "connect-sandbox-verified-in-request": ("additionalProperties", "sandboxVerified", "SHP-010"),
    "remittance-webhook-source": ("const", "source", None),
    "remittance-matched-without-run": ("const", "reconciliation", None),
    "event-poll-with-provider-event-id": ("not", "providerEventId", None),
    "shipment-label-available-without-label": ("required", "label", None),
}


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def stem(p):
    return p.stem.removeprefix("shipping-")


def leaves(errors):
    for e in errors:
        yield e
        yield from leaves(e.context or [])


def walk(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path + (k,), v
            yield from walk(v, path + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, path + (i,))


def test_fixture_sets_exist():
    assert len(VALID) >= 8, "need valid fixtures for every object kind"
    assert {load(p)["kind"] for p in VALID} == set(DEFS), "every kind needs at least one valid fixture"
    assert {stem(p) for p in INVALID} == set(EXPECTED), "invalid fixtures and EXPECTED must match one to one"


@pytest.mark.parametrize("p", VALID, ids=lambda p: p.name)
def test_valid_fixture_passes(p):
    errs = [e.message for e in V.iter_errors(load(p))]
    assert not errs, errs


@pytest.mark.parametrize("p", INVALID, ids=lambda p: p.name)
def test_invalid_fixture_fails_for_its_reason(p):
    obj = load(p)
    keyword, prop, code = EXPECTED[stem(p)]
    assert list(V.iter_errors(obj)), f"{p.name} should fail the schema"
    sub = dict(SCHEMA["$defs"][DEFS[obj["kind"]]])
    sub["$defs"] = SCHEMA["$defs"]
    found = [e for e in leaves(Draft202012Validator(sub).iter_errors(obj))
             if e.validator == keyword and (prop in [str(x) for x in e.absolute_path] or prop in e.message)]
    assert found, f"{p.name}: no '{keyword}' error naming '{prop}'"
    if code:
        assert f"| `{code}` |" in DOC, f"{code} has no catalog row in shipping-connector.md"
        assert code in " ".join(SCHEMA["x-validator-rules"]) or code in DOC.split("## 8. Catalog")[0], f"{code} names no rule"


def self_approved(obj):
    """Runtime-only rule (SHP-012): the schema cannot compare two fields, so a validator helper does."""
    return obj.get("kind") == "connect_request" and obj.get("requestedBy") == obj.get("approvedBy")


def test_self_approval_is_flagged_by_helper():
    ok = load(FIX / "shipping-connect-bosta.json")
    assert not self_approved(ok)
    assert self_approved({**ok, "approvedBy": ok["requestedBy"]})
    assert not list(V.iter_errors({**ok, "approvedBy": ok["requestedBy"]})), "schema alone cannot catch it"


def test_cancel_forbids_create_fields():
    c = load(FIX / "shipping-cancel.json")
    assert not list(V.iter_errors(c))
    for extra in ({"cod": None}, {"parcel": {"pieces": 1, "weightGrams": 1}}, {"consigneeRef": "ctc_1"}, {"deliveryAddressRef": "adr_1"}):
        assert list(V.iter_errors({**c, **extra})), extra
    assert list(V.iter_errors({**c, "riskClass": "R3"}))


def test_markdown_and_schema_agree():
    assert SCHEMA["version"] in DOC and SCHEMA["$id"] in DOC
    for kind in DEFS:
        assert f"`{kind}`" in DOC, f"object {kind} not described in the Markdown"
    rule_codes = set(re.findall(r"SHP-\d{3}", " ".join(SCHEMA["x-validator-rules"])))
    doc_codes = set(re.findall(r"SHP-\d{3}", DOC))
    assert rule_codes <= doc_codes, f"codes in rules but not in the doc: {rule_codes - doc_codes}"
    for status in SCHEMA["$defs"]["status"]["enum"]:
        assert f"`{status}`" in DOC, f"tracking status {status} not described"
    for t in SCHEMA["x-event-types"]:
        assert f"`{t}`" in DOC


SECRETISH = re.compile(r"(?i)(api[_-]?key|secret|token|password|authorization)(ref)?$")


@pytest.mark.parametrize("p", VALID, ids=lambda p: p.name)
def test_no_secret_address_or_float_money(p):
    for path, v in walk(load(p)):
        key = str(path[-1])
        if SECRETISH.search(key):
            assert isinstance(v, str) and v.startswith("secret://tenant/"), f"{p.name}: {key} must be a secret ref"
        assert key not in ("address", "phone", "name", "street"), f"{p.name}: personal data in clear at {path}"
        if key.endswith("Minor"):
            assert isinstance(v, int) and not isinstance(v, bool), f"{p.name}: {key} must be integer minor units"
        assert not isinstance(v, float), f"{p.name}: float at {path}"


def test_couriers_are_marked_unverified():
    for courier in ("Bosta", "Aramex"):
        line = next((ln for ln in DOC.splitlines() if courier in ln and "UNVERIFIED" in ln), None)
        assert line, f"{courier} must be marked UNVERIFIED in the contract until sandbox access"


TERMINAL = ("delivered", "returned", "cancelled")


def transition_table():
    """The allowed-transition table in section 5 of the Markdown: {from: set(next)}."""
    table = {}
    for ln in DOC.split("**Allowed transitions.**")[1].split("## 6.")[0].splitlines():
        m = re.match(r"^\| `(\w+)` \| (.+) \|$", ln)
        if m:
            table[m.group(1)] = set(re.findall(r"`(\w+)`", m.group(2)))
    return table


def test_transition_table_matches_schema():
    event = load(FIX / "shipping-event-poll-out-for-delivery.json")
    statuses = SCHEMA["$defs"]["status"]["enum"]
    table = transition_table()
    assert set(table) == set(statuses), "every status needs a row in the transition table"
    for t in TERMINAL:
        assert table[t] == set(), f"{t} must be terminal"
    for prior in statuses:
        for nxt in statuses:
            obj = {**event, "priorStatus": prior, "status": nxt, "stateEffect": "applied"}
            ok = not list(V.iter_errors(obj))
            assert ok == (nxt in table[prior]), f"{prior} -> {nxt}: schema {'accepts' if ok else 'refuses'}, table disagrees"
            assert not list(V.iter_errors({**obj, "stateEffect": "audit_only"})), "audit_only events are always storable"


def test_verification_matches_source():
    poll = load(FIX / "shipping-event-poll-out-for-delivery.json")
    hook = load(FIX / "shipping-event-webhook-delivered.json")
    assert list(V.iter_errors({**poll, "verification": "shared_secret"}))
    assert list(V.iter_errors({**hook, "verification": "authenticated_poll"}))
    for obj in (poll, hook):
        assert "signatureVerified" not in obj
        assert list(V.iter_errors({k: v for k, v in obj.items() if k != "trackingNumber"})), "trackingNumber is required"


def test_cancel_past_created_needs_a_human():
    c = load(FIX / "shipping-cancel.json")
    rule = {**c, "origin": "approved_rule", "requestedBy": "rul_auto_cancel"}
    assert not list(V.iter_errors(rule)), "a rule may cancel while the shipment is created"
    assert list(V.iter_errors({**rule, "shipmentStatus": "in_transit"}))
    assert not list(V.iter_errors({**c, "shipmentStatus": "in_transit"})), "a human may cancel past created"
    assert list(V.iter_errors({k: v for k, v in c.items() if k != "shipmentStatus"})), "cancel needs shipmentStatus"


def duplicate_cod_lines(remittances):
    """Runtime rule (SHP-006): one COD line per shipmentId across remittances; the schema only refuses identical lines."""
    seen, dup = set(), []
    for r in remittances:
        for ln in r["lines"]:
            if ln["shipmentId"] in seen:
                dup.append(ln["shipmentId"])
            seen.add(ln["shipmentId"])
    return dup


def test_duplicate_cod_line_is_flagged_by_helper():
    r = load(FIX / "shipping-remittance-pending.json")
    other = {**r["lines"][0], "collected": {"amountMinor": 1, "currency": "EGP"}}
    second = {**r, "lines": [other]}
    assert not list(V.iter_errors(second)), "schema alone cannot compare shipmentId across lines"
    assert duplicate_cod_lines([r, second]) == [r["lines"][0]["shipmentId"]]
    assert duplicate_cod_lines([r]) == []
    assert "| `SHP-009` | Reserved. |" in DOC


def test_platform_set_and_tenant_scoped_rules_present():
    rules = " ".join(SCHEMA["x-validator-rules"])
    assert "sandboxVerified and environment are set by platform code" in rules and "never accepted from a request" in rules
    assert "unique per tenant and connection" in rules and "unique per tenant and connection" in DOC
    assert "second line for the same shipmentId" in rules
    assert "can only be cancelled by a human" in rules


def test_exception_and_returning_have_a_way_out_by_an_authenticated_poll():
    poll = load(FIX / "shipping-event-poll-out-for-delivery.json")
    for prior, nxt in (("exception", "delivered"), ("returning", "out_for_delivery"), ("returning", "delivered")):
        obj = {**poll, "priorStatus": prior, "status": nxt, "stateEffect": "applied"}
        assert not list(V.iter_errors(obj)), f"{prior} -> {nxt} must be reachable"
    hook = load(FIX / "shipping-event-webhook-delivered.json")
    for st in ("returning", "exception"):  # a static secret cannot narrow the next steps (SHP-008)
        assert list(V.iter_errors({**hook, "status": st, "priorStatus": "in_transit", "stateEffect": "applied"}))


# -- Eldon's line-by-line review on #510, round 2 (each written as a failing test first) ---------------------------
def canonical_hash(obj, drop):
    import hashlib
    body = {k: v for k, v in obj.items() if k not in drop}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


PAYLOAD_DROP = ("payloadHash", "confirmationId", "requestedBy", "shipmentStatus")
CONTENT_DROP = ("dedupKey", "matchingRunRef", "reconciliation", "contentHash")


def test_a_webhook_cannot_move_a_shipment_out_of_a_state_an_authenticated_lookup_set():
    hook = load(FIX / "shipping-event-webhook-delivered.json")
    statuses = SCHEMA["$defs"]["status"]["enum"]
    applied = set()
    for prior in statuses:
        for nxt in statuses:
            if not list(V.iter_errors({**hook, "priorStatus": prior, "status": nxt, "stateEffect": "applied"})):
                applied.add((prior, nxt))
    # #510 N1 closed in 0.2.0: a shared-secret webhook applies no transition at all, forward ones included
    assert applied == set(), sorted(applied)


def test_payload_hash_excludes_the_platform_set_shipment_status():
    assert "requestedBy and shipmentStatus" in SCHEMA["x-validator-rules"][4]
    cancels = [FIX / "shipping-cancel.json"] + sorted((FIX / "invalid").glob("shipping-cancel-*.json"))
    for p in cancels + [FIX / "shipping-create-cod.json", FIX / "shipping-create-prepaid-agent-draft.json"]:
        obj = load(p)
        assert obj["payloadHash"] == canonical_hash(obj, PAYLOAD_DROP), p.name
    c = load(FIX / "shipping-cancel.json")
    assert canonical_hash({**c, "shipmentStatus": "cancelled"}, PAYLOAD_DROP) == c["payloadHash"]   # a retry replays
    rules = " ".join(SCHEMA["x-validator-rules"])
    assert "answered from the stored result before schema or SHP-013 checks" in rules       # replay precedes the
    assert "answered from the stored result before schema or `SHP-013` checks" in DOC       # terminal-cancel refusal


def test_remittance_content_hashes_match_the_canonical_rule():
    for p in [FIX / "shipping-remittance-pending.json", FIX / "invalid" / "shipping-remittance-duplicate-cod-line.json"]:
        obj = load(p)
        assert obj["contentHash"] == canonical_hash(obj, CONTENT_DROP), p.name


def test_a_matched_remittance_keeps_its_content_hash():
    """#510 line-by-line round 4, item 2: marking a remittance matched never changes contentHash (no false SHP-007)."""
    pending = load(FIX / "shipping-remittance-pending.json")
    for result in ("matched", "mismatch"):
        done = {**pending, "matchingRunRef": "mrun_abc12345", "reconciliation": result}
        assert not list(V.iter_errors(done)), result
        assert canonical_hash(done, CONTENT_DROP) == pending["contentHash"], result
    assert "without dedupKey, matchingRunRef, reconciliation and contentHash" in " ".join(SCHEMA["x-validator-rules"])
    assert "resolves to a stored matching run for the same `tenantId`, `connectionRef` and `dedupKey` (`SHP-012`)" in DOC


def test_webhook_triggered_lookups_are_bounded():
    """#510 line-by-line round 4, item 1: a flood of forged webhooks cannot multiply lookups or starve polling."""
    rules = " ".join(SCHEMA["x-validator-rules"])
    pending = "is pending from when it is queued until its result is stored, or it fails or times out"
    one_more = "marks the shipment, and exactly one more lookup runs after the pending one ends (at most one pending and one queued per shipment)"
    for text in (DOC, rules, ADR):
        assert pending in text
        assert one_more in text
        assert "lookup the budget cannot serve waits, it is not dropped" in text
    assert "it never stays pending without end" in DOC and "it never stays pending without end" in rules
    assert "never on the budget for create, cancel and scheduled polling" in DOC
    poll = "connection also runs the scheduled poll, and that poll picks up any change a suppressed trigger missed"
    assert poll in DOC and poll in rules
    assert "marks the shipment for exactly one more lookup after it ends" in DOC


def test_a_push_connection_must_also_poll():
    """#510 fix-check M1: a push_shared_secret connection without pollIntervalMinutes is refused."""
    cap = load(FIX / "shipping-capability-bosta-sandbox.json")
    assert cap["webhook"]["mode"] == "push_shared_secret" and not list(V.iter_errors(cap))
    hook = {k: v for k, v in cap["webhook"].items() if k != "pollIntervalMinutes"}
    errs = list(V.iter_errors({**cap, "webhook": hook}))
    assert any(e.validator == "required" and "pollIntervalMinutes" in e.message for e in leaves(errs))


def test_a_terminal_shipment_cannot_be_cancelled():
    c = load(FIX / "shipping-cancel.json")
    for st in TERMINAL:
        assert list(V.iter_errors({**c, "shipmentStatus": st})), st


def test_n1_every_shared_secret_webhook_is_a_lookup_trigger_only():
    # partner condition (#510 N1, was SEC-041): closed in 0.2.0, a shared-secret webhook never applies a state change
    ev = load(FIX / "shipping-event-webhook-delivered.json")
    assert not list(V.iter_errors(ev))
    forward = {"created": "picked_up", "picked_up": "in_transit", "in_transit": "out_for_delivery", "out_for_delivery": "delivered"}
    for prior, status in forward.items():
        audit = {**ev, "priorStatus": prior, "status": status, "stateEffect": "audit_only"}
        assert not list(V.iter_errors(audit)), (prior, status)
        assert list(V.iter_errors({**audit, "stateEffect": "applied"})), (prior, status)
        # the same move by an authenticated poll may apply
        poll = {k: v for k, v in audit.items() if k != "providerEventId"}
        assert not list(V.iter_errors({**poll, "source": "poll", "verification": "authenticated_poll", "stateEffect": "applied"})), (prior, status)
    assert "every webhook tracking_event is a lookup trigger only" in RULES
    assert "every `shared_secret` webhook event is a lookup trigger only" in DOC
    assert "lookup trigger only" in ADR and "N1" in ADR
    assert "SEC-041" not in ADR and "Residual risk for 0.2.0" not in DOC


# -- Sam's review rounds 3 and 4 on #510, contract 0.2.0 (each written as a failing test first) -------------------
def keyed_hash(*parts):
    import hashlib
    raw = json.dumps(list(parts), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


CONNECTOR_OF = {"con_bosta1": "shipping.bosta", "con_aramex1": "shipping.aramex"}
RULES = " ".join(SCHEMA["x-validator-rules"])
ADR = (ROOT / "docs" / "decisions" / "ADR-0090-shipping-connector.md").read_text(encoding="utf-8")


def test_version_is_0_2_0_with_a_version_line_and_changelog():
    assert SCHEMA["version"] == "0.2.0" and SCHEMA["$id"].endswith(":0.2.0")
    assert "Version: 0.2.0" in DOC and "## Changelog" in DOC and "- 0.2.0 (DSC-028" in DOC


def test_authenticated_poll_may_record_delivered_after_delivery_failed_a_webhook_may_not():
    poll = load(FIX / "shipping-event-poll-out-for-delivery.json")
    obj = {**poll, "priorStatus": "delivery_failed", "status": "delivered", "stateEffect": "applied"}
    assert not list(V.iter_errors(obj))
    hook = load(FIX / "shipping-event-webhook-delivered.json")
    assert list(V.iter_errors({**hook, "priorStatus": "delivery_failed", "status": "delivered", "stateEffect": "applied"}))
    assert "delivered" in transition_table()["delivery_failed"]


def test_dedup_keys_are_scoped_to_tenant_and_connector_instance():
    for p in VALID + INVALID:
        o = load(p)
        c = CONNECTOR_OF.get(o.get("connectionRef"))
        if o["kind"] == "tracking_event" and "dedupKey" in o:
            if o["source"] == "webhook" and "providerEventId" in o:
                want = keyed_hash(o["tenantId"], c, o["connectionRef"], o["providerEventId"])
            elif o["source"] == "poll":
                want = keyed_hash(o["tenantId"], c, o["connectionRef"], o["trackingNumber"], o["providerStatusCode"], o["providerOccurredAt"])
            else:
                continue
            assert o["dedupKey"] == want, p.name
        if o["kind"] == "cod_remittance" and "dedupKey" in o:
            assert o["dedupKey"] == keyed_hash(o["tenantId"], c, o["connectionRef"], o["providerRemittanceId"]), p.name
    assert "tenantId, connectorId, connectionRef" in RULES and "set by the platform from the connection binding" in RULES
    assert "(tenantId, connectionRef) names exactly one connector instance" in RULES and "never scoped by provider alone" in RULES


def test_remittance_has_authenticated_provenance_and_a_platform_set_pending():
    r = load(FIX / "shipping-remittance-pending.json")
    assert r["source"] == "authenticated_fetch" and not list(V.iter_errors(r))
    assert list(V.iter_errors({**r, "source": "webhook"}))
    assert list(V.iter_errors({k: v for k, v in r.items() if k != "source"}))
    assert "a webhook never delivers a remittance" in RULES and "initial reconciliation is pending, set by platform code" in RULES


def test_requester_origin_and_risk_are_platform_derived_and_approvals_are_single_use():
    for needle in ("requestedBy is set by platform code from the authenticated session user",
                   "origin and riskClass are derived by platform code from the action-policy table",
                   "approvedBy must hold the tenant role the action policy names for R4 and must not be the requester",
                   "single use", "expires", "a change of the shipment's status since the confirmation needs a fresh confirmation"):
        assert needle in RULES, needle
    for code in ("SHP-014", "SHP-015"):
        assert f"| `{code}` |" in DOC and code in RULES, code


def test_replay_rule_names_the_stored_timestamp_and_limits_its_claim():
    assert "recomputed by platform code from the request as received, never the claimed payloadHash" in RULES
    assert "older than the last applied event's providerOccurredAt" in RULES
    assert "copies that keep the original timestamp and `dedupKey`" in DOC


def test_rotation_disconnect_and_keyed_fingerprint():
    ok = load(FIX / "shipping-connect-bosta.json")
    assert all(s["fingerprint"].startswith("hmac-sha256:") for s in ok["stagedSecrets"])
    bad = json.loads(json.dumps(ok))
    bad["stagedSecrets"][0]["fingerprint"] = "sha256:" + "0" * 64
    assert list(V.iter_errors(bad))
    assert "rotation" in RULES.lower() and "disconnect" in RULES.lower() and "keyed" in RULES


def test_label_states_for_created_shipments():
    s = load(FIX / "shipping-shipment-created.json")
    assert s["labelStatus"] == "available" and not list(V.iter_errors(s))
    pending = {k: v for k, v in s.items() if k != "label"}
    for st in ("pending", "failed"):
        assert not list(V.iter_errors({**pending, "labelStatus": st})), st
        assert list(V.iter_errors({**s, "labelStatus": st})), "a label object only with available"
    assert list(V.iter_errors({**pending, "labelStatus": "available"}))
    assert "Content-Disposition: attachment" in DOC and "X-Content-Type-Options: nosniff" in DOC


def test_no_rule_still_calls_the_staged_fingerprint_a_plain_sha256():
    assert "fingerprint equals sha256" not in RULES
    assert "fingerprint equals the keyed hmac-sha256" in RULES


def test_approval_expiry_fails_closed_in_doc_and_schema():
    assert "fail closed until SEC sets one" in RULES
    assert "fail closed until SEC sets one" in DOC


# -- Independent review of #510 (lbl delta), F1 to F8 (each written as a failing test first) -----------------------
def connect_binding(o):
    """F1: the connect approval binding, sha256 of [tenantId, connectorId, connectionRef, sorted (slot, fingerprint), requester]."""
    pairs = sorted([s["slot"], s["fingerprint"]] for s in o["stagedSecrets"])
    return keyed_hash(o["tenantId"], o["connectorId"], o["connectionRef"], pairs, o["requestedBy"])


def test_f1_connect_approval_is_bound_to_fields_that_exist_on_the_request():
    ok = load(FIX / "shipping-connect-bosta.json")
    b = connect_binding(ok)
    assert b.startswith("sha256:") and len(b) == len("sha256:") + 64
    assert connect_binding({**ok, "stagedSecrets": list(reversed(ok["stagedSecrets"]))}) == b, "slot order must not matter"
    assert connect_binding({**ok, "requestedBy": "usr_other"}) != b
    swapped = json.loads(json.dumps(ok))
    swapped["stagedSecrets"][0]["fingerprint"] = "hmac-sha256:" + "0" * 64
    assert connect_binding(swapped) != b
    for text in (RULES, DOC):
        assert "sha256 of the canonical JSON array [tenantId, connectorId, connectionRef, stagedSecrets as [slot, fingerprint] pairs sorted by slot, requester]" in text
        assert "read by platform code from the stored approval record created in the approver's authenticated session, never from the request body" in text
        assert "a request carrying a differing" in text and "or an approval whose binding differs is refused" in text
    assert "sha256 of the canonical JSON array" in ADR and "staged-secret (slot, fingerprint) pairs" in ADR


def test_f2_a_shared_secret_timestamp_never_demotes_an_authenticated_event():
    assert "an authenticated_poll event is compared only against the last applied authenticated_poll event's providerOccurredAt" in RULES
    assert "a shared_secret event's timestamp never demotes an authenticated_poll event" in RULES
    assert "compared only against the last applied `authenticated_poll` event's `providerOccurredAt`" in DOC
    assert "a `shared_secret` event's timestamp never demotes an `authenticated_poll` event" in DOC


def test_f3_replay_is_answered_only_from_an_executed_result_after_identity_checks():
    for text in (RULES, DOC):
        assert "only when a stored executed result exists for the key" in text
        assert "only after tenant, permission and SHP-015 derivation pass" in text.replace("`SHP-015`", "SHP-015")
        assert "otherwise the request goes through the full confirmation checks" in text


def test_f4_a_confirmation_comes_from_an_authenticated_human_session():
    for text in (RULES, DOC):
        assert "must come from an authenticated human session of the tenant, never an agent, rule or webhook" in text


def test_f5_approval_expiry_has_an_upper_bound_of_24_hours():
    for text in (RULES, DOC):
        assert "no approval or confirmation expiry interval may exceed 24 hours" in text.lower()
        assert "a longer interval is refused as not set" in text
    assert "payload, requester and shipment status" in ADR.split("10. **Platform-derived provenance.**")[1]


def test_f6_rotation_and_disconnect_are_proposed_without_a_shape():
    marker = "proposed, shape follows in the adapter row (disconnect needs the second approver)"
    for text in (RULES, DOC, SCHEMA["description"]):
        assert marker in text


def test_f7_shp_001_row_covers_remittance_push_disconnect_and_tracking_mismatch():
    row = next(ln for ln in DOC.splitlines() if ln.startswith("| `SHP-001` |"))
    for needle in ("body pushed as a remittance", "event for a disconnected connection", "trackingNumber that does not match"):
        assert needle in row, needle


def test_f8_current_version_is_used_and_poll_dedup_names_tenant():
    assert "0.1.0" not in json.dumps(SCHEMA) and "0.1.0" not in ADR
    assert DOC.count("0.1.0") == 1 and "- 0.1.0 (DSC-028): first draft." in DOC
    assert "their dedup key is built from tenant, connector, connection, tracking number, code and time" in DOC


def test_shipping_contract_is_registered():
    """#510 fix-check Low 9: the contract registry and the connectors folder list the shipping connector."""
    reg = (C / "README.md").read_text(encoding="utf-8")
    row = next(line for line in reg.splitlines() if "shipping-connector.md" in line)
    assert "shipping-connector.schema.json" in row and "ADR-0090" in row and row.rstrip().endswith("| 0.2.0 |")
    assert "contracts/shipping-connector.md" in (ROOT / "connectors" / "README.md").read_text(encoding="utf-8")


def test_tenant_isolation_rule_6_is_not_carried_over_unchanged():
    """#510 fix-check Low (section 1a): interface rule 6 also limits writes to tenant staging, which a booking is not."""
    md = (C / "shipping-connector.md").read_text(encoding="utf-8")
    sec = md.split("## 1a.", 1)[1].split("\n## ", 1)[0]
    unchanged = sec.split("Two rules do not carry over", 1)[0] if "Two rules do not carry over" in sec else sec.split("do not carry over", 1)[0]
    assert "rule 6" not in unchanged
    assert "tenant isolation (rule 6)" in sec and "writes only to that tenant's staging area" in sec
