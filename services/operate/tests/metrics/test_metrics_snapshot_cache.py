"""OPR-046 (ADR-0126 item 16 (b), (c)): one event load per request, a capped per-tenant cache, uncached runs."""
import pytest

from metrics import MetricError, MetricService, Principal, default_registry
from metrics.service import MAX_CACHE_PER_TENANT

T = "t_abc"
OWNER = Principal(tenant_id=T, user_id="u1", role_ids=frozenset({"owner"}))


def inv(seq, when="2026-11-02T10:00:00Z", total="10.00", tenant=T):
    return {"event_id": f"E{seq}", "type": "document.issued", "tenant_id": tenant, "sequence": seq,
            "occurred_at": when, "data": {"document_id": f"INV-{seq}", "document_type": "invoice", "posting_date": when[:10],
                                          "currency": "SAR", "total": total, "tax_total": "0.00"}}


class CountingLoader:
    def __init__(self, events):
        self.events, self.calls = events, 0

    def __call__(self, tenant_id):
        self.calls += 1
        return list(self.events)


def test_snapshot_loads_once_for_many_metrics():
    loader = CountingLoader([inv(1), inv(2)])
    s = MetricService(default_registry(), loader)
    snap = s.snapshot(OWNER)
    a = s.get(OWNER, "sales.order_count", {"period": "2026-11"}, events=snap)
    b = s.get(OWNER, "sales.revenue", {"period": "2026-11", "currency": "SAR"}, events=snap)
    assert loader.calls == 1
    assert a["value"] == 2 and b["value"] == "20.00"


def test_snapshot_refuses_a_foreign_event():
    s = MetricService(default_registry(), CountingLoader([inv(1, tenant="t_other")]))
    with pytest.raises(MetricError) as e:
        s.snapshot(OWNER)
    assert e.value.code == "MET-004"


def test_snapshot_of_another_tenant_is_refused():
    s = MetricService(default_registry(), lambda t: [inv(1, tenant=t)])
    other = Principal(tenant_id="t_two", user_id="u9", role_ids=frozenset({"owner"}))
    snap = s.snapshot(other)
    with pytest.raises(MetricError) as e:
        s.get(OWNER, "sales.order_count", {"period": "2026-11"}, events=snap)
    assert e.value.code == "MET-004"
    with pytest.raises(MetricError):
        s.get(OWNER, "sales.order_count", {"period": "2026-11"}, events=[inv(1)])  # only a snapshot is accepted


def test_uncached_get_never_writes_the_cache():
    s = MetricService(default_registry(), CountingLoader([inv(1)]))
    for month in range(1, 13):
        s.get(OWNER, "sales.order_count", {"period": f"2025-{month:02d}"}, cache=False)
    assert s.cache_size(T) == 0
    assert s.get(OWNER, "sales.order_count", {"period": "2026-11"})["cached"] is False
    assert s.cache_size(T) == 1


def test_cache_is_capped_per_tenant_least_recently_used_evicted():
    s = MetricService(default_registry(), CountingLoader([inv(1)]))
    periods = [f"{2000 + i // 12}-{i % 12 + 1:02d}" for i in range(MAX_CACHE_PER_TENANT + 10)]
    s.get(OWNER, "sales.order_count", {"period": periods[0]})
    for p in periods[1:]:
        s.get(OWNER, "sales.order_count", {"period": p})
        s.get(OWNER, "sales.order_count", {"period": periods[0]})  # keep the first one recently used
    assert s.cache_size(T) == MAX_CACHE_PER_TENANT
    assert s.get(OWNER, "sales.order_count", {"period": periods[0]})["cached"] is True
    assert s.get(OWNER, "sales.order_count", {"period": periods[1]})["cached"] is False


def test_cache_cap_applies_to_every_caller_without_snapshot():
    s = MetricService(default_registry(), CountingLoader([inv(1)]))
    for i in range(MAX_CACHE_PER_TENANT * 2):
        s.get(OWNER, "sales.order_count", {"period": f"{1990 + i // 12}-{i % 12 + 1:02d}"})
    assert s.cache_size(T) == MAX_CACHE_PER_TENANT
