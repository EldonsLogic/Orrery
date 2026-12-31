import itertools
import json
from pathlib import Path

import pytest

from evstream import EventError, build_event, validate_event
from evstream.validate import (MAX_DATA_BYTES, MAX_DATA_DEPTH, MAX_DATA_KEYS, MAX_DATA_NODES,
                               WHOLE_RECORD_MARKER)
from ev_helpers import SUBJ, ctx, make, stamp, FakeClock

ROOT = Path(__file__).resolve().parents[4]


def code_of(fn):
    with pytest.raises(EventError) as e:
        fn()
    return e.value.code


def b(data, **kw):
    kw.setdefault("subject", SUBJ)
    return build_event(ctx(), "sales_order.updated", data, **kw)


def test_build_sets_platform_fields():
    clock = FakeClock()
    ev = build_event(ctx(blueprint_revision=12, component="core.sales_order@0.1.3"), "sales_order.updated",
                     {"changes": {"status": "open"}}, subject=SUBJ, clock=clock)
    assert ev["tenant_id"] == "t_acme" and ev["actor"] == {"kind": "user", "id": "u_1", "role_ids": ["sales_rep"],
                                                           "on_behalf_of": None}
    assert ev["source"] == {"service": "operate", "component": "core.sales_order@0.1.3", "blueprint_revision": 12}
    assert ev["schema_version"] == 1 and ev["data_class"] == "business" and "sequence" not in ev
    assert ev["occurred_at"].endswith("Z") and ev["recorded_at"] > ev["occurred_at"]
    assert len(ev["event_id"]) == 26 and ev["correlation_id"] == "chat_turn_1"


def test_default_data_class_comes_from_registry():
    assert make("document.issued")["data_class"] == "financial"
    assert make("meter.active_user")["data_class"] == "operational"


def test_tenant_id_only_from_context():
    assert code_of(lambda: b({}, tenant_id="t_other")) == "EVS-TENANT-001"
    assert code_of(lambda: b({"tenant_id": "t_acme"})) == "EVS-TENANT-001"  # even its own
    assert code_of(lambda: b({"nested": {"deep": [{"tenantId": "t_other"}]}})) == "EVS-TENANT-001"
    assert code_of(lambda: b({"Tenant-ID": "x"})) == "EVS-TENANT-001"
    assert code_of(lambda: b({"ref": "t_other"})) == "EVS-TENANT-001"  # heuristic: looks like a tenant id
    assert code_of(lambda: b({"ref": "tenant-xyz"}, known_tenant_ids=["tenant-xyz"])) == "EVS-TENANT-001"
    assert b({"ref": "t_acme"})["data"] == {"ref": "t_acme"}  # own id as a value is fine


def test_platform_stamped_fields_refused():
    for k in ("sequence", "actor", "source", "recorded_at", "schema_version", "bogus"):
        assert code_of(lambda: b({}, **{k: 1})) == "EVS-FIELD-001"


def test_producers_cannot_use_unknown_types_or_bad_ids():
    assert code_of(lambda: build_event(ctx(), "made_up.thing", {})) == "EVS-TYPE-001"
    assert code_of(lambda: b({}, event_id="nope")) == "EVS-ENV-001"
    assert code_of(lambda: build_event(ctx("platform"), "sales_order.updated", {}, subject=SUBJ)) == "EVS-TENANT-002"
    assert code_of(lambda: build_event(ctx(), "component.published", {})) == "EVS-TENANT-002"


def test_event_id_can_be_supplied_for_retries():
    a = b({}, event_id="01J8ZK3AAAAAAAAAAAAAAAAAAA")
    assert a["event_id"] == "01J8ZK3AAAAAAAAAAAAAAAAAAA"


def test_build_does_not_alias_input():
    d = {"changes": {"a": 1}}
    ev = b(d)
    d["changes"]["a"] = 2
    assert ev["data"]["changes"]["a"] == 1


def test_agent_actor_needs_trace():
    assert code_of(lambda: build_event(ctx(kind="agent"), "sales_order.updated", {}, subject=SUBJ)) == "EVS-TRACE-001"


def test_size_cap():
    big = {"changes": {"x": "a" * (MAX_DATA_BYTES + 1)}}
    assert code_of(lambda: b(big)) == "EVS-DATA-002"
    ok = {"changes": {"x": "a" * (MAX_DATA_BYTES - 200)}}
    assert b(ok)


def test_size_cap_counts_utf8_bytes():
    assert code_of(lambda: b({"changes": {"x": "ع" * (MAX_DATA_BYTES // 2)}})) == "EVS-DATA-002"


def test_node_cap():
    assert code_of(lambda: b({"changes": {"l": list(range(MAX_DATA_NODES + 1))}})) == "EVS-DATA-002"


def test_depth_cap_and_cycles_do_not_recurse():
    d = cur = {}
    for _ in range(MAX_DATA_DEPTH + 2):
        cur["n"] = {}
        cur = cur["n"]
    assert code_of(lambda: b(d)) == "EVS-DATA-003"
    cyc = {}
    cyc["self"] = cyc
    assert code_of(lambda: b(cyc)) == "EVS-DATA-003"
    deep = [[]]
    for _ in range(100000):
        deep = [deep]
    r = validate_event({"data": {"x": deep}})
    assert not r.ok  # no RecursionError


def test_non_json_values_rejected():
    for bad in [{"a": object()}, {"a": {1, 2}}, {"a": b"x"}, {"a": float("nan")}, {1: "x"}]:
        assert code_of(lambda: b(bad)) in ("EVS-DATA-005", "EVS-ENV-001")


def test_whole_record_heuristic():
    flat = {f"k{i}": i for i in range(MAX_DATA_KEYS + 1)}
    assert code_of(lambda: b(flat)) == "EVS-DATA-004"
    assert b({f"k{i}": i for i in range(MAX_DATA_KEYS)})
    nested = {"a": {f"k{i}": 1 for i in range(25)}, "b": {f"j{i}": 1 for i in range(20)}}
    assert code_of(lambda: b(nested)) == "EVS-DATA-004"  # nested keys count too
    assert code_of(lambda: b({"record": {"name": "x"}})) == "EVS-DATA-004"
    assert code_of(lambda: b({"changes": {WHOLE_RECORD_MARKER: True, "a": 1}})) == "EVS-DATA-004"
    assert b({"record": "SO-1"})  # a string id under that key is fine


def test_personal_minimisation_rule():
    def p(data):
        return build_event(ctx(), "auth.signed_in", data, data_class="personal")
    assert p({"method": "password"})
    for bad in [{"email": "a@b.co"}, {"x": "a@b.co"}, {"full_name": "Layla"}, {"iban": "SA0380000000608010167519"},
                {"x": "SA0380000000608010167519"}, {"x": "+966 5 5555 5555"}, {"x": "y" * 65}, {"n": {"phone": "1"}}]:
        assert code_of(lambda: p(bad)) == "EVS-DATA-006", bad
    # the same values in a business event are not subject to the personal rule
    assert build_event(ctx(), "sales_order.updated", {"changes": {"email": "a@b.co"}}, subject=SUBJ)


def test_financial_class_also_minimised():
    assert code_of(lambda: build_event(ctx(), "document.issued", {"einvoice_status": "x", "account_number": "1"},
                                       subject=SUBJ)) == "EVS-DATA-006"


def test_the_booking_date_of_a_document_is_the_only_date_in_financial_data():
    """ADR-0172. The rule for phone numbers also stops dates, and with them a birth date under any key: that stays."""
    def issued(**data):
        return build_event(ctx(), "document.issued", {"einvoice_status": "x", **data}, subject=SUBJ)
    assert issued(posting_date="2026-11-30")["data"]["posting_date"] == "2026-11-30"
    for bad in ({"born": "1985-03-12"}, {"x": {"posting_date": "2026-11-30"}}, {"x": [{"posting_date": "2026-11-30"}]},
                {"posting_date": "2026-11-31"}):
        assert code_of(lambda: issued(**bad)) == "EVS-DATA-006", bad
    assert code_of(lambda: build_event(ctx(), "auth.signed_in", {"method": "x", "posting_date": "2026-11-30"},
                                       data_class="personal")) == "EVS-DATA-006"
    for bad in ("0555555555", "055-555-5555", "2026-11-30 0555", "2026-11-30\n", "+2026-11-30"):
        assert code_of(lambda: issued(posting_date=bad)).startswith("EVS-DATA-"), bad


def test_a_document_needs_a_booking_date_that_is_a_real_day_in_every_class():
    """A second event cannot repair an undated one, so none is written (ADR-0172)."""
    def issued(data_class, **data):
        return build_event(ctx(), "document.issued", {"einvoice_status": "x", **data}, subject=SUBJ, data_class=data_class)
    for data_class in ("operational", "business", "financial"):
        assert issued(data_class, posting_date="2028-02-29")
        for bad in ({}, {"posting_date": None}, {"posting_date": 20261130}, {"posting_date": "2026-11-31"}, {"posting_date": "2026-02-30"},
                    {"posting_date": "2026-11"}, {"posting_date": "0001-01-01"}, {"posting_date": "1985-03-12"}, {"posting_date": "2100-01-01"}):
            assert code_of(lambda: issued(data_class, **bad)).startswith("EVS-DATA-"), (data_class, bad)
    other = stamp(make("document.issued"), 1)
    other["schema_version"] = 2  # its data is not checked against the schema, and the figures read it all the same
    assert validate_event(other).ok
    for bad in ("2026-11-31", "1985-03-12", None):
        other["data"] = {"einvoice_status": "x", "posting_date": bad}
        assert [i.path for i in validate_event(other).errors] == ["data.posting_date"] * len(validate_event(other).errors) != []


def test_no_other_event_and_no_personal_one_may_carry_a_booking_date():
    for typ, data_class in (("document.rejected_by_authority", "financial"), ("document.issued", "personal")):
        data = {"einvoice_status": "x", "authority": "zatca", "posting_date": "2026-11-30"}
        assert code_of(lambda: build_event(ctx(), typ, data, subject=SUBJ, data_class=data_class)) == "EVS-DATA-006", typ


def test_the_example_of_the_contract_is_a_document_the_stream_takes():
    ev = json.loads((ROOT / "contracts/examples/event-document-issued.json").read_text(encoding="utf-8"))
    assert ev["type"] == "document.issued" and validate_event(ev).ok and not validate_event(ev).warnings
    schema = json.loads((ROOT / "services/blueprint/events/schemas/data.record.schema.json").read_text(encoding="utf-8"))
    assert "posting_date" in schema["$defs"]["document_issued"]["required"]
    del ev["data"]["posting_date"]
    assert "data.posting_date" in {i.path for i in validate_event(ev).errors}


def usage_example(name):
    return json.loads((ROOT / f"contracts/examples/event-ai-usage-{name}.json").read_text(encoding="utf-8"))


def test_an_estimated_charge_and_its_late_reply_are_events_the_stream_takes():
    for name in ("timeout", "estimate", "late-reply"):
        found = validate_event(usage_example(name))
        assert found.ok and not found.warnings, name
    estimate, real = usage_example("estimate"), usage_example("late-reply")
    assert estimate["data"]["estimate"] is True and "estimate" not in real["data"]
    assert estimate["data"]["hold_id"] == real["data"]["hold_id"] and estimate["event_id"] != real["event_id"]


@pytest.mark.parametrize("name", ["timeout", "estimate"])
@pytest.mark.parametrize("change", [
    {"estimate": False}, {"estimate": "true"}, {"estimate": None}, {"hold_id": None}, {"hold_id": ""}, {"cached_tokens": 1},
    {"cache_hit": True}, {"cache_hit": False}, {"hold_id": ...}])
def test_the_mark_of_an_estimate_is_true_or_absent_and_names_its_hold(name, change):
    ev = usage_example(name)
    ev["data"] = {k: v for k, v in {**ev["data"], **change}.items() if v is not ...}
    assert "EVS-DATA-001" in {i.code for i in validate_event(ev).errors}


def test_events_from_before_the_mark_and_of_a_charge_without_a_hold_stay_valid():
    ev = usage_example("late-reply")
    for data in ({}, {"cache_hit": True, "cost_micro_usd": 0}):
        ev["data"] = {k: v for k, v in {**ev["data"], **data}.items() if k != "hold_id"}
        assert validate_event(ev).ok


def counted(events):
    """events.md, "Which AI usage counts": for each hold the event without the mark, else the mark with the lowest event_id."""
    kept = {}
    for ev in events:
        key = ev["data"].get("hold_id") or ev["event_id"]
        kept[key] = min(ev, kept.get(key, ev), key=lambda e: ("estimate" in e["data"], e["event_id"]))
    return sorted((e["event_id"], e["data"]["cost_micro_usd"]) for e in kept.values())


def test_the_rule_of_the_contract_counts_a_charge_once_in_any_order():
    timeout, estimate, real = (usage_example(n) for n in ("timeout", "estimate", "late-reply"))
    of = lambda ev: (ev["event_id"], ev["data"]["cost_micro_usd"])  # noqa: E731
    for order in itertools.permutations([timeout, estimate, real, estimate]):
        assert counted(order) == [of(timeout), of(real)]  # two holds: one has only its estimate, one a real cost
    second = {**timeout, "event_id": "01J8ZK3V5N7Q9R1T3W5X7Y9Z1E"}  # the time limit had passed when the timeout was recorded
    real_of_timeout = {**real, "data": {**real["data"], "hold_id": timeout["data"]["hold_id"]}}
    assert counted([timeout, second]) == counted([second, timeout]) == [of(timeout)]
    for order in itertools.permutations([timeout, second, real_of_timeout]):
        assert counted(order) == [of(real_of_timeout)]


def test_class_downgrade_warns():
    ev = stamp(make("document.issued"), 1)
    ev["data_class"] = "operational"
    r = validate_event(ev)
    assert r.ok and any(i.code == "EVS-CLASS-001" for i in r.warnings)


def test_validate_flags_producer_sequence_when_unstamped():
    ev = make("<entity>.created")
    assert validate_event(ev, stamped=False).ok
    ev["sequence"] = 7
    assert any(i.code == "EVS-SEQ-001" for i in validate_event(ev, stamped=False).errors)


def test_validate_detects_tenant_values_in_stored_events():
    ev = stamp(make("<entity>.updated"), 1)
    ev["data"]["changes"] = {"owner": "t_other"}
    assert any(i.code == "EVS-TENANT-001" for i in validate_event(ev).errors)


def test_error_messages_are_clipped():
    ev = stamp(make("<entity>.created"), 1)
    ev["correlation_id"] = "z" * 100000
    r = validate_event(ev)
    assert not r.ok and all(len(i.message) <= 200 for i in r.errors)
