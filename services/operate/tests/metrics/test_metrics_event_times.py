"""OPR-046: an event's time as the event contract writes it, UTC with or without a fraction of a second. Our own event
stream stamps milliseconds, so the metrics must read them."""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services/blueprint/events"))

from evstream import Context, MemoryStore, build_event  # noqa: E402

from metrics import MetricError, MetricService, Principal, default_registry, registry  # noqa: E402

T = "t_abc"
OWNER = Principal(tenant_id=T, user_id="u1", role_ids=frozenset({"owner"}))
CONTRACT = json.loads((ROOT / "services/blueprint/events/schemas/envelope.schema.json").read_text(encoding="utf-8"))[
    "properties"]["occurred_at"]["pattern"]


def event(when, typ="document.issued", seq=1):
    data = {"document_type": "invoice", "currency": "SAR", "total": "10.00", "tax_total": "1.00", "amount": "4.00"}
    return {"event_id": f"E{seq}", "type": typ, "tenant_id": T, "sequence": seq, "occurred_at": when, "data": data}


def count(when, period="2026-11"):
    svc = MetricService(default_registry(), lambda t: [event(when)])
    return svc.get(OWNER, "sales.order_count", {"period": period})["value"]


def owed(events, as_of):
    svc = MetricService(default_registry(), lambda t: events)
    return svc.get(OWNER, "finance.receivables_outstanding", {"as_of": as_of, "currency": "SAR"})["value"]


def test_an_event_of_our_own_stream_is_read():
    store, ctx = MemoryStore(), Context(T, "user", "u1", "erp", correlation_id="c1")
    clock = iter(datetime(2026, 11, 30, 23, 59, 59, 999000, tzinfo=timezone.utc) for _ in range(9)).__next__
    data = {"einvoice_status": "cleared", "document_id": "INV-1", "document_type": "invoice", "currency": "SAR",
            "total": "10.00", "tax_total": "1.00"}
    stored = store.append(build_event(ctx, "document.issued", data, clock=clock,
                                      subject={"entity": "invoice", "id": "INV-1"}))
    assert stored["occurred_at"] == "2026-11-30T23:59:59.999Z"
    svc = MetricService(default_registry(), lambda t: store.read(t, 0, 1000))
    money = {"period": "2026-11", "currency": "SAR"}
    assert svc.get(OWNER, "sales.order_count", {"period": "2026-11"})["value"] == 1
    assert svc.get(OWNER, "sales.revenue", money)["value"] == "10.00"
    assert svc.get(OWNER, "sales.revenue_net", money)["value"] == "9.00"
    assert svc.get(OWNER, "finance.receivables_outstanding", {"as_of": "2026-11-30", "currency": "SAR"})[
        "value"] == "10.00"
    assert svc.get(OWNER, "sales.order_count", {"period": "2026-12"})["value"] == 0


def test_the_last_millisecond_counts_in_its_own_month():
    assert (count("2026-11-30T23:59:59.999Z"), count("2026-11-30T23:59:59.999999Z")) == (1, 1)
    assert count("2026-11-30T23:59:59.999Z", "2026-12") == 0
    assert (count("2026-12-01T00:00:00.000Z"), count("2026-12-01T00:00:00.000Z", "2026-12")) == (0, 1)
    assert (count("2026-10-31T23:59:59.999Z"), count("2026-11-01T00:00:00.001Z")) == (0, 1)


def test_the_last_millisecond_counts_on_its_own_day():
    late = [event("2026-11-20T23:59:59.999Z"), event("2026-11-20T23:59:59.999Z", "payment.created", 2)]
    assert (owed(late, "2026-11-19"), owed(late, "2026-11-20")) == ("0.00", "6.00")
    assert owed([event("2026-11-21T00:00:00.000Z")], "2026-11-20") == "0.00"


@pytest.mark.parametrize("when", [
    "2026-11-02T10:00:00Z", "2026-11-02T10:00:00.5Z", "2026-11-02T10:00:00.12Z", "2026-11-02T10:00:00.123Z",
    "2026-11-02T10:00:00.123456Z", "2026-11-02T10:00:00.000000Z"])
def test_every_form_the_contract_allows_is_read(when):
    assert re.search(CONTRACT, when) and count(when) == 1


@pytest.mark.parametrize("fraction,micros", [("", 0), (".5", 500000), (".12", 120000), (".123", 123000),
                                             (".1234", 123400), (".000001", 1), (".123456", 123456)])
def test_every_form_is_read_exactly_by_an_older_python(fraction, micros, monkeypatch):
    class Older(datetime):
        """`fromisoformat` before Python 3.11: no `Z`, and a fraction of 3 or 6 digits only."""
        @classmethod
        def fromisoformat(cls, s):
            if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{3}(\d{3})?)?(\+\d\d:\d\d)?", s):
                raise ValueError(s)
            return datetime.fromisoformat(s)
    monkeypatch.setattr(registry, "datetime", Older)
    assert registry._read_time(f"2026-11-02T10:00:00{fraction}Z") == datetime(2026, 11, 2, 10, 0, 0, micros, timezone.utc)


@pytest.mark.parametrize("when", [
    "2026-11-02T10:00:00.Z", "2026-11-02T10:00:00.1234567Z", "2026-11-02T10:00:00,123Z", "2026-11-02T10:00:00.123",
    "2026-11-02T10:00:00.123+00:00", "2026-11-02T10:00:00.123+03:00", "2026-11-02t10:00:00.123z",
    "2026-11-02 10:00:00.123Z", "2026-11-2T10:00:00.123Z", "2026-11-02T10:00:00.12 Z", "2026-11-02T10:00:00.-12Z",
    " 2026-11-02T10:00:00.123Z", "2026-11-02T10:00.123Z", "20261102T100000.123Z"])
def test_a_form_outside_the_contract_is_refused(when):
    assert not re.search(CONTRACT, when)
    with pytest.raises(MetricError) as e:
        count(when)
    assert e.value.code == "MET-006"


@pytest.mark.parametrize("when", [
    "2026-02-29T10:00:00.123Z", "2026-11-31T10:00:00.123Z", "2026-11-02T24:00:00.000Z", "2026-11-02T23:59:60.000Z",
    "0000-11-02T10:00:00.123Z", "2026-11-02T10:00:00.123Z\n", "2026-11-02T10:00:00.١٢٣Z", "٢٠٢٦-11-02T10:00:00.123Z",
    type("Text", (str,), {})("2026-11-02T10:00:00.123Z")])
def test_a_time_that_does_not_exist_or_is_not_plain_text_is_refused(when):
    with pytest.raises(MetricError) as e:
        count(when)
    assert e.value.code == "MET-006"
