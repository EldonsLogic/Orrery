"""OPR-046 (ADR-0126 item 16): a run reads each date once, outside the process-wide lock of `strptime`, and computes
each distinct metric once. Work is counted, never timed. What a request keeps belongs to its own snapshot."""
import gc
import weakref
from collections import Counter
from dataclasses import replace
from datetime import datetime

import pytest

from metrics import EventSnapshot, MetricError, MetricService, Principal, default_registry, registry
from reports import ReportBuilder

T = "t_abc"
OWNER = Principal(tenant_id=T, user_id="u1", role_ids=frozenset({"owner"}))
CLERK = Principal(tenant_id=T, user_id="u2", role_ids=frozenset({"warehouse"}))
OTHER = Principal(tenant_id="t_two", user_id="u9", role_ids=frozenset({"owner"}))
METRICS = tuple(default_registry())
PARAMS = {"period": "2026-11", "as_of": "2026-11-30", "currency": "SAR"}
NOV = {"period": "2026-11", "currency": "SAR"}


def inv(seq, when="2026-11-02T10:00:00Z", total="10.00", tenant=T):
    return {"event_id": f"E{seq}", "type": "document.issued", "tenant_id": tenant, "sequence": seq,
            "occurred_at": when, "data": {"document_id": f"INV-{seq}", "document_type": "invoice",
                                          "currency": "SAR", "total": total, "tax_total": "1.00"}}


def pay(seq, when="2026-11-03T10:00:00Z", amount="4.00"):
    return {"event_id": f"E{seq}", "type": "payment.created", "tenant_id": T, "sequence": seq,
            "occurred_at": when, "data": {"currency": "SAR", "amount": amount}}


def month(n):
    """n events, each at its own time: three invoices, then a payment."""
    return [(pay if i % 4 == 0 else inv)(i, f"2026-11-{i % 28 + 1:02d}T10:{i // 60:02d}:{i % 60:02d}Z")
            for i in range(1, n + 1)]


def service(events, reg=None):
    return MetricService(reg or default_registry(), lambda tenant: list(events))


def report(refs):
    return {"id": "r1", "kind": "report", "labels": {"ar": "تقرير", "en": "Report"}, "visibleToRoles": ["owner"],
            "metrics": [{"ref": r} for r in refs]}


def run(svc, refs, snap):
    return ReportBuilder(svc, None).run(OWNER, report(refs), PARAMS, events=snap, cache=False)["rows"]


def code(fn):
    with pytest.raises(MetricError) as e:
        fn()
    return e.value.code


@pytest.fixture
def reads(monkeypatch):
    """Counts how often a date text is read, and how."""
    n = Counter()

    class Counting(datetime):
        @classmethod
        def strptime(cls, *a):
            n["strptime"] += 1
            return datetime.strptime(*a)

        @classmethod
        def fromisoformat(cls, s):
            n["fromisoformat"] += 1
            return datetime.fromisoformat(s)
    monkeypatch.setattr(registry, "datetime", Counting)
    return n


# ---- the work of one run ---------------------------------------------------------------------------------------

def test_a_usual_date_never_reaches_strptime(reads):
    svc = service(month(40))
    run(svc, METRICS, svc.snapshot(OWNER))
    svc.get(OWNER, "sales.revenue", NOV)  # the chat's metric tool: no snapshot
    assert reads["strptime"] == 0 and reads["fromisoformat"] > 0


def test_each_date_is_read_once_in_a_run_of_all_metrics(reads):
    svc = service(month(40))
    run(svc, METRICS * 5, svc.snapshot(OWNER))
    assert sum(reads.values()) == 40
    run(svc, METRICS, svc.snapshot(OWNER))  # the next request reads them again: the service keeps none
    assert sum(reads.values()) == 80


def test_a_metric_named_many_times_is_computed_once():
    computed, passes = Counter(), []

    def counted(m):
        def formula(*a):
            computed[m.id] += 1
            return m.formula(*a)
        return replace(m, formula=formula)

    class Events(tuple):
        def __iter__(self):
            passes.append(1)
            return super().__iter__()
    svc = service([], {k: counted(m) for k, m in default_registry().items()})
    rows = run(svc, METRICS * 5, EventSnapshot(T, Events(month(12))))
    assert len(rows) == 20
    assert computed == dict.fromkeys(METRICS, 1) and len(passes) == len(METRICS)


def test_a_repeated_metric_gives_the_rows_of_asking_one_by_one():
    svc = service(month(12))
    alone = {m: run(svc, [m], svc.snapshot(OWNER))[0] for m in METRICS}
    refs = [METRICS[i * 3 % 4] for i in range(20)]
    assert run(svc, refs, svc.snapshot(OWNER)) == [alone[r] for r in refs]
    assert alone["sales.revenue"]["value"] == "90.00" and alone["sales.revenue"]["watermark"] == 11
    assert alone["finance.receivables_outstanding"]["value"] == "78.00"


# ---- never another tenant's, role's, definition's or request's figure ------------------------------------------

def test_a_kept_figure_is_never_given_to_another_tenant():
    svc = MetricService(default_registry(), lambda t: [inv(1, total="10.00" if t == T else "77.00", tenant=t)])
    mine, theirs = svc.snapshot(OWNER), svc.snapshot(OTHER)
    ask = dict(metric_id="sales.revenue", params=NOV, cache=False)
    for _ in range(2):
        assert svc.get(OWNER, events=mine, **ask)["value"] == "10.00"
        assert svc.get(OTHER, events=theirs, **ask)["value"] == "77.00"
        assert code(lambda: svc.get(OTHER, events=mine, **ask)) == "MET-004"
        assert code(lambda: svc.get(OWNER, events=theirs, **ask)) == "MET-004"
    assert mine.figures is not theirs.figures and mine.times is not theirs.times


def test_a_copied_snapshot_starts_with_nothing_kept():
    svc = service([inv(1)])
    mine = svc.snapshot(OWNER)
    ask = dict(metric_id="sales.revenue", params=NOV, cache=False)
    assert svc.get(OWNER, events=mine, **ask)["value"] == "10.00"
    theirs = replace(mine, tenant_id="t_two", events=(inv(1, "2026-11-04T10:00:00Z", "77.00", "t_two"),))
    assert theirs.figures == {} and theirs.times == {}
    assert svc.get(OTHER, events=theirs, **ask)["value"] == "77.00"
    for kept in ("figures", "times"):
        with pytest.raises(TypeError):
            EventSnapshot(T, (), **{kept: {}})


def test_a_kept_figure_is_never_given_to_a_role_that_may_not_read_it():
    svc = service([inv(1)])
    snap = svc.snapshot(OWNER)
    ask = dict(metric_id="sales.revenue", params=NOV, events=snap, cache=False)
    assert svc.get(OWNER, **ask)["value"] == "10.00"
    assert code(lambda: svc.get(CLERK, **ask)) == "MET-001"
    assert code(lambda: svc.get(None, **ask)) == "MET-007"


def test_a_kept_figure_belongs_to_its_parameters_and_its_definition():
    svc = service([inv(1), inv(2, "2026-10-02T10:00:00Z", "3.00")])
    snap = svc.snapshot(OWNER)

    def ask(s, period, **more):
        return s.get(OWNER, "sales.revenue", {"period": period, "currency": "SAR", **more}, events=snap, cache=False)
    assert [ask(svc, p)["value"] for p in ("2026-11", "2026-10", "2026-11")] == ["10.00", "3.00", "10.00"]
    assert ask(svc, "2026-11", customer_id="C1")["value"] == "0.00"
    reg = default_registry()
    net = service([], {"sales.revenue": replace(reg["sales.revenue"], formula=reg["sales.revenue_net"].formula)})
    assert ask(net, "2026-11")["value"] == "9.00"
    assert code(lambda: svc.get(OWNER, "sales.revenue", {"period": "2026-11", "currency": "XXX"}, events=snap,
                                cache=False)) == "MET-003"


def test_changing_an_answer_does_not_change_the_next_one():
    svc = service([inv(1)])
    snap = svc.snapshot(OWNER)
    ask = dict(metric_id="sales.revenue", events=snap, cache=False)
    for _ in range(3):
        r = svc.get(OWNER, params=dict(NOV), **ask)
        assert (r["value"], r["params"], r["cached"]) == ("10.00", NOV, False)
        r["value"] = "999.00"
        r["params"]["period"] = "1999-01"


def test_nothing_is_kept_after_the_request():
    events = [inv(1)]
    svc = service(events)
    snap = svc.snapshot(OWNER)
    assert run(svc, ["sales.revenue"], snap)[0]["value"] == "10.00"
    events.append(inv(2))
    assert run(svc, ["sales.revenue"], svc.snapshot(OWNER))[0]["value"] == "20.00"
    assert svc.cache_size(T) == 0
    gone = weakref.ref(snap)
    del snap
    gc.collect()
    assert gone() is None


def test_a_cached_figure_is_still_found_and_an_uncached_one_never_stored():
    svc = service([inv(1)])
    snap = svc.snapshot(OWNER)

    def ask(cache):
        return svc.get(OWNER, "sales.revenue", NOV, events=snap, cache=cache)["cached"]
    assert [ask(False), ask(False)] == [False, False] and svc.cache_size(T) == 0
    assert [ask(True), ask(True), ask(False)] == [False, True, True] and svc.cache_size(T) == 1


# ---- the same dates accepted and refused, in the same order ----------------------------------------------------

@pytest.mark.parametrize("when", [
    "2026-11-02t10:00:00z", "2026-11-2T10:00:00Z", "2026-11-02T1:2:3Z", "٢٠٢٦-11-02T10:00:00Z",
    type("Text", (str,), {})("2026-11-02T10:00:00Z")])
def test_an_unusual_form_counts_as_before(when):
    assert service([inv(1, when)]).get(OWNER, "sales.order_count", {"period": "2026-11"})["value"] == 1


@pytest.mark.parametrize("when", [
    "2026-11-02T24:00:00Z", "2026-11-02T23:59:60Z", "2026-11-02T23:59:61Z", "2026-02-29T10:00:00Z",
    "2026-11-31T10:00:00Z", "2026-13-01T10:00:00Z", "0000-11-02T10:00:00Z", "2026-11-02T10:00:00", "2026-11-02",
    "2026-11-02T10:00Z", "2026-11-02T10:00:00+00:00", "2026-11-02T10:00:00+03:00", "2026-11-02 10:00:00Z",
    " 2026-11-02T10:00:00Z", "2026-11-02T10:00:00Z ", "2026-11-02T10:00:00Z\n", "+2026-11-02T10:00:00Z",
    "2026-11--2T10:00:00Z", "20261102T100000Z", "2026-W45-1T10:00:00Z", "٢٠٢٦-١١-٠٢T10:00:00Z", "", None, 1793000000,
    b"2026-11-02T10:00:00Z", ["2026-11-02T10:00:00Z"], {}, True])
def test_a_broken_date_is_refused_as_before(when):
    svc = service([inv(1, when)])
    snap = svc.snapshot(OWNER)
    for _ in range(2):  # a refusal is not kept as an answer
        assert code(lambda: svc.get(OWNER, "sales.order_count", {"period": "2026-11"}, events=snap,
                                    cache=False)) == "MET-006"


def test_a_broken_date_refuses_only_the_metrics_that_read_its_type():
    svc = service([inv(1), pay(2, when="yesterday")])
    snap = svc.snapshot(OWNER)
    assert svc.get(OWNER, "sales.revenue", NOV, events=snap, cache=False)["value"] == "10.00"
    owed = {"as_of": "2026-11-30", "currency": "SAR"}
    assert code(lambda: svc.get(OWNER, "finance.receivables_outstanding", owed, events=snap, cache=False)) == "MET-006"
