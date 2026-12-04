import pytest

from metering import Allowance, MeterError, Plan

ORD = dict(module="storefront", category="orders", market="EG")
WA = dict(module="inbox", category="whatsapp.service", market="EG", scope="num-1")


def test_record_counts_and_remaining(w):
    d = w.svc.record(w.claims(), units=30, request_id="r1", **ORD)
    assert d.allowed and d.state == "ok" and d.used == 30 and d.remaining == 70


def test_hard_allowance_blocks_at_limit_and_counts_nothing_when_refused(w):
    c = w.claims()
    assert w.svc.record(c, units=100, request_id="r1", **ORD).allowed
    d = w.svc.record(c, units=1, request_id="r2", **ORD)
    assert not d.allowed and d.state == "exhausted" and d.used == 100
    assert w.svc.usage(c, **ORD).used == 100


def test_hard_allowance_never_overshoots_in_one_call(w):
    c = w.claims()
    d = w.svc.record(c, units=101, request_id="r1", **ORD)
    assert not d.allowed and d.used == 0


def test_warning_is_raised_once_when_threshold_crossed(w):
    c = w.claims()
    assert w.svc.record(c, units=79, request_id="r1", **ORD).state == "ok"
    d = w.svc.record(c, units=1, request_id="r2", **ORD)  # 80 of 100 = 8000 bp
    assert d.state == "warning" and d.new_warning
    d = w.svc.record(c, units=1, request_id="r3", **ORD)
    assert d.state == "warning" and not d.new_warning
    assert len(w.store.warnings("t-a")) == 1


def test_soft_allowance_keeps_allowing_and_marks_beyond_free(w):
    c = w.claims()
    d = w.svc.record(c, units=1500, request_id="r1", **WA)
    assert d.allowed and d.state == "beyond_free" and d.beyond_free == 500
    assert d.charged_by == "tenant_provider"  # Meta bills the tenant; we never do


def test_markets_and_scopes_are_separate_meters(w):
    c = w.claims()
    w.svc.record(c, units=10, request_id="r1", **WA)
    qa = dict(WA, market="QA")
    assert w.svc.usage(c, **qa).used == 0
    other = dict(WA, scope="num-2")
    with pytest.raises(MeterError) as e:  # num-2 has no allowance row: unknown meter
        w.svc.usage(c, **other)
    assert e.value.code == "MTR-020"


def test_unknown_meter_is_refused_not_free(w):
    d = w.svc.check(w.claims(), module="storefront", category="refunds", market="EG")
    assert not d.allowed and d.reason == "MTR-020"
    assert w.svc.record(w.claims(), module="nope", category="x", market="EG",
                        units=1, request_id="r").allowed is False


def test_tenant_without_plan_is_denied(w):
    d = w.svc.check(w.claims("u-x", "t-x"), **ORD)
    assert not d.allowed and d.reason == "MTR-021"


def test_tenants_never_share_counters(w):
    w.svc.record(w.claims(), units=100, request_id="r1", **ORD)
    d = w.svc.record(w.claims("u-b", "t-b"), units=50, request_id="r1", **ORD)  # same request id, other tenant
    assert d.allowed and d.used == 50


def test_request_id_is_idempotent(w):
    c = w.claims()
    a = w.svc.record(c, units=10, request_id="r1", **ORD)
    b = w.svc.record(c, units=10, request_id="r1", **ORD)
    assert a.used == b.used == 10
    with pytest.raises(MeterError) as e:  # same id, different units: refuse
        w.svc.record(c, units=11, request_id="r1", **ORD)
    assert e.value.code == "MTR-030"


@pytest.mark.parametrize("units", [0, -1, 1.5, True, "3", None, 10**9 + 1])
def test_bad_units_refused(w, units):
    with pytest.raises(MeterError) as e:
        w.svc.record(w.claims(), units=units, request_id="r1", **ORD)
    assert e.value.code == "MTR-003"


@pytest.mark.parametrize("field,value", [("module", ""), ("category", "A B"), ("market", "eg"),
                                         ("market", "SA "), ("scope", "x" * 65)])
def test_bad_dimensions_refused(w, field, value):
    kw = dict(ORD, units=1, request_id="r1")
    kw[field] = value
    with pytest.raises(MeterError) as e:
        w.svc.record(w.claims(), **kw)
    assert e.value.code == "MTR-003"


def test_caller_cannot_name_a_tenant(w):
    with pytest.raises(TypeError):
        w.svc.record(w.claims(), tenant_id="t-b", units=1, request_id="r1", **ORD)


def test_unverified_claims_fail_closed(w):
    for bad in (None, {"tenant": "t-a"}, object()):
        with pytest.raises(MeterError) as e:
            w.svc.record(bad, units=1, request_id="r1", **ORD)
        assert e.value.code == "MTR-010"
        assert not w.svc.check(bad, **ORD).allowed


def test_expired_claims_fail_closed(w):
    c = w.claims()
    w.clock.t += 10_000
    assert not w.svc.check(c, **ORD).allowed
    with pytest.raises(MeterError):
        w.svc.record(c, units=1, request_id="r1", **ORD)


def test_staff_claims_without_tenant_refused(w):
    with pytest.raises(MeterError) as e:
        w.svc.record(w.staff_claims(), units=1, request_id="r1", **ORD)
    assert e.value.code == "MTR-010"


def test_month_rollover_resets_counters_and_warnings(w):
    c = w.claims()
    w.svc.record(c, units=100, request_id="r1", **ORD)
    w.clock.t += 40 * 86400
    c2 = w.claims()
    d = w.svc.record(c2, units=5, request_id="r2", **ORD)
    assert d.allowed and d.used == 5


def test_clock_going_backwards_fails_closed(w):
    c = w.claims()
    w.svc.record(c, units=1, request_id="r1", **ORD)
    w.clock.t -= 60 * 86400
    assert not w.svc.check(c, **ORD).allowed
    with pytest.raises(MeterError) as e:
        w.svc.record(c, units=1, request_id="r2", **ORD)
    assert e.value.code == "MTR-031"


def test_store_or_plan_errors_fail_closed(w):
    class Boom:
        def plan_for(self, tenant_id):
            raise RuntimeError("x")
    w.svc._plans = Boom()
    d = w.svc.check(w.claims(), **ORD)
    assert not d.allowed and d.reason == "MTR-050"
    with pytest.raises(MeterError) as e:
        w.svc.record(w.claims(), units=1, request_id="r1", **ORD)
    assert e.value.code == "MTR-050"


def test_plan_validation():
    with pytest.raises(MeterError):
        Plan("p", {("m", "c", "EG", None): Allowance(free=-1, mode="hard", warn_bp=100)})
    with pytest.raises(MeterError):
        Allowance(free=1, mode="unlimited", warn_bp=100)
    with pytest.raises(MeterError):
        Allowance(free=1, mode="hard", warn_bp=10001)


def test_decisions_and_usage_are_immutable_and_plain(w):
    d = w.svc.record(w.claims(), units=1, request_id="r1", **ORD)
    with pytest.raises(Exception):
        d.allowed = False
    assert "t-a" not in repr(d)
