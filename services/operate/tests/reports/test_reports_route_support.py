"""OPR-046 (ADR-0126 items 4 (g), 5, 16): the public valid-definition check, MET-004 kept distinct, one event load
per run, no cache writes from a run, and a checkpoint the run calls before each metric."""
import pytest

from metrics import MetricError, MetricService, Principal, default_registry
from reports import ReportBuilder, ReportError

T = "t_abc"
OWNER = Principal(tenant_id=T, user_id="u1", role_ids=frozenset({"owner"}))
GOOD = {"id": "monthly_sales", "kind": "report", "labels": {"ar": "المبيعات الشهرية", "en": "Monthly sales"},
        "metrics": [{"ref": "sales.revenue", "display": "kpi"}, {"ref": "sales.order_count"}],
        "visibleToRoles": ["owner"]}
PARAMS = {"period": "2026-11", "currency": "SAR"}


def inv(seq, tenant=T):
    return {"event_id": f"E{seq}", "type": "document.issued", "tenant_id": tenant, "sequence": seq,
            "occurred_at": "2026-11-02T10:00:00Z", "data": {"document_id": f"INV-{seq}",
                                                           "document_type": "invoice", "total": "5.00", "posting_date": "2026-11-02",
                                                           "currency": "SAR"}}


def test_check_definition_is_public_and_accepts_provenance():
    ReportBuilder.check_definition(GOOD)
    ReportBuilder.check_definition(dict(GOOD, provenance={"source": "interview"}))
    for bad in (None, "x", dict(GOOD, id="Bad Id"), dict(GOOD, extra=1), {k: v for k, v in GOOD.items() if k != "labels"}):
        with pytest.raises(ReportError) as e:
            ReportBuilder.check_definition(bad)
        assert e.value.code == "RPT-001"


def test_run_keeps_tenant_mismatch_distinct():
    svc = MetricService(default_registry(), lambda t: [inv(1, tenant="t_other")])
    with pytest.raises(MetricError) as e:
        ReportBuilder(svc, None).run(OWNER, GOOD, PARAMS)
    assert e.value.code == "MET-004"


def test_run_uses_one_snapshot_and_writes_no_cache():
    calls = []
    svc = MetricService(default_registry(), lambda t: calls.append(t) or [inv(1), inv(2)])
    snap = svc.snapshot(OWNER)
    out = ReportBuilder(svc, None).run(OWNER, GOOD, PARAMS, events=snap, cache=False)
    assert len(calls) == 1 and [r["value"] for r in out["rows"]] == ["10.00", 2]
    assert svc.cache_size(T) == 0


def test_run_checkpoint_failure_refuses_with_rpt_007():
    seen = []

    def checkpoint():
        seen.append(1)
        if len(seen) == 2:
            raise TimeoutError("deadline")
    svc = MetricService(default_registry(), lambda t: [inv(1)])
    with pytest.raises(ReportError) as e:
        ReportBuilder(svc, None).run(OWNER, GOOD, PARAMS, checkpoint=checkpoint)
    assert e.value.code == "RPT-007" and len(seen) == 2
