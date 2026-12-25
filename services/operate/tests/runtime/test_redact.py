"""PLT-041 (Tier 3): the deterministic PD redaction step and the fake port's use of it (contracts/model-call.md 0.4.0).
Fixtures are synthetic. Every doubt must leave the item PD."""
import copy
import json
import re
import sys
import time
import unicodedata
import uuid
from types import MappingProxyType

import pytest

from runtime import redact as redact_mod

from runtime.model_call_fake import SCHEMA_PATH, FakeModelCallPort, ModelCallRefused
from runtime.redact import Num, RedactionRefused, find_identifiers, redact_item, redact_json, verify_redacted
from test_model_call_fake import PRINCIPAL, REQ, registry, valid

P = "order_summary.v1"


def item(text, **kw):
    d = {"content_id": "d_so1", "trust": "untrusted", "role": "tool", "turn": 1, "text": text, "data_class": "C2",
         "source": "tool:sales_order.get audit:aud_1", "transform": "parse", "flags": ["pd"]}
    d.update(kw)
    return d


def refuses(text, reason, profile=P):
    with pytest.raises(RedactionRefused) as ei:
        redact_json(text, profile)
    assert ei.value.reason == reason, (text, ei.value.reason)


def test_keeps_only_profile_fields_drops_the_rest_unread_and_is_deterministic():
    t = '{"total": 10.5, "customer_name": "Fatima Z", "phone": "0551234567", "status": "paid", "currency": "SAR"}'
    out = redact_json(t, P)
    assert out == '{"currency":"SAR","status":"paid","total":10.5}'
    assert redact_json(t, P) == out == redact_json(json.dumps(json.loads(t)), P)


def test_item_lineage_flags_and_unchanged_class_and_trust():
    src = item('{"status":"paid","name":"Ali"}', parents=["x"])
    out = redact_item(src, P, "d_so1_r")
    assert out["transform"] == "redact" and out["parents"] == ["x", "d_so1"] and out["flags"] == ["pd_none"]
    assert out["data_class"] == "C2" and out["trust"] == "untrusted" and out["content_id"] == "d_so1_r"
    assert out["source"].endswith(" redact:" + P) and "Ali" not in json.dumps(out)
    assert verify_redacted(out)
    assert src["flags"] == ["pd"] and src["content_id"] == "d_so1", "the source is not changed"
    again = redact_item(out, P, "d_so1_rr")                    # redacting twice never stacks the profile tag
    assert again["source"].count("redact:") == 1


@pytest.mark.parametrize("text,reason", [
    ("Customer Fatima ordered 3 pens", "not_json"),                      # free text is never cleared
    ("[1, 2]", "untyped_value"), ("3", "untyped_value"),                 # no arrays or bare scalars
    ('{"status": "paid", "status": "open"}', "duplicate_key"),
    ('{"total": 9.66512345e11}', "bad_number"), ('{"total": NaN}', "bad_number"),
    ('{"total": 99999999999999999999}', "bad_number"),
    ('{"total": 966512345678}', "residual_identifier"),                  # long digit run as a number
    ('{"status": "Fatima"}', "untyped_value"),                           # a free string is not in the closed set
    ('{"status": ["paid"]}', "untyped_value"), ('{"total": "10"}', "untyped_value"),
    ('{"total": true}', "untyped_value"), ('{"due_date": "2026-01-01T10:00"}', "untyped_value"),
    ('{"id_ref": "a@b.co"}', "untyped_value"), ('{"id_ref": "ali_7"}', "untyped_value"),
    ('{"id_ref": "ord_55123456"}', "untyped_value"), ('{"total": 55123456}', "residual_identifier"),
    ('{"due_date": "5512-34-56"}', "untyped_value"), ('{"due_date": "2026-02-30"}', "untyped_value"),
])
def test_refusals_leave_pd(text, reason):
    refuses(text, reason)


def test_unknown_profile_and_oversize_and_depth():
    refuses("{}", "unknown_profile", profile="payroll.v9")
    refuses('{"total": 1, "x": "' + "a" * 70_000 + '"}', "too_large")
    refuses("{" * 5000, "not_json")


@pytest.mark.parametrize("s,kinds", [
    ("mail ali@example.com", ["email"]), ("ali＠example.com", ["email"]),                  # fullwidth at-sign
    ("SA03 8000 0000 6080 1016 7519", ["iban"]), ("sa0380000000608010167519", ["iban"]),
    ("0551234567", ["digits"]), ("055 123 4567 8", ["digits"]), ("055-123-45-678", ["digits"]),
    ("٠٥٥١٢٣٤٥٦٧٨", ["digits"]), ("۰۵۵۱۲۳۴۵۶۷۸", ["digits"]),                                 # Arabic-Indic digits
    ("784-1990-1234567-1", ["digits"]), ("+966551234", ["phone"]), ("4111 1111 1111 1111", ["digits"]),
    ("12345678901234", ["digits"]), ("1 2 3 4 5 6 7 8 9 0", ["digits"]),
    ("55123456", ["digits"]), ("5512.3456", ["digits"]),                                  # 8-digit local mobiles
    ("paid", []), ("order 42", [])])   # a date is checked by its own type, not here
def test_identifier_shapes(s, kinds):
    found = find_identifiers(s)
    assert set(kinds) <= set(found) and bool(found) == bool(kinds)


def test_numbers_hiding_digits_are_refused_by_raw_token():
    refuses('{"total": 5.0e5}', "bad_number")
    refuses('{"line_count": 1234567890}', "residual_identifier")
    assert redact_json('{"line_count": 12, "total": 1234.56}', P) == '{"line_count":12,"total":1234.56}'


def test_nested_profile_and_zero_width_split_are_handled(monkeypatch):
    monkeypatch.setattr(redact_mod, "PROFILES", MappingProxyType(
        {"t.v1": MappingProxyType({"order": MappingProxyType({"total": Num(0, 9, 0), "status": frozenset({"paid"})})})}))
    assert redact_json('{"order": {"total": 1, "name": "x"}, "n": 1}', "t.v1") == '{"order":{"total":1}}'
    refuses('{"order": 1}', "untyped_value", profile="t.v1")
    refuses('{"order": {"status": "pa​id"}}', "untyped_value", profile="t.v1")   # zero-width char: not in set


def test_profiles_are_read_only():
    with pytest.raises(TypeError):
        redact_mod.PROFILES["x"] = {}
    with pytest.raises(TypeError):
        redact_mod.PROFILES[P]["total"] = "bool"


def test_ref_spec_accepts_internal_references_only():
    assert redact_json('{"id_ref": "ord_1042"}', P) == '{"id_ref":"ord_1042"}'
    refuses('{"id_ref": "paid"}', "untyped_value")


def test_numeric_identifier_in_a_dropped_field_refuses():
    refuses('{"status": "paid", "customer_phone": 966551234567}', "residual_identifier")   # strict parse sees dropped keys
    refuses('{"status": "paid", "meta": {"national_id": 1012345678}}', "residual_identifier")


def test_float_with_exponent_in_canonical_form_refuses():
    refuses('{"total": 0.00001}', "bad_number")                       # canonical form is 1e-05
    refuses('{"total": 0.0001}', "untyped_value")                     # not money: more than two decimals


def test_non_list_or_bad_lineage_refuses_instead_of_raising():
    for kw in ({"parents": "d_x"}, {"parents": 5}, {"parents": [1]}, {"flags": "pd"}, {"source": 7}):
        with pytest.raises(RedactionRefused) as ei:
            redact_item(item("{}", **kw), P, "n")
        assert ei.value.reason == "bad_item", kw


def test_output_has_only_the_fixed_fields():
    out = redact_item(item('{"status":"paid"}', extra="x", model="m", content_hash="sha256:" + "0" * 64), P, "d_r")
    assert set(out) <= set(redact_mod.ITEM_FIELDS) and "extra" not in out and "model" not in out


def test_redact_item_rejects_bad_items_and_full_lineage():
    for bad in (item("{}", trust="platform"), {"content_id": "a"}, item("{}", content_id="d_so1")):
        with pytest.raises(RedactionRefused):
            redact_item(bad, P, "d_so1")
    with pytest.raises(RedactionRefused) as ei:
        redact_item(item("{}", parents=[f"p{i}" for i in range(32)]), P, "n")
    assert ei.value.reason == "lineage_full"
    with pytest.raises(RedactionRefused) as ei:
        redact_item(item("{}", flags=[f"f{i}" for i in range(16)]), P, "n")
    assert ei.value.reason == "lineage_full"


def good():
    return redact_item(item('{"status":"paid","total":3}'), P, "d_r")


def test_verify_rejects_forged_or_widened_items():
    assert verify_redacted(good())
    for mut in (lambda o: o.pop("parents"), lambda o: o.update(flags=["pd"]), lambda o: o.update(flags=["pd", "pd_none"]),
                lambda o: o.update(transform="parse"), lambda o: o.update(text='{"total": 3, "name": "Ali"}'),
                lambda o: o.update(text='{"status": "Ali"}'), lambda o: o.update(text='{"total": 3,"status":"paid"}'),
                lambda o: o.update(source="tool:x"), lambda o: o.update(source="tool:x redact:nope"),
                lambda o: o.update(text='{"total":966512345678}'), lambda o: o.update(text="free text"),
                lambda o: o.pop("text")):
        o = good()
        mut(o)
        assert not verify_redacted(o)


def with_item(block, **kw):
    r = copy.deepcopy(REQ)
    r["contract_version"] = "0.4.0"
    r["blocks"] = [b for b in r["blocks"] if b["trust"] not in ("untrusted", "user")] + [block]
    return r


def port(**kw):
    reg = registry()
    reg["tenant_config"][("t_acme", "rev_7", "t_glossary")]["pd"] = False
    return FakeModelCallPort(principal=copy.deepcopy(PRINCIPAL), registry=reg, pd_may_leave=False, **kw)


def test_fake_port_lets_a_verified_redacted_item_leave_and_keeps_forgeries_pd():
    block = good()
    block["turn"] = 2
    assert valid(port().complete(with_item(block)))["kind"] == "reply"
    # (forgery, exact refusal): the first and the last pass the schema (a redact item with parents and pd_none, or none
    # of pd_none), so the gateway check decides; dropping parents breaks the schema.
    forgeries = ((lambda b: b.update(text='{"total": 3, "name": "Ali"}'), ("region_policy_refused", "pd_not_allowed")),
                 (lambda b: b.pop("parents"), ("invalid_request", "schema")),
                 (lambda b: b.update(flags=["pd"]), ("invalid_request", "schema")))
    for mut, expect in forgeries:
        forged = copy.deepcopy(block)
        mut(forged)
        r = with_item(forged)
        with pytest.raises(ModelCallRefused) as ei:
            port().complete(r)
        assert (ei.value.code, ei.value.reason) == expect


def test_fake_port_unverifiable_redact_label_is_pd_and_0_3_0_rejects_redact():
    forged = good()
    forged["turn"] = 2
    forged["text"] = '{"total":3,"customer":"Ali"}'
    with pytest.raises(ModelCallRefused) as ei:
        port().complete(with_item(forged))
    assert (ei.value.code, ei.value.reason) == ("region_policy_refused", "pd_not_allowed")
    old = with_item(good())
    old["contract_version"] = "0.3.0"
    with pytest.raises(ModelCallRefused) as ei:
        port().complete(old)
    assert (ei.value.code, ei.value.reason) == ("invalid_request", "schema")


def test_derived_item_cannot_assert_pd_none_without_the_redaction_step():
    for tr in ("summarise", "translate", "model_output", "memory_read"):
        b = item("{}", flags=["pd_none"], transform=tr, turn=2)
        with pytest.raises(ModelCallRefused) as ei:
            port().complete(with_item(b))
        assert (ei.value.code, ei.value.reason) == ("region_policy_refused", "pd_not_allowed"), tr   # no parents: passes the schema, gateway keeps it PD
    child = item("hello", flags=["pd_none"], transform="parse", parents=["d_x"], turn=2)
    with pytest.raises(ModelCallRefused) as ei:
        port().complete(with_item(child))
    assert (ei.value.code, ei.value.reason) == ("invalid_request", "schema")
    assert any(VALIDATOR_ERRORS(with_item(child)))


def VALIDATOR_ERRORS(r):
    from test_model_call_fake import VALIDATOR
    return [e.message for e in VALIDATOR.iter_errors(r)]


def test_real_dates_pass_as_dates():
    assert redact_json('{"due_date": "2026-01-01"}', P) == '{"due_date":"2026-01-01"}'


# -- PLT-046 (now under OPR-004): bounds of the step ------------------------------------------------------------------
@pytest.mark.parametrize("text", ['{"line_count": 10000}', '{"line_count": -1}', '{"line_count": 1.5}',
                                  '{"total": 10.123}', '{"total": 5512.3456}', '{"total": 9999999.9999999999}'])
def test_a_number_outside_the_bounds_of_its_field_is_refused(text):
    refuses(text, "untyped_value")


@pytest.mark.parametrize("text", ['{"line_count":0}', '{"line_count":9999}', '{"total":-9999999.99}', '{"total":9999999.99}'])
def test_the_bounds_themselves_pass(text):
    assert redact_json(text, P) == text


def test_only_the_digits_before_the_decimal_point_count():
    assert redact_json('{"total": 100000.00}', P) == '{"total":100000.0}'
    assert redact_json('{"total": 250000.5}', P) == '{"total":250000.5}'
    assert redact_json('{"total": 123456.78}', P) == '{"total":123456.78}'
    refuses('{"total": 55123456.0}', "bad_number")                       # eight digits before the point, kept field
    refuses('{"status": "paid", "phone": 55123456.0}', "bad_number")     # and in a field that is dropped


def test_an_identifier_split_across_number_fields_is_refused(monkeypatch):
    monkeypatch.setattr(redact_mod, "PROFILES", MappingProxyType({"t.v1": MappingProxyType(
        {"a": Num(0, 99999, 0), "sub": MappingProxyType({"b": Num(0, 99999, 0)})})}))
    refuses('{"a": 55123, "sub": {"b": 456}}', "residual_identifier", profile="t.v1")      # also across levels


def test_a_line_count_that_does_not_fit_beside_the_total_is_left_out():
    assert redact_json('{"total": 999999.99, "line_count": 9}', P) == '{"line_count":9,"total":999999.99}'
    assert redact_json('{"total": 551234, "line_count": 6}', P) == '{"line_count":6,"total":551234}'
    assert redact_json('{"total": 1000000, "line_count": 1}', P) == '{"total":1000000}'
    assert redact_json('{"total": 1012345, "line_count": 678, "status": "paid"}', P) == '{"status":"paid","total":1012345}'
    assert redact_json('{"total": 100000, "line_count": 10}', P) == '{"total":100000}'
    refuses('{"total": 1000000, "line_count": 10000}', "untyped_value")          # out of its bounds is still refused
    out = redact_item(item('{"total": 5512345, "line_count": 6}'), P, "d_r")
    assert out["text"] == '{"total":5512345}' and verify_redacted(out)


def test_only_a_field_marked_spare_is_left_out_also_on_a_lower_level(monkeypatch):
    sub = MappingProxyType({"b": Num(0, 99999, 0, spare=True), "c": Num(0, 99999, 0)})
    monkeypatch.setattr(redact_mod, "PROFILES", MappingProxyType(
        {"t.v1": MappingProxyType({"a": Num(0, 99999, 0), "sub": sub})}))
    assert redact_json('{"a": 55123, "sub": {"b": 456, "c": 7}}', "t.v1") == '{"a":55123,"sub":{"c":7}}'
    refuses('{"a": 55123, "sub": {"b": 1, "c": 456}}', "residual_identifier", profile="t.v1")


def test_the_gateway_check_applies_the_same_bounds():
    for text in ('{"line_count":10000}', '{"total":10.123}', '{"line_count":6,"total":5512345}'):
        assert not verify_redacted(dict(good(), text=text)), text


AUDIT = "aud_ab123456789040008000000000000000"      # the uuid4 shape of toolapi/calls.py; often eight digits in a row


@pytest.mark.parametrize("who", ["ali@example.com", "0551234567", "٠٥٥١٢٣٤٥٦٧", "SA0380000000608010167519",
                                 "aud_0551234567", "aud_" + "5" * 33, "aud_" + "f" * 22 + "0551234567",
                                 "aud_" + "f" * 9 + "ae070331234567890123456", "aud_" + "f" * 16 + "4111111111111111",
                                 f"{AUDIT} {AUDIT}",                                # only one audit id is left out
                                 "0551\u200b234567", "0551\u200f2345 67", "0551\u066c234\u066c567",
                                 "0551\u060c2345\u060c67", "0551\u066b234567", "0551:234:567",
                                 "0551_234 : 567"])                                 # invisible, Arabic, visible marks
def test_an_identifier_in_the_source_is_refused(who):
    assert find_identifiers(who)
    with pytest.raises(RedactionRefused) as ei:
        redact_item(item('{"status":"paid"}', source=f"tool:mail.get from:{who}"), P, "d_r")
    assert ei.value.reason == ("residual_identifier" if re.fullmatch(r"[A-Za-z0-9_.:/ -]+", who) else "bad_item")
    assert not verify_redacted(dict(good(), source=f"tool:mail.get from:{who} redact:{P}"))


def test_the_platform_s_own_audit_id_in_the_source_is_not_an_identifier():
    assert uuid.UUID(AUDIT[4:]).version == 4 and find_identifiers(AUDIT)
    out = redact_item(item('{"status":"paid"}', source=f"tool:sales_order.get audit:{AUDIT}"), P, "d_r")
    assert AUDIT in out["source"] and verify_redacted(out)


def _shows_nothing(ch):
    """By property, over all of Unicode: marks (M), controls, format, private and unassigned (C), spaces (Z), and the
    letters and symbols that Unicode itself names a filler, a blank or a null (two of those names are visible signs)."""
    cat, name = unicodedata.category(ch), unicodedata.name(ch, "")
    return cat[0] in "MCZ" or (cat in ("Lo", "So") and re.search(r"\b(FILLER|BLANK|NULL)\b", name)
                               and name not in ("SYMBOL FOR NULL", "BLANK SYMBOL"))


def test_no_character_that_shows_nothing_can_hide_a_number():
    hidden = [ch for ch in map(chr, range(sys.maxunicode + 1)) if _shows_nothing(ch)]
    single = [ch for ch in hidden if unicodedata.category(ch) not in ("Cn", "Co", "Cs")]
    assert len(single) > 2000 and not [ascii(ch) for ch in single if not find_identifiers(f"0551{ch}234567")]
    rest = [ch for ch in hidden if unicodedata.category(ch) in ("Cn", "Co", "Cs")]      # 900,000: in runs of 1,000
    assert all(find_identifiers("0551" + "".join(rest[i:i + 1000]) + "234567") for i in range(0, len(rest), 1000))
    assert find_identifiers("0551x234567") == []                         # a letter that shows still separates


@pytest.mark.parametrize("who", ["055 - 123 - 4567", "0551  234567", "0551 (234) 567", "0551\u0640234567",
                                 "0\ufe0f\u20e35\ufe0f\u20e35\ufe0f\u20e31234567"])
def test_several_separators_in_a_row_and_the_tatweel_do_not_hide_a_number(who):
    assert find_identifiers(who) == ["digits"]
    assert not verify_redacted(dict(good(), source=f"tool:mail.get from:{who} redact:{P}"))


def test_no_visible_mark_can_split_a_number():
    marks = [ch for ch in map(chr, range(sys.maxunicode + 1)) if unicodedata.category(ch)[0] in "PSZ"
             and not any(c.isalnum() for c in unicodedata.normalize("NFKC", ch))]      # a letter that shows separates
    assert len(marks) > 7000 and not [ascii(ch) for ch in marks if not find_identifiers(f"0551{ch}234567")]
    assert find_identifiers("0551 : 23 | 45 * 67") == ["digits"] and find_identifiers("room 5, floor 12; 2026") == []


SOURCE = json.loads(SCHEMA_PATH.read_text("utf-8"))["$defs"]["conversation_block"]["properties"]["source"]


def test_the_source_is_the_type_of_the_contract():
    for ch in map(chr, range(0x700)):                                     # ASCII, Latin, Greek, Cyrillic, Arabic
        src, fits = f"tool:x{ch}y", re.fullmatch(SOURCE["pattern"].strip("^$"), ch) is not None
        try:
            out = redact_item(item('{"status":"paid"}', source=src), P, "d_r")
            assert fits and out["source"] == f"{src} redact:{P}" and verify_redacted(out), ascii(ch)
        except RedactionRefused as e:
            assert not fits and e.reason == "bad_item", ascii(ch)
            assert not verify_redacted(dict(good(), source=f"{src} redact:{P}")), ascii(ch)
    room = SOURCE["maxLength"] - len(f" redact:{P}")                       # the profile tag is part of the length
    full = redact_item(item('{"status":"paid"}', source="t" * room), P, "d_r")
    assert len(full["source"]) == SOURCE["maxLength"] and verify_redacted(full)
    with pytest.raises(RedactionRefused) as ei:
        redact_item(item('{"status":"paid"}', source="t" * (room + 1)), P, "d_r")
    assert ei.value.reason == "bad_item" and not verify_redacted(dict(full, source="t" + full["source"]))
    assert not verify_redacted(dict(good(), source=good()["source"] + "\n"))


@pytest.mark.parametrize("text", ["john.doe\u3000@example.com", "john.doe@\x1b\u3000example.com", "john.doe @ example.com",
                                  "john.doe@\x1b\u3000localhost", "john.doe @ example.\u200bcom", "j\u200b@\u200bx", "\u0645\u0646\u0649@\u0645\u062b\u0627\u0644.\u0645\u0635\u0631"])
def test_an_email_with_a_blank_or_a_hidden_character_beside_the_at_sign_is_found(text):
    assert find_identifiers(text) == ["email"]


def test_an_at_sign_that_is_no_address_is_not_an_email():
    assert find_identifiers("meeting @ 5") == [] and find_identifiers("3 pens @ 5.50") == []


def test_a_very_long_number_is_refused_at_once():
    start = time.monotonic()
    refuses('{"total": ' + "5" * 60_000 + ".5}", "bad_number")              # took 16 seconds before
    assert find_identifiers("@" + "a" * 60_000) == [] and time.monotonic() - start < 5


@pytest.mark.parametrize("label", [{"role": "0501234567"}, {"turn": 501234567}, {"turn": True}, {"turn": "1"},
                                   {"data_class": "0501234567"}, {"flags": ["pd", "0501234567"]},
                                   {"flags": ["pd", "p0501234567"]}, {"flags": ["pd", "Sara Ali"]},
                                   {"flags": ["pd", "late payer"]}, {"turn": 1024}, {"turn": -1},
                                   {"parents": ["Sara Ali"]}, {"parents": ["d_1\n"]}, {"parents": ["x" * 129]}])
def test_a_label_outside_the_contract_or_with_a_number_in_it_is_refused(label):
    with pytest.raises(RedactionRefused) as ei:
        redact_item(item('{"status":"paid"}', **label), P, "d_r")
    assert ei.value.reason == "bad_item"
    assert redact_item(item('{"status":"paid"}', turn=0), P, "d_r") and redact_item(item("{}", turn=1023), P, "d_r")
    assert redact_item(item("{}", data_class="C3"), P, "d_r")["data_class"] == "C3"
    forged = {**good(), **label}
    forged["flags"] = [f for f in forged["flags"] if f != "pd"] + ["pd_none"]
    assert not verify_redacted(forged)


def test_an_item_id_outside_the_contract_is_refused():
    for old, new in (("Sara Ali", "d_r"), ("d_1", "d r"), ("d_1", ""), ("d_1", "d_r\n")):
        with pytest.raises(RedactionRefused) as ei:
            redact_item(item("{}", content_id=old), P, new)
        assert ei.value.reason == "bad_item"
    assert not verify_redacted(dict(good(), content_id="Sara Ali"))


@pytest.mark.parametrize("label", [{"parents": ["d_so1"]}, {"parents": ["d_x", "d_x"]}, {"parents": ["d_r"]},
                                   {"flags": ["pd", "late", "late"]}])
def test_a_label_named_twice_or_an_item_that_is_its_own_parent_is_refused(label):
    with pytest.raises(RedactionRefused) as ei:
        redact_item(item('{"status":"paid"}', **label), P, "d_r")
    assert ei.value.reason == "bad_item"


@pytest.mark.parametrize("label", [{"parents": ["d_x", "d_x"]}, {"parents": ["d_so1", "d_r"]},
                                   {"flags": ["late", "late", "pd_none"]}, {"flags": ["pd_none", "pd_none"]}])
def test_the_check_refuses_a_label_named_twice_and_an_item_that_is_its_own_parent(label):
    assert verify_redacted(good()) and not verify_redacted({**good(), **label})


def test_an_unknown_refusal_reason_is_an_error_even_without_asserts():
    with pytest.raises(ValueError):
        RedactionRefused("free text with a name")
