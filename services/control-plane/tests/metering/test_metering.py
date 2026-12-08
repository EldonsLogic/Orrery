import dataclasses

import pytest

from metering import Allowance, MeterError, Plan, StaticPlanDirectory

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


# -- review of 2026-12-05 (Eldon, head e8f578fd) ---------------------------------
import datetime  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

from metering import InMemoryMeterAudit, InMemoryMeterStore, MeteringService  # noqa: E402

T0_ = 1_900_000_000  # same instant as conftest.T0


def _month_start(t):
    d = datetime.datetime.fromtimestamp(t, datetime.timezone.utc)
    nxt = datetime.datetime(d.year + (d.month == 12), d.month % 12 + 1, 1, tzinfo=datetime.timezone.utc)
    return int(nxt.timestamp())


def test_replay_across_month_boundary_returns_stored_result_and_counts_once(w):
    w.clock.t = _month_start(T0_) - 5
    c = w.claims()
    a = w.svc.record(c, units=10, request_id="r1", **ORD)
    w.clock.t += 10  # now inside the next UTC month
    b = w.svc.record(c, units=10, request_id="r1", **ORD)  # retry of the same request
    assert b.allowed and b.used == a.used == 10
    assert w.svc.usage(c, **ORD).used == 0  # nothing counted in the new month
    with pytest.raises(MeterError) as e:  # different units is still a conflict
        w.svc.record(c, units=11, request_id="r1", **ORD)
    assert e.value.code == "MTR-030"


def test_clock_high_water_is_safe_under_threads(w):
    class TickingClock:
        def __init__(self, t):
            self.t, self.lock = t, threading.Lock()

        def __call__(self):
            with self.lock:
                self.t += 1
                now = self.t
            time.sleep(0.0002)  # widen the window between reading and recording
            return now

    w.clock.t = T0_
    c = w.claims()
    svc = MeteringService(w.plans, w.store, TickingClock(T0_), w.audit)
    bad = []

    def run():
        for _ in range(40):
            d = svc.check(c, **ORD)
            if not d.allowed:
                bad.append(d.reason)

    ts = [threading.Thread(target=run) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert bad == []


def test_warning_is_part_of_the_atomic_apply_and_replay_returns_it(w):
    c = w.claims()
    w.svc.record(c, units=79, request_id="r1", **ORD)
    d = w.svc.record(c, units=1, request_id="r2", **ORD)
    assert d.new_warning
    again = w.svc.record(c, units=1, request_id="r2", **ORD)  # response lost, caller retries
    assert again.allowed and again.new_warning and again.used == 80
    assert not hasattr(w.store, "mark_warning")


def test_store_failure_in_apply_raises_and_a_retry_with_the_same_id_counts_once(w):
    c = w.claims()
    real = w.store.apply
    calls = {"n": 0}

    def flaky(*a, **k):
        res = real(*a, **k)
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("response lost after the write")
        return res
    w.store.apply = flaky
    with pytest.raises(MeterError) as e:
        w.svc.record(c, units=80, request_id="r1", **ORD)
    assert e.value.code == "MTR-050"
    d = w.svc.record(c, units=80, request_id="r1", **ORD)
    assert d.allowed and d.used == 80 and d.new_warning
    assert w.svc.usage(c, **ORD).used == 80


def test_audit_records_who_metered_what_and_every_denial(w):
    c = w.claims()
    w.svc.record(c, units=100, request_id="r1", **ORD)
    w.svc.record(c, units=1, request_id="r2", **ORD)  # MTR-022
    w.svc.record(c, module="nope", category="x", market="EG", units=1, request_id="r3")  # MTR-020
    w.svc.record(w.claims("u-x", "t-x"), units=1, request_id="r4", **ORD)  # MTR-021
    w.svc.check(c, **ORD)  # denied MTR-022
    ev = w.audit.events("t-a")
    assert [e["outcome"] for e in ev] == ["attempt", "allowed", "attempt", "MTR-022", "MTR-020", "MTR-022"]
    first = ev[1]
    assert first["subject"] == "u-a" and first["token_id"] == c.token_id
    assert first["request_id"] == "r1" and first["units"] == 100 and first["at"] == w.clock.t
    assert first["action"] == "record" and ev[-1]["action"] == "check"
    assert [e["outcome"] for e in w.audit.events("t-x")] == ["MTR-021"]
    assert all(e["tenant"] == "t-a" for e in ev)


def test_failed_audit_write_refuses(w):
    class BrokenAudit:
        def record(self, **event):
            raise RuntimeError("audit down")
    w.svc._audit = BrokenAudit()
    c = w.claims()
    with pytest.raises(MeterError) as e:
        w.svc.record(c, units=1, request_id="r1", **ORD)
    assert e.value.code == "MTR-050"
    d = w.svc.check(c, module="nope", category="x", market="EG")
    assert not d.allowed and d.reason == "MTR-050"


def test_exhausted_decision_reports_what_is_left(w):
    c = w.claims()
    w.svc.record(c, units=95, request_id="r1", **ORD)
    d = w.svc.record(c, units=10, request_id="r2", **ORD)
    assert not d.allowed and d.reason == "MTR-022" and d.used == 95 and d.remaining == 5
    d = w.svc.check(c, units=10, **ORD)
    assert not d.allowed and d.remaining == 5


def test_directory_returning_a_non_plan_fails_closed(w):
    class Odd:
        def plan_for(self, tenant_id):
            return object()
    w.svc._plans = Odd()
    assert w.svc.check(w.claims(), **ORD).reason == "MTR-050"
    with pytest.raises(MeterError) as e:
        w.svc.record(w.claims(), units=1, request_id="r1", **ORD)
    assert e.value.code == "MTR-050"


@pytest.mark.parametrize("allowances", [[1], None, "x", ()])
def test_plan_with_non_mapping_allowances_is_invalid(allowances):
    with pytest.raises(MeterError) as e:
        Plan("p", allowances)
    assert e.value.code == "MTR-001"


@pytest.mark.parametrize("rid", ["", "\x00\n ", "a b", "x" * 129, "r\n1", 5, None, "é"])
def test_bad_request_id_refused(w, rid):
    with pytest.raises(MeterError) as e:
        w.svc.record(w.claims(), units=1, request_id=rid, **ORD)
    assert e.value.code == "MTR-003"


def test_good_request_id_shapes_accepted(w):
    c = w.claims()
    for i, rid in enumerate(["a", "A-1_b.c:d", "x" * 128]):
        assert w.svc.record(c, units=1, request_id=rid, **ORD).allowed, i


def test_warning_resets_at_month_rollover(w):
    c = w.claims()
    assert w.svc.record(c, units=80, request_id="r1", **ORD).new_warning
    w.clock.t += 40 * 86400
    d = w.svc.record(w.claims(), units=80, request_id="r2", **ORD)
    assert d.new_warning and d.used == 80


def test_one_tenants_warning_does_not_suppress_anothers(w):
    assert w.svc.record(w.claims(), units=80, request_id="r1", **ORD).new_warning
    assert w.svc.record(w.claims("u-b", "t-b"), units=80, request_id="r1", **ORD).new_warning


def test_store_read_and_write_failures_never_allow(w):
    class Broken(InMemoryMeterStore):
        def apply(self, *a, **k):
            raise RuntimeError("down")

        def used(self, *a, **k):
            raise RuntimeError("down")
    w.svc._store = Broken()
    c = w.claims()
    assert w.svc.check(c, **ORD).reason == "MTR-050"
    for call in (lambda: w.svc.record(c, units=1, request_id="r1", **ORD),
                 lambda: w.svc.usage(c, **ORD)):
        with pytest.raises(MeterError) as e:
            call()
        assert e.value.code == "MTR-050"


@pytest.mark.parametrize("clock", [lambda: (_ for _ in ()).throw(RuntimeError("x")),
                                   lambda: None, lambda: 1.5, lambda: 0, lambda: True])
def test_raising_or_bad_clock_fails_closed(w, clock):
    c = w.claims()
    w.svc._clock = clock
    assert w.svc.check(c, **ORD).reason == "MTR-031"
    for call in (lambda: w.svc.record(c, units=1, request_id="r1", **ORD),
                 lambda: w.svc.usage(c, **ORD)):
        with pytest.raises(MeterError) as e:
            call()
        assert e.value.code == "MTR-031"


def test_no_plan_on_record_and_usage(w):
    c = w.claims("u-x", "t-x")
    d = w.svc.record(c, units=1, request_id="r1", **ORD)
    assert not d.allowed and d.reason == "MTR-021"
    with pytest.raises(MeterError) as e:
        w.svc.usage(c, **ORD)
    assert e.value.code == "MTR-021"


def test_hard_cap_holds_under_parallel_record(w):
    c = w.claims()
    results = []
    lock = threading.Lock()

    def run(i):
        d = w.svc.record(c, units=7, request_id=f"r{i}", **ORD)
        with lock:
            results.append(d.allowed)

    ts = [threading.Thread(target=run, args=(i,)) for i in range(40)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert results.count(True) == 14  # 14 * 7 = 98, a 15th would pass 100
    assert w.svc.usage(c, **ORD).used == 98


# -- review of 2026-12-06 (partner, head ed0951a0) -------------------------------
def test_replay_after_hard_cap_exhaustion_is_marked_and_returns_first_result(w):
    c = w.claims()
    first = w.svc.record(c, units=60, request_id="r1", **ORD)
    assert first.allowed and not first.replayed and first.used == 60
    assert w.svc.record(c, units=40, request_id="r2", **ORD).used == 100  # allowance now used up
    again = w.svc.record(c, units=60, request_id="r1", **ORD)  # retry of the first unit of work
    assert again.allowed and again.replayed
    assert again.used == first.used == 60 and again.remaining == first.remaining  # the first call's result
    assert w.svc.usage(c, **ORD).used == 100  # a replay counts nothing
    assert not w.svc.record(c, units=1, request_id="r3", **ORD).allowed  # a new id is still refused


def test_plan_allowances_are_read_only_and_detached_from_the_caller_dict():
    src = {("m", "c", "EG", None): Allowance(free=5, mode="hard", warn_bp=100)}
    p = Plan("p", src)
    with pytest.raises(TypeError):
        p.allowances[("m", "c", "EG", "x")] = Allowance(free=9, mode="hard", warn_bp=100)
    src[("m", "c", "EG", "y")] = Allowance(free=9, mode="hard", warn_bp=100)
    assert p.allowance("m", "c", "EG", "y") is None


def test_attempt_is_audited_before_the_count_and_a_failed_write_counts_nothing(w):
    c = w.claims()
    real = w.audit.record
    calls = []

    def flaky(**ev):
        calls.append(ev["outcome"])
        if len(calls) == 2:  # the write after the count fails
            raise OSError("down")
        real(**ev)
    w.audit.record = flaky
    with pytest.raises(MeterError) as e:
        w.svc.record(c, units=5, request_id="r1", **ORD)
    assert e.value.code == "MTR-050"
    assert [ev["outcome"] for ev in w.audit.events("t-a")] == ["attempt"]  # the first count is on record
    w.audit.record = real
    d = w.svc.record(c, units=5, request_id="r1", **ORD)  # retry, same id
    assert d.allowed and d.replayed and d.used == 5
    assert [ev["outcome"] for ev in w.audit.events("t-a")] == ["attempt", "attempt", "replayed"]


def test_attempt_audit_failure_refuses_before_counting(w):
    c = w.claims()

    def down(**ev):
        raise OSError("down")
    w.audit.record = down
    with pytest.raises(MeterError) as e:
        w.svc.record(c, units=5, request_id="r1", **ORD)
    assert e.value.code == "MTR-050"
    assert w.store.used("t-a", ("storefront", "orders", "EG", None), 0) == 0
    w.audit.record = InMemoryMeterAudit().record
    assert w.svc.usage(c, **ORD).used == 0


def test_request_id_conflict_is_audited(w):
    c = w.claims()
    w.svc.record(c, units=5, request_id="r1", **ORD)
    with pytest.raises(MeterError) as e:
        w.svc.record(c, units=6, request_id="r1", **ORD)
    assert e.value.code == "MTR-030"
    assert w.audit.events("t-a")[-1]["outcome"] == "MTR-030"


# -- review of 2026-12-06 (partner, head a2c88f38): a replay keeps the first allowance ----
def _swap(w, **a):
    w.svc._plans = StaticPlanDirectory({"t-a": Plan("starter", {
        ("storefront", "orders", "EG", None): Allowance(**{**dict(free=100, mode="hard", warn_bp=8000), **a})})})


@pytest.mark.parametrize("change", [dict(free=200), dict(mode="soft"), dict(free=50, warn_bp=1000)])
def test_replay_after_plan_change_returns_the_first_decision(w, change):
    c = w.claims()
    first = w.svc.record(c, units=60, request_id="r1", **ORD)
    _swap(w, **change)
    again = w.svc.record(c, units=60, request_id="r1", **ORD)
    assert again.replayed and dataclasses.replace(again, replayed=False) == first
    assert again.remaining == 40 and again.state == "ok" and again.charged_by == ""


def test_replay_after_the_meter_is_removed_returns_the_current_denial(w):
    c = w.claims()
    assert w.svc.record(c, units=60, request_id="r1", **ORD).allowed
    w.svc._plans = StaticPlanDirectory({})
    d = w.svc.record(c, units=60, request_id="r1", **ORD)
    assert not d.allowed and d.reason == "MTR-021" and not d.replayed
    assert sum(w.store._used.values()) == 60  # nothing more counted
