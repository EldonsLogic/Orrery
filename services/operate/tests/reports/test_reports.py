import pytest

from metrics import MetricError, MetricService, Principal, default_registry
from reports import ReportBuilder, ReportError

from pathlib import Path

OPERATE_ROOT = Path(__file__).resolve().parents[4]
T = "t_abc"
OWNER = Principal(tenant_id=T, user_id="u1", role_ids=frozenset({"owner"}))
CLERK = Principal(tenant_id=T, user_id="u2", role_ids=frozenset({"warehouse"}))
ACCT = Principal(tenant_id=T, user_id="u3", role_ids=frozenset({"accountant"}))


def inv(seq, when, total):
    return {"event_id": f"E{seq}", "type": "document.issued", "tenant_id": T, "sequence": seq,
            "occurred_at": when, "data": {"document_id": f"INV-{seq}", "document_type": "invoice", "posting_date": when[:10],
                                          "total": total, "currency": "SAR"}}


EVENTS = [inv(1, "2026-11-02T10:00:00Z", "100.00"), inv(2, "2026-11-10T10:00:00Z", "50.50")]


def builder(drafter=None, events=EVENTS):
    svc = MetricService(default_registry(), lambda t: list(events))
    return ReportBuilder(svc, drafter or (lambda p, text, catalog: GOOD))


GOOD = {"id": "monthly_sales", "kind": "report",
        "labels": {"ar": "المبيعات الشهرية", "en": "Monthly sales"},
        "metrics": [{"ref": "sales.revenue", "display": "kpi"}, {"ref": "sales.order_count"}],
        "visibleToRoles": ["owner"]}


def test_draft_becomes_blueprint_report_with_provenance():
    r = builder().draft(OWNER, "monthly sales")
    assert r["id"] == "monthly_sales" and r["metrics"][0]["ref"] == "sales.revenue"
    assert r["provenance"] == {"source": "interview", "ref": "report_builder", "humanEdited": False}


def test_drafter_sees_only_catalog_of_caller():
    seen = {}

    def d(p, text, catalog):
        seen["ids"] = [m["id"] for m in catalog]
        return GOOD
    builder(d).draft(OWNER, "x")
    assert "sales.revenue" in seen["ids"]
    with pytest.raises(ReportError) as e:
        builder(d).draft(CLERK, "x")  # clerk sees no metric: nothing to build from
    assert e.value.code == "RPT-002"


@pytest.mark.parametrize("patch,code", [
    ({"metrics": [{"ref": "sales.nope"}]}, "RPT-004"),               # unknown looks like unreadable (no oracle)
    ({"id": "monthly_sales\n"}, "RPT-001"),                         # trailing newline is not an id
    ({"visibleToRoles": ["owner\n"]}, "RPT-001"),
    ({"metrics": [{"ref": "sales.revenue\n"}]}, "RPT-001"),
    ({"labels": {"ar": "x", "en": "Sales 9,999,999 target hit"}}, "RPT-001"),   # model-written figure in a label
    ({"labels": {"ar": "مبيعات ٩٩٩٩", "en": "Sales"}}, "RPT-001"),
    ({"labels": {"ar": "x", "en": "Up 12%"}}, "RPT-001"),
    ({"groupBy": "x"}, "RPT-001"),
    ({"filters": []}, "RPT-001"),
    ({"schedule": "daily"}, "RPT-009"),
    ({"filters": [{"field": "customer", "type": "link"}]}, "RPT-009"),
    ({"entity": "invoice"}, "RPT-001"),
    ({"metrics": [{"ref": "sales.revenue", "groupBy": ["customer"]}]}, "RPT-009"),
    ({"metrics": []}, "RPT-001"),
    ({"id": "Bad Id"}, "RPT-001"),
    ({"extra": 1}, "RPT-001"),                                      # unknown key, no SQL/formula smuggling
    ({"labels": {"en": "only"}}, "RPT-001"),
    ({"visibleToRoles": []}, "RPT-001"),
    ({"metrics": [{"ref": "sales.revenue", "formula": "1+1"}]}, "RPT-001"),
    ({"metrics": [{"ref": "sales.revenue", "display": "pyramid"}]}, "RPT-001"),
])
def test_invalid_drafts_refused(patch, code):
    draft = {**GOOD, **patch}
    with pytest.raises(ReportError) as e:
        builder(lambda p, t, c: draft).draft(OWNER, "x")
    assert e.value.code == code


def test_cannot_include_metric_caller_cannot_read():
    import dataclasses
    reg = default_registry()
    reg["sales.order_count"] = dataclasses.replace(reg["sales.order_count"], roles=frozenset({"owner"}))
    b = ReportBuilder(MetricService(reg, lambda t: []), lambda p, t, c: GOOD)
    with pytest.raises(ReportError) as e:
        b.draft(ACCT, "x")  # accountant may not read order_count, so cannot put it in a report
    assert e.value.code == "RPT-004"


def test_visible_roles_must_not_widen_beyond_metric_roles():
    draft = {**GOOD, "visibleToRoles": ["owner", "warehouse"]}
    with pytest.raises(ReportError) as e:
        builder(lambda p, t, c: draft).draft(OWNER, "x")
    assert e.value.code == "RPT-005"


def test_drafter_failure_and_non_dict_fail_closed():
    def boom(*a):
        raise RuntimeError("model down")
    for d in (boom, lambda p, t, c: "not a dict", lambda p, t, c: None):
        with pytest.raises(ReportError) as e:
            builder(d).draft(OWNER, "x")
        assert e.value.code == "RPT-006"


def test_user_text_is_data_and_bounded():
    with pytest.raises(ReportError) as e:
        builder().draft(OWNER, "x" * 5001)
    assert e.value.code == "RPT-001"


def test_run_computes_figures_in_code_with_tenant_and_permissions():
    b = builder()
    report = b.draft(OWNER, "x")
    out = b.run(OWNER, report, {"period": "2026-11", "currency": "SAR"})
    rev = out["rows"][0]
    assert rev["metric_id"] == "sales.revenue" and rev["value"] == "150.50" and rev["display"] == "kpi"
    assert out["rows"][1]["value"] == 2 and out["rows"][1]["display"] == "table"
    # viewer role is checked from the caller, not from the report
    with pytest.raises(ReportError) as e:
        b.run(CLERK, report, {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "RPT-005"
    # tenant mismatch in the principal's events refuses everything, and stays distinguishable (ADR-0126 item 5)
    other = Principal("t_other", "u1", frozenset({"owner"}))
    with pytest.raises(MetricError) as e:
        b.run(other, report, {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "MET-004"


def test_run_params_not_applicable_to_a_metric_are_split_per_metric():
    # count metric takes only period; money metric takes period+currency; one params dict serves both
    b = builder()
    out = b.run(OWNER, b.draft(OWNER, "x"), {"period": "2026-11", "currency": "SAR"})
    assert out["rows"][1]["params"] == {"period": "2026-11"}


def test_run_a_bad_report_is_refused_even_if_saved_earlier():
    b = builder()
    bad = {**GOOD, "metrics": [{"ref": "sales.revenue", "formula": "1"}], "provenance": {}}
    with pytest.raises(ReportError) as e:
        b.run(OWNER, bad, {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "RPT-001"


def test_narrative_numbers_must_match_computed_figures():
    b = builder()
    out = b.run(OWNER, b.draft(OWNER, "x"), {"period": "2026-11", "currency": "SAR"})
    assert b.check_narrative(out, "Revenue was 150.50 SAR from 2 invoices in 2026-11.") is True
    for text in ("Revenue was 151.00 SAR", "Revenue was 150.50 from 3 invoices", "up 12% on October"):
        with pytest.raises(ReportError) as e:
            b.check_narrative(out, text)
        assert e.value.code == "RPT-008"


def test_narrative_handles_arabic_digits_and_separators():
    b = builder()
    out = b.run(OWNER, b.draft(OWNER, "x"), {"period": "2026-11", "currency": "SAR"})
    assert b.check_narrative(out, "الإيرادات ١٥٠٫٥٠ من ٢ فواتير في ٢٠٢٦-١١") is True
    with pytest.raises(ReportError):
        b.check_narrative(out, "الإيرادات ١٦٠٫٥٠")


def test_error_messages_carry_no_data():
    with pytest.raises(ReportError) as e:
        builder(lambda p, t, c: {**GOOD, "id": "Secret 123"}).draft(OWNER, "x")
    assert "Secret" not in str(e.value) and e.value.code == "RPT-001"


def test_draft_validates_against_blueprint_report_schema():
    import json
    import os
    # In CI a missing jsonschema is a failure, not a skip; locally the test skips when it is not installed.
    jsonschema = __import__("jsonschema") if os.environ.get("CI") else pytest.importorskip("jsonschema")
    schema = json.loads((OPERATE_ROOT / "contracts" / "blueprint.schema.json").read_text())
    sub = {"$schema": schema.get("$schema"), "$defs": schema["$defs"], "$ref": "#/$defs/report"}
    jsonschema.validate(builder().draft(OWNER, "x"), sub)


def test_small_numbers_in_labels_are_allowed():
    draft = {**GOOD, "labels": {"ar": "أفضل 10", "en": "Top 10 sales"}}
    assert builder(lambda p, t, c: draft).draft(OWNER, "x")["labels"]["en"] == "Top 10 sales"


def test_run_params_are_copied_not_shared_with_the_cache():
    b = builder()
    report = b.draft(OWNER, "x")
    out = b.run(OWNER, report, {"period": "2026-11", "currency": "SAR"})
    out["rows"][0]["params"]["currency"] = "AED"
    again = b.run(OWNER, report, {"period": "2026-11", "currency": "SAR"})
    assert again["rows"][0]["params"]["currency"] == "SAR"


def test_unreadable_and_unknown_metric_give_the_same_code_in_draft_and_run():
    import dataclasses
    reg = default_registry()
    reg["sales.order_count"] = dataclasses.replace(reg["sales.order_count"], roles=frozenset({"owner"}))
    b = ReportBuilder(MetricService(reg, lambda t: []), lambda p, t, c: GOOD)
    codes = set()
    for ref in ("sales.order_count", "sales.nope"):
        draft = {**GOOD, "metrics": [{"ref": ref}]}
        b2 = ReportBuilder(b._svc, lambda p, t, c, d=draft: d)
        with pytest.raises(ReportError) as e:
            b2.draft(ACCT, "x")
        codes.add(e.value.code)
        with pytest.raises(ReportError) as e:
            b.run(ACCT, {**draft, "visibleToRoles": ["accountant"]}, {"period": "2026-11", "currency": "SAR"})
        codes.add(e.value.code)
    assert codes == {"RPT-004"}


def test_run_metric_refusal_maps_to_rpt_007_and_loader_failure_is_coded():
    def boom(tenant):
        raise OSError("db down")
    b = ReportBuilder(MetricService(default_registry(), boom), lambda p, t, c: GOOD)
    with pytest.raises(ReportError) as e:
        b.run(OWNER, GOOD, {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "RPT-007"
    with pytest.raises(ReportError) as e:  # bad period param -> MET-003 -> RPT-007
        builder().run(OWNER, GOOD, {"period": "nope", "currency": "SAR"})
    assert e.value.code == "RPT-007"


def test_run_refuses_non_dict_report_params_and_bad_principal():
    b = builder()
    for rep, par in (("x", {}), (GOOD, "x"), (GOOD, None), (None, {})):
        with pytest.raises(ReportError) as e:
            b.run(OWNER, rep, par)
        assert e.value.code == "RPT-001"
    for who in (None, "u1", Principal("", "u", frozenset({"owner"})), Principal(T, "", frozenset({"owner"}))):
        with pytest.raises(ReportError) as e:
            b.run(who, GOOD, {"period": "2026-11", "currency": "SAR"})
        assert e.value.code == "RPT-007"
        with pytest.raises(ReportError) as e:
            b.draft(who, "x")
        assert e.value.code == "RPT-007"


def test_run_does_not_pass_unrelated_params_through():
    b = builder()
    out = b.run(OWNER, GOOD, {"period": "2026-11", "currency": "SAR", "extra": "1"})
    assert "extra" not in out["rows"][0]["params"]


def test_as_of_metric_and_mixed_grain_report():
    import dataclasses
    reg = default_registry()
    base = reg["sales.order_count"]
    reg["sales.open_count"] = dataclasses.replace(base, id="sales.open_count", grain="as_of")
    b = ReportBuilder(MetricService(reg, lambda t: list(EVENTS)), lambda p, t, c: GOOD)
    rep = {**GOOD, "metrics": [{"ref": "sales.revenue"}, {"ref": "sales.open_count"}]}
    out = b.run(OWNER, rep, {"period": "2026-11", "as_of": "2026-11-30", "currency": "SAR"})
    assert out["rows"][0]["params"] == {"period": "2026-11", "currency": "SAR"}
    assert out["rows"][1]["params"] == {"as_of": "2026-11-30"}


def test_drafter_receives_a_copy_of_the_catalog():
    def d(p, t, catalog):
        catalog.clear()
        return GOOD
    b = builder(d)
    b.draft(OWNER, "x")
    assert b.draft(OWNER, "x")["id"] == "monthly_sales"


# ---- narrative guard (partner review findings 1, 2, 7) -------------------------------------------------

def _out(events=EVENTS, period="2026-11"):
    b = builder(events=events)
    return b, b.run(OWNER, GOOD, {"period": period, "currency": "SAR"})


@pytest.mark.parametrize("text", [
    "Revenue grew 11%",                      # period digits are not a general allow-list
    "2026 invoices were issued",
    "Revenue was 150.50 SAR, up 2026",
    "one hundred percent more",              # number words
    "Revenue doubled",
    "ثلاثة أضعاف",
    "1,50 invoices",                         # comma only as a thousands group
    "2 invoices of 1,5 each",
    "Revenue was 150.5",                     # exact figure only
])
def test_narrative_refuses_unrelated_numbers(text):
    b, out = _out()
    with pytest.raises(ReportError) as e:
        b.check_narrative(out, text)
    assert e.value.code == "RPT-008"


def test_narrative_period_only_in_date_shape():
    b, out = _out()
    assert b.check_narrative(out, "In 2026-11 revenue was 150.50 SAR from 2 invoices.") is True
    with pytest.raises(ReportError):
        b.check_narrative(out, "In 2026-12 revenue was 150.50")
    with pytest.raises(ReportError):
        b.check_narrative(out, "In 11/2026 revenue was 150.50")


def test_narrative_thousands_groups_and_150_count():
    b, out = _out(events=[inv(i, "2026-11-02T10:00:00Z", "1.00") for i in range(1, 151)])
    assert out["rows"][1]["value"] == 150
    assert b.check_narrative(out, "150 invoices") is True
    with pytest.raises(ReportError):
        b.check_narrative(out, "1,50 invoices")
    big = [inv(1, "2026-11-02T10:00:00Z", "1234567.50")]
    b, out = _out(events=big)
    assert b.check_narrative(out, "Revenue 1,234,567.50 SAR") is True
    assert b.check_narrative(out, "Revenue 1234567.50 SAR") is True
    with pytest.raises(ReportError):
        b.check_narrative(out, "Revenue 12,34,567.50 SAR")


def test_narrative_negative_figures_keep_their_sign():
    # the metrics service refuses a negative total (OPR-006), so the sign rule is tested on a hand-made result row
    b, out = _out()
    out["rows"][0]["value"] = "-20.00"
    assert b.check_narrative(out, "Revenue was -20.00 SAR") is True
    assert b.check_narrative(out, "Revenue was \u221220.00 SAR") is True   # unicode minus
    with pytest.raises(ReportError):
        b.check_narrative(out, "Revenue was 20.00 SAR")                   # sign dropped
    b, out = _out()
    with pytest.raises(ReportError):
        b.check_narrative(out, "Revenue was -150.50 SAR")                 # sign added


def test_narrative_malformed_result_is_rpt_008():
    b = builder()
    for bad in ({"rows": [{}]}, {"rows": [{"value": "1", "params": "x"}]}, {"rows": "x"}, {"rows": [None]}, {}, []):
        with pytest.raises(ReportError) as e:
            b.check_narrative(bad, "1")
        assert e.value.code == "RPT-008"
    with pytest.raises(ReportError):
        b.check_narrative({"rows": []}, 5)


# ---- Sam's cross-vendor review of c0d5f760 -----------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "Revenue was x150.50 SAR",          # digits joined to a word character are not skipped
    "from 2invoices",
    "SAR150.50 in revenue",
    "ref A2 and 2026-11x",
    "Revenue was 150.50% of target",    # no metric has a percent unit
    "from 2% of invoices",
    "Revenue was 150.50 USD",           # figure matches, currency does not
    "from 2 SAR invoices",              # a count is not money
    "from 2 $ of invoices",
])
def test_narrative_refuses_unparsed_spans_and_wrong_units(text):
    b, out = _out()
    with pytest.raises(ReportError) as e:
        b.check_narrative(out, text)
    assert e.value.code == "RPT-008"


def test_narrative_accepts_matching_unit_and_currency():
    b, out = _out()
    assert b.check_narrative(out, "Revenue was 150.50 SAR (SAR 150.50) from 2 invoices.") is True


@pytest.mark.parametrize("labels", [
    {"ar": "x", "en": "Sales ten million target"},
    {"ar": "مبيعات مليون", "en": "Sales"},
    {"ar": "x", "en": "Doubled sales"},
])
def test_labels_with_spelled_out_figures_are_refused(labels):
    with pytest.raises(ReportError) as e:
        builder(lambda p, t, c: {**GOOD, "labels": labels}).draft(OWNER, "x")
    assert e.value.code == "RPT-001"


@pytest.mark.parametrize("rows", ["", {}, [], None, ["x"], [{"value": "1", "params": "x"}], [{"value": "1"}]])
def test_narrative_refuses_malformed_row_containers_even_without_digits(rows):
    with pytest.raises(ReportError) as e:
        ReportBuilder.check_narrative({"rows": rows}, "Sales were fine")
    assert e.value.code == "RPT-008"


def test_run_maps_met_002_raised_by_get_after_catalog_lookup():
    from metrics import MetricError
    svc = MetricService(default_registry(), lambda t: list(EVENTS))
    b = ReportBuilder(svc, lambda p, t, c: GOOD)
    report = b.draft(OWNER, "x")

    def get(*a, **k):
        raise MetricError("MET-002")
    svc.get = get  # catalog() succeeds, get() refuses: the mapping at the get call is what is exercised
    with pytest.raises(ReportError) as e:
        b.run(OWNER, report, {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "RPT-004"


def test_every_rpt_code_has_a_plain_catalog_entry():
    import json
    from reports.errors import CODES
    cat = json.loads((OPERATE_ROOT / "contracts" / "tool-api-error-catalog.json").read_text(encoding="utf-8"))
    entries = {e["id"]: e for e in cat["entries"]}
    for code, reason in CODES.items():
        e = entries[f"report_{reason}"]
        assert e["message_key"] == f"errors.domain.report_{reason}" and e["params"] == {}
        assert e["messages"]["en"].strip() and e["messages"]["ar"].strip()
        assert code not in e["messages"]["en"] and "RPT" not in e["messages"]["en"]  # codes stay internal


# ---- Sam's fix-check of 2474749d (round 3) -----------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "Revenue was €150.50",              # N1: a symbol must fit the row currency (SAR)
    "Revenue was $150.50",
    "Revenue was £150.50",
    "Revenue was 150.50 €",
    "Revenue was 150.50 ¥",
    "Revenue was $150.50﷼",             # round 4: a symbol on the other side counts too
    "Revenue was € 150.50 ﷼",
    "Revenue was USD 150.50 SAR",       # a code before the figure counts too
    "Revenue was 150.50 USD SAR",
    "Revenue was 150.50 usd",           # L2: a code in lower or mixed case is still a code
    "Revenue was usd 150.50",
    "Revenue was 150.50 Eur",
    "Revenue was usd 150.50 SAR",
    "Revenue was 150.50 TRY",           # a code that is also an English word still counts in capitals
    "Revenue was TRY 150.50",
])
def test_narrative_refuses_currency_symbol_that_cannot_mean_the_row_currency(text):
    b, out = _out()
    with pytest.raises(ReportError) as e:
        b.check_narrative(out, text)
    assert e.value.code == "RPT-008"


@pytest.mark.parametrize("text", [
    "Revenue was ﷼150.50 from 2 invoices",   # the riyal sign can mean SAR
    "Revenue was 150.50 ﷼",
    "Revenue was SAR 150.50 ﷼",
    "Revenue was ﷼ 150.50 SAR",
    "Revenue was 150.50 sar",           # L2: the row's own code in lower case is fine
])
def test_narrative_accepts_the_riyal_sign_on_a_sar_row(text):
    b, out = _out()
    assert b.check_narrative(out, text) is True


@pytest.mark.parametrize("text", [
    "Revenue was 150.50 SAR from 2 VAT invoices",   # L1: only known currency codes are units
    "Revenue was 150.50 SAR from 2 KSA customers",
    "Try 2 invoices.",                  # round 6: ordinary words are not codes unless in capitals
    "try 2 invoices",
    "Revenue was 150.50 SAR; mad 2 invoices were late",
    "We rub 2 invoices",
    "Cad 2 invoices",
])
def test_narrative_ignores_capital_words_that_are_not_currency_codes(text):
    b, out = _out()
    assert b.check_narrative(out, text) is True
