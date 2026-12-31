"""OPR-026 line-by-line review fixes (items 8, 9, 12): fail closed on roles and definitions, HR-only words."""
import pytest

from privacy.fields import WITHHELD, field_class, filter_result

ROW = {"type": "object", "properties": {"id": {"type": "string"}, "total": {"type": "string"},
                                        "tax_deduction": {"type": "string"}, "residence_country": {"type": "string"},
                                        "eid_holiday": {"type": "string"}, "vat_id_number": {"type": "string"},
                                        "bonus_points": {"type": "string"}, "end_of_service": {"type": "string"},
                                        "nationality": {"type": "string"}}}
VALUES = {"id": "C1", "total": "10.00", "tax_deduction": "5.00", "residence_country": "SA", "eid_holiday": "yes",
          "vat_id_number": "300000000000003", "bonus_points": "40", "end_of_service": "9000", "nationality": "EG"}


def _def(entity):
    return {"name": f"{entity}.get", "entity": entity, "output_schema": ROW, "requires": {"roles": ["owner", "hr"]},
            "field_access": {"hidden_by_role": {}, "read_only_by_role": {}, "unread_by_role": {}}}


# item 8: missing or malformed roles hide nothing today; now they show nothing
@pytest.mark.parametrize("roles", [(), [], None, (None,), ("",), "owner", ("owner", 5)])
def test_missing_or_malformed_roles_are_withheld(roles):
    assert filter_result(_def("customer"), roles, dict(VALUES)) == WITHHELD
    assert filter_result({"name": "metric.query", "entity": None}, roles, {"value": "1"}) == WITHHELD


# item 9: only reviewed entity-less tools take the key-only filter
def test_definition_without_entity_key_is_withheld():
    leak = {"password": "hunter2", "api_key": "k-123", "total": "10.00"}
    assert filter_result({"name": "customer.get"}, ("owner",), leak) == WITHHELD
    assert filter_result({"name": "custom.tool", "entity": None}, ("owner",), leak) == WITHHELD


def test_key_only_filter_drops_access_keys_and_array_rows():
    out = filter_result({"name": "report.run", "entity": None, "requires": {"roles": ["owner"]}}, ("owner",),
                        {"rows": [{"customer": "Acme", "password": "x", "api_key": "y", "admin": True}]})
    assert out == {"rows": [{"customer": "Acme"}]}
    arr = {"columns": ["employee", "basic_salary"], "rows": [["Sara", 18500]]}
    report = {"name": "report.run", "entity": None, "requires": {"roles": ["owner"]}}
    assert filter_result(report, ("owner",), arr) == WITHHELD


# item 12: ambiguous words apply only to HR entities; always-on words everywhere
def test_ordinary_fields_survive_on_non_hr_entities():
    out = filter_result(_def("sales_invoice"), ("owner",), dict(VALUES))
    assert out == {k: v for k, v in VALUES.items() if k not in ("end_of_service", "nationality")}


def test_hr_entities_drop_the_ambiguous_words():
    out = filter_result(_def("employee"), ("hr",), dict(VALUES))
    assert out == {"id": "C1", "total": "10.00"}


@pytest.mark.parametrize("name,entity,cls", [
    ("tax_deduction", "sales_invoice", None), ("bonus_points", "customer", None), ("visa_card", "payment", None),
    ("overtime_hours", "project_task", None), ("discount_allowance", "price_list", None),
    ("residence_country", "customer", None), ("eid_holiday", "holiday_list", None), ("birth_place", "customer", None),
    ("vat_id_number", "customer", None), ("sales_commission", "sales_invoice", None),
    ("tax_deduction", "employee", "salary"), ("overtime_hours", "staff_timesheet", "salary"),
    ("visa_expiry", "employee", "identity_document"), ("id_number", "employee_dependent", "identity_document"),
    ("end_of_service", "customer", "salary"), ("end_of_service_benefit", "employee", "salary"),
    ("nationality", "customer", "identity_document"), ("ctc", "job_offer", "salary"),
    ("date_of_birth", "customer", "identity_document"), ("basic_salary", "customer", "salary"),
    ("iqama_number", "sales_order", "identity_document"), ("deduction", None, "salary"),
])
def test_each_name(name, entity, cls):
    assert field_class(name, None, entity) == cls


# item 11 and 16: ordinary data reaches the model unchanged; identifiers are still masked
from privacy.mask import MAX_CHARS, TOO_LONG, mask, mask_value  # noqa: E402


@pytest.mark.parametrize("text", ["1,250,000.00", "12500000.00", "1250000.00", "[10,20,30,40]", "[1,2,3,4,5,6,7,8]",
                                  "07/12/2026", "2026-12-07T10:00:00Z", "INV-2026-00012", "SO-10420001",
                                  "SO10420001", "FY26 revenue grew strongly this year",
                                  "total ١٢٥٠٠٠٠٠.٠٠ SAR"])
def test_ordinary_values_are_kept(text):
    assert mask(text) == text


@pytest.mark.parametrize("text,want", [
    ("a@x.sa;b@y.ae", "[pd:email];[pd:email]"), ("0551234567", "[pd:number]"), ("055-123-4567", "[pd:number]"),
    ("GB82WEST12345698765432", "[pd:iban]"), ("SA03 8000 0000 6080 1016 7519", "[pd:iban]"),
    ("1" * 60, "[pd:number]"), ("x 2345678901 y", "x [pd:number] y")])
def test_identifiers_are_still_masked(text, want):
    assert mask(text) == want


def test_long_input_is_withheld_and_digit_runs_stay_fast():
    import time
    assert mask("1" * (MAX_CHARS + 1)) == TOO_LONG
    t = time.perf_counter()
    for s in ("1 " * 49_000, "12 345 6" * 12_000, "1-" * 49_000, "a@" * 49_000):
        mask(s)
    assert time.perf_counter() - t < 2


def test_mask_value_masks_string_leaves_only():
    v = {"id": "SINV-0001", "customer_id": "CUST-0042", "national_ref": "2345678901", "amount": 12500000.0,
         "series": [{"period": "2026-11", "value": "12500000.00"}], "note": "call +966 55 123 4567",
         "12345678901": "key kept"}
    assert mask_value(v) == {**v, "national_ref": "[pd:number]", "note": "call [pd:phone]"}


def test_tool_result_reaches_the_model_with_amounts_dates_and_ids_intact():
    from runtime import (AgentLoop, Caller, Limits, MemoryTraceStore, ModelReply, SequentialIds, TickClock,
                         ToolCall, ToolResponse, Usage, resolve_allowlist)
    from privacy.gate import PrivacyModelPort
    schema = {"type": "object", "properties": {k: {"type": "string"} for k in
                                               ("id", "total", "posting_date", "tax_deduction", "contact")}}
    tdef = {"name": "sales_invoice.get", "entity": "sales_invoice", "output_schema": schema, "risk_class": "R0",
            "agent_creatable": True, "requires": {"roles": ["owner"]}, "description": "invoice",
            "input_schema": {"type": "object"}, "field_access": {"hidden_by_role": {}, "read_only_by_role": {}, "unread_by_role": {}}}
    rec = {"id": "INV-2026-00012", "total": "12500000.00", "posting_date": "07/12/2026", "tax_deduction": "1,250.00",
           "contact": "call 0551234567"}

    class Tools:
        supports_propose = True

        def call(self, req):
            return ToolResponse("ok", rec, audit_id="a1")

    class Model:
        model_id, prompt_version, requests = "m", "p", []

        def __init__(self):
            self.replies = [ModelReply("", (ToolCall("c1", "sales_invoice.get", {"id": "INV-2026-00012"}),),
                                       Usage(1, 1)), ModelReply("done", (), Usage(1, 1))]

        def complete(self, req):
            self.requests.append(req)
            return self.replies.pop(0)
    m = Model()
    loop = AgentLoop(model=PrivacyModelPort(m, "SA"), tools=Tools(), allow=resolve_allowlist([tdef], ("owner",)),
                     limits=Limits(), clock=TickClock(), ids=SequentialIds(), traces=MemoryTraceStore())
    loop.run(caller=Caller("t1", "u1", ("owner",), "s"), run_id="r1", user_text="show INV-2026-00012",
             instructions="SYS")
    text = m.requests[1].data[0].text
    for kept in ("INV-2026-00012", "12500000.00", "07/12/2026", "1,250.00", "tax_deduction"):
        assert kept in text
    assert "0551234567" not in text and "[pd:number]" in text


# item 10: an Egyptian tenant gets a plain policy stop, not an internal error
def test_egypt_stop_maps_to_a_plain_message_key():
    from runtime.agui_adapter import OUTCOME_KEYS
    assert OUTCOME_KEYS["ai_unavailable_market"] == "errors.ai_unavailable_market"
    import json
    from pathlib import Path
    web = Path(__file__).resolve().parents[4] / "web/app/messages"
    for loc in ("en", "ar"):
        msg = json.loads((web / f"{loc}.json").read_text(encoding="utf-8"))["errors"]["ai_unavailable_market"]
        assert msg and "ai_unavailable" not in msg


# item 14: scheduled agents check the market before any model port and mask inline text
def _sched(market_for, factory):
    from runtime.kill_switch import FakeKillSwitch
    from runtime.schedule import Principal, Scheduler
    from runtime.schedule_store import ScheduleStore
    s = Scheduler(tool_defs=lambda t: [{"name": "sales_order.list", "kind": "read", "risk_class": "R0",
                                        "agent_creatable": True, "requires": {"roles": ["sales"]},
                                        "input_schema": {"type": "object"}}],
                  roles_of=lambda t, u: ("sales",), port_factory=factory, clock=lambda: 1000,
                  emit=lambda e: None, market_for=market_for, kill_switch=FakeKillSwitch(),
                  agent_classes=lambda t, role: ["C2"], person_class=lambda t, u: "C2", store=ScheduleStore.in_memory())
    s.create(Principal("t_eg", "u_1", ("sales",)), agent_role="sales", tools=("sales_order.list",), cadence_s=86400,
             start_at=1000, run_cap=2_000, period_s=7 * 86400, period_cap=2_500)
    return s


@pytest.mark.parametrize("market,code", [("EG", "market_not_approved"), (None, "market_unknown"),
                                         ("XX", "market_unknown")])
def test_scheduled_run_is_refused_before_a_model_port_exists(market, code):
    made = []
    s = _sched(lambda t: market, lambda p, b: made.append(p))
    rec = s.tick(lambda ctx: ctx.complete({}))[0]
    assert (rec.outcome, made) == ("failed", []) and rec.code == code


def test_scheduler_needs_a_market_resolver():
    from runtime.kill_switch import FakeKillSwitch
    from runtime.schedule import Scheduler
    from runtime.schedule_store import ScheduleStore
    with pytest.raises(TypeError):
        Scheduler(lambda t: [], lambda t, u: (), lambda p, b: None, lambda: 0, lambda e: None,
                  kill_switch=FakeKillSwitch(), agent_classes=lambda t, role: ["C2"], person_class=lambda t, u: "C2",
                  store=ScheduleStore.in_memory())


def test_scheduled_inline_text_is_masked_and_marked_pd():
    from runtime.schedule import _mask_blocks
    from runtime.model_call_fake import content_hash
    req = {"blocks": [{"content_id": "p_rules", "trust": "platform", "data_class": "C0"},
                      {"content_id": "u1", "trust": "untrusted", "text": "call 0551234567 about 12500000.00",
                       "flags": ["pd_none"], "content_hash": "x"},
                      {"content_id": "u2", "trust": "user", "text": "total 1,250.00"}]}
    out = _mask_blocks(req)
    assert out["blocks"][0] == req["blocks"][0] and out["blocks"][2] == req["blocks"][2]
    b = out["blocks"][1]
    assert b["text"] == "call [pd:number] about 12500000.00" and b["flags"] == ["pd"]
    assert b["content_hash"] == content_hash(b["text"])


# advisor review of the fixes: no key exempts a value; long local parts, dotted and prefixed phones; column shapes
def test_no_key_name_exempts_a_value_from_masking():
    v = {"email_id": "ali@acme.sa", "user_id": "ali@acme.sa", "contact_id": "Tel 0551234567", "id": "SINV-0001"}
    assert mask_value(v) == {"email_id": "[pd:email]", "user_id": "[pd:email]", "contact_id": "Tel [pd:number]",
                             "id": "SINV-0001"}


@pytest.mark.parametrize("text", ["a" * 100 + "@x.sa", "055.123.4567", "055/123/4567", "+966.55.123.4567",
                                  "tel0551234567", "Mob-0551234567", "NID1234567890"])
def test_more_identifier_shapes_are_masked_whole(text):
    out = mask(text)
    assert "[pd:" in out and not any(c.isdigit() for c in out) and "aaaa" not in out


def test_report_columns_by_fieldname_or_label_are_dropped():
    out = filter_result({"name": "report.run", "entity": None, "requires": {"roles": ["owner"]}}, ("owner",), {
        "columns": [{"fieldname": "basic_salary"}, {"label": "Passport"}, {"fieldname": "customer"}], "rows": []})
    assert out["columns"] == [{"fieldname": "customer"}]


# round 1 review of PR #592
def _loop_shown(rec, tdef):
    from runtime import (AgentLoop, Caller, Limits, MemoryTraceStore, ModelReply, SequentialIds, TickClock,
                         ToolCall, ToolResponse, Usage, resolve_allowlist)
    from privacy.gate import PrivacyModelPort

    class Tools:
        supports_propose = True

        def call(self, req):
            return ToolResponse("ok", rec, audit_id="a1")

    class Model:
        model_id, prompt_version = "m", "p"

        def __init__(self):
            self.requests = []
            self.replies = [ModelReply("", (ToolCall("c1", tdef["name"], {}),), Usage(1, 1)),
                            ModelReply("done", (), Usage(1, 1))]

        def complete(self, req):
            self.requests.append(req)
            return self.replies.pop(0)
    m = Model()
    AgentLoop(model=PrivacyModelPort(m, "SA"), tools=Tools(), allow=resolve_allowlist([tdef], ("owner",)),
              limits=Limits(), clock=TickClock(), ids=SequentialIds(), traces=MemoryTraceStore()).run(
        caller=Caller("t1", "u1", ("owner",), "s"), run_id="r1", user_text="x", instructions="SYS")
    return m.requests[1].data[0].text


def _hidden_chars():
    from runtime.untrusted import _san
    cc = [chr(o) for o in range(0x20) if o not in (9, 10, 13)] + [chr(0x7F)]
    return sorted({chr(o) for o in _san.BIDI | _san.ZERO_WIDTH | _san.INVISIBLE} | {chr(0xE0041)} | set(cc))


def test_h1_invisible_character_inside_an_identifier_never_rejoins_unmasked():
    schema = {"type": "object", "properties": {"id": {"type": "string"}, "note": {"type": "string"}}}
    tdef = {"name": "customer.get", "entity": "customer", "output_schema": schema, "risk_class": "R0",
            "agent_creatable": True, "requires": {"roles": ["owner"]}, "description": "c",
            "input_schema": {"type": "object"}, "field_access": {"hidden_by_role": {}, "read_only_by_role": {}, "unread_by_role": {}}}
    for ch in _hidden_chars():
        note = f"iqama 23456{ch}78901, call 055{ch}1234567, mail a{ch}li@acme.sa"
        text = _loop_shown({"id": "C1", "note": note}, tdef)
        assert "2345678901" not in text and "0551234567" not in text and "ali@" not in text, hex(ord(ch))
        assert mask(note).count("[pd:") == 3, hex(ord(ch))


@pytest.mark.parametrize("text", ["Sara,2345678901,Riyadh", "0551234567,0559876543", "tel.0551234567",
                                  "ids:2345678901.", "x,0551234567", "0551234567.0559876543"])
def test_h2_comma_and_dot_are_boundaries(text):
    out = mask(text)
    assert "[pd:" in out and not any(c.isdigit() for c in out), out
    assert mask("0551234567,123") == "[pd:number],123" and mask("1.25, 12500000.00") == "1.25, 12500000.00"


def test_h3_access_fields_never_reach_entity_tools():
    schema = {"type": "object", "properties": {k: {"type": "string"} for k in ("id", "password", "api_key", "secret")}}
    tdef = {"name": "user.get", "entity": "user", "output_schema": schema, "requires": {"roles": ["owner"]},
            "field_access": {"hidden_by_role": {}, "unread_by_role": {}}}
    out = filter_result(tdef, ("owner",), {"id": "U1", "password": "p", "api_key": "k", "secret": "s"})
    assert out == {"id": "U1"}


def test_h4_requires_roles_is_enforced_and_hidden_lists_fail_closed():
    tdef = {**_def("customer"), "requires": {"roles": ["sales"]},
            "field_access": {"hidden_by_role": {"sales": ["total"]}, "unread_by_role": {}}}
    assert filter_result(tdef, ("clerk",), dict(VALUES)) == WITHHELD  # a role with no access sees nothing
    assert "total" not in filter_result(tdef, ("sales", "clerk"), dict(VALUES))
    for bad in ({"sales": ["total", 5]}, {"sales": [None]}):
        assert filter_result({**tdef, "field_access": {"hidden_by_role": bad, "unread_by_role": {}}}, ("sales",), dict(VALUES)) == WITHHELD
    for req in (None, {}, {"roles": "sales"}, {"roles": [1]}):
        assert filter_result({**tdef, "requires": req}, ("sales",), dict(VALUES)) == WITHHELD
    metric = {"name": "metric.query", "entity": None, "requires": {"roles": ["sales"]}}
    assert filter_result(metric, ("clerk",), {"value": "1"}) == WITHHELD
    assert filter_result(metric, ("sales",), {"value": "1"}) == {"value": "1"}


@pytest.mark.parametrize("text", ["Order #42", "### Summary", "#" * 300, "a\x00b"])
def test_m5_a_literal_hash_is_not_a_placeholder(text):
    assert "[pd:" not in mask(text)


def test_m6_tool_call_arguments_in_steps_are_masked():
    from privacy.gate import mask_request
    from runtime import ModelRequest, Step, ToolCall
    call = ToolCall("c0", "customer.find", {"phone": "0551234567", "q": ["ali@acme.sa"], "n": 12500000})
    r = mask_request(ModelRequest(instructions="S", user_turn="u", steps=(Step("t", ((call, "ok"),)),), data=(),
                                  tools=(), tainted=False))
    args = r.steps[0].calls[0][0].arguments
    assert args == {"phone": "[pd:number]", "q": ["[pd:email]"], "n": 12500000}


@pytest.mark.parametrize("text", ["A12345678", "SSN-123-45-6789", "ID-123456789", "mob-55123456", "PP12345678",
                                  "X-12345678"])
def test_m7_passports_ids_and_prefixed_phones_are_masked(text):
    out = mask(text)
    assert "[pd:" in out and sum(c.isdigit() for c in out) < 4, out


def test_m9_scheduled_block_pd_none_is_recomputed():
    from runtime.redact import redact_item
    from runtime.schedule import _mask_blocks
    src = {"content_id": "u0", "trust": "untrusted", "role": "tool", "turn": 1, "text": '{"status":"paid","n":"Ali"}',
           "data_class": "C2", "source": "tool:sales_order.get", "transform": "parse", "flags": ["pd"]}
    red = redact_item(src, "order_summary.v1", "u2")
    fake = {"content_id": "u3", "trust": "untrusted", "text": '{"status":"paid"}', "flags": ["pd_none"],
            "transform": "redact", "parents": ["u0"]}  # claims redact, but no profile in its source
    req = {"blocks": [{"content_id": "u1", "trust": "untrusted", "text": "Sara from Riyadh", "flags": ["pd_none"]},
                      red, fake]}
    out = _mask_blocks(req)["blocks"]
    assert [b["flags"] for b in out] == [["pd"], ["pd_none"], ["pd"]]


@pytest.mark.parametrize("text", ["ACC-SINV-2026-00012", "SAL-ORD-2026-00001", "ACC-SINV-RET-2026-00001",
                                  "CN-2026-0001", "PUR-ORD-2026-00007"])
def test_m7_reviewed_document_numbers_are_kept(text):
    assert mask(text) == text


@pytest.mark.parametrize("text,want", [("٢٠٢٦-١٢-٠٧", "٢٠٢٦-١٢-٠٧"), ("on ٠٧/١٢/٢٠٢٦", "on ٠٧/١٢/٢٠٢٦")])
def test_low_arabic_indic_dates_are_kept(text, want):
    assert mask(text) == want  # needs _fold_digits: the date pattern holds ASCII literals


def test_low_punycode_tld_is_masked_whole():
    assert mask("a.b@example.xn--mgbaam7a8h ok") == "[pd:email] ok"


def test_low_refused_market_never_builds_a_model_port():
    from agui.ports import Principal, RuntimeContext
    from runtime import MemoryTraceStore, SequentialIds, TickClock
    from runtime.agui_adapter import AguiRuntimeAdapter
    made = []
    rt = AguiRuntimeAdapter(tools=None, tool_defs=lambda t: [], clock=TickClock(), ids=SequentialIds(),
                            traces=MemoryTraceStore(), model_for=lambda p, r: made.append(p),
                            market_for=lambda t: "EG")
    evs = list(rt.run(RuntimeContext(Principal("t_eg", "u1", ("owner",), "s1"), "th", "r1", "hi")))
    assert made == [] and "ai_unavailable_market" in repr(evs)


# cross-model review of the round 1 fix
@pytest.mark.parametrize("text", [f"{p}-2026-00001" for p in (
    "HR-EXP", "HR-LAP", "HR-EMP", "MFG-WO", "ACC-PSINV", "CRM-LEAD", "CRM-OPP", "TASK", "PROJ", "MAT-SR", "ACC-SUB",
    "ACC-PRQ", "ACC-ASS", "MAT-LCV", "STO-PICK", "MAT-PAC", "SER-WRN")] + [
    "1,250.00 SAR", "12500000.00", "1,250,000.00", "INV-2026-00012",
    "Order SO-2026-00012 total 12,500.00 SAR due 2026-12-31"])
def test_engine_naming_series_and_amounts_are_kept(text):
    assert mask(text) == text


@pytest.mark.parametrize("text", ["A12345678", "SSN-123-45-6789", "ID-123456789", "mob-55123456", "1.0551234567",
                                  "12.2345678901"])
def test_ids_and_long_fractions_stay_masked(text):
    out = mask(text)
    assert "[pd:" in out and sum(c.isdigit() for c in out) < 3, out


def test_series_number_followed_by_an_amount_or_phone():
    assert mask("INV-2026-00012 12,500.00") == "INV-2026-00012 12,500.00"
    assert mask("ACC-SINV-2026-00012 12,500.00") == "ACC-SINV-2026-00012 12,500.00"
    assert mask("INV-2026-00012 0551234567") == "INV-2026-00012 [pd:number]"


# round 2 fix-check: N1, a span that starts inside an earlier one and runs past its end is masked too
@pytest.mark.parametrize("text, secret", [
    ("+966551234567 2345678901", "2345678901"), ("+966551234567\t2345678901", "2345678901"),
    ("+966551234567-2345678901", "2345678901"), ("+966551234567 (2345678901)", "2345678901"),
    ("+97155123456 784199012345678", "784199012345678"),
    ("+966551234567 5sara@example.com", "sara@example.com"), ("0551234567\t2ali@gmail.com", "ali@gmail.com")])
def test_n1_overlapping_span_is_extended_not_skipped(text, secret):
    out = mask(text)
    assert secret not in out and "[pd:" in out and not any(c.isdigit() for c in out), out


def test_n1_spreadsheet_row_through_mask_request():
    from privacy.gate import mask_request
    from runtime import ModelRequest, Step, ToolCall
    from runtime.untrusted import wrap_data
    row = "Sara\t+966551234567\t1012345678\tRiyadh"
    call = ToolCall("c0", "customer.find", {"q": row})
    r = mask_request(ModelRequest(instructions="S", user_turn=row, steps=(Step(row, ((call, row),)),),
                                  data=(wrap_data("d1", "tool:x", row),), tools=(), tainted=False))
    s = r.steps[0]
    for out in (r.user_turn, s.text, s.calls[0][1], s.calls[0][0].arguments["q"], r.data[0].text):
        assert "1012345678" not in out and "Sara" in out and "Riyadh" in out, out


# N2: a phone, ID or IBAN after a year is not an engine naming series
@pytest.mark.parametrize("text", ["TEL-2010-12345678", "MOB-2010-1234-5678", "TEL-2012-345-6789", "ID-1990-123456789",
                                  "PASS-2019-12345678", "IBAN-2026-123456789"])
def test_n2_year_then_identifier_is_masked(text):
    out = mask(text)
    assert "[pd:" in out and sum(c.isdigit() for c in out) < 4, out


# R1: every credential name is dropped like `password`; ordinary names that contain the letters are kept
CREDS = ("token", "tokens", "auth_token", "refresh_token", "otp", "pin", "passwd", "pwd", "passphrase", "private_key",
         "signing_key", "privateKey")
PLAIN = ("id", "shipping_address", "spinner", "topic", "opinion", "keyboard", "private_note")


@pytest.mark.parametrize("name", CREDS)
def test_r1_credential_names_are_access(name):
    assert field_class(name, None, "user") == "access"
    assert field_class(name) == "access"


def test_r1_credentials_dropped_by_filter_result_and_ordinary_names_kept():
    names = CREDS + PLAIN
    schema = {"type": "object", "properties": {k: {"type": "string"} for k in names}}
    tdef = {"name": "user.get", "entity": "user", "output_schema": schema, "requires": {"roles": ["owner"]},
            "field_access": {"hidden_by_role": {}, "unread_by_role": {}}}
    out = filter_result(tdef, ("owner",), {k: "v" for k in names})
    assert set(out) == set(PLAIN), out
    metric = {"name": "report.run", "entity": None, "requires": {"roles": ["owner"]}}
    assert set(filter_result(metric, ("owner",), {k: "v" for k in names})) == set(PLAIN)


@pytest.mark.parametrize("text, expected", [
    ("+966551234567 12,500.00 SAR", "[pd:phone] 12,500.00 SAR"),
    ("+966551234567\t12,500.00", "[pd:phone]\t12,500.00"),
    ("0551234567 1,250,000.00", "[pd:number] 1,250,000.00"),
    ("2345678901 12,500", "[pd:number] 12,500"),
    ("2345678901 ١٢٬٥٠٠", "[pd:number] ١٢٬٥٠٠"),
    ("0551234567,0559876543", "[pd:number],[pd:number]"),
])
def test_an_amount_after_an_identifier_is_not_cut(text, expected):
    """Fix-check round 2 follow-up: a run never ends just before a `,ddd` group, so the amount keeps its digits."""
    assert mask(text) == expected


@pytest.mark.parametrize("text", ["1012 345 678,000", "1012345 678,000", "١٠١٢٣٤٥ ٦٧٨٬٠٠٠", "+966 551 234 567,123",
                                  "055 123 45 67,500", "784-1990-1234567-1,000", "MOB-2010-123456 7890",
                                  "TEL-2010-123456 78"])
def test_the_amount_rule_never_shows_an_identifier_digit(text):
    """Review of the amount rule: the cut is made only after a space or tab and only when the masked part still
    holds a whole identifier, so no digit of a grouped ID or phone before `,ddd` is shown; a series followed by a
    short spaced tail is not a series."""
    out = mask(text)
    digits = [c for c in out.split("[pd:")[0] + out.rsplit("]", 1)[-1].replace("٬", ",").split(",")[0] if c.isdigit()]
    assert "[pd:" in out and not digits, out


@pytest.mark.parametrize("text", ["INV-2026-00001 500", "HR-EXP-2026-00001 25 SAR", "SO-2026-00042 12 units",
                                  "SINV-2026-00001 450.00", "INV-2026-00012 12,500.00"])
def test_a_zero_padded_series_and_the_figure_after_it_are_kept(text):
    assert mask(text) == text


@pytest.mark.parametrize("text", ["MOB-2010-123456 7890", "MOB-2010-123456 7890", "TEL-2010-123456 78"])
def test_a_year_shaped_phone_with_a_spaced_tail_is_masked(text):
    assert "[pd:" in mask(text) and "7890" not in mask(text) and "123456" not in mask(text)


def test_an_amount_after_a_no_break_space_keeps_its_digits():
    assert mask("1012345678 12,500") == "[pd:number] 12,500"


# round 3 fix-check: M1 (a phone with the `00` international prefix and dots), L3 (the international floor of 12 digits)
@pytest.mark.parametrize("text", ["tel 00971.50.123.4567", "00.966.55.123.4567", "00971-50.123.4567", "0055.123.4567"])
def test_m1_double_zero_prefix_phone_with_dots_is_masked(text):
    out = mask(text)
    assert "[pd:phone]" in out and out.count("[pd:") == 1 and sum(c.isdigit() for c in out) <= 4, out
    assert "971" not in out and "966" not in out and "123" not in out, out


def test_l3_international_phone_with_fewer_than_12_masked_digits_is_masked_whole():
    """The amount cut needs 12 masked digits for an international phone: 11 are masked whole, so no digit shows."""
    assert mask("+9665512345 6 12,500") == "[pd:phone]"
    assert mask("+96655123456 7 12,500") == "[pd:phone] 12,500"


@pytest.mark.parametrize("text, expected", [("050 123 45 67,890", "[pd:number]"), ("+971 50 123 45 67,890", "[pd:phone]"),
                                            ("055 123 45 67,500.25 SAR", "[pd:number] SAR")])
def test_a_refused_amount_cut_leaves_no_amount_fragment(text, expected):
    """Independent review of round 3: when the cut is refused, the `,ddd` groups and decimals are masked too, so no
    partial amount (`,890`) is left for a model to read as a figure."""
    assert mask(text) == expected
