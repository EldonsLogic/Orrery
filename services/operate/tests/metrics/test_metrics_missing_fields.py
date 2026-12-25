"""OPR-046: an event of a type a metric reads, without a field the metric needs, refuses the figure. It is never counted
as zero and never left out in silence. The first events are built by our own `build_event`, with the registered data."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "services/blueprint/events"))

from evstream import Context, MemoryStore, build_event  # noqa: E402

from metric_people import reads_all  # noqa: E402
from metrics import MetricError, MetricService, default_registry  # noqa: E402

T = "t_abc"
OWNER = reads_all(T, "u1", "owner")
SAR = {"currency": "SAR"}
C1 = {"customer_id": "C1"}
REGISTERED = {"einvoice_status": "cleared", "document_id": "INV-1", "posting_date": "2026-11-10"}  # data.record.schema.json, document_issued
INVOICE = {**REGISTERED, **SAR, **C1, "document_type": "invoice", "total": "10.00", "tax_total": "1.00"}
PAYMENT = {**SAR, "amount": "4.00", "posting_date": "2026-11-10"}
ASKS = [("sales.revenue", SAR), ("sales.revenue", {**SAR, **C1}), ("sales.revenue_net", SAR), ("sales.order_count", {}),
        ("sales.order_count", C1), ("finance.receivables_outstanding", SAR)]


def stored(*data):
    store, ctx = MemoryStore(), Context(T, "system", "s1", "erp", correlation_id="c1")
    for d in data:
        store.append(build_event(ctx, "document.issued", d, subject={"entity": "sales_invoice", "id": "INV-1"},
                                 clock=lambda: datetime(2026, 11, 10, 9, 0, 0, 123000, tzinfo=timezone.utc)))
    return store.read(T, 0, 1000)


def event(seq, data, typ="document.issued"):
    return {"event_id": f"E{seq}", "type": typ, "tenant_id": T, "sequence": seq,
            "occurred_at": "2026-11-10T09:00:00.123Z", "data": data}


def answer(events, metric, params, month="2026-11", day="2026-11-30"):
    """The figure, or the refusal code."""
    svc = MetricService(default_registry(), lambda t: events)
    when = {"as_of": day} if metric.startswith("finance.") else {"period": month}
    try:
        return svc.get(OWNER, metric, {**when, **params})["value"]
    except MetricError as e:
        return e.code


@pytest.mark.parametrize("metric,params", ASKS)
def test_a_document_as_our_registry_describes_it_is_refused_not_zero(metric, params):
    assert answer(stored(REGISTERED), metric, params) == "MET-006"
    assert answer(stored(INVOICE, REGISTERED), metric, params) == "MET-006"  # nor is the rest given as the whole


@pytest.mark.parametrize("metric,params", ASKS)
@pytest.mark.parametrize("kind", [None, "", 5, "Invoice", "sales_invoice", "debit_note"])
def test_a_document_that_is_neither_invoice_nor_credit_note_is_refused(metric, params, kind):
    assert answer([event(1, {**INVOICE, "document_type": kind})], metric, params) == "MET-006"


@pytest.mark.parametrize("metric,params", ASKS)
def test_an_empty_period_is_still_zero(metric, params):
    zero = 0 if metric == "sales.order_count" else "0.00"
    assert answer([], metric, params) == zero
    other_period = {"month": "2026-12"} if "finance" not in metric else {"day": "2026-11-09"}
    assert answer(stored(INVOICE), metric, params, **other_period) == zero
    undated = event(9, {k: v for k, v in INVOICE.items() if k != "posting_date"})
    assert answer([*stored(INVOICE), undated], metric, params, **other_period) == "MET-006"  # it may belong here


@pytest.mark.parametrize("metric,params,field,code", [
    ("sales.revenue", SAR, "total", "MET-006"), ("sales.revenue", SAR, "currency", "MET-005"),
    ("sales.revenue_net", SAR, "total", "MET-006"), ("sales.revenue_net", SAR, "currency", "MET-005"),
    ("sales.revenue_net", SAR, "tax_total", "MET-006"),
    ("finance.receivables_outstanding", SAR, "total", "MET-006"),
    ("finance.receivables_outstanding", SAR, "currency", "MET-005"),
    ("finance.receivables_outstanding", SAR, "amount", "MET-006")])
def test_each_other_field_a_metric_needs_is_refused_when_missing(metric, params, field, code):
    def without(data):
        return {k: v for k, v in data.items() if k != field}
    assert answer([event(1, INVOICE), event(2, PAYMENT, "payment.created")], metric, params) in ("10.00", "9.00", "6.00")
    assert answer([event(1, without(INVOICE)), event(2, without(PAYMENT), "payment.created")], metric, params) == code


@pytest.mark.parametrize("metric,params", ASKS)
def test_two_documents_without_an_id_are_refused_not_counted_as_one(metric, params):
    for lost in ({}, {"event_id": None}, {"event_id": ""}):
        events = [{**{k: v for k, v in event(n, INVOICE).items() if k != "event_id"}, **lost} for n in (1, 2)]
        assert answer(events, metric, params) == "MET-006"
