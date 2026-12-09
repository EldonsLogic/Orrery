"""Schema tests for the payments connector contract (DSC-021, contracts/connector-payments.md, ADR-0077).

Valid examples must pass; every payments file in examples/invalid/ must fail with the keyword and at the path
listed in EXPECTED (one targeted change from a valid example). JSON is loaded with non-integers as Decimal,
so `10.0` is not an integer (section 1.3). `card_like`, `to_decimal_string` and `to_minor` are reference
implementations for DSC-023; the service's own checks stay authoritative.
Run: uv run --with jsonschema --with pytest python3 -m pytest contracts/tests -q
"""
import json
import os
import re
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

C = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((C / "connector-payments.schema.json").read_text(encoding="utf-8"))
V = Draft202012Validator(SCHEMA)
VALID = sorted((C / "examples").glob("payments-*.json"))
INVALID = sorted((C / "examples" / "invalid").glob("payments-*.json"))
KINDS = {"capabilities", "checkout_request", "refund_request", "payment_event", "connect_request"}

# file stem -> (failing keyword, failing instance path)
EXPECTED = {
    "capabilities-long-replay-window": ("maximum", "webhook/replay_window_s"),
    "capabilities-no-sandbox": ("const", "sandbox"),
    "capabilities-raw-card-data": ("const", "card_data"),
    "capabilities-token-mode": ("enum", "checkout_modes/1"),
    "capabilities-hosted-fields": ("enum", "checkout_modes/1"),
    "capabilities-signed-timestamp-no-window": ("required", "webhook"),
    "capabilities-unsigned-scheme-with-window": ("not", "webhook"),
    "capabilities-fields-scheme-at-receiver": ("const", "webhook/verifier"),
    "capabilities-unknown-retry-short-retention": ("minimum", "webhook/dedupe_retention_days"),
    "capabilities-header-secret-token": ("enum", "webhook/scheme"),
    "capabilities-no-key-mode-check": ("required", ""),
    "checkout-absolute-return-url": ("pattern", "return_path"),
    "checkout-card-field": ("additionalProperties", ""),
    "checkout-decimal-amount": ("type", "amount/minor"),
    "checkout-integral-float": ("type", "amount/minor"),
    "checkout-environment-from-request": ("additionalProperties", ""),
    "checkout-credit-note-link": ("enum", "links/0/entity"),
    "checkout-dashed-pan-key": ("not", "idempotency_key"),
    "checkout-multi-separator-pan-key": ("not", "idempotency_key"),
    "checkout-test-currency": ("not", "amount/currency"),
    "checkout-minor-too-large": ("maximum", "amount/minor"),
    "checkout-no-connection": ("required", ""),
    "checkout-duplicate-links": ("uniqueItems", "links"),
    "checkout-hosted-fields": ("enum", "mode"),
    "event-card-digits-in-ref": ("pattern", "gateway_payment_ref"),
    "event-unprefixed-gateway-ref": ("pattern", "gateway_payment_ref"),
    "event-failed-without-code": ("required", ""),
    "event-failed-mismatch-code": ("enum", "failure_code"),
    "event-rejected-without-endpoint": ("required", ""),
    "event-rejected-with-payment-id": ("not", ""),
    "event-short-endpoint-id": ("pattern", "endpoint_id"),
    "event-captured-without-gateway-ref": ("required", ""),
    "event-refunded-without-refund-ref": ("required", ""),
    "refund-no-approval": ("required", ""),
    "refund-without-amount": ("required", ""),
    "refund-credit-note-basis-without-links": ("required", ""),
    "refund-unallocated-with-credit-note": ("not", ""),
    "connect-secret-in-request": ("additionalProperties", ""),
    "connect-no-fingerprint": ("required", "staged_secrets/0"),
    "checkout-dated-engine-name-link": ("pattern", "links/0/id"),
}

# capability shapes of the gateways the contract models (section 5.2); provider -> scheme
NAMED_SCHEMES = {
    "payments.examplepay": "hmac_sha256_signed_timestamp",
    "payments.moyasar": "body_secret_token",
    "payments.hyperpay": "aes256gcm_encrypted_body",
    "payments.tap": "hmac_sha256_selected_fields",
}

# ISO 4217 minor units (SIX list one, published 2026-09-17, accessed 2026-11-27)
EXPONENTS = {"SAR": 2, "AED": 2, "EGP": 2, "QAR": 2, "KWD": 3, "BHD": 3, "OMR": 3, "JPY": 0}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)


def errors_for(doc):
    """Errors against the one $def named by `kind` (avoids the oneOf wrapper)."""
    sub = {k: v for k, v in SCHEMA.items() if k != "oneOf"} | {"$ref": f"#/$defs/{doc['kind']}"}
    return list(Draft202012Validator(sub).iter_errors(doc))


def card_like(s):
    """PAY-DATA-001: after removing spaces and - : . _, a 13 to 19 digit run that passes Luhn, whatever its first digit.

    A validated UUID is checked with its dashes kept (section 1.2), so its 8-4-4-4-12 groups never merge."""
    if UUID_RE.fullmatch(s):
        runs = re.findall(r"[0-9]+", s)
    else:
        runs = re.findall(r"[0-9]+", re.sub(r"[\s\-:._]", "", s))
    for run in runs:
        if 13 <= len(run) <= 19:
            total = sum((n - 9 if n > 9 else n) for n in (int(d) * (2 if i % 2 else 1) for i, d in enumerate(reversed(run))))
            if total % 10 == 0:
                return True
    return False


UUID_RE = re.compile(SCHEMA["$defs"]["ref"]["if"]["pattern"])  # a validated UUID or ULID


def to_decimal_string(minor, exponent):
    """Section 1.3: minor units to the action-policy hash form, integer arithmetic only."""
    if exponent == 0:
        return str(minor)
    whole, frac = divmod(minor, 10 ** exponent)
    return f"{whole}.{frac:0{exponent}d}"


def to_minor(text, exponent):
    """Section 1.3: a decimal source amount to minor units; excess precision is refused (PAY-AMT-003), never rounded."""
    m = re.fullmatch(r"(0|[1-9][0-9]*)(?:\.([0-9]+))?", text)
    if not m:
        raise ValueError("PAY-AMT-003")
    whole, frac = m.group(1), m.group(2) or ""
    if frac.rstrip("0")[exponent:]:
        raise ValueError("PAY-AMT-003")
    frac = (frac + "0" * exponent)[:exponent]
    return int(whole) * 10 ** exponent + (int(frac) if exponent else 0)


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from strings(v)


def uuid7():
    ms = int.from_bytes(os.urandom(6), "big")
    rand = int.from_bytes(os.urandom(10), "big")
    value = (ms << 80) | (0x7 << 76) | ((rand >> 68) & 0xFFF) << 64 | (0b10 << 62) | (rand & ((1 << 62) - 1))
    return str(uuid.UUID(int=value))


def ulid():
    alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    value = int.from_bytes(os.urandom(16), "big")
    return "".join(alphabet[(value >> (5 * i)) & 31] for i in reversed(range(26)))


def test_schema_is_valid_and_versioned():
    Draft202012Validator.check_schema(SCHEMA)
    assert SCHEMA["version"] == "0.1.0"
    assert "Version: 0.1.0" in (C / "connector-payments.md").read_text(encoding="utf-8")


def test_every_kind_has_valid_and_invalid_examples():
    assert {load(p)["kind"] for p in VALID} == KINDS
    assert {load(p)["kind"] for p in INVALID} == KINDS
    assert {p.stem.removeprefix("payments-") for p in INVALID} == set(EXPECTED)


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.name)
def test_valid_examples_pass_and_carry_no_card_data(path):
    doc = load(path)
    assert list(V.iter_errors(doc)) == []
    assert not any(card_like(s) for s in strings(doc))


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.name)
def test_invalid_examples_fail_for_their_reason(path):
    doc = load(path)
    assert not V.is_valid(doc)
    keyword, where = EXPECTED[path.stem.removeprefix("payments-")]
    found = {(e.validator, "/".join(map(str, e.absolute_path))) for e in errors_for(doc)}
    assert (keyword, where) in found, found


def test_card_guard_reference():
    for pan in ("4111111111111111", "4111-1111-1111-1111", "4111:1111:1111:1111", "4111--1111--1111--1111",
                "examplepay:4111111111111111"):
        assert card_like(pan), pan
    for ok in ("4111111111111112", "01J9C4M8ZQ2RTVWXYAB3C5D7EF", "examplepay:1234567890123", "chk_01J9A7Q2"):
        assert not card_like(ok), ok


def test_schema_alone_does_not_stop_a_prefixed_pan():
    """Stated limit (section 1.2): a gateway ref may be numeric, so only code-side PAY-DATA-001 stops this."""
    doc = load(C / "examples" / "payments-event-captured-numeric-ref.json")
    doc["gateway_payment_ref"] = "examplepay:4111111111111111"
    assert V.is_valid(doc) and card_like(doc["gateway_payment_ref"])


def test_ref_accepts_random_uuids_and_ulids():
    """M12: tool-api section 6 keys are UUID or ULID; none may be refused by the schema or by PAY-DATA-001."""
    ref = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/ref"})
    for make in (lambda: str(uuid.uuid4()), uuid7, ulid):
        for _ in range(20000):
            key = make()
            assert ref.is_valid(key), key
            # A random ULID holds a 13+ digit run about once in 270,000; PAY-DATA-001 may then refuse it (fail closed).
            assert not card_like(key) or re.search(r"[0-9]{13}", key), key
    assert ref.is_valid(str(uuid.uuid4()).upper())
    assert not ref.is_valid("41111111-1111-1111-1111-111111111111")  # version nibble 1 but variant 1: not a UUID


def test_named_gateway_schemes_are_modelled():
    """M8: one capability shape per modelled gateway scheme, each valid."""
    seen = {}
    for p in VALID:
        doc = load(p)
        if doc["kind"] == "capabilities":
            seen[doc["provider"]] = doc["webhook"]["scheme"]
    assert seen == NAMED_SCHEMES
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    assert "Unsupported in v1" in md and "PayTabs" in md


def test_decimal_string_for_the_approval_hash():
    """M14: minor units to decimal strings at the currency's exponent; excess precision refused."""
    cases = [(12345, "SAR", "123.45"), (5, "KWD", "0.005"), (100, "BHD", "0.100"), (7, "JPY", "7"), (1, "QAR", "0.01")]
    for minor, cur, text in cases:
        assert to_decimal_string(minor, EXPONENTS[cur]) == text
        assert to_minor(text, EXPONENTS[cur]) == minor
    assert to_minor("1150.000", 2) == 115000
    for bad, cur in (("10.005", "SAR"), ("1.2345", "KWD"), ("7.5", "JPY"), ("-1.00", "SAR"), ("1e3", "SAR"), (" 1.00", "SAR")):
        with pytest.raises(ValueError):
            to_minor(bad, EXPONENTS[cur])


def test_card_data_never_declarable():
    caps = SCHEMA["$defs"]["capabilities"]["properties"]
    assert caps["card_data"] == {"const": "none"}
    assert caps["sandbox"] == {"const": True}
    assert caps["webhook"]["properties"]["status_reread"] == {"const": True}
    assert caps["checkout_modes"]["items"]["enum"] == ["hosted_redirect"]
    for name in KINDS:
        assert SCHEMA["$defs"][name]["additionalProperties"] is False


def test_money_moves_need_approval_and_environment_is_never_requested():
    for name in ("refund_request", "connect_request"):
        assert "approval_id" in SCHEMA["$defs"][name]["required"]
    assert "environment" not in SCHEMA["$defs"]["checkout_request"]["properties"]
    assert "connection_id" in SCHEMA["$defs"]["checkout_request"]["required"]


def posting_risk(receipt):
    """Q-723 (Eldon, 2026-11-27), section 11: the AP-PAY-05 risk class of a drafted receipt; reference for DSC-023.

    R3 only for an exact match: one open sales invoice in the payment's tenant and currency, allocated in full,
    equal to the net captured amount, from a payment not held unallocated. Anything else is R4. Non-human origins
    (webhook, re-read, sweep, reconciliation, agent) never post, in either class."""
    if receipt["origin"] != "human":
        raise ValueError("refused: a capture never posts by itself")
    links = receipt["allocations"]
    if receipt["payment_state"] == "captured" and len(links) == 1:
        a = links[0]
        if (a["entity"] == "sales_invoice" and a["tenant_id"] == receipt["tenant_id"]
                and a["currency"] == receipt["currency"]
                and a["allocated_minor"] == a["outstanding_minor"] == receipt["net_captured_minor"]):
            return "R3"
    return "R4"


def _link(entity="sales_invoice", tenant="t1", currency="SAR", outstanding=11500, allocated=11500):
    return {"entity": entity, "tenant_id": tenant, "currency": currency,
            "outstanding_minor": outstanding, "allocated_minor": allocated}


def _receipt(**over):
    base = {"origin": "human", "tenant_id": "t1", "currency": "SAR", "net_captured_minor": 11500,
            "payment_state": "captured", "allocations": [_link()]}
    return base | over


def test_posting_risk_exact_single_invoice_match_is_r3():
    assert posting_risk(_receipt()) == "R3"


@pytest.mark.parametrize("receipt", [
    _receipt(net_captured_minor=5000, allocations=[_link(allocated=5000)]),  # partial (under payment)
    _receipt(net_captured_minor=12000),  # over payment
    _receipt(net_captured_minor=20000, allocations=[_link(outstanding=10000, allocated=10000)] * 2),  # several invoices
    _receipt(payment_state="unallocated"),
    _receipt(allocations=[]),
    _receipt(currency="AED"),  # currency difference
    _receipt(allocations=[_link(tenant="t2")]),
    _receipt(allocations=[_link(entity="sales_order")]),
], ids=["partial", "over", "several", "unallocated", "no-link", "currency", "other-tenant", "order"])
def test_posting_risk_anything_else_is_r4(receipt):
    assert posting_risk(receipt) == "R4"


@pytest.mark.parametrize("origin", ["webhook", "reread", "sweep", "reconciliation", "agent"])
def test_capture_never_posts_by_itself(origin):
    for r in (_receipt(origin=origin), _receipt(origin=origin, payment_state="unallocated")):
        with pytest.raises(ValueError):
            posting_risk(r)


def test_posting_risk_class_is_documented():
    """Q-723: the contract and the AP-PAY-05 row state the R3 exact match and the R4 default."""
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    sec = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "exactly matches one open invoice" in sec and "R3" in sec and "R4" in sec and "Q-723" in sec
    assert "founder question" not in sec
    table = (C.parent / "docs" / "security" / "action-policy-table.md").read_text(encoding="utf-8")
    row = next(line for line in table.splitlines() if line.startswith("| AP-PAY-05"))
    assert "R3 exact match" in row and "R4 otherwise" in row and "risk class open" not in row


def test_expired_needs_no_gateway_ref_but_capture_does():
    """#393 round 2 Low 8: a session nobody tried to pay expires with no gateway ref."""
    ev = load(C / "examples" / "payments-event-expired-no-ref.json")
    assert ev["type"] == "payment.expired" and "gateway_payment_ref" not in ev
    assert not errors_for(ev)
    assert errors_for({**ev, "type": "payment.captured"})


def test_error_codes_have_catalog_ids():
    """#393 round 2 Low 5: every PAY-* code in section 7 has a snake_case catalog id."""
    text = (C / "connector-payments.md").read_text(encoding="utf-8")
    section = text.split("## 7. Error codes", 1)[1].split("\n## ", 1)[0]
    rows = [r for r in section.splitlines() if r.startswith("| `PAY-")]
    assert rows
    catalog_id = re.compile(r"^[a-z][a-z0-9_]{2,47}$")
    ids = set()
    for r in rows:
        cells = [c.strip().strip("`") for c in r.strip("|").split("|")]
        assert catalog_id.match(cells[1]), r
        ids.add(cells[1])
    assert len(ids) == len(rows)


def test_probe_account_change_is_refused_with_its_own_code():
    """#393 round 2 Medium 2: a key for another account is a new connection."""
    text = (C / "connector-payments.md").read_text(encoding="utf-8")
    assert "| `PAY-CRED-003` |" in text


def _luhn_complete(body):
    """Append the Luhn check digit to a digit string (test helper)."""
    for d in "0123456789":
        run = body + d
        if sum((n - 9 if n > 9 else n) for n in (int(x) * (2 if i % 2 else 1) for i, x in enumerate(reversed(run)))) % 10 == 0:
            return run
    raise AssertionError


def test_card_guard_any_first_digit():
    """#393 line-by-line item 2: PAY-DATA-001 refuses a Luhn-valid 13 to 19 digit run whatever its first digit."""
    for first in "0123456789":
        for length in (13, 16, 19):
            pan = _luhn_complete(first + "6" * (length - 2))
            assert card_like(pan), pan
            assert card_like("examplepay:" + pan), pan
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    assert "whatever its first digit" in md and "BIN-shaped" not in md


ULID_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")


def _link_ids(node):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "links" and isinstance(v, list):
                yield from (item["id"] for item in v if isinstance(item, dict) and "id" in item)
            else:
                yield from _link_ids(v)
    elif isinstance(node, list):
        for v in node:
            yield from _link_ids(v)


def test_link_ids_are_seshna_record_ids():
    """#393 line-by-line item 10: links[].id is a Seshna record id (UUID or ULID), never an engine document name."""
    seen = 0
    for p in VALID + INVALID:
        for link_id in _link_ids(load(p)):
            if p.stem == "payments-checkout-dated-engine-name-link":
                continue
            seen += 1
            assert UUID_RE.fullmatch(link_id) or ULID_RE.fullmatch(link_id), (p.name, link_id)
    assert seen
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    assert "is a Seshna record id (UUID or ULID), never an engine document name" in md


def test_dated_engine_name_is_refused_as_a_link_id():
    """#393 line-by-line item 10: a date-based document name has 13 or more digits and is refused by `ref`."""
    ref = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/ref"})
    for name in ("SINV-20261205-00042", "SINV-2026-12-05-0000042"):
        assert not ref.is_valid(name), name
    assert ref.is_valid("01J9C4M8ZQ2RTVWXYAB3C5D7EF")


def test_fingerprint_is_keyed():
    """#393 line-by-line items 4 and 12: the staged-secret fingerprint is a keyed HMAC, never a plain sha256."""
    item = SCHEMA["$defs"]["connect_request"]["properties"]["staged_secrets"]["items"]
    assert item["properties"]["fingerprint"]["pattern"] == "^hmac-sha256:[0-9a-f]{64}$"
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    assert "`hmac-sha256:`" in md and "(`sha256:` over the value)" not in md


def test_sweep_and_reconciliation_cadence():
    """#393 line-by-line items 7 and 9: authorised payments are swept until terminal; captured ones weekly to 180 days;
    reconciliation runs at least daily."""
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    sweep = md.split("### 5.7 Sweep for missed webhooks", 1)[1].split("\n## ", 1)[0]
    assert "every `authorised` payment once a day until it reaches a terminal state" in sweep
    assert "still `authorised` 72 hours after authorisation" in sweep
    assert "then once a week until 180 days after capture" in sweep
    recon = md.split("## 10. Reconciliation", 1)[1].split("\n## ", 1)[0]
    assert "at least once a day for every connection whose provider offers a settlement report" in recon


def test_link_id_schema_refuses_engine_names():
    """#393 round 4 Low 3: the schema itself, not only a test over the examples, limits links[].id to a UUID or ULID."""
    links = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/links"})
    for bad in ("SINV-00042", "ACC-SINV-2026-00042", "pay_1", "01J9C4M8ZQ2RTVWXYAB3C5D7E"):
        assert not links.is_valid([{"entity": "sales_invoice", "id": bad}]), bad
    for good in ("01J9C4M8ZQ2RTVWXYAB3C5D7EF", str(uuid.uuid4()), uuid7(), ulid()):
        assert links.is_valid([{"entity": "sales_invoice", "id": good}]), good
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    assert "the schema refuses any other `links[].id`" in md


def correlate(reread, stored, connection="con_1"):
    """Section 5.4 reference for DSC-023: which Seshna payment a verified webhook or settlement line belongs to.

    `stored` maps each Seshna payment id to its connection, checkout id and the connection-scoped gateway refs Seshna
    recorded (session, payment, refund and dispute refs). Returns ("ignore", None), ("apply", payment_id) or
    ("mismatch", payment_id). Only a result that matches no Seshna payment on the connection is ignored."""
    refs = {r for r in (reread.get("session_ref"), reread.get("payment_ref"), *reread.get("refund_refs", ()),
                        *reread.get("dispute_refs", ())) if r}
    by_ref = {pid for pid, p in stored.items() if p["connection"] == connection and refs & p["refs"]}
    by_checkout = {pid for pid, p in stored.items()
                   if p["connection"] == connection and reread.get("checkout_id") == p["checkout_id"]}
    found = by_ref | by_checkout
    if not found:
        return ("ignore", None)
    if len(found) > 1:
        return ("mismatch", sorted(found))              # a mismatch on each matched payment
    (pid,) = found
    if reread.get("checkout_id") != stored[pid]["checkout_id"]:
        return ("mismatch", [pid])
    return ("apply", pid)


def reversal_target(reread, stored, connection="con_1"):
    """#393 round 5 Medium 1: a refund, void or lost dispute is applied only to a uniquely identified payment.
    Returns the payment id whose connection-wide apply key (5.5) it may consume, or None while it is held."""
    kind, who = correlate(reread, stored, connection)
    if kind == "apply":
        return who
    if kind == "mismatch" and len(who) == 1:
        return who[0]            # a known payment: applied by its own key (settled-payment rule)
    return None                  # ignored, or several matches: nothing is applied to any of them


_STORED = {"pay_1": {"connection": "con_1", "checkout_id": "chk_1",
                     "refs": {"examplepay:cs_1", "examplepay:gw_1", "examplepay:re_1"}}}


@pytest.mark.parametrize("reread,expected", [
    ({"checkout_id": "chk_1", "payment_ref": "examplepay:gw_1"}, ("apply", "pay_1")),
    ({"checkout_id": "chk_1", "session_ref": "examplepay:cs_1"}, ("apply", "pay_1")),
    ({"payment_ref": "examplepay:gw_1"}, ("mismatch", ["pay_1"])),  # metadata lost: never dropped silently
    ({"checkout_id": "chk_9", "payment_ref": "examplepay:gw_1"}, ("mismatch", ["pay_1"])),  # conflicting metadata
    ({"payment_ref": "examplepay:gw_7", "refund_refs": ["examplepay:re_1"]}, ("mismatch", ["pay_1"])),
    ({"checkout_id": "chk_1", "payment_ref": "examplepay:gw_7"}, ("apply", "pay_1")),  # payer retry on the session
    ({"payment_ref": "examplepay:gw_8"}, ("ignore", None)),  # the company's other sales
    ({"checkout_id": "chk_x", "payment_ref": "examplepay:gw_8"}, ("ignore", None)),
], ids=["checkout-and-ref", "session-ref", "missing-metadata", "conflicting-metadata", "known-refund-ref",
        "checkout-with-unknown-ref", "other-sale", "unknown-checkout-unknown-ref"])
def test_correlation_by_stored_refs(reread, expected):
    """#393 rounds 3 and 4 Medium 1: a result whose stored ref matches a Seshna payment is never ignored."""
    assert correlate(reread, _STORED) == expected


def test_correlation_reports_every_matched_payment():
    """#393 re-check D4: a checkout id of one payment plus a ref stored for another is a mismatch on both."""
    stored = _STORED | {"pay_2": {"connection": "con_1", "checkout_id": "chk_2", "refs": {"examplepay:re_2"}}}
    assert correlate({"checkout_id": "chk_1", "refund_refs": ["examplepay:re_2"]}, stored) == ("mismatch", ["pay_1", "pay_2"])


def test_a_reversal_matching_two_payments_is_held_not_applied_to_the_first():
    """#393 round 5 Medium 1: the first record processed must not consume a refund key that may belong to another."""
    stored = _STORED | {"pay_2": {"connection": "con_1", "checkout_id": "chk_2", "refs": {"examplepay:re_2"}}}
    both = {"checkout_id": "chk_1", "refund_refs": ["examplepay:re_2"]}
    assert correlate(both, stored) == ("mismatch", ["pay_1", "pay_2"])      # alert on every record
    assert reversal_target(both, stored) is None                               # apply to none
    assert reversal_target({"checkout_id": "chk_1", "refund_refs": ["examplepay:re_1"]}, stored) == "pay_1"
    assert reversal_target({"payment_ref": "examplepay:gw_1", "refund_refs": ["examplepay:re_1"]}, stored) == "pay_1"


def test_correlation_ignores_another_connections_refs():
    assert correlate({"payment_ref": "examplepay:gw_1"}, _STORED, connection="con_2") == ("ignore", None)


def test_correlation_rule_is_documented():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    sec = md.split("### 5.4 Status re-read", 1)[1].split("\n### ", 1)[0]
    assert "connection-scoped references Seshna already stored" in sec
    assert "matches no Seshna-originated payment on this connection" in sec
    assert "never dropped silently" in sec
    assert "applies nothing from its refunds, voids or disputes to any of them" in sec
    assert "identifies exactly one record" in sec


def unallocated_balance(net_captured, posted, draft):
    """Section 11: one balance for refund reservations and receipts: net captured minus posted and drafted allocations."""
    return net_captured - posted - draft


def receipt_cap(net_captured, posted, draft, pending, outstanding):
    """A receipt may allocate net captured minus posted minus pending reservations at post time (the draft's own hold is
    not added back, so a reversal that lowers net captured lowers the cap), never more than the links' outstanding."""
    return max(0, min(outstanding, net_captured - posted - pending))


def test_one_balance_before_and_after_the_first_receipt():
    """#393 round 5 Medium 2: capture 100, 60 outstanding. The balance is 40 before the receipt posts and after it."""
    before = unallocated_balance(100, posted=0, draft=60)      # draft holds the 60 for the links
    after = unallocated_balance(100, posted=60, draft=0)       # the receipt posted
    assert before == after == 40
    assert receipt_cap(100, 0, 60, 0, outstanding=60) == 60    # the draft can post what it holds, no more
    assert receipt_cap(100, 0, 60, 40, outstanding=60) == 60   # a 40 refund reservation does not block the 60
    assert receipt_cap(100, 60, 0, 40, outstanding=0) == 0     # after posting nothing is left on the links
    assert receipt_cap(100, 0, 0, 40, outstanding=100) == 60   # no draft yet: the reservation is kept back
    # a refund of the balance is capped by it, before and after
    assert allocation_after(100, 0, 60, post=0, refund=40)[0] == 0
    with pytest.raises(ValueError):
        allocation_after(100, 0, 60, refund=41)


def test_stale_draft_cannot_post_more_than_the_payment_holds():
    """#393 Opus Medium: capture 100, draft 60, external refund 50 leaves net captured 50; the receipt may not post 60."""
    assert receipt_cap(100 - 50, posted=0, draft=60, pending=0, outstanding=60) == 50
    assert receipt_cap(100 - 100, 0, 60, 0, 60) == 0                      # a full refund leaves nothing to post
    assert receipt_cap(100 - 50, 0, 60, 30, 60) == 20                     # pending reservations still come off
    assert receipt_cap(100 - 50, 60, 0, 0, 0) == 0                        # never negative
    for net, draft, outstanding in [(50, 60, 60), (20, 60, 60), (0, 10, 10)]:
        assert receipt_cap(net, 0, draft, 0, outstanding) <= net          # never more than the money held


def draft_amount(net_captured, posted, pending, outstanding):
    """Section 11: every draft, a first draft or a code redraft, is sized by the posting cap: net captured minus posted
    receipts minus pending refund reservations, never more than the links' outstanding."""
    return max(0, min(outstanding, net_captured - posted - pending))


def test_automatic_redraft_is_sized_by_the_posting_cap():
    """#393 fix-check a4b784f6 Medium: capture 100, draft 60, pending reservation 30, external refund 50. The posting cap
    is 20, so the replacement draft is 20 (not min(50, 60) = 50) and it can post."""
    replacement = draft_amount(100 - 50, posted=0, pending=30, outstanding=60)
    assert replacement == 20
    assert replacement <= receipt_cap(100 - 50, 0, replacement, 30, 60)       # the redraft posts
    assert draft_amount(100, 0, 0, 60) == 60                                     # first draft unchanged
    assert draft_amount(100 - 50, 0, 0, 60) == 50
    assert draft_amount(100 - 100, 0, 30, 60) == 0                               # never negative
    for net, posted, pending, outstanding in [(50, 0, 30, 60), (80, 20, 10, 100), (10, 0, 40, 60), (100, 0, 0, 60)]:
        d = draft_amount(net, posted, pending, outstanding)
        assert d <= receipt_cap(net, posted, d, pending, outstanding)           # a code draft is always postable


def resize_code_draft(net_captured, posted, pending, outstanding):
    """Section 11: after any change to net captured or the pending reservations the open code draft is replaced at
    the lesser of the posting cap and the links' outstanding balances; zero voids it (None)."""
    amount = draft_amount(net_captured, posted, pending, outstanding)
    return amount or None


def test_released_reservation_resizes_the_capped_draft_and_strands_nothing():
    """#393 Sam 19:19Z: capture 100, 60 outstanding, reservation 30, external refund 50: redraft 20. The 30 is released
    (`payment.refund_failed`): the cap is 50 and the draft becomes 50, so no money sits off the links."""
    assert resize_code_draft(100 - 50, 0, 30, 60) == 20
    assert resize_code_draft(100 - 50, 0, 0, 60) == 50           # reservation released
    assert resize_code_draft(100, 0, 0, 60) == 60                 # capped by the links, the rest stays unallocated
    assert resize_code_draft(100 - 100, 0, 0, 60) is None         # cap 0 voids, no replacement
    assert resize_code_draft(100 - 50, 0, 50, 60) is None
    for net, posted, pending, outstanding in [(50, 0, 30, 60), (50, 0, 0, 60), (80, 20, 10, 100), (10, 0, 40, 60)]:
        d = resize_code_draft(net, posted, pending, outstanding) or 0
        # the draft is as large as the cap allows and still postable
        assert d == max(0, min(outstanding, net - posted - pending))
        assert d <= receipt_cap(net, posted, d, pending, outstanding)
        # what the draft does not hold is the unallocated balance, never negative, never lost
        assert unallocated_balance(net, posted, d) == net - posted - d >= 0


def test_released_reservation_resize_and_manual_allocation_are_documented():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    assert "a reservation released by `payment.refund_failed` (which raises the cap)" in md
    assert "a cap of zero voids it and no replacement is made" in md
    assert "so the freed amount is never left unallocated by a draft that was capped while the reservation held it" in md
    assert "every post, reservation and release runs under the same payment lock" in md
    assert "is not re-sized by code" in md and "a released reservation returns its amount to the unallocated balance" in md


def release_with_no_open_draft(net_captured, posted, pending, outstanding, state="captured", held=False):
    """Section 11, release with no open draft (#393 Sam fix-check 165543c0): after the capped draft posted or was voided,
    a released reservation on a `captured` or `refunded_partial` payment gives (new code draft or None, state). The
    over-collection test is the first draft's: net captured minus posted receipts above outstanding, without pending."""
    if held:                                         # PAY-DATA-001: no code draft, a human allocates
        return None, state
    cap = max(0, net_captured - posted - pending)
    draft = min(cap, outstanding)
    if net_captured - posted > outstanding:
        state = "unallocated"
    return draft or None, state


def test_release_after_the_capped_draft_posted_or_was_voided():
    """Capture 100 against 100 outstanding, reserve 30, external refund 20: the capped draft of 50 posts. Releasing the
    30 frees money that no draft holds; code drafts it, so it never sits off the links."""
    net, pending = 100 - 20, 30
    first = draft_amount(net, 0, pending, 100)
    assert first == 50 and first <= receipt_cap(net, 0, first, pending, 100)
    posted = first                                                     # the capped draft posts
    rp = "refunded_partial"                                            # the external refund of 20
    assert release_with_no_open_draft(net, posted, 0, 100 - posted, rp) == (30, rp)
    d, _ = release_with_no_open_draft(net, posted, 0, 100 - posted, rp)
    assert d <= receipt_cap(net, posted, d, 0, 100 - posted)           # the new draft posts
    assert unallocated_balance(net, posted + d, 0) == 0                # nothing stranded
    # external refund 70: the cap is 0, the draft is voided; release gives a draft of 30
    assert resize_code_draft(100 - 70, 0, 30, 100) is None
    assert release_with_no_open_draft(100 - 70, 0, 0, 100, rp) == (30, rp)
    # links settled elsewhere meanwhile: no draft, the freed money moves the payment to `unallocated`
    assert release_with_no_open_draft(net, posted, 0, 0, rp) == (None, "unallocated")
    # links can take only part: draft what they take, the rest is the unallocated balance
    assert release_with_no_open_draft(net, posted, 0, 10, rp) == (10, "unallocated")
    assert unallocated_balance(net, posted, 10) == 20
    # another reservation still pending: cap 0 makes no draft; a partial cap drafts what it allows
    assert release_with_no_open_draft(net, posted, 30, 50, rp) == (None, rp)
    assert release_with_no_open_draft(net, posted, 10, 50, rp) == (20, rp)
    assert unallocated_balance(net, posted, 20) == 10 and refundable_unallocated(net, posted, 20, 10) == 0
    # one over-collection measure: capture 100, outstanding 80, 30 reserved is over-collected however the cap stands
    assert release_with_no_open_draft(100, 0, 30, 80) == (70, "unallocated")
    assert release_with_no_open_draft(100, 0, 0, 80) == (80, "unallocated")
    # a payment held by PAY-DATA-001 gets no code draft
    assert release_with_no_open_draft(net, posted, 0, 50, rp, held=True) == (None, rp)


def refundable_unallocated(net_captured, posted, draft, pending):
    """Section 4.2: a basis `unallocated` refund may take the unallocated balance minus pending reservations."""
    return unallocated_balance(net_captured, posted, draft) - pending


def test_over_collection_test_and_unallocated_balance_are_distinct():
    """#393 Sam fix-check 81381f76 Medium: the over-collection test (net captured minus posted receipts above the links'
    outstanding) only decides the state; the balance stays net captured minus posted and drafted allocations. Capture
    100, outstanding 80, 30 reserved: the excess is 20 but the draft is 70, so the balance is 30, of which nothing is
    refundable on basis `unallocated` while the 30 is reserved. After the release the draft is 80 and the balance 20."""
    draft, state = release_with_no_open_draft(100, 0, 30, 80)
    assert (draft, state) == (70, "unallocated")
    excess = max(0, 100 - 0 - 80)                                      # the state test only
    assert excess == 20 and unallocated_balance(100, 0, draft) == excess + 10   # the balance, section 11
    assert refundable_unallocated(100, 0, draft, 30) == 0              # 4.2: nothing refundable while reserved
    draft, state = release_with_no_open_draft(100, 0, 0, 80)
    assert (draft, state) == (80, "unallocated")
    assert unallocated_balance(100, 0, draft) == 20 == refundable_unallocated(100, 0, draft, 0)
    # over a grid: the balance is never below the excess, equals it only with no reservation capping the draft, and
    # the 4.2 refundable amount is max(0, excess - pending), so an `unallocated` refund never takes reserved money
    for net in range(0, 121, 10):
        for posted in range(0, net + 1, 10):
            for pending in range(0, net - posted + 1, 10):
                for outstanding in range(0, 121, 10):
                    d = draft_amount(net, posted, pending, outstanding)
                    excess = max(0, net - posted - outstanding)
                    bal = unallocated_balance(net, posted, d)
                    assert bal >= excess
                    if d == outstanding or pending == 0:
                        assert bal == excess
                    assert max(0, refundable_unallocated(net, posted, d, pending)) == max(0, excess - pending)


def test_over_collection_does_not_redefine_the_balance():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    for gone in ("the excess is then the unallocated balance", "and the excess is the unallocated balance",
                 "the excess becomes the unallocated balance", "so the balance is the excess only"):
        assert gone not in md
    sec = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "The over-collection test only decides the state; it never sets the balance" in sec
    assert "the draft is 70 and the balance 30" in sec and "the draft is 80 and the balance 20" in sec
    table = md.split("### 5.6 States and transitions", 1)[1].split("\n### ", 1)[0]
    assert "the unallocated balance stays as section 11 defines it" in table
    assert "the receipt draft keeps the rest for the links" not in table
    assert "the receipt draft holds for the links what the posting cap allows (section 11)" in table
    assert "while a code draft is open (or has just posted) with no pending reservation, the balance is only the excess" in sec


def test_release_with_no_open_draft_is_documented():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    sec = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "**Release with no open draft.**" in sec
    assert "code makes a new code draft in the same transaction at the lesser of the new posting cap" in sec
    assert "the payment moves to `unallocated` (`over_collected`, 5.6)" in sec
    assert "measured without pending reservations" in sec and "On a payment held by `PAY-DATA-001` code makes no draft" in sec
    table = md.split("### 5.6 States and transitions", 1)[1].split("\n### ", 1)[0]
    assert "after a released refund reservation with no open draft, net captured minus posted receipts is above" in table
    assert "When a release finds no open draft" in md


def test_draft_sizing_rule_is_documented():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    sec = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "The draft allocates the lesser of the net captured amount and" not in sec
    assert "Every draft, the first and any redraft by code, allocates the lesser of the posting cap" in sec
    assert "redrafted by code at the posting cap" in sec
    assert "a redraft below net captured is never an R3 exact match, so it posts as R4" in sec


def allocation_after(captured, refunded, allocated, pending=0, post=0, refund=0):
    """Section 11 reference for DSC-023: the unallocated balance is net captured minus posted allocations; a posting
    or an `unallocated`-basis refund is capped by it. Returns (new balance, state)."""
    available = captured - refunded - allocated
    if post > available - pending or refund > available - pending:
        raise ValueError("PAY-REFUND-001" if refund else "PAY-AMT-001")
    balance = available - post - refund
    refunded, allocated = refunded + refund, allocated + post
    if balance:
        return balance, "unallocated"
    if allocated == 0:
        return 0, "refunded"
    return 0, "refunded_partial" if refunded else "captured"


@pytest.mark.parametrize("args,expected", [
    ((10000, 0, 0, 0, 10000, 0), (0, "captured")),
    ((10000, 0, 0, 0, 6000, 0), (4000, "unallocated")),
    ((10000, 0, 6000, 0, 0, 4000), (0, "refunded_partial")),  # residual refunded, money still allocated
    ((10000, 0, 0, 0, 0, 10000), (0, "refunded")),
    ((10000, 3000, 0, 0, 7000, 0), (0, "refunded_partial")),
    ((10000, 0, 6000, 0, 4000, 0), (0, "captured")),
])
def test_unallocated_balance_and_state(args, expected):
    """#393 rounds 3 and 4 Medium 2: allocations reduce the balance; zero with money allocated is not `refunded`."""
    assert allocation_after(*args) == expected


@pytest.mark.parametrize("args", [(10000, 0, 6000, 0, 5000, 0), (10000, 0, 6000, 0, 0, 5000), (10000, 0, 6000, 1000, 0, 4000),
                                  (10000, 0, 6000, 4000, 4000, 0)])  # a receipt is capped net of pending refund reservations
def test_unallocated_balance_caps_postings_and_refunds(args):
    with pytest.raises(ValueError):
        allocation_after(*args)


def test_allocation_balance_is_documented():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    assert "The allocated total equals captured minus refunded" not in md
    sec = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "**Unallocated balance.**" in sec and "posted receipts plus the open receipt draft's allocation" in sec
    assert "a balance of 40 both before the first receipt" in sec
    states = md.split("### 5.6 States and transitions", 1)[1].split("\n### ", 1)[0]
    assert "`refunded_partial` when it reaches zero with money still allocated" in states


def test_fingerprint_recompute_names_the_staging_service():
    """#393 round 4 Low 4: only the staging service holds the fingerprint key, so it recomputes at apply."""
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    sec = md.split("### 4.4 Connect", 1)[1].split("\n## ", 1)[0]
    assert "the staging service recomputes each fingerprint" in sec


def mismatch_outcome(state, money_captured, money_moved=False, gateway_status=None, matches=1):
    """Section 5.4 reference for DSC-023: where a mismatch on a known payment goes.

    Before money settled on it (`created`, `authorised`, `failed`, `expired`, `cancelled`) the payment moves to
    `unallocated` when money was captured; a payment already `captured`, `refunded_partial`, `unallocated`,
    `refunded` or `voided` keeps its state and a human is alerted. With no money captured it keeps its last verified
    state, except that an `authorised` payment the gateway shows voided or expired records that verified move."""
    if matches > 1 and (money_moved or (state == "authorised" and gateway_status in ("voided", "expired"))):
        return (state, "held_until_one_record_is_identified")             # 5.4 Correlation: nothing applied to any of them
    if money_moved and state in ("captured", "refunded_partial", "unallocated"):
        return (state, "refund_void_or_dispute_applied_by_its_own_key")   # the money has moved: still applied (5.5, 5.6)
    if state in ("captured", "refunded_partial", "unallocated", "refunded", "voided"):
        return (state, "payment.reconciliation_mismatch")
    if money_captured:
        return ("unallocated", "payment.held_unallocated")
    if state == "authorised" and gateway_status in ("voided", "expired"):
        return (gateway_status, "payment.reconciliation_mismatch")      # verified, no money at stake: recorded, and flagged
    return (state, "payment.reconciliation_mismatch")


@pytest.mark.parametrize("state,money,expected", [
    ("created", True, ("unallocated", "payment.held_unallocated")),
    ("authorised", True, ("unallocated", "payment.held_unallocated")),
    ("created", False, ("created", "payment.reconciliation_mismatch")),
    ("captured", True, ("captured", "payment.reconciliation_mismatch")),
    ("refunded_partial", True, ("refunded_partial", "payment.reconciliation_mismatch")),
    ("unallocated", True, ("unallocated", "payment.reconciliation_mismatch")),
    ("refunded", True, ("refunded", "payment.reconciliation_mismatch")),
    ("voided", False, ("voided", "payment.reconciliation_mismatch")),
    ("failed", False, ("failed", "payment.reconciliation_mismatch")),
    ("expired", False, ("expired", "payment.reconciliation_mismatch")),
    ("cancelled", False, ("cancelled", "payment.reconciliation_mismatch")),
    # #393 round 5 Low 2: funds captured on a payment that was failed, expired or cancelled are held, not left in that state
    ("failed", True, ("unallocated", "payment.held_unallocated")),
    ("expired", True, ("unallocated", "payment.held_unallocated")),
    ("cancelled", True, ("unallocated", "payment.held_unallocated")),
])
def test_mismatch_on_a_settled_payment_keeps_its_state(state, money, expected):
    assert mismatch_outcome(state, money) == expected


@pytest.mark.parametrize("gateway_status", ("voided", "expired"))
def test_a_verified_void_from_authorised_is_recorded_with_the_mismatch(gateway_status):
    """#393 round 5 Medium 3: an authorised payment with bad metadata that the gateway voided is not left authorised."""
    assert mismatch_outcome("authorised", False, gateway_status=gateway_status) == (gateway_status, "payment.reconciliation_mismatch")
    assert mismatch_outcome("authorised", False) == ("authorised", "payment.reconciliation_mismatch")   # nothing new: stays
    assert mismatch_outcome("created", False, gateway_status="voided") == ("created", "payment.reconciliation_mismatch")  # not a legal move


def test_authorised_void_is_held_when_the_result_matches_two_payments():
    """#393 Opus Low: one re-read matching two authorised payments voids neither."""
    assert mismatch_outcome("authorised", False, gateway_status="voided", matches=2) == ("authorised", "held_until_one_record_is_identified")
    assert mismatch_outcome("captured", True, money_moved=True, matches=2)[0] == "captured"
    assert mismatch_outcome("authorised", False, gateway_status="voided", matches=1) == ("voided", "payment.reconciliation_mismatch")


def test_authorised_void_exception_is_documented():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    rr = md.split("### 5.4 Status re-read", 1)[1].split("\n### ", 1)[0]
    assert "an `authorised` payment voided or expired with nothing captured" in rr
    assert "The exception does not apply when the result matches more than one payment" in rr
    sec = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "never raised by what its own draft held earlier" in sec and "revalidates the open draft" in sec


@pytest.mark.parametrize("state", ("captured", "refunded_partial", "unallocated"))
def test_a_refund_void_or_dispute_on_a_mismatched_payment_is_still_applied(state):
    """#393 re-check D2: an `amount_mismatch` payment re-reads as a mismatch every time; the money still moved."""
    assert mismatch_outcome(state, True, money_moved=True)[1] == "refund_void_or_dispute_applied_by_its_own_key"


def test_mismatch_and_balance_follow_up_is_documented():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    rr = md.split("### 5.4 Status re-read", 1)[1].split("\n### ", 1)[0]
    assert "checkout_id` of the re-read payment object" in rr
    assert "keeps its state and no capture or allocation is applied" in rr
    assert "a new gateway refund id, void or lost dispute found on it is still applied by its own key" in rr
    states = md.split("### 5.6 States and transitions", 1)[1].split("\n### ", 1)[0]
    assert "the receipt draft finds the net captured amount above the links' outstanding balances" in states
    sec = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "never below zero" in sec and "already allocated" in sec
    assert "lowercase" in md.split("## 1. Ground rules", 1)[1].split("\n## ", 1)[0]


def test_record_id_uuid_is_lowercase():
    """Advisor nit: uniqueItems compares strings, so a record id UUID must be lowercase to make case duplicates visible."""
    links = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/links"})
    u = str(uuid.uuid4())
    assert links.is_valid([{"entity": "sales_invoice", "id": u}])
    assert not links.is_valid([{"entity": "sales_invoice", "id": u.upper()}])


def test_zero_balance_state_rule_is_one_rule():
    """Re-check of #393: the 5.6 row and section 11 agree: `refunded` only when net captured is zero."""
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    states = md.split("### 5.6 States and transitions", 1)[1].split("\n### ", 1)[0]
    assert "`refunded` if nothing was ever allocated" not in states
    assert "`refunded` when net captured is then zero" in states


def test_data_rule_names_any_first_digit_and_events_row_covers_settled_mismatch():
    assert "starting 2 to 6" not in SCHEMA["description"] + json.dumps(SCHEMA)
    ev = (C / "events.md").read_text(encoding="utf-8")
    row = next(l for l in ev.splitlines() if l.startswith("| `payment.reconciliation_mismatch`"))
    assert "already settled" in row


def test_a_trailing_newline_never_passes_an_id_pattern():
    """#393 re-check D3: Python re.search lets `$` match before a final LF, which would defeat uniqueItems on links."""
    u = str(uuid.uuid4())
    links = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/links"})
    assert not links.is_valid([{"entity": "sales_invoice", "id": u + "\n"}])
    assert not links.is_valid([{"entity": "sales_invoice", "id": ulid() + "\n"}])
    ref = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/ref"})
    assert ref.is_valid(u) and not ref.is_valid(u + "\n") and not ref.is_valid(ulid() + "\n")


def test_receipt_cap_is_net_of_pending_refund_reservations_in_the_contract():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    sec = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "A receipt allocates at most net captured minus posted receipts minus pending refund reservations" in sec


def test_a_ulid_above_the_128_bit_ceiling_is_refused_everywhere():
    """#393 round 5 Low 1: a ULID's first character is 0 to 7; `8ZZZ...` would not fit 128 bits."""
    big = "8" + "Z" * 25
    top = "7" + "Z" * 25
    links = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/links"})
    ref_if = SCHEMA["$defs"]["ref"]["if"]["pattern"]
    assert re.search(ref_if, top) and not re.search(ref_if, big)   # the ULID branch of `ref`; other keys take the generic branch
    assert Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/ref"}).is_valid(big)   # accepted as an opaque key by intent (Eldon, #393 L1); only record_id guarantees 128 bits
    assert links.is_valid([{"entity": "sales_invoice", "id": top}]) and not links.is_valid([{"entity": "sales_invoice", "id": big}])
    ev = (C.parent / "services/blueprint/events/schemas/data.payment.schema.json").read_text(encoding="utf-8")
    assert "[0-9A-HJKMNP-TV-Z]{26}" not in ev and "[0-7][0-9A-HJKMNP-TV-Z]{25}" in ev


# ---- #393 Fable read of the delta (item 3): a held reversal sets a reversal hold --------------------------------

def hold_check(action, flags):
    """Sections 4.1, 4.2, 5.4, 11: what a payment refuses at execution time, under the payment lock. `flags` holds
    `dispute_open` and `reversal_hold` (a reversal that may belong to this payment is held, 5.4 Correlation). Names:
    "reversal hold" is not the `PAY-DATA-001` held payment. Returns None or the refusal code."""
    if action in ("refund", "void") and (flags.get("dispute_open") or flags.get("reversal_hold")):
        return "PAY-STATE-001"
    if action in ("post_receipt", "manual_allocation") and flags.get("reversal_hold"):
        return "PAY-STATE-001"
    return None


def hold_on_multi_match(matched, kind):
    """5.4 Correlation: a refund, void or dispute that matches several payments sets the reversal hold on every one,
    lowers no balance and consumes no apply key; a single match is applied by its own key."""
    if len(matched) > 1:
        return {pid: {"reversal_hold": True, "balance_changed": False, "apply_key_consumed": False} for pid in matched}
    return {}


def hold_alerts(age_hours, resolved=False):
    """5.7: a reversal hold still unresolved raises a second alert to Finance and the Owner at 24 hours and a third
    at 72 hours (design values, the same figures as the pending-refund and authorised alerts)."""
    if resolved:
        return []
    return [a for h, a in ((24, "second_alert"), (72, "third_alert")) if age_hours >= h]


def resolve_hold(holds, ref, chosen=None, reread_ids=()):
    """5.4: `holds` maps a held reversal's gateway object ref to the payments it matched (the hold is kept per held
    reversal). The hold on `ref` ends when a later re-read identifies exactly one matched payment, or an AP-PAY-06
    human picks one of them. The reversal is applied once, by that payment's key, and only that reversal's hold is
    removed; every other held reversal is untouched. Returns (remaining holds, payment the reversal was applied to)."""
    matched = holds[ref]
    target = None
    if len(reread_ids) == 1 and reread_ids[0] in matched:
        target = reread_ids[0]
    elif chosen in matched:
        target = chosen
    if target is None:
        return dict(holds), None
    return {r: p for r, p in holds.items() if r != ref}, target


def hold_flags(holds, pid):
    """A payment is held while any held reversal still matches it."""
    return {"reversal_hold": any(pid in matched for matched in holds.values())}


def set_hold(holds, ref, matched, kind):
    """5.4 Correlation: a multi-match reversal adds its own entry; nothing else changes."""
    if hold_on_multi_match(matched, kind):
        holds = {**holds, ref: list(matched)}
    return holds


@pytest.mark.parametrize("kind", ("refund", "void", "dispute"))
def test_a_reversal_matching_two_payments_sets_a_hold_on_both_and_lowers_nothing(kind):
    holds = hold_on_multi_match(["pay_1", "pay_2"], kind)
    assert set(holds) == {"pay_1", "pay_2"}
    assert all(h == {"reversal_hold": True, "balance_changed": False, "apply_key_consumed": False} for h in holds.values())
    assert hold_on_multi_match(["pay_1"], kind) == {}


@pytest.mark.parametrize("action", ("refund", "void", "post_receipt", "manual_allocation"))
def test_a_payment_with_a_reversal_hold_refuses_refunds_voids_and_receipt_posts(action):
    """Gap 1 and 2: both payments stay refused while a chargeback may be open on one of them, an R3 receipt included."""
    assert hold_check(action, {"reversal_hold": True}) == "PAY-STATE-001"
    assert hold_check(action, {}) is None


def test_a_dispute_held_on_two_payments_blocks_refunds_on_both():
    """A dispute opening that matched two payments sets no dispute flag; the hold must still stop a double loss."""
    flags = hold_on_multi_match(["pay_1", "pay_2"], "dispute")
    assert hold_check("refund", flags["pay_1"]) == hold_check("refund", flags["pay_2"]) == "PAY-STATE-001"


def test_the_hold_is_checked_at_execution_not_only_when_the_request_is_made():
    """An R4 approval granted before the hold must not run after it: the check is made at execution, under the lock."""
    approved_before_hold = {"action": "refund", "approval": "granted"}
    assert hold_check(approved_before_hold["action"], {"reversal_hold": True}) == "PAY-STATE-001"


@pytest.mark.parametrize("age,expected", [(0, []), (23, []), (24, ["second_alert"]), (71, ["second_alert"]),
                                          (72, ["second_alert", "third_alert"]), (500, ["second_alert", "third_alert"])])
def test_an_unresolved_reversal_hold_alerts_again_at_24_and_72_hours(age, expected):
    assert hold_alerts(age) == expected
    assert hold_alerts(age, resolved=True) == []


def test_a_hold_is_resolved_by_one_record_or_by_a_named_human_and_clears_only_that_reversal():
    holds = set_hold({}, "re_1", ["pay_1", "pay_2"], "refund")
    assert resolve_hold(holds, "re_1", reread_ids=["pay_2"]) == ({}, "pay_2")
    assert resolve_hold(holds, "re_1", chosen="pay_1") == ({}, "pay_1")
    assert resolve_hold(holds, "re_1", reread_ids=["pay_1", "pay_2"]) == (holds, None)
    assert resolve_hold(holds, "re_1", chosen="pay_9") == (holds, None)      # not one of the matched payments


def test_two_held_reversals_on_one_payment_keep_it_held_until_both_are_resolved():
    """#393 Fable recheck item 6: a second partial refund on the same conflicting pair is its own held reversal (own
    apply key, 5.5). Resolving the first must not release the payments: an R3 receipt could post refunded money."""
    holds = set_hold({}, "re_1", ["pay_1", "pay_2"], "refund")
    holds = set_hold(holds, "re_2", ["pay_1", "pay_2"], "refund")
    assert set(holds) == {"re_1", "re_2"}
    after_first, applied = resolve_hold(holds, "re_1", chosen="pay_1")
    assert applied == "pay_1" and set(after_first) == {"re_2"}
    for pid in ("pay_1", "pay_2"):
        for action in ("refund", "void", "post_receipt", "manual_allocation"):
            assert hold_check(action, hold_flags(after_first, pid)) == "PAY-STATE-001", (pid, action)
    after_both, applied = resolve_hold(after_first, "re_2", reread_ids=["pay_2"])
    assert applied == "pay_2" and after_both == {}
    for pid in ("pay_1", "pay_2"):
        assert hold_check("post_receipt", hold_flags(after_both, pid)) is None


def test_a_held_reversal_matching_only_some_payments_holds_only_those():
    holds = set_hold({}, "re_1", ["pay_1", "pay_2"], "dispute")
    holds = set_hold(holds, "re_3", ["pay_1", "pay_3"], "void")
    after, _ = resolve_hold(holds, "re_1", chosen="pay_2")
    assert hold_flags(after, "pay_1")["reversal_hold"] and hold_flags(after, "pay_3")["reversal_hold"]
    assert not hold_flags(after, "pay_2")["reversal_hold"]


def test_a_single_match_result_sets_no_hold():
    """5.4: a result that identifies the payment alone is applied by its own key and holds nothing."""
    assert set_hold({}, "re_1", ["pay_1"], "refund") == {}


def test_reversal_hold_is_documented():
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    rr = md.split("### 5.4 Status re-read", 1)[1].split("\n### ", 1)[0]
    for phrase in ("reversal hold", "refuses new refunds, voids and receipt posts", "checked at execution, under the payment lock",
                   "AP-PAY-06", "lowers no balance"):
        assert phrase in rr, phrase
    sweep = md.split("### 5.7 Sweep for missed webhooks", 1)[1].split("\n## ", 1)[0]
    assert "reversal hold" in sweep and "24 hours" in sweep and "72 hours" in sweep
    s4 = md.split("## 4. Refund, void and connect", 1)[1].split("\n## ", 1)[0]
    assert "reversal hold" in s4 and "AP-PAY-06" in s4
    table = (C.parent / "docs" / "security" / "action-policy-table.md").read_text(encoding="utf-8")
    row = next(line for line in table.splitlines() if line.startswith("| AP-PAY-06"))
    assert "R4" in row and "Not allowed, not even a draft" in row
    cells = [c.strip() for c in row.strip().strip("|").split("|")]
    assert "SOD-DIFF" in cells[8] and "SOD-NOT-AGENT-OWNER" in cells[8] and "no fallback" in cells[8]   # separation
    assert cells[-1] == "Not allowed"                                                                   # break-glass
    binding = next(line for line in md.split("### 4.3 Approval binding", 1)[1].splitlines() if line.startswith("- AP-PAY-06"))
    assert "gateway object ref" in binding and "every matched payment id with its revision" in binding and "chosen payment id" in binding
    assert "kept per held reversal" in rr and "any held reversal still matches it" in rr
    sec11 = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "reversal hold" in sec11


def test_authorised_void_with_a_foreign_checkout_id_is_recorded_but_alerts():
    """#393 Fable item 4 (DSC-023 vector): the gateway voided an authorised payment, its re-read names another checkout.
    One match only: the move is recorded and the mismatch alert is raised; with two matches nothing moves."""
    reread = {"checkout_id": "chk_9", "payment_ref": "examplepay:gw_1"}
    assert correlate(reread, _STORED) == ("mismatch", ["pay_1"])
    assert mismatch_outcome("authorised", False, gateway_status="voided", matches=1) == ("voided", "payment.reconciliation_mismatch")
    assert mismatch_outcome("authorised", False, gateway_status="expired", matches=1) == ("expired", "payment.reconciliation_mismatch")
    assert mismatch_outcome("authorised", False, gateway_status="voided", matches=2) == ("authorised", "held_until_one_record_is_identified")


def test_credit_note_refund_does_not_reduce_posted_receipts_until_the_partner_decides():
    """#393 Fable item 6 (open question for the partner): capture 100, 60 posted, credit-note refund 30. Posted
    receipts stay 60, so the balance is net captured 70 minus 60 = 10, though 40 is surplus. That strands 30 and
    never over-refunds or over-posts (fails closed). DSC-023 builds this reading until the partner answers."""
    assert unallocated_balance(100 - 30, posted=60, draft=0) == 10
    md = (C / "connector-payments.md").read_text(encoding="utf-8")
    sec = md.split("## 11. Ledger posting", 1)[1].split("\n## ", 1)[0]
    assert "credit-note refund does not reduce posted receipts" in sec and "open question for the partner" in sec
