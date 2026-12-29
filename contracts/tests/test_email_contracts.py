"""Schema tests for the email sending connector contract (DSC-025, contracts/connector-email.md, ADR-0081).

Valid examples must pass. Every connector-email file in examples/invalid/ must fail for its stated reason: EXPECTED pairs
each file with the JSON Schema keyword and the property that must appear in a failing error's path or message (checked
against the object's own $defs subschema, so an unrelated failure cannot keep the test green) and, where the runtime
refuses it with a catalog code, that code. Also checks that the Markdown and JSON agree, that example hashes are real,
that secrets never appear in objects, and that the event types the contract names are registered.
Run: python3 -m pytest contracts/tests -q
"""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

C = Path(__file__).resolve().parent.parent
ROOT = C.parent
SCHEMA = json.loads((C / "connector-email.schema.json").read_text(encoding="utf-8"))
DOC = (C / "connector-email.md").read_text(encoding="utf-8")
V = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
VALID = sorted(C.glob("examples/connector-email-*.json"))
INVALID = sorted(C.glob("examples/invalid/connector-email-*.json"))
DEFS = {"capability": "capability", "connect_request": "connectRequest", "sender_domain": "senderDomain",
        "send_request": "sendRequest", "send_budget": "sendBudget", "delivery_event": "deliveryEvent", "suppression_entry": "suppressionEntry"}
HASH_EXCLUDED = ("payloadHash", "confirmationId", "approvalId", "sentBy")

# file stem (after connector-email-) -> (keyword, property in the error path or message, runtime code or None)
EXPECTED = {
    "agent-draft-self-confirmed": ("pattern", "sentBy", None),
    "capability-dedup-in-memory": ("const", "dedupStore", None),
    "capability-dedup-retention-short": ("minimum", "dedupRetentionHours", None),
    "capability-key-in-webhook-slot": ("pattern", "webhookSecretRef", "EML-014"),
    "capability-postmark-hmac": ("const", "scheme", None),
    "capability-sandbox-in-production": ("const", "environment", None),
    "capability-tracking-no-policy": ("required", "trackingPolicyRef", "EML-010"),
    "capability-zeptomail": ("enum", "connectorId", "EML-016"),
    "connect-not-r4": ("const", "riskClass", None),
    "connect-one-staged-secret": ("minItems", "stagedSecrets", None),
    "connect-secret-in-request": ("additionalProperties", "apiKey", None),
    "budget-no-number": ("required", "maxPerDay", None),
    "budget-nothing-set-aside": ("minimum", "transactionalReservePercent", None),
    "budget-nothing-for-campaigns": ("maximum", "transactionalReservePercent", None),
    "domain-warmup-no-parent": ("dependentRequired", "warmupDomain", None),
    "domain-warmup-zero": ("minimum", "marketingDailyCap", None),
    "domain-verified-dkim-fail": ("const", "dkim", "EML-003"),
    "domain-verified-unaligned": ("const", "aligned", "EML-003"),
    "event-click-with-url": ("additionalProperties", "url", None),
    "event-complaint-no-consent-revoke": ("required", "consentRevocationRef", None),
    "event-diagnostic-text": ("additionalProperties", "diagnostic", None),
    "event-hard-bounce-no-suppression": ("required", "suppressionId", None),
    "event-one-click-as-bounce": ("const", "eventType", None),
    "event-trusted": ("const", "trust", None),
    "event-unknown-type": ("enum", "eventType", "EML-013"),
    "event-unverified-webhook": ("const", "signatureVerified", "EML-001"),
    "marketing-bad-unsubscribe-post": ("const", "listUnsubscribePost", "EML-006"),
    "marketing-by-agent": ("const", "origin", None),
    "marketing-http-unsubscribe": ("additionalProperties", "listUnsubscribeHost", None),
    "marketing-unsubscribe-token-in-request": ("additionalProperties", "listUnsubscribe", None),
    "send-param-crlf": ("not", "params", "EML-009"),
    "send-no-template-hash": ("required", "templateHash", "EML-017"),
    "transactional-account-notice": ("enum", "noticeType", None),
    "capability-tracking-beyond-support": ("const", "opens", None),
    "suppression-manual-lift-as-contact": ("pattern", "liftedBy", None),
    "suppression-hard-bounce-lifted-by-contact": ("pattern", "liftedBy", None),
    "suppression-no-hash-key-id": ("required", "addressHashKeyId", None),
    "marketing-no-body-link": ("const", "bodyUnsubscribeLink", "EML-006"),
    "marketing-no-unsubscribe-headers": ("required", "headers", "EML-006"),
    "marketing-null-approval": ("type", "approvalId", None),
    "marketing-single-no-consent": ("required", "consentRef", "EML-004"),
    "marketing-unsubscribe-not-dkim-signed": ("const", "dkimSignsUnsubscribeHeaders", "EML-006"),
    "sandbox-send-no-allowlist": ("required", "testAllowlistRef", "EML-012"),
    "send-no-confirmation": ("required", "confirmationId", None),
    "send-recipient-address": ("additionalProperties", "to", None),
    "send-risk-r1": ("const", "riskClass", None),
    "suppression-active-no-source": ("required", "sourceEventId", None),
    "suppression-address-in-clear": ("pattern", "addressHash", None),
    "suppression-complaint-marketing-only": ("const", "scope", None),
    "suppression-lifted-by-tenant-user": ("pattern", "liftedBy", None),
    "tracking-without-policy": ("required", "trackingPolicyRef", "EML-010"),
    "transactional-batch": ("const", "mode", None),
    "transactional-no-document": ("required", "documentRef", None),
    "transactional-with-tracking": ("const", "opens", None),
}


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def stem(p):
    return p.stem.removeprefix("connector-email-")


def sha(s):
    return "sha256:" + hashlib.sha256(s.encode("utf-8")).hexdigest()


def leaves(errors):
    for e in errors:
        yield e
        yield from leaves(e.context or [])


def sub_errors(obj):
    sub = Draft202012Validator({"$ref": f"#/$defs/{DEFS[obj['kind']]}", "$defs": SCHEMA["$defs"]},
                               format_checker=Draft202012Validator.FORMAT_CHECKER)
    return list(leaves(sub.iter_errors(obj)))


def test_schema_is_valid():
    Draft202012Validator.check_schema(SCHEMA)


def test_every_kind_has_a_valid_example():
    assert {load(p)["kind"] for p in VALID} == set(SCHEMA["properties"]["kind"]["enum"])


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.name)
def test_valid_examples(path):
    assert [e.message for e in V.iter_errors(load(path))] == []


def test_every_invalid_example_has_an_expectation():
    assert {stem(p) for p in INVALID} == set(EXPECTED)


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.name)
def test_invalid_examples_fail_for_their_reason(path):
    obj = load(path)
    assert not V.is_valid(obj)
    keyword, prop, _ = EXPECTED[stem(path)]
    hits = [e for e in sub_errors(obj) if e.validator == keyword
            and (prop in [str(x) for x in e.absolute_path] or f"'{prop}'" in e.message)]
    assert hits, f"{path.name}: no {keyword} error on {prop}; got {[(e.validator, list(e.absolute_path)) for e in sub_errors(obj)]}"


def test_versions_agree():
    assert re.search(r"^Version: (\S+)$", DOC, re.M).group(1) == SCHEMA["version"]
    assert SCHEMA["$id"].endswith(":" + SCHEMA["version"])


def test_error_codes_in_catalog():
    catalog = set(re.findall(r"^\| `(EML-\d{3})` \|", DOC, re.M))
    assert len(catalog) == 19
    used = {code for _, _, code in EXPECTED.values() if code}
    assert used <= catalog
    assert set(re.findall(r"EML-\d{3}", json.dumps(SCHEMA["x-validator-rules"]))) <= catalog


def test_one_signing_scheme_per_provider():
    """Section 5: each named provider has exactly one modelled scheme; ZeptoMail is not enabled in 0.1.0."""
    connectors = SCHEMA["$defs"]["connectorId"]["enum"]
    assert "email.zeptomail" not in connectors
    pinned = {}
    for rule in SCHEMA["$defs"]["capability"]["allOf"]:
        cid = rule["if"]["properties"].get("connectorId", {}).get("const")
        if cid:
            pinned[cid] = rule["then"]["properties"]["webhook"]["properties"]["scheme"]["const"]
    assert set(pinned) == set(connectors)
    assert len(set(pinned.values())) == len(pinned)
    for scheme in pinned.values():
        assert f"`{scheme}`" in DOC


def test_hashes_are_real_and_not_reused():
    seen = {}
    for p in VALID:
        o = load(p)
        if o["kind"] == "send_request":
            canon = {k: v for k, v in o.items() if k not in HASH_EXCLUDED}
            assert o["payloadHash"] == sha(json.dumps(canon, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
        for v in re.findall(r"(?<![-\w])sha256:[0-9a-f]{64}", json.dumps(o)):
            assert seen.setdefault(v, p.name) == p.name, f"{v} reused in {p.name} and {seen[v]}"


def test_secret_refs_are_split_and_tenant_bound():
    for p in VALID:
        o = load(p)
        if o["kind"] == "capability":
            assert o["apiKeyRef"].split("/")[3] == o["tenantId"] == o["webhookSecretRef"].split("/")[3]
            assert o["apiKeyRef"] != o["webhookSecretRef"]


def test_no_address_or_secret_value_in_objects():
    """Recipients are contactRef or a segment; addresses only as keyed hashes; secrets only as staged fingerprints."""
    for p in VALID:
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"[A-Za-z0-9._%+-]+@[a-z0-9-]+\.[a-z]{2,}\"", text), p.name
        assert "synthetic-api-key" not in text, p.name


def test_marketing_examples_carry_rfc8058_headers():
    for p in VALID:
        o = load(p)
        if o["kind"] == "send_request" and o["purpose"] == "marketing":
            assert o["headers"]["listUnsubscribePost"] == "List-Unsubscribe=One-Click"
            assert not {"listUnsubscribe", "listUnsubscribeHost"} & set(o["headers"])
            assert o["origin"] == "human" and o["approvalId"]


def test_event_types_registered_and_listed():
    events = (C / "events.md").read_text(encoding="utf-8")
    section = events.split("### Email events", 1)[1].split("\n### ", 1)[0]
    listed = set(re.findall(r"`(email\.[a-z_]+)`", section))
    events_line = next(ln for ln in DOC.splitlines() if ln.startswith("- **Events**"))
    named = set(re.findall(r"`(email\.[a-z_]+)`", events_line))
    types = json.loads((ROOT / "services/blueprint/events/schemas/types.json").read_text(encoding="utf-8"))
    registered = {k for k in types["types"] if k.startswith("email.")}
    assert set(SCHEMA["x-event-types"]) == listed == registered == named
    assert "email" in types["reserved_domains"]


def test_send_pins_the_template_revision_inside_the_payload_hash():
    """#409 High 1: templateVersion and templateHash are required and covered by payloadHash."""
    req = SCHEMA["$defs"]["sendRequest"]["required"]
    assert {"templateVersion", "templateHash"} <= set(req)
    assert not {"templateVersion", "templateHash"} & set(HASH_EXCLUDED)
    assert any("EML-017" in r and "templateHash" in r for r in SCHEMA["x-validator-rules"])


@pytest.mark.parametrize("bad", ["Ahmed\r\nBcc: x", "a\x00b", "line\u2028sep", "tab\there", "c1\x85",
                                 "trailing\n", "end\r", "\n"])
def test_params_refuse_control_characters(bad):
    """#409 Medium 6 and round-3 Low 3: no control character anywhere, a final LF included (no end anchor)."""
    obj = load(C / "examples" / "connector-email-send-transactional-invoice.json")
    obj["params"] = [bad]
    assert any(e.validator == "not" for e in sub_errors(obj))


@pytest.mark.parametrize("needle", [
    "template category equals purpose",
    "party is contactRef",
    "reason, scope and addressHash equal the superseded entry",
    "predates the contact's own latest opt-in",
    "sendRef is a send on the same connection",
    "minted per recipient at execution",
    "never in a header",
    "clicks",
    "replyToRef",
])
def test_validator_rules_cover_review_findings(needle):
    assert any(needle in r for r in SCHEMA["x-validator-rules"]), needle


def test_rules_stand_without_the_unmerged_contracts():
    """#409 Medium 8: consent and staged-secret rules are stated in this contract, not only by link."""
    assert "### 6.1 Consent record (normative here)" in DOC
    assert "normative here" in DOC.split("## 3.", 1)[1].split("## 4.", 1)[0]


def test_marketing_approver_differs_from_sender_and_steps_up():
    """AP-EML-02, decided by Eldon 2026-12-04: SOD-DIFF plus step-up at approval."""
    rules = [r for r in SCHEMA["x-validator-rules"] if "approvalId" in r and "sentBy" in r]
    assert any("different human" in r and "step-up" in r and "SOD-DIFF" in r for r in rules)
    row = next(ln for ln in DOC.splitlines() if "AP-EML-02" in ln and "marketing campaign" in ln)
    assert "SOD-DIFF" in row and "proposed: the approver" not in row


def test_tracking_pixel_reading_is_decided():
    """Q-765 (was Q-756), decided by Eldon 2026-12-04: option A."""
    section = DOC.split("## 9.", 1)[1].split("\n## ", 1)[0]
    assert "Q-765" in section and "Q-756" not in DOC and "Q-755" not in DOC
    assert "until DSC-026 implements" in section
    pid = (ROOT / "docs/security/prompt-injection-defence.md").read_text(encoding="utf-8")
    assert "platform-inserted tracking pixel" in pid


def test_lift_is_bound_to_the_suppressed_contact():
    """#409 line-by-line item 25: a lift names the same contact and that contact's own granted opt-in."""
    rules = [r for r in SCHEMA["x-validator-rules"] if "liftConsentRef" in r and "same" in r]
    assert any("contactRef is not null" in r and "liftedBy names that same contact" in r
               and "status granted, channel email, purpose marketing" in r and "no later revoke" in r
               and "contactRef null cannot be lifted" in r for r in rules)
    assert "Same contact (validator)" in DOC


def test_contact_ids_use_one_prefix_and_idn_domains_are_valid():
    assert "ctc_" not in json.dumps(SCHEMA) and "ctc_" not in DOC
    assert V.is_valid(json.load(open(C / "examples" / "connector-email-domain-idn-tld.json")))


def test_stale_revoke_exception_applies_to_every_suppression_rule():
    """#409 round 3 Medium 1: no rule mandates suppression for a complaint or unsubscribe older than the latest grant."""
    rules = SCHEMA["x-validator-rules"]
    for needle in ("before the webhook is acknowledged", "those are always applied"):
        rule = next(r for r in rules if needle in r)
        assert "predates the contact's own latest opt-in" in rule, needle
    item6 = DOC.split("6. **Suppression before acknowledgement.**", 1)[1].split("\n", 1)[0]
    assert "predates the contact's own latest opt-in" in item6


def test_unsubscribe_host_comes_from_deployment_configuration():
    """#409 round 3 Medium 2: the request never picks where the per-recipient token is sent."""
    headers = SCHEMA["$defs"]["sendRequest"]["properties"]["headers"]
    assert "listUnsubscribeHost" not in headers["properties"] and headers["additionalProperties"] is False
    assert any("deployment configuration" in r and "List-Unsubscribe" in r for r in SCHEMA["x-validator-rules"])
    assert "deployment configuration" in DOC.split("**Unsubscribe headers", 1)[1].split("\n\n", 1)[0]


def test_contract_says_who_enforces_the_validator_rules():
    """#409 round 3: the rules are enforced by DSC-026's runtime validator, which is not part of this contract PR."""
    assert "DSC-026" in SCHEMA["description"] and "no validator code" in SCHEMA["description"]
    intro = DOC.split("## 1.", 1)[0]
    assert "DSC-026" in intro and "no validator code" in intro


def test_build_row_and_adr_own_the_runtime_validator_rules():
    """#409 round 3: 'contract-only' holds only if DSC-026 is named as the owner of x-validator-rules in the ADR and plan."""
    adr = (ROOT / "docs" / "decisions" / "ADR-0081-email-sending-connector.md").read_text(encoding="utf-8")
    consequence = next(l for l in adr.splitlines() if l.startswith("- DSC-026"))
    assert "x-validator-rules" in consequence
    row = next(l for l in (ROOT / "docs" / "PLAN.md").read_text(encoding="utf-8").splitlines() if l.startswith("| DSC-026 |"))
    assert "x-validator-rules" in row


def test_a_tenant_recorded_grant_never_makes_a_complaint_or_unsubscribe_stale():
    """#409 re-check Medium: staleness is judged only against the contact's own opt-in, never a tenant grant by recordedAt."""
    texts = list(SCHEMA["x-validator-rules"]) + [DOC, open(ROOT / "docs/decisions/ADR-0081-email-sending-connector.md").read()]
    assert not any("latest granted consent" in t for t in texts)
    rule = next(r for r in SCHEMA["x-validator-rules"] if "before the webhook is acknowledged" in r)
    assert "capturedBy contact" in rule and "capturedAt" in rule
    item3 = DOC.split("3. **Age.**", 1)[1].split("\n", 1)[0]
    assert "capturedBy contact" in item3 and "a tenant-recorded grant never makes" in item3


@pytest.mark.parametrize("field", ("fromLocalPart", "fromDomain"))
def test_header_bound_fields_refuse_a_trailing_newline(field):
    """#409 re-check D2: Python re.search lets `$` match before a final LF; these two values go into the From header."""
    obj = load(C / "examples" / "connector-email-send-transactional-invoice.json")
    assert V.is_valid(obj)
    obj[field] += "\n"
    assert not V.is_valid(obj)


def test_a_stale_complaint_or_unsubscribe_becomes_no_delivery_event():
    """#409 re-check D3: the delivery_event schema requires suppression and revoke refs a stale event never has."""
    item3 = DOC.split("3. **Age.**", 1)[1].split("\n", 1)[0]
    assert "no `delivery_event`" in item3 and "audit record only" in item3


def section(number):
    return DOC.split("\n## %d." % number, 1)[1].split("\n## ", 1)[0]


def rule(*needles):
    [found] = [r for r in SCHEMA["x-validator-rules"] if all(n in r for n in needles)]
    return found


def test_warm_up_never_holds_back_an_invoice_and_subdomains_share_it():
    """Q-939, Q-941, Q-944 (ADR-0158)."""
    text = section(10)
    for needle in ("24 hours in a row", "`complete`", "never read for a transactional send", "`warmupDomain`"):
        assert needle in text, needle
    warmup = SCHEMA["$defs"]["senderDomain"]["properties"]["warmup"]
    assert warmup == SCHEMA["$defs"]["capability"]["properties"]["warmup"]
    assert "share one count" in rule("warmupDomain", "parent")
    assert "EML-019" in rule("another tenant", "verified") and "EML-019" in section(4)


def test_the_budget_has_a_field_a_unit_and_a_window_and_no_share_is_invented():
    """Q-940, Q-942 (ADR-0158): the size of the part for invoices stands in the tenant's record, so the contract gives no default."""
    text = section(10)
    assert "`kind: send_budget`" in text and "whole tenant" in text and "`transactionalReservePercent`" in text
    share = SCHEMA["$defs"]["sendBudget"]["properties"]["transactionalReservePercent"]
    assert "default" not in share and "transactionalReservePercent" not in SCHEMA["$defs"]["sendBudget"]["required"]
    assert "marketing send is refused" in rule("transactionalReservePercent", "not set")


def test_the_approved_number_of_people_is_the_limit_of_a_campaign():
    """Q-943 (ADR-0158), connector-interface rule 5."""
    assert "`recipientCount`" in section(10) and "limit of one campaign" in section(10)


def test_section_5_says_what_sns_signs_and_when_a_check_could_not_be_made():
    """Q-973 (ADR-0158): Amazon signs Timestamp; 503 only where the signature could not be checked."""
    text = section(5)
    row = next(ln for ln in text.splitlines() if ln.startswith("| `sns_signature_v2`"))
    assert "`Timestamp`" in row and "UNVERIFIED" not in row and "sns-verify-signature-of-message-verify-message-signature" in row
    assert "503" in text.split("| Scheme |", 1)[0] and "SES and Postmark carry no signed timestamp" not in DOC
    assert "503" in rule("could not be made") and "401" in rule("could not be made")
    ses = next(r for r in SCHEMA["$defs"]["capability"]["allOf"] if "email.ses" in json.dumps(r))
    assert ses["then"]["properties"]["webhook"]["properties"]["signedTimestamp"] == {"const": False}
    assert "replayWindowSeconds" in SCHEMA["$defs"]["capability"]["properties"]["webhook"]["properties"]["signedTimestamp"]["description"]


def test_a_sender_domain_is_proved_at_the_registered_domain_and_the_list_decides_which_that_is():
    """ADR-0163: a pinned list, a code of the tenant's own, and EML-019 only after that proof."""
    text = section(4)
    for needle in ("`_seshna-check.<registered domain>`", "own code", "`isAdmin`", "pinned", "only after", "`xn--`", "IP address",
                   "`failingSince`", "servers that answer for the domain agree", "still those it started from", "its code is replaced",
                   "ends such a wait"):
        assert needle in text, needle
    assert "refuses every name" in rule("public suffix list", "missing or changed")
    assert "own code" in rule("_seshna-check", "becomes verified")
    assert "own code was found" in rule("another tenant", "verified")
    assert "still those it started from" in rule("_seshna-check") and "its code is replaced" in rule("EML-019", "another tenant")
    assert "24 hours" in rule("failingSince", "alert") and "still misses the code" in rule("EML-019", "another tenant")


@pytest.mark.parametrize("spf,codes,state", [("pending", 0, "pending"), ("fail", 1, "pending"), ("pass", 1, "verified")])
def test_the_connector_writes_sender_domains_this_schema_takes(monkeypatch, spf, codes, state):
    """ADR-0163: the records of name_domain and check_domain, not only our examples."""
    monkeypatch.syspath_prepend(str(ROOT / "connectors" / "email"))
    from email_connector.memory_store import MemoryStore
    from email_connector.sender_domain import check_domain, name_domain

    class Dns:
        def read(self, domain, code_name):
            return {"txt": [named["publish"]["value"]] * codes, "checks": {
                "spf": spf, "dkim": "pass", "dmarc": {"record": "present", "policy": "none", "aligned": True}}}

    store, now = MemoryStore(), datetime(2026, 12, 16, tzinfo=timezone.utc)
    store.users[("t_demo", "usr_1")] = {"human": True, "isAdmin": True}
    named = name_domain(store, "t_demo", "usr_1", "news.example.com.sa", now)
    assert V.is_valid(named["record"])
    record = check_domain(store, Dns(), "t_demo", "usr_1", named["record"]["domainId"], now)["record"]
    assert record["state"] == state and list(V.iter_errors(record)) == []
    if state == "verified":
        codes = 0
        for later, after in ((now, "verified"), (now + timedelta(hours=24), "failed")):
            record = check_domain(store, Dns(), "t_demo", "usr_1", record["domainId"], later)["record"]
            assert record["state"] == after and list(V.iter_errors(record)) == []
            assert ("failingSince" in record) is (after == "verified")
        assert not V.is_valid(dict(record, failingSince="2026-12-16T00:00:00Z"))  # only a verified domain can be failing
