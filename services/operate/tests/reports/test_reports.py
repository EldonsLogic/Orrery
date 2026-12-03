import pytest

from metrics import MetricService, Principal, default_registry
from reports import ReportBuilder, ReportError

from pathlib import Path

OPERATE_ROOT = Path(__file__).resolve().parents[4]
T = "t_abc"
OWNER = Principal(tenant_id=T, user_id="u1", role_ids=frozenset({"owner"}))
CLERK = Principal(tenant_id=T, user_id="u2", role_ids=frozenset({"warehouse"}))
ACCT = Principal(tenant_id=T, user_id="u3", role_ids=frozenset({"accountant"}))


def inv(seq, when, total):
    return {"event_id": f"E{seq}", "type": "document.issued", "tenant_id": T, "sequence": seq,
            "occurred_at": when, "data": {"document_id": f"INV-{seq}", "document_type": "invoice",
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
    ({"metrics": [{"ref": "sales.nope"}]}, "RPT-003"),               # unknown metric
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
    # tenant mismatch in the principal's events refuses everything
    other = Principal("t_other", "u1", frozenset({"owner"}))
    with pytest.raises(ReportError) as e:
        b.run(other, report, {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "RPT-007"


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
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((OPERATE_ROOT / "contracts" / "blueprint.schema.json").read_text())
    sub = {"$schema": schema.get("$schema"), "$defs": schema["$defs"], "$ref": "#/$defs/report"}
    jsonschema.validate(builder().draft(OWNER, "x"), sub)
